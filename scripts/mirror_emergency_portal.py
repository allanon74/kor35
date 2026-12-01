#!/usr/bin/env python3
"""Pannello modalità del mirror, sulla WiFi staff Pi_Emergenza.

Ascolta solo sull'IP dell'hotspot (default 10.42.0.1:8095). Nginx, sulla
stessa rete, fa da captive portal verso questa porta. I client della LAN
Omada non passano il controllo sull'indirizzo sorgente.

Uso sul Pi (systemd kor35-mirror-emergency-portal.service):
    sudo ./scripts/mirror_emergency_portal.py

Autotest, senza toccare la rete:
    python3 ./scripts/mirror_emergency_portal.py --self-test
"""
from __future__ import annotations

import hmac
import ipaddress
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parent.parent
APPLY_SCRIPT = Path(__file__).resolve().parent / "mirror_network_apply_mode.sh"
ENV_FILE = Path(os.environ.get("KOR35_MIRROR_CONFIG", "/etc/kor35/mirror-network.env"))
TOKEN_FILE = Path(os.environ.get("KOR35_PORTAL_TOKEN_FILE", "/etc/kor35/mirror-portal.token"))
STATE_FILE = Path(os.environ.get("KOR35_MIRROR_STATE_FILE", "/var/lib/kor35/mirror-network-mode"))

MODES = ("router", "event", "misto")
MODE_LABELS = {
    "router": "Router",
    "event": "Evento",
    "misto": "Misto",
    "unknown": "sconosciuta",
}

_LOCK = threading.Lock()
_APPLY = {
    "running": False,
    "target": "",
    "error": "",
    "ok": True,
    "finished_at": 0.0,
}
_CFG: dict = {}


def load_env_file(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return data
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def build_config(env: dict[str, str] | None = None) -> dict:
    env = dict(env or {})
    ip = env.get("EMERGENCY_WIFI_IP") or "10.42.0.1"
    cidr = env.get("EMERGENCY_WIFI_CIDR") or "24"
    try:
        network = ipaddress.ip_network(f"{ip}/{cidr}", strict=False)
    except ValueError:
        network = ipaddress.ip_network("10.42.0.1/24", strict=False)
    pin = (env.get("MIRROR_PANEL_PIN") or "").strip()
    if pin in ("", "CHANGE_ME", "CHANGE_ME_EMERGENCY_PSK"):
        pin = ""
    token = ""
    try:
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        token = ""
    return {
        "bind_ip": ip,
        "port": int(env.get("EMERGENCY_PORTAL_PORT") or "8095"),
        "network": network,
        "ssid": env.get("EMERGENCY_WIFI_SSID") or "Pi_Emergenza",
        "pin": pin,
        "token": token,
        "event_lan_ip": env.get("EVENT_LAN_IP") or "192.168.100.1",
        "repo": env.get("KOR35_REPO_PATH") or str(ROOT),
    }


def pin_ok(given: str, expected: str) -> bool:
    if not expected:
        return True
    given = given or ""
    if len(given) != len(expected):
        return False
    return hmac.compare_digest(given, expected)


def validate_mode_change(mode: str, confirm, pin: str, expected_pin: str) -> str | None:
    if mode not in MODES:
        return "Modalità non valida. Usa router, event o misto."
    if confirm not in (True, "1", "true", "on", "yes"):
        return "Manca la conferma del cambio."
    if not pin_ok(pin or "", expected_pin):
        return "PIN errato."
    return None


def _ip_in_net(value: str, network: ipaddress.IPv4Network | ipaddress.IPv6Network) -> bool:
    try:
        return ipaddress.ip_address(value.strip()) in network
    except ValueError:
        return False


def request_allowed(peer: str, forwarded_for: str, token_header: str, cfg: dict) -> bool:
    """True solo dal WiFi staff, o dal proxy nginx che inoltra un client di quella rete."""
    if peer in ("127.0.0.1", "::1"):
        return True
    network = cfg["network"]
    if _ip_in_net(peer, network):
        return True
    expected = cfg.get("token") or ""
    if not expected or not token_header or len(token_header) != len(expected):
        return False
    if not hmac.compare_digest(token_header, expected):
        return False
    first = (forwarded_for or "").split(",")[0].strip()
    return _ip_in_net(first, network)


def _run(cmd: list[str], timeout: float = 3) -> str:
    try:
        proc = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return (proc.stdout or "").strip()


def _read_mode() -> str:
    try:
        mode = STATE_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return "unknown"
    return mode if mode in MODES else (mode or "unknown")


def _service_active(name: str) -> bool:
    return _run(["systemctl", "is-active", name], timeout=2) == "active"


def _iface_ipv4(iface: str) -> str:
    if not iface:
        return ""
    out = _run(["ip", "-4", "-o", "addr", "show", "dev", iface], timeout=2)
    for part in out.split():
        if "/" in part and part[0].isdigit():
            return part.split("/")[0]
    return ""


def collect_status() -> dict:
    cfg = _CFG
    mode = _read_mode()
    with _LOCK:
        apply = dict(_APPLY)
    uplink = ""
    # Rilevamento uplink senza applicare nulla: riusa la libreria bash.
    env = os.environ.copy()
    env["KOR35_MIRROR_CONFIG"] = str(ENV_FILE)
    try:
        proc = subprocess.run(
            [
                "bash",
                "-c",
                "source \"$1\" && mirror_pi_load_config && "
                "LAN=$(mirror_pi_detect_lan_interface || echo eth0) && "
                "mirror_pi_detect_uplink \"$LAN\" \"$EMERGENCY_WIFI_INTERFACE\"",
                "bash",
                str(ROOT / "scripts" / "lib_mirror_pi.sh"),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=4,
            env=env,
        )
        uplink = (proc.stdout or "").strip().splitlines()[-1] if proc.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        uplink = ""
    nat = "MASQUERADE" in _run(["iptables", "-t", "nat", "-S", "KOR35_MISTO"], timeout=2)
    internet = False
    # Sonda corta: non bloccare il refresh della pagina sui timeout lunghi verso il master.
    try:
        internet = subprocess.run(
            ["bash", "-c", "timeout 1 bash -c 'echo >/dev/tcp/1.1.1.1/443' || timeout 1 bash -c 'echo >/dev/tcp/9.9.9.9/443'"],
            check=False,
            timeout=3,
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        internet = False
    lan_iface = ""
    try:
        proc = subprocess.run(
            [
                "bash",
                "-c",
                "source \"$1\" && mirror_pi_load_config && mirror_pi_detect_lan_interface || true",
                "bash",
                str(ROOT / "scripts" / "lib_mirror_pi.sh"),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=3,
            env=env,
        )
        lan_iface = (proc.stdout or "").strip().splitlines()[-1] if proc.stdout else ""
    except (OSError, subprocess.TimeoutExpired):
        lan_iface = ""
    lan_ip = _iface_ipv4(lan_iface)
    if mode == "event":
        game_url = f"http://{cfg.get('event_lan_ip') or lan_ip or '192.168.100.1'}/"
    else:
        game_url = "https://www.kor35.it/"
    return {
        "mode": mode,
        "mode_label": MODE_LABELS.get(mode, mode),
        "internet": internet,
        "uplink": uplink,
        "nat": bool(nat),
        "dhcp": _service_active("kor35-mirror-dhcp-event.service"),
        "applying": bool(apply["running"]),
        "apply_target": apply["target"],
        "apply_error": apply["error"],
        "apply_ok": bool(apply["ok"]) and not apply["running"],
        "pin_required": bool(cfg.get("pin")),
        "ssid": cfg.get("ssid") or "Pi_Emergenza",
        "emergency_ip": cfg.get("bind_ip") or "10.42.0.1",
        "lan_ip": lan_ip,
        "game_url": game_url,
        "portal_hint": f"http://{cfg.get('bind_ip') or '10.42.0.1'}:{cfg.get('port') or 8095}/",
    }


def start_apply(mode: str) -> str | None:
    """Avvia il cambio. Ritorna un messaggio di errore, oppure None se è partito."""
    with _LOCK:
        if _APPLY["running"]:
            return "Un cambio è già in corso. Attendi e aggiorna la pagina."
        _APPLY["running"] = True
        _APPLY["target"] = mode
        _APPLY["error"] = ""
        _APPLY["ok"] = False

    def _worker() -> None:
        error = ""
        ok = False
        try:
            if os.environ.get("KOR35_PORTAL_DRY_RUN") == "1":
                time.sleep(0.05)
                ok = True
            elif not APPLY_SCRIPT.is_file():
                error = f"Script assente: {APPLY_SCRIPT}"
            else:
                proc = subprocess.run(
                    [str(APPLY_SCRIPT), "--mode", mode],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=150,
                )
                tail = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
                if proc.returncode == 0:
                    ok = True
                else:
                    error = tail[-1800:] or f"apply terminato con codice {proc.returncode}"
        except subprocess.TimeoutExpired:
            error = "Tempo scaduto (150s) durante il cambio modalità."
        except OSError as exc:
            error = str(exc)
        finally:
            with _LOCK:
                _APPLY["running"] = False
                _APPLY["ok"] = ok
                _APPLY["error"] = error
                _APPLY["finished_at"] = time.time()

    threading.Thread(target=_worker, name="kor35-portal-apply", daemon=True).start()
    return None


def _esc(value: object) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def render_panel(status: dict) -> str:
    mode = status.get("mode") or "unknown"
    applying = bool(status.get("applying"))
    err = status.get("apply_error") or ""
    internet = "sì" if status.get("internet") else "no"
    uplink = status.get("uplink") or "nessuno"
    nat = "attivo" if status.get("nat") else "spento"
    dhcp = "attivo" if status.get("dhcp") else "spento"
    pin_note = (
        "Questo Pi chiede un PIN (MIRROR_PANEL_PIN)."
        if status.get("pin_required")
        else "Nessun PIN: la password del WiFi staff è l'accesso. Puoi impostarne uno in /etc/kor35/mirror-network.env."
    )
    banner = ""
    if applying:
        banner = (
            f'<p class="banner">Cambio verso <strong>{_esc(MODE_LABELS.get(status.get("apply_target"), ""))}</strong> in corso. '
            "Resta su questo WiFi: se cade, riconnettiti e riapri la pagina.</p>"
        )
    elif err:
        banner = f'<p class="banner err">{_esc(err)}</p>'
    buttons = []
    blurbs = {
        "router": "A casa, cavo nel router. DHCP Omada spento. Il Pi scarica gli aggiornamenti da GitHub.",
        "event": "In gioco, senza usare il 5G dei telefoni. www.kor35.it punta al Pi. Le antenne Omada servono i giocatori.",
        "misto": "Evento con copertura 5G. I telefoni usano la rete cellulare. Il Pi dà Internet solo alle console, via WiFi Omada e un telefono USB.",
    }
    for key in MODES:
        current = " current" if key == mode else ""
        disabled = " disabled" if applying else ""
        buttons.append(
            f'<button class="mode{current}" type="submit" name="mode" value="{key}"{disabled}>'
            f'{_esc(MODE_LABELS[key])}</button>'
            f'<p class="hint">{blurbs[key]}</p>'
        )
    return f"""<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pi KOR35 — modalità</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{ margin: 0; font-family: "Segoe UI", Roboto, sans-serif; background: #12151c; color: #f2efe6; }}
  main {{ max-width: 28rem; margin: 0 auto; padding: 1rem 1rem 2rem; }}
  h1 {{ font-size: 1.35rem; margin: 0.2rem 0 0.4rem; }}
  p {{ line-height: 1.4; }}
  .meta {{ color: #b7c0c8; font-size: 0.95rem; }}
  .card {{ background: #1c2230; border-radius: 12px; padding: 0.9rem 1rem; margin: 0.8rem 0; }}
  .row {{ display: flex; justify-content: space-between; gap: 0.75rem; padding: 0.25rem 0; }}
  .row b {{ font-weight: 600; }}
  button.mode {{ display: block; width: 100%; min-height: 3rem; margin-top: 0.7rem; border-radius: 10px;
    border: 1px solid #3d4a5c; background: #2a3344; color: inherit; font-size: 1.05rem; }}
  button.mode.current {{ border-color: #e8c36a; background: #3a3424; }}
  button.mode:disabled {{ opacity: 0.55; }}
  .hint {{ margin: 0.25rem 0 0; color: #b7c0c8; font-size: 0.92rem; }}
  label {{ display: flex; align-items: center; gap: 0.5rem; margin: 0.4rem 0; }}
  input[type="password"], input[type="text"] {{ width: 8rem; min-height: 2.4rem; font-size: 1rem; }}
  .banner {{ background: #243044; border-radius: 10px; padding: 0.7rem 0.8rem; }}
  .banner.err {{ background: #3d2424; }}
  a {{ color: #e8c36a; }}
</style>
</head>
<body>
<main>
  <p class="meta">WiFi {_esc(status.get("ssid"))} · {_esc(status.get("emergency_ip"))}</p>
  <h1>Modalità del server Pi</h1>
  {banner}
  <section class="card">
    <div class="row"><span>Modalità attuale</span><b>{_esc(status.get("mode_label"))}</b></div>
    <div class="row"><span>Rotta Internet</span><b>{internet}</b></div>
    <div class="row"><span>Uplink (USB / WAN)</span><b>{_esc(uplink)}</b></div>
    <div class="row"><span>NAT verso le console</span><b>{nat}</b></div>
    <div class="row"><span>DHCP Omada</span><b>{dhcp}</b></div>
    <div class="row"><span>IP LAN</span><b>{_esc(status.get("lan_ip") or "—")}</b></div>
  </section>
  <form method="post" action="/api/mode">
    <label>PIN <input name="pin" type="password" inputmode="numeric" autocomplete="current-password" maxlength="64"></label>
    <label><input type="checkbox" name="confirm" value="1" required> Confermo il cambio modalità</label>
    {''.join(buttons)}
  </form>
  <section class="card">
    <p>Sito di gioco da questa pagina: <a href="{_esc(status.get("game_url"))}">{_esc(status.get("game_url"))}</a></p>
    <p class="hint">SSH staff: <code>ssh pi@{_esc(status.get("emergency_ip"))}</code></p>
    <p class="hint">{_esc(pin_note)}</p>
    <p class="hint">Telegram e email partono solo se c'è una rotta Internet. Senza rotta l'invio dei messaggi in gioco non resta in attesa: restano nell'app.</p>
    <p class="hint">Se il telefono non apre da solo questa pagina: {_esc(status.get("portal_hint"))} oppure http://pi.local/</p>
  </section>
</main>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "Kor35Portal/1.0"

    def log_message(self, fmt: str, *args) -> None:
        sys.stdout.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _allowed(self) -> bool:
        peer = self.client_address[0]
        return request_allowed(
            peer,
            self.headers.get("X-Forwarded-For", ""),
            self.headers.get("X-Kor35-Portal-Token", ""),
            _CFG,
        )

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _html(self, code: int, html: str) -> None:
        self._send(code, html.encode("utf-8"), "text/html; charset=utf-8")

    def _json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(code, body, "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        if not self._allowed():
            self._html(403, "<p>Pannello solo sulla rete Pi_Emergenza.</p>")
            return
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            refresh = ""
            status = collect_status()
            if status["applying"]:
                refresh = '<meta http-equiv="refresh" content="3">'
            page = render_panel(status).replace("<head>", "<head>" + refresh, 1)
            self._html(200, page)
            return
        if path == "/api/status":
            status = collect_status()
            status.pop("_unused_detect", None)
            status.pop("_probe_note", None)
            self._json(200, status)
            return
        self._html(404, "<p>Non trovato.</p>")

    def do_POST(self) -> None:  # noqa: N802
        if not self._allowed():
            self._html(403, "<p>Pannello solo sulla rete Pi_Emergenza.</p>")
            return
        path = self.path.split("?", 1)[0]
        if path != "/api/mode":
            self._html(404, "<p>Non trovato.</p>")
            return
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length < 0 or length > 4096:
            self._html(413, "<p>Richiesta troppo grande.</p>")
            return
        raw = self.rfile.read(length)
        ctype = self.headers.get("Content-Type", "")
        wants_json = "application/json" in ctype
        try:
            if wants_json:
                data = json.loads(raw.decode("utf-8") or "{}")
                mode = str(data.get("mode") or "")
                pin = str(data.get("pin") or "")
                confirm = data.get("confirm")
            else:
                parsed = parse_qs(raw.decode("utf-8"), keep_blank_values=True)
                mode = (parsed.get("mode") or [""])[0]
                pin = (parsed.get("pin") or [""])[0]
                confirm = (parsed.get("confirm") or [""])[0]
        except (UnicodeError, json.JSONDecodeError):
            self._html(400, "<p>Richiesta illeggibile.</p>")
            return
        problem = validate_mode_change(mode, confirm, pin, _CFG.get("pin") or "")
        if problem:
            if wants_json:
                self._json(400, {"ok": False, "detail": problem})
            else:
                self._html(400, f"<p>{_esc(problem)}</p><p><a href='/'>Torna al pannello</a></p>")
            return
        busy = start_apply(mode)
        if busy:
            if wants_json:
                self._json(409, {"ok": False, "detail": busy})
            else:
                self._html(409, f"<p>{_esc(busy)}</p><p><a href='/'>Torna al pannello</a></p>")
            return
        if wants_json:
            self._json(202, {"ok": True, "mode": mode, "applying": True})
            return
        self._html(
            202,
            "<!DOCTYPE html><meta charset='utf-8'><meta http-equiv='refresh' content='2;url=/'>"
            f"<p>Cambio verso {_esc(MODE_LABELS[mode])} avviato. La pagina si aggiorna da sola.</p>",
        )


class PortalServer(ThreadingHTTPServer):
    allow_reuse_address = True


def serve() -> None:
    global _CFG
    env = load_env_file(ENV_FILE)
    _CFG = build_config(env)
    bind_ip = _CFG["bind_ip"]
    port = _CFG["port"]
    while True:
        try:
            httpd = PortalServer((bind_ip, port), Handler)
        except OSError as exc:
            print(f"[portal] bind {bind_ip}:{port} non riuscito ({exc}), riprovo", flush=True)
            time.sleep(2)
            env = load_env_file(ENV_FILE)
            _CFG = build_config(env)
            bind_ip = _CFG["bind_ip"]
            port = _CFG["port"]
            continue
        print(f"[portal] in ascolto su http://{bind_ip}:{port}/", flush=True)
        try:
            httpd.serve_forever()
        except OSError as exc:
            print(f"[portal] server interrotto ({exc})", flush=True)
        finally:
            httpd.server_close()
        time.sleep(2)


def _self_test() -> None:
    global _CFG
    assert validate_mode_change("nope", True, "", "")
    assert validate_mode_change("misto", False, "", "")
    assert validate_mode_change("misto", True, "12", "1234")
    assert validate_mode_change("event", "1", "", "") is None
    assert pin_ok("", "")
    assert pin_ok("ab", "ab")
    assert not pin_ok("ab", "abc")
    network = ipaddress.ip_network("10.42.0.0/24")
    cfg = {"network": network, "token": "a" * 16, "pin": ""}
    assert request_allowed("10.42.0.20", "", "", cfg)
    assert request_allowed("127.0.0.1", "", "", cfg)
    assert not request_allowed("192.168.100.20", "", "", cfg)
    assert not request_allowed("172.18.0.2", "192.168.100.20", "a" * 16, cfg)
    assert request_allowed("172.18.0.2", "10.42.0.15", "a" * 16, cfg)
    assert not request_allowed("172.18.0.2", "10.42.0.15", "b" * 16, cfg)
    html = render_panel(
        {
            "mode": "router",
            "mode_label": "Router",
            "internet": False,
            "uplink": "",
            "nat": False,
            "dhcp": False,
            "applying": False,
            "apply_error": "",
            "pin_required": False,
            "ssid": "Pi_Emergenza",
            "emergency_ip": "10.42.0.1",
            "lan_ip": "192.168.1.200",
            "game_url": "https://www.kor35.it/",
            "portal_hint": "http://10.42.0.1:8095/",
        }
    )
    for label in ("Router", "Evento", "Misto"):
        assert label in html, label
    assert 'name="confirm"' in html
    assert "http://10.42.0.1:8095/" in html

    os.environ["KOR35_PORTAL_DRY_RUN"] = "1"
    _CFG = {
        "bind_ip": "127.0.0.1",
        "port": 0,
        "network": network,
        "ssid": "Pi_Emergenza",
        "pin": "4242",
        "token": "",
        "event_lan_ip": "192.168.100.1",
        "repo": str(ROOT),
    }
    httpd = PortalServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        import urllib.error
        import urllib.request

        # Senza conferma: rifiutato.
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/mode",
            data=b'{"mode":"misto","confirm":false,"pin":"4242"}',
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req, timeout=3)
            raise SystemExit("atteso 400 senza conferma")
        except urllib.error.HTTPError as exc:
            assert exc.code == 400, exc.code

        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/mode",
            data=b'{"mode":"misto","confirm":true,"pin":"4242"}',
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            assert resp.status == 202
            body = json.loads(resp.read().decode("utf-8"))
            assert body["mode"] == "misto"
        deadline = time.time() + 2
        while time.time() < deadline:
            with _LOCK:
                if not _APPLY["running"] and _APPLY["ok"]:
                    break
            time.sleep(0.02)
        else:
            raise SystemExit("apply dry-run non concluso")
    finally:
        httpd.shutdown()
        httpd.server_close()
    print("mirror_emergency_portal self-test OK")


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        _self_test()
    else:
        serve()
