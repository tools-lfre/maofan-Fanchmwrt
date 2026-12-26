#!/usr/bin/env python3
"""FanchmWrt-style dashboard & brand-sync verification on a live OpenWrt device."""
import argparse
import base64
import concurrent.futures
import json
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import http.cookiejar

import paramiko

RESULTS = []


def record(name, ok, detail=''):
    RESULTS.append((name, bool(ok), detail))
    print('[%s] %s%s' % ('PASS' if ok else 'FAIL', name, (' — ' + detail) if detail else ''))


def ssh(client, cmd, timeout=30):
    _, out, err = client.exec_command(cmd, timeout=timeout)
    return out.read().decode('utf-8', 'replace').strip(), err.read().decode('utf-8', 'replace').strip()


def ubus(client, obj, method, payload=None):
    cmd = 'ubus call %s %s' % (obj, method)
    if payload is not None:
        b64 = base64.b64encode(json.dumps(payload, separators=(',', ':')).encode()).decode()
        cmd += ' "$(printf \'%s\' \'%s\' | base64 -d)"' % ('%s', b64)
    out, err = ssh(client, cmd)
    try:
        return json.loads(out), err
    except Exception:
        return None, (err or out)[:300]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', required=True)
    ap.add_argument('--user', default='root')
    ap.add_argument('--password', default='')
    args = ap.parse_args()

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(args.host, username=args.user, password=args.password, timeout=15)

    # 1. ubus registration & methods
    out, _ = ssh(c, 'ubus -v list maofan-appfilter')
    record('ubus dashboard method registered', '"dashboard":{}' in out, out.replace('\n', ' ')[:140])

    # 2. dashboard schema & real telemetry
    t0 = time.time()
    d, err = ubus(c, 'maofan-appfilter', 'dashboard')
    elapsed = time.time() - t0
    record('dashboard responds cleanly', d is not None and not err, '%.3fs %s' % (elapsed, err[:120]))
    d = d or {}
    required = ['kpi', 'traffic', 'system', 'status', 'network', 'nat', 'active_apps',
                'class_durations', 'user_top', 'active_urls', 'source']
    record('dashboard schema complete', all(k in d for k in required), ','.join(sorted(d.keys())))
    sysinfo = d.get('system', {})
    record('system platform/kernel/cpu_arch present',
           bool(sysinfo.get('target')) and bool(sysinfo.get('kernel')) and bool(sysinfo.get('cpu_arch')),
           'target=%s kernel=%s cpu=%s' % (sysinfo.get('target'), sysinfo.get('kernel'), sysinfo.get('cpu_arch')))
    nat = d.get('nat', {})
    record('nat info schema complete',
           all(k in nat for k in ('type', 'code', 'name', 'cls', 'note', 'device', 'public_ip', 'time', 'error', 'running')),
           'cls=%s name=%s' % (nat.get('cls'), nat.get('name')))
    record('traffic hourly series = 24', len(d.get('traffic', {}).get('hourly', [])) == 24,
           'points=%d' % len(d.get('traffic', {}).get('hourly', [])))
    record('status percentages in range',
           all(0 <= (d.get('status', {}).get(k) or 0) <= 100 for k in ('cpu', 'memory', 'disk')),
           'cpu=%s mem=%s disk=%s' % (d.get('status', {}).get('cpu'), d.get('status', {}).get('memory'), d.get('status', {}).get('disk')))
    record('user_top capped at 8', len(d.get('user_top', [])) <= 8, 'rows=%d' % len(d.get('user_top', [])))
    record('feature rules parsed', (d.get('source', {}).get('feature_rules') or 0) >= 200,
           'rules=%d' % (d.get('source', {}).get('feature_rules') or 0))
    record('dashboard latency < 3s', elapsed < 3.0, '%.3fs' % elapsed)

    # 3. real DNS->application identification (test client already ran in setup)
    src = d.get('source', {})
    record('DNS query log source active', (src.get('dns_records') or 0) > 0,
           'dns_records=%s' % src.get('dns_records'))
    apps = [a.get('app', '') for a in d.get('active_apps', [])]
    record('known apps recognized', any(a in apps for a in ('微博', '支付宝', '淘宝', '哔哩哔哩', '京东', 'QQ')),
           ','.join(apps[:10]))
    record('no reverse-DNS noise',
           all(not a.endswith('.in-addr.arpa') for a in apps), 'apps=%d' % len(apps))
    record('active URLs mapped to apps',
           all(u.get('url') for u in d.get('active_urls', [])) and any(u.get('app') for u in d.get('active_urls', [])),
           'urls=%d' % len(d.get('active_urls', [])))

    # 3b. dnsmasq/logd restarts reset the query sequence; the history cursor
    # must follow the new window instead of discarding every record forever.
    probe = 'maofan-seq-probe.example.com'
    ssh(c, 'cp /tmp/maofan-dns-history.json /tmp/maofan-dns-history.json.seqbak 2>/dev/null || true')
    ssh(c, 'sed -i \'s/"last_seq": [0-9]*/"last_seq": 999999/\' /tmp/maofan-dns-history.json')
    n0 = (d.get('source', {}).get('dns_records') or 0)
    ssh(c, 'nslookup %s %s >/dev/null 2>&1; sleep 1' % (probe, args.host))
    d1, _ = ubus(c, 'maofan-appfilter', 'dashboard')
    n1 = (d1 or {}).get('source', {}).get('dns_records') or 0
    d1b, _ = ubus(c, 'maofan-appfilter', 'dashboard')
    n2 = (d1b or {}).get('source', {}).get('dns_records') or 0
    state_raw, _ = ssh(c, 'cat /tmp/maofan-dns-history.json')
    st = {}
    try:
        st = json.loads(state_raw)
        seq_ok = (+st.get('last_seq') or 0) < 999999 and bool(st.get('last_stamp')) and len(st.get('seen') or []) > 0
    except Exception:
        seq_ok = False
    record('DNS history survives sequence reset', seq_ok and n1 >= n0,
           'last_seq=%s stamp=%s dns=%d->%d' % (st.get('last_seq'), st.get('last_stamp'), n0, n1))
    r1 = [(x.get('domain'), x.get('count')) for x in (d1 or {}).get('frequent_domains', [])]
    r2 = [(x.get('domain'), x.get('count')) for x in (d1b or {}).get('frequent_domains', [])]
    record('DNS history does not double count on repeat poll', n2 == n1 and r1 == r2,
           'repeat=%d rows_equal=%s' % (n2, r1 == r2))
    ssh(c, 'mv -f /tmp/maofan-dns-history.json.seqbak /tmp/maofan-dns-history.json 2>/dev/null || true')

    # 4. degradation when OAF is stopped (dashboard must remain available via MaoFan + DNS)
    oaf_before, _ = ssh(c, 'cat /proc/sys/oaf/enable')
    ssh(c, '/etc/init.d/appfilter stop >/dev/null 2>&1')
    time.sleep(1)
    d2, err2 = ubus(c, 'maofan-appfilter', 'dashboard')
    record('dashboard survives OAF stop', d2 is not None and 'kpi' in (d2 or {}) and not err2,
           'oaf_before=%s' % oaf_before)
    ssh(c, '/etc/init.d/appfilter start >/dev/null 2>&1')
    time.sleep(5)
    oaf_after, _ = ssh(c, 'cat /proc/sys/oaf/enable')
    record('OAF restored after test', oaf_after == '1', 'sys_enable=%s' % oaf_after)

    # 5. boundary / stress on existing methods
    for label, payload in [
        ('negative page', {'page': -5, 'page_size': 0}),
        ('huge page', {'page': 999999, 'page_size': 9999}),
        ('injection mac', {'mac': "'; drop table users; --", 'page': 1}),
        ('empty action', {'action': ''}),
    ]:
        r, e = ubus(c, 'maofan-appfilter', 'visit_list', payload)
        record('visit_list boundary: ' + label, r is not None and not e, str(e)[:120])

    t0 = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        futs = [pool.submit(lambda: ubus(c, 'maofan-appfilter', 'dashboard')) for _ in range(20)]
        ok = sum(1 for f in futs if f.result()[0] is not None)
    record('20 concurrent dashboard calls', ok == 20, '%d/20 in %.2fs' % (ok, time.time() - t0))

    # 6. brand sync (gear setting -> top-left wordmark)
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    base = 'http://%s' % args.host

    def get(path, data=None):
        try:
            r = opener.open(urllib.request.Request(base + path, data=data), timeout=12)
            return r.status, r.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode('utf-8', 'replace')

    _, login_html = get('/cgi-bin/luci/')
    cm = re.search(r'name="maofan_captcha_token" value="([^"]+)"', login_html)
    qm = re.search(r'id="mf-captcha-btn"[^>]*>([^<]+)<', login_html)
    nums = [int(x) for x in re.findall(r'\d+', qm.group(1))] if qm else []
    form = {'luci_username': args.user, 'luci_password': args.password}
    if cm and len(nums) >= 2:
        form['maofan_captcha_token'] = cm.group(1)
        form['maofan_captcha'] = str(sum(nums))
    get('/cgi-bin/luci/', urllib.parse.urlencode(form).encode())
    old_brand, _ = ssh(c, "uci -q get maofan.main.brand_title || true")
    try:
        for name, expect in [('MyRouter', 'MyRouter'), ('测试品牌<Fanchm>', '测试品牌')]:
            ssh(c, "uci set maofan.main.brand_title='%s'; uci commit maofan" % name.replace("'", ''))
            s, body = get('/cgi-bin/luci/admin/dashboard')
            found = re.findall(r'class="mf-brand-name"[^>]*>([^<]*)', body)
            rendered = found[0].strip() if found else None
            record('brand sync: ' + name, s == 200 and rendered == expect,
                   'rendered=%s' % rendered)
    finally:
        ssh(c, "uci set maofan.main.brand_title='%s'; uci commit maofan" % (old_brand or '极速互联-CPE'))
    s, body = get('/cgi-bin/luci/admin/dashboard')
    found = re.findall(r'class="mf-brand-name"[^>]*>([^<]*)', body)
    record('brand restored', bool(found) and found[0] == (old_brand or '极速互联-CPE'),
           'rendered=%s' % (found[0] if found else None))

    # 7. static assets & page
    for p, needle in [
        ('/cgi-bin/luci/admin/network/maofan_appfilter', '应用与上网行为'),
        ('/luci-static/resources/view/maofan/appfilter.js', 'fcm-dash'),
        ('/luci-static/resources/maofan/appfilter.css', '--fcm-panel'),
        ('/luci-static/fanchm-maofan/fanchm.css', '--mf-accent'),
    ]:
        s, body = get(p)
        record('HTTP asset ' + p, s == 200 and needle in body, 'http=%s len=%d' % (s, len(body)))

    c.close()
    failed = [r for r in RESULTS if not r[1]]
    print('\nSUMMARY: %d/%d passed' % (len(RESULTS) - len(failed), len(RESULTS)))
    if failed:
        print('FAILED:', ', '.join(r[0] for r in failed))
        raise SystemExit(1)


if __name__ == '__main__':
    main()
