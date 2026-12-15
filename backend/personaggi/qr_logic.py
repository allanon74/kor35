"""
Logica QR lato server: manifesti, inventario a doppia scansione, innesco timer, permessi oggetti.
"""
from __future__ import annotations

import re
import uuid
from datetime import timedelta
import random
from typing import Any, Dict, List, Optional, Tuple

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE,
)
# PK QrCode: CharField max 14 (generate_short_id), non UUID.
_QR_SHORT_ID_RE = re.compile(r"^[A-Za-z0-9]{1,14}$")


def parse_scanned_qr_id(raw) -> str:
    """
    Normalizza il payload letto da scanner:
    - ID corto KOR35 (es. aB3xK9mN2pQ7rS)
    - URL con ?id= / path /api/qrcode/<id>/
    - UUID legacy (se presente in vecchi QR)
    """
    s = str(raw or "").strip()
    if not s:
        return ""

    query_match = re.search(r"[?&]id=([A-Za-z0-9]{1,14})\b", s)
    if query_match:
        return query_match.group(1)

    path_match = re.search(r"/qrcode[s]?/([A-Za-z0-9]{1,14})(?:/|\?|$)", s, re.IGNORECASE)
    if path_match:
        return path_match.group(1)

    uuid_match = _UUID_RE.search(s)
    if uuid_match:
        return uuid_match.group(0)

    if _QR_SHORT_ID_RE.match(s):
        return s

    # Token unico alfanumerico 8–14 char (foto/schermo rumoroso).
    tokens = re.findall(r"[A-Za-z0-9]{8,14}", s)
    if len(tokens) == 1:
        return tokens[0]

    return s


def validate_qr_id(raw) -> str:
    """ID QrCode valido o ValueError."""
    parsed = parse_scanned_qr_id(raw)
    if _QR_SHORT_ID_RE.match(parsed):
        return parsed
    # Compatibilità eventuali QR con UUID nel payload.
    try:
        return str(uuid.UUID(parsed))
    except (ValueError, TypeError, AttributeError):
        pass
    raise ValueError("qr_id non valido")

from django.db import transaction
from django.utils import timezone

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


def personaggio_soddisfa_requisiti_manifesto(personaggio, manifesto) -> Tuple[bool, str]:
    """Ritorna (ok, messaggio). Lista requisiti vuota = accesso libero."""
    from .requisiti_accesso import personaggio_soddisfa_requisiti

    return personaggio_soddisfa_requisiti(personaggio, manifesto.requisiti_lettura or [])


def _manifesto_media_url(field_file):
    """Path relativo (/media/…) per il client; None se assente."""
    if not field_file:
        return None
    try:
        url = field_file.url
    except (ValueError, AttributeError):
        return None
    return url or None


def risolvi_payload_manifesto(manifesto, personaggio=None) -> Dict[str, Any]:
    """
    Costruisce il payload scan di un manifesto (lettura + testo condizionale AND/OR).

    - `requisiti_lettura`: gate hard (lista AND flat). Se fallisce → testo/media nascosti.
    - `condizioni_testo` + `testo_condizionato`: testo aggiuntivo se il gruppo è soddisfatto.
    - `audio_url` / `video_url` / `immagine_url`: path relativi se `puo_leggere`
      (file sync via rsync).
    """
    from .requisiti_accesso import personaggio_soddisfa_requisiti_gruppo

    payload: Dict[str, Any] = {
        "id": manifesto.pk,
        "nome": manifesto.nome,
        "testo": manifesto.testo or "",
        "requisiti_lettura": manifesto.requisiti_lettura or [],
        "testo_condizionato": None,
        "mostra_testo_condizionato": False,
        "condizioni_testo": manifesto.condizioni_testo or {},
        "puo_leggere": True,
        "messaggio_accesso": None,
        "audio_url": None,
        "video_url": None,
        "immagine_url": None,
        "non_salvabile": bool(getattr(manifesto, "non_salvabile", False)),
        "salvabile": not bool(getattr(manifesto, "non_salvabile", False)),
    }

    def _attach_media(target: Dict[str, Any]) -> None:
        target["audio_url"] = _manifesto_media_url(getattr(manifesto, "audio_file", None))
        target["video_url"] = _manifesto_media_url(getattr(manifesto, "video_file", None))
        target["immagine_url"] = _manifesto_media_url(getattr(manifesto, "immagine_file", None))

    if personaggio is None:
        reqs = manifesto.requisiti_lettura or []
        if reqs:
            payload["puo_leggere"] = False
            payload["messaggio_accesso"] = (
                "Accedi e indica personaggio_id per verificare i requisiti."
            )
            payload["testo"] = None
        else:
            _attach_media(payload)
        return payload

    ok_r, msg_r = personaggio_soddisfa_requisiti_manifesto(personaggio, manifesto)
    payload["puo_leggere"] = ok_r
    payload["messaggio_accesso"] = msg_r or None
    if not ok_r:
        payload["testo"] = None
        return payload

    _attach_media(payload)

    testo_cond = (getattr(manifesto, "testo_condizionato", None) or "").strip()
    condizioni = getattr(manifesto, "condizioni_testo", None) or {}
    requisiti_cond = condizioni.get("requisiti") if isinstance(condizioni, dict) else None
    if testo_cond and requisiti_cond:
        ok_c, _ = personaggio_soddisfa_requisiti_gruppo(personaggio, condizioni)
        if ok_c:
            payload["testo_condizionato"] = manifesto.testo_condizionato
            payload["mostra_testo_condizionato"] = True

    return payload


def aura_rilevante_visibilita_oggetto(oggetto):
    """
    Aura usata per vedere/prendere oggetti in inventario QR.
    Per oggetti da infusione trasmutatore (aura secondaria valorizzata) fa fede
    ``infusione.aura_infusione``; altrimenti ``oggetto.aura``.
    """
    inf = getattr(oggetto, "infusione_generatrice", None)
    if inf is not None and getattr(inf, "aura_infusione_id", None):
        return inf.aura_infusione
    return getattr(oggetto, "aura", None)


def _is_istanza_oggetto_base(oggetto) -> bool:
    """Istanza da listino (OggettoBase) senza origine infusione."""
    return bool(getattr(oggetto, "oggetto_base_generatore_id", None)) and not getattr(
        oggetto, "infusione_generatrice_id", None
    )


def _classifica_mat_mod(oggetto) -> Tuple[bool, bool]:
    from .models import (
        TIPO_OGGETTO_MATERIA,
        TIPO_OGGETTO_MOD,
        TIPO_OGGETTO_POTENZIAMENTO,
    )

    is_mat = oggetto.tipo_oggetto == TIPO_OGGETTO_MATERIA or (
        oggetto.tipo_oggetto == TIPO_OGGETTO_POTENZIAMENTO and not oggetto.is_tecnologico
    )
    is_mod = oggetto.tipo_oggetto == TIPO_OGGETTO_MOD or (
        oggetto.tipo_oggetto == TIPO_OGGETTO_POTENZIAMENTO and oggetto.is_tecnologico
    )
    return is_mat, is_mod


def _ha_punteggio_aura_minimo(personaggio, aura, minimo: int = 1) -> bool:
    if not aura:
        return True
    return int(personaggio.get_valore_aura_effettivo(aura) or 0) >= minimo


def _puo_vedere_materia_o_mod(personaggio, oggetto) -> bool:
    """
    Materia: serve AMS ≥ 1 e ≥ 1 nell'aura rilevante.
    Mod: serve ATE ≥ 1 e ≥ 1 nell'aura rilevante.
    """
    is_mat, is_mod = _classifica_mat_mod(oggetto)
    ams = int(personaggio.get_valore_aura_per_sigla("AMS") or 0)
    ate = int(personaggio.get_valore_aura_per_sigla("ATE") or 0)
    if is_mod:
        if ate < 1:
            return False
    elif is_mat:
        if ams < 1:
            return False
    else:
        return False
    return _ha_punteggio_aura_minimo(personaggio, aura_rilevante_visibilita_oggetto(oggetto), 1)


def _puo_vedere_oggetto_craftato(personaggio, oggetto) -> bool:
    """
    Oggetti (non base): AMS (Assemblatore) ≥ 1 e ≥ 1 nell'aura dell'oggetto
    (secondaria se da trasmutatore).
    """
    ams = int(personaggio.get_valore_aura_per_sigla("AMS") or 0)
    if ams < 1:
        return False
    return _ha_punteggio_aura_minimo(personaggio, aura_rilevante_visibilita_oggetto(oggetto), 1)


def permessi_oggetto_inventario_qr(personaggio, oggetto) -> Dict[str, Any]:
    """
    Visibilità e azioni per oggetti in inventario scansionato via QR (non PG).

    Regole:
    - oggetti base (listino): sempre visibili e prendibili;
    - materia/mod libere: visibili (e prendibili) se AMS/ATE ≥ 1 e aura ≥ 1;
    - materia/mod montate: se visibili possono essere smontate/prese via host;
    - oggetti craftati: AMS ≥ 1 + aura ≥ 1; se modificati, visibili/prendibili
      solo se lo sono anche materie/mod montate.
    """
    from .models import (
        TIPO_OGGETTO_FISICO,
        TIPO_OGGETTO_INNESTO,
        TIPO_OGGETTO_MUTAZIONE,
        TIPO_OGGETTO_AUMENTO,
    )

    livello = oggetto.livello or 0
    libero = not oggetto.ospitato_su_id
    is_mat, is_mod = _classifica_mat_mod(oggetto)
    ams = int(personaggio.get_valore_aura_per_sigla("AMS") or 0)
    ate = int(personaggio.get_valore_aura_per_sigla("ATE") or 0)

    # --- Oggetto base da listino: sempre ---
    if _is_istanza_oggetto_base(oggetto) and libero:
        return {
            "visibile_inventario_qr": True,
            "puo_prendere": True,
            "puo_smonta_materia": False,
            "puo_smonta_mod": False,
            "categoria_visibilita": "oggetto_base",
        }

    # --- Materia / Mod ---
    if is_mat or is_mod:
        visibile = _puo_vedere_materia_o_mod(personaggio, oggetto)
        # Libere: prendibili se visibili. Montate: "prendi" = smonta nel PG se visibili.
        puo_prendere = bool(visibile)
        return {
            "visibile_inventario_qr": visibile,
            "puo_prendere": puo_prendere,
            "puo_smonta_materia": bool(visibile and is_mat and (libero or ams >= livello)),
            "puo_smonta_mod": bool(visibile and is_mod and (libero or ate >= livello)),
            "categoria_visibilita": "materia" if is_mat else "mod",
        }

    # --- Oggetti craftati / innesti / mutazioni / aumenti ---
    montati = list(oggetto.potenziamenti_installati.all()) if libero else []
    if montati:
        ok_montati = all(_puo_vedere_materia_o_mod(personaggio, m) for m in montati)
        visibile = ok_montati
        puo_prendere = ok_montati
        categoria = "oggetto_modificato"
    else:
        if oggetto.tipo_oggetto in (
            TIPO_OGGETTO_FISICO,
            TIPO_OGGETTO_INNESTO,
            TIPO_OGGETTO_MUTAZIONE,
            TIPO_OGGETTO_AUMENTO,
        ) or not (is_mat or is_mod):
            visibile = _puo_vedere_oggetto_craftato(personaggio, oggetto)
        else:
            visibile = False
        puo_prendere = bool(visibile and libero)
        categoria = "oggetto_craftato"

    return {
        "visibile_inventario_qr": visibile,
        "puo_prendere": puo_prendere,
        "puo_smonta_materia": False,
        "puo_smonta_mod": False,
        "categoria_visibilita": categoria,
    }


def payload_inventario_confermato(*, inventario, personaggio, request=None) -> Dict[str, Any]:
    """
    Contenuto di un inventario non-PG già confermato.

    Stesse regole di una scansione inventario QR (materia/mod, oggetti craftati,
    oggetti base, consumabili, crediti deposito). Usato sia dopo la doppia
    scansione del QR inventario sia quando un pool random consegna l'inventario.
    """
    from .serializers import InventarioSerializer, OggettoSerializer

    base = InventarioSerializer(inventario).data
    ctx = {"request": request, "personaggio": personaggio}
    oggetti_out = []
    visti_ids = set()
    for o in inventario.get_oggetti():
        perm = permessi_oggetto_inventario_qr(personaggio, o)
        if not perm["visibile_inventario_qr"]:
            for pot in o.potenziamenti_installati.all():
                if pot.pk in visti_ids:
                    continue
                perm_p = permessi_oggetto_inventario_qr(personaggio, pot)
                if not perm_p["visibile_inventario_qr"]:
                    continue
                pd = OggettoSerializer(pot, context=ctx).data
                pd.update(perm_p)
                oggetti_out.append(pd)
                visti_ids.add(pot.pk)
            continue
        od = OggettoSerializer(o, context=ctx).data
        od.update(perm)
        oggetti_out.append(od)
        visti_ids.add(o.pk)
        for pot in o.potenziamenti_installati.all():
            if pot.pk in visti_ids:
                continue
            perm_p = permessi_oggetto_inventario_qr(personaggio, pot)
            if not perm_p["visibile_inventario_qr"]:
                continue
            pd = OggettoSerializer(pot, context=ctx).data
            pd.update(perm_p)
            oggetti_out.append(pd)
            visti_ids.add(pot.pk)

    consumabili_out = []
    for c in inventario.get_consumabili():
        consumabili_out.append(
            {
                "id": str(c.id),
                "nome": c.nome,
                "descrizione": c.descrizione,
                "formula": c.formula,
                "utilizzi_rimanenti": c.utilizzi_rimanenti,
                "data_scadenza": c.data_scadenza.isoformat() if c.data_scadenza else None,
                "tessitura_id": c.tessitura_id,
                "visibile_inventario_qr": True,
                "puo_prendere": True,
                "categoria_visibilita": "consumabile",
            }
        )

    crediti_dep = inventario.crediti_deposito_contenuti or 0
    return {
        **base,
        "oggetti": oggetti_out,
        "consumabili": consumabili_out,
        "crediti_deposito": str(crediti_dep),
        "crediti_deposito_contenuti": str(crediti_dep),
        "puo_prendere_crediti": bool(crediti_dep and crediti_dep > 0),
        "inventario_qr_confermato": True,
    }


def qr_usi_info(qr) -> Dict[str, Any]:
    """Metadati usi residui per payload scan / acquisizione."""
    usi_max = getattr(qr, "usi_max", None)
    usi_consumati = int(getattr(qr, "usi_consumati", 0) or 0)
    illimitato = usi_max is None
    residui = None if illimitato else max(int(usi_max) - usi_consumati, 0)
    esaurito = (not illimitato) and residui == 0
    return {
        "usi_max": usi_max,
        "usi_consumati": usi_consumati,
        "usi_illimitati": illimitato,
        "usi_residui": residui,
        "usi_esauriti": esaurito,
    }


def qr_usi_esauriti(qr) -> bool:
    return bool(qr_usi_info(qr)["usi_esauriti"])


def qr_deve_svuotarsi_dopo_uso(qr) -> bool:
    """True se, consumando un altro uso, il QR deve svuotarsi (ultimo uso)."""
    info = qr_usi_info(qr)
    if info["usi_illimitati"]:
        return False
    return int(info["usi_residui"] or 0) <= 1


def consuma_uso_qr(qr, *, svuota_vista: bool = True) -> Dict[str, Any]:
    """
    Incrementa usi_consumati; se esaurito e svuota_vista, stacca vista
    (e lascia il QR fisico riusabile dallo staff).
    """
    from .models import QrCode

    with transaction.atomic():
        locked = QrCode.objects.select_for_update().get(pk=qr.pk)
        if qr_usi_esauriti(locked):
            return {**qr_usi_info(locked), "consumato": False, "svuotato": False}
        locked.usi_consumati = int(locked.usi_consumati or 0) + 1
        update_fields = ["usi_consumati", "updated_at"]
        svuotato = False
        if svuota_vista and not qr_usi_info(locked)["usi_illimitati"]:
            if int(locked.usi_max) <= int(locked.usi_consumati):
                locked.vista = None
                update_fields.append("vista")
                svuotato = True
        locked.save(update_fields=update_fields)
        # Allinea istanza caller
        qr.usi_consumati = locked.usi_consumati
        qr.vista_id = locked.vista_id
        return {**qr_usi_info(locked), "consumato": True, "svuotato": svuotato}


def clona_oggetto_per_multi_uso_qr(sorgente) -> Any:
    """
    Clona un'istanza Oggetto (campi + stats + potenziamenti montati) per
    acquisizioni multi-uso che non devono spostare il template sul QR.
    """
    from .models import (
        Oggetto,
        OggettoStatistica,
        OggettoStatisticaBase,
        OggettoCaratteristica,
    )

    fields = [
        "nome",
        "testo",
        "tipo_oggetto",
        "classe_oggetto_id",
        "is_tecnologico",
        "costo_acquisto",
        "attacco_base",
        "formula_builder_selezioni",
        "infusione_generatrice_id",
        "slot_corpo",
        "slot_fisici_possibili",
        "cariche_attuali",
        "oggetto_base_generatore_id",
        "is_pesante",
        "aura_id",
        "is_danneggiato",
    ]
    kwargs = {}
    for f in fields:
        kwargs[f] = getattr(sorgente, f)
    kwargs["is_equipaggiato"] = False
    kwargs["ospitato_su"] = None
    kwargs["in_vendita"] = False
    kwargs["data_fine_attivazione"] = sorgente.data_fine_attivazione
    nuovo = Oggetto.objects.create(**kwargs)

    for row in sorgente.oggettostatisticabase_set.all():
        OggettoStatisticaBase.objects.create(
            oggetto=nuovo,
            statistica_id=row.statistica_id,
            valore_base=row.valore_base,
        )
    for row in sorgente.oggettostatistica_set.all():
        OggettoStatistica.objects.create(
            oggetto=nuovo,
            statistica_id=row.statistica_id,
            valore=row.valore,
            tipo_modificatore=row.tipo_modificatore,
            solo_oggetto_ospitante=getattr(row, "solo_oggetto_ospitante", False),
        )
    for row in sorgente.componenti.all():
        OggettoCaratteristica.objects.create(
            oggetto=nuovo,
            caratteristica_id=row.caratteristica_id,
            valore=row.valore,
        )

    for pot in sorgente.potenziamenti_installati.all():
        clone_pot = clona_oggetto_per_multi_uso_qr(pot)
        clone_pot.ospitato_su = nuovo
        clone_pot.save(update_fields=["ospitato_su", "updated_at"])

    return nuovo


def prendi_oggetto_da_inventario_qr(*, personaggio, inventario, oggetto) -> Tuple[bool, str]:
    """
    Preleva un oggetto da inventario QR non-PG rispettando i permessi di visibilità.
    Materia/mod montate: smonta e sposta nel PG.
    """
    from .models import Oggetto, Personaggio

    if Personaggio.objects.filter(inventario_ptr_id=inventario.pk).exists():
        return False, "Usa le transazioni per inventari personaggio."

    in_inv = oggetto.inventario_corrente == inventario
    host = oggetto.ospitato_su
    host_in_inv = bool(host and host.inventario_corrente == inventario)
    if not in_inv and not host_in_inv:
        return False, "L'oggetto non è in questo inventario."

    perm = permessi_oggetto_inventario_qr(personaggio, oggetto)
    if not perm.get("visibile_inventario_qr") or not perm.get("puo_prendere"):
        return False, "Non puoi prendere questo oggetto."

    with transaction.atomic():
        locked = Oggetto.objects.select_for_update().get(pk=oggetto.pk)
        if locked.ospitato_su_id:
            locked.ospitato_su = None
            locked.save(update_fields=["ospitato_su", "updated_at"])
        locked.sposta_in_inventario(personaggio)
        personaggio.aggiungi_log(f"Preso da inventario QR «{inventario.nome}»: {locked.nome}")

    return True, f"Hai preso «{locked.nome}»."


def prendi_consumabile_da_inventario_qr(*, personaggio, inventario, consumabile) -> Tuple[bool, str]:
    """Sposta un ConsumabileInInventario nel PG come ConsumabilePersonaggio."""
    from datetime import date, timedelta

    from .models import ConsumabileInInventario, ConsumabilePersonaggio, Personaggio

    if Personaggio.objects.filter(inventario_ptr_id=inventario.pk).exists():
        return False, "Usa le transazioni per inventari personaggio."
    if consumabile.inventario_id != inventario.pk:
        return False, "Consumabile non presente in questo inventario."

    with transaction.atomic():
        row = ConsumabileInInventario.objects.select_for_update().get(pk=consumabile.pk)
        scadenza = row.data_scadenza or (date.today() + timedelta(days=30))
        ConsumabilePersonaggio.objects.create(
            personaggio=personaggio,
            tessitura=row.tessitura,
            nome=row.nome,
            descrizione=row.descrizione or "",
            formula=row.formula,
            utilizzi_rimanenti=row.utilizzi_rimanenti,
            data_scadenza=scadenza,
        )
        row.delete()
        personaggio.aggiungi_log(f"Preso consumabile da inventario QR «{inventario.nome}»: {row.nome}")

    return True, f"Hai preso il consumabile «{consumabile.nome}»."


def prendi_crediti_da_inventario_qr(*, personaggio, inventario) -> Tuple[bool, str, Any]:
    """Preleva tutti i crediti_deposito_contenuti dell'inventario QR sul deposito del PG."""
    from decimal import Decimal

    from personaggi.economia_crediti import CONTO_DEPOSITO

    from .models import Inventario, Personaggio

    if Personaggio.objects.filter(inventario_ptr_id=inventario.pk).exists():
        return False, "Non applicabile a inventari personaggio.", None

    with transaction.atomic():
        inv = Inventario.objects.select_for_update().get(pk=inventario.pk)
        importo = Decimal(inv.crediti_deposito_contenuti or 0)
        if importo <= 0:
            return False, "Nessun credito disponibile in questo inventario.", None
        inv.crediti_deposito_contenuti = Decimal("0")
        inv.save(update_fields=["crediti_deposito_contenuti", "updated_at"])
        personaggio.modifica_crediti(
            importo,
            f"Prelievo crediti da inventario QR «{inv.nome}»",
            conto=CONTO_DEPOSITO,
        )
        personaggio.aggiungi_log(f"Prelievo {importo} crediti deposito da inventario QR «{inv.nome}»")

    return True, f"Accreditati {importo} crediti sul deposito.", importo


def applica_credito_deposito_qr(*, qr, config, personaggio) -> Dict[str, Any]:
    """Accredita importo (fisso/random) su DEPOSITO e consuma un uso del QR."""
    from personaggi.economia_crediti import CONTO_DEPOSITO

    if qr_usi_esauriti(qr):
        return {"ok": False, "error": "qr_usi_esauriti", "message": "Questo QR ha esaurito gli usi."}

    importo = config.importo_estratto()
    if importo <= 0:
        return {"ok": False, "error": "importo_zero", "message": "Importo credito non valido."}

    with transaction.atomic():
        personaggio.modifica_crediti(
            importo,
            f"QR credito deposito: {config.nome}",
            conto=CONTO_DEPOSITO,
        )
        usi = consuma_uso_qr(qr, svuota_vista=False)
        if usi.get("usi_esauriti"):
            # Stacca la config credito dal QR esaurito
            from .models import QrCreditoDeposito

            QrCreditoDeposito.objects.filter(pk=config.pk).update(qr_code=None)

    return {
        "ok": True,
        "tipo_modello": "credito_deposito",
        "messaggio": f"Accreditati {importo} crediti sul deposito.",
        "dati": {
            "nome": config.nome,
            "testo": config.testo,
            "importo": str(importo),
            "conto": "DEPOSITO",
            **{k: usi.get(k) for k in ("usi_max", "usi_consumati", "usi_illimitati", "usi_residui", "usi_esauriti")},
        },
        "qrcode_id": qr.id,
    }


def personaggio_match_innesco_timer(personaggio, innesco) -> bool:
    """True se il PG deve vedere il countdown di questo innesco."""
    from .models import InnescoTimer, PersonaggioCarrieraMembership

    mode = innesco.modalita_target
    if mode == InnescoTimer.INNESCO_TARGET_GLOBAL:
        return True
    if mode == InnescoTimer.INNESCO_TARGET_EVENTO:
        if not innesco.target_evento_id:
            return False
        return personaggio.eventi_partecipati.filter(pk=innesco.target_evento_id).exists()
    if mode == InnescoTimer.INNESCO_TARGET_KORP:
        if not innesco.target_korps.exists():
            return False
        return PersonaggioCarrieraMembership.objects.filter(
            personaggio=personaggio,
            data_a__isnull=True,
            carriera__in=innesco.target_korps.all(),
        ).exists()
    if mode == InnescoTimer.INNESCO_TARGET_PERSONAGGI:
        return innesco.target_personaggi.filter(pk=personaggio.pk).exists()

    checks: List[bool] = []
    if innesco.target_ere.exists():
        checks.append(bool(personaggio.era_id and innesco.target_ere.filter(pk=personaggio.era_id).exists()))
    if innesco.target_regioni.exists():
        reg_id = getattr(getattr(personaggio, "prefettura", None), "regione_id", None)
        checks.append(bool(reg_id and innesco.target_regioni.filter(pk=reg_id).exists()))
    if innesco.target_korps.exists():
        ok_k = PersonaggioCarrieraMembership.objects.filter(
            personaggio=personaggio,
            data_a__isnull=True,
            carriera__in=innesco.target_korps.all(),
        ).exists()
        checks.append(ok_k)
    if not checks:
        return True
    return all(checks)


def _broadcast_timer_innesco(
    *,
    innesco_id,
    nome: str,
    istanza: str,
    data_fine,
    segnale_luminoso: bool,
    recipient_personaggio_ids: List[int],
):
    """Un solo messaggio all'avvio: i client contano in locale fino a data_fine."""
    channel_layer = get_channel_layer()
    if not channel_layer:
        return
    async_to_sync(channel_layer.group_send)(
        "kor35_notifications",
        {
            "type": "send_notification",
            "message": {
                "action": "TIMER_INNESCO_SYNC",
                "payload": {
                    "id": f"innesco:{innesco_id}",
                    "nome": nome,
                    "istanza": istanza,
                    "data_fine": data_fine.isoformat(),
                    "segnale_luminoso": segnale_luminoso,
                    "source": "innesco_timer",
                    "recipient_personaggio_ids": recipient_personaggio_ids,
                },
            },
        },
    )


def attiva_innesco_timer_per_personaggio(
    personaggio,
    innesco,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Aggiorna stato cariche, imposta countdown e invia un push websocket ai destinatari.

    Chi scansiona il QR fa partire il timer anche se il suo PG non è tra i destinatari
    (il QR è l'innesco; il sottoinsieme riceve il countdown).
    Ritorna (payload risposta scan, errore).
    """
    from .models import InnescoTimer, StatoInnescoTimerPersonaggio

    from .innesco_timer_ops import etichetta_istanza_pubblica, prepara_consumo_carica_giorno

    class _AttivazioneRifiutata(Exception):
        def __init__(self, message: str):
            self.message = message

    now = timezone.now()

    try:
        with transaction.atomic():
            # Prima l'istanza, poi lo stato del giocatore: le due scansioni non si incrociano.
            locked = InnescoTimer.objects.select_for_update().get(pk=innesco.pk)
            max_c = int(locked.max_cariche or 0)
            regen = locked.rigenera_cariche_ogni_secondi
            stato, _created = StatoInnescoTimerPersonaggio.objects.select_for_update().get_or_create(
                personaggio=personaggio,
                innesco_timer=locked,
                defaults={
                    "data_fine": now,
                    "cariche_usate_ciclo": 0,
                    "ciclo_iniziato_at": now,
                },
            )

            if max_c > 0 and regen:
                # Limite extra del singolo giocatore, oltre al residuo condiviso del giorno.
                if stato.cariche_usate_ciclo >= max_c and stato.ciclo_iniziato_at:
                    prossima = stato.ciclo_iniziato_at + timedelta(seconds=int(regen))
                    if now >= prossima:
                        stato.cariche_usate_ciclo = 0
                    else:
                        sec = max(0, int((prossima - now).total_seconds()))
                        raise _AttivazioneRifiutata(
                            f"Cariche esaurite. Prossima rigenerazione tra ~{sec}s."
                        )

            campi_save = ["broadcast_data_fine", "broadcast_push_inviata", "updated_at"]
            if max_c > 0:
                err_cariche = prepara_consumo_carica_giorno(locked)
                if err_cariche:
                    raise _AttivazioneRifiutata(err_cariche)
                campi_save = ["cariche_residue", "cariche_giorno", *campi_save]

            stato.data_fine = now + timedelta(seconds=int(locked.durata_secondi or 60))
            if max_c > 0 and regen:
                stato.cariche_usate_ciclo += 1
                if stato.cariche_usate_ciclo >= max_c:
                    stato.ciclo_iniziato_at = now
            stato.save()

            locked.broadcast_data_fine = stato.data_fine
            locked.broadcast_push_inviata = False
            locked.save(update_fields=campi_save)
    except _AttivazioneRifiutata as rifiuto:
        return None, rifiuto.message

    ids = recipient_personaggio_ids_for_innesco(locked)
    istanza = etichetta_istanza_pubblica(locked)

    _broadcast_timer_innesco(
        innesco_id=locked.pk,
        nome=locked.nome,
        istanza=istanza,
        data_fine=stato.data_fine,
        segnale_luminoso=locked.segnale_luminoso,
        recipient_personaggio_ids=ids,
    )

    return {
        "id": f"innesco:{locked.pk}",
        "nome": locked.nome,
        "istanza": istanza,
        "scadenza": stato.data_fine,
        "segnale_luminoso": locked.segnale_luminoso,
        "recipient_personaggio_ids": ids,
    }, None


def recipient_personaggio_ids_for_innesco(innesco) -> List[int]:
    """PG giocanti che devono vedere il countdown di questa istanza."""
    from .models import InnescoTimer, Personaggio

    base = Personaggio.objects.filter(tipologia__giocante=True)
    mode = innesco.modalita_target
    if mode == InnescoTimer.INNESCO_TARGET_GLOBAL:
        return list(base.values_list("id", flat=True)[:5000])
    if mode == InnescoTimer.INNESCO_TARGET_EVENTO:
        if not innesco.target_evento_id:
            return []
        return list(
            base.filter(eventi_partecipati=innesco.target_evento_id).values_list("id", flat=True)[:5000]
        )
    if mode == InnescoTimer.INNESCO_TARGET_KORP:
        korp_ids = list(innesco.target_korps.values_list("pk", flat=True))
        if not korp_ids:
            return []
        return list(
            base.filter(
                carriere_membership__data_a__isnull=True,
                carriere_membership__carriera_id__in=korp_ids,
            )
            .distinct()
            .values_list("id", flat=True)[:5000]
        )
    if mode == InnescoTimer.INNESCO_TARGET_PERSONAGGI:
        pg_ids = list(innesco.target_personaggi.values_list("pk", flat=True))
        if not pg_ids:
            return []
        return list(base.filter(pk__in=pg_ids).values_list("id", flat=True)[:5000])

    ids: List[int] = []
    for pg in base.select_related("era", "prefettura", "prefettura__regione"):
        if personaggio_match_innesco_timer(pg, innesco):
            ids.append(pg.id)
        if len(ids) >= 5000:
            break
    return ids


# Finestra in cui la schermata «scaduto» resta finché il giocatore non preme Ok.
INNESCO_ACK_WINDOW = timedelta(hours=24)


def _innesco_timer_row(inn, data_fine, *, scaduto: bool) -> Dict[str, Any]:
    from .innesco_timer_ops import etichetta_istanza_pubblica

    return {
        "id": f"innesco:{inn.pk}",
        "nome": inn.nome,
        "istanza": etichetta_istanza_pubblica(inn),
        "data_fine": data_fine.isoformat(),
        "alert_suono": True,
        "notifica_push": False,  # push scadenza gestita server-side
        "messaggio_in_app": True,
        "segnale_luminoso": bool(inn.segnale_luminoso),
        "source": "innesco_timer",
        "scaduto": scaduto,
        "richiede_ack": True,
    }


def active_innesco_timer_rows_for_personaggio(personaggio) -> List[Dict[str, Any]]:
    """
    Countdown ancora in corso e scadenze non confermate (schermata rossa fino a Ok).

    Non è un poll al secondo: il client rilegge questa lista all'apertura e al cambio pagina.
    Il tempo residuo si calcola in locale da ``data_fine``.
    """
    from .models import InnescoTimer, InnescoTimerAck, StatoInnescoTimerPersonaggio

    if personaggio is None:
        return []

    now = timezone.now()
    rows_by_innesco: Dict[Any, Dict[str, Any]] = {}
    ack_pairs = set(
        InnescoTimerAck.objects.filter(personaggio=personaggio).values_list(
            "innesco_timer_id", "data_fine"
        )
    )

    for inn in InnescoTimer.objects.filter(broadcast_data_fine__gt=now):
        if not personaggio_match_innesco_timer(personaggio, inn):
            continue
        rows_by_innesco[inn.pk] = _innesco_timer_row(inn, inn.broadcast_data_fine, scaduto=False)

    scaduti_da = now - INNESCO_ACK_WINDOW
    for inn in InnescoTimer.objects.filter(
        broadcast_data_fine__isnull=False,
        broadcast_data_fine__lte=now,
        broadcast_data_fine__gt=scaduti_da,
    ):
        if inn.pk in rows_by_innesco:
            continue
        if (inn.pk, inn.broadcast_data_fine) in ack_pairs:
            continue
        if not personaggio_match_innesco_timer(personaggio, inn):
            continue
        rows_by_innesco[inn.pk] = _innesco_timer_row(inn, inn.broadcast_data_fine, scaduto=True)

    # Fallback: attivazioni precedenti alla migrazione campi broadcast_*
    qs = (
        StatoInnescoTimerPersonaggio.objects.filter(data_fine__gt=now)
        .select_related("innesco_timer")
        .order_by("-data_fine")
    )
    for st in qs:
        inn = st.innesco_timer
        if inn.pk in rows_by_innesco:
            continue
        if inn.broadcast_data_fine:
            continue
        if not personaggio_match_innesco_timer(personaggio, inn):
            continue
        rows_by_innesco[inn.pk] = _innesco_timer_row(inn, st.data_fine, scaduto=False)
    return list(rows_by_innesco.values())


def gestisci_scansione_inventario_qr(
    *,
    user,
    personaggio,
    qr_code,
    inventario,
) -> Dict[str, Any]:
    """
    Gestisce prima scansione (attesa) o seconda scansione (dati completi).
    """
    from .models import INVENTARIO_QR_ATTESA_SECONDI, QrInventarioScanSession

    now = timezone.now()
    with transaction.atomic():
        sess = (
            QrInventarioScanSession.objects.select_for_update()
            .filter(
                user=user,
                qr_code=qr_code,
                inventario=inventario,
                confermato_at__isnull=True,
            )
            .order_by("-first_scan_at")
            .first()
        )

        if sess and sess.personaggio_id != personaggio.pk:
            sess.delete()
            sess = None

        if not sess:
            sess = QrInventarioScanSession.objects.create(
                user=user,
                personaggio=personaggio,
                qr_code=qr_code,
                inventario=inventario,
            )
            return {
                "fase": "attesa",
                "session_id": str(sess.id),
                "attesa_secondi": INVENTARIO_QR_ATTESA_SECONDI,
                "pronto_dopo": (sess.first_scan_at + timedelta(seconds=INVENTARIO_QR_ATTESA_SECONDI)).isoformat(),
            }

        delta = now - sess.first_scan_at
        if delta.total_seconds() < INVENTARIO_QR_ATTESA_SECONDI:
            resta = int(INVENTARIO_QR_ATTESA_SECONDI - delta.total_seconds())
            return {
                "fase": "attesa",
                "session_id": str(sess.id),
                "attesa_secondi": resta,
                "pronto_dopo": (sess.first_scan_at + timedelta(seconds=INVENTARIO_QR_ATTESA_SECONDI)).isoformat(),
            }

        sess.confermato_at = now
        sess.save(update_fields=["confermato_at", "updated_at"])

    return {"fase": "confermato", "session_id": str(sess.id)}


def oggetto_puo_essere_acquisito_da_qr(personaggio, oggetto) -> Tuple[bool, str]:
    """Regola QR oggetto: almeno 1 nell'aura dell'oggetto, oppure oggetto senza aura."""
    if not oggetto.aura_id:
        return True, ""
    v = personaggio.get_valore_aura_effettivo(oggetto.aura)
    if v >= 1:
        return True, ""
    return False, "Non possiedi un punteggio sufficiente nell'aura richiesta per prendere questo oggetto."


def _abbr_era(pg) -> str:
    return ((getattr(getattr(pg, "era", None), "abbreviazione", "") or "").strip().casefold())


def _find_tipologia_by_candidates(candidates: List[str]):
    from .models import TipologiaEffetto

    for name in candidates:
        row = TipologiaEffetto.objects.filter(nome__icontains=name).order_by("id").first()
        if row:
            return row
    return None


def applica_effetto_nodo_scan(personaggio, nodo) -> Dict[str, Any]:
    """
    Applica reward nodo in base all'era del personaggio.
    - Minore: reward base
    - Maggiore: reward x2
    Dopo la scansione imposta cooldown random 5..25 min e muta stato (10% MAG).

    Il check cooldown è dentro `select_for_update` sul nodo per evitare doppia
    ricompensa da scan concorrenti.
    """
    from .models import (
        NODO_REWARD_CREDITI,
        NODO_REWARD_POOL,
        TIPO_NODO_MAGGIORE,
        TIPO_NODO_MINORE,
    )

    abbr = _abbr_era(personaggio)
    rewards: Dict[str, Any] = {"era_abbreviazione": abbr}

    with transaction.atomic():
        nodo = type(nodo).objects.select_for_update().get(pk=nodo.pk)
        now = timezone.now()
        if nodo.disponibile_dal and now < nodo.disponibile_dal:
            rem = int((nodo.disponibile_dal - now).total_seconds())
            return {"ok": False, "error": "nodo_in_cooldown", "remaining_seconds": max(rem, 0)}

        is_maggiore = nodo.tipo_nodo == TIPO_NODO_MAGGIORE
        mult = 2 if is_maggiore else 1
        rewards["tipo_nodo_pre"] = nodo.tipo_nodo

        # Prima scelta: configurazione DB (reward_config) sul nodo.
        # Fallback legacy hardcoded mantenuto per i nodi preesistenti/non configurati.
        applied_from_config = False
        cfg = getattr(nodo, "reward_config", None)
        if cfg and getattr(personaggio, "era_id", None):
            regola = (
                cfg.regole_era.select_related("statistica_pool")
                .filter(era_id=personaggio.era_id)
                .first()
            )
            if regola:
                delta_effettivo = int(regola.delta_base or 0) * mult
                if regola.tipo_reward == NODO_REWARD_POOL and regola.statistica_pool_id and delta_effettivo:
                    sigla = (regola.statistica_pool.sigla or "").strip().upper()
                    delta = personaggio.regola_risorsa_staff(sigla, delta_effettivo, motivo="Nodo scansionato (config)")
                    rewards["pool"] = {"sigla": sigla, "delta": delta_effettivo, "valore_corrente": delta}
                    rewards["reward_source"] = "config"
                    applied_from_config = True
                elif regola.tipo_reward == NODO_REWARD_CREDITI and delta_effettivo:
                    personaggio.modifica_crediti(
                        delta_effettivo, "Nodo scansionato (config)", conto="DEPOSITO"
                    )
                    rewards["crediti"] = delta_effettivo
                    rewards["reward_source"] = "config"
                    applied_from_config = True

        if not applied_from_config:
            # Fallback legacy hardcoded (retrocompatibilità):
            # usato quando il nodo non ha reward_config o la config non copre l'era corrente.
            rewards["reward_source"] = "fallback_hardcoded"
            if abbr == "eroi":
                delta = personaggio.regola_risorsa_staff("TEO", mult, motivo="Nodo scansionato")
                rewards["pool"] = {"sigla": "TEO", "delta": mult, "valore_corrente": delta}
            elif abbr == "rocche":
                delta = personaggio.regola_risorsa_staff("SIW", mult, motivo="Nodo scansionato")
                rewards["pool"] = {"sigla": "SIW", "delta": mult, "valore_corrente": delta}
            elif abbr in ("verità", "verita"):
                delta = personaggio.regola_risorsa_staff("ROT", mult, motivo="Nodo scansionato")
                rewards["pool"] = {"sigla": "ROT", "delta": mult, "valore_corrente": delta}
            elif abbr in ("imperatore", "capitale"):
                cred = 25 * mult
                personaggio.modifica_crediti(cred, "Nodo scansionato", conto="DEPOSITO")
                rewards["crediti"] = cred
            elif abbr == "silenzio":
                delta = personaggio.regola_risorsa_staff("AST", mult, motivo="Nodo scansionato")
                rewards["pool"] = {"sigla": "AST", "delta": mult, "valore_corrente": delta}
            elif abbr == "famiglie":
                delta = personaggio.regola_risorsa_staff("MUT", mult, motivo="Nodo scansionato")
                rewards["pool"] = {"sigla": "MUT", "delta": mult, "valore_corrente": delta}
            elif abbr == "paradossi":
                delta = personaggio.regola_risorsa_staff("AVA", mult, motivo="Nodo scansionato")
                rewards["pool"] = {"sigla": "AVA", "delta": mult, "valore_corrente": delta}
            else:
                rewards["note"] = "Nessuna reward configurata per questa era."

        # Cooldown da configurazione (se presente), altrimenti fallback legacy 5..25.
        if cfg:
            cd_min = max(1, int(cfg.cooldown_minuti_min or 5))
            cd_max = max(cd_min, int(cfg.cooldown_minuti_max or 25))
            cd_minutes = random.randint(cd_min, cd_max)
        else:
            cd_minutes = random.randint(5, 25)
        nodo.ultima_scansione_at = now
        nodo.disponibile_dal = now + timedelta(minutes=cd_minutes)
        # Trasformazione tipo nodo:
        # - se esiste reward_config usa le probabilità configurate
        # - altrimenti mantiene fallback legacy 10% MAG / 90% MIN
        if cfg:
            p_min_to_mag = max(0, min(100, int(cfg.prob_minore_to_maggiore or 0))) / 100.0
            p_mag_to_min = max(0, min(100, int(cfg.prob_maggiore_to_minore or 0))) / 100.0
            if nodo.tipo_nodo == TIPO_NODO_MINORE:
                nodo.tipo_nodo = TIPO_NODO_MAGGIORE if random.random() < p_min_to_mag else TIPO_NODO_MINORE
            else:
                nodo.tipo_nodo = TIPO_NODO_MINORE if random.random() < p_mag_to_min else TIPO_NODO_MAGGIORE
        else:
            nodo.tipo_nodo = TIPO_NODO_MAGGIORE if random.random() < 0.10 else TIPO_NODO_MINORE
        nodo.save(update_fields=["ultima_scansione_at", "disponibile_dal", "tipo_nodo", "updated_at"])

    rewards["ok"] = True
    rewards["cooldown_until"] = nodo.disponibile_dal
    rewards["cooldown_minutes"] = cd_minutes
    rewards["tipo_nodo_post"] = nodo.tipo_nodo
    return rewards


def consuma_pool_speciale(personaggio, stat_sigla: str) -> Dict[str, Any]:
    """
    Hook di consumo pool (pulsante già esistente in scheda gioco).
    Restituisce payload extra da allegare alla risposta API.
    """
    from .effetti_casuali import seleziona_effetto_casuale

    sigla = (stat_sigla or "").strip().upper()
    if sigla == "TEO":
        tip = _find_tipologia_by_candidates(["trucchetti", "trucchetto"])
        if not tip:
            return {"note": "Nessuna tipologia effetti per Trucchetti configurata."}
        res = seleziona_effetto_casuale(tip, personaggio)
        return {"speciale": "trucchetto", "risultato": res}
    if sigla == "ROT":
        tip = _find_tipologia_by_candidates(["marchingegni", "marchingegno"])
        if not tip:
            return {"note": "Nessuna tipologia effetti per Marchingegni configurata."}
        res = seleziona_effetto_casuale(tip, personaggio)
        return {"speciale": "marchingegno", "risultato": res}
    if sigla == "SIW":
        return {"speciale": "siw", "note": "Seme Ironwood consumato. Può sostituire un chakra."}
    if sigla == "AST":
        return {"speciale": "ast", "note": "Astuzia consumata. Annotare aiuto prova."}
    if sigla == "MUT":
        cur = personaggio.get_risorsa_corrente("MUT")
        return {"speciale": "mut", "note": "Mutageno consumato. Definire mutazione con lo staff.", "mut_points_left": cur}
    if sigla == "AVA":
        cur = personaggio.get_risorsa_corrente("AVA")
        chance = min(100, cur * 2)
        return {"speciale": "ava", "note": "Regola resurrezione non attiva in questa fase.", "ava_points_left": cur, "resurrect_chance_percent": chance}
    return {}


def annotate_has_qrcode_avista(qs):
    """Annotazione Exists: True se esiste un QrCode con vista_id = pk della riga (sottoclassi A_vista)."""
    from django.db.models import Exists, OuterRef

    from .models import QrCode

    return qs.annotate(has_qrcode=Exists(QrCode.objects.filter(vista_id=OuterRef("pk"))))


def annotate_qrcode_id_avista(qs):
    """Annotazione Subquery: id del QrCode collegato (se presente)."""
    from django.db.models import OuterRef, Subquery

    from .models import QrCode

    qr_sub = QrCode.objects.filter(vista_id=OuterRef("pk")).values("id")[:1]
    return qs.annotate(qrcode_id=Subquery(qr_sub))


def annotate_staff_avista_qr(qs):
    """has_qrcode + qrcode_id + minigioco_usa_default per liste/editor staff A_vista."""
    from django.db.models import BooleanField, OuterRef, Subquery
    from django.db.models.functions import Coalesce

    from .models import MinigiocoQrConfig, QrCode

    qs = annotate_qrcode_id_avista(annotate_has_qrcode_avista(qs))
    cfg_sub = MinigiocoQrConfig.objects.filter(
        qr_code_id=Subquery(
            QrCode.objects.filter(vista_id=OuterRef("pk")).values("id")[:1]
        )
    ).values("usa_default_pagina")[:1]
    return qs.annotate(
        minigioco_usa_default=Coalesce(
            Subquery(cfg_sub, output_field=BooleanField()),
            False,
        )
    )


def descrivi_avista_per_associazione_qr(vista_obj):
    """
    Risolve la sottoclasse reale collegata a QrCode.vista (ORM carica spesso solo A_vista).
    Usato per messaggi 409 e strumenti staff.
    Ritorna dict: tipo (slug), nome, elemento_id (str).
    """
    from .models import (
        Attivata,
        Cerimoniale,
        Infusione,
        InnescoTimer,
        Inventario,
        Manifesto,
        NegozioMercantePortale,
        Nodo,
        Oggetto,
        Personaggio,
        Tessitura,
    )

    if vista_obj is None:
        return None

    pk = vista_obj.pk

    from personaggi.enigma_models import Enigma

    enigma = Enigma.objects.filter(pk=pk).first()
    if enigma:
        return _out("enigma", enigma)

    def _out(tipo: str, instance) -> Dict[str, Any]:
        return {
            "tipo": tipo,
            "nome": getattr(instance, "nome", str(instance)),
            "elemento_id": str(instance.pk),
        }

    portale = NegozioMercantePortale.objects.filter(pk=pk).select_related("negozio").first()
    if portale:
        return _out("negozio_mercante", portale.negozio)

    from .models import BustinaCartePortale, ScontroCartePortale

    portale_scontro = ScontroCartePortale.objects.filter(pk=pk).select_related("duello").first()
    if portale_scontro and portale_scontro.duello_id:
        return _out("scontro_carte", portale_scontro.duello)

    portale_bustina = BustinaCartePortale.objects.filter(pk=pk).select_related("bustina").first()
    if portale_bustina:
        return _out("bustina_carte", portale_bustina.bustina)

    if InnescoTimer.objects.filter(pk=pk).exists():
        return _out("innesco_timer", InnescoTimer.objects.get(pk=pk))
    if Nodo.objects.filter(pk=pk).exists():
        return _out("nodo", Nodo.objects.get(pk=pk))
    if Personaggio.objects.filter(inventario_ptr_id=pk).exists():
        return _out("personaggio", Personaggio.objects.get(inventario_ptr_id=pk))
    if Oggetto.objects.filter(pk=pk).exists():
        return _out("oggetto", Oggetto.objects.get(pk=pk))
    if Attivata.objects.filter(pk=pk).exists():
        return _out("attivata", Attivata.objects.get(pk=pk))
    if Infusione.objects.filter(pk=pk).exists():
        return _out("infusione", Infusione.objects.get(pk=pk))
    if Tessitura.objects.filter(pk=pk).exists():
        return _out("tessitura", Tessitura.objects.get(pk=pk))
    if Cerimoniale.objects.filter(pk=pk).exists():
        return _out("cerimoniale", Cerimoniale.objects.get(pk=pk))
    if Manifesto.objects.filter(pk=pk).exists():
        return _out("manifesto", Manifesto.objects.get(pk=pk))
    inv = Inventario.objects.filter(pk=pk).first()
    if inv and not Personaggio.objects.filter(inventario_ptr_id=pk).exists():
        return _out("inventario", inv)
    return _out("a_vista", vista_obj)


class AssociaQrConflict(Exception):
    """409: QR già collegato altrove e force=False."""

    def __init__(self, payload: Dict[str, Any]):
        self.payload = payload
        super().__init__(payload.get("message", "QR già associato"))


def parse_usi_max_payload(raw) -> Optional[int]:
    """
    Converte il payload staff in usi_max:
    - None / '' / mancante → None (illimitato)
    - intero ≥ 1 → valore
    """
    if raw is None:
        return None
    if isinstance(raw, str) and not raw.strip():
        return None
    try:
        val = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("usi_max non valido") from exc
    if val < 1:
        raise ValueError("usi_max deve essere ≥ 1 oppure vuoto (illimitato)")
    return val


def associa_qrcode_a_vista(
    qr, a_vista, *, force: bool = False, usi_max=..., reset_usi: bool = True
) -> Dict[str, Any]:
    """
    Collega un QrCode a un A_vista (o sottoclasse MTI: Manifesto, Tessitura, …).
    - Confronto sempre su vista_id (non su istanze ORM: Manifesto != A_vista stesso pk).
    - Stacca eventuale altro QR già sul target (vincolo OneToOne su vista_id).
    - ``usi_max``: se passato (anche None), aggiorna il limite usi; Ellipsis = non toccare.
    """
    from .models import QrCode

    target_pk = a_vista.pk
    current_pk = qr.vista_id

    if current_pk == target_pk:
        update_fields = []
        if usi_max is not ...:
            qr.usi_max = usi_max
            update_fields.append("usi_max")
            if reset_usi:
                qr.usi_consumati = 0
                update_fields.append("usi_consumati")
        if update_fields:
            update_fields.append("updated_at")
            qr.save(update_fields=update_fields)
        return {
            "status": "success",
            "message": "QR già associato a questo elemento",
            "qr_id": qr.id,
            "a_vista_id": target_pk,
            "usi_max": qr.usi_max,
            "usi_consumati": qr.usi_consumati,
        }

    if current_pk and current_pk != target_pk and not force:
        info = descrivi_avista_per_associazione_qr(qr.vista) or {
            "tipo": "sconosciuto",
            "nome": getattr(qr.vista, "nome", str(qr.vista)),
            "elemento_id": str(current_pk),
        }
        raise AssociaQrConflict(
            {
                "error": "QR già associato",
                "already_associated": True,
                "qr_id": str(qr.id),
                "associazione_attuale": info,
                "message": (
                    f'Questo QR è già associato a «{info["nome"]}» ({info["tipo"]}). '
                    "Confermi di volerlo spostare su questo elemento?"
                ),
            }
        )

    with transaction.atomic():
        for other in QrCode.objects.select_for_update().filter(vista_id=target_pk).exclude(pk=qr.pk):
            other.vista = None
            other.save(update_fields=["vista", "updated_at"])

        qr.vista_id = target_pk
        update_fields = ["vista", "updated_at"]
        if usi_max is not ...:
            qr.usi_max = usi_max
            update_fields.append("usi_max")
        if reset_usi:
            qr.usi_consumati = 0
            update_fields.append("usi_consumati")
        qr.save(update_fields=update_fields)

    return {
        "status": "success",
        "message": "QR associato con successo",
        "qr_id": qr.id,
        "a_vista_id": target_pk,
        "usi_max": qr.usi_max,
        "usi_consumati": qr.usi_consumati,
    }
