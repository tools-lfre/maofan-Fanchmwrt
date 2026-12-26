'use strict';
import * as fs from 'fs';
import { connect } from 'ubus';
import { cursor } from 'uci';

const MAX_LIST = 200;
const MAX_URL = 512;
const MAX_PAGE = 1000;
const MAX_PAGE_SIZE = 200;
const PROC_CLIENT = '/proc/net/af_client';
const PROC_CONN = '/proc/net/af_conn';
const PROC_VISIT = '/proc/net/af_visit';
const SYS_ENABLE = '/proc/sys/oaf/enable';

const bus = connect();
const cfg = cursor();

function call(obj, method, args) {
	try {
		return bus.call(obj, method, args ?? {});
	} catch (e) {
		return null;
	}
}

function read_file(path) {
	try {
		return fs.readfile(path);
	} catch (e) {
		return null;
	}
}

function trim_str(v) {
	if (v == null)
		return '';
	return trim('' + v);
}

function is_nan_num(v) {
	return ('' + v) == 'NaN';
}

function clamp_int(v, fallback, min, max) {
	let n = +v;
	if (n == null || is_nan_num(n))
		return fallback;
	n = int(n);
	if (n < min)
		return min;
	if (n > max)
		return max;
	return n;
}

function norm_mac(v) {
	return lc(trim_str(v));
}

function parse_lines(raw) {
	if (!raw)
		return [];
	let out = [];
	for (let line in split(raw, '\n')) {
		line = trim_str(line);
		if (line != '')
			push(out, line);
	}
	return out;
}

function tokens(line, limit) {
	let out = [];
	let i = 0;
	let n = length(line);
	while (i < n && length(out) < limit) {
		while (i < n && (substr(line, i, 1) == ' ' || substr(line, i, 1) == '\t' || substr(line, i, 1) == '\r'))
			i++;
		if (i >= n)
			break;
		let start = i;
		while (i < n && substr(line, i, 1) != ' ' && substr(line, i, 1) != '\t' && substr(line, i, 1) != '\r')
			i++;
		push(out, substr(line, start, i - start));
	}
	return out;
}

function safe_url(v) {
	let s = trim_str(v);
	if (s == '' || s == 'none' || s == '-')
		return '';
	if (length(s) > MAX_URL)
		s = substr(s, 0, MAX_URL);
	return s;
}

function parse_proc_visits() {
	let lines = parse_lines(read_file(PROC_VISIT));
	let out = [];
	for (let i = 1; i < length(lines) && length(out) < MAX_LIST; i++) {
		let t = tokens(lines[i], 3);
		if (length(t) < 2)
			continue;
		let mac = norm_mac(t[0]);
		let appid = +t[1];
		if (mac == '' || is_nan_num(appid))
			continue;
		push(out, {
			mac: mac,
			app_id: appid,
			url: safe_url(length(t) > 2 ? t[2] : ''),
			source: 'proc'
		});
	}
	return out;
}

function parse_proc_clients() {
	let lines = parse_lines(read_file(PROC_CLIENT));
	let out = {};
	for (let i = 1; i < length(lines) && length(out) < MAX_LIST; i++) {
		let t = tokens(lines[i], 6);
		if (length(t) < 6)
			continue;
		let mac = norm_mac(t[1]);
		if (mac == '')
			continue;
		out[mac] = {
			id: +t[0],
			mac: mac,
			ip: t[2],
			ipv6: t[3],
			up_rate: +t[4] || 0,
			down_rate: +t[5] || 0
		};
	}
	return out;
}

function parse_proc_conns() {
	let lines = parse_lines(read_file(PROC_CONN));
	let out = [];
	for (let i = 1; i < length(lines) && length(out) < MAX_LIST; i++) {
		let t = tokens(lines[i], 10);
		if (length(t) < 10)
			continue;
		push(out, {
			id: +t[0],
			src_ip: t[1],
			dst_ip: t[2],
			src_port: +t[3],
			dst_port: +t[4],
			protocol: t[5],
			app_id: +t[6],
			drop: +t[7],
			inactive: +t[8],
			total_pkts: +t[9]
		});
	}
	return out;
}

function build_app_names(class_resp) {
	let names = {};
	let groups = [];
	let list = class_resp?.class_list ?? [];
	for (let grp in list) {
		let cname = trim_str(grp?.name);
		let apps = [];
		for (let entry in (grp?.app_list ?? [])) {
			let parts = split('' + entry, ',');
			let appid = +parts[0];
			let appname = trim_str(length(parts) > 1 ? parts[1] : '');
			if (!is_nan_num(appid) && appname != '') {
				names['' + appid] = { name: appname, class: cname };
				push(apps, { id: appid, name: appname });
			}
		}
		push(groups, { name: cname, apps: apps });
	}
	return { names: names, groups: groups };
}

function app_meta(names, appid) {
	let key = '' + (appid ?? 0);
	if (key == '0' || key == 'undefined')
		return { name: '', class: '' };
	return names[key] ?? { name: '', class: '' };
}

function normalize_clients(users_resp, dev_resp, proc_clients) {
	let out = [];
	if (users_resp?.data?.list) {
		for (let u in users_resp.data.list) {
			let mac = norm_mac(u?.mac);
			if (mac == '')
				continue;
			let pc = proc_clients[mac] ?? {};
			push(out, {
				mac: mac,
				ip: trim_str(u?.ip ?? pc.ip),
				ipv6: trim_str(u?.ipv6 ?? pc.ipv6),
				hostname: trim_str(u?.hostname),
				nickname: trim_str(u?.nickname),
				online: u?.online ? 1 : 0,
				active: u?.active ? 1 : 0,
				app_id: +u?.app_id || 0,
				app: trim_str(u?.app),
				url: safe_url(u?.url),
				up_rate: +u?.up_rate || +pc.up_rate || 0,
				down_rate: +u?.down_rate || +pc.down_rate || 0,
				today_up_bytes: +u?.today_up_bytes || 0,
				today_down_bytes: +u?.today_down_bytes || 0,
				today_active_minutes: +u?.today_active_minutes || 0,
				applist: u?.applist ?? []
			});
		}
	}
	else if (dev_resp?.devlist) {
		for (let d in dev_resp.devlist) {
			let mac = norm_mac(d?.mac);
			if (mac == '')
				continue;
			let pc = proc_clients[mac] ?? {};
			push(out, {
				mac: mac,
				ip: trim_str(d?.ip ?? pc.ip),
				ipv6: trim_str(d?.ipv6 ?? pc.ipv6),
				hostname: trim_str(d?.hostname),
				nickname: trim_str(d?.nickname),
				online: d?.online ? 1 : 0,
				active: 0,
				app_id: 0,
				app: '',
				url: '',
				up_rate: +pc.up_rate || 0,
				down_rate: +pc.down_rate || 0,
				today_up_bytes: 0,
				today_down_bytes: 0,
				today_active_minutes: 0,
				applist: d?.applist ?? []
			});
		}
	}
	else {
		for (let mac, pc in proc_clients) {
			push(out, {
				mac: mac,
				ip: trim_str(pc.ip),
				ipv6: trim_str(pc.ipv6),
				hostname: '',
				nickname: '',
				online: 1,
				active: 0,
				app_id: 0,
				app: '',
				url: '',
				up_rate: +pc.up_rate || 0,
				down_rate: +pc.down_rate || 0,
				today_up_bytes: 0,
				today_down_bytes: 0,
				today_active_minutes: 0,
				applist: []
			});
		}
	}
	return out;
}

function normalize_visit_item(item, names, mac_override) {
	let appid = +item?.app_id || +item?.id || +item?.appid || 0;
	let meta = app_meta(names, appid);
	let appname = trim_str(item?.appname ?? item?.app ?? item?.name ?? meta.name);
	let cls = trim_str(item?.class ?? meta.class);
	let url = safe_url(item?.url);
	let lt = +item?.lt || +item?.latest_time || +item?.end_time || 0;
	let ft = +item?.ft || +item?.first_time || +item?.start_time || 0;
	let tt = +item?.tt || +item?.total_time || +item?.duration || 0;
	if (lt > 0 && ft > 0 && tt <= 0)
		tt = lt - ft;
	return {
		mac: norm_mac(item?.mac ?? mac_override),
		hostname: trim_str(item?.hostname),
		app_id: appid,
		app: appname,
		class: cls,
		url: url,
		action: +item?.act ?? +item?.action ?? 0,
		online: item?.online ? 1 : 0,
		first_time: ft,
		latest_time: lt,
		total_time: tt,
		source: item?.source ?? 'ubus'
	};
}

function collect_snapshot(args) {
	let status = call('appfilter', 'get_oaf_status', {})?.data ?? {};
	let enabled = (+status?.enable || +status?.config_enable || +read_file(SYS_ENABLE) || 0) == 1;
	let users_resp = call('appfilter', 'get_all_users', { flag: 3, page: 1, page_size: 100 });
	let dev_resp = call('appfilter', 'dev_list', {});
	let class_resp = call('appfilter', 'class_list', {});
	let active_resp = call('appfilter', 'get_active_app_records', { page: 1, page_size: 50 });
	let visit_resp = call('appfilter', 'dev_visit_list', { page: 1, page_size: 50 });
	let class_time_resp = call('appfilter', 'app_class_visit_time', {});
	let visit_time_resp = call('appfilter', 'dev_visit_time', {});

	let proc_clients = parse_proc_clients();
	let proc_visits = parse_proc_visits();
	let proc_conns = parse_proc_conns();
	let names_info = build_app_names(class_resp);
	let names = names_info.names;
	let clients = normalize_clients(users_resp, dev_resp, proc_clients);

	for (let c in clients) {
		let meta = app_meta(names, c.app_id);
		if (c.app == '' && meta.name != '')
			c.app = meta.name;
		c.class = meta.class;
	}

	let active_apps = [];
	for (let a in (active_resp?.list ?? []))
		push(active_apps, normalize_visit_item(a, names));
	if (length(active_apps) == 0) {
		for (let v in (visit_resp?.list ?? []))
			push(active_apps, normalize_visit_item(v, names, visit_resp?.mac));
	}

	let history = [];
	for (let v in (visit_resp?.list ?? []))
		push(history, normalize_visit_item(v, names, visit_resp?.mac));
	for (let v in proc_visits)
		push(history, normalize_visit_item(v, names));

	history = filter(history, item => item.app_id > 0 || item.url != '' || item.latest_time > 0);
	history = slice(history, 0, MAX_LIST);

	let class_time = [];
	let ct = class_time_resp?.class_list ?? visit_time_resp?.class_list ?? [];
	for (let c in ct) {
		push(class_time, {
			type: +c?.type || 0,
			name: trim_str(c?.name),
			visit_time: +c?.visit_time || 0
		});
	}

	let visit_time = [];
	for (let v in (visit_time_resp?.list ?? [])) {
		let meta = app_meta(names, v?.id);
		push(visit_time, {
			app_id: +v?.id || 0,
			name: trim_str(v?.name ?? meta.name),
			class: meta.class,
			total_time: +v?.t || 0
		});
	}

	let url_count = 0;
	for (let h in history) {
		if (h.url != '')
			url_count++;
	}

	return {
		available: !!(status?.version || status?.engine_status || users_resp || dev_resp || length(history) > 0),
		enabled: enabled,
		engine: {
			version: trim_str(status?.version),
			engine_version: trim_str(status?.engine_version),
			kernel_version: trim_str(status?.kernel_version),
			engine_status: +status?.engine_status || 0,
			feature_mode: enabled ? 'fanchmwrt-enhanced-or-oaf' : 'disabled'
		},
		counts: {
			clients: length(clients),
			active_apps: length(active_apps),
			history: length(history),
			url_records: url_count,
			proc_conns: length(proc_conns),
			classes: length(names_info.groups)
		},
		clients: clients,
		active_apps: slice(active_apps, 0, MAX_LIST),
		history: history,
		class_time: slice(class_time, 0, MAX_LIST),
		visit_time: slice(visit_time, 0, MAX_LIST),
		proc_conns: proc_conns,
		class_groups: names_info.groups,
		updated: time()
	};
}

function collect_status() {
	let status = call('appfilter', 'get_oaf_status', {})?.data ?? {};
	let sys_enable = +read_file(SYS_ENABLE) || 0;
	return {
		available: !!(status?.version || status?.engine_status),
		enabled: (+status?.enable || +status?.config_enable || sys_enable) == 1,
		sys_enable: sys_enable,
		status: status,
		proc_files: {
			af_client: read_file(PROC_CLIENT) != null,
			af_conn: read_file(PROC_CONN) != null,
			af_visit: read_file(PROC_VISIT) != null
		}
	};
}

function collect_visit_list(args) {
	let page = clamp_int(args?.page, 1, 1, MAX_PAGE);
	let page_size = clamp_int(args?.page_size, 20, 1, MAX_PAGE_SIZE);
	let mac = norm_mac(args?.mac);
	let class_resp = call('appfilter', 'class_list', {});
	let names = build_app_names(class_resp).names;
	let items = [];

	let ubus_resp = mac != ''
		? call('appfilter', 'dev_visit_list', { mac: mac, page: page, page_size: page_size })
		: call('appfilter', 'dev_visit_list', { page: page, page_size: page_size });
	for (let v in (ubus_resp?.list ?? []))
		push(items, normalize_visit_item(v, names, ubus_resp?.mac ?? mac));

	for (let v in parse_proc_visits())
		push(items, normalize_visit_item(v, names));

	if (mac != '')
		items = filter(items, item => item.mac == mac);

	items = sort(items, (a, b) => (b?.latest_time || 0) - (a?.latest_time || 0));
	let total = length(items);
	let start = (page - 1) * page_size;
	return {
		total: total,
		page: page,
		page_size: page_size,
		total_pages: max(1, int((total + page_size - 1) / page_size)),
		list: slice(items, start, start + page_size)
	};
}

function collect_class_list() {
	let class_resp = call('appfilter', 'class_list', {});
	return {
		available: !!class_resp,
		class_list: class_resp?.class_list ?? [],
		is_factory: !!class_resp?.is_factory
	};
}

/* ---- FanchmWrt-style dashboard aggregation (user-space DPI fallback) ---- */

const FEATURE_CFG = '/etc/appfilter/feature.cfg';
const DNS_HISTORY_FILE = '/tmp/maofan-dns-history.json';
const DNS_LOG_CMD = "logread | grep -F 'query[A]' | grep -v -F 'in-addr.arpa' | grep -v -F 'ip6.arpa' | grep -v -F 'from 127.0.0.1' | tail -400";
const APP_GLYPHS = {
	'微博': '微', 'QQ': 'Q', '微信': '微', '腾讯视频': '腾', '支付宝': '支',
	'淘宝': '淘', '抖音': '抖', '抖音短视频': '抖', '百度': '百', '哔哩哔哩': 'B', '京东': '京',
	'工商银行': '工', '百度网盘': '云', 'AppStore': 'A', '网易大神': '网'
};
const EXTRA_HOSTS = [
	{ needle: 'qq.com', app_id: 1001, name: 'QQ', class: '聊天' },
	{ needle: 'weixin.qq.com', app_id: 1002, name: '微信', class: '聊天' },
	{ needle: 'icbc.com.cn', app_id: 8060, name: '工商银行', class: '常用网站' },
	{ needle: 'douyin.com', app_id: 3001, name: '抖音短视频', class: '视频' }
];

function read_proc(cmd) {
	let f = null;
	try {
		f = fs.popen(cmd);
	} catch (e) {
		return '';
	}
	if (!f)
		return '';
	let out = '';
	for (let i = 0; i < 64; i++) {
		let chunk = null;
		try {
			chunk = f.read(8192);
		} catch (e) {
			break;
		}
		if (chunk == null || chunk == '')
			break;
		out += chunk;
		if (length(out) >= 262144)
			break;
	}
	return out;
}

function parse_feature_map() {
	let raw = read_file(FEATURE_CFG) ?? '';
	let cur_class = '';
	let names = {};
	let hosts = [];
	for (let line in parse_lines(raw)) {
		if (substr(line, 0, 7) == '#class ') {
			let p = tokens(line, 6);
			cur_class = trim_str(p[3] ?? p[2] ?? '');
			continue;
		}
		if (substr(line, 0, 1) == '#' || substr(line, 0, 1) == '$')
			continue;
		let m = match(line, /^([0-9]+)\s+([^:\[]+):\[(.*)\]$/);
		if (!m)
			continue;
		let app_id = +m[1];
		let name = trim_str(m[2]);
		let sig = m[3];
		names[app_id] = { name: name, class: cur_class };
		for (let part in split(sig, ',')) {
			let f = split(part, ';');
			let host = trim_str(f[3] ?? '');
			if (length(host) >= 3 && !match(host, /^[0-9.:*\-]+$/)) {
				push(hosts, {
					needle: lc(host), app_id: app_id,
					name: name, class: cur_class
				});
			}
		}
	}
	for (let e in EXTRA_HOSTS)
		push(hosts, e);
	return { names: names, hosts: hosts };
}

function match_app_by_domain(domain, fmap) {
	let d = lc(trim_str(domain));
	if (d == '')
		return null;
	let best = null;
	for (let h in fmap.hosts) {
		if (index(d, h.needle) >= 0) {
			if (best == null || length(h.needle) > length(best.needle))
				best = h;
		}
	}
	return best;
}

const SYSLOG_MONTHS = {
	Jan: '01', Feb: '02', Mar: '03', Apr: '04', May: '05', Jun: '06',
	Jul: '07', Aug: '08', Sep: '09', Oct: '10', Nov: '11', Dec: '12'
};

function parse_syslog_stamp(line) {
	let t = tokens(line, 5);
	if (length(t) < 5 || !SYSLOG_MONTHS[t[1]])
		return '';
	return t[4] + '-' + SYSLOG_MONTHS[t[1]] + '-' + (length(t[2]) == 1 ? '0' + t[2] : t[2]) + ' ' + t[3];
}

function sync_dns_history(fmap, ip_to_mac) {
	let state = {};
	let raw_state = read_file(DNS_HISTORY_FILE) ?? '';
	if (raw_state != '') {
		try {
			let obj = json(raw_state);
			if (type(obj) == 'object')
				state = obj;
		} catch (e) {}
	}
	let items = (type(state.items) == 'array') ? state.items : [];
	let prev_seq = +state.last_seq || 0;
	let last_stamp = trim_str(state.last_stamp ?? '');
	let seen = {};
	if (type(state.seen) == 'array')
		for (let k in state.seen)
			seen[k] = true;
	/* Keep the previous second's fingerprints across idle polls, otherwise a
	 * poll with no new lines would wipe the de-dup cursor and re-count them. */
	let fresh_seen = (type(state.seen) == 'array') ? state.seen : [];
	let max_seq = 0;
	let raw = read_proc(DNS_LOG_CMD);
	let now = time();
	let cutoff = now - 86400;
	for (let line in parse_lines(raw)) {
		let m = match(line, /query\[A\][ \t]+([^ \t]+)[ \t]+from[ \t]+([0-9a-fA-F.:]+)/);
		if (!m)
			continue;
		let domain = lc(trim_str(m[1]));
		let ip = trim_str(m[2]);
		if (ip == '127.0.0.1' || ip == '::1' || match(domain, /\.in-addr\.arpa$|\.ip6\.arpa$/))
			continue;
		let stamp = parse_syslog_stamp(line);
		let sm = match(line, /dnsmasq\[[0-9]+\]:[ \t]+([0-9]+)[ \t]+/);
		let seq = sm ? +sm[1] : 0;
		let key = stamp + '|' + seq + '|' + domain + '|' + ip;
		/* dnsmasq/logd restarts reset the query sequence to 1, so a monotonic
		 * seq cursor would silently discard every new record forever. Use the
		 * syslog timestamp plus a per-second line fingerprint instead. */
		if (stamp != '') {
			if (stamp < last_stamp || (stamp == last_stamp && seen[key]))
				continue;
			if (stamp > last_stamp) {
				last_stamp = stamp;
				seen = {};
				fresh_seen = [];
			}
		} else if (seq > 0 && seq <= prev_seq) {
			continue;
		}
		if (seq > max_seq)
			max_seq = seq;
		seen[key] = true;
		push(fresh_seen, key);
		let hit = match_app_by_domain(domain, fmap);
		push(items, {
			ts: now,
			ip: ip,
			mac: ip_to_mac[ip] ?? '',
			domain: domain,
			app_id: hit ? +hit.app_id : 0,
			app: hit ? hit.name : '',
			class: hit ? hit.class : ''
		});
	}
	let kept = [];
	for (let it in items) {
		if (+it?.ts >= cutoff)
			push(kept, it);
	}
	if (length(kept) > 3000)
		kept = slice(kept, length(kept) - 3000);
	if (length(fresh_seen) > 3000)
		fresh_seen = slice(fresh_seen, length(fresh_seen) - 3000);
	try {
		fs.writefile(DNS_HISTORY_FILE, sprintf('%J', {
			last_seq: max_seq || prev_seq,
			last_stamp: last_stamp,
			seen: fresh_seen,
			items: kept
		}));
	} catch (e) {}
	return kept;
}

function parse_dns_queries(fmap, ip_to_mac) {
	let items = sync_dns_history(fmap, ip_to_mac);
	let out = [];
	let seen = {};
	for (let it in items) {
		let mac = trim_str(it?.mac ?? '');
		let domain = lc(trim_str(it?.domain ?? ''));
		if (domain == '')
			continue;
		let ts = +it?.ts || time();
		let key = mac + '|' + domain;
		if (seen[key]) {
			out[seen[key] - 1].count += 1;
			if (ts > out[seen[key] - 1].latest_time)
				out[seen[key] - 1].latest_time = ts;
			continue;
		}
		seen[key] = length(out) + 1;
		push(out, {
			mac: mac,
			ip: trim_str(it?.ip ?? ''),
			domain: domain,
			url: domain,
			app_id: +it?.app_id || 0,
			app: trim_str(it?.app ?? ''),
			class: trim_str(it?.class ?? ''),
			count: 1,
			ts: ts,
			latest_time: ts,
			source: 'dns'
		});
	}
	return out;
}

function build_ip_mac_map(snap, proc_clients) {
	let map = {};
	for (let c in (snap?.clients ?? []))
		map[trim_str(c?.ip)] = norm_mac(c?.mac);
	for (let c in (proc_clients ?? [])) {
		if (c?.ip && c?.mac)
			map[trim_str(c.ip)] = norm_mac(c.mac);
	}
	let leases = read_file('/tmp/dhcp.leases') ?? '';
	for (let line in parse_lines(leases)) {
		let p = tokens(line, 6);
		if (length(p) >= 3 && p[2] != '*')
			map[trim_str(p[2])] = norm_mac(p[1]);
	}
	for (let line in parse_lines(read_proc('ip -6 neigh show') ?? '')) {
		let m = match(line, /^([0-9a-fA-F:.]+)\s+.*\s+lladdr\s+([0-9a-fA-F:]{17})/);
		if (m)
			map[lc(m[1])] = norm_mac(m[2]);
	}
	for (let line in parse_lines(read_proc('ip -4 neigh show') ?? '')) {
		let m = match(line, /^([0-9.]+)\s+.*\s+lladdr\s+([0-9a-fA-F:]{17})/);
		if (m)
			map[trim_str(m[1])] = norm_mac(m[2]);
	}
	return map;
}

function parse_conntrack_proto() {
	let proto = { tcp: 0, udp: 0, other: 0 };
	for (let line in parse_lines(read_file('/proc/net/nf_conntrack') ?? '')) {
		let t = tokens(line, 4);
		if (length(t) < 3)
			continue;
		let p = lc(t[2]);
		if (p == 'tcp') proto.tcp += 1;
		else if (p == 'udp') proto.udp += 1;
		else proto.other += 1;
	}
	return proto;
}

function host_of_url(v) {
	let s = lc(trim_str(v));
	if (s == '')
		return '';
	let m = match(s, /^https?:\/\/([^\/:]+)/);
	if (m)
		return m[1];
	let p = split(s, '/');
	s = p[0];
	if (length(split(s, ':')) == 2)
		s = split(s, ':')[0];
	return s;
}

function fmt_bytes(n) {
	let v = +n || 0;
	if (v < 0)
		v = 0;
	return v;
}

const LOGIN_EVENT_FILE = '/tmp/maofan-login-event.json';

function fmt_epoch(sec) {
	return trim_str(read_proc('date -d @' + int(sec) + " '+%Y-%m-%d %H:%M:%S'"));
}

function parse_stamp_epoch(stamp) {
	return +trim_str(read_proc("date -d '" + stamp + "' +%s"));
}

function collect_system_events() {
	let best = { stamp: '', user: '', from: '', source: '' };
	let ssh_newest = null;
	let persistent = {};

	// Web login event written by LuCI dispatcher on successful authentication
	let ev_raw = read_file(LOGIN_EVENT_FILE) ?? '';
	if (ev_raw != '') {
		try {
			let obj = json(ev_raw);
			if (type(obj) == 'object') {
				persistent = obj;
				if (+obj.time > 0) {
					let stamp = fmt_epoch(obj.time);
					if (stamp != '' && stamp > best.stamp)
						best = { stamp: stamp, user: trim_str(obj.user ?? 'root'), from: trim_str(obj.ip ?? ''), source: 'Web' };
				}
			}
		} catch (e) {}
	}

	// SSH (dropbear) and Web (LuCI) login lines from syslog
	let login_raw = read_proc("logread | grep -E 'Password auth succeeded|luci: accepted login' | tail -40") ?? '';
	for (let line in parse_lines(login_raw)) {
		let stamp = parse_syslog_stamp(line);
		if (stamp == '')
			continue;
		let m = match(line, /Password auth succeeded for '([^']+)' from ([0-9a-fA-F.:]+)/);
		let src = 'SSH';
		if (!m) {
			m = match(line, /luci: accepted login on [^ ]+ for ([^ ]+) from ([0-9a-fA-F.:]+)/);
			src = 'Web';
		}
		if (!m)
			continue;
		if (stamp > best.stamp)
			best = { stamp: stamp, user: m[1], from: m[2], source: src };
		if (src == 'SSH' && (!ssh_newest || stamp > ssh_newest.stamp))
			ssh_newest = { stamp: stamp, user: m[1], from: m[2], source: 'SSH' };
	}

	// Persist latest SSH login so syslog rotation cannot erase it
	let pstamp = persistent.stamp ?? (persistent.time > 0 ? fmt_epoch(persistent.time) : '');
	if (ssh_newest && ssh_newest.stamp > pstamp) {
		let epoch = parse_stamp_epoch(ssh_newest.stamp);
		if (epoch > 0) {
			try {
				fs.writefile(LOGIN_EVENT_FILE, sprintf('%J', {
					time: epoch, stamp: ssh_newest.stamp,
					user: ssh_newest.user, ip: ssh_newest.from, source: 'SSH'
				}));
			} catch (e) {}
		}
	}

	let btime = 0;
	for (let line in parse_lines(read_file('/proc/stat') ?? '')) {
		let m = match(line, /^btime\s+([0-9]+)/);
		if (m)
			btime = +m[1];
	}
	let last_boot = '';
	if (btime > 0)
		last_boot = fmt_epoch(btime);
	return {
		last_login: best.stamp,
		last_login_user: best.user,
		last_login_from: best.from,
		last_login_source: best.source,
		last_boot: last_boot,
		last_boot_epoch: btime
	};
}

function short_model(model, fallback) {
	let s = trim_str(model ?? '');
	if (s == '')
		return fallback || 'OpenWrt 路由器';
	// Drop corporate prefixes like "VMware, Inc. " or "FanchmWrt, Inc. "
	let cleaned = s;
	let parts = split(s, ',');
	if (length(parts) > 1) {
		let first = lc(trim_str(parts[0]));
		let second = lc(trim_str(parts[1] ?? ''));
		if (index(first, 'inc') >= 0 || index(first, 'corp') >= 0 || index(first, 'ltd') >= 0 ||
		    match(second, /^(inc|corp|ltd|co)\.?/))
			cleaned = trim_str(join(' ', slice(parts, 1)));
	}
	let tokens = split(cleaned, ' ');
	// Prefer a recognizable hardware model token (e.g. AK1800Pro, MT7981, IPQ6018)
	for (let t in tokens) {
		let bare = trim_str(t);
		if (length(bare) >= 4 && match(bare, /^[A-Za-z0-9.-]+$/) && match(bare, /[A-Za-z]/) && match(bare, /[0-9]/))
			return bare;
	}
	// Otherwise keep concise vendor + model words
	let words = [];
	for (let t in tokens) {
		let bare = trim_str(t);
		if (bare == '')
			continue;
		if (match(lc(bare), /^(inc\.?|corp\.?|ltd\.?|co\.?)$/))
			continue;
		push(words, bare);
		if (length(words) >= 3)
			break;
	}
	return length(words) ? join(' ', words) : cleaned;
}

function is_private_ipv4(ip) {
	let s = trim_str(ip ?? '');
	let p = split(s, '.');
	if (length(p) != 4)
		return true;
	let a = +p[0], b = +p[1];
	if (a != a || b != b)
		return true;
	if (a == 10 || a == 127 || a == 0 || a == 169)
		return true;
	if (a == 172 && b >= 16 && b <= 31)
		return true;
	if (a == 192 && b == 168)
		return true;
	if (a == 100 && b >= 64 && b <= 127)
		return true;
	return false;
}

function guess_isp(ip) {
	let s = trim_str(ip ?? '');
	if (s == '' || is_private_ipv4(s))
		return { name: '局域网', logo: 'LAN', code: 'lan' };
	let a = +split(s, '.')[0], b = +split(s, '.')[1];
	if ((a == 202 && (b == 96 || b == 97 || b == 98 || b == 99)) || a == 218 || a == 221)
		return { name: '中国电信', logo: '电信', code: 'telecom' };
	if (a == 113 || a == 114 || a == 115 || a == 123 || a == 125)
		return { name: '中国联通', logo: '联通', code: 'unicom' };
	if (a == 111 || a == 117 || a == 120 || a == 211 || a == 223)
		return { name: '中国移动', logo: '移动', code: 'mobile' };
	if (a == 202 && b == 112)
		return { name: '教育网', logo: '教育网', code: 'edu' };
	return { name: '宽带运营商', logo: 'ISP', code: 'other' };
}

function collect_wan_ident(wan) {
	let uci_isp = trim_str(cfg.get('maofan', 'main', 'isp_name') ?? '');
	let uci_pub = trim_str(cfg.get('maofan', 'main', 'public_ip') ?? '');
	let ip = uci_pub != '' ? uci_pub : trim_str(wan?.ip ?? '');
	let isp = guess_isp(ip);
	if (uci_isp != '')
		isp = { name: uci_isp, logo: uci_isp, code: 'custom' };
	return {
		public_ip: is_private_ipv4(ip) ? '' : ip,
		isp: isp.name,
		isp_logo: isp.logo,
		isp_code: isp.code,
		bypass: !!wan?.bypass
	};
}

function collect_wireless_bands(clients, radios) {
	let bands = { '2.4g': 0, '5g': 0, '6g': 0, 'unknown': 0 };
	let wired = 0;
	let signals = [];
	for (let c in (clients ?? [])) {
		let access = lc(trim_str(c?.access ?? ''));
		let w = c?.wireless ?? null;
		let signal = c?.signal != null ? +c.signal : null;
		let is_wifi = !!w || index(access, '无线') >= 0 || index(access, 'wi-fi') >= 0 || index(access, 'wifi') >= 0 || (signal != null && signal < 0);
		if (!is_wifi) {
			wired += 1;
			continue;
		}
		let band_raw = type(w) == 'object' ? (w?.band ?? w?.frequency ?? '') : (w != null ? '' + w : '');
		let band = lc(trim_str(band_raw)) + ' ' + access;
		let key = 'unknown';
		if (index(band, '6g') >= 0 || index(band, '6 ghz') >= 0 || index(band, '6ghz') >= 0)
			key = '6g';
		else if (index(band, '5g') >= 0 || index(band, '5 ghz') >= 0 || index(band, '5ghz') >= 0)
			key = '5g';
		else if (index(band, '2.4g') >= 0 || index(band, '2.4 ghz') >= 0 || index(band, '2.4ghz') >= 0 || index(band, '2g') >= 0)
			key = '2.4g';
		bands[key] += 1;
		if (length(signals) < 8) {
			let quality = null;
			if (signal != null) {
				quality = int((signal + 90) * 100 / 60);
				if (quality < 0) quality = 0;
				if (quality > 100) quality = 100;
			}
			push(signals, {
				name: trim_str(c?.name ?? c?.mac ?? ''),
				mac: trim_str(c?.mac ?? ''),
				band: key,
				signal: signal,
				quality: quality
			});
		}
	}
	let total = bands['2.4g'] + bands['5g'] + bands['6g'] + bands.unknown;
	return {
		wired: wired,
		wireless: total,
		'2.4g': bands['2.4g'],
		'5g': bands['5g'],
		'6g': bands['6g'],
		unknown: bands.unknown,
		signals: signals,
		has_radio: length(radios ?? []) > 0 || total > 0
	};
}

function collect_target_platform(snap) {
	let raw = trim_str(read_file('/etc/openwrt_release'));
	let m = match(raw, /DISTRIB_TARGET=['"]?([^"'\n]+)/);
	if (m && m[1] != '')
		return m[1];
	let arch = trim_str(snap?.board?.arch ?? '');
	if (arch != '')
		return arch;
	let p = fs.popen('uname -m', 'r');
	if (p) {
		let out = trim_str(p.read(128) ?? '');
		p.close();
		if (out != '')
			return out;
	}
	return '';
}

function collect_cpu_arch(snap) {
	let raw = trim_str(read_file('/proc/cpuinfo'));
	let model = '', freq = '', cpu_cores = 0, threads = 0;
	for (let line in split(raw, '\n')) {
		let m = match(line, /^model name[ \t]*:[ \t]*(.+)$/);
		if (m && model == '')
			model = trim_str(m[1]);
		m = match(line, /^cpu MHz[ \t]*:[ \t]*([0-9.]+)/);
		if (m && freq == '')
			freq = m[1];
		m = match(line, /^cpu cores[ \t]*:[ \t]*([0-9]+)/);
		if (m && cpu_cores == 0)
			cpu_cores = +m[1];
		if (match(line, /^processor[ \t]*:/))
			threads++;
	}
	if (!cpu_cores)
		cpu_cores = +snap?.cpu_cores || threads || 1;
	if (!threads)
		threads = +snap?.cpu_cores || cpu_cores || 1;
	if (model == '')
		model = trim_str(snap?.board?.model ?? '');
	let out = model;
	if (cpu_cores > 0 && threads > 0)
		out += ' x ' + cpu_cores + 'C ' + threads + 'T';
	if (freq != '')
		out += ' (' + freq + 'MHz)';
	else if (+snap?.cpu_freq_mhz > 0)
		out += ' (' + snap.cpu_freq_mhz + 'MHz)';
	return trim_str(out);
}

function collect_wireless_capability() {
	let phys = [];
	try { phys = fs.lsdir('/sys/class/ieee80211') ?? []; } catch (e) {}
	if (length(phys) > 0)
		return true;
	let nets = [];
	try { nets = fs.lsdir('/sys/class/net') ?? []; } catch (e) {}
	for (let name in nets) {
		if (match('' + name, /^(wlan|wifi|wlp|ath|ra)[0-9]/i))
			return true;
	}
	try {
		if (length(fs.glob('/sys/class/net/*/wireless')) > 0)
			return true;
	} catch (e) {}
	let wr = read_file('/proc/net/wireless') ?? '';
	for (let line in split(wr, '\n')) {
		let m = match(line, /^\s*([A-Za-z0-9_.:-]+)\s*:\s*[0-9]+\s+([0-9.]+)/);
		if (m && m[1] != 'lo' && +m[2] > 0)
			return true;
	}
	let uci_wifi = read_file('/etc/config/wireless') ?? '';
	if (match(uci_wifi, /config\s+wifi-device\b/))
		return true;
	return false;
}

function nat_label(type, has_public) {
	if (type == 'open') return ['NAT0', '公网直连', 'open'];
	if (type == 'full-cone') return ['NAT1', '全锥形', 'nat1'];
	if (type == 'restricted') return ['NAT2', '受限锥形', 'nat2'];
	if (type == 'port-restricted') return ['NAT3', '端口受限锥形', 'nat3'];
	if (type == 'symmetric') return ['NAT4', '对称形', 'nat4'];
	if (has_public) return ['NAT?', '已获取公网', 'unknown'];
	return ['', '未检测', 'idle'];
}

function collect_npu_info(snap) {
	// Read debugfs on every dashboard call so HWE/ECM refresh at the same 3s
	// cadence as CPU and memory, even when the MaoFan snapshot cache is stale.
	let hwe = null, ecm = null;
	let hwe_lines = split(trim_str(read_file('/sys/kernel/debug/qca-nss-drv/stats/cpu_load_ubi') ?? ''), '\n');
	let cols = split(trim_str(hwe_lines[5] ?? ''), /\s+/);
	if (cols[1] != null && cols[1] != '')
		hwe = cols[1];
	let ecm_raw = trim_str(read_file('/sys/kernel/debug/ecm/ecm_db/connection_count_simple') ?? '');
	if (ecm_raw != '')
		ecm = ecm_raw;
	if (hwe != null || ecm != null)
		return { hwe: hwe, ecm: ecm };
	return snap?.npu ?? null;
}

function collect_dashboard_ports(snap) {
	let raw_ports = [];
	for (let p in (snap?.ports ?? []))
		push(raw_ports, p);
	for (let p in (snap?.usb_ports ?? []))
		push(raw_ports, p);
	let out = [];
	for (let p in raw_ports) {
		let item = {
			name: trim_str(p?.name ?? ''),
			label: trim_str(p?.label ?? p?.name ?? ''),
			role: trim_str(p?.role ?? ''),
			media: trim_str(p?.media ?? 'rj45'),
			up: !!p?.up,
			speed: +p?.speed || 0,
			duplex: p?.duplex ?? null,
			speed_text: trim_str(p?.speed_text ?? ''),
			usb_gen: trim_str(p?.usb_gen ?? '')
		};
		if (lc(item.label) == 'wwan' || match(lc(item.label), /^wwan[\s\-]/))
			item.label = 'WAN';
		if (item.up && !item.speed && item.speed_text == '' && item.media != 'usb' &&
		    match(item.name, /^[A-Za-z0-9_.-]{1,32}$/)) {
			let info = read_proc('iwinfo ' + item.name + ' info 2>/dev/null');
			let bm = match(info, /Bit Rate:\s*([0-9.]+)\s*Mbit\/s/i);
			if (bm)
				item.speed = int(+bm[1] + 0.5);
		}
		push(out, item);
	}
	return out;
}

function collect_nat_info(snap) {
	let nat = snap?.nat ?? null;
	if (!nat) {
		let raw = trim_str(read_file('/tmp/maofan-nat.json'));
		if (raw != '') {
			try {
				let j = parse(raw);
				if (j && type(j) == 'object' && (j.type || j.public_ip))
					nat = j;
			} catch (e) {}
		}
	}
	let label = nat_label(trim_str(nat?.type ?? ''), !!nat?.public_ip);
	return {
		type: trim_str(nat?.type ?? ''),
		code: label[0],
		name: label[1],
		cls: label[2],
		note: trim_str(nat?.note ?? ''),
		device: trim_str(nat?.device ?? ''),
		public_ip: trim_str(nat?.public_ip ?? ''),
		public_port: +nat?.public_port || 0,
		time: +nat?.time || 0,
		error: trim_str(nat?.error ?? ''),
		running: !!snap?.nat_running
	};
}

function collect_dashboard() {
	let snap = call('maofan', 'snapshot', { history: true }) ?? {};
	let base = collect_snapshot({});
	let fmap = parse_feature_map();
	let ip_to_mac = build_ip_mac_map(snap, parse_proc_clients());
	let dns_items = parse_dns_queries(fmap, ip_to_mac);

	let app_records = [];
	for (let h in (base.history ?? [])) {
		if (h.app != '' || h.url != '')
			push(app_records, h);
	}
	for (let d in dns_items)
		push(app_records, d);

	let mac_names = {};
	for (let c in (snap?.clients ?? [])) {
		let m = norm_mac(c?.mac);
		if (m != '')
			mac_names[m] = trim_str(c?.name ?? c?.hostname ?? m);
	}
	for (let c in (base?.clients ?? [])) {
		let m = norm_mac(c?.mac);
		if (m != '' && !mac_names[m])
			mac_names[m] = trim_str(c?.nickname ?? c?.hostname ?? m);
	}

	let app_map = {};
	let class_map = {};
	let domain_map = {};
	let url_seen = {};
	let active_urls = [];
	let app_list = [];
	for (let r in app_records) {
		let app_name = trim_str(r?.app ?? '');
		let url = trim_str(r?.url ?? '');
		let cls = trim_str(r?.class ?? '');
		if (app_name == '' && url != '') {
			let hit = match_app_by_domain(url, fmap);
			if (hit) {
				app_name = hit.name;
				cls = hit.class;
			}
		}
		if (app_name == '' && url == '')
			continue;
		let key = lc(app_name != '' ? app_name : url);
		if (!app_map[key]) {
			app_map[key] = {
				app: app_name != '' ? app_name : url,
				domain: host_of_url(url),
				class: cls,
				app_id: +r?.app_id || 0,
				glyph: APP_GLYPHS[app_name] ?? '',
				count: 0,
				latest: 0
			};
		}
		if (app_map[key].domain == '' && host_of_url(url) != '')
			app_map[key].domain = host_of_url(url);
		app_map[key].count += 1;
		if (+r?.latest_time > app_map[key].latest)
			app_map[key].latest = +r.latest_time;
		let ckey = cls != '' ? cls : '其他';
		class_map[ckey] = (+class_map[ckey] || 0) + 1;
		if (url != '' && !url_seen[url]) {
			url_seen[url] = 1;
			push(active_urls, {
				url: url, app: app_name, mac: trim_str(r?.mac ?? ''),
				ip: trim_str(r?.ip ?? ''), ts: +r?.latest_time || 0
			});
		}
		let domain = host_of_url(url);
		if (domain != '') {
			let cnt = +r?.count || 1;
			if (!domain_map[domain]) {
				domain_map[domain] = {
					domain: domain,
					app: app_name,
					class: cls,
					app_id: +r?.app_id || 0,
					count: 0,
					mac: trim_str(r?.mac ?? ''),
					ip: trim_str(r?.ip ?? ''),
					client: mac_names[norm_mac(r?.mac)] ?? '',
					latest: 0
				};
			}
			domain_map[domain].count += cnt;
			if (+r?.latest_time > domain_map[domain].latest)
				domain_map[domain].latest = +r.latest_time;
			if (domain_map[domain].app == '' && app_name != '')
				domain_map[domain].app = app_name;
			if (domain_map[domain].class == '' && cls != '')
				domain_map[domain].class = cls;
			if (domain_map[domain].client == '' && mac_names[norm_mac(r?.mac)])
				domain_map[domain].client = mac_names[norm_mac(r?.mac)];
		}
	}
	// Attribute real per-client today traffic to identified apps by DNS/OAF hit share
	let client_hits = {}, client_total_hits = {}, app_down = {}, app_up = {};
	for (let r in app_records) {
		let mac = norm_mac(r?.mac);
		let app_name = trim_str(r?.app ?? '');
		if (mac == '' || app_name == '')
			continue;
		let ckey = mac + '|' + lc(app_name);
		client_hits[ckey] = (+client_hits[ckey] || 0) + 1;
		client_total_hits[mac] = (+client_total_hits[mac] || 0) + 1;
	}
	let attr_acct = snap?.accounting?.today ?? {};
	for (let ckey, hits in client_hits) {
		let p = split(ckey, '|');
		let mac = p[0], akey = p[1];
		let total_hits = +client_total_hits[mac] || 0;
		if (total_hits <= 0)
			continue;
		let acc = attr_acct[mac] ?? {};
		let down = fmt_bytes(acc?.rx), up = fmt_bytes(acc?.tx);
		if (down + up <= 0)
			continue;
		app_down[akey] = (+app_down[akey] || 0) + down * hits / total_hits;
		app_up[akey] = (+app_up[akey] || 0) + up * hits / total_hits;
	}
	for (let k in keys(app_map)) {
		app_map[k].down_bytes = int(app_down[k] ?? 0);
		app_map[k].up_bytes = int(app_up[k] ?? 0);
		app_map[k].total_bytes = app_map[k].down_bytes + app_map[k].up_bytes;
		push(app_list, app_map[k]);
	}
	app_list = sort(app_list, (a, b) => (b.count - a.count) || (b.latest - a.latest));
	let active_list = sort(app_list, (a, b) => (b.latest - a.latest) || (b.count - a.count));
	let app_traffic = slice(sort(app_list, (a, b) => (b.total_bytes - a.total_bytes) || (b.count - a.count)), 0, 20);

	let domain_list = [];
	for (let k in keys(domain_map))
		push(domain_list, domain_map[k]);
	domain_list = sort(domain_list, (a, b) => (b.count - a.count) || (b.latest - a.latest));

	let class_durations = [];
	for (let k in keys(class_map))
		push(class_durations, { name: k, count: class_map[k] });
	class_durations = sort(class_durations, (a, b) => b.count - a.count);

	let today_totals = snap?.accounting?.today ?? {};
	let client_rows = [];
	let client_latest = {};
	for (let r in app_records) {
		let mac = norm_mac(r?.mac);
		if (mac == '')
			continue;
		if (!client_latest[mac])
			client_latest[mac] = { app: trim_str(r?.app ?? ''), url: trim_str(r?.url ?? '') };
		else {
			if (trim_str(r?.app ?? '') != '')
				client_latest[mac].app = trim_str(r.app);
			if (trim_str(r?.url ?? '') != '')
				client_latest[mac].url = trim_str(r.url);
		}
	}
	for (let c in (snap?.clients ?? [])) {
		let mac = norm_mac(c?.mac);
		let acc = today_totals[mac] ?? {};
		let down = fmt_bytes(acc?.rx);
		let up = fmt_bytes(acc?.tx);
		let last = client_latest[mac] ?? {};
		push(client_rows, {
			name: trim_str(c?.name ?? mac),
			mac: mac,
			ip: trim_str(c?.ip ?? ''),
			up_bytes: up,
			down_bytes: down,
			total_bytes: up + down,
			conns: +c?.conns || 0,
			online: !!c?.online,
			access: trim_str(c?.access ?? ''),
			app: last.app ?? '',
			url: last.url ?? ''
		});
	}
	client_rows = sort(client_rows, (a, b) => b.total_bytes - a.total_bytes);

	// Per-3s WAN rate samples from MaoFan collector ring buffer (real-time waveform)
	let rate_samples = [];
	let raw_samples = snap?.history?.wan ?? [];
	let s0 = max(0, length(raw_samples) - 60);
	for (let i = s0; i < length(raw_samples); i++) {
		let pt = raw_samples[i];
		if (type(pt) == 'array' && length(pt) >= 3)
			push(rate_samples, [+pt[0] || 0, +pt[1] || 0, +pt[2] || 0]);
	}
	let ts = snap?.traffic_stats ?? {};
	let daily = ts?.daily ?? [];
	let today = daily[length(daily) - 1] ?? [0, 0];
	let hourly = ts?.hourly ?? [];
	let wan = snap?.wan ?? {};
	let proto = parse_conntrack_proto();
	if (proto.tcp + proto.udp + proto.other == 0) {
		for (let c in (base?.proc_conns ?? [])) {
			let p = lc(trim_str(c?.protocol));
			if (p == 'tcp') proto.tcp += 1;
			else if (p == 'udp') proto.udp += 1;
			else proto.other += 1;
		}
	}
	let wireless_bands = collect_wireless_bands(snap?.clients ?? [], snap?.radios ?? []);
	let wireless_clients = wireless_bands.wireless;
	let wired_clients = wireless_bands.wired;
	let wan_ident = collect_wan_ident(wan);
	let mem = snap?.memory ?? {};
	let stor = snap?.storage ?? {};
	let cpu = +snap?.cpu_percent || 0;
	let mem_total = +mem?.total || 0;
	let mem_avail = +mem?.available || +mem?.free || 0;
	let mem_used_pct = mem_total > 0 ? int((mem_total - mem_avail) * 100 / mem_total) : 0;
	let disk_total = (+stor?.btotal || 0) * (+stor?.frsize || 1024);
	let disk_avail = (+stor?.bavail || 0) * (+stor?.frsize || 1024);
	let disk_used_pct = disk_total > 0 ? int((disk_total - disk_avail) * 100 / disk_total) : 0;
	let uptime = +snap?.uptime || 0;
	let up_days = int(uptime / 86400);
	let up_hours = int((uptime % 86400) / 3600);
	let up_mins = int((uptime % 3600) / 60);

	return {
		available: true,
		updated: time(),
		kpi: {
			online: !!wan?.up,
			active_apps: length(app_list),
			online_users: length(client_rows),
			connections: +(snap?.connections?.count ?? base?.counts?.proc_conns ?? 0),
			today_bytes: fmt_bytes(today[0]) + fmt_bytes(today[1])
		},
		traffic: {
			hourly: hourly,
			current_hour: +ts?.current_hour || 0,
			latest_rate: snap?.latest_rate ?? {},
			samples: rate_samples
		},
		system: {
			hostname: trim_str(snap?.board?.hostname ?? ''),
			model: trim_str(snap?.board?.model ?? ''),
			model_short: short_model(snap?.board?.model ?? '', trim_str(snap?.board?.hostname ?? '')),
			target: collect_target_platform(snap),
			release: trim_str(snap?.board?.release ?? ''),
			kernel: trim_str(snap?.board?.kernel ?? '') || trim_str(read_file('/proc/sys/kernel/osrelease') ?? ''),
			cpu_arch: collect_cpu_arch(snap),
			has_wireless: collect_wireless_capability(),
			uptime_text: up_days + '天 ' + up_hours + '小时 ' + up_mins + '分'
		},
		status: {
			cpu: cpu,
			cpu_cores: +snap?.cpu_cores || 0,
			cpu_freq_mhz: +snap?.cpu_freq_mhz || 0,
			npu: collect_npu_info(snap),
			memory: mem_used_pct,
			mem_used: mem_total - mem_avail,
			mem_total: mem_total,
			disk: disk_used_pct,
			disk_avail: disk_avail,
			disk_total: disk_total,
			temperature: snap?.temperatures?.cpu ?? null
		},
		system_events: collect_system_events(),
		nat: collect_nat_info(snap),
		network: {
			lan_ip: trim_str(wan?.ip ?? ''),
			wan_ip: trim_str(wan?.ip ?? ''),
			gateway: trim_str(wan?.gateway ?? ''),
			dns: wan?.dns ?? [],
			bypass: !!wan?.bypass,
			proto: trim_str(wan?.proto ?? ''),
			device: trim_str(wan?.device ?? ''),
			latency_ms: +wan?.gateway_latency_ms || 0,
			latency_miss: +wan?.gateway_latency_miss || 0,
			public_ip: wan_ident.public_ip,
			isp: wan_ident.isp,
			isp_logo: wan_ident.isp_logo,
			isp_code: wan_ident.isp_code,
			ports: collect_dashboard_ports(snap)
		},
		extras: {
			proto_counts: proto,
			wireless_clients: wireless_clients,
			wired_clients: wired_clients,
			wireless_bands: wireless_bands,
			offline_clients: length(snap?.offline_clients ?? []),
			wans: snap?.wans ?? [],
			radios: snap?.radios ?? [],
			features: snap?.features ?? {},
			dates: ts?.dates ?? [],
			daily: daily,
			connections_max: +(snap?.connections?.max ?? 0),
			counters: snap?.counters ?? {}
		},
		active_apps: slice(active_list, 0, 24),
		frequent_apps: slice(app_list, 0, 20),
		app_traffic: app_traffic,
		frequent_domains: slice(domain_list, 0, 30),
		class_durations: slice(class_durations, 0, 16),
		user_top: slice(client_rows, 0, 10),
		active_urls: slice(active_urls, 0, 30),
		source: {
			dns_records: length(dns_items),
			oaf_records: length(base.history ?? []),
			feature_rules: length(fmap.hosts),
			oaf_enabled: !!base.enabled
		}
	};
}

let req = null;
try {
	if (fs.stdin && !fs.stdin.isatty()) {
		let raw = fs.stdin.read(4096);
		if (raw != null && trim_str(raw) != '')
			req = json(raw);
	}
} catch (e) {}

let action = trim_str(req?.action) || 'snapshot';
let args = req?.args ?? req ?? {};
let response = {};

if (action == 'status')
	response = collect_status();
else if (action == 'visit_list')
	response = collect_visit_list(args);
else if (action == 'class_list')
	response = collect_class_list();
else if (action == 'dashboard')
	response = collect_dashboard();
else if (action == 'nat_test') {
	let p = fs.popen('sh -c "ps | grep -q \'[s]tun.uc\' || rmdir /tmp/maofan-nat.lock 2>/dev/null"', 'r');
	if (p) { p.read(256); p.close(); }
	let r = call('maofan', 'nat_start', {});
	response = {
		started: !!(r && r.started),
		reason: trim_str(r?.reason ?? ''),
		running: !!(r && r.started)
	};
}
else
	response = collect_snapshot(args);

print(response, '\n');
