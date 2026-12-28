from django.contrib import admin
from .models import (
    Evento, GiornoEvento, Quest, QuestMostro, QuestVista,
    MostroTemplate, AttaccoTemplate, PngAssegnato,
    StaffOffGame, QuestFase, QuestTask,
    PaginaRegolamento, WikiImmagine, WikiTierWidget, WikiTierCollectionWidget, WikiButtonWidget, WikiButton, WikiMattoniWidget,
    ConfigurazioneSito, LinkSocial, PayPalImpostazioniGlobali, IscrizioneEventoPagamento,
    IscrizioneEventoPagamentoOpzione, EventoIscrizioneOpzione, EventoPastoInGame,
    AdesionePastiInGame, AdesionePastoScelta, EventoPremioPersonaggio,
    CreazioneGuidataFlusso, CreazioneGuidataPasso, CreazioneGuidataScelta,
    Missione, MissioneEvento, MissioneRisoluzione, MissioneProposta,
    StaffCompito, StaffCompitoAssegnazione, CalendarioFeedToken,
    StaffCompitoAutomatico, StaffCompitoAutomaticoAssegnazione,
)
from django_summernote.admin import SummernoteModelAdmin as SModelAdmin

# --- INLINES ---

class AttaccoTemplateInline(admin.TabularInline):
    model = AttaccoTemplate
    extra = 1

class GiornoEventoInline(admin.StackedInline):
    model = GiornoEvento
    extra = 0
    show_change_link = True

class QuestTaskInline(admin.TabularInline):
    model = QuestTask
    extra = 1
    # CAMPI CORRETTI: 'nome', 'descrizione', 'is_opzionale' non esistono nel model QuestTask.
    # Usiamo i campi esistenti: ruolo, staffer, istruzioni.
    fields = ('ruolo', 'staffer', 'istruzioni')

class QuestFaseInline(admin.StackedInline):
    model = QuestFase
    extra = 0
    show_change_link = True

class QuestMostroInline(admin.TabularInline):
    model = QuestMostro
    extra = 1
    # CORREZIONE: Nel model il campo si chiama 'template', non 'mostro_template'
    autocomplete_fields = ['template']

# --- ADMIN CLASSES ---

@admin.register(PaginaRegolamento)
class PaginaRegolamentoAdmin(SModelAdmin):
    list_display = ('titolo', 'slug', 'parent', 'ordine', 'public')
    list_editable = ('ordine', 'public')
    list_filter = ('public', 'parent')
    search_fields = ('titolo', 'contenuto')
    prepopulated_fields = {'slug': ('titolo',)}
    ordering = ('parent', 'ordine', 'titolo')
    fieldsets = (
        ('Intestazione', {
            'fields': ('titolo', 'slug', 'parent', 'ordine', 'public', 'immagine', 'visibile_solo_staff', 'visibile_solo_autenticati'),
        }),
        ('Contenuto', {
            'fields': ('contenuto',),
            'description': 'Usa i placeholder {{WIDGET_...}} per inserire elementi dinamici.'
        }),
    )

@admin.register(MostroTemplate)
class MostroTemplateAdmin(SModelAdmin):
    list_display = ('nome', 'punti_vita_base', 'armatura_base', 'guscio_base')
    search_fields = ('nome', 'note_generali')
    inlines = [AttaccoTemplateInline]


@admin.register(AttaccoTemplate)
class AttaccoTemplateAdmin(admin.ModelAdmin):
    list_display = ('nome_attacco', 'template', 'descrizione_danno', 'ordine')
    list_filter = ('template',)
    search_fields = ('nome_attacco', 'descrizione_danno', 'template__nome')
    list_editable = ('ordine',)
    ordering = ('template', 'ordine')

class EventoPastoInGameInline(admin.TabularInline):
    model = EventoPastoInGame
    extra = 0
    fields = ('nome', 'costo_euro', 'ordine', 'attiva')


class EventoIscrizioneOpzioneInline(admin.TabularInline):
    model = EventoIscrizioneOpzione
    extra = 0
    fields = (
        'nome', 'costo_euro', 'ordine', 'scelta_giocatore', 'obbligatoria',
        'posti_limite', 'attiva',
    )


@admin.register(Evento)
class EventoAdmin(SModelAdmin):
    list_display = (
        'titolo',
        'data_inizio',
        'data_fine',
        'luogo',
        'pc_guadagnati',
        'crediti_guadagnati',
        'iscrizione_apertura',
        'iscrizione_chiusura',
        'iscrizione_costo_euro',
        'iscrizione_test_attiva',
        'data_da_definire',
        'pasti_in_game_attivi',
        'archiviato_at',
    )
    list_filter = (
        'data_inizio', 'iscrizione_test_attiva', 'data_da_definire',
        'pasti_in_game_attivi', 'archiviato_at',
    )
    search_fields = ('titolo',)
    inlines = [EventoIscrizioneOpzioneInline, EventoPastoInGameInline, GiornoEventoInline]
    filter_horizontal = ('staff_assegnato', 'partecipanti')


class AdesionePastoSceltaInline(admin.TabularInline):
    model = AdesionePastoScelta
    extra = 0
    readonly_fields = ('pasto',)


@admin.register(AdesionePastiInGame)
class AdesionePastiInGameAdmin(admin.ModelAdmin):
    list_display = ('evento', 'utente', 'personaggio', 'metodo_pagamento', 'updated_at')
    list_filter = ('metodo_pagamento',)
    search_fields = ('utente__username', 'utente__first_name', 'utente__last_name', 'note', 'evento__titolo')
    readonly_fields = ('sync_id', 'created_at', 'updated_at')
    inlines = [AdesionePastoSceltaInline]


@admin.register(PayPalImpostazioniGlobali)
class PayPalImpostazioniGlobaliAdmin(admin.ModelAdmin):
    list_display = ('id', 'use_sandbox', 'mostra_pulsante_carta', 'mostra_pulsante_mybank', 'updated_at')

    fieldsets = (
        (
            "Ambiente",
            {
                "fields": ("use_sandbox",),
                "description": "In produzione disattiva Sandbox e compila le credenziali Live. "
                "Gli eventi con «test iscrizione» usano sempre Sandbox per Master/Head Master.",
            },
        ),
        (
            "Sandbox (developer.paypal.com)",
            {"fields": ("sandbox_client_id", "sandbox_client_secret")},
        ),
        (
            "Live",
            {"fields": ("live_client_id", "live_client_secret")},
        ),
        (
            "Checkout UI",
            {"fields": ("mostra_pulsante_carta", "mostra_pulsante_mybank")},
        ),
    )

    def has_add_permission(self, request):
        return not PayPalImpostazioniGlobali.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(EventoPremioPersonaggio)
class EventoPremioPersonaggioAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'evento', 'personaggio')
    search_fields = ('personaggio__nome', 'evento__titolo')
    readonly_fields = ('sync_id', 'updated_at', 'created_at')


class IscrizioneEventoPagamentoOpzioneInline(admin.TabularInline):
    model = IscrizioneEventoPagamentoOpzione
    extra = 0
    readonly_fields = ('opzione', 'costo_euro', 'sync_id', 'created_at', 'updated_at')


@admin.register(IscrizioneEventoPagamento)
class IscrizioneEventoPagamentoAdmin(admin.ModelAdmin):
    list_display = (
        'created_at', 'evento', 'personaggio', 'utente', 'tipo_ordine', 'stato',
        'importo_euro', 'sandbox_usato', 'paypal_order_id',
    )
    list_filter = ('stato', 'tipo_ordine', 'sandbox_usato')
    search_fields = ('paypal_order_id', 'paypal_capture_id', 'personaggio__nome', 'utente__username')
    readonly_fields = ('sync_id', 'updated_at', 'created_at', 'paypal_order_id', 'paypal_capture_id')
    inlines = [IscrizioneEventoPagamentoOpzioneInline]

@admin.register(GiornoEvento)
class GiornoEventoAdmin(SModelAdmin):
    # CORREZIONE: 'data_giorno' non esiste. Uso 'data_ora_inizio'.
    list_display = ('evento', 'data_ora_inizio', 'sinossi_breve')
    list_filter = ('evento',)

@admin.register(Quest)
class QuestAdmin(SModelAdmin):
    # CORREZIONE: Rimosso 'stato' e 'staff_responsabile' (non esistono nel model).
    list_display = ('titolo', 'giorno', 'orario_indicativo')
    # Rimosso 'stato' dai filtri.
    list_filter = ('giorno__evento',)
    search_fields = ('titolo', 'descrizione_ampia')
    inlines = [QuestFaseInline, QuestMostroInline]
    # Rimosso autocomplete_fields perché 'staff_responsabile' non c'è.


@admin.register(QuestMostro)
class QuestMostroAdmin(admin.ModelAdmin):
    list_display = ('template', 'quest', 'staffer', 'punti_vita', 'armatura', 'guscio')
    list_filter = ('quest__giorno__evento', 'template', 'staffer')
    search_fields = ('template__nome', 'quest__titolo', 'staffer__username', 'note_per_staffer')
    autocomplete_fields = ('quest', 'template', 'staffer')
    ordering = ('quest', 'template')

@admin.register(QuestFase)
class QuestFaseAdmin(SModelAdmin):
    list_display = ('titolo', 'quest', 'ordine')
    list_filter = ('quest',)
    inlines = [QuestTaskInline]

@admin.register(PngAssegnato)
class PngAssegnatoAdmin(admin.ModelAdmin):
    # CORREZIONE: 'nome_png', 'giocatore', 'ruolo' non esistono in PngAssegnato.
    # Uso 'personaggio' e 'staffer' che sono i campi reali.
    list_display = ('personaggio', 'staffer', 'quest', 'ordine_uscita')
    search_fields = ('personaggio__nome', 'staffer__username')
    # Rimosso list_filter su 'ruolo' che non c'è.

@admin.register(StaffOffGame)
class StaffOffGameAdmin(admin.ModelAdmin):
    # CORREZIONE: 'ruolo' non esiste, esiste 'compito'.
    list_display = ('staffer', 'compito', 'quest')
    list_filter = ('compito',) # Attenzione: compito è un TextField, filtrare potrebbe essere scomodo se i testi sono lunghi/diversi.

@admin.register(QuestVista)
class QuestVistaAdmin(admin.ModelAdmin):
    # CORREZIONE: 'nome_vista' e 'data_creazione' non esistono.
    list_display = ('quest', 'tipo', 'manifesto', 'inventario')

@admin.register(QuestTask)
class QuestTaskAdmin(admin.ModelAdmin):
    # CORREZIONE: 'nome', 'is_opzionale', 'is_completato' non esistono.
    list_display = ('ruolo', 'fase', 'staffer')
    list_filter = ('ruolo', 'fase__quest')

@admin.register(WikiImmagine)
class WikiImmagineAdmin(admin.ModelAdmin):
    list_display = ('titolo', 'immagine_preview', 'allineamento', 'larghezza_max', 'creatore', 'data_creazione')
    list_filter = ('allineamento', 'data_creazione', 'creatore')
    search_fields = ('titolo', 'descrizione')
    readonly_fields = ('data_creazione', 'data_modifica', 'immagine_preview')
    ordering = ('-data_creazione',)
    
    fieldsets = (
        ('Informazioni Generali', {
            'fields': ('titolo', 'descrizione', 'creatore')
        }),
        ('Immagine', {
            'fields': ('immagine', 'immagine_preview')
        }),
        ('Impostazioni Visualizzazione', {
            'fields': ('larghezza_max', 'allineamento')
        }),
        ('Metadati', {
            'fields': ('data_creazione', 'data_modifica'),
            'classes': ('collapse',)
        }),
    )
    
    def immagine_preview(self, obj):
        if obj.immagine:
            return f'<img src="{obj.immagine.url}" style="max-width: 200px; max-height: 150px;" />'
        return "Nessuna immagine"
    immagine_preview.short_description = 'Anteprima'
    immagine_preview.allow_tags = True
    
    def save_model(self, request, obj, form, change):
        if not change:  # Solo quando viene creato
            obj.creatore = request.user
        super().save_model(request, obj, form, change)


# --- WIDGET BUTTONS ---

class WikiButtonInline(admin.TabularInline):
    model = WikiButton
    extra = 1
    fields = ('ordine', 'title', 'style', 'size', 'color_preset', 'link_type', 'wiki_slug', 'app_route', 'icon')
    ordering = ('ordine',)


@admin.register(WikiButtonWidget)
class WikiButtonWidgetAdmin(admin.ModelAdmin):
    list_display = ('id', 'title', 'count_buttons', 'creatore', 'data_creazione')
    list_filter = ('data_creazione', 'creatore')
    search_fields = ('title',)
    readonly_fields = ('data_creazione', 'data_modifica')
    inlines = [WikiButtonInline]
    ordering = ('-data_creazione',)
    
    fieldsets = (
        ('Informazioni Widget', {
            'fields': ('title', 'creatore')
        }),
        ('Metadati', {
            'fields': ('data_creazione', 'data_modifica'),
            'classes': ('collapse',)
        }),
    )
    
    def count_buttons(self, obj):
        return obj.buttons.count()
    count_buttons.short_description = 'N° Pulsanti'
    
    def save_model(self, request, obj, form, change):
        if not change:  # Solo quando viene creato
            obj.creatore = request.user
        super().save_model(request, obj, form, change)


@admin.register(WikiMattoniWidget)
class WikiMattoniWidgetAdmin(admin.ModelAdmin):
    list_display = ('id', 'title', 'filter_type', 'creatore', 'data_creazione')
    list_filter = ('filter_type', 'data_creazione', 'creatore')
    search_fields = ('title',)
    readonly_fields = ('data_creazione', 'data_modifica')
    ordering = ('-data_creazione',)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.creatore = request.user
        super().save_model(request, obj, form, change)


@admin.register(WikiTierWidget)
class WikiTierWidgetAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'tier',
        'abilities_collapsible',
        'abilities_collapsed_by_default',
        'abilities_solo_list',
        'show_description',
        'show_runtime_filters',
        'color_style',
        'creatore',
        'data_creazione',
    )
    list_filter = (
        'abilities_collapsible',
        'abilities_collapsed_by_default',
        'abilities_solo_list',
        'show_description',
        'show_runtime_filters',
        'color_style',
        'data_creazione',
        'creatore',
        'tier__tipo',
    )
    search_fields = ('tier__nome', 'tier__descrizione')
    autocomplete_fields = ('tier',)
    readonly_fields = ('data_creazione', 'data_modifica')
    ordering = ('-data_creazione',)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.creatore = request.user
        super().save_model(request, obj, form, change)


@admin.register(WikiTierCollectionWidget)
class WikiTierCollectionWidgetAdmin(admin.ModelAdmin):
    list_display = (
        'id',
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
        'creatore',
        'data_creazione',
    )
    list_filter = ('source_mode', 'tier_type_filter', 'sort_by', 'sort_dir', 'caratteristiche_filter_mode', 'show_runtime_filters', 'show_search_control', 'show_tier_type_control', 'show_characteristics_control', 'show_sort_controls', 'badge_mode', 'data_creazione', 'creatore')
    search_fields = ('title',)
    filter_horizontal = ('widgets', 'caratteristiche')
    readonly_fields = ('data_creazione', 'data_modifica')
    ordering = ('-data_creazione',)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.creatore = request.user
        super().save_model(request, obj, form, change)


@admin.register(WikiButton)
class WikiButtonAdmin(admin.ModelAdmin):
    list_display = ('id', 'title', 'widget', 'style', 'size', 'color_preset', 'link_type', 'ordine')
    list_filter = ('style', 'size', 'color_preset', 'link_type', 'widget')
    search_fields = ('title', 'description')
    list_editable = ('ordine',)
    ordering = ('widget', 'ordine')
    
    fieldsets = (
        ('Pulsante', {
            'fields': ('widget', 'title', 'description', 'subtext', 'icon')
        }),
        ('Stile', {
            'fields': ('style', 'size', 'color_preset')
        }),
        ('Destinazione', {
            'fields': ('link_type', 'wiki_slug', 'app_route')
        }),
        ('Ordinamento', {
            'fields': ('ordine',)
        }),
    )


@admin.register(ConfigurazioneSito)
class ConfigurazioneSitoAdmin(admin.ModelAdmin):
    """
    Admin per la configurazione del sito (Singleton).
    """
    list_display = (
        'nome_associazione',
        'email',
        'citta',
        'anno_fondazione',
        'maintenance_mode',
        'ultima_modifica',
    )
    readonly_fields = ('ultima_modifica', 'android_apk_updated_at')
    
    fieldsets = (
        ('Informazioni Associazione', {
            'fields': ('nome_associazione', 'descrizione_breve', 'anno_fondazione')
        }),
        ('Sede', {
            'fields': ('indirizzo', 'cap', 'citta', 'provincia', 'nazione')
        }),
        ('Contatti', {
            'fields': ('email', 'pec', 'telefono')
        }),
        ('Maintenance Mode', {
            'fields': ('maintenance_mode', 'maintenance_public_message', 'maintenance_admin_note'),
            'description': 'Controllo globale accessi durante manutenzione.',
        }),
        ('APK Android', {
            'fields': (
                'android_apk_download',
                'android_apk_version_name',
                'android_apk_version_code',
                'android_apk_file',
                'android_apk_updated_at',
            ),
        }),
        ('Metadata', {
            'fields': ('ultima_modifica',),
            'classes': ('collapse',)
        }),
    )
    
    def has_add_permission(self, request):
        # Impedisce la creazione di più di un record (Singleton)
        return not ConfigurazioneSito.objects.exists()
    
    def has_delete_permission(self, request, obj=None):
        # Impedisce la cancellazione della configurazione
        return False


@admin.register(LinkSocial)
class LinkSocialAdmin(admin.ModelAdmin):
    """
    Admin per i link social.
    """
    list_display = ('tipo', 'nome_visualizzato', 'url', 'ordine', 'attivo')
    list_filter = ('tipo', 'attivo')
    search_fields = ('nome_visualizzato', 'url', 'descrizione')
    list_editable = ('ordine', 'attivo')
    ordering = ('ordine', 'tipo')
    
    fieldsets = (
        ('Informazioni Link', {
            'fields': ('tipo', 'nome_visualizzato', 'url', 'descrizione')
        }),
        ('Visualizzazione', {
            'fields': ('ordine', 'attivo')
        }),
    )


class CreazioneGuidataSceltaInline(admin.TabularInline):
    model = CreazioneGuidataScelta
    fk_name = 'passo'
    extra = 1
    fields = ('ordine', 'etichetta', 'tipo_azione', 'passo_destinazione', 'payload')


class CreazioneGuidataPassoInline(admin.StackedInline):
    model = CreazioneGuidataPasso
    extra = 0
    show_change_link = True
    fields = ('ordine', 'slug', 'titolo', 'contenuto')


@admin.register(CreazioneGuidataFlusso)
class CreazioneGuidataFlussoAdmin(admin.ModelAdmin):
    list_display = ('titolo', 'slug', 'attivo', 'modalita_test', 'flusso_produzione', 'campagna', 'passo_iniziale')
    list_filter = ('attivo', 'modalita_test', 'campagna')
    raw_id_fields = ('flusso_produzione', 'passo_iniziale')
    search_fields = ('titolo', 'slug')
    inlines = [CreazioneGuidataPassoInline]


@admin.register(CreazioneGuidataPasso)
class CreazioneGuidataPassoAdmin(SModelAdmin):
    list_display = ('titolo', 'slug', 'flusso', 'ordine')
    list_filter = ('flusso',)
    search_fields = ('titolo', 'slug')
    inlines = [CreazioneGuidataSceltaInline]


@admin.register(CreazioneGuidataScelta)
class CreazioneGuidataSceltaAdmin(admin.ModelAdmin):
    list_display = ('etichetta', 'passo', 'tipo_azione', 'ordine')
    list_filter = ('tipo_azione', 'passo__flusso')
    search_fields = ('etichetta',)

@admin.register(Missione)
class MissioneAdmin(admin.ModelAdmin):
    list_display = (
        "titolo", "korp", "esclusiva", "allineamento", "tipo_risoluzione",
        "reward_crediti", "reward_prestigio", "premio_solo_primo", "attiva",
    )
    list_filter = ("tipo_risoluzione", "allineamento", "attiva", "esclusiva", "premio_solo_primo", "korp")
    search_fields = ("titolo", "descrizione")
    readonly_fields = ("sync_id", "updated_at", "created_at")


@admin.register(MissioneEvento)
class MissioneEventoAdmin(admin.ModelAdmin):
    list_display = ("missione", "evento", "attiva", "created_at")
    list_filter = ("attiva",)
    readonly_fields = ("sync_id", "updated_at", "created_at")


@admin.register(MissioneRisoluzione)
class MissioneRisoluzioneAdmin(admin.ModelAdmin):
    list_display = ("missione", "evento", "personaggio", "is_primo", "ricompensa_reclamata", "resolved_at")
    list_filter = ("is_primo", "ricompensa_reclamata")
    readonly_fields = ("sync_id", "updated_at", "created_at", "resolved_at")


@admin.register(MissioneProposta)
class MissionePropostaAdmin(admin.ModelAdmin):
    list_display = ("missione", "evento", "personaggio", "stato", "created_at", "risposta_at")
    list_filter = ("stato",)
    search_fields = ("testo", "messaggio_rifiuto", "personaggio__nome", "missione__titolo")
    readonly_fields = ("sync_id", "updated_at", "created_at")


class StaffCompitoAssegnazioneInline(admin.TabularInline):
    model = StaffCompitoAssegnazione
    extra = 0
    raw_id_fields = ("user",)


@admin.register(StaffCompito)
class StaffCompitoAdmin(admin.ModelAdmin):
    list_display = ("titolo", "campagna", "scadenza", "preavviso_minuti", "attivo")
    list_filter = ("attivo", "campagna")
    search_fields = ("titolo",)
    raw_id_fields = ("campagna", "creato_da")
    inlines = [StaffCompitoAssegnazioneInline]
    readonly_fields = ("sync_id", "updated_at", "created_at", "preavviso_at")


@admin.register(CalendarioFeedToken)
class CalendarioFeedTokenAdmin(admin.ModelAdmin):
    list_display = ("user", "token", "updated_at")
    search_fields = ("user__username",)
    readonly_fields = ("sync_id", "updated_at", "created_at", "token")


class StaffCompitoAutomaticoAssegnazioneInline(admin.TabularInline):
    model = StaffCompitoAutomaticoAssegnazione
    extra = 0
    raw_id_fields = ("user",)


@admin.register(StaffCompitoAutomatico)
class StaffCompitoAutomaticoAdmin(admin.ModelAdmin):
    list_display = ("codice", "campagna", "attivo", "updated_at")
    list_filter = ("attivo", "codice", "campagna")
    raw_id_fields = ("campagna",)
    inlines = [StaffCompitoAutomaticoAssegnazioneInline]
    readonly_fields = ("sync_id", "updated_at", "created_at")
