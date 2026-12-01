#!/usr/bin/env bash
set -euo pipefail

# Applica modalità rete mirror Pi: router | event | misto | auto
#
# router — DHCP dal router, spegne dnsmasq 192.168.100.0/24, rimuove vhost HTTP evento
# event  — IP statico 192.168.100.1, DHCP+DNS locale, abilita vhost HTTP www.kor35.it
# misto  — come event per Omada/DHCP, ma DNS pubblico e NAT verso telefono USB / WAN
# auto   — se la modalità salvata è misto la mantiene; altrimenti event senza internet, router con internet
#
# Uso:
#   sudo ./scripts/mirror_network_apply_mode.sh --mode router
#   sudo ./scripts/mirror_network_apply_mode.sh --mode event
#   sudo ./scripts/mirror_network_apply_mode.sh --mode misto
#   sudo ./scripts/mirror_network_apply_mode.sh --mode auto

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib_mirror_pi.sh
source "$SCRIPT_DIR/lib_mirror_pi.sh"

MODE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --mode)
      MODE="${2:-}"
      shift 2
      ;;
    -h|--help)
      sed -n '1,14p' "$0"
      exit 0
      ;;
    *)
      mirror_pi_err "argomento non riconosciuto: $1"
      exit 1
      ;;
  esac
done

if [ -z "$MODE" ]; then
  mirror_pi_err "specificare --mode router|event|misto|auto"
  exit 1
fi

if [ "$(id -u)" -ne 0 ]; then
  mirror_pi_err "eseguire come root (sudo)"
  exit 1
fi

mirror_pi_load_config
LAN_IFACE="$(mirror_pi_detect_lan_interface)" || {
  mirror_pi_err "interfaccia LAN evento non trovata (${EVENT_LAN_INTERFACE})"
  exit 1
}

if [ "$MODE" = "auto" ]; then
  current="$(mirror_pi_read_mode_state)"
  if [ "$current" = "misto" ]; then
    MODE="misto"
    mirror_pi_log "auto: modalità misto già scelta, la mantengo"
  elif mirror_pi_has_internet; then
    MODE="router"
    mirror_pi_log "auto: internet OK → modalità router"
  else
    MODE="event"
    mirror_pi_log "auto: internet assente → modalità evento"
  fi
fi

case "$MODE" in
  router|event|misto) ;;
  *)
    mirror_pi_err "modalità non valida: $MODE (usa router|event|misto|auto)"
    exit 1
    ;;
esac

apply_event_lan_ip() {
  mirror_pi_log "LAN evento: ${EVENT_LAN_IP}/${EVENT_LAN_CIDR} su ${LAN_IFACE}"
  if command -v nmcli >/dev/null 2>&1; then
    nmcli dev set "$LAN_IFACE" managed yes 2>/dev/null || true
    if ! nmcli -t -f NAME con show | grep -qx 'kor35-mirror-event'; then
      nmcli con add type ethernet ifname "$LAN_IFACE" con-name kor35-mirror-event \
        ipv4.method manual ipv4.addresses "${EVENT_LAN_IP}/${EVENT_LAN_CIDR}" \
        ipv6.method ignore autoconnect yes
    else
      nmcli con modify kor35-mirror-event \
        ipv4.method manual ipv4.addresses "${EVENT_LAN_IP}/${EVENT_LAN_CIDR}" \
        connection.interface-name "$LAN_IFACE"
    fi
    nmcli con down kor35-mirror-router 2>/dev/null || true
    nmcli con down netplan-eth0 2>/dev/null || true
    if ! nmcli --wait 45 con up kor35-mirror-event 2>/dev/null; then
      mirror_pi_warn "nmcli con up kor35-mirror-event timeout — fallback ip statico su ${LAN_IFACE}"
      nmcli con down kor35-mirror-event 2>/dev/null || true
      dhclient -r "$LAN_IFACE" 2>/dev/null || true
      ip addr flush dev "$LAN_IFACE" 2>/dev/null || true
      ip link set "$LAN_IFACE" up
      ip addr add "${EVENT_LAN_IP}/${EVENT_LAN_CIDR}" dev "$LAN_IFACE" 2>/dev/null || true
    fi
  else
    dhclient -r "$LAN_IFACE" 2>/dev/null || true
    ip addr flush dev "$LAN_IFACE"
    ip link set "$LAN_IFACE" up
    ip addr add "${EVENT_LAN_IP}/${EVENT_LAN_CIDR}" dev "$LAN_IFACE"
  fi
}

apply_router_dhcp() {
  mirror_pi_log "LAN router: DHCP client su ${LAN_IFACE}"
  systemctl stop kor35-mirror-dhcp-event.service 2>/dev/null || true

  if command -v nmcli >/dev/null 2>&1; then
    nmcli dev set "$LAN_IFACE" managed yes 2>/dev/null || true
    nmcli con down kor35-mirror-event 2>/dev/null || true
    # Pi con netplan: rimuovi IP statico evento (es. 192.168.100.10) e usa solo DHCP router.
    if nmcli -t -f NAME con show | grep -qx 'netplan-eth0'; then
      nmcli con modify netplan-eth0 \
        ipv4.method auto ipv4.addresses "" \
        connection.interface-name "$LAN_IFACE" \
        connection.autoconnect yes
      nmcli con down kor35-mirror-router 2>/dev/null || true
      nmcli --wait 45 con up netplan-eth0 || mirror_pi_warn "nmcli up netplan-eth0 lento o fallito"
      return 0
    fi
    if ! nmcli -t -f NAME con show | grep -qx 'kor35-mirror-router'; then
      nmcli con add type ethernet ifname "$LAN_IFACE" con-name kor35-mirror-router \
        ipv4.method auto ipv6.method ignore autoconnect yes
    else
      nmcli con modify kor35-mirror-router ipv4.method auto connection.interface-name "$LAN_IFACE"
    fi
    nmcli --wait 45 con up kor35-mirror-router || mirror_pi_warn "nmcli up kor35-mirror-router lento o fallito"
  else
    ip addr flush dev "$LAN_IFACE" 2>/dev/null || true
    ip link set "$LAN_IFACE" up
    dhclient "$LAN_IFACE" 2>/dev/null || true
  fi
}

enable_nginx_event_vhost() {
  local src="${KOR35_REPO_PATH}/config/docker/nginx-docker/nginx_conf/mirror-event-local.conf.example"
  local dst="${KOR35_REPO_PATH}/config/docker/nginx-docker/nginx_conf/mirror-event-local.conf"
  if [ ! -f "$src" ]; then
    mirror_pi_warn "template nginx evento mancante: $src"
    return 0
  fi
  cp "$src" "$dst"
  mirror_pi_log "Abilitato vhost HTTP evento: mirror-event-local.conf"
  mirror_pi_reload_frontend_nginx
}

disable_nginx_event_vhost() {
  local dst="${KOR35_REPO_PATH}/config/docker/nginx-docker/nginx_conf/mirror-event-local.conf"
  if [ -f "$dst" ]; then
    rm -f "$dst"
    mirror_pi_log "Rimosso vhost HTTP evento"
    mirror_pi_reload_frontend_nginx
  fi
}

restart_event_dhcp() {
  systemctl enable kor35-mirror-dhcp-event.service
  systemctl restart kor35-mirror-dhcp-event.service
}

ensure_emergency_wifi() {
  mirror_pi_ensure_emergency_wifi
}

ensure_stack() {
  if [ -x "${KOR35_REPO_PATH}/scripts/mirror_boot_stack.sh" ]; then
    sudo -u pi env \
      KOR35_REPO_PATH="$KOR35_REPO_PATH" \
      COMPOSE_PROJECT_NAME="$COMPOSE_PROJECT_NAME" \
      KOR35_BACKEND_ENV_FILE="$KOR35_BACKEND_ENV_FILE" \
      "${KOR35_REPO_PATH}/scripts/mirror_boot_stack.sh" || mirror_pi_warn "mirror_boot_stack non riuscito"
  fi
}

case "$MODE" in
  event)
    apply_event_lan_ip
    mirror_pi_render_dhcp_conf event
    restart_event_dhcp
    enable_nginx_event_vhost
    ensure_stack
    mirror_pi_log "Modalità EVENTO: Omada UI su http://${EVENT_LAN_IP}:8088 — giocatori su WiFi kor35-larp → http://www.kor35.it/"
    mirror_pi_log "Telegram/email: se colleghi un telefono USB (tethering) o un'altra WAN, il Pi la usa per le notifiche. I client Omada restano sul sito locale (niente NAT)."
    ;;
  misto)
    apply_event_lan_ip
    mirror_pi_render_dhcp_conf misto
    restart_event_dhcp
    disable_nginx_event_vhost
    ensure_stack
    mirror_pi_log "Modalità MISTO: DHCP Omada acceso, www.kor35.it resta il sito pubblico. Collega un telefono in tethering USB: le console su kor35-larp escono su Internet."
    ;;
  router)
    apply_router_dhcp
    systemctl disable --now kor35-mirror-dhcp-event.service 2>/dev/null || true
    disable_nginx_event_vhost
    mirror_pi_log "Modalità ROUTER: sync verso master attivo; DHCP locale 192.168.100.0/24 spento"
    ;;
esac

MIRROR_UPLINK_FORCE_MODE="$MODE" "$SCRIPT_DIR/mirror_network_apply_uplink.sh" \
  || mirror_pi_warn "aggiornamento NAT uplink non riuscito"

ensure_emergency_wifi
mirror_pi_write_mode_state "$MODE"
mirror_pi_log "Modalità applicata: $MODE"
