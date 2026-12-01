#!/usr/bin/env bash
# Rilevamento uplink della modalità misto, senza toccare la rete della macchina.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=../lib_mirror_pi.sh
source "$ROOT/scripts/lib_mirror_pi.sh"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

cat >"$TMP/ip" <<'EOF'
#!/bin/sh
if [ "$1" = "-4" ] && [ "$2" = "-o" ] && [ "$3" = "addr" ]; then
  iface="$6"
  case "$iface" in
    usb0) echo "3: usb0 inet 192.168.42.10/24 brd 192.168.42.255 scope global usb0" ;;
    eth0) echo "2: eth0 inet 192.168.100.1/24 brd 192.168.100.255 scope global eth0" ;;
    wlan0) echo "4: wlan0 inet 10.42.0.1/24 brd 10.42.0.255 scope global wlan0" ;;
    eth1) echo "5: eth1 inet 10.1.1.8/24 brd 10.1.1.255 scope global eth1" ;;
  esac
  exit 0
fi
if [ "$1" = "-4" ] && [ "$2" = "route" ] && [ "$3" = "show" ]; then
  if [ -n "${FAKE_DEFAULT_DEV:-}" ]; then
    echo "default via 192.168.42.1 dev ${FAKE_DEFAULT_DEV}"
  fi
  exit 0
fi
exit 0
EOF
chmod 755 "$TMP/ip"

SYSFS="$TMP/sys"
mkdir -p "$SYSFS/usb0" "$SYSFS/eth0" "$SYSFS/wlan0"
export PATH="$TMP:$PATH"
export MIRROR_NET_SYSFS="$SYSFS"
export MIRROR_UPLINK_INTERFACE=""
export EVENT_LAN_INTERFACE=eth0
export EMERGENCY_WIFI_INTERFACE=wlan0

export FAKE_DEFAULT_DEV=usb0
got="$(mirror_pi_detect_uplink eth0 wlan0)"
[ "$got" = "usb0" ] || { echo "atteso usb0 dalla default route, ottenuto: $got" >&2; exit 1; }

# La LAN evento non è un uplink, anche se è la default route: si cerca il telefono USB.
export FAKE_DEFAULT_DEV=eth0
got="$(mirror_pi_detect_uplink eth0 wlan0)"
[ "$got" = "usb0" ] || { echo "atteso usb0 da sysfs, ottenuto: $got" >&2; exit 1; }

export MIRROR_UPLINK_INTERFACE=eth1
export FAKE_DEFAULT_DEV=usb0
got="$(mirror_pi_detect_uplink eth0 wlan0)"
[ "$got" = "eth1" ] || { echo "atteso eth1 esplicito, ottenuto: $got" >&2; exit 1; }

# Template misto: niente hijack del sito pubblico.
export KOR35_REPO_PATH="$ROOT"
export EVENT_LAN_IP=192.168.100.1
export EVENT_LAN_CIDR=24
export EVENT_DHCP_RANGE_START=192.168.100.50
export EVENT_DHCP_RANGE_END=192.168.100.200
export EMERGENCY_WIFI_IP=10.42.0.1
export EMERGENCY_WIFI_SSID=Pi_emergenza
export EMERGENCY_WIFI_PASSPHRASE=test-psk
export LOCAL_DNS_DOMAINS=www.kor35.it
export KOR35_DHCP_CONF="$TMP/dnsmasq-misto.conf"
mirror_pi_render_dhcp_conf misto
grep -q "interface=eth0" "$KOR35_DHCP_CONF"
if grep -E -q '^address=/www\.kor35\.it/' "$KOR35_DHCP_CONF"; then
  echo "il template misto non deve hijackare www.kor35.it" >&2
  exit 1
fi
export KOR35_DHCP_CONF="$TMP/dnsmasq-event.conf"
mirror_pi_render_dhcp_conf event
grep -q "address=/www.kor35.it/192.168.100.1" "$KOR35_DHCP_CONF"

echo "test_mirror_uplink_detect OK"
