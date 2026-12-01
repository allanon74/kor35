#!/usr/bin/env bash
set -euo pipefail

# NAT della modalità misto (LAN Omada → telefono USB / altra WAN).
# Se la modalità non è misto, svuota le regole senza toccare il resto della rete.
#
# Uso:
#   sudo ./scripts/mirror_network_apply_uplink.sh
#   MIRROR_UPLINK_FORCE_MODE=misto sudo ./scripts/mirror_network_apply_uplink.sh

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib_mirror_pi.sh
source "$SCRIPT_DIR/lib_mirror_pi.sh"

if [ "$(id -u)" -ne 0 ]; then
  mirror_pi_err "eseguire come root (sudo)"
  exit 1
fi

mirror_pi_load_config

MODE="${MIRROR_UPLINK_FORCE_MODE:-$(mirror_pi_read_mode_state)}"
if [ "$MODE" != "misto" ]; then
  mirror_pi_uplink_nat_clear
  exit 0
fi

LAN_IFACE="$(mirror_pi_detect_lan_interface)" || LAN_IFACE="${EVENT_LAN_INTERFACE:-eth0}"
if UPLINK="$(mirror_pi_detect_uplink "$LAN_IFACE" "$EMERGENCY_WIFI_INTERFACE")"; then
  mirror_pi_uplink_nat_apply "$UPLINK" "$LAN_IFACE" \
    || mirror_pi_warn "NAT verso ${UPLINK} non applicato"
else
  mirror_pi_uplink_nat_clear
  mirror_pi_warn "Modalità misto senza uplink. Collega un telefono in tethering USB (o un'altra WAN): le console su kor35-larp non hanno Internet finché non c'è una rotta."
fi
exit 0
