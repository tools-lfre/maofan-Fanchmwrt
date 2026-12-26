#!/usr/bin/env python3
"""Verify iKuai 4.0 homepage annotations and bottom-left settings gear over CDP."""
import argparse
import base64
import json
import re
import sys
import time
import urllib.request

import websocket

RESULTS = []


def record(name, ok, detail=''):
    RESULTS.append((name, bool(ok), detail))
    print('[%s] %s%s' % ('PASS' if ok else 'FAIL', name, (' — ' + detail) if detail else ''))


class CDP:
    def __init__(self, port=9222):
        targets = json.loads(urllib.request.urlopen('http://127.0.0.1:%d/json' % port, timeout=5).read())
        page = next((t for t in targets if t.get('type') == 'page'), None)
        if not page:
            raise RuntimeError('no CDP page target')
        self.ws = websocket.create_connection(page['webSocketDebuggerUrl'], timeout=20)
        self.seq = 0

    def call(self, method, params=None):
        self.seq += 1
        mid = self.seq
        self.ws.send(json.dumps({'id': mid, 'method': method, 'params': params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get('id') == mid:
                if 'error' in msg:
                    raise RuntimeError('%s: %s' % (method, msg['error']))
                return msg.get('result', {})

    def eval(self, expr, await_promise=True):
        r = self.call('Runtime.evaluate', {
            'expression': expr,
            'returnByValue': True,
            'awaitPromise': await_promise,
        })
        if 'exceptionDetails' in r:
            raise RuntimeError(str(r['exceptionDetails'])[:400])
        return r.get('result', {}).get('value')

    def goto(self, url):
        self.call('Page.navigate', {'url': url})
        time.sleep(0.4)

    def wait(self, expr, timeout=12):
        end = time.time() + timeout
        while time.time() < end:
            if self.eval(expr):
                return True
            time.sleep(0.25)
        return False

    def screenshot(self, path):
        data = self.call('Page.captureScreenshot', {'format': 'png', 'captureBeyondViewport': True})['data']
        with open(path, 'wb') as f:
            f.write(base64.b64decode(data))

    def close(self):
        self.ws.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='172.16.20.89')
    ap.add_argument('--user', default='root')
    ap.add_argument('--password', default='password')
    ap.add_argument('--port', type=int, default=9222)
    ap.add_argument('--screenshot', default='')
    args = ap.parse_args()

    cdp = CDP(args.port)
    cdp.call('Page.enable')
    cdp.call('Runtime.enable')
    cdp.call('Network.enable')
    cdp.call('Network.setCacheDisabled', {'cacheDisabled': True})
    cdp.call('Emulation.setDeviceMetricsOverride', {
        'width': 1440, 'height': 900, 'deviceScaleFactor': 1, 'mobile': False
    })
    base = 'http://%s' % args.host
    cdp.call('Network.clearBrowserCookies')
    cdp.goto(base + '/cgi-bin/luci/')
    cdp.wait("!!document.querySelector('input[name=\"maofan_captcha\"]')")
    login_info = cdp.eval("""(function(){
        var u = document.querySelector('input[name="luci_username"]');
        var q = document.getElementById('mf-captcha-btn');
        var t = document.querySelector('input[name="maofan_captcha_token"]');
        return { userValue: u ? u.value : null, autocomplete: u ? u.getAttribute('autocomplete') : null,
                 question: q ? q.textContent.trim() : '', token: t ? t.value : '' };
    })()""")
    record('login form does not prefill root',
           login_info['userValue'] == '' and login_info['autocomplete'] == 'off',
           json.dumps(login_info, ensure_ascii=False))
    nums = [int(x) for x in re.findall(r'\d+', login_info['question'])]
    record('login captcha challenge shown',
           bool(login_info['token']) and len(nums) >= 2 and '+' in login_info['question'],
           login_info['question'])
    answer = str(sum(nums)) if len(nums) >= 2 else ''
    cdp.eval("""
        (function(){
            var f = document.querySelector('form');
            if (!f) return;
            var u = f.querySelector('input[name="luci_username"]');
            var p = f.querySelector('input[name="luci_password"]');
            var c = f.querySelector('input[name="maofan_captcha"]');
            if (u && p && c) { u.value = %s; p.value = %s; c.value = %s; f.submit(); }
        })()
    """ % (json.dumps(args.user), json.dumps(args.password), json.dumps(answer)))
    time.sleep(1.0)

    # Pin the expected brand so the prefill assertion is deterministic
    cdp.eval("""
        L.require('rpc').then(function(rpc){
            var fn = rpc.declare({ object: 'maofan', method: 'settings_save',
                params: ['wan','nav_layout','temp_layout','brand_title','wallpaper_mode','update_check'], expect: {} });
            return fn('auto', 'side', 'grid', '极速互联-CPE', 'bing', false);
        })
    """)
    time.sleep(0.8)

    cdp.goto(base + '/cgi-bin/luci/admin/dashboard')
    record('home view renders', cdp.wait("!!document.querySelector('.ikuai-home .ikuai-card')"))

    info = cdp.eval("""
        (function(){
            var cards = Array.from(document.querySelectorAll('.ikuai-home .ikuai-card'));
            var titles = cards.map(function(c){ return c.querySelector('.ikuai-card-title')?.textContent || ''; });
            var appBlocks = document.querySelector('.ikuai-app-blocks');
            var appTitles = appBlocks ? Array.from(appBlocks.querySelectorAll('.fcm-card-title > span:first-child')).map(function(t){ return t.textContent.trim(); }) : [];
            var pair = document.querySelector('.ikuai-app-pair');
            var pairCards = pair ? Array.from(pair.querySelectorAll(':scope > .fcm-card')) : [];
            var pairGeom = pairCards.length === 2 ? (function(){
                var a = pairCards[0].getBoundingClientRect(), b = pairCards[1].getBoundingClientRect();
                return { leftRight: Math.round(a.right), rightLeft: Math.round(b.left),
                         heightDiff: Math.round(Math.abs(a.height - b.height)),
                         width: Math.round(a.width), blocksWidth: Math.round(pair.getBoundingClientRect().width) };
            })() : null;
            var grid2 = document.querySelector('.ikuai-grid.ik-2');
            var row2Right = grid2 ? grid2.children[1]?.textContent || '' : '';
            function width(sel){ var e=document.querySelector(sel); return e ? Math.round(e.getBoundingClientRect().width) : 0; }
            var foot = document.querySelector('.ikuai-foot')?.textContent || '';
            var chartFoot = document.querySelector('.ikuai-chart-foot');
            var moreLinks = Array.from(document.querySelectorAll('.ikuai-home .ikuai-more')).map(function(a){
                return [a.textContent.trim(), a.getAttribute('href')];
            });
            return {
                titles: titles,
                brandName: document.querySelector('.mf-brand-name')?.textContent.trim() || '',
                brandIconCount: document.querySelectorAll('.mf-brand-pill, .mf-brand-mark').length,
                widths: [width('.ikuai-topbar'), width('.ikuai-grid.ik-3'), width('.ikuai-grid.ik-2'), width('.ikuai-app-blocks'), width('.ikuai-foot')],
                chartFoot: chartFoot ? { text: chartFoot.textContent.trim(), font: parseFloat(getComputedStyle(chartFoot).fontSize), bold: chartFoot.querySelectorAll('b').length } : null,
                moreLinks: moreLinks,
                foot: foot,
                appLogos: document.querySelectorAll('.ikuai-app-blocks .fcm-app-logo svg').length,
                appsWrap: getComputedStyle(document.querySelector('.ikuai-app-blocks .fcm-apps') || document.body).flexWrap,
                appRows: document.querySelectorAll('.ikuai-app-blocks .fcm-table tbody tr').length,
                userRows: document.querySelectorAll('.ikuai-app-blocks .fcm-top-row').length,
                appTitles: appTitles,
                pairGeom: pairGeom,
                row2Right: row2Right,
                topStats: document.querySelector('.ikuai-top-stats')?.textContent || '',
                freqRows: document.querySelectorAll('.ikuai-app-blocks .fcm-freq-row').length,
                score: document.querySelectorAll('.ikuai-overview .ikuai-score').length,
                events: document.querySelector('.ikuai-overview-events')?.textContent || '',
                stats: Array.from(document.querySelectorAll('.ikuai-client-stats > div')).map(function(d){ return d.textContent.trim(); }),
                overviewGeom: (function(){
                    var a = document.querySelector('.ikuai-overview-info')?.getBoundingClientRect();
                    var b = document.querySelector('.ikuai-overview-events')?.getBoundingClientRect();
                    if (!a || !b) return { overlap: 999, childOverflow: 999, stacked: false, eventsCols: 0, sysBtn: true };
                    var infoKids = Array.from(document.querySelectorAll('.ikuai-overview-info > *'));
                    var eventKids = Array.from(document.querySelectorAll('.ikuai-overview-events > *'));
                    var nested = Array.from(document.querySelectorAll('.ikuai-device-name, .ikuai-device-sub'));
                    var childOverflow = Math.max.apply(null, [0]
                        .concat(infoKids.map(function(k){
                            var r = k.getBoundingClientRect();
                            return Math.max(0, r.left - a.left, r.right - a.right);
                        }))
                        .concat(eventKids.map(function(k){
                            var r = k.getBoundingClientRect();
                            return Math.max(0, b.left - r.left, r.right - b.right);
                        }))
                        .concat(nested.map(function(k){ return Math.max(0, k.getBoundingClientRect().right - a.right); })));
                    return {
                        overlap: Math.max(0, a.bottom - b.top),
                        childOverflow: childOverflow,
                        stacked: b.top >= a.bottom - 1,
                        eventsCols: document.querySelectorAll('.ikuai-overview-events > .ikuai-event-item').length,
                        sysBtn: !!document.querySelector('.ikuai-overview-events .ikuai-btn')
                    };
                })(),
                topSub: document.querySelector('.ikuai-top-title small')?.textContent || '',
                topActions: Array.from(document.querySelectorAll('.ikuai-top-actions a, .ikuai-top-actions button')).map(function(x){ return x.textContent.trim(); }),
                topGeom: (function(){
                    var bar = document.querySelector('.ikuai-topbar')?.getBoundingClientRect();
                    var st = document.querySelector('.ikuai-top-stats')?.getBoundingClientRect();
                    var ac = document.querySelector('.ikuai-top-actions')?.getBoundingClientRect();
                    if (!bar || !st || !ac) return null;
                    return { statsRight: Math.round(st.right), actionsLeft: Math.round(ac.left), barRight: Math.round(bar.right) };
                })(),
                deviceName: document.querySelector('.ikuai-device-name')?.textContent.trim() || '',
                quickItems: Array.from(document.querySelectorAll('.ikuai-quick-item')).map(function(x){ return x.textContent.trim(); }),
                wanText: (function(){
                    var c = cards.find(function(c){ return c.querySelector('.ikuai-card-title')?.textContent === 'WAN 信息'; });
                    return c ? c.textContent : '';
                })(),
                wirelessText: (function(){
                    var c = cards.find(function(c){ return c.querySelector('.ikuai-card-title')?.textContent === '终端状态'; });
                    return c ? c.textContent : '';
                })(),
                overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                cssLoaded: !!document.querySelector('link[href*="maofan/ikuai.css"]'),
                fcmCssLoaded: !!document.querySelector('link[href*="maofan/appfilter.css"]'),
                gear: !!document.getElementById('mf-settings-trigger')
            };
        })()
    """)
    record('CSS ikuai.css loaded', info['cssLoaded'])
    record('CSS appfilter.css loaded', info['fcmCssLoaded'])
    record('no health score ring', info['score'] == 0, 'score_nodes=%d' % info['score'])
    record('recent login + boot shown',
           '最近登录成功' in info['events'] and '最近断电' in info['events'],
           info['events'].replace('\n', ' ')[:120])
    record('recent login shows real timestamp',
           '暂无登录记录' not in info['events'] and bool(re.search(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}', info['events'])),
           info['events'].replace('\n', ' ')[:120])
    record('accumulated traffic in row2 right, no resources card',
           '累计流量' in info['row2Right'] and '24小时' in info['row2Right']
           and '系统资源' not in info['titles'] and 'WAN 链路质量' not in info['titles'],
           ','.join(info['titles']))
    record('backup card removed', '备份管理' not in info['titles'], ','.join(info['titles']))
    record('client stats order matches design',
           all(x in s for x, s in zip(['当前连接总数', 'TCP 连接', 'UDP 连接', '有线终端', '无线终端'], info['stats'])),
           ' | '.join(info['stats']))
    record('no horizontal overflow', info['overflow'] <= 0, 'overflow=%dpx' % info['overflow'])
    record('overview events stacked below fields with no button',
           info['overviewGeom']['stacked'] and info['overviewGeom']['overlap'] <= 0
           and info['overviewGeom']['childOverflow'] <= 0
           and info['overviewGeom']['eventsCols'] == 2 and not info['overviewGeom']['sysBtn'],
           json.dumps(info['overviewGeom']))

    # Round 2 annotations
    record('topbar subtitle removed', info['topSub'] == '', 'sub=%r' % info['topSub'])
    record('topbar dashboard button removed', info['topActions'] == ['刷新'], ','.join(info['topActions']))
    g = info['topGeom'] or {}
    record('topbar stats right-aligned near actions',
           bool(g) and abs(g.get('statsRight', -999) - g.get('actionsLeft', 999)) <= 20
           and g.get('barRight', 0) - g.get('actionsLeft', 0) <= 120,
           json.dumps(g, ensure_ascii=False))
    record('hardware model short shown',
           info['deviceName'] != '' and info['deviceName'] != 'OpenWrt 路由器', info['deviceName'])
    record('topbar shows NPU hardware acceleration',
           'NPU 硬件加速' in info['topStats'], info['topStats'])
    record('quick links card removed', len(info['quickItems']) == 0 and '快捷入口' not in info['titles'],
           ','.join(info['titles']))
    record('FanchmWrt app blocks follow design order',
           ['APP 实时分布', '用户流量 Top10', '设备流量 Top10', '正在访问', '频繁访问应用', '频繁访问域名 / 应用'] == info['appTitles']
           and not any('TOP 20' in t for t in info['titles'])
           and info['freqRows'] >= 1,
           ','.join(info['appTitles']))
    pg = info['pairGeom'] or {}
    record('bottom pair side-by-side and equal height',
           bool(pg) and pg['leftRight'] <= pg['rightLeft'] and pg['heightDiff'] <= 2
           and 0 < pg['width'] < pg['blocksWidth'] * 0.6,
           json.dumps(pg, ensure_ascii=False))
    record('WAN shows exit IP and ISP logo',
           '出口宽带 IP' in info['wanText'] and 'ISP' in info['wanText'],
           info['wanText'].replace('\n', ' ')[:120])
    record('terminal status card replaces AP health',
           '终端状态' in info['titles'] and '无线终端状态' not in info['titles'] and 'WLAN 健康度' not in info['titles']
           and '有线用户' in info['wirelessText'] and '2.4G 用户' in info['wirelessText']
           and '5G 用户' in info['wirelessText'] and 'AP' not in info['wirelessText'],
           info['wirelessText'].replace('\n', ' ')[:120])

    # Round 3 annotation checks
    record('brand wordmark only, default 极速互联-CPE',
           info['brandName'] == '极速互联-CPE' and info['brandIconCount'] == 0,
           'brand=%r icons=%d' % (info['brandName'], info['brandIconCount']))
    cf = info['chartFoot'] or {}
    record('chart foot larger with bold live values',
           cf.get('font', 0) >= 12 and cf.get('bold', 0) == 2 and '实时下行' in cf.get('text', ''),
           json.dumps(cf, ensure_ascii=False))
    aligned_1440 = 0 < max(info['widths']) and max(info['widths']) - min(info['widths']) <= 2
    cdp.call('Emulation.setDeviceMetricsOverride', {
        'width': 1920, 'height': 900, 'deviceScaleFactor': 1, 'mobile': False
    })
    time.sleep(0.5)
    widths_1920 = cdp.eval("""
        ['.ikuai-topbar','.ikuai-grid.ik-3','.ikuai-grid.ik-2','.ikuai-app-blocks','.ikuai-foot']
            .map(function(s){ var e=document.querySelector(s); return e ? Math.round(e.getBoundingClientRect().width) : 0; })
    """)
    cdp.call('Emulation.setDeviceMetricsOverride', {
        'width': 1440, 'height': 900, 'deviceScaleFactor': 1, 'mobile': False
    })
    time.sleep(0.3)
    record('all home blocks fluid and aligned',
           aligned_1440 and len(widths_1920) == 5 and min(widths_1920) > max(info['widths']) + 200
           and max(widths_1920) - min(widths_1920) <= 2,
           '1440=%s 1920=%s' % (json.dumps(info['widths']), json.dumps(widths_1920)))
    record('physical ports panel shows iKuai style',
           cdp.eval("""(function(){
                var t=document.querySelector('.ikuai-port-title');
                var items=document.querySelectorAll('.ikuai-port-strip .ikuai-port-item');
                return !!t && /物理接口/.test(t.textContent) && /已连接 \\d+\\/\\d+/.test(t.textContent)
                    && items.length >= 1 && !!document.querySelector('.ikuai-port-legend');
           })()"""),
           cdp.eval("document.querySelector('.ikuai-port-title')?.textContent.trim() || ''"))
    ov = cdp.eval("""(function(){
        var kvs = Array.from(document.querySelectorAll('.ikuai-overview-info .ikuai-kv'));
        var labels = kvs.map(function(k){ return k.querySelector('span')?.textContent.trim() || ''; });
        var clipped = Array.from(document.querySelectorAll('.ikuai-overview-info .ikuai-kv b, .ikuai-device-name, .ikuai-device-sub'))
            .filter(function(e){ return e.scrollWidth > e.clientWidth + 1; }).length;
        var lbl = parseFloat(getComputedStyle(document.querySelector('.ikuai-event-row span')).fontSize);
        var val = parseFloat(getComputedStyle(document.querySelector('.ikuai-event-row b')).fontSize);
        var sub = parseFloat(getComputedStyle(document.querySelector('.ikuai-event-sub')).fontSize);
        return { labels: labels, clipped: clipped, fonts: [lbl, val, sub] };
    })()""")
    record('overview shows target/kernel/arch with no truncation',
           all(x in ov['labels'] for x in ('目标平台', '固件版本', '内核版本', '架构')) and ov['clipped'] == 0,
           json.dumps(ov, ensure_ascii=False))
    record('event labels and reboot ago enlarged',
           ov['fonts'][0] >= 12 and ov['fonts'][1] >= 13 and ov['fonts'][2] >= 12,
           json.dumps(ov['fonts']))
    nat_info = cdp.eval("""(function(){
        var pill=document.querySelector('.ikuai-nat-pill');
        var meta=document.querySelector('.ikuai-nat-meta');
        var btn=document.querySelector('.ikuai-nat-btn.primary');
        var inWan=!!(document.querySelector('.ikuai-wan') && document.querySelector('.ikuai-wan').contains(pill));
        var card = document.querySelector('.ikuai-nat');
        return { text: pill?.textContent.trim() || '', cls: pill?.className || '',
                 meta: meta?.textContent.trim() || '', btn: btn?.textContent.trim() || '', inWan: inWan,
                 height: card ? Math.round(card.getBoundingClientRect().height) : 999 };
    })()""")
    record('NAT type panel in WAN card with auto result and manual button',
           nat_info['inWan'] and bool(nat_info['text']) and '测 NAT' in nat_info['btn'] and ' · ' in nat_info['meta'],
           json.dumps(nat_info, ensure_ascii=False))
    record('NAT type panel compact height', nat_info['height'] <= 85, 'height=%dpx' % nat_info['height'])
    cdp.eval("document.querySelector('.ikuai-nat-btn.primary')?.click()")
    time.sleep(0.5)
    nat_running = cdp.eval("!!document.querySelector('.ikuai-nat-pill.testing')")
    nat_done = cdp.wait("document.querySelector('.ikuai-nat-pill') && !/检测中/.test(document.querySelector('.ikuai-nat-pill').textContent)", timeout=25)
    record('manual NAT test runs and restores result', nat_running and nat_done,
           'running=%s done=%s result=%s' % (nat_running, nat_done, cdp.eval("document.querySelector('.ikuai-nat-pill')?.textContent.trim() || ''")))
    links = info['moreLinks']
    appfilter_links = [x for x in links if 'maofan_appfilter' in (x[1] or '')]
    client_links = [x for x in links if 'appfilter/user_list' in (x[1] or '')]
    record('terminal status links to online clients',
           len(client_links) >= 1 and any(x[0] == '查看更多>' for x in client_links),
           json.dumps(client_links, ensure_ascii=False))
    record('app analysis cards link to behavior management',
           len(appfilter_links) >= 5 and all(x[0] == '查看更多>' for x in appfilter_links),
           json.dumps(appfilter_links, ensure_ascii=False))
    record('Top10 rows capped at 10',
           info['userRows'] <= 10 and info['appRows'] <= 10,
           'userRows=%d appRows=%d' % (info['userRows'], info['appRows']))
    record('active apps wrap and show brand logos',
           info['appsWrap'] == 'wrap' and info['appLogos'] >= 1,
           'wrap=%s logos=%d' % (info['appsWrap'], info['appLogos']))
    record('auto refresh set to 3 seconds with live timestamp',
           '自动刷新：3 秒' in info['foot'] and re.search(r'最近更新 \d{2}:\d{2}:\d{2}', info['foot']) is not None,
           info['foot'])
    foot1 = cdp.eval("document.querySelector('.ikuai-foot').textContent")
    time.sleep(3.6)
    foot2 = cdp.eval("document.querySelector('.ikuai-foot').textContent")
    record('3s poll actually re-renders the page', foot1 != foot2,
           '%s -> %s' % (foot1[-8:], foot2[-8:]))

    # Gear click -> settings modal
    cdp.eval("document.getElementById('mf-settings-trigger').click()")
    record('gear opens settings modal', cdp.wait("!!document.querySelector('.mf-settings-backdrop.is-open')"))
    cdp.wait("document.querySelector('.mf-settings-backdrop input[type=text]')?.value === '极速互联-CPE'", timeout=6)
    modal = cdp.eval("""
        (function(){
            var b = document.querySelector('.mf-settings-backdrop');
            return {
                brand: b.querySelector('input[type=text]').value,
                nav: b.querySelectorAll('select')[0].value,
                mode: b.querySelectorAll('select')[1].value,
                hash: location.hash
            };
        })()
    """)
    record('settings modal prefilled from UCI', modal['brand'] == '极速互联-CPE' and modal['nav'] == 'side',
           json.dumps(modal, ensure_ascii=False))
    cdp.eval("document.querySelector('.mf-settings-close').click()")
    record('settings modal closes', cdp.eval("!document.querySelector('.mf-settings-backdrop.is-open')"))

    # Hash #settings deep link
    cdp.goto(base + '/cgi-bin/luci/admin/dashboard#settings')
    record('#settings opens modal', cdp.wait("!!document.querySelector('.mf-settings-backdrop.is-open')"))
    cdp.eval("document.querySelector('.mf-settings-close').click()")

    # Full render + event + persistence check: save brand via modal, then restore
    try:
        for val in ('极速互联-CPE测试', '极速互联-CPE'):
            cdp.eval("document.getElementById('mf-settings-trigger').click()")
            cdp.wait("!!document.querySelector('.mf-settings-backdrop.is-open')", 8)
            cdp.eval("(function(){var i=document.querySelector('.mf-settings-backdrop input[type=text]');i.value=%s;document.querySelector('.mf-settings-btn.primary').click();})()" % json.dumps(val))
            time.sleep(2.5)
            got = cdp.eval("document.querySelector('.mf-brand-name')?.textContent.trim()")
            record('settings save brand -> ' + val, got == val, 'rendered=%s' % got)
    finally:
        if cdp.eval("document.querySelector('.mf-brand-name')?.textContent.trim()") != '极速互联-CPE':
            cdp.eval("""
                L.require('rpc').then(function(rpc){
                    var fn = rpc.declare({ object: 'maofan', method: 'settings_save',
                        params: ['wan','nav_layout','temp_layout','brand_title','wallpaper_mode','update_check'], expect: {} });
                    return fn('auto', 'side', 'grid', '极速互联-CPE', 'bing', false);
                }).then(function(){ location.reload(); });
            """)
            time.sleep(2.5)

    # Second view also responds to gear
    cdp.goto(base + '/cgi-bin/luci/admin/network/maofan_appfilter')
    record('appfilter view renders', cdp.wait("!!document.querySelector('.fcm-dash .fcm-freq-row')"))
    record('appfilter view uses shared widgets',
           cdp.eval("!!document.querySelector('.fcm-dash .fcm-donut') && !!document.querySelector('.fcm-dash .fcm-table')"))
    cdp.eval("document.getElementById('mf-settings-trigger').click()")
    record('gear works on appfilter view', cdp.wait("!!document.querySelector('.mf-settings-backdrop.is-open')"))
    cdp.eval("document.querySelector('.mf-settings-close').click()")

    if args.screenshot:
        cdp.goto(base + '/cgi-bin/luci/admin/dashboard')
        cdp.wait("!!document.querySelector('.ikuai-home .ikuai-card')")
        time.sleep(0.6)
        cdp.screenshot(args.screenshot)

    cdp.close()
    failed = [r for r in RESULTS if not r[1]]
    print('\nSUMMARY: %d/%d passed' % (len(RESULTS) - len(failed), len(RESULTS)))
    if failed:
        print('FAILED:', ', '.join(r[0] for r in failed))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
