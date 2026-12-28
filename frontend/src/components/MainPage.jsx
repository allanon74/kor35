import React, { useState, useEffect, useMemo, useCallback, memo, useRef, lazy, Suspense } from 'react';
// --- LOGICA PWA ---
import { Link, useLocation, useNavigate } from 'react-router-dom';

import QrResultModal from './QrResultModal.jsx';
import MinigiocoModal from './minigioco/MinigiocoModal.jsx';
import { useCharacter } from './CharacterContext';
import { useMieiStaffCompiti } from './StaffCompitiWidget';
import { campagnaRuoloLabel } from '../lib/campagnaRuoli';
import { TimerOverlay } from './TimerOverlay';
import { getPilotNavigationConfig, fetchAuthenticated, fetchStaffMessages, socialGetNotifications, getArcanaPasswordStatus, normCampaignSlug, getQrCodeData, pilotSubsystemRepair, pilotSubsystemRecharge, pilotSubsystemSabota, carteGetStato, getMissioniEventoAttivo, contrattiGetAccesso, getPoolPgGiocatoreVisibili, sondaggiGetStato } from '../api';
import packageInfo from '../../package.json';
import { isWebPushEnabled } from '../lib/webpush';
import { ensureAppServiceWorker } from '../lib/appServiceWorker';
import { useSharedNowTs } from '../hooks/useSharedNowTs';
import { consumePendingPushAction } from '../lib/callDeepLink';

import {
Home, QrCode, Zap, TestTube2, Scroll, LogOut, Mail, Backpack, 
    Menu, X, UserCog, RefreshCw, Filter, DownloadCloud, ScrollText, 
    ArrowRightLeft, Gamepad2, Loader2, ExternalLink, Tag, Users, Sparkles,
    Pin, PinOff, Briefcase, ClipboardCheck, Globe, ChevronRight, Star,
    Key, HelpCircle, Watch, Trophy,     Store, Ship, CreditCard, ListTodo, Wallet, FileSignature,
    Dices
} from 'lucide-react';

// GameTab resta eager: first paint su /app/play (tab di default).
import GameTab from './GameTab.jsx';
import JobRequestsWidget from './JobRequestsWidget.jsx';
import RazzaModal, { stripRazzaPrefix } from './RazzaCollapsible';
import { getStatValueBySigla, DEFAULT_STIVA_ACCESS_STAT_SIGLA } from '../lib/pilotStats.js';

// --- [MODIFICA] Import Modale Password ---
import PasswordChangeModal from './PasswordChangeModal.jsx';
import AppToastStack from './AppToastStack.jsx';
import { emitToast, onToast } from '../utils/toastBus';

// --- [MODIFICA] Import Modale Wiki Help ---
import WikiHelpModal from './WikiHelpModal.jsx';
import AndroidAppUpdateBanner from './AndroidAppUpdateBanner';

// VERSIONE APP
const APP_VERSION = packageInfo.version;
const BUILD_VERSION = (import.meta.env.VITE_BUILD_VERSION || '').trim();
const BUILD_SHA = (import.meta.env.VITE_BUILD_SHA || '').trim();

/** Loader dinamici: usati sia da React.lazy sia dal preload su hover/touch. */
const TAB_LOADERS = {
  home: () => import('./HomeTab.jsx'),
  watch: () => import('./WatchTab.jsx'),
  admin_msg: () => import('./AdminMessageTab.jsx'),
  inventario: () => import('./InventoryTab.jsx'),
  abilita: () => import('./AbilitaTab.jsx'),
  tessiture: () => import('./TessitureTab.jsx'),
  infusioni: () => import('./InfusioniTab.jsx'),
  cerimoniali: () => import('./CerimonialiTab.jsx'),
  negozi: () => import('./NegoziMercanteTab.jsx'),
  'stiva-nave': () => import('./StivaNaveTab.jsx'),
  qr: () => import('./QrTab.jsx'),
  messaggi: () => import('./MessaggiTab.jsx'),
  notifiche: () => import('./NotificheTab.jsx'),
  logs: () => import('./LogViewer.jsx'),
  transazioni: () => import('./TransazioniViewer.jsx'),
  economia: () => import('./EconomiaTab.jsx'),
  personaggi: () => import('./PersonaggiTab.jsx'),
  tasks: () => import('./TasksTab.jsx'),
  scommesse: () => import('./ScommesseTab.jsx'),
  carte: () => import('./CarteCollezionabiliTab.jsx'),
  contratti: () => import('./ContrattiTab.jsx'),
  sondaggio: () => import('./SondaggioTab.jsx'),
};

const lazyTab = (id) => lazy(TAB_LOADERS[id]);

const HomeTab = lazyTab('home');
const WatchTab = lazyTab('watch');
const AdminMessageTab = lazyTab('admin_msg');
const PoolSorteggioPlayerTab = lazy(() => import('./PoolSorteggioPlayerTab.jsx'));

const POOL_PLAYER_TAB_PREFIX = 'pool-pg-';

function isPoolPlayerTabId(tabId) {
  return typeof tabId === 'string' && tabId.startsWith(POOL_PLAYER_TAB_PREFIX);
}

function poolIdFromTab(tabId) {
  return isPoolPlayerTabId(tabId) ? tabId.slice(POOL_PLAYER_TAB_PREFIX.length) : '';
}

const preloadTabChunk = (tabId) => {
  const loader = TAB_LOADERS[tabId];
  if (!loader) return;
  try {
    loader();
  } catch {
    /* noop */
  }
};

// CONFIGURAZIONE TAB DISPONIBILI
const AVAILABLE_TABS = [
    { id: 'inventario', label: 'Inventario', icon: Backpack, component: lazyTab('inventario') },
    { id: 'abilita', label: 'Abilità', icon: Zap, component: lazyTab('abilita') },
    { id: 'tessiture', label: 'Tessiture', icon: Scroll, component: lazyTab('tessiture') },
    { id: 'infusioni', label: 'Infusioni', icon: TestTube2, component: lazyTab('infusioni') },
    { id: 'cerimoniali', label: 'Cerimoniali', icon: Users, component: lazyTab('cerimoniali') },
    { id: 'negozi', label: 'Negozi', icon: Store, component: lazyTab('negozi'), requiresModulo: 'negozi' },
    { id: 'stiva-nave', label: 'Stiva nave', icon: Ship, component: lazyTab('stiva-nave'), requiresStivaAccess: true, requiresModulo: 'pilotaggio' },
    { id: 'qr', label: 'Scanner', icon: QrCode, component: lazyTab('qr') },
    { id: 'messaggi', label: 'Messaggi', icon: Mail, component: lazyTab('messaggi') },
    { id: 'logs', label: 'Diario', icon: ScrollText, component: lazyTab('logs') },
    { id: 'transazioni', label: 'Transazioni', icon: ArrowRightLeft, component: lazyTab('transazioni') },
    { id: 'economia', label: 'Economia', icon: Wallet, component: lazyTab('economia'), requiresModulo: 'conto_deposito' },
    { id: 'personaggi', label: 'Personaggi', icon: Users, component: lazyTab('personaggi') },
    { id: 'tasks', label: 'Tasks', icon: ListTodo, component: lazyTab('tasks'), requiresModulo: 'tasks', requiresEventoAttivo: true },
    { id: 'scommesse', label: 'Scommesse', icon: Trophy, component: lazyTab('scommesse'), requiresModulo: 'scommesse' },
    { id: 'carte', label: 'Carte', icon: CreditCard, component: lazyTab('carte'), requiresCarteAccess: true, requiresModulo: 'carte' },
    { id: 'contratti', label: 'Contratti', icon: FileSignature, component: lazyTab('contratti'), requiresContrattiAccess: true, requiresModulo: 'contratti' },
    { id: 'sondaggio', label: 'Sondaggio', icon: ClipboardCheck, component: lazyTab('sondaggio'), requiresSondaggioAccess: true },
];

const DEFAULT_SHORTCUTS = ['inventario', 'abilita', 'messaggi', 'qr'];

/** Polling stato evento per la tab Tasks: deve comparire/sparire in pochi secondi. */
const TASKS_EVENTO_POLL_MS = 15000;

const TabLoadingFallback = () => (
  <div className="h-full flex items-center justify-center bg-gray-900/40" role="status" aria-label="Caricamento scheda">
    <div className="animate-spin rounded-full h-10 w-10 border-t-2 border-b-2 border-indigo-500" />
  </div>
);

// Mappatura tab -> slug pagina wiki
// Nota: gli slug sono unici nel database, le pagine sono organizzate gerarchicamente tramite parent
/** Ripristino tab dopo standby / riapertura PWA (sessione browser). */
const MAIN_TAB_STORAGE_KEY = 'kor35_main_active_tab';

function isValidMainTabId(tabId) {
    if (!tabId) return false;
    // legacy: tab=notifiche ora vive come subtab di messaggi
    if (tabId === 'notifiche') return true;
    // legacy: tab=consumabili ora è una vista dell'inventario
    if (tabId === 'consumabili') return true;
    if (tabId === 'game' || tabId === 'home' || tabId === 'admin_msg' || tabId === 'watch') return true;
    if (isPoolPlayerTabId(tabId)) return true;
    return AVAILABLE_TABS.some((t) => t.id === tabId);
}

function normalizeMainTabId(tabId) {
    if (tabId === 'notifiche') return 'messaggi';
    if (tabId === 'consumabili') return 'inventario';
    return tabId;
}

const INVENTARIO_VISTE = {
    physical: '',
    grafts: 'innesti',
    serie: 'serie',
    consumabili: 'consumabili',
};

function vistaInventarioDaSub(sub) {
    if (sub === 'innesti') return 'grafts';
    if (sub === 'serie') return 'serie';
    if (sub === 'consumabili') return 'consumabili';
    return 'physical';
}

function readInventarioVista() {
    if (typeof window === 'undefined') return 'physical';
    try {
        const params = new URLSearchParams(window.location.search);
        const urlTab = params.get('tab');
        if (urlTab === 'consumabili') return 'consumabili';
        if (urlTab === 'inventario') return vistaInventarioDaSub(params.get('sub'));
        if (sessionStorage.getItem(MAIN_TAB_STORAGE_KEY) === 'consumabili') return 'consumabili';
    } catch (e) {
        /* noop */
    }
    return 'physical';
}

function readStoredMainTab() {
    if (typeof window === 'undefined') return 'game';
    try {
        const params = new URLSearchParams(window.location.search);
        const urlTab = params.get('tab');
        if (isValidMainTabId(urlTab)) return normalizeMainTabId(urlTab);
        const stored = sessionStorage.getItem(MAIN_TAB_STORAGE_KEY);
        if (isValidMainTabId(stored)) return normalizeMainTabId(stored);
    } catch (e) {
        /* noop */
    }
    return 'game';
}

const TAB_TO_WIKI_SLUG = {
    'inventario': 'inventario',
    'abilita': 'abilita',
    'tessiture': 'tessiture',
    'infusioni': 'infusioni',
    'cerimoniali': 'cerimoniali',
    'messaggi': 'messaggi',
    'notifiche': 'notifiche',
    'qr': 'scanner-qr',
    'logs': 'diario',
    'transazioni': 'transazioni',
    'personaggi': 'gestione-personaggio',
    'tasks': 'navigazione-app',
    'social': 'social',
    'consumabili': 'consumabili',
    'stiva-nave': 'componenti-nave-riparazione',
    'scommesse': 'scommesse',
    'home': 'gestione-personaggio',
    'game': 'navigazione-app',
    'watch': 'smartwatch-wear-os',
};

const MainPage = ({ token, onLogout, onSwitchToMaster }) => {
  const location = useLocation();
  const navigate = useNavigate();
  const [activeTab, setActiveTab] = useState(readStoredMainTab);
  const [inventarioVista, setInventarioVista] = useState(readInventarioVista);
  const [messaggiViewMode, setMessaggiViewMode] = useState('chat');
  const [qrResultData, setQrResultData] = useState(null);
  const [minigiocoPayload, setMinigiocoPayload] = useState(null);
  const [pilotRepairing, setPilotRepairing] = useState(false);
  const [pilotRecharging, setPilotRecharging] = useState(false);
  const [pilotSaboting, setPilotSaboting] = useState(false);
  const [stivaAccessSigla, setStivaAccessSigla] = useState(DEFAULT_STIVA_ACCESS_STAT_SIGLA);
  const [carteTabEnabled, setCarteTabEnabled] = useState(false);
  const [contrattiTabEnabled, setContrattiTabEnabled] = useState(false);
  const [sondaggioTabEnabled, setSondaggioTabEnabled] = useState(false);
  const [sondaggioStatoPronto, setSondaggioStatoPronto] = useState(false);
  const [sondaggiDaCompilare, setSondaggiDaCompilare] = useState(0);
  const [tasksEventoStato, setTasksEventoStato] = useState(null);
  const [poolVisibili, setPoolVisibili] = useState([]);
  const [poolTabsReady, setPoolTabsReady] = useState(false);
  const minigiocoIntentRef = useRef(null);
  const [isMenuOpen, setIsMenuOpen] = useState(false);
  
  // --- [MODIFICA] Stato per Modale Password e Notifiche Staff ---
  const [isPasswordModalOpen, setIsPasswordModalOpen] = useState(false);
  const [forceSetLocalPassword, setForceSetLocalPassword] = useState(false);
  const [showLocalPasswordReminder, setShowLocalPasswordReminder] = useState(false);
  const [staffUnreadCount, setStaffUnreadCount] = useState(0);
  const [socialUnreadCount, setSocialUnreadCount] = useState(0);
  
  // --- [MODIFICA] Stato per Modale Wiki Help ---
  const [isWikiHelpOpen, setIsWikiHelpOpen] = useState(false);
  const [currentWikiSlug, setCurrentWikiSlug] = useState(null);
  const [messageComposeTarget, setMessageComposeTarget] = useState(null);
  const sharedNowTs = useSharedNowTs();
  const [toasts, setToasts] = useState([]);
  
  // STATO SHORTCUTS (Default salvagente)
  const [userShortcuts, setUserShortcuts] = useState(DEFAULT_SHORTCUTS);

  // Preload chunk della tab attiva + pin di default (Edge Wi‑Fi).
  useEffect(() => {
    preloadTabChunk(activeTab);
    DEFAULT_SHORTCUTS.forEach(preloadTabChunk);
    preloadTabChunk('home');
  }, [activeTab]);

  useEffect(() => {
    if (!isMenuOpen) return undefined;
    const onKey = (e) => {
      if (e.key === 'Escape') setIsMenuOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isMenuOpen]);

  useEffect(() => {
    const unsubscribe = onToast((toast) => {
      setToasts((prev) => [
        ...prev,
        {
          id: `${Date.now()}-${Math.random().toString(16).slice(2)}`,
          type: toast.type || 'info',
          title: toast.title || '',
          message: toast.message || '',
          durationMs: toast.durationMs || 3000,
        },
      ]);
    });
    return unsubscribe;
  }, []);

  const dismissToast = useCallback((id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  // --- LOGICA PWA (temporaneamente disattivata per stabilità runtime) ---
  const needRefresh = false;
  const setNeedRefresh = () => {};
  const updateServiceWorker = async () => {
    try {
      if ('serviceWorker' in navigator) {
        const regs = await navigator.serviceWorker.getRegistrations();
        await Promise.all(regs.map(r => r.unregister()));
      }
    } catch (e) {
      // noop
    }
    window.location.reload();
  };

  // Safety net: non disinstallare più lo SW solo perché il push è off —
  // serve al precache shell / offline. Il push resta opzionale via webpush.js.
  useEffect(() => {
    ensureAppServiceWorker();
  }, []);

  // --- COOLDOWN FURTO ---
  const [stealCooldownEnd, setStealCooldownEnd] = useState(0);
  const [cooldownTimer, setCooldownTimer] = useState(0);
  const isStealingOnCooldown = Date.now() < stealCooldownEnd;

  useEffect(() => {
    if (isStealingOnCooldown) {
      const updateTimer = () => {
        const secondsLeft = Math.ceil((stealCooldownEnd - Date.now()) / 1000);
        setCooldownTimer(secondsLeft > 0 ? secondsLeft : 0);
      };
      updateTimer();
      const interval = setInterval(updateTimer, 1000);
      return () => clearInterval(interval);
    } else {
      setCooldownTimer(0);
    }
  }, [stealCooldownEnd, isStealingOnCooldown]);

  const handleStealSuccess = () => {
    setStealCooldownEnd(Date.now() + 30000);
    closeQrModal();
  };

  // --- CONTEXT ---
  const {
    personaggiList,
    selectedCharacterId,
    preferredCharacterId,
    selectedCharacterData,
    refreshCharacterData,
    punteggiList,
    activeTimers,
    removeTimerState,
    refreshActiveTimers,  
    selectCharacter,
    setPreferredCharacter,
    fetchPersonaggi,
    isLoading,
    isAdmin,
    viewAll,
    toggleViewAll,
    adminPendingCount,
    unreadCount, 
    campaigns,
    activeCampaign,
    changeActiveCampaign,
    isCampaignMaster,
    isCampaignStaffer,
    isCampaignHeadMaster,
    canSeeStaffCompiti,
    canAccessModulo,
  } = useCharacter();

  useEffect(() => {
    refreshActiveTimers?.();
  }, [activeTab, refreshActiveTimers]);

  const { aperti: compitiAperti } = useMieiStaffCompiti(onLogout, { enabled: !!canSeeStaffCompiti });
  const compitiApertiCount = compitiAperti.length;

  useEffect(() => {
    let cancelled = false;
    getPilotNavigationConfig(() => {})
      .then((data) => {
        if (cancelled) return;
        const sigla = data?.sigle?.stiva_app || data?.sigle?.ingegneria;
        if (sigla) setStivaAccessSigla(String(sigla).toUpperCase());
      })
      .catch(() => {});
    return () => { cancelled = true; };
  }, []);

  const listWatchRowForSelected = useMemo(() => {
    if (!selectedCharacterId) return null;
    return (personaggiList || []).find((p) => String(p.id) === String(selectedCharacterId));
  }, [personaggiList, selectedCharacterId]);

  /** Tab Watch visibile solo se lo staff ha abilitato il device per il PG (dettaglio o fallback lista). */
  const watchTabEnabled = useMemo(() => {
    if (!selectedCharacterId) return false;
    if (!selectedCharacterData) return !!listWatchRowForSelected?.watch_enabled;
    const v = selectedCharacterData.watch_enabled;
    if (v !== undefined && v !== null) return !!v;
    return !!listWatchRowForSelected?.watch_enabled;
  }, [selectedCharacterId, selectedCharacterData, listWatchRowForSelected]);

  /** Tab Stiva nave: visibile se il PG ha la statistica di accesso configurata (> 0). */
  const stivaTabEnabled = useMemo(() => {
    if (!selectedCharacterId || !selectedCharacterData) return false;
    return (
      getStatValueBySigla(
        selectedCharacterData,
        punteggiList,
        stivaAccessSigla,
      ) > 0
    );
  }, [selectedCharacterId, selectedCharacterData, punteggiList, stivaAccessSigla]);

  useEffect(() => {
    let cancelled = false;
    const loadCarteStato = async () => {
      if (!selectedCharacterId) {
        setCarteTabEnabled(false);
        return;
      }
      try {
        const stato = await carteGetStato(selectedCharacterId, onLogout);
        if (!cancelled) setCarteTabEnabled(!!stato?.puo_accedere);
      } catch {
        if (!cancelled) setCarteTabEnabled(false);
      }
    };
    loadCarteStato();
    return () => { cancelled = true; };
  }, [selectedCharacterId, onLogout]);

  const contrattiModuloOk = canAccessModulo('contratti');

  useEffect(() => {
    let cancelled = false;
    const loadContrattiAccesso = async () => {
      if (!contrattiModuloOk || !selectedCharacterId) {
        setContrattiTabEnabled(false);
        return;
      }
      try {
        const stato = await contrattiGetAccesso(selectedCharacterId, onLogout);
        if (!cancelled) setContrattiTabEnabled(!!stato?.visibile);
      } catch {
        if (!cancelled) setContrattiTabEnabled(false);
      }
    };
    loadContrattiAccesso();
    return () => { cancelled = true; };
  }, [contrattiModuloOk, selectedCharacterId, onLogout]);

  useEffect(() => {
    let cancelled = false;
    setSondaggioStatoPronto(false);
    const loadSondaggi = async () => {
      if (!selectedCharacterId) {
        setSondaggioTabEnabled(false);
        setSondaggiDaCompilare(0);
        setSondaggioStatoPronto(true);
        return;
      }
      try {
        const stato = await sondaggiGetStato(selectedCharacterId, onLogout);
        if (cancelled) return;
        setSondaggioTabEnabled(!!stato?.visibile);
        setSondaggiDaCompilare(Number(stato?.da_compilare) || 0);
      } catch {
        if (!cancelled) {
          setSondaggioTabEnabled(false);
          setSondaggiDaCompilare(0);
        }
      } finally {
        if (!cancelled) setSondaggioStatoPronto(true);
      }
    };
    loadSondaggi();
    return () => { cancelled = true; };
  }, [selectedCharacterId, onLogout]);

  const tasksModuloOk = canAccessModulo('tasks');

  /**
   * Tab Tasks: visibile per tutta la durata di un evento in corso e nascosta appena
   * viene terminato. Il polling è breve e si riallinea a ogni ritorno in primo piano;
   * un errore di rete non nasconde la tab (si mantiene l'ultimo stato noto).
   */
  useEffect(() => {
    let cancelled = false;
    if (!tasksModuloOk || !selectedCharacterId) {
      setTasksEventoStato(null);
      return undefined;
    }
    const load = async () => {
      try {
        const data = await getMissioniEventoAttivo(selectedCharacterId, onLogout);
        if (cancelled) return;
        setTasksEventoStato({
          attivo: !!data?.attivo,
          iscritto: data?.iscritto === null || data?.iscritto === undefined ? null : !!data.iscritto,
          titolo: data?.titolo || null,
          startedAt: data?.started_at || null,
        });
      } catch {
        /* rete instabile: non nascondere la tab, si riprova al prossimo giro */
      }
    };
    load();
    const timer = setInterval(load, TASKS_EVENTO_POLL_MS);
    const onWake = () => {
      if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;
      load();
    };
    window.addEventListener('focus', onWake);
    window.addEventListener('online', onWake);
    document.addEventListener('visibilitychange', onWake);
    return () => {
      cancelled = true;
      clearInterval(timer);
      window.removeEventListener('focus', onWake);
      window.removeEventListener('online', onWake);
      document.removeEventListener('visibilitychange', onWake);
    };
  }, [tasksModuloOk, onLogout, activeCampaign, selectedCharacterId]);

  const tasksEventoAttivo = !!tasksEventoStato?.attivo;

  useEffect(() => {
    let cancelled = false;
    if (!selectedCharacterId) {
      setPoolVisibili([]);
      setPoolTabsReady(true);
      return undefined;
    }
    setPoolTabsReady(false);
    const load = async () => {
      try {
        const data = await getPoolPgGiocatoreVisibili(selectedCharacterId, onLogout);
        if (!cancelled) setPoolVisibili(Array.isArray(data?.results) ? data.results : []);
      } catch {
        if (!cancelled) setPoolVisibili([]);
      } finally {
        if (!cancelled) setPoolTabsReady(true);
      }
    };
    load();
    return () => { cancelled = true; };
  }, [selectedCharacterId, onLogout, activeCampaign]);

  const poolPlayerTabs = useMemo(
    () =>
      (poolVisibili || []).map((pool) => ({
        id: `${POOL_PLAYER_TAB_PREFIX}${pool.id}`,
        label: pool.nome,
        icon: Dices,
        poolId: pool.id,
        isPoolTab: true,
      })),
    [poolVisibili],
  );

  const isMainTabVisible = useCallback(
    (tab) => {
      if (tab.requiresModulo && !canAccessModulo(tab.requiresModulo)) return false;
      if (tab.requiresEventoAttivo && !tasksEventoAttivo) return false;
      if (tab.requiresStivaAccess) return stivaTabEnabled;
      if (tab.requiresCarteAccess) return carteTabEnabled;
      if (tab.requiresContrattiAccess) return contrattiTabEnabled;
      if (tab.requiresSondaggioAccess) return sondaggioTabEnabled;
      return true;
    },
    [stivaTabEnabled, carteTabEnabled, contrattiTabEnabled, sondaggioTabEnabled, tasksEventoAttivo, canAccessModulo],
  );

  const [razzaModalOpen, setRazzaModalOpen] = useState(false);

  const auraInnataRecord = useMemo(
    () => (punteggiList || []).find((p) => p.tipo === 'AU' && String(p.sigla || '').toUpperCase() === 'AIN'),
    [punteggiList]
  );

  const razzaHeader = useMemo(() => {
    const isTrattoInnita = (ab) =>
      ab?.is_tratto_aura &&
      ab?.aura_riferimento &&
      String(ab.aura_riferimento.sigla || '').toUpperCase() === 'AIN';
    const abilita = selectedCharacterData?.abilita_possedute || [];
    const arch = abilita.find(
      (ab) => isTrattoInnita(ab) && (ab.livello_riferimento === 0 || ab.livello_riferimento === 1)
    );
    const forma = abilita.find((ab) => isTrattoInnita(ab) && ab.livello_riferimento === 2);
    const archLabel = arch ? stripRazzaPrefix(arch.nome) : 'Umano';
    const formaLabel = forma ? stripRazzaPrefix(forma.nome) : null;
    const full = formaLabel ? `${archLabel} ${formaLabel}` : archLabel;
    return { full, canEdit: !!selectedCharacterData?.can_edit_razza };
  }, [selectedCharacterData]);

  useEffect(() => {
    const onOpen = () => {
      if (razzaHeader?.canEdit) setRazzaModalOpen(true);
    };
    window.addEventListener('kor35:open-razza-modal', onOpen);
    return () => window.removeEventListener('kor35:open-razza-modal', onOpen);
  }, [razzaHeader]);

  // CARICAMENTO INIZIALE
  useEffect(() => {
    if (token) fetchPersonaggi();
  }, [token, fetchPersonaggi]);

  // Legge il tab dalla URL quando cambia (deep-link, bookmark): /app?tab=watch
  useEffect(() => {
    const params = new URLSearchParams(location.search);
    const urlTab = params.get('tab');
    const urlSub = params.get('sub');
    if (urlTab === 'consumabili') {
      setActiveTab('inventario');
      setInventarioVista('consumabili');
      return;
    }
    if (urlTab === 'notifiche') {
      setActiveTab('messaggi');
      setMessaggiViewMode('notifiche');
      return;
    }
    if (isValidMainTabId(urlTab)) {
      setActiveTab(normalizeMainTabId(urlTab));
    }
    if (urlTab === 'inventario') {
      setInventarioVista(vistaInventarioDaSub(urlSub));
    }
    if (urlTab === 'messaggi' && ['chat', 'annunci', 'notifiche'].includes(urlSub)) {
      setMessaggiViewMode(urlSub);
    }
  }, [location.search]);

  useEffect(() => {
    const onOpenMessaggi = () => {
      setActiveTab('messaggi');
      setMessaggiViewMode('chat');
    };
    const onOpenNotifiche = () => {
      setActiveTab('messaggi');
      setMessaggiViewMode('notifiche');
    };
    const onMessaggiView = (ev) => {
      const mode = ev?.detail?.viewMode;
      if (['chat', 'annunci', 'notifiche'].includes(mode)) {
        setMessaggiViewMode(mode);
      }
    };
    window.addEventListener('kor35:open-messaggi', onOpenMessaggi);
    window.addEventListener('kor35:open-notifiche', onOpenNotifiche);
    window.addEventListener('kor35:messaggi-view', onMessaggiView);
    // Cold start da tap FCM: consuma pending salvato prima del mount.
    consumePendingPushAction();
    return () => {
      window.removeEventListener('kor35:open-messaggi', onOpenMessaggi);
      window.removeEventListener('kor35:open-notifiche', onOpenNotifiche);
      window.removeEventListener('kor35:messaggi-view', onMessaggiView);
    };
  }, []);


  useEffect(() => {
    if (activeTab === 'notifiche') {
      setActiveTab('messaggi');
      setMessaggiViewMode('notifiche');
    }
  }, [activeTab]);

  // Persiste il tab così dopo standby / kill soft del browser si torna alla stessa schermata.
  useEffect(() => {
    try {
      if (isValidMainTabId(activeTab)) {
        sessionStorage.setItem(MAIN_TAB_STORAGE_KEY, activeTab);
      }
    } catch (e) {
      /* noop */
    }
  }, [activeTab]);

  // Sincronizza ?tab= nell'URL (replace) così OS e PWA ripristinano la vista corretta al wake.
  useEffect(() => {
    if (!isValidMainTabId(activeTab) && activeTab !== 'notifiche') return;
    try {
      const params = new URLSearchParams(location.search);
      const tabForUrl = activeTab === 'notifiche' ? 'messaggi' : normalizeMainTabId(activeTab);
      const desiredSub = tabForUrl === 'messaggi'
        ? messaggiViewMode
        : tabForUrl === 'inventario'
          ? (INVENTARIO_VISTE[inventarioVista] || '')
          : '';
      let changed = false;
      if (params.get('tab') !== tabForUrl) {
        params.set('tab', tabForUrl);
        changed = true;
      }
      if (desiredSub && desiredSub !== 'chat') {
        if (params.get('sub') !== desiredSub) {
          params.set('sub', desiredSub);
          changed = true;
        }
      } else if (params.has('sub')) {
        params.delete('sub');
        changed = true;
      }
      if (!changed) return;
      const q = params.toString();
      navigate({ pathname: location.pathname, search: q ? `?${q}` : '' }, { replace: true });
    } catch (e) {
      /* noop */
    }
  }, [activeTab, inventarioVista, messaggiViewMode, navigate, location.pathname, location.search]);

  useEffect(() => {
    const params = new URLSearchParams(location.search);
    const composeTargetId = params.get('compose_target_id');
    if (!composeTargetId) return;
    const composeTargetName = params.get('compose_target_nome');
    setMessageComposeTarget({
      id: composeTargetId,
      nome: composeTargetName || `PG ${composeTargetId}`,
      isStaff: false,
    });
  }, [location.search]);

  // --- [MODIFICA] POLLING MESSAGGI STAFF (Solo per Staff) ---
  useEffect(() => {
    let interval;
    if (isCampaignStaffer) {
        const checkStaffMessages = async () => {
            try {
                // Recupera messaggi staff e conta quelli non letti (assumendo che l'API restituisca una lista)
                // Se l'API supporta il conteggio diretto è meglio, altrimenti filtriamo lato client
                const msgs = await fetchStaffMessages(onLogout);
                if (Array.isArray(msgs)) {
                    const unread = msgs.filter(m => !m.letto).length;
                    setStaffUnreadCount(unread);
                }
            } catch (e) {
                console.error("Errore check messaggi staff", e);
            }
        };
        
        checkStaffMessages();
        // Controllo ogni 60 secondi
        interval = setInterval(checkStaffMessages, 60000);
    }
    return () => clearInterval(interval);
  }, [isCampaignStaffer, onLogout]);

  useEffect(() => {
    let interval;
    if (!selectedCharacterId) {
      setSocialUnreadCount(0);
      return undefined;
    }
    const notificationsSeenKey = `social_notifications_seen_at:${selectedCharacterId}`;
    const checkSocialNotifications = async () => {
      try {
        const since = localStorage.getItem(notificationsSeenKey);
        const data = await socialGetNotifications(selectedCharacterId, onLogout, {
          limit: 30,
          since: since || undefined,
        });
        const unread = Number(data?.unread_count || 0);
        setSocialUnreadCount(Number.isFinite(unread) ? unread : 0);
      } catch (e) {
        console.error('Errore check notifiche social', e);
      }
    };
    checkSocialNotifications();
    interval = setInterval(checkSocialNotifications, 60000);
    return () => clearInterval(interval);
  }, [selectedCharacterId, onLogout]);

  useEffect(() => {
    let mounted = true;
    const loadArcanaPasswordStatus = async () => {
      try {
        const status = await getArcanaPasswordStatus(onLogout);
        if (!mounted) return;
        const shouldShow = !!status?.show_reminder;
        setShowLocalPasswordReminder(shouldShow);
        setForceSetLocalPassword(shouldShow);
      } catch (_err) {
        if (mounted) {
          setShowLocalPasswordReminder(false);
          setForceSetLocalPassword(false);
        }
      }
    };
    loadArcanaPasswordStatus();
    return () => {
      mounted = false;
    };
  }, [token, onLogout]);

  // Nota: non forziamo piu il tab "personaggi" quando manca selectedCharacterId.
  // Il rendering dei tab gestisce gia il fallback "Nessun Personaggio Selezionato"
  // evitando loop di navigazione URL/tab.

  // CARICAMENTO PREFERENZE UI DAL DB
  useEffect(() => {
      if (selectedCharacterData) {
          if (selectedCharacterData.impostazioni_ui?.shortcuts) {
              const mapped = selectedCharacterData.impostazioni_ui.shortcuts.map((id) => (
                id === 'consumabili' ? 'inventario' : id
              ));
              setUserShortcuts(mapped.filter((id, index) => mapped.indexOf(id) === index));
          } else {
              setUserShortcuts(DEFAULT_SHORTCUTS);
          }
      }
  }, [selectedCharacterData]);

  // SALVATAGGIO PREFERENZE
  const toggleShortcut = async (tabId) => {
      if (!selectedCharacterId) return;

      const oldShortcuts = [...userShortcuts];
      let newShortcuts;

      if (userShortcuts.includes(tabId)) {
          newShortcuts = userShortcuts.filter(id => id !== tabId);
      } else {
          if (userShortcuts.length >= 4) {
              emitToast({
                type: 'warning',
                title: 'Limite shortcut',
                message: 'Puoi fissare al massimo 4 schede nella barra inferiore.',
              });
              return;
          }
          newShortcuts = [...userShortcuts, tabId];
      }

      setUserShortcuts(newShortcuts);

      try {
          await fetchAuthenticated(`/api/personaggi/api/personaggi/${selectedCharacterId}/`, 
            {
              method: 'PATCH',
              headers: {
                  'Content-Type': 'application/json'
              },
              body: JSON.stringify({
                  impostazioni_ui: { 
                      ...(selectedCharacterData.impostazioni_ui || {}),
                      shortcuts: newShortcuts 
                  }
              })
            }, 
            onLogout
          );
      } catch (error) {
          console.error("Errore salvataggio shortcuts", error);
          setUserShortcuts(oldShortcuts);
          emitToast({
            type: 'error',
            title: 'Salvataggio fallito',
            message: 'Impossibile salvare le preferenze sul server.',
          });
      }
  };

  const handleScanSuccess = useCallback((jsonData) => {
    if (jsonData?.tipo_modello === 'minigioco_richiesto') {
      setMinigiocoPayload(jsonData);
      return;
    }
    setQrResultData(jsonData);
  }, []);

  const closeQrModal = useCallback(() => setQrResultData(null), []);
  const closeMinigiocoModal = useCallback(() => {
    setMinigiocoPayload(null);
    minigiocoIntentRef.current = null;
  }, []);

  const handlePilotRipara = useCallback(
    async (qrId, needsMinigioco, componentiScelti = null) => {
      if (!selectedCharacterId) {
        setQrResultData({
          tipo_modello: 'errore',
          messaggio: 'Seleziona un personaggio per riparare il sottosistema.',
        });
        return;
      }
      setPilotRepairing(true);
      try {
        if (needsMinigioco) {
          minigiocoIntentRef.current = { type: 'pilot_ripara', qrId, componentiScelti };
          const gate = await getQrCodeData(qrId, onLogout, selectedCharacterId, null, { pilotRipara: true });
          if (gate?.tipo_modello === 'minigioco_richiesto') {
            setMinigiocoPayload(gate);
            return;
          }
          minigiocoIntentRef.current = null;
          if (gate?.tipo_modello === 'minigioco_bloccato') {
            setQrResultData(gate);
            return;
          }
          setQrResultData(gate);
          return;
        }
        const result = await pilotSubsystemRepair(
          qrId,
          selectedCharacterId,
          onLogout,
          null,
          componentiScelti,
        );
        setQrResultData(result);
      } catch (e) {
        minigiocoIntentRef.current = null;
        setQrResultData({
          tipo_modello: 'errore',
          messaggio: e.message || 'Riparazione non riuscita.',
        });
      } finally {
        setPilotRepairing(false);
      }
    },
    [onLogout, selectedCharacterId]
  );

  const handlePilotRicarica = useCallback(
    async (qrId, componentiScelti = null) => {
      if (!selectedCharacterId) {
        setQrResultData({
          tipo_modello: 'errore',
          messaggio: 'Seleziona un personaggio per ricaricare il sottosistema.',
        });
        return;
      }
      setPilotRecharging(true);
      try {
        const result = await pilotSubsystemRecharge(
          qrId,
          selectedCharacterId,
          onLogout,
          componentiScelti,
        );
        setQrResultData(result);
      } catch (e) {
        setQrResultData({
          tipo_modello: 'errore',
          messaggio: e.message || 'Ricarica non riuscita.',
        });
      } finally {
        setPilotRecharging(false);
      }
    },
    [onLogout, selectedCharacterId],
  );

  const handlePilotSabota = useCallback(
    async (qrId) => {
      if (!selectedCharacterId) {
        setQrResultData({
          tipo_modello: 'errore',
          messaggio: 'Seleziona un personaggio per sabotare il subsistema.',
        });
        return;
      }
      setPilotSaboting(true);
      try {
        const result = await pilotSubsystemSabota(qrId, selectedCharacterId, onLogout);
        setQrResultData(result);
      } catch (e) {
        setQrResultData({
          tipo_modello: 'errore',
          messaggio: e.message || 'Sabotaggio non riuscito.',
        });
      } finally {
        setPilotSaboting(false);
      }
    },
    [onLogout, selectedCharacterId]
  );

  const handleMinigiocoUnlocked = useCallback(
    async (sessionId, qrcodeId, messaggio) => {
      setMinigiocoPayload(null);
      const intent = minigiocoIntentRef.current;
      minigiocoIntentRef.current = null;

      if (intent?.type === 'pilot_ripara') {
        setPilotRepairing(true);
        try {
          const result = await pilotSubsystemRepair(
            intent.qrId || qrcodeId,
            selectedCharacterId,
            onLogout,
            sessionId,
            intent.componentiScelti ?? null,
          );
          if (messaggio && result && !result.messaggio) {
            result._minigioco_messaggio = messaggio;
          }
          setQrResultData(result);
        } catch (e) {
          setQrResultData({
            tipo_modello: 'errore',
            messaggio: e.message || 'Riparazione non riuscita dopo il minigioco.',
          });
        } finally {
          setPilotRepairing(false);
        }
        return;
      }

      try {
        const effect = await getQrCodeData(qrcodeId, onLogout, selectedCharacterId, sessionId);
        if (effect) {
          if (messaggio && !effect.messaggio) {
            effect._minigioco_messaggio = messaggio;
          }
          // Serve a POST acquisisci quando il minigioco è "ogni scansione".
          effect._minigioco_session_id = sessionId;
        }
        setQrResultData(effect);
      } catch (e) {
        setQrResultData({
          tipo_modello: 'errore',
          messaggio: e.message || 'Impossibile caricare l\'effetto del QR dopo il minigioco.',
        });
      }
    },
    [onLogout, selectedCharacterId]
  );

  const handleMinigiocoBlocked = useCallback((payload) => {
    setMinigiocoPayload(null);
    setQrResultData(payload);
  }, []);
  
  const handleMenuNavigation = useCallback((tabName) => {
    preloadTabChunk(tabName);
    setActiveTab(tabName);
    setIsMenuOpen(false);
  }, []);

  // --- [MODIFICA] Funzione per aprire il modal di aiuto ---
  const openWikiHelp = useCallback(() => {
    const wikiSlug = activeTab === 'inventario' && inventarioVista === 'consumabili'
      ? 'consumabili'
      : TAB_TO_WIKI_SLUG[activeTab];
    if (wikiSlug) {
      setCurrentWikiSlug(wikiSlug);
      setIsWikiHelpOpen(true);
    }
  }, [activeTab, inventarioVista]);

  const closeWikiHelp = useCallback(() => {
    setIsWikiHelpOpen(false);
    setCurrentWikiSlug(null);
  }, []);

  // --- NOTIFICHE (Memoized) ---
  const notificationState = useMemo(() => {
    const hasAdminNotif = isAdmin && adminPendingCount > 0;
    const hasMsgNotif = unreadCount > 0;
    const jobsCount = selectedCharacterData?.lavori_pendenti_count || 0; 
    const hasJobNotif = jobsCount > 0; 
    const hasStaffMsgNotif = isCampaignStaffer && staffUnreadCount > 0;
    const hasCompitoNotif = canSeeStaffCompiti && compitiApertiCount > 0;
    
    return { hasAdminNotif, hasMsgNotif, hasJobNotif, hasStaffMsgNotif, hasCompitoNotif, jobsCount, compitiApertiCount };
  }, [isAdmin, adminPendingCount, unreadCount, selectedCharacterData?.lavori_pendenti_count, isCampaignStaffer, staffUnreadCount, canSeeStaffCompiti, compitiApertiCount]);
  
  const { hasAdminNotif, hasMsgNotif, hasJobNotif, hasStaffMsgNotif, hasCompitoNotif, compitiApertiCount: compitiBadgeCount } = notificationState;
  const campaignsWithMembership = useMemo(
    () => (campaigns || []).filter((c) => c?.is_member === true),
    [campaigns]
  );
  const singleCampaignLabel = useMemo(() => {
    const activeInMembership = campaignsWithMembership.find(
      (c) => normCampaignSlug(c.slug) === normCampaignSlug(activeCampaign)
    );
    if (activeInMembership) return activeInMembership.nome;
    return campaignsWithMembership[0]?.nome || 'Kor35';
  }, [campaignsWithMembership, activeCampaign]);
  const comaState = selectedCharacterData?.impostazioni_ui?.coma_state || null;
  const rianimazioneState = selectedCharacterData?.impostazioni_ui?.rianimazione_state || null;
  const isComaLocked = !!selectedCharacterData && ['counting', 'paused'].includes(String(comaState?.status || '').toLowerCase());
  const comaStatus = String(comaState?.status || '').toLowerCase();
  const isRevivalActive = !!selectedCharacterData && String(rianimazioneState?.status || '').toLowerCase() === 'counting';
  const revivalEndMs = rianimazioneState?.end_at ? new Date(rianimazioneState.end_at).getTime() : 0;
  const revivalRemaining = Math.max(0, Math.ceil((revivalEndMs - sharedNowTs) / 1000));
  const revivalMin = String(Math.floor(revivalRemaining / 60)).padStart(2, '0');
  const revivalSec = String(revivalRemaining % 60).padStart(2, '0');

  useEffect(() => {
    if (isComaLocked && activeTab !== 'game' && activeTab !== 'watch') {
      setActiveTab('game');
    }
  }, [isComaLocked, activeTab]);

  useEffect(() => {
    if (activeTab === 'stiva-nave' && !stivaTabEnabled) {
      setActiveTab('game');
    }
  }, [activeTab, stivaTabEnabled]);

  useEffect(() => {
    if (!poolTabsReady || !isPoolPlayerTabId(activeTab)) return;
    const stillVisible = poolPlayerTabs.some((t) => t.id === activeTab);
    if (!stillVisible) setActiveTab('game');
  }, [activeTab, poolPlayerTabs, poolTabsReady]);

  useEffect(() => {
    if (activeTab === 'carte' && !carteTabEnabled) {
      setActiveTab('game');
    }
  }, [activeTab, carteTabEnabled]);

  useEffect(() => {
    if (activeTab === 'tasks' && !tasksEventoAttivo) {
      setActiveTab('game');
    }
  }, [activeTab, tasksEventoAttivo]);

  useEffect(() => {
    if (activeTab === 'sondaggio' && sondaggioStatoPronto && !sondaggioTabEnabled) {
      setActiveTab('game');
    }
  }, [activeTab, sondaggioTabEnabled, sondaggioStatoPronto]);

  useEffect(() => {
    if (activeTab !== 'watch') return;
    if (!selectedCharacterId) return;
    if (!watchTabEnabled) setActiveTab('game');
  }, [activeTab, selectedCharacterId, watchTabEnabled]);

  useEffect(() => {
    if (!selectedCharacterId && activeTab !== 'personaggi') {
      setActiveTab('personaggi');
    }
  }, [selectedCharacterId, activeTab]);

  useEffect(() => {
    if (activeTab === 'admin_msg' && !isCampaignStaffer) {
      setActiveTab('home');
    }
  }, [activeTab, isCampaignStaffer]);

  useEffect(() => {
    if (!selectedCharacterId) return undefined;

    const comaEndMs = comaState?.end_at ? new Date(comaState.end_at).getTime() : 0;
    const revivalEndMs = rianimazioneState?.end_at ? new Date(rianimazioneState.end_at).getTime() : 0;
    const now = Date.now();

    // Refresh solo quando serve davvero:
    // - alla fine del coma (per avviare rianimazione o morte)
    // - alla fine della rianimazione (per tornare alla UI normale con PV ripristinati)
    let nextTriggerMs = 0;
    if (isRevivalActive && revivalEndMs > now) {
      nextTriggerMs = revivalEndMs;
    } else if (
      isComaLocked &&
      String(comaState?.status || '').toLowerCase() === 'counting' &&
      comaEndMs > now
    ) {
      nextTriggerMs = comaEndMs;
    }

    if (!nextTriggerMs) return undefined;
    const waitMs = Math.max(300, nextTriggerMs - now + 350);
    const timeoutId = setTimeout(() => {
      refreshCharacterData();
    }, waitMs);
    return () => clearTimeout(timeoutId);
  }, [selectedCharacterId, isComaLocked, isRevivalActive, comaState, rianimazioneState, refreshCharacterData]);

  const renderTabContent = useCallback(() => {
    let content = null;
    if (activeTab === 'home') {
      content = <HomeTab onLogout={onLogout} />;
    } else if (activeTab === 'game') {
      content = <GameTab onNavigate={handleMenuNavigation} />;
    } else if (activeTab === 'watch') {
      if (!selectedCharacterId) {
        content = (
          <div className="flex h-full flex-col items-center justify-center gap-4 px-4 text-center text-gray-500 animate-fadeIn">
            <Users size={64} className="opacity-20 animate-pulse" />
            <p className="text-lg font-bold">Nessun Personaggio Selezionato</p>
            <button
              type="button"
              onClick={() => setActiveTab('personaggi')}
              className="rounded-lg bg-indigo-600 px-6 py-2 text-xs font-bold uppercase text-white shadow-lg transition-all hover:bg-indigo-500 hover:shadow-indigo-500/20 active:scale-95"
            >
              Vai alla selezione
            </button>
          </div>
        );
      } else {
        content = (
          <div className="h-full overflow-y-auto">
            <WatchTab />
          </div>
        );
      }
    } else if (activeTab === 'admin_msg') {
      content = <AdminMessageTab onLogout={onLogout} />;
    } else if (isPoolPlayerTabId(activeTab)) {
      content = (
        <div className="h-full overflow-y-auto">
          <PoolSorteggioPlayerTab
            poolId={poolIdFromTab(activeTab)}
            personaggioId={selectedCharacterId}
            onLogout={onLogout}
          />
        </div>
      );
    } else {
      const tabDef = AVAILABLE_TABS.find(t => t.id === activeTab);
      if (tabDef) {
          const Component = tabDef.component;
          if (tabDef.id === 'personaggi') {
              content = (
                  <Component
                      onLogout={onLogout}
                      onSelectChar={() => setActiveTab('game')}
                  />
              );
          } else if (!selectedCharacterId && tabDef.id !== 'personaggi') {
              content = (
                  <div className="h-full flex flex-col items-center justify-center text-gray-500 gap-4 animate-fadeIn">
                      <Users size={64} className="opacity-20 animate-pulse"/>
                      <p className="text-lg font-bold">Nessun Personaggio Selezionato</p>
                      <button 
                          onClick={() => setActiveTab('personaggi')}
                          className="px-6 py-2 bg-indigo-600 hover:bg-indigo-500 text-white rounded-lg font-bold uppercase text-xs transition-all shadow-lg hover:shadow-indigo-500/20 active:scale-95"
                      >
                          Vai alla selezione
                      </button>
                  </div>
              );
          } else if (tabDef.id === 'qr') {
              content = <Component onScanSuccess={handleScanSuccess} onLogout={onLogout} isStealingOnCooldown={isStealingOnCooldown} cooldownTimer={cooldownTimer} />;
          } else if (tabDef.id === 'logs' || tabDef.id === 'transazioni') {
              content = <Component charId={selectedCharacterId} onLogout={onLogout} />;
          } else if (tabDef.id === 'messaggi') {
              content = (
                  <Component
                      onLogout={onLogout}
                      composeTarget={messageComposeTarget}
                      onComposeTargetConsumed={() => setMessageComposeTarget(null)}
                      initialViewMode={messaggiViewMode}
                  />
              );
          } else if (tabDef.id === 'tasks') {
              content = (
                  <div className="flex min-h-full flex-col">
                      <Component onLogout={onLogout} eventoStato={tasksEventoStato} />
                  </div>
              );
          } else if (tabDef.id === 'scommesse') {
              content = (
                  <div className="flex min-h-full flex-col">
                      <Component onLogout={onLogout} />
                  </div>
              );
          } else if (tabDef.id === 'stiva-nave') {
              content = (
                  <div className="h-full overflow-y-auto">
                      <Component onLogout={onLogout} personaggioId={selectedCharacterId} />
                  </div>
              );
          } else if (tabDef.id === 'inventario') {
              content = (
                  <Component
                      onLogout={onLogout}
                      vista={inventarioVista}
                      onVistaChange={setInventarioVista}
                  />
              );
          } else {
              content = <Component onLogout={onLogout} />;
          }
      } else {
          content = <HomeTab onLogout={onLogout} />;
      }
    }
    return (
      <Suspense fallback={<TabLoadingFallback />}>
        {content}
      </Suspense>
    );
  }, [
    activeTab,
    // Senza questa dipendenza il click su Slot/Innesti/Serie/Consumabili
    // aggiorna solo l'URL: il contenuto resta fermo finché non cambia un'altra
    // dipendenza (es. il poll Tasks, ogni 15s, o mai se il modulo è spento).
    inventarioVista,
    selectedCharacterId,
    isStealingOnCooldown,
    cooldownTimer,
    handleMenuNavigation,
    handleScanSuccess,
    onLogout,
    messageComposeTarget,
    messaggiViewMode,
    tasksEventoStato,
  ]);

  // --- CONTENUTO MENU (render function, evita remount continui della sidebar) ---
  const renderMenuContent = () => (
    <div className="flex flex-col h-full overflow-hidden">
        {/* SELETTORE PERSONAGGIO E TAB */}
        <div className="flex-1 overflow-y-auto p-3 space-y-4 custom-scrollbar">
            
            {/* 1. SELETTORE PERSONAGGIO */}
            <div className="bg-gray-700/30 p-3 rounded-lg border border-gray-700">
                {campaignsWithMembership.length > 1 && (
                    <>
                        <label className="block text-xs font-bold text-gray-400 uppercase mb-2">Campagna attiva</label>
                        <select
                            className="w-full bg-gray-900 text-white p-2 rounded border border-gray-600 focus:border-indigo-500 outline-none text-sm mb-3"
                            value={
                                campaignsWithMembership.some(
                                  (c) => normCampaignSlug(c.slug) === normCampaignSlug(activeCampaign)
                                )
                                    ? activeCampaign
                                    : (campaignsWithMembership[0]?.slug || 'kor35')
                            }
                            onChange={(e) => {
                                changeActiveCampaign(e.target.value);
                                setIsMenuOpen(false);
                            }}
                        >
                            {campaignsWithMembership.map(c => (
                                <option key={c.slug} value={c.slug}>
                                    {c.nome} {c.ruolo ? `(${campagnaRuoloLabel(c.ruolo)})` : ''}
                                </option>
                            ))}
                        </select>
                    </>
                )}
                <label className="block text-xs font-bold text-gray-400 uppercase mb-2">Cambia Personaggio</label>
                <select 
                    className="w-full bg-gray-900 text-white p-2 rounded border border-gray-600 focus:border-indigo-500 outline-none text-sm"
                    value={selectedCharacterId || ''}
                    onChange={(e) => {
                        selectCharacter(e.target.value);
                        setIsMenuOpen(false); 
                    }}
                >
                    {personaggiList.map(p => (
                        <option key={p.id} value={p.id}>
                            {p.nome} [{p.campagna_nome || 'Kor35'}]
                            {isCampaignStaffer && ` · Prestigio ${Math.max(0, Number(p.prestigio) || 0)}`}
                            {String(preferredCharacterId || '') === String(p.id) ? ' ★ Preferito' : ''}
                        </option>
                    ))}
                </select>
                {!!selectedCharacterId && (
                    <label className="mt-2 inline-flex items-center gap-2 text-xs text-gray-300">
                        <input
                            type="checkbox"
                            checked={String(preferredCharacterId || '') === String(selectedCharacterId)}
                            onChange={(e) => {
                                if (e.target.checked) {
                                    setPreferredCharacter(selectedCharacterId);
                                } else {
                                    setPreferredCharacter('');
                                }
                            }}
                            className="w-4 h-4 rounded text-indigo-500 focus:ring-indigo-500"
                        />
                        Usa questo personaggio come preferito
                    </label>
                )}

                {/* 2. ADMIN VIEW ALL TOGGLE */}
                {(isCampaignMaster || isAdmin) && (
                    <div className="mt-3 flex items-center justify-between pt-3 border-t border-gray-700">
                        <span className="text-sm text-gray-300 flex items-center gap-2">
                            <Filter size={16} /> Vedi tutti i PG
                        </span>
                        <button 
                            onClick={() => { toggleViewAll(); setIsMenuOpen(false); }}
                            className={`w-10 h-5 rounded-full relative transition-colors ${viewAll ? 'bg-green-600' : 'bg-gray-600'}`}
                        >
                            <div className={`absolute top-1 w-3 h-3 bg-white rounded-full transition-all ${viewAll ? 'left-6' : 'left-1'}`}></div>
                        </button>
                    </div>
                )}
            </div>

            {/* 3. LISTA TAB DI NAVIGAZIONE */}
            <div className="space-y-1">
                <p className="text-xs text-gray-500 uppercase font-bold px-1 mb-2 mt-2 flex justify-between items-center">
                    Menu Rapido 
                    <span className="text-[10px] font-normal normal-case opacity-70"><Pin size={10} className="inline"/> fissa in basso</span>
                </p>
                
                {[...AVAILABLE_TABS.filter(isMainTabVisible), ...poolPlayerTabs].map(tab => {
                    const isPinned = userShortcuts.includes(tab.id);
                    const isActive = activeTab === tab.id;
                    let badgeCount = 0;
                    let badgeColor = 'bg-gray-600';
                    
                    // Logica Badge
                    if (tab.id === 'home' && hasCompitoNotif) {
                        badgeCount = compitiBadgeCount;
                        badgeColor = 'bg-sky-500';
                    }
                    if (tab.id === 'messaggi') {
                        if (hasStaffMsgNotif) { // Priorità al verde staff
                            badgeCount = staffUnreadCount;
                            badgeColor = 'bg-green-500';
                        } else {
                            badgeCount = unreadCount; 
                            badgeColor = 'bg-purple-600';
                        }
                    }
                    if (tab.id === 'sondaggio' && sondaggiDaCompilare > 0) {
                        badgeCount = sondaggiDaCompilare;
                        badgeColor = 'bg-indigo-500';
                    }

                    return (
                        <div key={tab.id} className={`flex items-center justify-between p-2 rounded-lg transition-colors group ${isActive ? 'bg-indigo-900/40 border border-indigo-500/30' : 'hover:bg-gray-700/50 border border-transparent'}`}>
                            <button 
                                className="flex items-center gap-3 flex-1 text-left py-1"
                                onClick={() => handleMenuNavigation(tab.id)}
                            >
                                <tab.icon size={20} className={isActive ? "text-indigo-400" : "text-gray-400 group-hover:text-gray-200"} />
                                <span className={`${isActive ? "text-indigo-100 font-bold" : "text-gray-300 group-hover:text-white"}`}>
                                    {tab.label}
                                </span>
                                {badgeCount > 0 && (
                                    <span className={`ml-2 px-1.5 py-0.5 text-[10px] font-bold text-white rounded-full ${badgeColor}`}>
                                        {badgeCount}
                                    </span>
                                )}
                            </button>
                            
                            <button 
                                onClick={(e) => {
                                    e.stopPropagation();
                                    toggleShortcut(tab.id);
                                }}
                                className={`p-2 rounded-full transition-colors ${isPinned ? 'text-amber-400 hover:bg-amber-400/10' : 'text-gray-600 hover:text-gray-400'}`}
                            >
                                {isPinned ? <Pin size={16} fill="currentColor" /> : <PinOff size={16} />}
                            </button>
                        </div>
                    );
                })}

                {selectedCharacterId && watchTabEnabled && (
                    <div
                        className={`flex items-center justify-between rounded-lg border p-2 transition-colors ${
                            activeTab === 'watch'
                                ? 'border-sky-500/40 bg-sky-950/30'
                                : 'border-transparent hover:bg-gray-700/50'
                        }`}
                    >
                        <button
                            type="button"
                            className="flex flex-1 items-center gap-3 py-1 text-left"
                            onClick={() => handleMenuNavigation('watch')}
                        >
                            <Watch size={20} className={activeTab === 'watch' ? 'text-sky-400' : 'text-gray-400 group-hover:text-gray-200'} />
                            <span
                                className={
                                    activeTab === 'watch'
                                        ? 'font-bold text-sky-100'
                                        : 'text-gray-300 hover:text-white'
                                }
                            >
                                Smartwatch
                            </span>
                        </button>
                    </div>
                )}

                {/* LINK WIKI PUBBLICA (Style Uniformato) */}
                <div className="h-px bg-gray-700 my-2 mx-1"></div>
                <Link 
                    to="/" 
                    className="flex items-center gap-3 p-3 rounded-lg hover:bg-gray-700/50 text-gray-300 hover:text-white transition-colors border border-transparent hover:border-gray-600"
                    title="Torna al sito pubblico"
                >
                    <Globe size={20} className="text-gray-400"/>
                    <span className="font-bold">Wiki Pubblica</span>
                    <ChevronRight size={14} className="ml-auto opacity-50"/>
                </Link>
                {canAccessModulo('social') && (
                <button
                    type="button"
                    onClick={() => {
                      setIsMenuOpen(false);
                      navigate('/app/social');
                    }}
                    className="w-full flex items-center gap-3 p-3 rounded-lg hover:bg-gray-700/50 text-pink-200 hover:text-pink-100 transition-colors border border-pink-500/30"
                    title="Apri InstaFame"
                >
                    <Sparkles size={20} className="text-pink-300"/>
                    <span className="font-bold">InstaFame</span>
                    {socialUnreadCount > 0 && (
                      <span className="ml-auto px-1.5 py-0.5 text-[10px] font-bold text-white rounded-full bg-pink-600">
                        {socialUnreadCount > 99 ? '99+' : socialUnreadCount}
                      </span>
                    )}
                </button>
                )}
            </div>
        </div>

        {/* FOOTER (VERSIONE & UPDATE) */}
        <div className="p-4 border-t border-gray-700 bg-gray-900/80 shrink-0">
            <div className="flex justify-between items-center mb-3">
                <span className="text-xs text-gray-500 font-mono">
                  v{APP_VERSION}
                  {(BUILD_VERSION || BUILD_SHA) && (
                    <>
                      {' '}
                      <span className="opacity-70">
                        (
                        {BUILD_VERSION || (BUILD_SHA ? BUILD_SHA.slice(0, 7) : '')}
                        )
                      </span>
                    </>
                  )}
                </span>
                <button 
                    onClick={() => updateServiceWorker(true)} 
                    className={`flex items-center gap-2 px-3 py-1.5 rounded text-xs font-bold transition-all ${needRefresh ? 'bg-blue-600 text-white animate-pulse shadow-lg shadow-blue-500/20' : 'bg-gray-800 text-gray-400 hover:bg-gray-700'}`}
                >
                    <RefreshCw size={14} className={needRefresh ? "animate-spin" : ""} />
                    {needRefresh ? "AGGIORNA ORA" : "Verifica Agg."}
                </button>
            </div>
            
            {/* PULSANTE PROPOSTE PENDENTI (STAFF) */}
            {isCampaignStaffer && adminPendingCount > 0 && (
                    <button
                    onClick={() => {
                        onSwitchToMaster('proposte'); 
                        setIsMenuOpen(false);
                    }}
                    className="w-full flex items-center gap-3 px-4 py-3 mb-2 text-orange-400 hover:bg-gray-700 transition-colors border border-orange-500/30 bg-orange-500/10 rounded-lg animate-pulse"
                >
                    <ClipboardCheck size={20} />
                    <span className="font-bold">PROPOSTE DA APPROVARE</span>
                    <span className="ml-auto bg-red-600 text-white text-xs px-2 py-0.5 rounded-full shadow-sm">
                        {adminPendingCount}
                    </span>
                </button>
            )}

            {/* PULSANTE VAI A STAFF DASHBOARD */}
            {(isCampaignStaffer || isAdmin) && (
                <button
                    onClick={() => {
                        onSwitchToMaster(); 
                        setIsMenuOpen(false);
                    }}
                    className="w-full flex items-center gap-3 px-4 py-3 text-emerald-400 hover:bg-gray-700 transition-colors border-b border-gray-700 mb-2"
                >
                    <UserCog size={20} />
                    <span className="font-bold">DASHBOARD STAFF</span>
                </button>
            )}

            {/* --- [MODIFICA] PULSANTE CAMBIO PASSWORD (NEL MENU) --- */}
            <button 
                onClick={() => {
                    setForceSetLocalPassword(false);
                    setIsPasswordModalOpen(true);
                    setIsMenuOpen(false);
                }}
                className="w-full flex items-center gap-3 px-4 py-3 text-gray-300 hover:bg-gray-700 hover:text-white transition-colors border border-gray-700/50 rounded mb-2"
            >
                <Key size={18} />
                <span className="font-bold text-sm">CAMBIA PASSWORD</span>
            </button>

            <button 
                onClick={onLogout} 
                className="w-full flex items-center justify-center gap-2 p-2 rounded bg-red-900/20 text-red-400 hover:bg-red-900/40 border border-red-900/50 transition-colors text-sm font-bold"
            >
                <LogOut size={16} /> Logout
            </button>
        </div>
    </div>
  );

  if (isRevivalActive) {
    return (
      <div className="h-screen w-screen bg-black text-white flex items-center justify-center p-6">
        <div className="w-full max-w-lg text-center border border-emerald-500/50 bg-emerald-950/40 rounded-2xl p-6 shadow-2xl">
          <div className="text-xs uppercase tracking-[0.25em] text-emerald-300 font-black">Rianimazione personaggio</div>
          <div className="mt-2 text-sm text-emerald-200">La web app e temporaneamente sospesa fino al termine della rianimazione.</div>
          <div className="mt-6 text-6xl font-black font-mono text-emerald-100">{revivalMin}:{revivalSec}</div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-screen bg-gray-900 text-white overflow-hidden">
      
      {/* --- TIMER OVERLAY --- */}
      <TimerOverlay
        activeTimers={activeTimers}
        onRemove={removeTimerState}
        personaggioId={selectedCharacterId}
        onLogout={onLogout}
      />

      {selectedCharacterData && auraInnataRecord && (
        <RazzaModal
          isOpen={razzaModalOpen}
          onClose={() => setRazzaModalOpen(false)}
          personaggioId={selectedCharacterData.id}
          abilitaPossedute={selectedCharacterData.abilita_possedute}
          punteggiBase={selectedCharacterData.punteggi_base}
          punteggiList={punteggiList}
          auraInnataRecord={auraInnataRecord}
          onLogout={onLogout}
          onUpdated={refreshCharacterData}
        />
      )}
      
      {/* --- SIDEBAR DESKTOP (FISSA A SINISTRA) --- */}
      <aside className="hidden md:flex flex-col w-72 bg-gray-950 border-r border-gray-800 shadow-2xl z-20">
            <div className="p-4 border-b border-gray-900 flex items-center gap-3 h-16">
                 <div className="bg-indigo-900/50 p-1.5 rounded-lg border border-indigo-500/30">
                    <UserCog size={20} className="text-indigo-400"/>
                 </div>
                 <span className="font-black text-gray-200 italic tracking-widest uppercase text-sm">MENU UTENTE</span>
            </div>
            {/* Riutilizza il contenuto del menu */}
            {renderMenuContent()}
      </aside>

      {/* --- WRAPPER CONTENUTO PRINCIPALE --- */}
      <div className="flex-1 flex flex-col min-w-0 relative">
          <AndroidAppUpdateBanner />
          
          {/* --- HEADER --- */}
          <header className="kor-app-header relative flex justify-between items-center p-3 shadow-md shrink-0 border-b border-gray-700 z-10 backdrop-blur-sm bg-gray-800/95">
              <div className="flex items-center gap-3 z-20">
                  <button
                    type="button"
                    onClick={() => navigate('/app/start')}
                    className="flex items-center gap-3"
                    title="Torna alla pagina iniziale"
                  >
                    <img src="/pwa-512x512.png" alt="Logo" className="w-9 h-9 object-contain drop-shadow-lg" />
                    <h1 className="text-xl font-black italic hidden sm:block text-blue-400">KOR-35</h1>
                  </button>
              </div>

              <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-full text-center pointer-events-none z-10">
                {selectedCharacterData ? (
                    <div className="flex flex-col items-center justify-center animate-fadeIn">
                        <span className="font-bold text-white text-sm sm:text-base tracking-wide drop-shadow-md inline-flex items-center gap-1.5 max-w-[42vw] sm:max-w-none truncate">
                            {selectedCharacterData.nome}
                            {String(preferredCharacterId || '') === String(selectedCharacterId) && (
                                <Star size={14} className="text-amber-400" fill="currentColor" />
                            )}
                        </span>
                        {auraInnataRecord && (
                          <button
                            type="button"
                            onClick={() => razzaHeader.canEdit && setRazzaModalOpen(true)}
                            disabled={!razzaHeader.canEdit}
                            className={`text-xs leading-none mt-0.5 pointer-events-auto ${
                              razzaHeader.canEdit ? 'cursor-pointer' : 'cursor-default opacity-90'
                            }`}
                            title={
                              razzaHeader.canEdit
                                ? 'Clicca per modificare archetipo/forma'
                                : 'Razza bloccata: evento già iniziato'
                            }
                          >
                            <span
                              className={`font-semibold ${
                                razzaHeader.canEdit
                                  ? 'bg-linear-to-r from-amber-200 via-fuchsia-200 to-cyan-200 text-transparent bg-clip-text animate-pulse'
                                  : 'text-white/90'
                              }`}
                            >
                              {razzaHeader.full}
                            </span>
                          </button>
                        )}
                    </div>
                ) : <span className="text-gray-500 italic text-sm animate-pulse">Seleziona Personaggio</span>}
              </div>

              <div className="flex items-center gap-3 z-20">
                  <button
                    type="button"
                    onClick={() => navigate('/app/start')}
                    className="hidden sm:flex items-center gap-2 px-2 py-1 rounded-lg border border-indigo-500/30 hover:bg-indigo-600/10"
                    title="Torna alla splash page"
                  >
                    <img src="/pwa-512x512.png" alt="Logo" className="w-5 h-5 object-contain" />
                    <span className="text-xs font-black italic text-blue-300">KOR35</span>
                  </button>
                  {isLoading && <Loader2 size={20} className="text-indigo-400 animate-spin" />}
                  
                  {/* --- [MODIFICA] PULSANTE AIUTO (?) --- */}
                  {TAB_TO_WIKI_SLUG[activeTab] && (
                    <button
                      onClick={openWikiHelp}
                      className="p-2 rounded-full hover:bg-indigo-600/20 transition-colors text-indigo-400 hover:text-indigo-300 border border-indigo-500/30 hover:border-indigo-400/50"
                      title="Guida e Istruzioni"
                      aria-label="Apri guida"
                    >
                      <HelpCircle size={20} />
                    </button>
                  )}
                  
                  {/* HAMBURGER VISIBILE SOLO SU MOBILE */}
                  <button
                    type="button"
                    onClick={() => setIsMenuOpen(true)}
                    className="md:hidden relative p-2 rounded-full hover:bg-gray-700 transition-colors text-gray-200"
                    aria-label="Apri menu"
                    aria-expanded={isMenuOpen}
                    aria-controls="main-mobile-drawer"
                  >
                    <Menu size={28} aria-hidden="true" />
                    
                    {/* PALLINI NOTIFICHE HEADER */}
                    <div className="absolute top-1 right-1 flex flex-col gap-0.5 pointer-events-none" aria-hidden={!hasAdminNotif && !hasStaffMsgNotif && !hasMsgNotif && !hasJobNotif && !hasCompitoNotif && !needRefresh && sondaggiDaCompilare <= 0}>
                        {hasAdminNotif && <span className="block h-2.5 w-2.5 rounded-full ring-1 ring-gray-900 bg-red-600 animate-pulse shadow-sm" title="Admin Pending" role="status" aria-label="Proposte admin in attesa" />}
                        {/* [MODIFICA] Pallino verde se staff msg */}
                        {hasStaffMsgNotif && <span className="block h-2.5 w-2.5 rounded-full ring-1 ring-gray-900 bg-green-500 animate-pulse shadow-sm" title="Staff Msg" role="status" aria-label="Messaggi staff non letti" />}
                        {(!hasStaffMsgNotif && hasMsgNotif) && <span className="block h-2.5 w-2.5 rounded-full ring-1 ring-gray-900 bg-purple-500 shadow-sm" title="Messaggi" role="status" aria-label="Messaggi non letti" />}
                        {hasJobNotif && <span className="block h-2.5 w-2.5 rounded-full ring-1 ring-gray-900 bg-amber-500 shadow-sm" title="Lavori" role="status" aria-label="Lavori pendenti" />}
                        {hasCompitoNotif && <span className="block h-2.5 w-2.5 rounded-full ring-1 ring-gray-900 bg-sky-400 shadow-sm" title="Compiti" role="status" aria-label="Compiti in scadenza" />}
                        {sondaggiDaCompilare > 0 && <span className="block h-2.5 w-2.5 rounded-full ring-1 ring-gray-900 bg-indigo-400 shadow-sm" title="Sondaggio" role="status" aria-label="Sondaggio da compilare" />}
                        {needRefresh && <span className="block h-2.5 w-2.5 rounded-full ring-1 ring-gray-900 bg-blue-500 animate-bounce shadow-sm" title="Update" role="status" aria-label="Aggiornamento disponibile" />}
                    </div>
                  </button>
              </div>
          </header>

          {/* --- DRAWER MENU MOBILE (OVERLAY A DESTRA) --- */}
          {/* Renderizzato condizionalmente o via CSS. Qui condizionale per semplicità React */}
          {isMenuOpen && (
            <div className="md:hidden fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Menu navigazione">
                <div className="absolute inset-0 bg-black/60 backdrop-blur-sm transition-opacity" onClick={() => setIsMenuOpen(false)} aria-hidden="true"></div>
                
                <div id="main-mobile-drawer" className="relative w-85 max-w-sm bg-gray-800 h-full shadow-2xl flex flex-col border-l border-gray-700 animate-slide-in-right overflow-hidden">
                    <div className="flex justify-between items-center p-4 border-b border-gray-700 bg-gray-900/50 shrink-0 h-16">
                        <h2 className="text-lg font-bold text-gray-100 uppercase tracking-wider flex items-center gap-2">
                            <UserCog size={20} className="text-indigo-400" aria-hidden="true"/> Opzioni
                        </h2>
                        <button type="button" onClick={() => setIsMenuOpen(false)} className="text-gray-400 hover:text-white p-2" aria-label="Chiudi menu"><X size={24} aria-hidden="true" /></button>
                    </div>
                    {/* Riutilizza il contenuto del menu */}
                    {renderMenuContent()}
                </div>
            </div>
          )}

          {/* --- CONTENT --- */}
          <main className="flex-1 overflow-y-auto relative bg-gray-900 scrollbar-hide">
            {showLocalPasswordReminder && (
              <div className="sticky top-0 z-20 px-3 pt-2">
                <div className="rounded-xl border border-amber-400/60 bg-amber-950/80 backdrop-blur p-3 text-amber-100 shadow-lg flex items-center justify-between gap-3">
                  <div className="text-xs sm:text-sm">
                    Password locale non configurata, per inserirla cliccare qui.
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setForceSetLocalPassword(true);
                      setIsPasswordModalOpen(true);
                    }}
                    className="shrink-0 px-3 py-1.5 text-xs font-bold rounded bg-amber-400 text-gray-900 hover:bg-amber-300"
                  >
                    Configura
                  </button>
                </div>
              </div>
            )}
            {isComaLocked && (
              <div className="sticky top-0 z-20 px-3 pt-2">
                <div className="rounded-xl border border-red-500/60 bg-red-950/80 backdrop-blur p-3 text-red-100 shadow-lg">
                  <div className="text-[11px] uppercase tracking-widest font-black">
                    {comaStatus === 'dead'
                      ? 'Personaggio morto'
                      : comaStatus === 'paused'
                        ? 'Coma stabilizzato'
                        : 'Coma in corso'}
                  </div>
                  <div className="text-xs mt-1 text-red-200">
                    Accesso limitato: fino a risoluzione del coma puoi usare solo le schede Game e Watch.
                  </div>
                </div>
              </div>
            )}
            {renderTabContent()}
          </main>

          {/* --- BOTTOM NAV --- */}
          <nav
            className="flex justify-around items-center bg-gray-800 shadow-[0_-4px_6px_-1px_rgba(0,0,0,0.3)] shrink-0 border-t border-gray-700 z-10 h-[60px] pb-safe"
            aria-label="Navigazione principale"
          >
            <TabButton icon={<Gamepad2 size={24} />} label="Game" isActive={activeTab === 'game'} onClick={() => setActiveTab('game')} />
            <TabButton
              icon={<Home size={24} />}
              label="Scheda"
              isActive={activeTab === 'home'}
              onClick={() => setActiveTab('home')}
              onPrefetch={() => preloadTabChunk('home')}
              notificationDot={hasCompitoNotif}
              dotColor="bg-sky-400"
              notificationLabel={hasCompitoNotif ? 'Compiti in scadenza' : ''}
            />
            {selectedCharacterId && watchTabEnabled ? (
              <TabButton
                icon={<Watch size={22} />}
                label="Watch"
                isActive={activeTab === 'watch'}
                onClick={() => setActiveTab('watch')}
                onPrefetch={() => preloadTabChunk('watch')}
              />
            ) : null}
            <div className="w-px h-8 bg-gray-700 mx-1 opacity-50" aria-hidden="true"></div>

            {userShortcuts.map(tabId => {
                const tab = AVAILABLE_TABS.find(t => t.id === tabId)
                  || poolPlayerTabs.find(t => t.id === tabId);
                if (!tab) return null;
                if (!tab.isPoolTab && !isMainTabVisible(tab)) return null;
                
                let showDot = false;
                let dotColor = 'bg-red-500';
                let dotLabel = '';
                
                // [MODIFICA] Gestione bollino verde prioritario
                if (tab.id === 'messaggi') {
                    if (hasStaffMsgNotif) {
                        showDot = true;
                        dotColor = 'bg-green-500';
                        dotLabel = 'Messaggi staff non letti';
                    } else if (hasMsgNotif) {
                        showDot = true;
                        dotColor = 'bg-purple-500';
                        dotLabel = 'Messaggi non letti';
                    }
                }
                
                return (
                    <TabButton 
                        key={tabId}
                        icon={<tab.icon size={24} />} 
                        label={tab.label} 
                        isActive={activeTab === tabId} 
                        onClick={() => setActiveTab(tabId)}
                        onPrefetch={() => preloadTabChunk(tabId)}
                        notificationDot={showDot}
                        dotColor={dotColor}
                        notificationLabel={dotLabel}
                    />
                );
            })}
          </nav>
      </div>

      {minigiocoPayload && (
        <MinigiocoModal
          payload={minigiocoPayload}
          qrcodeId={minigiocoPayload.qrcode_id}
          personaggioId={selectedCharacterId}
          onLogout={onLogout}
          onUnlocked={handleMinigiocoUnlocked}
          onBlocked={handleMinigiocoBlocked}
          onClose={closeMinigiocoModal}
        />
      )}

      {qrResultData && (
        <QrResultModal
          data={qrResultData}
          onClose={closeQrModal}
          onReplace={setQrResultData}
          onLogout={onLogout}
          onStealSuccess={handleStealSuccess}
          onPilotRipara={handlePilotRipara}
          onPilotRicarica={handlePilotRicarica}
          onPilotSabota={handlePilotSabota}
          pilotRepairing={pilotRepairing}
          pilotRecharging={pilotRecharging}
          pilotSaboting={pilotSaboting}
        />
      )}

      {/* --- [MODIFICA] MODALE CAMBIO PASSWORD --- */}
      <PasswordChangeModal 
          isOpen={isPasswordModalOpen} 
          onClose={() => setIsPasswordModalOpen(false)} 
          onLogout={onLogout}
          forceSetMode={forceSetLocalPassword}
          onSuccess={() => {
            setShowLocalPasswordReminder(false);
            setForceSetLocalPassword(false);
          }}
      />

      {/* --- [MODIFICA] MODALE WIKI HELP --- */}
      <WikiHelpModal
          isOpen={isWikiHelpOpen}
          onClose={closeWikiHelp}
          wikiSlug={currentWikiSlug}
      />
      <AppToastStack toasts={toasts} onClose={dismissToast} />
    </div>
  );
};

// Componente TabButton (Memoized per performance)
const TabButton = memo(({ icon, label, isActive, onClick, onPrefetch, notificationDot, dotColor, notificationLabel }) => (
  <button 
    type="button"
    onClick={onClick}
    onPointerEnter={onPrefetch}
    onFocus={onPrefetch}
    onTouchStart={onPrefetch}
    aria-label={label}
    aria-current={isActive ? 'page' : undefined}
    className={`flex flex-col items-center justify-center p-1 min-w-14 h-full transition-all duration-200 ${isActive ? 'text-indigo-400' : 'text-gray-500 hover:text-gray-300'} focus:outline-none relative group`}
  >
    <div className={`transition-transform duration-200 ${isActive ? '-translate-y-1 scale-110' : 'group-active:scale-95'}`}>
        {icon}
        {notificationDot && (
            <span
              className={`absolute -top-1 -right-1 w-2.5 h-2.5 rounded-full border border-gray-800 animate-pulse ${dotColor}`}
              aria-label={notificationLabel || 'Notifica'}
              role="status"
            />
        )}
    </div>
    
    <span className={`text-[10px] font-medium tracking-tight mt-0.5 truncate max-w-16 transition-colors ${isActive ? 'text-indigo-400' : 'text-gray-500'}`}>{label}</span>
    
    {isActive && (
        <div className="absolute bottom-0 w-8 h-0.5 bg-indigo-400 rounded-t-full shadow-[0_0_8px_rgba(99,102,241,0.6)] animate-pulse" aria-hidden="true"></div>
    )}
  </button>
));

TabButton.displayName = 'TabButton';

export default memo(MainPage);