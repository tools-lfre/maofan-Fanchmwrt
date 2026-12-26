#!/usr/bin/env python3
"""Verify wireless detection and router-type icon rendering.

1) Extracts real collect_wireless_capability() from appfilter.uc and runs it
   on the router against 7 simulated sysfs/proc/UCI scenarios via ucode.
2) Extracts real svg_el()/paint_device_icon() from ikuai.js, renders both
   variants in headless Edge over CDP, and asserts SVG structure, geometry
   and zero JS errors.
"""
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request

import paramiko
import websocket

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_UC = os.path.join(ROOT, 'package/luci-app-maofan-appfilter/files/usr/share/maofan/appfilter.uc')
IKUAI_JS = os.path.join(ROOT, 'package/luci-app-maofan-appfilter/files/www/luci-static/resources/view/maofan/ikuai.js')
EDGE = r'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
if not os.path.exists(EDGE):
    EDGE = r'C:/Program Files/Microsoft/Edge/Application/msedge.exe'
PORT = 9241
HOST = '172.16.20.89'
USER = 'root'
PASS = os.environ.get('ROUTER_PASS', 'sanTom9180')


def extract_uc_func(src, name):
    start = src.find('function %s(' % name)
    if start < 0:
        raise RuntimeError('missing ucode function: ' + name)
    depth = 0
    i = src.find('{', start)
    for j in range(i, len(src)):
        if src[j] == '{':
            depth += 1
        elif src[j] == '}':
            depth -= 1
            if depth == 0:
                return src[start:j + 1]
    raise RuntimeError('unbalanced braces: ' + name)


def extract_js_func(src, name):
    pat = re.compile(r'^function %s\(' % re.escape(name), re.M)
    m = pat.search(src)
    if not m:
        raise RuntimeError('missing js function: ' + name)
    depth = 0
    i = src.find('{', m.start())
    for j in range(i, len(src)):
        if src[j] == '{':
            depth += 1
        elif src[j] == '}':
            depth -= 1
            if depth == 0:
                return src[m.start():j + 1]
    raise RuntimeError('unbalanced braces: ' + name)


def verify_backend():
    uc = open(APP_UC, encoding='utf-8').read()
    func = extract_uc_func(uc, 'collect_wireless_capability')
    # Replace absolute probe paths with a sandboxed temp root on the device
    func = (func
            .replace("'/sys/class/ieee80211'", "'/tmp/ri/sys/class/ieee80211'")
            .replace("'/sys/class/net'", "'/tmp/ri/sys/class/net'")
            .replace("'/sys/class/net/*/wireless'", "'/tmp/ri/sys/class/net/*/wireless'")
            .replace("'/proc/net/wireless'", "'/tmp/ri/proc/net/wireless'")
            .replace("'/etc/config/wireless'", "'/tmp/ri/etc/config/wireless'"))
    script = ("import * as fs from 'fs';\n"
              "function read_file(path) { try { return fs.readfile(path); } catch (e) { return null; } }\n"
              + func + "\nprint(collect_wireless_capability() ? 'true' : 'false');\n")

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username=USER, password=PASS, timeout=10)
    try:
        ch = c.get_transport().open_session()
        ch.exec_command('cat > /tmp/ri-test.uc')
        ch.sendall(script.encode('utf-8'))
        ch.shutdown_write()
        ch.recv_exit_status()

        cases = [
            ('none', [], 'false'),
            ('ieee80211 phy', ['mkdir -p /tmp/ri/sys/class/ieee80211/phy0'], 'true'),
            ('wlan0 netdev', ['mkdir -p /tmp/ri/sys/class/net/wlan0'], 'true'),
            ('/sys/class/net/*/wireless', ['mkdir -p /tmp/ri/sys/class/net/eth0/wireless'], 'true'),
            ('/proc/net/wireless signal',
             ['mkdir -p /tmp/ri/proc/net; printf "Inter-| sta | Quality\\n wlan0: 0000 45. 35. 12. 0\\n" > /tmp/ri/proc/net/wireless'], 'true'),
            ('zero signal quality',
             ['mkdir -p /tmp/ri/proc/net; printf "Inter-| sta | Quality\\n wlan0: 0000 0. 0. 0. 0\\n" > /tmp/ri/proc/net/wireless'], 'false'),
            ('UCI wifi-device',
             ['mkdir -p /tmp/ri/etc/config; printf "config wifi-device radio0\\n\\toption disabled 1\\n" > /tmp/ri/etc/config/wireless'], 'true'),
        ]
        results = []
        for name, setup, expected in cases:
            cmd = 'rm -rf /tmp/ri; mkdir -p /tmp/ri; ' + ('; '.join(setup) + '; ' if setup else '') + 'ucode /tmp/ri-test.uc'
            _, out, err = c.exec_command(cmd, timeout=15)
            got = out.read().decode('utf-8', 'replace').strip()
            errs = err.read().decode('utf-8', 'replace').strip()
            ok = got == expected and not errs
            results.append((name, got, expected, ok, errs))
            print('  ucode %-28s -> %-5s (expect %-5s) %s' % (name, got, expected, 'OK' if ok else 'FAIL ' + errs))

        # Real dashboard payload on the device
        _, out, _ = c.exec_command('ubus call maofan-appfilter dashboard', timeout=20)
        payload = json.loads(out.read().decode('utf-8', 'replace'))
        hw = payload.get('system', {}).get('has_wireless')
        print('  device dashboard has_wireless =', hw, '(x86/64 expected False)')
        ok_real = (hw is False)
        print('  %s backend scenarios' % ('PASS' if all(r[3] for r in results) and ok_real else 'FAIL'))
        return all(r[3] for r in results) and ok_real
    finally:
        _, _, _ = c.exec_command('rm -rf /tmp/ri /tmp/ri-test.uc', timeout=10)
        c.close()


def verify_frontend():
    src = open(IKUAI_JS, encoding='utf-8').read()
    funcs = extract_js_func(src, 'svg_el') + '\n' + extract_js_func(src, 'paint_device_icon')
    html = """<!doctype html><html><head><meta charset="utf-8"><style>
    body{background:#1b2230;--ik-blue:#3b8bf0;--ik-green:#26c281;margin:0;padding:12px}
    .ikuai-device-svg{width:54px;height:38px;display:block}
    </style></head><body>
    <svg viewBox="0 0 64 44" class="ikuai-device-svg" id="w"></svg>
    <svg viewBox="0 0 64 44" class="ikuai-device-svg" id="c"></svg>
    <script>window.__ERR='';
    %FUNCS%
    try {
      paint_device_icon(document.getElementById('w'), true);
      paint_device_icon(document.getElementById('c'), false);
    } catch(e) { window.__ERR = String(e); }
    </script></body></html>""".replace('%FUNCS%', funcs)
    harness = os.path.join(tempfile.gettempdir(), '_router_icon_harness.html')
    open(harness, 'w', encoding='utf-8', newline='\n').write(html)

    prof = os.path.join(os.path.dirname(ROOT), '.edge-cdp', 'router-icon-test')
    os.makedirs(prof, exist_ok=True)
    proc = subprocess.Popen([
        EDGE, '--headless=new', '--disable-gpu', '--no-sandbox',
        '--allow-file-access-from-files', '--disable-features=Translate',
        '--user-data-dir=' + prof, '--remote-debugging-port=' + str(PORT),
        'about:blank'
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        pages = None
        for _ in range(40):
            try:
                pages = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json' % PORT, timeout=2))
                break
            except Exception:
                time.sleep(0.2)
        if not pages:
            raise RuntimeError('devtools not ready')
        ws = websocket.create_connection([p['webSocketDebuggerUrl'] for p in pages if p['type'] == 'page'][0], timeout=20)
        state = {'cid': 0}
        def call(method, params=None):
            state['cid'] += 1
            cid = state['cid']
            ws.send(json.dumps({'id': cid, 'method': method, 'params': params or {}}))
            while True:
                msg = json.loads(ws.recv())
                if msg.get('id') == cid:
                    if 'error' in msg:
                        raise RuntimeError(msg['error'])
                    return msg.get('result', {})
        call('Page.enable')
        call('Runtime.enable')
        call('Emulation.setDeviceMetricsOverride', {'width': 300, 'height': 130, 'deviceScaleFactor': 2, 'mobile': False})
        call('Page.navigate', {'url': 'file:///' + harness.replace('\\', '/')})
        time.sleep(0.6)
        expr = '''(function(){
          function info(id){
            var s=document.getElementById(id);
            var r=s.getBoundingClientRect();
            return {
              cls: s.getAttribute('class'),
              title: (s.querySelector('title')||{}).textContent,
              paths: s.querySelectorAll('path').length,
              rects: s.querySelectorAll('rect').length,
              circles: s.querySelectorAll('circle').length,
              hasGrad: !!s.querySelector('linearGradient'),
              fill: s.querySelector('rect[x="8"]') ? s.querySelector('rect[x="8"]').getAttribute('fill') : '',
              w: r.width, h: r.height, overflow: s.scrollWidth > r.width + 1 || s.scrollHeight > r.height + 1
            };
          }
          return {err: window.__ERR, w: info('w'), c: info('c')};
        })()'''
        res = call('Runtime.evaluate', {'expression': expr, 'returnByValue': True})['result']['value']
        shot = call('Page.captureScreenshot', {'format': 'png'})
        open(os.path.join(tempfile.gettempdir(), '_router_icon_preview.png'), 'wb').write(base64.b64decode(shot['data']))
        print('  frontend result:', json.dumps(res, ensure_ascii=False))
        ok = (res['err'] == ''
              and 'is-wireless' in res['w']['cls'] and '无线路由器' in res['w']['title']
              and res['w']['hasGrad'] and res['w']['paths'] >= 5
              and 'is-wired' in res['c']['cls'] and '有线路由器' in res['c']['title']
              and res['c']['hasGrad'] and res['c']['rects'] >= 5
              and not res['w']['overflow'] and not res['c']['overflow']
              and res['w']['w'] == 54 and res['c']['h'] == 38)
        print('  %s frontend rendering' % ('PASS' if ok else 'FAIL'))
        return ok
    finally:
        proc.terminate()


if __name__ == '__main__':
    a = verify_backend()
    b = verify_frontend()
    print('RESULT:', 'PASS' if (a and b) else 'FAIL')
    sys.exit(0 if (a and b) else 1)
