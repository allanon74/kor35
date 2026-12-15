"""
Pasti in game: listino sull'evento e adesione dei giocatori già iscritti.

Il versamento PayPal non usa l'account delle iscrizioni. Chi organizza i pasti
crea una raccolta (Pool o PayPal.Me) e lo staff ne incolla il link sull'evento.
La quota mostrata al giocatore è la somma dei pasti che ha scelto.
"""

from __future__ import annotations

import re
import uuid
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse, urlunparse
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.db.models import Count
from django.utils import timezone

from .models import (
    AdesionePastoScelta,
    AdesionePastiInGame,
    Evento,
    EventoPastoInGame,
    IscrizioneEventoPagamento,
)

_PAYPAL_ME_USER = re.compile(r"^[A-Za-z0-9._-]{1,50}$")
_IMPORTO_PATH = re.compile(r"^\d+(?:[.,]\d{1,2})?(?:[A-Za-z]{3})?$")

ROME = ZoneInfo("Europe/Rome")
NOTE_MAX = 4000

DISCLAIMER_PASTI_IN_GAME = (
    "Attenzione:\n"
    "L’associazione organizzatrice non effettua servizio di ristorazione né somministrazione di alimenti e bevande.\n"
    "Per agevolare i partecipanti, un gruppo di partecipanti si è reso disponibile su base volontaria "
    "per organizzare e cucinare i pasti comuni dell'evento. L'adesione a questa iniziativa è del tutto "
    "facoltativa e prevede il versamento di un rimborso spese forfettario destinato esclusivamente "
    "all'acquisto delle materie prime e dei materiali necessari.\n"
    "Aderendo, il partecipante prende atto che l'attività ha natura puramente amatoriale e conviviale "
    "tra privati, esonerando l'associazione da ogni responsabilità legata alla preparazione e al consumo "
    "degli alimenti. (Eventuali allergie o intolleranze vanno segnalate nell'apposito campo, pur non "
    "potendo garantire l'assenza di contaminazioni crociate). "
)

METODI = {choice.value for choice in AdesionePastiInGame.MetodoPagamento}


def _host_paypal(host: str) -> bool:
    host = (host or "").lower().rstrip(".")
    return host in {"paypal.com", "www.paypal.com", "paypal.me", "www.paypal.me"} or host.endswith(".paypal.com")


def normalizza_link_raccolta_paypal(raw: str) -> str:
    """
    Accetta solo link https di PayPal.
    PayPal.Me viene ridotto a https://paypal.me/nome (senza importo):
    l'importo della quota si aggiunge al momento del versamento.
    """
    text = (raw or "").strip()
    if not text:
        return ""
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"https", "http"} or not _host_paypal(host) or parsed.username or parsed.password:
        raise ValueError(
            "Il link deve essere la raccolta PayPal del giocatore che organizza i pasti (paypal.com o paypal.me)."
        )
    parts = [part for part in (parsed.path or "").split("/") if part]
    if host in {"paypal.me", "www.paypal.me"} or (parts and parts[0].lower() == "paypalme"):
        if parts and parts[0].lower() == "paypalme":
            parts = parts[1:]
        username = parts[0] if parts else ""
        if not _PAYPAL_ME_USER.match(username) or (len(parts) > 1 and not _IMPORTO_PATH.match(parts[1])):
            raise ValueError("Link PayPal.Me non valido.")
        if len(parts) > 2:
            raise ValueError("Link PayPal.Me non valido.")
        return f"https://paypal.me/{username}"
    clean = urlunparse(("https", host, parsed.path or "/", "", parsed.query, ""))
    if len(clean) > 500:
        raise ValueError("Link troppo lungo.")
    return clean


def _raccolta_sicura(evento: Evento) -> str:
    try:
        return normalizza_link_raccolta_paypal(getattr(evento, "pasti_in_game_paypal_url", "") or "")
    except ValueError:
        return ""


def link_raccolta_con_quota(raw: str, importo) -> str:
    """Per PayPal.Me aggiunge l'importo in euro. Un Pool si apre così com'è."""
    base = normalizza_link_raccolta_paypal(raw)
    if not base:
        return ""
    try:
        quota = Decimal(importo or 0).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        quota = Decimal("0.00")
    if quota <= 0 or not base.startswith("https://paypal.me/"):
        return base
    username = base.rstrip("/").rsplit("/", 1)[-1]
    return f"https://paypal.me/{username}/{format(quota, 'f')}EUR"


def euro_str(value) -> str:
    try:
        quantized = Decimal(value or 0).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        quantized = Decimal("0.00")
    return f"{quantized:.2f}"


def nome_utente(user) -> str:
    if user is None:
        return ""
    full = f"{user.first_name or ''} {user.last_name or ''}".strip()
    return full or user.username or ""


def giorno_evento_non_passato(evento: Evento, now=None) -> bool:
    """True finché, in Europa/Roma, non è passato il giorno di data_fine."""
    if evento is None or evento.archiviato_at or not evento.data_fine:
        return False
    now = now or timezone.now()
    fine = evento.data_fine
    if timezone.is_aware(fine):
        fine_data = timezone.localtime(fine, ROME).date()
    else:
        fine_data = fine.date()
    if timezone.is_aware(now):
        oggi = timezone.localtime(now, ROME).date()
    else:
        oggi = now.date()
    return oggi <= fine_data


def personaggi_iscritti(user, evento: Evento):
    """PG con cui l'utente risulta iscritto all'evento."""
    if user is None or not getattr(user, "is_authenticated", False):
        return []
    presenti = list(evento.partecipanti.filter(proprietario=user).order_by("nome"))
    if presenti:
        return presenti
    visti = set()
    extra = []
    pagamenti = (
        IscrizioneEventoPagamento.objects.filter(
            evento=evento,
            utente=user,
            stato=IscrizioneEventoPagamento.Stato.CAPTURED,
            tipo_ordine=IscrizioneEventoPagamento.TipoOrdine.ISCRIZIONE,
        )
        .select_related("personaggio")
        .order_by("personaggio__nome")
    )
    for row in pagamenti:
        if row.personaggio_id and row.personaggio_id not in visti:
            visti.add(row.personaggio_id)
            extra.append(row.personaggio)
    return extra


def utente_iscritto(user, evento: Evento) -> bool:
    if personaggi_iscritti(user, evento):
        return True
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    return IscrizioneEventoPagamento.objects.filter(
        evento=evento,
        utente=user,
        stato=IscrizioneEventoPagamento.Stato.CAPTURED,
        tipo_ordine=IscrizioneEventoPagamento.TipoOrdine.ISCRIZIONE,
    ).exists()


def motivo_adesione_chiusa(user, evento: Evento) -> str | None:
    if evento is None:
        return "Evento non trovato."
    if evento.archiviato_at:
        return "Il plot è archiviato: le adesioni ai pasti sono chiuse."
    if not evento.pasti_in_game_attivi:
        return "I pasti in game non sono aperti per questo evento."
    if not giorno_evento_non_passato(evento):
        return "L'evento è già passato: le adesioni ai pasti sono chiuse."
    if not utente_iscritto(user, evento):
        return "Non risulti iscritto a questo evento."
    return None


def _parse_uuid(raw):
    try:
        return uuid.UUID(str(raw))
    except (TypeError, ValueError, AttributeError):
        return None


def upsert_pasti_in_game(evento: Evento, pasti_data: list | None):
    """
    Allinea il listino al payload dell'editor.
    Un pasto tolto dall'elenco ma già scelto da qualcuno viene disattivato,
    così il riepilogo staff conserva nome e costo.
    """
    if pasti_data is None:
        return
    keep_sync_ids = []
    for idx, row in enumerate(pasti_data):
        if not isinstance(row, dict):
            continue
        nome = (row.get("nome") or "").strip()
        if not nome:
            continue
        instance = None
        sync_raw = _parse_uuid(row.get("sync_id"))
        if sync_raw:
            instance = EventoPastoInGame.objects.filter(evento=evento, sync_id=sync_raw).first()
        if instance is None:
            instance = EventoPastoInGame(evento=evento)
            if sync_raw:
                instance.sync_id = sync_raw
        instance.nome = nome[:160]
        try:
            costo = Decimal(str(row.get("costo_euro") if row.get("costo_euro") not in (None, "") else 0))
        except (InvalidOperation, TypeError, ValueError):
            costo = Decimal("0")
        if costo < 0:
            costo = Decimal("0")
        instance.costo_euro = costo.quantize(Decimal("0.01"))
        try:
            ordine = row.get("ordine")
            instance.ordine = int(idx if ordine in (None, "") else ordine)
        except (TypeError, ValueError):
            instance.ordine = idx
        instance.attiva = bool(row.get("attiva", True))
        instance.save()
        keep_sync_ids.append(instance.sync_id)

    stale = EventoPastoInGame.objects.filter(evento=evento).exclude(sync_id__in=keep_sync_ids)
    for pasto in stale:
        if pasto.scelte.exists():
            if pasto.attiva:
                pasto.attiva = False
                pasto.save(update_fields=["attiva", "updated_at"])
        else:
            pasto.delete()


def _serialize_pasto(pasto: EventoPastoInGame, *, n_adesioni: int | None = None) -> dict:
    row = {
        "sync_id": str(pasto.sync_id),
        "nome": pasto.nome,
        "costo_euro": euro_str(pasto.costo_euro),
        "ordine": pasto.ordine,
        "attiva": bool(pasto.attiva),
    }
    if n_adesioni is not None:
        row["n_adesioni"] = n_adesioni
    return row


def _serialize_adesione(adesione: AdesionePastiInGame, *, personaggi_nomi: list[str] | None = None) -> dict:
    scelte = list(adesione.scelte.all())
    pasti = []
    totale = Decimal("0.00")
    pasto_sync_ids = []
    for scelta in scelte:
        pasto = scelta.pasto
        if pasto is None:
            continue
        costo = Decimal(pasto.costo_euro or 0)
        totale += costo
        pasti.append(
            {
                "sync_id": str(pasto.sync_id),
                "nome": pasto.nome,
                "costo_euro": euro_str(costo),
                "attiva": bool(pasto.attiva),
            }
        )
        if pasto.attiva:
            pasto_sync_ids.append(str(pasto.sync_id))
    metodo = adesione.metodo_pagamento
    return {
        "id": str(adesione.id),
        "utente_nome": nome_utente(adesione.utente),
        "utente_username": getattr(adesione.utente, "username", "") or "",
        "personaggi": personaggi_nomi or [],
        "metodo_pagamento": metodo,
        "metodo_pagamento_label": adesione.get_metodo_pagamento_display(),
        "metodo_altro": adesione.metodo_altro or "",
        "note": adesione.note or "",
        "pasti": pasti,
        "pasto_sync_ids": pasto_sync_ids,
        "totale_euro": euro_str(totale),
        "updated_at": adesione.updated_at.isoformat() if adesione.updated_at else None,
    }


def serialize_per_giocatore(evento: Evento, adesione: AdesionePastiInGame | None) -> dict:
    pasti = [p for p in evento.pasti_in_game.all() if p.attiva]
    pasti.sort(key=lambda p: (p.ordine, p.nome.lower()))
    return {
        "evento_id": evento.id,
        "titolo": evento.titolo,
        "testo": evento.pasti_in_game_testo or "",
        "paypal_raccolta_url": _raccolta_sicura(evento),
        "pasti": [_serialize_pasto(p) for p in pasti],
        "adesione": _serialize_adesione(adesione) if adesione else None,
    }


def eventi_aperti_per_utente(user):
    """Eventi con pasti attivi, non passati, a cui l'utente è iscritto."""
    if user is None or not getattr(user, "is_authenticated", False):
        return []
    base = Evento.objects.filter(pasti_in_game_attivi=True, archiviato_at__isnull=True)
    iscritti = set(base.filter(partecipanti__proprietario=user).values_list("id", flat=True))
    iscritti.update(
        IscrizioneEventoPagamento.objects.filter(
            utente=user,
            stato=IscrizioneEventoPagamento.Stato.CAPTURED,
            tipo_ordine=IscrizioneEventoPagamento.TipoOrdine.ISCRIZIONE,
            evento__pasti_in_game_attivi=True,
            evento__archiviato_at__isnull=True,
        ).values_list("evento_id", flat=True)
    )
    if not iscritti:
        return []
    eventi = list(
        Evento.objects.filter(id__in=iscritti)
        .prefetch_related("pasti_in_game")
        .order_by("data_inizio", "id")
    )
    aperti = [ev for ev in eventi if giorno_evento_non_passato(ev)]
    if not aperti:
        return []
    adesioni = {
        row.evento_id: row
        for row in AdesionePastiInGame.objects.filter(
            utente=user,
            evento_id__in=[ev.id for ev in aperti],
        ).prefetch_related("scelte__pasto")
    }
    return [serialize_per_giocatore(ev, adesioni.get(ev.id)) for ev in aperti]


def _sostituisci_scelte(adesione: AdesionePastiInGame, pasti: list[EventoPastoInGame]):
    keep = []
    for pasto in pasti:
        scelta = AdesionePastoScelta.objects.filter(adesione=adesione, pasto=pasto).first()
        if scelta is None:
            scelta = AdesionePastoScelta(adesione=adesione, pasto=pasto)
            scelta.save()
        keep.append(scelta.pk)
    AdesionePastoScelta.objects.filter(adesione=adesione).exclude(pk__in=keep).delete()


def salva_adesione(user, evento: Evento, payload: dict) -> AdesionePastiInGame:
    blocco = motivo_adesione_chiusa(user, evento)
    if blocco:
        raise ValueError(blocco)

    metodo = str(payload.get("metodo_pagamento") or "").strip().upper()
    if metodo not in METODI:
        raise ValueError("Seleziona un metodo di pagamento.")
    metodo_altro = str(payload.get("metodo_altro") or "").strip()
    if metodo == AdesionePastiInGame.MetodoPagamento.ALTRO:
        if not metodo_altro:
            raise ValueError("Specifica il metodo di pagamento nel campo «Altro».")
        metodo_altro = metodo_altro[:200]
    else:
        metodo_altro = ""

    note = str(payload.get("note") or "").strip()
    if len(note) > NOTE_MAX:
        raise ValueError(f"Le note possono contenere al massimo {NOTE_MAX} caratteri.")

    richiesti = []
    for raw in payload.get("pasto_sync_ids") or []:
        parsed = _parse_uuid(raw)
        if parsed is not None:
            richiesti.append(parsed)
    if not richiesti:
        raise ValueError("Seleziona almeno un pasto.")

    attivi = {
        pasto.sync_id: pasto
        for pasto in evento.pasti_in_game.filter(attiva=True)
    }
    scelti = []
    visti = set()
    for sync_id in richiesti:
        pasto = attivi.get(sync_id)
        if pasto is None:
            raise ValueError("Uno o più pasti non sono più disponibili.")
        if sync_id in visti:
            continue
        visti.add(sync_id)
        scelti.append(pasto)

    personaggi = personaggi_iscritti(user, evento)
    personaggio = personaggi[0] if personaggi else None

    for _tentativo in range(2):
        try:
            with transaction.atomic():
                adesione = (
                    AdesionePastiInGame.objects.select_for_update()
                    .filter(evento=evento, utente=user)
                    .first()
                )
                if adesione is None:
                    adesione = AdesionePastiInGame(evento=evento, utente=user)
                adesione.personaggio = personaggio
                adesione.metodo_pagamento = metodo
                adesione.metodo_altro = metodo_altro
                adesione.note = note
                adesione.save()
                _sostituisci_scelte(adesione, scelti)
            adesione = (
                AdesionePastiInGame.objects.select_related("utente", "personaggio")
                .prefetch_related("scelte__pasto")
                .get(pk=adesione.pk)
            )
            return adesione
        except IntegrityError:
            continue
    raise ValueError("Salvataggio non riuscito, riprova.")


def annulla_adesione(user, evento: Evento) -> None:
    blocco = motivo_adesione_chiusa(user, evento)
    if blocco:
        raise ValueError(blocco)
    AdesionePastiInGame.objects.filter(evento=evento, utente=user).delete()


def serialize_riepilogo_staff(evento: Evento) -> dict:
    conteggi = {
        row["pasto_id"]: row["n"]
        for row in (
            AdesionePastoScelta.objects.filter(adesione__evento=evento)
            .values("pasto_id")
            .annotate(n=Count("id"))
        )
    }
    pasti = list(evento.pasti_in_game.all().order_by("ordine", "nome"))
    nomi_per_utente: dict[int, list[str]] = {}
    for pg in evento.partecipanti.all().order_by("nome"):
        if pg.proprietario_id:
            nomi_per_utente.setdefault(pg.proprietario_id, []).append(pg.nome)

    adesioni = (
        AdesionePastiInGame.objects.filter(evento=evento)
        .select_related("utente", "personaggio")
        .prefetch_related("scelte__pasto")
        .order_by("utente__first_name", "utente__last_name", "utente__username")
    )
    righe = []
    for adesione in adesioni:
        nomi = list(nomi_per_utente.get(adesione.utente_id, []))
        if adesione.personaggio_id and adesione.personaggio and adesione.personaggio.nome not in nomi:
            nomi.append(adesione.personaggio.nome)
        righe.append(_serialize_adesione(adesione, personaggi_nomi=nomi))

    return {
        "evento_id": evento.id,
        "attivi": bool(evento.pasti_in_game_attivi),
        "testo": evento.pasti_in_game_testo or "",
        "paypal_raccolta_url": _raccolta_sicura(evento),
        "disclaimer": DISCLAIMER_PASTI_IN_GAME,
        "pasti": [_serialize_pasto(p, n_adesioni=conteggi.get(p.id, 0)) for p in pasti],
        "adesioni": righe,
        "n_adesioni": len(righe),
    }
