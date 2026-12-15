from rest_framework import serializers
from rest_framework.authtoken.models import Token
from django.utils import timezone
from django.conf import settings
from django.utils.html import format_html
from django.contrib.auth.models import User
from django.db import models, transaction
from django.core.exceptions import ObjectDoesNotExist
from decimal import Decimal


def _personaggio_avatar_url(personaggio, request):
    """URL assoluto della foto profilo InstaFame (SocialProfile.foto_principale), se presente."""
    try:
        sp = personaggio.social_profile
    except ObjectDoesNotExist:
        return None
    if sp.foto_principale:
        url = sp.foto_principale.url
        if request:
            return request.build_absolute_uri(url)
        return url
    return None


def _personaggio_image_field_url(personaggio, field_name, request):
    image_field = getattr(personaggio, field_name, None)
    if not image_field:
        return None
    try:
        url = image_field.url
    except (ValueError, AttributeError):
        return None
    if request:
        return request.build_absolute_uri(url)
    return url


def _user_can_edit_personaggio_staff_fields(request, personaggio=None):
    """Campi interni staff (costume foto, note master, …)."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return False
    if user.is_staff or user.is_superuser:
        return True
    from personaggi.views import _can_operate_in_campaign, _get_active_campaign

    active_campaign = _get_active_campaign(request)
    if personaggio is not None and getattr(personaggio, "campagna_id", None):
        return _can_operate_in_campaign(user, personaggio.campagna, needs_master=False)
    return _can_operate_in_campaign(user, active_campaign, needs_master=False)


def _apply_personaggio_costume_photo_clears(personaggio, request):
    """Rimuove foto trucco/outfit se richiesto (clear_* nel payload)."""
    update_fields = []
    for field_name, flag_name in (
        ("foto_trucco", "clear_foto_trucco"),
        ("foto_outfit", "clear_foto_outfit"),
    ):
        raw = request.data.get(flag_name)
        if str(raw or "").lower() not in ("1", "true", "yes"):
            continue
        if field_name in request.FILES:
            continue
        setattr(personaggio, field_name, None)
        update_fields.append(field_name)
    if update_fields:
        update_fields.append("updated_at")
        personaggio.save(update_fields=update_fields)

from .models import ConfigurazioneLivelloAura, formatta_testo_generico, ConsumabilePersonaggio
from . import qr_logic
# Importa i modelli e le funzioni helper
from .models import (
    AbilitaStatistica, AbilitaFormulaRule, ModelloAuraRequisitoDoppia, _get_icon_color_from_bg,
    statistica_chiave_modificatore, 
    QrCode, Abilita, PuntiCaratteristicaMovimento, Tier, Punteggio, Tabella, 
    TipologiaPersonaggio, abilita_tier, abilita_requisito, abilita_sbloccata, 
    abilita_punteggio, abilita_punteggio_dipendente, abilita_prerequisito, Attivata, Manifesto, Nodo, NodoRewardConfig, A_vista, Mattone, Caratteristica, CaratteristicaModificatore, InnescoTimer,
    RandomQrPool, RandomQrPoolMembership, RandomQrPoolEffect, Trappola, SerieCollezione, SerieAssegnazione, SerieImmagine, SerieQr,
    QrCreditoDeposito, ConsumabileInInventario,
    MinigiocoPattern, MinigiocoPatternEntry, MinigiocoSezioneDefault, MinigiocoQrConfig,
    AURA, Aura, CARATTERISTICA, ELEMENTO, STATISTICA,
    CONDIZIONE, CULTO, VIA, ARTE, ARCHETIPO, CASTONE, NODO, KATA, MATTONE,
    Infusione, Tessitura, 
    # NUOVI MODELLI INTERMEDI
    InfusioneCaratteristica, TessituraCaratteristica, PropostaTecnicaCaratteristica,
    InfusioneStatisticaBase, TessituraStatisticaBase, ModelloAura, InfusioneStatistica,
    InfusioneCostoAttivazione, TessituraCostoAttivazione,
    InfusioneSezioneCondizionale, InfusioneSezioneStatistica,
    InfusioneSezioneStatisticaBase,
    OggettoSezioneCondizionale, OggettoSezioneStatistica, OggettoSezioneStatisticaBase,
    TessituraSezioneCondizionale, TessituraSezioneStatisticaBase,
    CerimonialeCaratteristica,
    OggettoBase, OggettoBaseStatisticaBase, OggettoBaseModificatore, 
    ForgiaturaInCorso, 
    Inventario, OggettoStatistica, OggettoStatisticaBase, AttivataStatisticaBase, 
    AttivataElemento, OggettoInInventario,     Statistica, Personaggio, EffettoRisorsaTemporaneo,
    TessituraEffettoRuntime, TessituraOggettoRuntime,
    CreditoMovimento, PersonaggioLog, TransazioneSospesa, PropostaTransazione,
    Gruppo, Messaggio,
    ModelloAuraRequisitoCaratt, ModelloAuraRequisitoMattone,
    PropostaTecnica, PropostaTecnicaNota, 
    STATO_PROPOSTA_BOZZA, STATO_PROPOSTA_IN_VALUTAZIONE, STATO_PROPOSTA_RIFIUTATA,
    STATI_PROPOSTA_MODIFICABILI, 
    STATO_TRANSAZIONE_IN_ATTESA,
    LetturaMessaggio, Oggetto, ClasseOggetto,
    RichiestaAssemblaggio, OggettoCaratteristica, 
    Cerimoniale, StatoTimerAttivo, MattoneStatistica, abilita_tier as AbilitaTier,
    TipologiaEffetto, EffettoCasuale, Dichiarazione,
    Korp, Carriera, SegnoZodiacale, TipoCarriera, Carica, CarrieraTierSblocco,
    PersonaggioCarrieraMembership,
    PersonaggioAbilita,
    StatisticaContainer, StatisticaContainerItem,
    Era, Prefettura, Regione,
    Campagna,
    CampagnaUtente,
    CampagnaFeaturePolicy,
    CAMPAGNA_ROLE_HEAD_MASTER,
    WatchDeviceBinding,
    RegolaTransazioneCategoria,
)

# -----------------------------------------------------------------------------
# SERIALIZER DI BASE E UTENTI
# -----------------------------------------------------------------------------

class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ('id', 'username', 'password', 'email', 'first_name', 'last_name')
        extra_kwargs = {'password': {'write_only': True, 'required': True}}

    def create(self, validated_data):
        user = User.objects.create_user(**validated_data)
        user.is_active = False
        return user


class CampagnaSerializer(serializers.ModelSerializer):
    moduli_accesso = serializers.JSONField(required=False)
    moduli_accesso_registry = serializers.SerializerMethodField()

    def get_moduli_accesso_registry(self, obj):
        from personaggi.campagna_moduli import moduli_registry_public

        return moduli_registry_public()

    def validate_moduli_accesso(self, value):
        from personaggi.campagna_moduli import validate_moduli_accesso_payload

        return validate_moduli_accesso_payload(value)

    def validate(self, attrs):
        instance = getattr(self, "instance", None)
        next_default = attrs.get("is_default", instance.is_default if instance else False)
        next_base = attrs.get("is_base", instance.is_base if instance else False)

        if instance and "is_default" in attrs and not next_default:
            others_default = Campagna.objects.exclude(id=instance.id).filter(is_default=True).exists()
            if not others_default:
                raise serializers.ValidationError({"is_default": "Deve esistere almeno una campagna default."})

        if instance and "is_base" in attrs and not next_base:
            others_base = Campagna.objects.exclude(id=instance.id).filter(is_base=True).exists()
            if not others_base:
                raise serializers.ValidationError({"is_base": "Deve esistere almeno una campagna base."})

        return attrs

    def to_representation(self, instance):
        from personaggi.campagna_moduli import normalize_moduli_accesso

        data = super().to_representation(instance)
        # Espone sempre la mappa effettiva (default + bridge carte), non solo i raw.
        data["moduli_accesso"] = normalize_moduli_accesso(instance)
        data["moduli_accesso_raw"] = dict(instance.moduli_accesso or {})
        return data

    @transaction.atomic
    def create(self, validated_data):
        from personaggi.campagna_moduli import apply_moduli_accesso

        moduli = validated_data.pop("moduli_accesso", None)
        instance = super().create(validated_data)
        if instance.is_default:
            Campagna.objects.exclude(id=instance.id).filter(is_default=True).update(is_default=False)
        if instance.is_base:
            Campagna.objects.exclude(id=instance.id).filter(is_base=True).update(is_base=False)
        request = self.context.get("request")
        creator = getattr(request, "user", None)
        if creator and getattr(creator, "is_authenticated", False):
            CampagnaUtente.objects.update_or_create(
                campagna=instance,
                user=creator,
                defaults={
                    "ruolo": CAMPAGNA_ROLE_HEAD_MASTER,
                    "attivo": True,
                },
            )
        if moduli is not None:
            apply_moduli_accesso(instance, moduli, merge=False)
            instance.refresh_from_db()
        return instance

    @transaction.atomic
    def update(self, instance, validated_data):
        from personaggi.campagna_moduli import apply_moduli_accesso

        moduli = validated_data.pop("moduli_accesso", None)
        next_default = validated_data.get("is_default", instance.is_default)
        next_base = validated_data.get("is_base", instance.is_base)
        instance = super().update(instance, validated_data)
        if next_default:
            Campagna.objects.exclude(id=instance.id).filter(is_default=True).update(is_default=False)
        if next_base:
            Campagna.objects.exclude(id=instance.id).filter(is_base=True).update(is_base=False)
        if moduli is not None:
            apply_moduli_accesso(instance, moduli, merge=True)
            instance.refresh_from_db()
        return instance

    class Meta:
        model = Campagna
        fields = (
            "id",
            "slug",
            "nome",
            "descrizione",
            "is_default",
            "is_base",
            "attiva",
            "moduli_accesso",
            "moduli_accesso_registry",
        )
        read_only_fields = ("moduli_accesso_registry",)


class CampagnaUtenteSerializer(serializers.ModelSerializer):
    user_username = serializers.CharField(source="user.username", read_only=True)
    campagna_nome = serializers.CharField(source="campagna.nome", read_only=True)

    class Meta:
        model = CampagnaUtente
        fields = (
            "id",
            "campagna",
            "campagna_nome",
            "user",
            "user_username",
            "ruolo",
            "attivo",
        )


class CampagnaFeaturePolicySerializer(serializers.ModelSerializer):
    campagna_nome = serializers.CharField(source="campagna.nome", read_only=True)

    class Meta:
        model = CampagnaFeaturePolicy
        fields = (
            "id",
            "campagna",
            "campagna_nome",
            "feature_key",
            "mode",
        )


class TierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tier
        fields = '__all__'


class TipoCarrieraSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoCarriera
        fields = ("id", "sync_id", "codice", "nome", "ordine", "attivo", "updated_at")


class KorpSerializer(serializers.ModelSerializer):
    tipo_carriera = TipoCarrieraSerializer(read_only=True)

    class Meta:
        model = Korp
        fields = (
            "id",
            "nome",
            "descrizione",
            "tipo",
            "foto",
            "tipo_carriera",
            "fattore_task_crediti",
            "fattore_task_prestigio",
            "sottoscrive_contratti",
            "slot_contratto_base",
            "sync_id",
            "updated_at",
        )


class CarrieraSerializer(serializers.ModelSerializer):
    tipo_carriera = TipoCarrieraSerializer(read_only=True)
    tipo_carriera_id = serializers.PrimaryKeyRelatedField(
        queryset=TipoCarriera.objects.filter(attivo=True),
        source="tipo_carriera",
        write_only=True,
    )

    class Meta:
        model = Carriera
        fields = (
            "id",
            "nome",
            "descrizione",
            "tipo",
            "foto",
            "tipo_carriera",
            "tipo_carriera_id",
            "sync_id",
            "updated_at",
        )


class SegnoZodiacaleSerializer(serializers.ModelSerializer):
    class Meta:
        model = SegnoZodiacale
        fields = "__all__"


class CaricaSerializer(serializers.ModelSerializer):
    carriere_nomi = serializers.SerializerMethodField()
    tipo_carriera_codice = serializers.SerializerMethodField()

    class Meta:
        model = Carica
        fields = (
            "id",
            "sync_id",
            "updated_at",
            "nome",
            "carriere",
            "carriere_nomi",
            "tipo_carriera_codice",
            "bonus_stipendio_evento",
            "bonus_crediti_evento",
            "bonus_slot_contratto",
            "ordine",
            "attiva",
        )

    def get_carriere_nomi(self, obj):
        return list(obj.carriere.values_list("nome", flat=True))

    def get_tipo_carriera_codice(self, obj):
        codes = list(obj.carriere.values_list("tipo_carriera__codice", flat=True).distinct())
        return codes[0] if len(codes) == 1 else None


class PersonaggioCarrieraMembershipSerializer(serializers.ModelSerializer):
    carriera_nome = serializers.CharField(source="carriera.nome", read_only=True)
    carica_nome = serializers.CharField(source="carica.nome", read_only=True)
    tipo_carriera_codice = serializers.CharField(source="tipo_carriera.codice", read_only=True)
    personaggio_nome = serializers.CharField(source="personaggio.nome", read_only=True)

    class Meta:
        model = PersonaggioCarrieraMembership
        fields = "__all__"


class TipoCarrieraStaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoCarriera
        fields = "__all__"


class CarrieraStaffSerializer(serializers.ModelSerializer):
    tipo_carriera = serializers.PrimaryKeyRelatedField(queryset=TipoCarriera.objects.all())
    tipo_carriera_nome = serializers.CharField(source="tipo_carriera.nome", read_only=True)
    tipo_carriera_codice = serializers.CharField(source="tipo_carriera.codice", read_only=True)
    tiers_sblocco_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
    )
    tiers_sblocco_dettaglio = serializers.SerializerMethodField()
    abilita_default_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
    )
    abilita_default_dettaglio = serializers.SerializerMethodField()

    class Meta:
        model = Carriera
        fields = (
            "id",
            "nome",
            "descrizione",
            "tipo",
            "foto",
            "tipo_carriera",
            "bonus_crediti_evento",
            "fattore_task_crediti",
            "fattore_task_prestigio",
            "sottoscrive_contratti",
            "slot_contratto_base",
            "tipo_carriera_nome",
            "tipo_carriera_codice",
            "tiers_sblocco_ids",
            "tiers_sblocco_dettaglio",
            "abilita_default_ids",
            "abilita_default_dettaglio",
            "sync_id",
            "updated_at",
        )
        extra_kwargs = {
            "tipo_carriera": {"required": True},
        }

    def get_tiers_sblocco_dettaglio(self, obj):
        return list(
            obj.tiers_sblocco.order_by("tipo", "nome").values("id", "nome", "tipo")
        )

    def get_abilita_default_dettaglio(self, obj):
        return [
            {
                "id": row["abilita_id"],
                "nome": row["abilita__nome"],
                "ordine": row["ordine"],
            }
            for row in obj.carriere_abilita.filter(is_default=True)
            .order_by("ordine", "abilita__nome")
            .values("abilita_id", "abilita__nome", "ordine")
        ]

    def _sync_tiers_sblocco(self, carriera, tier_ids):
        from personaggi.carriere_tier_sblocco import tiers_selezionabili_per_sblocco_carriera

        if tier_ids is None:
            return
        allowed = set(tiers_selezionabili_per_sblocco_carriera().filter(pk__in=tier_ids).values_list("pk", flat=True))
        CarrieraTierSblocco.objects.filter(carriera=carriera).exclude(tier_id__in=allowed).delete()
        existing = set(
            CarrieraTierSblocco.objects.filter(carriera=carriera).values_list("tier_id", flat=True)
        )
        for tid in allowed:
            if tid not in existing:
                CarrieraTierSblocco.objects.create(carriera=carriera, tier_id=tid)

    def _sync_abilita_default(self, carriera, abilita_ids):
        from personaggi.carriere_abilita_default import riallinea_abilita_default_carriera
        from personaggi.models import CarrieraAbilita

        if abilita_ids is None:
            return
        allowed = set(int(x) for x in abilita_ids)
        CarrieraAbilita.objects.filter(carriera=carriera).exclude(abilita_id__in=allowed).delete()
        existing = set(
            CarrieraAbilita.objects.filter(carriera=carriera).values_list("abilita_id", flat=True)
        )
        for aid in allowed:
            if aid not in existing:
                CarrieraAbilita.objects.create(carriera=carriera, abilita_id=aid, is_default=True)
        riallinea_abilita_default_carriera(carriera)

    def create(self, validated_data):
        from personaggi.models import TIER_3

        tier_ids = validated_data.pop("tiers_sblocco_ids", None)
        abilita_ids = validated_data.pop("abilita_default_ids", None)
        tipo_carriera = validated_data.pop("tipo_carriera", None)
        validated_data.setdefault("tipo", TIER_3)
        carriera = Carriera.objects.create(tipo_carriera=tipo_carriera, **validated_data)
        self._sync_tiers_sblocco(carriera, tier_ids)
        self._sync_abilita_default(carriera, abilita_ids)
        return carriera

    def update(self, instance, validated_data):
        tier_ids = validated_data.pop("tiers_sblocco_ids", None)
        abilita_ids = validated_data.pop("abilita_default_ids", None)
        instance = super().update(instance, validated_data)
        self._sync_tiers_sblocco(instance, tier_ids)
        self._sync_abilita_default(instance, abilita_ids)
        return instance


class CaricaStaffSerializer(serializers.ModelSerializer):
    carriere = serializers.PrimaryKeyRelatedField(
        queryset=Carriera.objects.all(),
        many=True,
        required=False,
    )
    carriere_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
    )
    carriere_nomi = serializers.SerializerMethodField()
    # Retrocompat: singolo dipartimento in payload legacy
    carriera = serializers.PrimaryKeyRelatedField(
        queryset=Carriera.objects.all(),
        write_only=True,
        required=False,
    )

    class Meta:
        model = Carica
        fields = (
            "id",
            "sync_id",
            "updated_at",
            "carriere",
            "carriere_ids",
            "carriere_nomi",
            "carriera",
            "nome",
            "bonus_stipendio_evento",
            "bonus_crediti_evento",
            "bonus_slot_contratto",
            "ordine",
            "attiva",
        )
        read_only_fields = ("id", "sync_id", "updated_at", "carriere_nomi")

    def get_carriere_nomi(self, obj):
        return list(obj.carriere.order_by("nome").values_list("nome", flat=True))

    def _resolve_carriere(self, validated_data):
        carriere = validated_data.pop("carriere", None)
        carriere_ids = validated_data.pop("carriere_ids", None)
        legacy = validated_data.pop("carriera", None)
        if carriere is not None:
            return list(carriere)
        if carriere_ids is not None:
            return list(Carriera.objects.filter(pk__in=carriere_ids))
        if legacy is not None:
            return [legacy]
        return None

    def create(self, validated_data):
        carriere = self._resolve_carriere(validated_data)
        if not carriere:
            raise serializers.ValidationError({"carriere": "Seleziona almeno un dipartimento."})
        instance = super().create(validated_data)
        instance.carriere.set(carriere)
        return instance

    def update(self, instance, validated_data):
        carriere = self._resolve_carriere(validated_data)
        instance = super().update(instance, validated_data)
        if carriere is not None:
            instance.carriere.set(carriere)
        return instance


class PersonaggioCarrieraMembershipStaffSerializer(serializers.ModelSerializer):
    personaggio = serializers.PrimaryKeyRelatedField(queryset=Personaggio.objects.all())
    carriera = serializers.PrimaryKeyRelatedField(queryset=Carriera.objects.all())
    tipo_carriera = serializers.PrimaryKeyRelatedField(queryset=TipoCarriera.objects.all())
    carica = serializers.PrimaryKeyRelatedField(
        queryset=Carica.objects.filter(attiva=True),
        allow_null=True,
        required=False,
    )
    carriera_nome = serializers.CharField(source="carriera.nome", read_only=True)
    carica_nome = serializers.CharField(source="carica.nome", read_only=True)
    tipo_carriera_codice = serializers.CharField(source="tipo_carriera.codice", read_only=True)
    personaggio_nome = serializers.SerializerMethodField()

    class Meta:
        model = PersonaggioCarrieraMembership
        fields = (
            "id",
            "sync_id",
            "updated_at",
            "personaggio",
            "personaggio_nome",
            "carriera",
            "tipo_carriera",
            "carica",
            "data_da",
            "data_a",
            "visibile_social",
            "carriera_nome",
            "carica_nome",
            "tipo_carriera_codice",
        )
        read_only_fields = (
            "id",
            "sync_id",
            "updated_at",
            "personaggio_nome",
            "carriera_nome",
            "carica_nome",
            "tipo_carriera_codice",
        )

    def get_personaggio_nome(self, obj):
        pg = obj.personaggio
        if not pg:
            return ""
        owner = getattr(pg, "proprietario", None)
        if owner:
            login = owner.username or owner.email or str(owner.pk)
            return f"{pg.nome} ({login})"
        return pg.nome

    def validate(self, attrs):
        carriera = attrs.get("carriera") or getattr(self.instance, "carriera", None)
        carica = attrs.get("carica")
        if carica and carriera and not carica.applies_to_carriera(carriera.pk):
            raise serializers.ValidationError("La carica non è valida per la carriera selezionata.")
        tipo = attrs.get("tipo_carriera")
        if carriera and tipo and carriera.tipo_carriera_id != tipo.pk:
            raise serializers.ValidationError("Il tipo non coincide con la carriera.")
        return attrs


class PrefetturaSerializer(serializers.ModelSerializer):
    era_nome = serializers.CharField(source="era.nome", read_only=True)
    era_abbreviazione = serializers.CharField(source="era.abbreviazione", read_only=True)
    regione_nome = serializers.CharField(source="regione.nome", read_only=True)
    regione_sigla = serializers.CharField(source="regione.sigla", read_only=True)

    class Meta:
        model = Prefettura
        fields = ("id", "era", "era_nome", "era_abbreviazione", "regione", "regione_nome", "regione_sigla", "nome", "descrizione", "ordine")


class EraAbilitaObbligatoriaSerializer(serializers.ModelSerializer):
    caratteristica = serializers.SerializerMethodField()

    class Meta:
        model = Abilita
        fields = ("id", "nome", "descrizione", "caratteristica")

    def get_caratteristica(self, obj):
        if not obj.caratteristica_id:
            return None
        return {
            "id": obj.caratteristica_id,
            "nome": obj.caratteristica.nome,
            "sigla": obj.caratteristica.sigla,
            "colore": obj.caratteristica.colore,
            "icona_url": obj.caratteristica.icona_url,
        }


class EraSerializer(serializers.ModelSerializer):
    prefetture = PrefetturaSerializer(many=True, read_only=True)
    abilita_obbligatorie = serializers.SerializerMethodField()

    class Meta:
        model = Era
        fields = (
            "id",
            "nome",
            "abbreviazione",
            "descrizione_breve",
            "descrizione",
            "difetto_interpretativo_titolo",
            "difetto_interpretativo_testo",
            "abilita_obbligatorie",
            "ordine",
            "attiva",
            "prefetture",
        )

    def get_abilita_obbligatorie(self, obj):
        qs = (
            Abilita.objects.filter(abilita_era__era=obj, abilita_era__is_default=True)
            .select_related("caratteristica")
            .order_by("abilita_era__ordine", "nome")
        )
        return EraAbilitaObbligatoriaSerializer(qs, many=True).data


class RegioneSerializer(serializers.ModelSerializer):
    class Meta:
        model = Regione
        fields = ("id", "nome", "sigla", "descrizione", "ordine", "attiva")


class EraStaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = Era
        fields = "__all__"


class PrefetturaStaffSerializer(serializers.ModelSerializer):
    era_nome = serializers.CharField(source="era.nome", read_only=True)
    regione_nome = serializers.CharField(source="regione.nome", read_only=True)
    regione_sigla = serializers.CharField(source="regione.sigla", read_only=True)

    class Meta:
        model = Prefettura
        fields = ("id", "era", "era_nome", "regione", "regione_nome", "regione_sigla", "nome", "descrizione", "ordine", "sync_id", "updated_at")


class RegioneStaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = Regione
        fields = "__all__"


class TabellaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tabella
        fields = '__all__'


class StatisticaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Statistica
        fields = ('id', 'nome', 'sigla', 'parametro', 'valore_base_predefinito', 'formula', 'is_risorsa_pool')


class StatisticaStaffSerializer(serializers.ModelSerializer):
    """Campi propri di Statistica + anagrafica Punteggio (nome/sigla/colore).

    Non include i campi da catalogo Aura (produce_*, stat_costo_*, aure_infusione_*):
    stanno sul tipo AU e si editano nella maschera staff Aure.
    """

    class Meta:
        model = Statistica
        fields = (
            'id', 'nome', 'sigla', 'parametro', 'descrizione', 'ordine', 'colore',
            'formula', 'tipo_modificatore', 'is_primaria', 'is_costo', 'is_tempo', 'is_numero',
            'is_risorsa_pool', 'valore_predefinito', 'valore_base_predefinito',
            'pool_corrente_default_pieno_se_assente',
            'auto_recupero_attivo', 'auto_recupero_intervallo_secondi', 'auto_recupero_step',
            'massimo_pool_sigla',
        )


_AURA_STAFF_STAT_FK = (
    'stat_costo_creazione_infusione',
    'stat_costo_creazione_tessitura',
    'stat_costo_acquisto_infusione',
    'stat_costo_acquisto_tessitura',
    'stat_costo_invio_proposta_infusione',
    'stat_costo_invio_proposta_tessitura',
    'stat_costo_forgiatura',
    'stat_tempo_forgiatura',
    'stat_costo_creazione_oggetto',
    'stat_costo_creazione_mod',
    'stat_costo_creazione_innesto',
    'stat_costo_creazione_mutazione',
    'stat_costo_acquisto_cerimoniale',
    'stat_costo_creazione_cerimoniale',
    'stat_costo_invio_proposta_cerimoniale',
    'stat_costo_consumabili',
    'stat_numero_consumabili',
    'stat_tempo_creazione_consumabili',
    'stat_durata_consumabili',
)


class AuraStaffSerializer(serializers.ModelSerializer):
    """Catalogo Aura (Punteggio tipo AU): flag produzione, costi, infusioni consentite."""

    aure_infusione_consentite = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Punteggio.objects.filter(tipo=AURA),
        required=False,
    )

    class Meta:
        model = Aura
        fields = (
            'id',
            'nome',
            'sigla',
            'descrizione',
            'ordine',
            'colore',
            'tipo',
            'is_soprannaturale',
            'is_generica',
            'permette_infusioni',
            'permette_tessiture',
            'permette_cerimoniali',
            'produce_aumenti',
            'produce_potenziamenti',
            'nome_tipo_aumento',
            'nome_tipo_potenziamento',
            'nome_tipo_tessitura',
            'spegne_a_zero_cariche',
            'potenziamenti_multi_slot',
            'aure_infusione_consentite',
            *_AURA_STAFF_STAT_FK,
        )
        read_only_fields = ('tipo',)
        extra_kwargs = {name: {'allow_null': True, 'required': False} for name in _AURA_STAFF_STAT_FK}


PUNTEGGI_TIPI_CON_MASCHERA_DEDICATA = (STATISTICA, AURA, CARATTERISTICA)
PUNTEGGI_TIPI_RESIDUI = (ELEMENTO, CONDIZIONE, CULTO, VIA, ARTE, ARCHETIPO, CASTONE, NODO, KATA)


def _sync_simple_children(manager, rows, build_kwargs):
    manager.all().delete()
    for row in rows or []:
        kwargs = build_kwargs(row)
        if kwargs is None:
            continue
        manager.create(**kwargs)


class CaratteristicaModificatoreStaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = CaratteristicaModificatore
        fields = ('id', 'statistica_modificata', 'modificatore', 'ogni_x_punti')
        extra_kwargs = {'id': {'required': False}}
        validators = []


class CaratteristicaStaffSerializer(serializers.ModelSerializer):
    """Proxy Punteggio tipo CA + modificatori verso statistiche."""

    modificatori = CaratteristicaModificatoreStaffSerializer(
        source='modificatori_dati', many=True, required=False,
    )

    class Meta:
        model = Caratteristica
        fields = (
            'id', 'nome', 'sigla', 'descrizione', 'ordine', 'colore', 'tipo',
            'modificatori',
        )
        read_only_fields = ('tipo',)

    def create(self, validated_data):
        mods = validated_data.pop('modificatori_dati', [])
        validated_data['tipo'] = CARATTERISTICA
        obj = Caratteristica.objects.create(**validated_data)
        self._sync_modificatori(obj, mods)
        return obj

    def update(self, instance, validated_data):
        mods = validated_data.pop('modificatori_dati', None)
        validated_data['tipo'] = CARATTERISTICA
        instance = super().update(instance, validated_data)
        if mods is not None:
            self._sync_modificatori(instance, mods)
        return instance

    def _sync_modificatori(self, instance, rows):
        _sync_simple_children(
            instance.modificatori_dati,
            rows,
            lambda row: {
                'statistica_modificata': row['statistica_modificata'],
                'modificatore': row.get('modificatore') or 1,
                'ogni_x_punti': row.get('ogni_x_punti') or 1,
            } if row.get('statistica_modificata') else None,
        )


class MattoneStatisticaStaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = MattoneStatistica
        fields = ('id', 'statistica', 'valore', 'tipo_modificatore')
        extra_kwargs = {'id': {'required': False}}
        validators = []


class MattoneStaffSerializer(serializers.ModelSerializer):
    statistiche_mod = MattoneStatisticaStaffSerializer(
        source='mattonestatistica_set', many=True, required=False,
    )
    aura_nome = serializers.CharField(source='aura.nome', read_only=True)
    caratteristica_nome = serializers.CharField(source='caratteristica_associata.nome', read_only=True)

    class Meta:
        model = Mattone
        fields = (
            'id', 'nome', 'sigla', 'tipo', 'ordine', 'colore',
            'aura', 'aura_nome', 'caratteristica_associata', 'caratteristica_nome', 'indice_componente',
            'descrizione_mattone', 'dichiarazione',
            'funzionamento_metatalento', 'descrizione_metatalento', 'testo_addizionale',
            'mostra_classi_arma', 'statistiche_mod',
        )
        extra_kwargs = {
            'indice_componente': {'allow_null': True, 'required': False},
            'tipo': {'required': False},
        }

    def create(self, validated_data):
        stats = validated_data.pop('mattonestatistica_set', [])
        validated_data.setdefault('tipo', MATTONE)
        obj = Mattone.objects.create(**validated_data)
        self._sync_stats(obj, stats)
        return obj

    def update(self, instance, validated_data):
        stats = validated_data.pop('mattonestatistica_set', None)
        instance = super().update(instance, validated_data)
        if stats is not None:
            self._sync_stats(instance, stats)
        return instance

    def _sync_stats(self, instance, rows):
        _sync_simple_children(
            instance.mattonestatistica_set,
            rows,
            lambda row: {
                'statistica': row['statistica'],
                'valore': row.get('valore') or 0,
                'tipo_modificatore': row.get('tipo_modificatore') or 'ADD',
            } if row.get('statistica') else None,
        )


class ModelloAuraRequisitoStaffSerializer(serializers.Serializer):
    requisito = serializers.PrimaryKeyRelatedField(queryset=Punteggio.objects.all())
    valore = serializers.IntegerField(default=1)


class ModelloAuraStaffSerializer(serializers.ModelSerializer):
    aura_nome = serializers.CharField(source='aura.nome', read_only=True)
    mattoni_proibiti = serializers.PrimaryKeyRelatedField(
        many=True, queryset=Mattone.objects.all(), required=False,
    )
    mattoni_obbligatori = serializers.PrimaryKeyRelatedField(
        many=True, queryset=Mattone.objects.all(), required=False,
    )
    requisiti_doppia = ModelloAuraRequisitoStaffSerializer(
        source='req_doppia_rel', many=True, required=False,
    )
    requisiti_mattone = ModelloAuraRequisitoStaffSerializer(
        source='req_mattone_rel', many=True, required=False,
    )
    requisiti_caratt = ModelloAuraRequisitoStaffSerializer(
        source='req_caratt_rel', many=True, required=False,
    )

    class Meta:
        model = ModelloAura
        fields = (
            'id', 'nome', 'aura', 'aura_nome', 'descrizione',
            'mattoni_proibiti', 'mattoni_obbligatori',
            'usa_doppia_formula', 'elemento_secondario', 'usa_condizione_doppia',
            'requisiti_doppia',
            'usa_formula_per_mattone', 'usa_condizione_mattone',
            'requisiti_mattone',
            'usa_formula_per_caratteristica', 'usa_condizione_caratt',
            'requisiti_caratt',
        )
        extra_kwargs = {
            'elemento_secondario': {'allow_null': True, 'required': False},
        }

    def create(self, validated_data):
        nested = self._pop_nested(validated_data)
        m2m_proib = validated_data.pop('mattoni_proibiti', [])
        m2m_obb = validated_data.pop('mattoni_obbligatori', [])
        obj = ModelloAura.objects.create(**validated_data)
        obj.mattoni_proibiti.set(m2m_proib)
        obj.mattoni_obbligatori.set(m2m_obb)
        self._sync_requisiti(obj, nested)
        return obj

    def update(self, instance, validated_data):
        nested = self._pop_nested(validated_data)
        m2m_proib = validated_data.pop('mattoni_proibiti', None)
        m2m_obb = validated_data.pop('mattoni_obbligatori', None)
        instance = super().update(instance, validated_data)
        if m2m_proib is not None:
            instance.mattoni_proibiti.set(m2m_proib)
        if m2m_obb is not None:
            instance.mattoni_obbligatori.set(m2m_obb)
        self._sync_requisiti(instance, nested)
        return instance

    def _pop_nested(self, validated_data):
        return {
            'doppia': validated_data.pop('req_doppia_rel', None),
            'mattone': validated_data.pop('req_mattone_rel', None),
            'caratt': validated_data.pop('req_caratt_rel', None),
        }

    def _sync_requisiti(self, instance, nested):
        mapping = {
            'doppia': instance.req_doppia_rel,
            'mattone': instance.req_mattone_rel,
            'caratt': instance.req_caratt_rel,
        }
        for key, manager in mapping.items():
            rows = nested.get(key)
            if rows is None:
                continue
            _sync_simple_children(
                manager,
                rows,
                lambda row: {
                    'requisito': row['requisito'],
                    'valore': row.get('valore') or 1,
                } if row.get('requisito') else None,
            )


class PunteggioResiduoStaffSerializer(serializers.ModelSerializer):
    """Punteggi senza maschera dedicata (non ST/AU/CA, non mattoni MTI)."""

    class Meta:
        model = Punteggio
        fields = ('id', 'nome', 'sigla', 'tipo', 'ordine', 'colore', 'descrizione')

    def validate_tipo(self, value):
        if value not in PUNTEGGI_TIPI_RESIDUI:
            raise serializers.ValidationError(
                "Tipo non ammesso qui: usa le maschere Statistiche, Aure, Caratteristiche o Mattoni."
            )
        return value


class PunteggioSerializer(serializers.ModelSerializer):
    produce_mod = serializers.SerializerMethodField()
    produce_materia = serializers.SerializerMethodField()
    produce_innesti = serializers.SerializerMethodField()
    produce_mutazioni = serializers.SerializerMethodField()
    tratti_disponibili = serializers.SerializerMethodField()
    
    class Meta:
        model = Punteggio
        
        fields = (
            'id', # È sempre utile avere l'ID anche nel serializer base
            'nome', 'sigla', 'tipo', 'icona_url', 'icona_html', 
            'icona_cerchio_html', 'icona_cerchio_inverted_html', 
            'colore', 'icona_nome_originale', 'icona_nome_display', 'aure_infusione_consentite', 'ordine',
            # AGGIUNTI QUESTI:
            'produce_mod', 'produce_materia', 'produce_innesti', 'produce_mutazioni',
            'produce_aumenti', 
            'produce_potenziamenti',
            'nome_tipo_aumento',
            'nome_tipo_potenziamento',
            'nome_tipo_tessitura',
            'spegne_a_zero_cariche',
            'potenziamenti_multi_slot',
            'tratti_disponibili',
            'permette_cerimoniali', 
        )
    
    def get_produce_mod(self, obj):
        # Logica: È un mod se produce potenziamenti ed è tecnologico (es. nome='Mod' o spegne a zero cariche)
        return obj.produce_potenziamenti and obj.nome_tipo_potenziamento == 'Mod'

    def get_produce_materia(self, obj):
        return obj.produce_potenziamenti and obj.nome_tipo_potenziamento == 'Materia'

    def get_produce_innesti(self, obj):
        return obj.produce_aumenti and obj.nome_tipo_aumento == 'Innesto'

    def get_produce_mutazioni(self, obj):
        return obj.produce_aumenti and obj.nome_tipo_aumento == 'Mutazione'
    
    def get_tratti_disponibili(self, obj):
        # Usa i dati precaricati dalla View se ci sono (ottimizzazione)
        if hasattr(obj, 'tratti_aura_prefetched'):
            return AbilitaSmallSerializer(obj.tratti_aura_prefetched, many=True).data
        
        # Altrimenti fai la query
        tratti = Abilita.objects.filter(is_tratto_aura=True, aura_riferimento=obj).select_related(
            'caratteristica', 'caratteristica_2'
        )
        return AbilitaSmallSerializer(tratti, many=True).data


class PunteggioSmallSerializer(serializers.ModelSerializer):
    """ Serializer ridotto per l'uso in liste e relazioni """
    icona_nome_display = serializers.ReadOnlyField()
    class Meta:
        model = Punteggio
        fields = ('id', 'nome', 'sigla', 'colore', 'icona_url', 'icona_nome_originale', 'icona_nome_display', 'ordine',)


class StatisticaContainerItemSerializer(serializers.ModelSerializer):
    statistica_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = StatisticaContainerItem
        fields = (
            "id",
            "ordine",
            "dimensione",
            "is_dipendente",
            "nascondi_se_negativa",
            "nascondi_se_zero",
            "nascondi_se_uno",
            "nascondi_se_due",
            "statistica_id",
        )


class StatisticaContainerSerializer(serializers.ModelSerializer):
    parent_id = serializers.UUIDField(allow_null=True, read_only=True)
    icona_url = serializers.ReadOnlyField()
    icona_nome_display = serializers.ReadOnlyField()
    items = StatisticaContainerItemSerializer(many=True, read_only=True)

    class Meta:
        model = StatisticaContainer
        fields = (
            "id",
            "nome",
            "sigla",
            "ordine",
            "dimensione",
            "colore",
            "icona_url",
            "icona_nome_originale",
            "icona_nome_display",
            "parent_id",
            "render_in_primarie",
            "usa_colore_contenitore_per_figli",
            "items",
        )


# -----------------------------------------------------------------------------
# SERIALIZER ABILITÀ E DETTAGLI PUNTEGGIO
# -----------------------------------------------------------------------------

class AbilitaPunteggioSmallSerializer(serializers.ModelSerializer):
    punteggio = PunteggioSmallSerializer(read_only=True)

    class Meta:
        model = abilita_punteggio
        fields = ('punteggio', 'valore')


class AbilitaStatisticaSmallSerializer(serializers.ModelSerializer):
    statistica = PunteggioSmallSerializer(read_only=True)
    limit_a_aure_dettaglio = serializers.SerializerMethodField()
    limit_a_elementi_dettaglio = serializers.SerializerMethodField()

    class Meta:
        model = AbilitaStatistica
        fields = (
            'statistica', 'valore', 'tipo_modificatore',
            'usa_limitazione_aura', 'limit_a_aure', 'limit_a_aure_dettaglio',
            'usa_limitazione_elemento', 'limit_a_elementi', 'limit_a_elementi_dettaglio',
            'usa_condizione_text', 'condizione_text',
            'usa_bonus_slot_equip', 'slot_equip_ammessi',
            'modalita_conteggio_slot_equip', 'valore_per_unita_slot_equip',
        )

    def get_limit_a_aure_dettaglio(self, obj):
        return list(obj.limit_a_aure.values('id', 'nome', 'sigla'))

    def get_limit_a_elementi_dettaglio(self, obj):
        return list(obj.limit_a_elementi.values('id', 'nome', 'sigla'))


class ModelloAuraSerializer(serializers.ModelSerializer):
    # Mostriamo i mattoni proibiti con le loro icone
    mattoni_proibiti = PunteggioSmallSerializer(many=True, read_only=True)

    class Meta:
        model = ModelloAura
        fields = ('id', 'nome', 'aura', 'mattoni_proibiti')

class ConfigurazioneLivelloAuraSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConfigurazioneLivelloAura
        fields = ('id', 'livello', 'nome_step', 'descrizione_fluff', 'is_obbligatorio')

class PunteggioDetailSerializer(serializers.ModelSerializer):
    icona_url = serializers.SerializerMethodField()
    is_primaria = serializers.SerializerMethodField()
    valore_predefinito = serializers.SerializerMethodField()
    valore_base_predefinito = serializers.SerializerMethodField()
    parametro = serializers.SerializerMethodField()
    has_models = serializers.SerializerMethodField()
    aura_id = serializers.SerializerMethodField()
    caratteristica_associata_nome = serializers.SerializerMethodField()
    produce_mod = serializers.SerializerMethodField()
    produce_materia = serializers.SerializerMethodField()
    produce_innesti = serializers.SerializerMethodField()
    produce_mutazioni = serializers.SerializerMethodField()
    configurazione_livelli = ConfigurazioneLivelloAuraSerializer(many=True, read_only=True)
    tratti_disponibili = serializers.SerializerMethodField()
    formula = serializers.SerializerMethodField()
    costi_stat_meta = serializers.SerializerMethodField()

    class Meta:
        model = Punteggio
        fields = (
            'id', 'nome', 'sigla', 'tipo', 'colore',
            'icona_url', 'icona_nome_originale', 'icona_nome_display',
            'is_primaria', 'valore_predefinito', 'valore_base_predefinito', 'parametro', 'ordine', 'has_models',
            'formula',
            'permette_infusioni', 'permette_tessiture', 'permette_cerimoniali',
            'is_mattone',
            'aura_id', 'caratteristica_associata_nome',
            'aure_infusione_consentite',
            # --- NUOVI CAMPI FONDAMENTALI PER IL FRONTEND ---
            'produce_mod', 
            'produce_materia', 
            'produce_innesti', 
            'produce_mutazioni',
            'stat_costo_creazione_infusione', 'stat_costo_creazione_tessitura', 'stat_costo_creazione_cerimoniale',
            'stat_costo_acquisto_infusione', 'stat_costo_acquisto_tessitura', 'stat_costo_acquisto_cerimoniale',
            'stat_costo_invio_proposta_infusione', 'stat_costo_invio_proposta_tessitura', 'stat_costo_invio_proposta_cerimoniale',
            'stat_costo_forgiatura', 'stat_tempo_forgiatura',
            'costi_stat_meta',
            
            # --- CAMPI AGGIORNATI (Nuova struttura) ---
            'produce_aumenti', 
            'produce_potenziamenti',
            'nome_tipo_aumento',
            'nome_tipo_potenziamento',
            'nome_tipo_tessitura',
            'spegne_a_zero_cariche',
            'potenziamenti_multi_slot',
            'configurazione_livelli', 'tratti_disponibili',
        )

    def get_formula(self, obj):
        try:
            return bool(obj.statistica.formula)
        except Exception:
            return False

    def get_costi_stat_meta(self, obj):
        """Sigla e nome delle statistiche di costo agganciate all'aura (per il listino giocatore)."""
        if getattr(obj, "tipo", None) != AURA:
            return None
        from .models import statistica_chiave_modificatore

        campi = (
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
        )
        out = {}
        for campo in campi:
            stat = getattr(obj, campo, None)
            if stat is None:
                out[campo] = None
                continue
            out[campo] = {
                "id": stat.id,
                "sigla": stat.sigla,
                "nome": stat.nome,
                "parametro": statistica_chiave_modificatore(stat),
                "valore_base_predefinito": int(stat.valore_base_predefinito or 0),
            }
        return out
        
    def get_produce_mod(self, obj):
        # Logica: È un mod se produce potenziamenti ed è tecnologico (es. nome='Mod' o spegne a zero cariche)
        return obj.produce_potenziamenti and obj.nome_tipo_potenziamento == 'Mod'

    def get_produce_materia(self, obj):
        return obj.produce_potenziamenti and obj.nome_tipo_potenziamento == 'Materia'

    def get_produce_innesti(self, obj):
        return obj.produce_aumenti and obj.nome_tipo_aumento == 'Innesto'

    def get_produce_mutazioni(self, obj):
        return obj.produce_aumenti and obj.nome_tipo_aumento == 'Mutazione'
        
    def get_icona_url(self, obj):
        # Sempre path relativo (/media/...), come la property sul modello.
        # Così mirror, staging e prod servono i file dal proprio host (nessun URL fisso verso produzione).
        return obj.icona_url

    def get_is_primaria(self, obj):
        return True if hasattr(obj, 'statistica') and obj.statistica.is_primaria else False

    def get_valore_predefinito(self, obj):
        return obj.statistica.valore_predefinito if hasattr(obj, 'statistica') else 0
    
    def get_valore_base_predefinito(self, obj):
        return obj.statistica.valore_base_predefinito if hasattr(obj, 'statistica') else 0

    def get_parametro(self, obj):
        if hasattr(obj, 'statistica'):
            return statistica_chiave_modificatore(obj.statistica)
        return None

    def get_has_models(self, obj):
        return obj.modelli_definiti.exists()

    def get_aura_id(self, obj):
        try:
            if hasattr(obj, 'mattone'):
                return obj.mattone.aura_id
        except Exception:
            pass
        return None

    def get_caratteristica_associata_nome(self, obj):
        try:
            if hasattr(obj, 'mattone') and obj.mattone.caratteristica_associata:
                return obj.mattone.caratteristica_associata.nome
        except Exception:
            pass
        return None

    def get_tratti_disponibili(self, obj):
        # STEP 1: Controllo Cache (Ottimizzazione per Liste)
        # Se la View ha usato prefetch_related con to_attr, usiamo la lista in memoria.
        if hasattr(obj, 'tratti_aura_prefetched'):
            return AbilitaSmallSerializer(obj.tratti_aura_prefetched, many=True).data

        # STEP 2: Query Ottimizzata (Fallback per Dettaglio Singolo)
        # Se non c'è cache, facciamo la query ma con select_related('caratteristica')
        # Questo serve perché AbilitaSmallSerializer deve leggere .caratteristica.nome/icona
        tratti = Abilita.objects.filter(
            is_tratto_aura=True, 
            aura_riferimento=obj
        ).select_related('caratteristica', 'caratteristica_2')
        
        return AbilitaSmallSerializer(tratti, many=True).data

# -----------------------------------------------------------------------------
# SERIALIZER PER LE VIEWSET DI ABILITÀ
# -----------------------------------------------------------------------------

class AbilSerializer(serializers.ModelSerializer):
    caratteristica = PunteggioSmallSerializer(many=False)
    tiers = TierSerializer(many=True)
    requisiti = PunteggioSmallSerializer(many=True, required=False)
    punteggio_acquisito = PunteggioSmallSerializer(many=True, required=False)

    class Meta:
        model = Abilita
        fields = '__all__'


class AbilitaSmallSerializer(serializers.ModelSerializer):
    caratteristica = PunteggioSmallSerializer(many=False)
    caratteristica_2 = PunteggioSmallSerializer(many=False, allow_null=True, read_only=True)
    statistica_modificata = serializers.SerializerMethodField()
    

    class Meta:
        model = Abilita
        fields = (
            'id', 
            'nome', 
            'descrizione', 
            'livello_riferimento',  # <--- CRUCIALE PER IL FILTRO
            'is_tratto_aura',
            'caratteristica',
            'caratteristica_2',
            'statistica_modificata',
        )
        
    def get_statistica_modificata(self, obj):
        # Usa il related_name corretto (abilitastatistica_set)
        mods = obj.abilitastatistica_set.all()
        
        if not mods:
            return None
            
        testi = []
        for mod in mods:
            # CORREZIONE: Aggiunto controllo 'and mod.valore != 0'
            if mod.statistica and mod.valore != 0:
                segno = "+" if mod.valore > 0 else ""
                testi.append(f"{mod.statistica.nome} {segno}{mod.valore}")
        
        # Se dopo il filtro la lista è vuota, restituisci None per non mostrare il badge vuoto
        return ", ".join(testi) if testi else None


class AbilitaTierSerializer(serializers.ModelSerializer):
    class Meta:
        model = abilita_tier
        fields = ['id', 'abilita', 'tabella', 'costo', 'ordine']


class AbilitaRequisitoSerializer(serializers.ModelSerializer):
    class Meta:
        model = abilita_requisito
        fields = ['id', 'abilita', 'requisito', 'valore']


class AbilitaSbloccataSerializer(serializers.ModelSerializer):
    class Meta:
        model = abilita_sbloccata
        fields = ['id', 'abilita', 'sbloccata']


class AbilitaPunteggioSerializer(serializers.ModelSerializer):
    class Meta:
        model = abilita_punteggio
        fields = ['id', 'abilita', 'punteggio', 'valore']


class AbilitaPrerequisitoSerializer(serializers.ModelSerializer):
    class Meta:
        model = abilita_prerequisito
        fields = ['id', 'abilita', 'prerequisito']


class AbilitaUpdateSerializer(serializers.ModelSerializer):
    requisiti = AbilitaRequisitoSerializer(many=True, required=False)
    punteggio_acquisito = AbilitaPunteggioSerializer(many=True, required=False)

    class Meta:
        model = Abilita
        fields = ['id', 'nome', 'descrizione', 'caratteristica', 'requisiti', 'punteggio_acquisito']

    def update(self, instance, validated_data):
        requisiti_data = validated_data.pop('requisiti', [])
        punteggi_data = validated_data.pop('punteggio_acquisito', [])
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if requisiti_data:
            instance.requisiti.clear()
            for item in requisiti_data:
                abilita_requisito.objects.create(abilita=instance, **item)
        if punteggi_data:
            instance.punteggio_acquisito.clear()
            for item in punteggi_data:
                abilita_punteggio.objects.create(abilita=instance, **item)
        return instance


# -----------------------------------------------------------------------------
# SERIALIZER PER LISTE MASTER ABILITÀ
# -----------------------------------------------------------------------------

class AbilitaRequisitoSmallSerializer(serializers.ModelSerializer):
    requisito = PunteggioSmallSerializer(read_only=True)

    class Meta:
        model = abilita_requisito
        fields = ('requisito', 'valore')


class AbilitaSmallForPrereqSerializer(serializers.ModelSerializer):
    class Meta:
        model = Abilita
        fields = ('id', 'nome')


class AbilitaPrerequisitoSmallSerializer(serializers.ModelSerializer):
    prerequisito = AbilitaSmallForPrereqSerializer(read_only=True)

    class Meta:
        model = abilita_prerequisito
        fields = ('prerequisito',)


class AbilitaMasterListSerializer(serializers.ModelSerializer):
    caratteristica = PunteggioSmallSerializer(read_only=True)
    caratteristica_2 = PunteggioSmallSerializer(read_only=True, allow_null=True)
    aura_riferimento = PunteggioSmallSerializer(read_only=True, allow_null=True)
    requisiti = AbilitaRequisitoSmallSerializer(source='abilita_requisito_set', many=True, read_only=True)
    prerequisiti = AbilitaPrerequisitoSmallSerializer(source='abilita_prerequisiti', many=True, read_only=True)
    punteggi_assegnati = AbilitaPunteggioSmallSerializer(source='abilita_punteggio_set', many=True, read_only=True)
    statistiche_modificate = AbilitaStatisticaSmallSerializer(source='abilitastatistica_set', many=True, read_only=True)

    # Gestione Costi
    costo_pieno = serializers.IntegerField(source='costo_crediti', read_only=True)
    costo_effettivo = serializers.SerializerMethodField()

    class Meta:
        model = Abilita
        fields = (
            'id', 'nome', 'descrizione',
            'costo_pc', 'costo_crediti',
            'caratteristica', 'caratteristica_2', 'aura_riferimento', 'livello_riferimento',
            'requisiti', 'prerequisiti',
            'punteggi_assegnati', 'statistiche_modificate',
            'costo_pieno', 'costo_effettivo', 'is_tratto_aura', 'nascondi_in_scheda_abilita',
        )

    def get_costo_effettivo(self, obj):
        personaggio = self.context.get('personaggio')
        if personaggio:
            return personaggio.get_costo_item_scontato(obj)
        return obj.costo_crediti


class AbilitaSerializer(serializers.ModelSerializer):
    caratteristica = PunteggioSmallSerializer(read_only=True)

    class Meta:
        model = Abilita
        fields = ('id', 'nome', 'descrizione', 'caratteristica')


# -----------------------------------------------------------------------------
# SERIALIZER PER TECNICHE, OGGETTI E COMPONENTI
# -----------------------------------------------------------------------------

class ComponenteTecnicaSerializer(serializers.Serializer):
    """
    Serializer generico per InfusioneCaratteristica, TessituraCaratteristica, etc.
    Mostra la caratteristica associata e il valore richiesto.
    """
    caratteristica = PunteggioSmallSerializer(read_only=True)
    valore = serializers.IntegerField()


def _serialize_componenti_con_nome_mattone(tecnica_obj):
    """
    Componenti con il nome mattone dell'aura palette (primaria, oppure secondaria
    se l'aura richiesta delega). Fallback: nome caratteristica.
    """
    from .models import aura_fonte_mattoni_per_tecnica, nomi_mattone_per_caratteristica

    rows = list(tecnica_obj.componenti.select_related('caratteristica').all())
    if not rows:
        return []

    char_ids = [r.caratteristica_id for r in rows if r.caratteristica_id]
    by_char = nomi_mattone_per_caratteristica(
        aura_fonte_mattoni_per_tecnica(tecnica_obj),
        char_ids,
    )

    out = []
    for row in rows:
        caratteristica = row.caratteristica
        out.append({
            'caratteristica': PunteggioSmallSerializer(caratteristica).data if caratteristica else None,
            'valore': row.valore,
            'mattone_nome': by_char.get(row.caratteristica_id) or (caratteristica.nome if caratteristica else ''),
        })
    return out

class InfusioneCaratteristicaSerializer(serializers.ModelSerializer):
    class Meta:
        model = InfusioneCaratteristica
        fields = ['caratteristica', 'valore']
        validators = [] # Disabilita validazione automatica unicità per update annidato

class InfusioneStatisticaSerializer(serializers.ModelSerializer):
    class Meta:
        model = InfusioneStatistica
        # Include tutti i campi del mixin per le condizioni (aure, elementi, etc)
        fields = '__all__'
        # Il parent viene assegnato da InfusioneFullEditorSerializer.handle_nested_data
        # (related manager). In POST di una infusione nuova il FK non esiste ancora.
        read_only_fields = ['infusione']
        validators = [] 
    
    def to_representation(self, instance):
        # Permette al frontend di vedere l'oggetto statistica completo ma accettare l'ID in input
        rep = super().to_representation(instance)
        rep['statistica'] = StatisticaSerializer(instance.statistica).data
        return rep

class InfusioneStatisticaBaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = InfusioneStatisticaBase
        fields = ('statistica', 'valore_base')
        validators = []

    def to_representation(self, instance):
        rep = super().to_representation(instance)
        rep['statistica'] = StatisticaSerializer(instance.statistica).data
        return rep
        
class MattoneStatisticaSerializer(serializers.ModelSerializer):
    class Meta:
        model = MattoneStatistica
        fields =  '__all__'

class TessituraStatisticaBaseSerializer(serializers.ModelSerializer):
    
    class Meta:
        model = TessituraStatisticaBase
        fields = ('statistica', 'valore_base')
        validators = []

    def to_representation(self, instance):
        rep = super().to_representation(instance)
        rep['statistica'] = StatisticaSerializer(instance.statistica).data
        return rep


class TecnicaCostoAttivazioneSerializer(serializers.ModelSerializer):
    class Meta:
        fields = ('statistica', 'costo')
        validators = []

    def to_representation(self, instance):
        rep = super().to_representation(instance)
        rep['statistica'] = StatisticaSerializer(instance.statistica).data
        return rep


class InfusioneCostoAttivazioneSerializer(TecnicaCostoAttivazioneSerializer):
    class Meta(TecnicaCostoAttivazioneSerializer.Meta):
        model = InfusioneCostoAttivazione


class _SezioneStatisticaBaseEditorSerializer(serializers.Serializer):
    statistica = serializers.PrimaryKeyRelatedField(queryset=Statistica.objects.all())
    valore_base = serializers.IntegerField(required=False, default=0)

    def to_representation(self, instance):
        return {
            "id": str(getattr(instance, "id", "") or ""),
            "statistica": StatisticaSerializer(instance.statistica).data,
            "valore_base": instance.valore_base,
        }


class _SezioneStatisticaModEditorSerializer(serializers.Serializer):
    statistica = serializers.PrimaryKeyRelatedField(queryset=Statistica.objects.all())
    valore = serializers.DecimalField(max_digits=7, decimal_places=2, required=False, default=0)
    tipo_modificatore = serializers.ChoiceField(choices=["ADD", "MOL"], required=False, default="ADD")
    solo_oggetto_ospitante = serializers.BooleanField(required=False, default=False)

    def to_representation(self, instance):
        return {
            "id": str(getattr(instance, "id", "") or ""),
            "statistica": StatisticaSerializer(instance.statistica).data,
            "valore": instance.valore,
            "tipo_modificatore": instance.tipo_modificatore,
            "solo_oggetto_ospitante": bool(instance.solo_oggetto_ospitante),
        }


class InfusioneSezioneCondizionaleSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    ordine = serializers.IntegerField(required=False, default=0)
    testo = serializers.CharField(required=False, allow_blank=True, default="")
    condizioni = serializers.JSONField(required=False, default=dict)
    statistiche_base = serializers.ListField(child=serializers.DictField(), required=False, default=list)
    modificatori = serializers.ListField(child=serializers.DictField(), required=False, default=list)

    def to_internal_value(self, data):
        raw = dict(data or {})
        out = {
            "id": raw.get("id"),
            "ordine": raw.get("ordine", 0),
            "testo": raw.get("testo") or "",
            "condizioni": raw.get("condizioni") if isinstance(raw.get("condizioni"), dict) else {},
            "statistiche_base": [],
            "modificatori": [],
        }
        try:
            out["ordine"] = int(out["ordine"] or 0)
        except (TypeError, ValueError):
            out["ordine"] = 0

        def _pk(value):
            if isinstance(value, dict):
                return value.get("id")
            return getattr(value, "pk", value)

        for row in raw.get("statistiche_base") or []:
            if not isinstance(row, dict):
                continue
            sid = _pk(row.get("statistica"))
            if not sid:
                continue
            try:
                valore_base = int(row.get("valore_base") or 0)
            except (TypeError, ValueError):
                valore_base = 0
            out["statistiche_base"].append({"statistica": sid, "valore_base": valore_base})

        for row in raw.get("modificatori") or []:
            if not isinstance(row, dict):
                continue
            sid = _pk(row.get("statistica"))
            if not sid:
                continue
            tipo = (row.get("tipo_modificatore") or "ADD").upper()
            if tipo not in ("ADD", "MOL"):
                tipo = "ADD"
            out["modificatori"].append({
                "statistica": sid,
                "valore": row.get("valore", 0),
                "tipo_modificatore": tipo,
                "solo_oggetto_ospitante": bool(row.get("solo_oggetto_ospitante")),
            })
        return out

    def to_representation(self, instance):
        return {
            "id": str(instance.id),
            "ordine": instance.ordine,
            "testo": instance.testo or "",
            "condizioni": instance.condizioni or {},
            "statistiche_base": _SezioneStatisticaBaseEditorSerializer(
                instance.statistiche_base.select_related("statistica").all(), many=True
            ).data,
            "modificatori": _SezioneStatisticaModEditorSerializer(
                instance.modificatori.select_related("statistica").all(), many=True
            ).data,
        }


class TessituraSezioneCondizionaleSerializer(InfusioneSezioneCondizionaleSerializer):
    def to_internal_value(self, data):
        out = super().to_internal_value(data)
        raw = dict(data or {})
        from .sezioni_condizionali import tessitura_sezione_extra_from_raw
        out.update(tessitura_sezione_extra_from_raw(raw))
        return out

    def to_representation(self, instance):
        return {
            "id": str(instance.id),
            "ordine": instance.ordine,
            "testo": instance.testo or "",
            "condizioni": instance.condizioni or {},
            "modalita": instance.modalita or "auto",
            "etichetta": instance.etichetta or "",
            "sostituisci_bersaglio": bool(instance.sostituisci_bersaglio),
            "statistiche_base": _SezioneStatisticaBaseEditorSerializer(
                instance.statistiche_base.select_related("statistica").all(), many=True
            ).data,
            "modificatori": [],
        }


class OggettoSezioneCondizionaleSerializer(InfusioneSezioneCondizionaleSerializer):
    pass


class TessituraCostoAttivazioneSerializer(TecnicaCostoAttivazioneSerializer):
    class Meta(TecnicaCostoAttivazioneSerializer.Meta):
        model = TessituraCostoAttivazione

class TessituraCaratteristicaSerializer(serializers.ModelSerializer):
    class Meta:
        model = TessituraCaratteristica
        fields = ['caratteristica', 'valore']

class CerimonialeCaratteristicaSerializer(serializers.ModelSerializer):
    class Meta:
        model = CerimonialeCaratteristica
        fields = ['caratteristica', 'valore']



class OggettoStatisticaSerializer(serializers.ModelSerializer):

    class Meta:
        model = OggettoStatistica
        fields =   '__all__'
        validators = []
        
    def to_representation(self, instance):
        rep = super().to_representation(instance)
        rep['statistica'] = StatisticaSerializer(instance.statistica).data
        return rep


class OggettoStatisticaBaseSerializer(serializers.ModelSerializer):

    class Meta:
        model = OggettoStatisticaBase
        fields = ('id', 'statistica', 'valore_base')
        
    def to_representation(self, instance):
        rep = super().to_representation(instance)
        rep['statistica'] = StatisticaSerializer(instance.statistica).data
        return rep
    
class OggettoBaseStatisticaBaseSerializer(serializers.ModelSerializer):

    class Meta:
        model = OggettoBaseStatisticaBase
        fields = ('id', 'statistica', 'valore_base')
        
    def to_representation(self, instance):
        rep = super().to_representation(instance)
        rep['statistica'] = StatisticaSerializer(instance.statistica).data
        return rep


class AttivataStatisticaBaseSerializer(serializers.ModelSerializer):
    statistica = StatisticaSerializer(read_only=True)

    class Meta:
        model = AttivataStatisticaBase
        fields = ('statistica', 'valore_base')


class AttivataElementoSerializer(serializers.ModelSerializer):
    elemento = PunteggioSmallSerializer(read_only=True)

    class Meta:
        model = AttivataElemento
        fields = ('elemento',)


# class OggettoElementoSerializer(serializers.ModelSerializer):
#     elemento = PunteggioSmallSerializer(read_only=True)

#     class Meta:
#         model = OggettoElemento
#         fields = ('elemento',)

class OggettoComponenteSerializer(serializers.ModelSerializer):
    caratteristica = PunteggioSmallSerializer(read_only=True)
    
    class Meta:
        model = OggettoCaratteristica
        fields = ('caratteristica', 'valore')


class OggettoPotenziamentoSerializer(serializers.ModelSerializer):
    """
    Serializer leggero per mostrare Mod e Materia installate dentro un oggetto padre.
    """
    infusione_nome = serializers.CharField(source='infusione_generatrice.nome', read_only=True)
    tipo_oggetto_display = serializers.CharField(source='get_tipo_oggetto_display', read_only=True)
    is_active = serializers.BooleanField(read_only=True) # 
    descrizione = serializers.CharField(source='testo', read_only=True)
    cariche_massime = serializers.SerializerMethodField()
    durata_totale = serializers.SerializerMethodField()
    costo_ricarica = serializers.SerializerMethodField()
    testo_ricarica = serializers.SerializerMethodField()
    seconds_remaining = serializers.SerializerMethodField()
    TestoFormattato = serializers.CharField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
    spegne_a_zero_cariche = serializers.SerializerMethodField()
    attacco_base = serializers.CharField(read_only=True)
    attacco_base_effettivo = serializers.SerializerMethodField()
    attacco_formattato = serializers.SerializerMethodField()
    costi_attivazione = serializers.SerializerMethodField()
    
    # Usa il serializer completo per le statistiche per avere i dettagli (condizioni, icone, ecc)
    statistiche = OggettoStatisticaSerializer(source='oggettostatistica_set', many=True, read_only=True)
    componenti = OggettoComponenteSerializer(many=True, read_only=True) # Assicurati che i componenti siano visibili
    

    class Meta:
        model = Oggetto
        fields = [
            'id',
            'nome',
            'tipo_oggetto',
            'tipo_oggetto_display',
            'cariche_attuali',
            'infusione_nome', 'descrizione',
            'is_active', 
            'TestoFormattato',
            'cariche_massime', 'durata_totale', 'costo_ricarica', 'testo_ricarica', 'seconds_remaining',
            'data_fine_attivazione',
            'is_active', 'spegne_a_zero_cariche', 
            'costi_attivazione',
            'statistiche', 'componenti', 
            'attacco_base', 'attacco_base_effettivo', 'attacco_formattato',
        ]
    
    def get_spegne_a_zero_cariche(self, obj):
        # Recupera il flag dall'aura (Punteggio) associata all'oggetto
        return obj.aura.spegne_a_zero_cariche if obj.aura else False

    def get_costi_attivazione(self, obj):
        infusione = obj.infusione_generatrice
        if not infusione:
            return []
        return InfusioneCostoAttivazioneSerializer(
            infusione.costi_attivazione.select_related('statistica').all(),
            many=True,
        ).data

    def get_cariche_massime(self, obj):
        from .models import calcola_cariche_massime_da_infusione, proprietario_effettivo_oggetto

        infusione = obj.infusione_generatrice
        if not infusione or not infusione.statistica_cariche:
            return 0
        personaggio = self.context.get("personaggio") or proprietario_effettivo_oggetto(obj)
        return calcola_cariche_massime_da_infusione(infusione, personaggio)

    def get_attacco_base_effettivo(self, obj):
        # Formula «effettiva»: vuota se oggetto o infusione generatrice non ne hanno una.
        return obj.formula_attacco_effettiva or None

    def get_attacco_formattato(self, obj):
        formula = obj.formula_attacco_effettiva
        if not formula: return None
        personaggio = self.context.get('personaggio')
        # Se l'oggetto è montato su un host, il proprietario è quello dell'host
        if not personaggio and obj.ospitato_su:
             # Tentativo di recuperare il proprietario risalendo la catena
             try:
                 personaggio = obj.ospitato_su.inventario_corrente.personaggio_ptr
             except: pass
             
        if personaggio:
            ctx_attacco = None
            if obj.infusione_generatrice_id:
                ctx_attacco = {
                    "tipo_tecnica": "INF",
                    "aura": obj.aura,
                    "aura_secondaria": obj.infusione_generatrice.aura_richiesta,
                    "formula_kind": "ATT",
                }
            return formatta_testo_generico(
                None,
                formula=formula,
                personaggio=personaggio,
                context=ctx_attacco,
                solo_formula=True
            ).replace("<strong>Formula:</strong>", "").strip()
        return formula

    def get_durata_totale(self, obj):
        return obj.infusione_generatrice.durata_attivazione if obj.infusione_generatrice else 0

    def get_costo_ricarica(self, obj):
        return obj.infusione_generatrice.costo_ricarica_crediti if obj.infusione_generatrice else 0

    def get_testo_ricarica(self, obj):
        return obj.infusione_generatrice.metodo_ricarica if obj.infusione_generatrice else ""

    def get_seconds_remaining(self, obj):
        if obj.data_fine_attivazione:
            now = timezone.now()
            if obj.data_fine_attivazione > now:
                return int((obj.data_fine_attivazione - now).total_seconds())
        return 0

    def to_representation(self, instance):
        rep = super().to_representation(instance)
        personaggio = self.context.get("personaggio")
        if personaggio:
            rep["statistiche"] = _append_sezione_mod_chips(
                rep.get("statistiche"), instance, personaggio
            )
        return rep


def _append_sezione_mod_chips(statistiche_list, oggetto, personaggio):
    """Aggiunge chip modificatori delle sezioni attive (nascosti se la condizione fallisce)."""
    if not personaggio:
        return statistiche_list
    from .sezioni_condizionali import iter_modificatori_sezioni, sezioni_attive
    extra = []
    for mod in iter_modificatori_sezioni(sezioni_attive(oggetto, personaggio), solo_oggetto_ospitante=False):
        extra.append({
            "statistica": StatisticaSerializer(mod.statistica).data,
            "valore": mod.valore,
            "tipo_modificatore": mod.tipo_modificatore,
            "usa_limitazione_aura": False,
            "usa_limitazione_elemento": False,
            "usa_condizione_text": False,
            "condizione_text": "",
            "solo_oggetto_ospitante": bool(mod.solo_oggetto_ospitante),
            "da_sezione_condizionale": True,
        })
    if not extra:
        return statistiche_list
    return list(statistiche_list or []) + extra


# -----------------------------------------------------------------------------
# SERIALIZER PER OGGETTO (COMPLETO)
# -----------------------------------------------------------------------------

class OggettoSerializer(serializers.ModelSerializer):
    statistiche = OggettoStatisticaSerializer(source='oggettostatistica_set', many=True, read_only=True)
    statistiche_base = OggettoStatisticaBaseSerializer(source='oggettostatisticabase_set', many=True, read_only=True)
    # elementi = OggettoComponenteSerializer(many=True, read_only=True)
    componenti = OggettoComponenteSerializer(many=True, read_only=True)

    TestoFormattato = serializers.CharField(read_only=True)
    testo_formattato_personaggio = serializers.CharField(read_only=True, default=None)
    livello = serializers.IntegerField(read_only=True)
    aura = PunteggioSmallSerializer(read_only=True)
    inventario_corrente = serializers.StringRelatedField(read_only=True)

    # --- NUOVI CAMPI ---
    tipo_oggetto_display = serializers.CharField(source='get_tipo_oggetto_display', read_only=True)
    classe_oggetto_nome = serializers.CharField(source='classe_oggetto.nome', read_only=True, default="")
    infusione_nome = serializers.CharField(source='infusione_generatrice.nome', read_only=True, default=None)
    potenziamenti_installati = OggettoPotenziamentoSerializer(many=True, read_only=True)
    costo_pieno = serializers.IntegerField(source='costo_acquisto', read_only=True)
    costo_effettivo = serializers.SerializerMethodField()
    seconds_remaining = serializers.SerializerMethodField()
    is_active = serializers.BooleanField(read_only=True)
    
    cariche_massime = serializers.SerializerMethodField()
    durata_totale = serializers.SerializerMethodField()
    costo_ricarica = serializers.SerializerMethodField()
    testo_ricarica = serializers.SerializerMethodField()
    
    attacco_base_effettivo = serializers.SerializerMethodField()
    attacco_formattato = serializers.SerializerMethodField()
    spegne_a_zero_cariche = serializers.SerializerMethodField()
    deve_essere_attivato = serializers.SerializerMethodField()
    aura_dettagli = serializers.SerializerMethodField()
    slot_fisici_possibili = serializers.SerializerMethodField()
    costi_attivazione = serializers.SerializerMethodField()
    in_prestito = serializers.SerializerMethodField()
    prestito_negozio_id = serializers.SerializerMethodField()
    prestito_negozio_nome = serializers.SerializerMethodField()

    class Meta:
        model = Oggetto
        fields = (
            'id',
            'nome',
            'testo',
            'TestoFormattato',
            'testo_formattato_personaggio',
            'livello',
            'aura',
            # 'elementi',
            'componenti',
            'statistiche',
            'statistiche_base',
            'inventario_corrente',

            # Costi
            'costo_pieno',
            'costo_effettivo',
            'in_vendita',

            # Nuovi Campi Logici
            'tipo_oggetto',
            'tipo_oggetto_display',
            'classe_oggetto',
            'classe_oggetto_nome',
            'is_tecnologico',
            'is_equipaggiato',
            'is_danneggiato',
            'slot_corpo',
            'slot_equip',
            'slot_fisici_possibili',
            'attacco_base',
            'attacco_base_effettivo',
            'attacco_formattato',

            # Gestione Cariche e Origine
            'cariche_attuali',
            'oggetto_base_generatore',
            'infusione_generatrice',
            'infusione_nome',

            # Socketing
            'potenziamenti_installati',
            'data_fine_attivazione', 
            'seconds_remaining',
            'is_active',
            'cariche_massime', 'durata_totale', 'testo_ricarica', 'costo_ricarica', 
            'costi_attivazione',
            'spegne_a_zero_cariche',
            'deve_essere_attivato',
            'is_pesante',
            'aura_dettagli',
            'in_prestito',
            'prestito_negozio_id',
            'prestito_negozio_nome',
        )
    
    def get_aura_dettagli(self, obj):
        if obj.aura:
            return {"nome": obj.aura.nome, "colore": obj.aura.colore, "icona": obj.aura.icona_url}
        return None

    def _prestito_attivo(self, obj):
        cache = self.context.setdefault("_prestiti_attivi_cache", {})
        pk = obj.pk
        if pk not in cache:
            from personaggi.negozio_mercante_service import prestito_attivo_per_oggetto

            cache[pk] = prestito_attivo_per_oggetto(pk)
        return cache[pk]

    def get_in_prestito(self, obj):
        return self._prestito_attivo(obj) is not None

    def get_prestito_negozio_id(self, obj):
        p = self._prestito_attivo(obj)
        return str(p.negozio_id) if p else None

    def get_prestito_negozio_nome(self, obj):
        p = self._prestito_attivo(obj)
        return p.negozio.nome if p else None
        
    def get_spegne_a_zero_cariche(self, obj):
    # Recupera il flag dall'aura (Punteggio) associata all'oggetto
        return obj.aura.spegne_a_zero_cariche if obj.aura else False

    def get_deve_essere_attivato(self, obj):
        return self.get_spegne_a_zero_cariche(obj)

    def get_slot_fisici_possibili(self, obj):
        from .services import GestioneOggettiService
        if obj.tipo_oggetto != 'FIS':
            return []
        return GestioneOggettiService._infer_physical_slots(obj)

    def get_costi_attivazione(self, obj):
        infusione = obj.infusione_generatrice
        if not infusione:
            return []
        return InfusioneCostoAttivazioneSerializer(
            infusione.costi_attivazione.select_related('statistica').all(),
            many=True,
        ).data

    def get_attacco_base_effettivo(self, obj):
        # Formula «effettiva»: vuota se oggetto o infusione generatrice non ne hanno una.
        return obj.formula_attacco_effettiva or None

    def get_attacco_formattato(self, obj):
        formula = obj.formula_attacco_effettiva
        if not formula:
            return None
        
        from .sezioni_condizionali import statistiche_base_per_item
        personaggio = self.context.get('personaggio')
        # Passa le statistiche_base dell'oggetto (incluse sezioni attive) per i valori formula
        statistiche_base = statistiche_base_per_item(obj, personaggio)
        from .models import FORMULA_SCOPE_ATTACK, raccogli_modificatori_solo_oggetto
        item_mods = raccogli_modificatori_solo_oggetto(obj, personaggio=personaggio)

        context = {
            'livello': obj.livello,
            'aura': obj.aura,
            'item_modifiers': item_mods,
            'formula_kind': FORMULA_SCOPE_ATTACK,
            'attack_formula_template': formula,
            'classe_oggetto': obj.classe_oggetto.nome if obj.classe_oggetto else '',
            'formula_builder_selezioni': getattr(obj, 'formula_builder_selezioni', None) or {},
        }

        if personaggio:
            # Usiamo la funzione di utility del model per risolvere le graffe {}
            # Passiamo l'attacco come "formula" con statistiche_base e modificatori del personaggio
            return formatta_testo_generico(
                None, 
                formula=formula, 
                statistiche_base=statistiche_base,
                personaggio=personaggio,
                context=context,
                solo_formula=True
            ).replace("<strong>Formula:</strong>", "").strip()
        
        # Senza personaggio, formatta comunque con le statistiche_base
        return formatta_testo_generico(
            None, 
            formula=formula, 
            statistiche_base=statistiche_base,
            context=context,
            solo_formula=True
        ).replace("<strong>Formula:</strong>", "").strip()

    def get_costo_effettivo(self, obj):
        personaggio = self.context.get('personaggio')
        if personaggio:
            return personaggio.get_costo_item_scontato(obj)
        return getattr(obj, 'costo_acquisto', 0)
    
    def get_seconds_remaining(self, obj):
        if obj.data_fine_attivazione:
            now = timezone.now()
            if obj.data_fine_attivazione > now:
                return int((obj.data_fine_attivazione - now).total_seconds())
        return 0

    def get_cariche_massime(self, obj):
        from .models import calcola_cariche_massime_da_infusione, proprietario_effettivo_oggetto

        infusione = obj.infusione_generatrice
        if not infusione or not infusione.statistica_cariche:
            return 0
        personaggio = self.context.get("personaggio") or proprietario_effettivo_oggetto(obj)
        return calcola_cariche_massime_da_infusione(infusione, personaggio)

    def get_durata_totale(self, obj):
        return obj.infusione_generatrice.durata_attivazione if obj.infusione_generatrice else 0

    def get_costo_ricarica(self, obj):
        return obj.infusione_generatrice.costo_ricarica_crediti if obj.infusione_generatrice else 0

    def get_testo_ricarica(self, obj):
        return obj.infusione_generatrice.metodo_ricarica if obj.infusione_generatrice else ""

    def to_representation(self, instance):
        rep = super().to_representation(instance)
        personaggio = self.context.get("personaggio")
        if personaggio:
            rep["statistiche"] = _append_sezione_mod_chips(
                rep.get("statistiche"), instance, personaggio
            )
        return rep
    
# -----------------------------------------------------------------------------
# SERIALIZER PER LE TECNICHE (INFUSIONE, TESSITURA, CERIMONIALE)
# -----------------------------------------------------------------------------

# Legacy
class AttivataSerializer(serializers.ModelSerializer):
    statistiche_base = AttivataStatisticaBaseSerializer(source='attivatastatisticabase_set', many=True, read_only=True)
    elementi = AttivataElementoSerializer(source='attivataelemento_set', many=True, read_only=True)
    TestoFormattato = serializers.CharField(read_only=True)
    testo_formattato_personaggio = serializers.CharField(read_only=True, default=None)
    livello = serializers.IntegerField(read_only=True)

    costo_pieno = serializers.IntegerField(source='costo_crediti', read_only=True)
    costo_effettivo = serializers.SerializerMethodField()

    class Meta:
        model = Attivata
        fields = (
            'id', 'nome', 'testo',
            'TestoFormattato', 'testo_formattato_personaggio',
            'livello', 'elementi', 'statistiche_base',
            'costo_pieno', 'costo_effettivo',
        )

    def get_costo_effettivo(self, obj):
        personaggio = self.context.get('personaggio')
        if personaggio:
            return personaggio.get_costo_item_scontato(obj)
        return obj.costo_crediti


class InfusioneSerializer(serializers.ModelSerializer):
    statistiche_base = InfusioneStatisticaBaseSerializer(source='infusionestatisticabase_set', many=True, read_only=True)
    costi_attivazione = InfusioneCostoAttivazioneSerializer(many=True, read_only=True)
    
    # MODIFICA: 'componenti' invece di 'mattoni'
    componenti = serializers.SerializerMethodField()

    aura_richiesta = PunteggioSmallSerializer(read_only=True)
    aura_infusione = PunteggioSmallSerializer(read_only=True)
    TestoFormattato = serializers.CharField(read_only=True)
    testo_formattato_personaggio = serializers.CharField(read_only=True, default=None)
    livello = serializers.IntegerField(read_only=True)
    costo_crediti = serializers.SerializerMethodField()

    # Gestione Costi
    costo_pieno = serializers.SerializerMethodField()
    costo_effettivo = serializers.SerializerMethodField()
    # Forgiatura fai-da-te: stessi numeri di GestioneCraftingService.calcola_costi_tempi.
    costo_realizzazione = serializers.SerializerMethodField()
    tempo_realizzazione_secondi = serializers.SerializerMethodField()

    class Meta:
        model = Infusione
        fields = (
            'id', 'nome', 'testo', 'formula_attacco',
            'TestoFormattato', 'testo_formattato_personaggio',
            'livello', 'aura_richiesta', 'aura_infusione',
            'componenti', # NEW
            'statistiche_base',
            'costi_attivazione',
            'costo_crediti', 'costo_pieno', 'costo_effettivo',
            'costo_realizzazione', 'tempo_realizzazione_secondi',
            'tipo_risultato', 'non_acquistabile',
        )

    def get_costo_pieno(self, obj):
        from personaggi.acquisto_costi import calcola_costo_pieno_tecnica_acquisto

        personaggio = self.context.get('personaggio')
        if personaggio:
            return calcola_costo_pieno_tecnica_acquisto(personaggio, obj)
        return obj.costo_crediti

    def get_costo_crediti(self, obj):
        return self.get_costo_pieno(obj)

    def get_costo_effettivo(self, obj):
        from personaggi.acquisto_costi import calcola_costo_tecnica_acquisto

        personaggio = self.context.get('personaggio')
        if personaggio:
            return calcola_costo_tecnica_acquisto(personaggio, obj)
        return obj.costo_crediti

    def _costi_realizzazione(self, obj):
        """Crediti e secondi per realizzare l'oggetto da questa infusione."""
        cache = getattr(self, '_cache_realizzazione', None)
        if cache is None:
            cache = {}
            self._cache_realizzazione = cache
        key = getattr(obj, 'pk', None) or id(obj)
        if key not in cache:
            personaggio = self.context.get('personaggio')
            if not personaggio:
                cache[key] = (None, None)
            else:
                from personaggi.services import GestioneCraftingService

                costo, tempo = GestioneCraftingService.calcola_costi_tempi(personaggio, obj)
                cache[key] = (int(costo), int(tempo))
        return cache[key]

    def get_costo_realizzazione(self, obj):
        return self._costi_realizzazione(obj)[0]

    def get_tempo_realizzazione_secondi(self, obj):
        return self._costi_realizzazione(obj)[1]

    def get_componenti(self, obj):
        return _serialize_componenti_con_nome_mattone(obj)


class TessituraSerializer(serializers.ModelSerializer):
    statistiche_base = TessituraStatisticaBaseSerializer(source='tessiturastatisticabase_set', many=True, read_only=True)
    costi_attivazione = TessituraCostoAttivazioneSerializer(many=True, read_only=True)
    
    # MODIFICA: 'componenti' invece di 'mattoni'
    componenti = serializers.SerializerMethodField()

    aura_richiesta = PunteggioSmallSerializer(read_only=True)
    elemento_principale = PunteggioSmallSerializer(read_only=True)
    TestoFormattato = serializers.CharField(read_only=True)
    testo_formattato_personaggio = serializers.CharField(read_only=True, default=None)
    livello = serializers.IntegerField(read_only=True)
    costo_crediti = serializers.SerializerMethodField()

    # Gestione Costi
    costo_pieno = serializers.SerializerMethodField()
    costo_effettivo = serializers.SerializerMethodField()
    sezioni_condizionali = TessituraSezioneCondizionaleSerializer(many=True, read_only=True)

    class Meta:
        model = Tessitura
        fields = (
            'id', 'nome', 'testo', 'formula',
            'TestoFormattato', 'testo_formattato_personaggio',
            'livello', 'aura_richiesta', 'elemento_principale',
            'componenti', # NEW
            'statistiche_base',
            'costi_attivazione',
            'sezioni_condizionali',
            'costo_crediti', 'costo_pieno', 'costo_effettivo',
            'usa_effetto_temporaneo', 'abilita_temporanea', 'durata_effetto_secondi', 'oggetto_runtime_config',
            'non_acquistabile',
        )

    def get_costo_pieno(self, obj):
        from personaggi.acquisto_costi import calcola_costo_pieno_tecnica_acquisto

        personaggio = self.context.get('personaggio')
        if personaggio:
            return calcola_costo_pieno_tecnica_acquisto(personaggio, obj)
        return obj.costo_crediti

    def get_costo_crediti(self, obj):
        return self.get_costo_pieno(obj)

    def get_costo_effettivo(self, obj):
        from personaggi.acquisto_costi import calcola_costo_tecnica_acquisto

        personaggio = self.context.get('personaggio')
        if personaggio:
            return calcola_costo_tecnica_acquisto(personaggio, obj)
        return obj.costo_crediti

    def get_componenti(self, obj):
        return _serialize_componenti_con_nome_mattone(obj)


class TessituraOggettoRuntimeSerializer(serializers.ModelSerializer):
    class Meta:
        model = TessituraOggettoRuntime
        fields = (
            'id',
            'nome',
            'slot_key',
            'equipaggiato',
            'config_modificatori',
            'config_formule',
            'config_cariche',
        )


class TessituraEffettoRuntimeSerializer(serializers.ModelSerializer):
    tessitura_nome = serializers.CharField(source='tessitura.nome', read_only=True)
    abilita_temporanea_nome = serializers.CharField(source='abilita_temporanea.nome', read_only=True)
    abilita_temporanea_descrizione_html = serializers.SerializerMethodField()
    oggetto_runtime = TessituraOggettoRuntimeSerializer(read_only=True)
    secondi_rimanenti = serializers.SerializerMethodField()

    class Meta:
        model = TessituraEffettoRuntime
        fields = (
            'id',
            'tessitura',
            'tessitura_nome',
            'abilita_temporanea',
            'abilita_temporanea_nome',
            'abilita_temporanea_descrizione_html',
            'inizio',
            'fine',
            'is_attivo',
            'motivo_fine',
            'metadata',
            'secondi_rimanenti',
            'oggetto_runtime',
        )

    def get_abilita_temporanea_descrizione_html(self, obj):
        ab = getattr(obj, 'abilita_temporanea', None)
        if not ab:
            return ''
        personaggio = self.context.get('personaggio')
        if personaggio:
            html = personaggio.get_testo_formattato_per_item(ab)
            if html and str(html).strip():
                return html
        return ab.descrizione or ''

    def get_secondi_rimanenti(self, obj):
        delta = (obj.fine - timezone.now()).total_seconds()
        return max(0, int(delta))

class CerimonialeSerializer(serializers.ModelSerializer):
    # Serializer per lista/dettaglio cerimoniali
    aura_richiesta = PunteggioSmallSerializer(read_only=True)
    componenti = serializers.SerializerMethodField()
    TestoFormattato = serializers.CharField(read_only=True)
    costo_crediti = serializers.SerializerMethodField()
    costo_pieno = serializers.SerializerMethodField()
    costo_effettivo = serializers.SerializerMethodField()
    totale_mattoni_minimi = serializers.SerializerMethodField()
    livello_suggerito = serializers.IntegerField(read_only=True)

    class Meta:
        model = Cerimoniale
        fields = (
            'id', 'nome', 'liv', 'livello', 'livello_suggerito',
            'mattoni_generici', 'totale_mattoni_minimi',
            'aura_richiesta',
            'prerequisiti', 'svolgimento', 'effetto',
            'TestoFormattato', 'costo_crediti', 'costo_pieno', 'costo_effettivo',
            'componenti', 'non_acquistabile'
        )

    def get_componenti(self, obj):
        return _serialize_componenti_con_nome_mattone(obj)

    def get_totale_mattoni_minimi(self, obj):
        return obj.totale_mattoni_minimi()

    def get_costo_crediti(self, obj):
        return self.get_costo_pieno(obj)

    def get_costo_pieno(self, obj):
        from personaggi.acquisto_costi import calcola_costo_pieno_tecnica_acquisto

        personaggio = self.context.get('personaggio')
        if personaggio:
            return calcola_costo_pieno_tecnica_acquisto(personaggio, obj)
        return obj.costo_crediti

    def get_costo_effettivo(self, obj):
        from personaggi.acquisto_costi import calcola_costo_tecnica_acquisto

        personaggio = self.context.get('personaggio')
        if personaggio:
            return calcola_costo_tecnica_acquisto(personaggio, obj)
        return obj.costo_crediti

def _qr_fields_for_avista(instance):
    """has_qrcode + qrcode_id per serializer staff (lista o dettaglio A_vista)."""
    from .models import QrCode

    qid = getattr(instance, "qrcode_id", None)
    if qid is not None:
        return {"has_qrcode": bool(qid), "qrcode_id": qid}
    if hasattr(instance, "has_qrcode"):
        has = bool(instance.has_qrcode)
        if has:
            qid = QrCode.objects.filter(vista_id=instance.pk).values_list("id", flat=True).first()
        return {"has_qrcode": has, "qrcode_id": qid}
    qid = QrCode.objects.filter(vista_id=instance.pk).values_list("id", flat=True).first()
    return {"has_qrcode": bool(qid), "qrcode_id": qid}


class InfusioneStaffListSerializer(serializers.ModelSerializer):
    """
    Payload leggero per lista staff infusioni.
    I mattoni sono solo etichette: in DB restano le caratteristiche.
    """
    aura_richiesta = PunteggioSmallSerializer(read_only=True)
    has_qrcode = serializers.BooleanField(read_only=True)
    qrcode_id = serializers.CharField(read_only=True, allow_null=True)
    livello = serializers.IntegerField(source='livello_calc', read_only=True)
    componenti = serializers.SerializerMethodField()

    class Meta:
        model = Infusione
        fields = (
            'id', 'nome', 'livello', 'aura_richiesta', 'componenti', 'has_qrcode', 'qrcode_id',
            'non_acquistabile', 'tipo_risultato', 'slot_corpo_permessi',
        )

    def get_componenti(self, obj):
        return [
            {
                'id': row.get('caratteristica', {}).get('id') if row.get('caratteristica') else None,
                'nome': row.get('mattone_nome') or '',
                'valore': row.get('valore'),
            }
            for row in _serialize_componenti_con_nome_mattone(obj)
        ]


class TessituraStaffListSerializer(serializers.ModelSerializer):
    """
    Payload leggero per lista staff tessiture.
    """
    aura_richiesta = PunteggioSmallSerializer(read_only=True)
    has_qrcode = serializers.BooleanField(read_only=True)
    qrcode_id = serializers.CharField(read_only=True, allow_null=True)
    livello = serializers.IntegerField(source='livello_calc', read_only=True)
    componenti = serializers.SerializerMethodField()

    class Meta:
        model = Tessitura
        fields = ('id', 'nome', 'livello', 'aura_richiesta', 'componenti', 'has_qrcode', 'qrcode_id', 'non_acquistabile')

    def get_componenti(self, obj):
        return [
            {
                'id': row.caratteristica_id,
                'nome': row.caratteristica.nome if row.caratteristica else '',
                'valore': row.valore,
            }
            for row in obj.componenti.select_related('caratteristica').all()
        ]


class CerimonialeStaffListSerializer(serializers.ModelSerializer):
    """
    Payload leggero per lista staff cerimoniali.
    """
    aura_richiesta = PunteggioSmallSerializer(read_only=True)
    has_qrcode = serializers.BooleanField(read_only=True)
    qrcode_id = serializers.CharField(read_only=True, allow_null=True)
    livello = serializers.IntegerField(source='liv', read_only=True)

    class Meta:
        model = Cerimoniale
        fields = ('id', 'nome', 'liv', 'livello', 'aura_richiesta', 'has_qrcode', 'qrcode_id', 'non_acquistabile')

class TecnicaBaseMasterMixin:
    """Mixin aggiornato per gestire M2M e update annidati"""
    def handle_nested_data(self, instance, components_data, stats_base_data, modifiers_data=None, costi_attivazione_data=None):
        # 1. Componenti
        if components_data is not None:
            instance.componenti.all().delete()
            for comp in components_data:
                instance.componenti.create(**comp)

        # 2. Statistiche Base (Pivot)
        if stats_base_data is not None:
            related_base_name = f"{instance._meta.model_name}statisticabase_set"
            if hasattr(instance, related_base_name):
                getattr(instance, related_base_name).all().delete()
                for stat in stats_base_data:
                    getattr(instance, related_base_name).create(**stat)

        # 2b. Costi attivazione risorsa
        if costi_attivazione_data is not None and hasattr(instance, 'costi_attivazione'):
            instance.costi_attivazione.all().delete()
            for row in costi_attivazione_data:
                instance.costi_attivazione.create(**row)

        # 3. Modificatori (Solo Infusioni) con gestione Many-to-Many
        if modifiers_data is not None:
            if hasattr(instance, 'infusionestatistica_set'):
                instance.infusionestatistica_set.all().delete()
                for mod in modifiers_data:
                    # Estraiamo i campi M2M prima di creare l'oggetto
                    aure = mod.pop('limit_a_aure', [])
                    elementi = mod.pop('limit_a_elementi', [])
                    # Il parent è già instance: non deve arrivare dal payload nested.
                    mod.pop('infusione', None)
                    mod.pop('id', None)
                    new_mod = instance.infusionestatistica_set.create(**mod)
                    # Impostiamo le relazioni M2M
                    if aure: new_mod.limit_a_aure.set(aure)
                    if elementi: new_mod.limit_a_elementi.set(elementi)

# --- BONUS CONTESTUALI E ABILITÀ CONFERITE (staff) ---

class IdOrObjectRelatedField(serializers.PrimaryKeyRelatedField):
    """Accetta un pk oppure {id: pk}, così il payload di lettura si può risalvare."""

    def to_internal_value(self, data):
        if isinstance(data, dict):
            data = data.get("id")
        return super().to_internal_value(data)


def _lista_vuota():
    return []


class BonusCaratteristicaContestualeEditorSerializer(serializers.Serializer):
    caratteristica = IdOrObjectRelatedField(queryset=Punteggio.objects.filter(tipo="CA"))
    valore = serializers.IntegerField(min_value=1, default=1)
    vale_tessiture = serializers.BooleanField(required=False, default=False)
    vale_infusioni = serializers.BooleanField(required=False, default=False)
    vale_cerimoniali = serializers.BooleanField(required=False, default=False)
    aure = IdOrObjectRelatedField(
        many=True,
        queryset=Punteggio.objects.filter(tipo="AU"),
        required=False,
        default=_lista_vuota,
    )

    def to_representation(self, instance):
        return {
            "id": str(instance.id),
            "caratteristica": instance.caratteristica_id,
            "caratteristica_nome": instance.caratteristica.nome,
            "valore": instance.valore,
            "vale_tessiture": instance.vale_tessiture,
            "vale_infusioni": instance.vale_infusioni,
            "vale_cerimoniali": instance.vale_cerimoniali,
            "aure": [
                {"id": aura.id, "nome": aura.nome, "sigla": aura.sigla}
                for aura in instance.aure.all()
            ],
        }


class AbilitaConferitaEditorSerializer(serializers.Serializer):
    abilita = IdOrObjectRelatedField(queryset=Abilita.objects.all())

    def to_representation(self, instance):
        return {
            "id": str(instance.id),
            "abilita": instance.abilita_id,
            "abilita_nome": instance.abilita.nome,
        }


def _pop_effetti_contestuali(validated_data, *, con_abilita=False):
    bonus = validated_data.pop("bonus_caratteristica_contestuali", None)
    conferite = validated_data.pop("abilita_conferite", None) if con_abilita else None
    return bonus, conferite


def _apply_effetti_contestuali(instance, bonus, conferite, fk_name):
    from django.core.exceptions import ValidationError as DjangoValidationError
    from personaggi.bonus_contesto import sync_abilita_conferite, sync_bonus_contestuali

    try:
        sync_bonus_contestuali(instance, bonus, fk_name)
        if fk_name != "abilita":
            sync_abilita_conferite(instance, conferite, fk_name)
    except DjangoValidationError as exc:
        messages = getattr(exc, "messages", None) or [str(exc)]
        raise serializers.ValidationError({"bonus_caratteristica_contestuali": messages})


# --- SERIALIZZATORI COMPLETI PER MASTER ---

class InfusioneFullEditorSerializer(serializers.ModelSerializer, TecnicaBaseMasterMixin):
    componenti = InfusioneCaratteristicaSerializer(many=True, required=False)
    statistiche_base = InfusioneStatisticaBaseSerializer(many=True, required=False, source='infusionestatisticabase_set')
    modificatori = InfusioneStatisticaSerializer(many=True, required=False, source='infusionestatistica_set')
    costi_attivazione = InfusioneCostoAttivazioneSerializer(many=True, required=False)
    sezioni_condizionali = InfusioneSezioneCondizionaleSerializer(many=True, required=False)
    bonus_caratteristica_contestuali = BonusCaratteristicaContestualeEditorSerializer(many=True, required=False)
    abilita_conferite = AbilitaConferitaEditorSerializer(many=True, required=False)
    livello = serializers.IntegerField(read_only=True)

    class Meta:
        model = Infusione
        fields = '__all__'
        
    def to_representation(self, instance):
        rep = super().to_representation(instance)
        # Espande l'aura per permettere al frontend di vedere l'icona
        if instance.aura_richiesta:
            rep['aura_richiesta'] = PunteggioSmallSerializer(instance.aura_richiesta).data
        if instance.aura_infusione:
            rep['aura_infusione'] = PunteggioSmallSerializer(instance.aura_infusione).data
        rep['sezioni_condizionali'] = InfusioneSezioneCondizionaleSerializer(
            instance.sezioni_condizionali.order_by('ordine', 'created_at'), many=True
        ).data
        rep.update(_qr_fields_for_avista(instance))
        return rep

    @transaction.atomic
    def create(self, validated_data):
        comp = validated_data.pop('componenti', [])
        s_base = validated_data.pop('infusionestatisticabase_set', [])
        mods = validated_data.pop('infusionestatistica_set', [])
        costi = validated_data.pop('costi_attivazione', [])
        sezioni = validated_data.pop('sezioni_condizionali', [])
        bonus, conferite = _pop_effetti_contestuali(validated_data, con_abilita=True)
        instance = Infusione.objects.create(**validated_data)
        self.handle_nested_data(instance, comp, s_base, mods, costi)
        self._sync_sezioni(instance, sezioni)
        _apply_effetti_contestuali(instance, bonus, conferite, "infusione")
        return instance
    
    @transaction.atomic
    def update(self, instance, validated_data):
        comp = validated_data.pop('componenti', None)
        s_base = validated_data.pop('infusionestatisticabase_set', None)
        mods = validated_data.pop('infusionestatistica_set', None)
        costi = validated_data.pop('costi_attivazione', None)
        sezioni = validated_data.pop('sezioni_condizionali', None)
        bonus, conferite = _pop_effetti_contestuali(validated_data, con_abilita=True)
        
        instance = super().update(instance, validated_data)
        self.handle_nested_data(instance, comp, s_base, mods, costi)
        self._sync_sezioni(instance, sezioni)
        _apply_effetti_contestuali(instance, bonus, conferite, "infusione")
        return instance

    def _sync_sezioni(self, instance, sezioni):
        from .sezioni_condizionali import sync_sezioni_nested
        sync_sezioni_nested(
            instance,
            sezioni,
            sezione_model=InfusioneSezioneCondizionale,
            base_model=InfusioneSezioneStatisticaBase,
            mod_model=InfusioneSezioneStatistica,
            parent_fk_name='infusione',
        )

class TessituraFullEditorSerializer(serializers.ModelSerializer, TecnicaBaseMasterMixin):
    componenti = TessituraCaratteristicaSerializer(many=True, required=False)
    statistiche_base = TessituraStatisticaBaseSerializer(many=True, required=False, source='tessiturastatisticabase_set')
    costi_attivazione = TessituraCostoAttivazioneSerializer(many=True, required=False)
    sezioni_condizionali = TessituraSezioneCondizionaleSerializer(many=True, required=False)
    livello = serializers.IntegerField(read_only=True) # Campo calcolato per la lista

    class Meta:
        model = Tessitura
        fields = '__all__'
    
    def to_representation(self, instance):
        rep = super().to_representation(instance)
        # Per la lista nel frontend servono gli oggetti completi, non solo gli ID
        rep['aura_richiesta'] = PunteggioSmallSerializer(instance.aura_richiesta).data if instance.aura_richiesta else None
        rep['elemento_principale'] = PunteggioSmallSerializer(instance.elemento_principale).data if instance.elemento_principale else None
        rep['abilita_temporanea'] = AbilitaSmallForPrereqSerializer(instance.abilita_temporanea).data if instance.abilita_temporanea else None
        rep['sezioni_condizionali'] = TessituraSezioneCondizionaleSerializer(
            instance.sezioni_condizionali.order_by('ordine', 'created_at'), many=True
        ).data
        rep.update(_qr_fields_for_avista(instance))
        return rep

    @transaction.atomic
    def create(self, validated_data):
        comp = validated_data.pop('componenti', [])
        s_base = validated_data.pop('tessiturastatisticabase_set', [])
        costi = validated_data.pop('costi_attivazione', [])
        sezioni = validated_data.pop('sezioni_condizionali', [])
        instance = Tessitura.objects.create(**validated_data)
        self.handle_nested_data(instance, comp, s_base, None, costi)
        self._sync_sezioni(instance, sezioni)
        return instance
    
    @transaction.atomic
    def update(self, instance, validated_data):
        comp = validated_data.pop('componenti', None)
        s_base = validated_data.pop('tessiturastatisticabase_set', None)
        costi = validated_data.pop('costi_attivazione', None)
        sezioni = validated_data.pop('sezioni_condizionali', None)

        instance = super().update(instance, validated_data)
        self.handle_nested_data(instance, comp, s_base, None, costi)
        self._sync_sezioni(instance, sezioni)
        return instance

    def _sync_sezioni(self, instance, sezioni):
        from .sezioni_condizionali import sync_sezioni_nested, tessitura_sezione_extra_from_raw
        sync_sezioni_nested(
            instance,
            sezioni,
            sezione_model=TessituraSezioneCondizionale,
            base_model=TessituraSezioneStatisticaBase,
            mod_model=None,
            parent_fk_name='tessitura',
            extra_from_raw=tessitura_sezione_extra_from_raw,
        )

class CerimonialeFullEditorSerializer(serializers.ModelSerializer, TecnicaBaseMasterMixin):
    componenti = CerimonialeCaratteristicaSerializer(many=True, required=False)

    class Meta:
        model = Cerimoniale
        fields = '__all__'
        
    def to_representation(self, instance):
        rep = super().to_representation(instance)
        rep['aura_richiesta'] = PunteggioSmallSerializer(instance.aura_richiesta).data if instance.aura_richiesta else None
        rep['totale_mattoni_minimi'] = instance.totale_mattoni_minimi()
        rep['livello_suggerito'] = instance.livello_suggerito
        rep.update(_qr_fields_for_avista(instance))
        return rep

    @transaction.atomic
    def create(self, validated_data):
        comp = validated_data.pop('componenti', [])
        instance = Cerimoniale.objects.create(**validated_data)
        self.handle_nested_data(instance, comp, None)
        return instance
    
    @transaction.atomic
    def update(self, instance, validated_data):
        comp = validated_data.pop('componenti', None)
        instance = super().update(instance, validated_data)
        self.handle_nested_data(instance, comp, None)
        return instance

# -----------------------------------------------------------------------------
# SERIALIZER PER PROPOSTA TECNICA (CREAZIONE/MODIFICA)
# -----------------------------------------------------------------------------

class PropostaTecnicaCaratteristicaSerializer(serializers.ModelSerializer):
    caratteristica = PunteggioSmallSerializer(read_only=True)
    caratteristica_id = serializers.PrimaryKeyRelatedField(
        queryset=Punteggio.objects.filter(tipo='CA'), source='caratteristica', write_only=True
    )

    class Meta:
        model = PropostaTecnicaCaratteristica
        fields = ('id', 'caratteristica', 'caratteristica_id', 'valore')


class PropostaTecnicaNotaSerializer(serializers.ModelSerializer):
    class Meta:
        model = PropostaTecnicaNota
        fields = ("id", "testo", "origine", "creata_il")
        read_only_fields = fields


class PropostaTecnicaSerializer(serializers.ModelSerializer):
    # Output: lista dettagliata delle caratteristiche
    componenti = PropostaTecnicaCaratteristicaSerializer(many=True, read_only=True)

    # Input: lista di dizionari {id: <id_caratt>, valore: <int>}
    componenti_data = serializers.ListField(
        child=serializers.DictField(), write_only=True, required=False
    )

    aura_details = PunteggioSmallSerializer(source='aura', read_only=True)
    aura = serializers.PrimaryKeyRelatedField(queryset=Punteggio.objects.filter(tipo='AU'))
    aura_infusione = serializers.PrimaryKeyRelatedField(queryset=Punteggio.objects.filter(tipo='AU'), required=False, allow_null=True)
    personaggio_nome = serializers.CharField(source='personaggio.nome', read_only=True)
    autore_nome = serializers.CharField(source='staff_creatore.username', read_only=True)
    giocatore_nome = serializers.SerializerMethodField()
    note_log = PropostaTecnicaNotaSerializer(many=True, read_only=True)
    ha_bozza_staff = serializers.SerializerMethodField()

    class Meta:
        model = PropostaTecnica
        fields = (
            'id', 'tipo', 'stato', 'nome', 'descrizione',
            'aura', 'aura_details', 'aura_infusione',
            'componenti', 'componenti_data',
            'livello', 'livello_proposto', 'livello_suggerito',
            'mattoni_generici', 'totale_mattoni_minimi',
            'costo_invio_pagato', 'note_staff', 'note_log', 'data_creazione', 'data_invio',
            'slot_corpo_permessi', 'tipo_risultato_atteso', 
            'prerequisiti', 'svolgimento', 'effetto', 'spiegazione_teorie', 'permetti_vendita',
            'bozza_staff', 'bozza_staff_at', 'ha_bozza_staff',
            'personaggio_nome', 'giocatore_nome', 'autore_nome',
        )
        read_only_fields = (
            'stato', 'costo_invio_pagato', 'note_staff', 'note_log', 'data_creazione', 'data_invio',
            'livello', 'livello_suggerito', 'totale_mattoni_minimi',
            'bozza_staff', 'bozza_staff_at', 'ha_bozza_staff',
        )
        extra_kwargs = {
            'tipo_risultato_atteso': {'required': False, 'allow_null': True}
        }

    def get_ha_bozza_staff(self, obj):
        return obj.bozza_staff is not None

    def _bozza_visibile_allo_staff(self):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        return bool(getattr(user, 'is_staff', False) or getattr(user, 'is_superuser', False))

    def get_giocatore_nome(self, obj):
        user = getattr(getattr(obj, 'personaggio', None), 'proprietario', None)
        if not user:
            return ''
        full = f"{user.first_name or ''} {user.last_name or ''}".strip()
        return full or user.username or ''

    def to_representation(self, instance):
        from .models import (
            aura_fonte_mattoni_per_proposta,
            nomi_mattone_per_caratteristica,
            schede_mattone_per_caratteristica,
        )

        rep = super().to_representation(instance)
        rep['totale_mattoni_minimi'] = instance.totale_mattoni_minimi()
        rep['livello_suggerito'] = instance.livello_suggerito
        componenti = rep.get('componenti') or []
        char_ids = []
        for row in componenti:
            caratteristica = row.get('caratteristica') if isinstance(row, dict) else None
            if isinstance(caratteristica, dict) and caratteristica.get('id'):
                char_ids.append(caratteristica['id'])
        # Cerimoniali non hanno una palette dedicata: la scheda usa l'aura della proposta.
        aura_mattoni = aura_fonte_mattoni_per_proposta(instance) or instance.aura
        nomi = nomi_mattone_per_caratteristica(aura_mattoni, char_ids)
        schede = schede_mattone_per_caratteristica(aura_mattoni, char_ids)
        note = rep.get('note_log') or []
        rep['note_log'] = sorted(note, key=lambda row: (row.get('creata_il') or '', str(row.get('id') or '')))
        for row in componenti:
            caratteristica = row.get('caratteristica') if isinstance(row, dict) else None
            cid = caratteristica.get('id') if isinstance(caratteristica, dict) else None
            if cid and cid in nomi:
                row['mattone_nome'] = nomi[cid]
            if cid and cid in schede:
                row['mattone'] = schede[cid]
        if not self._bozza_visibile_allo_staff():
            rep.pop('bozza_staff', None)
            rep.pop('bozza_staff_at', None)
            rep.pop('ha_bozza_staff', None)
        return rep

    def create(self, validated_data):
        comp_data = validated_data.pop('componenti_data', [])
        personaggio = self.context['personaggio']

        proposta = PropostaTecnica.objects.create(personaggio=personaggio, **validated_data)

        for item in comp_data:
            c_id = item.get('caratteristica_id')
            val = item.get('valore', 1)
            if c_id:
                PropostaTecnicaCaratteristica.objects.create(
                    proposta=proposta,
                    caratteristica_id=c_id,
                    valore=val
                )
        return proposta

    def update(self, instance, validated_data):
        if instance.stato not in STATI_PROPOSTA_MODIFICABILI:
            raise serializers.ValidationError("Non puoi modificare una proposta già inviata.")

        # I rifiuti storici salvati come RIFIUTATA tornano bozza al primo salvataggio.
        era_rifiutata = instance.stato == STATO_PROPOSTA_RIFIUTATA
        comp_data = validated_data.pop('componenti_data', None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if era_rifiutata:
            instance.stato = STATO_PROPOSTA_BOZZA
        instance.save()

        if comp_data is not None:
            # Ricrea i componenti
            instance.componenti.all().delete()
            for item in comp_data:
                c_id = item.get('caratteristica_id')
                val = item.get('valore', 1)
                if c_id:
                    PropostaTecnicaCaratteristica.objects.create(
                        proposta=instance,
                        caratteristica_id=c_id,
                        valore=val
                    )
        return instance


# -----------------------------------------------------------------------------
# SERIALIZER PER NEGOZIO E CRAFTING
# -----------------------------------------------------------------------------

class OggettoBaseSerializer(serializers.ModelSerializer):
    """
    Serializer per il listino del negozio (oggetti 'template' non ancora istanziati)
    """
   
    classe_oggetto_nome = serializers.CharField(source='classe_oggetto.nome', read_only=True, default="")
    stats_text = serializers.SerializerMethodField()
    attacco_formattato = serializers.SerializerMethodField()
    statistiche_base = OggettoBaseStatisticaBaseSerializer(
        many=True, read_only=True, source='oggettobasestatisticabase_set'
    )

    class Meta:
        model = OggettoBase
        fields = '__all__'  # Tutti i campi del modello OggettoBase)

    def get_attacco_formattato(self, obj):
        """Formatta l'attacco_base usando le statistiche_base dell'OggettoBase"""
        if not obj.attacco_base:
            return None

        from .models import FORMULA_SCOPE_ATTACK

        personaggio = self.context.get('personaggio')
        statistiche_base = obj.oggettobasestatisticabase_set.select_related('statistica').all()
        context = {
            'formula_kind': FORMULA_SCOPE_ATTACK,
            'attack_formula_template': obj.attacco_base,
            'classe_oggetto': obj.classe_oggetto.nome if obj.classe_oggetto else '',
            'formula_builder_selezioni': getattr(obj, 'formula_builder_selezioni', None) or {},
        }

        if personaggio:
            return formatta_testo_generico(
                None,
                formula=obj.attacco_base,
                statistiche_base=statistiche_base,
                personaggio=personaggio,
                context=context,
                solo_formula=True,
            ).replace("<strong>Formula:</strong>", "").strip()

        return formatta_testo_generico(
            None,
            formula=obj.attacco_base,
            statistiche_base=statistiche_base,
            context=context,
            solo_formula=True,
        ).replace("<strong>Formula:</strong>", "").strip()

    def get_stats_text(self, obj):
        parts = []
        for s in obj.oggettobasestatisticabase_set.select_related('statistica').all():
            parts.append(f"{s.statistica.nome}: {s.valore_base}")
        for m in obj.oggettobasemodificatore_set.select_related('statistica').all():
            sign = "+" if m.valore > 0 else ""
            parts.append(f"{m.statistica.nome} {sign}{m.valore}")
        return ", ".join(parts)


# -----------------------------------------------------------------------------
# SERIALIZER UTILITY (MESSAGGI, RICERCA, TRANSAZIONI)
# -----------------------------------------------------------------------------

class ManifestoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Manifesto
        fields = (
            "id",
            "nome",
            "testo",
            "requisiti_lettura",
            "testo_condizionato",
            "condizioni_testo",
            "non_salvabile",
            "audio_file",
            "video_file",
            "immagine_file",
        )


class ManifestoStaffSerializer(serializers.ModelSerializer):
    """CRUD staff manifesti (HTML, requisiti, audio/video/immagine opzionali)."""

    has_qrcode = serializers.BooleanField(read_only=True)
    qrcode_id = serializers.CharField(read_only=True, allow_null=True)
    minigioco_usa_default = serializers.BooleanField(read_only=True, default=False)
    audio_url = serializers.SerializerMethodField()
    video_url = serializers.SerializerMethodField()
    immagine_url = serializers.SerializerMethodField()
    clear_audio_file = serializers.BooleanField(required=False, write_only=True, default=False)
    clear_video_file = serializers.BooleanField(required=False, write_only=True, default=False)
    clear_immagine_file = serializers.BooleanField(required=False, write_only=True, default=False)

    def _media_url(self, field_file):
        if not field_file:
            return None
        req = self.context.get("request")
        try:
            return req.build_absolute_uri(field_file.url) if req else field_file.url
        except Exception:
            return None

    def get_audio_url(self, obj):
        return self._media_url(getattr(obj, "audio_file", None))

    def get_video_url(self, obj):
        return self._media_url(getattr(obj, "video_file", None))

    def get_immagine_url(self, obj):
        return self._media_url(getattr(obj, "immagine_file", None))

    def _truthy_clear(self, value):
        if isinstance(value, bool):
            return value
        return str(value or "").lower() in ("1", "true", "yes", "on")

    def create(self, validated_data):
        validated_data.pop("clear_audio_file", None)
        validated_data.pop("clear_video_file", None)
        validated_data.pop("clear_immagine_file", None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        clear_audio = self._truthy_clear(validated_data.pop("clear_audio_file", False))
        clear_video = self._truthy_clear(validated_data.pop("clear_video_file", False))
        clear_immagine = self._truthy_clear(validated_data.pop("clear_immagine_file", False))
        if clear_audio and "audio_file" not in validated_data:
            validated_data["audio_file"] = None
        if clear_video and "video_file" not in validated_data:
            validated_data["video_file"] = None
        if clear_immagine and "immagine_file" not in validated_data:
            validated_data["immagine_file"] = None
        return super().update(instance, validated_data)

    class Meta:
        model = Manifesto
        fields = (
            "id",
            "nome",
            "testo",
            "requisiti_lettura",
            "testo_condizionato",
            "condizioni_testo",
            "non_salvabile",
            "audio_file",
            "video_file",
            "immagine_file",
            "audio_url",
            "video_url",
            "immagine_url",
            "clear_audio_file",
            "clear_video_file",
            "clear_immagine_file",
            "has_qrcode",
            "qrcode_id",
            "minigioco_usa_default",
        )
        extra_kwargs = {
            "audio_file": {"required": False, "allow_null": True},
            "video_file": {"required": False, "allow_null": True},
            "immagine_file": {"required": False, "allow_null": True},
        }


class NodoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Nodo
        fields = (
            "id",
            "nome",
            "testo",
            "tipo_nodo",
        )


class NodoRewardConfigStaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = NodoRewardConfig
        fields = (
            "id",
            "nome",
            "attiva",
            "prob_minore_to_maggiore",
            "prob_maggiore_to_minore",
            "cooldown_minuti_min",
            "cooldown_minuti_max",
        )


class NodoStaffSerializer(serializers.ModelSerializer):
    foto_posizione_url = serializers.SerializerMethodField()
    has_qrcode = serializers.BooleanField(read_only=True)
    qrcode_id = serializers.CharField(read_only=True, allow_null=True)
    minigioco_usa_default = serializers.BooleanField(read_only=True, default=False)
    reward_config_nome = serializers.CharField(source="reward_config.nome", read_only=True)

    def get_foto_posizione_url(self, obj):
        if not obj.foto_posizione:
            return None
        req = self.context.get("request")
        try:
            return req.build_absolute_uri(obj.foto_posizione.url) if req else obj.foto_posizione.url
        except Exception:
            return None

    class Meta:
        model = Nodo
        fields = (
            "id",
            "nome",
            "testo",
            "tipo_nodo",
            "disponibile_dal",
            "ultima_scansione_at",
            "foto_posizione",
            "foto_posizione_url",
            "campagna",
            "reward_config",
            "reward_config_nome",
            "has_qrcode",
            "qrcode_id",
            "minigioco_usa_default",
        )
        read_only_fields = ("campagna",)


class InnescoTimerStaffSerializer(serializers.ModelSerializer):
    """Lettura include ID target; scrittura liste gestita nel ViewSet (`target_ere_ids` nel body)."""

    target_ere_ids = serializers.SerializerMethodField()
    target_regioni_ids = serializers.SerializerMethodField()
    target_korps_ids = serializers.SerializerMethodField()
    target_evento_id = serializers.SerializerMethodField()
    target_personaggi = serializers.SerializerMethodField()
    campagna = serializers.PrimaryKeyRelatedField(read_only=True)
    gruppo_id = serializers.UUIDField(read_only=True)
    ordine_istanza = serializers.IntegerField(read_only=True)
    has_qrcode = serializers.SerializerMethodField()
    qrcode_id = serializers.SerializerMethodField()
    minigioco_usa_default = serializers.SerializerMethodField()
    cariche_residue_oggi = serializers.SerializerMethodField()

    class Meta:
        model = InnescoTimer
        fields = (
            "id",
            "nome",
            "testo",
            "modalita_target",
            "durata_secondi",
            "max_cariche",
            "cariche_residue_oggi",
            "rigenera_cariche_ogni_secondi",
            "segnale_luminoso",
            "campagna",
            "gruppo_id",
            "etichetta_istanza",
            "ordine_istanza",
            "target_evento_id",
            "target_ere_ids",
            "target_regioni_ids",
            "target_korps_ids",
            "target_personaggi",
            "has_qrcode",
            "qrcode_id",
            "minigioco_usa_default",
        )
        read_only_fields = (
            "campagna",
            "gruppo_id",
            "ordine_istanza",
            "target_evento_id",
            "target_ere_ids",
            "target_regioni_ids",
            "target_korps_ids",
            "target_personaggi",
            "cariche_residue_oggi",
        )

    def get_cariche_residue_oggi(self, obj):
        from personaggi.innesco_timer_ops import cariche_residue_oggi

        return cariche_residue_oggi(obj)

    def get_target_evento_id(self, obj):
        return obj.target_evento_id

    def get_has_qrcode(self, obj):
        annotated = getattr(obj, "has_qrcode", None)
        if annotated is not None:
            return bool(annotated)
        return bool(getattr(obj, "qrcode_id", None))

    def get_qrcode_id(self, obj):
        valore = getattr(obj, "qrcode_id", None)
        return str(valore) if valore else None

    def get_minigioco_usa_default(self, obj):
        return bool(getattr(obj, "minigioco_usa_default", False))

    def get_target_ere_ids(self, obj):
        return list(obj.target_ere.values_list("id", flat=True))

    def get_target_regioni_ids(self, obj):
        return list(obj.target_regioni.values_list("id", flat=True))

    def get_target_korps_ids(self, obj):
        return list(obj.target_korps.values_list("id", flat=True))

    def get_target_personaggi(self, obj):
        righe = []
        for pg in obj.target_personaggi.select_related("proprietario").all():
            user = pg.proprietario
            giocatore = ""
            if user is not None:
                giocatore = (user.get_full_name() or "").strip() or user.username
            righe.append({"id": pg.id, "nome": pg.nome, "giocatore": giocatore})
        return righe


class RandomQrPoolEffectStaffSerializer(serializers.ModelSerializer):
    nodo_nome = serializers.CharField(source="nodo.nome", read_only=True, allow_null=True)
    serie_nome = serializers.CharField(source="serie.nome", read_only=True, allow_null=True)
    manifesto_nome = serializers.CharField(source="manifesto.nome", read_only=True, allow_null=True)
    oggetto_base_nome = serializers.CharField(
        source="oggetto_base.nome", read_only=True, allow_null=True
    )
    tessitura_nome = serializers.CharField(source="tessitura.nome", read_only=True, allow_null=True)
    infusione_nome = serializers.CharField(source="infusione.nome", read_only=True, allow_null=True)
    cerimoniale_nome = serializers.CharField(
        source="cerimoniale.nome", read_only=True, allow_null=True
    )
    attivata_nome = serializers.CharField(source="attivata.nome", read_only=True, allow_null=True)
    negozio_mercante_nome = serializers.CharField(
        source="negozio_mercante.nome", read_only=True, allow_null=True
    )
    inventario_nome = serializers.CharField(
        source="inventario.nome", read_only=True, allow_null=True
    )

    class Meta:
        model = RandomQrPoolEffect
        fields = (
            "id",
            "pool",
            "tipo",
            "frequenza",
            "ordine",
            "attivo",
            "titolo",
            "testo",
            "nodo",
            "nodo_nome",
            "durata_secondi",
            "serie",
            "serie_nome",
            "manifesto",
            "manifesto_nome",
            "oggetto_base",
            "oggetto_base_nome",
            "tessitura",
            "tessitura_nome",
            "infusione",
            "infusione_nome",
            "cerimoniale",
            "cerimoniale_nome",
            "attivata",
            "attivata_nome",
            "negozio_mercante",
            "negozio_mercante_nome",
            "crediti_importo_min",
            "crediti_importo_max",
            "inventario",
            "inventario_nome",
        )
        read_only_fields = ("id",)

    def validate(self, attrs):
        from decimal import Decimal

        tipo = attrs.get("tipo") or getattr(self.instance, "tipo", None)
        from .models import RandomQrPoolEffect as E

        required = {
            E.TIPO_NODO: ("nodo", "Nodo"),
            E.TIPO_SERIE: ("serie", "Serie"),
            E.TIPO_MANIFESTO: ("manifesto", "Manifesto"),
            E.TIPO_OGGETTO_BASE: ("oggetto_base", "Oggetto base"),
            E.TIPO_DA_INFUSIONE: ("infusione", "Infusione (matrice)"),
            E.TIPO_TESSITURA: ("tessitura", "Tessitura"),
            E.TIPO_INFUSIONE: ("infusione", "Infusione"),
            E.TIPO_CERIMONIALE: ("cerimoniale", "Cerimoniale"),
            E.TIPO_ATTIVATA: ("attivata", "Attivata"),
            E.TIPO_NEGOZIO_MERCANTE: ("negozio_mercante", "Negozio mercante"),
            E.TIPO_INVENTARIO: ("inventario", "Inventario"),
        }
        if tipo in required:
            field, label = required[tipo]
            if field in attrs:
                val = attrs.get(field)
            elif self.instance is not None:
                val = getattr(self.instance, f"{field}_id", None) or getattr(
                    self.instance, field, None
                )
            else:
                val = None
            if not val:
                raise serializers.ValidationError(
                    {field: f"{label} obbligatorio per tipo «{tipo}»."}
                )
        if tipo == E.TIPO_INVENTARIO:
            inv = attrs.get("inventario")
            if inv is None and self.instance is not None:
                inv = getattr(self.instance, "inventario", None)
            inv_id = getattr(inv, "pk", inv)
            from .models import Personaggio

            if inv_id and Personaggio.all_objects.filter(inventario_ptr_id=inv_id).exists():
                raise serializers.ValidationError(
                    {
                        "inventario": (
                            "Usa un inventario contenitore, non lo zaino di un personaggio."
                        )
                    }
                )
        if tipo == E.TIPO_CREDITI:
            lo = attrs.get("crediti_importo_min")
            hi = attrs.get("crediti_importo_max")
            if lo is None and self.instance is not None:
                lo = self.instance.crediti_importo_min
            if hi is None and self.instance is not None:
                hi = self.instance.crediti_importo_max
            if lo is None or hi is None:
                raise serializers.ValidationError(
                    {
                        "crediti_importo_min": "Importo min e max obbligatori per tipo crediti.",
                    }
                )
            if Decimal(hi) < Decimal(lo):
                raise serializers.ValidationError(
                    {"crediti_importo_max": "Deve essere ≥ crediti_importo_min."}
                )
        return attrs


class RandomQrPoolMembershipStaffSerializer(serializers.ModelSerializer):
    qr_code_id = serializers.CharField(source="qr_code.id", read_only=True)
    has_vista = serializers.SerializerMethodField()
    has_negozio_mercante = serializers.SerializerMethodField()
    in_cooldown = serializers.SerializerMethodField()

    class Meta:
        model = RandomQrPoolMembership
        fields = (
            "id",
            "pool",
            "qr_code",
            "qr_code_id",
            "has_vista",
            "has_negozio_mercante",
            "disponibile_dal",
            "ultima_scansione_at",
            "in_cooldown",
            "created_at",
        )
        read_only_fields = ("id", "created_at", "disponibile_dal", "ultima_scansione_at")

    def get_has_vista(self, obj):
        return bool(getattr(obj.qr_code, "vista_id", None))

    def get_has_negozio_mercante(self, obj):
        from .negozio_mercante_avista import negozio_da_vista_pk
        from .negozio_mercante_models import NegozioMercante

        qr = obj.qr_code
        if NegozioMercante.objects.filter(qr_code=qr).exists():
            return True
        if qr.vista_id:
            candidato = negozio_da_vista_pk(qr.vista_id)
            if candidato is not None:
                return True
        return False

    def get_in_cooldown(self, obj):
        from django.utils import timezone

        if not obj.disponibile_dal:
            return False
        return obj.disponibile_dal > timezone.now()


class RandomQrPoolStaffSerializer(serializers.ModelSerializer):
    effetti = RandomQrPoolEffectStaffSerializer(many=True, read_only=True)
    memberships = RandomQrPoolMembershipStaffSerializer(many=True, read_only=True)
    qr_count = serializers.SerializerMethodField()
    effetti_count = serializers.SerializerMethodField()
    campagna = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = RandomQrPool
        fields = (
            "id",
            "nome",
            "attivo",
            "campagna",
            "qr_count",
            "effetti_count",
            "effetti",
            "memberships",
            "cooldown_attivo",
            "cooldown_minuti_min",
            "cooldown_minuti_max",
            "minigioco_sezione_attiva",
            "minigioco_attivo",
            "minigioco_tipi_abilitati",
            "minigioco_difficolta",
            "minigioco_pesi_difficolta",
            "minigioco_requisiti_attivazione",
            "minigioco_messaggio_accesso_negato",
            "minigioco_esclusioni",
            "minigioco_regole_difficolta",
            "minigioco_messaggio_pre",
            "minigioco_messaggio_vittoria",
            "minigioco_timer_secondi",
            "minigioco_timer_scadenza_azione",
            "minigioco_usa_biblioteca_se_vuota",
            "minigioco_modalita_sblocco",
            "minigioco_sblocco_secondi",
            "minigioco_pattern",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("campagna", "created_at", "updated_at")

    def validate(self, attrs):
        attivo = attrs.get("cooldown_attivo")
        if attivo is None and self.instance is not None:
            attivo = self.instance.cooldown_attivo
        if attivo:
            cd_min = attrs.get("cooldown_minuti_min")
            if cd_min is None and self.instance is not None:
                cd_min = self.instance.cooldown_minuti_min
            cd_max = attrs.get("cooldown_minuti_max")
            if cd_max is None and self.instance is not None:
                cd_max = self.instance.cooldown_minuti_max
            cd_min = int(cd_min or 0)
            cd_max = int(cd_max or 0)
            if cd_min < 1:
                raise serializers.ValidationError(
                    {"cooldown_minuti_min": "Con cooldown attivo il minimo deve essere almeno 1."}
                )
            if cd_max < cd_min:
                raise serializers.ValidationError(
                    {"cooldown_minuti_max": "Deve essere >= cooldown minimo."}
                )
        return attrs

    def get_qr_count(self, obj):
        return obj.memberships.count()

    def get_effetti_count(self, obj):
        return obj.effetti.count()


class MinigiocoPatternEntryStaffSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(required=False)

    class Meta:
        model = MinigiocoPatternEntry
        fields = (
            "id",
            "pattern",
            "tipo",
            "peso",
            "difficolta",
            "ordine",
            "attivo",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("created_at", "updated_at")
        extra_kwargs = {"pattern": {"required": False}}

    def validate_peso(self, value):
        if value is None or int(value) < 1:
            raise serializers.ValidationError("peso deve essere ≥ 1.")
        return int(value)

    def validate_difficolta(self, value):
        try:
            d = int(value)
        except (TypeError, ValueError):
            raise serializers.ValidationError("difficolta non valida.")
        if d < 1 or d > 4:
            raise serializers.ValidationError("difficolta deve essere 1–4.")
        return d

    def validate_tipo(self, value):
        if value not in dict(MinigiocoQrConfig.TIPO_CHOICES):
            raise serializers.ValidationError("tipo minigioco non valido.")
        return value


class MinigiocoPatternStaffSerializer(serializers.ModelSerializer):
    entries = MinigiocoPatternEntryStaffSerializer(many=True, required=False)
    campagna = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = MinigiocoPattern
        fields = (
            "id",
            "nome",
            "descrizione",
            "attivo",
            "campagna",
            "entries",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("campagna", "created_at", "updated_at")

    def create(self, validated_data):
        entries_data = validated_data.pop("entries", [])
        pattern = MinigiocoPattern.objects.create(**validated_data)
        for idx, row in enumerate(entries_data):
            payload = {
                "tipo": row["tipo"],
                "peso": row.get("peso", 1),
                "difficolta": row.get("difficolta", 3),
                "ordine": row.get("ordine", idx),
                "attivo": row.get("attivo", True),
            }
            MinigiocoPatternEntry.objects.create(pattern=pattern, **payload)
        return pattern

    def update(self, instance, validated_data):
        entries_data = validated_data.pop("entries", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if entries_data is not None:
            keep_ids = []
            for idx, row in enumerate(entries_data):
                entry_id = row.get("id")
                payload = {
                    "tipo": row["tipo"],
                    "peso": row.get("peso", 1),
                    "difficolta": row.get("difficolta", 3),
                    "ordine": row.get("ordine", idx),
                    "attivo": row.get("attivo", True),
                }
                if entry_id:
                    entry = instance.entries.filter(pk=entry_id).first()
                    if entry:
                        for k, v in payload.items():
                            setattr(entry, k, v)
                        entry.save()
                        keep_ids.append(entry.pk)
                        continue
                entry = MinigiocoPatternEntry.objects.create(pattern=instance, **payload)
                keep_ids.append(entry.pk)
            instance.entries.exclude(pk__in=keep_ids).delete()
        return instance


class MinigiocoSezioneDefaultStaffSerializer(serializers.ModelSerializer):
    campagna = serializers.PrimaryKeyRelatedField(read_only=True)
    pattern_nome = serializers.SerializerMethodField()

    class Meta:
        model = MinigiocoSezioneDefault
        fields = (
            "id",
            "page_key",
            "campagna",
            "pattern",
            "pattern_nome",
            "apply_to_new",
            "sezione_attiva",
            "attivo",
            "tipi_abilitati",
            "difficolta",
            "requisiti_attivazione",
            "messaggio_accesso_negato",
            "esclusioni_minigioco",
            "regole_difficolta",
            "messaggio_pre",
            "messaggio_vittoria",
            "timer_secondi",
            "timer_scadenza_azione",
            "usa_biblioteca_se_vuota",
            "modalita_sblocco",
            "sblocco_secondi",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("campagna", "created_at", "updated_at")

    def get_pattern_nome(self, obj):
        return obj.pattern.nome if obj.pattern_id else None

    def validate_page_key(self, value):
        if value not in dict(MinigiocoSezioneDefault.PAGE_KEY_CHOICES):
            raise serializers.ValidationError("page_key non valida.")
        return value

    def validate_difficolta(self, value):
        try:
            d = int(value)
        except (TypeError, ValueError):
            raise serializers.ValidationError("difficolta non valida.")
        if d < 1 or d > 4:
            raise serializers.ValidationError("difficolta deve essere 1–4.")
        return d


class SerieImmagineStaffSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = SerieImmagine
        fields = ("id", "nome_file_originale", "url", "created_at", "updated_at")
        read_only_fields = fields

    def get_url(self, obj):
        if not getattr(obj, "immagine", None):
            return None
        req = self.context.get("request")
        try:
            return req.build_absolute_uri(obj.immagine.url) if req else obj.immagine.url
        except Exception:
            return None


class SerieCollezioneStaffSerializer(serializers.ModelSerializer):
    pezzi_assegnati = serializers.SerializerMethodField()
    pezzi_rimanenti = serializers.SerializerMethodField()
    immagini = SerieImmagineStaffSerializer(many=True, read_only=True)
    immagini_count = serializers.SerializerMethodField()
    campagna = serializers.PrimaryKeyRelatedField(read_only=True)
    eventi = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=SerieCollezione._meta.get_field("eventi").related_model.objects.all(),
        required=False,
    )
    eventi_dettaglio = serializers.SerializerMethodField()

    class Meta:
        model = SerieCollezione
        fields = (
            "id",
            "nome",
            "totale",
            "descrizione",
            "ammetti_duplicati",
            "eventi",
            "eventi_dettaglio",
            "campagna",
            "pezzi_assegnati",
            "pezzi_rimanenti",
            "immagini",
            "immagini_count",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "campagna",
            "created_at",
            "updated_at",
            "pezzi_assegnati",
            "pezzi_rimanenti",
            "immagini",
            "immagini_count",
            "eventi_dettaglio",
        )

    def get_pezzi_assegnati(self, obj):
        annotated = getattr(obj, "_pezzi_assegnati", None)
        if annotated is not None:
            return int(annotated)
        return obj.assegnazioni.count()

    def get_pezzi_rimanenti(self, obj):
        if getattr(obj, "ammetti_duplicati", False):
            return None
        return max(0, int(obj.totale or 0) - self.get_pezzi_assegnati(obj))

    def get_immagini_count(self, obj):
        annotated = getattr(obj, "_immagini_count", None)
        if annotated is not None:
            return int(annotated)
        return obj.immagini.count()

    def get_eventi_dettaglio(self, obj):
        out = []
        for ev in obj.eventi.all():
            out.append(
                {
                    "id": ev.pk,
                    "titolo": ev.titolo,
                    "ended_at": ev.ended_at.isoformat() if ev.ended_at else None,
                    "chiuso": bool(ev.ended_at),
                }
            )
        return out


class TrappolaStaffSerializer(serializers.ModelSerializer):
    has_qrcode = serializers.SerializerMethodField()
    qrcode_id = serializers.SerializerMethodField()

    class Meta:
        model = Trappola
        fields = ("id", "nome", "testo", "durata_secondi", "has_qrcode", "qrcode_id")
        read_only_fields = ("id",)

    def get_has_qrcode(self, obj):
        return bool(obj.qr_code_id)

    def get_qrcode_id(self, obj):
        return str(obj.qr_code_id) if obj.qr_code_id else None


class QrCreditoDepositoStaffSerializer(serializers.ModelSerializer):
    has_qrcode = serializers.SerializerMethodField()
    qrcode_id = serializers.SerializerMethodField()
    usi_max = serializers.SerializerMethodField()
    usi_consumati = serializers.SerializerMethodField()

    class Meta:
        model = QrCreditoDeposito
        fields = (
            "id",
            "nome",
            "testo",
            "importo_min",
            "importo_max",
            "has_qrcode",
            "qrcode_id",
            "usi_max",
            "usi_consumati",
        )
        read_only_fields = ("id",)

    def get_has_qrcode(self, obj):
        return bool(obj.qr_code_id)

    def get_qrcode_id(self, obj):
        return str(obj.qr_code_id) if obj.qr_code_id else None

    def get_usi_max(self, obj):
        return obj.qr_code.usi_max if obj.qr_code_id else None

    def get_usi_consumati(self, obj):
        return obj.qr_code.usi_consumati if obj.qr_code_id else 0

    def validate(self, attrs):
        from decimal import Decimal

        lo = attrs.get("importo_min", getattr(self.instance, "importo_min", None))
        hi = attrs.get("importo_max", getattr(self.instance, "importo_max", None))
        if lo is not None and hi is not None and Decimal(hi) < Decimal(lo):
            raise serializers.ValidationError({"importo_max": "Deve essere ≥ importo_min."})
        return attrs


class SerieQrStaffSerializer(serializers.ModelSerializer):
    has_qrcode = serializers.SerializerMethodField()
    qrcode_id = serializers.SerializerMethodField()
    serie_nome = serializers.CharField(source="serie.nome", read_only=True, allow_null=True)

    class Meta:
        model = SerieQr
        fields = ("id", "nome", "testo", "serie", "serie_nome", "has_qrcode", "qrcode_id")
        read_only_fields = ("id",)

    def get_has_qrcode(self, obj):
        return bool(obj.qr_code_id)

    def get_qrcode_id(self, obj):
        return str(obj.qr_code_id) if obj.qr_code_id else None


class A_vistaSerializer(serializers.ModelSerializer):
    class Meta:
        model = A_vista
        fields = ('id', 'nome', 'testo')


class InventarioSerializer(serializers.ModelSerializer):
    oggetti = OggettoSerializer(source='get_oggetti', many=True, read_only=True)
    personaggio_id = serializers.SerializerMethodField()
    is_personaggio = serializers.SerializerMethodField()
    oggetti_count = serializers.SerializerMethodField()

    class Meta:
        model = Inventario
        fields = (
            'id',
            'nome',
            'testo',
            'crediti_deposito_contenuti',
            'oggetti',
            'oggetti_count',
            'personaggio_id',
            'is_personaggio',
        )
    
    def get_personaggio_id(self, obj):
        # Se l'inventario è un Personaggio, restituisci il suo ID
        if hasattr(obj, 'proprietario'):
            return obj.id
        # Altrimenti, cerca se c'è un personaggio con questo inventario
        try:
            from .models import Personaggio
            personaggio = Personaggio.objects.filter(inventario_ptr_id=obj.id).first()
            return personaggio.id if personaggio else None
        except:
            return None
    
    def get_is_personaggio(self, obj):
        return hasattr(obj, 'proprietario')
    
    def get_oggetti_count(self, obj):
        return obj.get_oggetti().count()

class InventarioStaffSerializer(serializers.ModelSerializer):
    """Serializer per gestione inventari nello staff (CRUD completo)"""
    oggetti_count = serializers.SerializerMethodField()
    consumabili_count = serializers.SerializerMethodField()
    is_personaggio = serializers.SerializerMethodField()
    has_qrcode = serializers.BooleanField(read_only=True)
    qrcode_id = serializers.CharField(read_only=True, allow_null=True)

    class Meta:
        model = Inventario
        fields = (
            'id',
            'nome',
            'testo',
            'crediti_deposito_contenuti',
            'oggetti_count',
            'consumabili_count',
            'is_personaggio',
            'has_qrcode',
            'qrcode_id',
        )
    
    def get_oggetti_count(self, obj):
        return obj.get_oggetti().count()

    def get_consumabili_count(self, obj):
        return obj.consumabili_contenuti.count()
    
    def get_is_personaggio(self, obj):
        return hasattr(obj, 'proprietario')


class ConsumabileInInventarioStaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsumabileInInventario
        fields = (
            "id",
            "inventario",
            "tessitura",
            "nome",
            "descrizione",
            "formula",
            "utilizzi_rimanenti",
            "data_scadenza",
        )
        read_only_fields = ("id",)


class PersonaggioLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = PersonaggioLog
        fields = ('data', 'testo_log')


class CreditoMovimentoSerializer(serializers.ModelSerializer):
    class Meta:
        model = CreditoMovimento
        fields = ('importo', 'descrizione', 'data', 'conto')
        read_only_fields = fields


class PropostaTransazioneSerializer(serializers.ModelSerializer):
    autore_nome = serializers.CharField(source='autore.nome', read_only=True)
    oggetti_da_dare = serializers.SerializerMethodField()
    oggetti_da_ricevere = serializers.SerializerMethodField()
    consumabili_da_dare = serializers.SerializerMethodField()
    consumabili_da_ricevere = serializers.SerializerMethodField()
    
    class Meta:
        model = PropostaTransazione
        fields = (
            'id', 'autore', 'autore_nome', 'crediti_da_dare', 'crediti_da_ricevere',
            'conto_crediti',
            'crediti_corrente_da_dare', 'crediti_deposito_da_dare',
            'crediti_corrente_da_ricevere', 'crediti_deposito_da_ricevere',
            'oggetti_da_dare', 'oggetti_da_ricevere',
            'consumabili_da_dare', 'consumabili_da_ricevere',
            'messaggio', 
            'data_creazione', 'is_attiva'
        )
        read_only_fields = (
            'id', 'data_creazione', 'is_attiva',
            'oggetti_da_dare', 'oggetti_da_ricevere',
            'consumabili_da_dare', 'consumabili_da_ricevere',
        )
    
    def get_oggetti_da_dare(self, obj):
        return [{'id': oggetto.id, 'nome': oggetto.nome} for oggetto in obj.oggetti_da_dare.all()]
    
    def get_oggetti_da_ricevere(self, obj):
        return [{'id': oggetto.id, 'nome': oggetto.nome} for oggetto in obj.oggetti_da_ricevere.all()]

    def get_consumabili_da_dare(self, obj):
        return [
            {'id': c.id, 'nome': c.nome, 'utilizzi_rimanenti': c.utilizzi_rimanenti}
            for c in obj.consumabili_da_dare.all()
        ]

    def get_consumabili_da_ricevere(self, obj):
        return [
            {'id': c.id, 'nome': c.nome, 'utilizzi_rimanenti': c.utilizzi_rimanenti}
            for c in obj.consumabili_da_ricevere.all()
        ]

class TransazioneSospesaSerializer(serializers.ModelSerializer):
    oggetto = serializers.StringRelatedField(read_only=True)
    mittente = serializers.StringRelatedField(read_only=True)
    richiedente = serializers.StringRelatedField(read_only=True)
    iniziatore_nome = serializers.CharField(source='iniziatore.nome', read_only=True)
    destinatario_nome = serializers.CharField(source='destinatario.nome', read_only=True)
    ultima_proposta_iniziatore = PropostaTransazioneSerializer(read_only=True)
    ultima_proposta_destinatario = PropostaTransazioneSerializer(read_only=True)
    proposte = PropostaTransazioneSerializer(many=True, read_only=True)

    class Meta:
        model = TransazioneSospesa
        fields = (
            'id', 'oggetto', 'mittente', 'richiedente', 
            'iniziatore', 'iniziatore_nome', 'destinatario', 'destinatario_nome',
            'data_richiesta', 'data_creazione', 'data_ultima_modifica', 'data_chiusura',
            'stato', 'ultima_proposta_iniziatore', 'ultima_proposta_destinatario', 'proposte'
        )


class TipologiaPersonaggioSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipologiaPersonaggio
        fields = ('id', 'nome', 'crediti_iniziali', 'caratteristiche_iniziali', 'giocante')


class TipologiaEffettoStaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipologiaEffetto
        fields = '__all__'


class EffettoCasualeStaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = EffettoCasuale
        fields = '__all__'


class DichiarazioneStaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = Dichiarazione
        fields = '__all__'


class ConsumabilePersonaggioSerializer(serializers.ModelSerializer):
    """
    Serializer per consumabili del personaggio con descrizione e formula formattate.
    Usa get_testo_formattato_consumabile (formatta_testo_generico con statistiche_base, contesto,
    bonus del personaggio, get_testo_rango, formatta_valore_avanzato) come per le tessiture.
    """
    descrizione_formattata = serializers.SerializerMethodField()
    formula_formattata = serializers.SerializerMethodField()

    class Meta:
        model = ConsumabilePersonaggio
        fields = ('id', 'nome', 'descrizione', 'formula', 'descrizione_formattata', 'formula_formattata',
                  'utilizzi_rimanenti', 'data_scadenza', 'data_creazione')

    def _get_formattato_cache(self, obj):
        if getattr(obj, '_consumabile_formattato_cache', None) is None:
            personaggio = self.context.get('personaggio')
            if not personaggio:
                obj._consumabile_formattato_cache = (obj.descrizione or '', obj.formula or '')
            else:
                obj._consumabile_formattato_cache = personaggio.get_testo_formattato_consumabile(obj)
        return obj._consumabile_formattato_cache

    def get_descrizione_formattata(self, obj):
        return self._get_formattato_cache(obj)[0]

    def get_formula_formattata(self, obj):
        return self._get_formattato_cache(obj)[1]


class PersonaggioDetailSerializer(serializers.ModelSerializer):
    proprietario = serializers.StringRelatedField(read_only=True)
    crediti = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    crediti_corrente = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    crediti_deposito = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    economia = serializers.SerializerMethodField()
    punti_caratteristica = serializers.IntegerField(read_only=True)
    punteggi_base = serializers.JSONField(read_only=True)
    statistiche_base_dict = serializers.JSONField(read_only=True)
    modificatori_calcolati = serializers.JSONField(read_only=True)
    TestoFormattatoPersonale = serializers.JSONField(read_only=True, required=False)
    tipologia = TipologiaPersonaggioSerializer(read_only=True)

    abilita_possedute = serializers.SerializerMethodField()

    oggetti = serializers.SerializerMethodField()
    attivate_possedute = serializers.SerializerMethodField()
    infusioni_possedute = serializers.SerializerMethodField()
    tessiture_possedute = serializers.SerializerMethodField()
    cerimoniali_posseduti = serializers.SerializerMethodField()
    consumabili = serializers.SerializerMethodField()
    creazioni_consumabili_in_corso = serializers.SerializerMethodField()
    creazioni_consumabili_pronte = serializers.SerializerMethodField()
    valore_aura_alchimia = serializers.SerializerMethodField()
    puo_creare_consumabili_alchimia = serializers.SerializerMethodField()
    alchimia_consumabili_blocco = serializers.SerializerMethodField()
    max_livello_creazione = serializers.SerializerMethodField()
    bonus_caratteristica_contestuali = serializers.SerializerMethodField()

    movimenti_credito = CreditoMovimentoSerializer(many=True, read_only=True)
    is_staff = serializers.BooleanField(source='proprietario.is_staff', read_only=True)
    modelli_aura = ModelloAuraSerializer(many=True, read_only=True)
    
    lavori_pendenti_count = serializers.SerializerMethodField()
    messaggi_non_letti_count = serializers.SerializerMethodField()
    statistiche_primarie = serializers.SerializerMethodField()
    risorse_consumabili = serializers.JSONField(read_only=True)
    risorse_pool_ui = serializers.SerializerMethodField()
    effetti_risorsa_attivi = serializers.SerializerMethodField()
    tessiture_attive_runtime = serializers.SerializerMethodField()
    tessiture_runtime_slots_occupati = serializers.SerializerMethodField()
    rigenerazioni_auto_ui = serializers.SerializerMethodField()
    slot_capacities = serializers.SerializerMethodField()

    impostazioni_ui = serializers.JSONField(required=False, allow_null=True)
    can_edit_razza = serializers.SerializerMethodField()
    can_edit_era = serializers.SerializerMethodField()
    era = EraSerializer(read_only=True)
    prefettura = PrefetturaSerializer(read_only=True)
    prefettura_esterna = serializers.BooleanField(required=False)
    avatar_url = serializers.SerializerMethodField()
    watch_enabled = serializers.BooleanField(read_only=True)
    watch_binding = serializers.SerializerMethodField()
    prestigio = serializers.IntegerField(read_only=True)

    class Meta:
        model = Personaggio
        fields = (
            'id', 'nome', 'testo', 'proprietario', 'data_nascita', 'data_morte', 'costume',
            'tipologia', 'crediti', 'crediti_corrente', 'crediti_deposito', 'economia',
            'riserva', 'punti_caratteristica',
            'punteggi_base', 'statistiche_base_dict', 'modificatori_calcolati',
            'abilita_possedute', 'oggetti',
            'attivate_possedute', 'infusioni_possedute', 'tessiture_possedute',
            'cerimoniali_posseduti',
            'consumabili', 'creazioni_consumabili_in_corso', 'creazioni_consumabili_pronte', 'valore_aura_alchimia',
            'puo_creare_consumabili_alchimia', 'alchimia_consumabili_blocco',
            'max_livello_creazione',
            'bonus_caratteristica_contestuali',
            'movimenti_credito',
            'TestoFormattatoPersonale',
            'is_staff', 'modelli_aura',
            'lavori_pendenti_count', 'messaggi_non_letti_count', 'statistiche_primarie',
            'statistiche_temporanee',
            'risorse_consumabili', 'risorse_pool_ui', 'effetti_risorsa_attivi', 'tessiture_attive_runtime', 'tessiture_runtime_slots_occupati', 'rigenerazioni_auto_ui', 'slot_capacities',
            'impostazioni_ui',
            'can_edit_razza',
            'can_edit_era',
            'era', 'prefettura', 'prefettura_esterna',
            'avatar_url',
            'watch_enabled', 'watch_binding',
            'prestigio',
        )

    def get_economia(self, obj):
        cached = getattr(self, "_economia_summary_cache", None)
        if cached is not None and cached.get("obj_id") == id(obj):
            return cached["summary"]
        from personaggi.economia_crediti import economia_summary
        from personaggi.scommesse_evento import personaggio_in_evento_attivo

        request = self.context.get("request")
        user = getattr(request, "user", None) if request else None
        evento = personaggio_in_evento_attivo(obj)
        summary = economia_summary(obj, evento=evento, user=user)
        self._economia_summary_cache = {"obj_id": id(obj), "summary": summary}
        return summary

    def to_representation(self, instance):
        """
        Applica i tick di rigenerazione automatica prima di serializzare i campi.
        Alias riserva → crediti_deposito (compat frontend scommesse/carte).
        Calcola economia una sola volta e riusa i saldi per i campi crediti*.
        """
        instance.sync_recuperi_automatici()
        summary = self.get_economia(instance)
        data = super(PersonaggioDetailSerializer, self).to_representation(instance)
        data["crediti"] = summary["crediti"]
        data["crediti_corrente"] = summary["crediti_corrente"]
        data["crediti_deposito"] = summary["crediti_deposito"]
        data["economia"] = summary
        # Compat: riserva legacy = saldo deposito
        data["riserva"] = summary["crediti_deposito"] or "0.00"
        return data

    def get_avatar_url(self, obj):
        return _personaggio_avatar_url(obj, self.context.get("request"))

    def get_watch_binding(self, obj):
        binding = (
            WatchDeviceBinding.objects.filter(personaggio=obj, is_active=True)
            .order_by("-updated_at")
            .first()
        )
        if not binding:
            return None
        return {
            "id": str(binding.id),
            "device_id": binding.device_id,
            "transport_mode": binding.transport_mode,
            "firmware_version": binding.firmware_version,
            "last_seen_at": binding.last_seen_at.isoformat() if binding.last_seen_at else None,
            "is_active": bool(binding.is_active),
        }

    def get_can_edit_razza(self, personaggio):
        """
        Razza (archetipo/forma AIN) modificabile solo finché il personaggio
        non ha partecipazioni a eventi già iniziati (o conclusi).
        """
        from .modificabilita import personaggio_scheda_modifica_libera

        if personaggio_scheda_modifica_libera(personaggio):
            return True
        try:
            from django.utils import timezone
            now = timezone.now()
            return not personaggio.eventi_partecipati.filter(data_inizio__lte=now).exists()
        except Exception:
            # fallback conservativo: se non riusciamo a calcolare, non blocchiamo la UI
            return True

    def get_can_edit_era(self, personaggio):
        from .modificabilita import personaggio_scheda_modifica_libera

        if personaggio_scheda_modifica_libera(personaggio):
            return True
        try:
            return personaggio.can_edit_era_prefettura()
        except Exception:
            return True

    def _get_event_mod_context_cache(self):
        """
        Cache per una singola serializzazione: evita di rifare query eventi in ogni get_*.
        """
        if not hasattr(self, "_event_mod_context_cache"):
            from .modificabilita import get_event_context
            self._event_mod_context_cache = get_event_context()
        return self._event_mod_context_cache

    def _is_modificabile_per_eventi(self, acquisizione_dt, personaggio=None):
        from .modificabilita import is_modificabile_per_eventi
        event_in_corso, latest_event_start = self._get_event_mod_context_cache()
        pg = personaggio
        if pg is None:
            pg = self.context.get("personaggio")
        return is_modificabile_per_eventi(
            acquisizione_dt,
            event_in_corso=event_in_corso,
            latest_event_start=latest_event_start,
            personaggio=pg,
        )

    def get_abilita_possedute(self, personaggio):
        from .models import PersonaggioAbilita
        from .modificabilita import get_abilita_bloccate_da_prerequisito

        abilita_qs = personaggio.abilita_possedute.all()
        abilita_ids = list(abilita_qs.values_list("id", flat=True))
        if not abilita_ids:
            return []

        # data_acquisizione per singola abilità posseduta
        pivots = (
            PersonaggioAbilita.objects.filter(personaggio=personaggio, abilita_id__in=abilita_ids)
            .values("abilita_id", "data_acquisizione", "costo_crediti_pagato", "costo_pc_pagato")
        )
        acq_map = {p["abilita_id"]: p["data_acquisizione"] for p in pivots}
        paid_cr_map = {p["abilita_id"]: p["costo_crediti_pagato"] for p in pivots}
        paid_pc_map = {p["abilita_id"]: p["costo_pc_pagato"] for p in pivots}

        # Vincolo: se l'abilità è prerequisito di almeno un'altra abilità posseduta, non è mai modificabile
        prereq_locked_ids = get_abilita_bloccate_da_prerequisito(abilita_ids)

        context_con_pg = {**self.context, "personaggio": personaggio}
        serialized = AbilitaMasterListSerializer(abilita_qs, many=True, context=context_con_pg).data
        abilita_by_id = {ab.id: ab for ab in abilita_qs}

        for item in serialized:
            ab_id = item.get("id")
            acquired_at = acq_map.get(ab_id)
            mod_base = self._is_modificabile_per_eventi(acquired_at, personaggio=personaggio)
            item["is_modifiable"] = bool(mod_base and ab_id not in prereq_locked_ids)
            if paid_cr_map.get(ab_id):
                item["costo_crediti_pagato"] = paid_cr_map[ab_id]
            if paid_pc_map.get(ab_id):
                item["costo_pc_pagato"] = paid_pc_map[ab_id]

            # Se è la forma camaleonte posseduta, mostra la formattazione con "forma del giorno"
            # direttamente sotto la descrizione nella scheda personaggio.
            ab_obj = abilita_by_id.get(ab_id)
            if ab_obj and ab_obj.pk == getattr(personaggio.get_tratto_camaleonte_posseduto(), "pk", None):
                item["descrizione"] = personaggio.get_testo_formattato_per_item(ab_obj)

        return serialized

    def get_oggetti(self, personaggio):
        if hasattr(personaggio.inventario_ptr, 'tracciamento_oggetti_correnti'):
            oggetti_posseduti = [x.oggetto for x in personaggio.inventario_ptr.tracciamento_oggetti_correnti]
        else:
            oggetti_posseduti = personaggio.get_oggetti().prefetch_related(
                'statistiche_base__statistica', 'oggettostatistica_set__statistica',
                'componenti__caratteristica', 'aura'
            )
        personaggio.modificatori_calcolati
        risultati = []
        context_con_pg = {**self.context, 'personaggio': personaggio}
        for obj in oggetti_posseduti:
            dati_oggetto = OggettoSerializer(obj, context=context_con_pg).data
            dati_oggetto['testo_formattato_personaggio'] = personaggio.get_testo_formattato_per_item(obj)
            risultati.append(dati_oggetto)
        return risultati

    def get_attivate_possedute(self, personaggio):
        attivate = personaggio.attivate_possedute.all()
        risultati = []
        context_con_pg = {**self.context, 'personaggio': personaggio}
        for att in attivate:
            dati = AttivataSerializer(att, context=context_con_pg).data
            dati['testo_formattato_personaggio'] = personaggio.get_testo_formattato_per_item(att)
            risultati.append(dati)
        return risultati

    def get_infusioni_possedute(self, personaggio):
        from .models import PersonaggioInfusione

        infusioni = personaggio.infusioni_possedute.select_related(
            "aura_richiesta",
            "aura_richiesta__stat_costo_forgiatura",
            "aura_richiesta__stat_tempo_forgiatura",
            "aura_infusione",
        ).prefetch_related(
            "infusionestatisticabase_set__statistica",
            "costi_attivazione__statistica",
            "componenti__caratteristica",
        )
        infusioni_ids = list(infusioni.values_list("id", flat=True))
        if not infusioni_ids:
            return []

        pivots = (
            PersonaggioInfusione.objects.filter(personaggio=personaggio, infusione_id__in=infusioni_ids)
            .values("infusione_id", "data_acquisizione", "costo_crediti_pagato")
        )
        acq_map = {p["infusione_id"]: p["data_acquisizione"] for p in pivots}
        paid_map = {p["infusione_id"]: p["costo_crediti_pagato"] for p in pivots}

        risultati = []
        context_con_pg = {**self.context, "personaggio": personaggio}
        for inf in infusioni:
            dati = InfusioneSerializer(inf, context=context_con_pg).data
            dati["testo_formattato_personaggio"] = personaggio.get_testo_formattato_per_item(inf)
            dati["is_modifiable"] = bool(self._is_modificabile_per_eventi(acq_map.get(inf.id)))
            if paid_map.get(inf.id):
                dati["costo_crediti_pagato"] = paid_map[inf.id]
            risultati.append(dati)
        return risultati

    def get_tessiture_possedute(self, personaggio):
        from .models import PersonaggioTessitura
        tessiture = personaggio.tessiture_possedute.select_related(
            "aura_richiesta", "elemento_principale", "abilita_temporanea"
        ).prefetch_related(
            "tessiturastatisticabase_set__statistica",
            "costi_attivazione__statistica",
            "componenti__caratteristica",
            "sezioni_condizionali__statistiche_base__statistica",
        )
        tessiture_ids = list(tessiture.values_list("id", flat=True))
        if not tessiture_ids:
            return []

        pivots = (
            PersonaggioTessitura.objects.filter(personaggio=personaggio, tessitura_id__in=tessiture_ids)
            .values("tessitura_id", "data_acquisizione", "is_favorite", "costo_crediti_pagato")
        )
        acq_map = {p["tessitura_id"]: p["data_acquisizione"] for p in pivots}
        fav_map = {p["tessitura_id"]: p["is_favorite"] for p in pivots}
        paid_map = {p["tessitura_id"]: p["costo_crediti_pagato"] for p in pivots}

        risultati = []
        context_con_pg = {**self.context, "personaggio": personaggio}
        for tes in tessiture:
            dati = TessituraSerializer(tes, context=context_con_pg).data
            dati["testo_formattato_personaggio"] = personaggio.get_testo_formattato_per_item(tes)
            dati["is_favorite"] = bool(fav_map.get(tes.id, False))
            dati["is_modifiable"] = bool(self._is_modificabile_per_eventi(acq_map.get(tes.id)))
            if paid_map.get(tes.id):
                dati["costo_crediti_pagato"] = paid_map[tes.id]
            risultati.append(dati)
        return risultati

    def get_cerimoniali_posseduti(self, personaggio):
        from .models import PersonaggioCerimoniale

        cerimoniali = personaggio.cerimoniali_posseduti.select_related(
            "aura_richiesta"
        ).prefetch_related(
            "componenti__caratteristica",
        )
        cer_ids = list(cerimoniali.values_list("id", flat=True))
        if not cer_ids:
            return []

        pivots = (
            PersonaggioCerimoniale.objects.filter(personaggio=personaggio, cerimoniale_id__in=cer_ids)
            .values("cerimoniale_id", "data_acquisizione", "costo_crediti_pagato")
        )
        acq_map = {p["cerimoniale_id"]: p["data_acquisizione"] for p in pivots}
        paid_map = {p["cerimoniale_id"]: p["costo_crediti_pagato"] for p in pivots}

        context_con_pg = {**self.context, "personaggio": personaggio}
        serialized = CerimonialeSerializer(cerimoniali, many=True, context=context_con_pg).data

        for item in serialized:
            cid = item.get("id")
            item["is_modifiable"] = bool(self._is_modificabile_per_eventi(acq_map.get(cid)))
            if paid_map.get(cid):
                item["costo_crediti_pagato"] = paid_map[cid]

        return serialized

    def get_creazioni_consumabili_in_corso(self, personaggio):
        from django.utils import timezone
        from .models import CreazioneConsumabileInCorso
        now = timezone.now()
        creazioni = CreazioneConsumabileInCorso.objects.filter(
            personaggio=personaggio, completata=False, data_fine_creazione__gt=now
        ).select_related('tessitura').order_by('data_fine_creazione')
        risultati = []
        for cc in creazioni:
            delta = (cc.data_fine_creazione - now).total_seconds()
            risultati.append({
                'id': cc.id,
                'tessitura_id': cc.tessitura_id,
                'tessitura_nome': cc.tessitura.nome,
                'data_fine_creazione': cc.data_fine_creazione.isoformat(),
                'secondi_rimanenti': max(0, int(delta)),
            })
        return risultati

    def get_creazioni_consumabili_pronte(self, personaggio):
        from django.utils import timezone
        from .models import CreazioneConsumabileInCorso
        now = timezone.now()
        creazioni = CreazioneConsumabileInCorso.objects.filter(
            personaggio=personaggio, completata=False, data_fine_creazione__lte=now
        ).select_related('tessitura').order_by('data_fine_creazione')
        return [{'id': cc.id, 'tessitura_id': cc.tessitura_id, 'tessitura_nome': cc.tessitura.nome} for cc in creazioni]

    def get_valore_aura_alchimia(self, personaggio):
        from .models import Abilita
        return personaggio.max_livello_creazione(ambito=Abilita.AMBITO_CREAZIONE_CONSUMABILE)

    def _gate_alchimia_consumabili(self, personaggio):
        cached = getattr(self, "_gate_alchimia_cache", None)
        if cached is None or cached[0] != personaggio.pk:
            from personaggi.consumabili_evento import esito_creazione_consumabile_alchimia

            ok, msg = esito_creazione_consumabile_alchimia(personaggio)
            cached = (personaggio.pk, ok, msg)
            self._gate_alchimia_cache = cached
        return cached[1], cached[2]

    def get_puo_creare_consumabili_alchimia(self, personaggio):
        return self._gate_alchimia_consumabili(personaggio)[0]

    def get_alchimia_consumabili_blocco(self, personaggio):
        return self._gate_alchimia_consumabili(personaggio)[1]

    def get_max_livello_creazione(self, personaggio):
        """Limiti creazione per UI (proposte / craft): max(aura, sblocchi abilità T3)."""
        from .models import Abilita, Punteggio, AURA

        tes = {}
        for aura in Punteggio.objects.filter(tipo=AURA, is_generica=False).only("id", "sigla", "nome"):
            tes[aura.sigla] = personaggio.max_livello_creazione(
                ambito=Abilita.AMBITO_CREAZIONE_TES_AURA, aura=aura
            )
        return {
            "tes_aura": tes,
            "materia": personaggio.max_livello_creazione(ambito=Abilita.AMBITO_CREAZIONE_MATERIA),
            "mutazione": personaggio.max_livello_creazione(ambito=Abilita.AMBITO_CREAZIONE_MUTAZIONE),
            "mod": personaggio.max_livello_creazione(ambito=Abilita.AMBITO_CREAZIONE_MOD),
            "consumabile": personaggio.max_livello_creazione(ambito=Abilita.AMBITO_CREAZIONE_CONSUMABILE),
        }

    def get_bonus_caratteristica_contestuali(self, personaggio):
        return personaggio.bonus_caratteristica_contestuali_visibili()

    def get_consumabili(self, personaggio):
        from django.utils import timezone
        from django.db.models import Prefetch
        oggi = timezone.now().date()
        consumabili = personaggio.consumabili.filter(
            utilizzi_rimanenti__gt=0,
            data_scadenza__gte=oggi
        ).select_related(
            'tessitura', 'tessitura__aura_richiesta', 'tessitura__elemento_principale',
            'effetto_casuale', 'effetto_casuale__tipologia', 'effetto_casuale__elemento_principale'
        ).prefetch_related(
            Prefetch('tessitura__tessiturastatisticabase_set', queryset=TessituraStatisticaBase.objects.select_related('statistica')),
            'tessitura__componenti__caratteristica',
        ).order_by('-data_creazione')
        context_con_pg = {**self.context, 'personaggio': personaggio}
        return ConsumabilePersonaggioSerializer(consumabili, many=True, context=context_con_pg).data
    
    def get_lavori_pendenti_count(self, obj):
        return obj.richieste_assemblaggio_ricevute.filter(stato='PEND').count()

    def get_messaggi_non_letti_count(self, obj):
        return obj.messaggi_ricevuti_individuali.exclude(stati_lettura__letto=True).count() # Semplificato

    def get_statistiche_primarie(self, obj):
        # Restituisce una lista strutturata delle stat primarie per il GameTab
        stats = []
        for stat in Statistica.objects.filter(is_primaria=True):
            val_max = obj.get_valore_statistica(stat.sigla)
            if stat.is_risorsa_pool:
                val_current = obj.get_risorsa_corrente(stat.sigla)
            else:
                val_current = obj.statistiche_temporanee.get(stat.sigla, val_max)
            stats.append({
                'sigla': stat.sigla,
                'nome': stat.nome,
                'colore': getattr(stat, 'colore', None),
                'valore_max': val_max,
                'valore_corrente': val_current
            })
        return stats

    def get_risorse_pool_ui(self, obj):
        """Pool consumabili (Fortuna e future statistiche is_risorsa_pool)."""
        out = []
        rec_map = obj.get_recuperi_risorsa_stato()
        for stat in Statistica.objects.filter(is_risorsa_pool=True).order_by('-formula', 'ordine', 'nome'):
            # Visibilità: massimo di scheda della statistica (non il solo runtime da massimo_pool_sigla).
            if obj.get_valore_statistica(stat.sigla) <= 0:
                continue
            max_v = obj.get_valore_massimo_risorsa_runtime(stat.sigla)
            if max_v <= 0:
                continue
            cur = obj.get_risorsa_corrente(stat.sigla)
            rec = rec_map.get(stat.sigla) or {}
            out.append({
                'sigla': stat.sigla,
                'nome': stat.nome,
                'colore': getattr(stat, 'colore', None),
                'descrizione': stat.descrizione or '',
                'valore_max': max_v,
                'valore_corrente': cur,
                'recupero_auto': {
                    'active': bool(rec.get('active')),
                    'next_tick_at': rec.get('next_tick_at').isoformat() if rec.get('next_tick_at') else None,
                    'seconds_to_next_tick': rec.get('seconds_to_next_tick'),
                    'step': rec.get('step'),
                    'interval_seconds': rec.get('interval_seconds'),
                },
            })
        return out

    def get_effetti_risorsa_attivi(self, obj):
        now = timezone.now()
        qs = EffettoRisorsaTemporaneo.objects.filter(personaggio=obj, scadenza__gt=now).select_related('abilita')
        return [
            {
                'id': str(e.id),
                'stat_sigla': e.statistica_risorsa_sigla,
                'abilita_nome': e.abilita.nome if e.abilita else None,
                'scadenza': e.scadenza.isoformat(),
                'durata_tipo': e.durata_tipo,
                'modifiche': e.modifiche or [],
            }
            for e in qs
        ]

    def get_tessiture_attive_runtime(self, obj):
        runtime_qs = obj.get_tessiture_runtime_attive()
        ctx = {**self.context, 'personaggio': obj}
        return TessituraEffettoRuntimeSerializer(runtime_qs, many=True, context=ctx).data

    def get_tessiture_runtime_slots_occupati(self, obj):
        runtime_qs = obj.get_tessiture_runtime_attive()
        slots = []
        for rt in runtime_qs:
            rt_obj = getattr(rt, 'oggetto_runtime', None)
            if rt_obj and rt_obj.equipaggiato and rt_obj.slot_key:
                slots.append(rt_obj.slot_key)
        return sorted(set(slots))

    def get_rigenerazioni_auto_ui(self, obj):
        rec_map = obj.get_recuperi_risorsa_stato()
        out = []
        for sigla, rec in rec_map.items():
            if obj.get_valore_statistica(sigla) <= 0:
                continue
            stat_obj = Statistica.objects.filter(sigla=sigla).first()
            max_v = obj.get_valore_massimo_risorsa_runtime(sigla)
            if max_v <= 0:
                continue
            cur = obj.get_risorsa_corrente_runtime(sigla)
            out.append({
                'sigla': sigla,
                'nome': stat_obj.nome if stat_obj else sigla,
                'active': bool(rec.get('active')),
                'paused': bool(rec.get('paused')),
                'valore_corrente': cur,
                'valore_max': max_v,
                'next_tick_at': rec.get('next_tick_at').isoformat() if rec.get('next_tick_at') else None,
                'seconds_to_next_tick': rec.get('seconds_to_next_tick'),
                'step': rec.get('step'),
                'interval_seconds': rec.get('interval_seconds'),
                'abilita_nomi': rec.get('abilita_nomi') or [],
            })
        return sorted(out, key=lambda x: x['sigla'])

    def get_slot_capacities(self, obj):
        from .services import GestioneOggettiService

        return GestioneOggettiService.build_physical_slot_capacities(obj)


# Chiavi estratte da PersonaggioDetailSerializer per cache offline (IndexedDB / mesh instabile).
# Mantenerle allineate a GameTab e alle esigenze di consultazione in campo.
OFFLINE_GAME_STATE_KEYS = (
    "id",
    "nome",
    "data_morte",
    "statistiche_primarie",
    "statistiche_temporanee",
    "risorse_consumabili",
    "risorse_pool_ui",
    "effetti_risorsa_attivi",
    "tessiture_attive_runtime",
    "tessiture_runtime_slots_occupati",
    "rigenerazioni_auto_ui",
    "abilita_possedute",
    "tessiture_possedute",
    "cerimoniali_posseduti",
    "attivate_possedute",
    "infusioni_possedute",
    "oggetti",
    "consumabili",
    "creazioni_consumabili_in_corso",
    "creazioni_consumabili_pronte",
    "valore_aura_alchimia",
    "puo_creare_consumabili_alchimia",
    "alchimia_consumabili_blocco",
    "lavori_pendenti_count",
    "impostazioni_ui",
    "slot_capacities",
)


def serialize_personaggio_offline_game_state(personaggio, request):
    """
    Snapshot compatto per consultazione offline sul client (PWA).
    Riutilizza PersonaggioDetailSerializer per evitare drift di regole di gioco.
    """
    serializer = PersonaggioDetailSerializer(personaggio, context={"request": request})
    detail = serializer.data
    payload = {key: detail[key] for key in OFFLINE_GAME_STATE_KEYS if key in detail}
    updated_at = getattr(personaggio, "updated_at", None)
    return {
        **payload,
        "snapshot_server_at": timezone.now().isoformat(),
        "personaggio_updated_at": updated_at.isoformat() if updated_at else None,
    }


class PersonaggioPublicSerializer(serializers.ModelSerializer):
    oggetti = OggettoSerializer(source='get_oggetti', many=True, read_only=True)

    class Meta:
        model = Personaggio
        fields = ('id', 'nome', 'testo', 'oggetti', 'costume', )
        
class PersonaggioSerializer(serializers.ModelSerializer):
    """ Serializer base mancante richiesto dalla gestione plot """
    giocante = serializers.BooleanField(source='tipologia.giocante', read_only=True)
    tipologia_nome = serializers.CharField(source='tipologia.nome', read_only=True)
    tipologia = serializers.PrimaryKeyRelatedField(
        queryset=TipologiaPersonaggio.objects.all(),
        required=False
    )
    proprietario = serializers.StringRelatedField(read_only=True)
    proprietario_id = serializers.PrimaryKeyRelatedField(source='proprietario', read_only=True)
    is_staff = serializers.SerializerMethodField()
    segno_zodiacale = serializers.PrimaryKeyRelatedField(read_only=True)
    segno_zodiacale_nome = serializers.CharField(source="segno_zodiacale.nome", read_only=True)
    era = serializers.PrimaryKeyRelatedField(queryset=Era.objects.filter(attiva=True), allow_null=True, required=False)
    prefettura = serializers.PrimaryKeyRelatedField(queryset=Prefettura.objects.all(), allow_null=True, required=False)
    prefettura_esterna = serializers.BooleanField(required=False)
    era_nome = serializers.CharField(source="era.nome", read_only=True)
    prefettura_nome = serializers.CharField(source="prefettura.nome", read_only=True)
    prefettura_era_nome = serializers.CharField(source="prefettura.era.nome", read_only=True)
    prefettura_regione_sigla = serializers.CharField(source="prefettura.regione.sigla", read_only=True)
    campagna = serializers.PrimaryKeyRelatedField(queryset=Campagna.objects.filter(attiva=True), required=False)
    campagna_nome = serializers.CharField(source="campagna.nome", read_only=True)
    
    class Meta:
        model = Personaggio
        fields = (
            'id', 'nome', 'testo', 'costume', 
            'tipologia', 'tipologia_nome', 
            'proprietario', 'data_nascita', 'data_morte',
            'crediti', 'punti_caratteristica',
            'giocante', 'proprietario_id', 'is_staff',
            'segno_zodiacale', 'segno_zodiacale_nome',
            'campagna', 'campagna_nome',
            'era', 'prefettura', 'prefettura_esterna', 'era_nome', 'prefettura_nome', 'prefettura_era_nome', 'prefettura_regione_sigla',
        )
        read_only_fields = ('crediti', 'punti_caratteristica') 
    
    def get_is_staff(self, obj):
        # Ritorna True se l'utente proprietario è staff o superuser
        if not obj.proprietario:
            return False
        return obj.proprietario.is_staff or obj.proprietario.is_superuser
        
# Aggiungi in personaggi/serializers.py

class PersonaggioManageSerializer(serializers.ModelSerializer):
    """
    Serializer leggero per la creazione e modifica anagrafica dei personaggi.
    Gestisce correttamente la scrittura della Tipologia tramite ID.
    """
    tipologia = serializers.PrimaryKeyRelatedField(
        queryset=TipologiaPersonaggio.objects.all(),
        required=False
    )
    # Per la visualizzazione (se serve)
    tipologia_nome = serializers.CharField(source='tipologia.nome', read_only=True)
    tipologia_giocante = serializers.SerializerMethodField()
    proprietario = serializers.StringRelatedField(read_only=True)
    segno_zodiacale = serializers.PrimaryKeyRelatedField(read_only=True)
    segno_zodiacale_nome = serializers.CharField(source="segno_zodiacale.nome", read_only=True)
    era = serializers.PrimaryKeyRelatedField(queryset=Era.objects.filter(attiva=True), allow_null=True, required=False)
    prefettura = serializers.PrimaryKeyRelatedField(queryset=Prefettura.objects.all(), allow_null=True, required=False)
    prefettura_esterna = serializers.BooleanField(required=False)
    era_nome = serializers.CharField(source="era.nome", read_only=True)
    prefettura_nome = serializers.CharField(source="prefettura.nome", read_only=True)
    prefettura_era_nome = serializers.CharField(source="prefettura.era.nome", read_only=True)
    prefettura_regione_sigla = serializers.CharField(source="prefettura.regione.sigla", read_only=True)
    campagna = serializers.PrimaryKeyRelatedField(queryset=Campagna.objects.filter(attiva=True), required=False)
    campagna_nome = serializers.CharField(source="campagna.nome", read_only=True)
    can_edit_razza = serializers.SerializerMethodField()
    can_edit_era = serializers.SerializerMethodField()
    avatar_url = serializers.SerializerMethodField()
    impostazioni_ui = serializers.JSONField(required=False)
    prestigio = serializers.IntegerField(required=False, min_value=0)
    badge_instafame = serializers.ChoiceField(
        choices=[("", "Nessuno"), ("GOLD", "Gold"), ("DIAMOND", "Diamond"), ("PREMIUM", "Premium")],
        required=False,
        allow_blank=True,
    )
    foto_trucco_url = serializers.SerializerMethodField()
    foto_outfit_url = serializers.SerializerMethodField()
    foto_trucco = serializers.ImageField(required=False, allow_null=True, write_only=True)
    foto_outfit = serializers.ImageField(required=False, allow_null=True, write_only=True)

    class Meta:
        model = Personaggio
        fields = (
            'id', 'nome', 'testo', 'costume',
            'tipologia', 'tipologia_nome', 'tipologia_giocante',
            'proprietario', 'data_nascita', 'data_morte',
            'crediti', 'punti_caratteristica',
            'watch_enabled',
            'segno_zodiacale', 'segno_zodiacale_nome',
            'campagna', 'campagna_nome',
            'era', 'prefettura', 'prefettura_esterna', 'era_nome', 'prefettura_nome', 'prefettura_era_nome', 'prefettura_regione_sigla',
            'can_edit_razza', 'can_edit_era',
            'avatar_url',
            'impostazioni_ui',
            'prestigio',
            'badge_instafame',
            'foto_trucco_url', 'foto_outfit_url', 'foto_trucco', 'foto_outfit',
        )
        read_only_fields = ('crediti', 'punti_caratteristica', 'proprietario')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        personaggio = self.instance
        if not _user_can_edit_personaggio_staff_fields(request, personaggio):
            for key in ("foto_trucco_url", "foto_outfit_url", "foto_trucco", "foto_outfit"):
                self.fields.pop(key, None)

    def get_foto_trucco_url(self, obj):
        return _personaggio_image_field_url(obj, "foto_trucco", self.context.get("request"))

    def get_foto_outfit_url(self, obj):
        return _personaggio_image_field_url(obj, "foto_outfit", self.context.get("request"))

    def validate(self, attrs):
        request = self.context.get("request")
        if any(k in attrs for k in ("foto_trucco", "foto_outfit")):
            if not _user_can_edit_personaggio_staff_fields(request, self.instance):
                raise serializers.ValidationError("Permessi insufficienti per le foto costume.")
        return attrs

    def get_avatar_url(self, obj):
        return _personaggio_avatar_url(obj, self.context.get("request"))

    def get_tipologia_giocante(self, obj):
        t = getattr(obj, "tipologia", None)
        return bool(t and getattr(t, "giocante", False))

    def get_can_edit_razza(self, personaggio):
        from .modificabilita import personaggio_scheda_modifica_libera

        if personaggio_scheda_modifica_libera(personaggio):
            return True
        try:
            from django.utils import timezone
            now = timezone.now()
            return not personaggio.eventi_partecipati.filter(data_inizio__lte=now).exists()
        except Exception:
            return True

    def get_can_edit_era(self, personaggio):
        from .modificabilita import personaggio_scheda_modifica_libera

        if personaggio_scheda_modifica_libera(personaggio):
            return True
        try:
            return personaggio.can_edit_era_prefettura()
        except Exception:
            return True

class CreditoMovimentoCreateSerializer(serializers.Serializer):
    importo = serializers.DecimalField(max_digits=10, decimal_places=2)
    descrizione = serializers.CharField(max_length=200)

    def create(self, validated_data):
        return CreditoMovimento.objects.create(personaggio=self.context['personaggio'], **validated_data)


class TransazioneCreateSerializer(serializers.Serializer):
    oggetto_id = serializers.PrimaryKeyRelatedField(queryset=Oggetto.objects.all())
    mittente_id = serializers.PrimaryKeyRelatedField(queryset=Inventario.objects.all())

    def validate(self, data):
        if data.get('oggetto_id').inventario_corrente != data.get('mittente_id'):
            raise serializers.ValidationError(f"L'oggetto non si trova nell'inventario.")
        return data

    def create(self, validated_data):
        return TransazioneSospesa.objects.create(
            oggetto=validated_data.get('oggetto_id'),
            mittente=validated_data.get('mittente_id'),
            richiedente=self.context['richiedente']
        )


class TransazioneConfermaSerializer(serializers.Serializer):
    azione = serializers.ChoiceField(choices=['accetta', 'rifiuta'])

    def save(self, **kwargs):
        transazione = self.context['transazione']
        azione = self.validated_data['azione']
        if azione == 'accetta':
            transazione.accetta()
        elif azione == 'rifiuta':
            transazione.rifiuta()
        return transazione

def _valida_consumabili_proprieta(consumabile_ids, personaggio, campo_label):
    if not consumabile_ids:
        return
    ids = list(consumabile_ids)
    trovati = ConsumabilePersonaggio.objects.filter(id__in=ids, personaggio=personaggio).count()
    if trovati != len(ids):
        raise serializers.ValidationError(
            {campo_label: "Uno o più consumabili non appartengono al personaggio autore della proposta."}
        )


def _applica_consumabili_proposta(proposta, proposta_data):
    if proposta_data.get('consumabili_da_dare'):
        proposta.consumabili_da_dare.set(proposta_data['consumabili_da_dare'])
    if proposta_data.get('consumabili_da_ricevere'):
        proposta.consumabili_da_ricevere.set(proposta_data['consumabili_da_ricevere'])


class TransazioneAvanzataCreateSerializer(serializers.Serializer):
    """Serializer per creare una nuova transazione avanzata con proposta iniziale"""
    destinatario_id = serializers.PrimaryKeyRelatedField(queryset=Personaggio.objects.all())
    proposta = serializers.DictField()
    
    def validate_proposta(self, value):
        from personaggi.economia_crediti import (
            CONTO_DEPOSITO,
            modulo_conto_deposito_attivo,
            normalizza_payload_proposta,
            valida_saldo_cessione,
        )
        from personaggi.regole_transazione import valida_proposta_transazione

        try:
            value = normalizza_payload_proposta(value)
        except Exception as exc:
            from django.core.exceptions import ValidationError as DjangoValidationError
            if isinstance(exc, DjangoValidationError):
                raise serializers.ValidationError(exc.messages[0] if exc.messages else str(exc))
            raise

        iniziatore = self.context.get('iniziatore')
        if iniziatore:
            _valida_consumabili_proprieta(
                value.get('consumabili_da_dare') or [],
                iniziatore,
                'consumabili_da_dare',
            )
            ok, msg = valida_proposta_transazione(iniziatore, value)
            if not ok:
                raise serializers.ValidationError(msg)
            corr = value['crediti_corrente_da_dare']
            dep = value['crediti_deposito_da_dare']
            if dep > 0 and not modulo_conto_deposito_attivo(iniziatore):
                raise serializers.ValidationError(
                    "Il conto di deposito non è attivo: usa solo crediti correnti."
                )
            if corr > 0 or dep > 0:
                try:
                    valida_saldo_cessione(iniziatore, corr, dep)
                except Exception as exc:
                    from django.core.exceptions import ValidationError as DjangoValidationError
                    if isinstance(exc, DjangoValidationError):
                        raise serializers.ValidationError(
                            exc.messages[0] if exc.messages else str(exc)
                        )
                    raise
            if dep > 0 and corr == 0:
                value['conto_crediti'] = CONTO_DEPOSITO
        return value
    
    def create(self, validated_data):
        iniziatore = self.context['iniziatore']
        destinatario = validated_data['destinatario_id']
        proposta_data = validated_data['proposta']
        
        from django.db import transaction as db_transaction
        
        with db_transaction.atomic():
            # Crea transazione
            transazione = TransazioneSospesa.objects.create(
                iniziatore=iniziatore,
                destinatario=destinatario,
                stato=STATO_TRANSAZIONE_IN_ATTESA
            )
            
            # Crea proposta iniziale
            proposta = PropostaTransazione.objects.create(
                transazione=transazione,
                autore=iniziatore,
                crediti_da_dare=proposta_data.get('crediti_da_dare', 0),
                crediti_da_ricevere=proposta_data.get('crediti_da_ricevere', 0),
                conto_crediti=proposta_data.get('conto_crediti') or 'CORRENTE',
                crediti_corrente_da_dare=proposta_data.get('crediti_corrente_da_dare', 0),
                crediti_deposito_da_dare=proposta_data.get('crediti_deposito_da_dare', 0),
                crediti_corrente_da_ricevere=proposta_data.get('crediti_corrente_da_ricevere', 0),
                crediti_deposito_da_ricevere=proposta_data.get('crediti_deposito_da_ricevere', 0),
                messaggio=proposta_data.get('messaggio', ''),
                is_attiva=True
            )
            
            # Aggiungi oggetti se presenti
            if proposta_data.get('oggetti_da_dare'):
                proposta.oggetti_da_dare.set(proposta_data['oggetti_da_dare'])
            if proposta_data.get('oggetti_da_ricevere'):
                proposta.oggetti_da_ricevere.set(proposta_data['oggetti_da_ricevere'])
            _applica_consumabili_proposta(proposta, proposta_data)
            
            transazione.ultima_proposta_iniziatore = proposta
            transazione.save()
            
            return transazione

class PropostaTransazioneCreateSerializer(serializers.Serializer):
    """Serializer per creare una nuova proposta (controproposta o rilancio)"""
    crediti_da_dare = serializers.DecimalField(max_digits=10, decimal_places=2, default=0, required=False)
    crediti_da_ricevere = serializers.DecimalField(max_digits=10, decimal_places=2, default=0, required=False)
    conto_crediti = serializers.ChoiceField(
        choices=["CORRENTE", "DEPOSITO"],
        required=False,
        default="CORRENTE",
    )
    crediti_corrente_da_dare = serializers.DecimalField(
        max_digits=10, decimal_places=2, default=0, required=False
    )
    crediti_deposito_da_dare = serializers.DecimalField(
        max_digits=10, decimal_places=2, default=0, required=False
    )
    crediti_corrente_da_ricevere = serializers.DecimalField(
        max_digits=10, decimal_places=2, default=0, required=False
    )
    crediti_deposito_da_ricevere = serializers.DecimalField(
        max_digits=10, decimal_places=2, default=0, required=False
    )
    oggetti_da_dare = serializers.PrimaryKeyRelatedField(many=True, queryset=Oggetto.objects.all(), required=False)
    oggetti_da_ricevere = serializers.PrimaryKeyRelatedField(many=True, queryset=Oggetto.objects.all(), required=False)
    consumabili_da_dare = serializers.PrimaryKeyRelatedField(
        many=True, queryset=ConsumabilePersonaggio.objects.all(), required=False
    )
    consumabili_da_ricevere = serializers.PrimaryKeyRelatedField(
        many=True, queryset=ConsumabilePersonaggio.objects.all(), required=False
    )
    messaggio = serializers.CharField(required=False, allow_blank=True)

    def validate(self, data):
        from django.core.exceptions import ValidationError as DjangoValidationError
        from personaggi.economia_crediti import (
            CONTO_DEPOSITO,
            modulo_conto_deposito_attivo,
            normalizza_payload_proposta,
            valida_saldo_cessione,
        )
        from personaggi.regole_transazione import valida_proposta_transazione

        try:
            data = normalizza_payload_proposta(data)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages[0] if exc.messages else str(exc))

        autore = self.context.get('autore')
        if autore:
            dare_ids = [c.id for c in data.get('consumabili_da_dare', [])]
            _valida_consumabili_proprieta(dare_ids, autore, 'consumabili_da_dare')
            payload = {
                'crediti_da_dare': data.get('crediti_da_dare', 0),
                'crediti_corrente_da_dare': data.get('crediti_corrente_da_dare', 0),
                'crediti_deposito_da_dare': data.get('crediti_deposito_da_dare', 0),
                'oggetti_da_dare': [o.id for o in data.get('oggetti_da_dare', [])],
                'consumabili_da_dare': dare_ids,
            }
            ok, msg = valida_proposta_transazione(autore, payload)
            if not ok:
                raise serializers.ValidationError(msg)
            corr = data.get('crediti_corrente_da_dare') or 0
            dep = data.get('crediti_deposito_da_dare') or 0
            if dep > 0 and not modulo_conto_deposito_attivo(autore):
                raise serializers.ValidationError(
                    {"crediti_deposito_da_dare": "Il conto di deposito non è attivo."}
                )
            if corr > 0 or dep > 0:
                try:
                    valida_saldo_cessione(autore, corr, dep)
                except DjangoValidationError as exc:
                    raise serializers.ValidationError(
                        exc.messages[0] if exc.messages else str(exc)
                    )
            if dep > 0 and corr == 0:
                data['conto_crediti'] = CONTO_DEPOSITO
        return data
    
    def create(self, validated_data):
        transazione = self.context['transazione']
        autore = self.context['autore']
        
        oggetti_da_dare = validated_data.pop('oggetti_da_dare', [])
        oggetti_da_ricevere = validated_data.pop('oggetti_da_ricevere', [])
        consumabili_da_dare = validated_data.pop('consumabili_da_dare', [])
        consumabili_da_ricevere = validated_data.pop('consumabili_da_ricevere', [])
        
        proposta = PropostaTransazione.objects.create(
            transazione=transazione,
            autore=autore,
            is_attiva=True,
            **validated_data
        )
        
        if oggetti_da_dare:
            proposta.oggetti_da_dare.set(oggetti_da_dare)
        if oggetti_da_ricevere:
            proposta.oggetti_da_ricevere.set(oggetti_da_ricevere)
        if consumabili_da_dare:
            proposta.consumabili_da_dare.set(consumabili_da_dare)
        if consumabili_da_ricevere:
            proposta.consumabili_da_ricevere.set(consumabili_da_ricevere)
        
        return proposta


class PersonaggioListSerializer(serializers.ModelSerializer):
    proprietario = serializers.StringRelatedField(read_only=True)
    tipologia = serializers.StringRelatedField(read_only=True)
    proprietario_nome = serializers.SerializerMethodField()
    era = serializers.PrimaryKeyRelatedField(read_only=True)
    prefettura = serializers.PrimaryKeyRelatedField(read_only=True)
    prefettura_esterna = serializers.BooleanField(read_only=True)
    era_nome = serializers.CharField(source="era.nome", read_only=True)
    prefettura_nome = serializers.CharField(source="prefettura.nome", read_only=True)
    prefettura_era_nome = serializers.CharField(source="prefettura.era.nome", read_only=True)
    prefettura_regione_sigla = serializers.CharField(source="prefettura.regione.sigla", read_only=True)
    campagna = serializers.PrimaryKeyRelatedField(read_only=True)
    campagna_nome = serializers.CharField(source="campagna.nome", read_only=True)
    avatar_url = serializers.SerializerMethodField()
    prestigio = serializers.IntegerField(read_only=True)
    is_own = serializers.SerializerMethodField()

    class Meta:
        model = Personaggio
        fields = (
            'id', 'nome', 'proprietario', 'tipologia', 
            'proprietario_nome', 'data_nascita', 'data_morte',
            'testo', 'costume', 'crediti', 'punti_caratteristica',
            'campagna', 'campagna_nome',
            'era', 'prefettura', 'prefettura_esterna',
            'era_nome', 'prefettura_nome', 'prefettura_era_nome', 'prefettura_regione_sigla',
            'avatar_url',
            'watch_enabled',
            'prestigio',
            'is_own',
            )
        read_only_fields = ('crediti', 'punti_caratteristica') 

    def get_is_own(self, obj):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        return obj.proprietario_id == user.id

    def get_avatar_url(self, obj):
        return _personaggio_avatar_url(obj, self.context.get("request"))

    def get_proprietario_nome(self, obj):
        user = obj.proprietario
        if not user:
            return "Nessun Proprietario"
        return f"{user.first_name} {user.last_name}".strip() or user.username


class PuntiCaratteristicaMovimentoListSerializer(serializers.ModelSerializer):
    class Meta:
        model = PuntiCaratteristicaMovimento
        fields = ('id', 'importo', 'descrizione', 'data')


class PersonaggioStaffListSerializer(serializers.ModelSerializer):
    tipologia_nome = serializers.CharField(source='tipologia.nome', read_only=True)
    giocante = serializers.BooleanField(source='tipologia.giocante', read_only=True)
    proprietario_nome = serializers.SerializerMethodField()
    proprietario_username = serializers.CharField(source='proprietario.username', read_only=True)
    era_nome = serializers.CharField(source='era.nome', read_only=True)
    prefettura_nome = serializers.CharField(source='prefettura.nome', read_only=True)
    campagna_nome = serializers.CharField(source='campagna.nome', read_only=True)
    avatar_url = serializers.SerializerMethodField()
    korp_attivi = serializers.SerializerMethodField()
    qrcode_id = serializers.SerializerMethodField()
    crediti_corrente = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    crediti_deposito = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = Personaggio
        fields = (
            'id', 'nome', 'tipologia_nome', 'giocante',
            'proprietario_nome', 'proprietario_username',
            'era', 'era_nome', 'prefettura_nome', 'campagna_nome',
            'crediti', 'crediti_corrente', 'crediti_deposito', 'punti_caratteristica', 'data_morte',
            'prestigio', 'punti_luminosi', 'punti_oscuri', 'punti_grigi',
            'qrcode_id', 'korp_attivi', 'avatar_url',
        )
        read_only_fields = fields

    def to_representation(self, instance):
        from personaggi.economia_crediti import economia_summary

        data = super().to_representation(instance)
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        summary = economia_summary(instance, user=user)
        data['crediti'] = summary['crediti']
        data['crediti_corrente'] = summary['crediti_corrente']
        data['crediti_deposito'] = summary['crediti_deposito']
        return data

    def get_proprietario_nome(self, obj):
        user = obj.proprietario
        if not user:
            return '—'
        return f"{user.first_name} {user.last_name}".strip() or user.username

    def get_avatar_url(self, obj):
        return _personaggio_avatar_url(obj, self.context.get('request'))

    def get_korp_attivi(self, obj):
        names = []
        for m in getattr(obj, '_prefetched_membership', None) or obj.carriere_membership.filter(data_a__isnull=True):
            label = m.carriera.nome if m.carriera_id else ''
            if m.carica_id:
                label = f"{label} ({m.carica.nome})" if label else m.carica.nome
            if label:
                names.append(label)
        return names

    def get_qrcode_id(self, obj):
        if hasattr(obj, 'qrcode_id_ann'):
            return obj.qrcode_id_ann
        from .models import QrCode
        return QrCode.objects.filter(vista_id=obj.pk).values_list('id', flat=True).first()


class PersonaggioAbilitaStaffSerializer(serializers.ModelSerializer):
    """Pivot personaggio–abilità per la gestione staff."""

    id = serializers.IntegerField(source='abilita.id', read_only=True)
    nome = serializers.CharField(source='abilita.nome', read_only=True)
    origine_label = serializers.CharField(source='get_origine_display', read_only=True)
    is_modifiable = serializers.SerializerMethodField()
    revoca_blocco = serializers.SerializerMethodField()

    class Meta:
        model = PersonaggioAbilita
        fields = (
            'id', 'nome', 'origine', 'origine_label', 'data_acquisizione',
            'is_modifiable', 'revoca_blocco',
        )

    def get_is_modifiable(self, obj):
        personaggio = self.context.get('personaggio')
        if not personaggio:
            return False
        from personaggi.abilita_personaggio_ops import valuta_revoca_abilita

        ok, _, _ = valuta_revoca_abilita(personaggio, obj.abilita_id)
        return ok

    def get_revoca_blocco(self, obj):
        personaggio = self.context.get('personaggio')
        if not personaggio:
            return ''
        from personaggi.abilita_personaggio_ops import valuta_revoca_abilita

        ok, err, _ = valuta_revoca_abilita(personaggio, obj.abilita_id)
        return '' if ok else err


class PersonaggioStaffDetailSerializer(serializers.ModelSerializer):
    tipologia_nome = serializers.CharField(source='tipologia.nome', read_only=True)
    giocante = serializers.BooleanField(source='tipologia.giocante', read_only=True)
    proprietario_nome = serializers.SerializerMethodField()
    proprietario_username = serializers.CharField(source='proprietario.username', read_only=True)
    era_nome = serializers.CharField(source='era.nome', read_only=True)
    prefettura_nome = serializers.CharField(source='prefettura.nome', read_only=True)
    campagna_nome = serializers.CharField(source='campagna.nome', read_only=True)
    avatar_url = serializers.SerializerMethodField()
    qrcode_id = serializers.SerializerMethodField()
    qrcode_testo = serializers.SerializerMethodField()
    carriere_membership = serializers.SerializerMethodField()
    risorse_pool_ui = serializers.SerializerMethodField()
    abilita_possedute = serializers.SerializerMethodField()
    infusioni_possedute = serializers.SerializerMethodField()
    tessiture_possedute = serializers.SerializerMethodField()
    cerimoniali_posseduti = serializers.SerializerMethodField()
    razza_abilita = serializers.SerializerMethodField()
    scheda_modifica_libera = serializers.SerializerMethodField()
    punteggi_base = serializers.JSONField(read_only=True)
    modelli_aura = ModelloAuraSerializer(many=True, read_only=True)
    can_edit_razza = serializers.SerializerMethodField()
    movimenti_credito = CreditoMovimentoSerializer(many=True, read_only=True)
    movimenti_pc = PuntiCaratteristicaMovimentoListSerializer(many=True, read_only=True)
    crediti_corrente = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    crediti_deposito = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    tipologia = serializers.PrimaryKeyRelatedField(
        queryset=TipologiaPersonaggio.objects.all(), required=False
    )
    era = serializers.PrimaryKeyRelatedField(
        queryset=Era.objects.filter(attiva=True), allow_null=True, required=False
    )
    prefettura = serializers.PrimaryKeyRelatedField(
        queryset=Prefettura.objects.all(), allow_null=True, required=False
    )
    prefettura_esterna = serializers.BooleanField(required=False)
    prestigio = serializers.IntegerField(required=False, min_value=0)
    punti_luminosi = serializers.IntegerField(required=False, min_value=0)
    punti_oscuri = serializers.IntegerField(required=False, min_value=0)
    punti_grigi = serializers.IntegerField(required=False, min_value=0)
    badge_instafame = serializers.ChoiceField(
        choices=[("", "Nessuno"), ("GOLD", "Gold"), ("DIAMOND", "Diamond"), ("PREMIUM", "Premium")],
        required=False,
        allow_blank=True,
    )
    foto_trucco_url = serializers.SerializerMethodField()
    foto_outfit_url = serializers.SerializerMethodField()
    foto_trucco = serializers.ImageField(required=False, allow_null=True, write_only=True)
    foto_outfit = serializers.ImageField(required=False, allow_null=True, write_only=True)
    social_profile = serializers.SerializerMethodField()
    png_tag_instafame = serializers.BooleanField(required=False)
    png_chiamabile = serializers.BooleanField(required=False)
    png_destinatario_messaggi = serializers.BooleanField(required=False)
    png_pubblica_instafame = serializers.BooleanField(required=False)

    class Meta:
        model = Personaggio
        fields = (
            'id', 'nome', 'testo', 'costume', 'note_master',
            'tipologia', 'tipologia_nome', 'giocante',
            'proprietario', 'proprietario_nome', 'proprietario_username',
            'data_nascita', 'data_morte',
            'crediti', 'crediti_corrente', 'crediti_deposito', 'riserva', 'punti_caratteristica',
            'campagna', 'campagna_nome',
            'era', 'prefettura', 'prefettura_esterna',
            'era_nome', 'prefettura_nome',
            'watch_enabled', 'prestigio', 'badge_instafame',
            'punti_luminosi', 'punti_oscuri', 'punti_grigi',
            'avatar_url', 'qrcode_id', 'qrcode_testo',
            'carriere_membership', 'risorse_pool_ui', 'abilita_possedute',
            'infusioni_possedute', 'tessiture_possedute', 'cerimoniali_posseduti',
            'razza_abilita',
            'scheda_modifica_libera', 'punteggi_base', 'modelli_aura', 'can_edit_razza',
            'movimenti_credito', 'movimenti_pc',
            'oggetti_inventario', 'consumabili', 'eventi_partecipati', 'watch_binding', 'impostazioni_ui',
            'foto_trucco_url', 'foto_outfit_url', 'foto_trucco', 'foto_outfit',
            'social_profile',
            'png_tag_instafame', 'png_chiamabile',
            'png_destinatario_messaggi', 'png_pubblica_instafame',
        )
        read_only_fields = (
            'proprietario', 'proprietario_nome', 'proprietario_username',
            'crediti', 'crediti_corrente', 'crediti_deposito', 'riserva',
            'punti_caratteristica', 'data_nascita',
            'tipologia_nome', 'giocante', 'campagna_nome',
            'era_nome', 'prefettura_nome', 'avatar_url',
            'qrcode_id', 'qrcode_testo', 'carriere_membership',
            'risorse_pool_ui', 'abilita_possedute',
            'infusioni_possedute', 'tessiture_possedute', 'cerimoniali_posseduti',
            'razza_abilita', 'scheda_modifica_libera',
            'punteggi_base', 'modelli_aura', 'can_edit_razza',
            'movimenti_credito', 'movimenti_pc',
        )

    def to_representation(self, instance):
        """Espone saldi economia duale; riserva legacy = deposito."""
        from personaggi.economia_crediti import economia_summary

        data = super().to_representation(instance)
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        summary = economia_summary(instance, user=user)
        data['crediti'] = summary['crediti']
        data['crediti_corrente'] = summary['crediti_corrente']
        data['crediti_deposito'] = summary['crediti_deposito']
        data['riserva'] = summary['crediti_deposito'] or '0.00'
        return data

    def get_can_edit_razza(self, personaggio):
        from .modificabilita import personaggio_scheda_modifica_libera

        if personaggio_scheda_modifica_libera(personaggio):
            return True
        try:
            now = timezone.now()
            return not personaggio.eventi_partecipati.filter(data_inizio__lte=now).exists()
        except Exception:
            return True

    def get_razza_abilita(self, obj):
        """Tratti AIN posseduti con metadati revoca (stesse regole del tab Abilità)."""
        from personaggi.abilita_personaggio_ops import valuta_revoca_abilita
        from personaggi.models import PersonaggioAbilita

        pivots = (
            PersonaggioAbilita.objects.filter(
                personaggio=obj,
                abilita__is_tratto_aura=True,
                abilita__aura_riferimento__sigla='AIN',
            )
            .select_related(
                'abilita',
                'abilita__caratteristica',
                'abilita__caratteristica_2',
                'abilita__aura_riferimento',
            )
            .prefetch_related(
                'abilita__abilita_punteggio_set__punteggio',
            )
            .order_by('abilita__livello_riferimento', 'abilita__nome')
        )
        ctx = {**self.context, 'personaggio': obj}
        out = []
        for pivot in pivots:
            ab = pivot.abilita
            ok, err, _ = valuta_revoca_abilita(obj, ab.id)
            item = AbilitaMasterListSerializer(ab, context=ctx).data
            item['is_modifiable'] = ok
            item['revoca_blocco'] = '' if ok else err
            item['origine'] = pivot.origine
            item['origine_label'] = pivot.get_origine_display()
            out.append(item)
        return out

    def get_abilita_possedute(self, obj):
        pivots = (
            PersonaggioAbilita.objects.filter(personaggio=obj)
            .select_related('abilita')
            .order_by('abilita__nome')
        )
        ctx = {**self.context, 'personaggio': obj}
        return PersonaggioAbilitaStaffSerializer(pivots, many=True, context=ctx).data

    def get_infusioni_possedute(self, obj):
        from personaggi.tecniche_personaggio_ops import serializza_tecniche_possedute

        return serializza_tecniche_possedute(obj, "infusione")

    def get_tessiture_possedute(self, obj):
        from personaggi.tecniche_personaggio_ops import serializza_tecniche_possedute

        return serializza_tecniche_possedute(obj, "tessitura")

    def get_cerimoniali_posseduti(self, obj):
        from personaggi.tecniche_personaggio_ops import serializza_tecniche_possedute

        return serializza_tecniche_possedute(obj, "cerimoniale")

    def get_scheda_modifica_libera(self, obj):
        from personaggi.modificabilita import personaggio_scheda_modifica_libera

        return personaggio_scheda_modifica_libera(obj)

    def get_proprietario_nome(self, obj):
        user = obj.proprietario
        if not user:
            return '—'
        return f"{user.first_name} {user.last_name}".strip() or user.username

    def get_avatar_url(self, obj):
        return _personaggio_avatar_url(obj, self.context.get('request'))

    def get_foto_trucco_url(self, obj):
        return _personaggio_image_field_url(obj, "foto_trucco", self.context.get("request"))

    def get_foto_outfit_url(self, obj):
        return _personaggio_image_field_url(obj, "foto_outfit", self.context.get("request"))

    def get_social_profile(self, obj):
        from social.models import SocialProfile
        from social.serializers import SocialProfileStaffSerializer

        profile, _ = SocialProfile.objects.select_related(
            "personaggio",
            "personaggio__era",
            "personaggio__prefettura",
            "personaggio__prefettura__regione",
            "personaggio__segno_zodiacale",
        ).get_or_create(personaggio=obj)
        return SocialProfileStaffSerializer(profile, context=self.context).data

    def get_qrcode_id(self, obj):
        qr = getattr(obj, '_prefetched_qrcode', None)
        if qr is not None:
            return qr[0].id if qr else None
        from .models import QrCode
        return QrCode.objects.filter(vista_id=obj.pk).values_list('id', flat=True).first()

    def get_qrcode_testo(self, obj):
        qr = getattr(obj, '_prefetched_qrcode', None)
        if qr is not None:
            return qr[0].testo if qr else None
        from .models import QrCode
        return QrCode.objects.filter(vista_id=obj.pk).values_list('testo', flat=True).first()

    def get_carriere_membership(self, obj):
        qs = getattr(obj, 'carriere_membership_active', None)
        if qs is None:
            qs = obj.carriere_membership.filter(data_a__isnull=True).select_related(
                'carriera', 'carica', 'tipo_carriera'
            )
        return PersonaggioCarrieraMembershipStaffSerializer(qs, many=True, context=self.context).data

    def get_risorse_pool_ui(self, obj):
        obj.sync_recuperi_automatici()
        detail = PersonaggioDetailSerializer(obj, context=self.context)
        return detail.get_risorse_pool_ui(obj)

    oggetti_inventario = serializers.SerializerMethodField()
    consumabili = serializers.SerializerMethodField()
    eventi_partecipati = serializers.SerializerMethodField()
    watch_binding = serializers.SerializerMethodField()
    impostazioni_ui = serializers.JSONField(required=False, allow_null=True)

    def get_oggetti_inventario(self, obj):
        from personaggi.models import SLOT_CORPO_CHOICES, Oggetto

        etichette_slot = dict(SLOT_CORPO_CHOICES)
        oggetti = list(obj.get_oggetti().order_by('nome')[:80])
        ids = [oggetto.id for oggetto in oggetti]
        potenziamenti = (
            Oggetto.objects.filter(ospitato_su_id__in=ids).order_by('nome')
            if ids else Oggetto.objects.none()
        )
        per_host = {}
        for pot in potenziamenti:
            per_host.setdefault(pot.ospitato_su_id, []).append({
                'id': pot.id,
                'nome': pot.nome,
                'tipo_oggetto': pot.tipo_oggetto,
            })
        rows = []
        for oggetto in oggetti:
            slot = oggetto.slot_corpo or ''
            rows.append({
                'id': oggetto.id,
                'nome': oggetto.nome,
                'tipo_oggetto': oggetto.tipo_oggetto,
                'slot_corpo': slot,
                'slot_corpo_label': etichette_slot.get(slot, ''),
                'is_equipaggiato': bool(oggetto.is_equipaggiato),
                'potenziamenti': per_host.get(oggetto.id, []),
            })
        return rows

    def get_consumabili(self, obj):
        from personaggi.staff_consumabili import serializza_consumabili_staff

        return serializza_consumabili_staff(obj)

    def get_eventi_partecipati(self, obj):
        eventi = obj.eventi_partecipati.all().order_by('-data_inizio')[:30]
        return [
            {
                'id': ev.id,
                'titolo': ev.titolo,
                'data_inizio': ev.data_inizio.isoformat() if ev.data_inizio else None,
                'data_fine': ev.data_fine.isoformat() if ev.data_fine else None,
            }
            for ev in eventi
        ]

    def get_watch_binding(self, obj):
        from personaggi.models import WatchDeviceBinding
        binding = (
            WatchDeviceBinding.objects.filter(personaggio=obj, is_active=True)
            .order_by('-updated_at')
            .first()
        )
        if not binding:
            return None
        return {
            'id': str(binding.id),
            'device_id': binding.device_id,
            'transport_mode': binding.transport_mode,
            'firmware_version': binding.firmware_version,
            'last_seen_at': binding.last_seen_at.isoformat() if binding.last_seen_at else None,
            'is_active': bool(binding.is_active),
        }


class RegolaTransazioneCategoriaStaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = RegolaTransazioneCategoria
        fields = (
            'id', 'sync_id', 'campagna', 'codice', 'nome', 'ordine',
            'vendibile_giocatori', 'requisiti_gruppo',
            'solo_posseduti', 'trasferimento_copia', 'rispetta_non_insegnabile',
            'pagabile_con_deposito',
            'updated_at',
        )
        read_only_fields = ('id', 'sync_id', 'campagna', 'codice', 'nome', 'ordine', 'updated_at')


class PersonaggioEliminatoStaffSerializer(serializers.ModelSerializer):
    proprietario_nome = serializers.SerializerMethodField()
    tipologia_nome = serializers.CharField(source="tipologia.nome", read_only=True)
    campagna_nome = serializers.CharField(source="campagna.nome", read_only=True)
    proprietario_username = serializers.CharField(source="proprietario.username", read_only=True)

    class Meta:
        model = Personaggio
        fields = (
            "id",
            "nome",
            "proprietario_nome",
            "proprietario_username",
            "tipologia_nome",
            "campagna_nome",
            "eliminato_at",
            "data_nascita",
            "data_morte",
            "crediti",
            "punti_caratteristica",
        )
        read_only_fields = fields

    def get_proprietario_nome(self, obj):
        user = obj.proprietario
        if not user:
            return "—"
        return f"{user.first_name} {user.last_name}".strip() or user.username


class PuntiCaratteristicaMovimentoCreateSerializer(serializers.Serializer):
    importo = serializers.IntegerField()
    descrizione = serializers.CharField(max_length=200)

    def create(self, validated_data):
        return PuntiCaratteristicaMovimento.objects.create(personaggio=self.context['personaggio'], **validated_data)


class RubaSerializer(serializers.Serializer):
    oggetto_id = serializers.PrimaryKeyRelatedField(queryset=Oggetto.objects.all())
    target_personaggio_id = serializers.PrimaryKeyRelatedField(queryset=Personaggio.objects.all())

    def validate(self, data):
        if not data.get('target_personaggio_id').get_oggetti().filter(id=data.get('oggetto_id').id).exists():
            raise serializers.ValidationError("L'oggetto non appartiene al personaggio target.")
        return data

    def save(self):
        obj = self.validated_data['oggetto_id']
        obj.sposta_in_inventario(self.context['richiedente'])
        self.context['richiedente'].aggiungi_log(f"Rubato {obj.nome}")
        self.validated_data['target_personaggio_id'].aggiungi_log(f"Rubato {obj.nome}")
        return obj


class AcquisisciSerializer(serializers.Serializer):
    qrcode_id = serializers.CharField(max_length=20)
    minigioco_session_id = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate(self, data):
        try:
            qr = QrCode.objects.select_related("vista").get(id=str(data.get("qrcode_id")))
            if not qr.vista:
                raise serializers.ValidationError("QrCode vuoto.")
            if qr_logic.qr_usi_esauriti(qr):
                raise serializers.ValidationError("Questo QR ha esaurito gli usi disponibili.")
            self.context["qr_code"] = qr
            v = qr.vista
            if hasattr(v, "oggetto"):
                item = v.oggetto
            elif hasattr(v, "attivata"):
                item = v.attivata
            elif hasattr(v, "infusione"):
                item = v.infusione
            elif hasattr(v, "tessitura"):
                item = v.tessitura
            elif hasattr(v, "cerimoniale"):
                item = v.cerimoniale
            else:
                raise serializers.ValidationError(
                    "Questo QR non supporta l'acquisizione da questa azione (es. manifesto, inventario, innesco timer)."
                )
            self.context["item"] = item
            # Non bypassare il gate minigioco: l'acquisizione è un POST separato dalla GET scan.
            from personaggi import qr_minigioco

            gate = qr_minigioco.check_gate_minigioco(
                qr_code=qr,
                personaggio=self.context.get("richiedente"),
                bypass_session_id=data.get("minigioco_session_id") or None,
            )
            blocco = qr_minigioco.messaggio_blocco_gate_minigioco(gate)
            if blocco:
                raise serializers.ValidationError(blocco)
            if isinstance(item, Oggetto):
                ok, msg = qr_logic.oggetto_puo_essere_acquisito_da_qr(self.context["richiedente"], item)
                if not ok:
                    raise serializers.ValidationError(msg)
            pg = self.context.get("richiedente")
            # Tecniche già possedute: non consumare usi del QR
            if pg is not None:
                if isinstance(item, Infusione) and pg.infusioni_possedute.filter(pk=item.pk).exists():
                    raise serializers.ValidationError("Possiedi già questa infusione.")
                if isinstance(item, Tessitura) and pg.tessiture_possedute.filter(pk=item.pk).exists():
                    raise serializers.ValidationError("Possiedi già questa tessitura.")
                if isinstance(item, Cerimoniale) and pg.cerimoniali_posseduti.filter(pk=item.pk).exists():
                    raise serializers.ValidationError("Possiedi già questo cerimoniale.")
                if isinstance(item, Attivata) and pg.attivate_possedute.filter(pk=item.pk).exists():
                    raise serializers.ValidationError("Possiedi già questa attivata.")
        except serializers.ValidationError:
            raise
        except QrCode.DoesNotExist:
            raise serializers.ValidationError("QrCode non valido.")
        except Exception:
            raise serializers.ValidationError("QrCode non valido.")
        return data

    def save(self):
        item = self.context["item"]
        pg = self.context["richiedente"]
        qr = self.context["qr_code"]
        with transaction.atomic():
            # select_related(vista) + FOR UPDATE non supportato su FK nullable (outer join).
            qr = QrCode.objects.select_for_update().get(pk=qr.pk)
            if not qr.vista_id or qr_logic.qr_usi_esauriti(qr):
                raise serializers.ValidationError("QrCode non più disponibile.")

            svuota = qr_logic.qr_deve_svuotarsi_dopo_uso(qr)
            consegnato = item

            if isinstance(item, Oggetto):
                if svuota:
                    # Ultimo uso (o usi_max=1): sposta l'istanza collegata
                    item.sposta_in_inventario(pg)
                    consegnato = item
                else:
                    # Usi rimanenti / illimitati: clona, lascia il template sul QR
                    clone = qr_logic.clona_oggetto_per_multi_uso_qr(item)
                    clone.sposta_in_inventario(pg)
                    consegnato = clone
            elif isinstance(item, Attivata):
                pg.attivate_possedute.add(item)
            elif isinstance(item, Infusione):
                pg.infusioni_possedute.add(item)
            elif isinstance(item, Tessitura):
                pg.tessiture_possedute.add(item)
            elif isinstance(item, Cerimoniale):
                pg.cerimoniali_posseduti.add(item)

            qr_logic.consuma_uso_qr(qr, svuota_vista=True)
        return consegnato


class GruppoSerializer(serializers.ModelSerializer):
    nome = serializers.SerializerMethodField()

    class Meta:
        model = Gruppo
        fields = ('id', 'nome', 'chat_permanente')

    def get_nome(self, obj):
        if getattr(obj, "chat_permanente", False) and getattr(obj, "carriera_id", None):
            carriera = getattr(obj, "carriera", None)
            if carriera is not None and getattr(carriera, "nome", None):
                return carriera.nome
        return obj.nome


class MessaggioSerializer(serializers.ModelSerializer):
    mittente = serializers.StringRelatedField(read_only=True)
    mittente_nome = serializers.SerializerMethodField()
    mittente_personaggio_id = serializers.IntegerField(source='mittente_personaggio.id', read_only=True, allow_null=True)
    mittente_personaggio_nome = serializers.SerializerMethodField()
    destinatario_personaggio = serializers.SerializerMethodField()
    destinatario_personaggio_id = serializers.SerializerMethodField()
    destinatario_gruppo = GruppoSerializer(read_only=True)
    letto = serializers.SerializerMethodField()
    mittente_is_staff = serializers.SerializerMethodField()
    mittente_proprietario_nome = serializers.SerializerMethodField()
    mostra_proprietario_giocatore = serializers.BooleanField(read_only=True)
    data_creazione = serializers.DateTimeField(source='data_invio', read_only=True)
    in_risposta_a_id = serializers.IntegerField(source='in_risposta_a.id', read_only=True, allow_null=True)
    risposte_count = serializers.SerializerMethodField()

    class Meta:
        model = Messaggio
        fields = (
            'id', 'mittente', 'mittente_nome', 'mittente_personaggio_id', 'mittente_personaggio_nome',
            'mittente_proprietario_nome', 'mostra_proprietario_giocatore',
            'mittente_is_staff', 'tipo_messaggio', 'titolo', 'testo', 
            'data_invio', 'data_creazione', 'destinatario_personaggio', 'destinatario_personaggio_id',
            'destinatario_gruppo', 'salva_in_cronologia', 'letto', 'letto_staff', 'is_staff_message',
            'crediti_allegati', 'conto_crediti_allegati',
            'crediti_corrente_allegati', 'crediti_deposito_allegati',
            'oggetti_allegati_snapshot',
            'in_risposta_a_id', 'risposte_count'
        )
        read_only_fields = ('mittente', 'data_invio', 'tipo_messaggio')
    
    def get_letto(self, obj):
        """Lettura per il personaggio nel context; in inbox staff vale letto_staff.

        I messaggi allo staff (is_staff_message) non devono usare letto_staff quando
        li sta guardando un personaggio: quel flag è dell'inbox staff, la lettura
        del giocatore sta su LetturaMessaggio.
        """
        personaggio = self.context.get('personaggio')
        if personaggio is not None:
            if (
                obj.mittente_personaggio_id
                and obj.mittente_personaggio_id == personaggio.id
                and (
                    obj.tipo_messaggio in (Messaggio.TIPO_GRUPPO, Messaggio.TIPO_STAFF)
                    or obj.is_staff_message
                )
            ):
                return True
            if hasattr(obj, 'is_letto_db'):
                return bool(obj.is_letto_db)
            from personaggi.models import LetturaMessaggio
            return LetturaMessaggio.objects.filter(
                messaggio=obj, personaggio=personaggio, letto=True
            ).exists()
        if obj.is_staff_message or obj.tipo_messaggio == Messaggio.TIPO_STAFF:
            return bool(obj.letto_staff)
        if hasattr(obj, 'is_letto_db'):
            return bool(obj.is_letto_db)
        return False
    
    def get_destinatario_personaggio_id(self, obj):
        return obj.destinatario_personaggio_id

    def get_destinatario_personaggio(self, obj):
        if not obj.destinatario_personaggio:
            return None
        from social.display_names import social_display_name
        return social_display_name(obj.destinatario_personaggio)

    def get_mittente_personaggio_nome(self, obj):
        if not obj.mittente_personaggio:
            return None
        from social.display_names import social_display_name
        return social_display_name(obj.mittente_personaggio)

    def get_mittente_nome(self, obj):
        if obj.mittente_personaggio:
            from social.display_names import social_display_name
            return social_display_name(obj.mittente_personaggio)
        if obj.mittente:
            if obj.mittente.is_staff:
                return "Staff"
            return obj.mittente.username
        return None
    
    def get_mittente_is_staff(self, obj):
        if obj.mittente:
            return obj.mittente.is_staff
        return False

    def _viewer_may_see_proprietario(self, obj):
        if obj.mostra_proprietario_giocatore:
            return True
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser or user.is_staff:
            return True
        from personaggi.views import _is_campaign_staffer
        return _is_campaign_staffer(user, obj.campagna)

    def _proprietario_display_name(self, obj):
        user = None
        if obj.mittente_personaggio_id:
            prop = getattr(obj.mittente_personaggio, 'proprietario', None)
            user = prop
        if not user and obj.mittente_id:
            user = obj.mittente
        if not user:
            return None
        full = f"{user.first_name or ''} {user.last_name or ''}".strip()
        return full or user.username

    def get_mittente_proprietario_nome(self, obj):
        if not self._viewer_may_see_proprietario(obj):
            return None
        return self._proprietario_display_name(obj)
    
    def get_risposte_count(self, obj):
        return obj.risposte.count()


class ConversazioneSerializer(serializers.Serializer):
    """Serializer per raggruppare messaggi in conversazioni thread-style"""
    conversazione_id = serializers.IntegerField()
    partecipanti = serializers.ListField(child=serializers.DictField())
    ultimo_messaggio = serializers.DateTimeField()
    messaggi = MessaggioSerializer(many=True)
    non_letti = serializers.IntegerField()


class MessaggioBroadcastCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Messaggio
        fields = ('titolo', 'testo', 'salva_in_cronologia')


class ModelloAuraRequisitoDoppiaSerializer(serializers.ModelSerializer):
    requisito = PunteggioSmallSerializer(read_only=True)

    class Meta:
        model = ModelloAuraRequisitoDoppia
        fields = ('requisito', 'valore')


class ModelloAuraRequisitoCarattSerializer(serializers.ModelSerializer):
    requisito = PunteggioSmallSerializer(read_only=True)

    class Meta:
        model = ModelloAuraRequisitoCaratt
        fields = ('requisito', 'valore')


class ModelloAuraRequisitoMattoneSerializer(serializers.ModelSerializer):
    requisito = PunteggioSmallSerializer(read_only=True)

    class Meta:
        model = ModelloAuraRequisitoMattone
        fields = ('requisito', 'valore')


class PersonaggioAutocompleteSerializer(serializers.ModelSerializer):
    slots_occupati = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField() # <--- NUOVO CAMPO
    nome = serializers.SerializerMethodField()
    chiamabile = serializers.SerializerMethodField()

    class Meta:
        model = Personaggio
        fields = ('id', 'nome', 'slots_occupati', 'is_mine', 'chiamabile') # <--- AGGIUNTO QUI

    def get_chiamabile(self, obj):
        from personaggi.png_presenza_social import CAMPO_CHIAMATA, funzione_social_abilitata

        return funzione_social_abilitata(obj, CAMPO_CHIAMATA)

    def get_nome(self, obj):
        from social.display_names import social_display_name
        return social_display_name(obj)

    def get_slots_occupati(self, obj):
        # Recupera slot occupati (già discusso precedentemente)
        return list(Oggetto.objects.filter(
            tracciamento_inventario__inventario=obj,
            tracciamento_inventario__data_fine__isnull=True,
            slot_corpo__isnull=False
        ).exclude(slot_corpo='').values_list('slot_corpo', flat=True))

    def get_is_mine(self, obj):
        # Verifica se il personaggio appartiene all'utente che fa la richiesta
        request = self.context.get('request')
        if request and request.user:
            return obj.proprietario == request.user
        return False


class MessaggioCreateSerializer(serializers.ModelSerializer):
    destinatario_id = serializers.PrimaryKeyRelatedField(
        queryset=Personaggio.objects.all(), source='destinatario_personaggio', write_only=True, required=False, allow_null=True
    )
    is_staff_message = serializers.BooleanField(required=False, default=False)
    mittente_personaggio_id = serializers.PrimaryKeyRelatedField(
        queryset=Personaggio.objects.all(), source='mittente_personaggio', write_only=True, required=False, allow_null=True
    )
    crediti_da_inviare = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, min_value=0, default=0
    )
    conto_crediti = serializers.ChoiceField(
        choices=["CORRENTE", "DEPOSITO"],
        required=False,
        default="CORRENTE",
    )
    crediti_corrente_da_inviare = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, min_value=0, default=0
    )
    crediti_deposito_da_inviare = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, min_value=0, default=0
    )
    mostra_proprietario_giocatore = serializers.BooleanField(required=False, allow_null=True, default=None)
    oggetti_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        allow_empty=True,
        default=list,
    )

    class Meta:
        model = Messaggio
        fields = (
            'destinatario_id',
            'titolo',
            'testo',
            'is_staff_message',
            'mittente_personaggio_id',
            'mostra_proprietario_giocatore',
            'crediti_da_inviare',
            'conto_crediti',
            'crediti_corrente_da_inviare',
            'crediti_deposito_da_inviare',
            'oggetti_ids',
        )

    def create(self, validated_data):
        validated_data.pop('crediti_da_inviare', None)
        validated_data.pop('conto_crediti', None)
        validated_data.pop('crediti_corrente_da_inviare', None)
        validated_data.pop('crediti_deposito_da_inviare', None)
        validated_data.pop('oggetti_ids', None)
        validated_data['mittente'] = self.context['request'].user
        campagna = None
        mittente_pg = validated_data.get('mittente_personaggio')
        destinatario_pg = validated_data.get('destinatario_personaggio')
        if mittente_pg:
            campagna = mittente_pg.campagna
        elif destinatario_pg:
            campagna = destinatario_pg.campagna
        if not campagna:
            campagna = Campagna.objects.filter(slug="kor35").first() or Campagna.objects.filter(is_default=True).first()
        if campagna:
            validated_data['campagna'] = campagna
        
        # Staff → PG: inbox del giocatore (INDV). PG → staff: tipo STAFF (posta staff).
        if validated_data.get('is_staff_message') and validated_data.get('destinatario_personaggio'):
            validated_data['tipo_messaggio'] = Messaggio.TIPO_INDIVIDUALE
        elif validated_data.get('is_staff_message'):
            validated_data['tipo_messaggio'] = Messaggio.TIPO_STAFF
        else:
            validated_data['tipo_messaggio'] = Messaggio.TIPO_INDIVIDUALE
            
        return super().create(validated_data)
    
class RichiestaAssemblaggioSerializer(serializers.ModelSerializer):
    committente_nome = serializers.CharField(source='committente.nome', read_only=True)
    artigiano_nome = serializers.CharField(source='artigiano.nome', read_only=True)
    
    host_nome = serializers.CharField(source='oggetto_host.nome', read_only=True)
    componente_nome = serializers.CharField(source='componente.nome', read_only=True)
    infusione_nome = serializers.CharField(source='infusione.nome', read_only=True) # Nuovo
    
    tipo_display = serializers.CharField(source='get_tipo_operazione_display', read_only=True)
    
    slot_destinazione = serializers.CharField(read_only=True)
    forgiatura_nome = serializers.CharField(source='forgiatura_target.infusione.nome', read_only=True)

    class Meta:
        model = RichiestaAssemblaggio
        fields = [
            'id', 
            'committente', 'committente_nome', 
            'artigiano', 'artigiano_nome', 
            'oggetto_host', 'host_nome',
            'componente', 'componente_nome',
            'infusione', 'infusione_nome',
            'tipo_operazione', 'tipo_display',
            'offerta_crediti', 'stato', 'data_creazione',
            'forgiatura_target', 'forgiatura_nome', 'slot_destinazione'
        ]
        
# personaggi/serializers.py

class ClasseOggettoSerializer(serializers.ModelSerializer):
    # Restituisce la lista di ID delle caratteristiche permesse per le MOD
    mod_allowed_ids = serializers.SerializerMethodField()
    
    # Restituisce la lista di ID delle caratteristiche permesse per le MATERIE
    materia_allowed_ids = serializers.SerializerMethodField()

    class Meta:
        model = ClasseOggetto
        fields = ['id', 'nome', 'max_mod_totali', 'limitazioni_mod', 'mattoni_materia_permessi', 'mod_allowed_ids', 'materia_allowed_ids']

    def get_mod_allowed_ids(self, obj):
        # Recupera gli ID delle caratteristiche dalla relazione ManyToMany 'limitazioni_mod'
        return list(obj.limitazioni_mod.values_list('id', flat=True))

    def get_materia_allowed_ids(self, obj):
        # Recupera gli ID delle caratteristiche dalla relazione 'mattoni_materia_permessi'
        return list(obj.mattoni_materia_permessi.values_list('id', flat=True))
    
    
# personaggi/serializers.py (Aggiungi in fondo)

class StatoTimerSerializer(serializers.ModelSerializer):
    """Serializza lo stato attivo includendo i dati della tipologia"""
    nome = serializers.CharField(source='tipologia.nome', read_only=True)
    alert_suono = serializers.BooleanField(source='tipologia.alert_suono', read_only=True)
    notifica_push = serializers.BooleanField(source='tipologia.notifica_push', read_only=True)
    messaggio_in_app = serializers.BooleanField(source='tipologia.messaggio_in_app', read_only=True)

    class Meta:
        model = StatoTimerAttivo
        fields = ['id', 'nome', 'data_fine', 'alert_suono', 'notifica_push', 'messaggio_in_app']


class OggettoBaseStatisticaBaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = OggettoBaseStatisticaBase
        fields = ['statistica', 'valore_base']
        validators = []
        
    def to_representation(self, instance):
        rep = super().to_representation(instance)
        rep['statistica'] = StatisticaSerializer(instance.statistica).data
        return rep

class OggettoBaseModificatoreSerializer(serializers.ModelSerializer):
    class Meta:
        model = OggettoBaseModificatore
        fields = ['statistica', 'valore', 'tipo_modificatore', 'solo_oggetto_ospitante']
        validators = []
        
    def to_representation(self, instance):
        rep = super().to_representation(instance)
        rep['statistica'] = StatisticaSerializer(instance.statistica).data
        return rep

        
class MasterOggettoMixin:
    """Mixin per gestire i dati nidificati di Oggetti e Oggetti Base"""
    
    def handle_nested_data(self, instance, components=None, stats_base=None, stats_mod=None):
        # 1. Gestione Componenti (Caratteristiche) - solo per Oggetto istanza
        if components is not None:
            instance.componenti.all().delete()
            for comp in components:
                instance.componenti.create(**comp)

        # 2. Gestione Statistiche Base
        if stats_base is not None:
            # Determina il set corretto in base al modello (Oggetto o OggettoBase)
            related_name = 'oggettostatisticabase_set' if hasattr(instance, 'oggettostatisticabase_set') else 'oggettobasestatisticabase_set'
            getattr(instance, related_name).all().delete()
            for s in stats_base:
                getattr(instance, related_name).create(**s)

        # 3. Gestione Modificatori/Statistiche
        if stats_mod is not None:
            related_name = 'oggettostatistica_set' if hasattr(instance, 'oggettostatistica_set') else 'oggettobasemodificatore_set'
            getattr(instance, related_name).all().delete()
            for m in stats_mod:
                # Estraiamo i campi M2M se presenti (solo su Oggetto istanza)
                aure = m.pop('limit_a_aure', [])
                elementi = m.pop('limit_a_elementi', [])
                
                new_mod = getattr(instance, related_name).create(**m)
                
                # Applica relazioni Many-to-Many se l'oggetto le supporta
                if hasattr(new_mod, 'limit_a_aure') and aure:
                    new_mod.limit_a_aure.set(aure)
                if hasattr(new_mod, 'limit_a_elementi') and elementi:
                    new_mod.limit_a_elementi.set(elementi)

# SERIALIZZATORE COMPLETO PER EDIT OGGETTO (ISTANZA)

class OggettoComponenteEditorSerializer(serializers.ModelSerializer):
    class Meta:
        model = OggettoCaratteristica
        fields = ['caratteristica', 'valore']

class OggettoFullEditorSerializer(serializers.ModelSerializer, MasterOggettoMixin):
    componenti = OggettoComponenteEditorSerializer(many=True, required=False)
    statistiche_base = OggettoStatisticaBaseSerializer(many=True, required=False, source='oggettostatisticabase_set')
    statistiche = OggettoStatisticaSerializer(many=True, required=False, source='oggettostatistica_set')
    sezioni_condizionali = OggettoSezioneCondizionaleSerializer(many=True, required=False)
    bonus_caratteristica_contestuali = BonusCaratteristicaContestualeEditorSerializer(many=True, required=False)
    abilita_conferite = AbilitaConferitaEditorSerializer(many=True, required=False)

    class Meta:
        model = Oggetto
        fields = '__all__'

    def to_representation(self, instance):
        rep = super().to_representation(instance)
        rep['aura'] = PunteggioSmallSerializer(instance.aura).data if instance.aura else None
        rep['classe_oggetto'] = {
            'id': instance.classe_oggetto.id,
            'nome': instance.classe_oggetto.nome,
        } if instance.classe_oggetto else None
        rep['classe_oggetto_nome'] = instance.classe_oggetto.nome if instance.classe_oggetto else ''
        rep['sezioni_condizionali'] = OggettoSezioneCondizionaleSerializer(
            instance.sezioni_condizionali.order_by('ordine', 'created_at'), many=True
        ).data
        rep.update(_qr_fields_for_avista(instance))
        return rep

    @transaction.atomic
    def create(self, validated_data):
        comp = validated_data.pop('componenti', [])
        s_base = validated_data.pop('oggettostatisticabase_set', [])
        s_mod = validated_data.pop('oggettostatistica_set', [])
        sezioni = validated_data.pop('sezioni_condizionali', [])
        bonus, conferite = _pop_effetti_contestuali(validated_data, con_abilita=True)
        
        instance = Oggetto.objects.create(**validated_data)
        self.handle_nested_data(instance, components=comp, stats_base=s_base, stats_mod=s_mod)
        self._sync_sezioni(instance, sezioni)
        _apply_effetti_contestuali(instance, bonus, conferite, "oggetto")
        return instance

    @transaction.atomic
    def update(self, instance, validated_data):
        comp = validated_data.pop('componenti', None)
        s_base = validated_data.pop('oggettostatisticabase_set', None)
        s_mod = validated_data.pop('oggettostatistica_set', None)
        sezioni = validated_data.pop('sezioni_condizionali', None)
        bonus, conferite = _pop_effetti_contestuali(validated_data, con_abilita=True)
        
        instance = super().update(instance, validated_data)
        self.handle_nested_data(instance, components=comp, stats_base=s_base, stats_mod=s_mod)
        self._sync_sezioni(instance, sezioni)
        _apply_effetti_contestuali(instance, bonus, conferite, "oggetto")
        return instance

    def _sync_sezioni(self, instance, sezioni):
        from .sezioni_condizionali import sync_sezioni_nested
        sync_sezioni_nested(
            instance,
            sezioni,
            sezione_model=OggettoSezioneCondizionale,
            base_model=OggettoSezioneStatisticaBase,
            mod_model=OggettoSezioneStatistica,
            parent_fk_name='oggetto',
        )

# SERIALIZZATORE COMPLETO PER EDIT OGGETTO BASE (TEMPLATE)
class OggettoBaseFullEditorSerializer(serializers.ModelSerializer, MasterOggettoMixin):
    statistiche_base = OggettoBaseStatisticaBaseSerializer(many=True, required=False, source='oggettobasestatisticabase_set')
    statistiche_modificatori = OggettoBaseModificatoreSerializer(many=True, required=False, source='oggettobasemodificatore_set')
    bonus_caratteristica_contestuali = BonusCaratteristicaContestualeEditorSerializer(many=True, required=False)
    abilita_conferite = AbilitaConferitaEditorSerializer(many=True, required=False)

    class Meta:
        model = OggettoBase
        fields = '__all__'

    def to_representation(self, instance):
        rep = super().to_representation(instance)
        rep['classe_oggetto'] = {
            'id': instance.classe_oggetto.id,
            'nome': instance.classe_oggetto.nome,
        } if instance.classe_oggetto else None
        rep['classe_oggetto_nome'] = instance.classe_oggetto.nome if instance.classe_oggetto else ''
        rep.update(_qr_fields_for_avista(instance))
        return rep

    @transaction.atomic
    def create(self, validated_data):
        s_base = validated_data.pop('oggettobasestatisticabase_set', [])
        s_mod = validated_data.pop('oggettobasemodificatore_set', [])
        bonus, conferite = _pop_effetti_contestuali(validated_data, con_abilita=True)
        
        instance = OggettoBase.objects.create(**validated_data)
        self.handle_nested_data(instance, stats_base=s_base, stats_mod=s_mod)
        _apply_effetti_contestuali(instance, bonus, conferite, "oggetto_base")
        return instance

    @transaction.atomic
    def update(self, instance, validated_data):
        s_base = validated_data.pop('oggettobasestatisticabase_set', None)
        s_mod = validated_data.pop('oggettobasemodificatore_set', None)
        bonus, conferite = _pop_effetti_contestuali(validated_data, con_abilita=True)
        
        instance = super().update(instance, validated_data)
        self.handle_nested_data(instance, stats_base=s_base, stats_mod=s_mod)
        _apply_effetti_contestuali(instance, bonus, conferite, "oggetto_base")
        return instance
    
# --- SERIALIZERS PER EDITOR STAFF ABILITÀ ---

class AbilitaTierEditorSerializer(serializers.ModelSerializer):
    class Meta:
        model = abilita_tier
        fields = ['tabella', 'ordine'] 
        read_only_fields = ['abilita'] # Fondamentale per la creazione

class AbilitaRequisitoEditorSerializer(serializers.ModelSerializer):
    class Meta:
        model = abilita_requisito
        fields = ['requisito', 'valore']
        read_only_fields = ['abilita'] # Fondamentale

class AbilitaPunteggioEditorSerializer(serializers.ModelSerializer):
    class Meta:
        model = abilita_punteggio
        fields = ['punteggio', 'valore']
        read_only_fields = ['abilita'] # Fondamentale

class AbilitaPunteggioDipendenteEditorSerializer(serializers.ModelSerializer):
    class Meta:
        model = abilita_punteggio_dipendente
        fields = ['punteggio_target', 'incremento', 'ogni_x', 'punteggio_sorgente', 'richiede_pesanti_una_mano']
        read_only_fields = ['abilita']

class AbilitaPrerequisitoEditorSerializer(serializers.ModelSerializer):
    class Meta:
        model = abilita_prerequisito
        fields = ['prerequisito']
        read_only_fields = ['abilita'] # Fondamentale

class AbilitaStatisticaEditorSerializer(serializers.ModelSerializer):
    class Meta:
        model = AbilitaStatistica
        fields = '__all__'
        read_only_fields = ['abilita'] # FIX ERRORE "Campo obbligatorio"
        validators = [] 


class AbilitaFormulaRuleEditorSerializer(serializers.ModelSerializer):
    class Meta:
        model = AbilitaFormulaRule
        fields = "__all__"
        read_only_fields = ["abilita"]
        validators = []

class AbilitaFullEditorSerializer(serializers.ModelSerializer):
    """
    Serializer completo per CRUD Abilità lato Staff.
    Gestisce salvataggio atomico di tutte le inlines.
    """
    tiers = AbilitaTierEditorSerializer(source='abilita_tier_set', many=True, required=False)
    requisiti = AbilitaRequisitoEditorSerializer(source='abilita_requisito_set', many=True, required=False)
    punteggi_assegnati = AbilitaPunteggioEditorSerializer(source='abilita_punteggio_set', many=True, required=False)
    punteggi_dipendenti = AbilitaPunteggioDipendenteEditorSerializer(many=True, required=False)
    prerequisiti = AbilitaPrerequisitoEditorSerializer(source='abilita_prerequisiti', many=True, required=False)
    statistiche = AbilitaStatisticaEditorSerializer(source='abilitastatistica_set', many=True, required=False)
    formula_rules = AbilitaFormulaRuleEditorSerializer(many=True, required=False)
    bonus_caratteristica_contestuali = BonusCaratteristicaContestualeEditorSerializer(many=True, required=False)

    class Meta:
        model = Abilita
        fields = '__all__'

    def to_representation(self, instance):
        rep = super().to_representation(instance)
        rep['aura_riferimento'] = PunteggioSmallSerializer(instance.aura_riferimento).data if instance.aura_riferimento else None
        rep['aura_creazione'] = PunteggioSmallSerializer(instance.aura_creazione).data if instance.aura_creazione else None
        return rep

    @transaction.atomic
    def create(self, validated_data):
        tiers_data = validated_data.pop('abilita_tier_set', [])
        req_data = validated_data.pop('abilita_requisito_set', [])
        punt_data = validated_data.pop('abilita_punteggio_set', [])
        punt_dep_data = validated_data.pop('punteggi_dipendenti', [])
        pre_data = validated_data.pop('abilita_prerequisiti', [])
        stat_data = validated_data.pop('abilitastatistica_set', [])
        formula_rules_data = validated_data.pop('formula_rules', [])
        bonus, _conferite = _pop_effetti_contestuali(validated_data, con_abilita=False)

        abilita = Abilita.objects.create(**validated_data)
        self._save_inlines(abilita, tiers_data, req_data, punt_data, punt_dep_data, pre_data, stat_data, formula_rules_data)
        _apply_effetti_contestuali(abilita, bonus, None, "abilita")
        return abilita

    @transaction.atomic
    def update(self, instance, validated_data):
        tiers_data = validated_data.pop('abilita_tier_set', None)
        req_data = validated_data.pop('abilita_requisito_set', None)
        punt_data = validated_data.pop('abilita_punteggio_set', None)
        punt_dep_data = validated_data.pop('punteggi_dipendenti', None)
        pre_data = validated_data.pop('abilita_prerequisiti', None)
        stat_data = validated_data.pop('abilitastatistica_set', None)
        formula_rules_data = validated_data.pop('formula_rules', None)
        bonus, _conferite = _pop_effetti_contestuali(validated_data, con_abilita=False)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        self._save_inlines(instance, tiers_data, req_data, punt_data, punt_dep_data, pre_data, stat_data, formula_rules_data)
        _apply_effetti_contestuali(instance, bonus, None, "abilita")
        return instance

    def _save_inlines(self, instance, tiers, reqs, punts, punt_deps, pres, stats, formula_rules):
        # 1. Tiers
        if tiers is not None:
            instance.abilita_tier_set.all().delete()
            for item in tiers:
                abilita_tier.objects.create(abilita=instance, **item)

        # 2. Requisiti
        if reqs is not None:
            instance.abilita_requisito_set.all().delete()
            for item in reqs:
                abilita_requisito.objects.create(abilita=instance, **item)

        # 3. Punteggi Assegnati
        if punts is not None:
            instance.abilita_punteggio_set.all().delete()
            for item in punts:
                abilita_punteggio.objects.create(abilita=instance, **item)

        # 4. Punteggi Dipendenti
        if punt_deps is not None:
            instance.punteggi_dipendenti.all().delete()
            for item in punt_deps:
                abilita_punteggio_dipendente.objects.create(abilita=instance, **item)

        # 5. Prerequisiti
        if pres is not None:
            instance.abilita_prerequisiti.all().delete()
            for item in pres:
                abilita_prerequisito.objects.create(abilita=instance, **item)

        # 6. Statistiche
        if stats is not None:
            instance.abilitastatistica_set.all().delete()
            for item in stats:
                aure = item.pop('limit_a_aure', [])
                elementi = item.pop('limit_a_elementi', [])
                classi = item.pop('classi_oggetto_conteggio', [])
                new_stat = AbilitaStatistica.objects.create(abilita=instance, **item)
                if aure: new_stat.limit_a_aure.set(aure)
                if elementi: new_stat.limit_a_elementi.set(elementi)
                if classi: new_stat.classi_oggetto_conteggio.set(classi)

        # 7. Regole semantiche formula
        if formula_rules is not None:
            instance.formula_rules.all().delete()
            for item in formula_rules:
                AbilitaFormulaRule.objects.create(abilita=instance, **item)
                
# SSO per OSSN 

class SSOUserSerializer(serializers.ModelSerializer):
    """Profilo utente corrente (token). Include flag staff per allineare la UI al backend."""

    class Meta:
        model = User
        fields = ('id', 'username', 'email', 'first_name', 'last_name', 'is_staff', 'is_superuser')
        
        
# Serializers per tabelle

class AbilitaSimpleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Abilita
        fields = ['id', 'nome']


class AbilitaStaffListSerializer(serializers.ModelSerializer):
    """Serializer leggero per la lista staff delle abilita."""
    aura_riferimento = PunteggioSmallSerializer(read_only=True)

    class Meta:
        model = Abilita
        fields = [
            'id',
            'sync_id',
            'nome',
            'costo_pc',
            'costo_crediti',
            'is_tratto_aura',
            'nascondi_in_scheda_abilita',
            'aura_riferimento',
            'livello_riferimento',
        ]

class AbilitaTierSerializer(serializers.ModelSerializer):
    """Gestisce la relazione intermedia (abilita_tier)"""
    abilita_id = serializers.IntegerField(source='abilita.id')
    abilita_nome = serializers.CharField(source='abilita.nome', read_only=True)

    class Meta:
        model = abilita_tier
        fields = ['id', 'abilita_id', 'abilita_nome', 'ordine']

class TierStaffSerializer(serializers.ModelSerializer):
    abilita_collegate = serializers.SerializerMethodField()
    abilita_count = serializers.IntegerField(read_only=True)
    caratteristiche_visibili = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Punteggio.objects.filter(tipo='CA'),
        required=False,
    )
    caratteristiche_visibili_dettaglio = serializers.SerializerMethodField()

    class Meta:
        model = Tier
        fields = [
            'id',
            'nome',
            'tipo',
            'descrizione',
            'caratteristiche_visibili',
            'caratteristiche_visibili_dettaglio',
            'abilita_collegate',
            'abilita_count',
        ]

    def get_abilita_collegate(self, obj):
        # CORRETTO: Filtra su 'tabella' (il nome del campo FK in abilita_tier)
        qs = abilita_tier.objects.filter(tabella=obj).order_by('ordine')
        return AbilitaTierSerializer(qs, many=True).data

    def create(self, validated_data):
        # Gestione custom per salvare le relazioni se passate, 
        # ma spesso è più facile gestire le relazioni in un secondo step o con logica separata.
        # Qui salvo solo il tier base, le abilità le gestiremo separatamente o nel frontend
        # inviando una lista. Per semplicità, qui creo il Tier.
        caratteristiche = validated_data.pop('caratteristiche_visibili', [])
        self._validate_characteristics_count(validated_data.get('tipo'), len(caratteristiche))
        tier = super().create(validated_data)
        if caratteristiche:
            tier.caratteristiche_visibili.set(caratteristiche)
        return tier

    def update(self, instance, validated_data):
        caratteristiche = validated_data.pop('caratteristiche_visibili', None)
        tipo = validated_data.get('tipo', instance.tipo)
        if caratteristiche is not None:
            self._validate_characteristics_count(tipo, len(caratteristiche))
        tier = super().update(instance, validated_data)
        if caratteristiche is not None:
            tier.caratteristiche_visibili.set(caratteristiche)
        return tier

    def get_caratteristiche_visibili_dettaglio(self, obj):
        return list(
            obj.caratteristiche_visibili.all()
            .order_by('ordine', 'nome')
            .values('id', 'nome', 'sigla', 'colore', 'ordine')
        )

    def _validate_characteristics_count(self, tipo, count):
        if tipo in ('T1', 'T2') and count > 1:
            raise serializers.ValidationError({'caratteristiche_visibili': 'I Tier 1/2 possono avere al massimo 1 caratteristica.'})
        if tipo == 'T3' and count > 2:
            raise serializers.ValidationError({'caratteristiche_visibili': 'I Tier 3 possono avere al massimo 2 caratteristiche.'})
        if tipo == 'T4' and count > 4:
            raise serializers.ValidationError({'caratteristiche_visibili': 'I Tier 4 possono avere al massimo 4 caratteristiche.'})
    
class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(required=True)
    new_password = serializers.CharField(required=True)

    def validate_old_password(self, value):
        user = self.context['request'].user
        if not user.check_password(value):
            raise serializers.ValidationError("La vecchia password non è corretta.")
        return value

    def validate_new_password(self, value):
        # Qui puoi aggiungere validatori di complessità se vuoi
        if len(value) < 8:
            raise serializers.ValidationError("La password deve essere di almeno 8 caratteri.")
        return value