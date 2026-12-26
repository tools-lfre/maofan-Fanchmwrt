#!/bin/sh
# iKuai_Openwrt · FanchmWrt-style LuCI theme one-click installer
# Compatible with OpenWrt / ImmortalWrt 23.05 / 24.10 (opkg) and 25.12+ (apk)
# Usage:
#   sh -c 'for u in "https://raw.githubusercontent.com/tools-lfre/iKuai_Openwrt/main/install.sh?v=1.0-wave" "https://gh-proxy.com/https://raw.githubusercontent.com/tools-lfre/iKuai_Openwrt/main/install.sh?v=1.0-wave" "https://cdn.jsdelivr.net/gh/tools-lfre/iKuai_Openwrt@main/install.sh"; do s=$(curl -fsSL -m 10 "$u") || continue; case "$s" in *DEFAULT_VER=\"1.0\"*) printf "%s\n" "$s"; exit 0;; esac; done; echo "echo Download failed; exit 1"' | sh
set -eu

REPO="${REPO:-tools-lfre/iKuai_Openwrt}"
DEFAULT_VER="1.0"
CACHE_TAG="1.0-wave"
META_URL=""
BASE_URL="${BASE_URL:-}"
MAOFAN_INSTALLER="${MAOFAN_INSTALLER:-https://raw.githubusercontent.com/tools-lfre/luci-theme-maofan/main/install.sh}"
MANIFEST_FILE="/etc/fanchm-maofan/installed-files.list"
ACTION="install"
REQ_VER=""
AUTO_ENABLE=1
SKIP_BASE=0
CUSTOM_MIRROR="${MIRROR:-}"
TMP_DIR=""
PREFERRED_CHANNEL=""
FETCH_TOOL=""

log()  { printf '[iKuai_Openwrt] %s\n' "$*"; }
warn() { printf '[iKuai_Openwrt] 注意：%s\n' "$*" >&2; }
die()  { printf '[iKuai_Openwrt] 错误：%s\n' "$*" >&2; exit 1; }
cleanup() { [ -n "${TMP_DIR:-}" ] && [ -d "$TMP_DIR" ] && rm -rf "$TMP_DIR"; }
trap cleanup EXIT INT TERM

usage() {
	cat <<'EOF'
iKuai_Openwrt · FanchmWrt 风格主题一键安装脚本

用法: sh install.sh [选项]

选项:
  --version <版本>        安装指定版本（例如 1.0）
  --repo <owner/repo>     指定 GitHub 仓库（默认读取 REPO 环境变量）
  --base-url <url>        指定自定义 dist 目录 HTTP 地址（内网/本地测试）
  --mirror <前缀>         指定 GitHub 下载镜像前缀
  --maofan-installer <url> 指定 MaoFan 基础三件套安装脚本地址
  --skip-base             跳过 MaoFan 基础三件套检测与安装
  --no-enable             仅安装，不自动切换当前 LuCI 主题
  --uninstall             卸载本主题与扩展包并恢复原主题
  -h, --help              显示帮助

环境变量: REPO, BASE_URL, MIRROR, MAOFAN_INSTALLER
EOF
}

while [ "$#" -gt 0 ]; do
	case "$1" in
		--version) [ "$#" -ge 2 ] || die "--version 缺少参数"; REQ_VER="$2"; shift 2 ;;
		--repo) [ "$#" -ge 2 ] || die "--repo 缺少参数"; REPO="$2"; shift 2 ;;
		--base-url) [ "$#" -ge 2 ] || die "--base-url 缺少参数"; BASE_URL="${2%/}"; shift 2 ;;
		--mirror) [ "$#" -ge 2 ] || die "--mirror 缺少参数"; CUSTOM_MIRROR="$2"; shift 2 ;;
		--maofan-installer) [ "$#" -ge 2 ] || die "--maofan-installer 缺少参数"; MAOFAN_INSTALLER="$2"; shift 2 ;;
		--skip-base) SKIP_BASE=1; shift ;;
		--no-enable) AUTO_ENABLE=0; shift ;;
		--uninstall) ACTION="uninstall"; shift ;;
		-h|--help) usage; exit 0 ;;
		*) die "未知参数：$1（使用 --help 查看用法）" ;;
	esac
done

[ "$(id -u)" -eq 0 ] || die "请使用 root 权限在 OpenWrt 路由器上运行此脚本"
[ -f /etc/openwrt_release ] || [ -d /usr/share/ucode/luci ] || \
	die "未检测到 OpenWrt / ImmortalWrt 环境，请在路由器 SSH 中运行"

if command -v curl >/dev/null 2>&1; then
	FETCH_TOOL="curl"
elif command -v uclient-fetch >/dev/null 2>&1; then
	FETCH_TOOL="uclient-fetch"
elif command -v wget >/dev/null 2>&1; then
	FETCH_TOOL="wget"
else
	die "未找到 curl / uclient-fetch / wget，无法下载安装包"
fi

fetch_to_file() {
	url="$1"; dest="$2"; timeout="${3:-20}"
	case "$FETCH_TOOL" in
		curl) curl -fsSL --connect-timeout 5 --max-time "$timeout" -o "$dest" "$url" >/dev/null 2>&1 ;;
		uclient-fetch) uclient-fetch -q -T "$timeout" -O "$dest" "$url" >/dev/null 2>&1 ;;
		wget) wget -q -T "$timeout" -O "$dest" "$url" >/dev/null 2>&1 ;;
		*) return 1 ;;
	esac
}

fetch_text() {
	url="$1"; timeout="${2:-10}"
	case "$FETCH_TOOL" in
		curl) curl -fsSL --connect-timeout 5 --max-time "$timeout" "$url" 2>/dev/null ;;
		uclient-fetch) uclient-fetch -q -T "$timeout" -O - "$url" 2>/dev/null ;;
		wget) wget -q -T "$timeout" -O - "$url" 2>/dev/null ;;
		*) return 1 ;;
	esac
}

PKG_MGR=""
if command -v apk >/dev/null 2>&1 && [ -s /lib/apk/db/installed ]; then
	PKG_MGR="apk"
elif command -v opkg >/dev/null 2>&1 && [ -s /usr/lib/opkg/status ]; then
	PKG_MGR="opkg"
elif command -v apk >/dev/null 2>&1; then
	PKG_MGR="apk"
elif command -v opkg >/dev/null 2>&1; then
	PKG_MGR="opkg"
else
	PKG_MGR="unpack"
fi

channel_url() {
	ch="$1"; fname="$2"
	if [ -n "$BASE_URL" ]; then
		[ "$ch" = "custom" ] && printf '%s/%s' "$BASE_URL" "$fname" && return 0
		return 1
	fi
	case "$ch" in
		custom) [ -n "$CUSTOM_MIRROR" ] && printf '%s%s' "$CUSTOM_MIRROR" "dist/$fname" ;;
		raw) printf 'https://raw.githubusercontent.com/%s/main/dist/%s?v=%s' "$REPO" "$fname" "$CACHE_TAG" ;;
		ghfast) printf 'https://ghfast.top/https://raw.githubusercontent.com/%s/main/dist/%s?v=%s' "$REPO" "$fname" "$CACHE_TAG" ;;
		ghproxy) printf 'https://gh-proxy.com/https://raw.githubusercontent.com/%s/main/dist/%s?v=%s' "$REPO" "$fname" "$CACHE_TAG" ;;
		jsdelivr) printf 'https://cdn.jsdelivr.net/gh/%s@main/dist/%s?v=%s' "$REPO" "$fname" "$CACHE_TAG" ;;
		*) return 1 ;;
	esac
}

channel_label() {
	case "$1" in
		custom) printf '自定义镜像' ;;
		raw) printf 'GitHub 直连' ;;
		ghfast) printf 'ghfast.top 镜像' ;;
		ghproxy) printf 'gh-proxy.com 镜像' ;;
		jsdelivr) printf 'jsDelivr CDN' ;;
		*) printf '%s' "$1" ;;
	esac
}

download_asset() {
	fname="$1"; dest="${2:-$TMP_DIR/$fname}"
	tried=""
	for ch in custom raw ghfast ghproxy jsdelivr; do
		case "$ch" in
			custom) [ -n "$BASE_URL" ] || [ -n "$CUSTOM_MIRROR" ] || continue ;;
		esac
		try_url="$(channel_url "$ch" "$fname")" || continue
		rm -f "$dest"
		if fetch_to_file "$try_url" "$dest" 20 && [ -s "$dest" ]; then
			if [ "$PREFERRED_CHANNEL" != "$ch" ]; then
				PREFERRED_CHANNEL="$ch"
				log "已连通下载源：$(channel_label "$ch")"
			fi
			return 0
		fi
		tried="$tried $ch"
	done
	return 1
}

do_uninstall() {
	log "开始卸载 FanchmWrt 风格主题与 DPI 应用面板..."
	cur_theme="$(uci -q get luci.main.mediaurlbase || true)"
	if [ "$cur_theme" = "/luci-static/fanchm-maofan" ]; then
		if [ -d /www/luci-static/maofan ]; then
			uci set luci.main.mediaurlbase='/luci-static/maofan'
			log "已将主题切回 MaoFan"
		elif [ -d /www/luci-static/argon ]; then
			uci set luci.main.mediaurlbase='/luci-static/argon'
			log "已将主题切回 Argon"
		else
			uci set luci.main.mediaurlbase='/luci-static/bootstrap'
			log "已将主题切回 Bootstrap"
		fi
	fi
	uci -q delete luci.themes.iKuai_Openwrt || true
	uci -q delete luci.themes.FanchmMaofan || true
	uci commit luci >/dev/null 2>&1 || true
	rm -f /etc/config/fanchm_maofan

	if command -v opkg >/dev/null 2>&1; then
		opkg remove luci-theme-fanchm-maofan luci-app-maofan-appfilter >/dev/null 2>&1 || true
	fi
	if command -v apk >/dev/null 2>&1; then
		apk del luci-theme-fanchm-maofan luci-app-maofan-appfilter >/dev/null 2>&1 || true
	fi
	if [ -f "$MANIFEST_FILE" ]; then
		while IFS= read -r fpath; do
			[ -n "$fpath" ] || continue
			rm -f "$fpath" 2>/dev/null || true
		done < "$MANIFEST_FILE"
		rm -f "$MANIFEST_FILE"
	fi
	rmdir /etc/fanchm-maofan 2>/dev/null || true
	rm -f /usr/share/luci/menu.d/zzz-luci-app-maofan-appfilter.json /usr/share/luci/menu.d/zzzz-luci-app-maofan-appfilter.json
	rm -rf /tmp/luci-indexcache* /tmp/luci-modulecache
	[ -x /etc/init.d/rpcd ] && /etc/init.d/rpcd reload >/dev/null 2>&1 || true
	log "卸载完成（已保留全部网络配置与 MaoFan 基础主题）。"
	exit 0
}

[ "$ACTION" = "uninstall" ] && do_uninstall

[ ! -d /usr/share/ucode/luci/template ] && \
	die "当前固件使用旧版 Lua LuCI；本主题仅支持 OpenWrt / ImmortalWrt 23.05+ 的 ucode LuCI。"

avail_kb="$(df -k /overlay 2>/dev/null | awk 'NR==2 {print $4}')"
[ -z "$avail_kb" ] && avail_kb="$(df -k / 2>/dev/null | awk 'NR==2 {print $4}')"
if [ -n "$avail_kb" ] && [ "$avail_kb" -lt 600 ] 2>/dev/null; then
	die "路由器剩余存储空间不足（约 ${avail_kb} KB，至少需要 600 KB）"
fi

TMP_DIR="$(mktemp -d /tmp/fanchm-install.XXXXXX)"

detect_version() {
	# DEFAULT_VER is released together with this script; prefer it so a stale
	# CDN copy of latest.json cannot make us request a removed older package.
	if [ -n "$DEFAULT_VER" ]; then printf '%s\n' "$DEFAULT_VER"; return 0; fi
	for ch in custom raw ghfast ghproxy jsdelivr; do
		url="$(channel_url "$ch" latest.json)" || continue
		meta="$(fetch_text "$url" 6 || true)"
		[ -n "$meta" ] || continue
		ver="$(printf '%s' "$meta" | sed -n 's/.*"package_version"[[:space:]]*:[[:space:]]*"\([0-9][0-9.a-z-]*\)".*/\1/p' | head -n 1)"
		[ -z "$ver" ] && ver="$(printf '%s' "$meta" | sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"v\{0,1\}\([0-9][0-9.]*\)".*/\1/p' | head -n 1)"
		if [ -n "$ver" ]; then printf '%s\n' "$ver"; return 0; fi
	done
	printf '%s\n' "$DEFAULT_VER"
}

VERSION="${REQ_VER:-$(detect_version)}"
PKG_VER="$VERSION"
log "准备安装 iKuai_Openwrt ${PKG_VER}（包管理器：${PKG_MGR}，下载工具：${FETCH_TOOL}）"

ensure_base() {
	[ "$SKIP_BASE" -eq 1 ] && { log "已按 --skip-base 跳过 MaoFan 基础检测"; return 0; }
	if [ -s /usr/share/maofan/snapshot.uc ] && [ -s /www/luci-static/maofan/cascade.css ]; then
		log "检测到 MaoFan 基础仪表盘，已就绪"
		return 0
	fi
	log "未检测到 MaoFan 基础三件套，正在调用官方一键安装脚本..."
	base_script="$TMP_DIR/maofan-install.sh"
	if fetch_to_file "$MAOFAN_INSTALLER" "$base_script" 25 && [ -s "$base_script" ]; then
		sh "$base_script" --no-enable || die "MaoFan 基础三件套安装失败（可重试或使用 --skip-base）"
	else
		die "无法下载 MaoFan 基础安装脚本：$MAOFAN_INSTALLER"
	fi
}

ensure_base

PKG1="luci-theme-fanchm-maofan_${PKG_VER}_all.ipk"
PKG2="luci-app-maofan-appfilter_${PKG_VER}_all.ipk"
for f in "$PKG1" "$PKG2"; do
	log "正在下载 ${f}..."
	download_asset "$f" || die "下载 ${f} 失败，请检查网络或使用 --base-url / --mirror 指定下载源"
done

if command -v sha256sum >/dev/null 2>&1 && download_asset "SHA256SUMS.txt"; then
	log "正在校验安装包 SHA256..."
	tr -d '\r' < "$TMP_DIR/SHA256SUMS.txt" > "$TMP_DIR/SHA256SUMS.lf"
	: > "$TMP_DIR/verify.sums"
	for f in "$PKG1" "$PKG2"; do
		grep "  ${f}\$" "$TMP_DIR/SHA256SUMS.lf" >> "$TMP_DIR/verify.sums" || true
		grep " ${f}\$" "$TMP_DIR/SHA256SUMS.lf" >> "$TMP_DIR/verify.sums" || true
	done
	if [ -s "$TMP_DIR/verify.sums" ]; then
		sort -u "$TMP_DIR/verify.sums" > "$TMP_DIR/verify.uniq"
		(cd "$TMP_DIR" && sha256sum -c verify.uniq >/dev/null 2>&1) || \
			die "安装包 SHA256 校验失败，已中止安装（文件可能被篡改或版本不匹配）"
		log "SHA256 校验通过"
	fi
else
	warn "未能获取 SHA256SUMS.txt，跳过完整性校验"
fi

check_runtime_deps() {
	MISSING_DEPS=""
	if ! command -v ucode >/dev/null 2>&1; then
		MISSING_DEPS="ucode ucode-mod-fs ucode-mod-ubus ucode-mod-uci"
	else
		ucode -e "require('fs')" >/dev/null 2>&1 || MISSING_DEPS="$MISSING_DEPS ucode-mod-fs"
		ucode -e "require('ubus')" >/dev/null 2>&1 || MISSING_DEPS="$MISSING_DEPS ucode-mod-ubus"
		ucode -e "require('uci')" >/dev/null 2>&1 || MISSING_DEPS="$MISSING_DEPS ucode-mod-uci"
	fi
	[ -z "$MISSING_DEPS" ] || MISSING_DEPS="$(printf '%s' "$MISSING_DEPS" | sed 's/^ *//')"
}

ensure_deps() {
	check_runtime_deps
	[ -z "$MISSING_DEPS" ] && return 0
	case "$PKG_MGR" in
		opkg) opkg update >/dev/null 2>&1 || true; log "正在通过 opkg 安装缺失依赖：${MISSING_DEPS}"; opkg install $MISSING_DEPS || die "依赖安装失败：${MISSING_DEPS}" ;;
		apk) apk update >/dev/null 2>&1 || true; log "正在通过 apk 安装缺失依赖：${MISSING_DEPS}"; apk add $MISSING_DEPS || die "依赖安装失败：${MISSING_DEPS}" ;;
		*) die "缺少核心运行组件：${MISSING_DEPS}" ;;
	esac
}

install_via_unpack() {
	log "正在以通用兼容模式解包安装（${PKG_MGR}）..."
	mkdir -p /etc/fanchm-maofan "$TMP_DIR/unpack"
	: > "$TMP_DIR/manifest.raw"
	for pkgfile in "$PKG1" "$PKG2"; do
		pdir="$TMP_DIR/unpack/${pkgfile%.ipk}"
		mkdir -p "$pdir"
		tar -xzf "$TMP_DIR/$pkgfile" -C "$pdir" || die "解包 ${pkgfile} 失败"
		[ -f "$pdir/data.tar.gz" ] || die "${pkgfile} 格式异常（缺少 data.tar.gz）"
		[ -f "$pdir/control.tar.gz" ] || die "${pkgfile} 格式异常（缺少 control.tar.gz）"
		tar -tzf "$pdir/data.tar.gz" | sed -n 's:^\./:/:p' >> "$TMP_DIR/manifest.raw" || true
		tar -xzf "$pdir/data.tar.gz" -C / || die "释放 ${pkgfile} 文件失败"
		if [ -f "$pdir/control.tar.gz" ]; then
			tar -xzf "$pdir/control.tar.gz" -C "$pdir" ./postinst 2>/dev/null || true
			if [ -f "$pdir/postinst" ]; then
				sh "$pdir/postinst" >/dev/null 2>&1 || true
			fi
		fi
	done
	if command -v sed >/dev/null 2>&1; then
		while IFS= read -r fpath; do
			case "$fpath" in
				*.sh|*.uc|/etc/init.d/*|/etc/uci-defaults/*|/usr/libexec/rpcd/*)
					[ -f "$fpath" ] && sed -i 's/\r$//' "$fpath" ;;
			esac
		done < "$TMP_DIR/manifest.raw"
	fi
	: > "$TMP_DIR/manifest.new"
	while IFS= read -r fpath; do
		[ -n "$fpath" ] || continue
		[ -f "$fpath" ] && printf '%s\n' "$fpath" >> "$TMP_DIR/manifest.new"
	done < "$TMP_DIR/manifest.raw"
	sort -u "$TMP_DIR/manifest.new" > "$MANIFEST_FILE"
}

install_via_opkg() {
	log "正在通过 opkg 安装..."
	if opkg install "$TMP_DIR/$PKG1" "$TMP_DIR/$PKG2"; then return 0; fi
	warn "opkg 标准安装失败，尝试 --nodeps..."
	if opkg install --nodeps "$TMP_DIR/$PKG1" "$TMP_DIR/$PKG2"; then return 0; fi
	warn "opkg --nodeps 仍失败，回退为通用解包模式..."
	install_via_unpack
}

# 升级兼容：移除早期菜单文件名，避免覆盖 MaoFan 主页节点时加载顺序冲突
rm -f /usr/share/luci/menu.d/zzz-luci-app-maofan-appfilter.json

ensure_deps
if [ "$PKG_MGR" = "opkg" ]; then
	install_via_opkg
else
	install_via_unpack
fi

rm -rf /tmp/luci-indexcache* /tmp/luci-modulecache
[ -x /etc/init.d/rpcd ] && /etc/init.d/rpcd reload >/dev/null 2>&1 || true
if command -v ubus >/dev/null 2>&1 && ! ubus list maofan-appfilter >/dev/null 2>&1; then
	/etc/init.d/rpcd restart >/dev/null 2>&1 || true
fi

# Enable dnsmasq query logging so the dashboard can identify visited apps/URLs
# even on standard OpenWrt without FanchmWrt's encrypted DPI feature library.
if [ -f /etc/config/dhcp ] && command -v uci >/dev/null 2>&1; then
	need_dns_restart=0
	if [ "$(uci -q get dhcp.@dnsmasq[0].logqueries || true)" != "1" ]; then
		uci set dhcp.@dnsmasq[0].logqueries=1
		uci commit dhcp
		need_dns_restart=1
	fi
	if [ -f /etc/dnsmasq.conf ] && grep -q '^log-facility=/dev/null' /etc/dnsmasq.conf; then
		sed -i 's|^log-facility=/dev/null|# log-facility=/dev/null|' /etc/dnsmasq.conf
		need_dns_restart=1
	fi
	if [ "$need_dns_restart" -eq 1 ] && [ -x /etc/init.d/dnsmasq ]; then
		/etc/init.d/dnsmasq restart >/dev/null 2>&1 || true
		log "已开启 dnsmasq 域名查询日志（用于应用与 URL 识别）"
	fi
fi

# Apply idempotent server-side captcha + Web login event patch to LuCI dispatcher.
# The original file is backed up to /etc/maofan/dispatcher.uc.pre-captcha before patching.
if [ -f /usr/share/maofan/captcha.uc ] && command -v ucode >/dev/null 2>&1; then
	if ! ucode -e "import * as c from 'maofan.captcha'; c.issue()" >/dev/null 2>&1; then
		warn "验证码模块编译失败，登录页可能回退到默认样式"
	fi
fi
if [ -f /usr/share/maofan/patch-dispatcher.uc ] && [ -f /usr/share/ucode/luci/dispatcher.uc ] && command -v ucode >/dev/null 2>&1; then
	patch_out="$(ucode /usr/share/maofan/patch-dispatcher.uc 2>&1 || true)"
	case "$patch_out" in
		*patched*) log "已启用登录验证码与 Web 登录记录" ;;
		*anchor*missing*) warn "LuCI dispatcher 版本不匹配，跳过登录验证码补丁" ;;
		*cannot*upgrade*) warn "无法安全升级旧版验证码补丁：缺少原始 dispatcher 备份" ;;
	esac
	rm -rf /tmp/luci-indexcache* /tmp/luci-modulecache
fi

# Enlarge syslog ring buffer so PTR scan noise cannot evict DNS/app records.
if [ -f /etc/config/system ] && command -v uci >/dev/null 2>&1; then
	cur_log_size="$(uci -q get system.@system[0].log_size || true)"
	if [ -z "$cur_log_size" ] || [ "$cur_log_size" -lt 512 ] 2>/dev/null; then
		uci set system.@system[0].log_size=512
		uci commit system
		[ -x /etc/init.d/log ] && /etc/init.d/log restart >/dev/null 2>&1 || true
		# Restarting logd recreates /dev/log; a running dnsmasq keeps the old
		# socket and silently stops delivering query logs. Restart it afterwards.
		[ -x /etc/init.d/dnsmasq ] && /etc/init.d/dnsmasq restart >/dev/null 2>&1 || true
	fi
fi

# Verify the dnsmasq -> syslog link really works. A stale /dev/log socket makes
# the dashboard look frozen even though the UI keeps polling every 3 seconds.
# Fire-and-wait-1s avoids BusyBox nslookup stalling when upstream DNS is down.
probe_dns() {
	probe='maofan-log-probe.example.com'
	nslookup "$probe" 127.0.0.1 >/dev/null 2>&1 &
	nsl_pid=$!
	sleep 1
	kill -9 "$nsl_pid" 2>/dev/null || true
	wait "$nsl_pid" 2>/dev/null || true
	logread | grep -F "query[A] $probe" | grep -q .
}
if [ -x /etc/init.d/dnsmasq ] && command -v nslookup >/dev/null 2>&1; then
	if ! probe_dns; then
		/etc/init.d/dnsmasq restart >/dev/null 2>&1 || true
		sleep 1
		probe_dns || true
	fi
	if logread | grep -F "query[A] maofan-log-probe.example.com" | grep -q .; then
		log "dnsmasq 查询日志链路正常（应用/域名统计可实时更新）"
	else
		warn "dnsmasq 查询日志不可用，应用/域名统计可能不更新"
	fi
fi

if command -v ubus >/dev/null 2>&1 && ubus list maofan-appfilter >/dev/null 2>&1; then
	if ubus call maofan-appfilter dashboard '{}' 2>/dev/null | grep -q '"system"'; then
		log "仪表盘数据接口正常"
	else
		warn "仪表盘数据接口无响应，请检查 rpcd 与 BusyBox 组件"
	fi
fi

if [ "$AUTO_ENABLE" -eq 1 ] && command -v uci >/dev/null 2>&1; then
	uci -q delete luci.themes.FanchmMaofan || true
	uci set luci.themes.iKuai_Openwrt='/luci-static/fanchm-maofan'
	uci set luci.main.mediaurlbase='/luci-static/fanchm-maofan'
	uci commit luci
	# Brand title uses maofan.main.brand_title as the single source of truth,
	# so the gear settings panel and the top-left wordmark always stay in sync.
	cur_brand="$(uci -q get maofan.main.brand_title || true)"
	if [ -z "$cur_brand" ] || [ "$cur_brand" = '智能组网硬件载体CPE' ] || [ "$cur_brand" = 'FanchmWrt' ]; then
		touch /etc/config/maofan
		uci set maofan.main='main' 2>/dev/null || true
		uci set maofan.main.brand_title='极速互联-CPE' 2>/dev/null || true
		uci commit maofan 2>/dev/null || true
	fi
	log "已自动启用 iKuai_Openwrt 主题"
fi

lan_ip="$(uci -q get network.lan.ipaddr 2>/dev/null | awk '{print $1}' | cut -d/ -f1 || true)"
log "=============================================="
log "iKuai_Openwrt ${PKG_VER} 安装完成！"
if [ -n "$lan_ip" ]; then
	log "管理页面：http://${lan_ip}/cgi-bin/luci/"
fi
log "应用与上网行为：主页 / 网络 → 应用与上网行为"
log "卸载命令：curl -fsSL <install.sh 地址> | sh -s -- --uninstall"
