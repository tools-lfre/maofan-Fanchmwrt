'use strict';
'require baseclass';
'require rpc';
'require ui';

/* Shared theme & dashboard settings modal for custom LuCI views.
 * Handles the bottom-left gear (#mf-settings-trigger) maofan-open-settings event.
 */

var callSnapshot = rpc.declare({
	object: 'maofan',
	method: 'snapshot',
	expect: {}
});

var callSettingsSave = rpc.declare({
	object: 'maofan',
	method: 'settings_save',
	params: ['wan', 'nav_layout', 'temp_layout', 'brand_title', 'wallpaper_mode', 'update_check'],
	expect: {}
});

var STYLE_ID = 'mf-settings-modal-style';

var STYLE_TEXT = [
	'.mf-settings-backdrop{position:fixed;inset:0;z-index:9998;background:rgba(15,23,42,.45);display:none;align-items:center;justify-content:center;padding:16px}',
	'.mf-settings-backdrop.is-open{display:flex}',
	'.mf-settings-dialog{width:min(460px,100%);max-height:90vh;overflow:auto;background:var(--mf-surface,#fff);color:var(--mf-text,#1f2937);border:1px solid var(--mf-border,#e5eaf2);border-radius:10px;box-shadow:0 18px 48px rgba(15,23,42,.24);font-size:13px}',
	'.mf-settings-head{display:flex;align-items:center;justify-content:space-between;padding:14px 18px;border-bottom:1px solid var(--mf-border,#e5eaf2)}',
	'.mf-settings-head b{font-size:15px;font-weight:650}',
	'.mf-settings-close{border:none;background:transparent;color:inherit;font-size:20px;line-height:1;cursor:pointer;padding:2px 6px;border-radius:4px}',
	'.mf-settings-close:hover{background:rgba(127,127,127,.12)}',
	'.mf-settings-body{padding:14px 18px 4px}',
	'.mf-settings-field{margin-bottom:14px}',
	'.mf-settings-field label{display:block;margin-bottom:6px;font-weight:600;font-size:12px}',
	'.mf-settings-field input[type=text],.mf-settings-field select{width:100%;box-sizing:border-box;padding:7px 10px;border:1px solid var(--mf-border,#d7deea);border-radius:6px;background:var(--mf-input-bg,#fff);color:inherit;font-size:12px;outline:none}',
	'.mf-settings-field input[type=text]:focus,.mf-settings-field select:focus{border-color:#2b7de9}',
	'.mf-settings-hint{margin:6px 0 0;color:var(--mf-muted,#8a94a6);font-size:11px;line-height:1.5}',
	'.mf-settings-foot{display:flex;justify-content:flex-end;gap:8px;padding:12px 18px 16px;border-top:1px solid var(--mf-border,#e5eaf2)}',
	'.mf-settings-btn{padding:6px 14px;border-radius:6px;border:1px solid var(--mf-border,#d7deea);background:transparent;color:inherit;font-size:12px;cursor:pointer}',
	'.mf-settings-btn.primary{background:#2b7de9;border-color:#2b7de9;color:#fff}',
	'.mf-settings-btn.primary:hover{opacity:.9}',
	'.mf-settings-btn:disabled{opacity:.6;cursor:not-allowed}',
	'html[data-darkmode="true"] .mf-settings-dialog{--mf-surface:#1c1f27;--mf-text:#e6eaf2;--mf-border:#343a48;--mf-input-bg:#232730;--mf-muted:#9099ab}'
].join('\n');

function ensureStyle() {
	if (document.getElementById(STYLE_ID))
		return;
	var s = document.createElement('style');
	s.id = STYLE_ID;
	s.textContent = STYLE_TEXT;
	document.head.appendChild(s);
}

function getMode() {
	try {
		var m = localStorage.getItem('maofan-mode');
		return (m === 'light' || m === 'dark') ? m : 'auto';
	} catch (e) {
		return 'auto';
	}
}

function applyMode(mode) {
	var sysDark = !!(window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
	var dark = mode === 'dark' ? true : (mode === 'light' ? false : sysDark);
	document.documentElement.setAttribute('data-darkmode', String(dark));
	document.documentElement.setAttribute('data-theme-mode', mode);
	if (mode === 'auto') {
		try { localStorage.removeItem('maofan-mode'); } catch (e) {}
	} else {
		try { localStorage.setItem('maofan-mode', mode); } catch (e) {}
	}
}

function field(labelText, control, hint) {
	var wrap = document.createElement('div');
	wrap.className = 'mf-settings-field';
	var label = document.createElement('label');
	label.textContent = labelText;
	wrap.appendChild(label);
	wrap.appendChild(control);
	if (hint) {
		var p = document.createElement('p');
		p.className = 'mf-settings-hint';
		p.textContent = hint;
		wrap.appendChild(p);
	}
	return wrap;
}

function option(value, text) {
	var o = document.createElement('option');
	o.value = value;
	o.textContent = text;
	return o;
}

function createModal() {
	ensureStyle();
	var backdrop = document.createElement('div');
	backdrop.className = 'mf-settings-backdrop';
	backdrop.setAttribute('data-mf-settings-modal', '1');

	var dialog = document.createElement('div');
	dialog.className = 'mf-settings-dialog';
	dialog.setAttribute('role', 'dialog');
	dialog.setAttribute('aria-modal', 'true');
	dialog.setAttribute('aria-label', '主题与仪表盘设置');

	var head = document.createElement('div');
	head.className = 'mf-settings-head';
	var title = document.createElement('b');
	title.textContent = '主题与仪表盘设置';
	var closeBtn = document.createElement('button');
	closeBtn.type = 'button';
	closeBtn.className = 'mf-settings-close';
	closeBtn.setAttribute('aria-label', '关闭');
	closeBtn.textContent = '×';
	head.appendChild(title);
	head.appendChild(closeBtn);

	var body = document.createElement('div');
	body.className = 'mf-settings-body';

	var brandInput = document.createElement('input');
	brandInput.type = 'text';
	brandInput.maxLength = 48;
	brandInput.placeholder = '留空显示 极速互联-CPE';

	var navSelect = document.createElement('select');
	navSelect.appendChild(option('side', '左侧边栏（默认）'));
	navSelect.appendChild(option('top', '顶部导航栏'));

	var modeSelect = document.createElement('select');
	modeSelect.appendChild(option('auto', '跟随系统'));
	modeSelect.appendChild(option('light', '浅色模式'));
	modeSelect.appendChild(option('dark', '深色模式'));

	body.appendChild(field('左上角 / 登录页品牌名称', brandInput, '同步修改左上角与左下角设置所显示的品牌名。'));
	body.appendChild(field('导航布局', navSelect, '切换后保存会自动刷新页面生效。'));
	body.appendChild(field('深浅模式', modeSelect, '与左下角太阳 / 月亮按钮共用同一设置。'));

	var foot = document.createElement('div');
	foot.className = 'mf-settings-foot';
	var cancelBtn = document.createElement('button');
	cancelBtn.type = 'button';
	cancelBtn.className = 'mf-settings-btn';
	cancelBtn.textContent = '取消';
	var saveBtn = document.createElement('button');
	saveBtn.type = 'button';
	saveBtn.className = 'mf-settings-btn primary';
	saveBtn.textContent = '保存';
	foot.appendChild(cancelBtn);
	foot.appendChild(saveBtn);

	dialog.appendChild(head);
	dialog.appendChild(body);
	dialog.appendChild(foot);
	backdrop.appendChild(dialog);
	document.body.appendChild(backdrop);

	var current = {};

	function close() {
		backdrop.classList.remove('is-open');
	}

	function open() {
		modeSelect.value = getMode();
		closeBtn.focus();
		backdrop.classList.add('is-open');
		return callSnapshot().then(function(res) {
			var s = (res && res.settings) || {};
			current = {
				wan: s.wan || 'auto',
				nav_layout: s.nav_layout === 'top' ? 'top' : 'side',
				temp_layout: s.temp_layout === 'stack' ? 'stack' : 'grid',
				brand_title: s.brand_title || '',
				wallpaper_mode: s.wallpaper_mode || 'bing',
				update_check: s.update_check !== false
			};
			brandInput.value = current.brand_title;
			navSelect.value = current.nav_layout;
		}).catch(function(err) {
			ui.showNotification('读取主题设置失败：' + err, 'error');
		});
	}

	function save() {
		var mode = modeSelect.value;
		var payload = Object.assign({}, current, {
			brand_title: brandInput.value.trim(),
			nav_layout: navSelect.value
		});
		saveBtn.disabled = true;
		saveBtn.textContent = '保存中...';
		return callSettingsSave(
			payload.wan, payload.nav_layout, payload.temp_layout,
			payload.brand_title, payload.wallpaper_mode, payload.update_check
		).then(function(res) {
			if (res && res.ok === false)
				throw new Error(res.error || '保存失败');
			applyMode(mode);
			close();
			window.location.reload();
		}).catch(function(err) {
			saveBtn.disabled = false;
			saveBtn.textContent = '保存';
			ui.showNotification('保存主题设置失败：' + err, 'error');
		});
	}

	closeBtn.addEventListener('click', close);
	cancelBtn.addEventListener('click', close);
	saveBtn.addEventListener('click', save);
	backdrop.addEventListener('click', function(ev) {
		if (ev.target === backdrop)
			close();
	});
	document.addEventListener('keydown', function(ev) {
		if (ev.key === 'Escape' && backdrop.classList.contains('is-open'))
			close();
	});

	return { open: open, close: close };
}

return baseclass.extend({
	__init__: function() {},

	attach: function() {
		if (window.__mfSettingsModalAttached)
			return;
		window.__mfSettingsModalAttached = true;
		var modal = createModal();
		window.addEventListener('maofan-open-settings', function(ev) {
			if (ev && typeof ev.preventDefault === 'function')
				ev.preventDefault();
			modal.open();
		});
		if (window.location.hash === '#settings')
			modal.open();
		window.addEventListener('hashchange', function() {
			if (window.location.hash === '#settings')
				modal.open();
		});
	}
});
