"""
Rotta Internet per Telegram, email, FCM e web push.

Sul Pi in bosco queste chiamate restano appese finché non scade il timeout
e rallentano l'invio dei messaggi. Se non c'è una rotta TCP, i canali esterni
si saltano: il messaggio in-app e il WebSocket non dipendono da qui.

KOR35_OUTBOUND_NOTIFY:
  auto (default) — sonda 1.1.1.1 e 9.9.9.9, risultato in cache
  on             — prova sempre
  off            — non prova mai
"""
from __future__ import annotations

import logging
import socket
import sys
import threading
from typing import Callable, TypeVar

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

_CACHE_KEY = "kor35_outbound_reachable"
_TTL_OK = 90
_TTL_FAIL = 30
_PROBE_TARGETS = (("1.1.1.1", 443), ("9.9.9.9", 443))

T = TypeVar("T")


def _mode() -> str:
    raw = getattr(settings, "KOR35_OUTBOUND_NOTIFY", "auto") or "auto"
    return str(raw).strip().lower()


def _tcp_open(host: str, port: int, timeout: float) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def probe_outbound() -> bool:
    """True se almeno un indirizzo pubblico risponde su TCP. Non usa il DNS."""
    for host, port in _PROBE_TARGETS:
        if _tcp_open(host, port, 0.8):
            return True
    return False


def outbound_reachable() -> bool:
    try:
        cached = cache.get(_CACHE_KEY)
    except Exception:
        cached = None
    if cached is not None:
        return bool(int(cached))
    ok = probe_outbound()
    try:
        cache.set(_CACHE_KEY, 1 if ok else 0, _TTL_OK if ok else _TTL_FAIL)
    except Exception:
        pass
    return ok


def note_outbound_failure() -> None:
    """Una chiamata esterna è scaduta: per un po' non riprovare su ogni destinatario."""
    try:
        cache.set(_CACHE_KEY, 0, _TTL_FAIL)
    except Exception:
        pass


def _log_skip_once() -> None:
    try:
        if not cache.add("kor35_outbound_skip_logged", 1, 60):
            return
    except Exception:
        pass
    logger.info(
        "Notifiche esterne sospese: nessuna rotta Internet. "
        "I messaggi in-app non aspettano Telegram, email o push."
    )


def external_channels_allowed() -> bool:
    mode = _mode()
    if mode == "off":
        return False
    if mode == "on":
        return True
    # I test mockano i canali: non saltarli solo perché il runner è isolato.
    if "test" in sys.argv:
        return True
    ok = outbound_reachable()
    if not ok:
        _log_skip_once()
    return ok


def run_bounded(fn: Callable[[], T], timeout: float) -> tuple[T | None, BaseException | None]:
    """Esegue fn e non aspetta oltre `timeout` secondi (copre anche il DNS appeso)."""
    box: dict = {}

    def _run() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:  # noqa: BLE001 — la rilanciamo al chiamante
            box["error"] = exc
        finally:
            try:
                from django.db import connections

                connections.close_all()
            except Exception:
                pass

    thread = threading.Thread(target=_run, name="kor35-outbound", daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        note_outbound_failure()
        return None, TimeoutError(f"oltre {timeout:.0f}s")
    if "error" in box:
        return None, box["error"]
    return box.get("value"), None
