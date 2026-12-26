#!/usr/bin/env python3
"""Render + caching verification for color favicon-only resolution.

Loads the real appfilter-widgets.js / appfilter.css in
headless Edge over CDP with a deterministic Image() stub, and asserts live
favicon priority, zero built-in/monogram fallback, per-host caching across 3s-style
re-renders, geometry and no horizontal overflow.
"""

import base64
import json
import os
import subprocess
import sys
import time
import urllib.request

import websocket

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, 'package/luci-app-maofan-appfilter/files/www/luci-static/resources/maofan')
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
PORT = 9334

ALLOW = ('unlisted.example.org', 'cdn.newsite.co.uk', 'www.bilibili.com')

APPS = [
    {'app': '哔哩哔哩', 'domain': 'www.bilibili.com', 'class': '视频', 'count': 5},
    {'app': 'unlisted.example.org', 'domain': 'unlisted.example.org', 'class': '', 'count': 3},
    {'app': 'cdn.newsite.co.uk', 'domain': 'cdn.newsite.co.uk', 'class': '', 'count': 2},
    {'app': 'noicon.example.net', 'domain': 'noicon.example.net', 'class': '', 'count': 1},
    {'app': 'stress9.example.com', 'domain': 'stress9.example.com', 'class': '', 'count': 1},
    {'app': '京东', 'class': '购物', 'count': 4},
]

HTML = """<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="FILE_URL/appfilter.css">
<style>body{margin:0;padding:16px;background:#121419;color:#e5e7eb;font-family:sans-serif}#host{width:920px}</style>
</head><body><div id="host"></div><script>
window.L = { resource: function(p){ return 'FILE_URL/' + p.replace(/^maofan\\//, ''); } };
window.baseclass = { extend: function(o){ return o; } };
window.__FAV_REQ = [];
var ALLOW = %ALLOW%;
window.Image = function(){
  this.naturalWidth = 0; this.naturalHeight = 0;
  this.onload = null; this.onerror = null;
  Object.defineProperty(this, 'src', { set: function(v){
    window.__FAV_REQ.push(v);
    var self = this;
    setTimeout(function(){
      if (ALLOW.indexOf(v) >= 0) {
        self.naturalWidth = 16; self.naturalHeight = 16;
        if (self.onload) self.onload();
      } else if (self.onerror) self.onerror();
    }, 2);
  }});
};
function E(tag, attrs, children){
  var el = document.createElement(tag);
  attrs = attrs || {};
  for (var k in attrs) {
    if (k === 'style') el.setAttribute('style', attrs[k]);
    else if (k === 'class') el.className = attrs[k];
    else el.setAttribute(k, attrs[k]);
  }
  (children || []).forEach(function(c){
    if (c == null || c === '') return;
    if (typeof c === 'string') el.appendChild(document.createTextNode(c));
    else el.appendChild(c);
  });
  return el;
}
</script><script>
var W = null;
try {
  var src = %WIDGETS_SRC%;
  src = src.replace("'require baseclass';", '');
  src = src.replace('return baseclass.extend({', 'window.__W = ({');
  src = src.replace(/\\}\\);\\s*$/, '});');
  (new Function(src))();
  W = window.__W;
} catch (e) { window.__ERR = String(e); }
var apps = %APPS%;
window.__RENDER = function(){
  var host = document.getElementById('host');
  host.textContent = '';
  host.appendChild(W.app_row(apps));
};
if (W && !window.__ERR) window.__RENDER();
</script></body></html>"""


def main():
    widgets_src = open(os.path.join(RES, 'appfilter-widgets.js'), encoding='utf-8').read()
    html = (HTML
            .replace('FILE_URL', 'file:///' + RES.replace('\\', '/'))
            .replace('%ALLOW%', json.dumps(['https://favicon.im/' + h for h in ALLOW]))
            .replace('%WIDGETS_SRC%', json.dumps(widgets_src))
            .replace('%APPS%', json.dumps(APPS, ensure_ascii=False)))
    harness = os.path.join(ROOT, 'tests', '_favicon_harness.html')
    open(harness, 'w', encoding='utf-8', newline='\n').write(html)

    prof = os.path.join(os.path.dirname(ROOT), '.edge-cdp', 'favicon-test')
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
        ws_url = [p['webSocketDebuggerUrl'] for p in pages if p['type'] == 'page'][0]
        ws = websocket.create_connection(ws_url, timeout=20)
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
        call('Page.navigate', {'url': 'file:///' + harness.replace('\\', '/')})
        time.sleep(1.0)
        expr = '''(function(){
          var items = Array.prototype.slice.call(document.querySelectorAll('.fcm-app-item'));
          return {
            err: window.__ERR || '',
            req: window.__FAV_REQ.length,
            items: items.map(function(it){
              var ic = it.querySelector('.fcm-app-icon');
              var r = ic ? ic.getBoundingClientRect() : null;
              return {
                name: (it.querySelector('.fcm-app-name')||{}).textContent,
                svg: !!(ic && ic.querySelector('svg')),
                img: (ic && ic.querySelector('img')) ? ic.querySelector('img').getAttribute('src') : '',
                text: ic ? ic.textContent.trim() : '',
                w: r ? Math.round(r.width) : 0,
                h: r ? Math.round(r.height) : 0
              };
            }),
            hostScroll: document.getElementById('host').scrollWidth,
            hostClient: document.getElementById('host').clientWidth
          };
        })()'''
        data = call('Runtime.evaluate', {'expression': expr, 'returnByValue': True})['result']['value']
        first_req = data['req']
        call('Runtime.evaluate', {'expression': 'window.__RENDER();', 'returnByValue': True})
        time.sleep(0.3)
        after_rerender = call('Runtime.evaluate', {'expression': 'window.__FAV_REQ.length', 'returnByValue': True})['result']['value']
        call('Emulation.setDeviceMetricsOverride', {'width': 960, 'height': 220, 'deviceScaleFactor': 1, 'mobile': False})
        shot = call('Page.captureScreenshot', {'format': 'png'})
        open(os.path.join(ROOT, 'tests', '_favicon_preview.png'), 'wb').write(base64.b64decode(shot['data']))
        ws.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    assert not data['err'], 'JS error: ' + data['err']
    assert data['hostScroll'] <= data['hostClient'], 'horizontal overflow'
    items = data['items']
    assert len(items) == len(APPS)
    for it in items:
        assert it['w'] == 32 and it['h'] == 32, 'bad geometry: %s' % it

    # Color favicon from the visited domain, with no built-in SVG or monogram
    assert items[0]['img'] == 'https://favicon.im/www.bilibili.com', items[0]
    assert items[1]['img'] == 'https://favicon.im/unlisted.example.org', items[1]
    assert items[2]['img'] == 'https://favicon.im/cdn.newsite.co.uk', items[2]
    for it in items[:3]:
        assert not it['svg'] and it['text'] == '', 'fallback leaked: %s' % it
    # All candidates failed -> empty icon, never a built-in mark or monogram
    for it in items[3:]:
        assert it['img'] == '' and not it['svg'] and it['text'] == '', 'fallback present: %s' % it
    assert first_req > 0, 'no favicon requests issued'
    assert after_rerender == first_req, 'favicon requested again on re-render: %d -> %d' % (first_req, after_rerender)
    print('PASS: color favicon-only (3/3 resolved, 3/3 no fallback), cached across re-render '
          '(%d requests, 0 repeats), geometry 32x32, no overflow' % first_req)
    for tmp in (harness, os.path.join(ROOT, 'tests', '_favicon_preview.png')):
        if os.path.isfile(tmp):
            os.remove(tmp)
    return 0


if __name__ == '__main__':
    sys.exit(main())
