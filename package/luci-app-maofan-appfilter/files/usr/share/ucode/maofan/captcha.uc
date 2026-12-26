'use strict';

import { readfile, writefile } from 'fs';

const CAPTCHA_FILE = '/tmp/maofan-captcha.json';
const FAIL_FILE = '/tmp/maofan-captcha-fail.json';
const LOGIN_FILE = '/tmp/maofan-login-event.json';
const TTL = 300;
const MAX_FAIL = 5;
const LOCKOUT = 60;

function trim_str(s) {
	let v = sprintf('%s', (s == null) ? '' : s);
	let a = 0, b = length(v);
	while (a < b && match(substr(v, a, 1), /^[ \t\r\n]$/))
		a++;
	while (b > a && match(substr(v, b - 1, 1), /^[ \t\r\n]$/))
		b--;
	return substr(v, a, b - a);
}

function load_json(path) {
	try {
		let raw = readfile(path);
		if (!raw)
			return {};
		let obj = json(raw);
		return (type(obj) == 'object') ? obj : {};
	} catch (e) {
		return {};
	}
}

function save_json(path, obj) {
	try {
		writefile(path, sprintf('%J', obj));
	} catch (e) {}
}

function issue() {
	let d = readfile('/dev/urandom', 8);
	if (!d)
		d = '';
	let a = (ord(substr(d, 0, 1)) % 9) + 1;
	let b = (ord(substr(d, 1, 1)) % 9) + 1;
	let token = hexenc(substr(d, 2, 6));
	let now = time();
	let store = load_json(CAPTCHA_FILE);
	let tokens = (type(store.tokens) == 'object') ? store.tokens : {};
	for (let k in tokens) {
		if (+tokens[k].expires <= now)
			delete tokens[k];
	}
	tokens[token] = { answer: a + b, expires: now + TTL };
	save_json(CAPTCHA_FILE, { tokens: tokens });
	return { token: token, question: sprintf('%d + %d = ?', a, b) };
}

function verify(token, answer, ip) {
	let now = time();
	let client = trim_str(ip);
	if (!client)
		client = '?';
	let fails = load_json(FAIL_FILE);
	let rec = fails[client];
	if (!rec)
		rec = { attempts: [], locked_until: 0 };
	let attempts = [];
	let prev = (type(rec.attempts) == 'array') ? rec.attempts : [];
	for (let t in prev) {
		if (+t > now - LOCKOUT)
			push(attempts, +t);
	}
	if (+rec.locked_until > now) {
		return {
			success: false,
			message: sprintf('验证码错误次数过多，请 %d 秒后重试', +rec.locked_until - now)
		};
	}
	let cap = load_json(CAPTCHA_FILE);
	let tokens = (type(cap.tokens) == 'object') ? cap.tokens : {};
	// Legacy single-slot format: accepted once, then converted to the token map.
	let key = trim_str(token);
	let entry = key ? tokens[key] : null;
	let ok = (cap.token && key && key == trim_str(cap.token)
		&& +cap.expires > now && trim_str(answer) == trim_str(cap.answer))
		|| (entry != null && +entry.expires > now && trim_str(answer) == trim_str(entry.answer));
	if (key && entry != null)
		delete tokens[key];
	if (cap.token && tokens[cap.token])
		delete tokens[cap.token];
	save_json(CAPTCHA_FILE, { tokens: tokens });
	if (!ok) {
		push(attempts, now);
		if (length(attempts) >= MAX_FAIL) {
			rec.locked_until = now + LOCKOUT;
			attempts = [];
		}
		rec.attempts = attempts;
		fails[client] = rec;
		save_json(FAIL_FILE, fails);
		return { success: false, message: '验证码错误或已过期，请点击题目重新获取后重试' };
	}
	delete fails[client];
	save_json(FAIL_FILE, fails);
	return { success: true };
}

function record_login(user, ip) {
	save_json(LOGIN_FILE, {
		time: time(),
		user: trim_str(user) || 'root',
		ip: trim_str(ip) || '?',
		source: 'Web'
	});
}

export { issue, verify, record_login };
