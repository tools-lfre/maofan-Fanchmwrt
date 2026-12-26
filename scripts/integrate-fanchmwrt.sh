#!/bin/sh
# Integrate luci-theme-maofan + maofan-appfilter extension into a FanchmWrt source tree.
# Usage: ./integrate-fanchmwrt.sh <FANCHMWRT_ROOT> <MAOFAN_SRC> [--embed-home]
set -eu

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
FANCHMWRT_ROOT="${1:-}"
MAOFAN_SRC="${2:-}"
EMBED_HOME=0
[ "${3:-}" = "--embed-home" ] && EMBED_HOME=1

if [ -z "$FANCHMWRT_ROOT" ] || [ -z "$MAOFAN_SRC" ]; then
	echo "Usage: $0 <FANCHMWRT_ROOT> <MAOFAN_SRC> [--embed-home]" >&2
	exit 2
fi

if [ ! -d "$FANCHMWRT_ROOT/package/fcm" ]; then
	echo "ERROR: not a FanchmWrt source tree: $FANCHMWRT_ROOT" >&2
	exit 1
fi
if [ ! -d "$MAOFAN_SRC/packages" ]; then
	echo "ERROR: not a luci-theme-maofan source tree (missing packages/): $MAOFAN_SRC" >&2
	exit 1
fi

TARGET="$FANCHMWRT_ROOT/package/maofan"
mkdir -p "$TARGET"

echo "[1/4] Copying upstream MaoFan packages into $TARGET"
for d in "$MAOFAN_SRC"/packages/*; do
	[ -d "$d" ] || continue
	name="$(basename "$d")"
	rm -rf "$TARGET/$name"
	cp -R "$d" "$TARGET/$name"
	echo "  + $name"
done

echo "[2/4] Copying maofan-appfilter extension package"
rm -rf "$TARGET/luci-app-maofan-appfilter"
cp -R "$ROOT_DIR/package/luci-app-maofan-appfilter" "$TARGET/luci-app-maofan-appfilter"

echo "[3/4] Checking menu/ACL/rpcd files"
for f in \
	"$TARGET/luci-app-maofan-appfilter/files/usr/libexec/rpcd/maofan-appfilter" \
	"$TARGET/luci-app-maofan-appfilter/files/usr/share/rpcd/acl.d/luci-app-maofan-appfilter.json" \
	"$TARGET/luci-app-maofan-appfilter/files/usr/share/luci/menu.d/zzz-luci-app-maofan-appfilter.json"; do
	[ -f "$f" ] || { echo "ERROR: missing $f" >&2; exit 1; }
done
chmod +x "$TARGET/luci-app-maofan-appfilter/files/usr/libexec/rpcd/maofan-appfilter"

if [ "$EMBED_HOME" = "1" ]; then
	echo "[3b/4] Applying optional home dashboard patch"
	VIEW="$TARGET/luci-app-maofan/files/www/luci-static/resources/view/maofan/overview.js"
	if [ -f "$VIEW" ]; then
		(cd "$FANCHMWRT_ROOT" && patch -p1 --forward < "$ROOT_DIR/patches/0001-overview-embed-appfilter.patch") || \
			echo "WARN: home patch skipped (already applied or upstream changed)"
	else
		echo "WARN: overview.js not found at $VIEW"
	fi
fi

echo "[4/4] Done. In '$FANCHMWRT_ROOT' run make menuconfig and select:"
echo "  CONFIG_PACKAGE_maofan-data=y"
echo "  CONFIG_PACKAGE_maofan-stun=y"
echo "  CONFIG_PACKAGE_luci-app-maofan=y"
echo "  CONFIG_PACKAGE_luci-theme-maofan=y"
echo "  CONFIG_PACKAGE_luci-app-maofan-appfilter=y"
echo "  CONFIG_PACKAGE_nlbwmon=y"
echo "Optional: deselect CONFIG_PACKAGE_luci-theme-fanchmwrt after verifying MaoFan."
