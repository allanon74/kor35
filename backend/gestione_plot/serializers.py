from rest_framework import serializers
from django.contrib.auth import get_user_model
from .models import (
    Evento, EventoIscrizioneOpzione, EventoPastoInGame, EventoVocePortare, GiornoEvento, PaginaRegolamento, Quest,
    MostroTemplate, AttaccoTemplate,
    QuestMostro, PngAssegnato, QuestVista, StaffOffGame,
    QuestFase, QuestTask, WikiImmagine, WikiTierWidget, WikiTierCollectionWidget, WikiButtonWidget, WikiButton,
    WikiMattoniWidget,
    ConfigurazioneSito, LinkSocial,
    ManualePdf,
    ManualePdfGenerazione,
    ManualePdfBatchJob,
    StaffCompito,
    StaffCompitoAssegnazione,
)
from personaggi.models import (
    Abilita,
    ClasseOggetto,
    ClasseOggettoLimiteMod,
    Dichiarazione,
    Inventario,
    Manifesto,
    Mattone,
    Punteggio,
    QrCode,
    Tabella,
    Tier,
)
from personaggi.serializers import (
    ManifestoSerializer, InventarioSerializer, PersonaggioSerializer,
    AbilitaSerializer, PunteggioSerializer, TabellaSerializer, ModelloAuraSerializer,
    )

User = get_user_model()

class UserShortSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'first_name', 'last_name']

# --- MOSTRI ---

class AttaccoTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = AttaccoTemplate
        # fields = '__all__'
        exclude = ['template']

class MostroTemplateSerializer(serializers.ModelSerializer):
    attacchi = AttaccoTemplateSerializer(many=True, required=False)
    class Meta:
        model = MostroTemplate
        fields = '__all__'
    
    def create(self, validated_data):
        attacchi_data = validated_data.pop('attacchi', [])
        mostro = MostroTemplate.objects.create(**validated_data)
        
        for attacco in attacchi_data:
            if 'id' in attacco: del attacco['id']
            AttaccoTemplate.objects.create(template=mostro, **attacco)
            
        return mostro
    
    def update(self, instance, validated_data):
        attacchi_data = validated_data.pop('attacchi', None)
        
        # Aggiorna i campi standard del mostro
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        # Gestione Attacchi: Se forniti, sostituiamo la lista esistente
        if attacchi_data is not None:
            # Elimina i vecchi
            instance.attacchi.all().delete()
            # Crea i nuovi
            for attacco in attacchi_data:
                if 'id' in attacco: del attacco['id']
                AttaccoTemplate.objects.create(template=instance, **attacco)

        return instance

class QuestMostroSerializer(serializers.ModelSerializer):
    template_details = MostroTemplateSerializer(source='template', read_only=True)
    staffer_details = UserShortSerializer(source='staffer', read_only=True)
    
    class Meta:
        model = QuestMostro
        fields = '__all__'
        extra_kwargs = {
            'punti_vita': {'required': False, 'allow_null': True},
            'armatura': {'required': False, 'allow_null': True},
            'guscio': {'required': False, 'allow_null': True},
        }

# --- PNG E VISTE ---

class PngAssegnatoSerializer(serializers.ModelSerializer):
    personaggio_details = PersonaggioSerializer(source='personaggio', read_only=True)
    staffer_details = UserShortSerializer(source='staffer', read_only=True)

    class Meta:
        model = PngAssegnato
        fields = '__all__'

class QuestVistaSerializer(serializers.ModelSerializer):
    """
    Serializer per QuestVista con supporto completo per tutti i tipi a_vista.
    """
    manifesto_details = ManifestoSerializer(source='manifesto', read_only=True)
    inventario_details = InventarioSerializer(source='inventario', read_only=True)
    personaggio_details = serializers.SerializerMethodField()
    oggetto_details = serializers.SerializerMethodField()
    tessitura_details = serializers.SerializerMethodField()
    infusione_details = serializers.SerializerMethodField()
    cerimoniale_details = serializers.SerializerMethodField()
    negozio_mercante_details = serializers.SerializerMethodField()
    
    class Meta:
        model = QuestVista
        fields = [
            'id', 'quest', 'tipo', 
            'manifesto', 'inventario', 'personaggio', 'oggetto', 
            'tessitura', 'infusione', 'cerimoniale', 'negozio_mercante',
            'qr_code', 
            'manifesto_details', 'inventario_details', 'personaggio_details',
            'oggetto_details', 'tessitura_details', 'infusione_details', 'cerimoniale_details',
            'negozio_mercante_details',
        ]
    
    def get_personaggio_details(self, obj):
        if obj.personaggio:
            from personaggi.serializers import PersonaggioListSerializer
            return PersonaggioListSerializer(obj.personaggio).data
        return None
    
    def get_oggetto_details(self, obj):
        if obj.oggetto:
            # Import minimo per evitare cicli
            return {'id': obj.oggetto.id, 'nome': obj.oggetto.nome}
        return None
    
    def get_tessitura_details(self, obj):
        if obj.tessitura:
            return {'id': obj.tessitura.id, 'nome': obj.tessitura.nome}
        return None
    
    def get_infusione_details(self, obj):
        if obj.infusione:
            return {'id': obj.infusione.id, 'nome': obj.infusione.nome}
        return None
    
    def get_cerimoniale_details(self, obj):
        if obj.cerimoniale:
            return {'id': obj.cerimoniale.id, 'nome': obj.cerimoniale.nome}
        return None

    def get_negozio_mercante_details(self, obj):
        if not obj.negozio_mercante:
            return None
        from personaggi.negozio_mercante_readiness import valuta_prontezza_negozio

        n = obj.negozio_mercante
        return {
            'id': str(n.id),
            'nome': n.nome,
            'tipo_negozio': n.tipo_negozio,
            'attivo': n.attivo,
            'saldo_crediti': int(n.saldo_crediti or 0),
            'qr_code': n.qr_code_id,
            'readiness': valuta_prontezza_negozio(n),
        }

# --- QUEST E EVENTI ---

class StaffOffGameSerializer(serializers.ModelSerializer):
    staffer_details = UserShortSerializer(source='staffer', read_only=True)

    class Meta:
        model = StaffOffGame
        fields = '__all__'

class QuestTaskSerializer(serializers.ModelSerializer):
    staffer_details = UserShortSerializer(source='staffer', read_only=True)
    personaggio_details = PersonaggioSerializer(source='personaggio', read_only=True)
    mostro_details = MostroTemplateSerializer(source='mostro_template', read_only=True)

    class Meta:
        model = QuestTask
        fields = '__all__'

class QuestFaseSerializer(serializers.ModelSerializer):
    tasks = serializers.SerializerMethodField()

    def get_tasks(self, obj):
        tasks_qs = obj.tasks.all()
        if self.context.get("plot_staffer_limited"):
            staff_user_id = self.context.get("plot_staff_user_id")
            tasks_qs = tasks_qs.filter(staffer_id=staff_user_id)
        return QuestTaskSerializer(tasks_qs, many=True, context=self.context).data

    class Meta:
        model = QuestFase
        fields = '__all__'

class QuestSerializer(serializers.ModelSerializer):
    mostri_presenti = QuestMostroSerializer(many=True, read_only=True)
    png_richiesti = PngAssegnatoSerializer(many=True, read_only=True)
    viste_previste = QuestVistaSerializer(many=True, read_only=True)
    staff_offgame = StaffOffGameSerializer(many=True, read_only=True)
    # Aggiungi qui il campo fasi
    fasi = serializers.SerializerMethodField()

    def get_fasi(self, obj):
        fasi_data = QuestFaseSerializer(obj.fasi.all(), many=True, context=self.context).data
        if self.context.get("plot_staffer_limited"):
            return [fase for fase in fasi_data if (fase.get("tasks") or [])]
        return fasi_data

    class Meta:
        model = Quest
        fields = '__all__'

class GiornoEventoSerializer(serializers.ModelSerializer):
    quests = serializers.SerializerMethodField()

    def get_quests(self, obj):
        quests_data = QuestSerializer(obj.quests.all(), many=True, context=self.context).data
        if self.context.get("plot_staffer_limited"):
            return [quest for quest in quests_data if (quest.get("fasi") or [])]
        return quests_data

    class Meta:
        model = GiornoEvento
        fields = '__all__'

class EventoIscrizioneOpzioneSerializer(serializers.ModelSerializer):
    sync_id = serializers.UUIDField(required=False)

    class Meta:
        model = EventoIscrizioneOpzione
        fields = [
            'sync_id', 'nome', 'descrizione', 'costo_euro', 'ordine',
            'scelta_giocatore', 'obbligatoria', 'posti_limite', 'attiva',
        ]


class EventoPastoInGameSerializer(serializers.ModelSerializer):
    sync_id = serializers.UUIDField(required=False)
    nome = serializers.CharField(max_length=160, allow_blank=True, required=False)
    costo_euro = serializers.DecimalField(max_digits=8, decimal_places=2, required=False, default=0)

    class Meta:
        model = EventoPastoInGame
        fields = ['sync_id', 'nome', 'costo_euro', 'ordine', 'attiva']


class EventoVocePortareSerializer(serializers.ModelSerializer):
    portatore_details = UserShortSerializer(source='portatore', read_only=True)

    class Meta:
        model = EventoVocePortare
        fields = [
            'id', 'sync_id', 'evento', 'descrizione', 'portatore', 'portatore_details',
            'ordine', 'a_posto', 'updated_at',
        ]
        read_only_fields = ['id', 'sync_id', 'updated_at']

    def validate_descrizione(self, value):
        text = (value or '').strip()
        if not text:
            raise serializers.ValidationError('Descrizione obbligatoria.')
        return text

    def validate(self, attrs):
        evento = attrs.get('evento') or getattr(self.instance, 'evento', None)
        portatore = attrs.get('portatore', getattr(self.instance, 'portatore', None))
        if 'portatore' in attrs and portatore is None:
            return attrs
        if portatore and evento and not evento.staff_assegnato.filter(pk=portatore.pk).exists():
            raise serializers.ValidationError(
                {'portatore': 'Il master deve essere tra lo staff assegnato all\'evento.'}
            )
        return attrs


def _upsert_iscrizione_opzioni(evento: Evento, opzioni_data: list | None):
    if opzioni_data is None:
        return
    keep_sync_ids = []
    for row in opzioni_data:
        if not isinstance(row, dict):
            continue
        nome = (row.get('nome') or '').strip()
        if not nome:
            continue
        sync_raw = row.get('sync_id')
        instance = None
        if sync_raw:
            instance = EventoIscrizioneOpzione.objects.filter(evento=evento, sync_id=sync_raw).first()
        if instance is None:
            instance = EventoIscrizioneOpzione(evento=evento)
        instance.nome = nome
        instance.descrizione = row.get('descrizione') or ''
        try:
            instance.costo_euro = float(row.get('costo_euro') or 0)
        except (TypeError, ValueError):
            instance.costo_euro = 0
        instance.ordine = int(row.get('ordine') or 0)
        instance.scelta_giocatore = bool(row.get('scelta_giocatore', True))
        instance.obbligatoria = bool(row.get('obbligatoria', False))
        pl = row.get('posti_limite')
        if pl in (None, '', 0, '0'):
            instance.posti_limite = None
        else:
            try:
                instance.posti_limite = max(1, int(pl))
            except (TypeError, ValueError):
                instance.posti_limite = None
        instance.attiva = bool(row.get('attiva', True))
        instance.save()
        keep_sync_ids.append(instance.sync_id)
    EventoIscrizioneOpzione.objects.filter(evento=evento).exclude(sync_id__in=keep_sync_ids).delete()


class EventoSerializer(serializers.ModelSerializer):
    giorni = serializers.SerializerMethodField()
    iscrizione_opzioni = EventoIscrizioneOpzioneSerializer(many=True, required=False)
    pasti_in_game = EventoPastoInGameSerializer(many=True, required=False)
    voci_portare = EventoVocePortareSerializer(many=True, read_only=True)
    missioni_riepilogo = serializers.SerializerMethodField()
    missioni_riepilogo_totali = serializers.SerializerMethodField()

    # Questi campi permettono al frontend di vedere i nomi (UserCheck e Users icone)
    staff_details = UserShortSerializer(source='staff_assegnato', many=True, read_only=True)
    partecipanti_details = PersonaggioSerializer(source='partecipanti', many=True, read_only=True)

    class Meta:
        model = Evento
        read_only_fields = ('archiviato_at',)
        fields = [
            'id', 'titolo', 'sinossi', 'data_inizio', 'data_fine',
            'luogo', 'logistiche_pubbliche', 'latitudine', 'longitudine',
            'pc_guadagnati', 'crediti_guadagnati', 'crediti_base_inizio_evento',
            'prestigio_base_inizio_evento',
            'started_at', 'ended_at', 'archiviato_at', 'staff_assegnato', 'partecipanti',
            'giorni', 'staff_details', 'partecipanti_details',
            'iscrizione_apertura', 'iscrizione_chiusura', 'iscrizione_costo_euro',
            'iscrizione_test_attiva', 'data_da_definire', 'iscrizione_opzioni',
            'pasti_in_game_attivi', 'pasti_in_game_testo', 'pasti_in_game_paypal_url', 'pasti_in_game',
            'voci_portare',
            'missioni_riepilogo', 'missioni_riepilogo_totali',
        ]

    def validate(self, attrs):
        from .evento_coordinate import normalize_evento_coordinates

        lat_key = 'latitudine'
        lng_key = 'longitudine'
        lat = attrs.get(lat_key, getattr(self.instance, lat_key, None) if self.instance else None)
        lng = attrs.get(lng_key, getattr(self.instance, lng_key, None) if self.instance else None)
        if 'pasti_in_game_paypal_url' in attrs:
            from .pasti_in_game import normalizza_link_raccolta_paypal
            try:
                attrs['pasti_in_game_paypal_url'] = normalizza_link_raccolta_paypal(
                    attrs.get('pasti_in_game_paypal_url') or ''
                )
            except ValueError as exc:
                raise serializers.ValidationError({'pasti_in_game_paypal_url': str(exc)}) from exc
        if lat_key not in attrs and lng_key not in attrs:
            return attrs
        try:
            lat_norm, lng_norm = normalize_evento_coordinates(lat, lng)
        except ValueError as exc:
            raise serializers.ValidationError({'latitudine': str(exc)}) from exc
        attrs[lat_key] = lat_norm
        attrs[lng_key] = lng_norm
        return attrs

    def get_giorni(self, obj):
        giorni_data = GiornoEventoSerializer(obj.giorni.all(), many=True, context=self.context).data
        if self.context.get("plot_staffer_limited"):
            return [giorno for giorno in giorni_data if (giorno.get("quests") or [])]
        return giorni_data

    def _riepilogo_task(self, obj):
        """Righe KORP + totali calcolati una sola volta per evento serializzato."""
        cached = getattr(obj, '_riepilogo_task_cache', None)
        if cached is None:
            from .missioni_service import riepilogo_task_evento
            cached = riepilogo_task_evento(obj)
            obj._riepilogo_task_cache = cached
        return cached

    def get_missioni_riepilogo(self, obj):
        return self._riepilogo_task(obj)['korps']

    def get_missioni_riepilogo_totali(self, obj):
        return self._riepilogo_task(obj)['totali']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # I pasti disattivati restano in archivio adesioni, ma non tornano nell'editor:
        # altrimenti un salvataggio successivo li riattiverebbe.
        data['pasti_in_game'] = [
            row for row in (data.get('pasti_in_game') or [])
            if row.get('attiva', True)
        ]
        return data

    def create(self, validated_data):
        opzioni_data = validated_data.pop('iscrizione_opzioni', None)
        pasti_data = validated_data.pop('pasti_in_game', None)
        evento = super().create(validated_data)
        _upsert_iscrizione_opzioni(evento, opzioni_data)
        from .pasti_in_game import upsert_pasti_in_game
        upsert_pasti_in_game(evento, _pasti_rows(pasti_data))
        return evento

    def update(self, instance, validated_data):
        opzioni_data = validated_data.pop('iscrizione_opzioni', None)
        pasti_data = validated_data.pop('pasti_in_game', None)
        evento = super().update(instance, validated_data)
        _upsert_iscrizione_opzioni(evento, opzioni_data)
        from .pasti_in_game import upsert_pasti_in_game
        upsert_pasti_in_game(evento, _pasti_rows(pasti_data))
        return evento


def _pasti_rows(pasti_data):
    if pasti_data is None:
        return None
    rows = []
    for row in pasti_data:
        if hasattr(row, 'items'):
            rows.append(dict(row))
        else:
            rows.append(row)
    return rows

class EventoPubblicoSerializer(serializers.ModelSerializer):
    """
    Serializer semplificato per gli eventi pubblici (homepage).
    Mostra solo le informazioni essenziali senza dati sensibili.
    Con «data da definire» le date non escono nel payload.
    """
    ha_info_logistiche = serializers.SerializerMethodField()
    e_prossimo = serializers.SerializerMethodField()

    class Meta:
        model = Evento
        fields = [
            'id', 'titolo', 'sinossi', 'data_inizio', 'data_fine', 'luogo',
            'data_da_definire', 'e_prossimo', 'ha_info_logistiche',
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.data_da_definire:
            data['data_inizio'] = None
            data['data_fine'] = None
        return data

    def get_e_prossimo(self, obj):
        from django.utils import timezone

        if not obj.data_inizio:
            return bool(obj.data_da_definire)
        return obj.data_inizio > timezone.now()

    def get_ha_info_logistiche(self, obj):
        from .evento_coordinate import evento_ha_info_logistiche
        return evento_ha_info_logistiche(
            obj.logistiche_pubbliche,
            obj.latitudine,
            obj.longitudine,
        )


class EventoPubblicoDettaglioSerializer(EventoPubblicoSerializer):
    """Dettaglio logistico pubblico di un singolo evento."""
    link_navigatore = serializers.SerializerMethodField()

    class Meta(EventoPubblicoSerializer.Meta):
        fields = EventoPubblicoSerializer.Meta.fields + [
            'logistiche_pubbliche',
            'latitudine',
            'longitudine',
            'link_navigatore',
        ]

    def get_link_navigatore(self, obj):
        from .evento_coordinate import build_navigatore_links, normalize_evento_coordinates

        try:
            lat, lng = normalize_evento_coordinates(obj.latitudine, obj.longitudine)
        except ValueError:
            return None
        if lat is None or lng is None:
            return None
        return build_navigatore_links(lat, lng)

class PaginaRegolamentoSerializer(serializers.ModelSerializer):
    manuali_pdf = serializers.SerializerMethodField()
    manuali_pdf_config = serializers.SerializerMethodField()

    class Meta:
        model = PaginaRegolamento
        fields = '__all__'

    def get_manuali_pdf(self, obj):
        return list(obj.manuali_pdf.values_list('pk', flat=True))

    def get_manuali_pdf_config(self, obj):
        from gestione_plot.wiki_manuale_pagine import get_pagina_manuali_pdf_config
        return get_pagina_manuali_pdf_config(obj)


class PaginaRegolamentoSmallSerializer(serializers.ModelSerializer):
    manuali_pdf = serializers.PrimaryKeyRelatedField(many=True, read_only=True)
    manuali_pdf_config = serializers.SerializerMethodField()

    class Meta:
        model = PaginaRegolamento
        fields = [
            'id', 'titolo', 'slug',
            'parent', 'ordine', 'public', 'visibile_solo_staff', 'visibile_solo_autenticati',
            'includi_in_pdf', 'manuali_pdf', 'manuali_pdf_config',
            'pdf_solo_indice', 'pdf_forza_nuova_pagina', 'pdf_titolo_capitolo',
        ]

    def get_manuali_pdf_config(self, obj):
        from gestione_plot.wiki_manuale_pagine import get_pagina_manuali_pdf_config
        return get_pagina_manuali_pdf_config(obj)


class ManualePdfSerializer(serializers.ModelSerializer):
    pagine_assegnate_count = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()
    anteprima_url = serializers.SerializerMethodField()
    copertina_url = serializers.SerializerMethodField()
    stile_risolto = serializers.SerializerMethodField()

    def validate_stile(self, value):
        if isinstance(value, str):
            import json
            value = value.strip()
            if not value:
                return {}
            return json.loads(value)
        return value if value is not None else {}

    class Meta:
        model = ManualePdf
        fields = [
            'id', 'sync_id', 'slug', 'titolo', 'sottotitolo', 'ordine', 'attivo',
            'stile_preset', 'stile', 'stile_risolto',
            'copertina', 'copertina_url', 'ultimo_generato_at', 'updated_at',
            'pagine_assegnate_count', 'download_url', 'anteprima_url',
        ]
        read_only_fields = ['sync_id', 'ultimo_generato_at', 'updated_at', 'stile_risolto']

    def get_stile_risolto(self, obj):
        from gestione_plot.wiki_pdf_styles import resolve_manuale_stile
        return resolve_manuale_stile(obj)

    def get_anteprima_url(self, obj):
        return f"/api/plot/api/staff/manuali-pdf/{obj.slug}/anteprima/"

    def get_pagine_assegnate_count(self, obj):
        return obj.pagine.filter(includi_in_pdf=True).count()

    def get_download_url(self, obj):
        if not obj.ultimo_generato_at:
            return None
        return f"/api/plot/api/wiki/manuali/{obj.slug}/latest.pdf"

    def get_copertina_url(self, obj):
        if not obj.copertina:
            return None
        request = self.context.get('request')
        try:
            url = obj.copertina.url
        except Exception:
            return None
        if request:
            return request.build_absolute_uri(url)
        return url


class ManualePdfGenerazioneSerializer(serializers.ModelSerializer):
    manuale_slug = serializers.CharField(source="manuale.slug", read_only=True)

    class Meta:
        model = ManualePdfGenerazione
        fields = [
            "id",
            "sync_id",
            "manuale_slug",
            "generato_at",
            "success",
            "error_message",
            "pagine_count",
            "capitoli_count",
            "file_size_bytes",
            "file_path",
            "stile_preset",
            "durata_ms",
            "triggered_by_email",
        ]
        read_only_fields = fields


class ManualePdfBatchJobSerializer(serializers.ModelSerializer):
    class Meta:
        model = ManualePdfBatchJob
        fields = [
            "id",
            "sync_id",
            "status",
            "created_at",
            "started_at",
            "finished_at",
            "triggered_by_email",
            "results",
            "error_message",
        ]
        read_only_fields = fields


class PublicManualePdfSerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = ManualePdf
        fields = ['slug', 'titolo', 'sottotitolo', 'ordine', 'ultimo_generato_at', 'download_url']

    def get_download_url(self, obj):
        if not obj.ultimo_generato_at:
            return None
        return f"/api/plot/api/wiki/manuali/{obj.slug}/latest.pdf"

class AbilitaWikiSerializer(serializers.ModelSerializer):
    class Meta:
        model = Abilita
        fields = ['id', 'nome', 'descrizione', 'costo', 'tier'] # Aggiungi i campi che servono

class WikiTabellaSerializer(serializers.ModelSerializer):
    # FONDAMENTALE: Sovrascriviamo il campo per usare il serializer invece degli ID
    # Verifica il nome del campo nel model Tabella: è 'abilita' o 'abilita_selezionate'?
    # Se nel model è: abilita = ManyToManyField(...)
    abilita = AbilitaWikiSerializer(many=True, read_only=True) 

    class Meta:
        model = Tabella
        fields = ['id', 'titolo', 'descrizione', 'abilita']

class WikiAuraSerializer(ModelloAuraSerializer):
    pass
        
class PunteggioWikiSerializer(serializers.ModelSerializer):
    class Meta:
        model = Punteggio  # Il tuo modello delle Statistiche
        fields = ['id', 'nome', 'sigla', 'colore', 'icona_url', 'ordine',]
        
class AbilitaTierSerializer(serializers.ModelSerializer):
    costo = serializers.SerializerMethodField()
    costo_pc = serializers.SerializerMethodField()
    costo_crediti = serializers.SerializerMethodField()
    caratteristica = PunteggioWikiSerializer(read_only=True)
    caratteristica_2 = PunteggioWikiSerializer(read_only=True)
    caratteristica_3 = PunteggioWikiSerializer(read_only=True)
    class Meta:
        model = Abilita
        fields = ['id', 'nome', 'descrizione', 'costo', 'costo_pc', 'costo_crediti', 'caratteristica', 'caratteristica_2', 'caratteristica_3']

    def get_costo(self, obj):
        pc = int(self.get_costo_pc(obj) or 0)
        cr = int(self.get_costo_crediti(obj) or 0)
        if pc <= 0 and cr <= 0:
            return ''
        if pc > 0 and cr > 0:
            return f"{pc} PC + {cr} Cr"
        if pc > 0:
            return f"{pc} PC"
        return f"{cr} Cr"

    def get_costo_pc(self, obj):
        try:
            return int(getattr(obj, 'costo_pc', 0) or 0)
        except Exception:
            return 0

    def get_costo_crediti(self, obj):
        try:
            return int(getattr(obj, 'costo_crediti', 0) or 0)
        except Exception:
            return 0

class WikiTierSerializer(serializers.ModelSerializer):
    # FONDAMENTALE: Recuperiamo le abilità figlie di questo Tier
    abilita = AbilitaTierSerializer(many=True, read_only=True)
    caratteristiche_visibili = PunteggioWikiSerializer(many=True, read_only=True)

    class Meta:
        model = Tier
        fields = ['id', 'nome', 'descrizione', 'tipo', 'abilita', 'caratteristiche_visibili']


class MattoneWikiSerializer(serializers.ModelSerializer):
    aura = PunteggioWikiSerializer(read_only=True)
    caratteristica_associata = PunteggioWikiSerializer(read_only=True)
    icona_url = serializers.SerializerMethodField()
    tipo_display = serializers.SerializerMethodField()
    classi_arma_materia = serializers.SerializerMethodField()
    classi_arma_mod = serializers.SerializerMethodField()

    class Meta:
        model = Mattone
        fields = [
            'id',
            'nome',
            'sigla',
            'tipo',
            'tipo_display',
            'ordine',
            'colore',
            'icona_url',
            'aura',
            'caratteristica_associata',
            'descrizione',  # da Punteggio (se presente)
            'descrizione_mattone',
            'descrizione_metatalento',
            'mostra_classi_arma',
            'classi_arma_materia',
            'classi_arma_mod',
        ]

    def get_tipo_display(self, obj):
        return obj.get_tipo_display() if obj else ''

    def get_icona_url(self, obj):
        try:
            return obj.icona_url
        except Exception:
            return None

    def get_classi_arma_materia(self, obj):
        if getattr(obj, 'mostra_classi_arma', None) != 'materia' or not obj.caratteristica_associata_id:
            return []
        return list(
            ClasseOggetto.objects.filter(mattoni_materia_permessi=obj.caratteristica_associata)
            .values('id', 'nome')
            .order_by('nome')
        )

    def get_classi_arma_mod(self, obj):
        if getattr(obj, 'mostra_classi_arma', None) != 'mod' or not obj.caratteristica_associata_id:
            return []
        rows = ClasseOggettoLimiteMod.objects.filter(caratteristica=obj.caratteristica_associata).select_related('classe_oggetto').order_by('classe_oggetto__nome')
        return [{'id': r.classe_oggetto_id, 'nome': r.classe_oggetto.nome, 'max_installabili': r.max_installabili} for r in rows]


class WikiMattoniWidgetSerializer(serializers.ModelSerializer):
    aure = PunteggioWikiSerializer(many=True, read_only=True)
    caratteristiche = PunteggioWikiSerializer(many=True, read_only=True)
    aure_ids = serializers.PrimaryKeyRelatedField(
        source='aure',
        many=True,
        queryset=Punteggio.objects.filter(tipo='AU'),
        required=False,
        write_only=True,
    )
    caratteristiche_ids = serializers.PrimaryKeyRelatedField(
        source='caratteristiche',
        many=True,
        queryset=Punteggio.objects.filter(tipo='CA'),
        required=False,
        write_only=True,
    )

    class Meta:
        model = WikiMattoniWidget
        fields = [
            'id',
            'sync_id',
            'title',
            'filter_type',
            'aure',
            'caratteristiche',
            'aure_ids',
            'caratteristiche_ids',
            'data_creazione',
            'data_modifica',
        ]


class WikiTierWidgetSerializer(serializers.ModelSerializer):
    tier_nome = serializers.CharField(source='tier.nome', read_only=True)

    class Meta:
        model = WikiTierWidget
        fields = [
            'id', 'sync_id', 'tier', 'tier_nome', 'abilities_collapsible', 'abilities_collapsed_by_default',
            'show_description', 'abilities_solo_list', 'show_runtime_filters', 'color_style', 'gradient_colors',
            'data_creazione', 'data_modifica', 'creatore'
        ]
        read_only_fields = ['data_creazione', 'data_modifica', 'creatore']


class WikiTierCollectionWidgetSerializer(serializers.ModelSerializer):
    widgets = WikiTierWidgetSerializer(many=True, read_only=True)
    caratteristiche = PunteggioWikiSerializer(many=True, read_only=True)
    widget_ids = serializers.PrimaryKeyRelatedField(
        source='widgets',
        many=True,
        queryset=WikiTierWidget.objects.select_related('tier'),
        required=False,
        write_only=True,
    )
    caratteristiche_ids = serializers.PrimaryKeyRelatedField(
        source='caratteristiche',
        many=True,
        queryset=Punteggio.objects.filter(tipo='CA'),
        required=False,
        write_only=True,
    )

    class Meta:
        model = WikiTierCollectionWidget
        fields = [
            'id',
            'sync_id',
            'title',
            'source_mode',
            'tier_type_filter',
            'sort_by',
            'sort_dir',
            'caratteristiche_filter_mode',
            'show_runtime_filters',
            'show_search_control',
            'show_tier_type_control',
            'show_characteristics_control',
            'show_sort_controls',
            'badge_mode',
            'caratteristiche',
            'caratteristiche_ids',
            'widgets',
            'widget_ids',
            'data_creazione',
            'data_modifica',
            'creatore',
        ]
        read_only_fields = ['data_creazione', 'data_modifica', 'creatore']


class WikiImmagineSerializer(serializers.ModelSerializer):
    """
    Serializer per le immagini wiki.
    Include l'URL dell'immagine per il frontend.
    """
    immagine_url = serializers.SerializerMethodField()
    creatore_nome = serializers.CharField(source='creatore.username', read_only=True)
    
    class Meta:
        model = WikiImmagine
        fields = [
            'id', 'sync_id', 'titolo', 'descrizione', 'immagine', 'immagine_url',
            'data_creazione', 'data_modifica', 'creatore', 'creatore_nome',
            'larghezza_max', 'allineamento'
        ]
        read_only_fields = ['data_creazione', 'data_modifica', 'creatore']
    
    def get_immagine_url(self, obj):
        """Path relativo dell'immagine (/media/...): stesso host dell'API (mirror incluso)."""
        if obj.immagine:
            return obj.immagine.url
        return None


class WikiButtonSerializer(serializers.ModelSerializer):
    """
    Serializer per i singoli pulsanti del widget
    """
    class Meta:
        model = WikiButton
        fields = [
            'id', 'title', 'description', 'subtext', 'icon',
            'style', 'size', 'color_preset',
            'link_type', 'wiki_slug', 'app_route', 'ordine'
        ]


class WikiButtonWidgetSerializer(serializers.ModelSerializer):
    """
    Serializer per i widget pulsanti.
    Include la lista dei pulsanti annidati.
    """
    buttons = WikiButtonSerializer(many=True)
    creatore_nome = serializers.CharField(source='creatore.username', read_only=True)
    
    class Meta:
        model = WikiButtonWidget
        fields = [
            'id', 'sync_id', 'title', 'buttons',
            'data_creazione', 'data_modifica', 'creatore', 'creatore_nome'
        ]
        read_only_fields = ['data_creazione', 'data_modifica', 'creatore']
    
    def create(self, validated_data):
        """Crea widget e pulsanti annidati"""
        buttons_data = validated_data.pop('buttons', [])
        widget = WikiButtonWidget.objects.create(**validated_data)
        
        for button_data in buttons_data:
            WikiButton.objects.create(widget=widget, **button_data)
        
        return widget
    
    def update(self, instance, validated_data):
        """Aggiorna widget e pulsanti annidati"""
        buttons_data = validated_data.pop('buttons', None)
        
        # Aggiorna campi del widget
        instance.title = validated_data.get('title', instance.title)
        instance.save()
        
        # Se ci sono pulsanti da aggiornare
        if buttons_data is not None:
            # Elimina i pulsanti esistenti e ricreali
            instance.buttons.all().delete()
            
            for button_data in buttons_data:
                WikiButton.objects.create(widget=instance, **button_data)
        
        return instance


class ConfigurazioneSitoSerializer(serializers.ModelSerializer):
    """
    Serializer per la configurazione del sito
    """
    staff_dashboard_layout = serializers.SerializerMethodField()

    class Meta:
        model = ConfigurazioneSito
        fields = [
            'id', 'nome_associazione', 'descrizione_breve', 'anno_fondazione',
            'indirizzo', 'citta', 'cap', 'provincia', 'nazione',
            'email', 'pec', 'telefono',
            'maintenance_mode', 'maintenance_public_message', 'maintenance_admin_note',
            'creazione_guidata_aperta_giocatori',
            'staff_dashboard_layout',
            'ultima_modifica'
        ]
        read_only_fields = ['id', 'ultima_modifica', 'staff_dashboard_layout']

    def get_staff_dashboard_layout(self, obj):
        from .staff_dashboard_layout import effective_staff_dashboard_layout
        return effective_staff_dashboard_layout(obj.staff_dashboard_layout)


class StaffDashboardLayoutSerializer(serializers.Serializer):
    """Solo aggiornamento layout menu staff (Head Master / superuser)."""

    staff_dashboard_layout = serializers.JSONField()

    def validate_staff_dashboard_layout(self, value):
        from django.core.exceptions import ValidationError as DjangoValidationError
        from .staff_dashboard_layout import validate_staff_dashboard_layout

        try:
            return validate_staff_dashboard_layout(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc


class LinkSocialSerializer(serializers.ModelSerializer):
    """
    Serializer per i link social
    """
    tipo_display = serializers.CharField(source='get_tipo_display', read_only=True)
    
    class Meta:
        model = LinkSocial
        fields = ['id', 'tipo', 'tipo_display', 'nome_visualizzato', 'url', 'descrizione', 'ordine', 'attivo']
        read_only_fields = ['id']


class PublicDichiarazioneGlossarioSerializer(serializers.ModelSerializer):
    """Sola lettura per auto-link nel regolamento wiki (termini + definizioni)."""

    class Meta:
        model = Dichiarazione
        fields = ['sync_id', 'nome', 'dichiarazione', 'descrizione']


class StaffCompitoAssegnazioneSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True)
    last_name = serializers.CharField(source="user.last_name", read_only=True)
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = StaffCompitoAssegnazione
        fields = [
            "id",
            "user",
            "username",
            "first_name",
            "last_name",
            "completato_at",
            "is_mine",
        ]
        read_only_fields = fields

    def get_is_mine(self, obj):
        request = self.context.get("request")
        user = getattr(request, "user", None) if request else None
        return bool(user and user.is_authenticated and obj.user_id == user.pk)


class StaffCompitoSerializer(serializers.ModelSerializer):
    assegnazioni = StaffCompitoAssegnazioneSerializer(many=True, read_only=True)
    assegnatari = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
    )
    creato_da_username = serializers.CharField(source="creato_da.username", read_only=True, default="")
    mia_assegnazione = serializers.SerializerMethodField()

    class Meta:
        model = StaffCompito
        fields = [
            "id",
            "campagna",
            "titolo",
            "descrizione",
            "scadenza",
            "preavviso_minuti",
            "preavviso_at",
            "crea_notifica_scadenza",
            "creato_da",
            "creato_da_username",
            "attivo",
            "assegnazioni",
            "assegnatari",
            "mia_assegnazione",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "campagna",
            "preavviso_at",
            "creato_da",
            "creato_da_username",
            "assegnazioni",
            "mia_assegnazione",
            "created_at",
            "updated_at",
        ]

    def get_mia_assegnazione(self, obj):
        request = self.context.get("request")
        user = getattr(request, "user", None) if request else None
        if not (user and user.is_authenticated):
            return None
        for row in obj.assegnazioni.all():
            if row.user_id == user.pk:
                return StaffCompitoAssegnazioneSerializer(row, context=self.context).data
        return None

    def validate_preavviso_minuti(self, value):
        if value is None:
            return 0
        if int(value) < 0:
            raise serializers.ValidationError("Il preavviso non può essere negativo.")
        return int(value)

    def validate_assegnatari(self, value):
        return list({int(v) for v in (value or []) if v})