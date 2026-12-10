from rest_framework import viewsets, permissions, status, generics
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser
from rest_framework.pagination import PageNumberPagination
from gestione_plot.permissions import IsStaffOrMaster
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.utils import timezone
from django.db.models import Count, Q, Sum, Prefetch, OuterRef, Subquery
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.exceptions import ValidationError
import re

from .models import (
    PropostaTecnica, Personaggio, Messaggio, Punteggio,
    Infusione, Tessitura, Cerimoniale, Mattone,
    PersonaggioInfusione, PersonaggioTessitura, PersonaggioCerimoniale,
    QrCode, Oggetto, OggettoBase, ClasseOggetto, Abilita, Inventario, Manifesto, Nodo, NodoRewardConfig, InnescoTimer,
    RandomQrPool, RandomQrPoolMembership, RandomQrPoolEffect, Trappola, SerieCollezione, SerieImmagine, SerieQr,
    QrCreditoDeposito, ConsumabileInInventario,
    A_vista, Attivata, MinigiocoQrConfig, MinigiocoBibliotecaImmagine,
    MinigiocoPattern, MinigiocoPatternEntry, MinigiocoSezioneDefault,
    STATO_PROPOSTA_BOZZA, STATO_PROPOSTA_APPROVATA, STATO_PROPOSTA_IN_VALUTAZIONE,
    TIPO_PROPOSTA_INFUSIONE, TIPO_PROPOSTA_TESSITURA, TIPO_PROPOSTA_CERIMONIALE, Tier, 
    abilita_tier,
    TipologiaEffetto, EffettoCasuale,
    Era, Prefettura, Regione, Korp, Carriera, TipoCarriera, Carica,
    PersonaggioCarrieraMembership, CarrieraTierSblocco,
    Dichiarazione,
    Statistica,
    Aura,
    AURA,
    Caratteristica,
    ModelloAura,
    STATISTICA,
    CARATTERISTICA,
    MATTONE,
    DEFAULT_WEAVE_FORMULA_TEMPLATE,
    Campagna, CampagnaFeaturePolicy,
    RegolaTransazioneCategoria,
    PersonaggioLog,
    FEATURE_ABILITA, FEATURE_TESSITURE, FEATURE_INFUSIONI, FEATURE_OGGETTI_BASE, FEATURE_CERIMONIALI,
    FEATURE_MODE_SHARED,
)

from decimal import Decimal

from .acquisto_costi import calcola_costo_creazione_proposta
from .qr_logic import annotate_staff_avista_qr
from .services import GestioneCraftingService
from .formula_builder import (
    FORMULA_BUILDER_SCHEMA,
    build_formula_template,
    build_stats_by_selection,
    render_formula_preview,
    resolve_elemento_override,
)

from .serializers import (
    InfusioneFullEditorSerializer,
    OggettoBaseFullEditorSerializer,
    OggettoFullEditorSerializer, 
    TessituraFullEditorSerializer, 
    CerimonialeFullEditorSerializer,
    OggettoSerializer,
    OggettoBaseSerializer,
    ClasseOggettoSerializer,
    InfusioneSerializer,
    TessituraSerializer,
    CerimonialeSerializer,
    InfusioneStaffListSerializer,
    TessituraStaffListSerializer,
    CerimonialeStaffListSerializer,
    PropostaTecnicaSerializer,
    AbilitaFullEditorSerializer,
    AbilitaStaffListSerializer,
    TierStaffSerializer,
    AbilitaSimpleSerializer,
    InventarioStaffSerializer,
    TipologiaEffettoStaffSerializer, EffettoCasualeStaffSerializer,
    EraStaffSerializer, PrefetturaStaffSerializer, RegioneStaffSerializer,
    TipoCarrieraStaffSerializer, CarrieraStaffSerializer, CaricaStaffSerializer,
    PersonaggioCarrieraMembershipStaffSerializer,
    DichiarazioneStaffSerializer,
    StatisticaStaffSerializer,
    AuraStaffSerializer,
    CaratteristicaStaffSerializer,
    MattoneStaffSerializer,
    ModelloAuraStaffSerializer,
    PunteggioResiduoStaffSerializer,
    ManifestoStaffSerializer,
    NodoStaffSerializer,
    NodoRewardConfigStaffSerializer,
    InnescoTimerStaffSerializer,
    RandomQrPoolStaffSerializer,
    RandomQrPoolEffectStaffSerializer,
    RandomQrPoolMembershipStaffSerializer,
    MinigiocoPatternStaffSerializer,
    MinigiocoPatternEntryStaffSerializer,
    MinigiocoSezioneDefaultStaffSerializer,
    SerieCollezioneStaffSerializer,
    SerieImmagineStaffSerializer,
    TrappolaStaffSerializer,
    SerieQrStaffSerializer,
    QrCreditoDepositoStaffSerializer,
    ConsumabileInInventarioStaffSerializer,
    A_vistaSerializer,
    AttivataSerializer,
    PersonaggioPublicSerializer,
    PersonaggioEliminatoStaffSerializer,
    PersonaggioStaffListSerializer,
    PersonaggioStaffDetailSerializer,
    RegolaTransazioneCategoriaStaffSerializer,
    CreditoMovimentoSerializer,
    PuntiCaratteristicaMovimentoListSerializer,
)


class AbilitaStaffPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 500


def _get_default_campaign():
    return Campagna.objects.filter(slug="kor35").first() or Campagna.objects.filter(is_default=True).first()


def _esegui_azione_oggetti_staff(fn):
    """Esegue un'azione staff e traduce ValidationError Django in 400."""
    from django.core.exceptions import ValidationError as DjangoValidationError

    from personaggi.staff_oggetti_ufficio import messaggio_validazione

    try:
        return fn()
    except DjangoValidationError as exc:
        return Response(
            {"detail": messaggio_validazione(exc)},
            status=status.HTTP_400_BAD_REQUEST,
        )


def _get_active_campaign(request):
    slug = (request.headers.get("X-Campagna") or request.query_params.get("campagna") or "kor35").strip().lower()
    campagna = Campagna.objects.filter(slug=slug, attiva=True).first()
    return campagna or _get_default_campaign()


def _feature_mode_for_campaign(campagna, feature_key):
    if not campagna or campagna.slug == "kor35":
        return FEATURE_MODE_SHARED
    row = CampagnaFeaturePolicy.objects.filter(campagna=campagna, feature_key=feature_key).first()
    return row.mode if row else FEATURE_MODE_SHARED


def _campaign_feature_filter(request, qs, feature_key):
    active = _get_active_campaign(request)
    base = _get_default_campaign()
    if not active:
        return qs
    mode = _feature_mode_for_campaign(active, feature_key)
    if mode == FEATURE_MODE_SHARED and base:
        return qs.filter(Q(campagna=active) | Q(campagna=base))
    return qs.filter(campagna=active)


def _staff_qr_inspect_payload(qr, request):
    """
    Risolve il contenuto del QR come in QrCodeDetailView: `vista` punta sempre ad A_vista,
    ma l'oggetto reale è una sottoclasse (Nodo, Manifesto, …); qui non si attiva gameplay.
    """
    ctx = {"request": request}
    base = {"id": qr.id, "testo_raw": qr.testo}

    minigioco = getattr(qr, "configurazione_minigioco", None)
    if minigioco is not None:
        req = request
        img_url = None
        if minigioco.immagine:
            try:
                img_url = req.build_absolute_uri(minigioco.immagine.url) if req else minigioco.immagine.url
            except Exception:
                img_url = None
        base["minigioco_config"] = {
            "sezione_attiva": minigioco.sezione_attiva,
            "attivo": minigioco.attivo,
            "tipi_abilitati": minigioco.tipi_abilitati or [],
            "difficolta": minigioco.difficolta,
            "requisiti_attivazione": minigioco.requisiti_attivazione or [],
            "messaggio_accesso_negato": minigioco.messaggio_accesso_negato or "",
            "esclusioni_minigioco": minigioco.esclusioni_minigioco or [],
            "regole_difficolta": minigioco.regole_difficolta or [],
            "messaggio_pre": minigioco.messaggio_pre,
            "messaggio_vittoria": minigioco.messaggio_vittoria,
            "timer_secondi": minigioco.timer_secondi,
            "timer_scadenza_azione": minigioco.timer_scadenza_azione,
            "immagine_url": img_url,
        }

    timer = getattr(qr, "configurazione_timer", None)
    if timer is not None:
        tip = getattr(timer.tipologia, "nome", "?")
        return {
            **base,
            "tipo_contenuto": "timer_legacy",
            "nome_contenuto": f"Timer {tip} ({timer.durata_secondi}s)",
            "elemento_id": str(qr.id),
            "dati": {
                "tipologia_timer_id": str(timer.tipologia_id),
                "tipologia_nome": tip,
                "durata_secondi": timer.durata_secondi,
                "ultima_attivazione": timer.ultima_attivazione.isoformat()
                if timer.ultima_attivazione
                else None,
            },
        }

    vista_obj = qr.vista
    if not vista_obj:
        return {**base, "tipo_contenuto": "Vuoto", "nome_contenuto": "Nessuno", "elemento_id": None, "dati": None}

    pk = vista_obj.pk

    inn = InnescoTimer.objects.filter(pk=pk).first()
    if inn:
        return {
            **base,
            "tipo_contenuto": "innesco_timer",
            "nome_contenuto": inn.nome,
            "elemento_id": str(inn.id),
            "dati": InnescoTimerStaffSerializer(inn, context=ctx).data,
        }

    nodo = Nodo.objects.filter(pk=pk).first()
    if nodo:
        return {
            **base,
            "tipo_contenuto": "nodo",
            "nome_contenuto": nodo.nome,
            "elemento_id": str(nodo.id),
            "dati": NodoStaffSerializer(nodo, context=ctx).data,
        }

    pg = Personaggio.objects.filter(inventario_ptr_id=pk).select_related("tipologia").first()
    if pg:
        return {
            **base,
            "tipo_contenuto": "personaggio",
            "nome_contenuto": pg.nome,
            "elemento_id": str(pg.id),
            "dati": PersonaggioPublicSerializer(pg, context=ctx).data,
        }

    og = Oggetto.objects.filter(pk=pk).first()
    if og:
        return {
            **base,
            "tipo_contenuto": "oggetto",
            "nome_contenuto": og.nome,
            "elemento_id": str(og.id),
            "dati": OggettoFullEditorSerializer(og, context=ctx).data,
        }

    att = Attivata.objects.filter(pk=pk).first()
    if att:
        return {
            **base,
            "tipo_contenuto": "attivata",
            "nome_contenuto": att.nome,
            "elemento_id": str(att.id),
            "dati": AttivataSerializer(att, context=ctx).data,
        }

    inf = Infusione.objects.filter(pk=pk).first()
    if inf:
        return {
            **base,
            "tipo_contenuto": "infusione",
            "nome_contenuto": inf.nome,
            "elemento_id": str(inf.id),
            "dati": InfusioneSerializer(inf, context=ctx).data,
        }

    tes = Tessitura.objects.filter(pk=pk).first()
    if tes:
        return {
            **base,
            "tipo_contenuto": "tessitura",
            "nome_contenuto": tes.nome,
            "elemento_id": str(tes.id),
            "dati": TessituraSerializer(tes, context=ctx).data,
        }

    cer = Cerimoniale.objects.filter(pk=pk).first()
    if cer:
        return {
            **base,
            "tipo_contenuto": "cerimoniale",
            "nome_contenuto": cer.nome,
            "elemento_id": str(cer.id),
            "dati": CerimonialeSerializer(cer, context=ctx).data,
        }

    man = Manifesto.objects.filter(pk=pk).first()
    if man:
        return {
            **base,
            "tipo_contenuto": "manifesto",
            "nome_contenuto": man.nome,
            "elemento_id": str(man.id),
            "dati": ManifestoStaffSerializer(man, context=ctx).data,
        }

    inv = Inventario.objects.filter(pk=pk).first()
    if inv and not Personaggio.objects.filter(inventario_ptr_id=pk).exists():
        return {
            **base,
            "tipo_contenuto": "inventario",
            "nome_contenuto": inv.nome,
            "elemento_id": str(inv.id),
            "dati": InventarioStaffSerializer(inv, context=ctx).data,
        }

    return {
        **base,
        "tipo_contenuto": "a_vista",
        "nome_contenuto": vista_obj.nome,
        "elemento_id": str(vista_obj.id),
        "dati": A_vistaSerializer(vista_obj, context=ctx).data,
        "nota": "Record A_vista senza sottoclasse nota (legacy o modello non mappato in ispezione).",
    }


class QrInspectorView(APIView):
    """
    Strumento STAFF: Legge un QR e dice cos'è senza attivare nulla.
    """
    permission_classes = [IsStaffOrMaster]

    def get(self, request, qr_id):
        try:
            qr = QrCode.objects.select_related(
                "vista",
                "configurazione_timer",
                "configurazione_timer__tipologia",
                "configurazione_minigioco",
            ).get(id=qr_id)
            return Response(_staff_qr_inspect_payload(qr, request))
        except QrCode.DoesNotExist:
            return Response({'error': 'Non trovato'}, status=404)


class StaffQrInventoryScanView(APIView):
    """
    Inventario QR lato staff.
    - modalita "totale": opzionalmente azzera tutto, poi marca il QR scansionato come presente.
    - modalita "additiva": lascia invariati i non scansionati, aggiorna solo il QR corrente.
    """

    permission_classes = [IsStaffOrMaster]
    HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

    def post(self, request):
        qr_id = str(request.data.get("qr_id") or "").strip()
        modalita = str(request.data.get("modalita") or "additiva").strip().lower()
        reset_before_scan = bool(request.data.get("reset_before_scan", False))
        inventario_colore_codice = request.data.get("inventario_colore_codice")
        inventario_colore_sfondo = request.data.get("inventario_colore_sfondo")

        if not qr_id:
            return Response({"error": "qr_id obbligatorio"}, status=status.HTTP_400_BAD_REQUEST)
        if modalita not in {"totale", "additiva"}:
            return Response(
                {"error": "modalita non valida: usare 'totale' o 'additiva'"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            if modalita == "totale" and reset_before_scan:
                QrCode.objects.all().update(
                    inventario_presente=False,
                    inventario_colore_codice="",
                    inventario_colore_sfondo="",
                )

            try:
                qr = QrCode.objects.select_for_update().get(id=qr_id)
            except QrCode.DoesNotExist:
                return Response(
                    {"error": "QR sconosciuto", "qr_sconosciuto": True, "qr_id": qr_id},
                    status=status.HTTP_404_NOT_FOUND,
                )

            codice = str(inventario_colore_codice or "").strip().upper()
            sfondo = str(inventario_colore_sfondo or "").strip().upper()
            if not self.HEX_RE.match(codice):
                codice = "#FFFFFF"
            if not self.HEX_RE.match(sfondo):
                sfondo = "#000000"

            qr.inventario_presente = True
            qr.inventario_colore_codice = codice
            qr.inventario_colore_sfondo = sfondo
            qr.save(
                update_fields=[
                    "inventario_presente",
                    "inventario_colore_codice",
                    "inventario_colore_sfondo",
                    "updated_at",
                ]
            )

            presenti_count = QrCode.objects.filter(inventario_presente=True).count()

        return Response(
            {
                "status": "ok",
                "qr_id": qr.id,
                "modalita": modalita,
                "presente": True,
                "inventario_colore_codice": qr.inventario_colore_codice,
                "inventario_colore_sfondo": qr.inventario_colore_sfondo,
                "totale_presenti": presenti_count,
                "reset_applicato": bool(modalita == "totale" and reset_before_scan),
            },
            status=status.HTTP_200_OK,
        )

# class ApprovaPropostaView(APIView):
#     permission_classes = [IsAdminUser]

#     def post(self, request, proposta_id):
#         try:
#             proposta = PropostaTecnica.objects.get(pk=proposta_id)
#             if proposta.stato == 'APPROVATA':
#                 return Response({'error': 'Proposta già approvata'}, status=400)

#             nuova_istanza = None
            
#             # Logica differenziata per tipo
#             if proposta.tipo == 'TES':
#                 nuova_istanza = Tessitura.objects.create(
#                     nome=proposta.nome, testo=proposta.descrizione,
#                     aura_richiesta=proposta.aura, elemento_principale=proposta.aura_infusione,
#                     proposta_creazione=proposta
#                 )
#             elif proposta.tipo == 'INF':
#                 nuova_istanza = Infusione.objects.create(
#                     nome=proposta.nome, testo=proposta.descrizione,
#                     aura_richiesta=proposta.aura, aura_infusione=proposta.aura_infusione,
#                     proposta_creazione=proposta, 
#                     tipo_risultato=proposta.tipo_risultato_atteso or 'POT'
#                 )
#             elif proposta.tipo == 'CER':
#                 nuova_istanza = Cerimoniale.objects.create(
#                     nome=proposta.nome, prerequisiti=proposta.prerequisiti,
#                     svolgimento=proposta.svolgimento, effetto=proposta.effetto,
#                     aura_richiesta=proposta.aura, liv=proposta.livello_proposto,
#                     proposta_creazione=proposta
#                 )

#             if nuova_istanza:
#                 # Copia automatica dei componenti (mattoni/caratteristiche)
#                 for comp in proposta.componenti.all():
#                     nuova_istanza.componenti.create(
#                         caratteristica=comp.caratteristica, 
#                         valore=comp.valore
#                     )
                
#                 proposta.stato = 'APPROVATA'
#                 proposta.save()
#                 return Response({
#                     'status': 'approvata', 
#                     'tipo': proposta.tipo, 
#                     'id_generato': nuova_istanza.id
#                 })

#         except PropostaTecnica.DoesNotExist:
#             return Response({'error': 'Proposta non trovata'}, status=404)
        
class InfusioneMasterViewSet(viewsets.ModelViewSet):
    """
    CRUD completo per le Infusioni, usato dai Master.
    Gestisce salvataggi atomici di componenti e statistiche.
    """
    queryset = Infusione.objects.all()
    serializer_class = InfusioneFullEditorSerializer
    permission_classes = [IsAdminUser]

    def get_serializer_class(self):
        if self.action == 'list':
            return InfusioneStaffListSerializer
        return InfusioneFullEditorSerializer

    def get_queryset(self):
        if self.action == 'list':
            qs = (
                Infusione.objects
                .select_related('aura_richiesta', 'aura_infusione')
                .prefetch_related(
                    'componenti__caratteristica',
                    'aura_richiesta__aure_infusione_consentite',
                )
                .annotate(livello_calc=Sum('componenti__valore'))
                .only(
                    'id',
                    'nome',
                    'aura_richiesta__id',
                    'aura_richiesta__nome',
                    'aura_richiesta__sigla',
                    'aura_richiesta__colore',
                    'aura_richiesta__icona',
                    'aura_richiesta__icona_nome_originale',
                    'aura_richiesta__ordine',
                    'aura_infusione_id',
                    'componenti__valore',
                    'componenti__caratteristica__id',
                    'componenti__caratteristica__nome',
                    'componenti__caratteristica__sigla',
                    'non_acquistabile',
                    'tipo_risultato',
                    'slot_corpo_permessi',
                )
            )
            qs = _campaign_feature_filter(self.request, qs, FEATURE_INFUSIONI)
            return annotate_staff_avista_qr(qs)

        qs = _campaign_feature_filter(
            self.request,
            Infusione.objects.all().prefetch_related(
                "bonus_caratteristica_contestuali__caratteristica",
                "bonus_caratteristica_contestuali__aure",
                "abilita_conferite__abilita",
            ),
            FEATURE_INFUSIONI,
        )
        return annotate_staff_avista_qr(qs)

    def perform_create(self, serializer):
        serializer.save(campagna=_get_active_campaign(self.request))

    @action(detail=True, methods=["post"], url_path="crea-istanza")
    def crea_istanza(self, request, pk=None):
        """Crea un'istanza Oggetto dall'infusione e, se indicato, la assegna a un personaggio."""
        from personaggi.staff_oggetti_ufficio import crea_istanza_da_infusione_staff

        infusione = self.get_object()
        personaggio = None
        personaggio_id = request.data.get("personaggio_id")
        if personaggio_id not in (None, "", 0, "0"):
            personaggio = Personaggio.objects.filter(pk=personaggio_id).first()
            if personaggio is None:
                return Response(
                    {"detail": "Personaggio non trovato."},
                    status=status.HTTP_404_NOT_FOUND,
                )
        risultato = _esegui_azione_oggetti_staff(
            lambda: crea_istanza_da_infusione_staff(
                infusione,
                personaggio=personaggio,
                nome=request.data.get("nome"),
                slot_corpo=request.data.get("slot_corpo"),
                oggetto_ospite_id=request.data.get("oggetto_ospite_id"),
                motivo=request.data.get("motivo") or "",
            )
        )
        if isinstance(risultato, Response):
            return risultato
        return Response(risultato, status=status.HTTP_201_CREATED)

class TessituraMasterViewSet(viewsets.ModelViewSet):
    """
    CRUD completo per le Tessiture, usato dai Master.
    """
    queryset = Tessitura.objects.all()
    serializer_class = TessituraFullEditorSerializer
    permission_classes = [IsAdminUser]

    def get_serializer_class(self):
        if self.action == 'list':
            return TessituraStaffListSerializer
        return TessituraFullEditorSerializer

    def get_queryset(self):
        if self.action == 'list':
            qs = (
                Tessitura.objects
                .select_related('aura_richiesta')
                .prefetch_related('componenti__caratteristica')
                .annotate(livello_calc=Sum('componenti__valore'))
                .only(
                    'id',
                    'nome',
                    'componenti__valore',
                    'componenti__caratteristica__id',
                    'componenti__caratteristica__nome',
                    'aura_richiesta__id',
                    'aura_richiesta__nome',
                    'aura_richiesta__sigla',
                    'aura_richiesta__colore',
                    'aura_richiesta__icona',
                    'aura_richiesta__icona_nome_originale',
                    'aura_richiesta__ordine',
                )
            )
            qs = _campaign_feature_filter(self.request, qs, FEATURE_TESSITURE)
            return annotate_staff_avista_qr(qs)

        qs = _campaign_feature_filter(self.request, Tessitura.objects.all(), FEATURE_TESSITURE)
        return annotate_staff_avista_qr(qs)

    def perform_create(self, serializer):
        serializer.save(campagna=_get_active_campaign(self.request))

class CerimonialeMasterViewSet(viewsets.ModelViewSet):
    """
    CRUD completo per i Cerimoniali, usato dai Master.
    """
    queryset = Cerimoniale.objects.all()
    serializer_class = CerimonialeFullEditorSerializer
    permission_classes = [IsAdminUser]

    def get_serializer_class(self):
        if self.action == 'list':
            return CerimonialeStaffListSerializer
        return CerimonialeFullEditorSerializer

    def get_queryset(self):
        if self.action == 'list':
            qs = (
                Cerimoniale.objects
                .select_related('aura_richiesta')
                .only(
                    'id',
                    'nome',
                    'liv',
                    'aura_richiesta__id',
                    'aura_richiesta__nome',
                    'aura_richiesta__sigla',
                    'aura_richiesta__colore',
                    'aura_richiesta__icona',
                    'aura_richiesta__icona_nome_originale',
                    'aura_richiesta__ordine',
                )
            )
            qs = _campaign_feature_filter(self.request, qs, FEATURE_CERIMONIALI)
            return annotate_staff_avista_qr(qs)

        qs = _campaign_feature_filter(self.request, Cerimoniale.objects.all(), FEATURE_CERIMONIALI)
        return annotate_staff_avista_qr(qs)

    def perform_create(self, serializer):
        serializer.save(campagna=_get_active_campaign(self.request))
    
class OggettoStaffViewSet(viewsets.ModelViewSet):
    serializer_class = OggettoFullEditorSerializer
    permission_classes = [IsStaffOrMaster]

    def get_queryset(self):
        return annotate_staff_avista_qr(
            Oggetto.objects.all().select_related("aura", "classe_oggetto").prefetch_related(
                "bonus_caratteristica_contestuali__caratteristica",
                "bonus_caratteristica_contestuali__aure",
                "abilita_conferite__abilita",
            )
        )

class OggettoBaseStaffViewSet(viewsets.ModelViewSet):
    queryset = OggettoBase.objects.all().select_related('classe_oggetto')
    serializer_class = OggettoBaseFullEditorSerializer
    permission_classes = [IsStaffOrMaster]

    def get_queryset(self):
        qs = OggettoBase.objects.all().select_related('classe_oggetto').prefetch_related(
            "bonus_caratteristica_contestuali__caratteristica",
            "bonus_caratteristica_contestuali__aure",
            "abilita_conferite__abilita",
        )
        qs = _campaign_feature_filter(self.request, qs, FEATURE_OGGETTI_BASE)
        return annotate_staff_avista_qr(qs)

    def perform_create(self, serializer):
        serializer.save(campagna=_get_active_campaign(self.request))

    @action(detail=True, methods=["post"], url_path="propaga-istanze")
    def propaga_istanze(self, request, pk=None):
        """Applica il template corrente a tutte le istanze Oggetto generate da questo OggettoBase."""
        template = self.get_object()
        dry_run = bool(request.data.get("dry_run"))
        result = GestioneCraftingService.applica_template_a_istanze(template, dry_run=dry_run)
        return Response(result, status=status.HTTP_200_OK)

class ClasseOggettoViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ClasseOggetto.objects.all()
    serializer_class = ClasseOggettoSerializer
    permission_classes = [IsStaffOrMaster]
    
class RifiutaPropostaView(APIView):
    """Rimanda una proposta in valutazione allo stato BOZZA del personaggio.

    Non cancella la riga e non crea la tecnica. La proposta esce dalla coda
    staff (solo stato VALUTAZIONE), conserva le note e resta modificabile:
    il giocatore può integrarle e ripresentarla.
    """
    permission_classes = [IsStaffOrMaster]

    def post(self, request, pk):
        proposta = get_object_or_404(PropostaTecnica, pk=pk)
        if proposta.stato != STATO_PROPOSTA_IN_VALUTAZIONE:
            return Response(
                {"error": "Solo una proposta in valutazione può essere rimandata in bozza."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        from .models import ORIGINE_NOTA_STAFF
        from .proposte_note import formato_note_messaggio, registra_nota_proposta

        note_staff = request.data.get('note_staff', '')
        if note_staff is None:
            note_staff = ''
        note_staff = str(note_staff)

        with transaction.atomic():
            registra_nota_proposta(proposta, note_staff, origine=ORIGINE_NOTA_STAFF)
            proposta.stato = STATO_PROPOSTA_BOZZA
            proposta.save()

            Messaggio.objects.create(
                mittente=request.user,
                tipo_messaggio=Messaggio.TIPO_INDIVIDUALE,
                destinatario_personaggio=proposta.personaggio,
                titolo=f"Proposta da rivedere: {proposta.nome}",
                testo=(
                    f"La tua proposta per '{proposta.nome}' è stata rimandata in bozza.\n"
                    f"Non è più in valutazione: puoi modificarla e ripresentarla.\n\n"
                    f"Note Staff:\n{formato_note_messaggio(proposta)}"
                ),
            )

        return Response(
            {'status': 'success', 'message': 'Proposta rimandata in bozza', 'stato': proposta.stato},
            status=status.HTTP_200_OK,
        )
    
class RegistraNotaPropostaView(APIView):
    """Accoda una nota master datata. Il client svuota il campo di scrittura."""

    permission_classes = [IsStaffOrMaster]

    def post(self, request, pk):
        from .models import ORIGINE_NOTA_STAFF
        from .proposte_note import registra_nota_proposta
        from .serializers import PropostaTecnicaSerializer

        proposta = get_object_or_404(
            PropostaTecnica.objects.select_related('personaggio', 'aura', 'aura_infusione'),
            pk=pk,
        )
        if proposta.stato != STATO_PROPOSTA_IN_VALUTAZIONE:
            return Response(
                {"error": "Puoi registrare note solo su una proposta in valutazione."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        testo = request.data.get('testo', request.data.get('note_staff', ''))
        nota = registra_nota_proposta(proposta, testo, origine=ORIGINE_NOTA_STAFF)
        if nota is None:
            return Response(
                {"error": "Scrivi una nota prima di registrarla."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        proposta = PropostaTecnica.objects.select_related(
            'personaggio__proprietario', 'aura', 'aura_infusione',
        ).prefetch_related('note_log', 'componenti__caratteristica').get(pk=proposta.pk)
        return Response(PropostaTecnicaSerializer(proposta).data, status=status.HTTP_201_CREATED)


class ProposteValutazioneList(generics.ListAPIView):
    permission_classes = [IsStaffOrMaster]
    serializer_class = PropostaTecnicaSerializer

    def get_queryset(self):
        campagna = _get_active_campaign(self.request)
        return PropostaTecnica.objects.filter(
            stato=STATO_PROPOSTA_IN_VALUTAZIONE,
            personaggio__campagna=campagna,
        ).select_related(
            'personaggio__proprietario',
            'aura',
            'aura_infusione',
        ).prefetch_related(
            'componenti__caratteristica',
            'note_log',
        ).order_by('data_invio')

def _flag_vero(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value == 1
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "si", "sì"}
    return False


_BOZZA_CHIAVI_SCARTATE = {"consenti_passivo", "proposta_creazione", "campagna"}
_BOZZA_MAX_BYTES = 500_000


def normalizza_bozza_staff(data):
    """Payload editor → JSON salvabile sulla proposta, senza chiavi di approvazione."""
    import json

    from kor35.syncing import json_safe_for_sync

    if not isinstance(data, dict):
        raise ValidationError("La bozza deve essere un oggetto JSON.")
    pulito = {chiave: valore for chiave, valore in data.items() if chiave not in _BOZZA_CHIAVI_SCARTATE}
    sicuro = json_safe_for_sync(pulito)
    if not isinstance(sicuro, dict):
        raise ValidationError("La bozza deve essere un oggetto JSON.")
    raw = json.dumps(sicuro, ensure_ascii=False)
    if len(raw.encode("utf-8")) > _BOZZA_MAX_BYTES:
        raise ValidationError("La bozza è troppo grande.")
    return sicuro


class SalvaBozzaPropostaView(APIView):
    """Appende il lavoro dell'editor alla proposta, senza creare la tecnica.

    La bozza si riapre solo da questa proposta. Non esiste una riga di
    tessitura, infusione o cerimoniale, quindi non è acquistabile e non
    compare in scheda. La proposta resta in valutazione.
    """

    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk):
        proposta = get_object_or_404(PropostaTecnica, pk=pk)
        if proposta.stato != STATO_PROPOSTA_IN_VALUTAZIONE:
            return Response(
                {"error": "Puoi salvare una bozza solo su una proposta in valutazione."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            payload = normalizza_bozza_staff(request.data)
        except ValidationError as exc:
            dettaglio = exc.detail
            if isinstance(dettaglio, (list, tuple)):
                dettaglio = dettaglio[0]
            return Response({"error": str(dettaglio)}, status=status.HTTP_400_BAD_REQUEST)

        proposta.bozza_staff = payload
        proposta.bozza_staff_at = timezone.now()
        proposta.save(update_fields=["bozza_staff", "bozza_staff_at", "updated_at"])
        proposta = PropostaTecnica.objects.select_related(
            "personaggio__proprietario", "aura", "aura_infusione",
        ).prefetch_related("note_log", "componenti__caratteristica").get(pk=proposta.pk)
        return Response(
            PropostaTecnicaSerializer(proposta, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )


class ApprovaPropostaView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk):
        proposta = get_object_or_404(PropostaTecnica, pk=pk)
        
        # Facciamo una copia mutabile dei dati ricevuti dal frontend
        data = request.data.copy()
        consenti_passivo = _flag_vero(data.pop("consenti_passivo", False))
        
        personaggio = proposta.personaggio
        tipo = proposta.tipo
        aura = proposta.aura
        
        livello_finale = data.get('livello', proposta.livello)
        if tipo == TIPO_PROPOSTA_CERIMONIALE:
            # Livello manuale (Master); default dalla proposta
            livello_finale = data.get('liv', proposta.livello_proposto) or 1
            data['liv'] = livello_finale
            if 'mattoni_generici' not in data:
                data['mattoni_generici'] = getattr(proposta, 'mattoni_generici', 0) or 0
            # Allinea la proposta ai mattoni del payload prima del calcolo costo
            try:
                proposta.mattoni_generici = int(data.get('mattoni_generici') or 0)
            except (TypeError, ValueError):
                pass

        costo_pieno, costo_effettivo = calcola_costo_creazione_proposta(
            personaggio, proposta, livello_finale=livello_finale
        )
        from personaggi.contratti_service import AMBITO_DA_TIPO_PROPOSTA, costo_con_sconto_contratto

        ambito_contratto = AMBITO_DA_TIPO_PROPOSTA.get(tipo, "")
        fonte_contratto = f"proposta:{proposta.pk}"
        costo_totale = costo_effettivo
        if ambito_contratto:
            costo_totale = costo_con_sconto_contratto(
                personaggio,
                ambito_contratto,
                costo_pieno,
                costo_effettivo,
                fonte_contratto,
                eroga=False,
            )

        # Verifica Crediti. Il passivo è una scelta esplicita dello staff:
        # il ledger accetta il movimento negativo e le altre spese restano bloccate.
        saldo = Decimal(personaggio.crediti or 0)
        costo_decimale = Decimal(costo_totale or 0)
        if saldo < costo_decimale and not consenti_passivo:
            mancanti = costo_decimale - saldo
            return Response(
                {
                    'error': f"Crediti insufficienti. Richiesti: {costo_decimale}, Posseduti: {saldo}",
                    'code': 'crediti_insufficienti',
                    'costo_richiesto': str(costo_decimale),
                    'crediti_posseduti': str(saldo),
                    'passivo': str(mancanti),
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # --- 2. Esecuzione Atomica ---
        try:
            with transaction.atomic():
                # A. Prepara i dati obbligatori per il salvataggio
                # Iniettiamo gli ID nei dati che passeremo al serializer
                data['proposta_creazione'] = proposta.id
                data['aura_richiesta'] = aura.id
                data['campagna'] = proposta.personaggio.campagna_id
                if not proposta.permetti_vendita:
                    data['escluso_negozio_ufficiale'] = True

                # La proposta del giocatore non contiene una formula: l'editor staff
                # invia comunque il campo vuoto. Rimuoverlo lascia valere il template
                # di default del modello, altrimenti la tecnica nasce senza formula.
                for campo_formula in ('formula', 'formula_attacco'):
                    if campo_formula in data and not str(data.get(campo_formula) or '').strip():
                        data.pop(campo_formula)


                # Serializer Selection (Usiamo i FullEditor per abilitare la scrittura)
                serializer = None
                
                if tipo == TIPO_PROPOSTA_INFUSIONE:
                    if proposta.aura_infusione:
                        data['aura_infusione'] = proposta.aura_infusione.id
                    serializer = InfusioneFullEditorSerializer(data=data)
                    
                elif tipo == TIPO_PROPOSTA_TESSITURA:
                    if proposta.aura_infusione:
                        # Le tessiture usano 'elemento_principale'
                        data['elemento_principale'] = proposta.aura_infusione.id
                    serializer = TessituraFullEditorSerializer(data=data)
                    
                elif tipo == TIPO_PROPOSTA_CERIMONIALE:
                    data['liv'] = livello_finale
                    serializer = CerimonialeFullEditorSerializer(data=data)
                
                if not serializer.is_valid():
                    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
                
                # B. Salva la Tecnica
                # I FullEditorSerializer gestiscono automaticamente anche il salvataggio dei componenti
                nuova_tecnica = serializer.save()

                if ambito_contratto:
                    costo_pagato = Decimal(
                        costo_con_sconto_contratto(
                            personaggio,
                            ambito_contratto,
                            costo_pieno,
                            costo_effettivo,
                            fonte_contratto,
                            eroga=True,
                        )
                    )
                else:
                    costo_pagato = Decimal(costo_effettivo)

                # C. Assegna al Personaggio con costo pagato (per eventuale revoca)
                if tipo == TIPO_PROPOSTA_INFUSIONE:
                    PersonaggioInfusione.objects.create(
                        personaggio=personaggio,
                        infusione=nuova_tecnica,
                        costo_crediti_pagato=costo_pagato,
                    )
                elif tipo == TIPO_PROPOSTA_TESSITURA:
                    PersonaggioTessitura.objects.create(
                        personaggio=personaggio,
                        tessitura=nuova_tecnica,
                        costo_crediti_pagato=costo_pagato,
                    )
                elif tipo == TIPO_PROPOSTA_CERIMONIALE:
                    PersonaggioCerimoniale.objects.create(
                        personaggio=personaggio,
                        cerimoniale=nuova_tecnica,
                        costo_crediti_pagato=costo_pagato,
                    )

                # D. Paga i crediti (anche sotto zero, se lo staff ha confermato il passivo).
                # Lo sconto contratto può aver già mosso il saldo: rileggilo dal ledger.
                if hasattr(personaggio, "_eco_aggregati"):
                    delattr(personaggio, "_eco_aggregati")
                saldo_prima = Decimal(personaggio.crediti or 0)
                if costo_pagato > 0:
                    personaggio.modifica_crediti(-costo_pagato, f"Creazione {proposta.get_tipo_display()}: {nuova_tecnica.nome}")
                saldo_dopo = Decimal(personaggio.crediti or 0)
                in_passivo = costo_pagato > 0 and saldo_prima < costo_pagato

                # E. Aggiorna Proposta. Una nota nuova si accoda; il testo vuoto non cancella lo storico.
                from .models import ORIGINE_NOTA_STAFF
                from .proposte_note import formato_note_messaggio, registra_nota_proposta

                registra_nota_proposta(
                    proposta,
                    data.get('note_staff', ''),
                    origine=ORIGINE_NOTA_STAFF,
                )
                proposta.stato = STATO_PROPOSTA_APPROVATA
                proposta.bozza_staff = None
                proposta.bozza_staff_at = None
                proposta.save()

                # F. Invia messaggio solo al personaggio che ha proposto la tecnica
                testo_costo = f"Costo sostenuto: {costo_pagato} crediti."
                if in_passivo:
                    testo_costo += (
                        f"\nIl saldo è andato in passivo ({saldo_dopo} crediti). "
                        "Le altre spese restano bloccate finché il saldo non torna a coprirle."
                    )
                Messaggio.objects.create(
                    mittente=request.user,
                    tipo_messaggio=Messaggio.TIPO_INDIVIDUALE,
                    destinatario_personaggio=personaggio,
                    titolo=f"Approvazione: {nuova_tecnica.nome}",
                    testo=(
                        f"La tua tecnica '{nuova_tecnica.nome}' è stata approvata e creata.\n"
                        f"{testo_costo}\n\n"
                        f"NOTE STAFF:\n{formato_note_messaggio(proposta)}"
                    )
                )

            return Response(
                {
                    'status': 'success',
                    'id': nuova_tecnica.id,
                    'passivo': in_passivo,
                    'saldo': str(saldo_dopo),
                    'costo_pagato': str(costo_pagato),
                },
                status=status.HTTP_201_CREATED,
            )

        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
class AbilitaStaffViewSet(viewsets.ModelViewSet):
    """
    CRUD completo per le Abilità (Staff).
    """
    queryset = Abilita.objects.all()
    serializer_class = AbilitaFullEditorSerializer
    permission_classes = [IsAdminUser]
    pagination_class = AbilitaStaffPagination

    def get_serializer_class(self):
        if self.action == 'list':
            return AbilitaStaffListSerializer
        return AbilitaFullEditorSerializer

    def get_queryset(self):
        # Lista staff ottimizzata: payload ridotto, campi minimi e supporto ricerca.
        if self.action == 'list':
            queryset = (
                Abilita.objects
                .select_related('aura_riferimento')
                .only(
                    'id',
                    'sync_id',
                    'nome',
                    'costo_pc',
                    'costo_crediti',
                    'is_tratto_aura',
                    'nascondi_in_scheda_abilita',
                    'aura_riferimento__id',
                    'aura_riferimento__nome',
                    'aura_riferimento__sigla',
                    'aura_riferimento__colore',
                    'aura_riferimento__icona',
                    'aura_riferimento__icona_nome_originale',
                    'aura_riferimento__ordine',
                    'livello_riferimento',
                )
                .order_by('nome')
            )
            queryset = _campaign_feature_filter(self.request, queryset, FEATURE_ABILITA)
            search = self.request.query_params.get('search')
            if search:
                queryset = queryset.filter(nome__icontains=search)

            is_tratto_aura = self.request.query_params.get('is_tratto_aura')
            if is_tratto_aura is not None:
                if is_tratto_aura.lower() in ('1', 'true', 'yes'):
                    queryset = queryset.filter(is_tratto_aura=True)
                elif is_tratto_aura.lower() in ('0', 'false', 'no'):
                    queryset = queryset.filter(is_tratto_aura=False)
            return queryset

        return _campaign_feature_filter(self.request, Abilita.objects.select_related(
            'caratteristica',
            'caratteristica_2',
            'caratteristica_3',
            'aura_riferimento',
        ).prefetch_related(
            'bonus_caratteristica_contestuali__caratteristica',
            'bonus_caratteristica_contestuali__aure',
        ), FEATURE_ABILITA)


class TierStaffViewSet(viewsets.ModelViewSet):
    """
    Gestione completa dei Tier per lo staff.
    """
    serializer_class = TierStaffSerializer
    
    def get_queryset(self):
        # CORRETTO: Usa 'abilita' (il related_name definito nel model Abilita)
        return Tier.objects.prefetch_related('caratteristiche_visibili').annotate(
            abilita_count=Count('abilita') 
        ).order_by('tipo', 'nome')

    @action(detail=False, methods=['get'])
    def all_abilita(self, request):
        """Restituisce lista semplice di tutte le abilità per la combobox"""
        abilita = Abilita.objects.all().order_by('nome')
        serializer = AbilitaSimpleSerializer(abilita, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['post'])
    def update_abilita_list(self, request, pk=None):
        """
        Aggiorna la lista delle abilità collegate al Tier.
        """
        tier = self.get_object()
        data = request.data.get('abilita_list', [])
        
        # 1. Cancelliamo le vecchie associazioni
        # CORRETTO: Usa il campo 'tabella' (come definito in models.py)
        abilita_tier.objects.filter(tabella=tier).delete()
        
        # 2. Creiamo le nuove
        new_links = []
        for item in data:
            try:
                abilita_obj = Abilita.objects.get(pk=item['abilita_id'])
                new_links.append(abilita_tier(
                    tabella=tier,       # CORRETTO: campo 'tabella'
                    abilita=abilita_obj,
                    ordine=item.get('ordine', 0)
                ))
            except Abilita.DoesNotExist:
                continue
        
        abilita_tier.objects.bulk_create(new_links)
        
        # Ritorna il tier aggiornato
        serializer = self.get_serializer(tier)
        return Response(serializer.data)

class InventarioStaffViewSet(viewsets.ModelViewSet):
    """ViewSet per gestione inventari (solo inventari NON personaggio)"""
    serializer_class = InventarioStaffSerializer
    permission_classes = [IsStaffOrMaster]
    
    def get_queryset(self):
        # Esclude i personaggi (inventari che hanno proprietario)
        qs = Inventario.objects.exclude(
            id__in=Personaggio.all_objects.values_list('inventario_ptr_id', flat=True)
        ).order_by('-id')
        return annotate_staff_avista_qr(qs)
    
    @action(detail=True, methods=['get'])
    def oggetti(self, request, pk=None):
        """Lista oggetti in questo inventario"""
        inventario = self.get_object()
        oggetti = inventario.get_oggetti()
        serializer = OggettoSerializer(oggetti, many=True)
        return Response(serializer.data)
    
    @action(detail=True, methods=['post'])
    def aggiungi_oggetto(self, request, pk=None):
        """Aggiunge un oggetto a questo inventario"""
        inventario = self.get_object()
        oggetto_id = request.data.get('oggetto_id')
        
        if not oggetto_id:
            return Response({"error": "oggetto_id richiesto"}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            oggetto = Oggetto.objects.get(id=oggetto_id)
            oggetto.sposta_in_inventario(inventario)
            return Response({"success": f"Oggetto {oggetto.nome} aggiunto all'inventario {inventario.nome}"}, status=status.HTTP_200_OK)
        except Oggetto.DoesNotExist:
            return Response({"error": "Oggetto non trovato"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    
    @action(detail=True, methods=['post'])
    def rimuovi_oggetto(self, request, pk=None):
        """Rimuove un oggetto da questo inventario (lo mette senza posizione)"""
        inventario = self.get_object()
        oggetto_id = request.data.get('oggetto_id')
        
        if not oggetto_id:
            return Response({"error": "oggetto_id richiesto"}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            oggetto = Oggetto.objects.get(id=oggetto_id, inventario_corrente=inventario)
            oggetto.sposta_in_inventario(None)  # None = senza posizione
            return Response({"success": f"Oggetto {oggetto.nome} rimosso dall'inventario"}, status=status.HTTP_200_OK)
        except Oggetto.DoesNotExist:
            return Response({"error": "Oggetto non trovato in questo inventario"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=["get"])
    def consumabili(self, request, pk=None):
        inventario = self.get_object()
        ser = ConsumabileInInventarioStaffSerializer(inventario.get_consumabili(), many=True)
        return Response(ser.data)

    @action(detail=True, methods=["post"], url_path="aggiungi-consumabile")
    def aggiungi_consumabile(self, request, pk=None):
        """Crea un consumabile ad hoc (opz. da tessitura) nell'inventario QR."""
        from datetime import date, timedelta

        from personaggi.models import Tessitura

        inventario = self.get_object()
        tessitura_id = request.data.get("tessitura_id")
        nome = (request.data.get("nome") or "").strip()
        descrizione = request.data.get("descrizione") or ""
        formula = request.data.get("formula")
        utilizzi = int(request.data.get("utilizzi_rimanenti") or 1)
        data_scadenza = request.data.get("data_scadenza")

        tessitura = None
        if tessitura_id:
            try:
                tessitura = Tessitura.objects.get(pk=tessitura_id)
            except Tessitura.DoesNotExist:
                return Response({"error": "Tessitura non trovata."}, status=status.HTTP_404_NOT_FOUND)
            if not nome:
                nome = tessitura.nome
            if not descrizione:
                descrizione = tessitura.testo or ""
            if formula in (None, ""):
                formula = getattr(tessitura, "formula", None) or getattr(
                    tessitura, "formula_attacco", None
                )

        if not nome:
            return Response({"error": "nome richiesto (o tessitura_id)."}, status=status.HTTP_400_BAD_REQUEST)

        if not data_scadenza:
            data_scadenza = (date.today() + timedelta(days=30)).isoformat()

        row = ConsumabileInInventario.objects.create(
            inventario=inventario,
            tessitura=tessitura,
            nome=nome,
            descrizione=descrizione,
            formula=formula,
            utilizzi_rimanenti=max(1, utilizzi),
            data_scadenza=data_scadenza,
        )
        return Response(ConsumabileInInventarioStaffSerializer(row).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="rimuovi-consumabile")
    def rimuovi_consumabile(self, request, pk=None):
        inventario = self.get_object()
        cid = request.data.get("consumabile_id")
        if not cid:
            return Response({"error": "consumabile_id richiesto"}, status=status.HTTP_400_BAD_REQUEST)
        deleted, _ = ConsumabileInInventario.objects.filter(pk=cid, inventario=inventario).delete()
        if not deleted:
            return Response({"error": "Consumabile non trovato."}, status=status.HTTP_404_NOT_FOUND)
        return Response({"success": "Consumabile rimosso."})

    @action(detail=True, methods=["post"], url_path="crea-da-infusione")
    def crea_da_infusione(self, request, pk=None):
        """Crea istanza Oggetto da Infusione e la mette nell'inventario QR."""
        from personaggi.models import Infusione
        from personaggi.services import GestioneOggettiService

        inventario = self.get_object()
        infusione_id = request.data.get("infusione_id")
        if not infusione_id:
            return Response({"error": "infusione_id richiesto"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            inf = Infusione.objects.get(pk=infusione_id)
        except Infusione.DoesNotExist:
            return Response({"error": "Infusione non trovata."}, status=status.HTTP_404_NOT_FOUND)

        class _StaffProxy:
            modificatori_calcolati = {}

        oggetto = GestioneOggettiService.crea_oggetto_da_infusione(inf, _StaffProxy())
        oggetto.sposta_in_inventario(inventario)
        return Response(
            {"success": f"Creato «{oggetto.nome}» nell'inventario.", "oggetto_id": oggetto.pk},
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"], url_path="crea-da-oggetto-base")
    def crea_da_oggetto_base(self, request, pk=None):
        """Crea istanza da listino OggettoBase nell'inventario QR."""
        from personaggi.models import OggettoBase
        from personaggi.services import GestioneCraftingService

        inventario = self.get_object()
        base_id = request.data.get("oggetto_base_id")
        if not base_id:
            return Response({"error": "oggetto_base_id richiesto"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            template = OggettoBase.objects.get(pk=base_id)
        except OggettoBase.DoesNotExist:
            return Response({"error": "Oggetto base non trovato."}, status=status.HTTP_404_NOT_FOUND)

        # crea_istanza mette nel PG: creiamo manualmente e spostiamo
        from personaggi.models import Oggetto, OggettoStatistica, OggettoStatisticaBase

        nuovo = Oggetto.objects.create(
            nome=template.nome,
            testo=template.descrizione,
            tipo_oggetto=template.tipo_oggetto,
            classe_oggetto=template.classe_oggetto,
            slot_fisici_possibili=template.slot_fisici_possibili,
            is_tecnologico=template.is_tecnologico,
            costo_acquisto=template.costo,
            attacco_base=template.attacco_base,
            formula_builder_selezioni=template.formula_builder_selezioni or {},
            oggetto_base_generatore=template,
            in_vendita=False,
            is_equipaggiato=False,
            cariche_attuali=0,
            is_pesante=template.is_pesante,
        )
        for stat_link in template.oggettobasestatisticabase_set.all():
            OggettoStatisticaBase.objects.create(
                oggetto=nuovo,
                statistica=stat_link.statistica,
                valore_base=stat_link.valore_base,
            )
        for mod_link in template.oggettobasemodificatore_set.all():
            OggettoStatistica.objects.create(
                oggetto=nuovo,
                statistica=mod_link.statistica,
                valore=mod_link.valore,
                tipo_modificatore=mod_link.tipo_modificatore,
                solo_oggetto_ospitante=mod_link.solo_oggetto_ospitante,
            )
        nuovo.sposta_in_inventario(inventario)
        return Response(
            {"success": f"Creato «{nuovo.nome}» nell'inventario.", "oggetto_id": nuovo.pk},
            status=status.HTTP_201_CREATED,
        )

class OggettiSenzaPosizioneView(APIView):
    """Lista oggetti senza inventario (senza posizione)"""
    permission_classes = [IsStaffOrMaster]
    
    def get(self, request):
        # Oggetti senza tracciamento attivo (non sono in nessun inventario)
        # Gli oggetti hanno tracciamento quando esiste un OggettoInInventario con data_fine=null
        from django.db.models import Q, Exists, OuterRef
        from .models import OggettoInInventario
        
        # Subquery per trovare se esiste un tracciamento attivo
        tracciamento_attivo = OggettoInInventario.objects.filter(
            oggetto=OuterRef('pk'),
            data_fine__isnull=True
        )
        
        # Oggetti senza tracciamento attivo
        oggetti = Oggetto.objects.annotate(
            ha_inventario=Exists(tracciamento_attivo)
        ).filter(ha_inventario=False)
        
        serializer = OggettoSerializer(oggetti, many=True)
        return Response(serializer.data)


class TipologiaEffettoViewSet(viewsets.ModelViewSet):
    """CRUD per Tipologie Effetto Casuale (Staff)."""
    queryset = TipologiaEffetto.objects.all().select_related('aura_collegata')
    serializer_class = TipologiaEffettoStaffSerializer
    permission_classes = [IsStaffOrMaster]


class EffettoCasualeViewSet(viewsets.ModelViewSet):
    """CRUD per Effetti Casuali (Staff)."""
    queryset = EffettoCasuale.objects.all().select_related('tipologia', 'elemento_principale')
    serializer_class = EffettoCasualeStaffSerializer
    permission_classes = [IsStaffOrMaster]
    filterset_fields = ['tipologia']


class DichiarazioneStaffViewSet(viewsets.ModelViewSet):
    """CRUD per Dichiarazioni e voci di Glossario (Staff)."""
    queryset = Dichiarazione.objects.all().order_by('tipo', 'nome')
    serializer_class = DichiarazioneStaffSerializer
    permission_classes = [IsStaffOrMaster]
    filterset_fields = ['tipo']
    search_fields = ['nome', 'dichiarazione', 'descrizione']


class StatisticaStaffViewSet(viewsets.ModelViewSet):
    """CRUD catalogo Statistiche (Staff)."""
    queryset = Statistica.objects.all().order_by('-formula', 'ordine', 'nome')
    serializer_class = StatisticaStaffSerializer
    permission_classes = [IsStaffOrMaster]
    pagination_class = None
    search_fields = ['nome', 'sigla', 'parametro']

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        sigla = (obj.sigla or "").upper()
        if sigla.startswith("0") and len(sigla) >= 2:
            return Response(
                {"error": "Statistica di sistema (sigla 0…): non eliminabile da questa maschera."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)


class AuraStaffViewSet(viewsets.ModelViewSet):
    """CRUD catalogo Aure (Staff). Proxy Punteggio con tipo AU."""
    queryset = Aura.objects.filter(tipo=AURA).prefetch_related(
        'aure_infusione_consentite',
    ).order_by('ordine', 'nome')
    serializer_class = AuraStaffSerializer
    permission_classes = [IsStaffOrMaster]
    pagination_class = None
    search_fields = ['nome', 'sigla']

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        sigla = (obj.sigla or "").upper()
        if sigla.startswith("0") and len(sigla) >= 2:
            return Response(
                {"error": "Aura di sistema (sigla 0…): non eliminabile da questa maschera."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)


class CaratteristicaStaffViewSet(viewsets.ModelViewSet):
    queryset = Caratteristica.objects.filter(tipo=CARATTERISTICA).prefetch_related(
        'modificatori_dati__statistica_modificata',
    ).order_by('ordine', 'nome')
    serializer_class = CaratteristicaStaffSerializer
    permission_classes = [IsStaffOrMaster]
    pagination_class = None
    search_fields = ['nome', 'sigla']

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        sigla = (obj.sigla or "").upper()
        if sigla.startswith("0") and len(sigla) >= 2:
            return Response(
                {"error": "Caratteristica di sistema (sigla 0…): non eliminabile da questa maschera."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)


class MattoneStaffViewSet(viewsets.ModelViewSet):
    queryset = Mattone.objects.select_related(
        'aura', 'caratteristica_associata',
    ).prefetch_related('mattonestatistica_set__statistica').order_by(
        'aura__ordine', 'ordine', 'nome',
    )
    serializer_class = MattoneStaffSerializer
    permission_classes = [IsStaffOrMaster]
    pagination_class = None
    search_fields = ['nome', 'sigla']
    filterset_fields = ['aura']

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        sigla = (obj.sigla or "").upper()
        if sigla.startswith("0") and len(sigla) >= 2:
            return Response(
                {"error": "Mattone di sistema (sigla 0…): non eliminabile da questa maschera."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)


class ModelloAuraStaffViewSet(viewsets.ModelViewSet):
    queryset = ModelloAura.objects.select_related('aura', 'elemento_secondario').prefetch_related(
        'mattoni_proibiti', 'mattoni_obbligatori',
        'req_doppia_rel__requisito', 'req_mattone_rel__requisito', 'req_caratt_rel__requisito',
    ).order_by('aura__ordine', 'nome')
    serializer_class = ModelloAuraStaffSerializer
    permission_classes = [IsStaffOrMaster]
    pagination_class = None
    search_fields = ['nome', 'aura__nome']
    filterset_fields = ['aura']


class PunteggioResiduoStaffViewSet(viewsets.ModelViewSet):
    """Elementi, condizioni, culti, vie, arti, archetipi, castoni, nodi, kata."""
    queryset = Punteggio.objects.exclude(
        tipo__in=(STATISTICA, AURA, CARATTERISTICA, MATTONE),
    ).exclude(is_mattone=True).order_by('tipo', 'ordine', 'nome')
    serializer_class = PunteggioResiduoStaffSerializer
    permission_classes = [IsStaffOrMaster]
    pagination_class = None
    search_fields = ['nome', 'sigla']
    filterset_fields = ['tipo']

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        sigla = (obj.sigla or "").upper()
        if sigla.startswith("0") and len(sigla) >= 2:
            return Response(
                {"error": "Punteggio di sistema (sigla 0…): non eliminabile da questa maschera."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)


class EraStaffViewSet(viewsets.ModelViewSet):
    queryset = Era.objects.all().order_by("ordine", "nome")
    serializer_class = EraStaffSerializer
    permission_classes = [IsStaffOrMaster]


class PrefetturaStaffViewSet(viewsets.ModelViewSet):
    queryset = Prefettura.objects.select_related("era").all().order_by("era__ordine", "ordine", "nome")
    serializer_class = PrefetturaStaffSerializer
    permission_classes = [IsStaffOrMaster]


class RegioneStaffViewSet(viewsets.ModelViewSet):
    queryset = Regione.objects.all().order_by("ordine", "nome")
    serializer_class = RegioneStaffSerializer
    permission_classes = [IsStaffOrMaster]


class TipoCarrieraStaffViewSet(viewsets.ModelViewSet):
    queryset = TipoCarriera.objects.all().order_by("ordine", "nome")
    serializer_class = TipoCarrieraStaffSerializer
    permission_classes = [IsStaffOrMaster]


class CarrieraStaffViewSet(viewsets.ModelViewSet):
    queryset = Carriera.objects.select_related("tipo_carriera").prefetch_related("tiers_sblocco").order_by(
        "tipo_carriera__ordine", "nome"
    )
    serializer_class = CarrieraStaffSerializer
    permission_classes = [IsStaffOrMaster]
    filterset_fields = ["tipo_carriera__codice", "tipo"]
    search_fields = ["nome", "descrizione"]

    @action(detail=False, methods=["get"])
    def tiers_selezionabili(self, request):
        from personaggi.carriere_tier_sblocco import tiers_selezionabili_per_sblocco_carriera

        qs = tiers_selezionabili_per_sblocco_carriera()
        data = [{"id": t.id, "nome": t.nome, "tipo": t.tipo} for t in qs]
        return Response(data)

    def _invalidate_carriera_members_cache(self, carriera):
        from personaggi.carriere_tier_sblocco import invalidate_acquirable_skills_cache

        for pid in PersonaggioCarrieraMembership.objects.filter(
            carriera=carriera, data_a__isnull=True
        ).values_list("personaggio_id", flat=True):
            invalidate_acquirable_skills_cache(pid)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        self._invalidate_carriera_members_cache(serializer.instance)


class CaricaStaffViewSet(viewsets.ModelViewSet):
    queryset = Carica.objects.prefetch_related(
        "carriere",
        "carriere__tipo_carriera",
    ).order_by("nome", "ordine", "id")
    serializer_class = CaricaStaffSerializer
    permission_classes = [IsStaffOrMaster]
    filterset_fields = ["carriere", "carriere__tipo_carriera__codice", "attiva"]
    search_fields = ["nome", "carriere__nome"]


class PersonaggioCarrieraMembershipStaffViewSet(viewsets.ModelViewSet):
    queryset = PersonaggioCarrieraMembership.objects.select_related(
        "personaggio", "carriera", "carica", "tipo_carriera"
    ).order_by("-data_da", "-id")
    serializer_class = PersonaggioCarrieraMembershipStaffSerializer
    permission_classes = [IsStaffOrMaster]
    filterset_fields = ["personaggio", "carriera", "tipo_carriera__codice", "data_a"]
    search_fields = [
        "personaggio__nome",
        "personaggio__proprietario__username",
        "personaggio__proprietario__first_name",
        "personaggio__proprietario__last_name",
        "carriera__nome",
        "carica__nome",
        "tipo_carriera__codice",
        "tipo_carriera__nome",
    ]

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        data = request.data.copy()
        chiudi_korp = data.get("chiudi_korp_precedenti") in (True, "true", "1", 1)
        espandi = data.get("espandi_tutte_carriere_carica", True)
        if isinstance(espandi, str):
            espandi = espandi.lower() in ("1", "true", "yes")

        carriera_id = data.get("carriera")
        carica_id = data.get("carica")
        tipo_id = data.get("tipo_carriera")

        if not carriera_id and carica_id and espandi:
            try:
                carica = Carica.objects.prefetch_related("carriere").get(pk=carica_id)
            except Carica.DoesNotExist:
                carica = None
            if carica:
                carriere_qs = carica.carriere.all()
                if tipo_id:
                    carriere_qs = carriere_qs.filter(tipo_carriera_id=tipo_id)
                carriere_list = list(carriere_qs.order_by("nome", "id"))
                if len(carriere_list) > 1:
                    personaggio_id = data.get("personaggio")
                    if not personaggio_id or not tipo_id:
                        return Response(
                            {"detail": "Per l'espansione automatica servono personaggio e tipo carriera."},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                    if chiudi_korp:
                        tipo_korp = TipoCarriera.objects.filter(codice="korp").first()
                        if tipo_korp and str(tipo_id) == str(tipo_korp.id):
                            now = timezone.now()
                            PersonaggioCarrieraMembership.objects.filter(
                                personaggio_id=personaggio_id,
                                tipo_carriera__codice="korp",
                                data_a__isnull=True,
                            ).update(data_a=now)
                    created_rows = []
                    for carriera in carriere_list:
                        row_data = {**data, "carriera": carriera.pk}
                        serializer = self.get_serializer(data=row_data)
                        serializer.is_valid(raise_exception=True)
                        self.perform_create(serializer)
                        created_rows.append(serializer.data)
                    from personaggi.carriere_tier_sblocco import invalidate_acquirable_skills_cache

                    invalidate_acquirable_skills_cache(personaggio_id)
                    return Response(
                        {"created": created_rows, "count": len(created_rows)},
                        status=status.HTTP_201_CREATED,
                    )
                if len(carriere_list) == 1:
                    data["carriera"] = carriere_list[0].pk

        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        tipo = serializer.validated_data.get("tipo_carriera")
        personaggio = serializer.validated_data.get("personaggio")
        if chiudi_korp and tipo and tipo.codice == "korp" and personaggio:
            now = timezone.now()
            PersonaggioCarrieraMembership.objects.filter(
                personaggio=personaggio,
                tipo_carriera__codice="korp",
                data_a__isnull=True,
            ).update(data_a=now)
        self.perform_create(serializer)
        from personaggi.carriere_tier_sblocco import invalidate_acquirable_skills_cache

        invalidate_acquirable_skills_cache(serializer.instance.personaggio_id)
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        from personaggi.carriere_tier_sblocco import invalidate_acquirable_skills_cache

        invalidate_acquirable_skills_cache(serializer.instance.personaggio_id)

    def perform_destroy(self, instance):
        personaggio_id = instance.personaggio_id
        super().perform_destroy(instance)
        from personaggi.carriere_tier_sblocco import invalidate_acquirable_skills_cache

        invalidate_acquirable_skills_cache(personaggio_id)


class MattoniMagiciListView(APIView):
    """Lista mattoni con aura magica (per dropdown elemento principale negli effetti casuali)."""
    permission_classes = [IsStaffOrMaster]

    def get(self, request):
        mattoni = Mattone.objects.filter(
            Q(aura__nome__icontains='magica') | Q(aura__sigla__iexact='mag')
        ).select_related('aura').order_by('aura__ordine', 'nome').values('id', 'nome', 'aura_id')
        return Response(list(mattoni))


class SelezionaEffettoCasualeView(APIView):
    """Seleziona un effetto casuale dalla tipologia e opzionalmente lo applica al personaggio."""
    permission_classes = [IsStaffOrMaster]

    def post(self, request):
        from .effetti_casuali import seleziona_effetto_casuale
        tipologia_id = request.data.get('tipologia_id')
        personaggio_id = request.data.get('personaggio_id')
        if not tipologia_id:
            return Response({"error": "tipologia_id richiesto"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            tipologia = TipologiaEffetto.objects.get(pk=tipologia_id)
        except TipologiaEffetto.DoesNotExist:
            return Response({"error": "Tipologia non trovata"}, status=status.HTTP_404_NOT_FOUND)
        personaggio = None
        if personaggio_id:
            try:
                personaggio = Personaggio.objects.get(pk=personaggio_id)
            except Personaggio.DoesNotExist:
                pass
        risultato = seleziona_effetto_casuale(tipologia, personaggio)
        if 'errore' in risultato:
            return Response(risultato, status=status.HTTP_400_BAD_REQUEST)
        out = {'nome': risultato['nome'], 'descrizione': risultato['descrizione'], 'formula': risultato.get('formula', '')}
        if 'oggetto_creato' in risultato:
            out['oggetto_creato_id'] = risultato['oggetto_creato'].id
        if 'consumabile_creato' in risultato:
            out['consumabile_creato_id'] = risultato['consumabile_creato'].id
        return Response(out, status=status.HTTP_200_OK)


class ManifestoStaffViewSet(viewsets.ModelViewSet):
    """CRUD manifesti (contenuto in `testo`, requisiti JSON opzionali, audio/video).

    Di default esclude i Manifesto usati come gancio QR di un SottosistemaNave
    (creati da Pilotaggio → associa-qr). Passare ``?include_pilot=1`` per
    elencarli comunque (debug / manutenzione).
    """

    serializer_class = ManifestoStaffSerializer
    permission_classes = [IsStaffOrMaster]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        qs = Manifesto.objects.all().order_by("-id")
        include_pilot = str(self.request.query_params.get("include_pilot") or "").lower() in (
            "1",
            "true",
            "yes",
        )
        if not include_pilot:
            # reverse OneToOne A_vista ← SottosistemaNave.a_vista
            qs = qs.filter(sottosistema_nave__isnull=True)
        return annotate_staff_avista_qr(qs)


class NodoStaffViewSet(viewsets.ModelViewSet):
    """CRUD nodi QR (cooldown + tipo minore/maggiore)."""

    serializer_class = NodoStaffSerializer
    permission_classes = [IsStaffOrMaster]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        qs = Nodo.objects.all().order_by("-id")
        active = _get_active_campaign(self.request)
        base = _get_default_campaign()
        if not active:
            return annotate_staff_avista_qr(qs)
        if active == base:
            return annotate_staff_avista_qr(qs.filter(campagna=active))
        return annotate_staff_avista_qr(qs.filter(Q(campagna=active) | Q(campagna=base)))

    def perform_create(self, serializer):
        camp = _get_active_campaign(self.request) or _get_default_campaign()
        serializer.save(campagna=camp)


class NodoRewardConfigStaffViewSet(viewsets.ReadOnlyModelViewSet):
    """Lista configurazioni reward nodo disponibili per l'editor staff nodi."""

    serializer_class = NodoRewardConfigStaffSerializer
    permission_classes = [IsStaffOrMaster]

    def get_queryset(self):
        qs = NodoRewardConfig.objects.filter(attiva=True).order_by("nome")
        active = _get_active_campaign(self.request)
        base = _get_default_campaign()
        if not active:
            return qs
        if base and active.id != base.id:
            return qs.filter(Q(campagna=active) | Q(campagna=base))
        return qs.filter(campagna=active)


class InnescoTimerStaffViewSet(viewsets.ModelViewSet):
    """CRUD inneschi timer QR: un gruppo di istanze identiche, ciascuna con il proprio QR."""

    serializer_class = InnescoTimerStaffSerializer
    permission_classes = [IsStaffOrMaster]

    def get_queryset(self):
        qs = (
            InnescoTimer.objects.prefetch_related(
                "target_ere",
                "target_regioni",
                "target_korps",
                "target_personaggi",
                "target_personaggi__proprietario",
            )
            .order_by("-id")
        )
        active = _get_active_campaign(self.request)
        base = _get_default_campaign()
        if not active:
            return annotate_staff_avista_qr(qs)
        if base and active.id != base.id:
            return annotate_staff_avista_qr(qs.filter(Q(campagna=active) | Q(campagna=base)))
        return annotate_staff_avista_qr(qs.filter(campagna=active))

    @staticmethod
    def _apply_target_lists(obj, data):
        if "target_ere_ids" in data:
            ids = data.get("target_ere_ids") or []
            obj.target_ere.set(Era.objects.filter(pk__in=ids))
        if "target_regioni_ids" in data:
            ids = data.get("target_regioni_ids") or []
            obj.target_regioni.set(Regione.objects.filter(pk__in=ids))
        if "target_korps_ids" in data:
            ids = data.get("target_korps_ids") or []
            obj.target_korps.set(Korp.objects.filter(pk__in=ids))
        if "target_personaggi_ids" in data:
            ids = data.get("target_personaggi_ids") or []
            obj.target_personaggi.set(Personaggio.objects.filter(pk__in=ids, tipologia__giocante=True))
        if "target_evento_id" in data:
            from gestione_plot.models import Evento

            raw = data.get("target_evento_id")
            if raw in (None, "", "null"):
                obj.target_evento = None
            else:
                obj.target_evento = Evento.objects.filter(pk=raw).first()
            obj.save(update_fields=["target_evento", "updated_at"])

    @staticmethod
    def _validate_target(obj):
        if obj.modalita_target == InnescoTimer.INNESCO_TARGET_EVENTO and not obj.target_evento_id:
            raise ValidationError({"target_evento_id": "Seleziona l'evento dei giocatori presenti."})
        if obj.modalita_target == InnescoTimer.INNESCO_TARGET_KORP and not obj.target_korps.exists():
            raise ValidationError({"target_korps_ids": "Seleziona almeno una KORP."})
        if (
            obj.modalita_target == InnescoTimer.INNESCO_TARGET_PERSONAGGI
            and not obj.target_personaggi.exists()
        ):
            raise ValidationError({"target_personaggi_ids": "Aggiungi almeno un personaggio."})

    def perform_create(self, serializer):
        from personaggi.innesco_timer_ops import MAX_ISTANZE_PER_RICHIESTA, aggiungi_istanze

        camp = _get_active_campaign(self.request) or _get_default_campaign()
        with transaction.atomic():
            obj = serializer.save(campagna=camp)
            self._apply_target_lists(obj, self.request.data)
            self._validate_target(obj)
            try:
                n = int(self.request.data.get("numero_istanze") or 1)
            except (TypeError, ValueError):
                n = 1
            n = max(1, min(n, MAX_ISTANZE_PER_RICHIESTA))
            if n > 1:
                if not (obj.etichetta_istanza or "").strip():
                    obj.etichetta_istanza = "Istanza 1"
                    obj.ordine_istanza = 1
                    obj.save(update_fields=["etichetta_istanza", "ordine_istanza", "updated_at"])
                aggiungi_istanze(obj, n - 1)

    def perform_update(self, serializer):
        from personaggi.innesco_timer_ops import propaga_campi_gruppo

        with transaction.atomic():
            obj = serializer.save()
            self._apply_target_lists(obj, self.request.data)
            self._validate_target(obj)
            applica = self.request.data.get("applica_al_gruppo", True)
            if applica in (False, "false", "0", 0):
                return
            propaga_campi_gruppo(obj)

    @action(detail=False, methods=["get"], url_path="eventi-opzioni")
    def eventi_opzioni(self, request):
        """Eventi selezionabili come destinatari (presenti = partecipanti)."""
        from gestione_plot.models import Evento

        rows = list(Evento.objects.order_by("-data_inizio").values("id", "titolo")[:300])
        return Response(rows)

    @action(detail=True, methods=["post"], url_path="aggiungi-istanze")
    def aggiungi_istanze_action(self, request, pk=None):
        """Crea altre istanze identiche: ciascuna potrà avere il proprio QR."""
        from personaggi.innesco_timer_ops import aggiungi_istanze

        obj = self.get_object()
        try:
            quante = int(request.data.get("quante") or 1)
        except (TypeError, ValueError):
            quante = 1
        with transaction.atomic():
            creati = aggiungi_istanze(obj, quante)
        return Response(
            {"created": InnescoTimerStaffSerializer(creati, many=True, context={"request": request}).data},
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"], url_path="cariche")
    def cariche_giorno(self, request, pk=None):
        """Aggiunge o toglie cariche residue di oggi su questa sola istanza."""
        from personaggi.innesco_timer_ops import applica_delta_cariche_giorno

        obj = self.get_object()
        raw = request.data.get("delta")
        if isinstance(raw, bool) or not isinstance(raw, int):
            return Response(
                {"error": "delta deve essere un intero, ad esempio 1 o -1."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        _residue, err = applica_delta_cariche_giorno(obj.pk, raw)
        if err:
            return Response({"error": err}, status=status.HTTP_400_BAD_REQUEST)
        obj.refresh_from_db()
        return Response(InnescoTimerStaffSerializer(obj, context={"request": request}).data)


class RandomQrPoolStaffViewSet(viewsets.ModelViewSet):
    """CRUD pool QR randomici (effetti + membership gestiti con action dedicate)."""

    serializer_class = RandomQrPoolStaffSerializer
    permission_classes = [IsStaffOrMaster]

    def get_queryset(self):
        qs = (
            RandomQrPool.objects.prefetch_related("effetti", "memberships", "memberships__qr_code")
            .order_by("nome")
        )
        active = _get_active_campaign(self.request)
        base = _get_default_campaign()
        if not active:
            return qs
        if base and active.id != base.id:
            return qs.filter(Q(campagna=active) | Q(campagna=base))
        return qs.filter(campagna=active)

    def perform_create(self, serializer):
        camp = _get_active_campaign(self.request) or _get_default_campaign()
        serializer.save(campagna=camp)

    @action(detail=True, methods=["post"], url_path="add-qr")
    def add_qr(self, request, pk=None):
        pool = self.get_object()
        qr_id = (request.data.get("qr_code_id") or request.data.get("qr_id") or "").strip()
        if not qr_id:
            return Response({"error": "qr_code_id richiesto."}, status=status.HTTP_400_BAD_REQUEST)
        qr = QrCode.objects.filter(pk=qr_id).first()
        if not qr:
            return Response({"error": "QR non trovato."}, status=status.HTTP_404_NOT_FOUND)
        existing = RandomQrPoolMembership.objects.filter(qr_code=qr).select_related("pool").first()
        if existing and existing.pool_id != pool.pk:
            return Response(
                {
                    "error": f"QR già nel pool «{existing.pool.nome}».",
                    "pool_id": str(existing.pool_id),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        membership, created = RandomQrPoolMembership.objects.get_or_create(pool=pool, qr_code=qr)
        warn_vista = bool(qr.vista_id)
        warn_mercante = False
        try:
            from personaggi.negozio_mercante_avista import negozio_da_vista_pk
            from personaggi.negozio_mercante_models import NegozioMercante

            if NegozioMercante.objects.filter(qr_code=qr).exists():
                warn_mercante = True
            elif qr.vista_id:
                candidato = negozio_da_vista_pk(qr.vista_id)
                warn_mercante = candidato is not None
        except Exception:
            warn_mercante = False

        notes = []
        if warn_mercante:
            notes.append(
                "era collegato a un negozio mercante; finché resta nel pool la scansione "
                "estrae dal pool (il negozio non si apre da questo QR)"
            )
        elif warn_vista:
            notes.append("ha già una vista collegata; il pool ha priorità alla scansione")
        message = "QR aggiunto al pool."
        if notes:
            message = "QR aggiunto. Nota: " + "; ".join(notes) + "."
        return Response(
            {
                "created": created,
                "membership": RandomQrPoolMembershipStaffSerializer(membership).data,
                "warning_has_vista": warn_vista,
                "warning_has_negozio_mercante": warn_mercante,
                "message": message,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="remove-qr")
    def remove_qr(self, request, pk=None):
        pool = self.get_object()
        qr_id = (request.data.get("qr_code_id") or request.data.get("qr_id") or "").strip()
        deleted, _ = RandomQrPoolMembership.objects.filter(pool=pool, qr_code_id=qr_id).delete()
        return Response({"deleted": deleted > 0})

    @action(detail=True, methods=["post"], url_path="effetti")
    def create_effetto(self, request, pk=None):
        pool = self.get_object()
        data = dict(request.data)
        data["pool"] = str(pool.pk)
        ser = RandomQrPoolEffectStaffSerializer(data=data)
        ser.is_valid(raise_exception=True)
        effetto = ser.save(pool=pool)
        return Response(RandomQrPoolEffectStaffSerializer(effetto).data, status=status.HTTP_201_CREATED)


class RandomQrPoolEffectStaffViewSet(viewsets.ModelViewSet):
    serializer_class = RandomQrPoolEffectStaffSerializer
    permission_classes = [IsStaffOrMaster]
    http_method_names = ["get", "patch", "put", "delete", "head", "options"]

    def get_queryset(self):
        qs = RandomQrPoolEffect.objects.select_related(
            "pool",
            "nodo",
            "serie",
            "manifesto",
            "oggetto_base",
            "tessitura",
            "infusione",
            "cerimoniale",
            "attivata",
            "negozio_mercante",
            "inventario",
        ).order_by("ordine", "id")
        pool_id = self.request.query_params.get("pool")
        if pool_id:
            qs = qs.filter(pool_id=pool_id)
        return qs


class MinigiocoPatternStaffViewSet(viewsets.ModelViewSet):
    """CRUD pattern minigioco (entry nested in create/update)."""

    serializer_class = MinigiocoPatternStaffSerializer
    permission_classes = [IsStaffOrMaster]

    def get_queryset(self):
        qs = MinigiocoPattern.objects.prefetch_related("entries").order_by("nome")
        active = _get_active_campaign(self.request)
        base = _get_default_campaign()
        if not active:
            return qs
        if base and active.id != base.id:
            return qs.filter(Q(campagna=active) | Q(campagna=base))
        return qs.filter(campagna=active)

    def perform_create(self, serializer):
        camp = _get_active_campaign(self.request) or _get_default_campaign()
        serializer.save(campagna=camp)


class MinigiocoPatternEntryStaffViewSet(viewsets.ModelViewSet):
    serializer_class = MinigiocoPatternEntryStaffSerializer
    permission_classes = [IsStaffOrMaster]

    def get_queryset(self):
        qs = MinigiocoPatternEntry.objects.select_related("pattern").order_by("ordine", "id")
        pattern_id = self.request.query_params.get("pattern")
        if pattern_id:
            qs = qs.filter(pattern_id=pattern_id)
        return qs

    def perform_create(self, serializer):
        pattern_id = self.request.data.get("pattern") or self.request.query_params.get("pattern")
        if not pattern_id:
            raise ValidationError({"pattern": "pattern richiesto."})
        pattern = get_object_or_404(MinigiocoPattern, pk=pattern_id)
        serializer.save(pattern=pattern)


class MinigiocoSezioneDefaultStaffViewSet(viewsets.ModelViewSet):
    """
    Default minigioco per pagina staff (uno per page_key+campagna).
    Supporta upsert via POST/PUT con page_key.
    """

    serializer_class = MinigiocoSezioneDefaultStaffSerializer
    permission_classes = [IsStaffOrMaster]
    lookup_field = "pk"

    def get_queryset(self):
        qs = MinigiocoSezioneDefault.objects.select_related("pattern", "campagna").order_by("page_key")
        active = _get_active_campaign(self.request)
        base = _get_default_campaign()
        page_key = self.request.query_params.get("page_key")
        if page_key:
            qs = qs.filter(page_key=page_key)
        if not active:
            return qs
        if base and active.id != base.id:
            return qs.filter(Q(campagna=active) | Q(campagna=base))
        return qs.filter(campagna=active)

    def create(self, request, *args, **kwargs):
        """Upsert per (page_key, campagna attiva)."""
        page_key = str(request.data.get("page_key") or "").strip()
        if page_key not in dict(MinigiocoSezioneDefault.PAGE_KEY_CHOICES):
            return Response({"error": "page_key non valida."}, status=status.HTTP_400_BAD_REQUEST)
        camp = _get_active_campaign(request) or _get_default_campaign()
        if not camp:
            return Response({"error": "Campagna attiva non trovata."}, status=status.HTTP_400_BAD_REQUEST)
        obj = MinigiocoSezioneDefault.objects.filter(page_key=page_key, campagna=camp).first()
        if obj:
            ser = self.get_serializer(obj, data=request.data, partial=True)
            ser.is_valid(raise_exception=True)
            ser.save()
            return Response(ser.data)
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        ser.save(campagna=camp)
        return Response(ser.data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"], url_path="by-page/(?P<page_key>[^/.]+)")
    def by_page(self, request, page_key=None):
        camp = _get_active_campaign(request) or _get_default_campaign()
        qs = self.get_queryset().filter(page_key=page_key)
        if camp:
            obj = qs.filter(campagna=camp).first() or qs.first()
        else:
            obj = qs.first()
        if not obj:
            return Response({"page_key": page_key, "config": None, "apply_to_new": False})
        data = self.get_serializer(obj).data
        from personaggi.qr_minigioco import sezione_default_to_config_dict

        return Response(
            {
                "page_key": page_key,
                "apply_to_new": bool(obj.apply_to_new),
                "config": sezione_default_to_config_dict(obj),
                "row": data,
            }
        )


class SerieCollezioneStaffViewSet(viewsets.ModelViewSet):
    serializer_class = SerieCollezioneStaffSerializer
    permission_classes = [IsStaffOrMaster]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        qs = (
            SerieCollezione.objects.annotate(
                _pezzi_assegnati=Count("assegnazioni", distinct=True),
                _immagini_count=Count("immagini", distinct=True),
            )
            .prefetch_related("immagini", "eventi")
            .order_by("nome")
        )
        active = _get_active_campaign(self.request)
        base = _get_default_campaign()
        if not active:
            return qs
        if base and active.id != base.id:
            return qs.filter(Q(campagna=active) | Q(campagna=base))
        return qs.filter(campagna=active)

    def perform_create(self, serializer):
        camp = _get_active_campaign(self.request) or _get_default_campaign()
        serializer.save(campagna=camp)

    @action(detail=True, methods=["get"], url_path="stato")
    def stato(self, request, pk=None):
        """Quanti pezzi usciti e chi li ha in inventario serie."""
        from personaggi import qr_random_pool
        from personaggi.models import SerieAssegnazione

        serie = self.get_object()
        assegnazioni = (
            SerieAssegnazione.objects.filter(serie=serie)
            .select_related("personaggio", "immagine", "serie")
            .order_by("indice", "assegnato_at")
        )
        pezzi = [
            qr_random_pool.serializza_assegnazione_serie(a, request=request)
            for a in assegnazioni
        ]
        per_pg = {}
        for p in pezzi:
            key = p["personaggio_id"]
            if key not in per_pg:
                per_pg[key] = {
                    "personaggio_id": key,
                    "personaggio_nome": p.get("personaggio_nome"),
                    "count": 0,
                    "pezzi": [],
                }
            per_pg[key]["count"] += 1
            per_pg[key]["pezzi"].append(p)
        return Response(
            {
                "serie_id": str(serie.pk),
                "serie_nome": serie.nome,
                "totale": serie.totale,
                "ammetti_duplicati": bool(serie.ammetti_duplicati),
                "pezzi_assegnati": len(pezzi),
                "pezzi_rimanenti": (
                    None
                    if serie.ammetti_duplicati
                    else max(0, int(serie.totale or 0) - len(pezzi))
                ),
                "assegnazioni": pezzi,
                "per_personaggio": list(per_pg.values()),
            }
        )

    @action(detail=True, methods=["post"], url_path="reset")
    def reset(self, request, pk=None):
        """
        Reset serie: rimuove tutti i pezzi dagli inventari e riparte da zero.
        Richiede conferma esplicita nel body.
        """
        from personaggi import qr_random_pool

        conferma = request.data.get("conferma")
        if conferma not in (True, "true", "True", "1", 1):
            return Response(
                {
                    "error": (
                        "Conferma mancante. Invia {\"conferma\": true}. "
                        "Sei sicuro di voler resettare la serie? "
                        "Tutti gli elementi negli inventari verranno rimossi."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        serie = self.get_object()
        result = qr_random_pool.reset_serie_collezione(serie)
        return Response({"status": "success", **result})

    @action(detail=True, methods=["post"], url_path="immagini")
    def upload_immagini(self, request, pk=None):
        """
        Carica una o più immagini per la serie (max = totale pezzi).
        Multipart: campo `immagini` (multi) oppure `immagine` (singolo/multi).
        """
        serie = self.get_object()
        totale = int(serie.totale or 0)
        esistenti = serie.immagini.count()
        files = list(request.FILES.getlist("immagini") or [])
        if not files:
            files = list(request.FILES.getlist("immagine") or [])
        if not files and request.FILES.get("immagine"):
            files = [request.FILES["immagine"]]
        if not files:
            return Response(
                {"error": "Nessun file inviato. Usa il campo multipart «immagini»."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        slot_liberi = max(0, totale - esistenti)
        if slot_liberi < 1:
            return Response(
                {
                    "error": (
                        f"La serie ha già {esistenti} immagini "
                        f"(massimo = totale pezzi: {totale})."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(files) > slot_liberi:
            return Response(
                {
                    "error": (
                        f"Puoi caricare al massimo {slot_liberi} immagini "
                        f"(totale serie {totale}, già presenti {esistenti})."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        created = []
        with transaction.atomic():
            for f in files:
                img = SerieImmagine(serie=serie, immagine=f)
                img.save()
                created.append(img)

        # Evita count da prefetch_related stale (cache vuota → 0)
        immagini_count = SerieImmagine.objects.filter(serie_id=serie.pk).count()
        ser = SerieImmagineStaffSerializer(created, many=True, context={"request": request})
        return Response(
            {
                "status": "success",
                "immagini": ser.data,
                "immagini_count": immagini_count,
            },
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=True,
        methods=["delete"],
        url_path=r"immagini/(?P<img_id>[0-9a-fA-F-]{36})",
    )
    def delete_immagine(self, request, pk=None, img_id=None):
        serie = self.get_object()
        try:
            img = SerieImmagine.objects.get(pk=img_id, serie=serie)
        except (SerieImmagine.DoesNotExist, ValueError, TypeError):
            return Response({"error": "Immagine non trovata."}, status=status.HTTP_404_NOT_FOUND)
        # Rimuovi file da storage se possibile
        try:
            if img.immagine:
                img.immagine.delete(save=False)
        except Exception:
            pass
        img.delete()
        return Response(
            {
                "status": "success",
                "message": "Immagine eliminata.",
                "immagini_count": SerieImmagine.objects.filter(serie_id=serie.pk).count(),
            }
        )


class TrappolaStaffViewSet(viewsets.ModelViewSet):
    serializer_class = TrappolaStaffSerializer
    permission_classes = [IsStaffOrMaster]

    def get_queryset(self):
        return Trappola.objects.select_related("qr_code").order_by("-created_at")

    @action(detail=True, methods=["post"], url_path="associa-qr")
    def associa_qr(self, request, pk=None):
        from personaggi.models import QrCode
        from personaggi import qr_random_pool

        trappola = self.get_object()
        qr_id = request.data.get("qr_id")
        force = bool(request.data.get("force", False))

        if qr_id in (None, ""):
            qr_random_pool.scollega_qr_da_trappola(trappola)
            return Response({"status": "success", "message": "QR scollegato.", "qr_id": None})

        try:
            qr = QrCode.objects.select_related("vista").get(pk=qr_id)
        except QrCode.DoesNotExist:
            return Response({"error": "QR Code non trovato."}, status=status.HTTP_404_NOT_FOUND)

        ok, conflict = qr_random_pool.associa_qr_a_trappola(trappola, qr, force=force)
        if not ok:
            return Response(conflict, status=status.HTTP_409_CONFLICT)

        return Response(
            {
                "status": "success",
                "message": "QR associato alla trappola.",
                "qr_id": str(qr.id),
                "trappola_id": str(trappola.id),
            }
        )


class SerieQrStaffViewSet(viewsets.ModelViewSet):
    serializer_class = SerieQrStaffSerializer
    permission_classes = [IsStaffOrMaster]

    def get_queryset(self):
        return SerieQr.objects.select_related("serie", "qr_code").order_by("-created_at")

    @action(detail=True, methods=["post"], url_path="associa-qr")
    def associa_qr(self, request, pk=None):
        from personaggi.models import QrCode
        from personaggi import qr_random_pool

        serie_qr = self.get_object()
        qr_id = request.data.get("qr_id")
        force = bool(request.data.get("force", False))

        if qr_id in (None, ""):
            qr_random_pool.scollega_qr_da_serie_qr(serie_qr)
            return Response({"status": "success", "message": "QR scollegato.", "qr_id": None})

        try:
            qr = QrCode.objects.select_related("vista").get(pk=qr_id)
        except QrCode.DoesNotExist:
            return Response({"error": "QR Code non trovato."}, status=status.HTTP_404_NOT_FOUND)

        ok, conflict = qr_random_pool.associa_qr_a_serie_qr(serie_qr, qr, force=force)
        if not ok:
            return Response(conflict, status=status.HTTP_409_CONFLICT)

        return Response(
            {
                "status": "success",
                "message": "QR associato alla serie.",
                "qr_id": str(qr.id),
                "serie_qr_id": str(serie_qr.id),
            }
        )


class QrCreditoDepositoStaffViewSet(viewsets.ModelViewSet):
    serializer_class = QrCreditoDepositoStaffSerializer
    permission_classes = [IsStaffOrMaster]

    def get_queryset(self):
        return QrCreditoDeposito.objects.select_related("qr_code").order_by("-created_at")

    @action(detail=True, methods=["post"], url_path="associa-qr")
    def associa_qr(self, request, pk=None):
        from personaggi.models import QrCode
        from personaggi import qr_logic, qr_random_pool

        cfg = self.get_object()
        qr_id = request.data.get("qr_id")
        force = bool(request.data.get("force", False))

        if qr_id in (None, ""):
            qr_random_pool.scollega_qr_da_credito(cfg)
            return Response({"status": "success", "message": "QR scollegato.", "qr_id": None})

        try:
            qr = QrCode.objects.select_related("vista").get(pk=qr_id)
        except QrCode.DoesNotExist:
            return Response({"error": "QR Code non trovato."}, status=status.HTTP_404_NOT_FOUND)

        usi_max_arg = ...
        if "usi_max" in request.data:
            try:
                usi_max_arg = qr_logic.parse_usi_max_payload(request.data.get("usi_max"))
            except ValueError as exc:
                return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        ok, conflict = qr_random_pool.associa_qr_a_credito(
            cfg, qr, force=force, usi_max=usi_max_arg
        )
        if not ok:
            return Response(conflict, status=status.HTTP_409_CONFLICT)

        return Response(
            {
                "status": "success",
                "message": "QR associato al credito deposito.",
                "qr_id": str(qr.id),
                "credito_id": str(cfg.id),
                "usi_max": qr.usi_max,
            }
        )


class FormulaBuilderSchemaView(APIView):
    permission_classes = [IsStaffOrMaster]

    def get(self, request):
        return Response(FORMULA_BUILDER_SCHEMA)


class FormulaBuilderPreviewView(APIView):
    permission_classes = [IsStaffOrMaster]

    @staticmethod
    def _build_preview_context(payload):
        from .models import FORMULA_SCOPE_ATTACK, FORMULA_SCOPE_WEAVE

        context = dict(payload.get("context") or {})
        selections = payload.get("selections") or {}
        formula_type = payload.get("formula_type") or "attack"
        if formula_type == "weave":
            context.setdefault("formula_kind", FORMULA_SCOPE_WEAVE)
            context["allow_implicit_formula_source"] = False
        elif formula_type == "capacity":
            context.setdefault("formula_kind", FORMULA_SCOPE_ATTACK)
            context["allow_implicit_formula_source"] = False
        else:
            context.setdefault("formula_kind", FORMULA_SCOPE_ATTACK)
            context["allow_implicit_formula_source"] = True

        source_ids = selections.get("formula_source")
        if isinstance(source_ids, str):
            source_ids = [source_ids]
        source_ids = source_ids or []
        wants_element = any(
            str(sid).strip().lower() in ("elemento", "elemento_principale")
            for sid in source_ids
        )
        if wants_element and not context.get("elemento"):
            elemento = resolve_elemento_override(selections)
            if elemento is not None:
                context["elemento"] = elemento
        entity_name = (selections.get("entity_name") or context.get("entity_name") or "").strip()
        if entity_name:
            context["entity_name"] = entity_name
        return context

    def post(self, request):
        payload = request.data if isinstance(request.data, dict) else {}
        formula = payload.get("formula")
        formula_type = payload.get("formula_type") or "attack"
        current_stats = payload.get("stats_by_param") or {}
        selections = payload.get("selections") or {}
        custom_text = payload.get("custom_text") or ""
        context = self._build_preview_context(payload)

        formula_template = (formula or "").strip() or build_formula_template(formula_type, selections)
        merged_stats = build_stats_by_selection(current_stats=current_stats, selections=selections)
        rendered = render_formula_preview(formula=formula_template, stats_by_param=merged_stats, context=context)
        if custom_text:
            rendered = f"{rendered} {custom_text}".strip()

        return Response(
            {
                "formula_rendered": rendered,
                "stats_by_param": merged_stats,
                "formula_template": formula_template,
                "custom_text": custom_text,
            }
        )


class FormulaSemanticOptionsView(APIView):
    permission_classes = [IsStaffOrMaster]

    def get(self, request):
        mattoni = (
            Mattone.objects.filter(aura__sigla__iexact="AMA")
            .select_related("aura")
            .order_by("nome")
        )
        data = [
            {
                "id": m.id,
                "nome": m.nome,
                "dichiarazione": m.dichiarazione or "",
                "label": (m.dichiarazione or m.nome or "").strip(),
            }
            for m in mattoni
        ]
        # Il template di default serve agli editor per precompilare la formula dei
        # nuovi record invece di salvarli con la formula vuota.
        return Response(
            {
                "elementi_mattoni": data,
                "formula_default_template": DEFAULT_WEAVE_FORMULA_TEMPLATE,
            }
        )


class StaffMinigiocoQrConfigView(APIView):
    """GET/PUT configurazione minigioco per un QrCode."""

    permission_classes = [IsStaffOrMaster]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @staticmethod
    def _parse_json_list(raw):
        import json

        if isinstance(raw, list):
            return raw
        if isinstance(raw, str):
            try:
                return json.loads(raw) if raw.strip() else []
            except json.JSONDecodeError:
                return None
        return None

    @staticmethod
    def _sanitize_gruppi_requisiti(items):
        out = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            reqs = item.get("requisiti") or []
            if not isinstance(reqs, list) or not reqs:
                continue
            op = (item.get("operator") or "AND").strip().upper()
            if op not in ("AND", "OR"):
                op = "AND"
            out.append({"operator": op, "requisiti": reqs})
        return out

    @staticmethod
    def _sanitize_regole_difficolta(items):
        out = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            reqs = item.get("requisiti") or []
            if not isinstance(reqs, list) or not reqs:
                continue
            try:
                diff = max(1, min(4, int(item.get("difficolta") or 4)))
            except (TypeError, ValueError):
                continue
            op = (item.get("operator") or "AND").strip().upper()
            if op not in ("AND", "OR"):
                op = "AND"
            out.append({"operator": op, "requisiti": reqs, "difficolta": diff})
        return out

    def _serialize(self, config, request):
        img_url = None
        if config.immagine:
            try:
                img_url = request.build_absolute_uri(config.immagine.url)
            except Exception:
                img_url = None
        return {
            "sezione_attiva": config.sezione_attiva,
            "attivo": config.attivo,
            "tipi_abilitati": config.tipi_abilitati or list(MinigiocoQrConfig.TIPI_DEFAULT),
            "difficolta": config.difficolta,
            "requisiti_attivazione": config.requisiti_attivazione or [],
            "messaggio_accesso_negato": config.messaggio_accesso_negato or "",
            "esclusioni_minigioco": config.esclusioni_minigioco or [],
            "regole_difficolta": config.regole_difficolta or [],
            "messaggio_pre": config.messaggio_pre or "",
            "messaggio_vittoria": config.messaggio_vittoria or "",
            "timer_secondi": config.timer_secondi,
            "timer_scadenza_azione": config.timer_scadenza_azione,
            "usa_biblioteca_se_vuota": config.usa_biblioteca_se_vuota,
            "modalita_sblocco": config.modalita_sblocco,
            "sblocco_secondi": config.sblocco_secondi,
            "usa_default_pagina": config.usa_default_pagina,
            "pattern_id": str(config.pattern_id) if config.pattern_id else None,
            "immagine_url": img_url,
        }

    def get(self, request, qr_id):
        qr = get_object_or_404(QrCode, pk=qr_id)
        config = getattr(qr, "configurazione_minigioco", None)
        if not config:
            return Response(
                {
                    "qr_id": qr.id,
                    "config": None,
                }
            )
        return Response({"qr_id": qr.id, "config": self._serialize(config, request)})

    @transaction.atomic
    def put(self, request, qr_id):
        qr = get_object_or_404(QrCode, pk=qr_id)
        config, _created = MinigiocoQrConfig.objects.get_or_create(
            qr_code=qr,
            defaults={
                "tipi_abilitati": list(MinigiocoQrConfig.TIPI_DEFAULT),
                "difficolta_min": 1,
                "difficolta": 4,
            },
        )

        data = request.data
        if "sezione_attiva" in data:
            config.sezione_attiva = data.get("sezione_attiva") in (True, "true", "1", 1, "on")
        if "attivo" in data:
            config.attivo = data.get("attivo") in (True, "true", "1", 1, "on")
        if "usa_biblioteca_se_vuota" in data:
            config.usa_biblioteca_se_vuota = data.get("usa_biblioteca_se_vuota") in (
                True,
                "true",
                "1",
                1,
                "on",
            )
        if "usa_default_pagina" in data:
            config.usa_default_pagina = data.get("usa_default_pagina") in (
                True,
                "true",
                "1",
                1,
                "on",
            )
        if "tipi_abilitati" in data:
            import json

            raw_tipi = data.get("tipi_abilitati")
            if isinstance(raw_tipi, str):
                try:
                    raw_tipi = json.loads(raw_tipi) if raw_tipi.strip() else []
                except json.JSONDecodeError:
                    return Response(
                        {"error": "tipi_abilitati JSON non valido."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            if isinstance(raw_tipi, list):
                tipi = [str(t).strip() for t in raw_tipi if str(t).strip() in dict(MinigiocoQrConfig.TIPO_CHOICES)]
                if tipi:
                    config.tipi_abilitati = tipi
        if "difficolta" in data:
            try:
                config.difficolta = max(1, min(4, int(data.get("difficolta"))))
            except (TypeError, ValueError):
                pass
        if "pattern_id" in data or "pattern" in data:
            raw_pat = data.get("pattern_id", data.get("pattern"))
            if raw_pat in (None, "", "null", "none"):
                config.pattern = None
            else:
                pattern = MinigiocoPattern.objects.filter(pk=raw_pat).first()
                if not pattern:
                    return Response(
                        {"error": "pattern non trovato."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                config.pattern = pattern
        if "esclusioni_minigioco" in data:
            parsed = self._parse_json_list(data.get("esclusioni_minigioco"))
            if parsed is None:
                return Response(
                    {"error": "esclusioni_minigioco JSON non valido."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            config.esclusioni_minigioco = self._sanitize_gruppi_requisiti(parsed)
        if "regole_difficolta" in data:
            parsed = self._parse_json_list(data.get("regole_difficolta"))
            if parsed is None:
                return Response(
                    {"error": "regole_difficolta JSON non valido."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            config.regole_difficolta = self._sanitize_regole_difficolta(parsed)
        if "messaggio_pre" in data:
            config.messaggio_pre = str(data.get("messaggio_pre") or "")
        if "messaggio_vittoria" in data:
            config.messaggio_vittoria = str(data.get("messaggio_vittoria") or "")
        if "timer_secondi" in data:
            raw = data.get("timer_secondi")
            if raw in (None, "", "null"):
                config.timer_secondi = None
            else:
                try:
                    config.timer_secondi = max(1, int(raw))
                except (TypeError, ValueError):
                    pass
        if "timer_scadenza_azione" in data:
            az = str(data.get("timer_scadenza_azione") or "").strip()
            if az in dict(MinigiocoQrConfig.TIMER_SAZIONE_CHOICES):
                config.timer_scadenza_azione = az
        if "modalita_sblocco" in data:
            mod = str(data.get("modalita_sblocco") or "").strip()
            if mod in dict(MinigiocoQrConfig.SBLOCCO_CHOICES):
                config.modalita_sblocco = mod
        if "sblocco_secondi" in data:
            raw = data.get("sblocco_secondi")
            if raw in (None, "", "null"):
                config.sblocco_secondi = None
            else:
                try:
                    config.sblocco_secondi = max(1, int(raw))
                except (TypeError, ValueError):
                    pass
        if config.modalita_sblocco == MinigiocoQrConfig.SBLOCCO_TEMPORANEO:
            if not config.sblocco_secondi:
                return Response(
                    {"error": "sblocco_secondi obbligatorio con modalità temporaneo."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        if "requisiti_attivazione" in data:
            import json

            raw_req = data.get("requisiti_attivazione")
            if isinstance(raw_req, str):
                try:
                    raw_req = json.loads(raw_req) if raw_req.strip() else []
                except json.JSONDecodeError:
                    return Response(
                        {"error": "requisiti_attivazione JSON non valido."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            if isinstance(raw_req, list):
                config.requisiti_attivazione = raw_req
        if "messaggio_accesso_negato" in data:
            config.messaggio_accesso_negato = str(data.get("messaggio_accesso_negato") or "")
        if "rimuovi_immagine" in data and data.get("rimuovi_immagine") in (True, "true", "1", 1):
            if config.immagine:
                config.immagine.delete(save=False)
            config.immagine = None
        if request.FILES.get("immagine"):
            config.immagine = request.FILES["immagine"]

        config.save()
        return Response({"qr_id": qr.id, "config": self._serialize(config, request)})


class StaffMinigiocoBibliotecaView(APIView):
    """GET elenco libreria immagini minigioco (staff)."""

    permission_classes = [IsStaffOrMaster]

    def get(self, request):
        from personaggi.minigioco_biblioteca import (
            BIBLIOTECA_TARGET,
            biblioteca_immagine_count,
            openverse_config_status,
        )

        rows = MinigiocoBibliotecaImmagine.objects.order_by("-aggiunta_at")[:120]
        items = []
        for row in rows:
            img_url = None
            if row.immagine:
                try:
                    img_url = request.build_absolute_uri(row.immagine.url)
                except Exception:
                    img_url = None
            items.append(
                {
                    "id": str(row.id),
                    "titolo": row.titolo,
                    "autore": row.autore,
                    "licenza": row.licenza,
                    "fonte": row.fonte,
                    "immagine_url": img_url,
                    "source_page_url": row.source_page_url,
                }
            )
        ultima = MinigiocoBibliotecaImmagine.objects.order_by("-aggiunta_at").first()
        return Response(
            {
                "count": biblioteca_immagine_count(),
                "target": BIBLIOTECA_TARGET,
                "ultimo_aggiornamento": ultima.aggiunta_at.isoformat() if ultima else None,
                "openverse": openverse_config_status(),
                "items": items,
            }
        )


class StaffMinigiocoOpenverseSalvaView(APIView):
    """POST salva credenziali Openverse (dopo registrazione dal browser o incolla manuale)."""

    permission_classes = [IsStaffOrMaster]

    def post(self, request):
        from personaggi.minigioco_biblioteca import salva_openverse_credenziali

        result = salva_openverse_credenziali(
            client_id=(request.data.get("client_id") or "").strip(),
            client_secret=(request.data.get("client_secret") or "").strip(),
            name=(request.data.get("name") or "").strip(),
            description=(request.data.get("description") or "").strip(),
            email=(request.data.get("email") or "").strip(),
            api_message=(request.data.get("api_message") or "").strip(),
        )
        if not result.get("ok"):
            return Response(result, status=status.HTTP_400_BAD_REQUEST)
        return Response(result, status=status.HTTP_200_OK)


class StaffMinigiocoOpenverseRegistraView(APIView):
    """POST registra app OAuth su Openverse e salva credenziali sul nodo."""

    permission_classes = [IsStaffOrMaster]

    def post(self, request):
        from personaggi.minigioco_biblioteca import registra_openverse_app

        result = registra_openverse_app(
            name=(request.data.get("name") or "").strip(),
            description=(request.data.get("description") or "").strip(),
            email=(request.data.get("email") or "").strip(),
        )
        if not result.get("ok"):
            return Response(result, status=status.HTTP_400_BAD_REQUEST)
        return Response(result, status=status.HTTP_201_CREATED)


class StaffMinigiocoOpenverseVerificaView(APIView):
    """POST verifica token OAuth e ricerca immagini Openverse."""

    permission_classes = [IsStaffOrMaster]

    def post(self, request):
        from personaggi.minigioco_biblioteca import verifica_openverse_connessione

        result = verifica_openverse_connessione()
        if not result.get("ok"):
            return Response(result, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response(result, status=status.HTTP_200_OK)


class StaffMinigiocoBibliotecaAggiornaView(APIView):
    """POST scarica ~100 immagini open license da Openverse."""

    permission_classes = [IsStaffOrMaster]

    def post(self, request):
        from personaggi.minigioco_biblioteca import BIBLIOTECA_TARGET, aggiorna_biblioteca_immagini

        raw_target = request.data.get("target")
        try:
            target = max(10, min(150, int(raw_target))) if raw_target not in (None, "") else BIBLIOTECA_TARGET
        except (TypeError, ValueError):
            target = BIBLIOTECA_TARGET

        try:
            result = aggiorna_biblioteca_immagini(target=target)
        except Exception as exc:
            return Response(
                {"ok": False, "error": str(exc)},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if not result.get("ok"):
            return Response(
                result,
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(result, status=status.HTTP_200_OK)


class PersonaggioStaffPagination(PageNumberPagination):
    page_size = 40
    page_size_query_param = 'page_size'
    max_page_size = 200


class PersonaggioStaffViewSet(viewsets.ModelViewSet):
    """
    Hub staff per personaggi: lista leggera con filtri, dettaglio completo in modale.
    """

    permission_classes = [IsStaffOrMaster]
    pagination_class = PersonaggioStaffPagination
    http_method_names = ['get', 'patch', 'post', 'head', 'options']

    def _staff_personaggi_queryset(self):
        from personaggi.views import _can_operate_in_campaign, _get_default_campaign

        user = self.request.user
        active_campaign = _get_active_campaign(self.request)
        default_campaign = _get_default_campaign()

        membership_qs = PersonaggioCarrieraMembership.objects.filter(
            data_a__isnull=True
        ).select_related('carriera', 'carica', 'tipo_carriera')

        qr_sub = QrCode.objects.filter(vista_id=OuterRef('pk')).values('id')[:1]

        qs = (
            Personaggio.objects.select_related(
                'tipologia', 'proprietario', 'era', 'prefettura', 'campagna', 'social_profile'
            )
            .prefetch_related(
                Prefetch('carriere_membership', queryset=membership_qs, to_attr='_prefetched_membership'),
            )
            .annotate(qrcode_id_ann=Subquery(qr_sub))
        )

        if active_campaign and default_campaign and active_campaign.id != default_campaign.id:
            qs = qs.filter(
                Q(campagna=active_campaign) | Q(campagna=default_campaign, tipologia__giocante=False)
            )
        elif active_campaign:
            qs = qs.filter(campagna=active_campaign)

        if not user.is_superuser and not _can_operate_in_campaign(
            user, active_campaign, needs_master=True
        ):
            return Personaggio.objects.none()

        params = self.request.query_params
        tipo = (params.get('tipo') or 'all').lower()
        if tipo == 'pg':
            qs = qs.filter(tipologia__giocante=True)
        elif tipo == 'png':
            qs = qs.filter(tipologia__giocante=False)

        q = (params.get('q') or '').strip()
        if q:
            qs = qs.filter(
                Q(nome__icontains=q)
                | Q(proprietario__username__icontains=q)
                | Q(proprietario__first_name__icontains=q)
                | Q(proprietario__last_name__icontains=q)
                | Q(costume__icontains=q)
            )

        era_id = params.get('era')
        if era_id:
            qs = qs.filter(era_id=era_id)

        carriera_id = params.get('carriera') or params.get('korp')
        if carriera_id:
            qs = qs.filter(
                carriere_membership__carriera_id=carriera_id,
                carriere_membership__data_a__isnull=True,
            )

        evento_id = (params.get('evento') or '').strip()
        if evento_id:
            try:
                qs = qs.filter(eventi_partecipati__id=int(evento_id))
            except (TypeError, ValueError):
                return Personaggio.objects.none()

        morto = (params.get('morto') or 'vivo').lower()
        if morto == 'vivo':
            qs = qs.filter(data_morte__isnull=True)
        elif morto == 'morto':
            qs = qs.filter(data_morte__isnull=False)

        return qs.distinct().order_by('nome')

    def get_queryset(self):
        return self._staff_personaggi_queryset()

    @action(detail=False, methods=['get'], url_path='eventi-opzioni')
    def eventi_opzioni(self, request):
        """Eventi per il filtro «Iscritti all'evento» (fonte: ``Evento.partecipanti``)."""
        from gestione_plot.models import Evento

        rows = list(
            Evento.objects.annotate(iscritti=Count('partecipanti', distinct=True))
            .order_by('-data_inizio')
            .values('id', 'titolo', 'data_inizio', 'data_fine', 'iscritti')[:300]
        )
        return Response(rows)

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return PersonaggioStaffDetailSerializer
        return PersonaggioStaffListSerializer

    def get_object(self):
        obj = super().get_object()
        obj.carriere_membership_active = list(
            PersonaggioCarrieraMembership.objects.filter(
                personaggio=obj, data_a__isnull=True
            ).select_related('carriera', 'carica', 'tipo_carriera').order_by('-data_da')
        )
        obj._prefetched_qrcode = list(QrCode.objects.filter(vista_id=obj.pk)[:1])
        obj.sync_recuperi_automatici()
        obj._staff_movimenti_credito = list(obj.movimenti_credito.order_by('-data')[:20])
        obj._staff_movimenti_pc = list(obj.movimenti_pc.order_by('-data')[:20])
        return obj

    def _serialize_detail(self, instance, request):
        serializer = PersonaggioStaffDetailSerializer(instance, context={'request': request})
        data = serializer.data
        data['movimenti_credito'] = CreditoMovimentoSerializer(
            instance._staff_movimenti_credito, many=True
        ).data
        data['movimenti_pc'] = PuntiCaratteristicaMovimentoListSerializer(
            instance._staff_movimenti_pc, many=True
        ).data
        return data

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        return Response(self._serialize_detail(instance, request))

    def partial_update(self, request, *args, **kwargs):
        personaggio = self.get_object()
        allowed = {
            'nome', 'testo', 'costume', 'note_master', 'watch_enabled',
            'prestigio', 'badge_instafame', 'era', 'prefettura',
            'prefettura_esterna', 'tipologia', 'impostazioni_ui',
            'punti_luminosi', 'punti_oscuri', 'punti_grigi',
            'foto_trucco', 'foto_outfit', 'clear_foto_trucco', 'clear_foto_outfit',
            'png_tag_instafame', 'png_chiamabile',
            'png_destinatario_messaggi', 'png_pubblica_instafame',
        }
        payload = {k: v for k, v in request.data.items() if k in allowed}
        from personaggi.png_presenza_social import personaggio_e_png

        flag_png = {
            'png_tag_instafame', 'png_chiamabile',
            'png_destinatario_messaggi', 'png_pubblica_instafame',
        }
        if flag_png.intersection(payload) and not personaggio_e_png(personaggio):
            return Response(
                {'detail': 'Per i PG tag, chiamate, messaggi e pubblicazione InstaFame sono sempre attivi.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        for key in ('foto_trucco', 'foto_outfit'):
            if key in request.FILES:
                payload[key] = request.FILES[key]
        if not payload and not any(k in request.FILES for k in ('foto_trucco', 'foto_outfit')):
            clear_flags = (
                str(request.data.get('clear_foto_trucco', '')).lower() in ('1', 'true', 'yes')
                or str(request.data.get('clear_foto_outfit', '')).lower() in ('1', 'true', 'yes')
            )
            if not clear_flags:
                return Response({'detail': 'Nessun campo aggiornabile.'}, status=status.HTTP_400_BAD_REQUEST)

        serializer = PersonaggioStaffDetailSerializer(
            personaggio, data=payload, partial=True, context={'request': request}
        )
        serializer.is_valid(raise_exception=True)

        from personaggi.views import _is_master_in_campaign
        user = request.user
        changing_era = any(k in payload for k in ('era', 'prefettura', 'prefettura_esterna'))
        if changing_era and not (user.is_superuser or _is_master_in_campaign(user, personaggio.campagna)):
            return Response(
                {'detail': 'Solo i master possono modificare Era/Prefettura.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        if changing_era and not personaggio.can_edit_era_prefettura():
            if not (user.is_superuser or _is_master_in_campaign(user, personaggio.campagna)):
                return Response(
                    {'detail': 'Era/Prefettura bloccate dopo l\'inizio del primo evento.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        with transaction.atomic():
            personaggio = serializer.save()
            from personaggi.serializers import _apply_personaggio_costume_photo_clears
            _apply_personaggio_costume_photo_clears(personaggio, request)
            if changing_era:
                try:
                    personaggio.assegna_era_e_prefettura(
                        era=personaggio.era,
                        prefettura=personaggio.prefettura,
                        prefettura_esterna=personaggio.prefettura_esterna,
                        force=bool(user.is_superuser or _is_master_in_campaign(user, personaggio.campagna)),
                    )
                except Exception as exc:
                    return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return self.retrieve(request, *args, **kwargs)

    @action(
        detail=True,
        methods=['patch'],
        url_path='social-profile',
        parser_classes=[MultiPartParser, FormParser, JSONParser],
    )
    def patch_social_profile(self, request, pk=None):
        from social.models import SocialProfile
        from social.serializers import SocialProfileStaffSerializer

        personaggio = self.get_object()
        profile, _ = SocialProfile.objects.select_related(
            "personaggio",
            "personaggio__era",
            "personaggio__prefettura",
            "personaggio__prefettura__regione",
            "personaggio__segno_zodiacale",
        ).get_or_create(personaggio=personaggio)

        payload = {}
        for key in ("nickname", "descrizione", "professioni", "firma_testo"):
            if key in request.data:
                payload[key] = request.data.get(key)
        if "foto_principale" in request.FILES:
            payload["foto_principale"] = request.FILES["foto_principale"]
        if "firma_banner" in request.FILES:
            payload["firma_banner"] = request.FILES["firma_banner"]

        clear_foto = str(request.data.get("clear_foto_principale", "")).lower() in ("1", "true", "yes")
        clear_firma = str(request.data.get("clear_firma_banner", "")).lower() in ("1", "true", "yes")

        if not payload and not clear_foto and not clear_firma:
            return Response({"detail": "Nessun campo aggiornabile."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = SocialProfileStaffSerializer(
            profile, data=payload, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            serializer.save()
            update_fields = ["updated_at"]
            if clear_foto:
                if profile.foto_principale:
                    profile.foto_principale.delete(save=False)
                profile.foto_principale = None
                update_fields.append("foto_principale")
            if clear_firma:
                if profile.firma_banner:
                    profile.firma_banner.delete(save=False)
                profile.firma_banner = None
                update_fields.append("firma_banner")
            if len(update_fields) > 1:
                profile.save(update_fields=update_fields)

        profile.refresh_from_db()
        return Response(
            SocialProfileStaffSerializer(profile, context={"request": request}).data
        )

    @action(detail=True, methods=['post'], url_path='add-resources')
    def add_resources(self, request, pk=None):
        personaggio = self.get_object()
        tipo = request.data.get('tipo')
        reason = request.data.get('reason', 'Intervento Staff')
        try:
            amount = int(request.data.get('amount', 0))
        except (ValueError, TypeError):
            return Response({'error': 'Importo non valido'}, status=status.HTTP_400_BAD_REQUEST)
        if amount == 0:
            return Response({'error': "L'importo non può essere zero"}, status=status.HTTP_400_BAD_REQUEST)
        if tipo == 'crediti':
            from personaggi.economia_crediti import CONTO_CORRENTE, CONTO_DEPOSITO, normalize_conto

            # Default CORRENTE se omesso (compat UI «Crediti»); il client può passare DEPOSITO.
            conto = normalize_conto(request.data.get("conto") or CONTO_CORRENTE)
            personaggio.modifica_crediti(amount, reason, conto=conto)
            val = (
                float(personaggio.crediti_deposito)
                if conto == CONTO_DEPOSITO
                else float(personaggio.crediti_corrente)
            )
        elif tipo == 'pc':
            personaggio.modifica_pc(amount, reason)
            val = personaggio.punti_caratteristica
        else:
            return Response({'error': 'Tipo risorsa non valido'}, status=status.HTTP_400_BAD_REQUEST)
        return Response({
            'status': 'success',
            'new_val': val,
            'crediti_corrente': str(personaggio.crediti_corrente),
            'crediti_deposito': str(personaggio.crediti_deposito),
            'crediti': str(personaggio.crediti),
            'msg': 'Risorse aggiornate',
        })

    @action(detail=True, methods=['get', 'post'], url_path='riserva-scommesse')
    def riserva_scommesse(self, request, pk=None):
        """GET: saldo riserva + ultime puntate. POST: delta o valore assoluto."""
        from decimal import Decimal, InvalidOperation

        from personaggi.economia_crediti import saldo_deposito
        from personaggi.scommesse_models import PuntataScommessa
        from personaggi.serializers_scommesse import PuntataScommessaSerializer

        personaggio = self.get_object()

        if request.method == 'GET':
            puntate = (
                PuntataScommessa.objects.filter(personaggio=personaggio)
                .select_related("calendario__sport", "codice")
                .prefetch_related(
                    "selezioni__incontro__squadra_casa",
                    "selezioni__incontro__squadra_trasferta",
                )
                .order_by("-created_at")[:40]
            )
            ctx = {"personaggio": personaggio, "staff_view": True}
            return Response({
                "riserva": str(saldo_deposito(personaggio)),
                "crediti": personaggio.crediti,
                "puntate": PuntataScommessaSerializer(puntate, many=True, context=ctx).data,
            })

        motivo = (request.data.get("motivo") or "Intervento staff riserva scommesse").strip()
        if not motivo:
            return Response({"error": "Motivo obbligatorio."}, status=status.HTTP_400_BAD_REQUEST)

        mode = (request.data.get("mode") or "delta").strip().lower()
        try:
            if mode == "set":
                raw = request.data.get("valore")
                if raw in (None, ""):
                    return Response({"error": "valore obbligatorio per mode=set."}, status=status.HTTP_400_BAD_REQUEST)
                valore = Decimal(str(raw))
                personaggio.imposta_riserva_scommesse(valore, motivo)
            elif mode == "delta":
                raw = request.data.get("delta", request.data.get("amount"))
                if raw in (None, ""):
                    return Response({"error": "delta obbligatorio."}, status=status.HTTP_400_BAD_REQUEST)
                delta = Decimal(str(raw))
                if delta == 0:
                    return Response({"error": "delta non può essere zero."}, status=status.HTTP_400_BAD_REQUEST)
                personaggio.modifica_riserva_scommesse(delta, motivo)
            else:
                return Response({"error": "mode non valido (delta|set)."}, status=status.HTTP_400_BAD_REQUEST)
        except (InvalidOperation, TypeError, ValueError):
            return Response({"error": "Importo non valido."}, status=status.HTTP_400_BAD_REQUEST)

        personaggio.refresh_from_db()
        return Response({
            "status": "success",
            "riserva": str(saldo_deposito(personaggio)),
            "detail": self._serialize_detail(personaggio, request),
        })

    @action(detail=True, methods=['post'], url_path='assegna-abilita')
    def assegna_abilita(self, request, pk=None):
        """Assegna un'abilità con le stesse regole dell'acquisto giocatore (costi inclusi)."""
        from personaggi.abilita_personaggio_ops import acquisisci_abilita_personaggio

        personaggio = self.get_object()
        abilita_id = request.data.get('abilita_id')
        motivo = (request.data.get('motivo') or 'Assegnazione manuale staff').strip()
        if not abilita_id:
            return Response({'detail': 'abilita_id obbligatorio.'}, status=status.HTTP_400_BAD_REQUEST)

        result = acquisisci_abilita_personaggio(
            personaggio,
            abilita_id,
            request,
            staff=True,
            motivo_staff=motivo,
        )
        if not result.ok:
            return Response({'detail': result.error}, status=status.HTTP_400_BAD_REQUEST)
        return Response(self._serialize_detail(result.personaggio, request))

    @action(detail=True, methods=['post'], url_path='rimuovi-abilita')
    def rimuovi_abilita(self, request, pk=None):
        """Revoca un'abilità con validazioni giocatore e rimborso PC/crediti."""
        from personaggi.abilita_personaggio_ops import revoca_abilita_personaggio

        personaggio = self.get_object()
        abilita_id = request.data.get('abilita_id')
        motivo = (request.data.get('motivo') or 'Rimozione manuale staff').strip()
        if not abilita_id:
            return Response({'detail': 'abilita_id obbligatorio.'}, status=status.HTTP_400_BAD_REQUEST)

        result = revoca_abilita_personaggio(
            personaggio,
            abilita_id,
            staff=True,
            motivo_staff=motivo,
        )
        if not result.ok:
            status_code = status.HTTP_400_BAD_REQUEST
            if result.error and (
                'automaticamente' in result.error
                or 'prerequisito' in result.error
                or 'non revocabile' in result.error.lower()
            ):
                status_code = status.HTTP_403_FORBIDDEN
            return Response({'detail': result.error}, status=status_code)
        return Response(self._serialize_detail(result.personaggio, request))

    @action(detail=True, methods=['get'], url_path='tecniche-catalogo')
    def tecniche_catalogo(self, request, pk=None):
        """Elenco compatto di infusioni/tessiture/cerimoniali non ancora posseduti."""
        from personaggi.tecniche_personaggio_ops import (
            TipoTecnicaNonValido,
            catalogo_tecniche_per_staff,
        )

        personaggio = self.get_object()
        tipo = request.query_params.get('tipo') or ''
        try:
            rows = catalogo_tecniche_per_staff(
                personaggio,
                tipo,
                request,
                q=request.query_params.get('q') or '',
            )
        except TipoTecnicaNonValido as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(rows)

    @action(detail=True, methods=['post'], url_path='assegna-tecnica')
    def assegna_tecnica(self, request, pk=None):
        """Assegna un'infusione, tessitura o cerimoniale (acquisto con regole, oppure omaggio)."""
        from personaggi.tecniche_personaggio_ops import (
            TipoTecnicaNonValido,
            acquisisci_tecnica_personaggio,
        )

        personaggio = self.get_object()
        tecnica_id = request.data.get('tecnica_id')
        tipo = request.data.get('tipo')
        motivo = (request.data.get('motivo') or 'Assegnazione tecnica staff').strip()
        omaggio = request.data.get('omaggio') in (True, 'true', '1', 1, 'si', 'sì')
        if not tecnica_id:
            return Response({'detail': 'tecnica_id obbligatorio.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            result = acquisisci_tecnica_personaggio(
                personaggio,
                tipo,
                tecnica_id,
                request,
                omaggio=omaggio,
                motivo_staff=motivo,
            )
        except TipoTecnicaNonValido as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if not result.ok:
            return Response({'detail': result.error}, status=result.status)
        fresco = self.get_object()
        return Response(self._serialize_detail(fresco, request))

    @action(detail=True, methods=['post'], url_path='rimuovi-tecnica')
    def rimuovi_tecnica(self, request, pk=None):
        """Revoca una tecnica posseduta. Rimborsa i crediti pagati; ignora il blocco evento."""
        from personaggi.tecniche_personaggio_ops import (
            TipoTecnicaNonValido,
            revoca_tecnica_personaggio,
        )

        personaggio = self.get_object()
        tecnica_id = request.data.get('tecnica_id')
        tipo = request.data.get('tipo')
        motivo = (request.data.get('motivo') or 'Revoca tecnica staff').strip()
        if not tecnica_id:
            return Response({'detail': 'tecnica_id obbligatorio.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            result = revoca_tecnica_personaggio(
                personaggio,
                tipo,
                tecnica_id,
                motivo_staff=motivo,
            )
        except TipoTecnicaNonValido as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if not result.ok:
            return Response({'detail': result.error}, status=result.status)
        fresco = self.get_object()
        return Response(self._serialize_detail(fresco, request))

    @action(detail=True, methods=['post'], url_path='assegna-modello-aura')
    def assegna_modello_aura(self, request, pk=None):
        """Assegna o sostituisce il modello di aura per un'aura (intervento staff)."""
        from personaggi.models import ModelloAura, PersonaggioModelloAura

        personaggio = self.get_object()
        modello_id = request.data.get('modello_aura_id') or request.data.get('modello_id')
        motivo = (request.data.get('motivo') or 'Assegnazione modello aura staff').strip()
        if not modello_id:
            return Response({'detail': 'modello_aura_id obbligatorio.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            modello = ModelloAura.objects.select_related('aura').get(pk=modello_id)
        except ModelloAura.DoesNotExist:
            return Response({'detail': 'Modello aura non trovato.'}, status=status.HTTP_404_NOT_FOUND)

        with transaction.atomic():
            existing = PersonaggioModelloAura.objects.filter(
                personaggio=personaggio,
                modello_aura__aura_id=modello.aura_id,
            ).select_related('modello_aura').first()
            if existing:
                old_nome = existing.modello_aura.nome
                existing.delete()
                personaggio.aggiungi_log(
                    f"Staff: rimosso modello aura «{old_nome}» per {modello.aura.nome} ({motivo})."
                )
            PersonaggioModelloAura.objects.create(personaggio=personaggio, modello_aura=modello)
            personaggio.aggiungi_log(
                f"Staff: assegnato modello aura «{modello.nome}» per {modello.aura.nome} ({motivo})."
            )

        personaggio.refresh_from_db()
        return Response(self._serialize_detail(personaggio, request))

    @action(detail=True, methods=['post'], url_path='rimuovi-modello-aura')
    def rimuovi_modello_aura(self, request, pk=None):
        """Rimuove il modello di aura scelto per un'aura."""
        from personaggi.models import PersonaggioModelloAura

        personaggio = self.get_object()
        aura_id = request.data.get('aura_id')
        modello_id = request.data.get('modello_aura_id') or request.data.get('modello_id')
        motivo = (request.data.get('motivo') or 'Rimozione modello aura staff').strip()

        qs = PersonaggioModelloAura.objects.filter(personaggio=personaggio).select_related(
            'modello_aura', 'modello_aura__aura'
        )
        if modello_id:
            qs = qs.filter(modello_aura_id=modello_id)
        elif aura_id:
            qs = qs.filter(modello_aura__aura_id=aura_id)
        else:
            return Response(
                {'detail': 'Specificare aura_id o modello_aura_id.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        removed = list(qs)
        if not removed:
            return Response({'detail': 'Nessun modello aura da rimuovere.'}, status=status.HTTP_404_NOT_FOUND)

        with transaction.atomic():
            for row in removed:
                personaggio.aggiungi_log(
                    f"Staff: rimosso modello aura «{row.modello_aura.nome}» "
                    f"per {row.modello_aura.aura.nome} ({motivo})."
                )
                row.delete()

        personaggio.refresh_from_db()
        return Response(self._serialize_detail(personaggio, request))

    @action(detail=True, methods=['post'], url_path='crea-oggetto-da-base')
    def crea_oggetto_da_base(self, request, pk=None):
        """Crea un'istanza Oggetto da OggettoBase e la mette nell'inventario del personaggio."""
        personaggio = self.get_object()
        oggetto_base_id = request.data.get('oggetto_base_id')
        motivo = (request.data.get('motivo') or 'Assegnazione staff').strip()
        if not oggetto_base_id:
            return Response({'detail': 'oggetto_base_id obbligatorio.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            template = OggettoBase.objects.get(pk=oggetto_base_id)
        except OggettoBase.DoesNotExist:
            return Response({'detail': 'Oggetto base non trovato.'}, status=status.HTTP_404_NOT_FOUND)
        if not _campaign_feature_filter(
            request, OggettoBase.objects.filter(pk=template.pk), FEATURE_OGGETTI_BASE
        ).exists():
            return Response({'detail': 'Template non disponibile per la campagna attiva.'}, status=status.HTTP_403_FORBIDDEN)
        with transaction.atomic():
            nuovo = GestioneCraftingService.crea_istanza_da_oggetto_base(template, personaggio)
            personaggio.aggiungi_log(f"Ricevuto oggetto «{nuovo.nome}» ({motivo}).")
        return Response({
            'id': nuovo.id,
            'nome': nuovo.nome,
            'tipo_oggetto': nuovo.tipo_oggetto,
            'detail': f'Istanza «{nuovo.nome}» creata nell\'inventario di {personaggio.nome}.',
        }, status=status.HTTP_201_CREATED)

    def _oggetto_in_inventario_personaggio(self, personaggio, oggetto):
        inv = oggetto.inventario_corrente
        return inv is not None and inv.pk == personaggio.inventario_ptr_id

    @action(detail=True, methods=['post'], url_path='aggiungi-oggetto')
    def aggiungi_oggetto(self, request, pk=None):
        """Sposta un'istanza Oggetto esistente nell'inventario del personaggio."""
        personaggio = self.get_object()
        oggetto_id = request.data.get('oggetto_id')
        motivo = (request.data.get('motivo') or 'Assegnazione staff').strip()
        if not oggetto_id:
            return Response({'detail': 'oggetto_id obbligatorio.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            oggetto = Oggetto.objects.get(pk=oggetto_id)
        except Oggetto.DoesNotExist:
            return Response({'detail': 'Oggetto non trovato.'}, status=status.HTTP_404_NOT_FOUND)
        with transaction.atomic():
            oggetto.sposta_in_inventario(personaggio)
            personaggio.aggiungi_log(f"Ricevuto oggetto «{oggetto.nome}» ({motivo}).")
        return Response({
            'id': oggetto.id,
            'nome': oggetto.nome,
            'detail': f'«{oggetto.nome}» aggiunto all\'inventario di {personaggio.nome}.',
        })

    @action(detail=True, methods=['post'], url_path='rimuovi-oggetto')
    def rimuovi_oggetto(self, request, pk=None):
        """Toglie l'oggetto dall'inventario del personaggio (senza cancellarlo)."""
        personaggio = self.get_object()
        oggetto_id = request.data.get('oggetto_id')
        motivo = (request.data.get('motivo') or 'Rimozione staff').strip()
        if not oggetto_id:
            return Response({'detail': 'oggetto_id obbligatorio.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            oggetto = Oggetto.objects.get(pk=oggetto_id)
        except Oggetto.DoesNotExist:
            return Response({'detail': 'Oggetto non trovato.'}, status=status.HTTP_404_NOT_FOUND)
        if not self._oggetto_in_inventario_personaggio(personaggio, oggetto):
            return Response(
                {'detail': 'L\'oggetto non è nell\'inventario di questo personaggio.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        with transaction.atomic():
            oggetto.sposta_in_inventario(None)
            personaggio.aggiungi_log(f"Oggetto «{oggetto.nome}» rimosso dall'inventario ({motivo}).")
        return Response({'detail': f'«{oggetto.nome}» rimosso dall\'inventario (oggetto conservato).'})

    @action(detail=True, methods=['post'], url_path='distruggi-oggetto')
    def distruggi_oggetto(self, request, pk=None):
        """Elimina definitivamente un'istanza Oggetto dall'inventario del personaggio."""
        personaggio = self.get_object()
        oggetto_id = request.data.get('oggetto_id')
        motivo = (request.data.get('motivo') or 'Distruzione staff').strip()
        if not oggetto_id:
            return Response({'detail': 'oggetto_id obbligatorio.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            oggetto = Oggetto.objects.get(pk=oggetto_id)
        except Oggetto.DoesNotExist:
            return Response({'detail': 'Oggetto non trovato.'}, status=status.HTTP_404_NOT_FOUND)
        if not self._oggetto_in_inventario_personaggio(personaggio, oggetto):
            return Response(
                {'detail': 'L\'oggetto non è nell\'inventario di questo personaggio.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        nome = oggetto.nome
        with transaction.atomic():
            if oggetto.is_equipaggiato:
                oggetto.is_equipaggiato = False
                oggetto.slot_equip = None
                oggetto.save(update_fields=['is_equipaggiato', 'slot_equip', 'updated_at'])
            oggetto.sposta_in_inventario(None)
            oggetto.delete()
            personaggio.aggiungi_log(f"Oggetto «{nome}» distrutto ({motivo}).")
        return Response({'detail': f'«{nome}» eliminato definitivamente.'})

    @action(detail=True, methods=['post'], url_path='crea-oggetto-da-infusione')
    def crea_oggetto_da_infusione(self, request, pk=None):
        """Crea un'istanza da Infusione nell'inventario del personaggio."""
        from personaggi.staff_oggetti_ufficio import crea_istanza_da_infusione_staff

        personaggio = self.get_object()
        infusione_id = request.data.get('infusione_id')
        if not infusione_id:
            return Response({'detail': 'infusione_id obbligatorio.'}, status=status.HTTP_400_BAD_REQUEST)
        infusione = Infusione.objects.filter(pk=infusione_id).first()
        if infusione is None:
            return Response({'detail': 'Infusione non trovata.'}, status=status.HTTP_404_NOT_FOUND)
        if not _campaign_feature_filter(
            request, Infusione.objects.filter(pk=infusione.pk), FEATURE_INFUSIONI
        ).exists():
            return Response(
                {'detail': 'Infusione non disponibile per la campagna attiva.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        risultato = _esegui_azione_oggetti_staff(
            lambda: crea_istanza_da_infusione_staff(
                infusione,
                personaggio=personaggio,
                nome=request.data.get('nome'),
                slot_corpo=request.data.get('slot_corpo'),
                oggetto_ospite_id=request.data.get('oggetto_ospite_id'),
                motivo=request.data.get('motivo') or '',
            )
        )
        if isinstance(risultato, Response):
            return risultato
        return Response(risultato, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='monta-potenziamento')
    def monta_potenziamento(self, request, pk=None):
        """Monta d'ufficio una materia o mod su un oggetto fisico dello stesso personaggio."""
        from personaggi.staff_oggetti_ufficio import monta_potenziamento_staff

        personaggio = self.get_object()
        risultato = _esegui_azione_oggetti_staff(
            lambda: monta_potenziamento_staff(
                personaggio,
                request.data.get('componente_id'),
                request.data.get('oggetto_ospite_id'),
                motivo=request.data.get('motivo') or '',
            )
        )
        if isinstance(risultato, Response):
            return risultato
        return Response(risultato)

    @action(detail=True, methods=['post'], url_path='smonta-potenziamento')
    def smonta_potenziamento(self, request, pk=None):
        """Smonta d'ufficio una materia o mod e la rimette nell'inventario."""
        from personaggi.staff_oggetti_ufficio import smonta_potenziamento_staff

        personaggio = self.get_object()
        risultato = _esegui_azione_oggetti_staff(
            lambda: smonta_potenziamento_staff(
                personaggio,
                request.data.get('componente_id'),
                motivo=request.data.get('motivo') or '',
            )
        )
        if isinstance(risultato, Response):
            return risultato
        return Response(risultato)

    def _consumabili_staff_response(self, request, messaggio, http_status=status.HTTP_200_OK):
        fresco = self.get_object()
        data = self._serialize_detail(fresco, request)
        data['messaggio'] = messaggio
        return Response(data, status=http_status)

    def _errore_consumabile_staff(self, exc):
        from personaggi.staff_consumabili import messaggio_validazione

        return Response({'detail': messaggio_validazione(exc)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['get'], url_path='catalogo-tessiture')
    def catalogo_tessiture(self, request, pk=None):
        """Tessiture della campagna, per creare consumabili d'ufficio."""
        from personaggi.staff_consumabili import catalogo_tessiture_per_consumabili

        self.get_object()
        return Response(catalogo_tessiture_per_consumabili(request))

    @action(detail=True, methods=['post'], url_path='aggiungi-consumabile')
    def aggiungi_consumabile(self, request, pk=None):
        """Crea uno o più consumabili, anche copiandoli da una tessitura."""
        from django.core.exceptions import ValidationError as ErroreConsumabile

        from personaggi.staff_consumabili import crea_consumabili_staff

        personaggio = self.get_object()
        tessitura_id = request.data.get('tessitura_id')
        if tessitura_id not in (None, ''):
            if not _campaign_feature_filter(
                request, Tessitura.objects.filter(pk=tessitura_id), FEATURE_TESSITURE
            ).exists():
                return Response(
                    {'detail': 'Tessitura non disponibile per la campagna attiva.'},
                    status=status.HTTP_403_FORBIDDEN,
                )
        try:
            creati = crea_consumabili_staff(personaggio, request.data)
        except ErroreConsumabile as exc:
            return self._errore_consumabile_staff(exc)
        n = len(creati)
        msg = f'Creati {n} consumabili.' if n != 1 else f'Creato consumabile «{creati[0].nome}».'
        return self._consumabili_staff_response(request, msg, status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='aggiorna-consumabile')
    def aggiorna_consumabile(self, request, pk=None):
        from django.core.exceptions import ValidationError as ErroreConsumabile

        from personaggi.staff_consumabili import aggiorna_consumabile_staff

        personaggio = self.get_object()
        try:
            row = aggiorna_consumabile_staff(personaggio, request.data)
        except ErroreConsumabile as exc:
            return self._errore_consumabile_staff(exc)
        return self._consumabili_staff_response(request, f'Consumabile «{row.nome}» aggiornato.')

    @action(detail=True, methods=['post'], url_path='rimuovi-consumabile')
    def rimuovi_consumabile_personaggio(self, request, pk=None):
        from django.core.exceptions import ValidationError as ErroreConsumabile

        from personaggi.staff_consumabili import rimuovi_consumabile_staff

        personaggio = self.get_object()
        try:
            nome = rimuovi_consumabile_staff(
                personaggio,
                request.data.get('consumabile_id'),
                motivo=request.data.get('motivo') or '',
            )
        except ErroreConsumabile as exc:
            return self._errore_consumabile_staff(exc)
        return self._consumabili_staff_response(request, f'Consumabile «{nome}» rimosso.')

    @action(detail=True, methods=['get'], url_path='logs')
    def logs(self, request, pk=None):
        personaggio = self.get_object()
        from personaggi.serializers import PersonaggioLogSerializer
        qs = PersonaggioLog.objects.filter(personaggio=personaggio).order_by('-data')
        page = self.paginate_queryset(qs)
        ser = PersonaggioLogSerializer(page or qs, many=True)
        if page is not None:
            return self.get_paginated_response(ser.data)
        return Response(ser.data)

    @action(detail=True, methods=['post'], url_path='rigenera-like-influencer')
    def rigenera_like_influencer(self, request, pk=None):
        from social.influencer import RigeneraLikeInfluencerError, rigenera_like_personaggio
        personaggio = self.get_object()
        try:
            post_n, comment_n = rigenera_like_personaggio(personaggio)
        except RigeneraLikeInfluencerError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({
            'detail': f'Like InstaFame rigenerati: {post_n} post, {comment_n} commenti.',
            'post_likes': post_n,
            'comment_likes': comment_n,
        })

    @action(detail=True, methods=['get'], url_path='creazione-guidata/riepilogo')
    def creazione_guidata_riepilogo(self, request, pk=None):
        from gestione_plot.creazione_guidata_helpers import _parse_effetti_param
        from personaggi.creazione_guidata_riepilogo import build_wizard_riepilogo
        personaggio = self.get_object()
        effetti = _parse_effetti_param(request.query_params.get('effetti'))
        return Response(build_wizard_riepilogo(personaggio, effetti))

    @action(detail=True, methods=['get'], url_path='creazione-guidata/proposte')
    def creazione_guidata_proposte(self, request, pk=None):
        from personaggi.creazione_guidata_proposte import load_wizard_proposte
        personaggio = self.get_object()
        effetti, trail = load_wizard_proposte(personaggio)
        return Response({'effetti': effetti, 'trail': trail})

    @action(detail=True, methods=['post'], url_path='send-message')
    def send_message(self, request, pk=None):
        personaggio = self.get_object()
        titolo = (request.data.get('titolo') or '').strip()
        testo = (request.data.get('testo') or '').strip()
        if not titolo or not testo:
            return Response({'detail': 'Titolo e testo obbligatori.'}, status=status.HTTP_400_BAD_REQUEST)
        msg = Messaggio.objects.create(
            mittente=request.user,
            tipo_messaggio=Messaggio.TIPO_INDIVIDUALE,
            destinatario_personaggio=personaggio,
            titolo=titolo,
            testo=testo,
            campagna=personaggio.campagna,
            mostra_proprietario_giocatore=False,
        )
        return Response({'id': msg.id, 'detail': 'Messaggio inviato.'})


class RegolaTransazioneCategoriaStaffViewSet(viewsets.ModelViewSet):
    """Regole globali per scambi tra giocatori, per categoria e campagna attiva."""

    serializer_class = RegolaTransazioneCategoriaStaffSerializer
    permission_classes = [IsStaffOrMaster]
    pagination_class = None
    http_method_names = ['get', 'patch', 'head', 'options']

    def get_queryset(self):
        from personaggi.regole_transazione import ensure_regole_transazione_campagna
        campagna = _get_active_campaign(self.request)
        if not campagna:
            return RegolaTransazioneCategoria.objects.none()
        ensure_regole_transazione_campagna(campagna)
        return RegolaTransazioneCategoria.objects.filter(campagna=campagna).order_by('ordine', 'codice')

    def partial_update(self, request, *args, **kwargs):
        allowed = {
            'vendibile_giocatori', 'requisiti_gruppo',
            'solo_posseduti', 'trasferimento_copia', 'rispetta_non_insegnabile',
            'pagabile_con_deposito',
        }
        payload = {k: v for k, v in request.data.items() if k in allowed}
        if not payload:
            return Response({'detail': 'Nessun campo aggiornabile.'}, status=status.HTTP_400_BAD_REQUEST)
        instance = self.get_object()
        # Negozi NPC: non sono scambi P2P
        if instance.codice == 'negozio' and 'vendibile_giocatori' in payload:
            payload['vendibile_giocatori'] = False
        serializer = self.get_serializer(instance, data=payload, partial=True)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        from personaggi.regole_transazione import REGOLA_TX_CODICI_CATALOGO_OBBLIGATORIO
        if instance.codice in REGOLA_TX_CODICI_CATALOGO_OBBLIGATORIO and not instance.solo_posseduti:
            instance.solo_posseduti = True
            instance.save(update_fields=['solo_posseduti', 'updated_at'])
        if 'pagabile_con_deposito' in payload:
            from personaggi.economia_crediti import _invalidate_campagna_eco_cache
            _invalidate_campagna_eco_cache(instance.campagna)
        return Response(self.get_serializer(instance).data)


class PersonaggioEliminatiStaffViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Personaggi archiviati (soft-delete). Solo master/head master possono
    ripristinarli o eliminarli definitivamente dal database.
    """

    serializer_class = PersonaggioEliminatoStaffSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = None

    def _master_queryset(self):
        from personaggi.views import _can_operate_in_campaign, _get_active_campaign, _get_default_campaign

        user = self.request.user
        active_campaign = _get_active_campaign(self.request)
        default_campaign = _get_default_campaign()
        if not _can_operate_in_campaign(user, active_campaign, needs_master=True) and not user.is_superuser:
            return Personaggio.all_objects.none()

        qs = (
            Personaggio.all_objects.filter(eliminato_at__isnull=False)
            .select_related("proprietario", "tipologia", "campagna")
            .order_by("-eliminato_at", "nome")
        )
        if active_campaign and default_campaign and active_campaign.id != default_campaign.id:
            qs = qs.filter(
                Q(campagna=active_campaign) | Q(campagna=default_campaign, tipologia__giocante=False)
            )
        elif active_campaign:
            qs = qs.filter(campagna=active_campaign)
        return qs

    def get_queryset(self):
        return self._master_queryset()

    def _ensure_master(self, personaggio):
        from personaggi.views import _can_operate_in_campaign

        user = self.request.user
        if user.is_superuser:
            return
        if not _can_operate_in_campaign(user, personaggio.campagna, needs_master=True):
            raise permissions.PermissionDenied("Solo i master possono gestire i personaggi eliminati.")

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def restore(self, request, pk=None):
        personaggio = get_object_or_404(self._master_queryset(), pk=pk)
        self._ensure_master(personaggio)
        personaggio.eliminato_at = None
        personaggio.save(update_fields=["eliminato_at", "updated_at"])
        personaggio.aggiungi_log(f"Personaggio ripristinato da {request.user.username}.")
        serializer = self.get_serializer(personaggio)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="hard-delete")
    @transaction.atomic
    def hard_delete(self, request, pk=None):
        personaggio = get_object_or_404(self._master_queryset(), pk=pk)
        self._ensure_master(personaggio)
        nome = personaggio.nome
        personaggio_id = personaggio.pk
        personaggio.delete()
        return Response(
            {"ok": True, "message": f"Personaggio «{nome}» (id {personaggio_id}) eliminato definitivamente."},
            status=status.HTTP_200_OK,
        )