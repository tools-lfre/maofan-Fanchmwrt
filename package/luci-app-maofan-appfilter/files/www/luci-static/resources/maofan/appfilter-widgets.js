'use strict';
'require baseclass';

/* Shared FanchmWrt-style application analysis widgets.
 * Used by both the iKuai 4.0 home dashboard and the "应用与上网行为" view,
 * so ranking bars, donut and device table stay identical across pages.
 */

var PALETTE = ['#3167d5', '#2dbf88', '#7c5cff', '#f59e0b', '#e5484d', '#06b6d4', '#ec4899', '#84cc16', '#f97316', '#6366f1'];

/* Resolve the real color favicon of every visited domain (same as browser tabs).
 * No built-in marks, no monogram fallback: only the site's own icon is shown.
 * Cached per host so the 3-second dashboard refresh never repeats requests. */
var FAVICON_CACHE = {};
var FAVICON_WAIT = {};

function favicon_host(value) {
	var m = String(value || '').trim().toLowerCase()
		.match(/^([a-z0-9-]+(?:\.[a-z0-9-]+)+)(?::\d+)?(?:\/|$)/);
	return m ? m[1] : '';
}

var FAVICON_ACTIVE = 0;
var FAVICON_PENDING = [];
var FAVICON_MAX = 6;

function favicon_pump() {
	while (FAVICON_ACTIVE < FAVICON_MAX && FAVICON_PENDING.length) {
		var job = FAVICON_PENDING.shift();
		FAVICON_ACTIVE++;
		job(function() {
			FAVICON_ACTIVE--;
			favicon_pump();
		});
	}
}

function favicon_urls(host) {
	var parts = host.split('.');
	var root = parts.length > 2 ? parts.slice(-2).join('.') : host;
	var out = ['https://favicon.im/' + host];
	if (root != host)
		out.push('https://favicon.im/' + root);
	out.push('https://' + host + '/favicon.ico');
	if (root != host)
		out.push('https://' + root + '/favicon.ico');
	return out;
}

function resolve_favicon(host, cb) {
	if (!host) {
		cb(null);
		return;
	}
	var hit = FAVICON_CACHE[host];
	if (hit) {
		cb(hit.url || null);
		return;
	}
	if (FAVICON_WAIT[host]) {
		FAVICON_WAIT[host].push(cb);
		return;
	}
	FAVICON_WAIT[host] = [cb];
	FAVICON_PENDING.push(function(release) {
		var urls = favicon_urls(host), idx = 0;
		function done(url) {
			FAVICON_CACHE[host] = url ? { url: url } : { fail: true };
			var waiting = FAVICON_WAIT[host] || [];
			delete FAVICON_WAIT[host];
			for (var j = 0; j < waiting.length; j++)
				waiting[j](url);
			release();
		}
		function next() {
			if (idx >= urls.length) {
				done(null);
				return;
			}
			var url = urls[idx++];
			var img = new Image();
			var settled = false;
			var timer = setTimeout(function() { finish(false); }, 3000);
			function finish(ok) {
				if (settled) return;
				settled = true;
				clearTimeout(timer);
				img.onload = img.onerror = null;
				if (ok) done(url);
				else next();
			}
			img.referrerPolicy = 'no-referrer';
			img.onload = function() {
				finish((img.naturalWidth || 0) >= 16 && (img.naturalHeight || 0) >= 16);
			};
			img.onerror = function() { finish(false); };
			img.src = url;
		}
		next();
	});
	favicon_pump();
}

function fmt_bytes(n) {
	n = Number(n) || 0;
	if (n < 1024) return n + ' B';
	if (n < 1048576) return (n / 1024).toFixed(1) + ' KB';
	if (n < 1073741824) return (n / 1048576).toFixed(1) + ' MB';
	return (n / 1073741824).toFixed(2) + ' GB';
}

function svg_el(tag, attrs) {
	var el = document.createElementNS('http://www.w3.org/2000/svg', tag);
	for (var k in attrs)
		el.setAttribute(k, String(attrs[k]));
	return el;
}

function card(title, body, extra) {
	var head = E('div', { 'class': 'fcm-card-title' }, [E('span', {}, [title])]);
	if (extra) head.appendChild(extra);
	return E('div', { 'class': 'fcm-card' }, [head, body]);
}

function app_row(apps) {
	if (!apps || !apps.length)
		return E('div', { 'class': 'fcm-empty' }, ['暂无应用访问记录。开启 dnsmasq 查询日志或安装 OAF 增强特征库后即可在此显示终端正在访问的应用。']);
	var row = E('div', { 'class': 'fcm-apps' });
	for (var i = 0; i < apps.length; i++) {
		var a = apps[i];
		var icon = E('div', { 'class': 'fcm-app-icon' });
		row.appendChild(E('div', { 'class': 'fcm-app-item', title: a.app + (a.class ? ' · ' + a.class : '') + ' (' + a.count + ')' }, [
			icon,
			E('div', { 'class': 'fcm-app-name' }, [a.app])
		]));
		/* Mount before resolving: cached URLs answer synchronously and would be
		 * dropped by the !el.parentNode guard if called before appendChild. */
		var fhost = favicon_host(a.domain || a.url || a.app);
		if (fhost) {
			(function(el, label) {
				resolve_favicon(fhost, function(url) {
					if (!url || !el.parentNode)
						return;
					el.className = 'fcm-app-icon fcm-app-logo fcm-app-favicon';
					el.style.background = '';
					el.textContent = '';
					var img = document.createElement('img');
					img.src = url;
					img.alt = label;
					img.referrerPolicy = 'no-referrer';
					el.appendChild(img);
				});
			})(icon, a.app || fhost);
		}
	}
	return row;
}

function donut(classes) {
	if (!classes || !classes.length)
		return E('div', { 'class': 'fcm-empty' }, ['暂无分类时长数据']);
	var total = 0;
	for (var i = 0; i < classes.length; i++) total += Number(classes[i].count) || 0;
	if (!total) total = 1;
	var r = 54, c = 2 * Math.PI * r, acc = 0;
	var svg = svg_el('svg', { 'class': 'fcm-donut', viewBox: '0 0 150 150' });
	svg.appendChild(svg_el('circle', { cx: 75, cy: 75, r: r, stroke: 'var(--fcm-border)' }));
	for (var j = 0; j < classes.length; j++) {
		var frac = (Number(classes[j].count) || 0) / total;
		var len = c * frac;
		svg.appendChild(svg_el('circle', {
			cx: 75, cy: 75, r: r, stroke: PALETTE[j % PALETTE.length],
			'stroke-dasharray': len.toFixed(1) + ' ' + (c - len).toFixed(1),
			'stroke-dashoffset': (-acc).toFixed(1)
		}));
		acc += len;
	}
	var labels = E('div', { 'class': 'fcm-donut-labels' });
	for (var k = 0; k < classes.length; k++) {
		labels.appendChild(E('div', { 'class': 'fcm-donut-label' }, [
			E('i', { style: 'background:' + PALETTE[k % PALETTE.length] }),
			E('span', {}, [classes[k].name]),
			E('b', {}, [classes[k].count])
		]));
	}
	return E('div', { 'class': 'fcm-donut-wrap' }, [svg, labels]);
}

function user_top(rows) {
	if (!rows || !rows.length)
		return E('div', { 'class': 'fcm-empty' }, ['暂无终端流量数据']);
	var max = 1;
	for (var i = 0; i < rows.length; i++)
		max = Math.max(max, Number(rows[i].total_bytes) || 0);
	var box = E('div', {});
	for (var j = 0; j < rows.length; j++) {
		var r = rows[j];
		var up = Number(r.up_bytes) || 0, down = Number(r.down_bytes) || 0;
		var scale = function(w) { return Math.max(0, Math.round((Number(w) || 0) * 100 / max)); };
		box.appendChild(E('div', { 'class': 'fcm-top-row' }, [
			E('div', { 'class': 'fcm-top-rank' }, [String(j + 1)]),
			E('div', {}, [
				E('div', { 'class': 'fcm-top-name' }, [
					E('span', { title: r.name + ' · ' + r.ip }, [r.name + ' (' + fmt_bytes(up + down) + ')']),
					E('em', {}, [r.url || r.app || ''])
				]),
				E('div', { 'class': 'fcm-top-track' }, [
					E('i', { 'class': 'up', style: 'width:' + scale(up) + '%' }),
					E('i', { 'class': 'down', style: 'width:' + scale(down) + '%' })
				])
			])
		]));
	}
	return box;
}

function table_card(rows, opts) {
	opts = opts || {};
	var list = (rows || []).slice(0, opts.limit || 8);
	var cols = ['设备', 'IP', '上行量', '下载量', '连接数', '最近APP', '最近URL'];
	var t = E('table', { 'class': 'fcm-table' });
	var thead = E('thead', {}), tr = E('tr', {});
	for (var i = 0; i < cols.length; i++) tr.appendChild(E('th', {}, [cols[i]]));
	thead.appendChild(tr); t.appendChild(thead);
	var tbody = E('tbody', {});
	for (var j = 0; j < list.length; j++) {
		var r = list[j], line = E('tr', {});
		var cells = [
			E('span', { title: r.name + ' · ' + r.mac }, [r.name]),
			r.ip, fmt_bytes(r.up_bytes), fmt_bytes(r.down_bytes), String(r.conns || 0),
			r.app || '--',
			r.url ? E('span', { 'class': 'fcm-url-link', title: r.url }, [r.url]) : '--'
		];
		for (var k = 0; k < cells.length; k++) {
			var txt = typeof cells[k] == 'string' ? cells[k] : '';
			line.appendChild(E('td', { title: txt }, [cells[k]]));
		}
		tbody.appendChild(line);
	}
	t.appendChild(tbody);
	return E('div', { 'class': 'fcm-card', style: 'overflow-x:auto' }, [
		E('div', { 'class': 'fcm-card-title' }, [
			E('span', {}, [opts.title || '设备流量 Top8']),
			E('div', { 'class': 'fcm-card-extra' }, [
				E('small', {}, ['按今日流量排序']),
				opts.extra || ''
			])
		]),
		t
	]);
}

function frequent_card(domains, apps, clients, extra) {
	var list = (domains && domains.length) ? domains : (apps || []).map(function(a) {
		return { domain: a.app, app: a.app, class: a.class, count: a.count, mac: '' };
	});
	var names = {};
	for (var i = 0; i < (clients || []).length; i++)
		names[clients[i].mac] = clients[i].name;
	var max = 1;
	for (var j = 0; j < list.length; j++)
		max = Math.max(max, Number(list[j].count) || 0);
	var box = E('div', { 'class': 'fcm-freq-list' });
	if (!list.length) {
		box.appendChild(E('div', { 'class': 'fcm-empty' }, ['暂无频繁访问记录；终端通过路由器 DNS 上网后会自动统计域名频次']));
	} else {
		for (var k = 0; k < list.length; k++) {
			var r = list[k];
			var cnt = Number(r.count) || 1;
			var who = r.client || (r.mac ? (names[r.mac] || r.mac) : '');
			box.appendChild(E('div', {
				'class': 'fcm-freq-row',
				title: r.domain + (r.app ? ' · ' + r.app : '') + (r.class ? ' · ' + r.class : '') + (who ? ' · ' + who : '') + ' · ' + cnt + ' 次'
			}, [
				E('i', { 'class': 'fcm-freq-bar', style: 'width:' + Math.max(4, Math.round(cnt * 100 / max)) + '%' }),
				E('span', { 'class': 'fcm-freq-rank' }, [String(k + 1)]),
				E('span', { 'class': 'fcm-freq-domain' }, [r.domain]),
				r.app ? E('span', { 'class': 'fcm-freq-app' }, [r.app]) : '',
				E('span', { 'class': 'fcm-freq-client' }, [who]),
				E('b', { 'class': 'fcm-freq-count' }, [cnt + ' 次'])
			]));
		}
	}
	return card('频繁访问域名 / 应用', box, E('div', { 'class': 'fcm-card-extra' }, [
		E('small', {}, ['按访问次数排序']), extra || ''
	]));
}

function frequent_apps_card(apps, extra) {
	var list = (apps || []).filter(function(a) { return !!a.app; });
	var max = 1;
	for (var i = 0; i < list.length; i++)
		max = Math.max(max, Number(list[i].count) || 0);
	var box = E('div', { 'class': 'fcm-appfreq-list' });
	if (!list.length) {
		box.appendChild(E('div', { 'class': 'fcm-empty' }, ['暂无应用频次统计']));
	} else {
		for (var j = 0; j < list.length; j++) {
			var r = list[j];
			var cnt = Number(r.count) || 1;
			box.appendChild(E('div', { 'class': 'fcm-appfreq-row' }, [
				E('span', { 'class': 'fcm-appfreq-name', title: r.app + (r.class ? ' · ' + r.class : '') }, [r.app]),
				E('div', { 'class': 'fcm-appfreq-track' }, [
					E('i', { style: 'width:' + Math.max(4, Math.round(cnt * 100 / max)) + '%' })
				]),
				E('b', {}, [cnt + ' 次'])
			]));
		}
	}
	return card('频繁访问应用', box, E('div', { 'class': 'fcm-card-extra' }, [
		E('small', {}, ['按识别次数排序']), extra || ''
	]));
}

return baseclass.extend({
	__init__: function() {},

	fmt_bytes: fmt_bytes,
	card: card,
	app_row: app_row,
	donut: donut,
	user_top: user_top,
	table_card: table_card,
	frequent_card: frequent_card,
	frequent_apps_card: frequent_apps_card
});
