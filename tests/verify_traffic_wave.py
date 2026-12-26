#!/usr/bin/env python3
"""Verify real-time traffic waveform charts via real JS/CSS rendering over CDP.

Checks that WAN real-time traffic, online terminal status and the accumulated
traffic live wave all redraw with changing 3s rate samples, that legacy hourly
fallback still works, and that geometry stays within bounds.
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

import websocket

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IKUAI_JS = os.path.join(ROOT, 'package/luci-app-maofan-appfilter/files/www/luci-static/resources/view/maofan/ikuai.js')
IKUAI_CSS = os.path.join(ROOT, 'package/luci-app-maofan-appfilter/files/www/luci-static/resources/maofan/ikuai.css')
EDGE = r'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
if not os.path.exists(EDGE):
    EDGE = r'C:/Program Files/Microsoft/Edge/Application/msedge.exe'
PORT = 9243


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


def make_harness():
    src = open(IKUAI_JS, encoding='utf-8').read()
    css = open(IKUAI_CSS, encoding='utf-8').read()
    names = ['fmt_bytes', 'fmt_rate', 'svg_el', 'card', 'badge', 'line_chart',
             'rate_wave', 'bar_chart', 'legend', 'render_wan_traffic',
             'render_clients', 'render_accumulated']
    funcs = '\n'.join(extract_js_func(src, n) for n in names)
    html = """<!doctype html><html><head><meta charset="utf-8"><style>
    %CSS%
    body{padding:10px;background:var(--ik-bg);color:var(--ik-text)}
    .ikuai-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
    </style></head><body><div class="ikuai-home"><div id="root"></div></div><script>
    window.__ERR='';
    function E(tag, attrs, kids) {
      var el = document.createElement(tag);
      for (var k in attrs || {}) {
        if (k == 'class') el.className = attrs[k];
        else if (k == 'style') el.style.cssText = attrs[k];
        else if (k.slice(0,2) == 'on' || k == 'click') el.addEventListener('click', attrs[k]);
        else el.setAttribute(k, attrs[k]);
      }
      for (var i = 0; i < (kids || []).length; i++) {
        var c = kids[i];
        if (c == null) continue;
        el.appendChild(c instanceof Node ? c : document.createTextNode(String(c)));
      }
      return el;
    }
    var state = { range: '24h', data: {} };
    %FUNCS%
    function render(d, range) {
      state.range = range || '24h';
      state.data = d;
      var root = document.getElementById('root');
      root.innerHTML = '';
      root.appendChild(render_wan_traffic(d));
      root.appendChild(render_clients(d));
      root.appendChild(render_accumulated(d));
    }
    function probe() {
      var cards = document.querySelectorAll('#root .ikuai-card');
      var out = [];
      for (var i = 0; i < cards.length; i++) {
        var c = cards[i];
        var svgs = c.querySelectorAll('svg.ikuai-chart');
        var ds = [];
        for (var j = 0; j < svgs.length; j++) {
          var paths = svgs[j].querySelectorAll('path');
          var d = paths.length ? paths[paths.length - 1].getAttribute('d') : '';
          var r = svgs[j].getBoundingClientRect();
          ds.push({ d: d, h: r.height, w: r.width, overflow: svgs[j].scrollWidth > r.width + 1 });
        }
        out.push({
          title: (c.querySelector('.ikuai-card-title') || {}).textContent,
          text: c.textContent,
          charts: ds
        });
      }
      return { err: window.__ERR, cards: out };
    }
    </script></body></html>""".replace('%CSS%', css).replace('%FUNCS%', funcs)
    harness = os.path.join(tempfile.gettempdir(), '_traffic_wave_harness.html')
    open(harness, 'w', encoding='utf-8', newline='\n').write(html)
    return harness


def make_data(shift, with_samples=True):
    now = 1798310300 + shift * 3
    samples = []
    for i in range(40):
        t = now - (39 - i) * 3
        samples.append([t, 1200 + ((i * 397 + shift * 211) % 5200), 3000 + ((i * 733 + shift * 331) % 14000)])
    hourly = [[1000000, 2000000], [3000000, 4000000], [776000000 + shift * 30000, 821000000 + shift * 60000]]
    while len(hourly) < 24:
        hourly.append([0, 0])
    return {
        'traffic': {
            'hourly': hourly,
            'current_hour': 2,
            'latest_rate': {'time': now, 'rx': samples[-1][1], 'tx': samples[-1][2]},
            'samples': samples if with_samples else []
        },
        'kpi': {'connections': 120 + shift},
        'extras': {'proto_counts': {'tcp': 80, 'udp': 40}, 'wireless_bands': {'wired': 5, 'wireless': 2},
                   'daily': [[1000, 2000], [3000, 4000]], 'dates': ['2026-12-26', '2026-12-27']}
    }


def main():
    harness = make_harness()
    prof = os.path.join(os.path.dirname(ROOT), '.edge-cdp', 'traffic-wave-test')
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
        cid = 0
        def call(method, params=None):
            nonlocal cid
            cid += 1
            ws.send(json.dumps({'id': cid, 'method': method, 'params': params or {}}))
            while True:
                msg = json.loads(ws.recv())
                if msg.get('id') == cid:
                    if 'error' in msg:
                        raise RuntimeError(msg['error'])
                    return msg.get('result', {})
        call('Page.enable')
        call('Runtime.enable')
        call('Emulation.setDeviceMetricsOverride', {'width': 1200, 'height': 700, 'deviceScaleFactor': 1, 'mobile': False})
        call('Page.navigate', {'url': 'file:///' + harness.replace('\\', '/')})
        time.sleep(0.6)

        def eval_js(expr):
            r = call('Runtime.evaluate', {'expression': expr, 'returnByValue': True})
            if 'exceptionDetails' in r:
                raise RuntimeError(r['exceptionDetails'])
            return r['result'].get('value')

        eval_js('render(%s, "24h");' % json.dumps(make_data(0)))
        p0 = eval_js('probe()')
        eval_js('render(%s, "24h");' % json.dumps(make_data(1)))
        p1 = eval_js('probe()')

        ok = True
        if p0['err'] or p1['err']:
            print('FAIL js error:', p0['err'], p1['err'])
            ok = False
        print('  cards:', [c['title'] for c in p1['cards']])
        for idx, (a, b) in enumerate(zip(p0['cards'], p1['cards'])):
            changed = [x['d'] != y['d'] for x, y in zip(a['charts'], b['charts'])]
            overflow = any(x['overflow'] for x in b['charts'])
            print('  %-14s charts=%d changed=%s overflow=%s' % (b['title'], len(changed), changed, overflow))
            expect = ([True] if idx < 2 else [False, True])
            if changed != expect or overflow:
                ok = False
        print('  WAN foot unit:', '字节 / 秒' in p1['cards'][0]['text'])
        print('  clients badge:', '实时总流量波形' in p1['cards'][1]['text'])
        print('  acc live wave:', '实时速率' in p1['cards'][2]['text'])
        if not ('字节 / 秒' in p1['cards'][0]['text'] and '实时总流量波形' in p1['cards'][1]['text'] and '实时速率' in p1['cards'][2]['text']):
            ok = False

        # Fallback: no samples -> hourly-only, no crash; 7d tab -> no mini wave
        eval_js('render(%s, "24h");' % json.dumps(make_data(0, False)))
        fb = eval_js('probe()')
        fb_ok = (not fb['err'] and len(fb['cards'][0]['charts']) == 1
                 and len(fb['cards'][2]['charts']) == 1 and '字节 / 小时' in fb['cards'][0]['text'])
        print('  fallback hourly-only:', fb_ok)
        eval_js('render(%s, "7d");' % json.dumps(make_data(0)))
        d7 = eval_js('probe()')
        d7_ok = (not d7['err'] and len(d7['cards'][2]['charts']) == 1 and '实时速率' not in d7['cards'][2]['text'])
        print('  7d view unchanged:', d7_ok)
        ok = ok and fb_ok and d7_ok

        eval_js('render(%s, "24h");' % json.dumps(make_data(1)))
        shot = call('Page.captureScreenshot', {'format': 'png'})
        open(os.path.join(tempfile.gettempdir(), '_traffic_wave_preview.png'), 'wb').write(base64.b64decode(shot['data']))
        print('RESULT:', 'PASS' if ok else 'FAIL')
        return 0 if ok else 1
    finally:
        proc.terminate()


if __name__ == '__main__':
    sys.exit(main())
