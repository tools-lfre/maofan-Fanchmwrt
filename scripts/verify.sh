#!/bin/sh
# Run on the router to verify the maofan-appfilter integration.
set -u

FAIL=0
check() {
	if eval "$2" >/dev/null 2>&1; then
		echo "  [OK] $1"
	else
		echo "  [FAIL] $1"
		FAIL=$((FAIL + 1))
	fi
}

echo "=== maofan&Fanchmwrt integration self-check ==="
check "rpcd script exists" "[ -x /usr/libexec/rpcd/maofan-appfilter ]"
check "ucode collector exists" "[ -f /usr/share/maofan/appfilter.uc ]"
check "ACL installed" "[ -f /usr/share/rpcd/acl.d/luci-app-maofan-appfilter.json ]"
check "menu installed" "[ -f /usr/share/luci/menu.d/zzz-luci-app-maofan-appfilter.json ]"
check "view installed" "[ -f /www/luci-static/resources/view/maofan/appfilter.js ]"
check "css installed" "[ -f /www/luci-static/resources/maofan/appfilter.css ]"
check "ubus object registered" "ubus -v list maofan-appfilter | grep -q snapshot"

echo "--- ubus status ---"
ubus call maofan-appfilter status 2>&1 | head -30 || FAIL=$((FAIL + 1))

echo "--- ubus snapshot summary ---"
SNAP="$(ubus call maofan-appfilter snapshot 2>&1)" || FAIL=$((FAIL + 1))
echo "$SNAP" | head -c 900
echo

echo "--- ubus visit_list ---"
ubus call maofan-appfilter visit_list '{"page":1,"page_size":5}' 2>&1 | head -c 600
echo

echo "--- OAF status ---"
ubus call appfilter get_oaf_status 2>&1 | head -20 || echo "  (OAF not installed)"

echo "=== result: $FAIL failure(s) ==="
exit "$FAIL"
