#!/bin/sh
# Deploy to a router over SSH. Examples:
#   ./install-on-device.sh --extension-only root@172.16.20.89
#   ROUTER_PASSWORD=password ./install-on-device.sh --extension-only --host 172.16.20.89
set -eu

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
PY="$(command -v python3 || command -v python || true)"
[ -n "$PY" ] || { echo "ERROR: python3 is required" >&2; exit 1; }

for arg in "$@"; do
	case "$arg" in
		*@*)
			ROUTER_HOST="${arg#*@}"
			ROUTER_USER="${arg%@*}"
			export ROUTER_HOST ROUTER_USER
			break
			;;
	esac
done

set -- "$@"
NEW_ARGS=""
for arg in "$@"; do
	case "$arg" in
		*@*) ;;
		*) NEW_ARGS="$NEW_ARGS $arg" ;;
	esac
done

# shellcheck disable=SC2086
exec "$PY" "$ROOT_DIR/scripts/deploy.py" $NEW_ARGS
