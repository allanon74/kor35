from django.db.models import Sum, F, Count
import os
import re
import random
import hashlib
import secrets
import string
import copy
from decimal import Decimal
from io import BytesIO
from django.db import models, IntegrityError, transaction
from django.db.models import Q
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.conf import settings
from django.contrib.auth.models import User, Group
from kor35.syncing import SyncableModel
from colorfield.fields import ColorField
from cms.models.pluginmodel import CMSPlugin
from django.utils.html import format_html
from icon_widget.fields import CustomIconField
from datetime import datetime, time as dt_time, timedelta, timezone as dt_timezone
import uuid
from django.apps import apps
from django.core.files.base import ContentFile

try:
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None

# --- COSTANTI DI SISTEMA (FALLBACK) ---
# COSTANTI DI FALLBACK (usate quando stat_costo_* non è configurato sull'aura)
COSTO_PER_MATTONE_INFUSIONE = 100  # Fallback per stat_costo_creazione_infusione
COSTO_PER_MATTONE_TESSITURA = 100  # Fallback per stat_costo_creazione_tessitura
COSTO_PER_MATTONE_CERIMONIALE = 100  # Fallback per stat_costo_creazione_cerimoniale
COSTO_PER_MATTONE_OGGETTO = 100  # Fallback generico (deprecato, usare le costanti specifiche sotto)
COSTO_CREAZIONE_OGGETTO_PER_MATTONE = 100  # Fallback per stat_costo_creazione_oggetto (Materia)
COSTO_CREAZIONE_MOD_PER_MATTONE = 100  # Fallback per stat_costo_creazione_mod
COSTO_CREAZIONE_INNESTO_PER_MATTONE = 100  # Fallback per stat_costo_creazione_innesto
COSTO_CREAZIONE_MUTAZIONE_PER_MATTONE = 100  # Fallback per stat_costo_creazione_mutazione
COSTO_PER_MATTONE_CREAZIONE = 10  # Costo invio proposta (fallback)
COSTO_DEFAULT_PER_MATTONE = 100  # Fallback generico
COSTO_DEFAULT_INVIO_PROPOSTA = 10  # Fallback invio proposta
# Livello suggerito cerimoniale = floor(totale mattoni minimi / MATTONI_PER_LIVELLO_CERIMONIALE)
MATTONI_PER_LIVELLO_CERIMONIALE = 5


def livello_suggerito_cerimoniale(totale_mattoni) -> int:
    """Livello suggerito: mattoni minimi diviso 5, arrotondato per difetto."""
    try:
        totale = int(totale_mattoni or 0)
    except (TypeError, ValueError):
        totale = 0
    if totale < 0:
        totale = 0
    return totale // MATTONI_PER_LIVELLO_CERIMONIALE


# Alias retrocompatibile (test / import legacy)
livello_cerimoniale_da_mattoni = livello_suggerito_cerimoniale

# Fallback consumabili (se non impostati sull'aura)
FALLBACK_STAT_COSTO_CONSUMABILI = 30
FALLBACK_STAT_NUMERO_CONSUMABILI = 1
FALLBACK_STAT_TEMPO_CREAZIONE_CONSUMABILI = 300   # secondi
FALLBACK_STAT_DURATA_CONSUMABILI = 720            # giorni

# --- COSTANTI TRANSAZIONI ---
STATO_TRANSAZIONE_IN_ATTESA = 'IN_ATTESA'
STATO_TRANSAZIONE_ACCETTATA = 'ACCETTATA'
STATO_TRANSAZIONE_RIFIUTATA = 'RIFIUTATA'
STATO_TRANSAZIONE_CHIUSA = 'CHIUSA'

STATO_TRANSAZIONE_CHOICES = [
    (STATO_TRANSAZIONE_IN_ATTESA, 'In Attesa'),
    (STATO_TRANSAZIONE_ACCETTATA, 'Accettata'),
    (STATO_TRANSAZIONE_RIFIUTATA, 'Rifiutata'),
    (STATO_TRANSAZIONE_CHIUSA, 'Chiusa'),
]

STATO_PROPOSTA_BOZZA = 'BOZZA'
STATO_PROPOSTA_IN_VALUTAZIONE = 'VALUTAZIONE'
STATO_PROPOSTA_APPROVATA = 'APPROVATA'
STATO_PROPOSTA_RIFIUTATA = 'RIFIUTATA'

STATO_PROPOSTA_CHOICES = [
    (STATO_PROPOSTA_BOZZA, 'Bozza'),
    (STATO_PROPOSTA_IN_VALUTAZIONE, 'In Valutazione'),
    (STATO_PROPOSTA_APPROVATA, 'Approvata'),
    (STATO_PROPOSTA_RIFIUTATA, 'Rifiutata'),
]
# Bozza nuova oppure rifiuto legacy (admin): il giocatore può modificare e ripresentare.
# RIFIUTATA non è uno stato terminale del flusso staff: il rifiuto dalla dashboard torna in BOZZA.
STATI_PROPOSTA_MODIFICABILI = (STATO_PROPOSTA_BOZZA, STATO_PROPOSTA_RIFIUTATA)

TIPO_PROPOSTA_INFUSIONE = 'INF'
TIPO_PROPOSTA_TESSITURA = 'TES'
TIPO_PROPOSTA_CERIMONIALE = 'CER'

TIPO_PROPOSTA_CHOICES = [
    (TIPO_PROPOSTA_INFUSIONE, 'Infusione'),
    (TIPO_PROPOSTA_TESSITURA, 'Tessitura'),
    (TIPO_PROPOSTA_CERIMONIALE, 'Cerimoniale'),
]

TIPO_OGGETTO_FISICO = 'FIS'
TIPO_OGGETTO_MATERIA = 'MAT'
TIPO_OGGETTO_MOD = 'MOD'
TIPO_OGGETTO_INNESTO = 'INN'
TIPO_OGGETTO_MUTAZIONE = 'MUT'
TIPO_OGGETTO_AUMENTO = "AUM"
TIPO_OGGETTO_POTENZIAMENTO = "POT"


TIPO_OGGETTO_CHOICES = [
    (TIPO_OGGETTO_FISICO, 'Oggetto Fisico'),
    (TIPO_OGGETTO_MATERIA, 'Materia (Mondana)'),
    (TIPO_OGGETTO_MOD, 'Mod (Tecnologica)'),
    (TIPO_OGGETTO_INNESTO, 'Innesto (Tecnologico)'),
    (TIPO_OGGETTO_MUTAZIONE, 'Mutazione (Innata)'),
    (TIPO_OGGETTO_AUMENTO, 'Aumento (installazione corporea)'),
    (TIPO_OGGETTO_POTENZIAMENTO, 'Potenziamento (installazione su oggetti)'),
]

# --- COSTANTI SLOT CORPO ---
SLOT_TESTA_1 = 'HD1'
SLOT_TESTA_2 = 'HD2'
SLOT_TRONCO_1 = 'TR1'
SLOT_TRONCO_2 = 'TR2'
SLOT_BRACCIO_DX = 'RA'
SLOT_BRACCIO_SX = 'LA'
SLOT_GAMBA_DX = 'RL'
SLOT_GAMBA_SX = 'LL'

SLOT_CORPO_CHOICES = [
    (SLOT_TESTA_1, 'Testa 1'),
    (SLOT_TESTA_2, 'Testa 2'),
    (SLOT_TRONCO_1, 'Tronco 1'),
    (SLOT_TRONCO_2, 'Tronco 2'),
    (SLOT_BRACCIO_DX, 'Braccio Dx'),
    (SLOT_BRACCIO_SX, 'Braccio Sx'),
    (SLOT_GAMBA_DX, 'Gamba Dx'),
    (SLOT_GAMBA_SX, 'Gamba Sx'),
]

SLOT_FISICO_TESTA = 'head'
SLOT_FISICO_COLLO = 'neck'
SLOT_FISICO_VESTE = 'vest'
SLOT_FISICO_SPALLE = 'shoulders'
SLOT_FISICO_BRACCIA = 'arms'
SLOT_FISICO_DITA = 'fingers'
SLOT_FISICO_PIEDI = 'feet'
SLOT_FISICO_CINTURA = 'belt'
SLOT_FISICO_ARMATURA = 'armor'
SLOT_FISICO_ARMI_MISCHIA = 'melee'
SLOT_FISICO_ARMI_DISTANZA = 'ranged'
SLOT_FISICO_FOCUS = 'focus'
SLOT_FISICO_SCUDO = 'shield'

SLOT_FISICO_CHOICES = [
    (SLOT_FISICO_TESTA, 'Testa'),
    (SLOT_FISICO_COLLO, 'Collo'),
    (SLOT_FISICO_VESTE, 'Veste'),
    (SLOT_FISICO_SPALLE, 'Spalle'),
    (SLOT_FISICO_BRACCIA, 'Braccia'),
    (SLOT_FISICO_DITA, 'Dita'),
    (SLOT_FISICO_PIEDI, 'Piedi'),
    (SLOT_FISICO_CINTURA, 'Cintura'),
    (SLOT_FISICO_ARMATURA, 'Armatura'),
    (SLOT_FISICO_ARMI_MISCHIA, 'Armi in mischia'),
    (SLOT_FISICO_ARMI_DISTANZA, 'Armi a distanza'),
    (SLOT_FISICO_FOCUS, 'Focus'),
    (SLOT_FISICO_SCUDO, 'Scudo'),
]

SCELTA_RISULTATO_POTENZIAMENTO = 'POT'      # Crea un oggetto Potenziamento (Tecnologico) / Materia (Mondano)
SCELTA_RISULTATO_AUMENTO = 'AUM'  # Crea un Innesto (Tecnologico) / Mutazione (Innata)

SCELTA_RISULTATO_CHOICES = [
    (SCELTA_RISULTATO_POTENZIAMENTO, 'Potenziamento (Mod/Materia)'),
    (SCELTA_RISULTATO_AUMENTO, 'Aumento Corporeo (Innesto/Mutazione)'),
]


# def get_testo_rango(valore):
#     try: valore = int(valore)
#     except (ValueError, TypeError): return ""
#     if valore <= 0: return "Mondano! "
#     elif valore == 1: return "" 
#     elif valore == 2: return "Eroico! "
#     elif valore == 3: return "Leggendario! "
#     elif valore == 4: return "Mitologico! "
#     elif valore == 5: return "Divino! "
#     elif valore == 6: return "Cosmico! "
#     else: return f"Cosmico {valore - 6}-esimo! "

def get_testo_rango(valore):
    try: valore = int(valore)
    except (ValueError, TypeError): return ""
    if valore <= 0: return "Rango Zero! "
    elif valore == 1: return "" 
    else: return "Rango {valore|L}! "

# Gruppi "esclusivi" riusabili nella formattazione formule.
# Ogni gruppo attiva una o piu' etichette in base ai parametri attivi (> 0).
EXCLUSIVE_FORMAT_GROUPS = {
    "formula_prefix": {
        "entries": [
            {"params": ["prefisso_puro", "puro"], "label": "Puro"},
            {"params": ["prefisso_diretto", "diretto"], "label": "Diretto"},
            {"params": ["prefisso_ineluttabile", "inelutt"], "label": "Ineluttabile"},
        ],
        "separator": "/",
        # Il punto esclamativo resta sul target finale per evitare doppia punteggiatura.
        "suffix": "",
        "append_space": True,
    },
    "formula_target": {
        "entries": [
            {
                "params": ["flusso", ], 
                "label": "Flusso",
                "extra": {
                    "when": "flusso > 0 and gittata != 3",
                    "template": " {gittata} metri"
                }
                },
            {
                "params": ["dardo", ], 
                "label": "Dardo",
                "extra": {
                    "when": "dardo > 0 and gittata != 10",
                    "template": " {gittata} metri"
                }
            },
            {"params": ["tocco", ], "label": "Tocco"},
            {"params": ["cono", ], "label": "Cono",
                "extra": {
                    "when": "cono > 0 and dcono != 10",
                    "template": " {dcono} metri"
                }
            },
            {
                "params": ["esplos", ], 
                "label": "Esplosione",
                "extra": {
                    "when": "esplos > 0 and area != 5",
                    "template": " {area} metri"
                }
            },
            {"params": ["tutti", ], "label": "Tutti"},
        ],
        "separator": "/",
        "suffix": "!",
        "append_space": True,
    },
    "formula_source": {
        "entries": [
            {"params": ["chop"], "label": "Chop"},
            {"params": ["blam"], "label": "Blam"},
            {"params": ["pierce"], "label": "Pierce"},
            {"params": ["mental"], "label": "Mental"},
            {"params": ["elemento_src"], "label": "Elemento"},
        ],
        "separator": "/",
        "suffix": "",
        "append_space": True,
    },
    "formula_type": {
        "entries": [
            {
                "params": ["aura", ], 
                "label": "Aura",
                "extra": {
                    "when": "aura > 0",
                    "template": " {aura|NAME|LASTWORD:'a'} {livello}"
                }
                },
            {
                "params": ["proiett", ], 
                "label": "Proiettile",
                "extra": {
                    "when": "proiett > 0",
                    "template": " {aura|NAME|LASTWORD:'o'} {livello}"
                }
                },
            {
                "params": ["manovra", ], 
                "label": "Manovra",
                "extra": {
                    "when": "manovra > 0",
                    "template": " {aura|NAME|LASTWORD:'a'} {livello}"
                }
                },
        ],
        "separator": "/",
        "suffix": ":",
        "append_space": True,
    },
    "formula_status": {
        "entries": [
            {
                "params": ["aterra"],
                "label": "A Terra",
                "extra": {"when": "durata > 0 and durata != 10", "template": " {durata} secondi"},
            },
            {
                "params": ["paralisi"],
                "label": "Paralisi",
                "extra": {"when": "durata > 0 and durata != 10", "template": " {durata} secondi"},
            },
            {
                "params": ["repuls"],
                "label": "Repulsione",
                "extra": {"when": "durata > 0 and durata != 10", "template": " {durata} secondi"},
            },
            {
                "params": ["richiamo"],
                "label": "Richiamo",
                "extra": {"when": "durata > 0 and durata != 10", "template": " {durata} secondi"},
            },
            {
                "params": ["esilio"],
                "label": "Esilio",
                "extra": {"when": "durata > 0 and durata != 10", "template": " {durata} secondi"},
            },
            {
                "params": ["confus"],
                "label": "Confusione",
                "extra": {"when": "durata > 0 and durata != 10", "template": " {durata} secondi"},
            },
            {
                "params": ["silenzio"],
                "label": "Silenzio",
                "extra": {"when": "durata > 0 and durata != 10", "template": " {durata} secondi"},
            },
            {"params": ["spacca"], "label": "Spacca"},
            {"params": ["nega"], "label": "Nega"},
            {"params": ["disint"], "label": "Disintegrazione"},
            {"params": ["ripara"], "label": "Ripara"},
        ],
        "separator": "/",
        "suffix": "!",
        "append_space": True,
    },
    "formula_cura": {
        "entries": [
            {
                "params": ["cura"],
                "label": "Cura",
                "extra": {"when": "curapf > 1", "template": " {curapf|L}!"},
            }
        ],
        "separator": "/",
        "append_space": True,
        "suffix": "!",
    },
    "danni_mischia": {
        "entries": [
            {
                "params": ["dannimis", "dannigen"],
                "label": "",
                "extra": {
                    "when": "dmg_mischia > 0 and dannimis + dannigen > 1",
                    "template": "{dannimis + dannigen|D}",
                },
            },
        ],
        "separator": "/",
        "append_space": True,
        "suffix": "",
    },
    "danni_distanza": {
        "entries": [
            {
                "params": ["dannidis", "dannigen"],
                "label": "",
                "extra": {
                    "when": "dmg_distanza > 0 and dannidis + dannigen > 1",
                    "template": "{dannidis + dannigen|D}",
                },
            },
        ],
        "separator": "/",
        "append_space": True,
        "suffix": "",
    },
}
DEFAULT_EXCLUSIVE_FORMULA_GROUP = "formula_prefix"
DEFAULT_ATTACK_FORMULA_TEMPLATE = (
    "{rango|:RANGO}{molt|:MOLT}{formula_prefix}{formula_target}"
    "{formula_source}{danni_mischia}{danni_distanza}{formula_cura}{formula_status}"
)
DEFAULT_WEAVE_FORMULA_TEMPLATE = (
    "{formula_type}{rango|:RANGO}{molt|:MOLT}{formula_prefix}{formula_target}"
    "{formula_source}{danni_mischia}{danni_distanza}{formula_cura}{formula_status}"
)
DEFAULT_FORMULA_TEMPLATE = DEFAULT_WEAVE_FORMULA_TEMPLATE


def _is_truthy_numeric(value):
    try:
        return float(value) > 0
    except (TypeError, ValueError):
        return bool(value)


def _format_exclusive_value(value):
    """Formato compatto per valori usati nei template extra."""
    try:
        n = float(value)
        if n.is_integer():
            return str(int(n))
        return str(n)
    except (TypeError, ValueError):
        return "" if value is None else str(value)


def _render_exclusive_template(template, value_map, object_map=None):
    """
    Sostituisce placeholder {param} nel template usando value_map.
    Supporta anche formati: {param|FORMATO} (es. {aura|NAME}, {livello|L}).
    """
    if not template:
        return ""

    def _replace(match):
        inner = (match.group(1) or "").strip()
        if not inner:
            return ""

        parts = [p.strip() for p in inner.split("|")]
        expr = parts[0] if parts else ""
        formati = [p for p in parts[1:] if p]
        if not expr:
            return ""

        if object_map and expr in object_map:
            raw_val = object_map.get(expr)
        elif expr in value_map:
            raw_val = value_map.get(expr)
        else:
            raw_val = evaluate_expression(expr, value_map)

        if not formati:
            return _format_exclusive_value(raw_val)

        val = raw_val
        for formato in formati:
            val = formatta_valore_avanzato(val, formato, context=value_map)
        return "" if val is None else str(val)

    return re.sub(r"\{([^}]+)\}", _replace, str(template))


IMPLICIT_SOURCE_PARENS = {
    "chop": "(Chop!)",
    "blam": "(Blam!)",
    "pierce": "(Pierce!)",
    "mental": "(Mental!)",
}


def _implicit_source_paren_for_param(param):
    return IMPLICIT_SOURCE_PARENS.get(str(param or "").strip().lower(), "")


def _attack_damage_total(value_map, mode):
    if mode == "mischia":
        return float(value_map.get("dannimis", 0) or 0) + float(value_map.get("dannigen", 0) or 0)
    if mode == "distanza":
        return float(value_map.get("dannidis", 0) or 0) + float(value_map.get("dannigen", 0) or 0)
    return 0.0


def _implicit_formula_source_allowed(value_map):
    if not isinstance(value_map, dict):
        return True
    return value_map.get("__allow_implicit_formula_source__", True) is not False


def _should_use_implicit_source_paren(param, value_map):
    if not _implicit_formula_source_allowed(value_map):
        return False
    param = str(param or "").strip().lower()
    if param in ("chop", "blam"):
        if not _is_truthy_numeric(value_map.get("dmg_mischia")):
            return False
        return _attack_damage_total(value_map, "mischia") <= 1
    if param == "pierce":
        if not _is_truthy_numeric(value_map.get("dmg_distanza")):
            return False
        return _attack_damage_total(value_map, "distanza") <= 1
    return False


def infer_implicit_source_paren(value_map):
    """
    Sorgente implicita solo per attacchi: (Chop!)/(Blam!) in mischia o (Pierce!) a distanza
    quando il danno totale è 1 e la sorgente non è stata dichiarata esplicitamente.
    """
    if not _implicit_formula_source_allowed(value_map):
        return ""
    if not isinstance(value_map, dict):
        return ""
    checks = (
        ("blam", "blam"),
        ("chop", "chop"),
        ("pierce", "pierce"),
        ("dmg_distanza", "pierce"),
        ("dmg_mischia", "chop"),
    )
    for ctx_key, param in checks:
        if _is_truthy_numeric(value_map.get(ctx_key)):
            return _implicit_source_paren_for_param(param)
    return ""


def build_exclusive_group_text(group_key, value_map, groups_config=None, object_map=None):
    """
    Costruisce il testo di un gruppo esclusivo (es. "Puro/Ineluttabile! ").
    """
    config = (groups_config or EXCLUSIVE_FORMAT_GROUPS).get(group_key)
    if not config:
        return ""

    if group_key == "formula_source" and value_map.get("__formula_source_suppressed__"):
        return ""

    entries = config.get("entries") or []
    active_parts = []
    seen = set()

    source_label_overrides = value_map.get("__formula_source_labels__", {}) if isinstance(value_map, dict) else {}

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        label = (entry.get("label") or "").strip()
        if not label and group_key not in ("formula_damage", "danni_mischia", "danni_distanza"):
            continue
        params = []
        if entry.get("param"):
            params.append(entry["param"])
        params.extend(entry.get("params") or [])
        if not params:
            continue

        is_active = any(_is_truthy_numeric(value_map.get(param, 0)) for param in params)
        if is_active and label not in seen:
            if group_key == "formula_source":
                suppressed = False
                for p in params:
                    if p in source_label_overrides:
                        override_label = source_label_overrides[p]
                        if str(override_label or "").strip() == "":
                            value_map["__formula_source_suppressed__"] = True
                            suppressed = True
                            break
                        label = str(override_label).strip()
                        break
                if suppressed:
                    continue
                primary = params[0]
                if _should_use_implicit_source_paren(primary, value_map):
                    label = _implicit_source_paren_for_param(primary)
                elif (
                    group_key == "formula_source"
                    and not _implicit_formula_source_allowed(value_map)
                    and label
                    and not label.endswith("!")
                ):
                    label = f"{label}!"
            part = label

            # Extra opzionale per entry (dict o lista di dict/stringhe).
            # Esempi supportati:
            # - "extra": {"when": "cono > 1", "template": " {dcono} metri"}
            # - "extra": [{"when": "...", "template": " ..."}, " testo fisso"]
            extras = entry.get("extra")
            if extras is not None:
                if not isinstance(extras, list):
                    extras = [extras]
                for extra in extras:
                    if isinstance(extra, str):
                        part += extra
                        continue
                    if not isinstance(extra, dict):
                        continue

                    when_expr = (extra.get("when") or "").strip()
                    if when_expr:
                        # Evita sintassi ambigue tipo "a>1,b<2" (tupla Python truthy).
                        if "," in when_expr:
                            continue
                        if not evaluate_expression(when_expr, value_map):
                            continue

                    required_params = extra.get("params") or []
                    if required_params and not any(
                        _is_truthy_numeric(value_map.get(p, 0)) for p in required_params
                    ):
                        continue

                    tmpl = extra.get("template") or ""
                    part += _render_exclusive_template(tmpl, value_map, object_map)

            if part and not part.endswith(" "):
                part = f"{part} "
            part = re.sub(r"\s{2,}", " ", part).strip()
            if part:
                active_parts.append(part)
            seen.add(label or str(entry.get("params") or entry.get("param") or ""))

    # Extra a livello gruppo (utile per appendere durata o altri dettagli condivisi).
    group_extras = config.get("extras")
    if group_extras is not None:
        if not isinstance(group_extras, list):
            group_extras = [group_extras]
        for extra in group_extras:
            if isinstance(extra, str):
                if active_parts:
                    active_parts[-1] += extra
                continue
            if not isinstance(extra, dict):
                continue
            when_expr = (extra.get("when") or "").strip()
            if when_expr:
                if "," in when_expr:
                    continue
                if not evaluate_expression(when_expr, value_map):
                    continue
            tmpl = extra.get("template") or ""
            rendered = _render_exclusive_template(tmpl, value_map, object_map)
            if not rendered:
                continue
            if active_parts:
                active_parts[-1] += rendered
            else:
                active_parts.append(rendered.strip())

    if group_key == "formula_source":
        append_labels = value_map.get("__formula_source_append__") or []
        if isinstance(append_labels, str):
            append_labels = [append_labels]
        for lbl in append_labels:
            lbl = str(lbl or "").strip()
            if lbl and lbl not in seen:
                if (
                    not _implicit_formula_source_allowed(value_map)
                    and lbl
                    and not lbl.endswith("!")
                ):
                    lbl = f"{lbl}!"
                active_parts.append(lbl)
                seen.add(lbl)

    if group_key == "formula_source" and not active_parts:
        if value_map.get("__formula_source_suppressed__"):
            return ""
        if _implicit_formula_source_allowed(value_map):
            implicit = infer_implicit_source_paren(value_map)
            if implicit:
                active_parts.append(implicit)

    if not active_parts:
        return ""

    separator = config.get("separator", "/")
    suffix = config.get("suffix", "!")
    append_space = config.get("append_space", True)
    built = separator.join(active_parts)
    if suffix:
        built = f"{built}{_render_exclusive_template(suffix, value_map, object_map)}"
    if append_space:
        built = f"{built} "
    return built


def infer_weapon_damage_mode(base_values=None, context=None):
    """
    Tipo danno attacco per un oggetto: deriva dalla formula salvata (scelta staff
    in mischia/distanza), non dai valori numerici di dannimis/dannidis.
    """
    context = context or {}
    explicit = context.get("damage_mode")
    if explicit in ("mischia", "distanza"):
        return explicit

    tmpl = str(context.get("attack_formula_template") or "")
    compact = re.sub(r"\s+", "", tmpl.lower())
    if "dannidis+dannigen" in compact:
        return "distanza"
    if "dannimis+dannigen" in compact:
        return "mischia"

    # Legacy: template con {formula_damage} e testo sorgente fisso (Pierce!/Chop!)
    if "{formula_damage}" in tmpl:
        lower = tmpl.lower()
        if "pierce" in lower and "chop" not in lower:
            return "distanza"
        if "chop" in lower and "pierce" not in lower:
            return "mischia"
    if "{danni_mischia}" in tmpl:
        return "mischia"
    if "{danni_distanza}" in tmpl:
        return "distanza"
    return None


def apply_weapon_damage_mode_flags(base_values, eval_context, context=None):
    mode = infer_weapon_damage_mode(base_values, context)
    if mode == "mischia":
        eval_context["dmg_mischia"] = 1
        eval_context["dmg_distanza"] = 0
    elif mode == "distanza":
        eval_context["dmg_distanza"] = 1
        eval_context["dmg_mischia"] = 0


def _get_icon_color_from_bg(hex_color):
    try:
        hex_color = hex_color.lstrip('#')
        r, g, b = tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))
        return 'black' if ((r*299)+(g*587)+(b*114))/1000 > 128 else 'white'
    except Exception: return 'black'

def generate_short_id(length=14):
    alphabet = string.ascii_letters + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(length))

def evaluate_expression(expression, context_dict):
    if not expression: return 0
    if "__" in expression or "import" in expression or "lambda" in expression: return 0
    safe_context = {str(k).lower(): v for k, v in context_dict.items() if k}
    safe_context.update({'max': max, 'min': min, 'abs': abs, 'int': int, 'round': round})
    try: return eval(str(expression).lower(), {"__builtins__": {}}, safe_context)
    except Exception: return 0
    
# HELPER PER NUMERI ROMANI
def to_roman(n):
    try:
        n = int(n)
    except:
        return str(n)
    if not (0 < n < 4000): return str(n) # Supporto standard 1-3999
    val = [1000, 900, 500, 400, 100, 90, 50, 40, 10, 9, 5, 4, 1]
    syb = ["M", "CM", "D", "CD", "C", "XC", "L", "XL", "X", "IX", "V", "IV", "I"]
    roman_num = ''
    i = 0
    while n > 0:
        for _ in range(n // val[i]):
            roman_num += syb[i]
            n -= val[i]
        i += 1
    return roman_num

# HELPER PER NUMERI LETTERALI (Semplificato per RPG 0-20, espandibile)
FORMAT_COLLECTIONS = {
    # Numeri Letterali (0-20)
    'L': {
        0: 'zero', 1: '', 2: 'due', 3: 'tre', 4: 'quattro', 5: 'cinque',
        6: 'sei', 7: 'sette', 8: 'otto', 9: 'nove', 10: 'dieci',
        11: 'undici', 12: 'dodici', 13: 'tredici', 14: 'quattordici', 15: 'quindici',
        16: 'sedici', 17: 'diciassette', 18: 'diciotto', 19: 'diciannove', 20: 'venti', 
        'DEFAULT' : '{n}'    
        },
    # Numeri letterali completi (1 -> uno), usato per i danni.
    'N': {
        0: 'zero', 1: 'uno', 2: 'due', 3: 'tre', 4: 'quattro', 5: 'cinque',
        6: 'sei', 7: 'sette', 8: 'otto', 9: 'nove', 10: 'dieci',
        11: 'undici', 12: 'dodici', 13: 'tredici', 14: 'quattordici', 15: 'quindici',
        16: 'sedici', 17: 'diciassette', 18: 'diciotto', 19: 'diciannove', 20: 'venti',
        'DEFAULT': '{n}'
    },
    # Ordinali Maschili
    'OM': {
        1: 'primo', 2: 'secondo', 3: 'terzo', 4: 'quarto', 5: 'quinto',
        6: 'sesto', 7: 'settimo', 8: 'ottavo', 9: 'nono', 10: 'decimo',
        11: 'undicesimo', 12: 'dodicesimo',
        'DEFAULT' : '{n}°'
    },
    # Ordinali Femminili
    'OF': {
        1: 'prima', 2: 'seconda', 3: 'terza', 4: 'quarta', 5: 'quinta',
        6: 'sesta', 7: 'settima', 8: 'ottava', 9: 'nona', 10: 'decima',
        'DEFAULT' : '{n}ª'
    },
    # Esempio: Rango/Tier (Mapping esplicito)
    # 'RANGO': {
    #     0: 'Mondano! ', 1: '', 2: 'Eroico! ', 3: 'Leggendario! ', 
    #     4: 'Mitologico! ', 5: 'Divino! ', 6: 'Cosmico! ', 
    #     'DEFAULT' : 'Rango {n}'
    # },
    'RANGO': {
        1: '',
        'DEFAULT' : 'Rango {n|L}'
    },
    # Esempio: Dadi (D4, D6...)
    'DADI': {
        4: 'd4', 6: 'd6', 8: 'd8', 10: 'd10', 12: 'd12', 20: 'd20',
        'DEFAULT' : 'd{n}'
    },
    'MOLT' : {
        1: '', 2: 'Doppio! ', 3: 'Triplo! ', 4: 'Quadruplo! ', 
        5: 'Quintuplo!', 6: 'Sestuplo! ', 7: 'Settuplo! ', 8: 'Ottuplo! ', 
        9: 'Nonuplo! ', 10: 'Decuplo! ',
        'DEFAULT' : '{n}-uplo! '
    }
}

def is_damage_sum_expression(expr):
    """True se l'espressione è una somma danni attacco (mischia o distanza)."""
    compact = re.sub(r"\s+", "", str(expr or "").lower())
    return any(
        token in compact
        for token in (
            "dannimis+dannigen",
            "dannigen+dannimis",
            "dannidis+dannigen",
            "dannigen+dannidis",
        )
    )


def formatta_danno_formula(valore):
    """
    Danno in formula attacco: 1 implicito (vuoto); 2-9 lettera+!; 10+ numero+!.
    """
    try:
        n = int(round(float(valore)))
    except (TypeError, ValueError):
        return ""
    if n <= 1:
        return ""
    if n >= 10:
        return f"{n}!"
    word = FORMAT_COLLECTIONS.get("N", {}).get(n)
    if word is None:
        word = str(n)
    return f"{word}!"


# 3. FUNZIONE DI TRASFORMAZIONE VALORE
def formatta_valore_avanzato(valore, formato, context=None):
    """
    Converte un valore (numerico o oggetto) in stringa secondo il formato.
    Supporta:
    - R: Romano Maiuscolo (VII)
    - r: Romano Minuscolo (vii)
    - NAME: Nome dell'oggetto (se disponibile nel context)
    - LASTWORD: Ultima parola del nome (es. "Aura Magica" -> "Magica")
    - :KEY: Cerca nella collection FORMAT_COLLECTIONS[KEY]
    """
    # A. Gestione Oggetti/Nomi (Es. {aura|NAME})
    if formato == 'NOME':
        formato = 'NAME'

    # Variante parametrica: LASTWORD:'x' (anche con spazi, es. LASTWORD :'a')
    # Sostituisce l'ultima lettera dell'ultima parola con la stringa tra apici.
    lastword_match = re.match(r"^LASTWORD(?:\s*:\s*'([^']*)')?$", str(formato or "").strip())
    if lastword_match:
        replacement = lastword_match.group(1)
        if hasattr(valore, 'nome'):
            text = str(valore.nome or "").strip()
        elif hasattr(valore, 'dichiarazione') and valore.dichiarazione:
            text = str(valore.dichiarazione).strip()
        else:
            text = str(valore or "").strip()
        if not text:
            return ""
        last_word = text.split()[-1]
        if replacement is None:
            return last_word
        if not last_word:
            return ""
        return f"{last_word[:-1]}{replacement}" if len(last_word) > 1 else replacement

    if formato == 'NAME':
        if hasattr(valore, 'nome'): return valore.nome
        if hasattr(valore, 'dichiarazione') and valore.dichiarazione: return valore.dichiarazione
        return str(valore)

    # B. Conversione sicura a Intero
    try:
        n = int(round(float(valore)))
    except (ValueError, TypeError):
        # Se non è un numero, ritorniamo la stringa originale
        return str(valore)

    # Danno attacco (2-9 lettere+!, 10+ cifre+!, 1 vuoto)
    if formato in ('D', ':D'):
        return formatta_danno_formula(n)

    # C. Formattazione Algoritmica (Romani)
    if formato == 'R': return to_roman(n)
    if formato == 'r': return to_roman(n).lower()

    # D. Formattazione basata su Collezioni (:COLL)
    if formato and formato.startswith(':'):
        coll_key = formato[1:] # Rimuove i due punti
        collection = FORMAT_COLLECTIONS.get(coll_key)
        
        if collection:
            # 1. Cerca mappatura esatta
            if n in collection:
                testo = collection[n]
            # 2. Cerca fallback 'DEFAULT'
            elif 'DEFAULT' in collection:
                testo = collection['DEFAULT'].replace('{n}', str(n))
            # 3. Fallback assoluto
            else:
                testo = str(n)
            
            # Se la chiave nel testo originale era maiuscola (es :L), capitalizziamo il risultato
            if coll_key.isupper() and testo and testo[0].islower():
                return testo.capitalize()
            return testo

    # E. Fallback Legacy / Alias rapidi
    if formato == 'L': return formatta_valore_avanzato(n, ':L')
    if formato == 'l': 
        val = formatta_valore_avanzato(n, ':L')
        return val.lower()

    # Default: Numero semplice
    return str(n)


def stat_link_solo_oggetto_ospitante(stat_link):
    return bool(getattr(stat_link, 'solo_oggetto_ospitante', False))


def stat_link_attivo_in_contesto(personaggio, stat_link, context=None):
    """True se il modificatore condizionale si applica nel contesto formula corrente."""
    if not stat_link:
        return False
    has_conditions = (
        stat_link.usa_limitazione_elemento
        or stat_link.usa_limitazione_aura
        or stat_link.usa_condizione_text
    )
    if not has_conditions:
        return True

    context = context or {}
    elemento_target = context.get('elemento')
    aura_target = context.get('aura')

    eval_context = {}
    if personaggio:
        eval_context.update(personaggio.caratteristiche_base or {})
    eval_context.update(context)
    if 'caratteristica_associata_valore' in context:
        eval_context['caratt'] = context['caratteristica_associata_valore']

    if stat_link.usa_limitazione_elemento:
        if not elemento_target:
            return False
        if elemento_target.pk not in {el.pk for el in stat_link.limit_a_elementi.all()}:
            return False

    if stat_link.usa_limitazione_aura:
        if not aura_target:
            return False
        if aura_target.pk not in {au.pk for au in stat_link.limit_a_aure.all()}:
            return False

    if stat_link.usa_condizione_text and stat_link.condizione_text:
        try:
            if not evaluate_expression(stat_link.condizione_text, eval_context):
                return False
        except Exception:
            return False

    return True


def raccogli_modificatori_solo_oggetto(oggetto_host, personaggio=None):
    """Modificatori marcati solo_oggetto_ospitante: host + potenziamenti montati attivi."""
    if not oggetto_host:
        return []

    from .sezioni_condizionali import iter_modificatori_sezioni, sezioni_attive

    links = []
    for stat_link in oggetto_host.oggettostatistica_set.select_related('statistica').all():
        if stat_link_solo_oggetto_ospitante(stat_link):
            links.append(stat_link)
    links.extend(
        iter_modificatori_sezioni(
            sezioni_attive(oggetto_host, personaggio),
            solo_oggetto_ospitante=True,
        )
    )

    potenziamenti = getattr(oggetto_host, 'potenziamenti_installati', None)
    if potenziamenti is not None:
        for potenziamento in potenziamenti.prefetch_related(
            'oggettostatistica_set__statistica',
            'oggettostatistica_set__limit_a_elementi',
            'oggettostatistica_set__limit_a_aure',
            'sezioni_condizionali__modificatori__statistica',
        ).all():
            if potenziamento.is_active():
                for stat_link in potenziamento.oggettostatistica_set.all():
                    if stat_link_solo_oggetto_ospitante(stat_link):
                        links.append(stat_link)
                links.extend(
                    iter_modificatori_sezioni(
                        sezioni_attive(potenziamento, personaggio),
                        solo_oggetto_ospitante=True,
                    )
                )
    return links


def applica_modificatori_stat_links_a_eval_context(eval_context, stat_links, personaggio=None, context=None):
    """Applica add/mol di stat links al contesto numerico (dopo i modificatori globali PG)."""
    if not stat_links:
        return

    mods = {}
    for stat_link in stat_links:
        if not stat_link_attivo_in_contesto(personaggio, stat_link, context):
            continue
        param = getattr(getattr(stat_link, 'statistica', None), 'parametro', None)
        if not param:
            continue
        if param not in mods:
            mods[param] = {'add': 0.0, 'mol': 1.0}
        valore = float(stat_link.valore)
        if stat_link.tipo_modificatore == MODIFICATORE_ADDITIVO:
            mods[param]['add'] += valore
        elif stat_link.tipo_modificatore == MODIFICATORE_MOLTIPLICATIVO:
            mods[param]['mol'] *= valore

    for param, mod_data in mods.items():
        val_base = eval_context.get(param, 0)
        eval_context[param] = (val_base + mod_data['add']) * mod_data['mol']


def calcola_metatalenti(personaggio, context, mods_attivi):
    """
    Metatalenti da ModelloAura (mattoni proibiti): modificatori statistici + testo addizionale.
    Aggiorna mods_attivi in place; ritorna HTML da appendere alla descrizione.
    """
    if not personaggio or not context:
        return ""
    aura_riferimento = context.get('aura')
    if not aura_riferimento:
        return ""
    livello_item = context.get('livello', 0)
    modello = personaggio.modello_aura_per(aura_riferimento)
    if not modello:
        return ""

    testo_parts = []
    tipo_contesto = (context or {}).get("tipo_tecnica")
    if tipo_contesto:
        caratteristiche_pg = personaggio.caratteristiche_per_contesto(
            tipo_contesto, context.get("aura"), context.get("aura_secondaria")
        )
    else:
        caratteristiche_pg = personaggio.caratteristiche_base
    for mattone in modello.mattoni_proibiti.all():
        funz = mattone.funzionamento_metatalento
        if funz == META_NESSUN_EFFETTO:
            continue
        caratt_assoc = mattone.caratteristica_associata
        if not caratt_assoc:
            continue
        val_caratt = caratteristiche_pg.get(caratt_assoc.nome, 0)
        applica = (
            funz in (META_VALORE_PUNTEGGIO, META_SOLO_TESTO)
            or (funz == META_LIVELLO_INFERIORE and livello_item <= val_caratt)
        )
        if not applica:
            continue
        if funz in (META_VALORE_PUNTEGGIO, META_LIVELLO_INFERIORE):
            for stat_m in mattone.mattonestatistica_set.all():
                p = statistica_chiave_modificatore(stat_m.statistica)
                if not p:
                    continue
                b = float(stat_m.valore) * float(val_caratt)
                if p not in mods_attivi:
                    mods_attivi[p] = {'add': 0.0, 'mol': 1.0}
                if stat_m.tipo_modificatore == MODIFICATORE_ADDITIVO:
                    mods_attivi[p]['add'] += b
                elif stat_m.tipo_modificatore == MODIFICATORE_MOLTIPLICATIVO:
                    mods_attivi[p]['mol'] *= b
        if mattone.testo_addizionale:
            def repl(m, vc=val_caratt):
                mult = int(m.group(1)) if m.group(1) else 1
                return str(vc * mult)
            parsed = re.sub(r'\{(?:(\d+)\*)?caratt\}', repl, mattone.testo_addizionale)
            testo_parts.append(f"<br><em>Metatalento ({mattone.nome}):</em> {parsed}")
    return "".join(testo_parts)


# 4. FUNZIONE PRINCIPALE
def formatta_testo_generico(testo, formula=None, statistiche_base=None, personaggio=None, context=None, solo_formula=False):
    testo_out = testo or ""
    formula_out = formula or ""
    if not testo_out and not formula_out: return ""

    # Normalizza placeholder in parentesi quadre [expr] -> {expr} (stessa logica delle tessiture)
    _norm = lambda s: re.sub(r'\[([^\]]+)\]', r'{\1}', s) if s else s
    testo_out = _norm(testo_out)
    formula_out = _norm(formula_out)

    base_values = {}
    eval_context = {}

    # 1. Recupero Valori Base (da Statistiche Oggetto/Tecnica)
    if statistiche_base:
        for item in statistiche_base:
            param = getattr(item.statistica, 'parametro', None) if hasattr(item, 'statistica') else None
            if param:
                # Usa valore_base se presente e diverso da 0, altrimenti usa valore_base_predefinito della statistica
                val = getattr(item, 'valore_base', 0)
                if val == 0 and hasattr(item, 'statistica') and item.statistica:
                    # Fallback al valore_base_predefinito della statistica
                    val = getattr(item.statistica, 'valore_base_predefinito', 0)
                base_values[param] = val
                eval_context[param] = val

    if context and context.get('formula_builder_selezioni'):
        from .formula_builder import apply_saved_formula_builder_selezioni
        apply_saved_formula_builder_selezioni(eval_context, context.get('formula_builder_selezioni'))

    # 2. Calcolo Modificatori (dal Personaggio)
    mods_attivi = {}
    testo_metatalenti = ""
    if personaggio:
        # Copia i modificatori globali
        mods_attivi = copy.deepcopy(personaggio.modificatori_calcolati)
        
        # Aggiungi modificatori condizionali (specifici del contesto: es. "Solo Fuoco")
        if context:
            extra_mods = personaggio.get_modificatori_extra_da_contesto(context)
            for param, valori in extra_mods.items():
                if param not in mods_attivi: mods_attivi[param] = {'add': 0.0, 'mol': 1.0}
                mods_attivi[param]['add'] += valori['add']
                mods_attivi[param]['mol'] *= valori['mol']
            if not solo_formula:
                testo_metatalenti = calcola_metatalenti(personaggio, context, mods_attivi)

        # IMPORTANTE: Aggiungi i valori base intrinseci del personaggio (statistiche_base_dict)
        # Questi rappresentano i valori "naturali" del personaggio prima delle abilità
        statistiche_base_pg = personaggio.statistiche_base_dict
        for param, val in statistiche_base_pg.items():
            if param not in eval_context:  # Solo se non è già stato impostato dalle statistiche_base dell'oggetto
                eval_context[param] = val
        
        # Aggiungi anche le caratteristiche dalle abilità (per compatibilità)
        caratteristiche_personaggio = personaggio.caratteristiche_base
        for param, val in caratteristiche_personaggio.items():
            if param not in eval_context:
                eval_context[param] = val
        
        # Applica i modificatori ai valori
        # I modificatori vengono applicati a TUTTI i parametri che hanno modificatori attivi
        for param, mod_data in mods_attivi.items():
            val_base = eval_context.get(param, 0)
            val_finale = (val_base + mod_data['add']) * mod_data['mol']
            eval_context[param] = val_finale

        # Modificatori solo sull'oggetto ospitante (Mod/Materia o flag su oggetto)
        if context and context.get('item_modifiers') is not None:
            applica_modificatori_stat_links_a_eval_context(
                eval_context,
                context.get('item_modifiers') or [],
                personaggio=personaggio,
                context=context,
            )

    # 3. Preparazione Contesto Oggetti (per |NAME)
    # Infusioni e oggetti generati non hanno elemento_principale: l'override
    # del costruttore formula è source_element_id nelle selezioni salvate.
    if context and not context.get("elemento"):
        from .formula_builder import resolve_elemento_override
        elemento_override = resolve_elemento_override(context.get("formula_builder_selezioni"))
        if elemento_override is not None:
            context["elemento"] = elemento_override

    object_context = {}
    if context:
        for k, v in context.items():
            # Se è un oggetto Django, lo salviamo in object_context per i nomi
            if hasattr(v, 'pk') or hasattr(v, 'nome'):
                object_context[k] = v
                if k == "elemento":
                    # Sorgente elemento nelle formule (senza label "Elemento").
                    eval_context["elemento_src"] = 1
            # Se è un valore semplice, aggiorniamo il contesto matematico
            else:
                eval_context[k] = v
        # Helper legacy per le formule tessitura che usano "caratt"
        if 'caratteristica_associata_valore' in context:
             eval_context['caratt'] = context['caratteristica_associata_valore']
        if personaggio and context.get("tipo_tecnica"):
            from personaggi.bonus_contesto import applica_caratteristiche_contesto
            applica_caratteristiche_contesto(personaggio, eval_context, context)

    allow_implicit_source = True
    if context:
        if context.get("allow_implicit_formula_source") is False:
            allow_implicit_source = False
        elif str(context.get("formula_kind") or "").upper() == FORMULA_SCOPE_WEAVE:
            allow_implicit_source = False
    if formula_out.lstrip().startswith("Capacità "):
        allow_implicit_source = False
    eval_context["__allow_implicit_formula_source__"] = allow_implicit_source

    # Placeholder formula: variabili mancanti devono valere 0 (evita NameError
    # in espressioni come "dannimis + dannigen" quando uno dei due non esiste).
    for _k in (
        "rango", "molt",
        "dannimis", "dannidis", "dannigen",
        "dmg_mischia", "dmg_distanza",
        "curapf", "cura",
        "chop", "blam", "pierce", "mental", "elemento_src",
        "flusso", "dardo", "tocco", "cono", "esplos", "tutti",
        "aterra", "paralisi", "repuls", "richiamo", "esilio", "confus", "silenzio", "spacca", "nega", "disint", "ripara",
    ):
        if _k not in eval_context:
            eval_context[_k] = 0

    if any(ph in formula_out for ph in ("{formula_damage}", "{danni_mischia}", "{danni_distanza}")):
        damage_ctx = dict(context or {})
        damage_ctx.setdefault("attack_formula_template", formula_out)
        apply_weapon_damage_mode_flags(base_values, eval_context, damage_ctx)

    # Override semantici formula da abilita possedute (sorgente, aura, elemento).
    if personaggio and hasattr(personaggio, "get_formula_semantic_overrides"):
        semantic = personaggio.get_formula_semantic_overrides(context or {}, eval_context=eval_context)
        if semantic:
            source_labels = semantic.get("source_labels") or {}
            if source_labels:
                eval_context["__formula_source_labels__"] = source_labels
            source_append_labels = semantic.get("source_append_labels") or []
            if source_append_labels:
                eval_context["__formula_source_append__"] = source_append_labels
            aura_display = semantic.get("aura_display")
            if aura_display:
                object_context["aura"] = type("AuraDisplay", (), {"nome": aura_display})()
            if semantic.get("elemento_display_override"):
                eval_context["elemento_display_override"] = semantic["elemento_display_override"]
                if context is None:
                    context = {}
                context["elemento_display_override"] = semantic["elemento_display_override"]

    if context and context.get("elemento") and _is_truthy_numeric(eval_context.get("elemento_src", 0)):
        labels = dict(eval_context.get("__formula_source_labels__") or {})
        if "elemento_src" not in labels:
            el_obj = context["elemento"]
            raw = getattr(el_obj, "dichiarazione", None) or getattr(el_obj, "nome", "") or ""
            raw = str(raw).strip()
            if raw:
                labels["elemento_src"] = raw.split()[-1]
                eval_context["__formula_source_labels__"] = labels

    # Legacy weaves: se c'è status ma manca source, inietta source prima di status.
    if (
        context
        and str(context.get("formula_kind") or "").upper() == FORMULA_SCOPE_WEAVE
        and "{formula_status}" in formula_out
        and "{formula_source}" not in formula_out
    ):
        formula_out = formula_out.replace("{formula_status}", "{formula_source}{formula_status}")

    # Configurazione gruppi esclusivi (override opzionale da context)
    exclusive_groups_config = EXCLUSIVE_FORMAT_GROUPS
    if context and isinstance(context.get('exclusive_groups'), dict):
        exclusive_groups_config = context['exclusive_groups']

    # 5. RISOLUZIONE DEI PLACEHOLDER {espressione|FORMATO}
    def resolve_placeholder(match):
        expr = match.group(1).strip() # es. "forza + 1"
        formato = match.group(2)      # es. ":R" o "NAME"

        # A. Placeholder gruppi esclusivi:
        # - {formula_prefix}
        # - {exclusive:formula_prefix}
        if expr == 'formula_prefix':
            return build_exclusive_group_text(
                DEFAULT_EXCLUSIVE_FORMULA_GROUP, eval_context, exclusive_groups_config, object_context
            )
        if not formato and expr in exclusive_groups_config:
            return build_exclusive_group_text(expr, eval_context, exclusive_groups_config, object_context)
        if expr.startswith('exclusive:'):
            group_key = expr.split(':', 1)[1].strip()
            return build_exclusive_group_text(group_key, eval_context, exclusive_groups_config, object_context)

        # B. Caso Speciale: Recupero Oggetto per nome ({aura|NAME})
        if formato == 'NAME':
            if expr in object_context:
                return formatta_valore_avanzato(object_context[expr], 'NAME')
            # Se non trovo l'oggetto, provo a vedere se è una stringa nel contesto valutato
            if expr in eval_context:
                 return str(eval_context[expr])

        # C. Valutazione Matematica
        val_math = evaluate_expression(expr, eval_context)
        
        # Fallback: parser +/- semplice se eval fallisce o torna 0 su stringa non nulla
        if val_math == 0 and expr and expr not in eval_context:
             try:
                tokens = re.split(r'([+\-])', expr)
                total = 0; op = '+'
                for t in tokens:
                    t = t.strip()
                    if not t: continue
                    if t in ['+', '-']: op = t
                    else:
                        base = base_values.get(t, 0)
                        mods = mods_attivi.get(t, {'add': 0.0, 'mol': 1.0})
                        val = (base + mods['add']) * mods['mol']
                        if op == '+': total += val
                        elif op == '-': total -= val
                val_math = total
             except: pass

        # D. Formattazione Finale
        # Il livello deve essere esplicito in formula: evita che {livello|L}
        # diventi vuoto quando livello=1 per via del mapping legacy di L.
        if expr in ("livello", "liv") and formato == "L":
            try:
                return str(int(round(float(val_math))))
            except (TypeError, ValueError):
                return str(val_math)
        if formato in ("D", ":D") or (
            formato in ("L", ":L", "l") and is_damage_sum_expression(expr)
        ):
            return formatta_danno_formula(val_math)
        return formatta_valore_avanzato(val_math, formato)

    # Regex aggiornata: cerca {contenuto} con opzionale |formato
    pattern_placeholder = re.compile(r'\{([^}|]+)(?:\|([^}]+))?\}')

    # Gestione Blocchi Condizionali {if ...}...{endif}
    def replace_conditional_block(match):
        if evaluate_expression(match.group(1), eval_context): return match.group(2)
        return ""
    
    testo_completo = testo_out + testo_metatalenti
    # sezione aggiunta come prova
    if context:
        if context.get('elemento'):
            elem_obj = context['elemento']
            repl = (
                context.get("elemento_display_override")
                or getattr(elem_obj, 'dichiarazione', None)
                or (elem_obj.mattone.dichiarazione if hasattr(elem_obj, 'mattone') else elem_obj.nome)
            )
            testo_completo = testo_completo.replace("{elem}", repl)
            formula_out = formula_out.replace("{elem}", repl)
        
        rango_val = base_values.get('rango')
        if rango_val is None and statistiche_base:
             r_obj = next((x for x in statistiche_base if getattr(x.statistica, 'nome', '').lower() == "rango"), None)
             if r_obj: rango_val = r_obj.valore_base
        if rango_val is not None:
             r_txt = get_testo_rango(rango_val)
             testo_completo = testo_completo.replace("{rango}", r_txt)
             formula_out = formula_out.replace("{rango}", r_txt)

        entity_name = str(context.get("entity_name") or "").strip()
        if entity_name:
            testo_completo = testo_completo.replace("{entity_name}", entity_name)
            formula_out = formula_out.replace("{entity_name}", entity_name)
    # fine sezione aggiunte
    
    # Esegue le sostituzioni
    pattern_if = re.compile(r'\{if\s+(.+?)\}(.*?)\{endif\}', re.DOTALL | re.IGNORECASE)
    
    testo_finale = pattern_if.sub(replace_conditional_block, testo_completo)
    testo_finale = pattern_placeholder.sub(resolve_placeholder, testo_finale)
    
    formula_finale = pattern_if.sub(replace_conditional_block, formula_out)
    formula_finale = pattern_placeholder.sub(resolve_placeholder, formula_finale)

    if (
        formula_out
        and "{formula_source}" in formula_out
        and not str(formula_finale or "").strip()
        and not eval_context.get("__formula_source_suppressed__")
        and _implicit_formula_source_allowed(eval_context)
    ):
        fallback = infer_implicit_source_paren(eval_context)
        if fallback:
            formula_finale = f"{fallback} "

    # Costruzione Output HTML
    parts = []
    if testo_finale: parts.append(testo_finale)
    if formula_finale:
        if testo_finale: parts.append("<br/><hr style='margin:5px 0; border:0; border-top:1px dashed #ccc;'/>")
        parts.append(f"<strong>Formula:</strong> {formula_finale}")
        
    return "".join(parts)


def personaggio_da_inventario(inventario):
    """Personaggio collegato a un Inventario (riga MTI), oppure None."""
    if inventario is None:
        return None
    if isinstance(inventario, Personaggio):
        return inventario
    try:
        return inventario.personaggio
    except Personaggio.DoesNotExist:
        return None


def proprietario_effettivo_oggetto(oggetto):
    """
    Chi paga e subisce i modificatori dell'oggetto.
    Le mod montate non hanno inventario proprio: si risale all'host.
    """
    pg = personaggio_da_inventario(getattr(oggetto, "inventario_corrente", None))
    if pg is not None:
        return pg
    host = getattr(oggetto, "ospitato_su", None)
    if host is None:
        return None
    return personaggio_da_inventario(getattr(host, "inventario_corrente", None))


def calcola_cariche_massime_da_infusione(infusione, personaggio=None):
    """
    Tetto cariche da statistica_cariche dell'infusione:
    valore base (InfusioneStatisticaBase o default catalogo) + modificatori PG se presente.
    Allineato a GestioneOggettiService.crea_oggetto_da_infusione e get_cariche_massime.
    """
    if not infusione or not infusione.statistica_cariche:
        return 0
    stat_def = infusione.statistica_cariche
    stat_base_link = infusione.infusionestatisticabase_set.filter(statistica=stat_def).first()
    valore_base = stat_base_link.valore_base if stat_base_link else stat_def.valore_base_predefinito
    if personaggio:
        chiave = statistica_chiave_modificatore(stat_def)
        mods = personaggio.modificatori_calcolati.get(chiave, {'add': 0.0, 'mol': 1.0}) if chiave else {'add': 0.0, 'mol': 1.0}
        return max(0, int(round((valore_base + mods['add']) * mods['mol'])))
    return valore_base


def genera_html_cariche(item, personaggio=None):
    """Genera il blocco HTML per le cariche di Infusioni e Oggetti."""
    source = None
    if isinstance(item, Infusione):
        source = item
    elif isinstance(item, Oggetto) and item.infusione_generatrice:
        source = item.infusione_generatrice
    
    # Se non c'è una fonte o non è configurata la statistica cariche, non mostrare nulla
    if not source or not source.statistica_cariche:
        return ""

    # 1. Calcolo Cariche Totali
    stat = source.statistica_cariche
    valore_totale = calcola_cariche_massime_da_infusione(source, personaggio)
    
    # 2. Formattazione Durata (da secondi a testo)
    durata_str = ""
    if source.durata_attivazione > 0:
        sec = source.durata_attivazione
        h = sec // 3600
        m = (sec % 3600) // 60
        s = sec % 60
        parts = []
        if h: parts.append(f"{h}h")
        if m: parts.append(f"{m}m")
        if s: parts.append(f"{s}s")
        durata_str = " ".join(parts)

    # 3. Costruzione HTML
    # Stile inline per garantire la visualizzazione ovunque (Admin & Frontend).
    # Header in una sola riga ("Totale <stat>: N") per restare leggibile anche dopo
    # sanitize CSS del frontend (justify-content non è nella allowlist).
    box_style = "margin-top: 12px; padding: 8px 12px; border: 1px solid rgba(255,255,255,0.2); background-color: rgba(0,0,0,0.2); border-radius: 6px; font-size: 0.9em; line-height: 1.4;"
    header_style = "color: #ffd700; font-weight: bold; border-bottom: 1px solid rgba(255,255,255,0.1); margin-bottom: 6px; padding-bottom: 4px;"
    row_style = "margin-bottom: 2px;"
    label_style = "color: #aaa; margin-right: 5px;"

    html = f"<div style='{box_style}'>"
    html += f"<div style='{header_style}'>Totale {stat.nome}: {valore_totale}</div>"
    
    if source.metodo_ricarica:
        html += f"<div style='{row_style}'><span style='{label_style}'>Ricarica:</span> {source.metodo_ricarica}</div>"
    
    details = []
    if source.costo_ricarica_crediti > 0:
        details.append(f"<span style='{label_style}'>Costo:</span> {source.costo_ricarica_crediti} CR")
    
    if durata_str:
        details.append(f"<span style='{label_style}'>Durata:</span> {durata_str}")
        
    if details:
        html += f"<div style='{row_style}'>{' &nbsp;|&nbsp; '.join(details)}</div>"

    costi_rows = []
    if isinstance(source, Infusione):
        costi_rows = list(source.costi_attivazione.select_related('statistica').all())
    if costi_rows:
        costi_txt = ', '.join(f"-{row.costo} {row.statistica.sigla}" for row in costi_rows)
        html += f"<div style='{row_style}'><span style='{label_style}'>Costi attivazione:</span> {costi_txt}</div>"

    html += "</div>"
    return html


def _ids_caratteristiche_per_montaggio(item):
    """ID caratteristiche (mattoni) usati per le regole ClasseOggetto su Mod/Materia."""
    if isinstance(item, Infusione):
        return list(item.componenti.values_list('caratteristica_id', flat=True))
    if isinstance(item, Oggetto):
        ids = list(item.componenti.values_list('caratteristica_id', flat=True))
        if not ids and item.infusione_generatrice_id:
            ids = list(
                item.infusione_generatrice.componenti.values_list('caratteristica_id', flat=True)
            )
        return ids
    return []


def _tipo_logico_montaggio(item):
    """
    Restituisce 'mod', 'materia' o None.
    Allineato a GestioneOggettiService.verifica_compatibilita_hardware /
    crea_oggetto_da_infusione (ATE → tecnologico).
    """
    if isinstance(item, Oggetto):
        if item.tipo_oggetto == TIPO_OGGETTO_MATERIA:
            return 'materia'
        if item.tipo_oggetto == TIPO_OGGETTO_MOD:
            return 'mod'
        if item.tipo_oggetto == TIPO_OGGETTO_POTENZIAMENTO:
            return 'mod' if item.is_tecnologico else 'materia'
        return None

    if isinstance(item, Infusione):
        if getattr(item, 'tipo_risultato', None) != SCELTA_RISULTATO_POTENZIAMENTO:
            return None
        aura = item.aura_infusione if item.aura_infusione_id else item.aura_richiesta
        if aura and getattr(aura, 'sigla', None) == 'ATE':
            return 'mod'
        return 'materia'

    return None


def classi_oggetto_compatibili_montaggio(item):
    """
    Classi Oggetto su cui Mod/Materia può essere montata, secondo le whitelist
    di ClasseOggetto (mattoni_materia_permessi / limitazioni_mod).
    Tutte le caratteristiche del componente devono essere ammesse (intersezione).
    """
    tipo = _tipo_logico_montaggio(item)
    if not tipo:
        return []
    caratt_ids = [cid for cid in _ids_caratteristiche_per_montaggio(item) if cid]
    if not caratt_ids:
        return []

    # Import lazy: ClasseOggetto è definito più sotto nello stesso modulo.
    qs = ClasseOggetto.objects.all()
    if tipo == 'materia':
        for cid in caratt_ids:
            qs = qs.filter(mattoni_materia_permessi=cid)
    else:
        for cid in caratt_ids:
            qs = qs.filter(limitazioni_mod=cid)
    return list(qs.order_by('nome').values_list('nome', flat=True))


def genera_html_montaggio_classi_oggetto(item):
    """
    Blocco HTML: tipi di oggetto (Classi Oggetto) su cui Mod/Materia è montabile.
    Vuoto se non applicabile o nessuna classe compatibile.
    """
    nomi = classi_oggetto_compatibili_montaggio(item)
    if not nomi:
        return ""

    box_style = (
        "margin-top: 12px; padding: 8px 12px; border: 1px solid rgba(255,255,255,0.2); "
        "background-color: rgba(0,0,0,0.2); border-radius: 6px; font-size: 0.9em; line-height: 1.4;"
    )
    header_style = (
        "color: #ffd700; font-weight: bold; border-bottom: 1px solid rgba(255,255,255,0.1); "
        "margin-bottom: 6px; padding-bottom: 4px;"
    )
    nomi_esc = ", ".join(nomi)
    return (
        f"<div style='{box_style}'>"
        f"<div style='{header_style}'>Montabile su:</div>"
        f"<div>{nomi_esc}</div>"
        f"</div>"
    )


def formatta_html_costi_attivazione_tessitura(tessitura):
    """Blocco HTML costi attivazione per anteprima tessiture."""
    rows = list(tessitura.costi_attivazione.select_related('statistica').all())
    if not rows:
        return ""
    box_style = (
        "margin-top: 8px; padding: 6px 10px; border: 1px solid rgba(255,255,255,0.15); "
        "background-color: rgba(0,0,0,0.15); border-radius: 6px; font-size: 0.85em;"
    )
    costi_txt = ', '.join(f"-{row.costo} {row.statistica.sigla}" for row in rows)
    return f"<div style='{box_style}'><strong>Costi attivazione:</strong> {costi_txt}</div>"


# --- TIPI --- 
CARATTERISTICA = "CA"
STATISTICA = "ST"
ELEMENTO = "EL"
AURA = "AU"
CONDIZIONE = "CO"
CULTO = "CU"
VIA = "VI"
ARTE = "AR"
ARCHETIPO = "AT"
MATTONE = "MA"
CASTONE = "CS"
NODO = "ND"
KATA = "KA"

punteggi_tipo = [
    (CARATTERISTICA, 'Caratteristica'), 
    (STATISTICA, 'Statistica'), 
    (ELEMENTO, 'Elemento'), (AURA, 'Aura'), 
    (CONDIZIONE, 'Condizione'), 
    (CULTO, 'Culto'), 
    (VIA, 'Via'), 
    (ARTE, 'Arte'), 
    (ARCHETIPO, 'Archetipo'),
    (MATTONE, 'Mattone'),
    (CASTONE, 'Castone'),
    (NODO, 'Nodo'),
    (KATA, 'Kata')
]
    
T_GENERALI = "G0";
TIER_1 = "T1"; 
TIER_2 = "T2"; 
TIER_3 = "T3"; 
TIER_4 = "T4"
tabelle_tipo = [(T_GENERALI, 'Tabelle Generali'), (TIER_1, 'Tier 1'), (TIER_2, 'Tier 2'), (TIER_3, 'Tier 3'), (TIER_4, 'Tier 4')]
MODIFICATORE_ADDITIVO = 'ADD'; MODIFICATORE_MOLTIPLICATIVO = 'MOL'
MODIFICATORE_CHOICES = [(MODIFICATORE_ADDITIVO, 'Additivo (+N)'), (MODIFICATORE_MOLTIPLICATIVO, 'Moltiplicativo (xN)')]


def stat_modificatore_valore_field(**kwargs):
    """Valore ADD/MOL su pivot statistiche (supporta decimali, es. MOL 0.5)."""
    defaults = {
        'max_digits': 7,
        'decimal_places': 2,
        'default': 0,
        'help_text': 'Valore additivo (+N) o moltiplicativo (xN, es. 0.5 per -50%).',
    }
    defaults.update(kwargs)
    return models.DecimalField(**defaults)


DISPLAY_SIZE_CHOICES = [
    ("badge", "Badge"),
    ("xs", "Extra Small"),
    ("s", "Small"),
    ("m", "Medium"),
    ("l", "Large"),
    ("xl", "Extra Large"),
]

# --- Risorse statistiche (pool consumabile: es. Fortuna FRT) ---
RISORSA_DURATA_ORA_1 = 'O1H'
RISORSA_DURATA_GIORNO = 'DAY'
RISORSA_DURATA_EVENTO = 'EVT'
RISORSA_DURATA_CHOICES = [
    (RISORSA_DURATA_ORA_1, '1 ora'),
    (RISORSA_DURATA_GIORNO, 'Fino a fine giornata (locale)'),
    (RISORSA_DURATA_EVENTO, 'Evento in corso'),
]
RISORSA_MOV_CONSUMO = 'CON'
RISORSA_MOV_RECUPERO = 'REC'
RISORSA_MOV_STAFF = 'STF'
RISORSA_MOV_SISTEMA = 'SYS'
RISORSA_MOV_CHOICES = [
    (RISORSA_MOV_CONSUMO, 'Consumo'),
    (RISORSA_MOV_RECUPERO, 'Recupero'),
    (RISORSA_MOV_STAFF, 'Staff'),
    (RISORSA_MOV_SISTEMA, 'Sistema'),
]
META_NESSUN_EFFETTO = 'NE'; META_VALORE_PUNTEGGIO = 'VP'; META_SOLO_TESTO = 'TX'; META_LIVELLO_INFERIORE = 'LV'
METATALENTO_CHOICES = [(META_NESSUN_EFFETTO, 'Nessun Effetto'), (META_VALORE_PUNTEGGIO, 'Valore per Punteggio'), (META_SOLO_TESTO, 'Solo Testo Addizionale'), (META_LIVELLO_INFERIORE, 'Solo abilità con livello pari o inferiore')]

FEATURE_ABILITA = "abilita"
FEATURE_TESSITURE = "tessiture"
FEATURE_INFUSIONI = "infusioni"
FEATURE_OGGETTI_BASE = "oggetti_base"
FEATURE_CERIMONIALI = "cerimoniali"
FEATURE_SOCIAL = "social"
FEATURE_NEGOZI_MERCANTE = "negozi_mercante"
FEATURE_CARTE_COLLEZIONABILI = "carte_collezionabili"

FEATURE_KEY_CHOICES = [
    (FEATURE_ABILITA, "Abilita"),
    (FEATURE_TESSITURE, "Tessiture"),
    (FEATURE_INFUSIONI, "Infusioni"),
    (FEATURE_OGGETTI_BASE, "Oggetti Base"),
    (FEATURE_CERIMONIALI, "Cerimoniali"),
    (FEATURE_SOCIAL, "Social"),
    (FEATURE_NEGOZI_MERCANTE, "Negozi mercante"),
    (FEATURE_CARTE_COLLEZIONABILI, "Carte collezionabili"),
]

FEATURE_MODE_SHARED = "SHARED"
FEATURE_MODE_EXCLUSIVE = "EXCLUSIVE"
FEATURE_MODE_CHOICES = [
    (FEATURE_MODE_SHARED, "Condivisa con Kor35"),
    (FEATURE_MODE_EXCLUSIVE, "Esclusiva campagna"),
]

CAMPAGNA_ROLE_PLAYER = "PLAYER"
CAMPAGNA_ROLE_REDACTOR = "REDACTOR"
CAMPAGNA_ROLE_HELPER = "HELPER"
CAMPAGNA_ROLE_STAFFER = "STAFFER"
CAMPAGNA_ROLE_MASTER = "MASTER"
CAMPAGNA_ROLE_HEAD_MASTER = "HEAD_MASTER"
CAMPAGNA_ROLE_CHOICES = [
    (CAMPAGNA_ROLE_PLAYER, "Giocatore"),
    (CAMPAGNA_ROLE_REDACTOR, "Redactor"),
    (CAMPAGNA_ROLE_HELPER, "Aiuto staff"),
    (CAMPAGNA_ROLE_STAFFER, "Staffer"),
    (CAMPAGNA_ROLE_MASTER, "Master"),
    (CAMPAGNA_ROLE_HEAD_MASTER, "Head Master"),
]
# Utenti a cui si possono assegnare i compiti del calendario operativo.
CAMPAGNA_ROLES_COMPITO = (
    CAMPAGNA_ROLE_HELPER,
    CAMPAGNA_ROLE_STAFFER,
    CAMPAGNA_ROLE_MASTER,
    CAMPAGNA_ROLE_HEAD_MASTER,
)


def get_default_campagna_id():
    """Id campagna default (slug=kor35).

    Solo SQL grezzo: usabile come default di AddField durante migrate.
    Il modello Campagna live può avere colonne (es. moduli_accesso da 0250)
    assenti nello schema storico (0150); un ORM get_or_create abortirebbe
    la transaction di migrate.
    """
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT id FROM personaggi_campagna WHERE slug = %s LIMIT 1",
            ["kor35"],
        )
        row = cursor.fetchone()
        if row:
            return row[0]

        new_id = uuid.uuid4()
        sync_id = uuid.uuid4()
        cursor.execute(
            """
            INSERT INTO personaggi_campagna
                (id, sync_id, slug, nome, descrizione, is_default, is_base, attiva, created_at, updated_at)
            VALUES
                (%s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
            ON CONFLICT (slug) DO NOTHING
            RETURNING id
            """,
            [new_id, sync_id, "kor35", "Kor35", "", True, True, True],
        )
        inserted = cursor.fetchone()
        if inserted:
            return inserted[0]
        cursor.execute(
            "SELECT id FROM personaggi_campagna WHERE slug = %s LIMIT 1",
            ["kor35"],
        )
        return cursor.fetchone()[0]

class A_modello(SyncableModel, models.Model):
    id = models.AutoField("Codice Identificativo", primary_key=True)
    class Meta: abstract = True
        
class A_vista(SyncableModel, models.Model):
    id = models.AutoField(primary_key=True)
    data_creazione = models.DateTimeField(auto_now_add=True)
    nome = models.CharField(max_length=100)
    testo = models.TextField(blank=True, null=True)
    def __str__(self): return f"{self.nome} ({self.id})"
    class Meta: ordering = ['-data_creazione']; verbose_name = "Elemento dell'Oggetto"; verbose_name_plural = "Elementi dell'Oggetto"

class CondizioneStatisticaMixin(SyncableModel, models.Model):
    usa_limitazione_aura = models.BooleanField("Usa Limitazione Aura", default=False)
    limit_a_aure = models.ManyToManyField('Punteggio', blank=True, limit_choices_to={'tipo': AURA}, related_name="%(class)s_limit_aure", verbose_name="Aure consentite")
    usa_limitazione_elemento = models.BooleanField("Usa Limitazione Elemento", default=False)
    limit_a_elementi = models.ManyToManyField('Punteggio', blank=True, limit_choices_to={'tipo': ELEMENTO}, related_name="%(class)s_limit_elementi", verbose_name="Elementi consentiti")
    usa_condizione_text = models.BooleanField("Usa Condizione Testuale", default=False)
    condizione_text = models.CharField("Condizione", max_length=255, blank=True, null=True, help_text="Es. caratt>6")
    solo_oggetto_ospitante = models.BooleanField(
        "Solo oggetto ospitante",
        default=False,
        help_text="Se attivo, il modificatore vale solo per le formule dell'oggetto su cui è montato "
                  "(o dell'oggetto stesso), non per le statistiche generali del personaggio.",
    )
    class Meta: abstract = True


class Campagna(SyncableModel, models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField(max_length=64, unique=True, db_index=True)
    nome = models.CharField(max_length=120, unique=True)
    descrizione = models.TextField(blank=True, default="")
    is_default = models.BooleanField(default=False, db_index=True)
    is_base = models.BooleanField(default=False, db_index=True)
    attiva = models.BooleanField(default=True, db_index=True)
    moduli_accesso = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Accesso moduli campagna: mappa chiave→OFF|TEST|OPEN "
            "(tasks, pilotaggio, carte, scommesse, social, negozi, …). "
            "Chiavi assenti usano i default del registry; «carte» senza override "
            "legge ConfigurazioneCarteCollezionabili."
        ),
    )
    economia_config = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Config economia duale (conto deposito): frazione_trasferimento_stipendio, "
            "fattore_valore_deposito, categorie_spesa_deposito. Chiavi assenti → default codice."
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "nome"]
        verbose_name = "Campagna"
        verbose_name_plural = "Campagne"

    def __str__(self):
        return self.nome


class CampagnaUtente(SyncableModel, models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campagna = models.ForeignKey("Campagna", on_delete=models.CASCADE, related_name="membri", db_index=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="campagne_associazioni", db_index=True)
    ruolo = models.CharField(max_length=16, choices=CAMPAGNA_ROLE_CHOICES, default=CAMPAGNA_ROLE_PLAYER, db_index=True)
    attivo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("campagna", "user")]
        indexes = [
            models.Index(fields=["campagna", "user"]),
            models.Index(fields=["user", "ruolo"]),
            models.Index(fields=["campagna", "ruolo"]),
        ]
        verbose_name = "Assegnazione Utente Campagna"
        verbose_name_plural = "Assegnazioni Utente Campagna"

    def __str__(self):
        return f"{self.user.username} -> {self.campagna.nome} ({self.ruolo})"


class CampagnaFeaturePolicy(SyncableModel, models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campagna = models.ForeignKey("Campagna", on_delete=models.CASCADE, related_name="feature_policies", db_index=True)
    feature_key = models.CharField(max_length=32, choices=FEATURE_KEY_CHOICES, db_index=True)
    mode = models.CharField(max_length=16, choices=FEATURE_MODE_CHOICES, default=FEATURE_MODE_SHARED, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("campagna", "feature_key")]
        indexes = [
            models.Index(fields=["campagna", "feature_key"]),
            models.Index(fields=["campagna", "mode"]),
        ]
        verbose_name = "Policy Feature Campagna"
        verbose_name_plural = "Policy Feature Campagna"

    def __str__(self):
        return f"{self.campagna.nome} - {self.feature_key}: {self.mode}"


NOTIFICA_CATEGORIE = ("messaggi", "in_game", "chiamate", "compiti", "social", "staff")
NOTIFICA_CANALI = ("webpush", "telegram", "email")
NOTIFICA_CATEGORIA_LABELS = {
    "messaggi": "Messaggi (privati e di gruppo)",
    "in_game": "Avvisi in-game (broadcast, timer)",
    "chiamate": "Chiamate vocali",
    "compiti": "Compiti off-game (scadenze)",
    "social": "InstaFame (citazioni)",
    "staff": "Messaggi staff",
}


def _default_notifica_canali():
    return {
        "webpush": {key: True for key in NOTIFICA_CATEGORIE},
        "telegram": {key: False for key in NOTIFICA_CATEGORIE},
        "email": {key: False for key in NOTIFICA_CATEGORIE},
    }


class NotificaPreferenze(SyncableModel, models.Model):
    """Preferenze canale/categoria per le notifiche dell'utente (web push, Telegram, email)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="notifica_preferenze",
    )
    canali = models.JSONField(default=_default_notifica_canali, blank=True)
    telegram_chat_id = models.CharField(max_length=32, blank=True, default="", db_index=True)
    telegram_username = models.CharField(max_length=64, blank=True, default="")
    telegram_link_code = models.CharField(max_length=16, blank=True, default="", db_index=True)
    telegram_link_expires = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Preferenze notifiche"
        verbose_name_plural = "Preferenze notifiche"

    def __str__(self):
        return f"Notifiche {self.user_id}"

    def normalized_canali(self):
        defaults = _default_notifica_canali()
        raw = self.canali if isinstance(self.canali, dict) else {}
        out = {}
        for canale in NOTIFICA_CANALI:
            src = raw.get(canale) if isinstance(raw.get(canale), dict) else {}
            out[canale] = {
                cat: bool(src[cat]) if cat in src else defaults[canale][cat]
                for cat in NOTIFICA_CATEGORIE
            }
        return out

    def is_enabled(self, canale, categoria) -> bool:
        if canale not in NOTIFICA_CANALI or categoria not in NOTIFICA_CATEGORIE:
            return False
        return bool(self.normalized_canali().get(canale, {}).get(categoria))

    def set_canale(self, canale, categoria, enabled: bool):
        data = self.normalized_canali()
        if canale not in data or categoria not in data[canale]:
            return
        data[canale][categoria] = bool(enabled)
        self.canali = data


class FcmDeviceToken(models.Model):
    """
    Token FCM per la shell Android Capacitor.

    Non è SyncableModel: i token sono legati al nodo a cui l'app parla
    (master in quotidiano; edge solo se la WebView punta all'edge).
    FCM richiede Internet verso Google — in bosco offline restano WS/in-app.
    Preferenze canale: riusa la chiave `webpush` (stesso intent utente).
    """

    PLATFORM_ANDROID = "android"
    PLATFORM_IOS = "ios"
    PLATFORM_CHOICES = (
        (PLATFORM_ANDROID, "Android"),
        (PLATFORM_IOS, "iOS"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="fcm_device_tokens",
    )
    token = models.CharField(max_length=512, unique=True)
    platform = models.CharField(
        max_length=16,
        choices=PLATFORM_CHOICES,
        default=PLATFORM_ANDROID,
    )
    app_id = models.CharField(max_length=128, blank=True, default="")
    user_agent = models.CharField(max_length=256, blank=True, default="")
    last_seen_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Token FCM dispositivo"
        verbose_name_plural = "Token FCM dispositivi"
        indexes = [
            models.Index(fields=["user", "is_active"]),
        ]

    def __str__(self):
        return f"FCM {self.platform} user={self.user_id}"


class Tabella(A_modello):
    nome = models.CharField(max_length=90)
    descrizione = models.TextField(null=True, blank=True)
    class Meta: verbose_name = "Tabella"; verbose_name_plural = "Tabelle"
    def __str__(self): return self.nome

class Tier(Tabella):
    tipo = models.CharField(choices=tabelle_tipo, max_length=2)
    foto = models.ImageField(upload_to='tiers/', null=True, blank=True)
    caratteristiche_visibili = models.ManyToManyField(
        "Punteggio",
        blank=True,
        related_name="tiers_caratteristiche",
        limit_choices_to={"tipo": CARATTERISTICA},
        help_text="Caratteristiche associate al Tier per visualizzazione/filtri.",
    )
    class Meta: verbose_name = "Tier"; verbose_name_plural = "Tiers"

    def clean(self):
        """
        Vincoli soft sulle caratteristiche in base al tipo:
        - T1/T2: massimo 1
        - T3: massimo 2
        - T4: massimo 4
        """
        super().clean()
        if not self.pk:
            return
        count = self.caratteristiche_visibili.count()
        if self.tipo in (TIER_1, TIER_2) and count > 1:
            raise ValidationError("I Tier 1/2 possono avere al massimo 1 caratteristica associata.")
        if self.tipo == TIER_3 and count > 2:
            raise ValidationError("I Tier 3 possono avere al massimo 2 caratteristiche associate.")
        if self.tipo == TIER_4 and count > 4:
            raise ValidationError("I Tier 4 possono avere al massimo 4 caratteristiche associate.")


class TipoCarriera(SyncableModel, models.Model):
    """Tipologia dinamica di carriera (KORP, Professione, …)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    codice = models.SlugField(max_length=40, unique=True)
    nome = models.CharField(max_length=120)
    ordine = models.PositiveIntegerField(default=0)
    attivo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Tipo Carriera"
        verbose_name_plural = "Tipi Carriera"
        ordering = ["ordine", "nome"]

    def __str__(self):
        return self.nome


class Carriera(Tier):
    tipo_carriera = models.ForeignKey(
        TipoCarriera,
        on_delete=models.PROTECT,
        related_name="carriere",
    )
    tiers_sblocco = models.ManyToManyField(
        Tier,
        through="CarrieraTierSblocco",
        related_name="carriere_che_sbloccano",
        blank=True,
        help_text="Tier di abilità acquistabili dai membri di questa carriera/KORP.",
    )
    bonus_crediti_evento = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name="Bonus crediti evento",
        help_text="Bonus crediti assegnato a ogni evento iniziato ai membri attivi di questa carriera/KORP.",
    )
    fattore_task_crediti = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("1.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        verbose_name="Fattore task Crediti (KORP)",
        help_text=(
            "Moltiplicatore dei Crediti delle task di questa KORP "
            "per i membri attivi (es. 2.00 = doppi). Rilevante se tipo = korp."
        ),
    )
    fattore_task_prestigio = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("1.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        verbose_name="Fattore task Prestigio (KORP)",
        help_text=(
            "Moltiplicatore del Prestigio delle task di questa KORP per i membri attivi, "
            "indipendente dal fattore Crediti (0.00 = la KORP non dà Prestigio). "
            "Rilevante se tipo = korp."
        ),
    )
    sottoscrive_contratti = models.BooleanField(
        default=False,
        verbose_name="Sottoscrive contratti",
        help_text="Se attivo, i membri possono proporre i modelli di contratto di questa Korp.",
    )
    slot_contratto_base = models.IntegerField(
        default=3,
        verbose_name="Slot contratto di base",
        help_text="Slot del proponente all'ingresso, prima del bonus carica e della statistica SCT. Vale solo se la Korp sottoscrive.",
    )
    abilita = models.ManyToManyField(
        "Abilita",
        through="CarrieraAbilita",
        related_name="carriere_collegate",
        blank=True,
    )

    class Meta:
        verbose_name = "Carriera"
        verbose_name_plural = "Carriere"

    def save(self, *args, **kwargs):
        if not self.tipo_carriera_id:
            raise ValidationError("tipo_carriera è obbligatorio per Carriera.")
        super().save(*args, **kwargs)


class KorpManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(tipo_carriera__codice="korp")


class Korp(Carriera):
    """Proxy: le KORP sono Carriere con tipo_carriera.codice = korp (stessi PK tier)."""

    objects = KorpManager()

    class Meta:
        proxy = True
        verbose_name = "KORP"
        verbose_name_plural = "KORPS"

    def save(self, *args, **kwargs):
        if not self.tipo_carriera_id:
            self.tipo_carriera = TipoCarriera.objects.get(codice="korp")
        super().save(*args, **kwargs)


class CarrieraTierSblocco(A_modello):
    carriera = models.ForeignKey(Carriera, on_delete=models.CASCADE, related_name="tier_sblocco_links")
    tier = models.ForeignKey(Tier, on_delete=models.CASCADE, related_name="carriera_sblocco_links")

    class Meta:
        verbose_name = "Carriera – tier sblocco"
        verbose_name_plural = "Carriere – tier sblocco"
        unique_together = ("carriera", "tier")

    def clean(self):
        if self.carriera_id and self.tier_id and self.carriera_id == self.tier_id:
            raise ValidationError("Una carriera non può sbloccare se stessa come tier.")

    def __str__(self):
        return f"{self.carriera.nome} → {self.tier.nome}"


class SegnoZodiacale(Tier):
    numero = models.PositiveSmallIntegerField(unique=True)
    testo_pubblico = models.TextField(blank=True, null=True)
    testo_privato = models.TextField(blank=True, null=True)

    class Meta:
        verbose_name = "Segno Zodiacale"
        verbose_name_plural = "Segni Zodiacali"
        ordering = ["numero", "nome"]


class Carica(A_modello):
    carriere = models.ManyToManyField(
        Carriera,
        related_name="cariche",
        blank=True,
        help_text="Dipartimenti (carriere/KORP) in cui esiste questa carica militare.",
    )
    nome = models.CharField(max_length=120)
    bonus_stipendio_evento = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    bonus_crediti_evento = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text="Bonus crediti evento assegnato ai membri con questa carica.",
    )
    bonus_slot_contratto = models.IntegerField(
        default=0,
        verbose_name="Bonus slot di contratto",
        help_text="Si somma agli slot di base della Korp. 0 sul grado d'ingresso: nessun +1 automatico. Può essere negativo.",
    )
    ordine = models.PositiveIntegerField(default=0)
    attiva = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Carica"
        verbose_name_plural = "Cariche"
        ordering = ["nome", "ordine", "id"]

    def __str__(self):
        dept = list(self.carriere.values_list("nome", flat=True)[:4])
        if dept:
            extra = "…" if self.carriere.count() > 4 else ""
            return f"{self.nome} ({', '.join(dept)}{extra})"
        return self.nome

    def applies_to_carriera(self, carriera_id) -> bool:
        if not carriera_id:
            return False
        return self.carriere.filter(pk=carriera_id).exists()


class PersonaggioCarrieraMembership(A_modello):
    personaggio = models.ForeignKey(
        "Personaggio",
        on_delete=models.CASCADE,
        related_name="carriere_membership",
    )
    carriera = models.ForeignKey(Carriera, on_delete=models.PROTECT, related_name="membership")
    tipo_carriera = models.ForeignKey(
        TipoCarriera,
        on_delete=models.PROTECT,
        related_name="membership",
    )
    carica = models.ForeignKey(Carica, on_delete=models.SET_NULL, null=True, blank=True, related_name="membership")
    visibile_social = models.BooleanField(
        default=True,
        help_text="Se attivo, la carica compare nel profilo social InstaFame del personaggio.",
    )
    data_da = models.DateTimeField(default=timezone.now)
    data_a = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Membership Carriera"
        verbose_name_plural = "Membership Carriere"
        ordering = ["-data_da", "-id"]

    def clean(self):
        if self.carica_id and self.carriera_id and not self.carica.applies_to_carriera(self.carriera_id):
            raise ValidationError("La carica selezionata non è valida per la carriera indicata.")
        if self.carriera_id and self.tipo_carriera_id:
            if self.carriera.tipo_carriera_id != self.tipo_carriera_id:
                raise ValidationError("Il tipo carriera non coincide con quello della carriera selezionata.")

    def save(self, *args, **kwargs):
        if self.carriera_id and not self.tipo_carriera_id:
            self.tipo_carriera_id = self.carriera.tipo_carriera_id
        super().save(*args, **kwargs)
        from personaggi.carriere_abilita_default import sync_abilita_default_carriere_for_personaggio
        from personaggi.chat_carriera import sync_chat_gruppo_carriera

        sync_abilita_default_carriere_for_personaggio(self.personaggio_id)
        if self.carriera_id:
            sync_chat_gruppo_carriera(self.carriera)

    def delete(self, *args, **kwargs):
        personaggio_id = self.personaggio_id
        carriera = self.carriera if self.carriera_id else None
        super().delete(*args, **kwargs)
        from personaggi.carriere_abilita_default import sync_abilita_default_carriere_for_personaggio
        from personaggi.chat_carriera import sync_chat_gruppo_carriera

        sync_abilita_default_carriere_for_personaggio(personaggio_id)
        if carriera is not None:
            sync_chat_gruppo_carriera(carriera)

    def __str__(self):
        return f"{self.personaggio.nome} -> {self.carriera.nome}"


def get_active_korp_membership(personaggio):
    """Membership KORP attiva (data_a nulla), se presente."""
    return (
        PersonaggioCarrieraMembership.objects.filter(
            personaggio=personaggio,
            data_a__isnull=True,
            tipo_carriera__codice="korp",
        )
        .select_related("carriera", "carica", "tipo_carriera")
        .order_by("-data_da", "-id")
        .first()
    )


def get_active_korp(personaggio):
    """KORP attiva del personaggio (proxy), o None."""
    m = get_active_korp_membership(personaggio)
    return m.carriera if m else None


def get_active_korp_ids(personaggio):
    """Id di tutte le KORP con membership attiva (data_a nulla) per il personaggio."""
    if not personaggio:
        return []
    return list(
        PersonaggioCarrieraMembership.objects.filter(
            personaggio=personaggio,
            data_a__isnull=True,
            tipo_carriera__codice="korp",
        )
        .values_list("carriera_id", flat=True)
        .distinct()
    )


class Punteggio(Tabella):
    sigla = models.CharField(max_length=3, unique=True)
    tipo = models.CharField(choices=punteggi_tipo, max_length=2)
    colore = ColorField(default='#1976D2')
    icona = CustomIconField(blank=True)
    icona_nome_originale = models.CharField(max_length=255, blank=True, null=True)
    ordine = models.IntegerField(default=0)
    is_mattone = models.BooleanField(default=False)
    is_soprannaturale = models.BooleanField(default=False)
    is_generica = models.BooleanField(default=False)
    permette_infusioni = models.BooleanField(default=False)
    permette_tessiture = models.BooleanField(default=False)
    # NUOVI FLAG: Cosa può produrre questa Aura? DA RIMUOVERE QUANDO FUNZIONA TUTTO
    # produce_mod = models.BooleanField(default=False, verbose_name="Produce MOD (Oggetti)")
    # produce_materia = models.BooleanField(default=False, verbose_name="Produce MATERIA (Oggetti)")
    # produce_innesti = models.BooleanField(default=False, verbose_name="Produce INNESTI (Corpo)")
    # produce_mutazioni = models.BooleanField(default=False, verbose_name="Produce MUTAZIONI (Corpo)")
    # NUOVA LOGICA:
    produce_aumenti = models.BooleanField(default=False, verbose_name="Produce Aumenti (Innesti/Mutazioni)")
    produce_potenziamenti = models.BooleanField(default=False, verbose_name="Produce Potenziamenti (Mod/Materia)")
    # Nomi personalizzati per la generazione oggetti
    # Es: "Innesto" per Tecnologico, "Mutazione" per Innato
    nome_tipo_aumento = models.CharField(max_length=50, blank=True, null=True, help_text="Es. Innesto, Mutazione")
    # Es: "Mod" per Tecnologico, "Materia" per Mondano
    nome_tipo_potenziamento = models.CharField(max_length=50, blank=True, null=True, help_text="Es. Mod, Materia")
    nome_tipo_tessitura = models.CharField(max_length=50, blank=True, null=True, help_text="Es. Incantesimo, Preghiera...")
    # --- NUOVE REGOLE DI FUNZIONAMENTO ---
    spegne_a_zero_cariche = models.BooleanField(default=False, verbose_name="Si spegne a 0 cariche? (Tecnologico)")
    potenziamenti_multi_slot = models.BooleanField(default=False, verbose_name="Multi-Slot? (Più copie sullo stesso oggetto)")
    
    # COSTI CREAZIONE / ACQUISTO (Tecnica approvata)
    stat_costo_creazione_infusione = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_costo_creazione_inf')
    stat_costo_creazione_tessitura = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_costo_creazione_tes')
    stat_costo_acquisto_infusione = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_costo_acquisto_inf')
    stat_costo_acquisto_tessitura = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_costo_acquisto_tes')
    
    # NUOVI CAMPI: COSTO INVIO PROPOSTA (Burocrazia)
    stat_costo_invio_proposta_infusione = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_costo_invio_prop_inf', verbose_name="Stat. Costo Invio Proposta (Inf)")
    stat_costo_invio_proposta_tessitura = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_costo_invio_prop_tes', verbose_name="Stat. Costo Invio Proposta (Tes)")

    # COSTI CRAFTING (Forgiatura)
    stat_costo_forgiatura = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_costo_forgia')
    stat_tempo_forgiatura = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_tempo': True}, related_name='aure_tempo_forgia')
    
    # COSTI CREAZIONE OGGETTI (Creazione diretta senza forgiatura)
    stat_costo_creazione_oggetto = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_costo_creazione_ogg', verbose_name="Stat. Costo Creazione Oggetto (Materia)")
    stat_costo_creazione_mod = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_costo_creazione_mod', verbose_name="Stat. Costo Creazione Mod")
    stat_costo_creazione_innesto = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_costo_creazione_inn', verbose_name="Stat. Costo Creazione Innesto")
    stat_costo_creazione_mutazione = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_costo_creazione_mut', verbose_name="Stat. Costo Creazione Mutazione")
    
    caratteristica_relativa = models.ForeignKey("Punteggio", on_delete=models.CASCADE, limit_choices_to={'tipo': CARATTERISTICA}, null=True, blank=True, related_name="punteggi_caratteristica")
    modifica_statistiche = models.ManyToManyField('Statistica', through='CaratteristicaModificatore', related_name='modificata_da_caratteristiche', blank=True)
    aure_infusione_consentite = models.ManyToManyField('self', blank=True, symmetrical=False, related_name='puo_essere_infusa_in')
    
    # --- NUOVI CAMPI CERIMONIALI ---
    permette_cerimoniali = models.BooleanField(default=False, verbose_name="Permette Cerimoniali")
    stat_costo_acquisto_cerimoniale = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_costo_acquisto_cer', verbose_name="Stat. Costo Acquisto Cerimoniale")
    stat_costo_creazione_cerimoniale = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_costo_creazione_cer', verbose_name="Stat. Costo Creazione Cerimoniale")
    stat_costo_invio_proposta_cerimoniale = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_costo_invio_prop_cer', verbose_name="Stat. Costo Invio Proposta (Cer)")
    # --- CONSUMABILI (creazione da tessitura) ---
    stat_costo_consumabili = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_costo': True}, related_name='aure_stat_costo_consumabili', verbose_name="Stat. Costo Creazione Consumabili")
    stat_numero_consumabili = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_numero': True}, related_name='aure_stat_numero_consumabili', verbose_name="Stat. Numero Consumabili")
    stat_tempo_creazione_consumabili = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_tempo': True}, related_name='aure_stat_tempo_creazione_consumabili', verbose_name="Stat. Tempo Creazione Consumabili (sec)")
    stat_durata_consumabili = models.ForeignKey('Statistica', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'is_tempo': True}, related_name='aure_stat_durata_consumabili', verbose_name="Stat. Durata Consumabili (giorni)")
    # -------------------------------
    
    class Meta: 
        verbose_name = "Punteggio"
        verbose_name_plural = "Punteggi"
        ordering = ['tipo', 'ordine', 'nome']
    @property
    def icona_url(self): return f"{settings.MEDIA_URL}{self.icona}" if self.icona else None
    @property
    def icona_html(self):
        if self.icona and self.colore: return format_html('<div style="width: 24px; height: 24px; background-color: {}; mask-image: url({}); -webkit-mask-image: url({}); mask-size: contain; -webkit-mask-size: contain; display: inline-block; vertical-align: middle;"></div>', self.colore, self.icona_url, self.icona_url)
        return ""
    def icona_cerchio(self, inverted=True):
        if not self.icona or not self.colore: return ""
        bg = _get_icon_color_from_bg(self.colore) if inverted else self.colore
        fg = self.colore if inverted else _get_icon_color_from_bg(self.colore)
        return format_html('<div style="display: inline-block; width: 30px; height: 30px; background-color: {}; border-radius: 50%; vertical-align: middle; text-align: center; line-height: 30px;"><div style="display: inline-block; width: 24px; height: 24px; vertical-align: middle; background-color: {}; mask-image: url({}); -webkit-mask-image: url({}); mask-size: contain; -webkit-mask-size: contain;"></div></div>', bg, fg, self.icona_url, self.icona_url)
    @property
    def icona_cerchio_html(self): return self.icona_cerchio(inverted=False)
    @property
    def icona_cerchio_inverted_html(self): return self.icona_cerchio(inverted=True)

    @property
    def icona_nome_display(self):
        """Nome icona per visualizzazione: usa icona_nome_originale se presente, altrimenti fallback per icone già salvate (legacy)."""
        if self.icona_nome_originale and self.icona_nome_originale.strip():
            return self.icona_nome_originale.strip()
        if self.icona:
            # Fallback: nome file senza estensione (es. icon-uuid per file salvati dal widget)
            try:
                return os.path.splitext(os.path.basename(str(self.icona)))[0] or "Icona personalizzata"
            except Exception:
                return "Icona personalizzata"
        return None

    def __str__(self): return f"{self.tipo} - {self.nome}"

class Caratteristica(Punteggio):
    class Meta: proxy = True; verbose_name = "Caratteristica"; verbose_name_plural = "Caratteristiche"

def statistica_chiave_modificatore(stat):
    """Chiave usata in modificatori_calcolati e formule: parametro, altrimenti sigla.

    Senza questa fallback una statistica con sigla valorizzata ma parametro vuoto
    (es. P01 «Uso Specchio Anima») non entra in punteggi_base e i +N da AbilitaStatistica
    vengono scartati, mentre la scheda abilità continua a mostrare il bonus.
    """
    if stat is None:
        return None
    raw = (getattr(stat, "parametro", None) or "").strip()
    if not raw:
        raw = (getattr(stat, "sigla", None) or "").strip()
    return raw or None


class Statistica(Punteggio):
    parametro = models.CharField(
        max_length=10,
        unique=True,
        blank=True,
        null=True,
        help_text="Chiave nei modificatori e nelle formule {PARAM}. Se vuoto, al salvataggio viene copiata la sigla.",
    )
    valore_predefinito = models.IntegerField(default=0)
    valore_base_predefinito = models.IntegerField(default=0)
    formula = models.BooleanField(
        default=False,
        verbose_name="Formula",
        help_text="Indica le statistiche usate soprattutto nelle formule: nei pivot (es. statistiche_base) vengono mostrate prima.",
    )
    tipo_modificatore = models.CharField(max_length=3, choices=MODIFICATORE_CHOICES, default=MODIFICATORE_ADDITIVO)
    is_primaria = models.BooleanField(default=False)
    is_costo = models.BooleanField(
        default=False,
        verbose_name="Statistica costo",
        help_text="Se attivo, la statistica può essere scelta nei campi stat_costo_* (costi crafting/acquisto).",
    )
    is_tempo = models.BooleanField(
        default=False,
        verbose_name="Statistica tempo",
        help_text="Se attivo, la statistica può essere scelta nei campi stat_tempo_* (durate crafting).",
    )
    is_numero = models.BooleanField(
        default=False,
        verbose_name="Statistica numero",
        help_text="Se attivo, la statistica può essere scelta nei campi stat_numero_* (quantità, conteggi).",
    )
    is_risorsa_pool = models.BooleanField(
        default=False,
        verbose_name="Risorsa a pool",
        help_text="Se attivo, il valore massimo della statistica definisce il tetto di un pool "
        "con contatore separato (consumi, log, effetti temporanei). Es. Fortuna (FRT).",
    )
    pool_corrente_default_pieno_se_assente = models.BooleanField(
        default=True,
        verbose_name="Pool: assente = pieno (come Fortuna)",
        help_text="Se vero, senza valore salvato in risorse_consumabili il contatore coincide col massimo di scheda "
        "(tipico Fortuna: aumenti la stat e ti ritieni al completo). Se falso (Teoforia, Rottami, nodi, …), "
        "senza valore salvato il contatore è 0; solo ricompense/consumi/staff alzano il corrente; alzare solo il max "
        "da abilità non riempie il pool.",
    )
    auto_recupero_attivo = models.BooleanField(
        default=False,
        verbose_name="Recupero automatico attivo",
        help_text="Se attivo su una risorsa pool, avvia il recupero periodico quando il valore scende sotto il massimo.",
    )
    auto_recupero_intervallo_secondi = models.PositiveIntegerField(
        default=300,
        verbose_name="Intervallo recupero (sec)",
        help_text="Ogni quanti secondi viene recuperato lo step configurato.",
    )
    auto_recupero_step = models.PositiveIntegerField(
        default=1,
        verbose_name="Step recupero",
        help_text="Quanti punti recuperare ad ogni tick.",
    )
    massimo_pool_sigla = models.CharField(
        max_length=10,
        blank=True,
        null=True,
        verbose_name="Massimo pool da altra statistica",
        help_text="Opzionale (legacy / risorse non is_risorsa_pool). Es. CHK: imposta CHA se il tetto del "
        "pool chakra è la statistica primaria CHA mentre il contatore runtime è CHK_CUR in "
        "statistiche_temporanee. Se vuoto, il massimo è calcolato sulla stessa sigla.",
    )

    def save(self, *args, **kwargs):
        self.tipo = STATISTICA
        if not (self.parametro or "").strip():
            sigla = (self.sigla or "").strip()
            if sigla:
                clash = type(self).objects.filter(parametro__iexact=sigla)
                if self.pk:
                    clash = clash.exclude(pk=self.pk)
                if not clash.exists():
                    self.parametro = sigla
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = "Statistica"
        verbose_name_plural = "Statistiche"
        ordering = ['-formula', 'ordine', 'nome']
    @classmethod
    def get_help_text_parametri(cls, extra_params=None):
        stats = cls.objects.all().order_by('nome')
        items = []
        for s in stats:
            chiave = statistica_chiave_modificatore(s)
            if chiave:
                items.append(f"&bull; <b>{{{chiave}}}</b>: {s.nome}")
        if extra_params: items.extend([f"&bull; <b>{p_code}</b>: {p_desc}" for p_code, p_desc in extra_params])
        return mark_safe("<b>Variabili disponibili:</b><br>" + "<br>".join(items))


class StatisticaContainer(SyncableModel, models.Model):
    """
    Contenitore (annidabile) per raggruppare statistiche nella scheda personaggio.
    Configurabile a DB e sincronizzabile Edge/Master.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    nome = models.CharField(max_length=90)
    sigla = models.CharField(max_length=10, blank=True, null=True)
    ordine = models.IntegerField(default=0)
    dimensione = models.CharField(
        max_length=10,
        choices=DISPLAY_SIZE_CHOICES,
        default="s",
        help_text="Dimensione di rendering dell'intestazione contenitore in scheda.",
    )

    colore = ColorField(default="#1976D2")
    icona = CustomIconField(blank=True)
    icona_nome_originale = models.CharField(max_length=255, blank=True, null=True)

    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        related_name="children",
        null=True,
        blank=True,
    )

    render_in_primarie = models.BooleanField(
        default=True,
        verbose_name="Mostra in Statistiche (primarie)",
        help_text="Se attivo, il contenitore viene renderizzato nella sezione 'Statistiche' della scheda.",
    )
    usa_colore_contenitore_per_figli = models.BooleanField(
        default=True,
        verbose_name="Forza colore contenitore sui figli",
        help_text="Se attivo, le statistiche contenute usano il colore del contenitore in scheda.",
    )

    class Meta:
        verbose_name = "Contenitore Statistiche"
        verbose_name_plural = "Contenitori Statistiche"
        ordering = ["ordine", "nome"]

    @property
    def icona_url(self):
        return f"{settings.MEDIA_URL}{self.icona}" if self.icona else None

    @property
    def icona_html(self):
        if self.icona and self.colore:
            return format_html(
                '<div style="width: 24px; height: 24px; background-color: {}; mask-image: url({}); -webkit-mask-image: url({}); mask-size: contain; -webkit-mask-size: contain; display: inline-block; vertical-align: middle;"></div>',
                self.colore,
                self.icona_url,
                self.icona_url,
            )
        return ""

    def icona_cerchio(self, inverted=True):
        if not self.icona or not self.colore:
            return ""
        bg = _get_icon_color_from_bg(self.colore) if inverted else self.colore
        fg = self.colore if inverted else _get_icon_color_from_bg(self.colore)
        return format_html(
            '<div style="display: inline-block; width: 30px; height: 30px; background-color: {}; border-radius: 50%; vertical-align: middle; text-align: center; line-height: 30px;"><div style="display: inline-block; width: 24px; height: 24px; vertical-align: middle; background-color: {}; mask-image: url({}); -webkit-mask-image: url({}); mask-size: contain; -webkit-mask-size: contain;"></div></div>',
            bg,
            fg,
            self.icona_url,
            self.icona_url,
        )

    @property
    def icona_cerchio_html(self):
        return self.icona_cerchio(inverted=False)

    @property
    def icona_cerchio_inverted_html(self):
        return self.icona_cerchio(inverted=True)

    @property
    def icona_nome_display(self):
        if self.icona_nome_originale and self.icona_nome_originale.strip():
            return self.icona_nome_originale.strip()
        if self.icona:
            try:
                return os.path.splitext(os.path.basename(str(self.icona)))[0] or "Icona personalizzata"
            except Exception:
                return "Icona personalizzata"
        return None

    def __str__(self):
        return self.nome


class StatisticaContainerItem(SyncableModel, models.Model):
    """
    Legame contenitore -> statistica, con ordine interno.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    container = models.ForeignKey(
        StatisticaContainer,
        on_delete=models.CASCADE,
        related_name="items",
    )
    statistica = models.ForeignKey(
        Statistica,
        on_delete=models.CASCADE,
        related_name="in_containers",
    )
    ordine = models.IntegerField(default=0)
    dimensione = models.CharField(
        max_length=10,
        choices=DISPLAY_SIZE_CHOICES,
        default="s",
        help_text="Dimensione di rendering della statistica nel contenitore.",
    )
    nascondi_se_negativa = models.BooleanField(
        default=True,
        help_text="Se attivo, non renderizza la statistica quando il valore e negativo.",
    )
    nascondi_se_zero = models.BooleanField(
        default=True,
        help_text="Se attivo, non renderizza la statistica quando il valore e 0.",
    )
    nascondi_se_uno = models.BooleanField(
        default=False,
        help_text="Se attivo, non renderizza la statistica quando il valore e 1.",
    )
    nascondi_se_due = models.BooleanField(
        default=False,
        help_text="Se attivo, non renderizza la statistica quando il valore e 2.",
    )
    is_dipendente = models.BooleanField(
        default=False,
        verbose_name="Dipendente",
        help_text="Se attivo, questa statistica non abilita da sola la visibilita del contenitore.",
    )

    class Meta:
        verbose_name = "Statistica in contenitore"
        verbose_name_plural = "Statistiche in contenitori"
        ordering = ["container__ordine", "ordine", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["container", "statistica"],
                name="uniq_stat_container_item",
            )
        ]

    def __str__(self):
        return f"{self.container.nome} -> {self.statistica.sigla or self.statistica.nome}"

MOSTRA_CLASSI_ARMA_CHOICES = [
    ('nessuno', 'Nessuno'),
    ('materia', 'Mostrare i tipi di arma per Materia'),
    ('mod', 'Mostrare i tipi di arma per Mod'),
]

class Mattone(Punteggio):
    aura = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo': AURA}, related_name="mattoni_aura")
    caratteristica_associata = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo': CARATTERISTICA}, related_name="mattoni_caratteristica")
    indice_componente = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Indice 0-9 per mattoni-componente nave (aura Componenti). Null per mattoni tessitura.",
    )
    descrizione_mattone = models.TextField(blank=True, null=True)
    descrizione_metatalento = models.TextField(blank=True, null=True)
    testo_addizionale = models.TextField(blank=True, null=True)
    dichiarazione = models.TextField("Dichiarazione", blank=True, null=True)
    funzionamento_metatalento = models.CharField(max_length=2, choices=METATALENTO_CHOICES, default=META_NESSUN_EFFETTO)
    statistiche = models.ManyToManyField(Statistica, through='MattoneStatistica', blank=True, related_name="mattoni_statistiche")
    mostra_classi_arma = models.CharField(
        max_length=10,
        choices=MOSTRA_CLASSI_ARMA_CHOICES,
        default='nessuno',
        verbose_name="Mostra classi arma nel widget",
        help_text="Nessuno: come ora. Materia: classi con questo castone (mattoni_materia_permessi). Mod: classi con limite mod e massimale.",
    )
    def save(self, *args, **kwargs): self.is_mattone = True; super().save(*args, **kwargs)
    class Meta:
        verbose_name = "Mattone"
        verbose_name_plural = "Mattoni"
        ordering = ['tipo', 'ordine', 'nome']
        constraints = [
            models.UniqueConstraint(
                fields=['aura', 'caratteristica_associata'],
                condition=models.Q(indice_componente__isnull=True),
                name='uniq_mattone_aura_caratt_standard',
            ),
            models.UniqueConstraint(
                fields=['aura', 'caratteristica_associata', 'indice_componente'],
                condition=models.Q(indice_componente__isnull=False),
                name='uniq_mattone_componente_nave',
            ),
        ] 

class MattoneStatistica(CondizioneStatisticaMixin):
    mattone = models.ForeignKey(Mattone, on_delete=models.CASCADE)
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore = stat_modificatore_valore_field()
    tipo_modificatore = models.CharField(max_length=3, choices=MODIFICATORE_CHOICES, default=MODIFICATORE_ADDITIVO)
    class Meta: unique_together = ('mattone', 'statistica')
    def __str__(self): return f"{self.statistica.nome}: {self.valore}"

class Aura(Punteggio):
    class Meta: proxy = True; verbose_name = "Aura"; verbose_name_plural = "Aure"
    def save(self, *args, **kwargs): self.tipo = AURA; super().save(*args, **kwargs)

class ModelloAuraRequisitoDoppia(SyncableModel, models.Model):
    modello = models.ForeignKey('ModelloAura', on_delete=models.CASCADE, related_name='req_doppia_rel')
    requisito = models.ForeignKey(Punteggio, on_delete=models.CASCADE)
    valore = models.IntegerField(default=1)

    class Meta:
        unique_together = [["modello", "requisito"]]


class ModelloAuraRequisitoMattone(SyncableModel, models.Model):
    modello = models.ForeignKey('ModelloAura', on_delete=models.CASCADE, related_name='req_mattone_rel')
    requisito = models.ForeignKey(Punteggio, on_delete=models.CASCADE)
    valore = models.IntegerField(default=1)

    class Meta:
        unique_together = [["modello", "requisito"]]


class ModelloAuraRequisitoCaratt(SyncableModel, models.Model):
    modello = models.ForeignKey('ModelloAura', on_delete=models.CASCADE, related_name='req_caratt_rel')
    requisito = models.ForeignKey(Punteggio, on_delete=models.CASCADE)
    valore = models.IntegerField(default=1)

    class Meta:
        unique_together = [["modello", "requisito"]]

class ModelloAura(SyncableModel, models.Model):
    aura = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo': AURA}, related_name="modelli_definiti")
    nome = models.CharField(max_length=100)
    descrizione = models.TextField(blank=True, null=True, verbose_name="Descrizione Breve")
    mattoni_proibiti = models.ManyToManyField(Mattone, blank=True, related_name="proibiti_in_modelli", verbose_name="Mattoni Proibiti")
    mattoni_obbligatori = models.ManyToManyField(Mattone, blank=True, related_name="obbligatori_in_modelli", verbose_name="Mattoni Obbligatori")
    usa_doppia_formula = models.BooleanField(default=False, verbose_name="Abilita Doppia Formula")
    elemento_secondario = models.ForeignKey(Punteggio, on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'tipo': ELEMENTO}, related_name="modelli_secondari")
    usa_condizione_doppia = models.BooleanField(default=False, verbose_name="Richiede Condizione per Doppia")
    requisiti_doppia = models.ManyToManyField(Punteggio, through=ModelloAuraRequisitoDoppia, blank=True, related_name="modelli_req_doppia")
    usa_formula_per_mattone = models.BooleanField(default=False, verbose_name="Abilita Formula per Mattone")
    usa_condizione_mattone = models.BooleanField(default=False, verbose_name="Richiede Condizione per F. Mattone")
    requisiti_mattone = models.ManyToManyField(Punteggio, through=ModelloAuraRequisitoMattone, blank=True, related_name="modelli_req_mattone")
    usa_formula_per_caratteristica = models.BooleanField(default=False, verbose_name="Abilita Formula per Caratteristica")
    usa_condizione_caratt = models.BooleanField(default=False, verbose_name="Richiede Condizione per F. Caratt.")
    requisiti_caratt = models.ManyToManyField(Punteggio, through=ModelloAuraRequisitoCaratt, blank=True, related_name="modelli_req_caratt")
    class Meta: verbose_name = "Modello di Aura"; verbose_name_plural = "Modelli di Aura"
    def __str__(self): return f"Modello {self.aura.nome} - {self.nome}"

class CaratteristicaModificatore(SyncableModel, models.Model):
    caratteristica = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo': CARATTERISTICA}, related_name="modificatori_dati")
    statistica_modificata = models.ForeignKey(Statistica, on_delete=models.CASCADE, related_name="modificatori_ricevuti")
    modificatore = models.DecimalField(max_digits=5, decimal_places=2, default=1.0)
    ogni_x_punti = models.IntegerField(default=1)
    class Meta: unique_together = ('caratteristica', 'statistica_modificata')

PHYSICAL_EQUIP_SLOT_KEYS = (
    'head', 'neck', 'vest', 'shoulders', 'arms', 'fingers', 'feet', 'belt',
    'armor', 'melee', 'ranged', 'focus', 'shield',
)

SLOT_EQUIP_CONTEGGIO_TUTTI_OGGETTI = 'TUTTI_OGGETTI'
SLOT_EQUIP_CONTEGGIO_OGNI_POTENZIAMENTO = 'OGNI_POTENZIAMENTO'
SLOT_EQUIP_CONTEGGIO_OGGETTI_MODIFICATI = 'OGGETTI_MODIFICATI'
SLOT_EQUIP_CONTEGGIO_COG_OCCUPATI = 'COG_OCCUPATI'
SLOT_EQUIP_CONTEGGIO_COG_VUOTI = 'COG_VUOTI'

SLOT_EQUIP_CONTEGGIO_CHOICES = (
    (SLOT_EQUIP_CONTEGGIO_TUTTI_OGGETTI, 'Tutti gli oggetti equipaggiati'),
    (SLOT_EQUIP_CONTEGGIO_OGNI_POTENZIAMENTO, 'Ogni Materia/Mod installata'),
    (SLOT_EQUIP_CONTEGGIO_OGGETTI_MODIFICATI, 'Oggetti modificati (almeno 1 MAT/MOD)'),
    (SLOT_EQUIP_CONTEGGIO_COG_OCCUPATI, 'Slot COG occupati'),
    (SLOT_EQUIP_CONTEGGIO_COG_VUOTI, 'Slot COG vuoti'),
)

SLOT_EQUIP_CONTEGGIO_LABELS = {
    SLOT_EQUIP_CONTEGGIO_TUTTI_OGGETTI: 'oggetti equipaggiati',
    SLOT_EQUIP_CONTEGGIO_OGNI_POTENZIAMENTO: 'MAT/MOD installati',
    SLOT_EQUIP_CONTEGGIO_OGGETTI_MODIFICATI: 'oggetti modificati',
    SLOT_EQUIP_CONTEGGIO_COG_OCCUPATI: 'slot COG occupati',
    SLOT_EQUIP_CONTEGGIO_COG_VUOTI: 'slot COG vuoti',
}

_SLOT_EQUIP_CONTEGGIO_COG_MODES = frozenset({
    SLOT_EQUIP_CONTEGGIO_COG_OCCUPATI,
    SLOT_EQUIP_CONTEGGIO_COG_VUOTI,
})


def parse_slot_equip_ammessi(raw):
    """Normalizza la lista slot fisici ammessi per bonus abilità."""
    valid = set(PHYSICAL_EQUIP_SLOT_KEYS)
    if isinstance(raw, list):
        vals = raw
    elif isinstance(raw, str):
        vals = [v.strip() for v in raw.split(',') if v.strip()]
    else:
        return []
    out = []
    for v in vals:
        key = str(v).strip()
        if key in valid and key not in out:
            out.append(key)
    return out


def conta_equipaggiamento_nei_slot(personaggio, slot_keys, classi_oggetto_ids=None):
    """
    Conta oggetti fisici equipaggiati, potenziamenti MAT/MOD e host modificati.

    - Se `slot_keys` è valorizzato: filtra per slot_equip.
    - Se `classi_oggetto_ids` è valorizzato: filtra per classe_oggetto.
    - Serve almeno uno dei due filtri; altrimenti restituisce zeri.
    """
    slots = set(parse_slot_equip_ammessi(slot_keys))
    classi_ids = set()
    if classi_oggetto_ids:
        for cid in classi_oggetto_ids:
            try:
                classi_ids.add(int(cid))
            except (TypeError, ValueError):
                continue
    if not slots and not classi_ids:
        return {'oggetti': 0, 'potenziamenti': 0, 'oggetti_modificati': 0}

    oggetti_qs = personaggio.get_oggetti().filter(
        tipo_oggetto=TIPO_OGGETTO_FISICO,
        is_equipaggiato=True,
    ).prefetch_related('potenziamenti_installati')
    if slots:
        oggetti_qs = oggetti_qs.filter(slot_equip__in=slots)
    if classi_ids:
        oggetti_qs = oggetti_qs.filter(classe_oggetto_id__in=classi_ids)

    n_oggetti = 0
    n_potenziamenti = 0
    n_oggetti_modificati = 0
    for oggetto in oggetti_qs:
        if oggetto.is_danneggiato:
            continue
        n_oggetti += 1
        has_mat_mod = False
        for pot in oggetto.potenziamenti_installati.all():
            if pot.tipo_oggetto in (TIPO_OGGETTO_MATERIA, TIPO_OGGETTO_MOD):
                n_potenziamenti += 1
                has_mat_mod = True
        if has_mat_mod:
            n_oggetti_modificati += 1
    return {
        'oggetti': n_oggetti,
        'potenziamenti': n_potenziamenti,
        'oggetti_modificati': n_oggetti_modificati,
    }


def stima_cog_max_senza_bonus_cog_slot(personaggio):
    """
    Stima COG max senza bonus che dipendono da COG_OCCUPATI/COG_VUOTI.
    Usata dentro calcola_bonus_abilita_slot_equip per evitare ricorsione su
    modificatori_calcolati / get_valore_statistica.
    """
    st = Statistica.objects.filter(sigla='COG').first()
    if not st:
        return 0
    base = int(personaggio.punteggi_base.get(st.nome, 0) or 0)
    add = 0.0
    mol = 1.0

    def _accumula(link):
        nonlocal add, mol
        if link.usa_bonus_slot_equip:
            mode = link.modalita_conteggio_slot_equip or SLOT_EQUIP_CONTEGGIO_TUTTI_OGGETTI
            if mode in _SLOT_EQUIP_CONTEGGIO_COG_MODES:
                return
            # Altri conteggi slot su COG: non includere qui (evita ricorsione).
            return
        valore = float(link.valore or 0)
        if link.tipo_modificatore == MODIFICATORE_ADDITIVO:
            add += valore
        elif link.tipo_modificatore == MODIFICATORE_MOLTIPLICATIVO and valore:
            mol *= valore

    for link in AbilitaStatistica.objects.filter(
        abilita__personaggioabilita__personaggio=personaggio,
        statistica=st,
    ):
        _accumula(link)

    forma_oggi = None
    getter = getattr(personaggio, 'get_forma_camaleonte_del_giorno', None)
    if callable(getter):
        forma_oggi = getter()
    if forma_oggi:
        for link in AbilitaStatistica.objects.filter(abilita=forma_oggi, statistica=st):
            _accumula(link)

    return int(round((base + add) * mol))


def calcola_bonus_abilita_slot_equip(personaggio, stat_link):
    """Bonus dinamico da AbilitaStatistica legato agli slot equipaggiati o alla COG."""
    if not stat_link.usa_bonus_slot_equip:
        return 0.0, ''

    modalita = stat_link.modalita_conteggio_slot_equip or SLOT_EQUIP_CONTEGGIO_TUTTI_OGGETTI
    per_unita = int(stat_link.valore_per_unita_slot_equip or 0)
    bonus = 0.0
    parts = []
    detail_prefix = ''

    if modalita in _SLOT_EQUIP_CONTEGGIO_COG_MODES:
        from personaggi.services import GestioneOggettiService

        cog_used = int(GestioneOggettiService.calcola_cog_utilizzata(personaggio) or 0)
        if modalita == SLOT_EQUIP_CONTEGGIO_COG_OCCUPATI:
            n_units = cog_used
        else:
            cog_max = stima_cog_max_senza_bonus_cog_slot(personaggio)
            n_units = max(0, cog_max - cog_used)
        detail_prefix = 'COG'
    else:
        slots = parse_slot_equip_ammessi(stat_link.slot_equip_ammessi)
        classi_ids = []
        if hasattr(stat_link, "classi_oggetto_conteggio"):
            classi_ids = list(stat_link.classi_oggetto_conteggio.values_list("id", flat=True))
        counts = conta_equipaggiamento_nei_slot(personaggio, slots, classi_oggetto_ids=classi_ids)
        count_key = {
            SLOT_EQUIP_CONTEGGIO_TUTTI_OGGETTI: 'oggetti',
            SLOT_EQUIP_CONTEGGIO_OGNI_POTENZIAMENTO: 'potenziamenti',
            SLOT_EQUIP_CONTEGGIO_OGGETTI_MODIFICATI: 'oggetti_modificati',
        }.get(modalita, 'oggetti')
        n_units = counts.get(count_key, 0)
        if classi_ids and not slots:
            detail_prefix = f"equip. classi [{', '.join(str(c) for c in classi_ids)}]"
        elif classi_ids and slots:
            detail_prefix = f"equip. slot [{', '.join(slots)}] ∩ classi"
        else:
            detail_prefix = f"equip. slot [{', '.join(slots) if slots else '—'}]"

    if per_unita and n_units:
        bonus += per_unita * n_units
        label = SLOT_EQUIP_CONTEGGIO_LABELS.get(modalita, modalita)
        parts.append(f"{n_units} {label}")

    flat = float(stat_link.valore or 0)
    if flat:
        bonus += flat
        parts.append(f"bonus fisso {flat:+g}")

    if not parts:
        return 0.0, ''

    detail = f"{detail_prefix}: " + ', '.join(parts)
    return bonus, detail


class AbilitaStatistica(CondizioneStatisticaMixin):
    abilita = models.ForeignKey('Abilita', on_delete=models.CASCADE)
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore = stat_modificatore_valore_field()
    tipo_modificatore = models.CharField(max_length=3, choices=MODIFICATORE_CHOICES, default=MODIFICATORE_ADDITIVO)
    usa_bonus_slot_equip = models.BooleanField(
        default=False,
        verbose_name="Bonus per slot equipaggiati",
        help_text="Se attivo, il bonus scala con oggetti fisici equipaggiati negli slot selezionati.",
    )
    slot_equip_ammessi = models.JSONField(
        default=list,
        blank=True,
        verbose_name="Slot equipaggiamento",
        help_text="Lista slot fisici (es. melee, armor, fingers).",
    )
    modalita_conteggio_slot_equip = models.CharField(
        max_length=24,
        choices=SLOT_EQUIP_CONTEGGIO_CHOICES,
        default=SLOT_EQUIP_CONTEGGIO_TUTTI_OGGETTI,
        verbose_name="Modalità conteggio slot",
    )
    valore_per_unita_slot_equip = models.IntegerField(
        default=1,
        verbose_name="Valore per unità",
        help_text="Moltiplicatore applicato alla modalità di conteggio scelta.",
    )
    classi_oggetto_conteggio = models.ManyToManyField(
        "ClasseOggetto",
        blank=True,
        related_name="abilita_statistiche_conteggio",
        verbose_name="Classi oggetto (conteggio)",
        help_text="Se valorizzato, conta solo oggetti equipaggiati di queste classi "
        "(es. Spada/Bastone per Gladiatore). Combinabile con gli slot.",
    )

    class Meta: unique_together = ('abilita', 'statistica')
    def __str__(self): return f"{self.statistica.nome}: {self.valore}"
    
class ConfigurazioneLivelloAura(SyncableModel, models.Model):
    aura = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo': 'AU'}, related_name="configurazione_livelli")
    livello = models.IntegerField(default=1, help_text="A che valore di aura si sblocca questa scelta?", null=True, blank=True)
    nome_step = models.CharField(max_length=50, help_text="Es. Archetipo, Sottotipo, Dono Divino")
    descrizione_fluff = models.TextField(blank=True, null=True, help_text="Testo descrittivo per l'interfaccia")
    is_obbligatorio = models.BooleanField(default=True, help_text="Il giocatore DEVE fare una scelta per questo livello?")
    
    class Meta:
        ordering = ['aura', 'livello']
        unique_together = ('aura', 'livello')
        verbose_name = "Configurazione Livello Aura"
        verbose_name_plural = "Configurazioni Livelli Aura"

    def __str__(self):
        return f"{self.aura.nome} Lv.{self.livello}: {self.nome_step}"

class Abilita(A_modello):
    nome = models.CharField(max_length=90)
    descrizione = models.TextField(blank=True, null=True)
    costo_pc = models.IntegerField(default=0)
    costo_crediti = models.IntegerField(default=0)
    caratteristica = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo__in': [CARATTERISTICA, CONDIZIONE]})
    caratteristica_2 = models.ForeignKey(Punteggio, on_delete=models.SET_NULL, null=True, blank=True, related_name="abilita_caratteristica_2", limit_choices_to={'tipo__in': [CARATTERISTICA, CONDIZIONE]}, verbose_name="Caratteristica 2")
    caratteristica_3 = models.ForeignKey(Punteggio, on_delete=models.SET_NULL, null=True, blank=True, related_name="abilita_caratteristica_3", limit_choices_to={'tipo__in': [CARATTERISTICA, CONDIZIONE]}, verbose_name="Caratteristica 3")
    tiers = models.ManyToManyField(Tier, related_name="abilita", through="abilita_tier")
    requisiti = models.ManyToManyField(Punteggio, related_name="abilita_req", through="abilita_requisito")
    tabelle_sbloccate = models.ManyToManyField(Tabella, related_name="abilita_sbloccante", through="abilita_sbloccata")
    punteggio_acquisito = models.ManyToManyField(Punteggio, related_name="abilita_acquisizione", through="abilita_punteggio")
    statistiche = models.ManyToManyField(Statistica, through='AbilitaStatistica', blank=True, related_name="abilita_statistiche")
    # NUOVI CAMPI PER GESTIRE I TRATTI D'AURA
    is_tratto_aura = models.BooleanField(default=False, verbose_name="È un Tratto d'Aura?")
    aura_riferimento = models.ForeignKey(Punteggio, on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'tipo': 'AU'}, related_name="tratti_collegati")
    livello_riferimento = models.IntegerField(default=0, help_text="A quale livello di questa aura appartiene questo tratto?")
    camaleontica = models.BooleanField(
        default=False,
        help_text="Se attiva, questa forma AIN usa una forma del giorno randomica (deterministica).",
    )
    # Sblocco creazione/utilizzo oltre il valore aura (es. professioni T3 Lv5/Lv6).
    AMBITO_CREAZIONE_TES_AURA = "TES_AURA"
    AMBITO_CREAZIONE_MATERIA = "MATERIA"
    AMBITO_CREAZIONE_MUTAZIONE = "MUTAZIONE"
    AMBITO_CREAZIONE_MOD = "MOD"
    AMBITO_CREAZIONE_CONSUMABILE = "CONSUMABILE"
    AMBITO_CREAZIONE_CHOICES = (
        ("", "—"),
        (AMBITO_CREAZIONE_TES_AURA, "Tecniche (tessiture/proposte per aura)"),
        (AMBITO_CREAZIONE_MATERIA, "Materie (forgiatura)"),
        (AMBITO_CREAZIONE_MUTAZIONE, "Mutazioni (forgiatura)"),
        (AMBITO_CREAZIONE_MOD, "MOD / Innesti (forgiatura)"),
        (AMBITO_CREAZIONE_CONSUMABILE, "Consumabili / Alchimia"),
    )
    sblocca_creazione_livello = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name="Sblocca creazione fino a livello",
        help_text="Se valorizzato, il PG con questa abilità può creare/usare fino a questo livello "
        "nell'ambito indicato (max con il valore aura).",
    )
    ambito_creazione = models.CharField(
        max_length=16,
        blank=True,
        default="",
        choices=AMBITO_CREAZIONE_CHOICES,
        verbose_name="Ambito sblocco creazione",
    )
    aura_creazione = models.ForeignKey(
        Punteggio,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        limit_choices_to={"tipo": AURA},
        related_name="abilita_sblocco_creazione",
        verbose_name="Aura sblocco creazione",
        help_text="Obbligatoria per ambito Tecniche: quale aura (es. Magica, Sacra) viene sbloccata.",
    )
    raddoppia_pa_da_equip = models.BooleanField(
        default=False,
        verbose_name="Raddoppia PA da equipaggiamento",
        help_text="Se attivo, ogni +PA proveniente da oggetti/potenziamenti attivi viene aggiunto di nuovo "
        "(es. Uso Armatura Avanzata Extra).",
    )
    immunita_scarica_chakra_esterna = models.BooleanField(
        default=False,
        verbose_name="Immunità scarica chakra esterna",
        help_text="Se attivo, variazione staff/QR negativa su CHA non può ridurre il pool "
        "(es. Chakra Avanzato Extra). Il consumo volontario del PG resta possibile.",
    )
    consente_pesanti_una_mano = models.BooleanField(
        default=False,
        verbose_name="Consente oggetti pesanti a una mano",
        help_text="Es. Forza Straordinaria Avanzata II. Abilita regole dipendenti che richiedono questa capacità.",
    )
    permette_mix_materia_mod = models.BooleanField(
        default=False,
        verbose_name="Permette mix Materia+Mod",
        help_text="Es. Macchinista 1: montare una Materia su host con Mod (e viceversa) anche oltre whitelist classe.",
    )
    effetto_uso_risorsa = models.JSONField(
        null=True,
        blank=True,
        verbose_name="Effetto all'uso risorsa",
        help_text='Opzionale. stat_sigla = sigla pool (es. FRT; per chakra CHA). Alias legacy CHK viene mappato su CHA.',
    )
    recupero_risorsa = models.JSONField(
        null=True,
        blank=True,
        verbose_name="Recupero risorsa",
        help_text='Opzionale. Es. {"rigenerazioni":[{"stat_sigla":"CHA","ogni_minuti":10,"step":1}]} — '
        'stat_sigla = risorsa pool (PV, PA, PS, CHA, FRT, …). CHK in JSON è accettato come alias di CHA.',
    )
    nascondi_in_scheda_abilita = models.BooleanField(
        default=False,
        verbose_name='Nascondi nella scheda "Abilità"',
        help_text="Se attivo, questa abilità non viene mostrata nella tab Abilità ma i suoi effetti restano applicati.",
    )
    escluso_negozio_ufficiale = models.BooleanField(
        default=False,
        verbose_name="Escluso Accademia",
        help_text="Se attivo, non compare nell'Accademia; può essere insegnata solo da negozi alternativi/corporativi.",
    )
    non_vendibile = models.BooleanField(
        default=False,
        verbose_name="Non vendibile",
        help_text="Se attivo, non è acquistabile/insegnabile in nessun negozio.",
    )
    campagna = models.ForeignKey("Campagna", on_delete=models.PROTECT, related_name="abilita", default=get_default_campagna_id, db_index=True)

    class Meta: 
        verbose_name = "Abilità" 
        verbose_name_plural = "Abilità"
    
    def __str__(self): 
        return self.nome


FORMULA_SCOPE_ALL = "ALL"
FORMULA_SCOPE_ATTACK = "ATT"
FORMULA_SCOPE_WEAVE = "WEA"
FORMULA_SCOPE_CHOICES = (
    (FORMULA_SCOPE_ALL, "Tutto"),
    (FORMULA_SCOPE_ATTACK, "Solo Attacchi"),
    (FORMULA_SCOPE_WEAVE, "Solo Tessiture"),
)

FORMULA_RULE_SOURCE_OVERRIDE = "SOURCE_OVERRIDE"
FORMULA_RULE_SOURCE_APPEND = "SOURCE_APPEND"
FORMULA_RULE_AURA_REPLACE = "AURA_REPLACE"
FORMULA_RULE_AURA_APPEND = "AURA_APPEND"
FORMULA_RULE_ELEMENT_REPLACE = "ELEMENT_REPLACE"
FORMULA_RULE_CHOICES = (
    (FORMULA_RULE_SOURCE_OVERRIDE, "Sostituisci sorgente"),
    (FORMULA_RULE_SOURCE_APPEND, "Aggiungi sorgente/elemento"),
    (FORMULA_RULE_AURA_REPLACE, "Sostituisci aura"),
    (FORMULA_RULE_AURA_APPEND, "Aggiungi aura alternativa"),
    (FORMULA_RULE_ELEMENT_REPLACE, "Sostituisci elemento"),
)


class AbilitaFormulaRule(A_modello):
    abilita = models.ForeignKey(Abilita, on_delete=models.CASCADE, related_name="formula_rules")
    scope = models.CharField(max_length=3, choices=FORMULA_SCOPE_CHOICES, default=FORMULA_SCOPE_ALL)
    rule_type = models.CharField(max_length=30, choices=FORMULA_RULE_CHOICES)
    from_punteggio = models.ForeignKey(
        Punteggio,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="formula_rule_from",
    )
    to_punteggio = models.ForeignKey(
        Punteggio,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="formula_rule_to",
    )
    from_mattone = models.ForeignKey(
        Mattone,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="formula_rule_from_mattone",
    )
    to_mattone = models.ForeignKey(
        Mattone,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="formula_rule_to_mattone",
    )
    source_label = models.CharField(max_length=80, blank=True, null=True)
    when_expr = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text=(
            "Condizione opzionale (es. chop > 0, dmg_mischia > 0, aura_sacra > 0). "
            "Se valorizzata, la regola si applica solo quando l'espressione è vera nel contesto formula."
        ),
    )
    priority = models.IntegerField(default=100)

    class Meta:
        ordering = ["priority", "id"]

    def __str__(self):
        return f"{self.abilita.nome} - {self.rule_type}"

class abilita_tier(A_modello):
    abilita = models.ForeignKey(Abilita, on_delete=models.CASCADE)
    tabella = models.ForeignKey(Tier, on_delete=models.CASCADE)
    ordine = models.IntegerField(default=10)

    class Meta:
        unique_together = [["abilita", "tabella"]]


class abilita_prerequisito(A_modello):
    abilita = models.ForeignKey(Abilita, on_delete=models.CASCADE, related_name="abilita_prerequisiti")
    prerequisito = models.ForeignKey(Abilita, on_delete=models.CASCADE, related_name="abilita_abilitati")

    class Meta:
        unique_together = [["abilita", "prerequisito"]]


class abilita_requisito(A_modello):
    abilita = models.ForeignKey(Abilita, on_delete=models.CASCADE)
    requisito = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo__in': (CARATTERISTICA, CONDIZIONE, STATISTICA, AURA)})
    valore = models.IntegerField(default=1)

    class Meta:
        unique_together = [["abilita", "requisito"]]


class abilita_sbloccata(A_modello):
    abilita = models.ForeignKey(Abilita, on_delete=models.CASCADE)
    sbloccata = models.ForeignKey(Tabella, on_delete=models.CASCADE)

    class Meta:
        unique_together = [["abilita", "sbloccata"]]


class abilita_punteggio(A_modello):
    abilita = models.ForeignKey(Abilita, on_delete=models.CASCADE)
    punteggio = models.ForeignKey(Punteggio, on_delete=models.CASCADE)
    valore = models.IntegerField(default=1)

    class Meta:
        unique_together = [["abilita", "punteggio"]]


class abilita_punteggio_dipendente(A_modello):
    abilita = models.ForeignKey(Abilita, on_delete=models.CASCADE, related_name="punteggi_dipendenti")
    punteggio_target = models.ForeignKey(
        Punteggio,
        on_delete=models.CASCADE,
        related_name="abilita_punteggio_target_rel",
    )
    punteggio_sorgente = models.ForeignKey(
        Punteggio,
        on_delete=models.CASCADE,
        related_name="abilita_punteggio_sorgente_rel",
    )
    incremento = models.IntegerField(default=1)
    ogni_x = models.IntegerField(default=1)
    richiede_pesanti_una_mano = models.BooleanField(
        default=False,
        verbose_name="Richiede pesanti a una mano",
        help_text="Se attivo, la regola vale solo se il PG ha un'abilità con consente_pesanti_una_mano "
        "(es. Cavaliere 1 → DaM da Robustezza solo con Forza Straordinaria II).",
    )

    class Meta:
        unique_together = [["abilita", "punteggio_target", "punteggio_sorgente"]]


class BonusCaratteristicaContestuale(SyncableModel, models.Model):
    """
    Punto caratteristica valido solo per creazione e calcolo formule
    di tessiture, infusioni o cerimoniali (e, se indicate, solo alcune aure).

    Non entra in caratteristiche_base e non alimenta i derivati
    (punti vita, chakra, abilità dipendenti).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    abilita = models.ForeignKey(
        "Abilita",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="bonus_caratteristica_contestuali",
    )
    oggetto = models.ForeignKey(
        "Oggetto",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="bonus_caratteristica_contestuali",
    )
    infusione = models.ForeignKey(
        "Infusione",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="bonus_caratteristica_contestuali",
    )
    oggetto_base = models.ForeignKey(
        "OggettoBase",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="bonus_caratteristica_contestuali",
    )
    caratteristica = models.ForeignKey(
        Punteggio,
        on_delete=models.CASCADE,
        limit_choices_to={"tipo": CARATTERISTICA},
        related_name="bonus_contestuali",
        verbose_name="Caratteristica",
    )
    valore = models.PositiveSmallIntegerField(default=1)
    vale_tessiture = models.BooleanField(default=False, verbose_name="Vale per le tessiture")
    vale_infusioni = models.BooleanField(default=False, verbose_name="Vale per le infusioni")
    vale_cerimoniali = models.BooleanField(default=False, verbose_name="Vale per i cerimoniali")
    aure = models.ManyToManyField(
        Punteggio,
        blank=True,
        limit_choices_to={"tipo": AURA},
        related_name="bonus_ca_contestuali_limitati",
        verbose_name="Aure",
        help_text="Vuoto = tutte le aure degli ambiti selezionati.",
    )

    class Meta:
        verbose_name = "Bonus caratteristica contestuale"
        verbose_name_plural = "Bonus caratteristiche contestuali"
        constraints = [
            models.CheckConstraint(
                check=(
                    Q(abilita__isnull=False, oggetto__isnull=True, infusione__isnull=True, oggetto_base__isnull=True)
                    | Q(abilita__isnull=True, oggetto__isnull=False, infusione__isnull=True, oggetto_base__isnull=True)
                    | Q(abilita__isnull=True, oggetto__isnull=True, infusione__isnull=False, oggetto_base__isnull=True)
                    | Q(abilita__isnull=True, oggetto__isnull=True, infusione__isnull=True, oggetto_base__isnull=False)
                ),
                name="bonus_ca_contestuale_un_proprietario",
            ),
            models.CheckConstraint(
                check=Q(vale_tessiture=True) | Q(vale_infusioni=True) | Q(vale_cerimoniali=True),
                name="bonus_ca_contestuale_almeno_un_ambito",
            ),
            models.CheckConstraint(
                check=Q(valore__gte=1),
                name="bonus_ca_contestuale_valore_positivo",
            ),
        ]

    def __str__(self):
        ambiti = []
        if self.vale_tessiture:
            ambiti.append("TES")
        if self.vale_infusioni:
            ambiti.append("INF")
        if self.vale_cerimoniali:
            ambiti.append("CER")
        return f"+{self.valore} {self.caratteristica} ({', '.join(ambiti)})"


class OggettoAbilitaConferita(SyncableModel, models.Model):
    """
    Abilità applicata finché l'oggetto (o la Mod/Materia/innesto generato) è attivo.
    Non crea un PersonaggioAbilita: non conta come possesso per acquisti e prerequisiti.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    abilita = models.ForeignKey(
        "Abilita",
        on_delete=models.CASCADE,
        related_name="conferimenti_da_oggetto",
    )
    oggetto = models.ForeignKey(
        "Oggetto",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="abilita_conferite",
    )
    infusione = models.ForeignKey(
        "Infusione",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="abilita_conferite",
    )
    oggetto_base = models.ForeignKey(
        "OggettoBase",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="abilita_conferite",
    )

    class Meta:
        verbose_name = "Abilità conferita da oggetto"
        verbose_name_plural = "Abilità conferite da oggetto"
        constraints = [
            models.CheckConstraint(
                check=(
                    Q(oggetto__isnull=False, infusione__isnull=True, oggetto_base__isnull=True)
                    | Q(oggetto__isnull=True, infusione__isnull=False, oggetto_base__isnull=True)
                    | Q(oggetto__isnull=True, infusione__isnull=True, oggetto_base__isnull=False)
                ),
                name="abilita_conferita_un_proprietario",
            ),
            models.UniqueConstraint(
                fields=["oggetto", "abilita"],
                condition=Q(oggetto__isnull=False),
                name="abilita_conferita_oggetto_unica",
            ),
            models.UniqueConstraint(
                fields=["infusione", "abilita"],
                condition=Q(infusione__isnull=False),
                name="abilita_conferita_infusione_unica",
            ),
            models.UniqueConstraint(
                fields=["oggetto_base", "abilita"],
                condition=Q(oggetto_base__isnull=False),
                name="abilita_conferita_oggetto_base_unica",
            ),
        ]

    def __str__(self):
        return f"{self.abilita}"


class Attivata(A_vista):
    elementi = models.ManyToManyField(Punteggio, blank=True, through='AttivataElemento')
    statistiche_base = models.ManyToManyField(Statistica, through='AttivataStatisticaBase', blank=True, related_name='attivata_statistiche_base')
    def __str__(self): return f"Attivata (LEGACY): {self.nome}"
    @property
    def livello(self): return self.elementi.count()
    @property
    def costo_crediti(self): return self.livello * COSTO_PER_MATTONE_TESSITURA

    @property
    def aura(self):
        """Aura derivata dal primo mattone (elemento) dell'attivata."""
        link = self.attivataelemento_set.select_related('elemento').order_by('id').first()
        if not link:
            return None
        try:
            return Mattone.objects.select_related('aura').get(pk=link.elemento_id).aura
        except Mattone.DoesNotExist:
            return None

    @property
    def TestoFormattato(self):
        stats = self.attivatastatisticabase_set.select_related('statistica').order_by(
            '-statistica__formula', 'statistica__ordine', 'statistica__nome'
        ).all()
        ctx = {'livello': self.livello, 'aura': self.aura}
        return formatta_testo_generico(self.testo, statistiche_base=stats, context=ctx)

class AttivataElemento(SyncableModel, models.Model):
    attivata = models.ForeignKey('Attivata', on_delete=models.CASCADE)
    elemento = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'is_mattone': True})

    class Meta:
        unique_together = [["attivata", "elemento"]]

class AttivataStatisticaBase(SyncableModel, models.Model):
    attivata = models.ForeignKey(Attivata, on_delete=models.CASCADE)
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore_base = models.IntegerField(default=0)
    class Meta: unique_together = ('attivata', 'statistica')
    def __str__(self): return f"{self.statistica.nome}: {self.valore_base}"

# --- TECNICHE ---

class Tecnica(A_vista):
    aura_richiesta = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo': AURA}, related_name="%(class)s_associate")
    class Meta: abstract = True; ordering = ['nome']
    
    @property
    def livello(self): 
        return self.componenti.aggregate(tot=models.Sum('valore'))['tot'] or 0
    
class InfusioneStatistica(CondizioneStatisticaMixin):
    """
    Collega una Statistica a un'Infusione con un valore specifico.
    (Es. +2 Forza, +10 HP)
    """
    infusione = models.ForeignKey('Infusione', on_delete=models.CASCADE)
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore = stat_modificatore_valore_field()
    tipo_modificatore = models.CharField(max_length=3, choices=MODIFICATORE_CHOICES, default=MODIFICATORE_ADDITIVO)
    
    class Meta: 
        unique_together = ('infusione', 'statistica')
        verbose_name = "Statistica Infusione"
        verbose_name_plural = "Statistiche Infusione"
        
    def __str__(self): return f"{self.statistica.nome}: {self.valore}"

class Infusione(Tecnica):
    aura_infusione = models.ForeignKey(Punteggio, on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'tipo': AURA, 'is_soprannaturale': True}, related_name="infusioni_secondarie")
    caratteristiche = models.ManyToManyField(Punteggio, through='InfusioneCaratteristica', related_name="infusioni_utilizzatrici", limit_choices_to={'tipo': CARATTERISTICA})
    formula_attacco = models.CharField(
        "Formula Attacco",
        max_length=255,
        blank=True,
        null=True,
        default=DEFAULT_ATTACK_FORMULA_TEMPLATE,
    )
    formula_builder_selezioni = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Selezioni formula builder",
        help_text="Scelte staff dal costruttore formula (sorgente, tipo danno, ecc.).",
    )
    statistiche_base = models.ManyToManyField(Statistica, through='InfusioneStatisticaBase', blank=True, related_name='infusione_statistiche_base')
    # Statistiche MODIFICATORI (Es. +1 Forza) - REINTRODOTTO
    statistiche = models.ManyToManyField(Statistica, through='InfusioneStatistica', blank=True, related_name='infusione_statistiche')
    proposta_creazione = models.OneToOneField('PropostaTecnica', on_delete=models.SET_NULL, null=True, blank=True, related_name='infusione_generata', verbose_name="Proposta Originale")
    statistica_cariche = models.ForeignKey(Statistica, on_delete=models.SET_NULL, null=True, blank=True, related_name="infusioni_cariche", verbose_name="Statistica per Cariche Max")    
    metodo_ricarica = models.TextField("Metodo di Ricarica", blank=True, null=True)
    costo_ricarica_crediti = models.IntegerField("Costo Ricarica (Crediti)", default=0)
    durata_attivazione = models.IntegerField("Durata Attivazione (secondi)", default=0)
    slot_corpo_permessi = models.CharField(
        max_length=50, 
        blank=True, null=True, 
        verbose_name="Slot Corpo Consentiti"
    )
    tipo_risultato = models.CharField(
        max_length=3, 
        choices=SCELTA_RISULTATO_CHOICES, 
        default=SCELTA_RISULTATO_POTENZIAMENTO,
        verbose_name="Tipo Oggetto Finale"
    )
    is_pesante = models.BooleanField(
        default=False, 
        verbose_name="Genera un oggetto Pesante?", 
        help_text="Se attivo, L'oggetto generato conta per il limite OGP (Oggetti Pesanti)."
    )
    non_acquistabile = models.BooleanField(
        default=False,
        verbose_name="Non acquistabile",
        help_text="Se attivo, la tecnica non compare tra quelle acquistabili dalle tab giocatore.",
    )
    escluso_negozio_ufficiale = models.BooleanField(
        default=False,
        verbose_name="Escluso Accademia",
        help_text="Se attivo, non compare nell'Accademia; solo negozi speciali.",
    )
    non_vendibile = models.BooleanField(
        default=False,
        verbose_name="Non vendibile",
        help_text="Se attivo, non è acquistabile in nessun negozio.",
    )
    campagna = models.ForeignKey("Campagna", on_delete=models.PROTECT, related_name="infusioni", default=get_default_campagna_id, db_index=True)

    class Meta: verbose_name = "Infusione"; verbose_name_plural = "Infusioni"

    def save(self, *args, **kwargs):
        if self.escluso_negozio_ufficiale or self.non_vendibile:
            self.non_acquistabile = True
        super().save(*args, **kwargs)
    
    @property
    def costo_crediti(self):
        """
        Listino catalogo (senza personaggio): livello × valore_base_predefinito
        della stat_costo_acquisto_infusione sull'aura (fallback 100).

        L'acquisto reale usa calcola_costo_pieno_tecnica_acquisto (valore effettivo
        della statistica sul PG), allineato a creazione/crafting.
        """
        base = COSTO_PER_MATTONE_INFUSIONE
        if self.aura_richiesta and self.aura_richiesta.stat_costo_acquisto_infusione:
            val = self.aura_richiesta.stat_costo_acquisto_infusione.valore_base_predefinito
            if val > 0: base = val
        return self.livello * base
        
    @property
    def TestoFormattato(self): 
        from .sezioni_condizionali import html_sezioni_append, statistiche_base_per_item
        stats = statistiche_base_per_item(self, personaggio=None)
        ctx = {
            'livello': self.livello,
            'aura': self.aura_richiesta,
            'formula_builder_selezioni': self.formula_builder_selezioni or {},
            'attack_formula_template': self.formula_attacco,
            'formula_kind': FORMULA_SCOPE_ATTACK,
        }
        base_text = formatta_testo_generico(
            self.testo,
            statistiche_base=stats,
            context=ctx,
            formula=self.formula_attacco,
        )
        extra = html_sezioni_append(self, None, context=ctx, statistiche_base=stats)
        return (
            base_text
            + extra
            + genera_html_cariche(self, None)
            + genera_html_montaggio_classi_oggetto(self)
        )
    
class Tessitura(Tecnica):
    formula = models.TextField("Formula", blank=True, null=True, default=DEFAULT_WEAVE_FORMULA_TEMPLATE)
    formula_builder_selezioni = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Selezioni formula builder",
        help_text="Scelte staff dal costruttore formula (sorgente, tipo danno, ecc.).",
    )
    elemento_principale = models.ForeignKey(Punteggio, on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'tipo': ELEMENTO})
    caratteristiche = models.ManyToManyField(Punteggio, through='TessituraCaratteristica', related_name="tessiture_utilizzatrici", limit_choices_to={'tipo': CARATTERISTICA})
    statistiche_base = models.ManyToManyField(Statistica, through='TessituraStatisticaBase', blank=True, related_name='tessitura_statistiche_base')
    usa_effetto_temporaneo = models.BooleanField(
        default=False,
        help_text="Se attivo, la tessitura puo generare un effetto runtime temporaneo in Game.",
    )
    abilita_temporanea = models.ForeignKey(
        "Abilita",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tessiture_che_attivano_abilita_temporanea",
        help_text="Abilita da applicare temporaneamente quando la tessitura viene attivata in Game.",
    )
    durata_effetto_secondi = models.PositiveIntegerField(
        default=0,
        help_text="Durata in secondi dell'effetto temporaneo (0 = non attivabile).",
    )
    oggetto_runtime_config = models.JSONField(
        null=True,
        blank=True,
        help_text=(
            "Configurazione oggetto runtime leggero: "
            '{"nome":"...", "slot_key":"melee", "modificatori":[{"stat_sigla":"PV","valore":1,"tipo_modificatore":"ADD"}], '
            '"formula_rules":[]}.'
        ),
    )
    non_acquistabile = models.BooleanField(
        default=False,
        verbose_name="Non acquistabile",
        help_text="Se attivo, la tecnica non compare tra quelle acquistabili dalle tab giocatore.",
    )
    escluso_negozio_ufficiale = models.BooleanField(
        default=False,
        verbose_name="Escluso Accademia",
        help_text="Se attivo, non compare nell'Accademia; solo negozi speciali.",
    )
    non_vendibile = models.BooleanField(
        default=False,
        verbose_name="Non vendibile",
        help_text="Se attivo, non è acquistabile in nessun negozio.",
    )
    proposta_creazione = models.OneToOneField('PropostaTecnica', on_delete=models.SET_NULL, null=True, blank=True, related_name='tessitura_generata', verbose_name="Proposta Originale")
    campagna = models.ForeignKey("Campagna", on_delete=models.PROTECT, related_name="tessiture", default=get_default_campagna_id, db_index=True)

    class Meta: verbose_name = "Tessitura"; verbose_name_plural = "Tessiture"

    def save(self, *args, **kwargs):
        if self.escluso_negozio_ufficiale or self.non_vendibile:
            self.non_acquistabile = True
        super().save(*args, **kwargs)
    
    @property
    def costo_crediti(self):
        """
        Listino catalogo (senza personaggio): livello × valore_base_predefinito
        della stat_costo_acquisto_tessitura sull'aura (fallback 100).

        L'acquisto reale (Accademia) usa calcola_costo_pieno_tecnica_acquisto —
        valore effettivo della statistica sul PG (come creazione/crafting), così
        non si applica un default catalogo stale (es. 10) se in scheda vale 100.
        """
        base = COSTO_PER_MATTONE_TESSITURA
        if self.aura_richiesta and self.aura_richiesta.stat_costo_acquisto_tessitura:
            val = self.aura_richiesta.stat_costo_acquisto_tessitura.valore_base_predefinito
            if val > 0: base = val
        return self.livello * base
        
    @property
    def TestoFormattato(self):
        from .sezioni_condizionali import (
            contesto_formula_tessitura,
            html_sezioni_append,
            html_varianti_manuali_tessitura,
            merge_statistiche_base,
            sezioni_auto_attive,
        )
        stats_raw = self.tessiturastatisticabase_set.select_related('statistica').order_by(
            '-statistica__formula', 'statistica__ordine', 'statistica__nome'
        ).all()
        ctx = contesto_formula_tessitura(self)
        stats = merge_statistiche_base(stats_raw, sezioni_auto_attive(self, None))
        base = formatta_testo_generico(
            self.testo,
            formula=self.formula,
            statistiche_base=stats,
            context=ctx,
        )
        extra = html_sezioni_append(
            self, None, context=ctx, formula=self.formula, statistiche_base=stats_raw
        )
        extra += html_varianti_manuali_tessitura(
            self, None, context=ctx, formula=self.formula, statistiche_base=stats_raw
        )
        return base + extra + formatta_html_costi_attivazione_tessitura(self)
    
class Cerimoniale(Tecnica):
    """
    Nuova tecnica collaborativa basata su descrizioni narrative.
    Richiede Aura e Coralità (CCO).
    """
    prerequisiti = models.TextField("Prerequisiti", blank=True, null=True)
    svolgimento = models.TextField("Svolgimento", blank=True, null=True)
    effetto = models.TextField("Effetto", blank=True, null=True)
    
    caratteristiche = models.ManyToManyField(Punteggio, through='CerimonialeCaratteristica', related_name="cerimoniali_utilizzatori", limit_choices_to={'tipo': CARATTERISTICA})
    proposta_creazione = models.OneToOneField('PropostaTecnica', on_delete=models.SET_NULL, null=True, blank=True, related_name='cerimoniale_generato', verbose_name="Proposta Originale")
    
    liv = models.IntegerField(default=1, verbose_name="Livello")
    mattoni_generici = models.PositiveIntegerField(
        default=0,
        verbose_name="Mattoni generici",
        help_text="Mattoni obbligatori non legati a un'aura specifica; sommati ai componenti per il totale minimo.",
    )
    non_acquistabile = models.BooleanField(
        default=False,
        verbose_name="Non acquistabile",
        help_text="Se attivo, la tecnica non compare tra quelle acquistabili dalle tab giocatore.",
    )
    escluso_negozio_ufficiale = models.BooleanField(
        default=False,
        verbose_name="Escluso Accademia",
        help_text="Se attivo, non compare nell'Accademia; solo negozi speciali.",
    )
    non_vendibile = models.BooleanField(
        default=False,
        verbose_name="Non vendibile",
        help_text="Se attivo, non è acquistabile in nessun negozio.",
    )
    campagna = models.ForeignKey("Campagna", on_delete=models.PROTECT, related_name="cerimoniali", default=get_default_campagna_id, db_index=True)
    
    class Meta: 
        verbose_name = "Cerimoniale"
        verbose_name_plural = "Cerimoniali"

    def save(self, *args, **kwargs):
        if self.escluso_negozio_ufficiale or self.non_vendibile:
            self.non_acquistabile = True
        super().save(*args, **kwargs)

    def totale_mattoni_specifici(self) -> int:
        """Somma dei valori dei componenti (mattoni) legati all'aura."""
        return self.componenti.aggregate(tot=models.Sum('valore'))['tot'] or 0

    def totale_mattoni_minimi(self) -> int:
        """Mattoni specifici + mattoni generici (base per costi e livello suggerito)."""
        return self.totale_mattoni_specifici() + int(self.mattoni_generici or 0)

    # Alias usato da codice/test precedenti
    def totale_mattoni(self) -> int:
        return self.totale_mattoni_minimi()

    @property
    def livello_suggerito(self):
        return livello_suggerito_cerimoniale(self.totale_mattoni_minimi())
    
    @property
    def livello(self):
        # Livello effettivo: scelto a mano dal Master (campo `liv`).
        return self.liv
    
    @property
    def costo_crediti(self):
        """
        Listino catalogo (senza personaggio): totale mattoni minimi ×
        valore_base_predefinito di stat_costo_acquisto_cerimoniale (fallback 100).

        Acquisto reale: calcola_costo_pieno_tecnica_acquisto (valore effettivo PG).
        """
        base = COSTO_PER_MATTONE_CERIMONIALE
        if self.aura_richiesta and self.aura_richiesta.stat_costo_acquisto_cerimoniale:
            val = self.aura_richiesta.stat_costo_acquisto_cerimoniale.valore_base_predefinito
            if val > 0: base = val
        return self.totale_mattoni_minimi() * base
        
    @property
    def TestoFormattato(self):
        # I cerimoniali sono puramente descrittivi, uniamo i campi
        parts = []
        if self.prerequisiti: parts.append(f"<strong>Prerequisiti:</strong> {self.prerequisiti}")
        if self.svolgimento: parts.append(f"<strong>Svolgimento:</strong> {self.svolgimento}")
        if self.effetto: parts.append(f"<strong>Effetto:</strong> {self.effetto}")
        return "<br><br>".join(parts)

class CerimonialeCaratteristica(SyncableModel, models.Model):
    cerimoniale = models.ForeignKey(Cerimoniale, on_delete=models.CASCADE, related_name='componenti')
    caratteristica = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo': CARATTERISTICA})
    valore = models.IntegerField(default=1)
    class Meta: unique_together = ('cerimoniale', 'caratteristica')

class InfusioneCaratteristica(SyncableModel, models.Model):
    infusione = models.ForeignKey(Infusione, on_delete=models.CASCADE, related_name='componenti')
    caratteristica = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo': CARATTERISTICA})
    valore = models.IntegerField(default=1)
    class Meta: unique_together = ('infusione', 'caratteristica')

class TessituraCaratteristica(SyncableModel, models.Model):
    tessitura = models.ForeignKey(Tessitura, on_delete=models.CASCADE, related_name='componenti')
    caratteristica = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo': CARATTERISTICA})
    valore = models.IntegerField(default=1)
    class Meta: unique_together = ('tessitura', 'caratteristica')

class InfusioneStatisticaBase(SyncableModel, models.Model):
    infusione = models.ForeignKey(Infusione, on_delete=models.CASCADE)
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore_base = models.IntegerField(default=0)
    def __str__(self): return f"{self.statistica.nome}: {self.valore_base}"

class TessituraStatisticaBase(SyncableModel, models.Model):
    tessitura = models.ForeignKey(Tessitura, on_delete=models.CASCADE)
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore_base = models.IntegerField(default=0)
    def __str__(self): return f"{self.statistica.nome}: {self.valore_base}"


class InfusioneCostoAttivazione(SyncableModel, models.Model):
    """Risorse consumate all'attivazione dell'oggetto generato (oltre alla carica)."""
    infusione = models.ForeignKey(Infusione, on_delete=models.CASCADE, related_name='costi_attivazione')
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    costo = models.PositiveIntegerField(default=1, verbose_name="Costo")

    class Meta:
        unique_together = ('infusione', 'statistica')
        verbose_name = "Costo attivazione infusione"
        verbose_name_plural = "Costi attivazione infusione"

    def __str__(self):
        return f"{self.statistica.sigla}: -{self.costo}"


class InfusioneSezioneCondizionale(SyncableModel, models.Model):
    """
    Blocco extra (testo + stats) visibile/attivo sull'infusione solo se le
    condizioni JSON sono soddisfatte dal personaggio (stesso schema dei manifesti).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    infusione = models.ForeignKey(
        Infusione, on_delete=models.CASCADE, related_name="sezioni_condizionali"
    )
    ordine = models.PositiveIntegerField(default=0)
    testo = models.TextField("Testo addizionale", blank=True, default="")
    condizioni = models.JSONField(
        default=dict,
        blank=True,
        help_text='Gruppo requisiti AND/OR: {"operator":"AND"|"OR","requisiti":[...]}.',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ordine", "created_at"]
        verbose_name = "Sezione condizionale infusione"
        verbose_name_plural = "Sezioni condizionali infusione"

    def __str__(self):
        return f"Sezione {self.ordine} di {self.infusione_id}"


class InfusioneSezioneStatisticaBase(SyncableModel, models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sezione = models.ForeignKey(
        InfusioneSezioneCondizionale,
        on_delete=models.CASCADE,
        related_name="statistiche_base",
    )
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore_base = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("sezione", "statistica")
        verbose_name = "Statistica base sezione infusione"
        verbose_name_plural = "Statistiche base sezioni infusione"

    def __str__(self):
        return f"{self.statistica}: {self.valore_base}"


class InfusioneSezioneStatistica(SyncableModel, models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sezione = models.ForeignKey(
        InfusioneSezioneCondizionale,
        on_delete=models.CASCADE,
        related_name="modificatori",
    )
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore = stat_modificatore_valore_field()
    tipo_modificatore = models.CharField(
        max_length=3, choices=MODIFICATORE_CHOICES, default=MODIFICATORE_ADDITIVO
    )
    solo_oggetto_ospitante = models.BooleanField(
        "Solo oggetto ospitante",
        default=False,
        help_text="Se attivo, il modificatore vale solo per le formule dell'oggetto, non per il personaggio.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("sezione", "statistica")
        verbose_name = "Modificatore sezione infusione"
        verbose_name_plural = "Modificatori sezioni infusione"

    def __str__(self):
        return f"{self.statistica}: {self.valore}"


SEZIONE_MODALITA_AUTO = "auto"
SEZIONE_MODALITA_MANUALE = "manuale"
SEZIONE_MODALITA_CHOICES = [
    (SEZIONE_MODALITA_AUTO, "Automatica (requisiti del personaggio)"),
    (SEZIONE_MODALITA_MANUALE, "Facoltativa (il giocatore la attiva)"),
]


class TessituraSezioneCondizionale(SyncableModel, models.Model):
    """
    Blocco extra su tessitura: testo + statistiche formula.

    - modalita=auto: si attiva da sola se il PG soddisfa `condizioni`
      (es. Aura Magica > 1).
    - modalita=manuale: il giocatore la accende a mano (etichetta libera);
      `condizioni` resta un eventuale prerequisito automatico.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tessitura = models.ForeignKey(
        Tessitura, on_delete=models.CASCADE, related_name="sezioni_condizionali"
    )
    ordine = models.PositiveIntegerField(default=0)
    modalita = models.CharField(
        max_length=12,
        choices=SEZIONE_MODALITA_CHOICES,
        default=SEZIONE_MODALITA_AUTO,
        db_index=True,
    )
    etichetta = models.CharField(
        max_length=80,
        blank=True,
        default="",
        help_text="Nome della condizione facoltativa (es. Canto, Ballo). Usato anche come flag in {if canto}.",
    )
    testo = models.TextField("Testo addizionale", blank=True, default="")
    condizioni = models.JSONField(
        default=dict,
        blank=True,
        help_text='Gruppo requisiti AND/OR: {"operator":"AND"|"OR","requisiti":[...]}.',
    )
    sostituisci_bersaglio = models.BooleanField(
        default=False,
        help_text="Se attivo, le stats bersaglio di questa sezione (esplos, tocco, …) sostituiscono quelle della formula base.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ordine", "created_at"]
        verbose_name = "Sezione condizionale tessitura"
        verbose_name_plural = "Sezioni condizionali tessitura"

    def __str__(self):
        return f"Sezione {self.ordine} di {self.tessitura_id}"


class TessituraSezioneStatisticaBase(SyncableModel, models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sezione = models.ForeignKey(
        TessituraSezioneCondizionale,
        on_delete=models.CASCADE,
        related_name="statistiche_base",
    )
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore_base = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("sezione", "statistica")
        verbose_name = "Statistica base sezione tessitura"
        verbose_name_plural = "Statistiche base sezioni tessitura"

    def __str__(self):
        return f"{self.statistica}: {self.valore_base}"


class TessituraCostoAttivazione(SyncableModel, models.Model):
    """Risorse consumate all'attivazione runtime della tessitura."""
    tessitura = models.ForeignKey(Tessitura, on_delete=models.CASCADE, related_name='costi_attivazione')
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    costo = models.PositiveIntegerField(default=1, verbose_name="Costo")

    class Meta:
        unique_together = ('tessitura', 'statistica')
        verbose_name = "Costo attivazione tessitura"
        verbose_name_plural = "Costi attivazione tessitura"

    def __str__(self):
        return f"{self.statistica.sigla}: -{self.costo}"


class Manifesto(A_vista):
    """
    Contenuto leggibile via QR. `testo` (da A_vista) può contenere HTML ricco.
    `requisiti_lettura`: lista JSON opzionale per limitare la lettura, es.:
    [{"tipo": "statistica", "sigla": "CCO", "min": 1}, {"tipo": "abilita", "id": 12}]
    Lista vuota = tutti possono leggere.

    `testo_condizionato` + `condizioni_testo`: secondo testo mostrato in aggiunta al
    testo base solo se lo scanner soddisfa il gruppo AND/OR di requisiti, es.:
    {"operator": "AND", "requisiti": [{"tipo": "statistica", "sigla": "INT", "min": 3}]}

    Opzionale: `audio_file` / `video_file` / `immagine_file` riprodotti sul telefono
    alla scansione (oltre o al posto del testo). Nel DB resta solo il path relativo;
    i file fisici viaggiano con rsync (`make sync-media`). Il gate minigioco resta su QrCode.

    `non_salvabile`: se True il giocatore non può archiviare il contenuto in «Serie e testi».
    """

    requisiti_lettura = models.JSONField(
        default=list,
        blank=True,
        help_text="Requisiti opzionali (statistica per sigla o abilità per id). Vuoto = accesso libero.",
    )
    non_salvabile = models.BooleanField(
        default=False,
        help_text="Se True, il giocatore non può salvare questo manifesto nell'archivio Serie e testi.",
    )
    testo_condizionato = models.TextField(
        blank=True,
        default="",
        help_text="HTML mostrato in aggiunta al testo base se le condizioni_testo sono soddisfatte.",
    )
    condizioni_testo = models.JSONField(
        default=dict,
        blank=True,
        help_text='Gruppo requisiti AND/OR: {"operator":"AND"|"OR","requisiti":[...]}. Vuoto = nessun testo condizionale.',
    )
    audio_file = models.FileField(
        upload_to="manifesti/audio/%Y/%m/",
        null=True,
        blank=True,
        validators=[
            FileExtensionValidator(allowed_extensions=["mp3", "m4a", "aac", "ogg", "wav", "opus"]),
        ],
        help_text="Audio opzionale (mp3/m4a/ogg…). Riprodotto alla scansione se il PG può leggere.",
    )
    video_file = models.FileField(
        upload_to="manifesti/video/%Y/%m/",
        null=True,
        blank=True,
        validators=[
            FileExtensionValidator(allowed_extensions=["mp4", "webm", "mov", "m4v"]),
        ],
        help_text="Video opzionale (mp4/webm…). Preferire file compressi: sync via rsync.",
    )
    immagine_file = models.ImageField(
        upload_to="manifesti/immagini/%Y/%m/",
        null=True,
        blank=True,
        validators=[
            FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png", "webp", "gif"]),
        ],
        help_text="Immagine opzionale mostrata alla scansione con testo/audio/video. Compressa al salvataggio.",
    )

    def __str__(self):
        return f"Manifesto: {self.nome}"

    def save(self, *args, **kwargs):
        # Sottoscala l'immagine solo se è un upload nuovo (file in memoria / non ancora su disco).
        if self.immagine_file and getattr(self.immagine_file, "file", None) is not None:
            from personaggi.media_images import optimize_uploaded_image

            try:
                # Evita ricomprimere a ogni save se il path è già un JPEG ottimizzato su storage
                # e non c'è un nuovo upload: DRF passa InMemory/TemporaryUploadedFile.
                name = getattr(self.immagine_file, "name", "") or ""
                is_new_upload = hasattr(self.immagine_file, "content_type") or not name.startswith(
                    "manifesti/immagini/"
                )
                if is_new_upload:
                    self.immagine_file = optimize_uploaded_image(self.immagine_file)
            except Exception:
                pass
        super().save(*args, **kwargs)

TIPO_NODO_MINORE = "MIN"
TIPO_NODO_MAGGIORE = "MAG"
TIPO_NODO_CHOICES = [
    (TIPO_NODO_MINORE, "Nodo minore"),
    (TIPO_NODO_MAGGIORE, "Nodo maggiore"),
]

NODO_REWARD_POOL = "POOL"
NODO_REWARD_CREDITI = "CRDT"
NODO_REWARD_TIPO_CHOICES = [
    (NODO_REWARD_POOL, "Pool statistica"),
    (NODO_REWARD_CREDITI, "Crediti"),
]


class NodoRewardConfig(SyncableModel, models.Model):
    """
    Configurazione riusabile dei reward nodo per era.
    Un Nodo può agganciarsi a questa configurazione; in assenza, si usa fallback hardcoded.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    nome = models.CharField(max_length=120)
    descrizione = models.TextField(blank=True, default="")
    campagna = models.ForeignKey(
        "Campagna",
        on_delete=models.PROTECT,
        related_name="nodo_reward_configs",
        default=get_default_campagna_id,
        db_index=True,
    )
    attiva = models.BooleanField(default=True)
    prob_minore_to_maggiore = models.PositiveSmallIntegerField(
        default=10,
        help_text="Probabilità % che dopo una scansione un nodo MINORE diventi MAGGIORE.",
    )
    prob_maggiore_to_minore = models.PositiveSmallIntegerField(
        default=90,
        help_text="Probabilità % che dopo una scansione un nodo MAGGIORE diventi MINORE.",
    )
    cooldown_minuti_min = models.PositiveSmallIntegerField(
        default=5,
        help_text="Cooldown minimo (minuti) dopo scansione nodo.",
    )
    cooldown_minuti_max = models.PositiveSmallIntegerField(
        default=25,
        help_text="Cooldown massimo (minuti) dopo scansione nodo.",
    )

    class Meta:
        verbose_name = "Configurazione reward nodo"
        verbose_name_plural = "Configurazioni reward nodo"
        ordering = ["nome"]

    def __str__(self):
        return self.nome

    def clean(self):
        if self.prob_minore_to_maggiore < 0 or self.prob_minore_to_maggiore > 100:
            raise ValidationError("prob_minore_to_maggiore deve essere tra 0 e 100.")
        if self.prob_maggiore_to_minore < 0 or self.prob_maggiore_to_minore > 100:
            raise ValidationError("prob_maggiore_to_minore deve essere tra 0 e 100.")
        if self.cooldown_minuti_min < 1:
            raise ValidationError("cooldown_minuti_min deve essere almeno 1.")
        if self.cooldown_minuti_max < self.cooldown_minuti_min:
            raise ValidationError("cooldown_minuti_max deve essere >= cooldown_minuti_min.")


class NodoRewardRegolaEra(SyncableModel, models.Model):
    """
    Regola reward per una specifica era, legata a una configurazione nodo.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    config = models.ForeignKey(
        "NodoRewardConfig",
        on_delete=models.CASCADE,
        related_name="regole_era",
    )
    era = models.ForeignKey(
        "Era",
        on_delete=models.CASCADE,
        related_name="nodo_reward_regole",
    )
    tipo_reward = models.CharField(
        max_length=4,
        choices=NODO_REWARD_TIPO_CHOICES,
        default=NODO_REWARD_POOL,
        db_index=True,
    )
    statistica_pool = models.ForeignKey(
        "Statistica",
        on_delete=models.PROTECT,
        related_name="nodo_reward_regole",
        null=True,
        blank=True,
        limit_choices_to={"is_risorsa_pool": True},
        help_text="Richiesta quando tipo_reward = Pool statistica.",
    )
    delta_base = models.IntegerField(
        default=1,
        help_text="Valore base: con nodo MAGGIORE verrà moltiplicato x2.",
    )

    class Meta:
        verbose_name = "Regola reward nodo per era"
        verbose_name_plural = "Regole reward nodo per era"
        unique_together = [("config", "era")]
        ordering = ["config__nome", "era__ordine", "era__nome"]

    def __str__(self):
        return f"{self.config.nome} - {self.era.nome}"

    def clean(self):
        if self.tipo_reward == NODO_REWARD_POOL and not self.statistica_pool_id:
            raise ValidationError("Se tipo reward è POOL devi selezionare una statistica pool.")
        if self.tipo_reward == NODO_REWARD_CREDITI and self.statistica_pool_id:
            raise ValidationError("Per reward crediti non devi impostare statistica pool.")


class Nodo(A_vista):
    """
    Nodo QR con reward era-specifica.
    Dopo ogni scansione va in cooldown (random 5-25 minuti) e muta stato:
    10% MAGGIORE, 90% MINORE.
    """

    tipo_nodo = models.CharField(max_length=3, choices=TIPO_NODO_CHOICES, default=TIPO_NODO_MINORE, db_index=True)
    disponibile_dal = models.DateTimeField(null=True, blank=True, db_index=True)
    ultima_scansione_at = models.DateTimeField(null=True, blank=True)
    foto_posizione = models.ImageField(
        upload_to="nodi/",
        null=True,
        blank=True,
        help_text="Foto di riferimento posizione nodo (salvata in bassa risoluzione).",
    )
    campagna = models.ForeignKey(
        "Campagna",
        on_delete=models.PROTECT,
        related_name="nodi",
        default=get_default_campagna_id,
        db_index=True,
    )
    reward_config = models.ForeignKey(
        "NodoRewardConfig",
        on_delete=models.PROTECT,
        related_name="nodi",
        null=True,
        blank=True,
        help_text="Se valorizzata, usa le regole DB per era. Se vuota, fallback hardcoded legacy.",
    )

    class Meta:
        verbose_name = "Nodo (QR)"
        verbose_name_plural = "Nodi (QR)"

    def __str__(self):
        return f"Nodo: {self.nome} ({self.get_tipo_nodo_display()})"

    def save(self, *args, **kwargs):
        """
        Comprimi la foto posizione in bassa risoluzione per uso staff.
        """
        if self.foto_posizione and Image is not None:
            try:
                self.foto_posizione.open("rb")
                img = Image.open(self.foto_posizione)
                if img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")
                img.thumbnail((960, 960))
                out = BytesIO()
                img.save(out, format="JPEG", quality=60, optimize=True)
                out.seek(0)
                original_name = os.path.basename(self.foto_posizione.name or "nodo.jpg")
                base, _ext = os.path.splitext(original_name)
                self.foto_posizione.save(f"{base}.jpg", ContentFile(out.read()), save=False)
            except Exception:
                # Fallback: manteniamo il file originale se la conversione fallisce.
                pass
        super().save(*args, **kwargs)

class Inventario(A_vista):
    # Nome distinto da Personaggio.crediti_deposito (property sul saldo PG).
    crediti_deposito_contenuti = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
        verbose_name="Crediti deposito contenuti",
        help_text="Crediti (conto deposito) prelevabili da chi scansiona questo inventario QR non-PG.",
    )

    class Meta: verbose_name = "Inventario"; verbose_name_plural = "Inventari"
    def __str__(self): return f"Inventario: {self.nome}"
    def get_oggetti(self, data=None):
        if data is None: data = timezone.now()
        return Oggetto.objects.filter(tracciamento_inventario__inventario=self, tracciamento_inventario__data_inizio__lte=data, tracciamento_inventario__data_fine__isnull=True)

    def get_consumabili(self):
        return self.consumabili_contenuti.all().order_by("-created_at", "nome")


class ConsumabileInInventario(SyncableModel, models.Model):
    """
    Consumabile (tipicamente da tessitura alchemica) contenuto in un inventario QR non-PG.
    Alla presa diventa ConsumabilePersonaggio sul PG scanner.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    inventario = models.ForeignKey(
        Inventario,
        on_delete=models.CASCADE,
        related_name="consumabili_contenuti",
    )
    tessitura = models.ForeignKey(
        "Tessitura",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="consumabili_in_inventari",
        help_text="Tessitura di origine (Ad hoc / Alchimia), se nota.",
    )
    nome = models.CharField(max_length=200)
    descrizione = models.TextField(blank=True, default="")
    formula = models.TextField(blank=True, null=True, default=DEFAULT_WEAVE_FORMULA_TEMPLATE)
    utilizzi_rimanenti = models.PositiveIntegerField(default=1)
    data_scadenza = models.DateField(null=True, blank=True)

    class Meta:
        verbose_name = "Consumabile in inventario QR"
        verbose_name_plural = "Consumabili in inventario QR"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.nome} x{self.utilizzi_rimanenti} @ {self.inventario_id}"

class OggettoInInventario(SyncableModel, models.Model):
    oggetto = models.ForeignKey('Oggetto', on_delete=models.CASCADE, related_name="tracciamento_inventario")
    inventario = models.ForeignKey(Inventario, on_delete=models.CASCADE, related_name="tracciamento_oggetti")
    data_inizio = models.DateTimeField(default=timezone.now)
    data_fine = models.DateTimeField(null=True, blank=True)
    class Meta: ordering = ['-data_inizio']

class TipologiaPersonaggio(SyncableModel, models.Model):
    nome = models.CharField(max_length=100, unique=True, default="Standard")
    crediti_iniziali = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    caratteristiche_iniziali = models.IntegerField(default=8)
    giocante = models.BooleanField(default=True)
    class Meta: verbose_name="Tipologia Personaggio"
    def __str__(self): return self.nome

class Era(SyncableModel, models.Model):
    nome = models.CharField(max_length=120, unique=True)
    abbreviazione = models.CharField(max_length=30, blank=True, default="")
    descrizione_breve = models.CharField(max_length=280, blank=True, default="")
    descrizione = models.TextField(blank=True, default="")
    difetto_interpretativo_titolo = models.CharField(max_length=140, blank=True, default="")
    difetto_interpretativo_testo = models.TextField(blank=True, default="")
    abilita = models.ManyToManyField("Abilita", through="EraAbilita", related_name="ere_collegate", blank=True)
    ordine = models.PositiveIntegerField(default=0)
    attiva = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Era"
        verbose_name_plural = "Ere"
        ordering = ["ordine", "nome"]

    def __str__(self):
        return self.nome


class Regione(SyncableModel, models.Model):
    nome = models.CharField(max_length=120, unique=True)
    sigla = models.CharField(max_length=20, blank=True, default="")
    descrizione = models.TextField(blank=True, default="")
    abilita = models.ManyToManyField("Abilita", through="RegioneAbilita", related_name="regioni_collegate", blank=True)
    ordine = models.PositiveIntegerField(default=0)
    attiva = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Regione"
        verbose_name_plural = "Regioni"
        ordering = ["ordine", "nome"]

    def __str__(self):
        return self.nome


class Prefettura(SyncableModel, models.Model):
    era = models.ForeignKey("Era", on_delete=models.CASCADE, related_name="prefetture")
    regione = models.ForeignKey("Regione", on_delete=models.SET_NULL, related_name="prefetture", null=True, blank=True)
    nome = models.CharField(max_length=120)
    descrizione = models.TextField(blank=True, default="")
    ordine = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "Prefettura"
        verbose_name_plural = "Prefetture"
        ordering = ["era__ordine", "ordine", "nome"]
        unique_together = [["era", "nome"]]

    def __str__(self):
        return f"{self.nome} ({self.era.nome})"


class EraAbilita(SyncableModel, models.Model):
    era = models.ForeignKey("Era", on_delete=models.CASCADE, related_name="ere_abilita")
    abilita = models.ForeignKey("Abilita", on_delete=models.CASCADE, related_name="abilita_era")
    is_default = models.BooleanField(
        default=False,
        verbose_name="Assegna in automatico al personaggio",
        help_text="Se attivo, l'abilità viene aggiunta quando il personaggio seleziona questa era.",
    )
    ordine = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "Abilità Era"
        verbose_name_plural = "Abilità Ere"
        ordering = ["ordine", "abilita__nome"]
        unique_together = [["era", "abilita"]]

    def __str__(self):
        return f"{self.era.nome} -> {self.abilita.nome}"


class RegioneAbilita(SyncableModel, models.Model):
    regione = models.ForeignKey("Regione", on_delete=models.CASCADE, related_name="regioni_abilita")
    abilita = models.ForeignKey("Abilita", on_delete=models.CASCADE, related_name="abilita_regione")
    is_default = models.BooleanField(
        default=False,
        verbose_name="Assegna in automatico al personaggio",
        help_text="Se attivo, l'abilità viene aggiunta quando il personaggio seleziona una prefettura di questa regione.",
    )
    ordine = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "Abilità Regione"
        verbose_name_plural = "Abilità Regioni"
        ordering = ["ordine", "abilita__nome"]
        unique_together = [["regione", "abilita"]]

    def __str__(self):
        return f"{self.regione.nome} -> {self.abilita.nome}"


class CarrieraAbilita(SyncableModel, models.Model):
    carriera = models.ForeignKey("Carriera", on_delete=models.CASCADE, related_name="carriere_abilita")
    abilita = models.ForeignKey("Abilita", on_delete=models.CASCADE, related_name="abilita_carriera")
    is_default = models.BooleanField(
        default=True,
        verbose_name="Assegna in automatico ai membri",
        help_text="Se attivo, l'abilità viene aggiunta ai personaggi con membership attiva su questa carriera/KORP.",
    )
    ordine = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "Abilità Carriera"
        verbose_name_plural = "Abilità Carriere"
        ordering = ["ordine", "abilita__nome"]
        unique_together = [["carriera", "abilita"]]

    def __str__(self):
        return f"{self.carriera.nome} -> {self.abilita.nome}"


PERSONAGGIO_ABILITA_ORIGINE_ACQUISTO = "acquisto"
PERSONAGGIO_ABILITA_ORIGINE_ERA_DEFAULT = "era_default"
PERSONAGGIO_ABILITA_ORIGINE_REGIONE_DEFAULT = "regione_default"
PERSONAGGIO_ABILITA_ORIGINE_CARRIERA_DEFAULT = "carriera_default"


def get_default_tipologia():
    """
    Default per FK tipologia su Personaggio (usato dalla migrazione 0019).

    Non usare l'ORM: durante migrate il modello TipologiaPersonaggio include gia'
    i campi sync (SyncableModel) ma la tabella DB puo' non averli ancora, e la
    SELECT fallirebbe con UndefinedColumn. Qui usiamo solo colonne realmente presenti.
    """
    from django.db import connection
    from django.utils import timezone
    import uuid

    table = "personaggi_tipologiapersonaggio"
    with connection.cursor() as cursor:
        cursor.execute(
            f'SELECT "id" FROM "{table}" WHERE "nome" = %s LIMIT 1',
            ["Standard"],
        )
        row = cursor.fetchone()
        if row:
            return row[0]

        cursor.execute(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = %s
              AND column_name = 'sync_id'
            LIMIT 1
            """,
            [table],
        )
        has_sync_id = cursor.fetchone() is not None

        if has_sync_id:
            cursor.execute(
                f"""
                INSERT INTO "{table}"
                    ("nome", "crediti_iniziali", "caratteristiche_iniziali", "giocante", "sync_id", "updated_at")
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING "id"
                """,
                ["Standard", 0, 8, True, uuid.uuid4(), timezone.now()],
            )
        else:
            cursor.execute(
                f"""
                INSERT INTO "{table}"
                    ("nome", "crediti_iniziali", "caratteristiche_iniziali", "giocante")
                VALUES (%s, %s, %s, %s)
                RETURNING "id"
                """,
                ["Standard", 0, 8, True],
            )
        return cursor.fetchone()[0]

class PuntiCaratteristicaMovimento(SyncableModel, models.Model):
    personaggio = models.ForeignKey('Personaggio', on_delete=models.CASCADE, related_name="movimenti_pc")
    importo = models.IntegerField()
    descrizione = models.CharField(max_length=200)
    data = models.DateTimeField(default=timezone.now)
    class Meta: verbose_name="Movimento PC"; ordering=['-data']

class CreditoMovimento(SyncableModel, models.Model):
    CONTO_CORRENTE = "CORRENTE"
    CONTO_DEPOSITO = "DEPOSITO"
    CONTO_CHOICES = [
        (CONTO_CORRENTE, "Conto corrente"),
        (CONTO_DEPOSITO, "Conto di deposito"),
    ]

    personaggio = models.ForeignKey('Personaggio', on_delete=models.CASCADE, related_name="movimenti_credito")
    importo = models.DecimalField(max_digits=10, decimal_places=2)
    descrizione = models.CharField(max_length=200)
    data = models.DateTimeField(default=timezone.now)
    conto = models.CharField(
        max_length=16,
        choices=CONTO_CHOICES,
        default=CONTO_CORRENTE,
        db_index=True,
        help_text="Conto corrente (stipendio) o deposito (altri guadagni / ex-riserva).",
    )
    evento = models.ForeignKey(
        "gestione_plot.Evento",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movimenti_credito",
        db_index=True,
    )

    class Meta:
        ordering = ["-data"]
    
class PersonaggioLog(SyncableModel, models.Model):
    personaggio = models.ForeignKey('Personaggio', on_delete=models.CASCADE, related_name="log_eventi")
    data = models.DateTimeField(default=timezone.now)
    testo_log = models.TextField()
    class Meta: ordering=['-data']


class RisorsaStatisticaMovimento(SyncableModel, models.Model):
    """Movimenti sui pool di risorse statistiche (sync-friendly)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    personaggio = models.ForeignKey('Personaggio', on_delete=models.CASCADE, related_name='movimenti_risorsa_stat')
    statistica_sigla = models.CharField(max_length=3, db_index=True)
    importo = models.IntegerField()
    descrizione = models.CharField(max_length=240)
    tipo_movimento = models.CharField(max_length=3, choices=RISORSA_MOV_CHOICES, default=RISORSA_MOV_CONSUMO)
    data = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-data']
        verbose_name = 'Movimento risorsa statistica'
        verbose_name_plural = 'Movimenti risorse statistiche'


class EffettoRisorsaTemporaneo(SyncableModel, models.Model):
    """
    Modificatori temporanei attivati consumando un punto risorsa (es. effetto Fortuna).
    Scadenza valutata in modificatori_calcolati.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    personaggio = models.ForeignKey('Personaggio', on_delete=models.CASCADE, related_name='effetti_risorsa_temp')
    statistica_risorsa_sigla = models.CharField(max_length=3)
    abilita = models.ForeignKey('Abilita', on_delete=models.SET_NULL, null=True, blank=True, related_name='effetti_risorsa_generati')
    durata_tipo = models.CharField(max_length=3, choices=RISORSA_DURATA_CHOICES, default=RISORSA_DURATA_ORA_1)
    scadenza = models.DateTimeField(db_index=True)
    modifiche = models.JSONField(
        default=list,
        blank=True,
        help_text='Lista di {"stat_sigla":"PV","valore":1,"tipo_modificatore":"ADD"|"MOL"}',
    )

    class Meta:
        ordering = ['-scadenza']
        verbose_name = 'Effetto risorsa temporaneo'
        verbose_name_plural = 'Effetti risorsa temporanei'


class TessituraEffettoRuntime(SyncableModel, models.Model):
    """Runtime temporaneo attivato da una tessitura posseduta dal personaggio."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    personaggio = models.ForeignKey('Personaggio', on_delete=models.CASCADE, related_name='tessiture_runtime_attive')
    tessitura = models.ForeignKey('Tessitura', on_delete=models.CASCADE, related_name='runtime_attivi')
    abilita_temporanea = models.ForeignKey(
        'Abilita',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='runtime_tessitura_generati',
    )
    attivata_da = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='runtime_tessitura_attivati')
    inizio = models.DateTimeField(default=timezone.now, db_index=True)
    fine = models.DateTimeField(db_index=True)
    is_attivo = models.BooleanField(default=True, db_index=True)
    motivo_fine = models.CharField(max_length=40, blank=True, default="")
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['-fine']
        verbose_name = 'Runtime tessitura'
        verbose_name_plural = 'Runtime tessiture'


class TessituraOggettoRuntime(SyncableModel, models.Model):
    """Oggetto leggero runtime agganciato a un effetto tessitura."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    effetto_runtime = models.OneToOneField(
        'TessituraEffettoRuntime',
        on_delete=models.CASCADE,
        related_name='oggetto_runtime',
    )
    nome = models.CharField(max_length=120)
    slot_key = models.CharField(max_length=20, db_index=True)
    equipaggiato = models.BooleanField(default=True, db_index=True)
    config_modificatori = models.JSONField(default=list, blank=True)
    config_formule = models.JSONField(default=list, blank=True)
    config_cariche = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['-updated_at']
        verbose_name = 'Oggetto runtime tessitura'
        verbose_name_plural = 'Oggetti runtime tessitura'


class RecuperoRisorsaAttivo(SyncableModel, models.Model):
    """
    Stato runtime del recupero automatico per una risorsa pool di un personaggio.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    personaggio = models.ForeignKey('Personaggio', on_delete=models.CASCADE, related_name='recuperi_risorsa_attivi')
    statistica_sigla = models.CharField(max_length=3, db_index=True)
    started_at = models.DateTimeField(default=timezone.now)
    next_tick_at = models.DateTimeField(db_index=True)
    interval_seconds = models.PositiveIntegerField(default=300)
    step = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True, db_index=True)
    pause_started_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Recupero risorsa attivo'
        verbose_name_plural = 'Recuperi risorsa attivi'
        unique_together = [('personaggio', 'statistica_sigla')]


def calcola_scadenza_effetto_risorsa(durata_tipo):
    """Calcola datetime di scadenza per un effetto legato al consumo di una risorsa."""
    try:
        from gestione_plot.models import Evento
    except Exception:
        Evento = None  # type: ignore
    now = timezone.now()
    if durata_tipo == RISORSA_DURATA_ORA_1:
        return now + timedelta(hours=1)
    if durata_tipo == RISORSA_DURATA_GIORNO:
        d = timezone.localdate()
        end_local = datetime.combine(d, dt_time(23, 59, 59))
        if timezone.is_naive(end_local):
            end_local = timezone.make_aware(end_local, timezone.get_current_timezone())
        return end_local if end_local > now else now + timedelta(seconds=1)
    if durata_tipo == RISORSA_DURATA_EVENTO and Evento is not None:
        ev = (
            Evento.objects.filter(data_inizio__lte=now, data_fine__gte=now)
            .order_by('-data_inizio')
            .first()
        )
        if ev:
            return ev.data_fine
    return now + timedelta(hours=1)

# class OggettoElemento(models.Model):
#     oggetto = models.ForeignKey('Oggetto', on_delete=models.CASCADE)
#     elemento = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo': ELEMENTO})
    
class OggettoCaratteristica(SyncableModel, models.Model):
    oggetto = models.ForeignKey('Oggetto', on_delete=models.CASCADE, related_name='componenti')
    caratteristica = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo': CARATTERISTICA})
    valore = models.IntegerField(default=1)
    
    class Meta:
        unique_together = ('oggetto', 'caratteristica')
        verbose_name = "Caratteristica Oggetto"
        verbose_name_plural = "Caratteristiche Oggetto"

class OggettoStatistica(CondizioneStatisticaMixin):
    oggetto = models.ForeignKey('Oggetto', on_delete=models.CASCADE)
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore = stat_modificatore_valore_field()
    tipo_modificatore = models.CharField(max_length=3, choices=MODIFICATORE_CHOICES, default=MODIFICATORE_ADDITIVO)
    class Meta: unique_together = ('oggetto', 'statistica')
    def __str__(self): return f"{self.statistica.nome}: {self.valore}"

class OggettoStatisticaBase(SyncableModel, models.Model):
    oggetto = models.ForeignKey('Oggetto', on_delete=models.CASCADE)
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore_base = models.IntegerField(default=0)
    class Meta: unique_together = ('oggetto', 'statistica')
    def __str__(self): return f"{self.statistica.nome}: {self.valore_base}"

class PersonaggioStatisticaBase(SyncableModel, models.Model):
    """
    Valori base delle statistiche per il personaggio.
    Questi sono valori intrinseci del personaggio, separati dalle abilità.
    Salviamo solo gli override rispetto al valore_base_predefinito della statistica
    (modello "sparse"): se il record manca, vale il default della statistica.
    """
    personaggio = models.ForeignKey('Personaggio', on_delete=models.CASCADE, related_name='personaggiostatisticabase_set')
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE, related_name="personaggi_che_hanno_base")
    valore_base = models.IntegerField(default=0)
    
    class Meta: 
        verbose_name = "Statistica Base Personaggio"
        verbose_name_plural = "Statistiche Base Personaggio"
        unique_together = ('personaggio', 'statistica')
    
    def __str__(self): 
        return f"{self.personaggio.nome} - {self.statistica.nome}: {self.valore_base}"

class QrCode(SyncableModel, models.Model):
    id = models.CharField(primary_key=True, max_length=14, default=generate_short_id, editable=False)
    data_creazione = models.DateTimeField(auto_now_add=True)
    testo = models.TextField(blank=True, null=True)
    vista = models.OneToOneField(A_vista, blank=True, null=True, on_delete=models.SET_NULL)
    usi_max = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="Usi massimi",
        help_text=(
            "Quante volte il contenuto può essere preso/appreso (o accreditato) prima che il QR si svuoti. "
            "Vuoto = illimitato."
        ),
    )
    usi_consumati = models.PositiveIntegerField(
        default=0,
        verbose_name="Usi consumati",
        help_text="Contatore acquisizioni/prelievi già effettuati su questo QR.",
    )
    inventario_presente = models.BooleanField(
        default=False,
        help_text="Flag inventario QR staff: presente all'ultimo inventario.",
    )
    inventario_colore_codice = models.CharField(
        max_length=7,
        blank=True,
        default="",
        help_text="Colore del codice QR rilevato durante inventario (HEX, es. #FFFFFF).",
    )
    inventario_colore_sfondo = models.CharField(
        max_length=7,
        blank=True,
        default="",
        help_text="Colore sfondo QR rilevato durante inventario (HEX, es. #000000).",
    )
    stl_creato = models.BooleanField(
        default=False,
        verbose_name="STL creato",
        help_text="Indica se il file STL associato al QR è stato generato.",
    )
    qr_stampato = models.BooleanField(
        default=False,
        verbose_name="QR stampato",
        help_text="Indica se il codice QR fisico è stato stampato.",
    )
    _QR_ID_SAVE_MAX_ATTEMPTS = 32

    @staticmethod
    def _integrity_error_is_retriable_id_conflict(exc):
        """Riprova solo su collisione PK/unique (23505), non su NOT NULL o altri vincoli."""
        cause = getattr(exc, "__cause__", None)
        pgcode = getattr(cause, "pgcode", None) or getattr(cause, "sqlstate", None)
        return pgcode == "23505"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            super().save(*args, **kwargs)
            return

        last_error = None
        for attempt in range(self._QR_ID_SAVE_MAX_ATTEMPTS):
            try:
                super().save(*args, **kwargs)
                return
            except IntegrityError as exc:
                if not self._integrity_error_is_retriable_id_conflict(exc):
                    raise
                last_error = exc
                self.id = generate_short_id()
                if attempt >= 7:
                    self.sync_id = uuid.uuid4()
        raise last_error
        
# --- NUOVI MODELLI PER GESTIONE TIMER (PUNTO A) ---

class TipologiaTimer(SyncableModel, models.Model):
    """
    Definisce le categorie di timer (es. Protezione, Riposo) e il loro comportamento.
    """
    nome = models.CharField(max_length=50, unique=True)
    alert_suono = models.BooleanField(
        default=False, 
        verbose_name="Alert Sonoro", 
        help_text="Riproduce un suono alla scadenza su tutti i client"
    )
    notifica_push = models.BooleanField(
        default=False, 
        verbose_name="Notifica App", 
        help_text="Invia una notifica di sistema al termine del countdown"
    )
    messaggio_in_app = models.BooleanField(
        default=True, 
        verbose_name="Messaggio Scadenza", 
        help_text="Mostra un messaggio in-app quando il timer scade"
    )

    class Meta:
        verbose_name = "Tipologia Timer"
        verbose_name_plural = "Tipologie Timer"

    def __str__(self):
        return self.nome


class TimerQrCode(SyncableModel, models.Model):
    """
    Estensione del modello QrCode per gestire i timer.
    Collega un codice fisico a una durata e una tipologia.
    """
    qr_code = models.OneToOneField(
        'QrCode', 
        on_delete=models.CASCADE, 
        related_name='configurazione_timer'
    )
    tipologia = models.ForeignKey(
        TipologiaTimer, 
        on_delete=models.CASCADE, 
        related_name='qr_collegati'
    )
    durata_secondi = models.PositiveIntegerField(
        default=60, 
        verbose_name="Durata Countdown (secondi)"
    )
    ultima_attivazione = models.DateField(
        null=True, 
        blank=True, 
        verbose_name="Data Ultima Attivazione"
    )

    class Meta:
        verbose_name = "Configurazione Timer QR"
        verbose_name_plural = "Configurazioni Timer QR"

    def __str__(self):
        return f"Timer {self.tipologia.nome} ({self.durata_secondi}s) - QR: {self.qr_code.id}"


class StatoTimerAttivo(SyncableModel, models.Model):
    """
    Modello di runtime per sincronizzare i timer attivi tra tutte le istanze della app.
    Esiste un solo record per TipologiaTimer se il timer è attivo.
    """
    tipologia = models.OneToOneField(
        TipologiaTimer, 
        on_delete=models.CASCADE, 
        related_name='stato_corrente'
    )
    data_fine = models.DateTimeField(verbose_name="Data e Ora Scadenza")

    class Meta:
        verbose_name = "Stato Timer Attivo"
        verbose_name_plural = "Stati Timer Attivi"

    @property
    def secondi_rimanenti(self):
        """Calcola i secondi mancanti rispetto ad ora."""
        delta = self.data_fine - timezone.now()
        return max(0, int(delta.total_seconds()))

    def __str__(self):
        return f"{self.tipologia.nome} - Fine: {self.data_fine}"


# --- Sessione doppia scansione inventario (non personaggio) ---
INVENTARIO_QR_ATTESA_SECONDI = 30


class QrInventarioScanSession(SyncableModel, models.Model):
    """
    Prima scansione QR inventario: crea sessione; dopo INVENTARIO_QR_ATTESA_SECONDI
    la seconda scansione dello stesso QR (stesso utente/PG) sblocca il payload completo.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="qr_inventario_sessions")
    personaggio = models.ForeignKey(
        "Personaggio",
        on_delete=models.CASCADE,
        related_name="qr_inventario_sessions",
    )
    qr_code = models.ForeignKey("QrCode", on_delete=models.CASCADE, related_name="inventario_scan_sessions")
    inventario = models.ForeignKey("Inventario", on_delete=models.CASCADE, related_name="qr_scan_sessions")
    first_scan_at = models.DateTimeField(auto_now_add=True)
    confermato_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Sessione scansione inventario QR"
        verbose_name_plural = "Sessioni scansione inventario QR"
        indexes = [
            models.Index(fields=["user", "qr_code", "confermato_at"]),
            models.Index(fields=["personaggio", "qr_code"]),
        ]


def _default_tipi_minigioco_qr():
    return [
        "sliding_puzzle",
        "memory",
        "rotate_tiles",
        "simon",
        "pattern_lock",
        "pipe_connect",
        "wire_match",
        "tap_order",
    ]


class MinigiocoQrConfig(SyncableModel, models.Model):
    """Configurazione minigioco opzionale sul singolo QrCode fisico."""

    TIPO_SLIDING = "sliding_puzzle"
    TIPO_MEMORY = "memory"
    TIPO_ROTATE = "rotate_tiles"
    TIPO_SIMON = "simon"
    TIPO_PATTERN = "pattern_lock"
    TIPO_PIPE = "pipe_connect"
    TIPO_WIRE = "wire_match"
    TIPO_TAP_ORDER = "tap_order"
    TIPO_CHOICES = (
        (TIPO_SLIDING, "Sliding puzzle"),
        (TIPO_MEMORY, "Memory"),
        (TIPO_ROTATE, "Tessere rotabili"),
        (TIPO_SIMON, "Sequenza (Simon)"),
        (TIPO_PATTERN, "Pattern lock"),
        (TIPO_PIPE, "Collega i tubi"),
        (TIPO_WIRE, "Collega i fili"),
        (TIPO_TAP_ORDER, "Tocca in ordine"),
    )
    TIPI_DEFAULT = [
        TIPO_SLIDING,
        TIPO_MEMORY,
        TIPO_ROTATE,
        TIPO_SIMON,
        TIPO_PATTERN,
        TIPO_PIPE,
        TIPO_WIRE,
        TIPO_TAP_ORDER,
    ]

    TIMER_ATTIVA = "attiva_qr"
    TIMER_BLOCCA = "blocca_qr"
    TIMER_RESET = "reset_minigioco"
    TIMER_SAZIONE_CHOICES = (
        (TIMER_ATTIVA, "Attiva il QR"),
        (TIMER_BLOCCA, "Blocca il QR (non riattivabile)"),
        (TIMER_RESET, "Reset minigioco"),
    )

    SBLOCCO_OGNI_SCANSIONE = "ogni_scansione"
    SBLOCCO_PERMANENTE = "permanente"
    SBLOCCO_TEMPORANEO = "temporaneo"
    SBLOCCO_CHOICES = (
        (SBLOCCO_OGNI_SCANSIONE, "Minigioco a ogni scansione"),
        (SBLOCCO_PERMANENTE, "Una volta risolto, per sempre"),
        (SBLOCCO_TEMPORANEO, "Sblocco temporaneo (N secondi)"),
    )

    qr_code = models.OneToOneField(
        "QrCode",
        on_delete=models.CASCADE,
        related_name="configurazione_minigioco",
    )
    sezione_attiva = models.BooleanField(
        default=False,
        help_text="Se True, la sezione minigiochi governa l'accesso al QR (requisiti + minigioco opzionale).",
    )
    attivo = models.BooleanField(
        default=False,
        help_text="Se True (con sezione attiva), richiede il minigioco prima dell'effetto QR.",
    )
    tipo = models.CharField(
        max_length=32,
        choices=TIPO_CHOICES,
        default=TIPO_SLIDING,
        blank=True,
        help_text="Legacy: ignorato se tipi_abilitati è valorizzato.",
    )
    tipi_abilitati = models.JSONField(
        default=_default_tipi_minigioco_qr,
        blank=True,
        help_text="Pool giochi estratti a caso (sliding_puzzle, memory, simon, …).",
    )
    difficolta_min = models.PositiveSmallIntegerField(
        default=1,
        help_text="Legacy: non usato se sono definite regole_difficolta.",
    )
    difficolta = models.PositiveSmallIntegerField(
        default=4,
        help_text="Difficoltà predefinita (1–4) se nessuna regola condizionale applica.",
    )
    immagine = models.ImageField(
        upload_to="minigioco_qr/%Y/%m/",
        blank=True,
        null=True,
        help_text="Immagine quadrata per puzzle/memory/rotate.",
    )
    requisiti_attivazione = models.JSONField(
        default=list,
        blank=True,
        help_text="Con sezione attiva: blocca il QR se il PG non soddisfa questi requisiti (vuoto = accesso libero).",
    )
    messaggio_accesso_negato = models.TextField(
        blank=True,
        default="",
        help_text="Testo mostrato se si scansiona senza i requisiti (se vuoto, messaggio automatico).",
    )
    esclusioni_minigioco = models.JSONField(
        default=list,
        blank=True,
        help_text="Lista gruppi {operator, requisiti}: se uno matcha, salta il minigioco (effetto QR diretto).",
    )
    regole_difficolta = models.JSONField(
        default=list,
        blank=True,
        help_text="Regole {operator, requisiti, difficolta}: se matchano, usa la difficoltà più favorevole al PG.",
    )
    messaggio_pre = models.TextField(blank=True, default="")
    messaggio_vittoria = models.TextField(blank=True, default="")
    timer_secondi = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Timer opzionale in secondi. Vuoto = nessun timer.",
    )
    timer_scadenza_azione = models.CharField(
        max_length=32,
        choices=TIMER_SAZIONE_CHOICES,
        default=TIMER_RESET,
    )
    usa_biblioteca_se_vuota = models.BooleanField(
        default=True,
        help_text="Se non c'è immagine dedicata sul QR, usa un'estrazione casuale dalla libreria staff.",
    )
    modalita_sblocco = models.CharField(
        max_length=24,
        choices=SBLOCCO_CHOICES,
        default=SBLOCCO_PERMANENTE,
        help_text="Per quanto tempo, dopo la vittoria, il PG può saltare il minigioco su questo QR.",
    )
    sblocco_secondi = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Durata sblocco in secondi (solo modalità temporaneo).",
    )
    usa_default_pagina = models.BooleanField(
        default=False,
        help_text="Se True, la config segue il template minigioco di pagina staff (copiato in DB al toggle).",
    )
    pattern = models.ForeignKey(
        "MinigiocoPattern",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="qr_configs",
        help_text="Se valorizzato, tipo/difficoltà vengono estratti dalle entry del pattern (non da tipi_abilitati).",
    )

    class Meta:
        verbose_name = "Configurazione minigioco QR"
        verbose_name_plural = "Configurazioni minigioco QR"

    def __str__(self):
        return f"Minigioco @ QR {self.qr_code_id}"


class MinigiocoPattern(SyncableModel, models.Model):
    """Catalogo pattern di estrazione minigioco (tipo + peso + difficoltà per entry)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    nome = models.CharField(max_length=120)
    descrizione = models.TextField(blank=True, default="")
    attivo = models.BooleanField(default=True, db_index=True)
    campagna = models.ForeignKey(
        "Campagna",
        on_delete=models.PROTECT,
        related_name="minigioco_patterns",
        default=get_default_campagna_id,
        db_index=True,
    )

    class Meta:
        verbose_name = "Pattern minigioco"
        verbose_name_plural = "Pattern minigioco"
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class MinigiocoPatternEntry(SyncableModel, models.Model):
    """Entry pesata di un pattern: (tipo, difficoltà) con peso di estrazione."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    pattern = models.ForeignKey(
        MinigiocoPattern,
        on_delete=models.CASCADE,
        related_name="entries",
    )
    tipo = models.CharField(max_length=32, choices=MinigiocoQrConfig.TIPO_CHOICES)
    peso = models.PositiveIntegerField(
        default=1,
        help_text="Peso relativo nell'estrazione (≥1).",
    )
    difficolta = models.PositiveSmallIntegerField(
        default=3,
        help_text="Difficoltà base 1–4 per questa entry.",
    )
    ordine = models.PositiveIntegerField(default=0)
    attivo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Entry pattern minigioco"
        verbose_name_plural = "Entry pattern minigioco"
        ordering = ["ordine", "id"]

    def __str__(self):
        return f"{self.pattern_id}:{self.tipo}@{self.difficolta} (peso {self.peso})"


class MinigiocoSezioneDefault(SyncableModel, models.Model):
    """
    Template minigioco condiviso per pagina staff (sostituisce localStorage come fonte di verità).
    Pattern = estrazione; campi policy allineati a MinigiocoQrConfig.
    """

    PAGE_MANIFESTI = "manifesti"
    PAGE_NODI = "nodi"
    PAGE_INNESCO_TIMER = "innesco-timer"
    PAGE_PILOT_SOTTOSISTEMI = "pilot-sottosistemi"
    PAGE_PILOT_EVENTI = "pilot-eventi"
    PAGE_KEY_CHOICES = (
        (PAGE_MANIFESTI, "Manifesti"),
        (PAGE_NODI, "Nodi"),
        (PAGE_INNESCO_TIMER, "Innesco timer"),
        (PAGE_PILOT_SOTTOSISTEMI, "Pilot sottosistemi"),
        (PAGE_PILOT_EVENTI, "Pilot eventi"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    page_key = models.CharField(max_length=64, choices=PAGE_KEY_CHOICES, db_index=True)
    campagna = models.ForeignKey(
        "Campagna",
        on_delete=models.PROTECT,
        related_name="minigioco_sezione_defaults",
        default=get_default_campagna_id,
        db_index=True,
    )
    pattern = models.ForeignKey(
        MinigiocoPattern,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sezione_defaults",
    )
    apply_to_new = models.BooleanField(
        default=False,
        help_text="Se True, i nuovi QR associati in questa pagina staff ricevono il template.",
    )
    sezione_attiva = models.BooleanField(default=False)
    attivo = models.BooleanField(default=False)
    tipi_abilitati = models.JSONField(default=_default_tipi_minigioco_qr, blank=True)
    difficolta = models.PositiveSmallIntegerField(default=4)
    requisiti_attivazione = models.JSONField(default=list, blank=True)
    messaggio_accesso_negato = models.TextField(blank=True, default="")
    esclusioni_minigioco = models.JSONField(default=list, blank=True)
    regole_difficolta = models.JSONField(default=list, blank=True)
    messaggio_pre = models.TextField(blank=True, default="")
    messaggio_vittoria = models.TextField(blank=True, default="")
    timer_secondi = models.PositiveIntegerField(null=True, blank=True)
    timer_scadenza_azione = models.CharField(
        max_length=32,
        choices=MinigiocoQrConfig.TIMER_SAZIONE_CHOICES,
        default=MinigiocoQrConfig.TIMER_RESET,
    )
    usa_biblioteca_se_vuota = models.BooleanField(default=True)
    modalita_sblocco = models.CharField(
        max_length=24,
        choices=MinigiocoQrConfig.SBLOCCO_CHOICES,
        default=MinigiocoQrConfig.SBLOCCO_PERMANENTE,
    )
    sblocco_secondi = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        verbose_name = "Default sezione minigioco"
        verbose_name_plural = "Default sezione minigioco"
        constraints = [
            models.UniqueConstraint(
                fields=["page_key", "campagna"],
                name="uniq_minigioco_sezione_default_page_campagna",
            ),
        ]

    def __str__(self):
        return f"Default minigioco «{self.page_key}»"


class MinigiocoBibliotecaImmagine(SyncableModel, models.Model):
    """Immagine open license nella libreria condivisa minigiochi QR."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    immagine = models.ImageField(upload_to="minigioco_biblioteca/%Y/%m/")
    titolo = models.CharField(max_length=200, blank=True, default="")
    autore = models.CharField(max_length=200, blank=True, default="")
    licenza = models.CharField(max_length=32, blank=True, default="")
    fonte = models.CharField(max_length=32, default="openverse")
    source_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    source_page_url = models.URLField(max_length=500, blank=True, default="")
    search_query = models.CharField(max_length=120, blank=True, default="")
    aggiunta_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Immagine biblioteca minigioco"
        verbose_name_plural = "Immagini biblioteca minigioco"
        ordering = ["-aggiunta_at"]

    def __str__(self):
        return self.titolo or str(self.id)


class MinigiocoOpenverseConfig(models.Model):
    """
    Credenziali OAuth Openverse per il nodo corrente (non sincronizzate tra master/replica).
    Singleton: una sola riga con singleton_id=1.
    """

    singleton_id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    client_id = models.CharField(max_length=128, blank=True, default="")
    client_secret = models.CharField(max_length=512, blank=True, default="")
    app_name = models.CharField(max_length=120, blank=True, default="")
    app_description = models.TextField(blank=True, default="")
    contact_email = models.EmailField(blank=True, default="")
    api_message = models.CharField(max_length=500, blank=True, default="")
    registered_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Config Openverse minigioco"
        verbose_name_plural = "Config Openverse minigioco"

    def __str__(self):
        return self.app_name or "Openverse KOR35"

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(singleton_id=1)
        return obj


class MinigiocoQrBlocco(SyncableModel, models.Model):
    """PG bloccato permanentemente su un QR (es. timer scaduto con esito blocca)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    personaggio = models.ForeignKey(
        "Personaggio",
        on_delete=models.CASCADE,
        related_name="minigioco_qr_blocchi",
    )
    qr_code = models.ForeignKey(
        "QrCode",
        on_delete=models.CASCADE,
        related_name="minigioco_blocchi",
    )
    bloccato_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Blocco minigioco QR"
        verbose_name_plural = "Blocchi minigioco QR"
        constraints = [
            models.UniqueConstraint(
                fields=["personaggio", "qr_code"],
                name="personaggi_minigiocoqrblocco_pg_qr_uniq",
            ),
        ]


class MinigiocoQrSession(SyncableModel, models.Model):
    """Sessione runtime minigioco per personaggio + QR."""

    STATO_IN_CORSO = "in_corso"
    STATO_COMPLETATO = "completato"
    STATO_SCADUTO_ATTIVA = "scaduto_attiva"
    STATO_SCADUTO_BLOCCA = "scaduto_blocca"
    STATO_SCADUTO_RESET = "scaduto_reset"
    STATO_CHOICES = (
        (STATO_IN_CORSO, "In corso"),
        (STATO_COMPLETATO, "Completato"),
        (STATO_SCADUTO_ATTIVA, "Scaduto — QR attivato"),
        (STATO_SCADUTO_BLOCCA, "Scaduto — QR bloccato"),
        (STATO_SCADUTO_RESET, "Scaduto — reset"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    personaggio = models.ForeignKey(
        "Personaggio",
        on_delete=models.CASCADE,
        related_name="minigioco_qr_sessions",
    )
    qr_code = models.ForeignKey(
        "QrCode",
        on_delete=models.CASCADE,
        related_name="minigioco_sessions",
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="minigioco_qr_sessions",
        null=True,
        blank=True,
    )
    tipo = models.CharField(max_length=32)
    difficolta = models.PositiveSmallIntegerField(default=2)
    seed = models.PositiveIntegerField(default=0)
    stato_gioco = models.JSONField(default=dict, blank=True)
    immagine_url = models.CharField(max_length=500, blank=True, default="")
    biblioteca_immagine = models.ForeignKey(
        "MinigiocoBibliotecaImmagine",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sessioni",
    )
    scadenza_at = models.DateTimeField(null=True, blank=True)
    stato = models.CharField(max_length=32, choices=STATO_CHOICES, default=STATO_IN_CORSO)
    completato_at = models.DateTimeField(null=True, blank=True)
    avviato_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Sessione minigioco QR"
        verbose_name_plural = "Sessioni minigioco QR"
        indexes = [
            models.Index(fields=["personaggio", "qr_code", "stato"]),
            models.Index(fields=["qr_code", "stato"]),
        ]


class InnescoTimer(A_vista):
    """
    Innesco timer collegabile a un QrCode come altre A_vista.

    Più righe con lo stesso ``gruppo_id`` sono istanze identiche (stessi destinatari,
    stessa durata, stesso nome). Ogni istanza ha il proprio QR e il proprio countdown:
    la scansione di un QR non resetta le altre istanze del gruppo.
    """

    INNESCO_TARGET_GLOBAL = "globale"
    INNESCO_TARGET_EVENTO = "evento"
    INNESCO_TARGET_KORP = "korp"
    INNESCO_TARGET_PERSONAGGI = "personaggi"
    INNESCO_TARGET_FILTRI = "filtri"
    INNESCO_TARGET_CHOICES = [
        (INNESCO_TARGET_GLOBAL, "A tutti"),
        (INNESCO_TARGET_EVENTO, "Solo giocatori presenti all'evento"),
        (INNESCO_TARGET_KORP, "Solo KORP"),
        (INNESCO_TARGET_PERSONAGGI, "Lista di personaggi"),
        (INNESCO_TARGET_FILTRI, "Filtri era / regione / KORP"),
    ]

    modalita_target = models.CharField(
        max_length=16,
        choices=INNESCO_TARGET_CHOICES,
        default=INNESCO_TARGET_GLOBAL,
        db_index=True,
    )
    gruppo_id = models.UUIDField(
        default=uuid.uuid4,
        editable=False,
        db_index=True,
        verbose_name="Gruppo istanze",
        help_text="Istanze con lo stesso gruppo condividono nome, durata e destinatari.",
    )
    etichetta_istanza = models.CharField(
        max_length=80,
        blank=True,
        default="",
        verbose_name="Etichetta istanza",
        help_text="Nome staff della singola istanza (es. QR nord). I giocatori vedono il nome del timer.",
    )
    ordine_istanza = models.PositiveIntegerField(default=1, verbose_name="Ordine istanza")
    durata_secondi = models.PositiveIntegerField(default=60, verbose_name="Durata countdown (secondi)")
    max_cariche = models.PositiveIntegerField(
        default=1,
        verbose_name="Cariche al giorno",
        help_text=(
            "Attivazioni disponibili oggi per questa istanza (0 = illimitato). "
            "Lo staff può aggiungere o togliere il residuo; a mezzanotte torna a questo valore."
        ),
    )
    cariche_residue = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="Cariche residue del giorno",
        help_text="Residuo già materializzato per cariche_giorno. Vuoto = vale ancora il massimo del giorno.",
    )
    cariche_giorno = models.DateField(
        null=True,
        blank=True,
        verbose_name="Giorno delle cariche residue",
        help_text="Giorno locale a cui si riferisce cariche_residue. Un altro giorno ricalcola dal massimo.",
    )
    rigenera_cariche_ogni_secondi = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="Rigenera cariche ogni (secondi)",
        help_text=(
            "Limite aggiuntivo per singolo giocatore. Vuoto = conta solo il residuo giornaliero dell'istanza."
        ),
    )
    segnale_luminoso = models.BooleanField(
        default=True,
        verbose_name="Segnale luminoso in-app",
        help_text="Il client può evidenziare il timer in modo più visibile.",
    )
    # Broadcast attivo: usato per ripristino overlay e push web all'expiry (worker dispatch_timer_expiry).
    broadcast_data_fine = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        verbose_name="Scadenza ultimo broadcast",
        help_text="Fine countdown dell'ultima attivazione inviata a tutti i destinatari.",
    )
    broadcast_push_inviata = models.BooleanField(
        default=True,
        db_index=True,
        verbose_name="Push scadenza già inviata",
        help_text="False dopo attivazione; True dopo che il worker ha inviato le web push di scadenza.",
    )
    campagna = models.ForeignKey(
        "Campagna",
        on_delete=models.PROTECT,
        related_name="innesco_timers",
        default=get_default_campagna_id,
        db_index=True,
    )
    target_evento = models.ForeignKey(
        "gestione_plot.Evento",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="innesco_timers",
        verbose_name="Evento (presenti)",
        help_text="Con modalità evento: solo i PG in «partecipanti» di questo evento.",
    )
    target_ere = models.ManyToManyField("Era", blank=True, related_name="innesco_timers")
    target_regioni = models.ManyToManyField("Regione", blank=True, related_name="innesco_timers")
    target_korps = models.ManyToManyField("Korp", blank=True, related_name="innesco_timers")
    target_personaggi = models.ManyToManyField(
        "Personaggio",
        blank=True,
        related_name="innesco_timers_mirati",
        verbose_name="Personaggi destinatari",
    )

    class Meta:
        verbose_name = "Innesco timer (QR)"
        verbose_name_plural = "Inneschi timer (QR)"

    def __str__(self):
        return f"InnescoTimer: {self.nome}"


class StatoInnescoTimerPersonaggio(SyncableModel, models.Model):
    """Stato runtime per cariche e scadenza countdown per innesco timer."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    personaggio = models.ForeignKey(
        "Personaggio",
        on_delete=models.CASCADE,
        related_name="stati_innesco_timer",
    )
    innesco_timer = models.ForeignKey(
        InnescoTimer,
        on_delete=models.CASCADE,
        related_name="stati_personaggio",
    )
    data_fine = models.DateTimeField(verbose_name="Scadenza countdown")
    cariche_usate_ciclo = models.PositiveIntegerField(default=0)
    ciclo_iniziato_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Stato innesco timer (personaggio)"
        verbose_name_plural = "Stati innesco timer (personaggio)"
        unique_together = [("personaggio", "innesco_timer")]
        indexes = [
            models.Index(fields=["personaggio", "innesco_timer"]),
        ]

    def __str__(self):
        return f"{self.personaggio_id} / {self.innesco_timer_id} fino {self.data_fine}"


class InnescoTimerAck(SyncableModel, models.Model):
    """
    Il giocatore ha chiuso la schermata «timer scaduto» per una specifica scadenza.
    Finché non esiste l'ack, il client continua a mostrare la schermata anche dopo un reload.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    personaggio = models.ForeignKey(
        "Personaggio",
        on_delete=models.CASCADE,
        related_name="ack_innesco_timer",
    )
    innesco_timer = models.ForeignKey(
        InnescoTimer,
        on_delete=models.CASCADE,
        related_name="ack_personaggi",
    )
    data_fine = models.DateTimeField(
        verbose_name="Scadenza confermata",
        help_text="broadcast_data_fine dell'istanza al momento della conferma.",
    )

    class Meta:
        verbose_name = "Ack scadenza innesco timer"
        verbose_name_plural = "Ack scadenze innesco timer"
        constraints = [
            models.UniqueConstraint(
                fields=("personaggio", "innesco_timer", "data_fine"),
                name="uq_innesco_timer_ack_pg_fine",
            ),
        ]
        indexes = [
            models.Index(fields=["personaggio", "innesco_timer"], name="innesco_ack_pg_it"),
        ]

    def __str__(self):
        return f"ack {self.personaggio_id} / {self.innesco_timer_id} @ {self.data_fine}"


def _default_tipi_minigioco_pool():
    return list(_default_tipi_minigioco_qr())


class RandomQrPool(SyncableModel, models.Model):
    """
    Pool di QR fisici che, alla scansione, estraggono un effetto pesato.
    Il minigioco può essere configurato a monte sul pool (override per-QR via MinigiocoQrConfig).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    nome = models.CharField(max_length=120)
    attivo = models.BooleanField(default=True, db_index=True)
    campagna = models.ForeignKey(
        "Campagna",
        on_delete=models.PROTECT,
        related_name="random_qr_pools",
        default=get_default_campagna_id,
        db_index=True,
    )

    # Minigioco a monte (stessi campi essenziali di MinigiocoQrConfig)
    minigioco_sezione_attiva = models.BooleanField(
        default=False,
        help_text="Se True, la sezione minigiochi governa l'accesso ai QR del pool (salvo override per-QR).",
    )
    minigioco_attivo = models.BooleanField(
        default=False,
        help_text="Se True (con sezione attiva), richiede il minigioco prima dell'effetto pool.",
    )
    minigioco_tipi_abilitati = models.JSONField(default=_default_tipi_minigioco_pool, blank=True)
    minigioco_difficolta = models.PositiveSmallIntegerField(
        default=4,
        help_text="Fallback legacy se i pesi difficoltà sono tutti zero.",
    )
    minigioco_pesi_difficolta = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            'Pesi relativi per difficoltà 1–4 del minigioco a monte, es. '
            '{"1":20,"2":20,"3":50,"4":10} oppure {"1":2,"2":2,"3":5,"4":1}. '
            "Vuoto/tutti zero = usa minigioco_difficolta."
        ),
    )
    minigioco_requisiti_attivazione = models.JSONField(default=list, blank=True)
    minigioco_messaggio_accesso_negato = models.TextField(blank=True, default="")
    minigioco_esclusioni = models.JSONField(default=list, blank=True)
    minigioco_regole_difficolta = models.JSONField(default=list, blank=True)
    minigioco_messaggio_pre = models.TextField(blank=True, default="")
    minigioco_messaggio_vittoria = models.TextField(blank=True, default="")
    minigioco_timer_secondi = models.PositiveIntegerField(null=True, blank=True)
    minigioco_timer_scadenza_azione = models.CharField(
        max_length=32,
        choices=MinigiocoQrConfig.TIMER_SAZIONE_CHOICES,
        default=MinigiocoQrConfig.TIMER_RESET,
    )
    minigioco_usa_biblioteca_se_vuota = models.BooleanField(default=True)
    minigioco_modalita_sblocco = models.CharField(
        max_length=24,
        choices=MinigiocoQrConfig.SBLOCCO_CHOICES,
        default=MinigiocoQrConfig.SBLOCCO_PERMANENTE,
    )
    minigioco_sblocco_secondi = models.PositiveIntegerField(null=True, blank=True)
    minigioco_immagine = models.ImageField(
        upload_to="minigioco_qr_pool/%Y/%m/",
        blank=True,
        null=True,
    )
    minigioco_pattern = models.ForeignKey(
        "MinigiocoPattern",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="random_qr_pools",
        help_text=(
            "Pattern estrazione minigioco a monte del pool (quale tipo/difficoltà di puzzle "
            "giocare prima dell'effetto). Non riguarda la tabella effetti pesati. "
            "Vuoto = legacy: tipi abilitati + difficoltà sul pool. Override per-QR via MinigiocoQrConfig."
        ),
    )

    # Spegnimento QR fisico dopo scansione riuscita (stile nodi)
    cooldown_attivo = models.BooleanField(
        default=False,
        help_text=(
            "Se True, dopo una scansione riuscita il QR fisico del pool si spegne per tutti "
            "fino a disponibile_dal (range minuti sotto). Indipendente dall'anti-farm per PG."
        ),
    )
    cooldown_minuti_min = models.PositiveSmallIntegerField(
        default=5,
        help_text="Cooldown minimo (minuti) di spegnimento QR dopo scansione (se cooldown attivo).",
    )
    cooldown_minuti_max = models.PositiveSmallIntegerField(
        default=25,
        help_text="Cooldown massimo (minuti) di spegnimento QR dopo scansione (se cooldown attivo).",
    )

    class Meta:
        verbose_name = "Pool QR randomico"
        verbose_name_plural = "Pool QR randomici"
        ordering = ["nome"]

    def __str__(self):
        return self.nome

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.cooldown_attivo:
            if int(self.cooldown_minuti_min or 0) < 1:
                raise ValidationError(
                    {"cooldown_minuti_min": "Con cooldown attivo il minimo deve essere almeno 1."}
                )
            if int(self.cooldown_minuti_max or 0) < int(self.cooldown_minuti_min or 0):
                raise ValidationError(
                    {"cooldown_minuti_max": "cooldown_minuti_max deve essere >= cooldown_minuti_min."}
                )


class RandomQrPoolMembership(SyncableModel, models.Model):
    """Associa un QR fisico a un solo pool (membership unica sul qr_code)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    pool = models.ForeignKey(
        RandomQrPool,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    qr_code = models.OneToOneField(
        "QrCode",
        on_delete=models.CASCADE,
        related_name="random_pool_membership",
    )
    disponibile_dal = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Se valorizzato e nel futuro, il QR è spento (cooldown pool) per tutti.",
    )
    ultima_scansione_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Membership pool QR"
        verbose_name_plural = "Membership pool QR"

    def __str__(self):
        return f"{self.qr_code_id} → {self.pool_id}"


class RandomQrPoolClaim(SyncableModel, models.Model):
    """
    Anti-farm pool: un personaggio può ottenere un solo effetto da ciascun QR del pool.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    pool = models.ForeignKey(
        RandomQrPool,
        on_delete=models.CASCADE,
        related_name="claims",
    )
    qr_code = models.ForeignKey(
        "QrCode",
        on_delete=models.CASCADE,
        related_name="random_pool_claims",
    )
    personaggio = models.ForeignKey(
        "Personaggio",
        on_delete=models.CASCADE,
        related_name="random_pool_claims",
    )

    class Meta:
        verbose_name = "Claim pool QR"
        verbose_name_plural = "Claim pool QR"
        constraints = [
            models.UniqueConstraint(
                fields=["personaggio", "qr_code"],
                name="uq_random_qr_pool_claim_pg_qr",
            ),
        ]
        indexes = [
            models.Index(fields=["personaggio", "qr_code"]),
        ]

    def __str__(self):
        return f"claim {self.personaggio_id} @ {self.qr_code_id} → {self.pool_id}"


class RandomQrPoolEffect(SyncableModel, models.Model):
    """Effetto pesato all'interno di un pool randomico."""

    TIPO_TESTO = "testo"
    TIPO_NODO = "nodo"
    TIPO_TRAPPOLA = "trappola"
    TIPO_SERIE = "serie"
    TIPO_MANIFESTO = "manifesto"
    TIPO_OGGETTO_BASE = "oggetto_base"
    TIPO_DA_INFUSIONE = "da_infusione"
    TIPO_TESSITURA = "tessitura"
    TIPO_INFUSIONE = "infusione"
    TIPO_CERIMONIALE = "cerimoniale"
    TIPO_ATTIVATA = "attivata"
    TIPO_NEGOZIO_MERCANTE = "negozio_mercante"
    TIPO_CREDITI = "crediti"
    TIPO_INVENTARIO = "inventario"
    TIPO_CHOICES = (
        (TIPO_TESTO, "Testo"),
        (TIPO_NODO, "Nodo"),
        (TIPO_TRAPPOLA, "Trappola"),
        (TIPO_SERIE, "Serie"),
        (TIPO_MANIFESTO, "Manifesto"),
        (TIPO_OGGETTO_BASE, "Oggetto (listino)"),
        (TIPO_DA_INFUSIONE, "Materia/Mod (da Infusione)"),
        (TIPO_TESSITURA, "Tessitura"),
        (TIPO_INFUSIONE, "Infusione (ricetta)"),
        (TIPO_CERIMONIALE, "Cerimoniale"),
        (TIPO_ATTIVATA, "Attivata"),
        (TIPO_NEGOZIO_MERCANTE, "Negozio mercante"),
        (TIPO_CREDITI, "Crediti deposito"),
        (TIPO_INVENTARIO, "Inventario"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    pool = models.ForeignKey(
        RandomQrPool,
        on_delete=models.CASCADE,
        related_name="effetti",
    )
    tipo = models.CharField(max_length=32, choices=TIPO_CHOICES, db_index=True)
    frequenza = models.PositiveIntegerField(
        default=1,
        help_text="Peso relativo: più alto = più comune (es. 10 vs 1 → ~10:1).",
    )
    ordine = models.PositiveIntegerField(default=0)
    attivo = models.BooleanField(default=True)

    # Payload tipizzato
    titolo = models.CharField(max_length=120, blank=True, default="")
    testo = models.TextField(blank=True, default="")
    nodo = models.ForeignKey(
        "Nodo",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pool_effetti",
    )
    durata_secondi = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Solo trappola: durata timer personale (vuoto = solo messaggio).",
    )
    serie = models.ForeignKey(
        "SerieCollezione",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pool_effetti",
    )
    manifesto = models.ForeignKey(
        "Manifesto",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pool_effetti",
        help_text="Effetto manifesto: riusa testo base + testo condizionale del catalogo.",
    )
    oggetto_base = models.ForeignKey(
        "OggettoBase",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pool_effetti",
        help_text="Effetto loot: crea istanza da listino e la mette in inventario.",
    )
    tessitura = models.ForeignKey(
        "Tessitura",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pool_effetti",
    )
    infusione = models.ForeignKey(
        "Infusione",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pool_effetti",
    )
    cerimoniale = models.ForeignKey(
        "Cerimoniale",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pool_effetti",
    )
    attivata = models.ForeignKey(
        "Attivata",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pool_effetti",
    )
    negozio_mercante = models.ForeignKey(
        "NegozioMercante",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pool_effetti",
        help_text="Effetto: apre il listino del negozio mercante scelto.",
    )
    crediti_importo_min = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Solo crediti: importo minimo (o fisso se = max).",
    )
    crediti_importo_max = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Solo crediti: importo massimo.",
    )
    inventario = models.ForeignKey(
        "Inventario",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pool_effetti",
        help_text=(
            "Effetto: alla scansione il giocatore apre questo inventario "
            "(non un personaggio), con le stesse regole di visibilità degli inventari QR."
        ),
    )

    class Meta:
        verbose_name = "Effetto pool QR"
        verbose_name_plural = "Effetti pool QR"
        ordering = ["ordine", "id"]

    def __str__(self):
        return f"{self.pool_id}:{self.tipo}×{self.frequenza}"


class DocumentoArchiviato(SyncableModel, models.Model):
    """
    Snapshot di manifesto o testo salvato dal giocatore in «Serie e testi».
    Contenuto indipendente dalla fonte (riapribile senza minigioco).
    """

    TIPO_MANIFESTO = "manifesto"
    TIPO_TESTO = "testo"
    TIPO_CHOICES = (
        (TIPO_MANIFESTO, "Manifesto"),
        (TIPO_TESTO, "Testo"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    personaggio = models.ForeignKey(
        "Personaggio",
        on_delete=models.CASCADE,
        related_name="documenti_archiviati",
        db_index=True,
    )
    tipo = models.CharField(max_length=16, choices=TIPO_CHOICES, db_index=True)
    titolo = models.CharField(max_length=200)
    testo = models.TextField(blank=True, default="")
    testo_condizionato = models.TextField(
        blank=True,
        default="",
        help_text="Snapshot del testo condizionale visibile al momento del salvataggio.",
    )
    manifesto = models.ForeignKey(
        "Manifesto",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documenti_archiviati",
        help_text="Riferimento opzionale al manifesto originale (il contenuto è comunque in snapshot).",
    )
    # Path relativi media (copia del path al salvataggio; file via rsync)
    immagine_path = models.CharField(max_length=500, blank=True, default="")
    audio_path = models.CharField(max_length=500, blank=True, default="")
    video_path = models.CharField(max_length=500, blank=True, default="")
    salvato_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Documento archiviato"
        verbose_name_plural = "Documenti archiviati"
        ordering = ["-salvato_at", "-created_at"]
        indexes = [
            models.Index(fields=["personaggio", "tipo"]),
        ]

    def __str__(self):
        return f"{self.tipo}:{self.titolo} → {self.personaggio_id}"


class QrCreditoDeposito(SyncableModel, models.Model):
    """
    QR che accredita crediti sul conto DEPOSITO del personaggio scanner.
    Importo fisso (min=max) oppure random nell'intervallo [importo_min, importo_max].
    Gli usi limitati/illimitati usano QrCode.usi_max / usi_consumati.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    nome = models.CharField(max_length=100)
    testo = models.TextField(blank=True, default="")
    importo_min = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Importo minimo (o fisso se uguale a importo_max).",
    )
    importo_max = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Importo massimo (random uniforme incluso se diverso da min).",
    )
    qr_code = models.OneToOneField(
        "QrCode",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="configurazione_credito",
    )

    class Meta:
        verbose_name = "QR Credito deposito"
        verbose_name_plural = "QR Credito deposito"
        ordering = ["-created_at"]

    def clean(self):
        if self.importo_min is not None and self.importo_max is not None:
            if self.importo_max < self.importo_min:
                raise ValidationError({"importo_max": "Deve essere ≥ importo_min."})

    def importo_estratto(self) -> Decimal:
        """Importo fisso o random intero/centesimale nell'intervallo incluso."""
        lo = Decimal(self.importo_min or 0)
        hi = Decimal(self.importo_max or lo)
        if hi < lo:
            lo, hi = hi, lo
        if lo == hi:
            return lo
        # Random a centesimi
        lo_cents = int(lo * 100)
        hi_cents = int(hi * 100)
        return (Decimal(random.randint(lo_cents, hi_cents)) / Decimal("100")).quantize(Decimal("0.01"))

    def __str__(self):
        return f"Credito QR: {self.nome} [{self.importo_min}–{self.importo_max}]"


class Trappola(SyncableModel, models.Model):
    """
    QR (o effetto pool) che mostra un testo e può avviare un timer personale contro lo scanner.
    PK UUID: non usa A_vista MTI (AutoField) per restare allineati a sync master↔replica.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    nome = models.CharField(max_length=100)
    testo = models.TextField(blank=True, default="")
    durata_secondi = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="Durata timer (secondi)",
        help_text="Vuoto = solo messaggio descrittivo, senza countdown.",
    )
    qr_code = models.OneToOneField(
        "QrCode",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="configurazione_trappola",
    )

    class Meta:
        verbose_name = "Trappola QR"
        verbose_name_plural = "Trappole QR"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Trappola: {self.nome}"


class StatoTrappolaPersonaggio(SyncableModel, models.Model):
    """Timer personale attivo dopo scansione trappola."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    personaggio = models.ForeignKey(
        "Personaggio",
        on_delete=models.CASCADE,
        related_name="stati_trappola",
    )
    # Chiave stabile per ripresa/reload (trappola UUID oppure effetto pool sync_id)
    chiave = models.CharField(max_length=64, db_index=True)
    nome = models.CharField(max_length=120)
    testo = models.TextField(blank=True, default="")
    data_fine = models.DateTimeField(verbose_name="Scadenza countdown")
    trappola = models.ForeignKey(
        Trappola,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stati_personaggio",
    )

    class Meta:
        verbose_name = "Stato trappola (personaggio)"
        verbose_name_plural = "Stati trappola (personaggio)"
        unique_together = [("personaggio", "chiave")]
        indexes = [
            models.Index(fields=["personaggio", "data_fine"]),
        ]

    def __str__(self):
        return f"{self.personaggio_id} / {self.nome} fino {self.data_fine}"


class SerieCollezione(SyncableModel, models.Model):
    """Collezione a pezzi (es. Pecora 1..30) con inventario serie dedicato."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    nome = models.CharField(max_length=120)
    totale = models.PositiveIntegerField(
        help_text="Numero totale di pezzi (N in 'X di N').",
    )
    campagna = models.ForeignKey(
        "Campagna",
        on_delete=models.PROTECT,
        related_name="serie_collezioni",
        default=get_default_campagna_id,
        db_index=True,
    )
    descrizione = models.TextField(blank=True, default="")
    ammetti_duplicati = models.BooleanField(
        default=False,
        help_text=(
            "Se disattivo (default), ogni indice 1..N viene consegnato una sola volta "
            "e ogni QR fisico assegna al massimo un pezzo. Se attivo, gli indici possono "
            "ripetersi e lo stesso QR può essere riscosso da personaggi diversi "
            "(una volta ciascuno)."
        ),
    )
    eventi = models.ManyToManyField(
        "gestione_plot.Evento",
        blank=True,
        related_name="serie_collezioni",
        help_text=(
            "Opzionale: se valorizzato, i pezzi in inventario serie restano visibili "
            "solo finché almeno un evento collegato non è chiuso (ended_at vuoto)."
        ),
    )

    class Meta:
        verbose_name = "Serie collezione"
        verbose_name_plural = "Serie collezioni"
        ordering = ["nome"]

    def __str__(self):
        return f"{self.nome} (1–{self.totale})"

    @property
    def pezzi_assegnati(self):
        return self.assegnazioni.count()

    @property
    def pezzi_rimanenti(self):
        if self.ammetti_duplicati:
            return None
        return max(0, int(self.totale or 0) - self.pezzi_assegnati)

    def inventario_visibile(self) -> bool:
        """True se i pezzi di questa serie vanno mostrati nell'inventario serie giocatore."""
        # Evita query se non prefetchato: exists() è sufficiente.
        if not self.eventi.exists():
            return True
        return self.eventi.filter(ended_at__isnull=True).exists()


class SerieImmagine(SyncableModel, models.Model):
    """
    Immagine opzionale per pezzi di una SerieCollezione.
    Massimo consigliato = `serie.totale`. All'assegnazione:
    - se immagini == totale → una diversa per indice, ordine alfabetico su `nome_file_originale`;
    - se immagini < totale → scelta random con ripetizioni.
    File compressi al salvataggio; sync path in DB, byte via rsync.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    serie = models.ForeignKey(
        SerieCollezione,
        on_delete=models.CASCADE,
        related_name="immagini",
    )
    immagine = models.ImageField(
        upload_to="serie/immagini/%Y/%m/",
        validators=[
            FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png", "webp", "gif"]),
        ],
    )
    nome_file_originale = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Basename originale usato per l'ordinamento alfabetico all'assegnazione.",
        db_index=True,
    )

    class Meta:
        verbose_name = "Immagine serie"
        verbose_name_plural = "Immagini serie"
        ordering = ["nome_file_originale", "created_at"]

    def __str__(self):
        return f"{self.serie_id}: {self.nome_file_originale or self.immagine.name}"

    def save(self, *args, **kwargs):
        from personaggi.media_images import optimize_uploaded_image, original_filename_from_upload

        if self.immagine and not self.nome_file_originale:
            self.nome_file_originale = original_filename_from_upload(self.immagine)
        if self.immagine and getattr(self.immagine, "file", None) is not None:
            name = getattr(self.immagine, "name", "") or ""
            is_new_upload = hasattr(self.immagine, "content_type") or not name.startswith(
                "serie/immagini/"
            )
            if is_new_upload:
                if not self.nome_file_originale:
                    self.nome_file_originale = original_filename_from_upload(self.immagine)
                self.immagine = optimize_uploaded_image(self.immagine)
        super().save(*args, **kwargs)


class SerieAssegnazione(SyncableModel, models.Model):
    """
    Pezzo di serie nell'inventario serie del personaggio.
    Ownership = `personaggio` (si aggiorna al trasferimento).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    serie = models.ForeignKey(
        SerieCollezione,
        on_delete=models.CASCADE,
        related_name="assegnazioni",
    )
    indice = models.PositiveIntegerField()
    personaggio = models.ForeignKey(
        "Personaggio",
        on_delete=models.CASCADE,
        related_name="serie_assegnazioni",
    )
    oggetto = models.ForeignKey(
        "Oggetto",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="serie_assegnazioni",
        help_text="Oggetto collegato (metadata); non va nello zaino generico.",
    )
    assegnato_at = models.DateTimeField(auto_now_add=True)
    qr_code = models.ForeignKey(
        "QrCode",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="serie_assegnazioni",
    )
    immagine = models.ForeignKey(
        "SerieImmagine",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assegnazioni",
        help_text="Immagine assegnata a questo pezzo (se la collezione ne ha).",
    )

    class Meta:
        verbose_name = "Assegnazione serie"
        verbose_name_plural = "Assegnazioni serie"
        constraints = [
            # Unicità indice solo se la serie non ammette duplicati (enforce in applica_serie).
            # Anti-farm per PG: stesso QR non si riscuote due volte dallo stesso personaggio.
            models.UniqueConstraint(
                fields=["qr_code", "personaggio"],
                condition=models.Q(qr_code__isnull=False),
                name="uq_serie_assegnazione_qr_personaggio",
            ),
        ]
        indexes = [
            models.Index(fields=["serie", "indice"]),
            models.Index(fields=["personaggio", "serie"]),
        ]

    def __str__(self):
        return f"{self.serie.nome} {self.indice}/{self.serie.totale} → {self.personaggio_id}"

    @property
    def etichetta(self) -> str:
        return f"{self.serie.nome} {self.indice} di {self.serie.totale}"


class SerieQr(SyncableModel, models.Model):
    """
    QR standalone che assegna un pezzo unico di una SerieCollezione.
    PK UUID + OneToOne QrCode (non A_vista MTI) per sync master↔replica.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    nome = models.CharField(max_length=100)
    testo = models.TextField(blank=True, default="")
    serie = models.ForeignKey(
        SerieCollezione,
        on_delete=models.PROTECT,
        related_name="qr_standalone",
    )
    qr_code = models.OneToOneField(
        "QrCode",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="configurazione_serie",
    )

    class Meta:
        verbose_name = "QR Serie"
        verbose_name_plural = "QR Serie"
        ordering = ["-created_at"]

    def __str__(self):
        return f"SerieQr: {self.nome} ({self.serie_id})"


class ClasseOggetto(SyncableModel, models.Model):
    nome = models.CharField(max_length=50, unique=True)
    max_mod_totali = models.IntegerField(default=0, verbose_name="Max Mod Totali")
    limitazioni_mod = models.ManyToManyField(Punteggio, through='ClasseOggettoLimiteMod', related_name='classi_oggetti_regole_mod', verbose_name="Limiti Mod per Caratteristica")
    mattoni_materia_permessi = models.ManyToManyField(Punteggio, limit_choices_to={'tipo': CARATTERISTICA}, related_name='classi_oggetti_materia_permessa', blank=True, verbose_name="Caratt. Materia Permesse")
    class Meta: verbose_name = "Classe Oggetto (Regole)"; verbose_name_plural = "Classi Oggetto (Regole)"
    def __str__(self): return self.nome

class ClasseOggettoLimiteMod(SyncableModel, models.Model):
    classe_oggetto = models.ForeignKey(ClasseOggetto, on_delete=models.CASCADE)
    caratteristica = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo': CARATTERISTICA})
    max_installabili = models.IntegerField(default=1, verbose_name="Max Mod di questo tipo")
    class Meta: unique_together = ('classe_oggetto', 'caratteristica'); verbose_name = "Limite Mod per Caratteristica"
        
class OggettoBase(SyncableModel, models.Model):
    nome = models.CharField(max_length=100)
    descrizione = models.TextField(blank=True, null=True)
    tipo_oggetto = models.CharField(max_length=3, choices=TIPO_OGGETTO_CHOICES, default=TIPO_OGGETTO_FISICO)
    classe_oggetto = models.ForeignKey(ClasseOggetto, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Classe (es. Fucile, Spada)")
    is_tecnologico = models.BooleanField(default=False)
    costo = models.IntegerField(default=0, verbose_name="Costo in Crediti")
    attacco_base = models.CharField(
        max_length=200,
        blank=True,
        null=True,
        default=DEFAULT_ATTACK_FORMULA_TEMPLATE,
        help_text="Es. {rango|:RANGO}{molt|:MOLT}{formula_prefix}{formula_target}{formula_source}{danni_mischia}{formula_cura}{formula_status} oppure versione distanza con {danni_distanza}.",
    )
    formula_builder_selezioni = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Selezioni formula builder",
        help_text="Scelte staff dal costruttore formula (sorgente, tipo danno, ecc.).",
    )
    statistiche_base = models.ManyToManyField(Statistica, through='OggettoBaseStatisticaBase', blank=True, related_name='template_base')
    statistiche_modificatori = models.ManyToManyField(Statistica, through='OggettoBaseModificatore', blank=True, related_name='template_modificatori')
    slot_fisici_possibili = models.CharField(
        max_length=200,
        blank=True,
        null=True,
        help_text="Solo FIS: lista slot equipaggiabili separati da virgola (es. armor,vest).",
    )
    in_vendita = models.BooleanField(default=True, verbose_name="Visibile in Accademia")
    escluso_negozio_ufficiale = models.BooleanField(
        default=False,
        verbose_name="Escluso Accademia",
        help_text="Se attivo, non compare nel negozio Accademia; può essere offerto solo da negozi alternativi/corporativi.",
    )
    non_vendibile = models.BooleanField(
        default=False,
        verbose_name="Non vendibile",
        help_text="Se attivo, non è acquistabile in nessun negozio (né Accademia né speciali).",
    )
    is_pesante = models.BooleanField(
        default=False, 
        verbose_name="È un oggetto Pesante?", 
        help_text="Se attivo, questo oggetto conta per il limite OGP (Oggetti Pesanti)."
    )
    campagna = models.ForeignKey("Campagna", on_delete=models.PROTECT, related_name="oggetti_base", default=get_default_campagna_id, db_index=True)
    
    class Meta: 
        verbose_name = "Oggetto Base (Listino)"
        verbose_name_plural = "Oggetti Base (Listino)"
        ordering = ['tipo_oggetto', 'nome']
    
    def save(self, *args, **kwargs):
        if self.escluso_negozio_ufficiale or self.non_vendibile:
            self.in_vendita = False
        super().save(*args, **kwargs)
    
    def __str__(self): 
        return f"{self.nome} ({self.costo} CR)"

class OggettoBaseStatisticaBase(SyncableModel, models.Model):
    oggetto_base = models.ForeignKey(OggettoBase, on_delete=models.CASCADE)
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore_base = models.IntegerField(default=0)
    class Meta: verbose_name = "Statistica Base Template"; verbose_name_plural = "Statistiche Base Template"

class OggettoBaseModificatore(SyncableModel, models.Model):
    oggetto_base = models.ForeignKey(OggettoBase, on_delete=models.CASCADE)
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore = stat_modificatore_valore_field()
    tipo_modificatore = models.CharField(max_length=3, choices=MODIFICATORE_CHOICES, default=MODIFICATORE_ADDITIVO)
    solo_oggetto_ospitante = models.BooleanField(
        "Solo oggetto ospitante",
        default=False,
        help_text="Se attivo, il modificatore vale solo per le formule dell'oggetto, non per il personaggio.",
    )
    class Meta: verbose_name = "Modificatore Template"; verbose_name_plural = "Modificatori Template"

class Oggetto(A_vista):
    # elementi = models.ManyToManyField(Punteggio, blank=True, through='OggettoElemento')
    caratteristiche = models.ManyToManyField(
        Punteggio, 
        blank=True, 
        through='OggettoCaratteristica', 
        related_name="oggetti_utilizzatori",
        limit_choices_to={'tipo': CARATTERISTICA}
    )
    statistiche = models.ManyToManyField(Statistica, through='OggettoStatistica', blank=True, related_name="oggetti_statistiche")
    statistiche_base = models.ManyToManyField(Statistica, through='OggettoStatisticaBase', blank=True, related_name='oggetti_statistiche_base')
    aura = models.ForeignKey(Punteggio, blank=True, null=True, on_delete=models.SET_NULL, limit_choices_to={'tipo' : AURA}, related_name="oggetti_aura")
    tipo_oggetto = models.CharField(max_length=3, choices=TIPO_OGGETTO_CHOICES, default=TIPO_OGGETTO_FISICO)
    classe_oggetto = models.ForeignKey(ClasseOggetto, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Classe (Slot/Regole)")
    is_tecnologico = models.BooleanField(default=False, verbose_name="È Tecnologico?")
    is_equipaggiato = models.BooleanField(default=False, verbose_name="Equipaggiato?")
    costo_acquisto = models.IntegerField(default=0, verbose_name="Costo (Crediti)")
    attacco_base = models.CharField(
        max_length=200,
        blank=True,
        null=True,
        default=DEFAULT_ATTACK_FORMULA_TEMPLATE,
        help_text="Es. {rango|:RANGO}{molt|:MOLT}{formula_prefix}{formula_target}{formula_source}{danni_mischia}{formula_cura}{formula_status} oppure versione distanza con {danni_distanza}.",
    )
    formula_builder_selezioni = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Selezioni formula builder",
        help_text="Scelte staff dal costruttore formula (sorgente, tipo danno, ecc.).",
    )
    in_vendita = models.BooleanField(default=False, verbose_name="In vendita al negozio?")
    infusione_generatrice = models.ForeignKey('Infusione', on_delete=models.SET_NULL, null=True, blank=True, related_name='oggetti_generati', help_text="L'infusione da cui deriva questa Materia/Mod/Innesto")
    ospitato_su = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='potenziamenti_installati', help_text="L'oggetto su cui questo potenziamento è montato.")
    slot_corpo = models.CharField(max_length=3, choices=SLOT_CORPO_CHOICES, blank=True, null=True, help_text="Solo per Innesti e Mutazioni")
    slot_fisici_possibili = models.CharField(
        max_length=200,
        blank=True,
        null=True,
        help_text="Solo FIS: lista slot equipaggiabili separati da virgola (es. armor,vest).",
    )
    slot_equip = models.CharField(
        max_length=20,
        choices=SLOT_FISICO_CHOICES,
        blank=True,
        null=True,
        help_text="Slot corporeo reale usato dagli oggetti fisici equipaggiati."
    )
    cariche_attuali = models.IntegerField(default=0)
    oggetto_base_generatore = models.ForeignKey(OggettoBase, on_delete=models.SET_NULL, null=True, blank=True, related_name='istanze_generate', help_text="Se creato dal negozio, punta al template originale.")
    data_fine_attivazione = models.DateTimeField(null=True, blank=True, help_text="Se impostato, l'oggetto è attivo fino a questa data.")
    is_pesante = models.BooleanField(
        default=False, 
        verbose_name="È un oggetto Pesante?", 
        help_text="Se attivo, questo oggetto conta per il limite OGP (Oggetti Pesanti)."
    )
    is_danneggiato = models.BooleanField(default=False, verbose_name="Oggetto danneggiato")
    
    def is_active(self):
        """
        Determina se l'oggetto è attivo basandosi sulle regole rigorose del sistema.
        """
        now = timezone.now()
        infusione = self.infusione_generatrice

        # Oggetto danneggiato: sempre non attivo.
        if self.is_danneggiato:
            return False
        
        # --- DEFINIZIONE VARIABILI DI STATO ---
        # Ha una durata prevista?
        has_duration = infusione and infusione.durata_attivazione > 0
        
        # Il timer è attualmente in corso (nel futuro)?
        is_timer_running = False
        if has_duration and self.data_fine_attivazione and self.data_fine_attivazione >= now:
            is_timer_running = True

        # =====================================================================
        # REGOLA 1: COERENZA TEMPORALE (Timer e Durata)
        # =====================================================================
        # "o durata=0 oppure durata>0 e data_fine >= adesso"
        # Se ha una durata MA il timer non sta girando (scaduto o mai partito), è OFF.
        if has_duration and not is_timer_running:
            return False

        # =====================================================================
        # REGOLA 2: SPEGNIMENTO TECNOLOGICO (Batteria)
        # =====================================================================
        # "Un oggetto ... spegne_a_zero_cariche è disattivo quando cariche < 1..."
        # ECCEZIONE: Se ha durata > 0 e il timer gira, rimane acceso (l'ultima carica si sta consumando).
        if self.aura and self.aura.spegne_a_zero_cariche:
            if self.cariche_attuali <= 0 and not is_timer_running:
                return False

        # Se siamo arrivati qui, l'oggetto è "Acceso" dal punto di vista energetico/temporale.
        # Ora verifichiamo se è nella posizione giusta per funzionare.

        # =====================================================================
        # REGOLA 3: POTENZIAMENTI (MOD, MAT, POT)
        # =====================================================================
        # "Attivo solo se montato in oggetto fisico ed esso è equipaggiato"
        if self.ospitato_su:
            # Verifica se l'host è equipaggiato
            if self.ospitato_su.is_equipaggiato:
                return True
            # Supporto per catene (es. Mod su Mod): se l'host è attivo, sono attivo
            elif self.ospitato_su.is_active(): 
                return True
            else:
                return False

        # =====================================================================
        # REGOLA 4: AUMENTI (INN, MUT, AUM)
        # =====================================================================
        # "Attivo se durata=0 o timer valido". (Già verificato sopra).
        # Un aumento esiste solo se ha uno slot corpo o è di tipo Innesto/Mutazione.
        if self.tipo_oggetto in ['INN', 'MUT', 'AUM'] or self.slot_corpo:
            return True

        # =====================================================================
        # REGOLA 5: OGGETTI FISICI (FIS)
        # =====================================================================
        # "Un oggetto fisico è attivo se è equipaggiato, disattivo se non lo è."
        if self.is_equipaggiato:
            return True

        # Fallback: Se è nello zaino (non equipaggiato, non montato, non innestato) -> OFF
        return False

    @property
    def livello(self):
        # Aggiorna il calcolo del livello basandosi sui nuovi componenti
        return self.componenti.aggregate(tot=models.Sum('valore'))['tot'] or 0

    def selezioni_formula_effettive(self):
        """
        Scelte del costruttore formula: prima l'istanza, poi l'infusione
        generatrice, poi il template di listino.
        """
        proprie = self.formula_builder_selezioni or {}
        if isinstance(proprie, dict) and proprie:
            return proprie
        infusione = self.infusione_generatrice
        if infusione is not None:
            sel = infusione.formula_builder_selezioni or {}
            if isinstance(sel, dict) and sel:
                return sel
        base = self.oggetto_base_generatore
        if base is not None:
            sel = base.formula_builder_selezioni or {}
            if isinstance(sel, dict) and sel:
                return sel
        return {}

    def _formula_risolta_da_origini(self):
        """
        Testo formula autorevole.

        Il default di campo (`DEFAULT_ATTACK_FORMULA_TEMPLATE`) non è una
        formula scritta: se l'istanza ce l'ha ancora, vale l'infusione o il
        template di listino. Così una materia con sola capacità non eredita
        il chop di un pugnale.
        """
        formula = (self.attacco_base or "").strip()
        default = DEFAULT_ATTACK_FORMULA_TEMPLATE
        infusione = self.infusione_generatrice
        if infusione is not None:
            formula_inf = (infusione.formula_attacco or "").strip()
            if not formula or formula == default:
                formula = formula_inf
        else:
            base = self.oggetto_base_generatore
            if base is not None:
                formula_base = (base.attacco_base or "").strip()
                if not formula or formula == default:
                    formula = formula_base
        if not formula or formula == default:
            selezioni = self.selezioni_formula_effettive()
            if isinstance(selezioni, dict) and selezioni.get("formula_type") == "capacity":
                return ""
        return formula or ""

    @property
    def formula_testo_effettiva(self):
        """
        Formula da mettere nella descrizione (anche una capacità).
        Vuota se non c'è nulla di scritto, né sull'istanza né sull'origine.
        """
        return self._formula_risolta_da_origini()

    def _istanza_ha_override_attacco(self):
        """True se lo staff ha scritto un attacco sull'istanza, diverso da infusione e default."""
        istanza = (self.attacco_base or "").strip()
        if not istanza or istanza == DEFAULT_ATTACK_FORMULA_TEMPLATE:
            return False
        if istanza.lstrip().startswith("Capacità "):
            return False
        infusione = self.infusione_generatrice
        if infusione is not None and istanza == (infusione.formula_attacco or "").strip():
            return False
        return True

    @property
    def formula_attacco_effettiva(self):
        """
        Formula d'attacco da mostrare come attacco (badge / lista attacchi).

        Non è un attacco: formula vuota, template di default non voluto,
        oppure una capacità (`formula_type=capacity` o testo «Capacità …»).
        Un testo scritto sull'istanza, diverso dall'infusione, resta un attacco.
        """
        formula = self._formula_risolta_da_origini()
        if not formula:
            return ""
        if self._istanza_ha_override_attacco():
            return formula
        if formula.lstrip().startswith("Capacità "):
            return ""
        selezioni = self.selezioni_formula_effettive()
        if isinstance(selezioni, dict) and selezioni.get("formula_type") == "capacity":
            return ""
        return formula

    def motivo_non_cedibile(self):
        """
        Perché l'oggetto non può essere allegato a un messaggio.
        Stringa vuota se è cedibile (anche se modificato con materia o mod).
        """
        if self.tipo_oggetto in (
            TIPO_OGGETTO_INNESTO,
            TIPO_OGGETTO_MUTAZIONE,
            TIPO_OGGETTO_AUMENTO,
        ):
            return "innesti e mutazioni non si inviano"
        if (self.slot_corpo or "").strip():
            return "è installato sul corpo"
        if self.is_equipaggiato:
            return "è equipaggiato"
        if self.ospitato_su_id:
            return "è montato su un altro oggetto"
        return ""

    def snapshot_allegato_messaggio(self):
        """Snapshot messaggio: l'oggetto e le modifiche che restano montate."""
        modifiche = [
            {
                "id": mod.id,
                "sync_id": str(mod.sync_id),
                "nome": mod.nome,
                "tipo_oggetto": mod.tipo_oggetto,
            }
            for mod in self.potenziamenti_installati.all()
        ]
        nome = self.nome
        nomi_mod = [m["nome"] for m in modifiche if m.get("nome")]
        if nomi_mod:
            nome = f"{self.nome} ({', '.join(nomi_mod)})"
        return {
            "id": self.id,
            "sync_id": str(self.sync_id),
            "nome": nome,
            "tipo_oggetto": self.tipo_oggetto,
            "modifiche": modifiche,
        }

    def trasferisci_in_inventario(self, nuovo, data=None):
        """
        Cede l'oggetto a un altro inventario.
        Materia e mod già montate restano montate: non tornano nello zaino
        e non si staccano dall'oggetto trasferito.
        """
        figli_ids = list(self.potenziamenti_installati.values_list("pk", flat=True))
        self.sposta_in_inventario(nuovo, data=data)
        if not figli_ids:
            return
        for figlio in type(self).objects.filter(pk__in=figli_ids):
            if figlio.ospitato_su_id != self.pk:
                figlio.ospitato_su_id = self.pk
                figlio.save(update_fields=["ospitato_su", "updated_at"])

    @property
    def TestoFormattato(self): 
        from .sezioni_condizionali import html_sezioni_append, statistiche_base_per_item
        stats = statistiche_base_per_item(self, personaggio=None)
        ctx = {
            'livello': self.livello,
            'aura': self.aura,
            'item_modifiers': raccogli_modificatori_solo_oggetto(self),
            'formula_builder_selezioni': self.selezioni_formula_effettive(),
            'attack_formula_template': self.formula_attacco_effettiva,
            'formula_kind': FORMULA_SCOPE_ATTACK,
        }
        formula_testo = self.formula_testo_effettiva
        base_text = formatta_testo_generico(
            self.testo,
            formula=formula_testo,
            statistiche_base=stats,
            context=ctx,
        )
        extra = html_sezioni_append(self, None, context=ctx, statistiche_base=stats)
        return (
            base_text
            + extra
            + genera_html_cariche(self, None)
            + genera_html_montaggio_classi_oggetto(self)
        )
    
    @property
    def inventario_corrente(self):
        t = self.tracciamento_inventario.filter(data_fine__isnull=True).first()
        return t.inventario if t else None
    def sposta_in_inventario(self, nuovo, data=None):
        if data is None: data = timezone.now()
        with transaction.atomic():
            if self.ospitato_su: self.ospitato_su = None; self.save()
            curr = self.tracciamento_inventario.filter(data_fine__isnull=True).first()
            if curr:
                if curr.inventario == nuovo: return
                curr.data_fine = data; curr.save()
            if nuovo: OggettoInInventario.objects.create(oggetto=self, inventario=nuovo, data_inizio=data)
    
    def clean(self):
        if self.ospitato_su == self: raise ValidationError("Un oggetto non può essere installato su se stesso.")
        
    @property
    def is_active_timer(self):
        """Restituisce True se il timer è attivo e non scaduto."""
        if not self.data_fine_attivazione:
            return False
        return timezone.now() < self.data_fine_attivazione


class OggettoSezioneCondizionale(SyncableModel, models.Model):
    """
    Blocco extra (testo + stats) visibile/attivo sull'oggetto solo se le
    condizioni JSON sono soddisfatte dal personaggio.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    oggetto = models.ForeignKey(
        Oggetto, on_delete=models.CASCADE, related_name="sezioni_condizionali"
    )
    ordine = models.PositiveIntegerField(default=0)
    testo = models.TextField("Testo addizionale", blank=True, default="")
    condizioni = models.JSONField(
        default=dict,
        blank=True,
        help_text='Gruppo requisiti AND/OR: {"operator":"AND"|"OR","requisiti":[...]}.',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ordine", "created_at"]
        verbose_name = "Sezione condizionale oggetto"
        verbose_name_plural = "Sezioni condizionali oggetto"

    def __str__(self):
        return f"Sezione {self.ordine} di {self.oggetto_id}"


class OggettoSezioneStatisticaBase(SyncableModel, models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sezione = models.ForeignKey(
        OggettoSezioneCondizionale,
        on_delete=models.CASCADE,
        related_name="statistiche_base",
    )
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore_base = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("sezione", "statistica")
        verbose_name = "Statistica base sezione oggetto"
        verbose_name_plural = "Statistiche base sezioni oggetto"

    def __str__(self):
        return f"{self.statistica}: {self.valore_base}"


class OggettoSezioneStatistica(SyncableModel, models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sezione = models.ForeignKey(
        OggettoSezioneCondizionale,
        on_delete=models.CASCADE,
        related_name="modificatori",
    )
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore = stat_modificatore_valore_field()
    tipo_modificatore = models.CharField(
        max_length=3, choices=MODIFICATORE_CHOICES, default=MODIFICATORE_ADDITIVO
    )
    solo_oggetto_ospitante = models.BooleanField(
        "Solo oggetto ospitante",
        default=False,
        help_text="Se attivo, il modificatore vale solo per le formule dell'oggetto, non per il personaggio.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("sezione", "statistica")
        verbose_name = "Modificatore sezione oggetto"
        verbose_name_plural = "Modificatori sezioni oggetto"

    def __str__(self):
        return f"{self.statistica}: {self.valore}"


def aura_delega_mattoni_a_secondaria(aura):
    """
    True se i mattoni dell'infusione non stanno sull'aura primaria.

    Tecnologica e Innata consentono solo se stesse: la palette è la primaria.
    Trasmutatore e Alchimia consentono aure diverse (magica, sacra, …):
    la palette è l'aura di infusione scelta.
    """
    if aura is None or not getattr(aura, "pk", None):
        return False
    cached = getattr(aura, "_delega_mattoni_cache", None)
    if cached is not None:
        return cached
    prefetched = getattr(aura, "_prefetched_objects_cache", {}).get("aure_infusione_consentite")
    if prefetched is not None:
        delega = any(other.pk != aura.pk for other in prefetched)
    else:
        delega = aura.aure_infusione_consentite.exclude(pk=aura.pk).exists()
    try:
        aura._delega_mattoni_cache = delega
    except Exception:
        pass
    return delega


def aura_palette_mattoni(primaria, secondaria):
    """Aura i cui Mattone danno il nome da mostrare. Il DB resta sulle caratteristiche."""
    if aura_delega_mattoni_a_secondaria(primaria):
        return secondaria
    return primaria


def etichetta_mattone(mattone):
    """Nome visibile: «Fuoco (DEX)». Senza sigla resta il solo nome del mattone."""
    nome = (getattr(mattone, "nome", None) or "").strip()
    caratteristica = getattr(mattone, "caratteristica_associata", None)
    sigla = ((getattr(caratteristica, "sigla", None) or "") if caratteristica is not None else "").strip()
    if nome and sigla:
        return f"{nome} ({sigla})"
    return nome or sigla


def scheda_mattone(mattone):
    """Scheda pubblica del mattone, stessi campi mostrati dal widget wiki."""
    car = getattr(mattone, "caratteristica_associata", None)
    aura = getattr(mattone, "aura", None)
    mostra = getattr(mattone, "mostra_classi_arma", None) or "nessuno"
    classi_materia = []
    classi_mod = []
    if car is not None and mostra == "materia":
        classi_materia = list(
            ClasseOggetto.objects.filter(mattoni_materia_permessi=car)
            .order_by("nome")
            .values("id", "nome")
        )
    elif car is not None and mostra == "mod":
        classi_mod = [
            {
                "id": row.classe_oggetto_id,
                "nome": row.classe_oggetto.nome,
                "max_installabili": row.max_installabili,
            }
            for row in ClasseOggettoLimiteMod.objects.filter(caratteristica=car)
            .select_related("classe_oggetto")
            .order_by("classe_oggetto__nome")
        ]
    tipo_display = ""
    if hasattr(mattone, "get_tipo_display"):
        try:
            tipo_display = mattone.get_tipo_display() or ""
        except Exception:
            tipo_display = ""
    colore = getattr(mattone, "colore", "") or ""

    def _breve(punteggio):
        if punteggio is None:
            return None
        return {
            "id": punteggio.id,
            "nome": punteggio.nome,
            "sigla": getattr(punteggio, "sigla", "") or "",
            "colore": str(getattr(punteggio, "colore", "") or ""),
            "icona_url": getattr(punteggio, "icona_url", None),
        }

    return {
        "id": mattone.id,
        "nome": mattone.nome,
        "sigla": getattr(mattone, "sigla", "") or "",
        "tipo": getattr(mattone, "tipo", "") or "",
        "tipo_display": tipo_display,
        "ordine": getattr(mattone, "ordine", 0) or 0,
        "colore": str(colore) if colore else "",
        "icona_url": getattr(mattone, "icona_url", None),
        "descrizione": getattr(mattone, "descrizione", "") or "",
        "descrizione_mattone": getattr(mattone, "descrizione_mattone", "") or "",
        "descrizione_metatalento": getattr(mattone, "descrizione_metatalento", "") or "",
        "mostra_classi_arma": mostra,
        "classi_arma_materia": classi_materia,
        "classi_arma_mod": classi_mod,
        "aura": _breve(aura),
        "caratteristica_associata": _breve(car),
    }


def nomi_mattone_per_caratteristica(aura, caratteristica_ids):
    """Mappa caratteristica_id → etichetta del mattone di quell'aura."""
    ids = [cid for cid in (caratteristica_ids or []) if cid]
    if aura is None or not ids:
        return {}
    out = {}
    for mattone in (
        Mattone.objects.filter(
            aura=aura,
            caratteristica_associata_id__in=ids,
            indice_componente__isnull=True,
        )
        .select_related("caratteristica_associata")
        .order_by("ordine", "nome", "id")
    ):
        out.setdefault(mattone.caratteristica_associata_id, etichetta_mattone(mattone))
    return out


def schede_mattone_per_caratteristica(aura, caratteristica_ids):
    """Mappa caratteristica_id → scheda wiki del mattone di quell'aura."""
    ids = [cid for cid in (caratteristica_ids or []) if cid]
    if aura is None or not ids:
        return {}
    out = {}
    for mattone in (
        Mattone.objects.filter(
            aura=aura,
            caratteristica_associata_id__in=ids,
            indice_componente__isnull=True,
        )
        .select_related("caratteristica_associata", "aura")
        .order_by("ordine", "nome", "id")
    ):
        out.setdefault(mattone.caratteristica_associata_id, scheda_mattone(mattone))
    return out


def aura_fonte_mattoni_per_infusione(infusione):
    """Punteggio-aura la cui palette di Mattone definisce i componenti dell'infusione."""
    return aura_palette_mattoni(
        getattr(infusione, "aura_richiesta", None),
        getattr(infusione, "aura_infusione", None),
    )


def aura_fonte_mattoni_per_proposta(proposta):
    """
    Aura da usare per divieti/obblighi di mattone sulle proposte.
    Cerimoniali: None (nessuna tessitura mattoni).
    """
    if proposta.tipo == TIPO_PROPOSTA_CERIMONIALE:
        return None
    if proposta.tipo == TIPO_PROPOSTA_INFUSIONE:
        return aura_palette_mattoni(proposta.aura, proposta.aura_infusione)
    return proposta.aura


def aura_fonte_mattoni_per_tecnica(tecnica):
    """Aura palette mattoni per catalogo tessiture / infusioni / cerimoniali."""
    if isinstance(tecnica, Cerimoniale):
        return None
    if isinstance(tecnica, Infusione):
        return aura_fonte_mattoni_per_infusione(tecnica)
    return tecnica.aura_richiesta


class PersonaggioQuerySet(models.QuerySet):
    def attivi(self):
        return self.filter(eliminato_at__isnull=True)

    def eliminati(self):
        return self.filter(eliminato_at__isnull=False)


class PersonaggioActiveManager(models.Manager.from_queryset(PersonaggioQuerySet)):
    def get_queryset(self):
        return super().get_queryset().filter(eliminato_at__isnull=True)


class PersonaggioAllManager(models.Manager.from_queryset(PersonaggioQuerySet)):
    pass


class Personaggio(Inventario):
    objects = PersonaggioActiveManager()
    all_objects = PersonaggioAllManager()

    proprietario = models.ForeignKey(User, on_delete=models.SET_NULL, related_name="personaggi", null=True, blank=True)
    tipologia = models.ForeignKey(TipologiaPersonaggio, on_delete=models.PROTECT, related_name="personaggi", default=get_default_tipologia)
    segno_zodiacale = models.ForeignKey("SegnoZodiacale", on_delete=models.SET_NULL, related_name="personaggi", null=True, blank=True)
    era = models.ForeignKey("Era", on_delete=models.SET_NULL, related_name="personaggi", null=True, blank=True)
    prefettura = models.ForeignKey("Prefettura", on_delete=models.SET_NULL, related_name="personaggi", null=True, blank=True)
    prefettura_esterna = models.BooleanField(default=False)
    campagna = models.ForeignKey("Campagna", on_delete=models.PROTECT, related_name="personaggi", default=get_default_campagna_id, db_index=True)
    watch_enabled = models.BooleanField(default=False, db_index=True)
    prestigio = models.PositiveIntegerField(
        default=0,
        verbose_name="Prestigio",
        help_text=(
            "Punteggio di Prestigio del personaggio: peso social su post, commenti e like. "
            "Assegnato dallo staff, dalla partecipazione agli eventi e dalle task. "
            "Cariche, carriere e KORP non lo modificano."
        ),
    )
    punti_luminosi = models.PositiveIntegerField(
        default=0,
        verbose_name="Punteggio luminoso",
        help_text="Contatore task a allineamento luminoso risolte (visibile allo staff).",
    )
    punti_oscuri = models.PositiveIntegerField(
        default=0,
        verbose_name="Punteggio oscuro",
        help_text="Contatore task a allineamento oscuro risolte (visibile allo staff).",
    )
    punti_grigi = models.PositiveIntegerField(
        default=0,
        verbose_name="Punteggio grigio",
        help_text="Contatore task a allineamento grigio risolte (visibile allo staff).",
    )
    badge_instafame = models.CharField(
        max_length=8,
        choices=[
            ("", "Nessuno"),
            ("GOLD", "Utente Gold"),
            ("DIAMOND", "Utente Diamond"),
            ("PREMIUM", "Utente Premium"),
        ],
        default="",
        blank=True,
        verbose_name="Badge InstaFame",
        help_text="Badge verificato mostrato nel profilo social e sotto il nome su post/storie.",
    )
    png_tag_instafame = models.BooleanField(
        default=True,
        verbose_name="PnG taggabile su InstaFame",
        help_text=(
            "Solo per personaggi non giocanti. Se disattivo, il PnG non compare "
            "nei suggerimenti @ e non viene citato. I PG restano sempre taggabili."
        ),
    )
    png_chiamabile = models.BooleanField(
        default=True,
        verbose_name="PnG chiamabile",
        help_text=(
            "Solo per PnG. Se disattivo, gli altri non possono avviare una chiamata "
            "vocale verso questo personaggio. I PG sono sempre chiamabili."
        ),
    )
    png_destinatario_messaggi = models.BooleanField(
        default=True,
        verbose_name="PnG destinatario messaggi",
        help_text=(
            "Solo per PnG. Se disattivo, non compare nella ricerca destinatari. "
            "Rispondere a un messaggio già inviato dal PnG resta possibile. "
            "I PG sono sempre destinatari."
        ),
    )
    png_pubblica_instafame = models.BooleanField(
        default=True,
        verbose_name="PnG può postare su InstaFame",
        help_text=(
            "Solo per PnG. Se disattivo, non può pubblicare post, storie o post "
            "nei gruppi. Commenti e like restano disponibili. I PG possono sempre pubblicare."
        ),
    )
    data_nascita = models.DateTimeField(default=timezone.now)
    data_morte = models.DateTimeField(null=True, blank=True)
    eliminato_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        verbose_name="Eliminato il",
        help_text="Se valorizzato, il personaggio è archiviato e non compare nell'app.",
    )
    costume = models.TextField(blank=True, null=True, verbose_name="Appunti Costume")
    foto_trucco = models.ImageField(
        upload_to="personaggi/costume/trucco/%Y/%m/",
        null=True,
        blank=True,
        verbose_name="Foto trucco (staff)",
    )
    foto_outfit = models.ImageField(
        upload_to="personaggi/costume/outfit/%Y/%m/",
        null=True,
        blank=True,
        verbose_name="Foto outfit (staff)",
    )
    note_master = models.TextField(
        blank=True,
        null=True,
        verbose_name="Note master (interne)",
        help_text="Annotazioni visibili solo allo staff; non mostrate al giocatore.",
    )
    
    abilita_possedute = models.ManyToManyField(Abilita, through='PersonaggioAbilita', blank=True)
    attivate_possedute = models.ManyToManyField(Attivata, through='PersonaggioAttivata', blank=True)
    infusioni_possedute = models.ManyToManyField(Infusione, through='PersonaggioInfusione', blank=True)
    tessiture_possedute = models.ManyToManyField(Tessitura, through='PersonaggioTessitura', blank=True)
    modelli_aura = models.ManyToManyField(ModelloAura, through='PersonaggioModelloAura', blank=True, verbose_name="Modelli di Aura")
    statistiche_temporanee = models.JSONField(default=dict, blank=True, verbose_name="Valori Correnti Statistiche")
    risorse_consumabili = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Risorse a pool (corrente)",
        help_text='Contatori attuali per statistiche con pool (es. {"FRT": 2}). Se assente, si assume pari al massimo.',
    )

    # Statistiche base del personaggio (valori intrinseci, separati dalle abilità)
    statistiche_base = models.ManyToManyField(Statistica, through='PersonaggioStatisticaBase', blank=True, related_name='personaggi_base')
    
    # --- CAMPO CERIMONIALI ---
    cerimoniali_posseduti = models.ManyToManyField(Cerimoniale, through='PersonaggioCerimoniale', blank=True)
    impostazioni_ui = models.JSONField(default=dict, blank=True, verbose_name="Impostazioni UI")
    riserva = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name="Riserva scommesse (legacy)",
        help_text=(
            "Deprecato: assorbita nel conto deposito. Tenuto a 0 dopo migrazione; "
            "usare crediti_deposito / economia_crediti."
        ),
    )
    # -------------------
    
    class Meta: 
        verbose_name="Personaggio"
        verbose_name_plural="Personaggi"
        
    def __str__(self): 
        return self.nome

    def save(self, *args, **kwargs):
        from personaggi.costume_images import optimize_costume_image_field

        if self.foto_trucco:
            self.foto_trucco = optimize_costume_image_field(self.foto_trucco)
        if self.foto_outfit:
            self.foto_outfit = optimize_costume_image_field(self.foto_outfit)
        super().save(*args, **kwargs)
    
    def aggiungi_log(self, t): 
        PersonaggioLog.objects.create(personaggio=self, testo_log=t)
    
    def modifica_crediti(self, i, d, *, conto=None, evento=None):
        from personaggi.economia_crediti import CONTO_CORRENTE, modifica_crediti as _mod

        return _mod(self, i, d, conto=conto or CONTO_CORRENTE, evento=evento)
    
    def modifica_pc(self, i, d): 
        PuntiCaratteristicaMovimento.objects.create(personaggio=self, importo=i, descrizione=d)

    def modifica_prestigio(self, delta, descrizione=""):
        """Variazione del punteggio Prestigio. Non scende sotto zero. Ledger completo → v2."""
        delta = int(delta or 0)
        if delta == 0:
            return self.prestigio
        attuale = max(0, int(self.prestigio or 0))
        nuovo = max(0, attuale + delta)
        self.prestigio = nuovo
        self.save(update_fields=["prestigio", "updated_at"])
        segno = "+" if delta >= 0 else ""
        self.aggiungi_log(f"Prestigio {segno}{delta} (ora {nuovo}) — {descrizione or 'variazione Prestigio'}")
        return nuovo

    def modifica_punteggio_allineamento(self, allineamento, delta=1, descrizione=""):
        """
        Variazione contatori luminoso/oscuro/grigio (task).
        ``allineamento``: LUMINOSA | OSCURA | GRIGIA (o alias lowercase).
        """
        delta = int(delta or 0)
        if delta == 0:
            return None
        key = (allineamento or "").strip().upper()
        field_map = {
            "LUMINOSA": "punti_luminosi",
            "LUMINOSO": "punti_luminosi",
            "OSCURA": "punti_oscuri",
            "OSCURO": "punti_oscuri",
            "GRIGIA": "punti_grigi",
            "GRIGIO": "punti_grigi",
        }
        field = field_map.get(key)
        if not field:
            return None
        attuale = max(0, int(getattr(self, field, 0) or 0))
        nuovo = max(0, attuale + delta)
        setattr(self, field, nuovo)
        self.save(update_fields=[field, "updated_at"])
        label = {
            "punti_luminosi": "Luminoso",
            "punti_oscuri": "Oscuro",
            "punti_grigi": "Grigio",
        }[field]
        segno = "+" if delta >= 0 else ""
        self.aggiungi_log(
            f"Punteggio {label} {segno}{delta} (ora {nuovo}) — {descrizione or 'variazione allineamento'}"
        )
        return nuovo

    def modifica_riserva_scommesse(self, delta, motivo):
        """Legacy staff: variazione sul conto deposito (ex-riserva)."""
        from personaggi.economia_crediti import CONTO_DEPOSITO, addebita, modifica_crediti, saldo_deposito

        delta = Decimal(str(delta)).quantize(Decimal("0.01"))
        if delta == 0:
            return
        if delta < 0:
            addebita(
                self,
                -delta,
                f"Staff deposito (ex-riserva) — {motivo}",
                conto=CONTO_DEPOSITO,
                allow_monoconto_fallback=False,
            )
        else:
            modifica_crediti(self, delta, f"Staff deposito (ex-riserva) — {motivo}", conto=CONTO_DEPOSITO)
        # Mantieni campo legacy a 0
        if self.riserva and Decimal(str(self.riserva)) != 0:
            self.riserva = Decimal("0.00")
            self.save(update_fields=["riserva", "updated_at"])
        segno = "+" if delta >= 0 else ""
        self.aggiungi_log(f"Deposito (ex-riserva) {segno}{delta} CR — {motivo} (saldo {saldo_deposito(self)})")

    def imposta_riserva_scommesse(self, valore, motivo):
        """Legacy staff: imposta saldo deposito (ex-riserva) al valore indicato."""
        from personaggi.economia_crediti import CONTO_DEPOSITO, modifica_crediti, saldo_deposito

        valore = max(Decimal("0.00"), Decimal(str(valore)).quantize(Decimal("0.01")))
        attuale = saldo_deposito(self)
        delta = (valore - attuale).quantize(Decimal("0.01"))
        if delta != 0:
            modifica_crediti(
                self,
                delta,
                f"Staff deposito impostato a {valore} (era {attuale}) — {motivo}",
                conto=CONTO_DEPOSITO,
            )
        if self.riserva and Decimal(str(self.riserva)) != 0:
            self.riserva = Decimal("0.00")
            self.save(update_fields=["riserva", "updated_at"])
        self.aggiungi_log(
            f"Deposito (ex-riserva) impostato a {valore} CR (era {attuale}) — {motivo}"
        )

    def ha_eventi_iniziati(self):
        now = timezone.now()
        return self.eventi_partecipati.filter(
            models.Q(started_at__isnull=False) | models.Q(data_inizio__lte=now)
        ).exists()

    def can_edit_era_prefettura(self):
        from personaggi.modificabilita import personaggio_scheda_modifica_libera

        if personaggio_scheda_modifica_libera(self):
            return True
        return not self.ha_eventi_iniziati()

    def _sync_abilita_default_era(self):
        # Rimuove solo le abilità "gratuite da era/regione" già assegnate in precedenza.
        PersonaggioAbilita.objects.filter(
            personaggio=self,
            origine__in=[PERSONAGGIO_ABILITA_ORIGINE_ERA_DEFAULT, PERSONAGGIO_ABILITA_ORIGINE_REGIONE_DEFAULT],
        ).delete()

        possessed_ids = set(
            PersonaggioAbilita.objects.filter(personaggio=self).values_list("abilita_id", flat=True)
        )

        nuovi_link = []

        if self.era_id:
            default_era_ids = EraAbilita.objects.filter(
                era_id=self.era_id,
                is_default=True,
            ).values_list("abilita_id", flat=True)
            for abilita_id in default_era_ids:
                if abilita_id in possessed_ids:
                    continue
                nuovi_link.append(
                    PersonaggioAbilita(
                        personaggio=self,
                        abilita_id=abilita_id,
                        origine=PERSONAGGIO_ABILITA_ORIGINE_ERA_DEFAULT,
                    )
                )
                possessed_ids.add(abilita_id)

        regione_id = getattr(self.prefettura, "regione_id", None)
        if regione_id:
            default_regione_ids = RegioneAbilita.objects.filter(
                regione_id=regione_id,
                is_default=True,
            ).values_list("abilita_id", flat=True)
            for abilita_id in default_regione_ids:
                if abilita_id in possessed_ids:
                    continue
                nuovi_link.append(
                    PersonaggioAbilita(
                        personaggio=self,
                        abilita_id=abilita_id,
                        origine=PERSONAGGIO_ABILITA_ORIGINE_REGIONE_DEFAULT,
                    )
                )
                possessed_ids.add(abilita_id)

        if nuovi_link:
            PersonaggioAbilita.objects.bulk_create(nuovi_link, ignore_conflicts=True)

    def _sync_abilita_default_carriere(self):
        from personaggi.carriere_abilita_default import sync_abilita_default_carriere_for_personaggio

        sync_abilita_default_carriere_for_personaggio(self)

    def assegna_era_e_prefettura(self, era=None, prefettura=None, prefettura_esterna=False, force=False):
        if not force and not self.can_edit_era_prefettura():
            raise ValidationError("Non è più possibile cambiare Era dopo l'inizio del primo evento.")

        if prefettura and era and prefettura.era_id != era.id and not prefettura_esterna:
            raise ValidationError("La prefettura selezionata non appartiene all'era indicata.")
        if prefettura and not era:
            raise ValidationError("Impossibile impostare una prefettura senza selezionare un'era.")

        self.era = era
        self.prefettura = prefettura
        self.prefettura_esterna = bool(prefettura_esterna)
        self.save(update_fields=["era", "prefettura", "prefettura_esterna", "updated_at"])
        self._sync_abilita_default_era()

    def get_valore_massimo_risorsa_runtime(self, sigla):
        """
        Tetto massimo per rigenerazioni e consumi pool (risorse_consumabili).
        Se su Statistica è impostato massimo_pool_sigla, il massimo viene letto da quella sigla.
        """
        sigla = (sigla or '').strip().upper()
        if not sigla:
            return 0
        st = Statistica.objects.filter(sigla=sigla).first()
        ref = ''
        if st and getattr(st, 'massimo_pool_sigla', None):
            ref = (st.massimo_pool_sigla or '').strip().upper()
        if ref:
            return self.get_valore_statistica(ref)
        return self.get_valore_statistica(sigla)

    def get_risorsa_corrente(self, sigla):
        """Punti correnti nel pool per una statistica contrassegnata come risorsa (es. FRT)."""
        stat = Statistica.objects.filter(sigla=sigla, is_risorsa_pool=True).first()
        if not stat:
            return 0
        max_v = self.get_valore_massimo_risorsa_runtime(sigla)
        if max_v <= 0:
            return 0
        raw = (self.risorse_consumabili or {}).get(sigla)
        if raw is None:
            if getattr(stat, "pool_corrente_default_pieno_se_assente", True):
                return max_v
            return 0
        try:
            v = int(raw)
        except (TypeError, ValueError):
            return max_v if getattr(stat, "pool_corrente_default_pieno_se_assente", True) else 0
        return max(0, min(v, max_v))

    def _get_cfg_recupero_risorsa(self, sigla):
        stat = Statistica.objects.filter(sigla=sigla, is_risorsa_pool=True).first()
        if not stat or not stat.auto_recupero_attivo:
            return None
        interval_seconds = max(1, int(stat.auto_recupero_intervallo_secondi or 0))
        step = max(1, int(stat.auto_recupero_step or 0))
        return {
            'interval_seconds': interval_seconds,
            'step': step,
            'stat_nome': stat.nome,
        }

    def _parse_recupero_item(self, raw):
        if not isinstance(raw, dict):
            return None
        sigla = (raw.get('stat_sigla') or '').strip().upper()
        if not sigla:
            return None
        interval = (
            raw.get('interval_seconds')
            or raw.get('ogni_secondi')
            or raw.get('every_seconds')
        )
        if interval in (None, ''):
            minutes = raw.get('interval_minutes') or raw.get('ogni_minuti') or raw.get('every_minutes')
            if minutes not in (None, ''):
                try:
                    interval = int(minutes) * 60
                except Exception:
                    interval = None
        try:
            interval = max(1, int(interval))
        except Exception:
            return None
        try:
            step = max(1, int(raw.get('step', 1)))
        except Exception:
            step = 1
        return {'stat_sigla': sigla, 'interval_seconds': interval, 'step': step}

    def _get_cfg_recuperi_da_abilita(self):
        out = {}
        for ab in self.abilita_possedute.all():
            spec = ab.recupero_risorsa
            if not spec:
                continue
            entries = []
            if isinstance(spec, list):
                entries = spec
            elif isinstance(spec, dict):
                if isinstance(spec.get('rigenerazioni'), list):
                    entries = spec.get('rigenerazioni') or []
                else:
                    entries = [spec]
            for raw in entries:
                item = self._parse_recupero_item(raw)
                if not item:
                    continue
                sigla = item['stat_sigla']
                if sigla == 'CHK':
                    sigla = 'CHA'
                row = out.get(sigla)
                if not row:
                    out[sigla] = {
                        'interval_seconds': item['interval_seconds'],
                        'step': item['step'],
                        'fonti': [ab.nome],
                    }
                else:
                    row['interval_seconds'] = min(row['interval_seconds'], item['interval_seconds'])
                    row['step'] = max(row['step'], item['step'])
                    row['fonti'].append(ab.nome)
        return out

    def _is_recupero_enabled_now(self, now_ts=None):
        now_ts = now_ts or timezone.now()
        # PNG: rigenerazione sempre attiva, anche fuori evento.
        if self.tipologia and not self.tipologia.giocante:
            return True
        try:
            return self.eventi_partecipati.filter(data_inizio__lte=now_ts, data_fine__gte=now_ts).exists()
        except Exception:
            return False

    def get_risorsa_corrente_runtime(self, sigla):
        stat = Statistica.objects.filter(sigla=sigla).first()
        if not stat:
            return 0
        max_v = self.get_valore_massimo_risorsa_runtime(sigla)
        if max_v <= 0:
            return 0
        if stat.is_risorsa_pool:
            return self.get_risorsa_corrente(sigla)
        cur_key = f'{sigla}_CUR'
        raw = (self.statistiche_temporanee or {}).get(cur_key, (self.statistiche_temporanee or {}).get(sigla))
        if raw is None:
            return max_v
        try:
            v = int(raw)
        except (TypeError, ValueError):
            return max_v
        return max(0, min(v, max_v))

    def _set_risorsa_corrente_runtime(self, sigla, valore):
        stat = Statistica.objects.filter(sigla=sigla).first()
        if stat and stat.is_risorsa_pool:
            self._set_risorsa_corrente(sigla, valore)
            return
        key = f'{sigla}_CUR'
        temp = dict(self.statistiche_temporanee or {})
        temp[key] = valore
        self.statistiche_temporanee = temp

    def get_cfg_recuperi_automatici(self):
        cfg = self._get_cfg_recuperi_da_abilita()
        # Compatibilità con la configurazione legacy su Statistica (pool).
        for st in Statistica.objects.filter(is_risorsa_pool=True, auto_recupero_attivo=True):
            sigla = st.sigla
            row = cfg.get(sigla)
            interval_seconds = max(1, int(st.auto_recupero_intervallo_secondi or 1))
            step = max(1, int(st.auto_recupero_step or 1))
            if not row:
                cfg[sigla] = {'interval_seconds': interval_seconds, 'step': step, 'fonti': ['statistica:auto']}
            else:
                row['interval_seconds'] = min(row['interval_seconds'], interval_seconds)
                row['step'] = max(row['step'], step)
        return cfg

    def sync_recuperi_automatici(self, now_ts=None, only_sigla=None):
        now_ts = now_ts or timezone.now()
        cfg_map = self.get_cfg_recuperi_automatici()
        if only_sigla:
            only_sigla = only_sigla.upper()
            cfg_map = {k: v for k, v in cfg_map.items() if k == only_sigla}

        enabled_now = self._is_recupero_enabled_now(now_ts=now_ts)
        rec_qs = RecuperoRisorsaAttivo.objects.filter(personaggio=self)
        if only_sigla:
            rec_qs = rec_qs.filter(statistica_sigla=only_sigla)
        existing_map = {r.statistica_sigla: r for r in rec_qs}

        all_sigle = set(existing_map.keys()) | set(cfg_map.keys())
        for sigla in all_sigle:
            cfg = cfg_map.get(sigla)
            rec = existing_map.get(sigla)
            max_v = self.get_valore_massimo_risorsa_runtime(sigla)
            cur = self.get_risorsa_corrente_runtime(sigla)
            has_cfg = bool(cfg and max_v > 0 and cur < max_v)

            if not has_cfg:
                if rec and rec.is_active:
                    rec.is_active = False
                    rec.pause_started_at = None
                    rec.save(update_fields=['is_active', 'pause_started_at', 'updated_at'])
                continue

            next_tick = now_ts + timedelta(seconds=cfg['interval_seconds'])
            if rec:
                updates = []
                if not rec.is_active:
                    rec.is_active = True
                    rec.started_at = now_ts
                    rec.next_tick_at = next_tick
                    rec.pause_started_at = None if enabled_now else now_ts
                    updates.extend(['is_active', 'started_at', 'next_tick_at', 'pause_started_at'])
                if rec.interval_seconds != cfg['interval_seconds']:
                    rec.interval_seconds = cfg['interval_seconds']
                    updates.append('interval_seconds')
                if rec.step != cfg['step']:
                    rec.step = cfg['step']
                    updates.append('step')
                if enabled_now:
                    if rec.pause_started_at:
                        shift = now_ts - rec.pause_started_at
                        rec.next_tick_at = rec.next_tick_at + shift
                        rec.pause_started_at = None
                        updates.extend(['next_tick_at', 'pause_started_at'])
                else:
                    if rec.pause_started_at is None:
                        rec.pause_started_at = now_ts
                        updates.append('pause_started_at')
                if updates:
                    updates.append('updated_at')
                    rec.save(update_fields=updates)
                continue

            RecuperoRisorsaAttivo.objects.create(
                personaggio=self,
                statistica_sigla=sigla,
                started_at=now_ts,
                next_tick_at=next_tick,
                interval_seconds=cfg['interval_seconds'],
                step=cfg['step'],
                is_active=True,
                pause_started_at=None if enabled_now else now_ts,
            )

    def sync_recupero_risorsa(self, sigla, now_ts=None):
        """
        Sincronizza start/stop del recupero automatico in base al valore corrente.
        """
        now_ts = now_ts or timezone.now()
        cfg = self._get_cfg_recupero_risorsa(sigla)
        existing = RecuperoRisorsaAttivo.objects.filter(personaggio=self, statistica_sigla=sigla).first()
        max_v = self.get_valore_massimo_risorsa_runtime(sigla)
        cur = self.get_risorsa_corrente(sigla)

        if not cfg or max_v <= 0 or cur >= max_v:
            if existing and existing.is_active:
                existing.is_active = False
                existing.save(update_fields=['is_active', 'updated_at'])
            return

        next_tick = now_ts + timedelta(seconds=cfg['interval_seconds'])
        if existing:
            updates = []
            if not existing.is_active:
                existing.is_active = True
                updates.append('is_active')
            if existing.interval_seconds != cfg['interval_seconds']:
                existing.interval_seconds = cfg['interval_seconds']
                updates.append('interval_seconds')
            if existing.step != cfg['step']:
                existing.step = cfg['step']
                updates.append('step')
            # Se il timer non era attivo, riparte da ora.
            if 'is_active' in updates:
                existing.started_at = now_ts
                existing.next_tick_at = next_tick
                updates.extend(['started_at', 'next_tick_at'])
            if updates:
                updates.append('updated_at')
                existing.save(update_fields=updates)
            return

        RecuperoRisorsaAttivo.objects.create(
            personaggio=self,
            statistica_sigla=sigla,
            started_at=now_ts,
            next_tick_at=next_tick,
            interval_seconds=cfg['interval_seconds'],
            step=cfg['step'],
            is_active=True,
        )

    def advance_recuperi_risorse(self, now_ts=None, only_sigla=None):
        """
        Applica i tick maturati (idempotente rispetto a now_ts) e ferma i timer a cap raggiunto.
        """
        now_ts = now_ts or timezone.now()
        self.sync_recuperi_automatici(now_ts=now_ts, only_sigla=only_sigla)
        rec_qs = RecuperoRisorsaAttivo.objects.filter(personaggio=self, is_active=True)
        if only_sigla:
            rec_qs = rec_qs.filter(statistica_sigla=only_sigla)
        recs = list(rec_qs)
        if not recs:
            return {}

        out = {}
        changed = False
        rc = dict(self.risorse_consumabili or {})
        temp_stats = dict(self.statistiche_temporanee or {})

        for rec in recs:
            sigla = rec.statistica_sigla
            max_v = self.get_valore_massimo_risorsa_runtime(sigla)
            cur = self.get_risorsa_corrente_runtime(sigla)
            if max_v <= 0 or cur >= max_v:
                rec.is_active = False
                rec.save(update_fields=['is_active', 'updated_at'])
                out[sigla] = {'active': False, 'valore_corrente': cur, 'valore_max': max_v}
                continue

            if rec.pause_started_at:
                remaining = max(0, int((rec.next_tick_at - now_ts).total_seconds()))
                out[sigla] = {
                    'active': True,
                    'paused': True,
                    'valore_corrente': cur,
                    'valore_max': max_v,
                    'next_tick_at': rec.next_tick_at,
                    'seconds_to_next_tick': remaining,
                }
                continue

            if now_ts < rec.next_tick_at:
                out[sigla] = {
                    'active': True,
                    'valore_corrente': cur,
                    'valore_max': max_v,
                    'next_tick_at': rec.next_tick_at,
                }
                continue

            elapsed = (now_ts - rec.next_tick_at).total_seconds()
            ticks = int(elapsed // max(1, rec.interval_seconds)) + 1
            gain = max(0, ticks * max(1, rec.step))
            new_cur = min(max_v, cur + gain)
            delta = new_cur - cur
            rec.next_tick_at = rec.next_tick_at + timedelta(seconds=ticks * max(1, rec.interval_seconds))

            if delta > 0:
                stat = Statistica.objects.filter(sigla=sigla).first()
                if stat and stat.is_risorsa_pool:
                    rc[sigla] = new_cur
                else:
                    temp_stats[f'{sigla}_CUR'] = new_cur
                changed = True
                RisorsaStatisticaMovimento.objects.create(
                    personaggio=self,
                    statistica_sigla=sigla,
                    importo=delta,
                    descrizione=f'Recupero automatico +{delta} ({sigla})',
                    tipo_movimento=RISORSA_MOV_RECUPERO,
                )
                if new_cur >= max_v:
                    rec.is_active = False
                rec.save(update_fields=['next_tick_at', 'is_active', 'updated_at'])
                out[sigla] = {
                    'active': rec.is_active,
                    'paused': False,
                    'valore_corrente': new_cur,
                    'valore_max': max_v,
                    'next_tick_at': rec.next_tick_at if rec.is_active else None,
                }
            else:
                rec.save(update_fields=['next_tick_at', 'updated_at'])
                out[sigla] = {
                    'active': rec.is_active,
                    'paused': False,
                    'valore_corrente': cur,
                    'valore_max': max_v,
                    'next_tick_at': rec.next_tick_at,
                }

        if changed:
            self.risorse_consumabili = rc
            self.statistiche_temporanee = temp_stats
            self.save(update_fields=['risorse_consumabili', 'statistiche_temporanee', 'updated_at'])
            if hasattr(self, '_modificatori_calcolati_cache'):
                delattr(self, '_modificatori_calcolati_cache')
        return out

    def get_recuperi_risorsa_stato(self, now_ts=None):
        now_ts = now_ts or timezone.now()
        self.sync_recuperi_automatici(now_ts=now_ts)
        cfg_map = self.get_cfg_recuperi_automatici()
        out = {}
        recs = RecuperoRisorsaAttivo.objects.filter(personaggio=self, is_active=True)
        for rec in recs:
            remaining = max(0, int((rec.next_tick_at - now_ts).total_seconds()))
            cfg = cfg_map.get(rec.statistica_sigla) or {}
            out[rec.statistica_sigla] = {
                'active': True,
                'paused': bool(rec.pause_started_at),
                'next_tick_at': rec.next_tick_at,
                'seconds_to_next_tick': remaining,
                'step': rec.step,
                'interval_seconds': rec.interval_seconds,
                'abilita_nomi': cfg.get('fonti') or [],
            }
        return out

    def consuma_risorsa_statistica(self, sigla):
        """
        Consuma un punto dal pool. Crea movimento, log ed eventuali effetti temporanei dalle abilità.
        """
        stat = Statistica.objects.filter(sigla=sigla, is_risorsa_pool=True).first()
        if not stat:
            raise ValueError('Statistica non configurata come risorsa a pool.')
        max_v = self.get_valore_massimo_risorsa_runtime(sigla)
        if max_v <= 0:
            raise ValueError('Pool non disponibile (massimo 0).')
        cur = self.get_risorsa_corrente(sigla)
        if cur <= 0:
            raise ValueError('Nessun punto disponibile da consumare.')
        nuovo = cur - 1
        self._set_risorsa_corrente(sigla, nuovo)
        self.save(update_fields=['risorse_consumabili'])
        RisorsaStatisticaMovimento.objects.create(
            personaggio=self,
            statistica_sigla=sigla,
            importo=-1,
            descrizione=f'Consumo 1 punto {stat.nome} ({sigla})',
            tipo_movimento=RISORSA_MOV_CONSUMO,
        )
        self.aggiungi_log(
            f'Consumo 1 punto {stat.nome} ({sigla}). Rimasti: {nuovo}/{max_v}.'
        )
        self._crea_effetti_temporanei_da_abilita(sigla)
        self.sync_recuperi_automatici(only_sigla=sigla)
        if hasattr(self, '_modificatori_calcolati_cache'):
            delattr(self, '_modificatori_calcolati_cache')
        return nuovo

    def consuma_risorsa_attivazione(self, sigla, quantita=1, motivo=''):
        """
        Consuma N punti da una risorsa pool o runtime (PV, PA, CHA, PS, FRT, …).
        Usato dai costi di attivazione oggetti/tessiture.
        """
        sigla = (sigla or '').strip().upper()
        if sigla == 'CHK':
            sigla = 'CHA'
        if sigla == 'PG':
            sigla = 'PS'
        try:
            quantita = int(quantita)
        except (TypeError, ValueError):
            raise ValueError('Quantità non valida.')
        if quantita <= 0:
            return self.get_risorsa_corrente_runtime(sigla)
        stat = Statistica.objects.filter(sigla=sigla).first()
        if not stat:
            raise ValueError(f'Statistica {sigla} non trovata.')
        max_v = self.get_valore_massimo_risorsa_runtime(sigla)
        if max_v <= 0:
            raise ValueError(f'{stat.nome}: pool non disponibile (massimo 0).')
        cur = self.get_risorsa_corrente_runtime(sigla)
        if cur < quantita:
            raise ValueError(f'{stat.nome}: insufficiente ({cur}/{quantita}).')
        nuovo = cur - quantita
        desc = (motivo or f'Consumo attivazione {quantita} pt. {stat.nome} ({sigla})')[:240]
        update_fields = ['updated_at']
        if stat.is_risorsa_pool:
            self._set_risorsa_corrente(sigla, nuovo)
            update_fields.append('risorse_consumabili')
            RisorsaStatisticaMovimento.objects.create(
                personaggio=self,
                statistica_sigla=sigla,
                importo=-quantita,
                descrizione=desc,
                tipo_movimento=RISORSA_MOV_CONSUMO,
            )
            self._crea_effetti_temporanei_da_abilita(sigla)
            self.sync_recuperi_automatici(only_sigla=sigla)
        else:
            self._set_risorsa_corrente_runtime(sigla, nuovo)
            update_fields.append('statistiche_temporanee')
        self.save(update_fields=update_fields)
        self.aggiungi_log(f'{desc}. Rimasti: {nuovo}/{max_v}.')
        if hasattr(self, '_modificatori_calcolati_cache'):
            delattr(self, '_modificatori_calcolati_cache')
        return nuovo

    def regola_risorsa_staff(self, sigla, delta, staff_user=None, motivo=''):
        """
        Varia il pool corrente di una risorsa statistica (staff). delta può essere positivo o negativo;
        il valore viene clampato tra 0 e il massimo di scheda.
        """
        try:
            delta = int(delta)
        except (TypeError, ValueError):
            raise ValueError('Variazione non valida.')
        if delta == 0:
            raise ValueError('La variazione non può essere zero.')
        sigla_norm = (sigla or '').strip().upper()
        if sigla_norm == 'CHK':
            sigla_norm = 'CHA'
        if delta < 0 and sigla_norm == 'CHA':
            from personaggi.bonus_contesto import ha_flag_abilita
            if ha_flag_abilita(self, immunita_scarica_chakra_esterna=True):
                raise ValueError(
                    'I chakra di questo personaggio non possono essere scaricati da fonti esterne '
                    '(Chakra Avanzato Extra).'
                )
        stat = Statistica.objects.filter(sigla=sigla_norm, is_risorsa_pool=True).first()
        if not stat:
            # retry original sigla for non-CHK cases already normalized
            stat = Statistica.objects.filter(sigla=sigla, is_risorsa_pool=True).first()
        if not stat:
            raise ValueError('Statistica non configurata come risorsa a pool.')
        max_v = self.get_valore_massimo_risorsa_runtime(stat.sigla)
        if max_v <= 0:
            raise ValueError('Pool non disponibile (massimo 0).')
        cur = self.get_risorsa_corrente(stat.sigla)
        nuovo = max(0, min(max_v, cur + delta))
        if nuovo == cur:
            raise ValueError(
                'Impossibile applicare la variazione: il totale è già al minimo (0) o al massimo previsto da scheda.'
            )
        diff = nuovo - cur
        self._set_risorsa_corrente(stat.sigla, nuovo)
        self.save(update_fields=['risorse_consumabili'])
        who = getattr(staff_user, 'username', None) or getattr(staff_user, 'email', None) or 'staff'
        segno = f'+{diff}' if diff > 0 else str(diff)
        desc = f'Regolazione staff {segno} pt. {stat.nome} ({stat.sigla})'
        if motivo:
            desc = f'{desc} — {motivo}'
        RisorsaStatisticaMovimento.objects.create(
            personaggio=self,
            statistica_sigla=stat.sigla,
            importo=diff,
            descrizione=desc[:240],
            tipo_movimento=RISORSA_MOV_STAFF,
        )
        self.aggiungi_log(f'{desc}. Totale: {nuovo}/{max_v} (operatore: {who}).')
        self.sync_recuperi_automatici(only_sigla=stat.sigla)
        if hasattr(self, '_modificatori_calcolati_cache'):
            delattr(self, '_modificatori_calcolati_cache')
        return nuovo

    def incrementa_risorsa_staff(self, sigla, staff_user=None, motivo=''):
        """Aggiunge esattamente un punto al pool (compatibilità con client che chiamano solo +1)."""
        return self.regola_risorsa_staff(sigla, 1, staff_user=staff_user, motivo=motivo)

    def _set_risorsa_corrente(self, sigla, valore):
        rc = dict(self.risorse_consumabili or {})
        rc[sigla] = valore
        self.risorse_consumabili = rc

    def imposta_risorsa_pool_tattica(self, sigla, valore):
        """
        Scrive il contatore pool per PV/PA/PS/CHA in risorse_consumabili e rimuove chiavi legacy in
        statistiche_temporanee (*_CUR, CHK_CUR per chakra).
        """
        sigla = (sigla or '').strip().upper()
        try:
            v = int(valore)
        except (TypeError, ValueError):
            return
        self._set_risorsa_corrente(sigla, v)
        temp = dict(self.statistiche_temporanee or {})
        temp.pop(f'{sigla}_CUR', None)
        if sigla == 'CHA':
            temp.pop('CHK_CUR', None)
        self.statistiche_temporanee = temp

    def _crea_effetti_temporanei_da_abilita(self, sigla):
        """Crea EffettoRisorsaTemporaneo per ogni abilità posseduta con effetto_uso_risorsa compatibile."""
        sigla = (sigla or '').strip().upper()
        for ab in self.abilita_possedute.all():
            spec = ab.effetto_uso_risorsa
            if not spec:
                continue
            spec_sigla = (spec.get('stat_sigla') or '').strip().upper()
            if spec_sigla == 'CHK':
                spec_sigla = 'CHA'
            if spec_sigla != sigla:
                continue
            durata = spec.get('durata') or RISORSA_DURATA_ORA_1
            if durata not in (RISORSA_DURATA_ORA_1, RISORSA_DURATA_GIORNO, RISORSA_DURATA_EVENTO):
                durata = RISORSA_DURATA_ORA_1
            scad = calcola_scadenza_effetto_risorsa(durata)
            modifiche = spec.get('modifiche') or []
            EffettoRisorsaTemporaneo.objects.create(
                personaggio=self,
                statistica_risorsa_sigla=spec_sigla,
                abilita=ab,
                durata_tipo=durata,
                scadenza=scad,
                modifiche=modifiche,
            )

    def _expire_tessiture_runtime(self, now_ts=None):
        """
        Disattiva runtime tessiture scaduti.
        Se il runtime ha un oggetto associato, lo marca disequipaggiato.
        """
        now_ts = now_ts or timezone.now()
        scaduti = TessituraEffettoRuntime.objects.filter(personaggio=self, is_attivo=True, fine__lte=now_ts)
        if not scaduti.exists():
            return 0
        updated = 0
        for runtime in scaduti.select_related('oggetto_runtime'):
            runtime.is_attivo = False
            runtime.motivo_fine = runtime.motivo_fine or 'expired'
            runtime.save(update_fields=['is_attivo', 'motivo_fine', 'updated_at'])
            if hasattr(runtime, 'oggetto_runtime'):
                obj = runtime.oggetto_runtime
                if obj.equipaggiato:
                    obj.equipaggiato = False
                    obj.save(update_fields=['equipaggiato', 'updated_at'])
            updated += 1
        if updated and hasattr(self, '_modificatori_calcolati_cache'):
            delattr(self, '_modificatori_calcolati_cache')
        return updated

    def get_tessiture_runtime_attive(self, now_ts=None):
        now_ts = now_ts or timezone.now()
        self._expire_tessiture_runtime(now_ts=now_ts)
        return TessituraEffettoRuntime.objects.filter(
            personaggio=self,
            is_attivo=True,
            fine__gt=now_ts,
        ).select_related('tessitura', 'abilita_temporanea').prefetch_related('oggetto_runtime')

    def _build_punteggi_base_indipendenti(self, exclude_abilita_ids=None):
        exclude_abilita_ids = set(exclude_abilita_ids or [])
        links = abilita_punteggio.objects.filter(
            abilita__personaggioabilita__personaggio=self
        ).exclude(abilita_id__in=exclude_abilita_ids).select_related('punteggio')
        p = {
            i['punteggio__nome']: i['valore_totale']
            for i in links.values('punteggio__nome').annotate(valore_totale=Sum('valore'))
        }

        forma_oggi = self.get_forma_camaleonte_del_giorno()
        if forma_oggi and forma_oggi.id not in exclude_abilita_ids:
            extra_links = abilita_punteggio.objects.filter(abilita=forma_oggi).select_related('punteggio')
            for row in extra_links.values('punteggio__nome').annotate(valore_totale=Sum('valore')):
                nome = row['punteggio__nome']
                p[nome] = (p.get(nome, 0) or 0) + (row['valore_totale'] or 0)

        # Abilità conferite da oggetti attivi: stessi punteggi globali finché l'oggetto è acceso.
        # I bonus contestuali restano fuori da qui.
        from personaggi.bonus_contesto import abilita_ids_conferite_attive
        gia_contate = set(
            PersonaggioAbilita.objects.filter(personaggio=self).values_list("abilita_id", flat=True)
        )
        if forma_oggi:
            gia_contate.add(forma_oggi.id)
        conferite = abilita_ids_conferite_attive(self) - gia_contate - exclude_abilita_ids
        if conferite:
            extra_links = abilita_punteggio.objects.filter(abilita_id__in=conferite).select_related("punteggio")
            for row in extra_links.values("punteggio__nome").annotate(valore_totale=Sum("valore")):
                nome = row["punteggio__nome"]
                p[nome] = (p.get(nome, 0) or 0) + (row["valore_totale"] or 0)

        # Valori base da scheda (PersonaggioStatisticaBase / default statistica): senza questo,
        # punteggi_dipendenti usa solo abilita_punteggio e sorgenti come Chakra restano sempre 0.
        # Una query per tutti gli override, non una per statistica.
        base_rows = {
            row.statistica_id: row.valore_base
            for row in PersonaggioStatisticaBase.objects.filter(personaggio=self).only(
                "statistica_id", "valore_base"
            )
        }
        for stat in Statistica.objects.all():
            if not statistica_chiave_modificatore(stat):
                continue
            if stat.id in base_rows:
                base_pg = int(base_rows[stat.id] or 0)
            else:
                base_pg = int(stat.valore_base_predefinito or 0)
            nome = stat.nome
            from_links = int(p.get(nome, 0) or 0)
            p[nome] = base_pg + from_links

        return p

    def _get_abilita_data_acquisizione_map(self, include_camaleonte=True):
        acq_map = dict(
            PersonaggioAbilita.objects.filter(personaggio=self).values_list("abilita_id", "data_acquisizione")
        )
        if include_camaleonte:
            forma_oggi = self.get_forma_camaleonte_del_giorno()
            if forma_oggi:
                acq_map.setdefault(forma_oggi.id, timezone.now())
        from personaggi.bonus_contesto import abilita_ids_conferite_attive
        adesso = timezone.now()
        for abilita_id in abilita_ids_conferite_attive(self):
            acq_map.setdefault(abilita_id, adesso)
        return acq_map

    def _collect_regole_punteggio_dipendente(self, exclude_abilita_ids=None):
        exclude_abilita_ids = set(exclude_abilita_ids or [])
        acq_map = self._get_abilita_data_acquisizione_map(include_camaleonte=True)
        abilita_ids = set(acq_map.keys()) - exclude_abilita_ids
        if not abilita_ids:
            return []

        regole_qs = abilita_punteggio_dipendente.objects.filter(
            abilita_id__in=abilita_ids
        ).select_related("punteggio_target", "punteggio_sorgente")

        ha_pesanti_una_mano = Abilita.objects.filter(
            id__in=abilita_ids, consente_pesanti_una_mano=True
        ).exists()

        regole = []
        for regola in regole_qs:
            if regola.ogni_x <= 0:
                continue
            if regola.richiede_pesanti_una_mano and not ha_pesanti_una_mano:
                continue
            regole.append({
                "id": regola.id,
                "abilita_id": regola.abilita_id,
                "acquired_at": acq_map.get(regola.abilita_id),
                "target_nome": regola.punteggio_target.nome,
                "source_nome": regola.punteggio_sorgente.nome,
                "incremento": int(regola.incremento or 0),
                "ogni_x": int(regola.ogni_x or 1),
            })
        return regole

    def _ordina_scc_topologico(self, scc_ids, edges_between_scc):
        indeg = {sid: 0 for sid in scc_ids}
        for src_sid, dsts in edges_between_scc.items():
            for dst_sid in dsts:
                if src_sid != dst_sid:
                    indeg[dst_sid] += 1
        queue = sorted([sid for sid, v in indeg.items() if v == 0])
        ordine = []
        while queue:
            sid = queue.pop(0)
            ordine.append(sid)
            for next_sid in sorted(edges_between_scc.get(sid, [])):
                if sid == next_sid:
                    continue
                indeg[next_sid] -= 1
                if indeg[next_sid] == 0:
                    queue.append(next_sid)
                    queue.sort()
        return ordine if len(ordine) == len(scc_ids) else sorted(list(scc_ids))

    def _valore_sorgente_per_punteggio_dipendente(self, punteggi_per_nome, source_nome):
        """
        Valore effettivo della sorgente (come get_valore_statistica) per Statistica,
        così contano anche AbilitaStatistica / oggetti / effetti. Per altri Punteggi,
        usa solo la somma in punteggi_per_nome.
        """
        stat = Statistica.objects.filter(nome=source_nome).first()
        if not stat or not statistica_chiave_modificatore(stat):
            return int(punteggi_per_nome.get(source_nome, 0) or 0)
        self._punteggi_base_partial_for_mods = punteggi_per_nome
        try:
            if hasattr(self, '_modificatori_calcolati_cache'):
                delattr(self, '_modificatori_calcolati_cache')
            return int(self.get_valore_statistica(stat.sigla))
        finally:
            if hasattr(self, '_punteggi_base_partial_for_mods'):
                delattr(self, '_punteggi_base_partial_for_mods')
            if hasattr(self, '_modificatori_calcolati_cache'):
                delattr(self, '_modificatori_calcolati_cache')

    def _applica_punteggi_dipendenti(self, punteggi_per_nome, regole):
        if not regole:
            return punteggi_per_nome
        max_dt = datetime.max.replace(tzinfo=dt_timezone.utc)

        nodes = set()
        graph = {}
        for r in regole:
            src = r["source_nome"]
            dst = r["target_nome"]
            nodes.add(src)
            nodes.add(dst)
            graph.setdefault(src, []).append(dst)
            graph.setdefault(dst, [])

        index_counter = 0
        stack = []
        on_stack = set()
        index_map = {}
        low_map = {}
        sccs = []

        def strongconnect(v):
            nonlocal index_counter
            index_map[v] = index_counter
            low_map[v] = index_counter
            index_counter += 1
            stack.append(v)
            on_stack.add(v)

            for w in graph.get(v, []):
                if w not in index_map:
                    strongconnect(w)
                    low_map[v] = min(low_map[v], low_map[w])
                elif w in on_stack:
                    low_map[v] = min(low_map[v], index_map[w])

            if low_map[v] == index_map[v]:
                component = []
                while True:
                    w = stack.pop()
                    on_stack.remove(w)
                    component.append(w)
                    if w == v:
                        break
                sccs.append(component)

        for n in sorted(nodes):
            if n not in index_map:
                strongconnect(n)

        node_to_scc = {}
        for sid, comp in enumerate(sccs):
            for n in comp:
                node_to_scc[n] = sid

        has_self_loop = set()
        for r in regole:
            if r["source_nome"] == r["target_nome"]:
                has_self_loop.add(node_to_scc[r["source_nome"]])

        cyclic_scc = set()
        for sid, comp in enumerate(sccs):
            if len(comp) > 1 or sid in has_self_loop:
                cyclic_scc.add(sid)

        scc_edges = {sid: set() for sid in range(len(sccs))}
        for r in regole:
            src_sid = node_to_scc[r["source_nome"]]
            dst_sid = node_to_scc[r["target_nome"]]
            if src_sid != dst_sid:
                scc_edges[src_sid].add(dst_sid)

        scc_order = self._ordina_scc_topologico(set(range(len(sccs))), scc_edges)
        rules_by_target_scc = {}
        rules_by_internal_scc = {}
        for r in regole:
            src_sid = node_to_scc[r["source_nome"]]
            dst_sid = node_to_scc[r["target_nome"]]
            if src_sid == dst_sid:
                rules_by_internal_scc.setdefault(dst_sid, []).append(r)
            else:
                rules_by_target_scc.setdefault(dst_sid, []).append(r)

        for sid in scc_order:
            incoming = rules_by_target_scc.get(sid, [])
            incoming.sort(
                key=lambda r: (
                    r["acquired_at"] or max_dt,
                    r["abilita_id"],
                    r["id"],
                )
            )
            for r in incoming:
                source_val = self._valore_sorgente_per_punteggio_dipendente(
                    punteggi_per_nome, r["source_nome"]
                )
                blocchi = source_val // r["ogni_x"]
                bonus = blocchi * r["incremento"]
                if bonus:
                    target = r["target_nome"]
                    punteggi_per_nome[target] = int(punteggi_per_nome.get(target, 0) or 0) + int(bonus)

            internal = rules_by_internal_scc.get(sid, [])
            if not internal:
                continue

            if sid in cyclic_scc:
                internal.sort(
                    key=lambda r: (
                        r["acquired_at"] or max_dt,
                        r["abilita_id"],
                        r["id"],
                    )
                )
            else:
                internal.sort(key=lambda r: (r["abilita_id"], r["id"]))

            for r in internal:
                source_val = self._valore_sorgente_per_punteggio_dipendente(
                    punteggi_per_nome, r["source_nome"]
                )
                blocchi = source_val // r["ogni_x"]
                bonus = blocchi * r["incremento"]
                if bonus:
                    target = r["target_nome"]
                    punteggi_per_nome[target] = int(punteggi_per_nome.get(target, 0) or 0) + int(bonus)

        return punteggi_per_nome
    
    @property
    def crediti_corrente(self):
        from personaggi.economia_crediti import saldo_corrente

        return saldo_corrente(self)

    @property
    def crediti_deposito(self):
        from personaggi.economia_crediti import saldo_deposito

        return saldo_deposito(self)

    @property
    def crediti(self):
        """
        Con modulo conto_deposito ON: solo corrente.
        Con modulo OFF: corrente + deposito (monoconto compat).
        """
        from personaggi.economia_crediti import saldo_spendibile

        return saldo_spendibile(self)
    
    @property
    def punti_caratteristica(self):
        b = self.tipologia.caratteristiche_iniziali if self.tipologia else 0
        return b + (self.movimenti_pc.aggregate(totale=Sum('importo'))['totale'] or 0)
    
    @property
    def punteggi_base(self):
        if hasattr(self, '_punteggi_base_cache'): return self._punteggi_base_cache
        if hasattr(self, '_caratteristiche_base_cache'):
            del self._caratteristiche_base_cache
        p = self._build_punteggi_base_indipendenti(exclude_abilita_ids=None)
        regole = self._collect_regole_punteggio_dipendente(exclude_abilita_ids=None)
        p = self._applica_punteggi_dipendenti(p, regole)

        agen = Punteggio.objects.filter(tipo=AURA, is_generica=True).first()
        if agen:
            others = set(Punteggio.objects.filter(tipo=AURA).exclude(id=agen.id).values_list('nome', flat=True))
            max_val = 0
            for k, v in p.items():
                if k in others and v > max_val: max_val = v
            p[agen.nome] = max_val
        self._punteggi_base_cache = p
        return p

    def get_punteggi_base_escludendo_abilita(self, exclude_abilita_ids):
        """
        Come punteggi_base ma esclude i contributi delle abilità indicate
        (usato per requisiti di razza / tratti aura innata senza effetto circolare).
        """
        exclude_abilita_ids = set(exclude_abilita_ids or [])
        p = self._build_punteggi_base_indipendenti(exclude_abilita_ids=exclude_abilita_ids)
        regole = self._collect_regole_punteggio_dipendente(exclude_abilita_ids=exclude_abilita_ids)
        p = self._applica_punteggi_dipendenti(p, regole)

        agen = Punteggio.objects.filter(tipo=AURA, is_generica=True).first()
        if agen:
            others = set(
                Punteggio.objects.filter(tipo=AURA).exclude(id=agen.id).values_list('nome', flat=True)
            )
            max_val = 0
            for k, v in p.items():
                if k in others and v > max_val:
                    max_val = v
            p[agen.nome] = max_val
        return p

    def _caratteristiche_dict_da_punteggi_nomi(self, punteggi_per_nome):
        """Filtra un dict {nome_punteggio: valore} lasciando solo le caratteristiche (tipo CA)."""
        nomi_ca = set(
            Punteggio.objects.filter(tipo=CARATTERISTICA).values_list('nome', flat=True)
        )
        return {k: v for k, v in punteggi_per_nome.items() if k in nomi_ca}

    def _ids_tratti_aura_innata_slot(self, slot):
        """
        ID delle abilità possedute che sono tratti AIN nello slot indicato.
        slot 'archetipo' -> livello_riferimento 0 o 1; 'forma' -> livello 2.
        """
        qs = self.abilita_possedute.filter(
            is_tratto_aura=True,
            aura_riferimento__sigla='AIN',
        )
        if slot == 'archetipo':
            qs = qs.filter(livello_riferimento__in=(0, 1))
        elif slot == 'forma':
            qs = qs.filter(livello_riferimento=2)
        else:
            return []
        return list(qs.values_list('id', flat=True))
    
    def get_valore_statistica_base(self, statistica):
        """
        Recupera il valore base di una statistica per questo personaggio.
        Se non esiste il record, usa valore_base_predefinito senza creare righe.
        """
        link = PersonaggioStatisticaBase.objects.filter(
            personaggio=self,
            statistica=statistica
        ).first()
        if link:
            return link.valore_base
        return statistica.valore_base_predefinito
    
    @property
    def statistiche_base_dict(self):
        """
        Restituisce un dizionario {parametro: valore} per tutte le statistiche base.
        In caso di record mancante usa il valore_base_predefinito della statistica.
        """
        # Cache per evitare query multiple
        if hasattr(self, '_statistiche_base_cache'):
            return self._statistiche_base_cache
        
        # Una lettura degli override di scheda, poi i default di catalogo.
        base_rows = {
            row.statistica_id: row.valore_base
            for row in PersonaggioStatisticaBase.objects.filter(personaggio=self).only(
                "statistica_id", "valore_base"
            )
        }
        risultato = {}
        for stat in Statistica.objects.all():
            chiave = statistica_chiave_modificatore(stat)
            if not chiave:
                continue
            if stat.id in base_rows:
                risultato[chiave] = base_rows[stat.id]
            else:
                risultato[chiave] = stat.valore_base_predefinito

        self._statistiche_base_cache = risultato
        return risultato
    
    @property
    def caratteristiche_base(self):
        """
        Mantiene la compatibilità: restituisce caratteristiche dai punteggi (abilità).
        Per i valori base intrinseci del personaggio, usa statistiche_base_dict.
        Durante il calcolo dei punteggi dipendenti, usa _punteggi_base_partial_for_mods
        per evitare ricorsione su punteggi_base completo.
        """
        if hasattr(self, '_punteggi_base_partial_for_mods'):
            p = self._punteggi_base_partial_for_mods
        else:
            if hasattr(self, '_caratteristiche_base_cache'):
                return self._caratteristiche_base_cache
            p = self.punteggi_base
        nomi_ca = self._nomi_punteggio(tipo=CARATTERISTICA)
        result = {k: v for k, v in p.items() if k in nomi_ca}
        if not hasattr(self, '_punteggi_base_partial_for_mods'):
            self._caratteristiche_base_cache = result
        return result

    def caratteristiche_per_contesto(self, tipo, aura=None, aura_secondaria=None):
        """Caratteristiche globali più i bonus limitati a tipo tecnica e aura."""
        from personaggi.bonus_contesto import caratteristiche_per_contesto
        return caratteristiche_per_contesto(self, tipo, aura, aura_secondaria)

    def bonus_caratteristica_contestuali_visibili(self):
        from personaggi.bonus_contesto import payload_bonus_personaggio
        return payload_bonus_personaggio(self)
    
    def _nomi_punteggio(self, *, tipo, is_generica=None):
        """Nomi catalogo per tipo, in cache sull'istanza (niente EXISTS per chiave)."""
        cache = getattr(self, "_nomi_punteggio_cache", None)
        if cache is None:
            cache = {}
            self._nomi_punteggio_cache = cache
        key = (tipo, is_generica)
        if key not in cache:
            qs = Punteggio.objects.filter(tipo=tipo)
            if is_generica is not None:
                qs = qs.filter(is_generica=is_generica)
            cache[key] = set(qs.values_list("nome", flat=True))
        return cache[key]

    def _aura_per_sigla(self, sigla):
        cache = getattr(self, "_aura_per_sigla_cache", None)
        if cache is None:
            cache = {p.sigla: p for p in Punteggio.objects.filter(tipo=AURA) if p.sigla}
            self._aura_per_sigla_cache = cache
        aura = cache.get(sigla)
        if aura is None and sigla:
            aura = Punteggio.objects.filter(sigla=sigla, tipo=AURA).first()
            if aura:
                cache[sigla] = aura
        return aura

    def _statistica_per_sigla(self, sigla):
        cache = getattr(self, "_statistiche_per_sigla", None)
        if cache is None:
            cache = {s.sigla: s for s in Statistica.objects.all() if s.sigla}
            self._statistiche_per_sigla = cache
        stat = cache.get(sigla)
        if stat is None and sigla:
            stat = Statistica.objects.filter(sigla=sigla).first()
            if stat:
                cache[sigla] = stat
        return stat

    def get_valore_aura_effettivo(self, aura):
        pb = self.punteggi_base
        if aura.is_generica:
            nomi = self._nomi_punteggio(tipo=AURA, is_generica=False)
            return max([v for k, v in pb.items() if k in nomi] or [0])
        return pb.get(aura.nome, 0)

    def get_valore_aura_per_sigla(self, sigla):
        """
        Valore effettivo di un'aura (Punteggio tipo AU) per sigla (es. ATE, AMS).
        Non usare get_valore_statistica: le aure non sono Statistiche (tipo ST).
        """
        aura = self._aura_per_sigla(sigla)
        if not aura:
            return 0
        return self.get_valore_aura_effettivo(aura)

    def max_livello_creazione(self, *, ambito, aura=None):
        """
        Livello massimo di creazione/utilizzo: max(valore aura di base, sblocchi da abilità).

        ambiti:
        - TES_AURA: richiede `aura` (proposta/tecnica)
        - MATERIA / MUTAZIONE / MOD: aure AMS / AIN / ATE
        - CONSUMABILE: aura ALC
        """
        cache_key = (ambito, getattr(aura, "id", None))
        livello_cache = getattr(self, "_max_livello_creazione_cache", None)
        if livello_cache is None:
            livello_cache = {}
            self._max_livello_creazione_cache = livello_cache
        if cache_key in livello_cache:
            return livello_cache[cache_key]

        base = 0
        if ambito == Abilita.AMBITO_CREAZIONE_TES_AURA:
            if aura is None:
                livello_cache[cache_key] = 0
                return 0
            base = int(self.get_valore_aura_effettivo(aura) or 0)
        elif ambito == Abilita.AMBITO_CREAZIONE_MATERIA:
            base = int(self.get_valore_aura_per_sigla("AMS") or 0)
        elif ambito == Abilita.AMBITO_CREAZIONE_MUTAZIONE:
            base = int(self.get_valore_aura_per_sigla("AIN") or 0)
        elif ambito == Abilita.AMBITO_CREAZIONE_MOD:
            base = int(self.get_valore_aura_per_sigla("ATE") or 0)
        elif ambito == Abilita.AMBITO_CREAZIONE_CONSUMABILE:
            base = int(self.get_valore_aura_per_sigla("ALC") or 0)
        else:
            livello_cache[cache_key] = 0
            return 0

        bonus = 0
        from personaggi.bonus_contesto import abilita_ids_conferite_attive
        qs = Abilita.objects.filter(
            Q(personaggioabilita__personaggio=self) | Q(id__in=abilita_ids_conferite_attive(self)),
            sblocca_creazione_livello__isnull=False,
            ambito_creazione=ambito,
        )
        if ambito == Abilita.AMBITO_CREAZIONE_TES_AURA:
            # aura_creazione è obbligatoria per TES_AURA: niente match su NULL
            # (altrimenti uno sblocco senza aura varrebbe per tutte le aure).
            if aura is None:
                livello_cache[cache_key] = base
                return base
            qs = qs.filter(aura_creazione_id=aura.id)
        for liv in qs.values_list("sblocca_creazione_livello", flat=True):
            try:
                bonus = max(bonus, int(liv or 0))
            except (TypeError, ValueError):
                continue
        result = max(base, bonus)
        livello_cache[cache_key] = result
        return result
    
    def valida_acquisto_tecnica(self, t):
        if not t.aura_richiesta: return False, "Aura mancante."
        
        # 1. Controllo Livello Aura (sempre sull'aura richiesta della scheda tecnica)
        max_liv = self.max_livello_creazione(
            ambito=Abilita.AMBITO_CREAZIONE_TES_AURA, aura=t.aura_richiesta
        )
        if t.livello > max_liv:
            return False, "Livello tecnica superiore al valore Aura."
        
        # 2. Cerimoniali: coralità, senza vincoli sui mattoni / caratteristiche dei componenti
        if isinstance(t, Cerimoniale):
            valore_cco = self.get_valore_statistica('CCO')
            if valore_cco < t.livello:
                return False, f"Coralità insufficiente per questo cerimoniale (Serve {t.livello}, hai {valore_cco})."
            return True, "OK"

        # 3. Tessiture / Infusioni: componenti vs caratteristiche del PG
        #    (base + bonus contestuale dell'ambito e dell'aura, senza i derivati)
        if isinstance(t, Infusione):
            tipo_contesto = "INF"
            aura_secondaria = t.aura_infusione
        else:
            tipo_contesto = "TES"
            aura_secondaria = None
        base = self.caratteristiche_per_contesto(tipo_contesto, t.aura_richiesta, aura_secondaria)
        componenti = list(t.componenti.select_related('caratteristica').all())
        comp_vals = {c.caratteristica_id: c.valore for c in componenti}
        for comp in componenti:
            nome_car = comp.caratteristica.nome
            val_richiesto = comp.valore
            val_posseduto = base.get(nome_car, 0)
            if val_richiesto > val_posseduto: 
                return False, f"Requisito {nome_car} non soddisfatto (Serve {val_richiesto}, hai {val_posseduto})."

        # 4. Modelli Aura su palette mattoni (aura tessitura o aura infusione secondaria)
        palette = aura_fonte_mattoni_per_tecnica(t)
        if palette:
            modello = self.modelli_aura.filter(aura=palette).first()
            if modello:
                caratteristiche_usate_ids = {cid for cid, v in comp_vals.items() if v > 0}
                ids_proibiti = set(modello.mattoni_proibiti.values_list('id', flat=True))
                if ids_proibiti:
                    mattoni_violati = Mattone.objects.filter(
                        id__in=ids_proibiti, aura=palette,
                        caratteristica_associata__id__in=caratteristiche_usate_ids
                    )
                    if mattoni_violati.exists():
                        return False, f"Usa combinazioni proibite dal modello: {', '.join([m.nome for m in mattoni_violati])}."
                mattoni_obbligatori = modello.mattoni_obbligatori.all()
                if mattoni_obbligatori.exists():
                    for m_obb in mattoni_obbligatori:
                        if comp_vals.get(m_obb.caratteristica_associata_id, 0) < 1:
                            return False, f"Manca componente obbligatorio: {m_obb.nome}."
        
        return True, "OK"

    def valida_tratto_aura_innata(self, abilita):
        """
        Regole per tratti d'aura legati all'aura innata (Punteggio con sigla AIN).
        Archetipo: livello 0 (Umano) o 1 (altri); Forma: livello 2.
        I requisiti sulle caratteristiche usano i punteggi del PG escludendo
        i tratti dello stesso slot, per evitare dipendenze circolari.
        """
        aura = abilita.aura_riferimento
        if not aura or getattr(aura, 'sigla', None) != 'AIN':
            return True, "OK"

        ain_val = self.get_valore_aura_effettivo(aura)
        liv = abilita.livello_riferimento

        if liv == 0:
            nome_norm = (abilita.nome or '').strip().casefold()
            if nome_norm != 'archetipo - umano':
                return False, "A livello 0 è consentito solo l'archetipo Umano."
            return True, "OK"

        if liv == 1:
            if ain_val < 1:
                return False, "Serve aura innata almeno 1 per questo archetipo."
            if not abilita.caratteristica_id:
                return False, "Archetipo senza caratteristica configurata."
            excl = self._ids_tratti_aura_innata_slot('archetipo')
            chars = self._caratteristiche_dict_da_punteggi_nomi(
                self.get_punteggi_base_escludendo_abilita(excl)
            )
            req_nome = abilita.caratteristica.nome
            if chars.get(req_nome, 0) < 1:
                return False, f"Serve almeno 1 in {req_nome} per questo archetipo."
            return True, "OK"

        if liv == 2:
            if ain_val < 2:
                return False, "Serve aura innata almeno 2 per selezionare una forma."
            if not abilita.caratteristica_id or not abilita.caratteristica_2_id:
                return False, "Forma senza caratteristiche configurate."
            excl = self._ids_tratti_aura_innata_slot('forma')
            chars = self._caratteristiche_dict_da_punteggi_nomi(
                self.get_punteggi_base_escludendo_abilita(excl)
            )
            n1 = abilita.caratteristica.nome
            n2 = abilita.caratteristica_2.nome
            v1 = chars.get(n1, 0)
            v2 = chars.get(n2, 0)
            if n1 == n2:
                if v1 < 2:
                    return False, f"Per questa forma (doppia {n1}) servono almeno 2 punti in {n1}."
            else:
                if v1 < 1 or v2 < 1:
                    return False, f"Servono almeno 1 in {n1} e 1 in {n2} per questa forma."
            return True, "OK"

        return True, "OK"
    
    def valida_acquisizione_abilita(self, abilita):
        # Tratto aura innata (AIN): regole dedicate; lo swap è gestito in AcquisisciAbilitaView.
        if abilita.is_tratto_aura and abilita.aura_riferimento_id:
            ar = abilita.aura_riferimento
            if str(getattr(ar, 'sigla', '') or '').upper() == 'AIN':
                return self.valida_tratto_aura_innata(abilita)

        from personaggi.carriere_tier_sblocco import (
            messaggio_blocco_tier_carriera,
            personaggio_puo_acquistare_abilita_tier,
        )

        if not personaggio_puo_acquistare_abilita_tier(self, abilita):
            return False, messaggio_blocco_tier_carriera(self)

        # Controllo Esclusività Tratto Aura (altre aure)
        if abilita.is_tratto_aura and abilita.aura_riferimento:
            tratti_esistenti = self.abilita_possedute.filter(
                is_tratto_aura=True,
                aura_riferimento=abilita.aura_riferimento,
                livello_riferimento=abilita.livello_riferimento
            ).exclude(pk=abilita.pk)
            
            if tratti_esistenti.exists():
                return False, f"Hai già selezionato un {tratti_esistenti.first().nome} per il livello {abilita.livello_riferimento} di {abilita.aura_riferimento.nome}."

            valore_aura = self.get_valore_aura_effettivo(abilita.aura_riferimento)
            if valore_aura < abilita.livello_riferimento:
                return False, f"La tua Aura {abilita.aura_riferimento.nome} è troppo bassa ({valore_aura}/{abilita.livello_riferimento})."

        return True, "OK"
    
    # @property
    # def modificatori_calcolati(self):
    #     if hasattr(self, '_modificatori_calcolati_cache'): return self._modificatori_calcolati_cache
    #     mods = {}
    #     def _add(p, t, v):
    #         if not p: return
    #         if p not in mods: mods[p] = {'add': 0.0, 'mol': 1.0}
    #         valore = float(v)
    #         if t == MODIFICATORE_ADDITIVO: mods[p]['add'] += valore
    #         elif t == MODIFICATORE_MOLTIPLICATIVO: mods[p]['mol'] *= valore 

    #     for l in AbilitaStatistica.objects.filter(abilita__personaggioabilita__personaggio=self).select_related('statistica'): _add(l.statistica.parametro, l.tipo_modificatore, l.valore)
    #     oggetti_inventario = self.get_oggetti().prefetch_related('oggettostatistica_set__statistica', 'potenziamenti_installati__oggettostatistica_set__statistica')
    #     for oggetto in oggetti_inventario:
    #         is_oggetto_attivo = False
    #         if oggetto.tipo_oggetto == TIPO_OGGETTO_FISICO and oggetto.is_equipaggiato: is_oggetto_attivo = True
    #         elif oggetto.tipo_oggetto == TIPO_OGGETTO_MUTAZIONE: is_oggetto_attivo = True
    #         elif oggetto.tipo_oggetto == TIPO_OGGETTO_INNESTO and oggetto.slot_corpo and oggetto.cariche_attuali > 0: is_oggetto_attivo = True
            
    #         if is_oggetto_attivo:
    #             for stat_link in oggetto.oggettostatistica_set.all(): _add(stat_link.statistica.parametro, stat_link.tipo_modificatore, stat_link.valore)
    #             for potenziamento in oggetto.potenziamenti_installati.all():
    #                 is_potenziamento_attivo = False
    #                 if potenziamento.tipo_oggetto == TIPO_OGGETTO_MATERIA: is_potenziamento_attivo = True
    #                 elif potenziamento.tipo_oggetto == TIPO_OGGETTO_MOD and potenziamento.cariche_attuali > 0: is_potenziamento_attivo = True
    #                 if is_potenziamento_attivo:
    #                     for stat_link_pot in potenziamento.oggettostatistica_set.all(): _add(stat_link_pot.statistica.parametro, stat_link_pot.tipo_modificatore, stat_link_pot.valore)

    #     cb = self.caratteristiche_base
    #     if cb:
    #         for l in CaratteristicaModificatore.objects.filter(caratteristica__nome__in=cb.keys()).select_related('caratteristica', 'statistica_modificata'):
    #             pts = cb.get(l.caratteristica.nome, 0)
    #             if pts > 0 and l.ogni_x_punti > 0:
    #                 b = (pts // l.ogni_x_punti) * l.modificatore
    #                 if b > 0: _add(l.statistica_modificata.parametro, MODIFICATORE_ADDITIVO, b)
    #     self._modificatori_calcolati_cache = mods
    #     return mods

    @property
    def modificatori_calcolati(self):
        if hasattr(self, '_modificatori_calcolati_cache'): return self._modificatori_calcolati_cache
        for stale in ("_modificatori_contestuali_prefetch_cache", "_formula_rules_cache"):
            if hasattr(self, stale):
                delattr(self, stale)
        mods = {}
        
        def _add(p, t, v):
            if not p: return
            if p not in mods: mods[p] = {'add': 0.0, 'mol': 1.0}
            valore = float(v)
            if t == MODIFICATORE_ADDITIVO: mods[p]['add'] += valore
            elif t == MODIFICATORE_MOLTIPLICATIVO: mods[p]['mol'] *= valore 

        def _is_global(stat_link):
            if stat_link.usa_limitazione_elemento: return False
            if stat_link.usa_limitazione_aura: return False
            if stat_link.usa_condizione_text: return False
            if stat_link_solo_oggetto_ospitante(stat_link): return False
            return True

        def _apply_abilita_stat_link(stat_link):
            if stat_link.usa_bonus_slot_equip:
                if not _is_global(stat_link):
                    return
                bonus, _detail = calcola_bonus_abilita_slot_equip(self, stat_link)
                if bonus:
                    _add(statistica_chiave_modificatore(stat_link.statistica), stat_link.tipo_modificatore, bonus)
            elif _is_global(stat_link):
                _add(statistica_chiave_modificatore(stat_link.statistica), stat_link.tipo_modificatore, stat_link.valore)

        # 1. Abilità possedute e abilità conferite da oggetti attivi
        from personaggi.bonus_contesto import q_abilita_effettive
        for l in AbilitaStatistica.objects.filter(
            q_abilita_effettive(self)
        ).select_related('statistica').prefetch_related('classi_oggetto_conteggio'):
            _apply_abilita_stat_link(l)

        # 1b. Forma camaleonte del giorno: stessi modificatori di una forma reale.
        forma_oggi = self.get_forma_camaleonte_del_giorno()
        if forma_oggi:
            for l in AbilitaStatistica.objects.filter(abilita=forma_oggi).select_related(
                'statistica'
            ).prefetch_related('classi_oggetto_conteggio'):
                _apply_abilita_stat_link(l)
        
        # 2. Oggetti e Innesti (CON CHECK TIMER)
        oggetti_inventario = self.get_oggetti().select_related(
            'infusione_generatrice',
            'aura', 
            'ospitato_su',
            ).prefetch_related(
                'oggettostatistica_set__statistica', 
                'potenziamenti_installati__oggettostatistica_set__statistica', 
                'potenziamenti_installati__infusione_generatrice', 
                'potenziamenti_installati__aura',
                'sezioni_condizionali__modificatori__statistica',
                'potenziamenti_installati__sezioni_condizionali__modificatori__statistica',
                )
        
        from .sezioni_condizionali import iter_modificatori_sezioni, sezioni_attive

        def _val_stat_senza_sezioni(sigla):
            """Evita ricorsione: usa punteggi_base + mods già raccolti (senza sezioni)."""
            st_obj = self._statistica_per_sigla(sigla)
            if not st_obj:
                return 0
            base = self.punteggi_base.get(st_obj.nome, 0)
            m = mods.get(statistica_chiave_modificatore(st_obj), {'add': 0.0, 'mol': 1.0})
            return (base + m['add']) * m['mol']

        def _apply_sezioni_oggetto(oggetto_src):
            eval_kw = {'get_statistica': _val_stat_senza_sezioni}
            for mod in iter_modificatori_sezioni(
                sezioni_attive(oggetto_src, self, **eval_kw),
                solo_oggetto_ospitante=False,
            ):
                chiave = statistica_chiave_modificatore(mod.statistica) if mod.statistica else None
                if chiave:
                    _add(chiave, mod.tipo_modificatore, mod.valore)

        equip_pa_add = 0.0

        def _add_equip_track(parametro, tipo_mod, valore):
            nonlocal equip_pa_add
            _add(parametro, tipo_mod, valore)
            if (
                parametro == "armat"
                and tipo_mod == MODIFICATORE_ADDITIVO
            ):
                try:
                    equip_pa_add += float(valore or 0)
                except (TypeError, ValueError):
                    pass

        for oggetto in oggetti_inventario:
            # USIAMO LA FONTE DI VERITÀ UNICA: is_active()
            # Questo controlla: Equipaggiamento, Timer, Cariche (spegne_a_zero) e Gerarchia
            if oggetto.is_active():
                for stat_link in oggetto.oggettostatistica_set.all(): 
                    if _is_global(stat_link):
                        _add_equip_track(
                            statistica_chiave_modificatore(stat_link.statistica),
                            stat_link.tipo_modificatore,
                            stat_link.valore,
                        )
                _apply_sezioni_oggetto(oggetto)
                
                # Potenziamenti (Mod/Materia)
                for potenziamento in oggetto.potenziamenti_installati.all():
                    # Anche qui usiamo is_active() del potenziamento
                    # Nota: is_active() del potenziamento controlla già ricorsivamente se l'host (oggetto) è attivo
                    if potenziamento.is_active():
                        for stat_link_pot in potenziamento.oggettostatistica_set.all(): 
                            if _is_global(stat_link_pot):
                                _add_equip_track(
                                    statistica_chiave_modificatore(stat_link_pot.statistica),
                                    stat_link_pot.tipo_modificatore,
                                    stat_link_pot.valore,
                                )
                        _apply_sezioni_oggetto(potenziamento)

        # Uso Armatura Avanzata Extra: raddoppia i +PA provenienti da equip attivo.
        from personaggi.bonus_contesto import ha_flag_abilita
        if equip_pa_add and ha_flag_abilita(self, raddoppia_pa_da_equip=True):
            _add("armat", MODIFICATORE_ADDITIVO, equip_pa_add)

        # 3. Caratteristiche Base
        cb = self.caratteristiche_base
        if cb:
            for l in CaratteristicaModificatore.objects.filter(caratteristica__nome__in=cb.keys()).select_related('caratteristica', 'statistica_modificata'):
                pts = cb.get(l.caratteristica.nome, 0)
                if pts > 0 and l.ogni_x_punti > 0:
                    b = (pts // l.ogni_x_punti) * l.modificatore
                    if b > 0:
                        _add(
                            statistica_chiave_modificatore(l.statistica_modificata),
                            MODIFICATORE_ADDITIVO,
                            b,
                        )

        # 4. Reliquiario carte collezionabili
        try:
            from personaggi.carte_collezionabili_service import applica_modificatori_reliquiario
            applica_modificatori_reliquiario(self, _add)
        except Exception:
            pass

        # 4. Effetti temporanei da consumo risorse (Fortuna / future pool)
        now_ts = timezone.now()
        eff_qs = EffettoRisorsaTemporaneo.objects.filter(personaggio=self, scadenza__gt=now_ts)
        stat_cache = {}
        for eff in eff_qs:
            for m in eff.modifiche or []:
                s_sig = m.get('stat_sigla')
                if not s_sig:
                    continue
                if s_sig not in stat_cache:
                    stat_cache[s_sig] = Statistica.objects.filter(sigla=s_sig).first()
                st_obj = stat_cache[s_sig]
                chiave = statistica_chiave_modificatore(st_obj)
                if not chiave:
                    continue
                tmod = m.get('tipo_modificatore') or MODIFICATORE_ADDITIVO
                if tmod not in (MODIFICATORE_ADDITIVO, MODIFICATORE_MOLTIPLICATIVO):
                    tmod = MODIFICATORE_ADDITIVO
                try:
                    val = float(m.get('valore', 0))
                except (TypeError, ValueError):
                    val = 0.0
                _add(chiave, tmod, val)

        # 5. Effetti temporanei da tessitura (abilita + oggetto runtime)
        runtime_qs = self.get_tessiture_runtime_attive(now_ts=now_ts)
        runtime_abilita_ids = [rt.abilita_temporanea_id for rt in runtime_qs if rt.abilita_temporanea_id]
        if runtime_abilita_ids:
            for l in AbilitaStatistica.objects.filter(abilita_id__in=runtime_abilita_ids).select_related('statistica'):
                _apply_abilita_stat_link(l)

        for runtime in runtime_qs:
            runtime_obj = getattr(runtime, 'oggetto_runtime', None)
            if not runtime_obj or not runtime_obj.equipaggiato:
                continue
            for m in runtime_obj.config_modificatori or []:
                s_sig = (m.get('stat_sigla') or '').strip().upper()
                if not s_sig:
                    continue
                if s_sig not in stat_cache:
                    stat_cache[s_sig] = Statistica.objects.filter(sigla=s_sig).first()
                st_obj = stat_cache[s_sig]
                chiave = statistica_chiave_modificatore(st_obj)
                if not chiave:
                    continue
                tmod = (m.get('tipo_modificatore') or MODIFICATORE_ADDITIVO).upper()
                if tmod not in (MODIFICATORE_ADDITIVO, MODIFICATORE_MOLTIPLICATIVO):
                    tmod = MODIFICATORE_ADDITIVO
                try:
                    val = float(m.get('valore', 0))
                except (TypeError, ValueError):
                    val = 0.0
                _add(chiave, tmod, val)
        
        self._modificatori_calcolati_cache = mods
        return mods

    def get_tratto_camaleonte_posseduto(self):
        """
        Tratto forma "camaleonte" posseduto dal personaggio (AIN livello 2).
        """
        return self.abilita_possedute.filter(
            is_tratto_aura=True,
            aura_riferimento__sigla='AIN',
            livello_riferimento=2,
            camaleontica=True,
        ).first()

    def get_forma_camaleonte_del_giorno(self):
        """
        Se il personaggio possiede la forma camaleonte, seleziona deterministicamente
        una forma AIN livello 2 diversa, stabile per-personaggio per la data odierna.
        Non scrive su DB: persiste per la giornata anche dopo logout/login.
        """
        trait = self.get_tratto_camaleonte_posseduto()
        if not trait:
            return None

        qs = Abilita.objects.filter(
            is_tratto_aura=True,
            aura_riferimento__sigla='AIN',
            livello_riferimento=2,
            camaleontica=False,
        ).exclude(pk=trait.pk).order_by('id')

        count = qs.count()
        if count == 0:
            return None

        day = timezone.localdate().isoformat()
        seed = f"{self.sync_id}:{trait.sync_id}:{day}"
        idx = int(hashlib.sha256(seed.encode("utf-8")).hexdigest(), 16) % count
        return qs[idx]
    
    def get_modificatori_dettagliati(self):
        """
        Restituisce un dizionario dettagliato con la provenienza dei modificatori.
        Struttura: {
            'parametro': {
                'valore_base': float,
                'modificatori': [
                    {'fonte': str, 'tipo': 'add'|'mol', 'valore': float},
                    ...
                ],
                'valore_finale': float
            }
        }
        """
        from django.db.models import Q
        
        dettagli = {}
        
        def _add_mod(parametro, fonte, tipo_mod, valore):
            """Aggiunge un modificatore con la sua fonte al dizionario dettagliato"""
            if not parametro:
                return
            
            if parametro not in dettagli:
                # Recupera il valore base da statistiche_base_dict o usa 0
                valore_base = self.statistiche_base_dict.get(parametro, 0) if parametro else 0
                dettagli[parametro] = {
                    'valore_base': valore_base,
                    'modificatori': [],
                    'add_totale': 0.0,
                    'mol_totale': 1.0
                }
            
            tipo_str = 'add' if tipo_mod == MODIFICATORE_ADDITIVO else 'mol'
            valore_float = float(valore)
            
            dettagli[parametro]['modificatori'].append({
                'fonte': fonte,
                'tipo': tipo_str,
                'valore': valore_float
            })
            
            # Aggiorna i totali
            if tipo_mod == MODIFICATORE_ADDITIVO:
                dettagli[parametro]['add_totale'] += valore_float
            elif tipo_mod == MODIFICATORE_MOLTIPLICATIVO:
                dettagli[parametro]['mol_totale'] *= valore_float
        
        def _is_global(stat_link):
            """Controlla se il modificatore è globale (non condizionale)"""
            if stat_link.usa_limitazione_elemento: return False
            if stat_link.usa_limitazione_aura: return False
            if stat_link.usa_condizione_text: return False
            if stat_link_solo_oggetto_ospitante(stat_link): return False
            return True
        
        # 1. Abilità possedute e conferite da oggetti attivi
        from personaggi.bonus_contesto import q_abilita_effettive
        for link in AbilitaStatistica.objects.filter(
            q_abilita_effettive(self)
        ).select_related('statistica', 'abilita'):
            if link.usa_bonus_slot_equip and _is_global(link):
                bonus, detail = calcola_bonus_abilita_slot_equip(self, link)
                if bonus:
                    fonte = f"Abilità: {link.abilita.nome} ({detail})"
                    _add_mod(statistica_chiave_modificatore(link.statistica), fonte, link.tipo_modificatore, bonus)
            elif _is_global(link):
                fonte = f"Abilità: {link.abilita.nome}"
                _add_mod(statistica_chiave_modificatore(link.statistica), fonte, link.tipo_modificatore, link.valore)
        
        # 2. Oggetti e Innesti
        oggetti_inventario = self.get_oggetti().select_related(
            'infusione_generatrice',
            'aura',
            'ospitato_su',
        ).prefetch_related(
            'oggettostatistica_set__statistica',
            'potenziamenti_installati__oggettostatistica_set__statistica',
            'potenziamenti_installati__infusione_generatrice',
            'potenziamenti_installati__aura',
        )
        
        for oggetto in oggetti_inventario:
            if oggetto.is_active():
                # Modificatori dell'oggetto stesso
                for stat_link in oggetto.oggettostatistica_set.all():
                    if _is_global(stat_link):
                        fonte = f"Oggetto: {oggetto.nome}"
                        _add_mod(statistica_chiave_modificatore(stat_link.statistica), fonte, stat_link.tipo_modificatore, stat_link.valore)
                
                # Potenziamenti (Mod/Materia)
                for potenziamento in oggetto.potenziamenti_installati.all():
                    if potenziamento.is_active():
                        for stat_link_pot in potenziamento.oggettostatistica_set.all():
                            if _is_global(stat_link_pot):
                                fonte = f"Potenziamento: {potenziamento.nome} (su {oggetto.nome})"
                                _add_mod(statistica_chiave_modificatore(stat_link_pot.statistica), fonte, stat_link_pot.tipo_modificatore, stat_link_pot.valore)
        
        # 3. Caratteristiche Base (da abilità)
        cb = self.caratteristiche_base
        if cb:
            for link in CaratteristicaModificatore.objects.filter(
                caratteristica__nome__in=cb.keys()
            ).select_related('caratteristica', 'statistica_modificata'):
                pts = cb.get(link.caratteristica.nome, 0)
                if pts > 0 and link.ogni_x_punti > 0:
                    bonus = (pts // link.ogni_x_punti) * link.modificatore
                    if bonus > 0:
                        fonte = f"Caratteristica: {link.caratteristica.nome} ({pts} punti)"
                        _add_mod(statistica_chiave_modificatore(link.statistica_modificata), fonte, MODIFICATORE_ADDITIVO, bonus)
        
        # Calcola il valore finale per ogni parametro
        for parametro, dati in dettagli.items():
            valore_finale = (dati['valore_base'] + dati['add_totale']) * dati['mol_totale']
            dati['valore_finale'] = round(valore_finale, 2)
        
        # IMPORTANTE: Aggiungi anche le statistiche senza modificatori
        # (quelle che hanno solo valore base da statistiche_base_dict)
        for param, val_base in self.statistiche_base_dict.items():
            if param not in dettagli:
                dettagli[param] = {
                    'valore_base': val_base,
                    'modificatori': [],
                    'add_totale': 0.0,
                    'mol_totale': 1.0,
                    'valore_finale': float(val_base)
                }
        
        return dettagli

    def modello_aura_per(self, aura):
        """ModelloAura del personaggio per un'aura, con prefetch riusabile nella scheda."""
        if not aura:
            return None
        aura_id = getattr(aura, "id", aura)
        cache = getattr(self, "_modelli_aura_by_aura_id", None)
        if cache is None:
            cache = {}
            qs = self.modelli_aura.select_related("elemento_secondario").prefetch_related(
                "mattoni_proibiti__caratteristica_associata",
                "mattoni_proibiti__mattonestatistica_set__statistica",
                "req_doppia_rel__requisito",
                "req_caratt_rel__requisito",
                "req_mattone_rel__requisito",
            )
            for modello in qs:
                cache[modello.aura_id] = modello
            self._modelli_aura_by_aura_id = cache
        return cache.get(aura_id)

    def _modificatori_contestuali_prefetch(self):
        """
        Link condizionali (abilità e oggetti) caricati una volta per istanza.
        La scheda richiama get_modificatori_extra_da_contesto per ogni tecnica.
        """
        cached = getattr(self, "_modificatori_contestuali_prefetch_cache", None)
        if cached is not None:
            return cached
        from personaggi.bonus_contesto import q_abilita_effettive
        links_abilita = list(
            AbilitaStatistica.objects.filter(
                q_abilita_effettive(self)
            ).select_related("statistica").prefetch_related("limit_a_elementi", "limit_a_aure")
        )
        oggetti = list(
            self.get_oggetti().select_related(
                "infusione_generatrice", "aura", "ospitato_su"
            ).prefetch_related(
                "oggettostatistica_set__statistica",
                "oggettostatistica_set__limit_a_elementi",
                "oggettostatistica_set__limit_a_aure",
                "potenziamenti_installati__infusione_generatrice",
                "potenziamenti_installati__aura",
                "potenziamenti_installati__oggettostatistica_set__statistica",
                "potenziamenti_installati__oggettostatistica_set__limit_a_elementi",
                "potenziamenti_installati__oggettostatistica_set__limit_a_aure",
            )
        )
        cached = (links_abilita, oggetti)
        self._modificatori_contestuali_prefetch_cache = cached
        return cached

    def _formula_rules_possedute(self):
        cached = getattr(self, "_formula_rules_cache", None)
        if cached is not None:
            return cached
        from personaggi.bonus_contesto import q_abilita_effettive
        cached = list(
            AbilitaFormulaRule.objects.filter(
                q_abilita_effettive(self)
            ).select_related("from_punteggio", "to_punteggio", "from_mattone", "to_mattone")
        )
        self._formula_rules_cache = cached
        return cached

    def get_modificatori_extra_da_contesto(self, context=None):
        """
        Calcola e restituisce SOLO i modificatori che si attivano specificamente
        in questo contesto (es. "Solo Elemento Fuoco", "Solo Aura Guerriero").
        Ignora i modificatori globali (già calcolati in modificatori_calcolati).
        """
        mods = {}
        if not context: return mods
        
        # Estrazione dati dal contesto (passati da formatta_testo_generico)
        elemento_target = context.get('elemento') # Oggetto Punteggio (Elemento)
        aura_target = context.get('aura')         # Oggetto Punteggio (Aura)
        
        # Prepariamo il contesto per eventuali formule di testo (es. "caratt > 5")
        eval_context = self.caratteristiche_base.copy()
        eval_context.update(context)
        if 'caratteristica_associata_valore' in context:
             eval_context['caratt'] = context['caratteristica_associata_valore']

        # Funzione helper per sommare i valori
        def _add(p, t, v):
            if not p: return
            if p not in mods: mods[p] = {'add': 0.0, 'mol': 1.0}
            valore = float(v)
            if t == MODIFICATORE_ADDITIVO: mods[p]['add'] += valore
            elif t == MODIFICATORE_MOLTIPLICATIVO: mods[p]['mol'] *= valore 

        # Funzione helper CORE: decide se il modificatore si applica
        def _check_condition(stat_link):
            if stat_link_solo_oggetto_ospitante(stat_link):
                return False
            # 1. Se NON ha nessuna condizione, lo scartiamo (è globale, 
            #    quindi è già incluso in self.modificatori_calcolati).
            has_conditions = (
                stat_link.usa_limitazione_elemento or 
                stat_link.usa_limitazione_aura or 
                stat_link.usa_condizione_text
            )
            if not has_conditions:
                return False
            
            # 2. Verifica Elemento (se richiesto)
            if stat_link.usa_limitazione_elemento:
                if not elemento_target: return False
                # .all() usa il prefetch; .filter().exists() rifarebbe una query per link.
                if elemento_target.pk not in {el.pk for el in stat_link.limit_a_elementi.all()}:
                    return False

            # 3. Verifica Aura (se richiesta)
            if stat_link.usa_limitazione_aura:
                if not aura_target: return False
                if aura_target.pk not in {au.pk for au in stat_link.limit_a_aure.all()}:
                    return False
            
            # 4. Verifica Condizione Testuale (es. script custom)
            if stat_link.usa_condizione_text and stat_link.condizione_text:
                # evaluate_expression è definita globalmente in models.py
                try:
                    if not evaluate_expression(stat_link.condizione_text, eval_context):
                        return False
                except Exception:
                    return False # Se la formula è errata, non applicare
            
            # Se passa tutti i controlli (o se i controlli non c'erano), è valido
            return True

        # --- FASE 1: ABILITÀ ---
        # I link sono già in prefetch: la scheda valuta il contesto per ogni tecnica.
        links_abilita, oggetti = self._modificatori_contestuali_prefetch()

        for link in links_abilita:
            if _check_condition(link):
                _add(statistica_chiave_modificatore(link.statistica), link.tipo_modificatore, link.valore)

        # --- FASE 2: OGGETTI & INNESTI ---
        for oggetto in oggetti:
            if oggetto.is_active():
            # 2A. Modificatori diretti dell'oggetto
                for stat_link in oggetto.oggettostatistica_set.all():
                    if _check_condition(stat_link):
                        _add(statistica_chiave_modificatore(stat_link.statistica), stat_link.tipo_modificatore, stat_link.valore)
            
                # 2B. Modificatori dei Potenziamenti
                for potenziamento in oggetto.potenziamenti_installati.all():
                    # is_active() gestisce timer, cariche e stato dell'host
                    if potenziamento.is_active():
                        for stat_link_pot in potenziamento.oggettostatistica_set.all():
                            if _check_condition(stat_link_pot):
                                _add(statistica_chiave_modificatore(stat_link_pot.statistica), stat_link_pot.tipo_modificatore, stat_link_pot.valore)

        return mods
    
    def get_formula_semantic_overrides(self, context=None, eval_context=None):
        context = context or {}
        eval_context = eval_context or {}
        formula_kind = str(context.get("formula_kind") or FORMULA_SCOPE_ATTACK).upper()
        aura_obj = context.get("aura")
        elemento_obj = context.get("elemento")
        rules = self._formula_rules_possedute()

        source_override = None
        source_append_labels = []
        aura_labels = []
        elemento_display_override = None

        def _rule_when_matches(rule):
            when_expr = (getattr(rule, "when_expr", None) or "").strip()
            if not when_expr:
                return True
            merged_ctx = dict(eval_context)
            merged_ctx.update(context or {})
            classe = context.get("classe_oggetto")
            if classe:
                merged_ctx["classe_oggetto"] = str(classe).lower()
            return bool(evaluate_expression(when_expr, merged_ctx))

        def _label(entity_obj):
            if not entity_obj:
                return ""
            raw = getattr(entity_obj, "dichiarazione", None) or getattr(entity_obj, "nome", "") or ""
            raw = str(raw).strip()
            if not raw:
                return ""
            return raw.split()[-1]

        def _element_label(el_obj):
            if not el_obj:
                return ""
            raw = (
                getattr(el_obj, "dichiarazione", None)
                or (el_obj.mattone.dichiarazione if hasattr(el_obj, "mattone") else None)
                or getattr(el_obj, "nome", "")
            )
            raw = str(raw or "").strip()
            if not raw:
                return ""
            return raw.split()[-1]

        if aura_obj:
            base_label = _label(aura_obj)
            if base_label:
                aura_labels = [base_label]

        for rule in rules:
            if rule.scope == FORMULA_SCOPE_ATTACK and formula_kind == FORMULA_SCOPE_WEAVE:
                continue
            if rule.scope == FORMULA_SCOPE_WEAVE and formula_kind != FORMULA_SCOPE_WEAVE:
                continue
            if not _rule_when_matches(rule):
                continue

            to_label = _label(rule.to_mattone) or _label(rule.to_punteggio)
            if rule.rule_type == FORMULA_RULE_SOURCE_OVERRIDE:
                if rule.to_mattone_id or rule.to_punteggio_id:
                    source_override = to_label or ""
                elif rule.source_label is not None:
                    source_override = str(rule.source_label).strip()
                continue

            append_label = to_label or (rule.source_label or "").strip()

            if rule.rule_type == FORMULA_RULE_SOURCE_APPEND and append_label:
                if rule.from_punteggio_id and aura_obj:
                    if getattr(aura_obj, "id", None) != rule.from_punteggio_id:
                        continue
                if rule.from_mattone_id and elemento_obj:
                    current_el = _element_label(elemento_obj).lower()
                    expected = _label(rule.from_mattone).lower()
                    if expected and current_el != expected:
                        continue
                if append_label not in source_append_labels:
                    source_append_labels.append(append_label)
                continue

            if rule.rule_type == FORMULA_RULE_ELEMENT_REPLACE and to_label and elemento_obj:
                if rule.from_mattone_id:
                    current_el = _element_label(elemento_obj).lower()
                    expected = _label(rule.from_mattone).lower()
                    if expected and current_el != expected:
                        continue
                elif rule.from_punteggio_id and getattr(elemento_obj, "id", None) != rule.from_punteggio_id:
                    continue
                elemento_display_override = to_label
                continue

            if rule.rule_type in (FORMULA_RULE_AURA_REPLACE, FORMULA_RULE_AURA_APPEND) and to_label and aura_obj:
                if rule.from_punteggio_id and getattr(aura_obj, "id", None) != rule.from_punteggio_id:
                    continue
                if rule.rule_type == FORMULA_RULE_AURA_REPLACE:
                    aura_labels = [to_label]
                elif to_label not in aura_labels:
                    aura_labels.append(to_label)

        out = {}
        if formula_kind == FORMULA_SCOPE_WEAVE and elemento_obj:
            source_label = _element_label(elemento_obj)
            if source_label:
                out["source_labels"] = {"elemento_src": source_label}
        if source_override is not None:
            labels = out.get("source_labels", {})
            labels.update({
                "chop": source_override,
                "blam": source_override,
                "pierce": source_override,
                "mental": source_override,
            })
            out["source_labels"] = labels
        if aura_labels:
            out["aura_display"] = "/".join(aura_labels)
        if elemento_display_override:
            out["elemento_display_override"] = elemento_display_override
        if source_append_labels:
            out["source_append_labels"] = source_append_labels
        return out


    def get_testo_formattato_per_item(self, item):
        if not item: return ""
        testo_finale=""
        from .sezioni_condizionali import (
            contesto_formula_tessitura,
            html_sezioni_append,
            html_varianti_manuali_tessitura,
            merge_statistiche_base,
            sezioni_auto_attive,
            statistiche_base_per_item,
        )
        
        if isinstance(item, Oggetto):
            stats = statistiche_base_per_item(item, self)
            item_mods = raccogli_modificatori_solo_oggetto(item, personaggio=self)
            formula_oggetto = item.formula_testo_effettiva
            infusione_gen = item.infusione_generatrice
            ctx = {
                'livello': item.livello,
                'aura': item.aura,
                'item_modifiers': item_mods,
                'formula_kind': FORMULA_SCOPE_ATTACK,
                'attack_formula_template': item.formula_attacco_effettiva,
                'classe_oggetto': item.classe_oggetto.nome if item.classe_oggetto else '',
                'formula_builder_selezioni': item.selezioni_formula_effettive(),
            }
            if infusione_gen:
                ctx['tipo_tecnica'] = 'INF'
                ctx['aura_secondaria'] = infusione_gen.aura_richiesta
            testo_finale = formatta_testo_generico(
                item.testo,
                formula=formula_oggetto,
                statistiche_base=stats,
                personaggio=self,
                context=ctx,
            )
            testo_finale += html_sezioni_append(item, self, context=ctx, statistiche_base=stats)
            
        elif isinstance(item, Infusione):
            stats = statistiche_base_per_item(item, self)
            ctx = {
                'livello': item.livello,
                'aura': item.aura_richiesta,
                'aura_secondaria': item.aura_infusione,
                'formula_kind': FORMULA_SCOPE_ATTACK,
                'tipo_tecnica': 'INF',
                'formula_builder_selezioni': getattr(item, 'formula_builder_selezioni', None) or {},
                'attack_formula_template': item.formula_attacco,
            }
            testo_finale = formatta_testo_generico(item.testo, statistiche_base=stats, personaggio=self, context=ctx, formula=item.formula_attacco)
            testo_finale += html_sezioni_append(item, self, context=ctx, statistiche_base=stats)
            
        elif isinstance(item, Attivata):
            stats = item.attivatastatisticabase_set.select_related('statistica').order_by('-statistica__formula', 'statistica__ordine', 'statistica__nome').all()
            ctx = {'livello': item.livello, 'aura': item.aura}
            testo_finale = formatta_testo_generico(
                item.testo, statistiche_base=stats, personaggio=self, context=ctx
            )
        
        elif isinstance(item, Tessitura):
            stats_raw = item.tessiturastatisticabase_set.select_related('statistica').order_by('-statistica__formula', 'statistica__ordine', 'statistica__nome').all()
            stats = merge_statistiche_base(stats_raw, sezioni_auto_attive(item, self))
            formula_text = item.formula or ""
            ctx = contesto_formula_tessitura(item)

            def _append_sezioni_tessitura(html, context=None):
                ctx_use = context or ctx
                extra = html_sezioni_append(
                    item, self, context=ctx_use, formula=formula_text, statistiche_base=stats_raw
                )
                extra += html_varianti_manuali_tessitura(
                    item, self, context=ctx_use, formula=formula_text, statistiche_base=stats
                )
                return (html or "") + extra

            if "{elem}" not in formula_text:
                testo_finale = formatta_testo_generico(
                    item.testo, formula=formula_text, statistiche_base=stats, personaggio=self, context=ctx
                )
                testo_finale = _append_sezioni_tessitura(testo_finale)
            else:
                modello = self.modello_aura_per(item.aura_richiesta)
                elementi_map = {} 
                if item.elemento_principale: elementi_map[item.elemento_principale.id] = item.elemento_principale
                
                if modello:
                    punteggi_pg = self.punteggi_base 
                    def verifica_requisiti(requisiti_queryset):
                        for req_link in requisiti_queryset:
                            if punteggi_pg.get(req_link.requisito.nome, 0) < req_link.valore: return False
                        return True

                    if modello.usa_doppia_formula and modello.elemento_secondario:
                        attiva_doppia = True
                        if modello.usa_condizione_doppia: attiva_doppia = verifica_requisiti(modello.req_doppia_rel.select_related('requisito').all())
                        if attiva_doppia: elementi_map[modello.elemento_secondario.id] = modello.elemento_secondario

                    if modello.usa_formula_per_caratteristica:
                        attiva_caratt = True
                        if modello.usa_condizione_caratt: attiva_caratt = verifica_requisiti(modello.req_caratt_rel.select_related('requisito').all())
                        if attiva_caratt:
                            for el in Punteggio.objects.filter(tipo=ELEMENTO, caratteristica_relativa__nome__in=punteggi_pg.keys()):
                                if punteggi_pg.get(el.caratteristica_relativa.nome, 0) > 0: elementi_map[el.id] = el
                    
                    # FIX: USO DI COMPONENTI INVECE DI MATTONI
                    if modello.usa_formula_per_mattone:
                        attiva_mattone = True
                        if modello.usa_condizione_mattone: attiva_mattone = verifica_requisiti(modello.req_mattone_rel.select_related('requisito').all())
                        if attiva_mattone:
                            # Recupera gli ID delle caratteristiche usate nei componenti
                            caratt_ids = item.componenti.values_list('caratteristica', flat=True)
                            for el in Punteggio.objects.filter(tipo=ELEMENTO, caratteristica_relativa__id__in=caratt_ids):
                                elementi_map[el.id] = el

                elementi_da_calcolare = list(elementi_map.values())
                if not elementi_da_calcolare:
                    ctx_empty = contesto_formula_tessitura(item, elemento=None)
                    return _append_sezioni_tessitura(
                        formatta_testo_generico(
                            item.testo, formula=item.formula, statistiche_base=stats, personaggio=self, context=ctx_empty
                        ),
                        ctx_empty,
                    )

                ctx_base = contesto_formula_tessitura(item)
                descrizione_html = formatta_testo_generico(item.testo, formula=None, statistiche_base=stats, personaggio=self, context=ctx_base)
                
                formule_html = []
                for elem in elementi_da_calcolare:
                    val_caratt = 0
                    if elem.caratteristica_relativa:
                        val_caratt = self.caratteristiche_per_contesto(
                            "TES", item.aura_richiesta
                        ).get(elem.caratteristica_relativa.nome, 0)
                    ctx_loop = contesto_formula_tessitura(
                        item, elemento=elem, caratteristica_associata_valore=val_caratt
                    )
                    risultato_formula = formatta_testo_generico(None, formula=item.formula, statistiche_base=stats, personaggio=self, context=ctx_loop, solo_formula=True)
                    valore_pura_formula = risultato_formula.replace("<strong>Formula:</strong>", "").strip()
                    if valore_pura_formula:
                        block = f"<div style='margin-top: 4px; padding: 4px 8px; border-left: 3px solid {elem.colore}; background-color: rgba(255,255,255,0.05); border-radius: 0 4px 4px 0;'><span style='color: {elem.colore}; font-weight: bold; margin-right: 6px;'>{elem.nome}:</span>{valore_pura_formula}</div>"
                        formule_html.append(block)

                if formule_html:
                    return _append_sezioni_tessitura(
                        f"{descrizione_html}<hr style='margin: 10px 0; border: 0; border-top: 1px dashed #555;'/><div style='font-size: 0.95em;'><strong>Formule:</strong>{''.join(formule_html)}</div>"
                    )
                testo_finale = _append_sezioni_tessitura(descrizione_html)
        
        if isinstance(item, Abilita):
            stats = item.abilitastatistica_set.select_related('statistica').order_by(
                '-statistica__formula', 'statistica__ordine', 'statistica__nome'
            ).all()
            testo_finale = formatta_testo_generico(
                item.descrizione, statistiche_base=stats, personaggio=self
            )
            if item.pk == getattr(self.get_tratto_camaleonte_posseduto(), 'pk', None):
                forma_oggi = self.get_forma_camaleonte_del_giorno()
                if forma_oggi:
                    # forma_oggi è un'Abilita: non ha TestoFormattato (proprietà di Attivata/Tecnica/…).
                    forma_stats = forma_oggi.abilitastatistica_set.select_related('statistica').order_by(
                        '-statistica__formula', 'statistica__ordine', 'statistica__nome'
                    ).all()
                    testo_forma = formatta_testo_generico(
                        forma_oggi.descrizione,
                        statistiche_base=forma_stats,
                        personaggio=self,
                    ) or (forma_oggi.descrizione or '')
                    if testo_forma:
                        testo_finale = (
                            f"{testo_finale}"
                            f"<hr style='margin: 10px 0; border: 0; border-top: 1px dashed #555;'/>"
                            f"<div style='font-size:0.95em;'>"
                            f"<strong>Forma del giorno:</strong> {forma_oggi.nome}<br/>"
                            f"{testo_forma}"
                            f"</div>"
                        )

        if isinstance(item, (Oggetto, Infusione)):
            testo_finale += genera_html_cariche(item, self)
            testo_finale += genera_html_montaggio_classi_oggetto(item)

        return testo_finale

    def get_testo_formattato_consumabile(self, consumabile):
        """
        Restituisce (descrizione_formattata, formula_formattata) per un consumabile,
        applicando la stessa logica di formatta_testo_generico con statistiche e bonus del personaggio
        (come per le tessiture). Se il consumabile è legato a una tessitura, usa statistiche_base e contesto
        della tessitura; se da effetto casuale usa contesto aura/elemento; altrimenti testo grezzo.
        """
        if not consumabile:
            return '', ''
        stats = None
        ctx = {}
        if getattr(consumabile, 'tessitura', None):
            item = consumabile.tessitura
            stats = item.tessiturastatisticabase_set.select_related('statistica').order_by('-statistica__formula', 'statistica__ordine', 'statistica__nome').all()
            formula_text = consumabile.formula or ""
            if "{elem}" not in formula_text:
                ctx = {
                    'livello': item.livello,
                    'aura': item.aura_richiesta,
                    'elemento': item.elemento_principale,
                    'formula_kind': FORMULA_SCOPE_WEAVE,
                    'tipo_tecnica': 'TES',
                }
                desc = formatta_testo_generico(consumabile.descrizione, formula=consumabile.formula, statistiche_base=stats, personaggio=self, context=ctx)
                formula_out = formatta_testo_generico(None, formula=consumabile.formula, statistiche_base=stats, personaggio=self, context=ctx, solo_formula=True)
                formula_out = formula_out.replace("<strong>Formula:</strong>", "").strip() if formula_out else ""
                return desc, formula_out
            modello = self.modelli_aura.filter(aura=item.aura_richiesta).first()
            elementi_map = {}
            if item.elemento_principale:
                elementi_map[item.elemento_principale.id] = item.elemento_principale
            if modello:
                punteggi_pg = self.punteggi_base
                def verifica_requisiti(requisiti_queryset):
                    for req_link in requisiti_queryset:
                        if punteggi_pg.get(req_link.requisito.nome, 0) < req_link.valore:
                            return False
                    return True
                if modello.usa_doppia_formula and modello.elemento_secondario:
                    attiva_doppia = verifica_requisiti(modello.req_doppia_rel.select_related('requisito').all()) if modello.usa_condizione_doppia else True
                    if attiva_doppia:
                        elementi_map[modello.elemento_secondario.id] = modello.elemento_secondario
                if modello.usa_formula_per_caratteristica:
                    attiva_caratt = verifica_requisiti(modello.req_caratt_rel.select_related('requisito').all()) if modello.usa_condizione_caratt else True
                    if attiva_caratt:
                        for el in Punteggio.objects.filter(tipo=ELEMENTO, caratteristica_relativa__nome__in=punteggi_pg.keys()):
                            if punteggi_pg.get(el.caratteristica_relativa.nome, 0) > 0:
                                elementi_map[el.id] = el
                if modello.usa_formula_per_mattone:
                    attiva_mattone = verifica_requisiti(modello.req_mattone_rel.select_related('requisito').all()) if modello.usa_condizione_mattone else True
                    if attiva_mattone:
                        caratt_ids = item.componenti.values_list('caratteristica', flat=True)
                        for el in Punteggio.objects.filter(tipo=ELEMENTO, caratteristica_relativa__id__in=caratt_ids):
                            elementi_map[el.id] = el
            elementi_da_calcolare = list(elementi_map.values())
            if not elementi_da_calcolare:
                ctx = {
                    'livello': item.livello,
                    'aura': item.aura_richiesta,
                    'elemento': None,
                    'formula_kind': FORMULA_SCOPE_WEAVE,
                    'tipo_tecnica': 'TES',
                }
                desc = formatta_testo_generico(consumabile.descrizione, formula=consumabile.formula, statistiche_base=stats, personaggio=self, context=ctx)
                formula_out = formatta_testo_generico(None, formula=consumabile.formula, statistiche_base=stats, personaggio=self, context=ctx, solo_formula=True)
                formula_out = formula_out.replace("<strong>Formula:</strong>", "").strip() if formula_out else ""
                return desc, formula_out
            ctx_base = {
                'livello': item.livello,
                'aura': item.aura_richiesta,
                'elemento': item.elemento_principale,
                'formula_kind': FORMULA_SCOPE_WEAVE,
                'tipo_tecnica': 'TES',
            }
            descrizione_html = formatta_testo_generico(consumabile.descrizione, formula=None, statistiche_base=stats, personaggio=self, context=ctx_base)
            formule_html = []
            for elem in elementi_da_calcolare:
                val_caratt = 0
                if elem.caratteristica_relativa:
                    val_caratt = self.caratteristiche_per_contesto(
                        "TES", item.aura_richiesta
                    ).get(elem.caratteristica_relativa.nome, 0)
                ctx_loop = {
                    'livello': item.livello,
                    'aura': item.aura_richiesta,
                    'elemento': elem,
                    'caratteristica_associata_valore': val_caratt,
                    'formula_kind': FORMULA_SCOPE_WEAVE,
                    'tipo_tecnica': 'TES',
                }
                risultato = formatta_testo_generico(None, formula=consumabile.formula, statistiche_base=stats, personaggio=self, context=ctx_loop, solo_formula=True)
                valore_pura = risultato.replace("<strong>Formula:</strong>", "").strip() if risultato else ""
                if valore_pura:
                    block = f"<div style='margin-top: 4px; padding: 4px 8px; border-left: 3px solid {elem.colore}; background-color: rgba(255,255,255,0.05); border-radius: 0 4px 4px 0;'><span style='color: {elem.colore}; font-weight: bold; margin-right: 6px;'>{elem.nome}:</span>{valore_pura}</div>"
                    formule_html.append(block)
            formula_html = f"<hr style='margin: 10px 0; border: 0; border-top: 1px dashed #555;'/><div style='font-size: 0.95em;'><strong>Formule:</strong>{''.join(formule_html)}</div>" if formule_html else ""
            return descrizione_html, formula_html
        if getattr(consumabile, 'effetto_casuale', None):
            ec = consumabile.effetto_casuale
            ctx = {'aura': ec.tipologia.aura_collegata, 'elemento': ec.elemento_principale, 'formula_kind': FORMULA_SCOPE_ATTACK}
            desc = formatta_testo_generico(consumabile.descrizione, personaggio=self, context=ctx)
            formula_out = ""
            if consumabile.formula:
                formula_out = formatta_testo_generico(None, formula=consumabile.formula, personaggio=self, context=ctx, solo_formula=True)
                formula_out = formula_out.replace("<strong>Formula:</strong>", "").strip() if formula_out else ""
            return desc, formula_out
        # Consumabile senza tessitura né effetto casuale: stessa logica visiva delle tessiture
        # (formatta_testo_generico con personaggio per placeholder e HTML, senza statistiche_base)
        desc = formatta_testo_generico(
            consumabile.descrizione, formula=None, statistiche_base=None, personaggio=self, context={}
        )
        formula_out = ""
        if consumabile.formula:
            formula_out = formatta_testo_generico(
                None, formula=consumabile.formula, statistiche_base=None, personaggio=self, context={}, solo_formula=True
            )
            formula_out = formula_out.replace("<strong>Formula:</strong>", "").strip() if formula_out else ""
        return desc, formula_out
        
    
    def get_valore_statistica(self, sigla):
        """
        Valore effettivo della statistica per sigla: base da punteggi_base (scheda, abilità,
        punteggi dipendenti) più modificatori globali. Allineato a ciò che mostra la scheda/game.
        Con _punteggi_base_partial_for_mods (uso interno) la base viene letta dal dict parziale.
        """
        try:
            stat_obj = self._statistica_per_sigla(sigla)
            chiave = statistica_chiave_modificatore(stat_obj)
            if not chiave:
                return 0
            mods = self.modificatori_calcolati.get(chiave, {'add': 0, 'mol': 1.0})
            if hasattr(self, '_punteggi_base_partial_for_mods'):
                base = int(self._punteggi_base_partial_for_mods.get(stat_obj.nome, 0) or 0)
            else:
                base = int(self.punteggi_base.get(stat_obj.nome, 0) or 0)
            return int(round((base + mods['add']) * mods['mol']))
        except Exception:
            return 0

    def get_costo_item_scontato(self, item):
        # Tecniche Accademia: listino da stat_costo_acquisto_* (valore effettivo PG) + RCT
        if isinstance(item, (Infusione, Tessitura, Cerimoniale)):
            from .acquisto_costi import calcola_costo_tecnica_acquisto
            return calcola_costo_tecnica_acquisto(self, item)
        costo_base = 0
        if hasattr(item, 'costo_crediti'):
            costo_base = item.costo_crediti
        if costo_base <= 0:
            return 0
        if isinstance(item, Attivata):
            from .acquisto_costi import applica_sconto_rct_tecnica
            return applica_sconto_rct_tecnica(self, costo_base)
        sconto_perc = 0
        if isinstance(item, Oggetto):
            sconto_perc = self.get_valore_statistica('RCO')
        elif isinstance(item, Abilita):
            sconto_perc = self.get_valore_statistica('RCA')
        if sconto_perc > 0:
            sconto_perc = min(sconto_perc, 50)
            riduzione = (costo_base * sconto_perc) / 100
            return int(max(0, costo_base - riduzione))
        return int(costo_base)

class PersonaggioAbilita(SyncableModel, models.Model):
    personaggio = models.ForeignKey(Personaggio, on_delete=models.CASCADE)
    abilita = models.ForeignKey(Abilita, on_delete=models.CASCADE)
    data_acquisizione = models.DateTimeField(default=timezone.now)
    costo_pc_pagato = models.IntegerField(
        default=0,
        verbose_name="PC pagati all'acquisto",
        help_text="Usato per il rimborso in revoca (valore effettivo pagato).",
    )
    costo_crediti_pagato = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name="Crediti pagati all'acquisto",
        help_text="Usato per il rimborso in revoca (valore effettivo pagato).",
    )
    origine = models.CharField(
        max_length=20,
        choices=[
            (PERSONAGGIO_ABILITA_ORIGINE_ACQUISTO, "Acquisto"),
            (PERSONAGGIO_ABILITA_ORIGINE_ERA_DEFAULT, "Era (default)"),
            (PERSONAGGIO_ABILITA_ORIGINE_REGIONE_DEFAULT, "Regione (default)"),
            (PERSONAGGIO_ABILITA_ORIGINE_CARRIERA_DEFAULT, "Carriera/KORP (default)"),
        ],
        default=PERSONAGGIO_ABILITA_ORIGINE_ACQUISTO,
    )

    class Meta:
        unique_together = [["personaggio", "abilita"]]
        verbose_name = "Personaggio - Abilità"
        verbose_name_plural = "Personaggio - Abilità"

    def save(self, *args, **kwargs):
        """
        Regola hard: per AIN un personaggio può avere al massimo
        - 1 Archetipo (livello 0/1)
        - 1 Forma (livello 2)
        Qualsiasi nuova assegnazione sostituisce quella precedente nello slot.
        """
        with transaction.atomic():
            ab = self.abilita
            is_ain_trait = (
                bool(ab)
                and ab.is_tratto_aura
                and ab.aura_riferimento_id
                and str(getattr(ab.aura_riferimento, "sigla", "") or "").upper() == "AIN"
            )
            if is_ain_trait:
                liv = ab.livello_riferimento
                if liv in (0, 1):
                    slot_qs = PersonaggioAbilita.objects.filter(
                        personaggio=self.personaggio,
                        abilita__is_tratto_aura=True,
                        abilita__aura_riferimento__sigla="AIN",
                        abilita__livello_riferimento__in=(0, 1),
                    )
                elif liv == 2:
                    slot_qs = PersonaggioAbilita.objects.filter(
                        personaggio=self.personaggio,
                        abilita__is_tratto_aura=True,
                        abilita__aura_riferimento__sigla="AIN",
                        abilita__livello_riferimento=2,
                    )
                else:
                    slot_qs = None

                if slot_qs is not None:
                    if self.pk:
                        slot_qs = slot_qs.exclude(pk=self.pk)
                    slot_qs.delete()

            super().save(*args, **kwargs)
class PersonaggioAttivata(SyncableModel, models.Model):
    personaggio = models.ForeignKey(Personaggio, on_delete=models.CASCADE)
    attivata = models.ForeignKey(Attivata, on_delete=models.CASCADE)
    data_acquisizione = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = [["personaggio", "attivata"]]
        verbose_name = "Personaggio - Attivata"
        verbose_name_plural = "Personaggio - Attivate"


class PersonaggioInfusione(SyncableModel, models.Model):
    personaggio = models.ForeignKey(Personaggio, on_delete=models.CASCADE)
    infusione = models.ForeignKey(Infusione, on_delete=models.CASCADE)
    data_acquisizione = models.DateTimeField(default=timezone.now)
    costo_crediti_pagato = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name="Crediti pagati all'acquisto",
        help_text="Usato per il rimborso in revoca (valore effettivo pagato).",
    )

    class Meta:
        unique_together = [["personaggio", "infusione"]]
        verbose_name = "Personaggio - Infusione"
        verbose_name_plural = "Personaggio - Infusioni"


class PersonaggioTessitura(SyncableModel, models.Model):
    personaggio = models.ForeignKey(Personaggio, on_delete=models.CASCADE)
    tessitura = models.ForeignKey(Tessitura, on_delete=models.CASCADE)
    data_acquisizione = models.DateTimeField(default=timezone.now)
    costo_crediti_pagato = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name="Crediti pagati all'acquisto",
        help_text="Usato per il rimborso in revoca (valore effettivo pagato).",
    )
    is_favorite = models.BooleanField(default=False, verbose_name="Preferita")
    
    class Meta:
        verbose_name = "Personaggio - Tessitura"
        verbose_name_plural = "Personaggio - Tessiture"
        unique_together = [['personaggio', 'tessitura']]

class PersonaggioCerimoniale(SyncableModel, models.Model):
    personaggio = models.ForeignKey(Personaggio, on_delete=models.CASCADE)
    cerimoniale = models.ForeignKey(Cerimoniale, on_delete=models.CASCADE)
    data_acquisizione = models.DateTimeField(default=timezone.now)
    costo_crediti_pagato = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name="Crediti pagati all'acquisto",
        help_text="Usato per il rimborso in revoca (valore effettivo pagato).",
    )

    class Meta:
        unique_together = [["personaggio", "cerimoniale"]]
        verbose_name = "Personaggio - Cerimoniale"
        verbose_name_plural = "Personaggio - Cerimoniali"


class PersonaggioModelloAura(SyncableModel, models.Model):
    personaggio = models.ForeignKey(Personaggio, on_delete=models.CASCADE)
    modello_aura = models.ForeignKey(ModelloAura, on_delete=models.CASCADE)

    class Meta:
        unique_together = [["personaggio", "modello_aura"]]
        verbose_name_plural = "Personaggio - Modelli Aura"

    def clean(self):
        if PersonaggioModelloAura.objects.filter(
            personaggio=self.personaggio, modello_aura__aura=self.modello_aura.aura
        ).exclude(pk=self.pk).exists():
            raise ValidationError("Già presente.")

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)

class TransazioneSospesa(SyncableModel, models.Model):
    # Campi legacy (mantenuti per retrocompatibilità)
    oggetto = models.ForeignKey('Oggetto', on_delete=models.CASCADE, null=True, blank=True)
    mittente = models.ForeignKey(Inventario, on_delete=models.CASCADE, related_name="transazioni_in_uscita_sospese", null=True, blank=True)
    richiedente = models.ForeignKey(Personaggio, on_delete=models.CASCADE, related_name="transazioni_in_entrata_sospese", null=True, blank=True)
    data_richiesta = models.DateTimeField(default=timezone.now)
    
    # Nuovi campi per sistema avanzato
    iniziatore = models.ForeignKey('Personaggio', on_delete=models.CASCADE, related_name="transazioni_iniziate", null=True, blank=True)
    destinatario = models.ForeignKey('Personaggio', on_delete=models.CASCADE, related_name="transazioni_ricevute", null=True, blank=True)
    
    stato = models.CharField(max_length=20, choices=STATO_TRANSAZIONE_CHOICES, default=STATO_TRANSAZIONE_IN_ATTESA)
    data_creazione = models.DateTimeField(auto_now_add=True)
    data_ultima_modifica = models.DateTimeField(auto_now=True)
    data_chiusura = models.DateTimeField(null=True, blank=True)
    
    # Riferimenti alle ultime proposte attive (per performance)
    ultima_proposta_iniziatore = models.ForeignKey('PropostaTransazione', 
        on_delete=models.SET_NULL, null=True, blank=True,
        related_name='transazione_iniziatore_attiva')
    ultima_proposta_destinatario = models.ForeignKey('PropostaTransazione',
        on_delete=models.SET_NULL, null=True, blank=True,
        related_name='transazione_destinatario_attiva')
    
    class Meta: 
        ordering=['-data_ultima_modifica']
        verbose_name = "Transazione Sospesa"
        verbose_name_plural = "Transazioni Sospese"
    
    def __str__(self):
        if self.iniziatore and self.destinatario:
            return f"Transazione {self.iniziatore.nome} → {self.destinatario.nome} ({self.stato})"
        elif self.richiedente and self.mittente:
            return f"Transazione {self.richiedente.nome} → {self.mittente.nome} ({self.stato})"
        return f"Transazione #{self.id} ({self.stato})"
    
    def accetta(self):
        """Accetta la transazione ed esegue gli scambi"""
        if self.stato != STATO_TRANSAZIONE_IN_ATTESA:
            raise Exception("Transazione già processata")
        
        # Sistema legacy: solo oggetto
        if self.oggetto and not self.iniziatore:
            self.oggetto.sposta_in_inventario(self.richiedente)
            self.stato = STATO_TRANSAZIONE_ACCETTATA
            self.save()
            return
        
        # Sistema nuovo: proposte bidirezionali
        if not self.ultima_proposta_iniziatore or not self.ultima_proposta_destinatario:
            raise Exception("Entrambe le parti devono avere una proposta attiva")
        
        from django.db import transaction as db_transaction
        
        with db_transaction.atomic():
            # Crediti: ogni tipologia resta sul proprio conto (corrente→corrente, deposito→deposito)
            from personaggi.economia_crediti import (
                importi_cessione_da_proposta,
                trasferisci_cessione_p2p,
            )
            from django.core.exceptions import ValidationError as DjangoValidationError

            def _applica_crediti_proposta(mittente, destinatario, proposta):
                corr, dep = importi_cessione_da_proposta(proposta)
                if corr <= 0 and dep <= 0:
                    return
                try:
                    trasferisci_cessione_p2p(
                        mittente,
                        destinatario,
                        corr,
                        dep,
                        desc_out=f"Pagato in transazione #{self.id}",
                        desc_in=f"Ricevuto da transazione #{self.id}",
                    )
                except DjangoValidationError as exc:
                    msg = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
                    raise Exception(msg) from exc

            _applica_crediti_proposta(
                self.iniziatore, self.destinatario, self.ultima_proposta_iniziatore
            )
            _applica_crediti_proposta(
                self.destinatario, self.iniziatore, self.ultima_proposta_destinatario
            )
            
            # Esegui scambi oggetti
            from personaggi.negozio_mercante_service import assert_oggetto_non_in_prestito

            for oggetto in self.ultima_proposta_iniziatore.oggetti_da_dare.all():
                assert_oggetto_non_in_prestito(oggetto)
                oggetto.sposta_in_inventario(self.destinatario)
            
            for oggetto in self.ultima_proposta_destinatario.oggetti_da_dare.all():
                assert_oggetto_non_in_prestito(oggetto)
                oggetto.sposta_in_inventario(self.iniziatore)

            for consumabile in self.ultima_proposta_iniziatore.consumabili_da_dare.all():
                consumabile.personaggio = self.destinatario
                consumabile.save(update_fields=['personaggio', 'updated_at'])

            for consumabile in self.ultima_proposta_destinatario.consumabili_da_dare.all():
                consumabile.personaggio = self.iniziatore
                consumabile.save(update_fields=['personaggio', 'updated_at'])
            
            self.stato = STATO_TRANSAZIONE_ACCETTATA
            self.data_chiusura = timezone.now()
            self.save()
    
    def rifiuta(self):
        """Rifiuta la transazione"""
        if self.stato != STATO_TRANSAZIONE_IN_ATTESA:
            raise Exception("Transazione già processata")
        self.stato = STATO_TRANSAZIONE_RIFIUTATA
        self.data_chiusura = timezone.now()
        self.save()
    
    def chiudi(self):
        """Chiude la transazione senza accordo"""
        if self.stato != STATO_TRANSAZIONE_IN_ATTESA:
            raise Exception("Transazione già processata")
        self.stato = STATO_TRANSAZIONE_CHIUSA
        self.data_chiusura = timezone.now()
        self.save()

class PropostaTransazione(SyncableModel, models.Model):
    """Proposta all'interno di una transazione"""
    transazione = models.ForeignKey(TransazioneSospesa, on_delete=models.CASCADE, related_name='proposte')
    autore = models.ForeignKey('Personaggio', on_delete=models.CASCADE, related_name='proposte_transazioni')
    
    # Cosa l'autore DÀ
    crediti_da_dare = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    conto_crediti = models.CharField(
        max_length=16,
        choices=CreditoMovimento.CONTO_CHOICES,
        default=CreditoMovimento.CONTO_CORRENTE,
        db_index=True,
        help_text=(
            "Legacy: conto unico se si usa solo crediti_da_dare. "
            "Con economia duale preferire crediti_corrente_da_dare + crediti_deposito_da_dare "
            "(la natura dei crediti è conservata in cessione)."
        ),
    )
    crediti_corrente_da_dare = models.DecimalField(
        max_digits=10, decimal_places=2, default=0,
        help_text="Crediti correnti che l'autore cede (restano correnti per il destinatario).",
    )
    crediti_deposito_da_dare = models.DecimalField(
        max_digits=10, decimal_places=2, default=0,
        help_text="Crediti di deposito che l'autore cede (restano deposito per il destinatario).",
    )
    oggetti_da_dare = models.ManyToManyField('Oggetto', related_name='proposte_oggetti_dati', blank=True)
    consumabili_da_dare = models.ManyToManyField(
        'ConsumabilePersonaggio', related_name='proposte_consumabili_dati', blank=True
    )
    
    # Cosa l'autore RICEVE
    crediti_da_ricevere = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    crediti_corrente_da_ricevere = models.DecimalField(
        max_digits=10, decimal_places=2, default=0,
        help_text="Crediti correnti che l'autore si aspetta di ricevere.",
    )
    crediti_deposito_da_ricevere = models.DecimalField(
        max_digits=10, decimal_places=2, default=0,
        help_text="Crediti di deposito che l'autore si aspetta di ricevere.",
    )
    oggetti_da_ricevere = models.ManyToManyField('Oggetto', related_name='proposte_oggetti_ricevuti', blank=True)
    consumabili_da_ricevere = models.ManyToManyField(
        'ConsumabilePersonaggio', related_name='proposte_consumabili_ricevuti', blank=True
    )
    
    # Messaggio
    messaggio = models.TextField(blank=True)
    
    # Timestamp
    data_creazione = models.DateTimeField(auto_now_add=True)
    is_attiva = models.BooleanField(default=True)  # Solo l'ultima proposta per autore è attiva
    
    class Meta:
        ordering = ['-data_creazione']
        verbose_name = "Proposta Transazione"
        verbose_name_plural = "Proposte Transazioni"
        indexes = [
            models.Index(fields=['transazione', 'autore', 'is_attiva']),
        ]
    
    def __str__(self):
        return f"Proposta di {self.autore.nome} per transazione #{self.transazione.id}"
    
    def save(self, *args, **kwargs):
        """Disattiva le altre proposte dello stesso autore per la stessa transazione"""
        super().save(*args, **kwargs)
        if self.is_attiva:
            PropostaTransazione.objects.filter(
                transazione=self.transazione,
                autore=self.autore,
                is_attiva=True
            ).exclude(id=self.id).update(is_attiva=False)
            
            # Aggiorna riferimento nella transazione
            if self.autore == self.transazione.iniziatore:
                self.transazione.ultima_proposta_iniziatore = self
            elif self.autore == self.transazione.destinatario:
                self.transazione.ultima_proposta_destinatario = self
            self.transazione.save()

REGOLA_TX_CODICE_CREDITI = 'crediti'
REGOLA_TX_CODICE_OGGETTI = 'oggetti'
REGOLA_TX_CODICE_MATERIA = 'materia'
REGOLA_TX_CODICE_MOD = 'mod'
REGOLA_TX_CODICE_CONSUMABILI = 'consumabili'
REGOLA_TX_CODICE_INNESTI = 'innesti'
REGOLA_TX_CODICE_MUTAZIONI = 'mutazioni'
REGOLA_TX_CODICE_INFUSIONI = 'infusioni'
REGOLA_TX_CODICE_TESSITURE = 'tessiture'
REGOLA_TX_CODICE_CERIMONIALI = 'cerimoniali'
REGOLA_TX_CODICE_NEGOZIO = 'negozio'

REGOLA_TX_CODICE_CHOICES = [
    (REGOLA_TX_CODICE_CREDITI, 'Crediti'),
    (REGOLA_TX_CODICE_OGGETTI, 'Oggetti'),
    (REGOLA_TX_CODICE_MATERIA, 'Materia'),
    (REGOLA_TX_CODICE_MOD, 'Mod'),
    (REGOLA_TX_CODICE_CONSUMABILI, 'Consumabili'),
    (REGOLA_TX_CODICE_INNESTI, 'Innesti'),
    (REGOLA_TX_CODICE_MUTAZIONI, 'Mutazioni'),
    (REGOLA_TX_CODICE_INFUSIONI, 'Infusioni'),
    (REGOLA_TX_CODICE_TESSITURE, 'Tessiture'),
    (REGOLA_TX_CODICE_CERIMONIALI, 'Cerimoniali'),
    (REGOLA_TX_CODICE_NEGOZIO, 'Negozi / mercanti NPC'),
]

# Categorie tipicamente pagabili col deposito (crediti di investimento).
REGOLA_TX_CODICI_PAGABILI_DEPOSITO_DEFAULT = frozenset({
    REGOLA_TX_CODICE_OGGETTI,
    REGOLA_TX_CODICE_MATERIA,
    REGOLA_TX_CODICE_CONSUMABILI,
    REGOLA_TX_CODICE_MOD,
    REGOLA_TX_CODICE_INNESTI,
    REGOLA_TX_CODICE_MUTAZIONI,
    REGOLA_TX_CODICE_NEGOZIO,
})

REGOLA_TX_CODICI_DEFAULT = [c[0] for c in REGOLA_TX_CODICE_CHOICES]


class RegolaTransazioneCategoria(SyncableModel, models.Model):
    """Regole staff per scambi tra giocatori, per categoria di bene e campagna."""

    campagna = models.ForeignKey(
        'Campagna', on_delete=models.CASCADE, related_name='regole_transazione_categorie'
    )
    codice = models.CharField(max_length=32, choices=REGOLA_TX_CODICE_CHOICES)
    nome = models.CharField(max_length=80)
    vendibile_giocatori = models.BooleanField(
        default=True,
        verbose_name='Scambiabile tra giocatori',
        help_text='Se disattivo, la categoria non può comparire nelle proposte di scambio.',
    )
    requisiti_gruppo = models.JSONField(
        default=dict,
        blank=True,
        help_text='{"operator":"AND|OR","requisiti":[...]} — vuoto = sempre consentito (se vendibile).',
    )
    solo_posseduti = models.BooleanField(
        default=False,
        help_text='Solo beni già in inventario del personaggio (es. tecniche non dal tab Nuove Accademia).',
    )
    trasferimento_copia = models.BooleanField(
        default=False,
        help_text='Per tecniche: il destinatario riceve una copia; il mittente conserva l\'originale.',
    )
    rispetta_non_insegnabile = models.BooleanField(
        default=True,
        help_text='Blocca il trasferimento se la tecnica è marcata non acquistabile/insegnabile.',
    )
    pagabile_con_deposito = models.BooleanField(
        default=False,
        verbose_name='Pagabile con crediti di deposito',
        help_text=(
            'Se attivo (e modulo conto deposito ON), acquisti di questa categoria '
            'possono usare il conto deposito / crediti di investimento (prezzo con fattore).'
        ),
    )
    ordine = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = 'Regola transazione (categoria)'
        verbose_name_plural = 'Regole transazione (categorie)'
        ordering = ['campagna', 'ordine', 'codice']
        constraints = [
            models.UniqueConstraint(fields=['campagna', 'codice'], name='uniq_regola_tx_campagna_codice'),
        ]

    def __str__(self):
        return f"{self.campagna} · {self.nome}"


class Gruppo(SyncableModel, models.Model):
    nome = models.CharField(max_length=100, unique=True)
    membri = models.ManyToManyField('Personaggio', related_name="gruppi_appartenenza", blank=True)
    carriera = models.OneToOneField(
        "Carriera",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="chat_gruppo",
        help_text="Se valorizzata, la chat di gruppo è quella permanente della Korp o del Dipartimento.",
    )
    chat_permanente = models.BooleanField(
        default=False,
        help_text="Chat di Korp o Dipartimento: visibile a tutti i membri attivi, con storico condiviso.",
    )

    def __str__(self):
        return self.nome
    
class Messaggio(SyncableModel, models.Model):
    TIPO_BROADCAST='BROAD' 
    TIPO_GRUPPO='GROUP' 
    TIPO_INDIVIDUALE='INDV'
    TIPO_STAFF='STAFF'
    TIPO_CHOICES=[(TIPO_BROADCAST,'Broadcast'),(TIPO_GRUPPO,'Gruppo'),(TIPO_INDIVIDUALE,'Individuale'),(TIPO_STAFF,'Staff')]
    mittente = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="messaggi_inviati")
    mittente_personaggio = models.ForeignKey('Personaggio', on_delete=models.SET_NULL, null=True, blank=True, related_name="messaggi_inviati_pg")
    tipo_messaggio = models.CharField(max_length=5, choices=TIPO_CHOICES, default=TIPO_BROADCAST)
    destinatario_personaggio = models.ForeignKey('Personaggio', on_delete=models.SET_NULL, null=True, blank=True, related_name="messaggi_ricevuti_individuali")
    destinatario_gruppo = models.ForeignKey(Gruppo, on_delete=models.SET_NULL, null=True, blank=True, related_name="messaggi_ricevuti_gruppo")
    titolo = models.CharField(max_length=150); testo = models.TextField(); data_invio = models.DateTimeField(default=timezone.now); salva_in_cronologia = models.BooleanField(default=True)
    crediti_allegati = models.IntegerField(default=0)
    conto_crediti_allegati = models.CharField(
        max_length=16,
        choices=CreditoMovimento.CONTO_CHOICES,
        default=CreditoMovimento.CONTO_CORRENTE,
        blank=True,
        help_text="Legacy: conto unico di crediti_allegati. Preferire i campi split corrente/deposito.",
    )
    crediti_corrente_allegati = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        help_text="Crediti correnti allegati (restano correnti per il destinatario).",
    )
    crediti_deposito_allegati = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        help_text="Crediti di deposito allegati (restano deposito per il destinatario).",
    )
    oggetti_allegati_snapshot = models.JSONField(default=list, blank=True)
    is_staff_message = models.BooleanField(default=False)
    mostra_proprietario_giocatore = models.BooleanField(
        default=True,
        help_text="Se attivo, il destinatario vede anche l'identità del giocatore proprietario del personaggio mittente.",
    )
    letto_staff = models.BooleanField(default=False)  # Per messaggi staff
    cancellato_staff = models.BooleanField(default=False)  # Per messaggi staff
    in_risposta_a = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='risposte')  # Thread conversazione
    campagna = models.ForeignKey("Campagna", on_delete=models.PROTECT, related_name="messaggi", default=get_default_campagna_id, db_index=True)
    
    class Meta: 
        ordering=['-data_invio']
    
class LetturaMessaggio(SyncableModel, models.Model):
    messaggio = models.ForeignKey(Messaggio, on_delete=models.CASCADE, related_name="stati_lettura")
    personaggio = models.ForeignKey('Personaggio', on_delete=models.CASCADE, related_name="messaggi_stati")
    letto = models.BooleanField(default=False)
    data_lettura = models.DateTimeField(null=True, blank=True)
    cancellato = models.BooleanField(default=False)
    class Meta: unique_together = ('messaggio', 'personaggio'); verbose_name = "Stato Lettura Messaggio"; verbose_name_plural = "Stati Lettura Messaggi"
    def __str__(self): return f"{self.personaggio.nome} - {self.messaggio.titolo}"


class MessaggioModelloStaff(SyncableModel, models.Model):
    """Testo precompilato per invii staff (broadcast, evento, pool)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    campagna = models.ForeignKey(
        "Campagna",
        on_delete=models.CASCADE,
        related_name="modelli_messaggio_staff",
        default=get_default_campagna_id,
    )
    nome = models.CharField(max_length=120)
    titolo = models.CharField(max_length=150, blank=True, default="")
    testo = models.TextField(blank=True, default="")
    creato_da = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="modelli_messaggio_staff",
    )

    class Meta:
        ordering = ["nome"]
        verbose_name = "Modello messaggio staff"
        verbose_name_plural = "Modelli messaggio staff"

    def __str__(self):
        return self.nome


class PersonaggioPool(SyncableModel, models.Model):
    """Pool nominato di personaggi per sorteggi staff, con pesi e messaggio."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    campagna = models.ForeignKey(
        "Campagna",
        on_delete=models.CASCADE,
        related_name="pool_personaggi",
        default=get_default_campagna_id,
    )
    nome = models.CharField(max_length=120)
    escludi_png = models.BooleanField(
        default=False,
        help_text="Se attivo, l'elenco di selezione nasconde i personaggi non giocanti.",
    )
    sorteggio_min = models.PositiveIntegerField(
        default=1,
        help_text="Numero minimo di personaggi da estrarre (estremo incluso).",
    )
    sorteggio_max = models.PositiveIntegerField(
        default=1,
        help_text="Numero massimo di personaggi da estrarre. Se uguale al minimo, estrazione fissa.",
    )
    fattore_peso = models.DecimalField(
        max_digits=8,
        decimal_places=4,
        default=Decimal("0.8000"),
        help_text=(
            "Peso = fattore ^ sorteggi_pregressi. Default 0.8 (meno chance se già estratti). "
            "1 = probabilità costante. >1 = più chance dopo ogni estrazione."
        ),
    )
    messaggio_titolo = models.CharField(max_length=150, blank=True, default="")
    messaggio_testo = models.TextField(
        blank=True,
        default="",
        help_text="Rich text con placeholder {{nome_personaggio}}, {{nome_giocatore}}, {{nome_evento}}, …",
    )
    invio_prioritario = models.BooleanField(
        default=False,
        help_text="Oltre all'inbox, overlay a schermo intero fino a «Ho letto e compreso» + allarme.",
    )
    max_sorteggi_giorno = models.PositiveIntegerField(
        default=0,
        help_text=(
            "Tetto di attivazioni giornaliere dei personaggi (giorno locale). "
            "I sorteggi staff sono liberi e non entrano in questo conteggio. "
            "0 = nessuna attivazione giocatore (la tab può comparire, il pulsante resta disattivo)."
        ),
    )
    statistica = models.ForeignKey(
        "Statistica",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pool_personaggi",
        help_text=(
            "Se valorizzata e il PG ha quella statistica > 0, in area personaggio compare "
            "una tab con il nome del pool."
        ),
    )

    class Meta:
        ordering = ["nome"]
        verbose_name = "Pool personaggi (sorteggio)"
        verbose_name_plural = "Pool personaggi (sorteggio)"

    def __str__(self):
        return self.nome

    def clean(self):
        super().clean()
        if self.sorteggio_min < 1:
            raise ValidationError({"sorteggio_min": "Il minimo deve essere almeno 1."})
        if self.sorteggio_max < self.sorteggio_min:
            raise ValidationError({"sorteggio_max": "Il massimo non può essere inferiore al minimo."})


class PersonaggioPoolMembro(SyncableModel, models.Model):
    """Flag di attivazione: i PG nuovi restano implicitamente disattivi (nessuna riga)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    pool = models.ForeignKey(PersonaggioPool, on_delete=models.CASCADE, related_name="membri")
    personaggio = models.ForeignKey(
        "Personaggio",
        on_delete=models.CASCADE,
        related_name="pool_sorteggio_membri",
    )
    attivo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Membro pool personaggi"
        verbose_name_plural = "Membri pool personaggi"
        constraints = [
            models.UniqueConstraint(fields=["pool", "personaggio"], name="uniq_pool_pg_membro"),
        ]

    def __str__(self):
        stato = "attivo" if self.attivo else "disattivo"
        return f"{self.pool.nome} · {self.personaggio_id} ({stato})"


class PersonaggioPoolSorteggio(SyncableModel, models.Model):
    """Un'estrazione (batch) da un pool."""

    ORIGINE_STAFF = "STAFF"
    ORIGINE_GIOCATORE = "GIOCATORE"
    ORIGINE_CHOICES = (
        (ORIGINE_STAFF, "Staff"),
        (ORIGINE_GIOCATORE, "Giocatore"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    pool = models.ForeignKey(PersonaggioPool, on_delete=models.CASCADE, related_name="sorteggi")
    campagna = models.ForeignKey(
        "Campagna",
        on_delete=models.CASCADE,
        related_name="sorteggi_pool_personaggi",
        default=get_default_campagna_id,
    )
    origine = models.CharField(
        max_length=12,
        choices=ORIGINE_CHOICES,
        default=ORIGINE_STAFF,
        db_index=True,
    )
    avviato_da_personaggio = models.ForeignKey(
        "Personaggio",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sorteggi_pool_avviati",
        help_text="Personaggio che ha lanciato l'attivazione (solo origine giocatore).",
    )
    creato_da = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sorteggi_pool_personaggi",
    )
    evento = models.ForeignKey(
        "gestione_plot.Evento",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sorteggi_pool_personaggi",
    )
    n_min = models.PositiveIntegerField(default=1)
    n_max = models.PositiveIntegerField(default=1)
    n_estratti = models.PositiveIntegerField(default=0)
    fattore_usato = models.DecimalField(max_digits=8, decimal_places=4, default=Decimal("0.8000"))
    prioritario = models.BooleanField(default=False)
    messaggio_titolo_snapshot = models.CharField(max_length=150, blank=True, default="")
    messaggio_testo_snapshot = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Sorteggio pool personaggi"
        verbose_name_plural = "Sorteggi pool personaggi"

    def __str__(self):
        return f"{self.pool_id} · {self.created_at:%Y-%m-%d %H:%M}"


class PersonaggioPoolSorteggioEsito(SyncableModel, models.Model):
    """Singolo personaggio estratto, con peso, messaggio e eventuale conferma lettura."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    sorteggio = models.ForeignKey(
        PersonaggioPoolSorteggio,
        on_delete=models.CASCADE,
        related_name="esiti",
    )
    pool = models.ForeignKey(
        PersonaggioPool,
        on_delete=models.CASCADE,
        related_name="esiti",
    )
    personaggio = models.ForeignKey(
        "Personaggio",
        on_delete=models.CASCADE,
        related_name="sorteggi_pool_esiti",
    )
    peso = models.DecimalField(max_digits=14, decimal_places=6, default=Decimal("1"))
    sorteggi_pregressi = models.PositiveIntegerField(default=0)
    messaggio = models.ForeignKey(
        Messaggio,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="esiti_sorteggio_pool",
    )
    ack_richiesto = models.BooleanField(default=False)
    confermato_at = models.DateTimeField(null=True, blank=True)
    confermato_user_agent = models.CharField(max_length=256, blank=True, default="")
    confermato_ip = models.GenericIPAddressField(null=True, blank=True)
    confermato_dispositivo = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Esito sorteggio pool"
        verbose_name_plural = "Esiti sorteggio pool"
        indexes = [
            models.Index(fields=["pool", "personaggio"], name="poolpg_esito_pg_idx"),
            models.Index(fields=["ack_richiesto", "confermato_at"], name="poolpg_ack_conf_idx"),
        ]

    def __str__(self):
        return f"{self.pool_id} → {self.personaggio_id}"


class ChiamataVocale(models.Model):
    """
    Sessione vocale live (WebRTC). Resta locale al nodo: non è nel registry
    di edge-sync (una chiamata sul Pi non ha senso sul master).
    """

    STATO_RINGING = "ringing"
    STATO_IN_CORSO = "in_corso"
    STATO_RIFIUTATA = "rifiutata"
    STATO_TERMINATA = "terminata"
    STATO_PERSA = "persa"
    STATO_CHOICES = (
        (STATO_RINGING, "In squillo"),
        (STATO_IN_CORSO, "In corso"),
        (STATO_RIFIUTATA, "Rifiutata"),
        (STATO_TERMINATA, "Terminata"),
        (STATO_PERSA, "Persa"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    chiamante = models.ForeignKey(
        "Personaggio",
        on_delete=models.CASCADE,
        related_name="chiamate_uscenti",
    )
    chiamato = models.ForeignKey(
        "Personaggio",
        on_delete=models.CASCADE,
        related_name="chiamate_entranti",
        null=True,
        blank=True,
    )
    verso_staff = models.BooleanField(default=False)
    campagna = models.ForeignKey(
        "Campagna",
        on_delete=models.CASCADE,
        related_name="chiamate_vocali",
    )
    stato = models.CharField(max_length=12, choices=STATO_CHOICES, default=STATO_RINGING, db_index=True)
    accettata_da = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="chiamate_vocali_accettate",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Chiamata vocale"
        verbose_name_plural = "Chiamate vocali"
        indexes = [
            models.Index(fields=["stato", "created_at"]),
        ]

    def __str__(self):
        dest = "Staff" if self.verso_staff else (self.chiamato.nome if self.chiamato_id else "?")
        return f"{self.chiamante} → {dest} ({self.stato})"


class AuthUserSyncState(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="sync_state")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Sync State Utente"
        verbose_name_plural = "Sync State Utenti"


class AuthGroupSyncState(models.Model):
    group = models.OneToOneField(Group, on_delete=models.CASCADE, related_name="sync_state")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Sync State Gruppo"
        verbose_name_plural = "Sync State Gruppi"


class SyncTombstone(models.Model):
    """
    Cancellazione logica a livello di sync: propaga delete tra Master e mirror/edge.
    Non sostituisce il soft-delete sui singoli modelli; traccia solo sync_id eliminati.
    """

    model_label = models.CharField(max_length=120, db_index=True)
    sync_id = models.UUIDField(db_index=True)
    deleted_at = models.DateTimeField(db_index=True)

    class Meta:
        verbose_name = "Tombstone sync"
        verbose_name_plural = "Tombstone sync"
        constraints = [
            models.UniqueConstraint(
                fields=["model_label", "sync_id"],
                name="personaggi_synctombstone_model_sync_id_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["deleted_at"], name="personaggi_synctomb_del_at_idx"),
        ]

    def __str__(self):
        return f"{self.model_label} {self.sync_id} @ {self.deleted_at}"


@receiver(post_save, sender=User)
def touch_user_sync_state(sender, instance, **kwargs):
    AuthUserSyncState.objects.update_or_create(user=instance, defaults={})


@receiver(post_save, sender=Group)
def touch_group_sync_state(sender, instance, **kwargs):
    AuthGroupSyncState.objects.update_or_create(group=instance, defaults={})


class UserSocialPreference(SyncableModel, models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="social_preference")
    preferred_personaggio = models.ForeignKey(
        "Personaggio",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="preferred_by_users",
    )

    class Meta:
        verbose_name = "Preferenza Social Utente"
        verbose_name_plural = "Preferenze Social Utenti"

    def __str__(self):
        if self.preferred_personaggio:
            return f"{self.user.username} -> {self.preferred_personaggio.nome}"
        return f"{self.user.username} -> Nessun preferito"


WATCH_TRANSPORT_WIFI = "WIFI"
WATCH_TRANSPORT_BT_BRIDGE = "BT_BRIDGE"
WATCH_TRANSPORT_CHOICES = [
    (WATCH_TRANSPORT_WIFI, "Wi-Fi diretto"),
    (WATCH_TRANSPORT_BT_BRIDGE, "Bluetooth bridge"),
]


class WatchPairingCode(SyncableModel, models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campagna = models.ForeignKey("Campagna", on_delete=models.PROTECT, related_name="watch_pairing_codes", default=get_default_campagna_id, db_index=True)
    device_id = models.CharField(max_length=96, db_index=True)
    code_hash = models.CharField(max_length=128, db_index=True)
    expires_at = models.DateTimeField(db_index=True)
    used_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Watch Pairing Code"
        verbose_name_plural = "Watch Pairing Codes"
        indexes = [
            models.Index(fields=["device_id", "expires_at"]),
            models.Index(fields=["campagna", "used_at"]),
        ]


class WatchDeviceBinding(SyncableModel, models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campagna = models.ForeignKey("Campagna", on_delete=models.PROTECT, related_name="watch_bindings", default=get_default_campagna_id, db_index=True)
    personaggio = models.ForeignKey("Personaggio", on_delete=models.CASCADE, related_name="watch_bindings", db_index=True)
    device_id = models.CharField(max_length=96, db_index=True)
    pair_token = models.CharField(max_length=96, unique=True, db_index=True)
    firmware_version = models.CharField(max_length=64, blank=True, default="")
    transport_mode = models.CharField(max_length=16, choices=WATCH_TRANSPORT_CHOICES, default=WATCH_TRANSPORT_WIFI)
    is_active = models.BooleanField(default=True, db_index=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Watch Device Binding"
        verbose_name_plural = "Watch Device Bindings"
        indexes = [
            models.Index(fields=["personaggio", "is_active"]),
            models.Index(fields=["device_id", "is_active"]),
            models.Index(fields=["campagna", "is_active"]),
        ]


class WatchDeviceEventLog(SyncableModel, models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    binding = models.ForeignKey("WatchDeviceBinding", on_delete=models.CASCADE, related_name="event_logs")
    personaggio = models.ForeignKey("Personaggio", on_delete=models.CASCADE, related_name="watch_event_logs", db_index=True)
    client_event_id = models.CharField(max_length=80, db_index=True)
    stat_sigla = models.CharField(max_length=16, blank=True, default="")
    delta = models.SmallIntegerField(default=0)
    applied = models.BooleanField(default=False, db_index=True)
    server_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Watch Device Event Log"
        verbose_name_plural = "Watch Device Event Logs"
        unique_together = [("binding", "client_event_id")]
        indexes = [
            models.Index(fields=["personaggio", "created_at"]),
            models.Index(fields=["binding", "applied"]),
        ]


class ArcanaSSOIdentity(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="arcana_sso_identities")
    provider_sub = models.CharField(max_length=128, unique=True, db_index=True)
    email_snapshot = models.EmailField(blank=True, default="")
    username_snapshot = models.CharField(max_length=150, blank=True, default="")
    ad_profile_json = models.JSONField(default=dict, blank=True)
    # Non usare User.has_usable_password(): un account può avere password legacy pre-SSO o altro collegamento email.
    local_password_configured = models.BooleanField(
        default=False,
        help_text="Impostata a True solo dopo POST /api/auth/arcana/set-local-password/.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Identita Arcana SSO"
        verbose_name_plural = "Identita Arcana SSO"

    def __str__(self):
        return f"{self.provider_sub} -> {self.user.username}"

class AbilitaPluginModel(SyncableModel, CMSPlugin):
    abilita = models.ForeignKey(Abilita, on_delete=models.CASCADE)
    def __str__(self): return self.abilita.nome
class OggettoPluginModel(SyncableModel, CMSPlugin):
    oggetto = models.ForeignKey(Oggetto, on_delete=models.CASCADE)
    def __str__(self): return self.oggetto.nome
class AttivataPluginModel(SyncableModel, CMSPlugin):
    attivata = models.ForeignKey(Attivata, on_delete=models.CASCADE)
    def __str__(self): return self.attivata.nome
class InfusionePluginModel(SyncableModel, CMSPlugin):
    infusione = models.ForeignKey(Infusione, on_delete=models.CASCADE)
    def __str__(self): return self.infusione.nome
class TessituraPluginModel(SyncableModel, CMSPlugin):
    tessitura = models.ForeignKey(Tessitura, on_delete=models.CASCADE)
    def __str__(self): return self.tessitura.nome
class TabellaPluginModel(SyncableModel, CMSPlugin):
    tabella = models.ForeignKey(Tabella, on_delete=models.CASCADE)
    def __str__(self): return self.tabella.nome
class TierPluginModel(SyncableModel, CMSPlugin):
    tier = models.ForeignKey(Tier, on_delete=models.CASCADE, related_name='cms_kor_tier_plugin')
    def __str__(self): return self.tier.nome
    
class CerimonialePluginModel(SyncableModel, CMSPlugin):
    cerimoniale = models.ForeignKey(Cerimoniale, on_delete=models.CASCADE)
    def __str__(self): return self.cerimoniale.nome
    
class PropostaTecnica(SyncableModel, models.Model):
    personaggio = models.ForeignKey(Personaggio, on_delete=models.CASCADE, related_name='proposte_tecniche')
    tipo = models.CharField(max_length=3, choices=TIPO_PROPOSTA_CHOICES)
    stato = models.CharField(max_length=15, choices=STATO_PROPOSTA_CHOICES, default=STATO_PROPOSTA_BOZZA)
    nome = models.CharField(max_length=100)
    descrizione = models.TextField("Ragionamento/Descrizione")
    aura = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo': AURA}, related_name='proposte_aura')
    aura_infusione = models.ForeignKey(Punteggio, on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'tipo': AURA}, related_name='proposte_infusione')
    caratteristiche = models.ManyToManyField(Punteggio, through='PropostaTecnicaCaratteristica', related_name='proposte_in_cui_usato', limit_choices_to={'tipo': CARATTERISTICA})
    costo_invio_pagato = models.IntegerField(default=0, help_text="Crediti spesi per l'invio")
    data_creazione = models.DateTimeField(auto_now_add=True)
    data_invio = models.DateTimeField(null=True, blank=True)
    note_staff = models.TextField(blank=True, null=True)
    slot_corpo_permessi = models.CharField(
        max_length=50, 
        blank=True, null=True, 
        help_text="Lista slot separati da virgola (es. HD1,TR1)"
    )
    
    tipo_risultato_atteso = models.CharField(
        max_length=3, 
        choices=SCELTA_RISULTATO_CHOICES, 
        default=SCELTA_RISULTATO_POTENZIAMENTO,
        verbose_name="Tipo Oggetto Finale",
        null=True, blank=True,
    )
    
    # --- NUOVI CAMPI PER CERIMONIALI ---
    prerequisiti = models.TextField("Prerequisiti (Cerimoniale)", blank=True, null=True)
    svolgimento = models.TextField("Svolgimento (Cerimoniale)", blank=True, null=True)
    effetto = models.TextField("Effetto (Cerimoniale)", blank=True, null=True)
    livello_proposto = models.IntegerField(default=1, verbose_name="Livello Scelto")
    mattoni_generici = models.PositiveIntegerField(
        default=0,
        verbose_name="Mattoni generici",
        help_text="Solo cerimoniali: mattoni obbligatori non specifici d'aura, sommati ai componenti.",
    )
    # -----------------------------------

    spiegazione_teorie = models.TextField(
        "Spiegazione teorie coinvolte (in game)",
        blank=True,
        null=True,
        help_text="Contesto narrativo delle teorie di gioco alla base della proposta.",
    )
    permetti_vendita = models.BooleanField(
        default=True,
        verbose_name="Permetti la vendita",
        help_text="Se disattivato, la tecnica creata non sarà disponibile in Accademia.",
    )
    bozza_staff = models.JSONField(
        null=True,
        blank=True,
        verbose_name="Bozza staff",
        help_text=(
            "Payload dell'editor staff appeso alla proposta. Non è una tecnica: "
            "finché resta qui non è acquistabile e non compare in scheda."
        ),
    )
    bozza_staff_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Bozza staff aggiornata il",
    )
    
    class Meta: 
        ordering = ['-data_creazione']
        verbose_name = "Proposta Tecnica"
        verbose_name_plural = "Proposte Tecniche"
    
    def __str__(self): 
        return f"{self.get_tipo_display()} - {self.nome} ({self.personaggio.nome})"
    
    def totale_mattoni_specifici(self) -> int:
        return self.componenti.aggregate(tot=models.Sum('valore'))['tot'] or 0

    def totale_mattoni_minimi(self) -> int:
        if self.tipo == TIPO_PROPOSTA_CERIMONIALE:
            return self.totale_mattoni_specifici() + int(self.mattoni_generici or 0)
        return self.totale_mattoni_specifici()

    def totale_mattoni(self) -> int:
        return self.totale_mattoni_minimi()

    @property
    def livello_suggerito(self):
        if self.tipo != TIPO_PROPOSTA_CERIMONIALE:
            return self.totale_mattoni_specifici()
        return livello_suggerito_cerimoniale(self.totale_mattoni_minimi())

    @property
    def livello(self): 
        if self.tipo == TIPO_PROPOSTA_CERIMONIALE:
            return self.livello_proposto
        return self.totale_mattoni_specifici()

class PropostaTecnicaCaratteristica(SyncableModel, models.Model):
    proposta = models.ForeignKey(PropostaTecnica, on_delete=models.CASCADE, related_name='componenti')
    caratteristica = models.ForeignKey(Punteggio, on_delete=models.CASCADE, limit_choices_to={'tipo': CARATTERISTICA})
    valore = models.IntegerField(default=1)

    class Meta: 
        ordering = ['caratteristica__nome']
        unique_together = ('proposta', 'caratteristica')

class PropostaTecnicaMattone(SyncableModel, models.Model):
    # LEGACY: Mantenuto per evitare errori di importazione se ci sono riferimenti, ma non usato
    proposta = models.ForeignKey(PropostaTecnica, on_delete=models.CASCADE)
    mattone = models.ForeignKey(Mattone, on_delete=models.CASCADE)
    ordine = models.IntegerField(default=0)


ORIGINE_NOTA_INVIO = "INVIO"
ORIGINE_NOTA_STAFF = "STAFF"
ORIGINE_NOTA_PROPOSTA_CHOICES = (
    (ORIGINE_NOTA_INVIO, "Invio giocatore"),
    (ORIGINE_NOTA_STAFF, "Nota master"),
)
TESTO_NOTA_INVIO_PROPOSTA = "Inviata per approvazione"


class PropostaTecnicaNota(SyncableModel, models.Model):
    """Nota datata su una proposta tecnica. Il campo di scrittura non conserva il testo."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    proposta = models.ForeignKey(
        PropostaTecnica,
        on_delete=models.CASCADE,
        related_name="note_log",
    )
    testo = models.TextField()
    origine = models.CharField(
        max_length=8,
        choices=ORIGINE_NOTA_PROPOSTA_CHOICES,
        default=ORIGINE_NOTA_STAFF,
    )
    creata_il = models.DateTimeField(default=timezone.now, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creata_il", "created_at"]
        verbose_name = "Nota proposta tecnica"
        verbose_name_plural = "Note proposte tecniche"

    def __str__(self):
        return f"{self.get_origine_display()} {self.creata_il:%d/%m/%Y %H:%M}" 

class ForgiaturaInCorso(SyncableModel, models.Model):
    personaggio = models.ForeignKey(Personaggio, on_delete=models.CASCADE, related_name='forgiature_attive')
    infusione = models.ForeignKey(Infusione, on_delete=models.CASCADE)
    data_inizio = models.DateTimeField(default=timezone.now)
    data_fine_prevista = models.DateTimeField()
    slot_target = models.CharField(max_length=4, blank=True, null=True) 
    completata = models.BooleanField(default=False)
    
    # NUOVO: Se presente, l'oggetto creato andrà a questo personaggio (es. Committente)
    destinatario_finale = models.ForeignKey(
        Personaggio, 
        on_delete=models.SET_NULL, 
        null=True, blank=True, 
        related_name='forgiature_in_arrivo',
        verbose_name="Destinatario Finale (se conto terzi)"
    )

    class Meta:
        ordering = ['data_fine_prevista']
        verbose_name = "Forgiatura in Corso"
        verbose_name_plural = "Forgiature in Corso"

    @property
    def is_pronta(self):
        return timezone.now() >= self.data_fine_prevista


# --- TIPI OPERAZIONE ---
TIPO_OPERAZIONE_INSTALLAZIONE = 'INST'
TIPO_OPERAZIONE_RIMOZIONE = 'RIMO'
TIPO_OPERAZIONE_FORGIATURA = 'FORG'
TIPO_OPERAZIONE_INNESTO = 'GRAF' # Graft/Innesto

TIPO_OPERAZIONE_CHOICES = [
    (TIPO_OPERAZIONE_INSTALLAZIONE, 'Installazione Mod/Materia'),
    (TIPO_OPERAZIONE_RIMOZIONE, 'Rimozione'),
    (TIPO_OPERAZIONE_FORGIATURA, 'Forgiatura Conto Terzi'),
    (TIPO_OPERAZIONE_INNESTO, 'Operazione Chirurgica (Innesto/Mutazione)'),
]

# --- STATI RICHIESTA ---
STATO_RICHIESTA_PENDENTE = 'PEND'
STATO_RICHIESTA_COMPLETATA = 'COMP'
STATO_RICHIESTA_RIFIUTATA = 'RIFI'

STATO_RICHIESTA_CHOICES = [
    (STATO_RICHIESTA_PENDENTE, 'In Attesa'),
    (STATO_RICHIESTA_COMPLETATA, 'Completata'),
    (STATO_RICHIESTA_RIFIUTATA, 'Rifiutata'),
]

class RichiestaAssemblaggio(SyncableModel, models.Model):
    committente = models.ForeignKey(Personaggio, on_delete=models.CASCADE, related_name='richieste_assemblaggio_inviate')
    artigiano = models.ForeignKey(Personaggio, on_delete=models.CASCADE, related_name='richieste_assemblaggio_ricevute')
    
    # Opzionali per supportare la forgiatura (dove non c'è ancora l'oggetto fisico)
    oggetto_host = models.ForeignKey('Oggetto', on_delete=models.CASCADE, related_name='richieste_host', null=True, blank=True)
    componente = models.ForeignKey('Oggetto', on_delete=models.CASCADE, related_name='richieste_componente', null=True, blank=True)
    
    # NUOVO: L'infusione da forgiare
    infusione = models.ForeignKey('Infusione', on_delete=models.CASCADE, related_name='richieste_forgiatura', null=True, blank=True)
    
    # Per l'installazione di Innesti, colleghiamo la richiesta a una forgiatura esistente
    # (L'oggetto non esiste ancora fisicamente, è nel limbo della forgia)
    forgiatura_target = models.ForeignKey('ForgiaturaInCorso', on_delete=models.SET_NULL, null=True, blank=True, related_name='richieste_installazione')
    
    # Slot dove montare l'innesto
    slot_destinazione = models.CharField(max_length=3, choices=SLOT_CORPO_CHOICES, blank=True, null=True)
    
    tipo_operazione = models.CharField(
        max_length=4, 
        choices=TIPO_OPERAZIONE_CHOICES, 
        default=TIPO_OPERAZIONE_INSTALLAZIONE,
        verbose_name="Tipo Operazione"
    )
    
    offerta_crediti = models.IntegerField(default=0, verbose_name="Offerta pagamento")
    data_creazione = models.DateTimeField(auto_now_add=True)
    stato = models.CharField(max_length=4, choices=STATO_RICHIESTA_CHOICES, default=STATO_RICHIESTA_PENDENTE)
    
    class Meta:
        ordering = ['-data_creazione']
        verbose_name = "Richiesta Lavoro"
        verbose_name_plural = "Richieste Lavoro"

    def clean(self):
        if self.committente == self.artigiano:
            raise ValidationError("Non puoi inviare una richiesta a te stesso.")
            
        if self.tipo_operazione == TIPO_OPERAZIONE_FORGIATURA and not self.infusione:
            raise ValidationError("Per la forgiatura è obbligatorio specificare l'infusione.")
            
        if self.tipo_operazione not in (TIPO_OPERAZIONE_FORGIATURA, TIPO_OPERAZIONE_INNESTO) and (not self.oggetto_host or not self.componente):
             raise ValidationError("Installazione e Rimozione richiedono Host e Componente.")
    
    def __str__(self):
        return f"{self.get_tipo_operazione_display()} - {self.committente} -> {self.artigiano}"
    
    
from django.db import models

class Dichiarazione(SyncableModel, models.Model):
    # Definizione delle scelte per il tipo
    TIPO_CHOICES = [
        ('DAN_NRM', 'Danno - Normale'),
        ('DAN_ELM', 'Danno - Elementale'),
        ('DAN_SUF', 'Danno - Suffissi'),
        ('EFF_DUR', 'Effetto - Durata'),
        ('EFF_IST', 'Effetto - Istantaneo'),
        ('SUF_RNG', 'Suffisso - Rango'),
        ('AFF_EFF', 'Affisso - Efficacia'),
        ('SUF_TRG', 'Suffisso - Bersaglio'),
        ('PRE_MOL', 'Prefisso - Moltiplicativo'),
        ('PRM_CAP', 'Premessa - Capacità'),
        ('PRM_SRC', 'Premessa - Sorgente'),
        ('PRM_LVL', 'Premessa - Livello'),
        ('PRM_TIP', 'Premessa - Tipologia'),
        ('PRE_FRM', 'Prefisso - Forma'),
        ('EFF_SPC', 'Effetto - Speciale'),
        ('GLOS', 'Glossario'),
    ]
    nome = models.CharField(max_length=100, unique=True, verbose_name="Nome Dichiarazione")
    # Campi del modello
    tipo = models.CharField(
        max_length=7, 
        choices=TIPO_CHOICES, 
        db_index=True, # Indicizzato per velocizzare il filtro per tipo
        verbose_name="Tipologia Dichiarazione"
    )
    
    dichiarazione = models.CharField(
        max_length=100, 
        verbose_name="Dichiarazione / Termine", 
        unique=True # Evita duplicati dello stesso termine
    )

    descrizione = models.TextField(
        verbose_name="Descrizione della dichiarazione"
    )

    class Meta:
        verbose_name = "Dichiarazione / Glossario"
        verbose_name_plural = "Dichiarazioni e Glossario"
        ordering = ['tipo', 'nome']

    def __str__(self):
        return f"[{self.get_tipo_display()}] {self.nome}"


# ============================================================================
# EFFETTI CASUALI E CONSUMABILI
# ============================================================================

TIPO_EFFETTO_OGGETTO = 'OGG'
TIPO_EFFETTO_TESSITURA = 'TES'
TIPO_EFFETTO_CHOICES = [
    (TIPO_EFFETTO_OGGETTO, 'Oggetto'),
    (TIPO_EFFETTO_TESSITURA, 'Tessitura'),
]


class TipologiaEffetto(SyncableModel, models.Model):
    """
    Tipologia di effetto casuale: può generare un oggetto (da inserire in inventario)
    o una tessitura (da inserire come consumabile).
    """
    nome = models.CharField(max_length=100)
    tipo = models.CharField(max_length=3, choices=TIPO_EFFETTO_CHOICES)
    aura_collegata = models.ForeignKey(
        Punteggio, on_delete=models.SET_NULL, null=True, blank=True,
        limit_choices_to={'tipo': AURA}, related_name='tipologie_effetto_aura',
        verbose_name="Aura collegata (solo per tipo Oggetto)"
    )

    class Meta:
        verbose_name = "Tipologia Effetto Casuale"
        verbose_name_plural = "Tipologie Effetto Casuale"
        ordering = ['nome']

    def __str__(self):
        return f"{self.nome} ({self.get_tipo_display()})"


class EffettoCasuale(SyncableModel, models.Model):
    """
    Singolo effetto casuale con nome, descrizione, formula.
    Se la tipologia è tessitura, la formula è obbligatoria.
    """
    tipologia = models.ForeignKey(TipologiaEffetto, on_delete=models.CASCADE, related_name='effetti')
    elemento_principale = models.ForeignKey(
        Mattone, on_delete=models.SET_NULL, null=True, blank=True,
        limit_choices_to=Q(aura__nome__icontains='magica') | Q(aura__sigla__iexact='mag'),
        related_name='effetti_casuali_elemento',
        verbose_name="Elemento principale (Mattoni con aura Magica)"
    )
    nome = models.CharField(max_length=200)
    descrizione = models.TextField(help_text="Usa {parametro} per le statistiche. Inclusi: {aura} (aura tipo), {elemento} (elemento)")
    formula = models.TextField(
        blank=True,
        null=True,
        default=DEFAULT_WEAVE_FORMULA_TEMPLATE,
        help_text="Stesso formato della descrizione. Obbligatorio se tipologia=Tessitura.",
    )

    class Meta:
        verbose_name = "Effetto Casuale"
        verbose_name_plural = "Effetti Casuali"
        ordering = ['tipologia', 'nome']

    def __str__(self):
        return f"{self.nome} ({self.tipologia})"

    def clean(self):
        if self.tipologia and self.tipologia.tipo == TIPO_EFFETTO_TESSITURA:
            if not self.formula or not self.formula.strip():
                raise ValidationError({'formula': 'La formula è obbligatoria per effetti di tipologia Tessitura.'})


class ConsumabilePersonaggio(SyncableModel, models.Model):
    """
    Consumabile assegnato a un personaggio (es. da effetto casuale tessitura).
    Ha utilizzi residui e data di scadenza. Occupa 1 slot COG se il personaggio ha almeno un consumabile.
    Se creato da tessitura (Alchimia), tessitura è valorizzato per formattazione come la tessitura (statistiche, bonus).
    """
    personaggio = models.ForeignKey(Personaggio, on_delete=models.CASCADE, related_name='consumabili')
    effetto_casuale = models.ForeignKey(
        EffettoCasuale, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='consumabili_personaggio'
    )
    tessitura = models.ForeignKey(
        Tessitura, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='consumabili_da_tessitura',
        help_text="Se il consumabile è stato creato da una tessitura (Alchimia), per formattazione corretta con statistiche."
    )
    nome = models.CharField(max_length=200)
    descrizione = models.TextField()
    formula = models.TextField(blank=True, null=True, default=DEFAULT_WEAVE_FORMULA_TEMPLATE)
    utilizzi_rimanenti = models.PositiveIntegerField(default=1)
    data_scadenza = models.DateField()
    data_creazione = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Consumabile Personaggio"
        verbose_name_plural = "Consumabili Personaggio"
        ordering = ['-data_creazione']

    def __str__(self):
        return f"{self.nome} x{self.utilizzi_rimanenti} ({self.personaggio.nome})"


class CreazioneConsumabileInCorso(SyncableModel, models.Model):
    """
    Timer di creazione consumabile da tessitura: al termine di data_fine_creazione
    il personaggio può completare e ottenere il consumabile nella tab Consumabili dell'inventario.
    """
    personaggio = models.ForeignKey(Personaggio, on_delete=models.CASCADE, related_name='creazioni_consumabili_in_corso')
    tessitura = models.ForeignKey(Tessitura, on_delete=models.CASCADE, related_name='creazioni_consumabili_in_corso')
    data_fine_creazione = models.DateTimeField()
    completata = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Creazione Consumabile In Corso"
        verbose_name_plural = "Creazioni Consumabili In Corso"
        ordering = ['data_fine_creazione']

    def __str__(self):
        return f"{self.tessitura.nome} → {self.personaggio.nome} (fine {self.data_fine_creazione})"


# ============================================================================
# NEGOZI MERCANTE (alternativi / corporativi)
# ============================================================================
from personaggi.negozio_mercante_models import (  # noqa: E402
    NegozioMercante,
    NegozioMercanteVoce,
    NegozioMercanteBundle,
    NegozioMercanteBundleRiga,
    NegozioMercanteStock,
    NegozioMercanteMovimento,
    NegozioMercantePrestito,
    NEGOZIO_TIPO_ALTERNATIVO,
    NEGOZIO_TIPO_CORPORATIVO,
    VOCE_OGGETTO_BASE,
    VOCE_OGGETTO,
    VOCE_ABILITA,
    VOCE_INFUSIONE,
    VOCE_TESSITURA,
    VOCE_CERIMONIALE,
    VOCE_CONSUMABILE,
    VOCE_SERIE,
    STOCK_DISPONIBILE,
    STOCK_VENDUTO,
    PRESTITO_ATTIVO,
    PRESTITO_RESTITUITO,
)


class NegozioMercantePortale(A_vista):
    """
    Elemento A_vista per QR/plot: la scansione risolve il NegozioMercante collegato.
    """

    negozio = models.OneToOneField(
        NegozioMercante,
        on_delete=models.CASCADE,
        related_name="portale_avista",
    )

    class Meta:
        verbose_name = "Portale negozio mercante"
        verbose_name_plural = "Portali negozi mercante"

    def __str__(self):
        return f"Negozio: {self.negozio.nome if self.negozio_id else self.nome}"


class BustinaCartePortale(A_vista):
    """Elemento A_vista per QR: scansione → acquisto bustina collegata."""

    bustina = models.OneToOneField(
        "BustinaCarte",
        on_delete=models.CASCADE,
        related_name="portale_avista",
    )

    class Meta:
        verbose_name = "Portale bustina carte"
        verbose_name_plural = "Portali bustine carte"

    def __str__(self):
        return f"Bustina: {self.bustina.nome if self.bustina_id else self.nome}"


class ScontroCartePortale(A_vista):
    """Elemento A_vista per QR lobby: scansione → unisciti allo scontro."""

    duello = models.OneToOneField(
        "DuelloCarte",
        on_delete=models.CASCADE,
        related_name="portale_avista",
    )

    class Meta:
        verbose_name = "Portale scontro carte"
        verbose_name_plural = "Portali scontri carte"

    def __str__(self):
        if self.duello_id:
            return f"Scontro: {self.duello.sfidante.nome}"
        return self.nome or "Scontro carte"


# ============================================================================
# SCOMMESSE IN-GAME
# ============================================================================
from personaggi.scommesse_models import (  # noqa: E402, F401
    SportScommesse,
    SquadraScommesse,
    ProgrammazioneTorneoScommesse,
    CalendarioScommesse,
    IncontroScommesse,
    CodiceScommessa,
    PuntataScommessa,
    SelezionePuntata,
    ConfigurazioneScommesse,
)

# ============================================================================
# CARTE COLLEZIONABILI — modificatori statistici
# ============================================================================


class CartaReliquiarioStatistica(CondizioneStatisticaMixin, SyncableModel, models.Model):
    """Modificatore statistica PG quando la carta è equipaggiata nel reliquiario."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    carta = models.ForeignKey(
        "CartaCollezionabile",
        on_delete=models.CASCADE,
        related_name="reliquiario_statistiche",
    )
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore = stat_modificatore_valore_field()
    tipo_modificatore = models.CharField(
        max_length=3,
        choices=MODIFICATORE_CHOICES,
        default=MODIFICATORE_ADDITIVO,
    )

    class Meta:
        verbose_name = "Statistica reliquiario carta"
        verbose_name_plural = "Statistiche reliquiario carta"
        unique_together = [("carta", "statistica")]

    def __str__(self):
        return f"{self.carta.nome}: {self.statistica.nome} {self.valore}"


class ComboReliquiarioStatistica(CondizioneStatisticaMixin, SyncableModel, models.Model):
    """Modificatore statistica PG quando una combo reliquiario è attiva."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    combo = models.ForeignKey(
        "ComboReliquiario",
        on_delete=models.CASCADE,
        related_name="statistiche",
    )
    statistica = models.ForeignKey(Statistica, on_delete=models.CASCADE)
    valore = stat_modificatore_valore_field()
    tipo_modificatore = models.CharField(
        max_length=3,
        choices=MODIFICATORE_CHOICES,
        default=MODIFICATORE_ADDITIVO,
    )

    class Meta:
        verbose_name = "Statistica combo reliquiario"
        verbose_name_plural = "Statistiche combo reliquiario"
        unique_together = [("combo", "statistica")]

    def __str__(self):
        return f"{self.combo.nome}: {self.statistica.nome} {self.valore}"


# ============================================================================
# CARTE COLLEZIONABILI
# ============================================================================
from personaggi.carte_collezionabili_models import (  # noqa: E402, F401
    EspansioneCarte,
    CartaCollezionabile,
    ComboReliquiario,
    ConfigurazioneCarteCollezionabili,
    BustinaCarte,
    CartaPosseduta,
    ReliquiarioSlot,
    MazzoDuello,
    AperturaBustinaCarte,
    DuelloCarte,
    OffertaScambioCarte,
    CARTE_ACCESSO_OFF,
    CARTE_ACCESSO_TEST,
    CARTE_ACCESSO_OPEN,
    CARTA_ENERGIA_AURA_SIGLA,
    KeywordCarta,
    TagCarta,
)

# ============================================================================
# CARD PLATFORM (Studio / Arena bridge)
# ============================================================================
from personaggi.carte_platform_models import (  # noqa: E402, F401
    CarteGiocoDefinizione,
    CarteStudioTemplate,
    CarteArenaRuleset,
    CartePlatformGiocatore,
    CartePlatformExchangeJob,
    CarteMsePackageImport,
)

# ============================================================================
# CONTRATTI
# ============================================================================
from personaggi.contratti_models import (  # noqa: E402, F401
    Contratto,
    ContrattoAdempimento,
    ContrattoPost,
    ContrattoServizio,
    EffettoModello,
    ModelloContratto,
    ParametroModello,
    VoceModello,
)

# ============================================================================
# SONDAGGI (Google Form in-app)
# ============================================================================
from personaggi.sondaggi_models import (  # noqa: E402, F401
    RispostaSondaggio,
    Sondaggio,
)
from personaggi.enigma_models import (  # noqa: E402, F401
    Enigma,
    EnigmaDomanda,
    EnigmaErogazione,
    EnigmaOpzione,
    EnigmaPezzo,
    EnigmaPremio,
    EnigmaRispostaAccettata,
    EnigmaSessione,
    EnigmaSessionePezzo,
)

# ============================================================================
# SIGNALS - Inizializzazione automatica
# ============================================================================

@receiver(post_save, sender=Personaggio)
def inizializza_statistiche_base_personaggio(sender, instance, created, **kwargs):
    """
    Alla creazione personaggio non materializziamo più tutte le statistiche base.
    Usiamo un modello sparse: i record vengono salvati solo quando diversi dal default.
    """
    if created:
        if instance.segno_zodiacale_id is None:
            segni_ids = list(SegnoZodiacale.objects.values_list("id", flat=True))
            if segni_ids:
                Personaggio.objects.filter(pk=instance.pk, segno_zodiacale__isnull=True).update(
                    segno_zodiacale_id=random.choice(segni_ids)
                )