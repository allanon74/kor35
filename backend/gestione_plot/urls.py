from django.urls import path, include
from rest_framework.routers import DefaultRouter

from icon_widget import views

# from personaggi import views_staff
from .iscrizioni_evento_views import (
    iscrizioni_evento_annulla,
    iscrizioni_evento_cattura,
    iscrizioni_evento_crea_ordine,
    iscrizioni_evento_eligibility,
)
from .pasti_in_game_views import (
    pasti_in_game_annulla,
    pasti_in_game_miei,
    pasti_in_game_salva,
)
from .creazione_guidata_views import (
    CreazioneGuidataFlussoViewSet,
    CreazioneGuidataPassoViewSet,
    CreazioneGuidataSceltaViewSet,
    creazione_guidata_avvio,
    creazione_guidata_impostazioni,
    creazione_guidata_stato,
    creazione_guidata_passo,
)
from .compiti_views import CalendarioCompitiIcsView, StaffCompitoViewSet
from .views import(
    EventoViewSet, PublicAuraViewSet, PublicTabellaViewSet, PublicTierViewSet, PublicEventiViewSet, QuestMostroViewSet, 
    QuestVistaViewSet, GiornoEventoViewSet, QuestViewSet, PngAssegnatoViewSet, 
    MostroTemplateViewSet, StaffOffGameViewSet, EventoVocePortareViewSet, QuestFaseViewSet, QuestTaskViewSet,
    PaginaRegolamentoSmallViewSet, PaginaRegolamentoViewSet,
    PublicPaginaRegolamentoMenu, PublicPaginaRegolamentoDetail,
    ManualePdfViewSet, PublicManualePdfViewSet,
    get_wiki_menu, get_wiki_page, get_wiki_tier_display, get_wiki_tier_collection_display, get_wiki_mattoni_display, get_wiki_image_display, get_wiki_buttons_display, get_wiki_era_display, public_wiki_punteggi, serve_wiki_image, PublicWikiImmagineViewSet, StaffWikiImmagineViewSet,
    PublicWikiTierWidgetViewSet, StaffWikiTierWidgetViewSet,
    PublicWikiTierCollectionWidgetViewSet, StaffWikiTierCollectionWidgetViewSet,
    PublicWikiButtonWidgetViewSet, StaffWikiButtonWidgetViewSet,
    PublicWikiMattoniWidgetViewSet, StaffWikiMattoniWidgetViewSet,
    PublicConfigurazioneSitoViewSet, PublicLinkSocialViewSet, PublicWikiGlossarioViewSet,
    AdminMaintenanceConfigView,
    StaffDashboardLayoutView,
    StaffWikiStaffOpsView,
)
from .android_app_views import (
    AndroidAppDownloadTicketView,
    AndroidAppDownloadView,
    AndroidAppManifestView,
    StaffAndroidAppView,
)
from .views import (
    download_wiki_manual_pdf, generate_wiki_manual_snapshot, download_latest_wiki_manual_pdf,
    download_latest_manuale_pdf, list_public_wiki_manuali,
                   )
from .missioni_views import MissioneViewSet, MissioneRisoluzioneViewSet
from personaggi.views_staff import(
    InfusioneMasterViewSet, 
    TessituraMasterViewSet, 
    CerimonialeMasterViewSet,   
)

router = DefaultRouter()
router.register(r'eventi', EventoViewSet, basename='eventi')
router.register(r'voci-portare', EventoVocePortareViewSet, basename='voci-portare')
router.register(r'giorni', GiornoEventoViewSet, basename='giorni')
router.register(r'quests', QuestViewSet, basename='quests')
router.register(r'mostri-istanza', QuestMostroViewSet)
router.register(r'viste-setup', QuestVistaViewSet)
router.register(r'png-assegnati', PngAssegnatoViewSet)
router.register(r'fasi', QuestFaseViewSet)
router.register(r'tasks', QuestTaskViewSet)
router.register(r'calendario-compiti', StaffCompitoViewSet, basename='calendario-compiti')
router.register(r'missioni', MissioneViewSet, basename='missioni')
router.register(r'missioni-risoluzioni', MissioneRisoluzioneViewSet, basename='missioni-risoluzioni')

router.register(r'staff/mostri-templates', MostroTemplateViewSet, basename='mostri-templates') # <--- NUOVA ROUTE
router.register(r'staff/infusioni', InfusioneMasterViewSet, basename='master-infusioni')
router.register(r'staff/tessiture',    TessituraMasterViewSet, basename='master-tessiture')
router.register(r'staff/cerimoniali', CerimonialeMasterViewSet, basename='master-cerimoniali')
router.register(r'staff/staff-offgame', StaffOffGameViewSet)
router.register(r'staff/pagine-regolamento', 
                PaginaRegolamentoViewSet, 
                basename='pagine-regolamento')
router.register(r'staff/pagine-regolamento-small', 
                PaginaRegolamentoSmallViewSet, 
                basename='pagine-regolamento-small')
router.register(r'staff/manuali-pdf',
                ManualePdfViewSet,
                basename='staff-manuali-pdf')
router.register(r'public/wiki-manuali',
                PublicManualePdfViewSet,
                basename='public-wiki-manuali')
router.register(r'staff/wiki-immagini', 
                StaffWikiImmagineViewSet, 
                basename='staff-wiki-immagini')
router.register(r'staff/wiki-buttons', 
                StaffWikiButtonWidgetViewSet, 
                basename='staff-wiki-buttons')
router.register(r'staff/wiki-tiers', 
                StaffWikiTierWidgetViewSet, 
                basename='staff-wiki-tiers')
router.register(r'staff/wiki-tier-collections',
                StaffWikiTierCollectionWidgetViewSet,
                basename='staff-wiki-tier-collections')
router.register(r'staff/wiki-mattoni',
                StaffWikiMattoniWidgetViewSet,
                basename='staff-wiki-mattoni')
router.register(
    r'staff/creazione-guidata/flussi',
    CreazioneGuidataFlussoViewSet,
    basename='staff-creazione-guidata-flussi',
)
router.register(
    r'staff/creazione-guidata/passi',
    CreazioneGuidataPassoViewSet,
    basename='staff-creazione-guidata-passi',
)
router.register(
    r'staff/creazione-guidata/scelte',
    CreazioneGuidataSceltaViewSet,
    basename='staff-creazione-guidata-scelte',
)
router.register(r'public/wiki-menu', PublicPaginaRegolamentoMenu, basename='public-wiki-menu')
router.register(r'public/wiki-page', PublicPaginaRegolamentoDetail, basename='public-wiki-page')
router.register(r'public/wiki-tabelle', PublicTabellaViewSet, basename='public-wiki-tabelle')
router.register(r'public/wiki-aure', PublicAuraViewSet, basename='public-wiki-aure')
router.register(r'public/wiki-tiers', PublicTierViewSet, basename='public-wiki-tiers')
router.register(r'public/wiki-immagini', PublicWikiImmagineViewSet, basename='public-wiki-immagini')
router.register(r'public/wiki-buttons', PublicWikiButtonWidgetViewSet, basename='public-wiki-buttons')
router.register(r'public/wiki-tier-widgets', PublicWikiTierWidgetViewSet, basename='public-wiki-tier-widgets')
router.register(r'public/wiki-tier-collections', PublicWikiTierCollectionWidgetViewSet, basename='public-wiki-tier-collections')
router.register(r'public/wiki-mattoni-widgets', PublicWikiMattoniWidgetViewSet, basename='public-wiki-mattoni-widgets')
router.register(r'public/eventi', PublicEventiViewSet, basename='public-eventi')
router.register(r'public/configurazione-sito', PublicConfigurazioneSitoViewSet, basename='public-configurazione-sito')
router.register(r'public/link-social', PublicLinkSocialViewSet, basename='public-link-social')
router.register(r'public/wiki-glossario', PublicWikiGlossarioViewSet, basename='public-wiki-glossario')

urlpatterns = [
    path('api/admin/maintenance-config/', AdminMaintenanceConfigView.as_view(), name='admin_maintenance_config'),
    path('api/android-app/', AndroidAppManifestView.as_view(), name='android_app_manifest'),
    path('api/android-app/download/', AndroidAppDownloadView.as_view(), name='android_app_download'),
    path('api/android-app/ticket/', AndroidAppDownloadTicketView.as_view(), name='android_app_ticket'),
    path('api/staff/android-app/', StaffAndroidAppView.as_view(), name='staff_android_app'),
    path('api/staff/dashboard-layout/', StaffDashboardLayoutView.as_view(), name='staff_dashboard_layout'),
    path('api/staff/wiki-staff-ops/sync/', StaffWikiStaffOpsView.as_view(), name='staff_wiki_staff_ops_sync'),
    path('iscrizioni-evento/eligibility/', iscrizioni_evento_eligibility),
    path('iscrizioni-evento/crea-ordine/', iscrizioni_evento_crea_ordine),
    path('iscrizioni-evento/cattura/', iscrizioni_evento_cattura),
    path('iscrizioni-evento/annulla/', iscrizioni_evento_annulla),
    path('pasti-in-game/mie/', pasti_in_game_miei),
    path('pasti-in-game/adesione/', pasti_in_game_salva),
    path('pasti-in-game/adesione/annulla/', pasti_in_game_annulla),
    path('api/creazione-guidata/impostazioni/', creazione_guidata_impostazioni, name='creazione_guidata_impostazioni'),
    path('api/creazione-guidata/stato/', creazione_guidata_stato, name='creazione_guidata_stato'),
    path('api/creazione-guidata/avvio/', creazione_guidata_avvio, name='creazione_guidata_avvio'),
    path('api/creazione-guidata/passi/<slug:slug>/', creazione_guidata_passo, name='creazione_guidata_passo'),
    path('api/wiki/menu/', get_wiki_menu, name='wiki_menu'),
    path('api/wiki/pagina/<slug:slug>/', get_wiki_page, name='wiki_page'),
    path('api/wiki/manuale.pdf', download_wiki_manual_pdf, name='wiki_manual_pdf'),
    path('api/wiki/manuale/genera/', generate_wiki_manual_snapshot, name='wiki_manual_generate'),
    path('api/wiki/manuale/latest.pdf', download_latest_wiki_manual_pdf, name='wiki_manual_latest_pdf'),
    path('api/wiki/manuali/', list_public_wiki_manuali, name='wiki_manuali_list'),
    path('api/wiki/manuali/<slug:slug>/latest.pdf', download_latest_manuale_pdf, name='wiki_manuale_latest_pdf'),
    path('api/wiki/image/<slug:slug>/', serve_wiki_image, name='wiki_image'),
    path('api/wiki/tier-display/<str:key>/', get_wiki_tier_display, name='wiki_tier_display'),
    path('api/wiki/tier-collection-display/<str:key>/', get_wiki_tier_collection_display, name='wiki_tier_collection_display'),
    path('api/wiki/mattoni-display/<str:key>/', get_wiki_mattoni_display, name='wiki_mattoni_display'),
    path('api/wiki/image-display/<str:key>/', get_wiki_image_display, name='wiki_image_display'),
    path('api/wiki/buttons-display/<str:key>/', get_wiki_buttons_display, name='wiki_buttons_display'),
    path('api/wiki/era-display/<str:key>/', get_wiki_era_display, name='wiki_era_display'),
    path('api/wiki/punteggi/', public_wiki_punteggi, name='wiki_punteggi'),
    path('api/calendario.ics', CalendarioCompitiIcsView.as_view(), name='calendario_ics'),
    path('api/calendario-compiti.ics', CalendarioCompitiIcsView.as_view(), name='calendario_compiti_ics'),
    path('api/', include(router.urls)),
]   