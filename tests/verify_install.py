#!/usr/bin/env python3
"""End-to-end verification for the one-click FanchmWrt-style theme installer.

Uploads install.sh + dist/ to the router's uhttpd web root, executes the real
installer over HTTP, and checks installation, idempotency, SHA256 tampering,
offline fallback, --no-enable, --uninstall and final restored state.
"""

import argparse
import base64
import os
import time

import paramiko

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = '/www/fanchm-dist'

RESULTS = []


def record(name, ok, detail=''):
    RESULTS.append((name, bool(ok), detail))
    print('%-48s %s  %s' % (name, 'PASS' if ok else 'FAIL', detail[:220]))
    return ok


def ssh(client, cmd, timeout=60):
    _, out, err = client.exec_command(cmd, timeout=timeout)
    return out.read().decode('utf-8', 'replace').strip(), err.read().decode('utf-8', 'replace').strip()


def upload_b64(client, data, remote_path):
    encoded = base64.b64encode(data).decode('ascii')
    chunks = [encoded[i:i + 3000] for i in range(0, len(encoded), 3000)]
    ssh(client, 'rm -f "%s"' % remote_path)
    for idx, chunk in enumerate(chunks):
        op = '>' if idx == 0 else '>>'
        out, err = ssh(client, "printf '%%s' '%s' %s '%s'" % (chunk, op, remote_path))
        if err:
            raise RuntimeError('upload failed at chunk %d: %s' % (idx, err))
    out, err = ssh(client, 'base64 -d "%s" > "%s.dec" && mv -f "%s.dec" "%s"' %
                   (remote_path, remote_path, remote_path, remote_path))
    if err:
        raise RuntimeError('base64 decode failed: %s' % err)
    return len(data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', required=True)
    ap.add_argument('--user', default='root')
    ap.add_argument('--password', default='password')
    ap.add_argument('--keep-installed', action='store_true', default=True)
    args = ap.parse_args()

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(args.host, username=args.user, password=args.password, timeout=15)

    try:
        ssh(c, 'mkdir -p %s' % WEB_DIR)
        upload_b64(c, open(os.path.join(ROOT, 'install.sh'), 'rb').read(), WEB_DIR + '/install.sh')
        dist = os.path.join(ROOT, 'dist')
        for name in sorted(os.listdir(dist)):
            upload_b64(c, open(os.path.join(dist, name), 'rb').read(), WEB_DIR + '/' + name)
        out, err = ssh(c, 'chmod +x %s/install.sh; ls -la %s' % (WEB_DIR, WEB_DIR))
        record('dist published over uhttpd', 'SHA256SUMS.txt' in out and 'latest.json' in out, out[:160])

        base = 'http://%s/fanchm-dist' % args.host
        installer = WEB_DIR + '/install.sh'

        # 1. Fresh install over HTTP
        out, err = ssh(c, 'sh %s --base-url %s 2>&1' % (installer, base), timeout=120)
        ok = '安装完成' in out and 'SHA256 校验通过' in out
        record('one-click install over HTTP', ok, (out + ' ' + err)[-360:])
        if not ok:
            print('--- FULL INSTALL OUTPUT ---\n' + out + '\n' + err)
            return 1
        record('dnsmasq query log link verified by installer', '查询日志链路正常' in out,
               out[-160:])

        theme, _ = ssh(c, 'uci get luci.main.mediaurlbase')
        reg, _ = ssh(c, 'uci get luci.themes.iKuai_Openwrt')
        record('theme switched to iKuai_Openwrt', theme == '/luci-static/fanchm-maofan' and reg == theme,
               'mediaurlbase=%s registered=%s' % (theme, reg))
        root_web = 'http://%s' % args.host
        css, _ = ssh(c, 'curl -fsS %s/luci-static/fanchm-maofan/fanchm.css | grep -c "#3167d5"' % root_web)
        record('FanchmWrt skin CSS served', css.strip().isdigit() and int(css.strip()) >= 1,
               'primary color hits=%s' % css.strip())
        login_css, _ = ssh(c, 'curl -fsS -o /dev/null -w "%%{http_code}" %s/luci-static/fanchm-maofan/fanchm-login.css' % root_web)
        record('FanchmWrt login CSS served', login_css == '200', 'http=%s' % login_css)
        menu, _ = ssh(c, 'curl -fsS -o /dev/null -w "%%{http_code}" %s/luci-static/resources/menu-fanchm-maofan.js' % root_web)
        record('custom menu JS served', menu == '200', 'http=%s' % menu)
        uci_default, _ = ssh(c, 'test -x /etc/uci-defaults/31-luci-theme-fanchm-maofan && echo OK')
        record('uci-defaults executable', uci_default == 'OK')
        manifest, _ = ssh(c, 'wc -l < /etc/fanchm-maofan/installed-files.list')
        record('install manifest generated', manifest.isdigit() and int(manifest) >= 15, 'lines=%s' % manifest)
        ubus, _ = ssh(c, 'ubus list maofan-appfilter')
        record('DPI ubus service registered', ubus.strip() == 'maofan-appfilter', ubus)

        # 2. HTTP login page & dashboard render
        import urllib.request, urllib.error, urllib.parse, http.cookiejar
        cj = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        root_web = 'http://%s' % args.host
        def get(path, data=None):
            try:
                r = op.open(urllib.request.Request(root_web + path, data=data), timeout=12)
                return r.status, r.geturl(), r.read().decode('utf-8', 'replace')
            except urllib.error.HTTPError as e:
                return e.code, e.geturl(), e.read().decode('utf-8', 'replace')
        import re
        s, _, login_html = get('/cgi-bin/luci/')
        # LuCI may answer unauthenticated access with HTTP 403 carrying the login form
        record('login page uses FanchmWrt style', s in (200, 403)
               and 'luci_username' in login_html
               and 'fanchm-login.css' in login_html
               and '极速互联-CPE' in login_html, 'http=%s' % s)
        cm = re.search(r'name="maofan_captcha_token" value="([^"]+)"', login_html)
        qm = re.search(r'id="mf-captcha-btn"[^>]*>([^<]+)<', login_html)
        nums = [int(x) for x in re.findall(r'\d+', qm.group(1))] if qm else []
        record('login page shows captcha and no root prefill',
               bool(cm) and len(nums) >= 2 and 'value=""' in login_html,
               (qm.group(1) if qm else 'no question'))
        form = {'luci_username': args.user, 'luci_password': args.password}
        if cm and len(nums) >= 2:
            form['maofan_captcha_token'] = cm.group(1)
            form['maofan_captcha'] = str(sum(nums))
        s, _, _ = get('/cgi-bin/luci/', urllib.parse.urlencode(form).encode())
        record('LuCI login', s == 200, 'http=%s' % s)
        s, _, home = get('/cgi-bin/luci/')
        record('dashboard loads fanchm.css + menu', 'fanchm.css' in home and 'menu-fanchm-maofan' in home,
               'http=%s' % s)
        s, _, panel = get('/cgi-bin/luci/admin/network/maofan_appfilter')
        record('DPI panel page reachable', s == 200 and '应用与上网行为' in panel, 'http=%s' % s)

        # 3. Idempotent reinstall
        out, err = ssh(c, 'sh %s --base-url %s 2>&1' % (installer, base), timeout=120)
        record('idempotent reinstall', '安装完成' in out and '错误' not in out, (out + err)[-240:])

        # 4. --no-enable does not switch theme
        ssh(c, 'uci set luci.main.mediaurlbase=/luci-static/maofan; uci commit luci')
        out, err = ssh(c, 'sh %s --base-url %s --no-enable 2>&1' % (installer, base), timeout=120)
        theme2, _ = ssh(c, 'uci get luci.main.mediaurlbase')
        record('--no-enable preserves current theme', '安装完成' in out and theme2 == '/luci-static/maofan',
               'theme=%s' % theme2)

        # 5. SHA256 tamper rejection
        ssh(c, 'cp %s/luci-theme-fanchm-maofan_1.0_all.ipk /tmp/fanchm-orig.ipk; '
               'printf "\\x00TAMPERED" >> %s/luci-theme-fanchm-maofan_1.0_all.ipk' % (WEB_DIR, WEB_DIR))
        out, err = ssh(c, 'sh %s --base-url %s 2>&1; echo RC=$?' % (installer, base), timeout=120)
        tamper_blocked = 'SHA256 校验失败' in out and 'RC=1' in out
        record('SHA256 tamper aborts install', tamper_blocked, out[-240:])
        ssh(c, 'mv /tmp/fanchm-orig.ipk %s/luci-theme-fanchm-maofan_1.0_all.ipk' % WEB_DIR)

        # 6. Unreachable source
        out, err = ssh(c, 'sh %s --base-url http://127.0.0.1:1 2>&1; echo RC=$?' % installer, timeout=120)
        record('unreachable source fails cleanly', '下载' in out and 'RC=1' in out, out[-220:])

        # 7. Uninstall restores MaoFan theme and removes files
        out, err = ssh(c, 'sh %s --uninstall 2>&1' % installer, timeout=60)
        theme3, _ = ssh(c, 'uci get luci.main.mediaurlbase')
        reg3, _ = ssh(c, 'uci -q get luci.themes.iKuai_Openwrt || true')
        left, _ = ssh(c, 'test -e /www/luci-static/fanchm-maofan/fanchm.css && echo LEFT || echo CLEAN')
        record('--uninstall restores theme + cleans files',
               '卸载完成' in out and theme3 == '/luci-static/maofan' and reg3 == '' and left == 'CLEAN',
               'theme=%s reg=%s files=%s' % (theme3, reg3, left))

        # 8. Final clean install (leave FanchmWrt style active for user preview)
        out, err = ssh(c, 'sh %s --base-url %s 2>&1' % (installer, base), timeout=120)
        theme4, _ = ssh(c, 'uci get luci.main.mediaurlbase')
        record('final FanchmWrt style active', '安装完成' in out and theme4 == '/luci-static/fanchm-maofan', theme4)

        ssh(c, 'rm -rf %s /tmp/fanchm-install.*' % WEB_DIR)
        passed = sum(1 for _, ok, _ in RESULTS if ok)
        print('\n=== SUMMARY: %d/%d PASSED ===' % (passed, len(RESULTS)))
        return 0 if passed == len(RESULTS) else 1
    finally:
        c.close()


if __name__ == '__main__':
    raise SystemExit(main())
