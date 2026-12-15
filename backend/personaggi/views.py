import string
from collections import Counter
from decimal import Decimal
from django.shortcuts import render
from django.db.models import Count, Sum, Prefetch, OuterRef, Exists, Subquery, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.http import HttpResponse, HttpRequest
from rest_framework import serializers
from django.utils import timezone
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.contrib.auth.models import Group

from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync

# --- IMPORT MODELLI AGGIORNATI ---
from .acquisto_costi import (
    calcola_costi_abilita_acquisto,
    calcola_costo_invio_proposta,
    calcola_costo_tecnica_acquisto,
    rimborso_crediti_da_pivot,
    rimborso_pc_da_pivot,
)
from .models import (
    OggettoInInventario, Abilita, Tier, QrCode, Oggetto, Attivata, Manifesto, Nodo,
    A_vista, Inventario, Infusione, Tessitura, Personaggio, TransazioneSospesa, 
    InnescoTimer,
    ConsumabilePersonaggio, CreazioneConsumabileInCorso,
    CreditoMovimento, PuntiCaratteristicaMovimento, Punteggio, CARATTERISTICA, 
    PersonaggioModelloAura, ModelloAura, PropostaTecnica, 
    # NUOVI MODELLI INTERMEDI
    PropostaTecnicaCaratteristica, InfusioneCaratteristica, TessituraCaratteristica,
    PersonaggioTessitura, PersonaggioAbilita,
    STATO_PROPOSTA_IN_VALUTAZIONE, STATI_PROPOSTA_MODIFICABILI,
    LetturaMessaggio, PersonaggioLog,
    STATO_TRANSAZIONE_IN_ATTESA, STATO_TRANSAZIONE_ACCETTATA, STATO_TRANSAZIONE_RIFIUTATA, STATO_TRANSAZIONE_CHOICES,
    PropostaTransazione,
    Gruppo, Messaggio, Tabella, Mattone,
    aura_fonte_mattoni_per_proposta,
    scheda_mattone,
    OggettoBase, ForgiaturaInCorso, 
    abilita_tier, abilita_requisito, abilita_sbloccata, 
    abilita_punteggio, abilita_prerequisito,
    # Costanti
    COSTO_PER_MATTONE_CREAZIONE,
    RichiestaAssemblaggio, STATO_RICHIESTA_PENDENTE,
    ClasseOggetto, Statistica,
    ConfigurazioneLivelloAura, Cerimoniale,
    StatoTimerAttivo,
    TipologiaPersonaggio,
    Era, Prefettura, EraAbilita, Regione, RegioneAbilita,
    Korp, Carriera, SegnoZodiacale, Carica,
    PersonaggioCarrieraMembership,
    UserSocialPreference,
    StatisticaContainer,
    PersonaggioInfusione, PersonaggioCerimoniale,
    TessituraEffettoRuntime, TessituraOggettoRuntime,
    PERSONAGGIO_ABILITA_ORIGINE_ACQUISTO,
    Campagna, CampagnaUtente, CampagnaFeaturePolicy,
    FEATURE_ABILITA, FEATURE_TESSITURE, FEATURE_INFUSIONI, FEATURE_OGGETTI_BASE, FEATURE_CERIMONIALI, FEATURE_SOCIAL,
    FEATURE_MODE_SHARED, CAMPAGNA_ROLE_MASTER, CAMPAGNA_ROLE_HEAD_MASTER, CAMPAGNA_ROLE_PLAYER, CAMPAGNA_ROLE_STAFFER, CAMPAGNA_ROLE_REDACTOR, CAMPAGNA_ROLE_HELPER,
)

import uuid 
import qrcode
import io
import base64
from django.utils.html import escape
from datetime import timedelta, datetime

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import viewsets, status, permissions, exceptions
from rest_framework.authtoken.admin import User
from rest_framework.authentication import TokenAuthentication
from rest_framework.permissions import IsAuthenticated, AllowAny, IsAdminUser
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action, api_view, permission_classes, authentication_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework import generics
from django.db import transaction
from django.db.models import Q
from django.views.decorators.csrf import ensure_csrf_cookie, csrf_exempt
from django.http import JsonResponse
import requests
import os
from django.conf import settings
from webpush.models import PushInformation, SubscriptionInfo
import json

from gestione_plot.permissions import IsStaffOrMaster

from . import api_cache_revision
from . import qr_logic

# --- IMPORT SERVICES ---
from .services import (
    # monta_potenziamento, crea_oggetto_da_infusione, 
    CostiAttivazioneService,
    GestioneOggettiService, GestioneCraftingService, CreazioneConsumabileService, TessituraRuntimeService,
)
from .campaigns import ensure_user_in_base_campaign

# --- IMPORT SERIALIZERS ---
from .serializers import (
    ChangePasswordSerializer, OggettoSerializer, AttivataSerializer, InfusioneSerializer, TessituraSerializer,
    ManifestoSerializer, NodoSerializer, A_vistaSerializer, InventarioSerializer, CerimonialeSerializer,
    PersonaggioDetailSerializer,
    serialize_personaggio_offline_game_state,
    CreditoMovimentoCreateSerializer, PersonaggioListSerializer,
    TransazioneSospesaSerializer, PropostaTransazioneSerializer, 
    PuntiCaratteristicaMovimentoCreateSerializer, TransazioneCreateSerializer, 
    TransazioneSospesaSerializer, TransazioneConfermaSerializer, PropostaTransazioneSerializer,
    RubaSerializer, 
    AcquisisciSerializer, PunteggioDetailSerializer, ModelloAuraSerializer,
    PropostaTecnicaSerializer, PersonaggioLogSerializer, PersonaggioAutocompleteSerializer,
    MessaggioCreateSerializer, MessaggioSerializer, MessaggioBroadcastCreateSerializer,
    AbilitaMasterListSerializer, PersonaggioPublicSerializer,
    AbilSerializer, AbilitaSerializer, AbilitaUpdateSerializer, TierSerializer, 
    PunteggioSerializer, TabellaSerializer,
    AbilitaTierSerializer, AbilitaRequisitoSerializer, AbilitaSbloccataSerializer,
    AbilitaPunteggioSerializer, AbilitaPrerequisitoSerializer, UserSerializer,
    OggettoBaseSerializer, RichiestaAssemblaggioSerializer,
    ClasseOggettoSerializer, CerimonialeSerializer, StatoTimerSerializer,
    StatisticaSerializer, TipologiaPersonaggioSerializer, 
    PersonaggioManageSerializer, SSOUserSerializer,
    ConsumabilePersonaggioSerializer,
    EraSerializer, PrefetturaSerializer, RegioneSerializer,
    KorpSerializer, CarrieraSerializer, SegnoZodiacaleSerializer,
    CaricaSerializer, PersonaggioCarrieraMembershipSerializer,
    TessituraEffettoRuntimeSerializer,
    StatisticaContainerSerializer,
    CampagnaSerializer, CampagnaUtenteSerializer, CampagnaFeaturePolicySerializer,
)

PARAMETRO_SCONTO_ABILITA = 'rid_cos_ab'


def _get_default_campaign():
    return Campagna.objects.filter(slug="kor35").first() or Campagna.objects.filter(is_default=True).first()


def _get_active_campaign(request):
    slug = (request.headers.get("X-Campagna") or request.query_params.get("campagna") or "kor35").strip().lower()
    campagna = Campagna.objects.filter(slug=slug, attiva=True).first()
    if campagna:
        return campagna
    return _get_default_campaign()


def _feature_mode_for_campaign(campagna, feature_key):
    if not campagna:
        return FEATURE_MODE_SHARED
    if campagna.slug == "kor35":
        return FEATURE_MODE_SHARED
    row = CampagnaFeaturePolicy.objects.filter(campagna=campagna, feature_key=feature_key).first()
    if not row:
        return FEATURE_MODE_SHARED
    return row.mode


def _campaign_feature_filter(request, qs, feature_key):
    active = _get_active_campaign(request)
    base = _get_default_campaign()
    if not active:
        return qs
    mode = _feature_mode_for_campaign(active, feature_key)
    if mode == FEATURE_MODE_SHARED and base:
        return qs.filter(Q(campagna=active) | Q(campagna=base))
    return qs.filter(campagna=active)


def _user_campaign_role(user, campagna):
    if not user or not campagna:
        return None
    row = CampagnaUtente.objects.filter(user=user, campagna=campagna, attivo=True).first()
    return row.ruolo if row else None


def _is_campaign_staffer(user, campagna):
    if not user:
        return False
    if user.is_superuser or user.is_staff:
        return True
    role = _user_campaign_role(user, campagna)
    return role in (CAMPAGNA_ROLE_STAFFER, CAMPAGNA_ROLE_MASTER, CAMPAGNA_ROLE_HEAD_MASTER)


def _default_mostra_proprietario_giocatore(user, campagna):
    return not _is_campaign_staffer(user, campagna)


def _can_operate_in_campaign(user, campagna, *, needs_master=False):
    if not user or not campagna:
        return False
    if user.is_superuser:
        return True
    role = _user_campaign_role(user, campagna)
    if not role:
        return campagna.slug == "kor35" and not needs_master
    if needs_master:
        return role in (CAMPAGNA_ROLE_MASTER, CAMPAGNA_ROLE_HEAD_MASTER)
    return role in (
        CAMPAGNA_ROLE_PLAYER,
        CAMPAGNA_ROLE_REDACTOR,
        CAMPAGNA_ROLE_HELPER,
        CAMPAGNA_ROLE_STAFFER,
        CAMPAGNA_ROLE_MASTER,
        CAMPAGNA_ROLE_HEAD_MASTER,
    )


def _is_master_in_campaign(user, campagna):
    """
    Regola web app: lo spostamento PG/PNG tra campagne e' consentito
    solo a MASTER/HEAD_MASTER della campagna coinvolta (senza bypass admin globale).
    """
    role = _user_campaign_role(user, campagna)
    return role in (CAMPAGNA_ROLE_MASTER, CAMPAGNA_ROLE_HEAD_MASTER)


class CampagnaListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from personaggi.campagna_moduli import normalize_moduli_accesso

        active = _get_active_campaign(request)
        rows = []
        base_qs = Campagna.objects.filter(attiva=True).order_by("-is_default", "nome")
        for campagna in base_qs:
            membership = CampagnaUtente.objects.filter(
                campagna=campagna, user=request.user, attivo=True
            ).first()
            if not membership and campagna.slug != "kor35":
                continue
            rows.append(
                {
                    "id": str(campagna.id),
                    "slug": campagna.slug,
                    "nome": campagna.nome,
                    "is_default": bool(campagna.is_default),
                    "is_active": bool(active and campagna.id == active.id),
                    "ruolo": membership.ruolo if membership else "PLAYER",
                    "is_member": bool(membership),
                    "moduli_accesso": normalize_moduli_accesso(campagna),
                }
            )
        return Response(rows, status=status.HTTP_200_OK)


class ActiveCampagnaValidateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from personaggi.campagna_moduli import normalize_moduli_accesso

        slug = str(request.data.get("slug") or "").strip().lower() or "kor35"
        campagna = Campagna.objects.filter(slug=slug, attiva=True).first()
        if not campagna:
            return Response({"error": "Campagna non valida."}, status=status.HTTP_400_BAD_REQUEST)
        membership = CampagnaUtente.objects.filter(
            campagna=campagna, user=request.user, attivo=True
        ).first()
        if not membership and campagna.slug != "kor35":
            return Response({"error": "Non sei associato a questa campagna."}, status=status.HTTP_403_FORBIDDEN)
        return Response(
            {
                "id": str(campagna.id),
                "slug": campagna.slug,
                "nome": campagna.nome,
                "ruolo": membership.ruolo if membership else "PLAYER",
                "is_member": bool(membership),
                "moduli_accesso": normalize_moduli_accesso(campagna),
            },
            status=status.HTTP_200_OK,
        )


class CampagnaAdminViewSet(viewsets.ModelViewSet):
    queryset = Campagna.objects.all().order_by("-is_default", "nome")
    serializer_class = CampagnaSerializer

    def get_permissions(self):
        # Creazione campagna aperta agli utenti autenticati:
        # il creatore diventa automaticamente Head Master della nuova campagna.
        if self.action == "create":
            return [permissions.IsAuthenticated()]
        return [permissions.IsAdminUser()]


class CampagnaUtenteAdminViewSet(viewsets.ModelViewSet):
    queryset = CampagnaUtente.objects.select_related("campagna", "user").all().order_by("campagna__nome", "user__username")
    serializer_class = CampagnaUtenteSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if user.is_superuser:
            return qs
        manageable_campaign_ids = CampagnaUtente.objects.filter(
            user=user,
            attivo=True,
            ruolo=CAMPAGNA_ROLE_HEAD_MASTER,
        ).values_list("campagna_id", flat=True)
        return qs.filter(campagna_id__in=manageable_campaign_ids)

    def _assert_can_manage_campaign_membership(self, request, campagna):
        if request.user.is_superuser:
            return
        role = _user_campaign_role(request.user, campagna)
        if role != CAMPAGNA_ROLE_HEAD_MASTER:
            raise exceptions.PermissionDenied(
                "Solo i superuser Django o gli Head Master della campagna possono gestire le membership."
            )

    def create(self, request, *args, **kwargs):
        campagna_id = request.data.get("campagna")
        campagna = Campagna.objects.filter(id=campagna_id).first() if campagna_id else None
        if not campagna:
            raise serializers.ValidationError({"campagna": "Campagna non valida."})
        self._assert_can_manage_campaign_membership(request, campagna)
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        target_campaign = instance.campagna
        new_campaign_id = request.data.get("campagna")
        if new_campaign_id:
            target_campaign = Campagna.objects.filter(id=new_campaign_id).first() or target_campaign
        self._assert_can_manage_campaign_membership(request, target_campaign)
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        instance = self.get_object()
        target_campaign = instance.campagna
        new_campaign_id = request.data.get("campagna")
        if new_campaign_id:
            target_campaign = Campagna.objects.filter(id=new_campaign_id).first() or target_campaign
        self._assert_can_manage_campaign_membership(request, target_campaign)
        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        self._assert_can_manage_campaign_membership(request, instance.campagna)
        return super().destroy(request, *args, **kwargs)


class CampagnaFeaturePolicyAdminViewSet(viewsets.ModelViewSet):
    queryset = CampagnaFeaturePolicy.objects.select_related("campagna").all().order_by("campagna__nome", "feature_key")
    serializer_class = CampagnaFeaturePolicySerializer
    permission_classes = [permissions.IsAdminUser]

@ensure_csrf_cookie
def get_csrf_token(request):
    return JsonResponse({'detail': 'CSRF cookie set'})

class MyAuthToken(ObtainAuthToken):
    permission_classes = (AllowAny,)
    authentication_classes = ()  # Nessuna auth (evita CSRF di SessionAuthentication su POST cross-origin)
    def post(self, request, *args, **kwargs):
        serializer = self.serializer_class(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']
        # Regola: se un giocatore non ha campagne attive, riattivalo sulla campagna base.
        if not user.is_superuser:
            has_active_membership = CampagnaUtente.objects.filter(user=user, attivo=True).exists()
            if not has_active_membership:
                ensure_user_in_base_campaign(user)
        token, created = Token.objects.get_or_create(user=user)
        return Response({
            'token': token.key,
            'user_id': user.pk,
            'username': user.username,
            'is_staff': user.is_staff,
            'is_superuser': user.is_superuser,
        })

# --- VIEWSETS ORIGINALI ---

class AbilitaViewSet(viewsets.ModelViewSet):
    queryset = Abilita.objects.all()
    authentication_classes = (TokenAuthentication,)
    serializer_class = AbilitaSerializer

    def get_queryset(self):
        return _campaign_feature_filter(self.request, Abilita.objects.all(), FEATURE_ABILITA)

class AbilViewSet(viewsets.ModelViewSet):
    queryset = Abilita.objects.all()
    authentication_classes = (TokenAuthentication,)
    def get_queryset(self):
        return _campaign_feature_filter(self.request, Abilita.objects.all(), FEATURE_ABILITA)
    def get_serializer_class(self):
        if self.action in ['update', 'partial_update']: return AbilitaUpdateSerializer
        return AbilSerializer

class TierViewSet(viewsets.ModelViewSet):
    queryset = Tier.objects.all()
    serializer_class = TierSerializer
    authentication_classes = (TokenAuthentication,)

class PunteggioViewSet(viewsets.ModelViewSet):
    # queryset = Punteggio.objects.all()
    serializer_class = PunteggioSerializer
    authentication_classes = (TokenAuthentication,)
    
    def get_queryset(self):
        """
        Questa query è ottimizzata per scaricare in 2 sole query SQL:
        1. Tutte le Aure e le loro Configurazioni Livelli.
        2. Tutte le Abilità 'Tratto' collegate, inclusa la loro caratteristica.
        """
        
        # 1. Prepariamo la regola per scaricare i TRATTI (le opzioni selezionabili)
        #    e li mettiamo nell'attributo 'tratti_aura_prefetched' che il Serializer cerca.
        prefetch_tratti = Prefetch(
            'tratti_collegati',  # Questo deve essere il related_name in Abilita.aura_riferimento
            queryset=Abilita.objects.filter(is_tratto_aura=True)
            .defer('caratteristica_2', 'caratteristica_3')
            .select_related('caratteristica')
            .prefetch_related('abilitastatistica_set__statistica'),
            to_attr='tratti_aura_prefetched'
        )

        # 2. Prepariamo la regola per scaricare la CONFIGURAZIONE (Archetipo, Sottotipo...)
        #    ordinata per livello
        prefetch_config = Prefetch(
            'configurazione_livelli', # related_name in ConfigurazioneLivelloAura.aura
            queryset=ConfigurazioneLivelloAura.objects.order_by('livello')
        )

        # 3. Eseguiamo la query principale unendo i pezzi
        return Punteggio.objects.all().prefetch_related(
            prefetch_config,
            prefetch_tratti
        ).order_by('tipo', 'ordine', 'nome')
        
    @action(detail=True, methods=['get'])
    def mattoni(self, request, pk=None):
        """Restituisce i mattoni dell'Aura; con ?personaggio_id= esclude i proibiti dal modello scelto."""
        aura = self.get_object()
        mattoni_qs = Mattone.objects.filter(aura=aura).select_related('caratteristica_associata')

        obbligatorie_caratteristica_ids = []
        personaggio_id = request.query_params.get('personaggio_id')
        user = getattr(request, 'user', None)
        if personaggio_id and user and user.is_authenticated:
            try:
                pg = Personaggio.objects.get(id=personaggio_id, proprietario=user)
                modello = pg.modelli_aura.filter(aura=aura).first()
                if modello:
                    proibiti_ids = modello.mattoni_proibiti.filter(aura=aura).values_list('id', flat=True)
                    mattoni_qs = mattoni_qs.exclude(id__in=proibiti_ids)
                    obbligatorie_caratteristica_ids = list(
                        modello.mattoni_obbligatori.filter(aura=aura).values_list(
                            'caratteristica_associata_id', flat=True
                        )
                    )
            except Personaggio.DoesNotExist:
                pass

        data = []
        for m in mattoni_qs.select_related('caratteristica_associata', 'aura').order_by('ordine', 'nome'):
            data.append(scheda_mattone(m))

        if personaggio_id and user and user.is_authenticated:
            return Response({
                'mattoni': data,
                'obbligatorie_caratteristica_ids': obbligatorie_caratteristica_ids,
            })
        return Response(data)

class TabellaViewSet(viewsets.ModelViewSet):
    queryset = Tabella.objects.all()
    serializer_class = TabellaSerializer
    authentication_classes = (TokenAuthentication,)

class AbilitaTierViewSet(viewsets.ModelViewSet):
    queryset = abilita_tier.objects.all()
    serializer_class = AbilitaTierSerializer
    authentication_classes = (TokenAuthentication,)

class AbilitaRequisitoViewSet(viewsets.ModelViewSet):
    queryset = abilita_requisito.objects.all()
    serializer_class = AbilitaRequisitoSerializer
    authentication_classes = (TokenAuthentication,)

class AbilitaSbloccataViewSet(viewsets.ModelViewSet):
    queryset = abilita_sbloccata.objects.all()
    serializer_class = AbilitaSbloccataSerializer
    authentication_classes = (TokenAuthentication,)

class AbilitaPunteggioViewSet(viewsets.ModelViewSet):
    queryset = abilita_punteggio.objects.all()
    serializer_class = AbilitaPunteggioSerializer
    authentication_classes = (TokenAuthentication,)

class AbilitaPrerequisitoViewSet(viewsets.ModelViewSet):
    queryset = abilita_prerequisito.objects.all()
    serializer_class = AbilitaPrerequisitoSerializer
    authentication_classes = (TokenAuthentication,)

class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.all()
    serializer_class = UserSerializer
    authentication_classes = (TokenAuthentication,)
    permission_classes = (permissions.IsAuthenticated, )

class AbilitaMasterListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = AbilitaMasterListSerializer
    queryset = Abilita.objects.select_related(
        'caratteristica'
    ).prefetch_related(
        'abilita_requisito_set__requisito', 
        'abilita_prerequisiti__prerequisito',
        'abilita_punteggio_set__punteggio',
        'abilitastatistica_set__statistica',
    ).order_by('nome')

class AcquisisciAbilitaView(APIView):
    permission_classes = [IsAuthenticated]
    @transaction.atomic 
    def post(self, request, format=None):
        from personaggi.abilita_personaggio_ops import acquisisci_abilita_personaggio

        personaggio_id = request.data.get('personaggio_id')
        abilita_id = request.data.get('abilita_id')
        if not personaggio_id: return Response({"error": "L'ID del personaggio è richiesto (personaggio_id)."}, status=status.HTTP_400_BAD_REQUEST)
        if not abilita_id: return Response({"error": "abilita_id mancante."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            personaggio = Personaggio.objects.select_related('tipologia').get(id=personaggio_id, proprietario=request.user)
        except Personaggio.DoesNotExist: return Response({"error": "Personaggio non trovato o non appartenente all'utente."}, status=status.HTTP_404_NOT_FOUND)
        except Personaggio.MultipleObjectsReturned: return Response({"error": "Errore interno: Trovati personaggi multipli con lo stesso ID per l'utente."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        if not _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=False):
            return Response({"error": "Non autorizzato per la campagna del personaggio."}, status=status.HTTP_403_FORBIDDEN)

        result = acquisisci_abilita_personaggio(personaggio, abilita_id, request, staff=False)
        if not result.ok:
            return Response({"error": result.error}, status=status.HTTP_400_BAD_REQUEST)

        serializer = PersonaggioDetailSerializer(result.personaggio, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)

class AbilitaAcquistabiliView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = AbilitaMasterListSerializer
    
    def get(self, request, format=None):
        character_id = request.query_params.get('char_id')
        if not character_id: return Response({"error": "L'ID del personaggio è richiesto (char_id)."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            personaggio = Personaggio.objects.select_related('tipologia').get(id=character_id)
        except Personaggio.DoesNotExist: return Response({"error": "Personaggio non trovato o non appartenente all'utente."}, status=status.HTTP_404_NOT_FOUND)
        except Personaggio.MultipleObjectsReturned: return Response({"error": "Errore interno: Trovati personaggi multipli con lo stesso ID per l'utente."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        if personaggio.proprietario != request.user and not (
            request.user.is_superuser
            or _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=True)
        ):
            return Response({"error": "Personaggio non appartenente all'utente."}, status=status.HTTP_404_NOT_FOUND)
        if not _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=False):
            return Response({"error": "Non autorizzato per la campagna del personaggio."}, status=status.HTTP_403_FORBIDDEN)

        cache_key = f"acquirable_skills_{character_id}"
        cached_data = cache.get(cache_key)
        if cached_data:
            return Response(cached_data)
        
        possessed_skill_ids = set(personaggio.abilita_possedute.values_list('id', flat=True))
        char_scores = personaggio.caratteristiche_base
        mods = personaggio.modificatori_calcolati
        sconto_stat = mods.get(PARAMETRO_SCONTO_ABILITA, {'add': 0, 'mol': 1.0}) 
        sconto_valore = max(0, sconto_stat.get('add', 0)) 
        sconto_percent = Decimal(sconto_valore) / Decimal(100)
        moltiplicatore_costo = Decimal(1) - sconto_percent

        from personaggi.accademia_catalogo import abilita_accademia_filter

        master_skills_list = (
            abilita_accademia_filter(
                _campaign_feature_filter(
                    request, Abilita.objects.exclude(id__in=possessed_skill_ids), FEATURE_ABILITA
                )
            )
            .defer('caratteristica_2', 'caratteristica_3')
            .select_related('caratteristica')
            .prefetch_related(
                'abilita_requisito_set__requisito',
                'abilita_prerequisiti__prerequisito',
                'abilita_punteggio_set__punteggio',
                'abilitastatistica_set__statistica',
                'abilita_tier_set',
            )
            .order_by('nome')
        )

        from personaggi.carriere_tier_sblocco import personaggio_puo_acquistare_abilita_tier

        acquirable_skills = []
        for skill in master_skills_list:
            if not personaggio_puo_acquistare_abilita_tier(personaggio, skill):
                continue
            era_ids_skill = set(EraAbilita.objects.filter(abilita_id=skill.id).values_list("era_id", flat=True))
            if era_ids_skill and personaggio.era_id not in era_ids_skill:
                continue
            regione_ids_skill = set(RegioneAbilita.objects.filter(abilita_id=skill.id).values_list("regione_id", flat=True))
            regione_pg_id = getattr(getattr(personaggio, "prefettura", None), "regione_id", None)
            if regione_ids_skill and regione_pg_id not in regione_ids_skill:
                continue
            meets_reqs = True
            for req in skill.abilita_requisito_set.all():
                if char_scores.get(req.requisito.nome, 0) < req.valore:
                    meets_reqs = False
                    break
            if not meets_reqs: continue
            meets_prereqs = True
            for pre in skill.abilita_prerequisiti.all():
                if pre.prerequisito.id not in possessed_skill_ids:
                    meets_prereqs = False
                    break
            if not meets_prereqs: continue
            acquirable_skills.append(skill)

        serializer = AbilitaMasterListSerializer(acquirable_skills, many=True, context={'request': request})
        serialized_data = serializer.data
        final_data = []
        for skill_data in serialized_data:
            costo_crediti_base = Decimal(skill_data.get('costo_crediti', 0))
            costo_pc_base = skill_data.get('costo_pc', 0)
            costo_crediti_calc = (costo_crediti_base * moltiplicatore_costo).quantize(Decimal('0.01'))
            skill_data['costo_pc_calc'] = costo_pc_base 
            skill_data['costo_crediti_calc'] = float(costo_crediti_calc)
            final_data.append(skill_data)
        cache.set(cache_key, final_data, timeout=600)
        return Response(final_data, status=status.HTTP_200_OK)

class InfusioniAcquistabiliView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = InfusioneSerializer

    def get(self, request, format=None):
        character_id = request.query_params.get('char_id')
        if not character_id: return Response({"error": "L'ID del personaggio è richiesto (char_id)."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            personaggio = Personaggio.objects.select_related('tipologia').get(id=character_id)
        except Personaggio.DoesNotExist: return Response({"error": "Personaggio non trovato."}, status=status.HTTP_404_NOT_FOUND)
        
        if personaggio.proprietario != request.user and not (
            request.user.is_superuser
            or _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=True)
        ):
            return Response({"error": "Non autorizzato."}, status=status.HTTP_403_FORBIDDEN)
        if not _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=False):
            return Response({"error": "Non autorizzato per la campagna del personaggio."}, status=status.HTTP_403_FORBIDDEN)

        possedute_ids = personaggio.infusioni_possedute.values_list('id', flat=True)
        
        # MODIFICA: Uso Sum('componenti__valore') per calcolare il livello
        tutte_infusioni = _campaign_feature_filter(request, Infusione.objects.exclude(id__in=possedute_ids), FEATURE_INFUSIONI).annotate(
            livello_calc=Sum('componenti__valore')
        ).select_related(
            'aura_richiesta',
            'aura_richiesta__stat_costo_forgiatura',
            'aura_richiesta__stat_tempo_forgiatura',
            'aura_infusione',
        ).prefetch_related(
            'componenti__caratteristica',
            'infusionestatisticabase_set__statistica'
        ).order_by('livello_calc', 'nome')

        from personaggi.accademia_catalogo import tecnica_visibile_in_accademia

        acquistabili = []
        for infusione in tutte_infusioni:
            if not tecnica_visibile_in_accademia(infusione):
                continue
            aura_palette = infusione.aura_infusione or infusione.aura_richiesta
            if aura_palette and aura_palette.modelli_definiti.exists():
                if not personaggio.modelli_aura.filter(aura=aura_palette).exists():
                    continue
            is_valid, _ = personaggio.valida_acquisto_tecnica(infusione)
            if is_valid:
                acquistabili.append(infusione)

        context = {'request': request, 'personaggio': personaggio}
        serializer = InfusioneSerializer(acquistabili, many=True, context=context)
        return Response(serializer.data, status=status.HTTP_200_OK)

class AcquisisciInfusioneView(APIView):
    permission_classes = [IsAuthenticated]
    @transaction.atomic 
    def post(self, request, format=None):
        personaggio_id = request.data.get('personaggio_id')
        infusione_id = request.data.get('infusione_id')
        if not personaggio_id or not infusione_id: return Response({"error": "Dati mancanti."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            personaggio = Personaggio.objects.get(id=personaggio_id, proprietario=request.user)
            # MODIFICA: Prefetch su componenti
            infusione = Infusione.objects.prefetch_related('componenti').get(id=infusione_id)
        except (Personaggio.DoesNotExist, Infusione.DoesNotExist): return Response({"error": "Personaggio o Infusione non trovati."}, status=status.HTTP_404_NOT_FOUND)
        if not _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=False):
            return Response({"error": "Non autorizzato per la campagna del personaggio."}, status=status.HTTP_403_FORBIDDEN)
        if not _campaign_feature_filter(request, Infusione.objects.filter(id=infusione.id), FEATURE_INFUSIONI).exists():
            return Response({"error": "Infusione non disponibile nella campagna attiva."}, status=status.HTTP_403_FORBIDDEN)
        from personaggi.accademia_catalogo import verifica_tecnica_accademia

        try:
            verifica_tecnica_accademia(infusione)
        except ValidationError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        is_valid, error_msg = personaggio.valida_acquisto_tecnica(infusione)
        if not is_valid: return Response({"error": error_msg}, status=status.HTTP_400_BAD_REQUEST)

        if personaggio.infusioni_possedute.filter(id=infusione.id).exists(): return Response({"error": "Infusione già posseduta."}, status=status.HTTP_400_BAD_REQUEST)

        costo = calcola_costo_tecnica_acquisto(personaggio, infusione)
        costo_dec = Decimal(costo)
        if personaggio.crediti < costo_dec:
            return Response({"error": f"Crediti insufficienti. Richiesti: {costo}"}, status=status.HTTP_400_BAD_REQUEST)

        personaggio.modifica_crediti(-costo_dec, f"Acquisito infusione: {infusione.nome}")
        PersonaggioInfusione.objects.create(
            personaggio=personaggio,
            infusione=infusione,
            costo_crediti_pagato=costo_dec,
        )
        personaggio.aggiungi_log(f"Ha appreso l'infusione '{infusione.nome}' (Liv. {infusione.livello}).")
        
        if hasattr(infusione, 'proposta_creazione') and infusione.proposta_creazione:
            creatore = infusione.proposta_creazione.personaggio
            if creatore.id != personaggio.id:
                royalty = int(round(costo * 0.10))
                if royalty > 0:
                    creatore.modifica_crediti(royalty, f"Royalty per l'acquisto di '{infusione.nome}' da parte di {personaggio.nome}", conto="DEPOSITO")
                    creatore.aggiungi_log(f"Ha ricevuto {royalty} CR di royalty per la tecnica '{infusione.nome}'.")

        serializer = PersonaggioDetailSerializer(personaggio, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class TessitureAcquistabiliView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TessituraSerializer

    def get(self, request, format=None):
        character_id = request.query_params.get('char_id')
        if not character_id: return Response({"error": "L'ID del personaggio è richiesto."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            personaggio = Personaggio.objects.select_related('tipologia').get(id=character_id)
        except Personaggio.DoesNotExist: return Response({"error": "Personaggio non trovato."}, status=status.HTTP_404_NOT_FOUND)
        
        if personaggio.proprietario != request.user and not (
            request.user.is_superuser
            or _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=True)
        ):
            return Response({"error": "Non autorizzato."}, status=status.HTTP_403_FORBIDDEN)
        if not _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=False):
            return Response({"error": "Non autorizzato per la campagna del personaggio."}, status=status.HTTP_403_FORBIDDEN)

        possedute_ids = personaggio.tessiture_possedute.values_list('id', flat=True)
        
        # MODIFICA: Uso Sum('componenti__valore') per calcolare il livello
        tutte_tessiture = _campaign_feature_filter(request, Tessitura.objects.exclude(id__in=possedute_ids), FEATURE_TESSITURE).annotate(
            livello_calc=Sum('componenti__valore')
        ).select_related(
            'aura_richiesta', 'elemento_principale'
        ).prefetch_related(
            'componenti__caratteristica',
            'tessiturastatisticabase_set__statistica'
        ).order_by('livello_calc', 'nome')

        from personaggi.accademia_catalogo import tecnica_visibile_in_accademia

        acquistabili = []
        for tessitura in tutte_tessiture:
            if not tecnica_visibile_in_accademia(tessitura):
                continue
            aura_req = tessitura.aura_richiesta
            if aura_req:
                if aura_req.modelli_definiti.exists():
                    has_model_selected = personaggio.modelli_aura.filter(aura=aura_req).exists()
                    if not has_model_selected:
                        continue
            is_valid, _ = personaggio.valida_acquisto_tecnica(tessitura)
            if is_valid:
                acquistabili.append(tessitura)

        context = {'request': request, 'personaggio': personaggio}
        serializer = TessituraSerializer(acquistabili, many=True, context=context)
        return Response(serializer.data, status=status.HTTP_200_OK)


class AcquisisciTessituraView(APIView):
    permission_classes = [IsAuthenticated]
    @transaction.atomic 
    def post(self, request, format=None):
        personaggio_id = request.data.get('personaggio_id')
        tessitura_id = request.data.get('tessitura_id')
        if not personaggio_id or not tessitura_id: return Response({"error": "Dati mancanti."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            personaggio = Personaggio.objects.get(id=personaggio_id, proprietario=request.user)
            # MODIFICA: Prefetch su componenti
            tessitura = Tessitura.objects.prefetch_related('componenti').get(id=tessitura_id)
        except (Personaggio.DoesNotExist, Tessitura.DoesNotExist): return Response({"error": "Oggetto non trovato."}, status=status.HTTP_404_NOT_FOUND)
        if not _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=False):
            return Response({"error": "Non autorizzato per la campagna del personaggio."}, status=status.HTTP_403_FORBIDDEN)
        if not _campaign_feature_filter(request, Tessitura.objects.filter(id=tessitura.id), FEATURE_TESSITURE).exists():
            return Response({"error": "Tessitura non disponibile nella campagna attiva."}, status=status.HTTP_403_FORBIDDEN)
        from personaggi.accademia_catalogo import verifica_tecnica_accademia

        try:
            verifica_tecnica_accademia(tessitura)
        except ValidationError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        is_valid, error_msg = personaggio.valida_acquisto_tecnica(tessitura)
        if not is_valid: return Response({"error": error_msg}, status=status.HTTP_400_BAD_REQUEST)

        if personaggio.tessiture_possedute.filter(id=tessitura.id).exists(): return Response({"error": "Tessitura già posseduta."}, status=status.HTTP_400_BAD_REQUEST)

        costo = calcola_costo_tecnica_acquisto(personaggio, tessitura)
        costo_dec = Decimal(costo)
        if personaggio.crediti < costo_dec:
            return Response({"error": f"Crediti insufficienti. Richiesti: {costo}"}, status=status.HTTP_400_BAD_REQUEST)

        personaggio.modifica_crediti(-costo_dec, f"Acquisito tessitura: {tessitura.nome}")
        PersonaggioTessitura.objects.create(
            personaggio=personaggio,
            tessitura=tessitura,
            costo_crediti_pagato=costo_dec,
        )
        personaggio.aggiungi_log(f"Ha appreso la tessitura '{tessitura.nome}' (Liv. {tessitura.livello}).")
        
        if hasattr(tessitura, 'proposta_creazione') and tessitura.proposta_creazione:
            creatore = tessitura.proposta_creazione.personaggio
            if creatore.id != personaggio.id:
                royalty = int(round(costo * 0.10))
                if royalty > 0:
                    creatore.modifica_crediti(royalty, f"Royalty per l'acquisto di '{tessitura.nome}' da parte di {personaggio.nome}", conto="DEPOSITO")
                    creatore.aggiungi_log(f"Ha ricevuto {royalty} CR di royalty per la tecnica '{tessitura.nome}'.")

        serializer = PersonaggioDetailSerializer(personaggio, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)

class ToggleTessituraFavoriteView(APIView):
    permission_classes = [IsAuthenticated]
    
    def post(self, request, format=None):
        personaggio_id = request.data.get('personaggio_id')
        tessitura_id = request.data.get('tessitura_id')
        
        if not personaggio_id or not tessitura_id:
            return Response({"error": "Dati mancanti."}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            personaggio = Personaggio.objects.get(id=personaggio_id, proprietario=request.user)
            tessitura = Tessitura.objects.get(id=tessitura_id)
        except (Personaggio.DoesNotExist, Tessitura.DoesNotExist):
            return Response({"error": "Oggetto non trovato."}, status=status.HTTP_404_NOT_FOUND)
        
        # Verifica che il personaggio possieda la tessitura
        pivot = PersonaggioTessitura.objects.filter(personaggio=personaggio, tessitura=tessitura).first()
        if not pivot:
            return Response({"error": "Tessitura non posseduta."}, status=status.HTTP_400_BAD_REQUEST)
        
        # Toggle del favorito
        pivot.is_favorite = not pivot.is_favorite
        pivot.save()
        
        return Response({
            'success': True,
            'is_favorite': pivot.is_favorite,
            'tessitura_id': tessitura_id
        }, status=status.HTTP_200_OK)


class ConsumaConsumabileView(APIView):
    """Consuma un utilizzo di un consumabile. Se arriva a 0, il record viene eliminato."""
    permission_classes = [IsAuthenticated]

    def post(self, request, format=None):
        consumabile_id = request.data.get('consumabile_id')
        personaggio_id = request.data.get('personaggio_id')
        if not consumabile_id or not personaggio_id:
            return Response({"error": "Dati mancanti."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            personaggio = Personaggio.objects.get(id=personaggio_id, proprietario=request.user)
            consumabile = ConsumabilePersonaggio.objects.get(id=consumabile_id, personaggio=personaggio)
        except (Personaggio.DoesNotExist, ConsumabilePersonaggio.DoesNotExist):
            return Response({"error": "Non trovato."}, status=status.HTTP_404_NOT_FOUND)
        if consumabile.utilizzi_rimanenti <= 0:
            return Response({"error": "Nessun utilizzo rimanente."}, status=status.HTTP_400_BAD_REQUEST)
        if consumabile.data_scadenza < timezone.now().date():
            consumabile.delete()
            return Response({"error": "Consumabile scaduto.", "eliminato": True}, status=status.HTTP_400_BAD_REQUEST)
        consumabile.utilizzi_rimanenti -= 1
        if consumabile.utilizzi_rimanenti <= 0:
            consumabile.delete()
            return Response({"success": True, "eliminato": True, "utilizzi_rimanenti": 0}, status=status.HTTP_200_OK)
        consumabile.save()
        dati = ConsumabilePersonaggioSerializer(consumabile, context={'personaggio': personaggio}).data
        return Response({"success": True, "eliminato": False, "consumabile": dati, "utilizzi_rimanenti": consumabile.utilizzi_rimanenti}, status=status.HTTP_200_OK)


class AvviaCreazioneConsumabileView(APIView):
    """Avvia la creazione di un consumabile da tessitura (Alchimia). Requisito: livello tessitura <= ALC."""
    permission_classes = [IsAuthenticated]

    def post(self, request, format=None):
        personaggio_id = request.data.get('personaggio_id')
        tessitura_id = request.data.get('tessitura_id')
        if not personaggio_id or not tessitura_id:
            return Response({"error": "Dati mancanti (personaggio_id, tessitura_id)."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            personaggio = Personaggio.objects.get(id=personaggio_id, proprietario=request.user)
            tessitura = Tessitura.objects.get(id=tessitura_id)
        except (Personaggio.DoesNotExist, Tessitura.DoesNotExist):
            return Response({"error": "Non trovato."}, status=status.HTTP_404_NOT_FOUND)
        if not _campaign_feature_filter(request, Tessitura.objects.filter(id=tessitura.id), FEATURE_TESSITURE).exists():
            return Response({"error": "Tessitura non disponibile nella campagna attiva."}, status=status.HTTP_403_FORBIDDEN)
        if personaggio.campagna_id != tessitura.campagna_id:
            return Response({"error": "Personaggio e tessitura devono appartenere alla stessa campagna."}, status=status.HTTP_403_FORBIDDEN)
        if not personaggio.tessiture_possedute.filter(id=tessitura_id).exists():
            return Response({"error": "Non possiedi questa tessitura."}, status=status.HTTP_400_BAD_REQUEST)
        ok, result = CreazioneConsumabileService.avvia_creazione(personaggio, tessitura)
        if not ok:
            return Response({"error": result}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"success": True, **result}, status=status.HTTP_200_OK)


class CompletaCreazioneConsumabileView(APIView):
    """Completa una creazione consumabile scaduta e aggiunge il consumabile all'inventario."""
    permission_classes = [IsAuthenticated]

    def post(self, request, format=None):
        personaggio_id = request.data.get('personaggio_id')
        creazione_id = request.data.get('creazione_id')  # opzionale
        if not personaggio_id:
            return Response({"error": "personaggio_id richiesto."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            personaggio = Personaggio.objects.get(id=personaggio_id, proprietario=request.user)
        except Personaggio.DoesNotExist:
            return Response({"error": "Non trovato."}, status=status.HTTP_404_NOT_FOUND)
        ok, result = CreazioneConsumabileService.completa_creazione(personaggio, creazione_id=creazione_id)
        if not ok:
            return Response({"error": result}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"success": True, **result}, status=status.HTTP_200_OK)


class CerimonialiAcquistabiliView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CerimonialeSerializer

    def get(self, request, format=None):
        character_id = request.query_params.get('char_id')
        if not character_id: 
            return Response({"error": "L'ID del personaggio è richiesto."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            personaggio = Personaggio.objects.select_related('tipologia').get(id=character_id)
        except Personaggio.DoesNotExist: 
            return Response({"error": "Personaggio non trovato."}, status=status.HTTP_404_NOT_FOUND)
        
        if personaggio.proprietario != request.user and not (
            request.user.is_superuser
            or _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=True)
        ):
            return Response({"error": "Non autorizzato."}, status=status.HTTP_403_FORBIDDEN)
        if not _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=False):
            return Response({"error": "Non autorizzato per la campagna del personaggio."}, status=status.HTTP_403_FORBIDDEN)

        # Escludi quelli già posseduti
        possedute_ids = personaggio.cerimoniali_posseduti.values_list('id', flat=True)
        
        tutti_cerimoniali = _campaign_feature_filter(request, Cerimoniale.objects.exclude(id__in=possedute_ids), FEATURE_CERIMONIALI).select_related(
            'aura_richiesta',
            'aura_richiesta__stat_costo_acquisto_cerimoniale',
        ).prefetch_related(
            'componenti__caratteristica'
        ).order_by('liv', 'nome')

        from personaggi.accademia_catalogo import tecnica_visibile_in_accademia

        acquistabili = []
        for cer in tutti_cerimoniali:
            if not tecnica_visibile_in_accademia(cer):
                continue
            # Usa il metodo di validazione che abbiamo aggiornato nel modello Personaggio
            is_valid, _ = personaggio.valida_acquisto_tecnica(cer)
            if is_valid:
                acquistabili.append(cer)

        serializer = CerimonialeSerializer(
            acquistabili,
            many=True,
            context={"request": request, "personaggio": personaggio},
        )
        return Response(serializer.data, status=status.HTTP_200_OK)


class AcquisisciCerimonialeView(APIView):
    permission_classes = [IsAuthenticated]
    
    @transaction.atomic 
    def post(self, request, format=None):
        personaggio_id = request.data.get('personaggio_id')
        cerimoniale_id = request.data.get('cerimoniale_id')
        
        if not personaggio_id or not cerimoniale_id: 
            return Response({"error": "Dati mancanti."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            personaggio = Personaggio.objects.get(id=personaggio_id, proprietario=request.user)
            cerimoniale = Cerimoniale.objects.prefetch_related('componenti').get(id=cerimoniale_id)
        except (Personaggio.DoesNotExist, Cerimoniale.DoesNotExist): 
            return Response({"error": "Oggetto non trovato."}, status=status.HTTP_404_NOT_FOUND)
        if not _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=False):
            return Response({"error": "Non autorizzato per la campagna del personaggio."}, status=status.HTTP_403_FORBIDDEN)
        if not _campaign_feature_filter(request, Cerimoniale.objects.filter(id=cerimoniale.id), FEATURE_CERIMONIALI).exists():
            return Response({"error": "Cerimoniale non disponibile nella campagna attiva."}, status=status.HTTP_403_FORBIDDEN)
        from personaggi.accademia_catalogo import verifica_tecnica_accademia

        try:
            verifica_tecnica_accademia(cerimoniale)
        except ValidationError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        # Verifica requisiti
        is_valid, error_msg = personaggio.valida_acquisto_tecnica(cerimoniale)
        if not is_valid: 
            return Response({"error": error_msg}, status=status.HTTP_400_BAD_REQUEST)

        if personaggio.cerimoniali_posseduti.filter(id=cerimoniale.id).exists(): 
            return Response({"error": "Cerimoniale già conosciuto."}, status=status.HTTP_400_BAD_REQUEST)

        costo = calcola_costo_tecnica_acquisto(personaggio, cerimoniale)
        costo_dec = Decimal(costo)
        if personaggio.crediti < costo_dec:
            return Response({"error": f"Crediti insufficienti. Richiesti: {costo}"}, status=status.HTTP_400_BAD_REQUEST)

        personaggio.modifica_crediti(-costo_dec, f"Appreso cerimoniale: {cerimoniale.nome}")
        PersonaggioCerimoniale.objects.create(
            personaggio=personaggio,
            cerimoniale=cerimoniale,
            costo_crediti_pagato=costo_dec,
        )
        personaggio.aggiungi_log(f"Ha appreso il cerimoniale '{cerimoniale.nome}' (Liv. {cerimoniale.livello}).")
        
        # Gestione Royalty (Opzionale, come per le altre tecniche)
        if hasattr(cerimoniale, 'proposta_creazione') and cerimoniale.proposta_creazione:
            creatore = cerimoniale.proposta_creazione.personaggio
            if creatore and creatore.id != personaggio.id:
                royalty = int(round(costo * 0.10))
                if royalty > 0:
                    creatore.modifica_crediti(royalty, f"Royalty per '{cerimoniale.nome}' da {personaggio.nome}", conto="DEPOSITO")

        serializer = PersonaggioDetailSerializer(personaggio, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class RevocaAbilitaView(APIView):
    """
    Revoca l'acquisto di un'abilità posseduta, se e solo se è "modificabile".
    Restituisce PC e crediti spesi (via log movimenti, con fallback di calcolo).
    """
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, format=None):
        from personaggi.abilita_personaggio_ops import revoca_abilita_personaggio

        personaggio_id = request.data.get("personaggio_id")
        abilita_id = request.data.get("abilita_id")
        if not personaggio_id or not abilita_id:
            return Response({"error": "Dati mancanti (personaggio_id, abilita_id)."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            personaggio = Personaggio.objects.select_related("tipologia").get(id=personaggio_id, proprietario=request.user)
        except Personaggio.DoesNotExist:
            return Response({"error": "Personaggio non trovato o non appartenente all'utente."}, status=status.HTTP_404_NOT_FOUND)

        result = revoca_abilita_personaggio(personaggio, abilita_id, staff=False)
        if not result.ok:
            status_code = status.HTTP_403_FORBIDDEN if "automaticamente" in result.error else status.HTTP_400_BAD_REQUEST
            return Response({"error": result.error}, status=status_code)

        serializer = PersonaggioDetailSerializer(result.personaggio, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class RevocaInfusioneView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, format=None):
        from .modificabilita import get_event_context, is_modificabile_per_eventi
        from .models import PersonaggioInfusione

        personaggio_id = request.data.get("personaggio_id")
        infusione_id = request.data.get("infusione_id")
        if not personaggio_id or not infusione_id:
            return Response({"error": "Dati mancanti (personaggio_id, infusione_id)."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            personaggio = Personaggio.objects.select_related("tipologia").get(id=personaggio_id, proprietario=request.user)
        except Personaggio.DoesNotExist:
            return Response({"error": "Personaggio non trovato o non appartenente all'utente."}, status=status.HTTP_404_NOT_FOUND)

        try:
            pivot = PersonaggioInfusione.objects.select_related("infusione").get(
                personaggio=personaggio,
                infusione_id=infusione_id,
            )
        except PersonaggioInfusione.DoesNotExist:
            return Response({"error": "Infusione non posseduta."}, status=status.HTTP_400_BAD_REQUEST)

        infusione = pivot.infusione
        acquired_at = pivot.data_acquisizione

        event_in_corso, latest_event_start = get_event_context()
        if not is_modificabile_per_eventi(
            acquired_at,
            event_in_corso=event_in_corso,
            latest_event_start=latest_event_start,
        ):
            return Response({"error": "Acquisto non revocabile in questo momento."}, status=status.HTTP_403_FORBIDDEN)

        credits_refund = rimborso_crediti_da_pivot(
            pivot, item=infusione, acquired_at=acquired_at
        )

        if credits_refund:
            personaggio.modifica_crediti(credits_refund, f"Revocato acquisto infusione: {infusione.nome}")

        # Retrocedi anche la royalty (stesso calcolo del purchase view).
        if hasattr(infusione, "proposta_creazione") and infusione.proposta_creazione:
            creatore = infusione.proposta_creazione.personaggio
            if creatore and creatore.id != personaggio.id:
                royalty = int(round(float(credits_refund) * 0.10))
                if royalty > 0:
                    creatore.modifica_crediti(-royalty, f"Revocata royalty per l'acquisto di '{infusione.nome}' da parte di {personaggio.nome}")
                    creatore.aggiungi_log(f"Ha ricevuto -{royalty} CR (revoca) di royalty per la tecnica '{infusione.nome}'.")

        pivot.delete()
        personaggio.aggiungi_log(f"Ha revocato l'acquisto dell'infusione '{infusione.nome}'.")

        serializer = PersonaggioDetailSerializer(personaggio, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class RevocaTessituraView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, format=None):
        from .modificabilita import get_event_context, is_modificabile_per_eventi
        from .models import PersonaggioTessitura

        personaggio_id = request.data.get("personaggio_id")
        tessitura_id = request.data.get("tessitura_id")
        if not personaggio_id or not tessitura_id:
            return Response({"error": "Dati mancanti (personaggio_id, tessitura_id)."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            personaggio = Personaggio.objects.select_related("tipologia").get(id=personaggio_id, proprietario=request.user)
        except Personaggio.DoesNotExist:
            return Response({"error": "Personaggio non trovato o non appartenente all'utente."}, status=status.HTTP_404_NOT_FOUND)

        try:
            pivot = PersonaggioTessitura.objects.select_related("tessitura").get(
                personaggio=personaggio,
                tessitura_id=tessitura_id,
            )
        except PersonaggioTessitura.DoesNotExist:
            return Response({"error": "Tessitura non posseduta."}, status=status.HTTP_400_BAD_REQUEST)

        tessitura = pivot.tessitura
        acquired_at = pivot.data_acquisizione

        event_in_corso, latest_event_start = get_event_context()
        if not is_modificabile_per_eventi(
            acquired_at,
            event_in_corso=event_in_corso,
            latest_event_start=latest_event_start,
        ):
            return Response({"error": "Acquisto non revocabile in questo momento."}, status=status.HTTP_403_FORBIDDEN)

        credits_refund = rimborso_crediti_da_pivot(
            pivot, item=tessitura, acquired_at=acquired_at
        )

        if credits_refund:
            personaggio.modifica_crediti(credits_refund, f"Revocato acquisto tessitura: {tessitura.nome}")

        if hasattr(tessitura, "proposta_creazione") and tessitura.proposta_creazione:
            creatore = tessitura.proposta_creazione.personaggio
            if creatore and creatore.id != personaggio.id:
                royalty = int(round(float(credits_refund) * 0.10))
                if royalty > 0:
                    creatore.modifica_crediti(-royalty, f"Revocata royalty per l'acquisto di '{tessitura.nome}' da parte di {personaggio.nome}")
                    creatore.aggiungi_log(f"Ha ricevuto -{royalty} CR (revoca) di royalty per la tecnica '{tessitura.nome}'.")

        pivot.delete()
        personaggio.aggiungi_log(f"Ha revocato l'acquisto della tessitura '{tessitura.nome}'.")

        serializer = PersonaggioDetailSerializer(personaggio, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class RevocaCerimonialeView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, format=None):
        from .modificabilita import get_event_context, is_modificabile_per_eventi
        from .models import PersonaggioCerimoniale

        personaggio_id = request.data.get("personaggio_id")
        cerimoniale_id = request.data.get("cerimoniale_id")
        if not personaggio_id or not cerimoniale_id:
            return Response({"error": "Dati mancanti (personaggio_id, cerimoniale_id)."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            personaggio = Personaggio.objects.select_related("tipologia").get(id=personaggio_id, proprietario=request.user)
        except Personaggio.DoesNotExist:
            return Response({"error": "Personaggio non trovato o non appartenente all'utente."}, status=status.HTTP_404_NOT_FOUND)

        try:
            pivot = PersonaggioCerimoniale.objects.select_related("cerimoniale").get(
                personaggio=personaggio,
                cerimoniale_id=cerimoniale_id,
            )
        except PersonaggioCerimoniale.DoesNotExist:
            return Response({"error": "Cerimoniale non posseduto."}, status=status.HTTP_400_BAD_REQUEST)

        cerimoniale = pivot.cerimoniale
        acquired_at = pivot.data_acquisizione

        event_in_corso, latest_event_start = get_event_context()
        if not is_modificabile_per_eventi(
            acquired_at,
            event_in_corso=event_in_corso,
            latest_event_start=latest_event_start,
        ):
            return Response({"error": "Acquisto non revocabile in questo momento."}, status=status.HTTP_403_FORBIDDEN)

        credits_refund = rimborso_crediti_da_pivot(
            pivot, item=cerimoniale, acquired_at=acquired_at
        )

        if credits_refund:
            personaggio.modifica_crediti(credits_refund, f"Revocato acquisto cerimoniale: {cerimoniale.nome}")

        if hasattr(cerimoniale, "proposta_creazione") and cerimoniale.proposta_creazione:
            creatore = cerimoniale.proposta_creazione.personaggio
            if creatore and creatore.id != personaggio.id:
                royalty = int(round(float(credits_refund) * 0.10))
                if royalty > 0:
                    creatore.modifica_crediti(-royalty, f"Revocata royalty per l'acquisto di '{cerimoniale.nome}' da parte di {personaggio.nome}")
                    creatore.aggiungi_log(f"Ha ricevuto -{royalty} CR (revoca) di royalty per la tecnica '{cerimoniale.nome}'.")

        pivot.delete()
        personaggio.aggiungi_log(f"Ha revocato l'acquisto del cerimoniale '{cerimoniale.nome}'.")

        serializer = PersonaggioDetailSerializer(personaggio, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)


def qr_code_html_view(request: HttpRequest) -> HttpResponse:
    from personaggi.qr_logic import validate_qr_id

    raw_id = request.GET.get('id')
    if not raw_id:
        return HttpResponse("ID non fornito.", status=400)
    try:
        qr_pk = validate_qr_id(raw_id)
        qrcode = QrCode.objects.get(id=qr_pk)
    except (QrCode.DoesNotExist, ValueError):
        return HttpResponse("QrCode non trovato o ID non valido.", status=404)
    testo_contenuto = qrcode.testo
    if not testo_contenuto: testo_html = "<i>(Nessun testo definito per questo QrCode)</i>"
    else: testo_html = f"<p>{testo_contenuto}</p>" 
    html_response = f"""<!DOCTYPE html><html lang="it"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Dettaglio QrCode</title><style>body {{ font-family: sans-serif; margin: 2em; }}</style></head><body><h1>Contenuto del QrCode</h1><div>{testo_html}</div></body></html>"""
    return HttpResponse(html_response)

def generate_qr_data_uri(data_string: str) -> str:
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=10, border=4)
    qr.add_data(data_string)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    img_bytes = buffer.getvalue()
    img_base64 = base64.b64encode(img_bytes).decode("utf-8")
    return f"data:image/png;base64,{img_base64}"

def qr_code_list_view(request: HttpRequest) -> HttpResponse:
    qrcodes = QrCode.objects.all().order_by('-data_creazione')
    html_items = []
    box_style = "display: inline-block; vertical-align: top; border: 1px solid #ccc; padding: 15px; margin: 10px; text-align: center; max-width: 250px; word-wrap: break-word;"
    for qr in qrcodes:
        qr_id_str = str(qr.id)
        qr_img_data_uri = generate_qr_data_uri(qr_id_str)
        testo = escape(qr.testo) if qr.testo else "<i>(Nessun testo)</i>"
        html_items.append(f"""<div style="{box_style}"><img src="{qr_img_data_uri}" alt="QR Code per {qr_id_str}" width="200" height="200"><p style="font-family: monospace; font-size: 12px; margin-top: 10px;">{qr_id_str}</p><p>{testo}</p></div>""")
    html_body = "\n".join(html_items)
    html_response = f"""<!DOCTYPE html><html lang="it"><head><meta charset="UTF-8"><title>Elenco QrCode</title><style>body {{ font-family: sans-serif; padding: 1em; }}</style></head><body><h1>Elenco QrCode</h1><div>{html_body if html_body else "<p>Nessun QrCode trovato.</p>"}</div></body></html>"""
    return HttpResponse(html_response)

def qr_code_detail_view(request: HttpRequest, pk: string) -> HttpResponse:
    qr = get_object_or_404(QrCode, pk=pk)
    qr_id_str = str(qr.id)
    qr_img_data_uri = generate_qr_data_uri(qr_id_str)
    testo = escape(qr.testo) if qr.testo else "<i>(Nessun testo)</i>"
    box_style = "display: inline-block; border: 1px solid #ccc; padding: 20px; text-align: center;"
    html_item = f"""<div style="{box_style}"><img src="{qr_img_data_uri}" alt="QR Code per {qr_id_str}" width="300" height="300"><p style="font-family: monospace; font-size: 14px; margin-top: 15px;">{qr_id_str}</p><p style="font-size: 1.2em;">{testo}</p></div>"""
    html_response = f"""<!DOCTYPE html><html lang="it"><head><meta charset="UTF-8"><title>Dettaglio QrCode</title><style>body {{ font-family: sans-serif; padding: 1em; }}</style></head><body><h1>Dettaglio QrCode</h1><div>{html_item}</div></body></html>"""
    return HttpResponse(html_response)

class QrCodeDetailView(APIView):
    """
    Risoluzione QR: timer legacy (TimerQrCode), InnescoTimer, personaggio/inventario/oggetto/tecniche/manifesto.
    Per inventari non-personaggio richiede doppia scansione (vedi qr_logic.gestisci_scansione_inventario_qr).
    Query opzionale: ?personaggio_id=<id> (personaggio dell'utente autenticato) per permessi manifesto/inventario/innesco.

    Richiede autenticazione: mutazioni (timer, nodo, loot, …) e lettura schede non devono essere pubbliche.
    """

    permission_classes = [IsAuthenticated]

    def _response_minigioco_gate(self, request, qr_code, scanner_pg, bypass_sid=None, config_override=None):
        """None se il gate è superato; altrimenti Response (richiesto / bloccato)."""
        from personaggi import qr_minigioco

        gate = qr_minigioco.check_gate_minigioco(
            qr_code=qr_code,
            personaggio=scanner_pg,
            request=request,
            bypass_session_id=bypass_sid,
            config_override=config_override,
        )
        if not gate:
            return None
        if gate.get("tipo_modello") == "minigioco_bloccato":
            return Response(gate, status=status.HTTP_200_OK)
        if gate.get("blocked"):
            return Response(
                {"error": gate.get("error", "Accesso negato.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(gate, status=status.HTTP_200_OK)

    def get(self, request, qrcode_id, format=None):
        from personaggi.qr_logic import validate_qr_id

        try:
            qr_pk = validate_qr_id(qrcode_id)
            qr_code = QrCode.objects.select_related("vista").get(id=qr_pk)
        except ValueError:
            return Response({"error": "ID QrCode non valido."}, status=status.HTTP_400_BAD_REQUEST)
        except QrCode.DoesNotExist:
            return Response({"error": "QrCode non trovato."}, status=status.HTTP_404_NOT_FOUND)

        # Enigma: la scansione apre la risoluzione. Durante la cattura di una
        # sequenza i QR successivi non eseguono il proprio effetto.
        if not getattr(request, "_enigma_replay", False):
            from personaggi.enigma_service import intercetta_scansione

            scanner_enigma = None
            raw_pid_enigma = request.query_params.get("personaggio_id")
            if raw_pid_enigma not in (None, "") and request.user.is_authenticated:
                try:
                    scanner_enigma = Personaggio.objects.filter(
                        pk=int(raw_pid_enigma), proprietario=request.user
                    ).first()
                except (TypeError, ValueError):
                    scanner_enigma = None
            intercetto = intercetta_scansione(qr_code, scanner_enigma)
            if intercetto is not None:
                if intercetto.get("blocked"):
                    return Response(
                        {"error": intercetto.get("error", "Enigma non disponibile.")},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                return Response(intercetto, status=status.HTTP_200_OK)

        from personaggi.contratti_service import risposta_qr_contratto

        risposta_contratto = risposta_qr_contratto(qr_code, request)
        if risposta_contratto is not None:
            return risposta_contratto

        # Pool QR randomico: priorità su negozio/carte/timer/trappola/serie/vista.
        # Un QR aggiunto al pool deve estrarre effetti dal pool, anche se era
        # collegato a un negozio mercante o ad altre associazioni.
        from personaggi import qr_random_pool

        scanner_pg_early = None
        raw_pid_early = request.query_params.get("personaggio_id")
        if raw_pid_early not in (None, ""):
            try:
                pid_early = int(raw_pid_early)
            except (TypeError, ValueError):
                pid_early = None
            if pid_early is not None and request.user.is_authenticated:
                scanner_pg_early = Personaggio.objects.filter(
                    pk=pid_early, proprietario=request.user
                ).first()
        bypass_sid_early = request.query_params.get("minigioco_session_id")

        if qr_random_pool.get_active_pool_for_qr(qr_code) is not None:
            pool_result = qr_random_pool.handle_pool_qr_scan(
                qr_code=qr_code,
                personaggio=scanner_pg_early,
                request=request,
                bypass_session_id=bypass_sid_early,
            )
            if pool_result:
                if pool_result.get("tipo_modello") == "minigioco_bloccato":
                    return Response(pool_result, status=status.HTTP_200_OK)
                if pool_result.get("blocked"):
                    return Response(
                        {"error": pool_result.get("error", "Accesso negato.")},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                return Response(pool_result, status=status.HTTP_200_OK)

        from personaggi.negozio_mercante_avista import negozio_da_vista_pk
        from personaggi.negozio_mercante_models import NegozioMercante
        from personaggi.negozio_mercante_service import build_listino

        negozio_mercante = NegozioMercante.objects.filter(qr_code=qr_code, attivo=True).first()
        if not negozio_mercante and qr_code.vista_id:
            candidato = negozio_da_vista_pk(qr_code.vista_id)
            if candidato and candidato.attivo:
                negozio_mercante = candidato
        if negozio_mercante:
            if not request.user.is_authenticated:
                return Response({"error": "Autenticazione richiesta."}, status=status.HTTP_401_UNAUTHORIZED)
            raw_pid = request.query_params.get("personaggio_id")
            if raw_pid in (None, ""):
                return Response(
                    {"error": "Parametro personaggio_id richiesto."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                pid = int(raw_pid)
            except (TypeError, ValueError):
                return Response({"error": "personaggio_id non valido."}, status=status.HTTP_400_BAD_REQUEST)
            scanner_pg = Personaggio.objects.filter(pk=pid, proprietario=request.user).first()
            if not scanner_pg:
                return Response({"error": "Personaggio non trovato."}, status=status.HTTP_404_NOT_FOUND)
            listino = build_listino(negozio_mercante, scanner_pg)
            return Response(
                {
                    "tipo_modello": "negozio_mercante",
                    "messaggio": listino.get("messaggio_accesso") or f"Negozio: {negozio_mercante.nome}",
                    "dati": listino,
                    "qrcode_id": qr_code.id,
                },
                status=status.HTTP_200_OK,
            )

        from personaggi.bustina_carte_avista import bustina_da_vista_pk
        from personaggi.carte_collezionabili_models import BustinaCarte, DuelloCarte
        from personaggi.carte_collezionabili_service import serializza_bustina_qr
        from personaggi.carte_lobby_service import serializza_scontro_qr
        from personaggi.scontro_carte_avista import duello_da_vista_pk

        duello_lobby = DuelloCarte.objects.filter(qr_code=qr_code).select_related("sfidante", "sfidato").first()
        if not duello_lobby and qr_code.vista_id:
            duello_lobby = duello_da_vista_pk(qr_code.vista_id)
        if duello_lobby and duello_lobby.stato in ("LOB", "PRE"):
            if not request.user.is_authenticated:
                return Response({"error": "Autenticazione richiesta."}, status=status.HTTP_401_UNAUTHORIZED)
            raw_pid = request.query_params.get("personaggio_id")
            if raw_pid in (None, ""):
                return Response(
                    {"error": "Parametro personaggio_id richiesto."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                pid = int(raw_pid)
            except (TypeError, ValueError):
                return Response({"error": "personaggio_id non valido."}, status=status.HTTP_400_BAD_REQUEST)
            scanner_pg = Personaggio.objects.filter(pk=pid, proprietario=request.user).first()
            if not scanner_pg:
                return Response({"error": "Personaggio non trovato."}, status=status.HTTP_404_NOT_FOUND)
            try:
                dati = serializza_scontro_qr(duello_lobby, scanner_pg)
            except ValidationError as exc:
                return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            return Response(
                {
                    "tipo_modello": "scontro_carte",
                    "messaggio": f"Scontro carte — {duello_lobby.sfidante.nome}",
                    "dati": dati,
                    "qrcode_id": qr_code.id,
                },
                status=status.HTTP_200_OK,
            )

        bustina_carte = BustinaCarte.objects.filter(qr_code=qr_code, attiva=True).first()
        if not bustina_carte and qr_code.vista_id:
            candidato = bustina_da_vista_pk(qr_code.vista_id)
            if candidato and candidato.attiva:
                bustina_carte = candidato
        if bustina_carte:
            if not request.user.is_authenticated:
                return Response({"error": "Autenticazione richiesta."}, status=status.HTTP_401_UNAUTHORIZED)
            raw_pid = request.query_params.get("personaggio_id")
            if raw_pid in (None, ""):
                return Response(
                    {"error": "Parametro personaggio_id richiesto."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                pid = int(raw_pid)
            except (TypeError, ValueError):
                return Response({"error": "personaggio_id non valido."}, status=status.HTTP_400_BAD_REQUEST)
            scanner_pg = Personaggio.objects.filter(pk=pid, proprietario=request.user).first()
            if not scanner_pg:
                return Response({"error": "Personaggio non trovato."}, status=status.HTTP_404_NOT_FOUND)
            dati = serializza_bustina_qr(bustina_carte, scanner_pg)
            return Response(
                {
                    "tipo_modello": "bustina_carte",
                    "messaggio": dati.get("nome") or f"Bustina: {bustina_carte.nome}",
                    "dati": dati,
                    "qrcode_id": qr_code.id,
                },
                status=status.HTTP_200_OK,
            )

        scanner_pg = None
        raw_pid = request.query_params.get("personaggio_id")
        if raw_pid not in (None, ""):
            try:
                pid = int(raw_pid)
            except (TypeError, ValueError):
                pid = None
            if pid is not None:
                scanner_pg = Personaggio.objects.filter(pk=pid, proprietario=request.user).first()
        bypass_sid = request.query_params.get("minigioco_session_id")

        configurazione_timer = getattr(qr_code, "configurazione_timer", None)
        if configurazione_timer:
            gate_resp = self._response_minigioco_gate(
                request, qr_code, scanner_pg, bypass_sid=bypass_sid
            )
            if gate_resp is not None:
                return gate_resp
            return self.gestisci_scansione_timer(configurazione_timer)

        # Credito deposito / Trappola / SerieQr standalone (OneToOne su QrCode, non A_vista)
        from personaggi import qr_random_pool
        from personaggi.models import QrCreditoDeposito, SerieQr, Trappola

        credito_cfg = QrCreditoDeposito.objects.filter(qr_code=qr_code).first()
        if credito_cfg:
            if not scanner_pg:
                return Response(
                    {"error": "Parametro personaggio_id richiesto per il QR credito."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            gate_resp = self._response_minigioco_gate(
                request, qr_code, scanner_pg, bypass_sid=bypass_sid
            )
            if gate_resp is not None:
                return gate_resp
            result = qr_logic.applica_credito_deposito_qr(
                qr=qr_code, config=credito_cfg, personaggio=scanner_pg
            )
            if not result.get("ok"):
                return Response(
                    {"error": result.get("error"), "message": result.get("message")},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return Response(result, status=status.HTTP_200_OK)

        trappola = Trappola.objects.filter(qr_code=qr_code).first()
        if trappola:
            if not scanner_pg:
                return Response(
                    {"error": "Parametro personaggio_id richiesto per la trappola."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            gate_resp = self._response_minigioco_gate(
                request, qr_code, scanner_pg, bypass_sid=bypass_sid
            )
            if gate_resp is not None:
                return gate_resp
            return Response(
                qr_random_pool.apply_trappola_standalone(
                    trappola=trappola,
                    personaggio=scanner_pg,
                    qr_code=qr_code,
                ),
                status=status.HTTP_200_OK,
            )

        serie_qr = SerieQr.objects.filter(qr_code=qr_code).select_related("serie").first()
        if serie_qr:
            if not scanner_pg:
                return Response(
                    {"error": "Parametro personaggio_id richiesto per la serie."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            gate_resp = self._response_minigioco_gate(
                request, qr_code, scanner_pg, bypass_sid=bypass_sid
            )
            if gate_resp is not None:
                return gate_resp
            serie_result = qr_random_pool.apply_serie_standalone(
                serie_qr=serie_qr,
                personaggio=scanner_pg,
                qr_code=qr_code,
            )
            if serie_result.get("blocked"):
                return Response(
                    {"error": serie_result.get("error", "Errore serie.")},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return Response(serie_result, status=status.HTTP_200_OK)

        # Pool già gestito sopra (priorità su mercante/carte/timer/trappola/serie)

        vista_obj = qr_code.vista
        if vista_obj is None:
            return Response(
                {
                    "tipo_modello": "qrcode_scollegato",
                    "messaggio": "Questo QrCode è valido ma non è collegato a nessun oggetto.",
                    "qrcode_id": qr_code.id,
                    "testo_qrcode": qr_code.testo,
                },
                status=status.HTTP_200_OK,
            )

        from pilotaggio.qr_sottosistema import (
            build_scan_payload,
            minigioco_richiesto_per_ripara,
            sottosistema_per_qr,
        )

        sottosistema = sottosistema_per_qr(qr_code)
        if sottosistema is not None:
            pilot_ripara = request.query_params.get("pilot_ripara", "").lower() in (
                "1",
                "true",
                "yes",
                "on",
            )
            if pilot_ripara and minigioco_richiesto_per_ripara(qr_code):
                from personaggi import qr_minigioco

                gate = qr_minigioco.check_gate_minigioco(
                    qr_code=qr_code,
                    personaggio=scanner_pg,
                    request=request,
                    bypass_session_id=None,
                )
                if gate:
                    if gate.get("tipo_modello") == "minigioco_bloccato":
                        return Response(gate, status=status.HTTP_200_OK)
                    if gate.get("blocked"):
                        return Response(
                            {"error": gate.get("error", "Accesso negato.")},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                    return Response(gate, status=status.HTTP_200_OK)
            return Response(
                build_scan_payload(
                    qr_code=qr_code,
                    sottosistema=sottosistema,
                    scanner_pg=scanner_pg,
                ),
                status=status.HTTP_200_OK,
            )

        gate_resp = self._response_minigioco_gate(
            request, qr_code, scanner_pg, bypass_sid=bypass_sid
        )
        if gate_resp is not None:
            return gate_resp

        # Innesco timer (sottoclasse A_vista)
        inn_timer = InnescoTimer.objects.filter(pk=vista_obj.pk).first()
        if inn_timer:
            if not scanner_pg:
                return Response(
                    {"error": "Parametro personaggio_id richiesto (personaggio dell'utente collegato)."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            payload, err = qr_logic.attiva_innesco_timer_per_personaggio(scanner_pg, inn_timer)
            if err:
                return Response({"error": err}, status=status.HTTP_403_FORBIDDEN)
            return Response(
                {
                    "tipo_modello": "timer_innesco",
                    "messaggio": (
                        f"Innesco timer «{payload['nome']}» — {payload.get('istanza') or ''} avviato."
                    ),
                    "dati": {
                        "id": payload.get("id"),
                        "nome": payload["nome"],
                        "istanza": payload.get("istanza") or "",
                        "scadenza": payload["scadenza"].isoformat() if payload.get("scadenza") else None,
                        "segnale_luminoso": payload.get("segnale_luminoso", True),
                        "recipient_personaggio_ids": payload.get("recipient_personaggio_ids") or [],
                    },
                    "qrcode_id": qr_code.id,
                },
                status=status.HTTP_200_OK,
            )

        nodo = Nodo.objects.filter(pk=vista_obj.pk).first()
        if nodo:
            if not scanner_pg:
                return Response(
                    {"error": "Parametro personaggio_id richiesto per la scansione nodo."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            blocked = _gioco_live_bloccato_response(request, campagna=scanner_pg.campagna)
            if blocked:
                return blocked
            res = qr_logic.applica_effetto_nodo_scan(scanner_pg, nodo)
            if not res.get("ok"):
                if res.get("error") == "nodo_in_cooldown":
                    return Response(
                        {
                            "tipo_modello": "nodo",
                            "messaggio": "Nodo in cooldown. Riprova più tardi.",
                            "dati": {
                                "nome": nodo.nome,
                                "tipo_nodo": nodo.tipo_nodo,
                            },
                            "qrcode_id": qr_code.id,
                        },
                        status=status.HTTP_200_OK,
                    )
                return Response({"error": "Impossibile attivare il nodo."}, status=status.HTTP_400_BAD_REQUEST)

            serializer = NodoSerializer(nodo)
            payload = dict(serializer.data)
            payload.update(
                {
                    "era_abbreviazione": res.get("era_abbreviazione"),
                    "tipo_nodo_pre": res.get("tipo_nodo_pre"),
                    "tipo_nodo_post": res.get("tipo_nodo_post"),
                    "cooldown_until": res.get("cooldown_until"),
                    "cooldown_minutes": res.get("cooldown_minutes"),
                    "reward": {
                        "pool": res.get("pool"),
                        "crediti": res.get("crediti"),
                        "note": res.get("note"),
                    },
                }
            )
            return Response(
                {
                    "tipo_modello": "nodo",
                    "messaggio": "Nodo attivato.",
                    "dati": payload,
                    "qrcode_id": qr_code.id,
                },
                status=status.HTTP_200_OK,
            )

        data = None
        model_type = None

        # Inventario personaggio (stesso id inventario_ptr)
        if Personaggio.objects.filter(inventario_ptr_id=vista_obj.pk).exists():
            pg = Personaggio.objects.select_related("tipologia", "inventario_ptr").get(inventario_ptr_id=vista_obj.pk)
            model_type = "personaggio"
            serializer = PersonaggioPublicSerializer(pg)
            data = serializer.data

        elif hasattr(vista_obj, "oggetto"):
            model_type = "oggetto"
            ser = OggettoSerializer(vista_obj.oggetto, context={"request": request, "personaggio": scanner_pg})
            data = ser.data
            if scanner_pg:
                ok_take, msg_take = qr_logic.oggetto_puo_essere_acquisito_da_qr(scanner_pg, vista_obj.oggetto)
                data = dict(data)
                data["puo_acquisire_da_qr"] = ok_take
                data["messaggio_acquisizione_qr"] = msg_take or None
            data = dict(data)
            data.update(qr_logic.qr_usi_info(qr_code))

        elif hasattr(vista_obj, "attivata"):
            model_type = "attivata"
            serializer = AttivataSerializer(vista_obj.attivata)
            data = dict(serializer.data)
            data.update(qr_logic.qr_usi_info(qr_code))

        elif hasattr(vista_obj, "infusione"):
            model_type = "infusione"
            t = vista_obj.infusione
            serializer = InfusioneSerializer(t, context={"request": request, "personaggio": scanner_pg})
            data = dict(serializer.data)
            if scanner_pg:
                ok_u, msg_u = scanner_pg.valida_acquisto_tecnica(t)
                data["tecnica_usabile"] = ok_u
                data["tecnica_usabilita_messaggio"] = msg_u
                data["gia_posseduta"] = scanner_pg.infusioni_possedute.filter(pk=t.pk).exists()
            data.update(qr_logic.qr_usi_info(qr_code))

        elif hasattr(vista_obj, "tessitura"):
            model_type = "tessitura"
            t = vista_obj.tessitura
            serializer = TessituraSerializer(t, context={"request": request, "personaggio": scanner_pg})
            data = dict(serializer.data)
            if scanner_pg:
                ok_u, msg_u = scanner_pg.valida_acquisto_tecnica(t)
                data["tecnica_usabile"] = ok_u
                data["tecnica_usabilita_messaggio"] = msg_u
                data["gia_posseduta"] = scanner_pg.tessiture_possedute.filter(pk=t.pk).exists()
            data.update(qr_logic.qr_usi_info(qr_code))

        elif hasattr(vista_obj, "cerimoniale"):
            model_type = "cerimoniale"
            t = vista_obj.cerimoniale
            serializer = CerimonialeSerializer(t, context={"request": request, "personaggio": scanner_pg})
            data = dict(serializer.data)
            if scanner_pg:
                ok_u, msg_u = scanner_pg.valida_acquisto_tecnica(t)
                data["tecnica_usabile"] = ok_u
                data["tecnica_usabilita_messaggio"] = msg_u
                data["gia_posseduta"] = scanner_pg.cerimoniali_posseduti.filter(pk=t.pk).exists()
            data.update(qr_logic.qr_usi_info(qr_code))

        elif hasattr(vista_obj, "manifesto"):
            model_type = "manifesto"
            data = qr_logic.risolvi_payload_manifesto(vista_obj.manifesto, scanner_pg)

        elif Inventario.objects.filter(pk=vista_obj.pk).exists() and not Personaggio.objects.filter(
            inventario_ptr_id=vista_obj.pk
        ).exists():
            if not request.user.is_authenticated:
                return Response(
                    {"error": "Autenticazione richiesta per accedere a un inventario QR."},
                    status=status.HTTP_401_UNAUTHORIZED,
                )
            inv = Inventario.objects.get(pk=vista_obj.pk)
            if not scanner_pg:
                return Response(
                    {
                        "error": "Per inventari QR serve personaggio_id (personaggio attivo dell'utente).",
                        "qrcode_id": qr_code.id,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            scan_info = qr_logic.gestisci_scansione_inventario_qr(
                user=request.user,
                personaggio=scanner_pg,
                qr_code=qr_code,
                inventario=inv,
            )
            if scan_info.get("fase") == "attesa":
                return Response(
                    {
                        "tipo_modello": "inventario_attesa_conferma",
                        "messaggio": "Attendi almeno 30 secondi e scansiona di nuovo lo stesso QR per confermare.",
                        "dati": {
                            **scan_info,
                            "inventario_id": inv.id,
                            "nome": inv.nome,
                        },
                        "qrcode_id": qr_code.id,
                    },
                    status=status.HTTP_200_OK,
                )
            # fase confermato: stesse regole di payload_inventario_confermato
            model_type = "inventario"
            data = qr_logic.payload_inventario_confermato(
                inventario=inv,
                personaggio=scanner_pg,
                request=request,
            )

        else:
            model_type = "a_vista"
            serializer = A_vistaSerializer(vista_obj)
            data = serializer.data

        response_payload = {"tipo_modello": model_type, "dati": data, "qrcode_id": qr_code.id}
        return Response(response_payload, status=status.HTTP_200_OK) 
    
    def gestisci_scansione_timer(self, config):
        from personaggi.models import TimerQrCode

        ora_attuale = timezone.now()
        oggi = ora_attuale.date()

        with transaction.atomic():
            # Lock sulla config QR (carica giornaliera) e sullo stato tipologia.
            config = TimerQrCode.objects.select_for_update().select_related("tipologia").get(pk=config.pk)
            if config.ultima_attivazione == oggi:
                return Response(
                    {
                        "error": "carica_esaurita",
                        "message": (
                            "Carica esaurita per oggi! Questo componente può essere "
                            "attivato solo una volta al giorno."
                        ),
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

            stato, created = StatoTimerAttivo.objects.select_for_update().get_or_create(
                tipologia=config.tipologia,
                defaults={"data_fine": ora_attuale},
            )
            if not created and stato.data_fine > ora_attuale:
                stato.data_fine += timedelta(seconds=config.durata_secondi)
            else:
                stato.data_fine = ora_attuale + timedelta(seconds=config.durata_secondi)
            stato.save()
            config.ultima_attivazione = oggi
            config.save()

        channel_layer = get_channel_layer()
        async_to_sync(channel_layer.group_send)(
            "kor35_notifications",
            {
                "type": "send_notification",
                "message": {
                    "action": "TIMER_SYNC",
                    "payload": {
                        "id": stato.id,
                        "nome": config.tipologia.nome,
                        "data_fine": stato.data_fine.isoformat(),
                        "alert_suono": config.tipologia.alert_suono,
                        "notifica_push": config.tipologia.notifica_push,
                        "messaggio_in_app": config.tipologia.messaggio_in_app,
                    },
                },
            },
        )

        return Response(
            {
                "tipo_modello": "timer_attivato",
                "messaggio": f"Timer {config.tipologia.nome} avviato/esteso!",
                "dati": {"nome": config.tipologia.nome, "scadenza": stato.data_fine},
            }
        )
    
class PersonaggioMeView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request, format=None):
        try:
            # MODIFICA: Prefetch aggiornati per usare componenti__caratteristica
            active_campaign = _get_active_campaign(request)
            personaggio = Personaggio.objects.select_related(
                'tipologia', 'inventario_ptr'
            ).prefetch_related(
                'movimenti_credito', 'movimenti_pc', 
                'abilita_possedute', 'attivate_possedute__statistiche_base__statistica', 'attivate_possedute__elementi__elemento',
                
                # Aggiornato da __mattoni__mattone a __componenti__caratteristica
                'infusioni_possedute__statistiche_base__statistica', 'infusioni_possedute__componenti__caratteristica',
                'tessiture_possedute__statistiche_base__statistica', 'tessiture_possedute__componenti__caratteristica',
                
                Prefetch(
                    'inventario_ptr__tracciamento_oggetti',
                    queryset=OggettoInInventario.objects.filter(data_fine__isnull=True).select_related(
                        'oggetto__aura'
                    ).prefetch_related(
                        'oggetto__oggettostatisticabase_set__statistica', 
                        'oggetto__oggettostatistica_set__statistica', 
                        'oggetto__componenti__caratteristica',
                    ),
                    to_attr='tracciamento_oggetti_correnti'
                ),
                'abilita_possedute__statistiche__statistica', 
                'abilita_possedute__punteggio_acquisito__modifica_statistiche__statistica_modificata', 
                'inventario_ptr__tracciamento_oggetti__oggetto__statistiche__statistica',
            ).filter(proprietario=request.user, campagna=active_campaign).first()
            if not personaggio:
                personaggio = Personaggio.objects.select_related(
                    'tipologia', 'inventario_ptr'
                ).prefetch_related(
                    'movimenti_credito', 'movimenti_pc',
                    'abilita_possedute', 'attivate_possedute__statistiche_base__statistica', 'attivate_possedute__elementi__elemento',
                    'infusioni_possedute__statistiche_base__statistica', 'infusioni_possedute__componenti__caratteristica',
                    'tessiture_possedute__statistiche_base__statistica', 'tessiture_possedute__componenti__caratteristica',
                ).filter(proprietario=request.user).first()
            if not personaggio:
                raise Personaggio.DoesNotExist
        
        except Personaggio.DoesNotExist: 
            return Response({"error": "Nessun personaggio trovato per questo utente."}, status=status.HTTP_404_NOT_FOUND)

        # Sincronizza eventuali tick maturati prima di serializzare la scheda.
        personaggio.advance_recuperi_risorse()
        serializer = PersonaggioDetailSerializer(personaggio, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)

class StandardResultsSetPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100

class PersonaggioLogsListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PersonaggioLogSerializer
    pagination_class = StandardResultsSetPagination

    def get_queryset(self):
        return PersonaggioLog.objects.filter(
            personaggio__proprietario=self.request.user
        ).select_related('personaggio').order_by('-data')

class PersonaggioTransazioniListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TransazioneSospesaSerializer
    pagination_class = StandardResultsSetPagination

    def get_queryset(self):
        user = self.request.user
        tipo = self.request.query_params.get('tipo', 'entrata')
        char_id = self.request.query_params.get('char_id')
        
        qs_pg = Personaggio.objects.filter(proprietario=user)
        if char_id:
            qs_pg = qs_pg.filter(id=char_id)
            
        if not qs_pg.exists():
            return TransazioneSospesa.objects.none()

        pg_ids = list(qs_pg.values_list('id', flat=True))
        inventari_ids = list(qs_pg.values_list('inventario_ptr_id', flat=True))

        if tipo == 'uscita':
            return TransazioneSospesa.objects.filter(mittente__id__in=inventari_ids).select_related(
                'mittente', 'richiedente', 'oggetto'
            ).order_by('-data_richiesta')
        else:
            return TransazioneSospesa.objects.filter(richiedente__id__in=pg_ids).select_related(
                'mittente', 'richiedente', 'oggetto'
            ).order_by('-data_richiesta')

class CreditoMovimentoCreateView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request, format=None):
        try:
            personaggio = Personaggio.objects.get(proprietario=request.user)
        except Personaggio.DoesNotExist: return Response({"error": "Nessun personaggio trovato per questo utente."}, status=status.HTTP_404_NOT_FOUND)
        serializer = CreditoMovimentoCreateSerializer(data=request.data, context={'personaggio': personaggio})
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class PuntiCaratteristicaMovimentoCreateView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request, format=None):
        try:
            personaggio = Personaggio.objects.get(proprietario=request.user)
        except Personaggio.DoesNotExist: return Response({"error": "Nessun personaggio trovato per questo utente."}, status=status.HTTP_404_NOT_FOUND)
        serializer = PuntiCaratteristicaMovimentoCreateSerializer(data=request.data, context={'personaggio': personaggio})
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class TransazioneSospesaListView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request, format=None):
        try:
            personaggio = Personaggio.objects.get(proprietario=request.user)
        except Personaggio.DoesNotExist: return Response({"error": "Nessun personaggio trovato per questo utente."}, status=status.HTTP_404_NOT_FOUND)
        transazioni = TransazioneSospesa.objects.filter(mittente=personaggio.inventario_ptr, stato=STATO_TRANSAZIONE_IN_ATTESA)
        serializer = TransazioneSospesaSerializer(transazioni, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class TransazioneRichiediView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request, format=None):
        try:
            personaggio_richiedente = Personaggio.objects.get(proprietario=request.user)
        except Personaggio.DoesNotExist: return Response({"error": "Nessun personaggio trovato per questo utente (richiedente)."}, status=status.HTTP_404_NOT_FOUND)
        blocked = _gioco_live_bloccato_response(request, campagna=personaggio_richiedente.campagna)
        if blocked:
            return blocked
        serializer = TransazioneCreateSerializer(data=request.data, context={'richiedente': personaggio_richiedente})
        if serializer.is_valid():
            transazione = serializer.save()
            response_serializer = TransazioneSospesaSerializer(transazione)
            return Response(response_serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class TransazioneConfermaView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request, pk, format=None):
        try:
            personaggio_mittente = Personaggio.objects.get(proprietario=request.user)
        except Personaggio.DoesNotExist: return Response({"error": "Nessun personaggio trovato per questo utente."}, status=status.HTTP_404_NOT_FOUND)
        blocked = _gioco_live_bloccato_response(request, campagna=personaggio_mittente.campagna)
        if blocked:
            return blocked
        try:
            # Supporta sia sistema legacy che nuovo
            transazione = TransazioneSospesa.objects.filter(
                pk=pk, stato=STATO_TRANSAZIONE_IN_ATTESA
            ).filter(
                Q(mittente=personaggio_mittente.inventario_ptr) | 
                Q(destinatario=personaggio_mittente) |
                Q(iniziatore=personaggio_mittente)
            ).first()
            if not transazione:
                return Response({"error": "Transazione non trovata, già processata o non autorizzata."}, status=status.HTTP_404_NOT_FOUND)
        except TransazioneSospesa.DoesNotExist: return Response({"error": "Transazione non trovata, già processata o non autorizzata."}, status=status.HTTP_404_NOT_FOUND)
        serializer = TransazioneConfermaSerializer(data=request.data, context={'transazione': transazione})
        if serializer.is_valid():
            try:
                serializer.save()
                return Response({"success": f"Transazione {serializer.validated_data['azione']}ta."}, status=status.HTTP_200_OK)
            except Exception as e: return Response({"error": f"Errore durante l'azione: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class TransazioneAvanzataCreateView(APIView):
    """Crea una nuova transazione avanzata con proposta iniziale"""
    permission_classes = [IsAuthenticated]
    
    def post(self, request, format=None):
        try:
            iniziatore = Personaggio.objects.get(proprietario=request.user)
        except Personaggio.DoesNotExist:
            return Response({"error": "Nessun personaggio trovato per questo utente."}, status=status.HTTP_404_NOT_FOUND)
        blocked = _gioco_live_bloccato_response(request, campagna=iniziatore.campagna)
        if blocked:
            return blocked
        
        from .serializers import TransazioneAvanzataCreateSerializer
        serializer = TransazioneAvanzataCreateSerializer(data=request.data, context={'iniziatore': iniziatore})
        if serializer.is_valid():
            try:
                transazione = serializer.save()
                response_serializer = TransazioneSospesaSerializer(transazione)
                return Response(response_serializer.data, status=status.HTTP_201_CREATED)
            except Exception as e:
                return Response({"error": f"Errore durante la creazione: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class TransazioneDetailView(APIView):
    """Dettaglio di una transazione con tutte le proposte"""
    permission_classes = [IsAuthenticated]
    
    def get(self, request, pk, format=None):
        try:
            personaggio = Personaggio.objects.get(proprietario=request.user)
        except Personaggio.DoesNotExist:
            return Response({"error": "Nessun personaggio trovato."}, status=status.HTTP_404_NOT_FOUND)
        
        try:
            transazione = TransazioneSospesa.objects.filter(
                pk=pk
            ).filter(
                Q(mittente=personaggio.inventario_ptr) | 
                Q(richiedente=personaggio) |
                Q(destinatario=personaggio) |
                Q(iniziatore=personaggio)
            ).prefetch_related(
                'proposte__oggetti_da_dare', 'proposte__oggetti_da_ricevere', 'proposte__autore',
                'proposte__consumabili_da_dare', 'proposte__consumabili_da_ricevere',
            ).first()
            
            if not transazione:
                return Response({"error": "Transazione non trovata o non autorizzata."}, status=status.HTTP_404_NOT_FOUND)
            
            serializer = TransazioneSospesaSerializer(transazione)
            return Response(serializer.data, status=status.HTTP_200_OK)
        except TransazioneSospesa.DoesNotExist:
            return Response({"error": "Transazione non trovata."}, status=status.HTTP_404_NOT_FOUND)

class PropostaTransazioneCreateView(APIView):
    """Aggiunge una proposta (controproposta o rilancio) a una transazione"""
    permission_classes = [IsAuthenticated]
    
    def post(self, request, pk, format=None):
        try:
            autore = Personaggio.objects.get(proprietario=request.user)
        except Personaggio.DoesNotExist:
            return Response({"error": "Nessun personaggio trovato per questo utente."}, status=status.HTTP_404_NOT_FOUND)
        blocked = _gioco_live_bloccato_response(request, campagna=autore.campagna)
        if blocked:
            return blocked
        
        try:
            transazione = TransazioneSospesa.objects.filter(
                pk=pk, stato=STATO_TRANSAZIONE_IN_ATTESA
            ).filter(
                Q(destinatario=autore) | Q(iniziatore=autore)
            ).first()
            
            if not transazione:
                return Response({"error": "Transazione non trovata o non autorizzata."}, status=status.HTTP_404_NOT_FOUND)
            
            # Verifica che l'autore sia parte della transazione
            if transazione.iniziatore != autore and transazione.destinatario != autore:
                return Response({"error": "Non sei autorizzato a proporre per questa transazione."}, status=status.HTTP_403_FORBIDDEN)
            
            from .serializers import PropostaTransazioneCreateSerializer
            serializer = PropostaTransazioneCreateSerializer(
                data=request.data, 
                context={'transazione': transazione, 'autore': autore}
            )
            if serializer.is_valid():
                proposta = serializer.save()
                response_serializer = PropostaTransazioneSerializer(proposta)
                return Response(response_serializer.data, status=status.HTTP_201_CREATED)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except TransazioneSospesa.DoesNotExist:
            return Response({"error": "Transazione non trovata."}, status=status.HTTP_404_NOT_FOUND)
    
class PersonaggioListView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request, format=None):
        active_campaign = _get_active_campaign(request)
        default_campaign = _get_default_campaign()
        queryset = Personaggio.objects.filter(proprietario=request.user, campagna=active_campaign).select_related(
            "era", "prefettura", "prefettura__era", "social_profile"
        )
        if active_campaign and default_campaign and active_campaign.id != default_campaign.id:
            queryset = Personaggio.objects.filter(
                proprietario=request.user
            ).filter(
                Q(campagna=active_campaign) | Q(campagna=default_campaign, tipologia__giocante=False)
            ).select_related("era", "prefettura", "prefettura__era", "social_profile")
        if _can_operate_in_campaign(request.user, active_campaign, needs_master=True) and request.query_params.get('view_all') == 'true':
            queryset = Personaggio.objects.filter(campagna=active_campaign).select_related("era", "prefettura", "prefettura__era", "social_profile")
            if active_campaign and default_campaign and active_campaign.id != default_campaign.id:
                queryset = Personaggio.objects.filter(
                    Q(campagna=active_campaign) | Q(campagna=default_campaign, tipologia__giocante=False)
                ).select_related("era", "prefettura", "prefettura__era", "social_profile")
        serializer = PersonaggioListSerializer(queryset, many=True, context={"request": request})
        data = serializer.data

        if queryset and request.user and (request.user.is_authenticated):
            pref = UserSocialPreference.objects.filter(user=request.user).select_related("preferred_personaggio").first()
            pref_id = pref.preferred_personaggio_id if pref else None
            for row in data:
                row["is_main"] = bool(pref_id and int(row.get("id")) == int(pref_id))

        return Response(data, status=status.HTTP_200_OK)


def _preferred_personaggio_payload(pref):
    personaggio = pref.preferred_personaggio if pref else None
    slug = None
    if personaggio is not None and personaggio.campagna_id:
        slug = personaggio.campagna.slug
    return {
        "preferred_personaggio_id": personaggio.id if personaggio is not None else None,
        "campagna_slug": slug,
    }


class PreferredPersonaggioView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        pref = (
            UserSocialPreference.objects.filter(user=request.user)
            .select_related("preferred_personaggio__campagna")
            .first()
        )
        return Response(_preferred_personaggio_payload(pref), status=status.HTTP_200_OK)

    def post(self, request):
        preferred_id = request.data.get("preferred_personaggio_id")
        preferred = None
        if preferred_id not in (None, "", "null"):
            preferred = get_object_or_404(
                Personaggio.objects.select_related("campagna"),
                id=preferred_id,
                proprietario=request.user,
            )
        pref, _ = UserSocialPreference.objects.get_or_create(user=request.user)
        pref.preferred_personaggio = preferred
        pref.save(update_fields=["preferred_personaggio", "updated_at"])
        pref.preferred_personaggio = preferred
        return Response(_preferred_personaggio_payload(pref), status=status.HTTP_200_OK)
    
class PersonaggioDetailView(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request, pk, format=None):
        active_campaign = _get_active_campaign(request)
        default_campaign = _get_default_campaign()
        # Workaround temporaneo: se la migrazione DB con i nuovi campi
        # `caratteristica_2` / `caratteristica_3` non è ancora applicata,
        # le query su Abilita verrebbero a 500. Deferiamo quelle colonne
        # finché la migrazione non viene eseguita.
        personaggio = get_object_or_404(
            Personaggio.objects.select_related("social_profile").prefetch_related(
                Prefetch(
                    'abilita_possedute',
                    queryset=Abilita.objects.defer('caratteristica_2', 'caratteristica_3').select_related('caratteristica'),
                ),
            ),
            pk=pk,
        )
        if active_campaign and personaggio.campagna_id != getattr(active_campaign, "id", None):
            is_png_kor35 = bool(
                default_campaign
                and personaggio.campagna_id == default_campaign.id
                and personaggio.tipologia_id
                and not personaggio.tipologia.giocante
            )
            if not is_png_kor35:
                return Response({"error": "Personaggio non visibile nella campagna selezionata."}, status=status.HTTP_403_FORBIDDEN)
        user = request.user
        if personaggio.proprietario != user and not (
            user.is_superuser or _can_operate_in_campaign(user, personaggio.campagna, needs_master=True)
        ):
            return Response({"error": "Non hai il permesso di visualizzare questo personaggio."}, status=status.HTTP_403_FORBIDDEN)
        _sync_coma_state(personaggio)
        personaggio.advance_recuperi_risorse()
        serializer = PersonaggioDetailSerializer(personaggio, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, pk, format=None):
        personaggio = get_object_or_404(Personaggio, pk=pk)

        # Controllo permessi (solo il proprietario o admin)
        if personaggio.proprietario != request.user and not (
            request.user.is_superuser
            or _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=True)
        ):
            return Response({"error": "Non hai il permesso di modificare questo personaggio."}, status=status.HTTP_403_FORBIDDEN)

        # Usiamo il serializer esistente con partial=True per l'update parziale
        serializer = PersonaggioDetailSerializer(personaggio, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class PersonaggioGameStateView(APIView):
    """
    GET: snapshot leggero per persistenza offline (tessiture, abilità, cerimoniali,
    equipaggiamento, pool PV/PA/PS/Chakra, runtime tessiture con timer, ecc.).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, pk, format=None):
        active_campaign = _get_active_campaign(request)
        default_campaign = _get_default_campaign()
        personaggio = get_object_or_404(
            Personaggio.objects.select_related("social_profile").prefetch_related(
                Prefetch(
                    "abilita_possedute",
                    queryset=Abilita.objects.defer("caratteristica_2", "caratteristica_3").select_related(
                        "caratteristica"
                    ),
                ),
            ),
            pk=pk,
        )
        if active_campaign and personaggio.campagna_id != getattr(active_campaign, "id", None):
            is_png_kor35 = bool(
                default_campaign
                and personaggio.campagna_id == default_campaign.id
                and personaggio.tipologia_id
                and not personaggio.tipologia.giocante
            )
            if not is_png_kor35:
                return Response(
                    {"error": "Personaggio non visibile nella campagna selezionata."},
                    status=status.HTTP_403_FORBIDDEN,
                )
        user = request.user
        if personaggio.proprietario != user and not (
            user.is_superuser or _can_operate_in_campaign(user, personaggio.campagna, needs_master=True)
        ):
            return Response(
                {"error": "Non hai il permesso di visualizzare questo personaggio."},
                status=status.HTTP_403_FORBIDDEN,
            )
        _sync_coma_state(personaggio)
        personaggio.advance_recuperi_risorse()
        return Response(serialize_personaggio_offline_game_state(personaggio, request), status=status.HTTP_200_OK)


class PersonaggioModificatoriDettagliatiView(APIView):
    """
    Restituisce i dettagli dei modificatori di un personaggio con la fonte di provenienza.
    Endpoint: GET /api/personaggi/<pk>/modificatori-dettagliati/
    Opzionale: ?parametro=<nome_parametro> per filtrare una singola statistica
    """
    permission_classes = [IsAuthenticated]
    
    def get(self, request, pk, format=None):
        personaggio = get_object_or_404(Personaggio, pk=pk)
        user = request.user
        
        # Controllo permessi
        if personaggio.proprietario != user and not (
            user.is_superuser or _can_operate_in_campaign(user, personaggio.campagna, needs_master=True)
        ):
            return Response(
                {"error": "Non hai il permesso di visualizzare questo personaggio."}, 
                status=status.HTTP_403_FORBIDDEN
            )
        
        # Ottieni i dettagli
        dettagli = personaggio.get_modificatori_dettagliati()
        
        # Filtro opzionale per una singola statistica
        parametro_filter = request.query_params.get('parametro', None)
        if parametro_filter:
            if parametro_filter in dettagli:
                return Response({parametro_filter: dettagli[parametro_filter]}, status=status.HTTP_200_OK)
            else:
                return Response(
                    {"error": f"Parametro '{parametro_filter}' non trovato."}, 
                    status=status.HTTP_404_NOT_FOUND
                )
        
        return Response(dettagli, status=status.HTTP_200_OK)
    
class RubaView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request, format=None):
        char_id = request.data.get("personaggio_id")
        qs = Personaggio.objects.filter(proprietario=request.user)
        if char_id not in (None, ""):
            try:
                personaggio_richiedente = qs.filter(pk=int(char_id)).first()
            except (TypeError, ValueError):
                personaggio_richiedente = None
        else:
            personaggio_richiedente = qs.first()
        if not personaggio_richiedente:
            return Response(
                {"error": "Nessun personaggio trovato per questo utente (usa personaggio_id se ne hai più d'uno)."},
                status=status.HTTP_404_NOT_FOUND,
            )
        blocked = _gioco_live_bloccato_response(request, campagna=personaggio_richiedente.campagna)
        if blocked:
            return blocked
        serializer = RubaSerializer(data=request.data, context={"richiedente": personaggio_richiedente})
        if serializer.is_valid():
            try:
                oggetto_rubato = serializer.save()
                return Response({"success": f"Oggetto '{oggetto_rubato.nome}' rubato con successo!"}, status=status.HTTP_200_OK)
            except Exception as e: return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class AcquisisciView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request, format=None):
        char_id = request.data.get("personaggio_id")
        qs = Personaggio.objects.filter(proprietario=request.user)
        if char_id not in (None, ""):
            try:
                personaggio_richiedente = qs.filter(pk=int(char_id)).first()
            except (TypeError, ValueError):
                personaggio_richiedente = None
        else:
            personaggio_richiedente = qs.first()
        if not personaggio_richiedente:
            return Response(
                {"error": "Nessun personaggio trovato per questo utente (usa personaggio_id se ne hai più d'uno)."},
                status=status.HTTP_404_NOT_FOUND,
            )
        serializer = AcquisisciSerializer(data=request.data, context={"richiedente": personaggio_richiedente})
        if serializer.is_valid():
            item_acquisito = serializer.save()
            return Response({"success": f"'{item_acquisito.nome}' acquisito con successo!"}, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
@csrf_exempt
def download_icon_patch(request):
    model = request.GET.get("model")
    if not (request.user.is_superuser or request.user.has_perm(f"edit_{model}")): return HttpResponse("Not permitted")
    svg_icon = request.GET.get("icon")
    color = request.GET.get("color") 
    id = request.GET.get("id")
    if color and color.startswith('%23'): color = '#' + color[3:]
    svg_url = f"https://api.iconify.design/{svg_icon}.svg"
    params = {'color': color}
    try:
        response = requests.get(svg_url, params=params, timeout=5)
        if response.status_code == 200:
            save_path_relative_base = os.path.join(model) 
            save_path_absolute = os.path.join(settings.MEDIA_ROOT, save_path_relative_base)
            os.makedirs(save_path_absolute, exist_ok=True)
            filename = f"icon-{id}.svg"
            file_path_absolute = os.path.join(save_path_absolute, filename)
            with open(file_path_absolute, "wb") as f: f.write(response.content)
            save_path_base = getattr(settings, "ICON_PICKER_PATH", "") 
            file_path_relative = os.path.join(save_path_base, save_path_relative_base, filename)
            return HttpResponse(file_path_relative)
        else: return HttpResponse(f"Failed to download SVG file. Status code: {response.reason}", status=response.status_code)
    except requests.RequestException as e: return HttpResponse(f"Failed to contact Iconify API: {e}", status=500)
    except Exception as e: return HttpResponse(f"Internal server error: {e}", status=500)


class CacheRevisionView(APIView):
    """
    GET ?q=punteggi_all,personaggi_list:0,personaggio:42,negozio_listino
    Restituisce JSON { "punteggi_all": "<iso>", ... } per saltare fetch pesanti lato client.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, format=None):
        raw = request.query_params.get("q", "")
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        out = {}
        for part in parts:
            if part == "punteggi_all":
                out[part] = api_cache_revision.format_revision_iso(api_cache_revision.revision_punteggi_all())
            elif part == "negozio_listino":
                out[part] = api_cache_revision.format_revision_iso(api_cache_revision.revision_negozio_listino())
            elif part.startswith("personaggi_list:"):
                try:
                    view_all = part.split(":", 1)[1].strip() == "1"
                except IndexError:
                    out[part] = None
                    continue
                dt = api_cache_revision.revision_personaggi_list(request.user, view_all)
                out[part] = api_cache_revision.format_revision_iso(dt)
            elif part.startswith("personaggio:"):
                pk_str = part.split(":", 1)[1].strip()
                try:
                    pk = int(pk_str)
                except ValueError:
                    out[part] = None
                    continue
                personaggio = Personaggio.objects.filter(pk=pk).first()
                if not personaggio:
                    out[part] = None
                    continue
                user = request.user
                if personaggio.proprietario != user and not (
                    user.is_superuser or _can_operate_in_campaign(user, personaggio.campagna, needs_master=True)
                ):
                    out[part] = None
                    continue
                dt = api_cache_revision.revision_personaggio_detail(pk)
                out[part] = api_cache_revision.format_revision_iso(dt)
            else:
                out[part] = None
        return Response(out, status=status.HTTP_200_OK)


class EventoPremiApplicaView(APIView):
    """
    POST idempotente: accredita PC e crediti d'evento ai PG dell'utente iscritti,
    se siamo in un giorno d'evento e il premio non è già stato assegnato per quel PG/evento.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, format=None):
        from gestione_plot.evento_premi import applica_premi_presenza_eventi

        data = applica_premi_presenza_eventi(request.user)
        return Response(data, status=status.HTTP_200_OK)


class EventoGiocoStatoView(APIView):
    """GET: evento aperto e flag azioni live (furti, scambi, nodi, allibratore) lato client."""

    permission_classes = [IsAuthenticated]

    def get(self, request, format=None):
        from .transazioni_evento import gioco_stato_evento

        return Response(gioco_stato_evento(request), status=status.HTTP_200_OK)


def _gioco_live_bloccato_response(request, campagna=None):
    from .transazioni_evento import GIOCO_LIVE_BLOCCO_MSG, gioco_live_consentito

    if gioco_live_consentito(user=getattr(request, "user", None), campagna=campagna):
        return None
    return Response({"error": GIOCO_LIVE_BLOCCO_MSG}, status=status.HTTP_403_FORBIDDEN)


class PunteggiListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PunteggioDetailSerializer
    queryset = Punteggio.objects.select_related(
        "stat_costo_invio_proposta_cerimoniale",
        "stat_costo_creazione_cerimoniale",
        "stat_costo_acquisto_cerimoniale",
        "stat_costo_invio_proposta_infusione",
        "stat_costo_invio_proposta_tessitura",
        "stat_costo_creazione_infusione",
        "stat_costo_creazione_tessitura",
        "stat_costo_acquisto_infusione",
        "stat_costo_acquisto_tessitura",
        "stat_costo_forgiatura",
    ).order_by('tipo','ordine', 'nome')

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        data = response.data
        if isinstance(data, list):
            data.sort(
                key=lambda x: (
                    x.get("tipo") or "",
                    -(1 if (x.get("tipo") == "ST" and x.get("formula")) else 0),
                    x.get("ordine") if x.get("ordine") is not None else 10**9,
                    x.get("nome") or "",
                )
            )
        return response


class StatisticaContainerListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = StatisticaContainerSerializer

    def get_queryset(self):
        return (
            StatisticaContainer.objects.all()
            .select_related("parent")
            .prefetch_related("items", "items__statistica")
            .order_by("ordine", "nome")
        )
    
class MessaggioListView(generics.ListAPIView):
    serializer_class = MessaggioSerializer
    permission_classes = [IsAuthenticated]
    
    def get_serializer_context(self):
        context = super().get_serializer_context()
        personaggio_id = self.request.query_params.get('personaggio_id')
        if personaggio_id:
            try:
                context['personaggio'] = Personaggio.objects.get(id=personaggio_id)
            except Personaggio.DoesNotExist:
                pass
        return context
    
    def get_queryset(self):
        personaggio_id = self.request.query_params.get('personaggio_id')
        active_campaign = _get_active_campaign(self.request)
        user = self.request.user
        if not personaggio_id: return Messaggio.objects.none()
        try:
            target_pg = Personaggio.objects.get(id=personaggio_id)
        except Personaggio.DoesNotExist: return Messaggio.objects.none()
        from personaggi.chat_carriera import gruppi_chat_attivi_personaggio

        gruppi_chat_attivi_personaggio(target_pg)
        if target_pg.proprietario != user and not (
            user.is_superuser or _can_operate_in_campaign(user, target_pg.campagna, needs_master=True)
        ):
            return Messaggio.objects.none()
        q_broadcast = Q(tipo_messaggio=Messaggio.TIPO_BROADCAST)
        q_individuale = Q(tipo_messaggio=Messaggio.TIPO_INDIVIDUALE) & Q(destinatario_personaggio=target_pg)
        gruppi_id = target_pg.gruppi_appartenenza.values_list('id', flat=True)
        q_gruppo = Q(tipo_messaggio=Messaggio.TIPO_GRUPPO) & Q(destinatario_gruppo__id__in=gruppi_id)
        messaggi = (
            Messaggio.objects.filter(q_broadcast | q_individuale | q_gruppo, campagna=active_campaign)
            .select_related(
                "mittente",
                "mittente_personaggio",
                "mittente_personaggio__social_profile",
                "mittente_personaggio__proprietario",
                "destinatario_personaggio",
                "destinatario_personaggio__social_profile",
                "destinatario_gruppo",
                "destinatario_gruppo__carriera",
            )
            .order_by("-data_invio")
        )

        ids_cancellati = LetturaMessaggio.objects.filter(
            personaggio=target_pg, 
            cancellato=True
        ).values_list('messaggio_id', flat=True)

        # CORRETTO: Usa Subquery per ottenere il VALORE del campo 'letto'
        # Coalesce gestisce il caso None (quando non esiste il record) -> False
        lettura_stato = LetturaMessaggio.objects.filter(
            messaggio=OuterRef('pk'),
            personaggio=target_pg
        ).values('letto')[:1]
        
        return messaggi.exclude(id__in=ids_cancellati).annotate(
            is_letto_db=Coalesce(Subquery(lettura_stato), Value(False))
        )
    
class MessaggioActionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, action_type):
        personaggio_id = request.data.get('personaggio_id')
        if not personaggio_id: return Response({"error": "personaggio_id mancante"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            personaggio = Personaggio.objects.get(id=personaggio_id, proprietario=request.user)
            messaggio = Messaggio.objects.get(pk=pk) 
        except (Personaggio.DoesNotExist, Messaggio.DoesNotExist):
            return Response({"error": "Dati non validi"}, status=status.HTTP_404_NOT_FOUND)

        stato, created = LetturaMessaggio.objects.get_or_create(messaggio=messaggio, personaggio=personaggio)

        if action_type == 'leggi':
            stato.letto = True
            if not stato.data_lettura: stato.data_lettura = timezone.now()
            stato.save()
            return Response({"status": "Messaggio segnato come letto"})
        elif action_type == 'toggle_letto':
            stato.letto = not stato.letto
            if stato.letto and not stato.data_lettura:
                stato.data_lettura = timezone.now()
            stato.save()
            return Response({"status": "Stato lettura cambiato", "letto": stato.letto})
        elif action_type == 'cancella':
            stato.cancellato = True
            stato.save()
            return Response({"status": "Messaggio cancellato"})
        return Response({"error": "Azione non valida"}, status=status.HTTP_400_BAD_REQUEST)


class MessaggiUnreadCountsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """
        Ritorna gli unread a livello GIOCATORE (utente loggato), con dettaglio
        per personaggio e separazione player/staff.
        """
        user = request.user
        active_campaign = _get_active_campaign(request)
        personaggi = list(
            Personaggio.objects.filter(proprietario=user, campagna=active_campaign)
            .values("id", "nome")
            .order_by("id")
        )
        if not personaggi:
            return Response(
                {
                    "totals": {"player": 0, "staff": 0, "all": 0},
                    "by_scope": {"player": [], "staff": []},
                    "by_character": [],
                }
            )

        player_rows = []
        staff_rows = []
        pg_ids = [pg["id"] for pg in personaggi]
        pg_by_id = {pg["id"]: pg for pg in personaggi}
        membership = (
            Personaggio.objects.filter(id__in=pg_ids)
            .prefetch_related("gruppi_appartenenza")
            .in_bulk(pg_ids)
        )

        from personaggi.chat_carriera import gruppi_chat_attivi_personaggio

        for pg_id in pg_ids:
            target_pg = membership.get(pg_id)
            if not target_pg:
                continue
            pg = pg_by_id[pg_id]

            q_broadcast = Q(tipo_messaggio=Messaggio.TIPO_BROADCAST, campagna=active_campaign)
            q_individuale = (
                Q(tipo_messaggio=Messaggio.TIPO_INDIVIDUALE)
                & Q(destinatario_personaggio=target_pg)
                & Q(campagna=active_campaign)
            )
            gruppi_chat_attivi_personaggio(target_pg)
            gruppi_id = list(
                Gruppo.objects.filter(membri=target_pg).values_list("id", flat=True)
            )
            q_gruppo = (
                Q(tipo_messaggio=Messaggio.TIPO_GRUPPO)
                & Q(destinatario_gruppo__id__in=gruppi_id)
                & Q(campagna=active_campaign)
            )
            q_staff = (
                Q(tipo_messaggio=Messaggio.TIPO_STAFF)
                & Q(destinatario_personaggio=target_pg)
                & Q(campagna=active_campaign)
            )

            messaggi = Messaggio.objects.filter(q_broadcast | q_individuale | q_gruppo)
            ids_cancellati = LetturaMessaggio.objects.filter(
                personaggio=target_pg,
                cancellato=True,
            ).values_list("messaggio_id", flat=True)
            lettura_stato = LetturaMessaggio.objects.filter(
                messaggio=OuterRef("pk"),
                personaggio=target_pg,
            ).values("letto")[:1]

            unread_count = (
                messaggi.exclude(id__in=ids_cancellati)
                .annotate(is_letto_db=Coalesce(Subquery(lettura_stato), Value(False)))
                .filter(is_letto_db=False)
                .count()
            )
            unread_staff_count = (
                Messaggio.objects.filter(q_staff, cancellato_staff=False)
                .filter(letto_staff=False)
                .count()
            )

            if int(unread_count) > 0:
                player_rows.append(
                    {
                        "personaggio_id": pg["id"],
                        "personaggio_nome": pg["nome"],
                        "unread_count": int(unread_count),
                    }
                )
            if int(unread_staff_count) > 0:
                staff_rows.append(
                    {
                        "personaggio_id": pg["id"],
                        "personaggio_nome": pg["nome"],
                        "unread_count": int(unread_staff_count),
                    }
                )

        player_rows.sort(key=lambda r: (-int(r["unread_count"]), str(r["personaggio_nome"] or "")))
        staff_rows.sort(key=lambda r: (-int(r["unread_count"]), str(r["personaggio_nome"] or "")))

        merged = {}
        for row in player_rows + staff_rows:
            pid = row["personaggio_id"]
            if pid not in merged:
                merged[pid] = {
                    "personaggio_id": row["personaggio_id"],
                    "personaggio_nome": row["personaggio_nome"],
                    "unread_count": 0,
                }
            merged[pid]["unread_count"] += int(row["unread_count"])
        by_character = sorted(
            merged.values(),
            key=lambda r: (-int(r["unread_count"]), str(r["personaggio_nome"] or "")),
        )

        total_player = sum(int(r["unread_count"]) for r in player_rows)
        total_staff = sum(int(r["unread_count"]) for r in staff_rows)
        return Response(
            {
                "totals": {
                    "player": total_player,
                    "staff": total_staff,
                    "all": total_player + total_staff,
                },
                "by_scope": {"player": player_rows, "staff": staff_rows},
                "by_character": by_character,
            }
        )


class ConversazioniView(APIView):
    """Messaggi organizzati per conversazione (thread per controparte / staff)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        import re

        personaggio_id = request.query_params.get("personaggio_id")
        if not personaggio_id:
            return Response(
                {"error": "personaggio_id mancante"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            personaggio = Personaggio.objects.get(id=personaggio_id, proprietario=request.user)
        except Personaggio.DoesNotExist:
            return Response(
                {"error": "Personaggio non trovato"},
                status=status.HTTP_404_NOT_FOUND,
            )

        active_campaign = _get_active_campaign(request)
        from social.display_names import social_display_name
        from personaggi.chat_carriera import etichetta_chat_carriera, gruppi_chat_attivi_personaggio

        gruppi_chat = gruppi_chat_attivi_personaggio(personaggio)
        gruppo_by_id = {g.id: g for g in gruppi_chat}

        q_recv = Q(tipo_messaggio=Messaggio.TIPO_INDIVIDUALE) & Q(
            destinatario_personaggio=personaggio
        )
        q_sent = Q(tipo_messaggio=Messaggio.TIPO_INDIVIDUALE) & Q(
            mittente_personaggio=personaggio
        )
        q_staff_out = Q(tipo_messaggio=Messaggio.TIPO_STAFF) & Q(
            mittente_personaggio=personaggio
        )
        q_staff_in = Q(tipo_messaggio=Messaggio.TIPO_STAFF) & Q(
            destinatario_personaggio=personaggio
        )
        if gruppo_by_id:
            q_group = Q(tipo_messaggio=Messaggio.TIPO_GRUPPO) & Q(
                destinatario_gruppo_id__in=list(gruppo_by_id)
            )
        else:
            q_group = Q(pk__in=[])

        lettura_stato = LetturaMessaggio.objects.filter(
            messaggio=OuterRef("pk"),
            personaggio=personaggio,
        ).values("letto")[:1]

        messaggi = (
            Messaggio.objects.filter(q_recv | q_sent | q_staff_out | q_staff_in | q_group)
            .filter(campagna=active_campaign)
            .select_related(
                "mittente",
                "mittente_personaggio",
                "mittente_personaggio__social_profile",
                "mittente_personaggio__tipologia",
                "destinatario_personaggio",
                "destinatario_personaggio__social_profile",
                "destinatario_personaggio__tipologia",
                "destinatario_gruppo",
                "destinatario_gruppo__carriera",
                "destinatario_gruppo__carriera__tipo_carriera",
                "in_risposta_a",
            )
            .annotate(is_letto_db=Coalesce(Subquery(lettura_stato), Value(False)))
        )

        ids_cancellati = LetturaMessaggio.objects.filter(
            personaggio=personaggio,
            cancellato=True,
        ).values_list("messaggio_id", flat=True)
        messaggi = messaggi.exclude(id__in=ids_cancellati)

        def _shell_gruppo(gruppo):
            carriera = gruppo.carriera
            etichetta = etichetta_chat_carriera(carriera) if carriera is not None else "Gruppo"
            n_membri = gruppo.membri.count()
            membro = "membro" if n_membri == 1 else "membri"
            return {
                "conversazione_id": f"gruppo_{gruppo.id}",
                "tipo": "gruppo",
                "gruppo_id": gruppo.id,
                "permanente": True,
                "titolo": carriera.nome if carriera is not None else gruppo.nome,
                "sottotitolo": f"{etichetta} · {n_membri} {membro}",
                "messaggi": [],
                "partecipanti": [{"tipo": "gruppo", "id": gruppo.id, "nome": etichetta}],
                "ultimo_messaggio": None,
                "non_letti": 0,
            }

        def _thread_key(msg):
            # Chat-style: gruppo permanente, controparte (PG) o Staff.
            if msg.tipo_messaggio == Messaggio.TIPO_GRUPPO and msg.destinatario_gruppo_id in gruppo_by_id:
                return f"gruppo_{msg.destinatario_gruppo_id}", None
            if msg.tipo_messaggio == Messaggio.TIPO_STAFF or msg.is_staff_message:
                return "staff", None
            if msg.mittente_personaggio_id == personaggio.id:
                other = msg.destinatario_personaggio
            else:
                other = msg.mittente_personaggio
            if other:
                return f"pg_{other.id}", other
            if msg.mittente_id and (msg.mittente.is_staff or msg.mittente.is_superuser):
                return "staff", None
            return f"msg_{msg.id}", None

        conversazioni = {}
        for gruppo in gruppi_chat:
            shell = _shell_gruppo(gruppo)
            conversazioni[shell["conversazione_id"]] = shell

        for msg in messaggi:
            key, counterpart = _thread_key(msg)
            if key not in conversazioni:
                if key == "staff":
                    partecipanti = [{"tipo": "staff", "id": 0, "nome": "Staff"}]
                    titolo = "Staff"
                    extra = {"tipo": "staff", "permanente": False}
                elif counterpart is not None:
                    from personaggi.png_presenza_social import (
                        CAMPO_CHIAMATA,
                        funzione_social_abilitata,
                    )

                    partecipanti = [
                        {
                            "tipo": "pg",
                            "id": counterpart.id,
                            "nome": social_display_name(counterpart),
                            "chiamabile": funzione_social_abilitata(counterpart, CAMPO_CHIAMATA),
                        }
                    ]
                    titolo = social_display_name(counterpart)
                    extra = {"tipo": "pg", "permanente": False}
                else:
                    partecipanti = []
                    titolo = msg.titolo or "Conversazione"
                    extra = {"tipo": "pg", "permanente": False}
                conversazioni[key] = {
                    "conversazione_id": key,
                    "titolo": titolo,
                    "messaggi": [],
                    "partecipanti": partecipanti,
                    "ultimo_messaggio": msg.data_invio,
                    "non_letti": 0,
                    **extra,
                }

            conversazioni[key]["messaggi"].append(msg)
            precedente = conversazioni[key]["ultimo_messaggio"]
            if precedente is None or msg.data_invio > precedente:
                conversazioni[key]["ultimo_messaggio"] = msg.data_invio

            is_incoming = msg.mittente_personaggio_id != personaggio.id
            if is_incoming and not bool(getattr(msg, "is_letto_db", False)):
                conversazioni[key]["non_letti"] += 1

        risultato = []
        for conv_data in conversazioni.values():
            conv_data["messaggi"].sort(key=lambda x: x.data_invio)
            ser = MessaggioSerializer(
                conv_data["messaggi"],
                many=True,
                context={"request": request, "personaggio": personaggio},
            )
            conv_data["messaggi"] = ser.data
            last = conv_data["messaggi"][-1] if conv_data["messaggi"] else None
            anteprima = (last or {}).get("titolo") or ""
            if last and last.get("testo"):
                plain = re.sub(r"<[^>]+>", " ", last["testo"] or "")
                plain = re.sub(r"\s+", " ", plain).strip()
                anteprima = plain[:100] + ("…" if len(plain) > 100 else "")
            allegati_bits = []
            if last:
                crediti = int(last.get("crediti_allegati") or 0)
                oggetti = last.get("oggetti_allegati_snapshot") or []
                if crediti > 0:
                    allegati_bits.append(f"{crediti} crediti")
                if oggetti:
                    allegati_bits.append(
                        f"{len(oggetti)} oggett{'o' if len(oggetti) == 1 else 'i'}"
                    )
            if allegati_bits:
                prefix = "Allegati: " + " · ".join(allegati_bits)
                anteprima = f"{prefix} — {anteprima}" if anteprima else prefix
            if not anteprima and conv_data.get("tipo") == "gruppo":
                anteprima = "Chat di gruppo. Scrivi ai membri."
            conv_data["anteprima"] = anteprima
            risultato.append(conv_data)

        def _ordina_conversazione(conv):
            ts = conv.get("ultimo_messaggio")
            ts_value = ts.timestamp() if ts is not None else 0
            return (0 if conv.get("permanente") else 1, -ts_value, str(conv.get("titolo") or ""))

        risultato.sort(key=_ordina_conversazione)
        return Response(risultato)


class ConversazioneLeggiView(APIView):
    """Segna come letti i messaggi in arrivo di una conversazione (anche chat di gruppo)."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        personaggio_id = request.data.get("personaggio_id")
        conversazione_id = str(request.data.get("conversazione_id") or "").strip()
        if not personaggio_id or not conversazione_id:
            return Response(
                {"error": "personaggio_id e conversazione_id sono obbligatori"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            personaggio = Personaggio.objects.get(id=personaggio_id, proprietario=request.user)
        except Personaggio.DoesNotExist:
            return Response({"error": "Personaggio non trovato"}, status=status.HTTP_404_NOT_FOUND)

        active_campaign = _get_active_campaign(request)
        from personaggi.chat_carriera import gruppi_chat_attivi_personaggio, segna_messaggi_letti

        qs = Messaggio.objects.filter(campagna=active_campaign)
        if conversazione_id == "staff":
            qs = qs.filter(
                Q(tipo_messaggio=Messaggio.TIPO_STAFF) | Q(is_staff_message=True)
            ).filter(
                Q(mittente_personaggio=personaggio) | Q(destinatario_personaggio=personaggio)
            )
        elif conversazione_id.startswith("gruppo_"):
            try:
                gruppo_id = int(conversazione_id.split("_", 1)[1])
            except (TypeError, ValueError):
                return Response({"error": "conversazione_id non valido"}, status=status.HTTP_400_BAD_REQUEST)
            gruppi_ids = {g.id for g in gruppi_chat_attivi_personaggio(personaggio)}
            if gruppo_id not in gruppi_ids:
                return Response({"error": "Chat non disponibile"}, status=status.HTTP_403_FORBIDDEN)
            qs = qs.filter(tipo_messaggio=Messaggio.TIPO_GRUPPO, destinatario_gruppo_id=gruppo_id)
        elif conversazione_id.startswith("pg_"):
            try:
                other_id = int(conversazione_id.split("_", 1)[1])
            except (TypeError, ValueError):
                return Response({"error": "conversazione_id non valido"}, status=status.HTTP_400_BAD_REQUEST)
            qs = qs.filter(tipo_messaggio=Messaggio.TIPO_INDIVIDUALE).filter(
                (Q(mittente_personaggio=personaggio) & Q(destinatario_personaggio_id=other_id))
                | (Q(destinatario_personaggio=personaggio) & Q(mittente_personaggio_id=other_id))
            )
        else:
            return Response({"error": "conversazione_id non valido"}, status=status.HTTP_400_BAD_REQUEST)

        ids_cancellati = LetturaMessaggio.objects.filter(
            personaggio=personaggio,
            cancellato=True,
        ).values_list("messaggio_id", flat=True)
        ids = list(
            qs.exclude(id__in=ids_cancellati)
            .exclude(mittente_personaggio=personaggio)
            .values_list("id", flat=True)
        )
        segna_messaggi_letti(personaggio, ids)
        return Response({"status": "letto", "conversazione_id": conversazione_id, "non_letti": 0})


class MessaggioGruppoCreateView(APIView):
    """Scrive nella chat permanente di una Korp o di un Dipartimento."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        personaggio_id = request.data.get("personaggio_id")
        gruppo_id = request.data.get("gruppo_id")
        testo = request.data.get("testo")
        titolo = request.data.get("titolo") or ""
        if not personaggio_id or not gruppo_id or not str(testo or "").strip():
            return Response(
                {"error": "personaggio_id, gruppo_id e testo sono obbligatori"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            personaggio = Personaggio.objects.get(id=personaggio_id, proprietario=request.user)
            gruppo = Gruppo.objects.select_related("carriera", "carriera__tipo_carriera").get(pk=gruppo_id)
        except (Personaggio.DoesNotExist, Gruppo.DoesNotExist):
            return Response({"error": "Dati non validi"}, status=status.HTTP_404_NOT_FOUND)

        from personaggi.chat_carriera import crea_messaggio_gruppo, personaggio_puo_scrivere_in_gruppo

        if not personaggio_puo_scrivere_in_gruppo(personaggio, gruppo):
            return Response(
                {"error": "Non fai parte di questa chat."},
                status=status.HTTP_403_FORBIDDEN,
            )
        with transaction.atomic():
            messaggio = crea_messaggio_gruppo(
                personaggio=personaggio,
                gruppo=gruppo,
                testo=testo,
                titolo=titolo,
                campagna=personaggio.campagna or _get_active_campaign(request),
            )
        serializer = MessaggioSerializer(
            messaggio, context={"request": request, "personaggio": personaggio}
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class RispondiMessaggioView(APIView):
    """Risponde a un messaggio creando un thread (INDV o STAFF a seconda del contesto)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, messaggio_id):
        personaggio_id = request.data.get("personaggio_id")
        testo = request.data.get("testo")
        titolo = request.data.get("titolo", "")

        if not personaggio_id or not testo:
            return Response(
                {"error": "personaggio_id e testo sono obbligatori"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            personaggio = Personaggio.objects.get(id=personaggio_id, proprietario=request.user)
            messaggio_originale = Messaggio.objects.select_related(
                "mittente",
                "mittente_personaggio",
                "destinatario_personaggio",
                "destinatario_gruppo",
                "destinatario_gruppo__carriera",
            ).get(pk=messaggio_id)
        except (Personaggio.DoesNotExist, Messaggio.DoesNotExist):
            return Response({"error": "Dati non validi"}, status=status.HTTP_404_NOT_FOUND)

        if (
            messaggio_originale.tipo_messaggio == Messaggio.TIPO_GRUPPO
            and messaggio_originale.destinatario_gruppo_id
        ):
            from personaggi.chat_carriera import crea_messaggio_gruppo, personaggio_puo_scrivere_in_gruppo

            gruppo = messaggio_originale.destinatario_gruppo
            if not personaggio_puo_scrivere_in_gruppo(personaggio, gruppo):
                return Response(
                    {"error": "Non fai parte di questa chat."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            risposta = crea_messaggio_gruppo(
                personaggio=personaggio,
                gruppo=gruppo,
                testo=testo,
                titolo=titolo or f"Re: {messaggio_originale.titolo}",
                campagna=personaggio.campagna,
            )
            serializer = MessaggioSerializer(
                risposta, context={"request": request, "personaggio": personaggio}
            )
            return Response(serializer.data, status=status.HTTP_201_CREATED)

        to_staff = (
            messaggio_originale.tipo_messaggio == Messaggio.TIPO_STAFF
            or messaggio_originale.is_staff_message
            or (
                messaggio_originale.mittente
                and (messaggio_originale.mittente.is_staff or messaggio_originale.mittente.is_superuser)
                and not messaggio_originale.mittente_personaggio_id
            )
        )

        if to_staff:
            risposta = Messaggio.objects.create(
                mittente_personaggio=personaggio,
                tipo_messaggio=Messaggio.TIPO_STAFF,
                titolo=titolo or f"Re: {messaggio_originale.titolo}",
                testo=testo,
                in_risposta_a=messaggio_originale,
                is_staff_message=True,
                campagna=personaggio.campagna,
            )
        else:
            if messaggio_originale.mittente_personaggio_id == personaggio.id:
                dest = messaggio_originale.destinatario_personaggio
            else:
                dest = messaggio_originale.mittente_personaggio
            if not dest:
                return Response(
                    {"error": "Impossibile determinare il destinatario della risposta"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            risposta = Messaggio.objects.create(
                mittente_personaggio=personaggio,
                destinatario_personaggio=dest,
                tipo_messaggio=Messaggio.TIPO_INDIVIDUALE,
                titolo=titolo or f"Re: {messaggio_originale.titolo}",
                testo=testo,
                in_risposta_a=messaggio_originale,
                is_staff_message=False,
                campagna=personaggio.campagna,
            )

        serializer = MessaggioSerializer(
            risposta, context={"request": request, "personaggio": personaggio}
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class MessaggioAdminSentListView(generics.ListAPIView):
    serializer_class = MessaggioSerializer
    permission_classes = [permissions.IsAuthenticated, IsStaffOrMaster]

    def get_queryset(self):
        active_campaign = _get_active_campaign(self.request)
        return Messaggio.objects.filter(
            mittente=self.request.user,
            salva_in_cronologia=True,
            campagna=active_campaign,
        ).order_by("-data_invio")


class MessaggioBroadcastCreateView(generics.CreateAPIView):
    serializer_class = MessaggioBroadcastCreateSerializer
    permission_classes = [permissions.IsAuthenticated, IsStaffOrMaster]

    def perform_create(self, serializer):
        serializer.save(
            mittente=self.request.user,
            tipo_messaggio=Messaggio.TIPO_BROADCAST,
            campagna=_get_active_campaign(self.request),
        )


class WebPushSubscribeView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]
    def post(self, request):
        try:
            data = request.data
            keys = data.get('keys', {})
            endpoint = data.get('endpoint')
            p256dh = keys.get('p256dh')
            auth = keys.get('auth')
            if not endpoint or not p256dh or not auth: return Response({"error": "Dati sottoscrizione incompleti"}, status=400)
            user_agent = request.META.get('HTTP_USER_AGENT', 'Unknown')
            browser_info = user_agent[:100] if user_agent else 'Unknown' 
            subscription, created = SubscriptionInfo.objects.get_or_create(endpoint=endpoint, defaults={'browser': browser_info, 'auth': auth, 'p256dh': p256dh})
            if not created:
                subscription.auth = auth
                subscription.p256dh = p256dh
                subscription.browser = browser_info
                subscription.save()
            PushInformation.objects.get_or_create(user=request.user, subscription=subscription)
            return Response({"status": "success", "message": "Sottoscrizione salvata."}, status=201)
        except Exception as e:
            return Response({"error": str(e)}, status=400)
        

class FcmRegisterView(APIView):
    """Registra/aggiorna un device token FCM (shell Android Capacitor)."""

    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from personaggi.models import FcmDeviceToken

        token = str(request.data.get('token') or '').strip()
        platform = str(request.data.get('platform') or FcmDeviceToken.PLATFORM_ANDROID).strip().lower()
        app_id = str(request.data.get('app_id') or '').strip()[:128]
        if not token:
            return Response({"error": "Token FCM mancante."}, status=400)
        if platform not in {c[0] for c in FcmDeviceToken.PLATFORM_CHOICES}:
            platform = FcmDeviceToken.PLATFORM_ANDROID
        user_agent = (request.META.get('HTTP_USER_AGENT') or '')[:256]
        obj, created = FcmDeviceToken.objects.update_or_create(
            token=token,
            defaults={
                'user': request.user,
                'platform': platform,
                'app_id': app_id,
                'user_agent': user_agent,
                'is_active': True,
            },
        )
        # Un token non può appartenere a due utenti: update_or_create già riassegna.
        return Response(
            {"status": "success", "created": created, "id": str(obj.id)},
            status=201 if created else 200,
        )


class ModelliAuraListView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request, aura_id):
        modelli = ModelloAura.objects.filter(aura_id=aura_id).prefetch_related('mattoni_proibiti')
        serializer = ModelloAuraSerializer(modelli, many=True, context={'request': request})
        return Response(serializer.data)

class SelezionaModelloAuraView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request):
        pg_id = request.data.get('personaggio_id')
        mod_id = request.data.get('modello_id')
        personaggio = get_object_or_404(Personaggio, id=pg_id, proprietario=request.user)
        modello = get_object_or_404(ModelloAura, id=mod_id)
        esiste = PersonaggioModelloAura.objects.filter(personaggio=personaggio, modello_aura__aura=modello.aura).exists()
        if esiste: return Response({"error": "Hai già scelto un modello per questa aura. La scelta è definitiva."}, status=status.HTTP_400_BAD_REQUEST)
        PersonaggioModelloAura.objects.create(personaggio=personaggio, modello_aura=modello)
        personaggio.aggiungi_log(f"Ha scelto il modello di aura: {modello.nome} per {modello.aura.nome}")
        serializer = PersonaggioDetailSerializer(personaggio, context={'request': request})
        return Response(serializer.data)
    
class PropostaTecnicaViewSet(viewsets.ModelViewSet):
    serializer_class = PropostaTecnicaSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        character_id = self.request.query_params.get('char_id')
        user = self.request.user
        base = PropostaTecnica.objects.select_related(
            'personaggio__proprietario', 'aura', 'aura_infusione',
        ).prefetch_related('note_log', 'componenti__caratteristica')
        if character_id:
            return base.filter(personaggio_id=character_id, personaggio__proprietario=user)
        return base.filter(personaggio__proprietario=user)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if self.request.method == 'POST':
            char_id = self.request.data.get('personaggio_id')
            if char_id:
                try:
                    pg = Personaggio.objects.get(id=char_id, proprietario=self.request.user)
                    context['personaggio'] = pg
                except Personaggio.DoesNotExist: pass
        return context

    def perform_destroy(self, instance):
        if instance.stato not in STATI_PROPOSTA_MODIFICABILI:
            raise serializers.ValidationError("Non puoi cancellare una proposta già inviata.")
        instance.delete()

    @transaction.atomic
    @action(detail=True, methods=['post'])
    def invia_proposta(self, request, pk=None):
        # LOGICA AGGIORNATA PER USARE COMPONENTI INVECE DI MATTONI
        proposta = self.get_object()
        personaggio = proposta.personaggio
        if proposta.stato not in STATI_PROPOSTA_MODIFICABILI:
            return Response({"error": "La proposta non è in stato di bozza."}, status=status.HTTP_400_BAD_REQUEST)
        
        # Livello: tessiture/infusioni = somma mattoni; cerimoniali = livello proposto (manuale)
        livello = proposta.livello
        if proposta.tipo == 'CER':
            livello = getattr(proposta, 'livello_proposto', 1) or 1
        if livello == 0:
            return Response({"error": "La proposta deve avere almeno un componente / livello valido."}, status=status.HTTP_400_BAD_REQUEST)

        # Costo = quantità × statistica dell'aura (valore di scheda, non una costante).
        # Un rinvio addebita solo la differenza rispetto a costo_invio_pagato.
        costo_invio = calcola_costo_invio_proposta(personaggio, proposta)
        gia_pagato = int(proposta.costo_invio_pagato or 0)
        delta_crediti = costo_invio - gia_pagato
        if delta_crediti > 0 and personaggio.crediti < delta_crediti:
            return Response(
                {"error": f"Crediti insufficienti. Richiesti: {delta_crediti} CR."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        val_aura = personaggio.get_valore_aura_effettivo(proposta.aura)
        if val_aura < 1: return Response({"error": "Non possiedi l'aura selezionata."}, status=status.HTTP_400_BAD_REQUEST)
        from personaggi.models import Abilita
        max_liv = personaggio.max_livello_creazione(
            ambito=Abilita.AMBITO_CREAZIONE_TES_AURA, aura=proposta.aura
        )
        if livello > max_liv:
            return Response(
                {"error": f"Livello ({livello}) superiore al livello creazione consentito ({max_liv})."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        
        if proposta.tipo == 'CER':
            valore_cco = personaggio.get_valore_statistica('CCO')
            if valore_cco < livello:
                return Response({"error": f"Coralità (CCO) insufficiente (Serve {livello}, hai {valore_cco})."}, status=400)

        palette = aura_fonte_mattoni_per_proposta(proposta)
        if palette and palette.modelli_definiti.exists():
            if not personaggio.modelli_aura.filter(aura=palette).exists():
                return Response(
                    {
                        "error": (
                            f"È obbligatorio selezionare un modello di aura per «{palette.nome}» "
                            "prima di inviare questa proposta."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        componenti = list(proposta.componenti.select_related('caratteristica').all())
        comp_vals = {c.caratteristica_id: c.valore for c in componenti}

        # CHECK CARATTERISTICHE (tessiture / infusioni; mai per cerimoniali)
        if proposta.tipo in ('TES', 'INF'):
            punteggi_pg = personaggio.caratteristiche_per_contesto(
                proposta.tipo, proposta.aura, proposta.aura_infusione
            )
            for comp in componenti:
                caratt = comp.caratteristica
                val_richiesto = comp.valore
                val_posseduto = punteggi_pg.get(caratt.nome, 0)
                if val_posseduto < val_richiesto:
                    return Response(
                        {
                            "error": (
                                f"Non hai abbastanza {caratt.nome} per sostenere questa tecnica "
                                f"(Richiesto: {val_richiesto}, Hai: {val_posseduto})."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        # CHECK MODELLO AURA (palette mattoni: aura tessitura o aura infusione usata nei componenti)
        if palette:
            modello = personaggio.modelli_aura.filter(aura=palette).first()
            if modello:
                caratteristiche_usate_ids = {cid for cid, v in comp_vals.items() if v > 0}
                proibiti_ids = set(modello.mattoni_proibiti.values_list('id', flat=True))
                if proibiti_ids:
                    mattoni_violati = Mattone.objects.filter(
                        id__in=proibiti_ids,
                        aura=palette,
                        caratteristica_associata__id__in=caratteristiche_usate_ids,
                    )
                    if mattoni_violati.exists():
                        nomi = ", ".join([m.nome for m in mattoni_violati])
                        return Response(
                            {
                                "error": (
                                    "La proposta usa combinazioni (mattoni) proibite dal modello: "
                                    f"{nomi}."
                                )
                            },
                            status=status.HTTP_400_BAD_REQUEST,
                        )

                mattoni_obbligatori = modello.mattoni_obbligatori.all()
                if mattoni_obbligatori.exists():
                    for m_obb in mattoni_obbligatori:
                        if comp_vals.get(m_obb.caratteristica_associata_id, 0) < 1:
                            return Response(
                                {
                                    "error": (
                                        "La proposta manca di un componente obbligatorio: "
                                        f"{m_obb.nome} ({m_obb.caratteristica_associata.nome})."
                                    )
                                },
                                status=status.HTTP_400_BAD_REQUEST,
                            )

        if delta_crediti > 0:
            personaggio.modifica_crediti(
                -delta_crediti, f"Invio proposta {proposta.tipo}: {proposta.nome}"
            )
        elif delta_crediti < 0:
            personaggio.modifica_crediti(
                -delta_crediti,
                f"Rettifica invio proposta {proposta.tipo}: {proposta.nome}",
            )
        inviata_il = timezone.now()
        proposta.costo_invio_pagato = costo_invio
        proposta.stato = STATO_PROPOSTA_IN_VALUTAZIONE
        proposta.data_invio = inviata_il
        proposta.save()
        from .proposte_note import registra_nota_invio
        registra_nota_invio(proposta, quando=inviata_il)
        # get_object() aveva già in cache note_log: ricarica dopo l'insert.
        proposta = self.get_queryset().get(pk=proposta.pk)
        return Response(PropostaTecnicaSerializer(proposta).data, status=status.HTTP_200_OK)
    
class AdminPendingProposalsView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        active_campaign = _get_active_campaign(request)
        if not (
            request.user.is_superuser
            or _can_operate_in_campaign(request.user, active_campaign, needs_master=True)
        ):
            return Response({"count": 0})
        count = PropostaTecnica.objects.filter(stato=STATO_PROPOSTA_IN_VALUTAZIONE).count()
        return Response({"count": count})
    
class PersonaggioAutocompleteView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PersonaggioAutocompleteSerializer
    pagination_class = None
    
    def get_queryset(self):
        query = self.request.query_params.get('q', '').strip() # Strip per pulire spazi vuoti
        current_char_id = self.request.query_params.get('current_char_id')
        infusione_id = self.request.query_params.get('infusione_id')

        # MODIFICA: Se c'è infusione_id (selezione candidato), permettiamo query vuota
        # Altrimenti (autocomplete normale), richiediamo almeno 2 caratteri
        if not infusione_id and len(query) < 2: 
            return Personaggio.objects.none()
        
        # 1. Filtro base
        qs = Personaggio.objects.select_related("social_profile", "tipologia")
        
        # Se c'è una query di testo, filtriamo per nome o nickname InstaFame
        if query:
            qs = qs.filter(Q(nome__icontains=query) | Q(social_profile__nickname__icontains=query))
            
        if current_char_id: 
            qs = qs.exclude(id=current_char_id)
        
        # 2. Filtro per compatibilità innesto
        if infusione_id:
            try:
                inf = Infusione.objects.get(pk=infusione_id)
                valid_ids = []
                # Limitiamo il check python a 50 candidati per performance
                candidates = qs[:50] 
                for pg in candidates:
                    if GestioneOggettiService.verifica_requisiti_supporto_innesto(pg, inf):
                        valid_ids.append(pg.id)
                qs = qs.filter(id__in=valid_ids)
            except Infusione.DoesNotExist:
                pass

        from personaggi.png_presenza_social import queryset_presenza_social

        uso = (self.request.query_params.get("uso") or "").strip().lower()
        qs = queryset_presenza_social(qs, uso)

        return qs[:10]

class MessaggioPrivateCreateView(generics.CreateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = MessaggioCreateSerializer
    
    def perform_create(self, serializer):
        validated = serializer.validated_data
        is_staff_message = bool(validated.get('is_staff_message'))
        requested_sender = validated.get('mittente_personaggio')
        from django.core.exceptions import ValidationError as DjangoValidationError
        from personaggi.economia_crediti import (
            CONTO_DEPOSITO,
            parse_importi_messaggio,
            trasferisci_cessione_p2p,
        )
        try:
            crediti_corrente, crediti_deposito = parse_importi_messaggio(validated)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                {"crediti_da_inviare": exc.messages[0] if exc.messages else str(exc)}
            )
        crediti_totale = crediti_corrente + crediti_deposito
        conto_crediti = CONTO_DEPOSITO if crediti_deposito > 0 and crediti_corrente == 0 else "CORRENTE"
        oggetti_ids = list(dict.fromkeys(validated.get('oggetti_ids') or []))

        # Mittente: usa il personaggio selezionato in UI, altrimenti fallback al primo.
        if requested_sender:
            if requested_sender.proprietario_id != self.request.user.id:
                raise serializers.ValidationError({"mittente_personaggio_id": "Personaggio mittente non valido."})
            personaggio_mittente = requested_sender
        else:
            personaggio_mittente = Personaggio.objects.filter(proprietario=self.request.user).first()

        if not personaggio_mittente:
            raise serializers.ValidationError({"detail": "Nessun personaggio mittente disponibile."})

        if is_staff_message and (crediti_totale > 0 or oggetti_ids):
            raise serializers.ValidationError(
                {"detail": "Non puoi allegare crediti o oggetti nei messaggi allo staff."}
            )

        if not is_staff_message and (crediti_totale > 0 or oggetti_ids):
            from .transazioni_evento import GIOCO_LIVE_BLOCCO_MSG, gioco_live_consentito

            if not gioco_live_consentito(
                user=self.request.user,
                campagna=personaggio_mittente.campagna,
            ):
                raise serializers.ValidationError({"detail": GIOCO_LIVE_BLOCCO_MSG})

        if not is_staff_message and not validated.get('destinatario_personaggio'):
            raise serializers.ValidationError({"destinatario_id": "Destinatario obbligatorio."})

        campagna = personaggio_mittente.campagna
        mostra_proprietario = validated.get('mostra_proprietario_giocatore')
        if mostra_proprietario is None:
            mostra_proprietario = _default_mostra_proprietario_giocatore(self.request.user, campagna)

        with transaction.atomic():
            # Lock pessimista su mittente (e destinatario, se presente) prima dei check economici.
            personaggio_mittente = Personaggio.objects.select_for_update().get(id=personaggio_mittente.id)
            destinatario = validated.get('destinatario_personaggio')
            if destinatario:
                destinatario = (
                    Personaggio.objects.select_for_update()
                    .select_related("tipologia")
                    .get(id=destinatario.id)
                )
                if not is_staff_message:
                    from personaggi.png_presenza_social import messaggio_verso_personaggio_consentito

                    ok_dest, err_dest = messaggio_verso_personaggio_consentito(
                        personaggio_mittente, destinatario
                    )
                    if not ok_dest:
                        raise serializers.ValidationError({"destinatario_id": err_dest})

            oggetti_da_trasferire = []
            if not is_staff_message and oggetti_ids:
                oggetti_da_trasferire = list(
                    Oggetto.objects.filter(
                        id__in=oggetti_ids,
                        tracciamento_inventario__inventario=personaggio_mittente,
                        tracciamento_inventario__data_fine__isnull=True,
                    ).prefetch_related("potenziamenti_installati").distinct()
                )
                found_ids = {o.id for o in oggetti_da_trasferire}
                missing_ids = [oid for oid in oggetti_ids if oid not in found_ids]
                if missing_ids:
                    raise serializers.ValidationError(
                        {"oggetti_ids": f"Oggetti non trasferibili o non posseduti: {missing_ids}."}
                    )
                non_cedibili = []
                for o in oggetti_da_trasferire:
                    motivo = o.motivo_non_cedibile()
                    if motivo:
                        non_cedibili.append(f"{o.nome} ({motivo})")
                if non_cedibili:
                    raise serializers.ValidationError(
                        {"oggetti_ids": f"Non puoi inviare: {', '.join(non_cedibili)}."}
                    )

            # Crea messaggio.
            if is_staff_message:
                serializer.save(
                    mittente=self.request.user,
                    mittente_personaggio=personaggio_mittente,
                    tipo_messaggio=Messaggio.TIPO_STAFF,
                    is_staff_message=True,
                    destinatario_personaggio=None,
                    mostra_proprietario_giocatore=mostra_proprietario,
                    crediti_allegati=0,
                    crediti_corrente_allegati=0,
                    crediti_deposito_allegati=0,
                    oggetti_allegati_snapshot=[],
                )
            else:
                oggetti_snapshot = [
                    o.snapshot_allegato_messaggio() for o in oggetti_da_trasferire
                ]
                serializer.save(
                    mittente=self.request.user,
                    mittente_personaggio=personaggio_mittente,
                    destinatario_personaggio=destinatario,
                    mostra_proprietario_giocatore=mostra_proprietario,
                    crediti_allegati=int(crediti_totale),
                    conto_crediti_allegati=conto_crediti,
                    crediti_corrente_allegati=crediti_corrente,
                    crediti_deposito_allegati=crediti_deposito,
                    oggetti_allegati_snapshot=oggetti_snapshot,
                )

                # Applica trasferimenti allegati in modo atomico con la creazione messaggio.
                if crediti_totale > 0:
                    try:
                        trasferisci_cessione_p2p(
                            personaggio_mittente,
                            destinatario,
                            crediti_corrente,
                            crediti_deposito,
                            desc_out=f"Invio crediti via messaggio a {destinatario.nome}",
                            desc_in=f"Ricezione crediti via messaggio da {personaggio_mittente.nome}",
                            user=self.request.user,
                        )
                    except DjangoValidationError as exc:
                        raise serializers.ValidationError(
                            {"crediti_da_inviare": exc.messages[0] if exc.messages else str(exc)}
                        )

                for oggetto in oggetti_da_trasferire:
                    oggetto.trasferisci_in_inventario(destinatario)

        
        
class OggettoViewSet(viewsets.ModelViewSet):
    queryset = Oggetto.objects.all()
    serializer_class = OggettoSerializer

    def get_queryset(self): return super().get_queryset()

    @action(detail=False, methods=['post'])
    def craft(self, request):
        infusione_id = request.data.get('infusione_id')
        if not infusione_id: return Response({'error': 'infusione_id mancante'}, status=status.HTTP_400_BAD_REQUEST)
        infusione = get_object_or_404(Infusione, pk=infusione_id)
        if not hasattr(request.user, 'personaggi'): return Response({'error': 'Utente senza personaggi associati'}, status=status.HTTP_400_BAD_REQUEST)
        personaggio = request.user.personaggi.first() 
        if not personaggio: return Response({'error': 'Nessun personaggio trovato per questo utente'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            nuovo_oggetto = GestioneOggettiService.crea_oggetto_da_infusione(infusione, personaggio)
            serializer = self.get_serializer(nuovo_oggetto)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        except ValidationError as e: return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e: return Response({'error': f"Errore interno: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    # @action(detail=True, methods=['post'])
    # def monta(self, request, pk=None):
    #     oggetto_ospite = self.get_object() 
    #     potenziamento_id = request.data.get('potenziamento_id')
    #     if not potenziamento_id: return Response({'error': 'potenziamento_id mancante'}, status=status.HTTP_400_BAD_REQUEST)
    #     potenziamento = get_object_or_404(Oggetto, pk=potenziamento_id)
    #     personaggio = request.user.personaggi.first() # O logica migliore se ne ha più di uno
    #     if not personaggio:
    #         return Response({'error': 'Nessun personaggio attivo.'}, status=400)
    #     try:
    #         GestioneOggettiService.assembla_mod(personaggio, oggetto_ospite, potenziamento)
    #         serializer = self.get_serializer(oggetto_ospite)
    #         return Response(serializer.data, status=status.HTTP_200_OK)
    #     except ValidationError as e: return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'])
    def smonta(self, request, pk=None):
        oggetto_ospite = self.get_object()
        potenziamento_id = request.data.get('potenziamento_id')
        if not potenziamento_id: return Response({'error': 'potenziamento_id mancante'}, status=status.HTTP_400_BAD_REQUEST)
        potenziamento = get_object_or_404(Oggetto, pk=potenziamento_id, ospitato_su=oggetto_ospite)
        try:
            with transaction.atomic():
                potenziamento.ospitato_su = None
                potenziamento.save()
                inventario_destinazione = oggetto_ospite.inventario_corrente
                if inventario_destinazione: potenziamento.sposta_in_inventario(inventario_destinazione)
            serializer = self.get_serializer(oggetto_ospite)
            return Response(serializer.data, status=status.HTTP_200_OK)
        except Exception as e: return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'])
    def usa_carica(self, request, pk=None):
        oggetto = self.get_object()
        if oggetto.cariche_attuali <= 0:
            return Response({'error': 'Oggetto scarico o privo di cariche.'}, status=status.HTTP_400_BAD_REQUEST)
        personaggio = CostiAttivazioneService.proprietario_da_oggetto(oggetto)
        try:
            result = GestioneOggettiService.usa_carica_oggetto(oggetto, personaggio=personaggio)
        except ValidationError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        durata_secondi = 0
        if oggetto.infusione_generatrice:
            durata_secondi = oggetto.infusione_generatrice.durata_attivazione
        return Response({
            'status': 'success',
            'cariche_residue': result['cariche'],
            'timer_durata': durata_secondi,
        })

    @action(detail=True, methods=['post'])
    def ricarica(self, request, pk=None):
        from personaggi.models import proprietario_effettivo_oggetto

        oggetto = self.get_object()
        personaggio = proprietario_effettivo_oggetto(oggetto)
        if not personaggio:
            return Response({'error': 'Impossibile determinare il proprietario per il pagamento.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            result = GestioneOggettiService.ricarica_cariche_oggetto(oggetto, personaggio)
        except ValidationError as e:
            msg = "; ".join(str(m) for m in e.messages) if getattr(e, "messages", None) else str(e)
            return Response({'error': msg}, status=status.HTTP_400_BAD_REQUEST)
        if result["gia_carico"]:
            return Response({'message': 'Oggetto già completamente carico.'}, status=status.HTTP_200_OK)
        personaggio.refresh_from_db()
        return Response({
            'status': 'success',
            'cariche_attuali': result["cariche"],
            'costo_pagato': result["costo"],
            'crediti_residui': personaggio.crediti,
        })
        
@api_view(['POST'])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticated])
def equipaggia_item_view(request):
    char_id = request.data.get('char_id')
    item_id = request.data.get('item_id')
    slot_key = request.data.get('slot_key')
    pg = get_object_or_404(Personaggio, id=char_id)
    if pg.proprietario != request.user and not (
        request.user.is_superuser or _can_operate_in_campaign(request.user, pg.campagna, needs_master=True)
    ):
        return Response({"error": "Non autorizzato."}, status=403)
    oggetto = get_object_or_404(Oggetto, pk=item_id)
    try:
        stato = GestioneOggettiService.equipaggia_oggetto(pg, oggetto, slot_key=slot_key)
        return Response({"status": "success", "nuovo_stato": stato, "slot_equip": oggetto.slot_equip})
    except ValidationError as e:
        msg = e.message if hasattr(e, 'message') else str(e)
        return Response({"error": msg}, status=400)


@api_view(['POST'])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticated])
def danneggia_item_view(request):
    char_id = request.data.get('char_id')
    item_id = request.data.get('item_id')
    pg = get_object_or_404(Personaggio, id=char_id)
    if pg.proprietario != request.user and not (
        request.user.is_superuser or _can_operate_in_campaign(request.user, pg.campagna, needs_master=True)
    ):
        return Response({"error": "Non autorizzato."}, status=403)
    oggetto = get_object_or_404(Oggetto, pk=item_id)
    inventario_corrente = oggetto.inventario_corrente
    if not inventario_corrente or inventario_corrente.id != pg.id:
        return Response({"error": "Oggetto non presente nell'inventario del personaggio."}, status=400)
    oggetto.is_danneggiato = True
    oggetto.save(update_fields=['is_danneggiato', 'updated_at'])
    return Response({"status": "success", "is_danneggiato": True})


@api_view(['POST'])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticated])
def ripara_item_view(request):
    char_id = request.data.get('char_id')
    item_id = request.data.get('item_id')
    pg = get_object_or_404(Personaggio, id=char_id)
    if pg.proprietario != request.user and not (
        request.user.is_superuser or _can_operate_in_campaign(request.user, pg.campagna, needs_master=True)
    ):
        return Response({"error": "Non autorizzato."}, status=403)
    oggetto = get_object_or_404(Oggetto, pk=item_id)
    inventario_corrente = oggetto.inventario_corrente
    if not inventario_corrente or inventario_corrente.id != pg.id:
        return Response({"error": "Oggetto non presente nell'inventario del personaggio."}, status=400)
    oggetto.is_danneggiato = False
    oggetto.save(update_fields=['is_danneggiato', 'updated_at'])
    return Response({"status": "success", "is_danneggiato": False})


@api_view(['POST'])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticated])
def scarta_item_view(request):
    char_id = request.data.get('char_id')
    item_id = request.data.get('item_id')
    pg = get_object_or_404(Personaggio, id=char_id)
    if pg.proprietario != request.user and not (
        request.user.is_superuser or _can_operate_in_campaign(request.user, pg.campagna, needs_master=True)
    ):
        return Response({"error": "Non autorizzato."}, status=403)
    oggetto = get_object_or_404(Oggetto, pk=item_id)
    inventario_corrente = oggetto.inventario_corrente
    if not inventario_corrente or inventario_corrente.id != pg.id:
        return Response({"error": "Oggetto non presente nell'inventario del personaggio."}, status=400)

    rimborso = 0
    with transaction.atomic():
        if oggetto.oggetto_base_generatore_id:
            rimborso = max(0, int((oggetto.costo_acquisto or 0) // 2))
            if rimborso > 0:
                pg.modifica_crediti(rimborso, f"Rimborso scarto oggetto base: {oggetto.nome}")
        oggetto.potenziamenti_installati.all().delete()
        oggetto.delete()

    return Response({"status": "success", "rimborso_crediti": rimborso})

@api_view(['POST'])
@authentication_classes([TokenAuthentication]) 
@permission_classes([IsAuthenticated])
def assembla_item_view(request):
    char_id = request.data.get('char_id')
    host_id = request.data.get('host_id')
    mod_id = request.data.get('mod_id')
    use_academy = request.data.get('use_academy', False) # NUOVO PARAMETRO

    pg = get_object_or_404(Personaggio, id=char_id)
    if pg.proprietario != request.user and not (
        request.user.is_superuser or _can_operate_in_campaign(request.user, pg.campagna, needs_master=True)
    ):
        return Response({"error": "Non autorizzato."}, status=403)

    host = get_object_or_404(Oggetto, pk=host_id)
    mod = get_object_or_404(Oggetto, pk=mod_id)

    try:
        if use_academy:
            # --- LOGICA ACCADEMIA ---
            COSTO_ACCADEMIA = 100
            if pg.crediti < COSTO_ACCADEMIA:
                return Response({"error": f"Crediti insufficienti per l'Accademia. Servono {COSTO_ACCADEMIA} CR."}, status=400)
            
            with transaction.atomic():
                # 1. Pagamento
                pg.modifica_crediti(-COSTO_ACCADEMIA, "Pagamento servizio assemblaggio Accademia")
                
                # 2. Assemblaggio Forzato (check_skills=False)
                # L'Accademia ha sempre le skill necessarie.
                GestioneOggettiService.assembla_mod(pg, host, mod, check_skills=False)
                
            return Response({"status": "success", "message": "L'Accademia ha completato il lavoro."})
        
        else:
            # --- LOGICA STANDARD (Assemblaggio Fai-da-te) ---
            GestioneOggettiService.assembla_mod(pg, host, mod, check_skills=True)
            return Response({"status": "success", "message": "Assemblaggio completato"})

    except ValidationError as e:
        msg = e.message if hasattr(e, 'message') else str(e)
        return Response({"error": msg}, status=400)
    
    
@api_view(['POST'])
@authentication_classes([TokenAuthentication]) 
@permission_classes([IsAuthenticated])
def smonta_item_view(request):
    char_id = request.data.get('char_id')
    host_id = request.data.get('host_id')
    mod_id = request.data.get('mod_id')
    use_academy = request.data.get('use_academy', False)

    pg = get_object_or_404(Personaggio, id=char_id)
    if pg.proprietario != request.user and not (
        request.user.is_superuser or _can_operate_in_campaign(request.user, pg.campagna, needs_master=True)
    ):
        return Response({"error": "Non autorizzato."}, status=403)

    host = get_object_or_404(Oggetto, pk=host_id)
    mod = get_object_or_404(Oggetto, pk=mod_id)

    try:
        if use_academy:
            # Costo fisso Accademia (es. 100 crediti anche per smontare)
            COSTO_ACCADEMIA = 100
            if pg.crediti < COSTO_ACCADEMIA:
                return Response({"error": f"Crediti insufficienti. Servono {COSTO_ACCADEMIA} CR."}, status=400)
            
            with transaction.atomic():
                pg.modifica_crediti(-COSTO_ACCADEMIA, "Servizio smontaggio Accademia")
                # Skip skill check
                GestioneOggettiService.rimuovi_mod(pg, host, mod, check_skills=False)
                
            return Response({"status": "success", "message": "Smontaggio completato dall'Accademia."})
        else:
            # Fai da te (con check skill)
            GestioneOggettiService.rimuovi_mod(pg, host, mod, check_skills=True)
            return Response({"status": "success", "message": "Oggetto smontato con successo."})

    except ValidationError as e:
        return Response({"error": str(e)}, status=400)
    

# --- NUOVE CLASSI AGGIUNTE PER NEGOZIO E CRAFTING ---

class NegozioViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=['get'])
    def listino(self, request):
        """
        GET /api/negozio/listino/
        Restituisce tutti gli OggettiBase in vendita.
        """
        try:
            from personaggi.accademia_catalogo import oggetto_base_accademia_qs

            oggetti = oggetto_base_accademia_qs().select_related('classe_oggetto').order_by('tipo_oggetto', 'costo')
            personaggio = None
            char_id = request.query_params.get('char_id')
            if char_id:
                personaggio = Personaggio.objects.filter(pk=char_id, proprietario=request.user).first()
            serializer = OggettoBaseSerializer(
                oggetti,
                many=True,
                context={'personaggio': personaggio} if personaggio else {},
            )
            return Response(serializer.data)
        except Exception as e:
            return Response({"error": f"Errore server: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=False, methods=['post'])
    def acquista(self, request):
        """
        POST /api/negozio/acquista/
        """
        char_id = request.data.get('char_id')
        oggetto_base_id = request.data.get('oggetto_id')
        
        personaggio = get_object_or_404(Personaggio, pk=char_id, proprietario=request.user)
        
        try:
            # Usa il service per creare l'oggetto fisico dal template
            nuovo_oggetto = GestioneCraftingService.acquista_da_negozio(
                personaggio, oggetto_base_id, conto=request.data.get("conto") or "CORRENTE"
            )
            serializer = OggettoSerializer(nuovo_oggetto, context={'personaggio': personaggio})
            
            return Response({
                "status": "success", 
                "nuovo_oggetto": serializer.data
            }, status=status.HTTP_200_OK)
            
        except ValidationError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class CraftingViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=['post'])
    def avvia_forgiatura(self, request):
        char_id = request.data.get('char_id')
        inf_id = request.data.get('infusione_id')
        slot = request.data.get('slot_target')
        
        personaggio = get_object_or_404(Personaggio, pk=char_id, proprietario=request.user)
        infusione = get_object_or_404(Infusione, pk=inf_id)
        if not _campaign_feature_filter(request, Infusione.objects.filter(id=infusione.id), FEATURE_INFUSIONI).exists():
            return Response({"error": "Infusione non disponibile nella campagna attiva."}, status=status.HTTP_403_FORBIDDEN)
        if personaggio.campagna_id != infusione.campagna_id:
            return Response({"error": "Personaggio e infusione devono appartenere alla stessa campagna."}, status=status.HTTP_403_FORBIDDEN)
        
        try:
            forgiatura = GestioneCraftingService.avvia_forgiatura(personaggio, infusione, slot)
            return Response({
                "status": "started", 
                "fine_prevista": forgiatura.data_fine_prevista,
                "id_forgiatura": forgiatura.id
            }, status=status.HTTP_201_CREATED)
        except ValidationError as e:
            return Response({"error": str(e)}, status=400)

    @action(detail=False, methods=['post'])
    def completa_forgiatura(self, request):
        char_id = request.data.get('char_id')
        forg_id = request.data.get('forgiatura_id')
        slot_scelto = request.data.get('slot_scelto')
        target_id = request.data.get('target_id') # <--- LEGGI NUOVO PARAMETRO
        
        # Verifica chi sta chiamando (Il forgiatore)
        personaggio = get_object_or_404(Personaggio, pk=char_id, proprietario=request.user)
        
        # Verifica destinatario diretto (se presente)
        destinatario_obj = None
        if target_id:
            # SICUREZZA: Per l'installazione diretta, il target DEVE appartenere all'utente loggato.
            # Se fosse di un altro utente, bisognerebbe passare per il sistema di "Richiesta/Proposta".
            destinatario_obj = get_object_or_404(Personaggio, pk=target_id, proprietario=request.user)

        try:
            oggetto = GestioneCraftingService.completa_forgiatura(
                forg_id, 
                personaggio, 
                slot_scelto=slot_scelto,
                destinatario_diretto=destinatario_obj # <--- PASSA AL SERVICE
            )
            return Response({"status": "completed", "oggetto_id": oggetto.id}, status=200)
        except ValidationError as e:
            return Response({"error": str(e)}, status=400)

    @action(detail=False, methods=['get'])
    def coda_forgiatura(self, request):
        # ... (recupero pg come prima) ...
        char_id = request.query_params.get('char_id')
        pg = get_object_or_404(Personaggio, id=char_id)
        if pg.proprietario != request.user and not (
            request.user.is_superuser or _can_operate_in_campaign(request.user, pg.campagna, needs_master=True)
        ):
            return Response({"error": "Non autorizzato."}, status=403)

        coda = ForgiaturaInCorso.objects.filter(
            Q(personaggio=pg) | Q(destinatario_finale=pg)
        ).select_related('infusione__aura_richiesta', 'personaggio', 'destinatario_finale')
        
        data = []
        now = timezone.now()
        for task in coda:
            # ... (calcolo info_extra come prima) ...
            info_extra = ""
            if task.destinatario_finale and task.destinatario_finale != pg:
                 info_extra = f"Per: {task.destinatario_finale.nome}"
            elif task.personaggio != pg:
                 info_extra = f"Artigiano: {task.personaggio.nome}"

            data.append({
                "id": task.id,
                "infusione_id": task.infusione.id, # <--- AGGIUNTO QUESTO CAMPO
                "infusione_nome": task.infusione.nome,
                "infusione_slot_permessi": task.infusione.slot_corpo_permessi,
                "data_inizio": task.data_inizio,
                "data_fine": task.data_fine_prevista,
                "secondi_rimanenti": max(0, (task.data_fine_prevista - now).total_seconds()),
                "is_pronta": task.is_pronta,
                "info_extra": info_extra,
                "can_collect": (task.is_pronta and (
                    (task.destinatario_finale and task.destinatario_finale.id == pg.id) or 
                    (not task.destinatario_finale and task.personaggio.id == pg.id)
                ))
            })
        return Response(data)


    
class AssemblyValidationView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        """
        Controlla se l'assemblaggio è possibile tra Host e Component.
        Restituisce struttura compatibile con ItemAssemblyModal.jsx.
        """
        char_id = request.data.get('char_id')
        host_id = request.data.get('host_id')
        mod_id = request.data.get('mod_id')

        pg = get_object_or_404(Personaggio, pk=char_id, proprietario=request.user)
        host = get_object_or_404(Oggetto, pk=host_id)
        mod = get_object_or_404(Oggetto, pk=mod_id)

        # 1. Verifica Hardware (Compatibilità Fisica/Regole Classe)
        # Questo controllo verifica se l'oggetto "entra" fisicamente e rispetta la classe
        is_hardware_ok, hw_msg = GestioneOggettiService.verifica_compatibilita_hardware(host, mod, personaggio=pg)

        # 2. Verifica Competenze (Skill Personaggio)
        # Questo controllo verifica se il personaggio ha le capacità (Aura/Stats)
        can_do_self, skill_msg = GestioneOggettiService.verifica_competenza_assemblaggio(pg, host, mod)

        # Costruzione Risposta per il Frontend
        # 'is_valid': True se l'operazione è tecnicamente possibile (Hardware OK)
        # 'can_do_self': True se l'utente corrente può farla (Skill OK)
        response_data = {
            "is_valid": is_hardware_ok,          
            "error_message": None,               
            "warning": None,                     
            
            "can_do_self": can_do_self,          
            "requires_skill": not can_do_self,   
            
            "can_use_academy": is_hardware_ok,   
            
            "host_name": host.nome,
            "mod_name": mod.nome,
            "required_skill_name": "Aura Tecnologica" if host.is_tecnologico else "Aura Mondana - Assemblatore"
        }

        if not is_hardware_ok:
            # Se l'hardware non è compatibile, è un errore bloccante
            response_data["error_message"] = hw_msg
        elif not can_do_self:
            # Se manca solo la skill, è un warning (puoi chiedere a un tecnico)
            response_data["warning"] = skill_msg

        return Response(response_data)

class RichiestaAssemblaggioViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    # Serializer definito inline o in serializers.py. Per brevità lo definisco semplice qui o uso uno generico.
    # Assumiamo tu abbia creato RichiestaAssemblaggioSerializer in serializers.py
    # serializer_class = RichiestaAssemblaggioSerializer 

    def get_queryset(self):
        # Ritorna le richieste dove l'utente è committente o artigiano
        user = self.request.user
        return RichiestaAssemblaggio.objects.filter(
            Q(committente__proprietario=user) | Q(artigiano__proprietario=user)
        ).order_by('-data_creazione')

    @action(detail=False, methods=['post'])
    def crea(self, request):
        committente_id = request.data.get('committente_id')
        artigiano_nome = request.data.get('artigiano_nome') # O ID
        host_id = request.data.get('host_id')
        comp_id = request.data.get('comp_id')
        offerta = int(request.data.get('offerta', 0))

        committente = get_object_or_404(Personaggio, pk=committente_id, proprietario=request.user)
        
        # Trova artigiano (per nome esatto o parziale)
        artigiano = Personaggio.objects.filter(nome__iexact=artigiano_nome).exclude(pk=committente.id).first()
        if not artigiano:
            return Response({"error": "Artigiano non trovato."}, status=404)
            
        host = get_object_or_404(Oggetto, pk=host_id)
        comp = get_object_or_404(Oggetto, pk=comp_id)

        richiesta = RichiestaAssemblaggio.objects.create(
            committente=committente,
            artigiano=artigiano,
            oggetto_host=host,
            componente=comp,
            offerta_crediti=offerta
        )
        
        # Creiamo anche una notifica/messaggio per l'artigiano
        Messaggio.objects.create(
            mittente=request.user,
            tipo_messaggio=Messaggio.TIPO_INDIVIDUALE,
            destinatario_personaggio=artigiano,
            titolo="Richiesta di Lavoro",
            testo=f"{committente.nome} richiede il tuo intervento per assemblare {comp.nome} su {host.nome}. Offerta: {offerta} CR.",
            campagna=committente.campagna,
        )

        return Response({"status": "created", "id": richiesta.id}, status=201)

    @action(detail=True, methods=['post'])
    def accetta(self, request, pk=None):
        richiesta = self.get_object()
        if richiesta.artigiano.proprietario != request.user:
            return Response({"error": "Non autorizzato"}, status=403)
            
        try:
            GestioneOggettiService.elabora_richiesta_assemblaggio(richiesta.id, request.user)
            return Response({"status": "success", "message": "Lavoro completato!"})
        except ValidationError as e:
            return Response({"error": str(e)}, status=400)
            
    @action(detail=True, methods=['post'])
    def rifiuta(self, request, pk=None):
        richiesta = self.get_object()
        if richiesta.artigiano.proprietario != request.user:
             return Response({"error": "Non autorizzato"}, status=403)
        
        richiesta.stato = 'RIFI'
        richiesta.save()
        return Response({"status": "rejected"})
    
def post(self, request):
        """
        Controlla se l'assemblaggio è possibile tra Host e Component.
        Restituisce struttura compatibile con ItemAssemblyModal.jsx.
        """
        char_id = request.data.get('char_id')
        host_id = request.data.get('host_id')
        mod_id = request.data.get('mod_id')

        pg = get_object_or_404(Personaggio, pk=char_id, proprietario=request.user)
        host = get_object_or_404(Oggetto, pk=host_id)
        mod = get_object_or_404(Oggetto, pk=mod_id)

        # 1. Verifica Hardware (Compatibilità Fisica/Regole Classe)
        is_hardware_ok, hw_msg = GestioneOggettiService.verifica_compatibilita_hardware(host, mod, personaggio=pg)

        # 2. Verifica Competenze (Skill Personaggio)
        # Nota: questo controllo include anche l'hardware internamente, ma lo separiamo per chiarezza UI
        can_do_self, skill_msg = GestioneOggettiService.verifica_competenza_assemblaggio(pg, host, mod)

        # Costruzione Risposta per il Frontend
        response_data = {
            "is_valid": is_hardware_ok,          # Se False, l'oggetto non entra proprio (blocca tutto)
            "error_message": None,               # Messaggio di errore bloccante
            "warning": None,                     # Warning non bloccante
            
            "can_do_self": can_do_self,          # Se True, mostra tasto "Fai da te"
            "requires_skill": not can_do_self,   # Se True, mostra info skill mancante
            
            "can_use_academy": is_hardware_ok,   # L'accademia può farlo se l'hardware è compatibile
            
            "host_name": host.nome,
            "mod_name": mod.nome,
            "required_skill_name": "Aura Tecnologica" if host.is_tecnologico else "Aura Mondana - Assemblatore"
        }

        if not is_hardware_ok:
            response_data["error_message"] = hw_msg
        elif not can_do_self:
            # Se hardware ok ma mancano skill, non è un errore bloccante (puoi chiedere a tecnico)
            # Ma mettiamo un warning o info skill
            response_data["warning"] = skill_msg

        return Response(response_data)

class RichiestaAssemblaggioViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = RichiestaAssemblaggioSerializer 

    def get_queryset(self):
        user = self.request.user
        return RichiestaAssemblaggio.objects.filter(
            Q(committente__proprietario=user) | Q(artigiano__proprietario=user)
        ).order_by('-data_creazione')

    @action(detail=False, methods=['post'])
    def crea(self, request):
        # 1. Recupero Parametri Grezzi dal Frontend
        # Nota: Il frontend invia il target in 'committente_id' e se stesso in 'artigiano_nome'
        target_id_param = request.data.get('committente_id') 
        self_name_param = request.data.get('artigiano_nome')
        
        offerta = int(request.data.get('offerta', 0))
        tipo_op = request.data.get('tipo_operazione', 'INST')
        
        host_id = request.data.get('host_id')
        comp_id = request.data.get('comp_id')
        infusione_id = request.data.get('infusione_id')
        forgia_id = request.data.get('forgiatura_id')
        slot_dest = request.data.get('slot_destinazione')

        # 2. Risoluzione Oggetti Personaggio
        # Cerchiamo di capire chi sono i due attori senza assegnare ancora i ruoli DB
        pg_target = Personaggio.objects.filter(pk=target_id_param).first()
        pg_self = Personaggio.objects.filter(nome__iexact=self_name_param).first()

        if not pg_target or not pg_self:
             return Response({"error": "Personaggi non trovati."}, status=404)

        # 3. Assegnazione Ruoli DB e Logica Messaggio
        db_committente = None
        db_artigiano = None
        messaggio_testo = ""
        destinatario_msg = None
        
        # Variabili Oggetto
        host = None; comp = None; infusione = None; forgiatura_obj = None

        # --- CASO 3: INNESTO / MUTAZIONE (Logica Invertita) ---
        if tipo_op == 'GRAF':
            if not forgia_id or not slot_dest: return Response({"error": "Dati mancanti."}, status=400)
            forgiatura_obj = get_object_or_404(ForgiaturaInCorso, pk=forgia_id)
            if not forgiatura_obj.is_pronta: return Response({"error": "Oggetto non pronto."}, status=400)
            
            # SPECIFICA UTENTE: 
            # COMMITTENTE = Medico (Chi propone/Chi è loggato) -> pg_self
            # ARTIGIANO = Paziente (Chi riceve/Chi paga) -> pg_target
            
            db_committente = pg_self   # Il Dottore (Tu)
            db_artigiano = pg_target   # Il Paziente (Lui)

            # Validazioni server-side: slot compatibile e libero sul ricevente.
            slot_permessi_raw = forgiatura_obj.infusione.slot_corpo_permessi or ""
            slot_permessi = [s.strip() for s in slot_permessi_raw.split(",") if s.strip()]
            if slot_permessi and slot_dest not in slot_permessi:
                return Response({"error": "Slot non compatibile con l'innesto/mutazione."}, status=400)

            slot_occupato = Oggetto.objects.filter(
                tracciamento_inventario__inventario=db_artigiano,
                tracciamento_inventario__data_fine__isnull=True,
                slot_corpo=slot_dest,
                is_equipaggiato=True
            ).exists()
            if slot_occupato:
                return Response({"error": "Lo slot selezionato è già occupato sul personaggio ricevente."}, status=400)

            # Regola innesto: il ricevente deve avere almeno 1 punto Aura Tecnologica (ATE).
            tipo_ris = forgiatura_obj.infusione.tipo_risultato
            aura_oggetto = forgiatura_obj.infusione.aura_infusione or forgiatura_obj.infusione.aura_richiesta
            if tipo_ris == 'AUM' and getattr(aura_oggetto, 'sigla', None) == 'ATE':
                if db_artigiano.get_valore_aura_per_sigla('ATE') < 1:
                    return Response({"error": "Il ricevente deve avere almeno 1 punto in Aura Tecnologica (ATE)."}, status=400)
            
            messaggio_testo = f"Il Dr. {pg_self.nome} propone l'installazione di {forgiatura_obj.infusione.nome} su {slot_dest}. Costo: {offerta} CR."
            
            # Il messaggio va al Paziente, che abbiamo mappato su 'artigiano'
            destinatario_msg = db_artigiano 
            
            # Linkiamo infusione
            infusione = forgiatura_obj.infusione

        # --- CASO 1 & 2: MONTAGGIO / FORGIATURA STANDARD ---
        else:
            # SPECIFICA STANDARD:
            # COMMITTENTE = Chi chiede (Chi è loggato/Cliente) -> pg_self? 
            # No, il frontend in standard manda: committente_id=Me, artigiano_nome=Lui.
            # Quindi pg_target è ME (Cliente), pg_self è LUI (Artigiano).
            # Aspetta, controlliamo cosa manda il frontend in standard.
            # Se il frontend standard manda committente_id = ID_CLIENTE e artigiano_nome = NOME_ARTIGIANO...
            
            # Verifichiamo la proprietà per sicurezza
            if request.user == pg_target.proprietario:
                # Caso classico: Io (Target ID) chiedo a Lui (Name)
                db_committente = pg_target
                db_artigiano = pg_self
            elif request.user == pg_self.proprietario:
                # Caso inverso: Io (Name) chiedo a Lui (Target ID)
                db_committente = pg_self
                db_artigiano = pg_target
            
            if tipo_op == 'FORG':
                infusione = get_object_or_404(Infusione, pk=infusione_id)
                messaggio_testo = f"{db_committente.nome} richiede forgiatura: {infusione.nome}. Offerta: {offerta} CR."
            else:
                host = get_object_or_404(Oggetto, pk=host_id)
                comp = get_object_or_404(Oggetto, pk=comp_id)
                v = "rimuovere" if tipo_op == 'RIMO' else "assemblare"
                messaggio_testo = f"{db_committente.nome} chiede di {v} {comp.nome} su {host.nome}. Offerta: {offerta} CR."

            # Il messaggio va all'artigiano (chi esegue il lavoro)
            destinatario_msg = db_artigiano

        # 4. Salvataggio
        richiesta = RichiestaAssemblaggio.objects.create(
            committente=db_committente,
            artigiano=db_artigiano,
            oggetto_host=host,
            componente=comp,
            infusione=infusione,
            forgiatura_target=forgiatura_obj,
            slot_destinazione=slot_dest,
            offerta_crediti=offerta,
            tipo_operazione=tipo_op
        )
        
        # 5. Invio Messaggio
        Messaggio.objects.create(
            mittente=request.user,
            tipo_messaggio=Messaggio.TIPO_INDIVIDUALE,
            destinatario_personaggio=destinatario_msg,
            titolo="Proposta Operazione" if tipo_op == 'GRAF' else "Richiesta Lavoro",
            testo=messaggio_testo,
            campagna=db_committente.campagna,
        )

        return Response({"status": "created", "id": richiesta.id}, status=201)
    
    @action(detail=True, methods=['post'])
    def accetta(self, request, pk=None):
        richiesta = self.get_object()
        
        # Rimuoviamo i controlli rigidi qui e lasciamo fare al Service,
        # oppure facciamo un controllo preliminare corretto.
        
        user = request.user
        is_owner_artigiano = richiesta.artigiano.proprietario == user
        is_owner_committente = richiesta.committente.proprietario == user
        is_admin = user.is_superuser or _can_operate_in_campaign(
            user, richiesta.committente.campagna, needs_master=True
        )
        
        # Controllo permessi preliminare (coerente col service)
        if richiesta.tipo_operazione == 'GRAF':
            if not is_owner_artigiano and not is_admin:
                return Response({"error": "Solo il paziente può accettare questa proposta."}, status=403)
        else:
            if not is_owner_artigiano and not is_admin:
                return Response({"error": "Solo l'artigiano può accettare questo lavoro."}, status=403)
            
        try:
            # Passiamo l'utente che sta eseguendo l'azione
            GestioneOggettiService.elabora_richiesta_assemblaggio(richiesta.id, request.user)
            return Response({"status": "success", "message": "Operazione completata con successo!"})
        except ValidationError as e:
            return Response({"error": str(e)}, status=400)

    @action(detail=True, methods=['post'])
    def rifiuta(self, request, pk=None):
        richiesta = self.get_object()
        if richiesta.artigiano.proprietario != request.user:
             return Response({"error": "Non autorizzato"}, status=403)

        richiesta.stato = 'RIFI' # Usa la costante importata se disponibile
        richiesta.save()
        return Response({"status": "rejected"})
    
class CapableArtisansView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        char_id = request.data.get('char_id')
        host_id = request.data.get('host_id')
        mod_id = request.data.get('mod_id')

        try:
            requester = Personaggio.objects.get(pk=char_id)
            host = Oggetto.objects.get(pk=host_id)
            mod = Oggetto.objects.get(pk=mod_id)
            
            # Filtro semplificato per DEBUG: Prende tutti tranne me
            # Rimuoviamo temporaneamente proprietario__is_active per testare
            candidati = Personaggio.objects.exclude(id=requester.id).filter(data_morte__isnull=True)
            
            print(f"--- DEBUG ARTIGIANI ---")
            print(f"Richiedente: {requester.nome}")
            print(f"Candidati trovati (grezzi): {candidati.count()}")
            
            # --- CORREZIONE QUI ---
            # Filtriamo i candidati:
            # 1. Escludiamo chi fa la richiesta (exclude id=requester.id)
            # 2. Escludiamo i personaggi morti (data_morte__isnull=True)
            # 3. (Opzionale) Escludiamo utenti bannati/inattivi (proprietario__is_active=True)
            candidati = Personaggio.objects.exclude(id=requester.id).filter(
                data_morte__isnull=True, 
                proprietario__is_active=True
            )
            
            capaci = []
            for artigiano in candidati:
                can_do, msg = GestioneOggettiService.verifica_competenza_assemblaggio(artigiano, host, mod)
                print(f"Check {artigiano.nome}: {can_do} -> {msg}") # VEDI QUESTO NEL LOG
                
                if can_do:
                    capaci.append({
                        "id": artigiano.id, 
                        "nome": artigiano.nome,
                    })
            
            return Response(capaci)

        except Exception as e:
            return Response({"error": str(e)}, status=400)
        
# --- VIEW FORGIATURA AGGIORNATA ---
@api_view(['POST'])
@authentication_classes([TokenAuthentication]) 
@permission_classes([IsAuthenticated])
def forgia_item_view(request):
    """
    Avvia la forgiatura standard (via Accademia disattivata).
    """
    char_id = request.data.get('char_id')
    infusione_id = request.data.get('infusione_id')
    use_academy = request.data.get('use_academy', False)
    if use_academy:
        return Response({"error": "La via Accademia è disattivata."}, status=400)

    pg = get_object_or_404(Personaggio, id=char_id)
    if pg.proprietario != request.user and not (
        request.user.is_superuser or _can_operate_in_campaign(request.user, pg.campagna, needs_master=True)
    ):
        return Response({"error": "Non autorizzato."}, status=403)

    infusione = get_object_or_404(Infusione, pk=infusione_id)

    try:
        # Il Service gestisce tutto (costi differenziati e timer)
        GestioneCraftingService.avvia_forgiatura(
            personaggio=pg, 
            infusione=infusione, 
            is_academy=use_academy
        )
        
        return Response({"status": "success", "message": "Forgiatura avviata. Controlla la coda di lavoro."})

    except ValidationError as e:
        return Response({"error": str(e)}, status=400)


# --- RICERCA ARTIGIANI ---
class CapableArtisansView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        char_id = request.data.get('char_id')
        infusione_id = request.data.get('infusione_id')
        host_id = request.data.get('host_id')
        mod_id = request.data.get('mod_id')

        try:
            requester = Personaggio.objects.get(pk=char_id)
            candidati = Personaggio.objects.exclude(id=requester.id).filter(
                data_morte__isnull=True, proprietario__is_active=True
            )
            
            capaci = []
            
            if infusione_id:
                # --- FORGIATURA COOPERATIVA ---
                inf = Infusione.objects.get(pk=infusione_id)
                
                # Il richiedente DEVE poter forgiare almeno per livello (aura o sblocco T3)
                from personaggi.models import Abilita
                risultato = GestioneCraftingService._classifica_risultato_infusione(inf)
                ambito = {
                    "MATERIA": Abilita.AMBITO_CREAZIONE_MATERIA,
                    "MUTAZIONE": Abilita.AMBITO_CREAZIONE_MUTAZIONE,
                    "MOD": Abilita.AMBITO_CREAZIONE_MOD,
                    "INNESTO": Abilita.AMBITO_CREAZIONE_MOD,
                }.get(risultato, Abilita.AMBITO_CREAZIONE_MATERIA)
                if requester.max_livello_creazione(ambito=ambito) < inf.livello:
                    # Se manca la base, nessuno può aiutarlo
                    return Response([])

                for p in candidati:
                    # Verifica se p (Aiutante) completa requester (Forgiatore)
                    ok, _ = GestioneCraftingService.verifica_competenza_forgiatura(
                        forgiatore=requester, 
                        infusione=inf, 
                        aiutante=p
                    )
                    if ok: capaci.append({"id": p.id, "nome": p.nome})
            
            else:
                # --- ASSEMBLAGGIO (Operatore Singolo) ---
                host = Oggetto.objects.get(pk=host_id)
                mod = Oggetto.objects.get(pk=mod_id)
                for p in candidati:
                    ok, _ = GestioneOggettiService.verifica_competenza_assemblaggio(p, host, mod)
                    if ok: capaci.append({"id": p.id, "nome": p.nome})
            
            return Response(capaci)
        except Exception as e:
            return Response({"error": str(e)}, status=400)
        
class ForgingValidationView(APIView):
    permission_classes = [IsAuthenticated]
    
    def post(self, request):
        """Controlla se il PG ha i requisiti per l'infusione."""
        char_id = request.data.get('char_id')
        inf_id = request.data.get('infusione_id')
        
        try:
            pg = Personaggio.objects.get(pk=char_id)
            inf = Infusione.objects.get(pk=inf_id)
            
            can_do, msg = GestioneCraftingService.verifica_competenza_forgiatura(pg, inf)
            
            return Response({
                "can_forge": can_do,
                "reason": msg if not can_do else "OK"
            })
        except Exception as e:
            return Response({"error": str(e)}, status=400)
        
class ClasseOggettoListView(generics.ListAPIView):
    """
    API per ottenere la lista delle classi oggetto e le loro regole di compatibilità.
    """
    queryset = ClasseOggetto.objects.all().order_by('nome')
    serializer_class = ClasseOggettoSerializer
    permission_classes = [IsAuthenticated]


class StaffRisorsaPoolListView(APIView):
    """Elenco personaggi con almeno una risorsa a pool configurata (staff)."""
    permission_classes = [IsAuthenticated, IsAdminUser]

    def get(self, request):
        stats = list(Statistica.objects.filter(is_risorsa_pool=True).order_by('-formula', 'ordine', 'nome'))
        if not stats:
            return Response({'personaggi': [], 'statistiche': []})
        stat_meta = [{'sigla': s.sigla, 'nome': s.nome} for s in stats]
        out = []
        qs = Personaggio.objects.all().select_related('tipologia').order_by('nome')
        for pg in qs:
            pools = []
            for st in stats:
                if pg.get_valore_statistica(st.sigla) <= 0:
                    continue
                max_v = pg.get_valore_massimo_risorsa_runtime(st.sigla)
                if max_v <= 0:
                    continue
                pools.append({
                    'sigla': st.sigla,
                    'nome': st.nome,
                    'valore_max': max_v,
                    'valore_corrente': pg.get_risorsa_corrente(st.sigla),
                })
            if pools:
                out.append({
                    'id': pg.id,
                    'nome': pg.nome,
                    'tipologia': pg.tipologia.nome if pg.tipologia else None,
                    'pools': pools,
                })
        return Response({'personaggi': out, 'statistiche': stat_meta})


class StaffRisorsaIncrementView(APIView):
    """Aggiunge un punto al pool corrente (non oltre il massimo)."""
    permission_classes = [IsAuthenticated, IsAdminUser]

    def post(self, request):
        pg_id = request.data.get('personaggio_id')
        stat_sigla = request.data.get('stat_sigla')
        motivo = request.data.get('motivo') or ''
        try:
            delta = int(request.data.get('delta', 1))
        except (ValueError, TypeError):
            return Response({'error': 'delta non valido (intero, default 1).'}, status=status.HTTP_400_BAD_REQUEST)
        if not pg_id or not stat_sigla:
            return Response({'error': 'personaggio_id e stat_sigla sono obbligatori.'}, status=status.HTTP_400_BAD_REQUEST)
        pg = get_object_or_404(Personaggio, pk=pg_id)
        try:
            with transaction.atomic():
                nuovo = pg.regola_risorsa_staff(stat_sigla, delta, staff_user=request.user, motivo=motivo)
        except ValueError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        max_v = pg.get_valore_massimo_risorsa_runtime(stat_sigla)
        return Response({
            'status': 'ok',
            'personaggio_id': pg.id,
            'stat_sigla': stat_sigla,
            'valore_corrente': nuovo,
            'valore_max': max_v,
            'risorse_consumabili': pg.risorse_consumabili,
        })


def _parse_dt_iso(value):
    if not value:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        raw = str(value).strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(raw)
        except Exception:
            return None
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


def _to_iso(dt):
    if not dt:
        return None
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt.isoformat()


def _send_staff_death_message(personaggio, reason_text="Morte personaggio"):
    testo_msg = (
        f"{escape(reason_text)}: <b>{escape(personaggio.nome)}</b><br>"
        f"Selezionare azione:<br>"
        f"[CONFIRM_DEATH:{personaggio.id}] [REVOKE_DEATH:{personaggio.id}]"
    )
    Messaggio.objects.create(
        mittente=personaggio.proprietario,
        mittente_personaggio=personaggio,
        destinatario_personaggio=None,
        titolo=f"Morte personaggio: {personaggio.nome}",
        testo=testo_msg,
        tipo_messaggio=Messaggio.TIPO_STAFF,
        is_staff_message=True,
        campagna=personaggio.campagna,
    )


def _coma_snapshot(ui):
    """Stato persistito del coma, senza il countdown che cambia a ogni lettura."""
    snap = {}
    for key, value in (ui or {}).items():
        if key in ("coma_state", "rianimazione_state") and isinstance(value, dict):
            block = {k: v for k, v in value.items() if k != "remaining_seconds"}
            if block:
                snap[key] = block
            continue
        snap[key] = value
    return snap


def _sync_coma_state(personaggio):
    """
    Mantiene coerente lo stato coma lato server, con persistenza anche dopo chiusura app.
    Ritorna un dict con coma_state e rianimazione_state aggiornati.

    Il countdown (`remaining_seconds`) resta in memoria per la risposta, ma non viene
    scritto a ogni GET: altrimenti ogni apertura scheda aggiorna `updated_at` e
    invalida cache e sync.
    """
    original_ui = personaggio.impostazioni_ui or {}
    ui = dict(original_ui)
    coma = dict(ui.get("coma_state") or {})
    rianimazione = dict(ui.get("rianimazione_state") or {})
    now = timezone.now()

    def _finish(extra_fields=None):
        personaggio.impostazioni_ui = ui
        structural = _coma_snapshot(ui) != _coma_snapshot(original_ui)
        if structural or extra_fields:
            fields = ["impostazioni_ui", "updated_at"]
            for field_name in extra_fields or []:
                if field_name not in fields:
                    fields.append(field_name)
            personaggio.save(update_fields=fields)
        return {"coma_state": coma, "rianimazione_state": rianimazione}

    # 1) Sync rianimazione
    if rianimazione:
        r_status = str(rianimazione.get("status") or "").lower()
        r_end_at = _parse_dt_iso(rianimazione.get("end_at"))
        if r_status in {"idle", "resolved"} or personaggio.data_morte:
            ui.pop("rianimazione_state", None)
            rianimazione = {}
        elif r_end_at and now >= r_end_at:
            # Fine rianimazione: ripristina PV al massimo e riabilita la webapp
            pv_max = max(0, int(personaggio.get_valore_statistica("PV") or 0))
            personaggio.imposta_risorsa_pool_tattica("PV", pv_max)
            ui.pop("rianimazione_state", None)
            rianimazione = {}
            personaggio.aggiungi_log("Rianimazione completata: PV ripristinati al massimo.")
            personaggio.impostazioni_ui = ui
            personaggio.save(update_fields=["risorse_consumabili", "statistiche_temporanee", "impostazioni_ui", "updated_at"])
            return {"coma_state": coma, "rianimazione_state": rianimazione}
        elif r_end_at:
            rianimazione["remaining_seconds"] = max(0, int((r_end_at - now).total_seconds()))
            ui["rianimazione_state"] = rianimazione

    # 2) Sync coma
    status_val = str(coma.get("status") or "").lower()
    if not coma:
        ui.pop("coma_state", None)
        return _finish()

    if status_val in {"idle", "resolved"}:
        ui.pop("coma_state", None)
        coma = {}
        return _finish()

    if personaggio.data_morte:
        coma["status"] = "dead"
        coma["remaining_seconds"] = 0
        ui["coma_state"] = coma
        return _finish()

    if coma.get("is_paused"):
        paused_at = _parse_dt_iso(coma.get("paused_at"))
        if paused_at:
            remaining = max(0, int(((_parse_dt_iso(coma.get("end_at")) or now) - paused_at).total_seconds()))
            coma["remaining_seconds"] = remaining
            ui["coma_state"] = coma
    else:
        end_at = _parse_dt_iso(coma.get("end_at"))
        if end_at and now >= end_at:
            coma["remaining_seconds"] = 0
            death_mode = str(coma.get("death_mode") or "none").lower()
            if death_mode == "fatale":
                coma["status"] = "dead"
                personaggio.data_morte = now
                personaggio.aggiungi_log("Morte per colpo fatale al termine del coma.")
                _send_staff_death_message(personaggio, reason_text="Morte per colpo fatale")
                ui["coma_state"] = coma
                return _finish(extra_fields=["data_morte"])
            tri_seconds = max(0, int(personaggio.get_valore_statistica("TRI") or 0))
            r_end = now + timedelta(seconds=tri_seconds)
            rianimazione = {
                "status": "counting",
                "started_at": _to_iso(now),
                "end_at": _to_iso(r_end),
                "remaining_seconds": tri_seconds,
                "tri_seconds": tri_seconds,
            }
            ui["rianimazione_state"] = rianimazione
            ui.pop("coma_state", None)
            coma = {}
            return _finish()
        elif end_at:
            coma["remaining_seconds"] = max(0, int((end_at - now).total_seconds()))
            ui["coma_state"] = coma

    ui["coma_state"] = coma
    return _finish()


def _game_key_to_pool_base(stat_sigla):
    """Mappa chiavi game (PV_CUR, CHA_CUR, CHK_CUR legacy) sulla sigla pool in risorse_consumabili."""
    s = (stat_sigla or '').strip().upper()
    if s == 'CHK_CUR':
        return 'CHA'
    if s.endswith('_CUR'):
        base = s.split('_')[0]
        if base in ('PV', 'PA', 'PS', 'CHA'):
            return base
    return None


class GameActionsViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=['post'])
    def modifica_stat_temp(self, request):
        char_id = request.data.get('char_id')
        stat_sigla = request.data.get('stat_sigla')
        mode = request.data.get('mode')
        max_val_param = request.data.get('max_value')

        pg = get_object_or_404(Personaggio, pk=char_id, proprietario=request.user)
        if pg.data_morte:
            return Response({'error': 'Personaggio morto: operazione non consentita.'}, status=status.HTTP_409_CONFLICT)

        pool_base = _game_key_to_pool_base(stat_sigla)
        pool_stat = (
            Statistica.objects.filter(sigla=pool_base, is_risorsa_pool=True).first()
            if pool_base
            else None
        )

        base_sigla = (stat_sigla or '').split('_')[0]

        if pool_stat:
            if max_val_param is not None:
                val_max = int(max_val_param)
            else:
                val_max = pg.get_valore_massimo_risorsa_runtime(pool_base)
                if val_max == 0 and pool_base not in ('PV', 'PA', 'PS'):
                    val_max = 999
            current = int(pg.get_risorsa_corrente(pool_base))
            nuovo_valore = current
            if mode == 'consuma':
                nuovo_valore = max(0, current - 1)
            elif mode == 'add':
                nuovo_valore = min(val_max, current + 1)
            elif mode == 'reset':
                nuovo_valore = val_max
            pg.imposta_risorsa_pool_tattica(pool_base, nuovo_valore)
            base_sigla_for_regen = pool_base

            if pool_base == 'PV':
                ui = dict(pg.impostazioni_ui or {})
                coma = dict(ui.get('coma_state') or {})
                tco_seconds = max(0, int(pg.get_valore_statistica('TCO') or 0))
                now = timezone.now()

                if nuovo_valore <= 0:
                    is_active = coma.get('status') in {'counting', 'paused'}
                    if not is_active and not pg.data_morte:
                        end_at = now + timedelta(seconds=tco_seconds)
                        coma = {
                            'status': 'counting',
                            'started_at': _to_iso(now),
                            'end_at': _to_iso(end_at),
                            'is_paused': False,
                            'paused_at': None,
                            'remaining_seconds': tco_seconds,
                            'tco_seconds': tco_seconds,
                            'death_mode': 'none',
                        }
                else:
                    coma = {}
                    ui.pop('rianimazione_state', None)

                if coma:
                    ui['coma_state'] = coma
                else:
                    ui.pop('coma_state', None)
                pg.impostazioni_ui = ui

            pg.save(update_fields=['risorse_consumabili', 'statistiche_temporanee', 'impostazioni_ui', 'updated_at'])
            if mode == 'consuma':
                pg._crea_effetti_temporanei_da_abilita(base_sigla_for_regen)
            pg.sync_recuperi_automatici(only_sigla=base_sigla_for_regen)
            pg.advance_recuperi_risorse(only_sigla=base_sigla_for_regen)
            timers_state = _sync_coma_state(pg)

            ser = PersonaggioDetailSerializer()
            return Response({
                'status': 'ok',
                'stat_sigla': stat_sigla,
                'current': nuovo_valore,
                'max': val_max,
                'statistiche_temporanee': pg.statistiche_temporanee,
                'risorse_consumabili': pg.risorse_consumabili,
                'risorse_pool_ui': ser.get_risorse_pool_ui(pg),
                'statistiche_primarie': ser.get_statistiche_primarie(pg),
                'coma_state': timers_state.get('coma_state', {}),
                'rianimazione_state': timers_state.get('rianimazione_state', {}),
                'data_morte': pg.data_morte,
            })

        val_max = 0
        if max_val_param is not None:
            val_max = int(max_val_param)
        else:
            val_max = pg.get_valore_massimo_risorsa_runtime(base_sigla)
            if val_max == 0 and stat_sigla not in ['PG', 'PA', 'PV']:
                val_max = 999

        if stat_sigla not in pg.statistiche_temporanee:
            pg.statistiche_temporanee[stat_sigla] = val_max

        current = int(pg.statistiche_temporanee[stat_sigla])

        nuovo_valore = current

        if mode == 'consuma':
            nuovo_valore = max(0, current - 1)
        elif mode == 'add':
            nuovo_valore = min(val_max, current + 1)
        elif mode == 'reset':
            nuovo_valore = val_max

        pg.statistiche_temporanee[stat_sigla] = nuovo_valore
        base_sigla_for_regen = base_sigla

        if stat_sigla == 'PV_CUR':
            ui = dict(pg.impostazioni_ui or {})
            coma = dict(ui.get('coma_state') or {})
            tco_seconds = max(0, int(pg.get_valore_statistica('TCO') or 0))
            now = timezone.now()

            if nuovo_valore <= 0:
                is_active = coma.get('status') in {'counting', 'paused'}
                if not is_active and not pg.data_morte:
                    end_at = now + timedelta(seconds=tco_seconds)
                    coma = {
                        'status': 'counting',
                        'started_at': _to_iso(now),
                        'end_at': _to_iso(end_at),
                        'is_paused': False,
                        'paused_at': None,
                        'remaining_seconds': tco_seconds,
                        'tco_seconds': tco_seconds,
                        'death_mode': 'none',
                    }
            else:
                coma = {}
                ui.pop('rianimazione_state', None)

            if coma:
                ui['coma_state'] = coma
            else:
                ui.pop('coma_state', None)
            pg.impostazioni_ui = ui

        pg.save(update_fields=['statistiche_temporanee', 'impostazioni_ui', 'updated_at'])
        if mode == 'consuma':
            pg._crea_effetti_temporanei_da_abilita(base_sigla_for_regen)
        pg.sync_recuperi_automatici(only_sigla=base_sigla_for_regen)
        pg.advance_recuperi_risorse(only_sigla=base_sigla_for_regen)
        timers_state = _sync_coma_state(pg)

        ser = PersonaggioDetailSerializer()
        return Response({
            'status': 'ok',
            'stat_sigla': stat_sigla,
            'current': nuovo_valore,
            'max': val_max,
            'statistiche_temporanee': pg.statistiche_temporanee,
            'risorse_consumabili': pg.risorse_consumabili,
            'risorse_pool_ui': ser.get_risorse_pool_ui(pg),
            'statistiche_primarie': ser.get_statistiche_primarie(pg),
            'coma_state': timers_state.get('coma_state', {}),
            'rianimazione_state': timers_state.get('rianimazione_state', {}),
            'data_morte': pg.data_morte,
        })

    @action(detail=False, methods=['post'])
    def consuma_risorsa(self, request):
        """Consuma un punto da una risorsa a pool (es. Fortuna FRT)."""
        char_id = request.data.get('char_id')
        stat_sigla = request.data.get('stat_sigla')
        if not char_id or not stat_sigla:
            return Response({'error': 'char_id e stat_sigla sono obbligatori.'}, status=status.HTTP_400_BAD_REQUEST)
        pg = get_object_or_404(Personaggio, pk=char_id, proprietario=request.user)
        if pg.data_morte:
            return Response({'error': 'Personaggio morto: operazione non consentita.'}, status=status.HTTP_409_CONFLICT)
        try:
            with transaction.atomic():
                nuovo = pg.consuma_risorsa_statistica(stat_sigla)
                extra = qr_logic.consuma_pool_speciale(pg, stat_sigla)
                pg.advance_recuperi_risorse(only_sigla=stat_sigla)
        except ValueError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        max_v = pg.get_valore_massimo_risorsa_runtime(stat_sigla)
        rec_map = pg.get_recuperi_risorsa_stato()
        rec = rec_map.get(stat_sigla) or {}
        return Response({
            'status': 'ok',
            'stat_sigla': stat_sigla,
            'valore_corrente': nuovo,
            'valore_max': max_v,
            'risorse_consumabili': pg.risorse_consumabili,
            'speciale': extra,
            'recupero_auto': {
                'active': bool(rec.get('active')),
                'next_tick_at': rec.get('next_tick_at').isoformat() if rec.get('next_tick_at') else None,
                'seconds_to_next_tick': rec.get('seconds_to_next_tick'),
                'step': rec.get('step'),
                'interval_seconds': rec.get('interval_seconds'),
            },
        })

    @action(detail=False, methods=['post'])
    def attiva_tessitura_runtime(self, request):
        char_id = request.data.get('char_id')
        tessitura_id = request.data.get('tessitura_id')
        if not char_id or not tessitura_id:
            return Response({'error': 'char_id e tessitura_id sono obbligatori.'}, status=status.HTTP_400_BAD_REQUEST)
        pg = get_object_or_404(Personaggio, pk=char_id, proprietario=request.user)
        tessitura = get_object_or_404(Tessitura, pk=tessitura_id)
        if not pg.tessiture_possedute.filter(id=tessitura.id).exists():
            return Response({'error': 'Tessitura non posseduta dal personaggio.'}, status=status.HTTP_403_FORBIDDEN)
        try:
            with transaction.atomic():
                runtime = TessituraRuntimeService.attiva_tessitura_effetto_temporaneo(
                    personaggio=pg,
                    tessitura=tessitura,
                    attivata_da=request.user,
                )
        except ValidationError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        pg.refresh_from_db()
        serializer = TessituraEffettoRuntimeSerializer(runtime)
        detail = PersonaggioDetailSerializer(pg, context={'request': request})
        return Response({'status': 'ok', 'runtime': serializer.data, 'personaggio': detail.data}, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'])
    def stop_tessitura_runtime(self, request):
        char_id = request.data.get('char_id')
        runtime_id = request.data.get('runtime_id')
        if not char_id or not runtime_id:
            return Response({'error': 'char_id e runtime_id sono obbligatori.'}, status=status.HTTP_400_BAD_REQUEST)
        pg = get_object_or_404(Personaggio, pk=char_id, proprietario=request.user)
        try:
            with transaction.atomic():
                TessituraRuntimeService.termina_tessitura_effetto_runtime(pg, runtime_id, motivo='manual_stop')
        except ValidationError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        pg.refresh_from_db()
        detail = PersonaggioDetailSerializer(pg, context={'request': request})
        return Response({'status': 'ok', 'personaggio': detail.data}, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'])
    def disequip_tessitura_runtime_object(self, request):
        char_id = request.data.get('char_id')
        runtime_object_id = request.data.get('runtime_object_id')
        if not char_id or not runtime_object_id:
            return Response({'error': 'char_id e runtime_object_id sono obbligatori.'}, status=status.HTTP_400_BAD_REQUEST)
        pg = get_object_or_404(Personaggio, pk=char_id, proprietario=request.user)
        try:
            with transaction.atomic():
                TessituraRuntimeService.disequip_oggetto_runtime(pg, runtime_object_id)
        except ValidationError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        pg.refresh_from_db()
        detail = PersonaggioDetailSerializer(pg, context={'request': request})
        return Response({'status': 'ok', 'personaggio': detail.data}, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'])
    def coma_control(self, request):
        char_id = request.data.get('char_id')
        action_name = (request.data.get('action') or '').strip().lower()
        if not char_id:
            return Response({'error': 'char_id obbligatorio.'}, status=status.HTTP_400_BAD_REQUEST)
        if action_name not in {'stabilize_start', 'stabilize_stop', 'fatal_hit', 'mortal_hit'}:
            return Response({'error': 'Azione non valida.'}, status=status.HTTP_400_BAD_REQUEST)

        pg = get_object_or_404(Personaggio, pk=char_id, proprietario=request.user)
        if pg.data_morte:
            return Response({'error': 'Personaggio morto: operazione non consentita.'}, status=status.HTTP_409_CONFLICT)

        ui = dict(pg.impostazioni_ui or {})
        coma = dict(ui.get('coma_state') or {})
        if not coma:
            return Response({'error': 'Nessun conto alla rovescia coma attivo.'}, status=status.HTTP_400_BAD_REQUEST)

        now = timezone.now()
        if action_name == 'fatal_hit':
            coma['death_mode'] = 'fatale'
            ui['coma_state'] = coma
            pg.impostazioni_ui = ui
            pg.save(update_fields=['impostazioni_ui', 'updated_at'])
            timers_state = _sync_coma_state(pg)
            return Response({
                'status': 'ok',
                'coma_state': timers_state.get('coma_state', {}),
                'rianimazione_state': timers_state.get('rianimazione_state', {}),
                'data_morte': pg.data_morte,
            })

        if action_name == 'mortal_hit':
            now = timezone.now()
            pg.data_morte = now
            ui.pop('coma_state', None)
            ui.pop('rianimazione_state', None)
            pg.impostazioni_ui = ui
            pg.save(update_fields=['data_morte', 'impostazioni_ui', 'updated_at'])
            pg.aggiungi_log('Morte immediata per colpo mortale durante il coma.')
            _send_staff_death_message(pg, reason_text="Morte immediata per colpo mortale")
            return Response({
                'status': 'ok',
                'coma_state': {},
                'rianimazione_state': {},
                'data_morte': pg.data_morte,
            })

        if action_name == 'stabilize_start':
            if coma.get('is_paused'):
                return Response({'error': 'Timer già in pausa.'}, status=status.HTTP_400_BAD_REQUEST)
            coma['is_paused'] = True
            coma['status'] = 'paused'
            coma['paused_at'] = _to_iso(now)
        else:
            if not coma.get('is_paused'):
                return Response({'error': 'Timer non in pausa.'}, status=status.HTTP_400_BAD_REQUEST)
            paused_at = _parse_dt_iso(coma.get('paused_at')) or now
            end_at = _parse_dt_iso(coma.get('end_at')) or now
            if end_at > paused_at:
                end_at = end_at + (now - paused_at)
            coma['end_at'] = _to_iso(end_at)
            coma['is_paused'] = False
            coma['status'] = 'counting'
            coma['paused_at'] = None

        ui['coma_state'] = coma
        pg.impostazioni_ui = ui
        pg.save(update_fields=['impostazioni_ui', 'updated_at'])
        timers_state = _sync_coma_state(pg)
        return Response({
            'status': 'ok',
            'coma_state': timers_state.get('coma_state', {}),
            'rianimazione_state': timers_state.get('rianimazione_state', {}),
            'data_morte': pg.data_morte,
        })

    @action(detail=False, methods=['post'])
    def usa_oggetto(self, request):
        """
        Usa una carica di un oggetto. Se ha durata, imposta la scadenza.
        Applica anche i costi risorsa configurati sull'infusione generatrice.
        """
        obj_id = request.data.get('oggetto_id')
        char_id = request.data.get('char_id')

        obj = get_object_or_404(Oggetto, pk=obj_id)
        pg = None
        if char_id:
            pg = get_object_or_404(Personaggio, pk=char_id, proprietario=request.user)
        elif obj.inventario_corrente and hasattr(obj.inventario_corrente, 'personaggio_ptr'):
            pg = obj.inventario_corrente.personaggio_ptr
            if pg.proprietario != request.user:
                return Response({'error': 'Oggetto non tuo'}, status=403)
        elif obj.inventario_corrente and hasattr(obj.inventario_corrente, 'personaggio'):
            pg = obj.inventario_corrente.personaggio
            if pg.proprietario != request.user:
                return Response({'error': 'Oggetto non tuo'}, status=403)

        if obj.cariche_attuali <= 0:
            return Response({'error': 'Oggetto scarico'}, status=400)

        try:
            GestioneOggettiService.usa_carica_oggetto(obj, personaggio=pg)
        except ValidationError as e:
            return Response({'error': str(e)}, status=400)

        obj.refresh_from_db()
        if pg:
            pg.refresh_from_db()
        serializer = OggettoSerializer(obj, context={'personaggio': pg})
        payload = serializer.data
        if pg:
            detail = PersonaggioDetailSerializer(pg, context={'request': request})
            payload['personaggio'] = detail.data
        return Response(payload)

    @action(detail=False, methods=['post'])
    def ricarica_oggetto(self, request):
        """
        Ricarica le cariche di un oggetto pagando i crediti.

        Il tetto non è il default di catalogo della statistica (valore_base_predefinito):
        è il valore base dell'infusione (InfusioneStatisticaBase) più i modificatori del PG,
        lo stesso numero mostrato in scheda come cariche_massime.
        Il costo è il forfait dell'infusione, non un prezzo per carica mancante.
        """
        obj_id = request.data.get('oggetto_id')
        char_id = request.data.get('char_id')

        obj = get_object_or_404(Oggetto, pk=obj_id)
        pg = get_object_or_404(Personaggio, pk=char_id, proprietario=request.user)

        try:
            result = GestioneOggettiService.ricarica_cariche_oggetto(obj, pg)
        except ValidationError as e:
            msg = "; ".join(str(m) for m in e.messages) if getattr(e, "messages", None) else str(e)
            return Response({'error': msg}, status=400)

        if result["gia_carico"]:
            return Response({'message': 'Già carico'}, status=200)

        pg.refresh_from_db()
        serializer = OggettoSerializer(obj, context={'personaggio': pg})
        payload = serializer.data
        detail = PersonaggioDetailSerializer(pg, context={'request': request})
        payload['personaggio'] = detail.data
        payload['costo_pagato'] = result["costo"]
        return Response(payload)
    
class ActiveTimersViewSet(viewsets.ReadOnlyModelViewSet):
    """API per recuperare i timer attualmente attivi al caricamento dell'app"""
    serializer_class = StatoTimerSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        # Restituisce solo i timer la cui data di fine è nel futuro
        return StatoTimerAttivo.objects.filter(data_fine__gt=timezone.now())

    def list(self, request, *args, **kwargs):
        """Unisce timer globali TipologiaTimer, trappole personali e inneschi attivi."""
        from personaggi.models import StatoTrappolaPersonaggio
        from personaggi import qr_logic

        response = super().list(request, *args, **kwargs)
        rows = list(response.data) if isinstance(response.data, list) else []
        raw_pid = request.query_params.get("personaggio_id")
        if request.user.is_authenticated and raw_pid not in (None, ""):
            try:
                pid = int(raw_pid)
            except (TypeError, ValueError):
                pid = None
            pg = (
                Personaggio.objects.filter(pk=pid, proprietario=request.user)
                .select_related("era", "prefettura", "prefettura__regione")
                .first()
                if pid is not None
                else None
            )
            if pg is not None:
                for st in StatoTrappolaPersonaggio.objects.filter(
                    personaggio_id=pid,
                    data_fine__gt=timezone.now(),
                ):
                    rows.append(
                        {
                            "id": str(st.pk),
                            "nome": st.nome,
                            "data_fine": st.data_fine.isoformat(),
                            "alert_suono": True,
                            "notifica_push": True,
                            "messaggio_in_app": True,
                            "variant": "danger",
                            "testo": st.testo or "",
                        }
                    )
                rows.extend(qr_logic.active_innesco_timer_rows_for_personaggio(pg))
        return Response(rows)

    @action(detail=False, methods=["post"], url_path="ack")
    def ack(self, request):
        """Il giocatore ha premuto Ok sulla schermata «timer scaduto»."""
        from personaggi.innesco_timer_ops import ack_innesco_timer_scaduto

        raw_pid = request.data.get("personaggio_id")
        raw_inn = request.data.get("innesco_id")
        if raw_inn is None and request.data.get("id"):
            token = str(request.data.get("id"))
            raw_inn = token.split(":", 1)[1] if token.startswith("innesco:") else token
        try:
            pid = int(raw_pid)
            inn_id = int(raw_inn)
        except (TypeError, ValueError):
            return Response(
                {"error": "personaggio_id e innesco_id richiesti."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        pg = Personaggio.objects.filter(pk=pid, proprietario=request.user).first()
        if pg is None:
            return Response({"error": "Personaggio non trovato."}, status=status.HTTP_404_NOT_FOUND)
        inn = InnescoTimer.objects.filter(pk=inn_id).first()
        if inn is None:
            return Response({"error": "Innesco timer non trovato."}, status=status.HTTP_404_NOT_FOUND)
        if not qr_logic.personaggio_match_innesco_timer(pg, inn):
            return Response({"error": "Timer non destinato a questo personaggio."}, status=status.HTTP_403_FORBIDDEN)
        ack_innesco_timer_scaduto(pg, inn, request.data.get("data_fine"))
        return Response({"ok": True})

class StatisticaViewSet(viewsets.ReadOnlyModelViewSet):
    """Visualizza l'elenco delle statistiche tecniche disponibili"""
    queryset = Statistica.objects.all()
    serializer_class = StatisticaSerializer
    # Le statistiche sono pubbliche in lettura per gli utenti autenticati
    permission_classes = [IsAuthenticated]
    
class TipologiaPersonaggioViewSet(viewsets.ReadOnlyModelViewSet):
    """Visualizza l'elenco delle tipologie di personaggi disponibili"""
    queryset = TipologiaPersonaggio.objects.all()
    serializer_class = TipologiaPersonaggioSerializer
    permission_classes = [IsAuthenticated]


class KorpViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Korp.objects.all().order_by("nome")
    serializer_class = KorpSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]


class CarrieraViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Carriera.objects.select_related("tipo_carriera").order_by("tipo_carriera__ordine", "nome")
    serializer_class = CarrieraSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]


class SegnoZodiacaleViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = SegnoZodiacale.objects.all().order_by("numero", "nome")
    serializer_class = SegnoZodiacaleSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]


class EraViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Era.objects.filter(attiva=True).prefetch_related("prefetture").order_by("ordine", "nome")
    serializer_class = EraSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]


class PrefetturaViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Prefettura.objects.select_related("era").order_by("era__ordine", "ordine", "nome")
    serializer_class = PrefetturaSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]


class RegioneViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Regione.objects.filter(attiva=True).order_by("ordine", "nome")
    serializer_class = RegioneSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]


class CaricaViewSet(viewsets.ModelViewSet):
    queryset = Carica.objects.prefetch_related("carriere", "carriere__tipo_carriera").order_by(
        "nome", "ordine", "id"
    )
    serializer_class = CaricaSerializer
    permission_classes = [permissions.IsAdminUser]


class PersonaggioCarrieraMembershipViewSet(viewsets.ModelViewSet):
    queryset = PersonaggioCarrieraMembership.objects.select_related(
        "personaggio", "carriera", "carica", "tipo_carriera"
    ).order_by("-data_da", "-id")
    serializer_class = PersonaggioCarrieraMembershipSerializer
    permission_classes = [permissions.IsAdminUser]
    
# Aggiungi in personaggi/views.py

class PersonaggioManageViewSet(viewsets.ModelViewSet):
    """
    ViewSet per la gestione CRUD dei personaggi.
    Paginazione disabilitata per compatibilità con il frontend attuale.
    """
    serializer_class = PersonaggioManageSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = None  # <--- AGGIUNGI QUESTA RIGA: Disabilita la paginazione

    def get_serializer(self, *args, **kwargs):
        serializer = super().get_serializer(*args, **kwargs)
        user = self.request.user
        active_campaign = _get_active_campaign(self.request)
        can_edit_prestigio = user.is_staff or user.is_superuser or _can_operate_in_campaign(
            user, active_campaign, needs_master=False
        )
        if not can_edit_prestigio and "prestigio" in serializer.fields:
            serializer.fields["prestigio"].read_only = True
        if not can_edit_prestigio and "badge_instafame" in serializer.fields:
            serializer.fields["badge_instafame"].read_only = True
        return serializer

    def get_queryset(self):
        user = self.request.user
        active_campaign = _get_active_campaign(self.request)
        default_campaign = _get_default_campaign()
        mine = (self.request.query_params.get("mine") or "").lower() in ("1", "true", "yes")
        qs = Personaggio.objects.select_related(
            "tipologia", "proprietario", "era", "prefettura", "prefettura__era", "social_profile"
        ).filter(campagna=active_campaign).order_by("nome")
        if active_campaign and default_campaign and active_campaign.id != default_campaign.id:
            qs = Personaggio.objects.select_related(
                "tipologia", "proprietario", "era", "prefettura", "prefettura__era", "social_profile"
            ).filter(Q(campagna=active_campaign) | Q(campagna=default_campaign, tipologia__giocante=False)).order_by("nome")
        if mine:
            return qs.filter(proprietario=user)
        if _can_operate_in_campaign(user, active_campaign, needs_master=True):
            return qs
        return qs.filter(proprietario=user)

    def perform_create(self, serializer):
        active_campaign = _get_active_campaign(self.request)
        if not active_campaign:
            raise serializers.ValidationError("Campagna attiva non valida.")
        associazione = CampagnaUtente.objects.filter(campagna=active_campaign, user=self.request.user, attivo=True).first()
        if not associazione:
            raise serializers.ValidationError("Non sei associato alla campagna selezionata.")
        tipologia = serializer.validated_data.get("tipologia")
        if tipologia and (not tipologia.giocante) and associazione.ruolo not in (CAMPAGNA_ROLE_STAFFER, CAMPAGNA_ROLE_MASTER, CAMPAGNA_ROLE_HEAD_MASTER):
            raise serializers.ValidationError("Solo staffer/master/head master possono creare PNG nella campagna selezionata.")
        era = serializer.validated_data.get("era")
        prefettura = serializer.validated_data.get("prefettura")
        prefettura_esterna = bool(serializer.validated_data.get("prefettura_esterna", False))
        personaggio = serializer.save(proprietario=self.request.user, prefettura=None, campagna=active_campaign)
        personaggio.assegna_era_e_prefettura(
            era=era,
            prefettura=prefettura,
            prefettura_esterna=prefettura_esterna,
            force=True,
        )

    def perform_update(self, serializer):
        instance = serializer.instance
        user = self.request.user
        rigenera_like = str(self.request.data.get("rigenera_like_influencer", "")).lower() in ("1", "true", "yes")
        next_campaign = serializer.validated_data.get("campagna", instance.campagna)
        if next_campaign and next_campaign.id != instance.campagna_id:
            if not _is_master_in_campaign(user, instance.campagna):
                raise serializers.ValidationError("Solo i master della campagna corrente possono spostare il personaggio.")
            if not _is_master_in_campaign(user, next_campaign):
                raise serializers.ValidationError("Solo i master della campagna di destinazione possono spostare il personaggio.")

        def _fk_id(val):
            if val is None:
                return None
            return getattr(val, "pk", val)

        era = serializer.validated_data.get("era", instance.era)
        prefettura = (
            serializer.validated_data.get("prefettura")
            if "prefettura" in serializer.validated_data
            else instance.prefettura
        )
        prefettura_esterna = bool(serializer.validated_data.get("prefettura_esterna", instance.prefettura_esterna))
        changing_era_data = False
        if "era" in serializer.validated_data and _fk_id(era) != _fk_id(instance.era):
            changing_era_data = True
        if "prefettura" in serializer.validated_data and _fk_id(prefettura) != _fk_id(instance.prefettura):
            changing_era_data = True
        if "prefettura_esterna" in serializer.validated_data and prefettura_esterna != bool(instance.prefettura_esterna):
            changing_era_data = True

        can_override_era_lock = user.is_superuser or _is_master_in_campaign(user, instance.campagna)
        if changing_era_data and not can_override_era_lock:
            if not instance.can_edit_era_prefettura():
                raise serializers.ValidationError("Non puoi più modificare Era/Prefettura dopo l'inizio del primo evento.")

        with transaction.atomic():
            personaggio = serializer.save()
            from personaggi.serializers import _apply_personaggio_costume_photo_clears
            _apply_personaggio_costume_photo_clears(personaggio, self.request)
            if changing_era_data:
                try:
                    personaggio.assegna_era_e_prefettura(
                        era=era,
                        prefettura=prefettura,
                        prefettura_esterna=prefettura_esterna,
                        force=bool(can_override_era_lock),
                    )
                except ValidationError as exc:
                    raise serializers.ValidationError(str(exc)) from exc

            if rigenera_like:
                from social.influencer import RigeneraLikeInfluencerError, rigenera_like_personaggio

                try:
                    rigenera_like_personaggio(personaggio)
                except RigeneraLikeInfluencerError as exc:
                    raise serializers.ValidationError(str(exc)) from exc

    def _can_edit_prestigio(self, user, personaggio=None):
        active_campaign = _get_active_campaign(self.request)
        if personaggio and active_campaign and personaggio.campagna_id != active_campaign.id:
            active_campaign = personaggio.campagna
        return user.is_staff or user.is_superuser or _can_operate_in_campaign(
            user, active_campaign, needs_master=False
        )

    @action(detail=True, methods=["post"], url_path="rigenera-like-influencer")
    def rigenera_like_influencer_action(self, request, pk=None):
        """Ricalcola i peso_like storici messi da questo personaggio (post e commenti)."""
        personaggio = self.get_object()
        if not self._can_edit_prestigio(request.user, personaggio):
            raise permissions.PermissionDenied("Permessi insufficienti per rigenerare i like InstaFame.")
        from social.influencer import RigeneraLikeInfluencerError, rigenera_like_personaggio

        try:
            post_n, comment_n = rigenera_like_personaggio(personaggio)
        except RigeneraLikeInfluencerError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "ok": True,
                "detail": f"Like InstaFame rigenerati: {post_n} post, {comment_n} commenti.",
                "post_likes": post_n,
                "comment_likes": comment_n,
            },
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        """Soft-delete: archivia il personaggio (dati conservati, nascosto nell'app)."""
        personaggio = self.get_object()
        user = request.user
        is_owner = personaggio.proprietario_id == user.id
        is_master = _can_operate_in_campaign(user, personaggio.campagna, needs_master=True)
        if not (is_owner or is_master or user.is_superuser):
            return Response(
                {"error": "Non hai il permesso di eliminare questo personaggio."},
                status=status.HTTP_403_FORBIDDEN,
            )

        UserSocialPreference.objects.filter(preferred_personaggio=personaggio).update(
            preferred_personaggio=None,
            updated_at=timezone.now(),
        )
        personaggio.eliminato_at = timezone.now()
        personaggio.save(update_fields=["eliminato_at", "updated_at"])
        personaggio.aggiungi_log(f"Personaggio archiviato da {user.username}.")
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAdminUser])
    def add_resources(self, request, pk=None):
        personaggio = self.get_object()
        tipo = request.data.get('tipo')
        reason = request.data.get('reason', 'Intervento Staff')
        try:
            amount = int(request.data.get('amount', 0))
        except (ValueError, TypeError):
            return Response({"error": "Importo non valido"}, status=400)

        if amount == 0:
            return Response({"error": "L'importo non può essere zero"}, status=400)

        if tipo == 'crediti':
            personaggio.modifica_crediti(amount, reason)
            val = personaggio.crediti
        elif tipo == 'pc':
            personaggio.modifica_pc(amount, reason)
            val = personaggio.punti_caratteristica
        else:
            return Response({"error": "Tipo risorsa non valido"}, status=400)
            
        return Response({"status": "success", "new_val": val, "msg": "Risorse aggiornate"})

    @action(
        detail=True,
        methods=['get'],
        url_path='creazione-guidata/proposte',
    )
    def creazione_guidata_proposte(self, request, pk=None):
        from personaggi.creazione_guidata_proposte import load_wizard_proposte

        personaggio = self.get_object()
        if personaggio.proprietario_id != request.user.id:
            return Response({"error": "Non autorizzato."}, status=status.HTTP_403_FORBIDDEN)
        if not _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=False):
            return Response({"error": "Non autorizzato per la campagna del personaggio."}, status=status.HTTP_403_FORBIDDEN)

        effetti, trail = load_wizard_proposte(personaggio)
        return Response({'effetti': effetti, 'trail': trail})

    @action(
        detail=True,
        methods=['post'],
        url_path='creazione-guidata/salva-proposte',
    )
    def creazione_guidata_salva_proposte(self, request, pk=None):
        from personaggi.creazione_guidata_proposte import salva_wizard_proposte

        personaggio = self.get_object()
        if personaggio.proprietario_id != request.user.id:
            return Response({"error": "Non autorizzato."}, status=status.HTTP_403_FORBIDDEN)
        if not _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=False):
            return Response({"error": "Non autorizzato per la campagna del personaggio."}, status=status.HTTP_403_FORBIDDEN)

        effetti = request.data.get('effetti') or []
        trail = request.data.get('trail')
        blob = salva_wizard_proposte(personaggio, effetti=effetti, trail=trail)
        return Response({'wizard_proposte': blob})

    @action(
        detail=True,
        methods=['get'],
        url_path='creazione-guidata/riepilogo',
    )
    def creazione_guidata_riepilogo(self, request, pk=None):
        from gestione_plot.creazione_guidata_helpers import _parse_effetti_param
        from personaggi.creazione_guidata_riepilogo import build_wizard_riepilogo

        personaggio = self.get_object()
        if personaggio.proprietario_id != request.user.id:
            return Response({"error": "Non autorizzato."}, status=status.HTTP_403_FORBIDDEN)
        if not _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=False):
            return Response({"error": "Non autorizzato per la campagna del personaggio."}, status=status.HTTP_403_FORBIDDEN)

        effetti = _parse_effetti_param(request.query_params.get('effetti'))
        return Response(build_wizard_riepilogo(personaggio, effetti))

    @action(
        detail=True,
        methods=['post'],
        url_path='creazione-guidata/applica',
    )
    @transaction.atomic
    def creazione_guidata_applica(self, request, pk=None):
        from personaggi.creazione_guidata_apply import apply_creazione_guidata_effetti

        personaggio = self.get_object()
        if personaggio.proprietario_id != request.user.id:
            return Response({"error": "Non autorizzato."}, status=status.HTTP_403_FORBIDDEN)
        if not _can_operate_in_campaign(request.user, personaggio.campagna, needs_master=False):
            return Response({"error": "Non autorizzato per la campagna del personaggio."}, status=status.HTTP_403_FORBIDDEN)

        effetti = request.data.get('effetti') or []
        result = apply_creazione_guidata_effetti(personaggio, effetti, request=request)
        personaggio.refresh_from_db()
        serializer = PersonaggioManageSerializer(personaggio, context={'request': request})
        return Response({
            **result,
            'personaggio': serializer.data,
        })

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAdminUser])
    @transaction.atomic
    def reset_personaggio(self, request, pk=None):
        personaggio = self.get_object()
        note = (request.data.get("reason") or "Reset personaggio staff").strip()

        abilita_links = PersonaggioAbilita.objects.filter(
            personaggio=personaggio,
            origine=PERSONAGGIO_ABILITA_ORIGINE_ACQUISTO,
        ).select_related("abilita")
        infusioni_links = PersonaggioInfusione.objects.filter(personaggio=personaggio).select_related("infusione")
        tessiture_links = PersonaggioTessitura.objects.filter(personaggio=personaggio).select_related("tessitura")
        cerimoniali_links = PersonaggioCerimoniale.objects.filter(personaggio=personaggio).select_related("cerimoniale")

        rimborso_pc = 0
        rimborso_crediti = Decimal("0")

        for link in abilita_links:
            rimborso_pc += int(link.costo_pc_pagato or 0) or int(link.abilita.costo_pc or 0)
            pagato_cr = link.costo_crediti_pagato
            rimborso_crediti += pagato_cr if pagato_cr else Decimal(link.abilita.costo_crediti or 0)

        for link in infusioni_links:
            pagato_cr = link.costo_crediti_pagato
            rimborso_crediti += pagato_cr if pagato_cr else Decimal(link.infusione.costo_crediti or 0)

        for link in tessiture_links:
            pagato_cr = link.costo_crediti_pagato
            rimborso_crediti += pagato_cr if pagato_cr else Decimal(link.tessitura.costo_crediti or 0)

        for link in cerimoniali_links:
            pagato_cr = link.costo_crediti_pagato
            rimborso_crediti += pagato_cr if pagato_cr else Decimal(link.cerimoniale.costo_crediti or 0)

        PersonaggioAbilita.objects.filter(personaggio=personaggio).delete()
        PersonaggioInfusione.objects.filter(personaggio=personaggio).delete()
        PersonaggioTessitura.objects.filter(personaggio=personaggio).delete()
        PersonaggioCerimoniale.objects.filter(personaggio=personaggio).delete()
        PersonaggioModelloAura.objects.filter(personaggio=personaggio).delete()

        if rimborso_pc:
            personaggio.modifica_pc(rimborso_pc, f"Reset personaggio: rimborso PC ({note})")
        if rimborso_crediti:
            personaggio.modifica_crediti(rimborso_crediti, f"Reset personaggio: rimborso crediti ({note})")

        personaggio.aggiungi_log(
            f"Reset personaggio eseguito da staff. Rimborso: +{rimborso_pc} PC, +{rimborso_crediti} CR."
        )
        cache.delete(f"acquirable_skills_{personaggio.id}")
        serializer = self.get_serializer(personaggio)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAdminUser])
    @transaction.atomic
    def kill(self, request, pk=None):
        personaggio = self.get_object()
        now = timezone.now()
        personaggio.data_morte = now
        ui = dict(personaggio.impostazioni_ui or {})
        ui['coma_state'] = {
            'status': 'dead',
            'is_paused': False,
            'remaining_seconds': 0,
            'forced_by_staff': True,
        }
        ui.pop('rianimazione_state', None)
        personaggio.impostazioni_ui = ui
        personaggio.save(update_fields=['data_morte', 'impostazioni_ui', 'updated_at'])
        personaggio.aggiungi_log('Personaggio ucciso manualmente dallo staff.')
        return Response({'status': 'ok', 'message': 'Personaggio marcato come morto.'}, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAdminUser])
    @transaction.atomic
    def revive(self, request, pk=None):
        personaggio = self.get_object()
        personaggio.data_morte = None
        ui = dict(personaggio.impostazioni_ui or {})
        ui.pop('coma_state', None)
        ui.pop('rianimazione_state', None)
        pv_max = max(0, int(personaggio.get_valore_statistica('PV') or 0))
        personaggio.imposta_risorsa_pool_tattica('PV', pv_max)
        personaggio.impostazioni_ui = ui
        personaggio.save(update_fields=['data_morte', 'impostazioni_ui', 'risorse_consumabili', 'statistiche_temporanee', 'updated_at'])
        personaggio.aggiungi_log(f'Personaggio rivissuto manualmente dallo staff. PV ripristinati a {pv_max}.')
        return Response({'status': 'ok', 'message': 'Personaggio rivissuto.'}, status=status.HTTP_200_OK)
    
    # OAUTH2 SSO per OSSN
    
class UserMeView(APIView):
# Questa classe garantisce che solo chi ha un token valido possa accedere
    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = SSOUserSerializer(request.user)
        return Response(serializer.data)
    
    
class RegisterView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = UserSerializer(data=request.data)
        if serializer.is_valid():
            # 1. FORZA is_active=False
            user = serializer.save(is_active=False)
            
            # 2. CREA MESSAGGIO PER LO STAFF
            # Testo con i tag speciali per i bottoni di attivazione ed eliminazione
            testo_msg = (
                f"Nuova registrazione:<br>"
                f"Utente: <b>{user.username}</b><br>"
                f"Email: {user.email}<br>"
                f"Nome: {user.first_name} {user.last_name}<br><br>"
                f"Azioni disponibili:<br>"
                f"[ACTIVATE_USER:{user.id}] [DELETE_USER:{user.id}]" 
            )

            # Crea il messaggio nel DB
            Messaggio.objects.create(
                mittente=None, # Messaggio di sistema
                destinatario_personaggio=None, # Nessun destinatario specifico
                titolo=f"Nuovo Utente: {user.username}",
                testo=testo_msg,
                tipo_messaggio='STAFF',
                is_staff_message=True, # <--- Questo lo rende visibile nella Tab Staff
                campagna=_get_default_campaign(),
            )

            return Response(
                {"message": "Registrazione completata. In attesa di attivazione."}, 
                status=status.HTTP_201_CREATED
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class ActivateUserView(APIView):
    permission_classes = [permissions.IsAuthenticated, permissions.IsAdminUser] # Solo Staff

    def post(self, request, user_id):
        try:
            user_to_activate = User.objects.get(pk=user_id)
            user_to_activate.is_active = True
            user_to_activate.save()
            return Response({"message": f"Utente {user_to_activate.username} attivato con successo."})
        except User.DoesNotExist:
            return Response({"error": "Utente non trovato."}, status=status.HTTP_404_NOT_FOUND)

class DeleteUserView(APIView):
    permission_classes = [permissions.IsAuthenticated, permissions.IsAdminUser] # Solo Staff

    def delete(self, request, user_id):
        try:
            user_to_delete = User.objects.get(pk=user_id)
            username = user_to_delete.username
            user_to_delete.delete()
            return Response({"message": f"Utente {username} eliminato con successo."})
        except User.DoesNotExist:
            return Response({"error": "Utente non trovato."}, status=status.HTTP_404_NOT_FOUND)

class ChangePasswordView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data, context={'request': request})
        if serializer.is_valid():
            user = request.user
            user.set_password(serializer.validated_data['new_password'])
            user.save()
            return Response({"message": "Password aggiornata con successo."})
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
class StaffMessageListView(generics.ListAPIView):
    serializer_class = MessaggioSerializer
    permission_classes = [IsStaffOrMaster]

    def get_queryset(self):
        active_campaign = _get_active_campaign(self.request)
        return (
            Messaggio.objects.filter(
                is_staff_message=True,
                cancellato_staff=False,
                campagna=active_campaign,
            )
            .select_related(
                "mittente",
                "mittente_personaggio",
                "mittente_personaggio__proprietario",
                "mittente_personaggio__social_profile",
                "destinatario_personaggio",
            )
            .order_by("-data_invio")
        )


class StaffMessageMarkReadView(APIView):
    permission_classes = [IsStaffOrMaster]

    def post(self, request, message_id):
        active_campaign = _get_active_campaign(request)
        letto = request.data.get("letto", True)
        if isinstance(letto, str):
            letto = letto.strip().lower() not in {"0", "false", "no", "off"}
        else:
            letto = bool(letto)
        try:
            messaggio = Messaggio.objects.get(
                pk=message_id, is_staff_message=True, campagna=active_campaign
            )
            messaggio.letto_staff = letto
            messaggio.save(update_fields=["letto_staff", "updated_at"])
            return Response({
                "message": "Messaggio marcato come letto" if letto else "Messaggio marcato come non letto",
                "letto": letto,
                "letto_staff": letto,
            })
        except Messaggio.DoesNotExist:
            return Response({"error": "Messaggio non trovato"}, status=status.HTTP_404_NOT_FOUND)


class StaffMessageDeleteView(APIView):
    permission_classes = [IsStaffOrMaster]

    def post(self, request, message_id):
        active_campaign = _get_active_campaign(request)
        try:
            messaggio = Messaggio.objects.get(
                pk=message_id, is_staff_message=True, campagna=active_campaign
            )
            messaggio.cancellato_staff = True
            messaggio.save(update_fields=["cancellato_staff", "updated_at"])
            return Response({"message": "Messaggio eliminato"})
        except Messaggio.DoesNotExist:
            return Response({"error": "Messaggio non trovato"}, status=status.HTTP_404_NOT_FOUND)

class AssociaQrAVistaView(APIView):
    """
    Associa un QR code a un elemento derivato da A_vista 
    (Tessitura, Infusione, Cerimoniale, Oggetto, OggettoBase, Inventario, Manifesto, Nodo, …)

    Body opzionale:
    - usi_max: intero ≥ 1, oppure null/"" per usi illimitati
    """
    permission_classes = [IsStaffOrMaster]
    
    def post(self, request, a_vista_id):
        from .qr_logic import (
            AssociaQrConflict,
            associa_qrcode_a_vista,
            parse_usi_max_payload,
            validate_qr_id,
        )

        qr_id_raw = request.data.get('qr_id')
        force = bool(request.data.get('force', False))
        
        if not qr_id_raw:
            return Response({'error': 'qr_id è richiesto'}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            qr_pk = validate_qr_id(qr_id_raw)
        except (ValueError, TypeError):
            return Response({'error': 'qr_id non valido'}, status=status.HTTP_400_BAD_REQUEST)

        usi_max_arg = ...
        if "usi_max" in request.data:
            try:
                usi_max_arg = parse_usi_max_payload(request.data.get("usi_max"))
            except ValueError as exc:
                return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            a_vista = A_vista.objects.get(pk=a_vista_id)
            qr = QrCode.objects.get(id=qr_pk)
            result = associa_qrcode_a_vista(qr, a_vista, force=force, usi_max=usi_max_arg)
            return Response(result)
        except A_vista.DoesNotExist:
            return Response({'error': 'Elemento non trovato'}, status=status.HTTP_404_NOT_FOUND)
        except QrCode.DoesNotExist:
            return Response({'error': 'QR Code non trovato'}, status=status.HTTP_404_NOT_FOUND)
        except AssociaQrConflict as exc:
            return Response(exc.payload, status=status.HTTP_409_CONFLICT)


class InventarioQrPrendiView(APIView):
    """
    Prelievo diretto da inventario QR non-PG (oggetto / consumabile / crediti deposito).
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, format=None):
        from .models import ConsumabileInInventario, Inventario, Oggetto

        personaggio_id = request.data.get("personaggio_id")
        inventario_id = request.data.get("inventario_id")
        tipo = (request.data.get("tipo") or "oggetto").strip().lower()

        if not personaggio_id or not inventario_id:
            return Response(
                {"error": "personaggio_id e inventario_id sono richiesti."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            pg = Personaggio.objects.get(pk=personaggio_id, proprietario=request.user)
        except Personaggio.DoesNotExist:
            return Response({"error": "Personaggio non trovato."}, status=status.HTTP_404_NOT_FOUND)
        blocked = _gioco_live_bloccato_response(request, campagna=pg.campagna)
        if blocked:
            return blocked
        try:
            inv = Inventario.objects.get(pk=inventario_id)
        except Inventario.DoesNotExist:
            return Response({"error": "Inventario non trovato."}, status=status.HTTP_404_NOT_FOUND)

        if tipo == "crediti":
            ok, msg, importo = qr_logic.prendi_crediti_da_inventario_qr(personaggio=pg, inventario=inv)
            if not ok:
                return Response({"error": msg}, status=status.HTTP_400_BAD_REQUEST)
            return Response({"success": msg, "importo": str(importo)}, status=status.HTTP_200_OK)

        if tipo == "consumabile":
            cid = request.data.get("consumabile_id")
            if not cid:
                return Response({"error": "consumabile_id richiesto."}, status=status.HTTP_400_BAD_REQUEST)
            try:
                cons = ConsumabileInInventario.objects.get(pk=cid, inventario=inv)
            except (ConsumabileInInventario.DoesNotExist, ValueError, TypeError):
                return Response({"error": "Consumabile non trovato."}, status=status.HTTP_404_NOT_FOUND)
            ok, msg = qr_logic.prendi_consumabile_da_inventario_qr(
                personaggio=pg, inventario=inv, consumabile=cons
            )
            if not ok:
                return Response({"error": msg}, status=status.HTTP_400_BAD_REQUEST)
            return Response({"success": msg}, status=status.HTTP_200_OK)

        oggetto_id = request.data.get("oggetto_id")
        if not oggetto_id:
            return Response({"error": "oggetto_id richiesto."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            oggetto = Oggetto.objects.select_related("ospitato_su", "infusione_generatrice").get(pk=oggetto_id)
        except Oggetto.DoesNotExist:
            return Response({"error": "Oggetto non trovato."}, status=status.HTTP_404_NOT_FOUND)
        ok, msg = qr_logic.prendi_oggetto_da_inventario_qr(
            personaggio=pg, inventario=inv, oggetto=oggetto
        )
        if not ok:
            return Response({"error": msg}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"success": msg}, status=status.HTTP_200_OK)