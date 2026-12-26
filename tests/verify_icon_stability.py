#!/usr/bin/env python3
"""Regression/stress test for favicon stability across 3-second dashboard refreshes.

Reproduces the real ikuai.js refresh pattern (full DOM replace every 3s) against
the actual appfilter-widgets.js / appfilter.css, asserting cached icons stay
visible with zero repeated network requests, plus malformed/edge inputs.
"""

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
PORT = 9342

APPS = [
    {'app': '哔哩哔哩', 'domain': 'www.bilibili.com', 'class': '视频', 'count': 5},
    {'app': '京东', 'domain': 'www.jd.com', 'class': '购物', 'count': 4},
    {'app': '淘宝', 'domain': 'www.taobao.com', 'class': '购物', 'count': 4},
    {'app': '微博', 'domain': 'weibo.com:443/sina', 'class': '社交', 'count': 3},
    {'app': 'Facebook', 'domain': 'www.facebook.com', 'class': '社交', 'count': 3},
    {'app': '抖音', 'domain': 'www.douyin.com', 'class': '视频', 'count': 2},
    {'app': '百度', 'domain': 'www.baidu.com', 'class': '搜索', 'count': 2},
    {'app': '知乎', 'domain': 'www.zhihu.com', 'class': '社区', 'count': 2},
    {'app': '京东重复', 'domain': 'www.jd.com', 'class': '购物', 'count': 1},
    {'app': '无域名', 'class': '其他', 'count': 1},
    {'app': '非法域名', 'domain': 'not a host!', 'class': '其他', 'count': 1},
]

HTML = """<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="FILE_URL/appfilter.css">
<style>body{margin:0;padding:16px;background:#121419;color:#e5e7eb;font-family:sans-serif}#host{width:1100px}</style>
</head><body><div id="host"></div><script>
window.L = { resource: function(p){ return 'FILE_URL/' + p.replace(/^maofan\\//, ''); } };
window.baseclass = { extend: function(o){ return o; } };
window.__FAV_REQ = [];
window.Image = function(){
  this.naturalWidth = 0; this.naturalHeight = 0;
  this.onload = null; this.onerror = null;
  Object.defineProperty(this, 'src', { set: function(v){
    window.__FAV_REQ.push(v);
    var self = this;
    setTimeout(function(){
      if (v.indexOf('https://favicon.im/') === 0 && v.indexOf('noicon.') < 0) {
        self.naturalWidth = 32; self.naturalHeight = 32;
        if (self.onload) self.onload();
      } else if (self.onerror) self.onerror();
    }, 120);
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
var src = %WIDGETS_SRC%;
src = src.replace("'require baseclass';", '');
src = src.replace('return baseclass.extend({', 'window.__W = ({');
src = src.replace(/\\}\\);\\s*$/, '});');
(new Function(src))();
W = window.__W;
var apps = %APPS%;
window.__RENDER = function(list, replace){
  var node = W.app_row(list);
  var host = document.getElementById('host');
  if (replace && host.firstChild) host.replaceChild(node, host.firstChild);
  else { host.textContent = ''; host.appendChild(node); }
};
window.__EMPTY = function(){ window.__RENDER([], true); };
window.__RENDER(apps, false);
</script></body></html>"""


def main():
    widgets_src = open(os.path.join(RES, 'appfilter-widgets.js'), encoding='utf-8').read()
    html = (HTML
            .replace('FILE_URL', 'file:///' + RES.replace('\\', '/'))
            .replace('%WIDGETS_SRC%', json.dumps(widgets_src))
            .replace('%APPS%', json.dumps(APPS, ensure_ascii=False)))
    harness = os.path.join(ROOT, 'tests', '_icon_stability_harness.html')
    open(harness, 'w', encoding='utf-8', newline='\n').write(html)
    prof = os.path.join(os.path.dirname(ROOT), '.edge-cdp', 'icon-stability')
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
        call('Page.enable'); call('Runtime.enable')
        call('Page.navigate', {'url': 'file:///' + harness.replace('\\', '/')})
        time.sleep(0.8)
        expr = """(function(){
          var host = document.getElementById('host');
          var items = Array.prototype.slice.call(host.querySelectorAll('.fcm-app-item'));
          var icons = Array.prototype.slice.call(host.querySelectorAll('.fcm-app-icon'));
          var badGeom = icons.filter(function(ic){
            var r = ic.getBoundingClientRect();
            return Math.round(r.width) !== 32 || Math.round(r.height) !== 32;
          }).length;
          var fallback = icons.filter(function(ic){
            return !!ic.querySelector('svg') || ic.textContent.trim() !== '';
          }).length;
          return {
            items: items.length,
            imgs: host.querySelectorAll('.fcm-app-icon img').length,
            req: window.__FAV_REQ.length,
            badGeom: badGeom,
            fallback: fallback,
            scroll: host.scrollWidth,
            client: host.clientWidth,
            firstSrc: (host.querySelector('.fcm-app-icon img') || {}).src || ''
          };
        })()"""
        def snap():
            return call('Runtime.evaluate', {'expression': expr, 'returnByValue': True})['result']['value']

        # Phase 1: 12s of 3-second full DOM replaces (4 refresh cycles)
        samples = []
        start = time.time()
        next_refresh = start + 3.0
        while time.time() - start < 12.0:
            if time.time() >= next_refresh:
                call('Runtime.evaluate', {'expression': 'window.__RENDER(apps, true);'})
                next_refresh += 3.0
            s = snap()
            samples.append(s)
            time.sleep(0.25)
        req_after_cycles = samples[-1]['req']
        # Phase 2: 60 rapid full replaces (stress: bad network / user clicking refresh)
        for _ in range(60):
            call('Runtime.evaluate', {'expression': 'window.__RENDER(apps, true);'})
        after_burst = snap()
        # Phase 3: empty list -> restore, ensure no crash and no extra requests
        call('Runtime.evaluate', {'expression': 'window.__EMPTY();'})
        empty = snap()
        call('Runtime.evaluate', {'expression': 'window.__RENDER(apps, true);'})
        restored = snap()
        ws.close()
    finally:
        proc.terminate()
        try: proc.wait(timeout=5)
        except Exception: proc.kill()
        if os.path.isfile(harness): os.remove(harness)

    expected = 9  # 9 valid rows (8 unique hosts; duplicate host resolves both icons, 1 request)
    # 3 invalid/missing rows left with empty icon containers
    assert len(samples) == 48, 'sample count'
    assert all(s['imgs'] == expected for s in samples), 'icon blink detected: %s' % [
        (i, s['imgs']) for i, s in enumerate(samples) if s['imgs'] != expected][:10]
    assert all(s['items'] == len(APPS) for s in samples), 'item count changed'
    assert all(s['badGeom'] == 0 and s['fallback'] == 0 for s in samples), 'geometry or fallback regression'
    assert all(s['scroll'] <= s['client'] for s in samples), 'horizontal overflow'
    assert all(s['firstSrc'] == 'https://favicon.im/www.bilibili.com' for s in samples), 'favicon source changed'
    assert req_after_cycles == 8, 'unexpected requests after 3s cycles: %d' % req_after_cycles
    assert after_burst['imgs'] == expected and after_burst['req'] == 8, 'burst regression: %s' % after_burst
    assert empty['items'] == 0 and empty['imgs'] == 0, 'empty list regression: %s' % empty
    assert restored['imgs'] == expected and restored['req'] == 8, 'restore regression: %s' % restored
    print('PASS: 48/48 samples stable (%d/%d icons), 4x 3s cycles + 60x rapid replaces, '
          '8 requests (0 repeats), 0 fallbacks, 32x32, no overflow, empty/restore clean' % (expected, expected))
    return 0


if __name__ == '__main__':
    sys.exit(main())
