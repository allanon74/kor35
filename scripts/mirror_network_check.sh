#!/usr/bin/env bash
set -euo pipefail

# Diagnostica rete + stack mirror Pi (read-only).
#
# Sul Pi:
#   ./scripts/mirror_network_check.sh
#   ./scripts/mirror_network_check.sh --json
#
# Da PC sviluppatore (se SSH configurato):
#   MIRROR_SSH_HOST=kor35-mirror ./scripts/mirror_ssh_check.sh

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib_mirror_pi.sh
source "$SCRIPT_DIR/lib_mirror_pi.sh"

JSON_OUTPUT=0
while [ $# -gt 0 ]; do
  case "$1" in
    --json) JSON_OUTPUT=1; shift ;;
    -h|--help)
      sed -n '1,12p' "$0"
      exit 0
      ;;
    *) mirror_pi_err "argomento non riconosciuto: $1"; exit 1 ;;
  esac
done

mirror_pi_load_config

LAN_IFACE="$(mirror_pi_detect_lan_interface)" || LAN_IFACE="${EVENT_LAN_INTERFACE:-eth0}"
MODE="$(mirror_pi_read_mode_state)"
HAS_INTERNET=0
mirror_pi_has_internet && HAS_INTERNET=1 || true

STACK_OK=0
OMADA_OK=0
DHCP_EVENT_ACTIVE=0
EMERGENCY_WIFI_ACTIVE=0
NGINX_EVENT_VHOST=0
UPLINK_NAT=0
PORTAL_ACTIVE=0
HEALTH_LOCAL_OK=0
DHCP_CONFLICT=0
NOIP_TIMER="inactive"
NOIP_PUBLIC_IP=""
NOIP_RESULT=""
NOIP_HALT=""
NOIP_UPNP=""

if [ -f "${KOR35_REPO_PATH}/config/docker/compose.base.yml" ]; then
  if mirror_pi_service_active kor35-mirror-stack.service || \
     docker ps --format '{{.Names}}' 2>/dev/null | grep -q 'kor35_mirror_frontend'; then
    STACK_OK=1
  fi
fi

if curl -fsS --max-time 3 http://127.0.0.1:8088/ >/dev/null 2>&1; then
  OMADA_OK=1
fi

mirror_pi_service_active kor35-mirror-dhcp-event.service && DHCP_EVENT_ACTIVE=1 || true
mirror_pi_service_active kor35-mirror-emergency-wifi.service && EMERGENCY_WIFI_ACTIVE=1 || true
mirror_pi_emergency_wifi_up && EMERGENCY_WIFI_ACTIVE=1 || true

if [ -f "${KOR35_REPO_PATH}/config/docker/nginx-docker/nginx_conf/mirror-event-local.conf" ]; then
  NGINX_EVENT_VHOST=1
fi

if curl -fsS --max-time 5 http://127.0.0.1/api/healthz/ >/dev/null 2>&1; then
  HEALTH_LOCAL_OK=1
fi

# Conflitto vero: a casa il DHCP Omada non deve restare acceso.
# In evento o misto una rotta Internet (telefono USB) è voluta, non un errore.
if [ "$MODE" = "router" ] && [ "$DHCP_EVENT_ACTIVE" = "1" ]; then
  DHCP_CONFLICT=1
fi

UPLINK_IFACE=""
if UPLINK_IFACE="$(mirror_pi_detect_uplink "$LAN_IFACE" "$EMERGENCY_WIFI_INTERFACE" 2>/dev/null)"; then
  :
else
  UPLINK_IFACE=""
fi
mirror_pi_uplink_nat_active && UPLINK_NAT=1 || true
mirror_pi_service_active kor35-mirror-emergency-portal.service && PORTAL_ACTIVE=1 || true

if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet kor35-mirror-noip.timer 2>/dev/null; then
  NOIP_TIMER="active"
fi
NOIP_STATE_FILE="${NOIP_STATE_FILE:-/var/lib/kor35/noip.state}"
if [ -f "$NOIP_STATE_FILE" ]; then
  NOIP_PUBLIC_IP="$(sed -n 's/^public_ip=//p' "$NOIP_STATE_FILE" | head -n 1)"
  NOIP_RESULT="$(sed -n 's/^result=//p' "$NOIP_STATE_FILE" | head -n 1)"
  NOIP_HALT="$(sed -n 's/^halt_reason=//p' "$NOIP_STATE_FILE" | head -n 1)"
  NOIP_UPNP="$(sed -n 's/^upnp=//p' "$NOIP_STATE_FILE" | head -n 1)"
fi
case "$NOIP_PUBLIC_IP" in
  *[!0-9.]*) NOIP_PUBLIC_IP="" ;;
esac
# Il JSON della diagnostica non deve spezzarsi se lo stato è sporco.
for _noip_var in NOIP_RESULT NOIP_HALT NOIP_UPNP; do
  case "${!_noip_var}" in
    *\"*|*'\'*|*$'\n'*|*$'\r'*) printf -v "$_noip_var" '%s' "" ;;
  esac
done
unset _noip_var

EVENT_LAN_IP_ACTUAL="$(ip -4 -o addr show dev "$LAN_IFACE" 2>/dev/null | awk '{print $4}' | head -1 || true)"
EMERGENCY_IP_ACTUAL="$(ip -4 -o addr show dev "$EMERGENCY_WIFI_INTERFACE" 2>/dev/null | awk '{print $4}' | head -1 || true)"

if [ "$JSON_OUTPUT" = "1" ]; then
  cat <<EOF
{
  "mode": "$MODE",
  "has_internet": $HAS_INTERNET,
  "lan_interface": "$LAN_IFACE",
  "event_lan_ip": "${EVENT_LAN_IP_ACTUAL:-}",
  "emergency_wifi_ip": "${EMERGENCY_IP_ACTUAL:-}",
  "stack_ok": $STACK_OK,
  "omada_ok": $OMADA_OK,
  "dhcp_event_active": $DHCP_EVENT_ACTIVE,
  "emergency_wifi_active": $EMERGENCY_WIFI_ACTIVE,
  "nginx_event_vhost": $NGINX_EVENT_VHOST,
  "health_local_ok": $HEALTH_LOCAL_OK,
  "dhcp_conflict": $DHCP_CONFLICT,
  "uplink_interface": "$UPLINK_IFACE",
  "uplink_nat": $UPLINK_NAT,
  "emergency_portal": $PORTAL_ACTIVE,
  "noip_timer": "$NOIP_TIMER",
  "noip_public_ip": "$NOIP_PUBLIC_IP",
  "noip_result": "$NOIP_RESULT",
  "noip_halt": "$NOIP_HALT",
  "noip_upnp": "$NOIP_UPNP"
}
EOF
  exit 0
fi

mirror_pi_log "=== KOR35 Mirror — diagnostica rete ==="
echo "Modalità registrata:     $MODE"
echo "Internet (master):       $([ "$HAS_INTERNET" = "1" ] && echo OK || echo NON RAGGIUNGIBILE)"
echo "Interfaccia LAN evento:  $LAN_IFACE (${EVENT_LAN_IP_ACTUAL:-nessun IPv4})"
echo "WiFi emergenza ($EMERGENCY_WIFI_INTERFACE): ${EMERGENCY_IP_ACTUAL:-nessun IPv4} SSID=${EMERGENCY_WIFI_SSID}"
echo ""
echo "Stack Docker KOR35:      $([ "$STACK_OK" = "1" ] && echo OK || echo PROBLEMA)"
echo "Omada controller:        $([ "$OMADA_OK" = "1" ] && echo OK || echo NON RAGGIUNGIBILE)"
echo "Healthz locale:          $([ "$HEALTH_LOCAL_OK" = "1" ] && echo OK || echo FAIL)"
echo "DHCP evento (dnsmasq):   $([ "$DHCP_EVENT_ACTIVE" = "1" ] && echo ATTIVO || echo spento)"
echo "WiFi emergenza service:  $([ "$EMERGENCY_WIFI_ACTIVE" = "1" ] && echo ATTIVO || echo spento)"
echo "Nginx vhost evento HTTP: $([ "$NGINX_EVENT_VHOST" = "1" ] && echo attivo || echo disattivo)"
echo "Uplink WAN:              ${UPLINK_IFACE:-nessuno}"
echo "NAT console (misto):     $([ "$UPLINK_NAT" = "1" ] && echo attivo || echo spento)"
echo "Pannello Pi_Emergenza:   $([ "$PORTAL_ACTIVE" = "1" ] && echo "ATTIVO http://${EMERGENCY_WIFI_IP}:${EMERGENCY_PORTAL_PORT}/" || echo spento)"
echo "No-IP kor35.ddns.net:    timer ${NOIP_TIMER}; IP ${NOIP_PUBLIC_IP:-n/d}; esito ${NOIP_RESULT:-n/d}; UPnP ${NOIP_UPNP:-n/d}"
TUNNEL_STATE="n/d"
if command -v systemctl >/dev/null 2>&1; then
  TUNNEL_STATE="$(systemctl is-active kor35-mirror-tunnel.service 2>/dev/null || echo inactive)"
fi
echo "Galleria mirror.kor35.it: ${TUNNEL_STATE}"
echo ""

if [ "$DHCP_CONFLICT" = "1" ]; then
  mirror_pi_warn "Modalità router ma DHCP evento ancora attivo — rischio conflitto col router di casa."
  mirror_pi_warn "Esegui: sudo ./scripts/mirror_network_apply_mode.sh --mode router"
fi

if [ "$MODE" = "misto" ] && [ -z "$UPLINK_IFACE" ]; then
  mirror_pi_warn "Modalità misto senza uplink. Collega un telefono in tethering USB."
fi

if [ "$MODE" = "misto" ] && [ -n "$UPLINK_IFACE" ] && [ "$UPLINK_NAT" != "1" ]; then
  mirror_pi_warn "Uplink ${UPLINK_IFACE} presente ma NAT spento. Riapplica: sudo ./scripts/mirror_network_apply_mode.sh --mode misto"
fi

if [ "$MODE" = "event" ] && [ "$HAS_INTERNET" = "1" ]; then
  mirror_pi_log "Rotta Internet presente in modalità evento: Telegram e email possono uscire. I client Omada restano sul sito locale."
fi

if [ "$MODE" = "event" ] || [ "$MODE" = "misto" ]; then
  if [ "$DHCP_EVENT_ACTIVE" != "1" ]; then
    mirror_pi_warn "Modalità ${MODE} registrata ma DHCP evento non attivo."
  fi
fi

if [ "$MODE" = "router" ] && [ "$DHCP_EVENT_ACTIVE" = "1" ]; then
  mirror_pi_warn "Modalità router registrata ma DHCP evento ancora attivo."
fi

if [ -n "$NOIP_HALT" ]; then
  mirror_pi_warn "No-IP fermo (${NOIP_HALT}). Controlla /etc/kor35/noip.env oppure: sudo ./scripts/mirror_noip_update.sh --force"
fi

echo ""
echo "--- Interfacce IPv4 ---"
ip -4 addr show | grep -E '^[0-9]+:|inet ' || true

echo ""
echo "--- Timer sync mirror ---"
if command -v systemctl >/dev/null 2>&1; then
  systemctl list-timers --no-pager 2>/dev/null | grep -E 'kor35-mirror-' || true
else
  echo "(systemd non disponibile)"
fi

echo ""
echo "--- Docker (mirror) ---"
if [ -d "$(mirror_pi_compose_dir)" ]; then
  docker ps --format 'table {{.Names}}\t{{.Status}}' 2>/dev/null | grep -E 'kor35_mirror|omada' || true
fi

echo ""
echo "Prossimi passi:"
echo "  sudo ./scripts/mirror_network_apply_mode.sh --mode router   # a casa, collegato al router"
echo "  sudo ./scripts/mirror_network_apply_mode.sh --mode event    # bosco, sito locale"
echo "  sudo ./scripts/mirror_network_apply_mode.sh --mode misto    # Omada + Internet console (telefono USB)"
echo "  Pannello WiFi staff: http://${EMERGENCY_WIFI_IP}:${EMERGENCY_PORTAL_PORT}/  o  http://pi.local/"
