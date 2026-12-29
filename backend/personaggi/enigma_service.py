"""
Risoluzione enigmi: confronto risposte, sessione di cattura, premi e task.

Durante la cattura di una sequenza le scansioni non eseguono l'effetto del QR:
lo mettono in ordine. A soluzione giusta gli effetti partono uno alla volta.
"""
from __future__ import annotations

import random
import re
import unicodedata
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

_LIGATURE = {
    "æ": "ae",
    "œ": "oe",
    "ø": "o",
    "ł": "l",
    "đ": "d",
    "ð": "d",
    "þ": "th",
    "µ": "u",
}
_NON_ALNUM = re.compile(r"[^0-9a-z]+")


def normalizza_risposta(raw: str | None) -> str:
    """
    Minuscolo, accenti sulla lettera base, ß → s, poi solo lettere e numeri.
    «L'albero!» e «albero» coincidono. «è» = «e», «ä» = «a».
    """
    testo = (raw or "").casefold().replace("ß", "s")
    for src, dst in _LIGATURE.items():
        testo = testo.replace(src, dst)
    testo = unicodedata.normalize("NFKD", testo)
    testo = "".join(ch for ch in testo if not unicodedata.combining(ch))
    return _NON_ALNUM.sub("", testo)


class EnigmaSalvaError(Exception):
    def __init__(self, detail: dict):
        self.detail = detail
        super().__init__(str(detail))


def _errore(messaggio: str) -> dict:
    return {"error": messaggio}


def enigma_da_qr(qr):
    from personaggi.enigma_models import Enigma

    if not qr or not qr.vista_id:
        return None
    return Enigma.objects.filter(pk=qr.vista_id).first()


def _etichetta_qr(qr) -> str:
    nome = ""
    if getattr(qr, "vista_id", None) and getattr(qr, "vista", None) is not None:
        nome = (qr.vista.nome or "").strip()
    if not nome and qr.testo:
        nome = (qr.testo or "").strip().splitlines()[0][:80]
    return nome or str(qr.id)


def _assicura_domande_legacy(enigma):
    """Gli enigmi creati prima delle domande multiple ne ricevono una sola."""
    from personaggi.enigma_models import Enigma, EnigmaDomanda

    if enigma.tipo != Enigma.TIPO_DOMANDA:
        return
    if enigma.domande.exists():
        return
    domanda = EnigmaDomanda.objects.create(
        enigma=enigma,
        testo=enigma.testo or "",
        modalita_risposta=enigma.modalita_risposta or Enigma.RISPOSTA_SINGOLA,
        ordine=0,
    )
    enigma.opzioni.filter(domanda__isnull=True).update(domanda=domanda)
    enigma.risposte_accettate.filter(domanda__isnull=True).update(domanda=domanda)


def _assicura_domanda_estratta(sessione):
    from personaggi.enigma_models import Enigma

    enigma = sessione.enigma
    _assicura_domande_legacy(enigma)
    if enigma.tipo != Enigma.TIPO_DOMANDA or enigma.modalita_domande != Enigma.DOMANDE_CASO:
        return
    if sessione.domanda_estratta_id and enigma.domande.filter(pk=sessione.domanda_estratta_id).exists():
        return
    ids = list(enigma.domande.values_list("id", flat=True))
    if not ids:
        return
    sessione.domanda_estratta_id = random.choice(ids)
    sessione.save(update_fields=["domanda_estratta", "updated_at"])


def _inizio_finestra(enigma):
    if enigma.rigenerazione == enigma.RIGEN_NESSUNA or not enigma.rigenerazione_ore:
        return None
    return timezone.now() - timedelta(hours=int(enigma.rigenerazione_ore))


def premio_disponibile(enigma, personaggio) -> bool:
    """True se questo personaggio può ancora ricevere il premio adesso."""
    from personaggi.enigma_models import EnigmaErogazione

    qs = EnigmaErogazione.objects.filter(enigma=enigma)
    inizio = _inizio_finestra(enigma)
    if enigma.rigenerazione == enigma.RIGEN_PERSONAGGIO:
        proprie = qs.filter(personaggio=personaggio)
        if inizio is not None:
            proprie = proprie.filter(created_at__gte=inizio)
        if enigma.premi_illimitati:
            return proprie.count() < 1
        return proprie.count() < max(1, int(enigma.premi_massimi or 1))

    if inizio is not None:
        qs = qs.filter(created_at__gte=inizio)
    if qs.filter(personaggio=personaggio).exists():
        return False
    if enigma.premi_illimitati:
        return True
    return qs.count() < max(1, int(enigma.premi_massimi or 1))


def _puo_ritentare_premio(enigma, personaggio) -> bool:
    """Riapre la sessione solo se una rigenerazione ha reso di nuovo disponibile il premio."""
    if enigma.rigenerazione == enigma.RIGEN_NESSUNA:
        return False
    return premio_disponibile(enigma, personaggio)


def _riapri_sessione(sessione):
    from personaggi.enigma_models import Enigma

    sessione.inserimenti.all().delete()
    sessione.stato = sessione.STATO_APERTA
    sessione.premi_assegnati = False
    sessione.risolta_at = None
    sessione.esito = {}
    sessione.domanda_estratta = None
    sessione.cattura = sessione.enigma.tipo == Enigma.TIPO_SEQUENZA
    sessione.save()
    if sessione.cattura:
        _spegni_altre_catture(sessione.personaggio, sessione.pk)


def _domande_visibili(sessione):
    from personaggi.enigma_models import Enigma

    enigma = sessione.enigma
    domande = list(enigma.domande.all())
    if enigma.tipo != Enigma.TIPO_DOMANDA:
        return []
    if not domande:
        return []
    if enigma.modalita_domande == Enigma.DOMANDE_CASO:
        scelta = sessione.domanda_estratta
        if scelta is not None:
            return [d for d in domande if d.pk == scelta.pk] or domande[:1]
        return domande[:1]
    return domande


def _serializza_domanda(domanda) -> dict:
    from personaggi.enigma_models import Enigma

    opzioni = []
    if domanda.modalita_risposta != Enigma.RISPOSTA_TESTO:
        opzioni = [{"id": str(op.id), "testo": op.testo} for op in domanda.opzioni.all()]
    return {
        "id": str(domanda.id),
        "testo": domanda.testo or "",
        "modalita_risposta": domanda.modalita_risposta,
        "opzioni": opzioni,
    }


def _payload(sessione, *, messaggio: str = "", feedback: str = "") -> dict:
    from personaggi.enigma_models import Enigma

    enigma = sessione.enigma
    domande = [_serializza_domanda(d) for d in _domande_visibili(sessione)]
    opzioni = []
    modalita = enigma.modalita_risposta or ""
    if domande:
        modalita = domande[0]["modalita_risposta"]
        opzioni = domande[0]["opzioni"]
    elif enigma.tipo == Enigma.TIPO_DOMANDA and enigma.modalita_risposta != Enigma.RISPOSTA_TESTO:
        opzioni = [
            {"id": str(op.id), "testo": op.testo}
            for op in enigma.opzioni.all()
        ]
    pezzi = [
        {
            "qr_code_id": row.qr_code_id,
            "posizione": row.posizione,
            "etichetta": _etichetta_qr(row.qr_code),
            "attivato": row.attivato,
        }
        for row in sessione.inserimenti.select_related("qr_code", "qr_code__vista")
    ]
    residui = sum(1 for row in pezzi if not row["attivato"])
    dati = {
        "sessione_id": str(sessione.id),
        "enigma_id": enigma.pk,
        "nome": enigma.nome,
        "tipo": enigma.tipo,
        "testo": enigma.testo or "",
        "stato": sessione.stato,
        "cattura": sessione.cattura,
        "modalita_risposta": modalita,
        "opzioni": opzioni,
        "domande": domande,
        "modalita_domande": enigma.modalita_domande or Enigma.DOMANDE_TUTTE,
        "riordino_su_dispositivo": bool(enigma.riordino_su_dispositivo),
        "ordine_rilevante": bool(enigma.ordine_rilevante),
        "modalita_soluzione": enigma.modalita_soluzione or "",
        "soglia": enigma.soglia_parziale if enigma.modalita_soluzione == Enigma.SOLUZIONE_PARZIALE else None,
        "extra": enigma.extra or "",
        "pezzi": pezzi,
        "attivazione_residua": residui if sessione.stato == sessione.STATO_ATTIVAZIONE else 0,
        "esito": sessione.esito or None,
        "feedback": feedback,
    }
    qr = enigma.qrcode if hasattr(enigma, "qrcode") else None
    # OneToOne inverso è qrcode su QrCode.vista related? QrCode.vista non ha related_name,
    # quindi l'accessor è qrcode (default nome modello lowercase).
    try:
        qr = enigma.qrcode
    except Exception:
        qr = None
    return {
        "tipo_modello": "enigma",
        "messaggio": messaggio,
        "dati": dati,
        "qrcode_id": qr.id if qr else None,
    }


def _qr_scatenante(enigma):
    from personaggi.models import QrCode

    return QrCode.objects.filter(vista_id=enigma.pk).first()


def _spegni_altre_catture(personaggio, tenere_id):
    from personaggi.enigma_models import EnigmaSessione

    altre = EnigmaSessione.objects.filter(personaggio=personaggio, cattura=True).exclude(pk=tenere_id)
    for altra in altre:
        altra.cattura = False
        altra.save(update_fields=["cattura", "updated_at"])


@transaction.atomic
def apri_sessione(personaggio, enigma):
    from personaggi.enigma_models import Enigma, EnigmaSessione

    sessione, _created = EnigmaSessione.objects.select_for_update().get_or_create(
        personaggio=personaggio,
        enigma=enigma,
    )
    if sessione.stato == EnigmaSessione.STATO_RISOLTA:
        if _puo_ritentare_premio(enigma, personaggio):
            _riapri_sessione(sessione)
        else:
            if sessione.cattura:
                sessione.cattura = False
                sessione.save(update_fields=["cattura", "updated_at"])
            return _payload(sessione, messaggio=enigma.testo_successo or "Enigma già risolto.", feedback="risolto")

    if sessione.stato == EnigmaSessione.STATO_ATTIVAZIONE:
        return _payload(sessione, messaggio="Conferma i QR uno alla volta.", feedback="attivazione")

    if enigma.tipo == Enigma.TIPO_SEQUENZA:
        _spegni_altre_catture(personaggio, sessione.pk)
        if not sessione.cattura:
            sessione.cattura = True
            sessione.save(update_fields=["cattura", "updated_at"])
        return _payload(
            sessione,
            messaggio="Sessione aperta: i QR che scansioni entrano nella sequenza.",
            feedback="cattura",
        )

    if sessione.cattura:
        sessione.cattura = False
        sessione.save(update_fields=["cattura", "updated_at"])
    _assicura_domanda_estratta(sessione)
    return _payload(sessione, messaggio="")


def _sessione_bloccante(personaggio):
    """Attivazione in corso, oppure cattura di una sequenza."""
    from personaggi.enigma_models import EnigmaSessione

    attiva = (
        EnigmaSessione.objects.select_related("enigma")
        .filter(personaggio=personaggio, stato=EnigmaSessione.STATO_ATTIVAZIONE)
        .first()
    )
    if attiva:
        return attiva
    return (
        EnigmaSessione.objects.select_related("enigma")
        .filter(personaggio=personaggio, cattura=True, stato=EnigmaSessione.STATO_APERTA)
        .first()
    )


def intercetta_scansione(qr, personaggio) -> dict | None:
    """
    None se la scansione deve seguire il flusso normale del QR.
    Altrimenti il payload enigma (effetto del QR non eseguito).
    """
    enigma = enigma_da_qr(qr)
    if personaggio is None:
        if enigma is not None:
            return {"blocked": True, "error": "Parametro personaggio_id richiesto per l'enigma."}
        return None

    blocco = _sessione_bloccante(personaggio)
    if blocco is not None:
        if blocco.stato == blocco.STATO_ATTIVAZIONE:
            if enigma is not None and enigma.pk == blocco.enigma_id:
                return _payload(blocco, messaggio="Conferma i QR uno alla volta.", feedback="attivazione")
            return _payload(
                blocco,
                messaggio="Completa l'attivazione dei QR dell'enigma prima di scansionare altro.",
                feedback="attivazione",
            )
        if enigma is not None and enigma.pk == blocco.enigma_id:
            return _payload(blocco, messaggio="Sessione enigma ancora aperta.", feedback="cattura")
        return aggiungi_pezzo(blocco, qr)

    if enigma is not None:
        return apri_sessione(personaggio, enigma)
    return None


@transaction.atomic
def aggiungi_pezzo(sessione, qr) -> dict:
    from personaggi.enigma_models import EnigmaSessionePezzo

    sessione = type(sessione).objects.select_for_update().get(pk=sessione.pk)
    if sessione.stato != sessione.STATO_APERTA or not sessione.cattura:
        return _payload(sessione, messaggio="La sessione non sta raccogliendo QR.")
    if enigma_da_qr(qr) is not None and enigma_da_qr(qr).pk == sessione.enigma_id:
        return _payload(sessione, messaggio="Questo è il QR dell'enigma.", feedback="cattura")
    if sessione.inserimenti.filter(qr_code_id=qr.id).exists():
        return _payload(sessione, messaggio="Questo QR è già nella sequenza.", feedback="duplicato")
    ultima = sessione.inserimenti.aggregate(m=Max("posizione"))["m"] or 0
    EnigmaSessionePezzo.objects.create(
        sessione=sessione,
        qr_code=qr,
        posizione=ultima + 1,
    )
    sessione.save(update_fields=["updated_at"])
    return _payload(sessione, messaggio=f"Aggiunto: {_etichetta_qr(qr)}", feedback="aggiunto")


def _personaggio_della_sessione(request, sessione):
    if sessione.personaggio.proprietario_id != request.user.id and not request.user.is_superuser:
        return False
    return True


def _valuta_una_domanda(domanda, body: dict) -> bool:
    from personaggi.enigma_models import Enigma

    if domanda.modalita_risposta == Enigma.RISPOSTA_TESTO:
        dato = normalizza_risposta(body.get("testo"))
        if not dato:
            return False
        accettate = [normalizza_risposta(r.testo) for r in domanda.risposte_accettate.all()]
        return dato in {a for a in accettate if a}

    if domanda.modalita_risposta == Enigma.RISPOSTA_SINGOLA:
        scelta = str(body.get("opzione_id") or "")
        corretta = domanda.opzioni.filter(corretta=True).first()
        return bool(corretta) and str(corretta.id) == scelta

    scelte = {str(x) for x in (body.get("opzione_ids") or [])}
    corrette = {str(op.id) for op in domanda.opzioni.all() if op.corretta}
    return scelte == corrette


def _valuta_domanda(enigma, body: dict, sessione=None) -> bool:
    from personaggi.enigma_models import Enigma

    _assicura_domande_legacy(enigma)
    domande = list(enigma.domande.all())
    if not domande:
        return False
    if sessione is not None and enigma.modalita_domande == Enigma.DOMANDE_CASO:
        _assicura_domanda_estratta(sessione)
        domande = _domande_visibili(sessione)

    inviate = body.get("risposte")
    per_id = {}
    if isinstance(inviate, list):
        for riga in inviate:
            if isinstance(riga, dict) and riga.get("domanda_id"):
                per_id[str(riga.get("domanda_id"))] = riga
    elif len(domande) == 1:
        per_id[str(domande[0].id)] = body or {}

    esiti = []
    for domanda in domande:
        esiti.append(_valuta_una_domanda(domanda, per_id.get(str(domanda.id)) or {}))
    if not esiti:
        return False
    if enigma.modalita_domande == Enigma.DOMANDE_UNA:
        return any(esiti)
    return all(esiti)


def _valuta_sequenza(enigma, ids_in_ordine: list[str]) -> bool:
    from personaggi.enigma_models import Enigma

    soluzione = [p.qr_code_id for p in enigma.pezzi.all()]
    sol_set = set(soluzione)
    extras = [qr_id for qr_id in ids_in_ordine if qr_id not in sol_set]
    if enigma.extra == Enigma.EXTRA_FALLISCE and extras:
        return False
    rilevanti = [qr_id for qr_id in ids_in_ordine if qr_id in sol_set]
    if enigma.ordine_rilevante:
        indice = {qr_id: i for i, qr_id in enumerate(soluzione)}
        if rilevanti != sorted(rilevanti, key=lambda qr_id: indice[qr_id]):
            return False
    if enigma.modalita_soluzione == Enigma.SOLUZIONE_ESATTA:
        if set(rilevanti) != sol_set:
            return False
        if enigma.ordine_rilevante and rilevanti != soluzione:
            return False
        return True
    soglia = int(enigma.soglia_parziale or 0)
    return len(set(rilevanti)) >= soglia


def _assegna_premi(personaggio, enigma) -> list[dict]:
    from datetime import date

    from personaggi.economia_crediti import CONTO_CORRENTE, CONTO_DEPOSITO
    from personaggi.enigma_models import EnigmaPremio
    from personaggi.models import ConsumabilePersonaggio
    from personaggi.services import GestioneCraftingService
    from personaggi.staff_consumabili import GIORNI_SCADENZA_DEFAULT

    esiti = []
    for premio in enigma.premi.all():
        copie = max(1, int(premio.quantita or 1))
        if premio.tipo == EnigmaPremio.TIPO_OGGETTO and premio.oggetto_base_id:
            nome = premio.oggetto_base.nome
            for _ in range(copie):
                oggetto = GestioneCraftingService.crea_istanza_da_oggetto_base(
                    premio.oggetto_base, personaggio, costo_acquisto=0
                )
                nome = oggetto.nome
            etichetta = nome if copie == 1 else f"{copie} × {nome}"
            esiti.append({"kind": "oggetto", "nome": etichetta, "gia_posseduta": False})
            continue
        if premio.tipo == EnigmaPremio.TIPO_CONSUMABILE and premio.tessitura_id:
            tessitura = premio.tessitura
            scadenza = date.today() + timedelta(days=GIORNI_SCADENZA_DEFAULT)
            for _ in range(copie):
                ConsumabilePersonaggio.objects.create(
                    personaggio=personaggio,
                    tessitura=tessitura,
                    nome=tessitura.nome,
                    descrizione=tessitura.testo or "",
                    formula=tessitura.formula or "",
                    utilizzi_rimanenti=1,
                    data_scadenza=scadenza,
                )
            etichetta = tessitura.nome if copie == 1 else f"{copie} × {tessitura.nome}"
            personaggio.aggiungi_log(f"Enigma «{enigma.nome}»: ha ricevuto il consumabile {etichetta}.")
            esiti.append({"kind": "consumabile", "nome": etichetta, "gia_posseduta": False})
            continue
        if premio.tipo in (EnigmaPremio.TIPO_CREDITI_DEPOSITO, EnigmaPremio.TIPO_CREDITI_CORRENTE):
            importo = premio.importo or Decimal("0")
            if importo <= 0:
                continue
            conto = CONTO_DEPOSITO if premio.tipo == EnigmaPremio.TIPO_CREDITI_DEPOSITO else CONTO_CORRENTE
            dove = "deposito" if conto == CONTO_DEPOSITO else "corrente"
            personaggio.modifica_crediti(
                importo,
                f"Enigma «{enigma.nome}»: {importo} crediti sul conto {dove}",
                conto=conto,
            )
            esiti.append({"kind": premio.tipo, "nome": f"{importo} crediti ({dove})", "gia_posseduta": False})
            continue
        if premio.tipo == EnigmaPremio.TIPO_PUNTI:
            punti = max(1, int(premio.quantita or 1))
            personaggio.modifica_pc(punti, f"Enigma «{enigma.nome}»: {punti} punti caratteristica")
            esiti.append({"kind": "punti_caratteristica", "nome": f"{punti} punti caratteristica", "gia_posseduta": False})
            continue
        tecnica = None
        m2m = None
        kind = premio.tipo
        if premio.tipo == EnigmaPremio.TIPO_TESSITURA:
            tecnica = premio.tessitura
            m2m = personaggio.tessiture_possedute
        elif premio.tipo == EnigmaPremio.TIPO_CERIMONIALE:
            tecnica = premio.cerimoniale
            m2m = personaggio.cerimoniali_posseduti
        elif premio.tipo == EnigmaPremio.TIPO_INFUSIONE:
            tecnica = premio.infusione
            m2m = personaggio.infusioni_possedute
        if tecnica is None or m2m is None:
            continue
        gia = m2m.filter(pk=tecnica.pk).exists()
        if not gia:
            m2m.add(tecnica)
        nome = tecnica.nome
        esiti.append({"kind": kind, "nome": nome, "gia_posseduta": gia})
        personaggio.aggiungi_log(
            f"Enigma «{enigma.nome}»: {'possedeva già' if gia else 'ha ricevuto'} {nome}."
        )
    return esiti


def _risolvi_task(personaggio, enigma) -> dict | None:
    if not enigma.missione_id:
        return None
    from gestione_plot.missioni_service import assegna_risoluzione, eventi_attivi_per_personaggio
    from gestione_plot.models import Evento, MissioneEvento

    titolo = enigma.missione.titolo
    eventi = eventi_attivi_per_personaggio(personaggio)
    if not eventi:
        return {"ok": False, "titolo": titolo, "dettaglio": "Nessun evento attivo per questo personaggio."}
    ultimo = "La task non è collegata all'evento in corso."
    for eid in eventi:
        if not MissioneEvento.objects.filter(missione_id=enigma.missione_id, evento_id=eid, attiva=True).exists():
            continue
        evento = Evento.objects.get(pk=eid)
        try:
            assegna_risoluzione(
                missione=enigma.missione,
                evento=evento,
                personaggio=personaggio,
                note=f"Risolta con l'enigma «{enigma.nome}».",
                auto_claim=True,
            )
        except ValueError as exc:
            ultimo = str(exc)
            continue
        return {"ok": True, "titolo": titolo, "dettaglio": "Task segnata risolta."}
    return {"ok": False, "titolo": titolo, "dettaglio": ultimo}


@transaction.atomic
def invia_soluzione(sessione, body: dict) -> dict:
    from personaggi.enigma_models import Enigma, EnigmaSessione

    sessione = EnigmaSessione.objects.select_for_update().select_related("enigma", "personaggio").get(pk=sessione.pk)
    enigma = sessione.enigma
    if sessione.stato == EnigmaSessione.STATO_RISOLTA:
        return _payload(sessione, messaggio=enigma.testo_successo or "Enigma già risolto.", feedback="risolto")
    if sessione.stato == EnigmaSessione.STATO_ATTIVAZIONE:
        return _payload(sessione, messaggio="Conferma i QR uno alla volta.", feedback="attivazione")

    if enigma.tipo == Enigma.TIPO_DOMANDA:
        corretto = _valuta_domanda(enigma, body or {}, sessione)
    else:
        ids = [row.qr_code_id for row in sessione.inserimenti.all()]
        corretto = _valuta_sequenza(enigma, ids)

    if not corretto:
        if enigma.tipo == Enigma.TIPO_SEQUENZA and not enigma.riordino_su_dispositivo:
            sessione.inserimenti.all().delete()
            sessione.save(update_fields=["updated_at"])
            messaggio = enigma.testo_fallimento or "Non è la soluzione. Scansiona di nuovo tutti i QR."
        else:
            messaggio = enigma.testo_fallimento or "Non è la soluzione."
        return _payload(sessione, messaggio=messaggio, feedback="sbagliato")

    esito_premi = []
    task = None
    premio_negato = False
    if not sessione.premi_assegnati:
        from personaggi.enigma_models import EnigmaErogazione

        if premio_disponibile(enigma, sessione.personaggio):
            esito_premi = _assegna_premi(sessione.personaggio, enigma)
            EnigmaErogazione.objects.create(enigma=enigma, personaggio=sessione.personaggio)
        else:
            premio_negato = True
        # La task si risolve anche se il premio è esaurito, salvo task a risoluzione unica.
        task = _risolvi_task(sessione.personaggio, enigma)
        sessione.premi_assegnati = True
        sessione.personaggio.aggiungi_log(f"Ha risolto l'enigma «{enigma.nome}».")

    sessione.esito = {
        "corretto": True,
        "testo": enigma.testo_successo or "",
        "premi": esito_premi,
        "premio_negato": premio_negato,
        "task": task,
    }
    sessione.risolta_at = timezone.now()
    sessione.cattura = False
    if enigma.tipo == Enigma.TIPO_SEQUENZA and sessione.inserimenti.filter(attivato=False).exists():
        sessione.stato = EnigmaSessione.STATO_ATTIVAZIONE
        feedback = "attivazione"
        messaggio = enigma.testo_successo or "Soluzione corretta. Attiva i QR uno alla volta."
    else:
        sessione.stato = EnigmaSessione.STATO_RISOLTA
        feedback = "risolto"
        messaggio = enigma.testo_successo or "Soluzione corretta."
    sessione.save()
    return _payload(sessione, messaggio=messaggio, feedback=feedback)


@transaction.atomic
def riordina(sessione, ordine: list[str]) -> dict:
    from personaggi.enigma_models import EnigmaSessione

    sessione = EnigmaSessione.objects.select_for_update().select_related("enigma").get(pk=sessione.pk)
    if not sessione.enigma.riordino_su_dispositivo:
        return _payload(sessione, messaggio="Questo enigma non si riordina sul dispositivo: scansiona di nuovo i QR.")
    if sessione.stato != EnigmaSessione.STATO_APERTA:
        return _payload(sessione, messaggio="Non puoi riordinare in questo stato.")
    attuali = {row.qr_code_id: row for row in sessione.inserimenti.all()}
    richiesti = [str(x) for x in ordine]
    if set(richiesti) != set(attuali) or len(richiesti) != len(attuali):
        return _payload(sessione, messaggio="L'ordine non contiene gli stessi QR.", feedback="errore")
    for pos, qr_id in enumerate(richiesti, start=1):
        row = attuali[qr_id]
        if row.posizione != pos:
            row.posizione = pos
            row.save(update_fields=["posizione", "updated_at"])
    sessione.save(update_fields=["updated_at"])
    return _payload(sessione, messaggio="Ordine aggiornato.", feedback="ordine")


@transaction.atomic
def rimuovi_pezzo(sessione, qr_code_id: str) -> dict:
    from personaggi.enigma_models import EnigmaSessione

    sessione = EnigmaSessione.objects.select_for_update().select_related("enigma").get(pk=sessione.pk)
    if not sessione.enigma.riordino_su_dispositivo:
        return _payload(sessione, messaggio="Questo enigma non si riordina sul dispositivo: scansiona di nuovo i QR.")
    if sessione.stato != EnigmaSessione.STATO_APERTA:
        return _payload(sessione, messaggio="Non puoi togliere QR in questo stato.")
    sessione.inserimenti.filter(qr_code_id=qr_code_id).delete()
    for pos, row in enumerate(sessione.inserimenti.all(), start=1):
        if row.posizione != pos:
            row.posizione = pos
            row.save(update_fields=["posizione", "updated_at"])
    sessione.save(update_fields=["updated_at"])
    return _payload(sessione, messaggio="QR tolto dalla sequenza.", feedback="rimosso")


@transaction.atomic
def chiudi_sessione(sessione, *, interrompi: bool = False) -> dict:
    from personaggi.enigma_models import EnigmaSessione

    sessione = EnigmaSessione.objects.select_for_update().get(pk=sessione.pk)
    if interrompi:
        sessione.stato = EnigmaSessione.STATO_RISOLTA
        sessione.cattura = False
        if not sessione.risolta_at:
            sessione.risolta_at = timezone.now()
        sessione.save()
        return _payload(
            sessione,
            messaggio="Attivazione interrotta. I QR rimasti si possono scansionare normalmente.",
            feedback="risolto",
        )
    sessione.cattura = False
    sessione.save(update_fields=["cattura", "updated_at"])
    return _payload(sessione, messaggio="Sessione sospesa. Le scansioni tornano normali.", feedback="sospesa")


def attiva_prossimo(request, sessione):
    """Esegue l'effetto reale del prossimo QR inserito e lo marca attivato."""
    from personaggi.enigma_models import EnigmaSessione
    from personaggi.views import QrCodeDetailView

    with transaction.atomic():
        sessione = EnigmaSessione.objects.select_for_update().select_related("enigma").get(pk=sessione.pk)
        if sessione.stato != EnigmaSessione.STATO_ATTIVAZIONE:
            return _payload(sessione, messaggio="Non c'è un QR da attivare.", feedback="risolto"), None
        pezzo = sessione.inserimenti.select_related("qr_code").filter(attivato=False).order_by("posizione").first()
        if pezzo is None:
            sessione.stato = EnigmaSessione.STATO_RISOLTA
            sessione.cattura = False
            sessione.save(update_fields=["stato", "cattura", "updated_at"])
            return _payload(sessione, messaggio=sessione.enigma.testo_successo or "Enigma risolto.", feedback="risolto"), None
        qr_id = pezzo.qr_code_id
        pezzo_id = pezzo.pk
        personaggio_id = sessione.personaggio_id

    request._enigma_replay = True
    parametri = request._request.GET.copy()
    parametri["personaggio_id"] = str(personaggio_id)
    request._request.GET = parametri
    view = QrCodeDetailView()
    risposta = view.get(request, qr_id)
    if getattr(risposta, "status_code", 500) >= 400:
        return None, risposta

    with transaction.atomic():
        sessione = EnigmaSessione.objects.select_for_update().get(pk=sessione.pk)
        pezzo = sessione.inserimenti.get(pk=pezzo_id)
        if not pezzo.attivato:
            pezzo.attivato = True
            pezzo.save(update_fields=["attivato", "updated_at"])
        if not sessione.inserimenti.filter(attivato=False).exists():
            sessione.stato = EnigmaSessione.STATO_RISOLTA
            sessione.cattura = False
            if not sessione.risolta_at:
                sessione.risolta_at = timezone.now()
            sessione.save()
        effetto = risposta.data if hasattr(risposta, "data") else None
        payload = _payload(
            sessione,
            messaggio="Conferma per passare al QR successivo." if sessione.stato == EnigmaSessione.STATO_ATTIVAZIONE else (sessione.enigma.testo_successo or "Sequenza completata."),
            feedback="effetto" if sessione.stato == EnigmaSessione.STATO_ATTIVAZIONE else "risolto",
        )
        payload["dati"]["effetto"] = effetto
        payload["dati"]["effetto_qr_id"] = qr_id
    return payload, None


def _come_int(raw):
    if raw in (None, "", "null"):
        return None
    return int(raw)


def _come_bool(raw, default=False):
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    return str(raw).lower() in ("1", "true", "yes", "on")


def _valida_domanda_staff(domanda: dict):
    from personaggi.enigma_models import Enigma

    modalita = domanda["modalita_risposta"]
    if modalita not in (Enigma.RISPOSTA_SINGOLA, Enigma.RISPOSTA_MULTIPLA, Enigma.RISPOSTA_TESTO):
        raise EnigmaSalvaError(_errore("Scegli la modalità di risposta."))
    if not (domanda.get("testo") or "").strip():
        raise EnigmaSalvaError(_errore("Ogni domanda deve avere un testo."))
    if modalita == Enigma.RISPOSTA_TESTO:
        if not domanda["risposte"]:
            raise EnigmaSalvaError(_errore("Inserisci almeno una risposta accettata."))
        return
    opzioni = domanda["opzioni"]
    if any(not op["testo"] for op in opzioni) or not opzioni:
        raise EnigmaSalvaError(_errore("Ogni opzione deve avere un testo."))
    if modalita == Enigma.RISPOSTA_SINGOLA:
        if len(opzioni) < 2:
            raise EnigmaSalvaError(_errore("La scelta singola vuole almeno due opzioni."))
        if sum(1 for op in opzioni if op["corretta"]) != 1:
            raise EnigmaSalvaError(_errore("Segna una sola opzione corretta."))
    elif len(opzioni) < 1:
        raise EnigmaSalvaError(_errore("Aggiungi almeno un'opzione."))


def _domande_dal_payload(data: dict) -> list[dict]:
    grezze = data.get("domande")
    if not isinstance(grezze, list) or not grezze:
        grezze = [
            {
                "testo": data.get("testo") or "",
                "modalita_risposta": data.get("modalita_risposta") or "",
                "opzioni": data.get("opzioni") or [],
                "risposte": data.get("risposte") or [],
            }
        ]
    domande = []
    for grezza in grezze:
        if not isinstance(grezza, dict):
            continue
        domande.append(
            {
                "testo": (grezza.get("testo") or "").strip(),
                "modalita_risposta": (grezza.get("modalita_risposta") or "").strip(),
                "opzioni": [
                    {"testo": (op.get("testo") or "").strip(), "corretta": bool(op.get("corretta"))}
                    for op in (grezza.get("opzioni") or [])
                    if isinstance(op, dict)
                ],
                "risposte": [str(x).strip() for x in (grezza.get("risposte") or []) if str(x).strip()],
            }
        )
    return domande


def reset_soluzioni(enigma) -> dict:
    """Azzera soluzioni ed erogazioni. I premi già dati restano ai personaggi."""
    from personaggi.enigma_models import EnigmaSessione

    with transaction.atomic():
        enigma.erogazioni.all().delete()
        for sessione in EnigmaSessione.objects.select_for_update().filter(enigma=enigma):
            sessione.inserimenti.all().delete()
            sessione.stato = EnigmaSessione.STATO_APERTA
            sessione.cattura = False
            sessione.premi_assegnati = False
            sessione.risolta_at = None
            sessione.esito = {}
            sessione.domanda_estratta = None
            sessione.save()
    return serializza_staff(enigma, con_risoluzioni=True)


def salva_enigma(data: dict, instance=None):
    """Crea o sostituisce un enigma a partire dal payload staff. Ritorna l'istanza."""
    from personaggi.enigma_models import (
        Enigma,
        EnigmaOpzione,
        EnigmaPezzo,
        EnigmaPremio,
        EnigmaRispostaAccettata,
    )
    from personaggi.models import Cerimoniale, Infusione, OggettoBase, QrCode, Tessitura

    nome = (data.get("nome") or "").strip()
    if not nome:
        raise EnigmaSalvaError(_errore("Il nome è obbligatorio."))
    tipo = data.get("tipo") or Enigma.TIPO_DOMANDA
    if tipo not in (Enigma.TIPO_DOMANDA, Enigma.TIPO_SEQUENZA):
        raise EnigmaSalvaError(_errore("Tipo enigma sconosciuto."))

    pezzi = list(data.get("pezzi") or [])
    premi = list(data.get("premi") or [])
    domande = _domande_dal_payload(data) if tipo == Enigma.TIPO_DOMANDA else []
    modalita = domande[0]["modalita_risposta"] if domande else ""

    if tipo == Enigma.TIPO_DOMANDA:
        if not domande:
            raise EnigmaSalvaError(_errore("Aggiungi almeno una domanda."))
        for domanda in domande:
            _valida_domanda_staff(domanda)
        modalita_domande = data.get("modalita_domande") or Enigma.DOMANDE_TUTTE
        if modalita_domande not in (Enigma.DOMANDE_CASO, Enigma.DOMANDE_UNA, Enigma.DOMANDE_TUTTE):
            raise EnigmaSalvaError(_errore("Scegli come si risolve l'enigma a domande."))
    else:
        modalita_domande = Enigma.DOMANDE_TUTTE
        qr_ids = []
        for pezzo in pezzi:
            qr_id = str(pezzo.get("qr_code_id") or pezzo.get("id") or "").strip()
            if not qr_id:
                raise EnigmaSalvaError(_errore("Ogni pezzo deve indicare un QR."))
            qr_ids.append(qr_id)
        if len(qr_ids) < 3:
            raise EnigmaSalvaError(_errore("Una sequenza vuole almeno tre QR."))
        if len(set(qr_ids)) != len(qr_ids):
            raise EnigmaSalvaError(_errore("Lo stesso QR non può comparire due volte nella soluzione."))
        if QrCode.objects.filter(pk__in=qr_ids).count() != len(qr_ids):
            raise EnigmaSalvaError(_errore("Uno dei QR scelti non esiste."))
        modalita_sol = data.get("modalita_soluzione") or Enigma.SOLUZIONE_ESATTA
        if modalita_sol not in (Enigma.SOLUZIONE_ESATTA, Enigma.SOLUZIONE_PARZIALE):
            raise EnigmaSalvaError(_errore("Modalità soluzione non valida."))
        extra = data.get("extra") or Enigma.EXTRA_FALLISCE
        if extra not in (Enigma.EXTRA_FALLISCE, Enigma.EXTRA_IGNORA):
            raise EnigmaSalvaError(_errore("Scegli cosa fare dei QR fuori elenco."))
        soglia = _come_int(data.get("soglia_parziale"))
        if modalita_sol == Enigma.SOLUZIONE_PARZIALE:
            if soglia is None or soglia < 1 or soglia > len(qr_ids):
                raise EnigmaSalvaError(_errore("La soglia parziale deve essere tra 1 e il numero di QR scelti."))
        if instance is not None:
            trigger = _qr_scatenante(instance)
            if trigger and trigger.id in qr_ids:
                raise EnigmaSalvaError(_errore("Il QR scatenante non può essere anche un pezzo."))

    premi_illimitati = _come_bool(data.get("premi_illimitati"), False)
    premi_massimi = _come_int(data.get("premi_massimi"))
    if premi_massimi is None:
        premi_massimi = 1
    if not premi_illimitati and premi_massimi < 1:
        raise EnigmaSalvaError(_errore("Il numero di ricompense deve essere almeno 1, oppure illimitato."))
    rigenerazione = data.get("rigenerazione") or Enigma.RIGEN_NESSUNA
    if rigenerazione not in (Enigma.RIGEN_NESSUNA, Enigma.RIGEN_GLOBALE, Enigma.RIGEN_PERSONAGGIO):
        raise EnigmaSalvaError(_errore("Rigenerazione sconosciuta."))
    rigenerazione_ore = _come_int(data.get("rigenerazione_ore"))
    if rigenerazione != Enigma.RIGEN_NESSUNA and (rigenerazione_ore is None or rigenerazione_ore < 1):
        raise EnigmaSalvaError(_errore("Indica ogni quante ore si rigenera il premio."))
    if rigenerazione == Enigma.RIGEN_NESSUNA:
        rigenerazione_ore = None

    missione_id = data.get("missione_id") or None
    if missione_id in ("", "null"):
        missione_id = None
    if missione_id:
        from gestione_plot.models import Missione

        if not Missione.objects.filter(pk=missione_id).exists():
            raise EnigmaSalvaError(_errore("Task non trovata."))

    with transaction.atomic():
        if instance is None:
            enigma = Enigma(nome=nome)
        else:
            enigma = instance
            enigma.nome = nome
        enigma.testo = data.get("testo") or ""
        enigma.testo_successo = data.get("testo_successo") or ""
        enigma.testo_fallimento = data.get("testo_fallimento") or ""
        enigma.tipo = tipo
        enigma.modalita_risposta = modalita if tipo == Enigma.TIPO_DOMANDA else ""
        enigma.modalita_domande = modalita_domande if tipo == Enigma.TIPO_DOMANDA else Enigma.DOMANDE_TUTTE
        enigma.riordino_su_dispositivo = _come_bool(data.get("riordino_su_dispositivo"), False)
        enigma.premi_illimitati = premi_illimitati
        enigma.premi_massimi = max(1, premi_massimi)
        enigma.rigenerazione = rigenerazione
        enigma.rigenerazione_ore = rigenerazione_ore
        enigma.ordine_rilevante = _come_bool(data.get("ordine_rilevante"), True)
        enigma.modalita_soluzione = (data.get("modalita_soluzione") or "") if tipo == Enigma.TIPO_SEQUENZA else ""
        enigma.extra = (data.get("extra") or "") if tipo == Enigma.TIPO_SEQUENZA else ""
        enigma.soglia_parziale = (
            _come_int(data.get("soglia_parziale"))
            if tipo == Enigma.TIPO_SEQUENZA and enigma.modalita_soluzione == Enigma.SOLUZIONE_PARZIALE
            else None
        )
        enigma.missione_id = missione_id
        enigma.save()

        enigma.sessioni.update(domanda_estratta=None)
        enigma.opzioni.all().delete()
        enigma.risposte_accettate.all().delete()
        enigma.domande.all().delete()
        enigma.pezzi.all().delete()
        enigma.premi.all().delete()

        if tipo == Enigma.TIPO_DOMANDA:
            from personaggi.enigma_models import EnigmaDomanda

            for i, domanda in enumerate(domande):
                riga = EnigmaDomanda.objects.create(
                    enigma=enigma,
                    testo=domanda["testo"],
                    modalita_risposta=domanda["modalita_risposta"],
                    ordine=i,
                )
                if domanda["modalita_risposta"] != Enigma.RISPOSTA_TESTO:
                    for j, op in enumerate(domanda["opzioni"]):
                        EnigmaOpzione.objects.create(
                            enigma=enigma,
                            domanda=riga,
                            testo=op["testo"],
                            corretta=op["corretta"],
                            ordine=j,
                        )
                else:
                    for j, testo in enumerate(domanda["risposte"]):
                        EnigmaRispostaAccettata.objects.create(
                            enigma=enigma,
                            domanda=riga,
                            testo=testo,
                            ordine=j,
                        )
        if tipo == Enigma.TIPO_SEQUENZA:
            for i, pezzo in enumerate(pezzi):
                qr_id = str(pezzo.get("qr_code_id") or pezzo.get("id")).strip()
                EnigmaPezzo.objects.create(enigma=enigma, qr_code_id=qr_id, ordine=i)

        for i, premio in enumerate(premi):
            kind = premio.get("tipo") or premio.get("kind")
            if kind not in dict(EnigmaPremio.TIPO_CHOICES):
                raise EnigmaSalvaError(_errore("Tipo premio sconosciuto."))
            campi = {"enigma": enigma, "tipo": kind, "ordine": i, "quantita": 1}
            copie = _come_int(premio.get("quantita"))
            if kind == EnigmaPremio.TIPO_OGGETTO:
                oid = premio.get("oggetto_base_id")
                if not OggettoBase.objects.filter(pk=oid).exists():
                    raise EnigmaSalvaError(_errore("Oggetto non trovato."))
                campi["oggetto_base_id"] = oid
                campi["quantita"] = max(1, copie or 1)
            elif kind in (EnigmaPremio.TIPO_TESSITURA, EnigmaPremio.TIPO_CONSUMABILE):
                tid = premio.get("tessitura_id")
                if not Tessitura.objects.filter(pk=tid).exists():
                    raise EnigmaSalvaError(_errore("Tessitura non trovata."))
                campi["tessitura_id"] = tid
                if kind == EnigmaPremio.TIPO_CONSUMABILE:
                    campi["quantita"] = max(1, copie or 1)
            elif kind in (EnigmaPremio.TIPO_CREDITI_DEPOSITO, EnigmaPremio.TIPO_CREDITI_CORRENTE):
                try:
                    importo = Decimal(str(premio.get("importo")))
                except (InvalidOperation, TypeError, ValueError):
                    raise EnigmaSalvaError(_errore("Indica la somma di crediti."))
                if importo <= 0:
                    raise EnigmaSalvaError(_errore("La somma di crediti deve essere maggiore di zero."))
                campi["importo"] = importo
            elif kind == EnigmaPremio.TIPO_PUNTI:
                if copie is None or copie < 1:
                    raise EnigmaSalvaError(_errore("Indica quanti punti caratteristica assegnare."))
                campi["quantita"] = copie
            elif kind == EnigmaPremio.TIPO_CERIMONIALE:
                cid = premio.get("cerimoniale_id")
                if not Cerimoniale.objects.filter(pk=cid).exists():
                    raise EnigmaSalvaError(_errore("Cerimoniale non trovato."))
                campi["cerimoniale_id"] = cid
            else:
                iid = premio.get("infusione_id")
                if not Infusione.objects.filter(pk=iid).exists():
                    raise EnigmaSalvaError(_errore("Infusione non trovata."))
                campi["infusione_id"] = iid
            EnigmaPremio.objects.create(**campi)
    return enigma


def serializza_staff(enigma, *, con_risoluzioni: bool = False) -> dict:
    from personaggi.enigma_models import EnigmaSessione
    from personaggi.qr_logic import annotate_staff_avista_qr

    _assicura_domande_legacy(enigma)
    row = annotate_staff_avista_qr(type(enigma).objects.filter(pk=enigma.pk)).first()
    premi = []
    for premio in enigma.premi.all():
        nome = ""
        if premio.oggetto_base_id:
            nome = premio.oggetto_base.nome
        elif premio.tessitura_id:
            nome = premio.tessitura.nome
        elif premio.cerimoniale_id:
            nome = premio.cerimoniale.nome
        elif premio.infusione_id:
            nome = premio.infusione.nome
        elif premio.tipo in (premio.TIPO_CREDITI_DEPOSITO, premio.TIPO_CREDITI_CORRENTE):
            dove = "deposito" if premio.tipo == premio.TIPO_CREDITI_DEPOSITO else "corrente"
            nome = f"{premio.importo} crediti ({dove})"
        elif premio.tipo == premio.TIPO_PUNTI:
            nome = f"{premio.quantita} punti caratteristica"
        premi.append(
            {
                "id": str(premio.id),
                "tipo": premio.tipo,
                "nome": nome,
                "quantita": premio.quantita,
                "importo": str(premio.importo) if premio.importo is not None else None,
                "oggetto_base_id": premio.oggetto_base_id,
                "tessitura_id": premio.tessitura_id,
                "cerimoniale_id": premio.cerimoniale_id,
                "infusione_id": premio.infusione_id,
            }
        )
    dati = {
        "id": enigma.pk,
        "nome": enigma.nome,
        "testo": enigma.testo or "",
        "testo_successo": enigma.testo_successo,
        "testo_fallimento": enigma.testo_fallimento,
        "tipo": enigma.tipo,
        "modalita_risposta": enigma.modalita_risposta,
        "modalita_domande": enigma.modalita_domande,
        "riordino_su_dispositivo": enigma.riordino_su_dispositivo,
        "premi_illimitati": enigma.premi_illimitati,
        "premi_massimi": enigma.premi_massimi,
        "rigenerazione": enigma.rigenerazione,
        "rigenerazione_ore": enigma.rigenerazione_ore,
        "ordine_rilevante": enigma.ordine_rilevante,
        "modalita_soluzione": enigma.modalita_soluzione,
        "soglia_parziale": enigma.soglia_parziale,
        "extra": enigma.extra,
        "missione_id": str(enigma.missione_id) if enigma.missione_id else None,
        "missione_titolo": enigma.missione.titolo if enigma.missione_id else "",
        "has_qrcode": bool(getattr(row, "has_qrcode", False)),
        "qrcode_id": getattr(row, "qrcode_id", None),
        "opzioni": [
            {"id": str(op.id), "testo": op.testo, "corretta": op.corretta}
            for op in enigma.opzioni.all()
        ],
        "risposte": [r.testo for r in enigma.risposte_accettate.all()],
        "domande": [
            {
                "id": str(domanda.id),
                "testo": domanda.testo,
                "modalita_risposta": domanda.modalita_risposta,
                "opzioni": [
                    {"id": str(op.id), "testo": op.testo, "corretta": op.corretta}
                    for op in domanda.opzioni.all()
                ],
                "risposte": [r.testo for r in domanda.risposte_accettate.all()],
            }
            for domanda in enigma.domande.all()
        ],
        "pezzi": [
            {"qr_code_id": p.qr_code_id, "etichetta": _etichetta_qr(p.qr_code)}
            for p in enigma.pezzi.select_related("qr_code", "qr_code__vista")
        ],
        "premi": premi,
    }
    if con_risoluzioni:
        dati["risoluzioni"] = [
            {
                "personaggio": s.personaggio.nome,
                "risolta_at": s.risolta_at.isoformat() if s.risolta_at else None,
            }
            for s in EnigmaSessione.objects.filter(enigma=enigma, stato=EnigmaSessione.STATO_RISOLTA)
            .select_related("personaggio")
            .order_by("-risolta_at")[:40]
        ]
    return dati


def cerca_qr(*, q: str = "", tipo: str = "", limit: int = 30) -> list[dict]:
    from personaggi.enigma_models import Enigma
    from personaggi.models import (
        Cerimoniale,
        Infusione,
        Inventario,
        Manifesto,
        NegozioMercantePortale,
        Nodo,
        Oggetto,
        QrCode,
        SerieQr,
        Tessitura,
        Trappola,
    )

    qs = QrCode.objects.select_related("vista").all()
    q = (q or "").strip()
    if q:
        qs = qs.filter(Q(id__icontains=q) | Q(testo__icontains=q) | Q(vista__nome__icontains=q))
    tipo = (tipo or "").strip()
    filtri = {
        "enigma": Q(vista_id__in=Enigma.objects.values("pk")),
        "manifesto": Q(vista_id__in=Manifesto.objects.values("pk")),
        "nodo": Q(vista_id__in=Nodo.objects.values("pk")),
        "oggetto": Q(vista_id__in=Oggetto.objects.values("pk")),
        "tessitura": Q(vista_id__in=Tessitura.objects.values("pk")),
        "infusione": Q(vista_id__in=Infusione.objects.values("pk")),
        "cerimoniale": Q(vista_id__in=Cerimoniale.objects.values("pk")),
        "negozio": Q(vista_id__in=NegozioMercantePortale.objects.values("pk")),
        "inventario": Q(vista_id__in=Inventario.objects.values("pk")),
        "trappola": Q(pk__in=Trappola.objects.values("qr_code_id")),
        "serie": Q(pk__in=SerieQr.objects.values("qr_code_id")),
    }
    if tipo == "testo":
        qs = qs.exclude(testo="").exclude(testo__isnull=True)
    elif tipo in filtri:
        qs = qs.filter(filtri[tipo])
    righe = []
    for qr in qs.order_by("-data_creazione")[: max(1, min(limit, 50))]:
        righe.append(
            {
                "id": qr.id,
                "etichetta": _etichetta_qr(qr),
                "testo": (qr.testo or "")[:120],
            }
        )
    return righe


def cerca_catalogo(*, kind: str, q: str = "") -> list[dict]:
    from gestione_plot.models import Missione
    from personaggi.enigma_models import EnigmaPremio
    from personaggi.models import Cerimoniale, Infusione, OggettoBase, Tessitura

    q = (q or "").strip()
    if kind == "missione":
        qs = Missione.objects.all()
        if q:
            qs = qs.filter(titolo__icontains=q)
        return [{"id": str(m.id), "nome": m.titolo, "kind": "missione"} for m in qs.order_by("titolo")[:20]]
    modelli = {
        EnigmaPremio.TIPO_OGGETTO: (OggettoBase, "oggetto_base"),
        EnigmaPremio.TIPO_TESSITURA: (Tessitura, "tessitura"),
        EnigmaPremio.TIPO_CONSUMABILE: (Tessitura, "consumabile"),
        EnigmaPremio.TIPO_CERIMONIALE: (Cerimoniale, "cerimoniale"),
        EnigmaPremio.TIPO_INFUSIONE: (Infusione, "infusione"),
    }
    if kind not in modelli:
        return []
    model, _slug = modelli[kind]
    qs = model.objects.all()
    if q:
        qs = qs.filter(nome__icontains=q)
    return [{"id": row.pk, "nome": row.nome, "kind": kind} for row in qs.order_by("nome")[:20]]
