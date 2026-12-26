'use strict';

// Idempotent patch for LuCI ucode dispatcher: server-side captcha + Web login event.
// Supports both newer LuCI (26.295+, multi-line scope) and older LuCI (26.050,
// single-line scope without luci.authplugins import).
import { readfile, writefile } from 'fs';

const TARGET = '/usr/share/ucode/luci/dispatcher.uc';
const BACKUP = '/etc/maofan/dispatcher.uc.pre-captcha';
const MARK = 'maofan-captcha-patch-v1';

function first_match(src, candidates) {
	for (let c in candidates) {
		if (index(src, c) >= 0)
			return c;
	}
	return null;
}

let src = readfile(TARGET);
let has_mark = src && index(src, MARK) >= 0;
let up_to_date = has_mark && index(src, "let cap_token = http.formvalue('maofan_captcha_token');") >= 0;

if (!src) {
	print('dispatcher.uc not found');
}
else if (up_to_date) {
	print('already patched');
}
else {
	if (has_mark) {
		// Older patch enforced captcha globally even after switching to another
		// theme; rebuild from the pristine backup so other themes log in normally.
		let original = readfile(BACKUP);
		if (original && index(original, MARK) < 0 && index(original, 'session_setup(') >= 0)
			src = original;
		else
			src = null;
	}
	if (!src) {
		print('cannot upgrade: clean dispatcher backup missing');
	}
	else {
	let import_anchor = first_match(src, [
		"import { get_challenges, verify } from 'luci.authplugins';",
		"import { cursor } from 'uci';",
		"import { connect } from 'ubus';"
	]);
	let login_anchor = first_match(src, [
		"\t\t\t\tif (user != null && pass != null)\n\t\t\t\t\tsession = session_setup(user, pass, resolved.ctx.request_path);",
		"session = session_setup(user, pass, resolved.ctx.request_path);"
	]);
	let redirect_anchor = first_match(src, [
		"\t\t\t\thttp.redirect(build_url(...(length(resolved.ctx.request_path) ? resolved.ctx.request_path : resolved.ctx.path)));",
		"http.redirect(build_url(...resolved.ctx.request_path));"
	]);
	let scope_anchor = first_match(src, [
		"let scope = { duser: 'root', fuser: user };",
		"duser: 'root',"
	]);

	let ok = (import_anchor != null && login_anchor != null && redirect_anchor != null && scope_anchor != null);
	if (!ok) {
		if (import_anchor == null)   print('patch anchor missing: import');
		if (login_anchor == null)    print('patch anchor missing: session_setup');
		if (redirect_anchor == null) print('patch anchor missing: redirect');
		if (scope_anchor == null)    print('patch anchor missing: scope');
	}
	else {
		// Declare captcha_message at module scope so replacing a bare assignment
		// inside an unbraced `if` never introduces a declaration statement there.
		let captcha_block = "{\n" +
			"\t\t\t\t\tif (user != null && pass != null) {\n" +
			"\t\t\t\t\t\tlet cap_token = http.formvalue('maofan_captcha_token');\n" +
			"\t\t\t\t\t\tif (cap_token != null) {\n" +
			"\t\t\t\t\t\t\tlet cap = maofan_captcha.verify(cap_token, http.formvalue('maofan_captcha'), http.getenv('REMOTE_ADDR'));\n" +
			"\t\t\t\t\t\t\tif (!cap.success) {\n" +
			"\t\t\t\t\t\t\t\tcaptcha_message = cap.message;\n" +
			"\t\t\t\t\t\t\t\tsession = null;\n" +
			"\t\t\t\t\t\t\t}\n" +
			"\t\t\t\t\t\t\telse\n" +
			"\t\t\t\t\t\t\t\tsession = session_setup(user, pass, resolved.ctx.request_path);\n" +
			"\t\t\t\t\t\t}\n" +
			"\t\t\t\t\t\telse\n" +
			"\t\t\t\t\t\t\tsession = session_setup(user, pass, resolved.ctx.request_path);\n" +
			"\t\t\t\t\t}\n" +
			"\t\t\t\t} // " + MARK;
		let login_event = "maofan_captcha.record_login((session.data && session.data.username) || user, http.getenv('REMOTE_ADDR') || '?'); // " + MARK + "\n\t\t\t\t";

		let out = src;
		out = replace(out, import_anchor,
			import_anchor + "\nimport * as maofan_captcha from 'maofan.captcha'; // " + MARK + "\nlet captcha_message = null;");
		out = replace(out, login_anchor, captcha_block);
		if (index(out, "let scope = { duser: 'root', fuser: user };") >= 0) {
			out = replace(out, "let scope = { duser: 'root', fuser: user };",
				"let scope = { duser: '', fuser: user, captcha_message: captcha_message };");
		}
		else {
			out = replace(out, "\t\t\t\t\t\tduser: 'root',\n\t\t\t\t\t\tfuser: user,",
				"\t\t\t\t\t\tduser: '',\n\t\t\t\t\t\tfuser: user,\n\t\t\t\t\t\tcaptcha_message: captcha_message,");
			out = replace(out, "\t\t\t\t\t\t\tduser: 'root',\n\t\t\t\t\t\t\tfuser: user,",
				"\t\t\t\t\t\t\tduser: '',\n\t\t\t\t\t\t\tfuser: user,\n\t\t\t\t\t\t\tcaptcha_message: captcha_message,");
			out = replace(out, "duser: 'root'", "duser: ''");
		}
		out = replace(out, redirect_anchor, login_event + redirect_anchor);

		if (!readfile(BACKUP))
			writefile(BACKUP, src);
		writefile(TARGET, out);
		print('patched');
	}
	}
}
