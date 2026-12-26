'use strict';
'require view';
'require rpc';
'require ui';
'require poll';

var CSS_VERSION = '20261227-0245';
var URL_APPFILTER = 'admin/network/maofan_appfilter';
var URL_CLIENTS = 'admin/services/appfilter/user_list';

function ensureCss() {
	var root = typeof L.resource === 'function' ? '' : ((L.resource || '/luci-static/resources') + '/');
	var list = ['maofan/ikuai.css', 'maofan/appfilter.css'];
	for (var i = 0; i < list.length; i++) {
		var href = (typeof L.resource === 'function' ? L.resource(list[i]) : root + list[i]) + '?v=' + CSS_VERSION;
		if (document.querySelector('link[rel="stylesheet"][href="' + href + '"]'))
			continue;
		document.head.appendChild(E('link', { 'rel': 'stylesheet', 'href': href }));
	}
}

var callDashboard = rpc.declare({
	object: 'maofan-appfilter',
	method: 'dashboard',
	expect: {}
});

var callNatTest = rpc.declare({
	object: 'maofan-appfilter',
	method: 'nat_test',
	expect: {}
});

var W = null;
var state = { data: {}, container: null, range: '24h', natTesting: false, last_update: '' };

function now_hms() {
	return new Date().toTimeString().slice(0, 8);
}

function fmt_bytes(n) {
	n = Number(n) || 0;
	if (n < 1024) return n + ' B';
	if (n < 1048576) return (n / 1024).toFixed(1) + ' KB';
	if (n < 1073741824) return (n / 1048576).toFixed(1) + ' MB';
	return (n / 1073741824).toFixed(2) + ' GB';
}

function fmt_rate(n) {
	n = Number(n) || 0;
	if (n < 1024) return n + ' B/s';
	if (n < 1048576) return (n / 1024).toFixed(1) + ' KB/s';
	return (n / 1048576).toFixed(2) + ' MB/s';
}

function fmt_pct(n) {
	return (Math.round((Number(n) || 0) * 10) / 10) + '%';
}

function fmt_ago(epoch) {
	if (!epoch) return '';
	var sec = Math.max(0, Math.floor(Date.now() / 1000) - Number(epoch));
	if (sec < 60) return '刚刚';
	if (sec < 3600) return Math.floor(sec / 60) + '分钟前';
	if (sec < 86400) return Math.floor(sec / 3600) + '小时前';
	return Math.floor(sec / 86400) + '天前';
}

function nat_device_label(dev, fallback) {
	var s = String(dev || fallback || '').toUpperCase();
	if (!s) return 'WAN';
	if (s == 'BR-LAN' || s == 'LAN') return 'LAN';
	return s;
}

function svg_el(tag, attrs) {
	var el = document.createElementNS('http://www.w3.org/2000/svg', tag);
	for (var k in attrs)
		el.setAttribute(k, String(attrs[k]));
	return el;
}

function card(title, body, extra, cls) {
	var head = E('div', { 'class': 'ikuai-card-head' }, [E('span', { 'class': 'ikuai-card-title' }, [title])]);
	if (extra) head.appendChild(extra);
	return E('div', { 'class': 'ikuai-card ' + (cls || '') }, [head, body]);
}

function more_link(text, url) {
	return E('a', { 'class': 'ikuai-more', 'href': L.url(url) }, [text || '更多', E('i', {}, ['>'])]);
}

function card_extra(note, url, text) {
	var kids = [];
	if (note) kids.push(E('small', {}, [note]));
	if (url) kids.push(more_link(text || '查看更多', url));
	return E('div', { 'class': 'fcm-card-extra' }, kids);
}

function badge(text, cls) {
	return E('span', { 'class': 'ikuai-badge ' + (cls || '') }, [text]);
}

function kv(label, value, cls) {
	return E('div', { 'class': 'ikuai-kv' }, [
		E('span', {}, [label]),
		E('b', { 'class': cls || '' }, [String(value == null || value === '' ? '--' : value)])
	]);
}

function line_chart(series, labels, height) {
	var w = 720, h = height || 170, pad = 34, padb = 22;
	var svg = svg_el('svg', { 'class': 'ikuai-chart', viewBox: '0 0 ' + w + ' ' + h, preserveAspectRatio: 'none' });
	for (var g = 0; g <= 4; g++) {
		var y = pad + (h - pad - padb) * g / 4;
		svg.appendChild(svg_el('line', {
			x1: pad, y1: y, x2: w - 8, y2: y,
			stroke: 'var(--ik-border)', 'stroke-width': 1, 'stroke-dasharray': '3 4'
		}));
	}
	var maxv = 1;
	for (var s = 0; s < series.length; s++) {
		for (var i = 0; i < series[s].values.length; i++)
			maxv = Math.max(maxv, Number(series[s].values[i]) || 0);
	}
	var n = Math.max(1, (series[0] && series[0].values.length) || 0);
	function cx(idx) { return pad + (w - pad - 8) * (n > 1 ? idx / (n - 1) : 0); }
	function cy(v) { return h - padb - (h - pad - padb) * ((Number(v) || 0) / maxv); }
	for (var k = 0; k < series.length; k++) {
		var d = '';
		for (var j = 0; j < series[k].values.length; j++)
			d += (j ? ' L' : 'M') + cx(j).toFixed(1) + ' ' + cy(series[k].values[j]).toFixed(1);
		if (series[k].fill) {
			svg.appendChild(svg_el('path', {
				d: d + ' L' + cx(n - 1).toFixed(1) + ' ' + (h - padb) + ' L' + cx(0).toFixed(1) + ' ' + (h - padb) + ' Z',
				fill: series[k].color, 'fill-opacity': series[k].fill
			}));
		}
		svg.appendChild(svg_el('path', {
			d: d, fill: 'none', stroke: series[k].color, 'stroke-width': 1.8
		}));
	}
	if (labels && labels.length) {
		var marks = [0, Math.floor((n - 1) / 4), Math.floor((n - 1) / 2), Math.floor(3 * (n - 1) / 4), n - 1];
		for (var m = 0; m < marks.length; m++) {
			var idx = marks[m];
			svg.appendChild(svg_el('text', {
				x: cx(idx).toFixed(1), y: h - 4,
				'text-anchor': m == 0 ? 'start' : (m == marks.length - 1 ? 'end' : 'middle'),
				'class': 'ikuai-axis'
			}, [labels[idx] || '']));
		}
	}
	return svg;
}

function rate_wave(samples, combine) {
	var down = [], up = [], labels = [];
	for (var i = 0; i < samples.length; i++) {
		var pt = samples[i];
		var rx = Number(pt[1]) || 0, tx = Number(pt[2]) || 0;
		down.push(combine ? rx + tx : rx);
		if (!combine) up.push(tx);
		var dt = new Date((Number(pt[0]) || 0) * 1000);
		labels.push(('0' + dt.getHours()).slice(-2) + ':' + ('0' + dt.getMinutes()).slice(-2) + ':' + ('0' + dt.getSeconds()).slice(-2));
	}
	return { down: down, up: up, labels: labels };
}

function bar_chart(labels, down, up) {
	var w = 720, h = 172, pad = 34, padb = 22;
	var svg = svg_el('svg', { 'class': 'ikuai-chart', viewBox: '0 0 ' + w + ' ' + h, preserveAspectRatio: 'none' });
	for (var g = 0; g <= 4; g++) {
		var y = pad + (h - pad - padb) * g / 4;
		svg.appendChild(svg_el('line', {
			x1: pad, y1: y, x2: w - 8, y2: y,
			stroke: 'var(--ik-border)', 'stroke-width': 1, 'stroke-dasharray': '3 4'
		}));
	}
	var maxv = 1, n = Math.max(labels.length, down.length, up.length);
	for (var i = 0; i < n; i++)
		maxv = Math.max(maxv, Number(down[i]) || 0, Number(up[i]) || 0);
	var step = (w - pad - 8) / Math.max(1, n);
	var bw = Math.max(3, Math.min(14, step * 0.32));
	for (var j = 0; j < n; j++) {
		var x = pad + j * step + (step - bw * 2 - 2) / 2;
		var dh = (h - pad - padb) * ((Number(down[j]) || 0) / maxv);
		var uh = (h - pad - padb) * ((Number(up[j]) || 0) / maxv);
		svg.appendChild(svg_el('rect', {
			x: x.toFixed(1), y: (h - padb - dh).toFixed(1), width: bw.toFixed(1), height: Math.max(0, dh).toFixed(1),
			fill: 'var(--ik-green)', rx: 1
		}));
		svg.appendChild(svg_el('rect', {
			x: (x + bw + 2).toFixed(1), y: (h - padb - uh).toFixed(1), width: bw.toFixed(1), height: Math.max(0, uh).toFixed(1),
			fill: 'var(--ik-blue)', rx: 1
		}));
		if (n <= 12 && labels[j])
			svg.appendChild(svg_el('text', {
				x: (x + bw).toFixed(1), y: h - 4, 'text-anchor': 'middle', 'class': 'ikuai-axis'
			}, [labels[j]]));
	}
	if (n > 12) {
		var marks = [0, Math.floor((n - 1) / 4), Math.floor((n - 1) / 2), Math.floor(3 * (n - 1) / 4), n - 1];
		for (var m = 0; m < marks.length; m++) {
			var idx = marks[m];
			svg.appendChild(svg_el('text', {
				x: (pad + idx * step + step / 2).toFixed(1), y: h - 4,
				'text-anchor': m == 0 ? 'start' : (m == marks.length - 1 ? 'end' : 'middle'),
				'class': 'ikuai-axis'
			}, [labels[idx] || '']));
		}
	}
	return svg;
}

function legend(items) {
	var box = E('div', { 'class': 'ikuai-legend' });
	for (var i = 0; i < items.length; i++)
		box.appendChild(E('span', {}, [E('i', { style: 'background:' + items[i][1] }), items[i][0]]));
	return box;
}

function score_ring(score, label, sub) {
	var pct = Math.max(0, Math.min(100, Number(score) || 0));
	var r = 46, c = 2 * Math.PI * r;
	var svg = svg_el('svg', { 'class': 'ikuai-score-svg', viewBox: '0 0 112 112' });
	svg.appendChild(svg_el('circle', { cx: 56, cy: 56, r: r, 'class': 'bg' }));
	svg.appendChild(svg_el('circle', {
		cx: 56, cy: 56, r: r, 'class': 'fg',
		'stroke-dasharray': c.toFixed(1), 'stroke-dashoffset': (c * (100 - pct) / 100).toFixed(1)
	}));
	return E('div', { 'class': 'ikuai-score' }, [
		E('div', { 'class': 'ikuai-score-wrap' }, [
			svg,
			E('div', { 'class': 'ikuai-score-text' }, [String(pct), E('small', {}, [label || '分'])])
		]),
		sub ? E('div', { 'class': 'ikuai-score-sub' }, [sub]) : ''
	]);
}

function render_topbar(d) {
	var s = d.status || {}, k = d.kpi || {};
	var temp = s.temperature != null ? fmt_pct(s.temperature).replace('%', '') + '°C' : '--';
	var npu = s.npu;
	var npu_text = '未启用 / 不支持';
	var npu_tip = '';
	if (npu && typeof npu === 'object') {
		var hwe = npu.hwe != null ? String(npu.hwe).trim() : '';
		var ecm = npu.ecm != null ? String(npu.ecm).trim() : '';
		if (hwe || ecm) {
			var hwe_pct = hwe && /^[0-9.]+$/.test(hwe) ? hwe + '%' : hwe;
			var parts = [];
			if (hwe_pct) parts.push('HWE: ' + hwe_pct);
			if (ecm) parts.push('ECM: ' + ecm);
			npu_text = parts.join(' ');
			npu_tip = ['CPU ' + fmt_pct(s.cpu)].concat(parts).join(' · ');
		} else if (npu.enabled) {
			npu_text = '已启用' + (npu.name ? ' · ' + npu.name : '');
		}
	} else if (npu != null) {
		npu_text = String(npu);
	}
	return E('div', { 'class': 'ikuai-topbar' }, [
		E('div', { 'class': 'ikuai-top-title' }, [
			E('b', {}, ['系统概览'])
		]),
		E('div', { 'class': 'ikuai-top-stats' }, [
			E('span', { 'title': npu_tip || 'NPU 硬件加速状态' }, ['NPU 硬件加速 ', E('b', {}, [npu_text])]),
			E('span', {}, ['CPU ', E('b', {}, [fmt_pct(s.cpu)])]),
			E('span', {}, ['内存 ', E('b', {}, [fmt_pct(s.memory)])]),
			E('span', {}, ['磁盘 ', E('b', {}, [fmt_pct(s.disk)])]),
			E('span', {}, ['温度 ', E('b', {}, [temp])]),
			E('span', {}, ['在线终端 ', E('b', {}, [k.online_users || 0])])
		]),
		E('div', { 'class': 'ikuai-top-actions' }, [
			E('button', { 'class': 'ikuai-btn primary', 'click': function() { return refresh(); } }, ['刷新'])
		])
	]);
}

function paint_device_icon(icon, has_wireless) {
	var grad_id = 'ik-router-body-grad';
	var defs = svg_el('defs', {});
	var grad = svg_el('linearGradient', { id: grad_id, x1: '0', y1: '0', x2: '0', y2: '1' });
	grad.appendChild(svg_el('stop', { offset: '0', 'stop-color': 'var(--ik-blue)', 'stop-opacity': '.24' }));
	grad.appendChild(svg_el('stop', { offset: '1', 'stop-color': 'var(--ik-blue)', 'stop-opacity': '.06' }));
	defs.appendChild(grad);
	icon.appendChild(defs);
	var title = svg_el('title', {});
	title.textContent = has_wireless ? '无线路由器（已检测到无线芯片或信号）' : '有线路由器（未检测到无线）';
	icon.appendChild(title);
	icon.appendChild(svg_el('ellipse', { cx: 32, cy: 41, rx: 23, ry: 1.6, fill: 'var(--ik-blue)', opacity: '.18' }));

	if (has_wireless) {
		icon.appendChild(svg_el('path', {
			d: 'M17.5 24 L11.5 8.5 M46.5 24 L52.5 8.5',
			fill: 'none', stroke: 'var(--ik-blue)', 'stroke-width': 2.3, 'stroke-linecap': 'round'
		}));
		icon.appendChild(svg_el('circle', { cx: 11.5, cy: 8, r: 2, fill: 'var(--ik-blue)' }));
		icon.appendChild(svg_el('circle', { cx: 52.5, cy: 8, r: 2, fill: 'var(--ik-blue)' }));
		icon.appendChild(svg_el('circle', { cx: 17.5, cy: 24, r: 2.6, fill: 'var(--ik-blue)', 'fill-opacity': '.28' }));
		icon.appendChild(svg_el('circle', { cx: 46.5, cy: 24, r: 2.6, fill: 'var(--ik-blue)', 'fill-opacity': '.28' }));
		var arcs = [
			['M28.17 18.79 A5 5 0 0 1 35.83 18.79', '1'],
			['M25.11 16.21 A9 9 0 0 1 38.89 16.21', '.72'],
			['M22.04 13.64 A13 13 0 0 1 41.96 13.64', '.45']
		];
		for (var j = 0; j < arcs.length; j++)
			icon.appendChild(svg_el('path', { d: arcs[j][0], fill: 'none', stroke: 'var(--ik-green)', 'stroke-width': 1.7, 'stroke-linecap': 'round', opacity: arcs[j][1] }));
		icon.appendChild(svg_el('circle', { cx: 32, cy: 21.8, r: 1.9, fill: 'var(--ik-green)' }));
	}
	else {
		icon.appendChild(svg_el('path', { d: 'M12 14.5 H52', fill: 'none', stroke: 'var(--ik-blue)', 'stroke-width': 1.4, 'stroke-linecap': 'round' }));
		icon.appendChild(svg_el('circle', { cx: 12, cy: 14.5, r: 1.9, fill: 'var(--ik-blue)' }));
		icon.appendChild(svg_el('circle', { cx: 52, cy: 14.5, r: 1.9, fill: 'var(--ik-blue)' }));
		icon.appendChild(svg_el('path', { d: 'M21 14.5 V19 M29 14.5 V19 M37 14.5 V19 M45 14.5 V19', fill: 'none', stroke: 'var(--ik-blue)', 'stroke-width': 1.2, opacity: '.75' }));
		for (var p = 0; p < 4; p++)
			icon.appendChild(svg_el('rect', { x: 18 + p * 8, y: 19, width: 6, height: 5, rx: 1, fill: 'var(--ik-blue)', 'fill-opacity': '.16', stroke: 'var(--ik-blue)', 'stroke-width': 1.2 }));
	}

	icon.appendChild(svg_el('rect', { x: 8, y: 24, width: 48, height: 15, rx: 3.5, fill: 'url(#' + grad_id + ')', stroke: 'var(--ik-blue)', 'stroke-width': 1.6 }));
	icon.appendChild(svg_el('path', { d: 'M11.5 25.7 H52.5', fill: 'none', stroke: '#fff', 'stroke-opacity': '.26', 'stroke-width': 1, 'stroke-linecap': 'round' }));
	icon.appendChild(svg_el('path', { d: 'M12 28.5 v6 M14.6 28.5 v6', fill: 'none', stroke: 'var(--ik-blue)', 'stroke-opacity': '.45', 'stroke-width': 1.2, 'stroke-linecap': 'round' }));
	icon.appendChild(svg_el('circle', { cx: 24, cy: 31.5, r: 3.7, fill: 'var(--ik-green)', opacity: '.2' }));
	icon.appendChild(svg_el('circle', { cx: 24, cy: 31.5, r: 1.9, fill: 'var(--ik-green)' }));
	icon.appendChild(svg_el('circle', { cx: 30, cy: 31.5, r: 1.9, fill: 'var(--ik-green)', opacity: '.7' }));
	icon.appendChild(svg_el('circle', { cx: 36, cy: 31.5, r: 1.9, fill: 'var(--ik-green)', opacity: '.7' }));
	icon.appendChild(svg_el('circle', { cx: 49.5, cy: 31.5, r: 2.6, fill: 'none', stroke: 'var(--ik-blue)', 'stroke-width': 1.3 }));
	icon.appendChild(svg_el('path', { d: 'M49.5 29.8 v1.7', fill: 'none', stroke: 'var(--ik-blue)', 'stroke-width': 1.3, 'stroke-linecap': 'round' }));
	icon.classList.add(has_wireless ? 'is-wireless' : 'is-wired');
}

function render_overview(d) {
	var sys = d.system || {}, k = d.kpi || {}, ev = d.system_events || {};
	var boot_ago = '';
	if (ev.last_boot_epoch > 0) {
		var sec = Math.max(0, Math.floor(Date.now() / 1000) - ev.last_boot_epoch);
		var days = Math.floor(sec / 86400), hrs = Math.floor((sec % 86400) / 3600);
		boot_ago = days > 0 ? (days + '天 ' + hrs + '小时前') : (hrs + '小时前');
	}
	var body = E('div', { 'class': 'ikuai-overview' }, [
		E('div', { 'class': 'ikuai-overview-info' }, [
			E('div', { 'class': 'ikuai-device' }, [
				svg_el('svg', { viewBox: '0 0 64 44', 'class': 'ikuai-device-svg' }),
				E('div', {}, [
					E('div', { 'class': 'ikuai-device-name', title: sys.model || sys.model_short }, [sys.model_short || sys.hostname || '未识别型号']),
					E('div', { 'class': 'ikuai-device-sub', title: sys.model || '' }, [sys.model || '通用 x86 / ARM 平台'])
				])
			]),
			kv('目标平台', sys.target || '--'),
			kv('固件版本', sys.release || '--'),
			kv('内核版本', sys.kernel || '--'),
			kv('架构', sys.cpu_arch || '--'),
			kv('已运行时长', sys.uptime_text || '--'),
			kv('设备状态', k.online ? '在线' : '离线', k.online ? 'ok' : 'bad')
		]),
		E('div', { 'class': 'ikuai-overview-events' }, [
			E('div', { 'class': 'ikuai-event-item' }, [
				E('div', { 'class': 'ikuai-event-row' }, [
					E('span', {}, ['最近登录成功']),
					E('b', {}, [ev.last_login || '暂无登录记录'])
				]),
				ev.last_login_from ? E('div', { 'class': 'ikuai-event-sub' }, [
					(ev.last_login_user || 'root') + ' · ' + ev.last_login_from
				]) : ''
			]),
			E('div', { 'class': 'ikuai-event-item' }, [
				E('div', { 'class': 'ikuai-event-row' }, [
					E('span', {}, ['最近断电 / 重启']),
					E('b', {}, [ev.last_boot || '未知'])
				]),
				boot_ago ? E('div', { 'class': 'ikuai-event-sub' }, [boot_ago]) : ''
			])
		])
	]);
	// router illustration: wireless chip/signal -> wireless router, otherwise wired router
	paint_device_icon(body.querySelector('.ikuai-device-svg'), !!sys.has_wireless);

	return card('系统概况', body, more_link('更多', 'admin/status/overview'));
}

function port_speed_text(speed) {
	speed = Number(speed) || 0;
	if (!speed) return '';
	if (speed >= 1000) {
		var g = speed / 1000;
		return (g % 1 ? g.toFixed(1) : g) + 'G';
	}
	return speed + 'M';
}

function port_icon_svg(p) {
	var color = p.up ? 'var(--ik-green)' : '#adb5c2';
	var name = String(p.label || p.name || '');
	var is_usb = String(p.media || '').toLowerCase() == 'usb' || /usb/i.test(name);
	var is_wan = /^(wwan|wan)/i.test(name) || String(p.role || '') == 'wan';
	var svg = svg_el('svg', { viewBox: '0 0 32 32', 'class': 'ikuai-port-svg' });
	if (is_usb) {
		svg.appendChild(svg_el('path', {
			d: 'M16 5 v16 M16 21 l-3 -3 M16 21 l3 -3 M10 15 l-3 -3 v6 a2 2 0 0 0 2 2 h4 M22 15 l3 -3 v6 a2 2 0 0 1 -2 2 h-4',
			fill: 'none', stroke: color, 'stroke-width': 1.6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round'
		}));
		svg.appendChild(svg_el('circle', { cx: 16, cy: 5, r: 1.7, fill: color }));
		svg.appendChild(svg_el('rect', { x: 6, y: 19, width: 3.4, height: 3.4, rx: .5, fill: color }));
		svg.appendChild(svg_el('circle', { cx: 25, cy: 20.7, r: 1.7, fill: color }));
	} else {
		svg.appendChild(svg_el('path', {
			d: 'M8 6 h16 a3 3 0 0 1 3 3 v8 a2 2 0 0 1 -2 2 h-3.5 v2 a1.5 1.5 0 0 1 -1.5 1.5 h-6 a1.5 1.5 0 0 1 -1.5 -1.5 v-2 H7 a2 2 0 0 1 -2 -2 V9 a3 3 0 0 1 3 -3 z',
			fill: 'none', stroke: color, 'stroke-width': 1.6, 'stroke-linejoin': 'round'
		}));
		for (var j = 0; j < 6; j++)
			svg.appendChild(svg_el('rect', { x: 8.2 + j * 2.7, y: 9.5, width: 1.5, height: 4, rx: .6, fill: color }));
		if (is_wan) {
			var badge = p.up ? 'var(--ik-blue)' : '#aeb6c4';
			svg.appendChild(svg_el('circle', { cx: 25.5, cy: 25.5, r: 6, fill: badge, stroke: '#fff', 'stroke-width': 1.2 }));
			svg.appendChild(svg_el('text', {
				x: 25.5, y: 27.8, 'text-anchor': 'middle', fill: '#fff',
				style: 'font-size:8px;font-weight:700;font-family:sans-serif'
			}, ['W']));
		}
	}
	return svg;
}

function render_interfaces(d) {
	var net = d.network || {}, ports = net.ports || [];
	var upCount = 0, prevMedia = null;
	for (var i = 0; i < ports.length; i++)
		if (ports[i].up) upCount++;
	var strip = E('div', { 'class': 'ikuai-port-strip' });
	if (!ports.length)
		strip.appendChild(E('div', { 'class': 'ikuai-empty' }, ['未检测到物理网口']));
	for (var j = 0; j < ports.length; j++) {
		var p = ports[j];
		var media = String(p.media || 'rj45').toLowerCase();
		var group_start = prevMedia && prevMedia != media;
		prevMedia = media;
		var item = E('div', { 'class': 'ikuai-port-item' + (group_start ? ' group-start' : '') }, [
			E('div', { 'class': 'ikuai-port-icon ' + (p.up ? 'up' : 'off') }, [port_icon_svg(p)]),
			E('div', { 'class': 'ikuai-port-name', title: p.label || p.name || 'ETH' }, [p.label || p.name || 'ETH']),
			E('div', { 'class': 'ikuai-port-sub ' + (p.up ? 'ok' : 'off'), title: p.name || '' }, [
				!p.up ? '未连接' : (
					p.speed_text || (p.media == 'usb' ? (p.usb_gen || port_speed_text(p.speed)) :
						(port_speed_text(p.speed) || '--'))
				)
			])
		]);
		strip.appendChild(item);
	}
	var head_icon = svg_el('svg', { viewBox: '0 0 16 16', 'class': 'ikuai-port-head-svg' });
	head_icon.appendChild(svg_el('path', { d: 'M8 5 V3 M8 8 H3 M8 8 H13 M8 11 V13', fill: 'none', stroke: 'currentColor', 'stroke-width': 1.3, 'stroke-linecap': 'round' }));
	head_icon.appendChild(svg_el('circle', { cx: 8, cy: 8, r: 2, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.3 }));
	head_icon.appendChild(svg_el('circle', { cx: 8, cy: 2.5, r: 1.6, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.3 }));
	head_icon.appendChild(svg_el('circle', { cx: 2.5, cy: 8, r: 1.6, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.3 }));
	head_icon.appendChild(svg_el('circle', { cx: 13.5, cy: 8, r: 1.6, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.3 }));
	head_icon.appendChild(svg_el('circle', { cx: 8, cy: 13.5, r: 1.6, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.3 }));
	var title = E('div', { 'class': 'ikuai-port-title' }, [
		head_icon, E('b', {}, ['物理接口']),
		E('span', { 'class': 'ikuai-port-pill' }, ['已连接 ' + upCount + '/' + ports.length])
	]);
	var extra = E('div', { 'class': 'ikuai-port-extra' }, [
		E('span', { 'class': 'ikuai-port-legend' }, [
			E('i', { 'class': 'ok' }), '已连接',
			E('i', { 'class': 'off' }), '未连接'
		]),
		more_link('更多', 'admin/network/network')
	]);
	return card(title, strip, extra);
}

function render_nat(d) {
	var n = d.nat || {};
	var running = !!n.running || !!state.natTesting;
	var pill_text = running ? '检测中…' : (n.code ? (n.code + ' · ' + n.name) : (n.name || '未检测'));
	var cls = running ? 'testing' : (n.cls || 'idle');
	var dev = nat_device_label(n.device, (d.network || {}).device);
	var ago = n.time ? fmt_ago(n.time) : (running ? '正在连接 STUN' : '尚未检测');
	var tip = n.note || n.error || (running ? '正在进行 STUN NAT 类型探测' : '点击「测 NAT」立即重新检测');
	var test_btn = E('button', {
		'class': 'ikuai-nat-btn primary',
		'title': '立即执行 STUN NAT 类型检测',
		'click': function() {
			if (state.natTesting) return;
			state.natTesting = true;
			refresh();
			return callNatTest().then(function(res) {
				if (res && res.started) {
					ui.showNotification('已开始 NAT 类型检测，结果将在几秒内自动更新', 'info');
				} else {
					state.natTesting = false;
					ui.showNotification('NAT 检测未启动：' + ((res && res.reason) || '请稍后再试'), 'warning');
				}
				return refresh();
			}).catch(function(err) {
				state.natTesting = false;
				ui.showNotification('无法启动 NAT 检测：' + err, 'error');
				return refresh();
			});
		}
	}, [running ? '检测中…' : '测 NAT ↗']);
	if (running)
		test_btn.setAttribute('disabled', '');
	var refresh_btn = E('button', {
		'class': 'ikuai-nat-btn ghost',
		'title': '刷新检测结果',
		'click': function() { return refresh(); }
	}, ['↻ 刷新']);
	return E('div', { 'class': 'ikuai-nat', title: tip }, [
		E('div', { 'class': 'ikuai-nat-head' }, [
			E('b', {}, ['NAT 类型']),
			refresh_btn
		]),
		E('div', { 'class': 'ikuai-nat-body' }, [
			E('span', { 'class': 'ikuai-nat-pill ' + cls }, [pill_text]),
			E('span', { 'class': 'ikuai-nat-meta', title: dev + ' · ' + ago }, [dev + ' · ' + ago]),
			test_btn
		])
	]);
}

function render_wan(d) {
	var net = d.network || {}, k = d.kpi || {};
	var isp_badge = E('span', { 'class': 'ikuai-isp ' + (net.isp_code || 'lan') }, [net.isp_logo || 'ISP']);
	var exit_text = net.public_ip ? net.public_ip : ((net.wan_ip || '--') + '（内网 / 未获取公网）');
	var body = E('div', { 'class': 'ikuai-wan' }, [
		render_nat(d),
		E('div', { 'class': 'ikuai-wan-head' }, [
			E('span', { 'class': 'ikuai-dot ' + (k.online ? 'ok' : 'bad') }),
			E('b', {}, [k.online ? '已连接' : '未连接'])
		]),
		kv('出口宽带 IP', exit_text, net.public_ip ? 'ok' : 'muted'),
		E('div', { 'class': 'ikuai-kv' }, [E('span', {}, ['ISP']), isp_badge]),
		kv('连接类型', net.proto ? net.proto.toUpperCase() + '（' + (net.device || '--') + '）' : '--'),
		kv('WAN IP', net.wan_ip || '--'),
		kv('默认网关', net.gateway || '--'),
		kv('主 DNS', (net.dns || [])[0] || '--'),
		kv('备用 DNS', (net.dns || [])[1] || '--'),
		kv('网关延迟', net.latency_ms ? net.latency_ms + ' ms' : '--')
	]);
	return card('WAN 信息', body, more_link('连接管理', 'admin/network/network'));
}

function render_wan_traffic(d) {
	var t = d.traffic || {}, hourly = t.hourly || [], lr = t.latest_rate || {};
	var samples = t.samples || [];
	var down = [], up = [], labels = [], unit = '单位：字节 / 小时';
	if (samples.length >= 2) {
		var wv = rate_wave(samples, false);
		down = wv.down; up = wv.up; labels = wv.labels;
		unit = '单位：字节 / 秒 · 近 3 分钟';
	} else {
		for (var i = 0; i < hourly.length; i++) {
			down.push(Number(hourly[i][1]) || 0);
			up.push(Number(hourly[i][0]) || 0);
			var h = i % 24;
			labels.push((h < 10 ? '0' : '') + h + ':00');
		}
	}
	var body = E('div', {}, [
		line_chart([
			{ name: '下行', color: 'var(--ik-blue)', values: down, fill: '.12' },
			{ name: '上行', color: 'var(--ik-green)', values: up, fill: '.10' }
		], labels),
		E('div', { 'class': 'ikuai-chart-foot' }, [
			E('span', {}, ['实时下行 ', E('b', {}, [fmt_rate(lr.rx)])]),
			E('span', {}, ['实时上行 ', E('b', {}, [fmt_rate(lr.tx)])]),
			E('span', {}, [unit])
		])
	]);
	return card('WAN 实时流量', body, legend([['下行速率', 'var(--ik-blue)'], ['上行速率', 'var(--ik-green)']]));
}

function render_clients(d) {
	var k = d.kpi || {}, ex = d.extras || {}, proto = ex.proto_counts || {}, t = d.traffic || {};
	var bands = ex.wireless_bands || {};
	var wired = bands.wired != null ? bands.wired : (ex.wired_clients || 0);
	var wireless = bands.wireless != null ? bands.wireless : (ex.wireless_clients || 0);
	var hourly = t.hourly || [], samples = t.samples || [], total = [], labels = [];
	if (samples.length >= 2) {
		var wv = rate_wave(samples, true);
		total = wv.down; labels = wv.labels;
	} else {
		for (var i = 0; i < hourly.length; i++) {
			total.push((Number(hourly[i][0]) || 0) + (Number(hourly[i][1]) || 0));
			var h = i % 24;
			labels.push((h < 10 ? '0' : '') + h + ':00');
		}
	}
	var body = E('div', {}, [
		E('div', { 'class': 'ikuai-client-stats' }, [
			E('div', {}, [E('b', {}, [k.connections || 0]), E('span', {}, ['当前连接总数'])]),
			E('div', {}, [E('b', {}, [proto.tcp || 0]), E('span', {}, ['TCP 连接'])]),
			E('div', {}, [E('b', {}, [proto.udp || 0]), E('span', {}, ['UDP 连接'])]),
			E('div', {}, [E('b', {}, [wired]), E('span', {}, ['有线终端'])]),
			E('div', {}, [E('b', {}, [wireless]), E('span', {}, ['无线终端'])])
		]),
		line_chart([
			{ name: '总流量', color: 'var(--ik-blue)', values: total, fill: '.12' }
		], labels, 150)
	]);
	return card('在线终端状态', body, badge(samples.length >= 2 ? '实时总流量波形' : '每秒连接趋势', 'muted'));
}

function signal_level(dbm) {
	if (dbm == null || isNaN(dbm))
		return { text: '--', pct: 0, cls: 'muted' };
	if (dbm >= -55) return { text: dbm + ' dBm · 极强', pct: 100, cls: 'ok' };
	if (dbm >= -67) return { text: dbm + ' dBm · 良好', pct: 75, cls: 'ok' };
	if (dbm >= -75) return { text: dbm + ' dBm · 一般', pct: 50, cls: 'warn' };
	return { text: dbm + ' dBm · 较弱', pct: 25, cls: 'bad' };
}

function render_wlan(d) {
	var ex = d.extras || {}, bands = ex.wireless_bands || {};
	var wired = bands.wired != null ? bands.wired : (ex.wired_clients || 0);
	var w24 = bands['2.4g'] || 0, w5 = bands['5g'] || 0, w6 = bands['6g'] || 0, wunk = bands.unknown || 0;
	var wireless = bands.wireless != null ? bands.wireless : (ex.wireless_clients || 0);
	var signals = bands.signals || [];
	var tiles = [
		['有线用户', wired + ' 个', 'wired'],
		['2.4G 用户', w24 + ' 个', 'band'],
		['5G 用户', w5 + ' 个', 'band']
	];
	if (w6 > 0)
		tiles.push(['6G 用户', w6 + ' 个', 'band']);
	else if (wunk > 0)
		tiles.push(['其他无线', wunk + ' 个', 'band']);
	else
		tiles.push(['无线合计', wireless + ' 个', 'band']);
	var grid = E('div', { 'class': 'ikuai-wireless-stats' });
	for (var i = 0; i < tiles.length; i++)
		grid.appendChild(E('div', { 'class': 'ikuai-wireless-tile ' + tiles[i][2] }, [
			E('b', {}, [tiles[i][1]]), E('span', {}, [tiles[i][0]])
		]));
	var list = E('div', { 'class': 'ikuai-signal-list' });
	if (signals.length) {
		for (var j = 0; j < signals.length; j++) {
			var s = signals[j], lv = signal_level(s.signal);
			list.appendChild(E('div', { 'class': 'ikuai-signal-row' }, [
				E('span', { 'class': 'ikuai-signal-name', title: s.name }, [s.name]),
				E('span', { 'class': 'ikuai-signal-band' }, [(s.band || '无线').toUpperCase()]),
				E('span', { 'class': 'ikuai-signal-bar' }, [E('i', { style: 'width:' + lv.pct + '%' })]),
				E('b', { 'class': lv.cls }, [lv.text])
			]));
		}
	} else {
		list.appendChild(E('div', { 'class': 'ikuai-signal-empty' }, [
			'当前未检测到无线客户端信号 · 所有在线终端均为有线接入'
		]));
	}
	var body = E('div', { 'class': 'ikuai-wireless' }, [grid, list]);
	return card('终端状态', body, E('div', { 'class': 'fcm-card-extra' }, [
		badge('有线 ' + wired + ' · 无线 ' + wireless, 'info'),
		more_link('查看更多', URL_CLIENTS)
	]));
}

function render_accumulated(d) {
	var t = d.traffic || {}, ex = d.extras || {};
	var hourly = t.hourly || [], daily = ex.daily || [], dates = ex.dates || [];
	var is24 = state.range == '24h';
	var down = [], up = [], labels = [];
	if (is24) {
		for (var i = 0; i < hourly.length; i++) {
			down.push(Number(hourly[i][1]) || 0);
			up.push(Number(hourly[i][0]) || 0);
			var h = i % 24;
			labels.push((h < 10 ? '0' : '') + h + ':00');
		}
	} else {
		for (var j = 0; j < daily.length; j++) {
			down.push(Number(daily[j][1]) || 0);
			up.push(Number(daily[j][0]) || 0);
			labels.push((dates[j] || '').slice(5) || ('D' + (j + 1)));
		}
	}
	var sumDown = 0, sumUp = 0;
	for (var k = 0; k < down.length; k++) { sumDown += down[k]; sumUp += up[k]; }
	var tabs = E('div', { 'class': 'ikuai-tabs' });
	var opts = [['24h', '24小时'], ['7d', '7天']];
	for (var m = 0; m < opts.length; m++) {
		(function(opt) {
			tabs.appendChild(E('button', {
				'class': 'ikuai-tab ' + (state.range == opt[0] ? 'active' : ''),
				'click': function() { state.range = opt[0]; refresh(); }
			}, [opt[1]]));
		})(opts[m]);
	}
	var body = E('div', {}, [
		bar_chart(labels, down, up),
		E('div', { 'class': 'ikuai-acc-foot' }, [
			E('span', {}, ['总计 ', E('b', {}, [fmt_bytes(sumDown + sumUp)])]),
			E('span', {}, ['下行流量 ', E('b', {}, [fmt_bytes(sumDown)])]),
			E('span', {}, ['上行流量 ', E('b', {}, [fmt_bytes(sumUp)])])
		])
	]);
	// Hourly totals are MB-scale so their 3s delta is invisible; overlay a live rate wave.
	if (is24 && (t.samples || []).length >= 2) {
		var wv = rate_wave(t.samples, true);
		var mini = line_chart([
			{ name: '实时总速率', color: 'var(--ik-blue)', values: wv.down, fill: '.14' }
		], wv.labels, 100);
		mini.setAttribute('class', 'ikuai-chart ikuai-chart-mini');
		body.appendChild(E('div', { 'class': 'ikuai-mini-wave' }, [
			E('span', { 'class': 'ikuai-mini-title' }, ['实时速率（字节 / 秒）']),
			mini
		]));
	}
	return card('累计流量', body, tabs);
}

function render_app_blocks(d) {
	if (!W)
		return E('div', { 'class': 'ikuai-app-blocks fcm-dash' });
	var legend = E('div', { 'class': 'fcm-legend' }, [
		E('span', {}, [E('i', { style: 'background:var(--fcm-blue)' }), '上行']),
		E('span', {}, [E('i', { style: 'background:var(--fcm-green)' }), '下行'])
	]);
	var users = (d.user_top || []).slice(0, 10);
	return E('div', { 'class': 'ikuai-app-blocks fcm-dash' }, [
		E('div', { 'class': 'fcm-two' }, [
			W.card('APP 实时分布', W.donut(d.class_durations), E('small', {}, ['按访问次数归类'])),
			W.card('用户流量 Top10', W.user_top(users), card_extra('', URL_APPFILTER, '查看更多'))
		]),
		W.table_card(users, { title: '设备流量 Top10', limit: 10, extra: more_link('查看更多', URL_APPFILTER) }),
		W.card('正在访问', W.app_row(d.active_apps), card_extra('按访问记录统计', URL_APPFILTER, '查看更多')),
		E('div', { 'class': 'ikuai-app-pair' }, [
			W.frequent_apps_card(d.frequent_apps || [], more_link('查看更多', URL_APPFILTER)),
			W.frequent_card(d.frequent_domains || [], d.frequent_apps || [], d.user_top || [], more_link('查看更多', URL_APPFILTER))
		])
	]);
}

function render_content() {
	var d = state.data || {};
	var parts = [
		render_topbar(d),
		E('div', { 'class': 'ikuai-grid ik-3' }, [render_overview(d), render_interfaces(d), render_wan(d)]),
		E('div', { 'class': 'ikuai-grid ik-2' }, [render_wan_traffic(d), render_accumulated(d)]),
		E('div', { 'class': 'ikuai-grid ik-2' }, [render_clients(d), render_wlan(d)]),
		render_app_blocks(d),
		E('div', { 'class': 'ikuai-foot' }, [
			E('span', {}, ['数据来源：MaoFan Telemetry + ' + ((d.source && d.source.feature_rules) || 0) + ' 条域名特征规则 + OAF']),
			E('span', {}, ['自动刷新：3 秒 · 最近更新 ' + (state.last_update || '--:--:--')])
		])
	];
	return E('div', { 'class': 'mf-dashboard maf-appfilter ikuai-home' }, parts);
}

function refresh() {
	return callDashboard().then(function(res) {
		state.data = res || {};
		state.last_update = now_hms();
		var node = render_content();
		if (state.container && state.container.parentNode)
			state.container.parentNode.replaceChild(node, state.container);
		state.container = node;
	}).catch(function(err) {
		ui.showNotification('无法读取系统概览数据：' + err, 'error');
	});
}

return view.extend({
	load: function() {
		return Promise.all([callDashboard(), L.require('maofan/appfilter-widgets')]);
	},
	render: function(data) {
		ensureCss();
		W = (data && data[1]) || null;
		try {
			var sm = L.require('maofan/settings-modal');
			if (sm && typeof sm.then === 'function') sm.then(function(m) { m.attach(); });
			else if (sm) sm.attach();
		} catch (e) {}
		state.data = (data && data[0]) || {};
		state.last_update = now_hms();
		state.container = render_content();
		poll.add(function() { return refresh(); }, 3);
		return state.container;
	},
	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
