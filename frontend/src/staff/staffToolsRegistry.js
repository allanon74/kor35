import {
  Map,
  Scroll,
  FlaskConical,
  Gavel,
  Feather,
  Shield,
  MessageSquare,
  ClipboardCheck,
  Skull,
  BookOpen,
  Layers,
  Globe2,
  Image,
  Package,
  QrCode,
  Sparkles,
  Gem,
  BookText,
  Navigation,
  Settings,
  Users,
  Trophy,
  FileText,
  ArrowLeftRight,
  CreditCard,
  ListTodo,
  Wallet,
  ExternalLink,
  Puzzle,
  Calendar,
  Phone,
  FileSignature,
  Dices,
  BarChart3,
  Flame,
  Gauge,
  Box,
  LayoutTemplate,
  Hash,
  Newspaper,
  Smartphone,
} from 'lucide-react';

/** Icone consentite per i gruppi del menu (allineate al backend). */
export const STAFF_GROUP_ICON_MAP = {
  Map,
  BookOpen,
  Users,
  MessageSquare,
  Settings,
  Layers,
  Globe2,
  Package,
  QrCode,
  Sparkles,
};

export const STAFF_TOOL_ICON_MAP = {
  Map,
  Scroll,
  FlaskConical,
  Gavel,
  Feather,
  Shield,
  MessageSquare,
  ClipboardCheck,
  Skull,
  BookOpen,
  Layers,
  Globe2,
  Image,
  Package,
  QrCode,
  Sparkles,
  Gem,
  BookText,
  Navigation,
  Settings,
  Users,
  Trophy,
  FileText,
  CreditCard,
  ListTodo,
  Wallet,
  ArrowLeftRight,
  ExternalLink,
  Puzzle,
  Calendar,
  Phone,
  Dices,
  BarChart3,
  Flame,
  Gauge,
  Box,
  LayoutTemplate,
  Hash,
};

/**
 * Metadati statici degli strumenti staff (componenti lazy in StaffDashboard).
 * @type {Record<string, { id: string, label: string, icon: import('react').ComponentType, color: string, componentKey: string }>}
 */
export const STAFF_TOOLS_REGISTRY = {
  plot: { id: 'plot', label: 'Gestione plot', icon: Map, color: 'bg-indigo-600', componentKey: 'plot' },
  'qr-debug': { id: 'qr-debug', label: 'QR debug', icon: QrCode, color: 'bg-yellow-600', componentKey: 'qr-debug' },
  mostri: { id: 'mostri', label: 'Mostri', icon: Skull, color: 'bg-red-700', componentKey: 'mostri' },
  abilita: { id: 'abilita', label: 'Abilità', icon: BookOpen, color: 'bg-blue-700', componentKey: 'abilita' },
  cerimoniali: { id: 'cerimoniali', label: 'Cerimoniali', icon: Scroll, color: 'bg-amber-700', componentKey: 'cerimoniali' },
  tessiture: { id: 'tessiture', label: 'Tessiture', icon: Feather, color: 'bg-cyan-700', componentKey: 'tessiture' },
  infusioni: { id: 'infusioni', label: 'Infusioni', icon: FlaskConical, color: 'bg-purple-700', componentKey: 'infusioni' },
  proposte: { id: 'proposte', label: 'Valutazione proposte', icon: ClipboardCheck, color: 'bg-orange-600', componentKey: 'proposte' },
  oggetti: { id: 'oggetti', label: 'Oggetti', icon: Gavel, color: 'bg-stone-600', componentKey: 'oggetti' },
  'oggetti-base': { id: 'oggetti-base', label: 'Oggetti base', icon: Shield, color: 'bg-stone-800', componentKey: 'oggetti-base' },
  tabelle: { id: 'tabelle', label: 'Tabelle', icon: Layers, color: 'bg-pink-700', componentKey: 'tabelle' },
  immagini: { id: 'immagini', label: 'Immagini wiki', icon: Image, color: 'bg-teal-700', componentKey: 'immagini' },
  inventari: { id: 'inventari', label: 'Inventari', icon: Package, color: 'bg-slate-700', componentKey: 'inventari' },
  manifesti: { id: 'manifesti', label: 'QR — Manifesti / Serie / Trappole / Crediti', icon: BookText, color: 'bg-amber-900', componentKey: 'manifesti' },
  enigmi: { id: 'enigmi', label: 'QR — Enigmi', icon: Puzzle, color: 'bg-fuchsia-900', componentKey: 'enigmi' },
  'qr-crediti': { id: 'qr-crediti', label: 'QR — Crediti deposito', icon: Wallet, color: 'bg-emerald-800', componentKey: 'qr-crediti' },
  nodi: { id: 'nodi', label: 'QR — Nodi', icon: Sparkles, color: 'bg-cyan-900', componentKey: 'nodi' },
  'innesco-timer': { id: 'innesco-timer', label: 'QR — Innesco timer', icon: Sparkles, color: 'bg-orange-900', componentKey: 'innesco-timer' },
  'qr-random-pool': { id: 'qr-random-pool', label: 'QR — Pool randomico', icon: QrCode, color: 'bg-rose-800', componentKey: 'qr-random-pool' },
  'minigioco-pattern': { id: 'minigioco-pattern', label: 'Minigioco — Pattern', icon: Puzzle, color: 'bg-indigo-800', componentKey: 'minigioco-pattern' },
  pilotaggio: { id: 'pilotaggio', label: 'Console pilotaggio', icon: Navigation, color: 'bg-sky-700', componentKey: 'pilotaggio' },
  'app-links': { id: 'app-links', label: 'Link app', icon: ExternalLink, color: 'bg-sky-800', componentKey: 'app-links' },
  'calendario-compiti': { id: 'calendario-compiti', label: 'Calendario compiti', icon: Calendar, color: 'bg-sky-700', componentKey: 'calendario-compiti' },
  'effetti-casuali': { id: 'effetti-casuali', label: 'Effetti casuali', icon: Sparkles, color: 'bg-amber-700', componentKey: 'effetti-casuali' },
  'social-report': { id: 'social-report', label: 'Report social eventi', icon: Sparkles, color: 'bg-fuchsia-700', componentKey: 'social-report' },
  'instafame-post': { id: 'instafame-post', label: 'Post InstaFame', icon: Newspaper, color: 'bg-fuchsia-800', componentKey: 'instafame-post' },
  rubriche: { id: 'rubriche', label: 'Rubriche', icon: BookText, color: 'bg-rose-900', componentKey: 'rubriche' },
  'risorse-pool': { id: 'risorse-pool', label: 'Risorse pool (Fortuna)', icon: Gem, color: 'bg-amber-800', componentKey: 'risorse-pool' },
  'ere-prefetture': { id: 'ere-prefetture', label: 'Ere e prefetture', icon: Globe2, color: 'bg-violet-700', componentKey: 'ere-prefetture' },
  'carriere-korps': { id: 'carriere-korps', label: 'Carriere e KORP', icon: Users, color: 'bg-violet-800', componentKey: 'carriere-korps' },
  'creazione-guidata': { id: 'creazione-guidata', label: 'Creazione guidata PG', icon: Sparkles, color: 'bg-violet-900', componentKey: 'creazione-guidata' },
  'dichiarazioni-glossario': { id: 'dichiarazioni-glossario', label: 'Dichiarazioni e glossario', icon: BookText, color: 'bg-emerald-700', componentKey: 'dichiarazioni-glossario' },
  statistiche: { id: 'statistiche', label: 'Statistiche', icon: BarChart3, color: 'bg-blue-800', componentKey: 'statistiche' },
  aure: { id: 'aure', label: 'Aure', icon: Flame, color: 'bg-violet-700', componentKey: 'aure' },
  caratteristiche: { id: 'caratteristiche', label: 'Caratteristiche', icon: Gauge, color: 'bg-sky-800', componentKey: 'caratteristiche' },
  mattoni: { id: 'mattoni', label: 'Mattoni', icon: Box, color: 'bg-stone-700', componentKey: 'mattoni' },
  'modelli-aura': { id: 'modelli-aura', label: 'Modelli di aura', icon: LayoutTemplate, color: 'bg-violet-800', componentKey: 'modelli-aura' },
  punteggi: { id: 'punteggi', label: 'Punteggi', icon: Hash, color: 'bg-slate-700', componentKey: 'punteggi' },
  'arcana-profiles': { id: 'arcana-profiles', label: 'Profili Arcana SSO', icon: Shield, color: 'bg-indigo-800', componentKey: 'arcana-profiles' },
  campagne: { id: 'campagne', label: 'Campagne', icon: Globe2, color: 'bg-emerald-800', componentKey: 'campagne' },
  maintenance: { id: 'maintenance', label: 'Maintenance mode', icon: Shield, color: 'bg-amber-700', componentKey: 'maintenance' },
  'android-apk': { id: 'android-apk', label: 'APK Android', icon: Smartphone, color: 'bg-green-800', componentKey: 'android-apk' },
  messaggi: { id: 'messaggi', label: 'Messaggi staff', icon: MessageSquare, color: 'bg-emerald-600', componentKey: 'messaggi' },
  'pool-pg': { id: 'pool-pg', label: 'Pool e sorteggi', icon: Dices, color: 'bg-emerald-800', componentKey: 'pool-pg' },
  chiamate: { id: 'chiamate', label: 'Centralino vocale', icon: Phone, color: 'bg-emerald-700', componentKey: 'chiamate' },
  scommesse: { id: 'scommesse', label: 'Scommesse', icon: Trophy, color: 'bg-amber-600', componentKey: 'scommesse' },
  'manuali-pdf': { id: 'manuali-pdf', label: 'Manuali PDF', icon: FileText, color: 'bg-rose-800', componentKey: 'manuali-pdf' },
  'negozi-mercante': { id: 'negozi-mercante', label: 'Negozi mercante', icon: Package, color: 'bg-amber-900', componentKey: 'negozi-mercante' },
  'carte-collezionabili': { id: 'carte-collezionabili', label: 'Carte collezionabili', icon: CreditCard, color: 'bg-violet-900', componentKey: 'carte-collezionabili' },
  tasks: { id: 'tasks', label: 'Tasks', icon: ListTodo, color: 'bg-lime-800', componentKey: 'tasks' },
  contratti: { id: 'contratti', label: 'Contratti', icon: FileSignature, color: 'bg-amber-800', componentKey: 'contratti' },
  sondaggi: { id: 'sondaggi', label: 'Sondaggi', icon: ClipboardCheck, color: 'bg-indigo-700', componentKey: 'sondaggi' },
  'personaggi-eliminati': { id: 'personaggi-eliminati', label: 'Personaggi eliminati', icon: Skull, color: 'bg-red-900', componentKey: 'personaggi-eliminati' },
  personaggi: { id: 'personaggi', label: 'Personaggi', icon: Users, color: 'bg-teal-700', componentKey: 'personaggi' },
  'regole-transazioni': { id: 'regole-transazioni', label: 'Regole scambi e spese', icon: ArrowLeftRight, color: 'bg-amber-800', componentKey: 'regole-transazioni' },
  'economia-crediti': { id: 'economia-crediti', label: 'Economia crediti', icon: Wallet, color: 'bg-emerald-900', componentKey: 'economia-crediti' },
};

export const DEFAULT_STAFF_DASHBOARD_LAYOUT = {
  version: 1,
  tool_labels: {},
  groups: [
    {
      id: 'evento',
      label: 'Evento in campo',
      icon: 'Map',
      palette: 'indigo',
      order: 0,
      collapsed_default: false,
      tool_ids: ['plot', 'pilotaggio', 'app-links', 'calendario-compiti', 'manifesti', 'enigmi', 'qr-crediti', 'nodi', 'innesco-timer', 'qr-random-pool', 'minigioco-pattern', 'qr-debug', 'scommesse', 'negozi-mercante', 'carte-collezionabili', 'tasks', 'contratti', 'sondaggi'],
    },
    {
      id: 'database',
      label: 'Database regole',
      icon: 'BookOpen',
      palette: 'blue',
      order: 1,
      collapsed_default: true,
      tool_ids: [
        'mostri', 'abilita', 'cerimoniali', 'tessiture', 'infusioni',
        'oggetti', 'oggetti-base', 'tabelle', 'effetti-casuali',
        'ere-prefetture', 'carriere-korps', 'dichiarazioni-glossario',
        'statistiche', 'caratteristiche', 'aure', 'punteggi', 'mattoni', 'modelli-aura',
      ],
    },
    {
      id: 'giocatori',
      label: 'Giocatori e contenuti',
      icon: 'Users',
      palette: 'teal',
      order: 2,
      collapsed_default: true,
      tool_ids: ['personaggi', 'regole-transazioni', 'economia-crediti', 'creazione-guidata', 'inventari', 'proposte', 'immagini', 'manuali-pdf', 'risorse-pool', 'personaggi-eliminati'],
    },
    {
      id: 'comunicazione',
      label: 'Comunicazione',
      icon: 'MessageSquare',
      palette: 'emerald',
      order: 3,
      collapsed_default: false,
      tool_ids: ['messaggi', 'chiamate', 'social-report', 'instafame-post', 'rubriche', 'pool-pg'],
    },
    {
      id: 'sistema',
      label: 'Sistema',
      icon: 'Settings',
      palette: 'slate',
      order: 4,
      collapsed_default: true,
      tool_ids: ['campagne', 'arcana-profiles', 'maintenance', 'android-apk'],
    },
  ],
  pinned_tool_ids: ['plot', 'messaggi'],
};

const GLOBAL_ONLY_TOOLS = new Set(['arcana-profiles', 'campagne', 'maintenance', 'android-apk']);
const STAFFER_TOOLS = new Set(['messaggi', 'chiamate', 'plot', 'tasks', 'contratti', 'sondaggi', 'app-links', 'calendario-compiti', 'rubriche', 'instafame-post', 'pool-pg']);
const MASTER_EXCLUDED = new Set(['campagne', 'arcana-profiles', 'maintenance']);
const HEAD_EXCLUDED = new Set(['arcana-profiles', 'maintenance']);

/**
 * Filtra gli id strumenti visibili in base al ruolo (stessa logica di StaffDashboard).
 */
export function getVisibleStaffToolIds({
  isGlobalSuperuser,
  isCampaignStaffer,
  isCampaignMaster,
  isCampaignHeadMaster,
}) {
  const allIds = Object.keys(STAFF_TOOLS_REGISTRY);
  if (isGlobalSuperuser && !isCampaignStaffer) {
    return allIds.filter((id) => GLOBAL_ONLY_TOOLS.has(id));
  }
  if (isCampaignStaffer && !isCampaignMaster && !isCampaignHeadMaster) {
    return allIds.filter((id) => STAFFER_TOOLS.has(id));
  }
  if (isCampaignMaster && !isCampaignHeadMaster && !isGlobalSuperuser) {
    return allIds.filter((id) => !MASTER_EXCLUDED.has(id));
  }
  if (isCampaignHeadMaster && !isGlobalSuperuser) {
    return allIds.filter((id) => !HEAD_EXCLUDED.has(id));
  }
  return allIds;
}

export function buildVisibleStaffTools(roleFlags, componentMap) {
  const ids = getVisibleStaffToolIds(roleFlags);
  return ids
    .map((id) => {
      const meta = STAFF_TOOLS_REGISTRY[id];
      if (!meta) return null;
      const component = componentMap[meta.componentKey];
      if (!component) return null;
      return {
        ...meta,
        component,
        // meta.icon è il componente Lucide (non JSX: file .js)
      };
    })
    .filter(Boolean);
}
