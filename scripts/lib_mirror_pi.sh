#!/usr/bin/env bash
# Libreria comune per script rete/diagnostica mirror Pi.
# shellcheck shell=bash

KOR35_MIRROR_CONFIG_DEFAULT="/etc/kor35/mirror-network.env"
KOR35_MIRROR_STATE_FILE_DEFAULT="/var/lib/kor35/mirror-network-mode"

mirror_pi_repo_root() {
  local lib_dir
  lib_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  cd "$lib_dir/.." && pwd
}

mirror_pi_load_config() {
  local config_file="${KOR35_MIRROR_CONFIG:-$KOR35_MIRROR_CONFIG_DEFAULT}"
  KOR35_REPO_PATH="${KOR35_REPO_PATH:-/home/pi/kor35-replica}"
  EVENT_LAN_INTERFACE="${EVENT_LAN_INTERFACE:-eth0}"
  EVENT_LAN_IP="${EVENT_LAN_IP:-192.168.100.1}"
  EVENT_LAN_CIDR="${EVENT_LAN_CIDR:-24}"
  EVENT_DHCP_RANGE_START="${EVENT_DHCP_RANGE_START:-192.168.100.50}"
  EVENT_DHCP_RANGE_END="${EVENT_DHCP_RANGE_END:-192.168.100.200}"
  EMERGENCY_WIFI_INTERFACE="${EMERGENCY_WIFI_INTERFACE:-wlan0}"
  EMERGENCY_WIFI_SSID="${EMERGENCY_WIFI_SSID:-Pi_emergenza}"
  EMERGENCY_WIFI_IP="${EMERGENCY_WIFI_IP:-10.42.0.1}"
  EMERGENCY_WIFI_CIDR="${EMERGENCY_WIFI_CIDR:-24}"
  LOCAL_DNS_DOMAINS="${LOCAL_DNS_DOMAINS:-www.kor35.it,kor35.it,kor35.ddns.net}"
  INTERNET_CHECK_URL="${INTERNET_CHECK_URL:-https://www.kor35.it/api/healthz/}"
  INTERNET_CHECK_TIMEOUT_SEC="${INTERNET_CHECK_TIMEOUT_SEC:-8}"
  COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-kor35-replica}"
  # Uplink WAN per la modalità misto (vuoto = rileva telefono USB / default route).
  MIRROR_UPLINK_INTERFACE="${MIRROR_UPLINK_INTERFACE:-}"
  EMERGENCY_PORTAL_PORT="${EMERGENCY_PORTAL_PORT:-8095}"
  MIRROR_PANEL_PIN="${MIRROR_PANEL_PIN:-}"
  MIRROR_NET_SYSFS="${MIRROR_NET_SYSFS:-/sys/class/net}"

  if [ -f "$config_file" ]; then
    # shellcheck disable=SC1090
    source "$config_file"
  fi

  KOR35_BACKEND_ENV_FILE="${KOR35_BACKEND_ENV_FILE:-${KOR35_REPO_PATH}/backend/.env.mirror}"
  KOR35_MIRROR_STATE_FILE="${KOR35_MIRROR_STATE_FILE:-$KOR35_MIRROR_STATE_FILE_DEFAULT}"
}

mirror_pi_log() {
  echo "[mirror-pi] $*"
}

mirror_pi_warn() {
  echo "[mirror-pi] ATTENZIONE: $*" >&2
}

mirror_pi_err() {
  echo "[mirror-pi] ERRORE: $*" >&2
}

mirror_pi_detect_lan_interface() {
  local iface="${EVENT_LAN_INTERFACE:-eth0}"
  if ip link show "$iface" >/dev/null 2>&1; then
    echo "$iface"
    return 0
  fi
  for iface in en* end* eth*; do
    if [ -d "/sys/class/net/$iface" ] && [ "$iface" != "lo" ]; then
      echo "$iface"
      return 0
    fi
  done
  echo "${EVENT_LAN_INTERFACE:-eth0}"
  return 1
}

mirror_pi_has_internet() {
  local url="${1:-$INTERNET_CHECK_URL}"
  local timeout="${2:-$INTERNET_CHECK_TIMEOUT_SEC}"
  curl -fsS --max-time "$timeout" "$url" >/dev/null 2>&1
}

mirror_pi_compose_dir() {
  echo "${KOR35_REPO_PATH}/config/docker"
}

mirror_pi_write_mode_state() {
  local mode="$1"
  local state_file="${KOR35_MIRROR_STATE_FILE:-$KOR35_MIRROR_STATE_FILE_DEFAULT}"
  mkdir -p "$(dirname "$state_file")"
  printf '%s\n' "$mode" >"$state_file"
}

mirror_pi_read_mode_state() {
  local state_file="${KOR35_MIRROR_STATE_FILE:-$KOR35_MIRROR_STATE_FILE_DEFAULT}"
  if [ -f "$state_file" ]; then
    tr -d '[:space:]' <"$state_file"
  else
    echo "unknown"
  fi
}

mirror_pi_service_active() {
  if ! command -v systemctl >/dev/null 2>&1; then
    return 1
  fi
  systemctl is-active --quiet "$1" 2>/dev/null
}

mirror_pi_render_template() {
  local src="$1"
  local dst="$2"
  sed \
    -e "s|@EVENT_LAN_INTERFACE@|${EVENT_LAN_INTERFACE}|g" \
    -e "s|@EVENT_LAN_IP@|${EVENT_LAN_IP}|g" \
    -e "s|@EVENT_LAN_CIDR@|${EVENT_LAN_CIDR}|g" \
    -e "s|@EVENT_DHCP_RANGE_START@|${EVENT_DHCP_RANGE_START}|g" \
    -e "s|@EVENT_DHCP_RANGE_END@|${EVENT_DHCP_RANGE_END}|g" \
    -e "s|@EMERGENCY_WIFI_INTERFACE@|${EMERGENCY_WIFI_INTERFACE}|g" \
    -e "s|@EMERGENCY_WIFI_SSID@|${EMERGENCY_WIFI_SSID}|g" \
    -e "s|@EMERGENCY_WIFI_IP@|${EMERGENCY_WIFI_IP}|g" \
    -e "s|@EMERGENCY_WIFI_PASSPHRASE@|${EMERGENCY_WIFI_PASSPHRASE:-CHANGE_ME_EMERGENCY_PSK}|g" \
    -e "s|@LOCAL_DNS_DOMAINS@|${LOCAL_DNS_DOMAINS}|g" \
    "$src" >"$dst"
}

# Hotspot staff su wlan0 (10.42.0.1): NM Hotspot-Emergenza oppure hostapd systemd.
mirror_pi_try_nm_hotspot() {
  if ! command -v nmcli >/dev/null 2>&1; then
    return 1
  fi
  if ! nmcli -t -f NAME con show 2>/dev/null | grep -qx 'Hotspot-Emergenza'; then
    return 1
  fi

  if command -v rfkill >/dev/null 2>&1 && rfkill list wifi 2>/dev/null | grep -q 'Soft blocked: yes'; then
    rfkill unblock wifi 2>/dev/null || true
  fi
  nmcli radio wifi on 2>/dev/null || true
  nmcli dev set "$EMERGENCY_WIFI_INTERFACE" managed yes 2>/dev/null || true

  local active_on_wifi
  active_on_wifi="$(
    nmcli -t -f NAME,DEVICE con show --active 2>/dev/null \
      | awk -F: -v dev="$EMERGENCY_WIFI_INTERFACE" '$2 == dev {print $1}' \
      | grep -vx 'Hotspot-Emergenza' || true
  )"
  for con in $active_on_wifi; do
    nmcli con down "$con" 2>/dev/null || true
  done

  nmcli con modify Hotspot-Emergenza \
    connection.interface-name "$EMERGENCY_WIFI_INTERFACE" \
    connection.autoconnect yes 2>/dev/null || true

  if ! nmcli -t -f NAME con show --active 2>/dev/null | grep -qx 'Hotspot-Emergenza'; then
    local nm_err=""
    nm_err="$(nmcli con up Hotspot-Emergenza 2>&1)" || mirror_pi_warn "nmcli con up Hotspot-Emergenza: ${nm_err}"
  fi

  if mirror_pi_emergency_wifi_up; then
    return 0
  fi
  return 1
}

mirror_pi_recreate_nm_hotspot() {
  local psk="${EMERGENCY_WIFI_PASSPHRASE:-}"
  if [ -z "$psk" ] || [ "$psk" = "CHANGE_ME_EMERGENCY_PSK" ]; then
    return 1
  fi
  if ! command -v nmcli >/dev/null 2>&1; then
    return 1
  fi

  mirror_pi_log "Ricreo profilo NM Hotspot-Emergenza (${EMERGENCY_WIFI_SSID})"
  nmcli con down Hotspot-Emergenza 2>/dev/null || true
  nmcli con delete Hotspot-Emergenza 2>/dev/null || true
  nmcli dev set "$EMERGENCY_WIFI_INTERFACE" managed yes 2>/dev/null || true

  local nm_err=""
  nm_err="$(
    nmcli device wifi hotspot \
      ifname "$EMERGENCY_WIFI_INTERFACE" \
      con-name Hotspot-Emergenza \
      ssid "$EMERGENCY_WIFI_SSID" \
      password "$psk" \
      ipv4.method shared \
      connection.autoconnect yes 2>&1
  )" || {
    mirror_pi_warn "nmcli device wifi hotspot fallito: ${nm_err}"
    return 1
  }

  mirror_pi_emergency_wifi_up
}

mirror_pi_try_hostapd_hotspot() {
  if [ ! -f /etc/kor35/hostapd-emergency.conf ]; then
    mirror_pi_warn "manca /etc/kor35/hostapd-emergency.conf — esegui install_mirror_network.sh"
    return 1
  fi
  if [ -z "${EMERGENCY_WIFI_PASSPHRASE:-}" ] || [ "${EMERGENCY_WIFI_PASSPHRASE}" = "CHANGE_ME_EMERGENCY_PSK" ]; then
    mirror_pi_warn "EMERGENCY_WIFI_PASSPHRASE non configurata in /etc/kor35/mirror-network.env"
    return 1
  fi

  if command -v nmcli >/dev/null 2>&1; then
    nmcli con down Hotspot-Emergenza 2>/dev/null || true
    nmcli dev disconnect "$EMERGENCY_WIFI_INTERFACE" 2>/dev/null || true
    nmcli dev set "$EMERGENCY_WIFI_INTERFACE" managed no 2>/dev/null || true
  fi

  systemctl enable kor35-mirror-emergency-wifi.service 2>/dev/null || true
  if mirror_pi_service_active kor35-mirror-emergency-wifi.service; then
    systemctl restart kor35-mirror-emergency-wifi.service || return 1
  else
    systemctl start kor35-mirror-emergency-wifi.service || return 1
  fi

  sleep 1
  mirror_pi_emergency_wifi_up
}

mirror_pi_ensure_emergency_wifi() {
  if mirror_pi_try_nm_hotspot; then
    mirror_pi_log "WiFi emergenza: NetworkManager Hotspot-Emergenza"
    return 0
  fi

  if mirror_pi_recreate_nm_hotspot; then
    mirror_pi_log "WiFi emergenza: NetworkManager Hotspot-Emergenza (ricreato)"
    return 0
  fi

  if mirror_pi_try_hostapd_hotspot; then
    mirror_pi_log "WiFi emergenza: hostapd (kor35-mirror-emergency-wifi.service)"
    return 0
  fi

  if command -v nmcli >/dev/null 2>&1; then
    nmcli dev set "$EMERGENCY_WIFI_INTERFACE" managed no 2>/dev/null || true
  fi
  if ! ip -4 addr show dev "$EMERGENCY_WIFI_INTERFACE" 2>/dev/null | grep -q "${EMERGENCY_WIFI_IP}/"; then
    ip link set "$EMERGENCY_WIFI_INTERFACE" up 2>/dev/null || true
    ip addr add "${EMERGENCY_WIFI_IP}/${EMERGENCY_WIFI_CIDR}" dev "$EMERGENCY_WIFI_INTERFACE" 2>/dev/null || true
  fi
  return 1
}

mirror_pi_diagnose_emergency_wifi() {
  echo ""
  mirror_pi_log "=== Diagnostica WiFi emergenza ==="
  echo "Interfaccia attesa: ${EMERGENCY_WIFI_INTERFACE:-wlan0} SSID=${EMERGENCY_WIFI_SSID:-?} IP=${EMERGENCY_WIFI_IP:-10.42.0.1}"
  if command -v rfkill >/dev/null 2>&1; then
    echo "--- rfkill ---"
    rfkill list 2>/dev/null || true
  fi
  if command -v nmcli >/dev/null 2>&1; then
    echo "--- nmcli device ---"
    nmcli -f DEVICE,TYPE,STATE,CONNECTION device 2>/dev/null || true
    echo "--- nmcli Hotspot-Emergenza ---"
    nmcli con show Hotspot-Emergenza 2>/dev/null | head -40 || echo "(profilo assente)"
  fi
  echo "--- ip wlan ---"
  ip -4 addr show dev "${EMERGENCY_WIFI_INTERFACE:-wlan0}" 2>/dev/null || true
  echo "--- hostapd unit ---"
  systemctl is-enabled kor35-mirror-emergency-wifi.service 2>/dev/null || true
  systemctl is-active kor35-mirror-emergency-wifi.service 2>/dev/null || true
  journalctl -u kor35-mirror-emergency-wifi.service -n 15 --no-pager 2>/dev/null || true
}

mirror_pi_emergency_wifi_up() {
  if mirror_pi_service_active kor35-mirror-emergency-wifi.service; then
    return 0
  fi
  if command -v nmcli >/dev/null 2>&1; then
    if nmcli -t -f NAME con show --active 2>/dev/null | grep -qx 'Hotspot-Emergenza'; then
      return 0
    fi
  fi
  if ip -4 addr show dev "${EMERGENCY_WIFI_INTERFACE:-wlan0}" 2>/dev/null | grep -q "${EMERGENCY_WIFI_IP:-10.42.0.1}/"; then
    return 0
  fi
  return 1
}

mirror_pi_reload_frontend_nginx() {
  if docker ps --format '{{.Names}}' 2>/dev/null | grep -q 'kor35_mirror_frontend'; then
    (
      cd "$(mirror_pi_compose_dir)"
      export COMPOSE_PROJECT_NAME
      export KOR35_BACKEND_ENV_FILE
      docker compose -f compose.base.yml -f compose.mirror.yml exec -T frontend nginx -s reload
    ) || mirror_pi_warn "reload nginx fallito (container frontend non pronto?)"
  fi
}

# Interfaccia con un indirizzo IPv4 (usa `ip` dal PATH, così i test possono sostituirlo).
mirror_pi_iface_has_ipv4() {
  local iface="$1"
  [ -n "$iface" ] || return 1
  ip -4 -o addr show dev "$iface" 2>/dev/null | grep -q ' inet '
}

# WAN da condividere in modalità misto: telefono USB, dongle, o default route
# che non sia la LAN Omada né il WiFi staff.
mirror_pi_detect_uplink() {
  local lan="${1:-${EVENT_LAN_INTERFACE:-eth0}}"
  local emergency="${2:-${EMERGENCY_WIFI_INTERFACE:-wlan0}}"
  local explicit="${MIRROR_UPLINK_INTERFACE:-}"
  local dev name sysfs

  if [ -n "$explicit" ] && [ "$explicit" != "$lan" ] && [ "$explicit" != "$emergency" ]; then
    if mirror_pi_iface_has_ipv4 "$explicit"; then
      printf '%s\n' "$explicit"
      return 0
    fi
  fi

  dev="$(
    ip -4 route show default 2>/dev/null \
      | awk '{for (i = 1; i <= NF; i++) if ($i == "dev") { print $(i + 1); exit }}' \
      | head -n 1 || true
  )"
  if [ -n "$dev" ] && [ "$dev" != "$lan" ] && [ "$dev" != "$emergency" ]; then
    case "$dev" in
      lo|docker*|br-*|veth*|tun*|wg*|tailscale*|nm-*) ;;
      *)
        if mirror_pi_iface_has_ipv4 "$dev"; then
          printf '%s\n' "$dev"
          return 0
        fi
        ;;
    esac
  fi

  sysfs="${MIRROR_NET_SYSFS:-/sys/class/net}"
  for name in "$sysfs"/*; do
    [ -e "$name" ] || continue
    name="$(basename "$name")"
    case "$name" in
      lo|docker*|br-*|veth*|tun*|wg*|tailscale*|"$lan"|"$emergency") continue ;;
    esac
    case "$name" in
      usb*|enx*|wwan*|rndis*)
        if mirror_pi_iface_has_ipv4 "$name"; then
          printf '%s\n' "$name"
          return 0
        fi
        ;;
    esac
  done
  return 1
}

mirror_pi_uplink_nat_clear() {
  if ! command -v iptables >/dev/null 2>&1; then
    return 0
  fi
  iptables -t nat -F KOR35_MISTO 2>/dev/null || true
  iptables -F KOR35_MISTO_FWD 2>/dev/null || true
}

mirror_pi_uplink_nat_active() {
  command -v iptables >/dev/null 2>&1 || return 1
  iptables -t nat -S KOR35_MISTO 2>/dev/null | grep -q MASQUERADE
}

# Condivide la subnet evento verso l'uplink. Le catene restano anche se vuote,
# così un nuovo apply non duplica i jump.
mirror_pi_uplink_nat_apply() {
  local uplink="$1"
  local lan="$2"
  local cidr="${EVENT_LAN_IP}/${EVENT_LAN_CIDR}"

  if [ -z "$uplink" ] || [ -z "$lan" ]; then
    mirror_pi_err "NAT: uplink o LAN mancante"
    return 1
  fi
  if ! command -v iptables >/dev/null 2>&1; then
    mirror_pi_warn "iptables assente: NAT uplink non applicato"
    return 1
  fi
  sysctl -w net.ipv4.ip_forward=1 >/dev/null 2>&1 || true

  iptables -t nat -N KOR35_MISTO 2>/dev/null || true
  iptables -t nat -F KOR35_MISTO
  if ! iptables -t nat -C POSTROUTING -j KOR35_MISTO 2>/dev/null; then
    iptables -t nat -A POSTROUTING -j KOR35_MISTO
  fi
  iptables -t nat -A KOR35_MISTO -s "$cidr" -o "$uplink" -j MASQUERADE

  iptables -N KOR35_MISTO_FWD 2>/dev/null || true
  iptables -F KOR35_MISTO_FWD
  if ! iptables -C FORWARD -j KOR35_MISTO_FWD 2>/dev/null; then
    iptables -I FORWARD 1 -j KOR35_MISTO_FWD
  fi
  iptables -A KOR35_MISTO_FWD -i "$lan" -o "$uplink" -j ACCEPT
  if ! iptables -A KOR35_MISTO_FWD -i "$uplink" -o "$lan" -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT 2>/dev/null; then
    iptables -A KOR35_MISTO_FWD -i "$uplink" -o "$lan" -m state --state RELATED,ESTABLISHED -j ACCEPT
  fi
  if iptables -nL DOCKER-USER >/dev/null 2>&1; then
    if ! iptables -C DOCKER-USER -j KOR35_MISTO_FWD 2>/dev/null; then
      iptables -I DOCKER-USER 1 -j KOR35_MISTO_FWD
    fi
  fi
  mirror_pi_log "NAT misto: ${cidr} (${lan}) → ${uplink}"
}

mirror_pi_render_dhcp_conf() {
  local mode="$1"
  local template dst src
  case "$mode" in
    misto) template="dnsmasq-misto.conf.template" ;;
    *) template="dnsmasq-event.conf.template" ;;
  esac
  src="${KOR35_REPO_PATH}/config/mirror/network/${template}"
  dst="${KOR35_DHCP_CONF:-/etc/kor35/dnsmasq-event.conf}"
  if [ ! -f "$src" ]; then
    mirror_pi_err "template DHCP mancante: $src"
    return 1
  fi
  mkdir -p "$(dirname "$dst")"
  mirror_pi_render_template "$src" "$dst"
  mirror_pi_log "DHCP/DNS (${mode}): ${dst}"
}

mirror_pi_portal_token_file() {
  printf '%s\n' "${KOR35_PORTAL_TOKEN_FILE:-/etc/kor35/mirror-portal.token}"
}

mirror_pi_ensure_portal_token() {
  local token_file
  token_file="$(mirror_pi_portal_token_file)"
  mkdir -p "$(dirname "$token_file")"
  if [ ! -s "$token_file" ]; then
    if command -v openssl >/dev/null 2>&1; then
      openssl rand -hex 24 >"$token_file"
    else
      python3 -c 'import secrets; print(secrets.token_hex(24), end="")' >"$token_file"
    fi
    chmod 600 "$token_file"
  fi
  tr -d '[:space:]' <"$token_file"
}

mirror_pi_emergency_subnet() {
  python3 - "$EMERGENCY_WIFI_IP" "$EMERGENCY_WIFI_CIDR" <<'PY'
import ipaddress
import sys
print(ipaddress.ip_network(f"{sys.argv[1]}/{sys.argv[2]}", strict=False))
PY
}

mirror_pi_render_emergency_portal_nginx() {
  local token="$1"
  local src dst subnet
  src="${KOR35_REPO_PATH}/config/docker/nginx-docker/nginx_conf/mirror-emergency-portal.conf.example"
  dst="${KOR35_REPO_PATH}/config/docker/nginx-docker/nginx_conf/mirror-emergency-portal.conf"
  if [ ! -f "$src" ]; then
    mirror_pi_warn "template portale nginx mancante: $src"
    return 0
  fi
  subnet="$(mirror_pi_emergency_subnet)"
  sed \
    -e "s|@EMERGENCY_WIFI_IP@|${EMERGENCY_WIFI_IP}|g" \
    -e "s|@EMERGENCY_SUBNET@|${subnet}|g" \
    -e "s|@EMERGENCY_PORTAL_PORT@|${EMERGENCY_PORTAL_PORT:-8095}|g" \
    -e "s|@PORTAL_TOKEN@|${token}|g" \
    "$src" >"$dst"
  mirror_pi_log "Vhost portale emergenza: ${dst}"
}

mirror_pi_install_emergency_dns_hijack() {
  local dir="/etc/NetworkManager/dnsmasq-shared.d"
  local src="${KOR35_REPO_PATH}/config/mirror/network/dnsmasq-emergency-portal.conf.template"
  mkdir -p "$dir"
  if [ ! -f "$src" ]; then
    mirror_pi_warn "template DNS captive mancante: $src"
    return 0
  fi
  mirror_pi_render_template "$src" "${dir}/kor35-emergency.conf"
  mirror_pi_log "DNS captive hotspot: ${dir}/kor35-emergency.conf"
}

mirror_pi_install_misto_dispatcher() {
  local src="${KOR35_REPO_PATH}/config/mirror/network/nm-dispatcher-kor35-misto.sh"
  local dst="/etc/NetworkManager/dispatcher.d/90-kor35-misto"
  if [ ! -f "$src" ]; then
    mirror_pi_warn "dispatcher misto mancante: $src"
    return 0
  fi
  mkdir -p /etc/NetworkManager/dispatcher.d
  sed "s|/home/pi/kor35-replica|${KOR35_REPO_PATH}|g" "$src" >"$dst"
  chmod 755 "$dst"
  mirror_pi_log "Dispatcher uplink: ${dst}"
}
