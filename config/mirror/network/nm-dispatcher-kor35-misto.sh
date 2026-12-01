#!/bin/sh
# NetworkManager: quando compare un uplink (telefono USB), rinnova il NAT
# se il Pi è in modalità misto. Non cambia la modalità.
set -u

IFACE="${1:-}"
ACTION="${2:-}"

[ "$ACTION" = "up" ] || exit 0

case "$IFACE" in
  lo|docker*|veth*|br-*|tun*|wg*|wlan0) exit 0 ;;
esac

MODE_FILE="${KOR35_MIRROR_STATE_FILE:-/var/lib/kor35/mirror-network-mode}"
MODE="$(tr -d '[:space:]' <"$MODE_FILE" 2>/dev/null || true)"
[ "$MODE" = "misto" ] || exit 0

if [ -x /home/pi/kor35-replica/scripts/mirror_network_apply_uplink.sh ]; then
  /home/pi/kor35-replica/scripts/mirror_network_apply_uplink.sh || true
fi
exit 0
