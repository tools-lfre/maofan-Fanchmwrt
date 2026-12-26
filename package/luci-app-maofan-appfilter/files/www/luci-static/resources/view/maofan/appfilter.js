'use strict';
'require view';
'require rpc';
'require ui';
'require poll';

function ensureCss() {
	var href = typeof L.resource === 'function'
		? L.resource('maofan/appfilter.css')
		: (L.resource || '/luci-static/resources') + '/maofan/appfilter.css';
	if (document.querySelector('link[rel="stylesheet"][href="' + href + '"]'))
		return;
	document.head.appendChild(E('link', { 'rel': 'stylesheet', 'href': href }));
}

var callDashboard = rpc.declare({
	object: 'maofan-appfilter',
	method: 'dashboard',
	expect: {}
});

var callSnapshot = rpc.declare({
	object: 'maofan-appfilter',
	method: 'snapshot',
	expect: {}
});

var callVisitList = rpc.declare({
	object: 'maofan-appfilter',
	method: 'visit_list',
	params: ['page', 'page_size', 'mac'],
	expect: {}
});

var W = null;

var state = {
	data: {}, snapshot: null, visits: null,
	mac: '', page: 1, container: null
};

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

function fmt_duration(sec) {
	sec = Math.max(0, Math.floor(Number(sec) || 0));
	if (sec < 60) return sec + 's';
	if (sec < 3600) return Math.floor(sec / 60) + 'm ' + (sec % 60) + 's';
	return Math.floor(sec / 3600) + 'h ' + Math.floor((sec % 3600) / 60) + 'm';
}

function fmt_time(ts) {
	ts = Number(ts) || 0;
	if (!ts) return '--';
	var d = new Date(ts * 1000);
	function p(v) { return v < 10 ? '0' + v : '' + v; }
	return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) +
		' ' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
}

function svg_el(tag, attrs) {
	var el = document.createElementNS('http://www.w3.org/2000/svg', tag);
	for (var k in attrs)
		el.setAttribute(k, String(attrs[k]));
	return el;
}

function kpi(label, value, cls) {
	return E('div', { 'class': 'fcm-kpi' }, [
		E('div', { 'class': 'fcm-kpi-label' }, [label]),
		E('div', { 'class': 'fcm-kpi-value ' + (cls || '') }, [String(value)])
	]);
}

function card(title, body, extra) {
	var head = E('div', { 'class': 'fcm-card-title' }, [E('span', {}, [title])]);
	if (extra) head.appendChild(extra);
	return E('div', { 'class': 'fcm-card' }, [head, body]);
}

function kv(label, value, cls) {
	return E('div', { 'class': 'fcm-kv' }, [
		E('span', {}, [label]),
		E('span', { 'class': cls || '' }, [String(value == null || value === '' ? '--' : value)])
	]);
}

function ring(pct, label, green) {
	pct = Math.max(0, Math.min(100, Number(pct) || 0));
	var r = 22, c = 2 * Math.PI * r;
	var svg = svg_el('svg', { 'class': 'fcm-ring ' + (green ? 'green' : ''), viewBox: '0 0 54 54' });
	svg.appendChild(svg_el('circle', { 'class': 'bg', cx: 27, cy: 27, r: r }));
	svg.appendChild(svg_el('circle', {
		'class': 'fg', cx: 27, cy: 27, r: r,
		'stroke-dasharray': c.toFixed(1),
		'stroke-dashoffset': (c * (100 - pct) / 100).toFixed(1)
	}));
	return E('div', { 'class': 'fcm-ring-box' }, [
		svg,
		E('div', { 'class': 'fcm-ring-text' }, [pct + '%']),
		E('label', {}, [label])
	]);
}

function traffic_chart(data) {
	var hourly = (data && data.hourly) || [];
	var w = 720, h = 152, pad = 8;
	var svg = svg_el('svg', { 'class': 'fcm-chart-svg', viewBox: '0 0 ' + w + ' ' + h });
	for (var g = 0; g <= 4; g++) {
		var y = pad + (h - 2 * pad) * g / 4;
		svg.appendChild(svg_el('line', {
			x1: pad, y1: y, x2: w - pad, y2: y,
			stroke: 'var(--fcm-border)', 'stroke-dasharray': '3 4', 'stroke-width': 1
		}));
	}
	if (!hourly.length)
		return svg;

	var maxv = 1;
	for (var i = 0; i < hourly.length; i++)
		maxv = Math.max(maxv, Number(hourly[i][0]) || 0, Number(hourly[i][1]) || 0);
	var n = hourly.length;
	function coords(idx) {
		return pad + (w - 2 * pad) * idx / Math.max(1, n - 1);
	}
	function path_of(pos, fill) {
		var d = '';
		for (var j = 0; j < n; j++) {
			var v = Number(hourly[j][pos]) || 0;
			var x = coords(j), y = h - pad - (h - 2 * pad) * (v / maxv);
			d += (j ? ' L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1);
		}
		if (fill)
			d += ' L' + coords(n - 1).toFixed(1) + ' ' + (h - pad) + ' L' + coords(0).toFixed(1) + ' ' + (h - pad) + ' Z';
		return d;
	}
	svg.appendChild(svg_el('path', { d: path_of(0, true), fill: 'var(--fcm-green)', 'fill-opacity': '.18' }));
	svg.appendChild(svg_el('path', { d: path_of(1, true), fill: 'var(--fcm-purple)', 'fill-opacity': '.20' }));
	svg.appendChild(svg_el('path', { d: path_of(0, false), fill: 'none', stroke: 'var(--fcm-green)', 'stroke-width': 1.8 }));
	svg.appendChild(svg_el('path', { d: path_of(1, false), fill: 'none', stroke: 'var(--fcm-purple)', 'stroke-width': 1.8 }));
	return svg;
}

function url_card(urls) {
	var box = E('div', { 'class': 'fcm-url-list' });
	if (!urls || !urls.length) {
		box.appendChild(E('div', { 'class': 'fcm-empty' }, ['暂无访问 URL']));
	} else {
		for (var i = 0; i < urls.length; i++) {
			var u = urls[i];
			box.appendChild(E('div', { 'class': 'fcm-url-item', title: u.url }, [
				u.app ? E('b', {}, ['[' + u.app + '] ']) : '',
				E('span', {}, [u.url])
			]));
		}
	}
	return card('活跃 URL', box, E('small', {}, [(urls || []).length + ' 条']));
}

function client_name(c) {
	return c.nickname || c.hostname || c.ip || c.mac;
}

function build_history_card(visits, filter_mac, page, on_filter, on_page) {
	var select = E('select', { 'class': 'maf-select', 'change': function(ev) {
		on_filter(ev.target.value);
	} }, [E('option', { 'value': '' }, ['全部终端'])]);

	var seen = {};
	var clients = state.snapshot ? (state.snapshot.clients || []) : [];
	for (var i = 0; i < clients.length; i++) {
		var c = clients[i];
		if (!seen[c.mac]) {
			seen[c.mac] = true;
			var opt = E('option', { 'value': c.mac }, [client_name(c)]);
			if (c.mac === filter_mac) opt.selected = true;
			select.appendChild(opt);
		}
	}

	var rows = [];
	var list = visits && visits.list ? visits.list : [];
	for (var j = 0; j < list.length; j++) {
		var v = list[j];
		var info = [];
		if (v.app) info.push(v.app);
		if (v.class) info.push(v.class);
		if (v.url) info.push(v.url);
		if (!info.length) info.push('app_id ' + (v.app_id || 0));

		rows.push(E('div', { 'class': 'maf-row' }, [
			E('div', { 'class': 'maf-row-main' }, [
				E('div', { 'class': 'maf-row-name' }, [v.hostname || v.mac || '--']),
				E('div', { 'class': 'maf-row-sub maf-url' }, [info.join('  |  ')])
			]),
			E('div', { 'class': 'maf-row-side' }, [
				E('div', { 'class': 'maf-row-sub' }, [fmt_time(v.latest_time)]),
				E('div', { 'class': 'maf-row-sub' }, [fmt_duration(v.total_time)])
			])
		]));
	}

	var total_pages = visits && visits.total_pages ? visits.total_pages : 1;
	var pager = E('div', { 'class': 'maf-tools' }, [
		E('button', { 'class': 'cbi-button', 'disabled': page <= 1, 'click': function() { on_page(page - 1); } }, ['上一页']),
		E('span', { 'class': 'maf-row-sub' }, [page + ' / ' + total_pages]),
		E('button', { 'class': 'cbi-button', 'disabled': page >= total_pages, 'click': function() { on_page(page + 1); } }, ['下一页'])
	]);

	return E('div', { 'class': 'maf-card', style: 'margin-top:6px' }, [
		E('div', { 'class': 'maf-card-head' }, [
			E('div', { 'class': 'maf-card-title' }, ['上网行为与 URL 记录']),
			E('div', { 'class': 'maf-tools' }, [select, pager])
		]),
		rows.length ? E('div', {}, rows) : E('div', { 'class': 'fcm-empty' }, ['暂无访问记录；启用 OAF / FanchmWrt DPI 并产生 LAN 流量后自动出现'])
	]);
}

function detail_section() {
	var s = state.snapshot || {};
	var src = state.data.source || {};
	var details = E('details', { 'class': 'fcm-details' });
	details.appendChild(E('summary', {}, ['详细访问记录与诊断']));
	details.appendChild(E('div', { 'class': 'fcm-card' }, [
		E('div', { 'class': 'fcm-kv' }, [E('span', {}, ['OAF 引擎']), E('span', {}, [(s.engine && s.engine.version) || '--'])]),
		E('div', { 'class': 'fcm-kv' }, [E('span', {}, ['OAF 状态']), E('span', {}, [s.enabled ? '已开启' : '未开启'])]),
		E('div', { 'class': 'fcm-kv' }, [E('span', {}, ['数据源']), E('span', {}, [
			'DNS ' + (src.dns_records || 0) + ' · OAF ' + (src.oaf_records || 0) + ' · 特征规则 ' + (src.feature_rules || 0)
		])])
	]));
	details.appendChild(build_history_card(state.visits, state.mac, state.page,
		function(mac) {
			state.mac = mac || '';
			state.page = 1;
			refresh();
		},
		function(page) {
			state.page = Math.max(1, page);
			refresh();
		}
	));
	return details;
}

function render_content() {
	var d = state.data || {};
	var k = d.kpi || {}, s = d.status || {}, sys = d.system || {}, net = d.network || {};
	var t = d.traffic || {}, lr = t.latest_rate || {};

	var parts = [];
	parts.push(E('div', { 'class': 'fcm-crumb' }, [
		E('span', { 'class': 'fcm-crumb-dot' }),
		E('span', {}, ['>']),
		E('b', {}, ['仪表盘']),
		E('span', {}, ['· 应用与上网行为'])
	]));

	parts.push(E('div', { 'class': 'fcm-kpis' }, [
		kpi('联网状态', k.online ? '已联网' : '离线', k.online ? 'ok' : 'off'),
		kpi('活跃APP', k.active_apps || 0),
		kpi('在线用户', k.online_users || 0),
		kpi('连接数', k.connections || 0),
		kpi('今日流量', fmt_bytes(k.today_bytes))
	]));

	var legend = E('div', { 'class': 'fcm-legend' }, [
		E('span', {}, [E('i', { style: 'background:var(--fcm-blue)' }), '上行']),
		E('span', {}, [E('i', { style: 'background:var(--fcm-purple)' }), '下行'])
	]);
	var traffic_card = card('流量统计 (wan)',
		E('div', {}, [
			traffic_chart(t),
			E('div', { 'class': 'fcm-chart-foot' }, [
				E('span', {}, ['上行 ' + fmt_rate(lr.tx)]),
				E('span', {}, ['下行 ' + fmt_rate(lr.rx)])
			])
		]), legend);

	var side = E('div', { 'class': 'fcm-side' });
	side.appendChild(card('系统信息', E('div', {}, [
		kv('主机名', sys.hostname || 'OpenWrt'),
		kv('设备型号', sys.model),
		kv('固件版本', sys.release),
		kv('内核版本', sys.kernel || 'Linux'),
		kv('运行时间', sys.uptime_text)
	])));
	side.appendChild(card('运行状态', E('div', { 'class': 'fcm-rings' }, [
		ring(s.cpu, 'CPU'), ring(s.memory, '内存', true)
	])));
	side.appendChild(card('网络', E('div', {}, [
		kv('LAN', net.lan_ip), kv('WAN', net.wan_ip),
		kv('网关', net.gateway),
		kv('DNS', (net.dns || []).join(', '))
	])));
	var port_items = E('div', {});
	for (var p = 0; p < (net.ports || []).length; p++) {
		var pt = net.ports[p];
		port_items.appendChild(kv(pt.label || pt.name,
			(pt.up ? '已连接' : '未连接') + ' · ' + ((pt.speed || 0) / 1000) + 'Gbps',
			pt.up ? 'fcm-ok' : 'fcm-bad'));
	}
	if ((net.ports || []).length) side.appendChild(card('端口状态', port_items));
	side.appendChild(card('磁盘空间', E('div', {}, [
		kv('可用', fmt_bytes(s.disk_avail) + ' / ' + fmt_bytes(s.disk_total)),
		E('div', { 'class': 'fcm-bar ' + (s.disk > 80 ? 'warn' : '') }, [
			E('i', { style: 'width:' + Math.min(100, s.disk || 0) + '%' })
		])
	])));
	side.appendChild(url_card(d.active_urls || []));

	var left = E('div', { 'class': 'fcm-left' }, [
		traffic_card,
		W.frequent_card(d.frequent_domains || [], d.frequent_apps || [], d.user_top || []),
		W.frequent_apps_card(d.frequent_apps || [])
	]);
	parts.push(E('div', { 'class': 'fcm-row' }, [left, side]));
	parts.push(card('正在访问', W.app_row(d.active_apps), E('small', {}, ['按访问记录统计'])));
	parts.push(E('div', { 'class': 'fcm-two' }, [
		card('APP 使用时长分布', W.donut(d.class_durations), E('small', {}, ['按访问次数归类'])),
		card('用户流量 Top8', W.user_top(d.user_top),
			E('div', { 'class': 'fcm-legend' }, [
				E('span', {}, [E('i', { style: 'background:var(--fcm-blue)' }), '上行']),
				E('span', {}, [E('i', { style: 'background:var(--fcm-green)' }), '下行'])
			]))
	]));
	parts.push(W.table_card(d.user_top || []));
	parts.push(detail_section());
	parts.push(E('div', { 'class': 'fcm-foot' }, [
		E('span', {}, ['数据来源：MaoFan Telemetry + OAF / 域名特征库（' + ((d.source && d.source.feature_rules) || 0) + ' 条规则）']),
		E('span', {}, ['更新于 ' + fmt_time(d.updated)])
	]));

	return E('div', { 'class': 'mf-dashboard maf-appfilter fcm-dash' }, parts);
}

function refresh() {
	return Promise.all([
		callDashboard(),
		callSnapshot(),
		callVisitList({ page: state.page, page_size: 20, mac: state.mac })
	]).then(function(res) {
		state.data = res[0] || {};
		state.snapshot = res[1] || {};
		state.visits = res[2] || {};
		var node = render_content();
		if (state.container && state.container.parentNode)
			state.container.parentNode.replaceChild(node, state.container);
		state.container = node;
	}).catch(function(err) {
		ui.showNotification('无法读取仪表盘数据：' + err, 'error');
	});
}

return view.extend({
	load: function() {
		return Promise.all([
			callDashboard(),
			callSnapshot(),
			callVisitList({ page: 1, page_size: 20, mac: '' }),
			L.require('maofan/appfilter-widgets')
		]);
	},
	render: function(data) {
		ensureCss();
		W = data[3] || null;
		try {
			var sm = L.require('maofan/settings-modal');
			if (sm && typeof sm.then === 'function') sm.then(function(m) { m.attach(); });
			else if (sm) sm.attach();
		} catch (e) {}
		state.data = data[0] || {};
		state.snapshot = data[1] || {};
		state.visits = data[2] || {};
		state.container = render_content();
		poll.add(function() { return refresh(); }, 8);
		return state.container;
	},
	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
