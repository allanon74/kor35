import React, { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Edit3, LogOut, Plus, Sparkles, BookOpen, Shield, ShieldAlert, ArrowRight, Lock, Star, Globe, X, Watch, Bell } from 'lucide-react';
import {
  createPersonaggio,
  getArcanaPasswordStatus,
  getCreazioneGuidataStato,
  getEre,
  getTipologiePersonaggio,
  getPersonaggiEditList,
  getGestionePersonaggio,
  getAndroidAppManifest,
  updatePersonaggio,
  deletePersonaggio,
  fetchAuthenticated,
  resolveMediaUrl,
  socialUpdateMyProfile,
  normCampaignSlug,
} from '../api';
import { useCharacter } from './CharacterContext';
import PasswordChangeModal from './PasswordChangeModal';
import RichTextEditor from './RichTextEditor';
import EventSubscriptionStartPanel from './EventSubscriptionStartPanel';
import PastiInGameStartPanel from './PastiInGameStartPanel';
import StaffCompitiWidget from './StaffCompitiWidget';
import AndroidAppUpdateBanner from './AndroidAppUpdateBanner';
import { campagnaRuoloLabel } from '../lib/campagnaRuoli';
import CreazioneGuidataModal from './CreazioneGuidataModal';
import ProfileImageField from './ProfileImageField';
import PersonaggioEraPrefetturaFields from './PersonaggioEraPrefetturaFields';
import StaffCostumePhotosSection from './StaffCostumePhotosSection';
import { prepareProfileImageForUpload } from '../utils/profileImage';

export default function StartPage({ onLogout, onSwitchToMaster }) {
  const navigate = useNavigate();
  const {
    selectCharacter,
    fetchPersonaggi,
    isCampaignMaster,
    isCampaignStaffer,
    isAdmin,
    canSeeStaffCompiti,
    canUseWizardTest,
    campaigns,
    activeCampaign,
    changeActiveCampaign,
    preferredCharacterId,
    setPreferredCharacter,
  } = useCharacter();

  const [characters, setCharacters] = useState([]);
  const [androidDownloadAvailable, setAndroidDownloadAvailable] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [ere, setEre] = useState([]);
  const [tipologie, setTipologie] = useState([]);
  const [segni, setSegni] = useState([]);

  const [showReminder, setShowReminder] = useState(false);
  const [showPasswordModal, setShowPasswordModal] = useState(false);
  const [playerName, setPlayerName] = useState('Giocatore');
  const [lastCharacterId, setLastCharacterId] = useState(() => localStorage.getItem('kor35_last_char_id') || '');
  const [adStatus, setAdStatus] = useState({
    code: 'not_logged',
    label: 'Non loggato con AD',
    color: 'red',
  });

  const [showEditor, setShowEditor] = useState(false);
  const [showCampaignModal, setShowCampaignModal] = useState(false);
  const [isCreateMode, setIsCreateMode] = useState(true);
  const [formData, setFormData] = useState({
    id: null,
    nome: '',
    testo: '',
    era: '',
    prefettura: '',
    prefettura_esterna: false,
    tipologia: 1,
    costume: '',
    campagna: '',
  });
  const [editPermissions, setEditPermissions] = useState({ can_edit_era: true, can_edit_razza: true });
  const [avatarFile, setAvatarFile] = useState(null);
  const [avatarRotation, setAvatarRotation] = useState(0);
  const [avatarRemoteUrl, setAvatarRemoteUrl] = useState(null);
  const [showGuidedWizard, setShowGuidedWizard] = useState(false);
  const [guidedWizardLoading, setGuidedWizardLoading] = useState(false);
  const [wizardStato, setWizardStato] = useState({
    disponibile: false,
    disponibile_produzione: false,
    disponibile_test: false,
  });
  const [impostazioniUi, setImpostazioniUi] = useState({});

  useEffect(() => {
    if (!showEditor) return undefined;
    let cancelled = false;
    getCreazioneGuidataStato(onLogout)
      .then((st) => {
        if (!cancelled && st) setWizardStato(st);
      })
      .catch(() => {
        if (!cancelled) {
          setWizardStato({
            disponibile: false,
            disponibile_produzione: false,
            disponibile_test: false,
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [showEditor, onLogout]);

  const showGuidedCreationButton = useMemo(() => {
    if (impostazioniUi?.creazione_guidata_in_corso) {
      return canUseWizardTest || wizardStato.aperta_giocatori !== false;
    }
    if (!isCreateMode) return false;
    if (canUseWizardTest && wizardStato.disponibile_test) return true;
    if (wizardStato.disponibile_giocatori) return true;
    return false;
  }, [
    impostazioniUi?.creazione_guidata_in_corso,
    isCreateMode,
    wizardStato.disponibile_giocatori,
    wizardStato.disponibile_test,
    wizardStato.aperta_giocatori,
    canUseWizardTest,
  ]);

  useEffect(() => {
    let cancelled = false;
    getAndroidAppManifest()
      .then((data) => {
        if (!cancelled) setAndroidDownloadAvailable(!!data?.available);
      })
      .catch(() => {
        if (!cancelled) setAndroidDownloadAvailable(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let mounted = true;
    const load = async () => {
      setIsLoading(true);
      try {
        const [pgs, ereList, segniList, tipologieList, pwdStatus, me] = await Promise.all([
          getPersonaggiEditList(onLogout, { mineOnly: true }),
          getEre(onLogout),
          fetchAuthenticated('/api/personaggi/api/segni-zodiacali/', { method: 'GET' }, onLogout),
          getTipologiePersonaggio(onLogout),
          getArcanaPasswordStatus(onLogout),
          fetchAuthenticated('/api/personaggi/api/user/me/', { method: 'GET' }, onLogout),
        ]);
        if (!mounted) return;
        const ordered = Array.isArray(pgs)
          ? [...pgs].sort((a, b) => String(a?.nome || '').localeCompare(String(b?.nome || '')))
          : [];
        setCharacters(ordered);
        setEre(Array.isArray(ereList) ? ereList : []);
        setSegni(Array.isArray(segniList) ? segniList : []);
        setTipologie(Array.isArray(tipologieList) ? tipologieList : []);
        setShowReminder(!!pwdStatus?.show_reminder);
        setAdStatus(
          pwdStatus?.ad_status || {
            code: 'not_logged',
            label: 'Non loggato con AD',
            color: 'red',
          }
        );
        const fullName = `${me?.first_name || ''} ${me?.last_name || ''}`.trim();
        setPlayerName(fullName || me?.username || 'Giocatore');
      } catch (_err) {
        if (mounted) setCharacters([]);
        setAdStatus({
          code: 'not_logged',
          label: 'Non loggato con AD',
          color: 'red',
        });
      } finally {
        if (mounted) setIsLoading(false);
      }
    };
    load();
    return () => {
      mounted = false;
    };
  }, [onLogout]);

  const hasMultipleEre = ere.length > 1;

  useEffect(() => {
    if (hasMultipleEre || ere.length !== 1) return;
    const onlyEraId = String(ere[0].id);
    if (String(formData.era || '') === onlyEraId) return;
    setFormData((prev) => ({ ...prev, era: onlyEraId, prefettura: '' }));
  }, [hasMultipleEre, ere, formData.era]);

  const openCreate = () => {
    setIsCreateMode(true);
    setAvatarFile(null);
    setAvatarRotation(0);
    setAvatarRemoteUrl(null);
    setFormData({
      id: null,
      nome: '',
      testo: '',
      era: '',
      prefettura: '',
      prefettura_esterna: false,
      tipologia: 1,
      costume: '',
      watch_enabled: false,
      campagna:
        campaigns.find((c) => normCampaignSlug(c.slug) === normCampaignSlug(activeCampaign))?.id ||
        '',
    });
    setImpostazioniUi({});
    setShowEditor(true);
    setEditPermissions({ can_edit_era: true, can_edit_razza: true });
  };

  const openEdit = async (char) => {
    setIsCreateMode(false);
    setAvatarFile(null);
    setAvatarRotation(0);
    setAvatarRemoteUrl(char.avatar_url || null);
    let fotoTruccoUrl = char.foto_trucco_url || null;
    let fotoOutfitUrl = char.foto_outfit_url || null;
    if (isCampaignStaffer && char.id) {
      try {
        const fresh = await getGestionePersonaggio(char.id, onLogout);
        fotoTruccoUrl = fresh?.foto_trucco_url || null;
        fotoOutfitUrl = fresh?.foto_outfit_url || null;
      } catch {
        // fallback su dati lista
      }
    }
    setFormData({
      id: char.id,
      nome: char.nome || '',
      testo: char.testo || '',
      era: char.era || '',
      prefettura: char.prefettura || '',
      prefettura_esterna: !!char.prefettura_esterna,
      tipologia: typeof char.tipologia === 'object' ? (char.tipologia?.id || 1) : (char.tipologia || 1),
      costume: char.costume || '',
      watch_enabled: !!char.watch_enabled,
      campagna: char.campagna || '',
      foto_trucco_url: fotoTruccoUrl,
      foto_outfit_url: fotoOutfitUrl,
    });
    setImpostazioniUi(char.impostazioni_ui && typeof char.impostazioni_ui === 'object' ? char.impostazioni_ui : {});
    setShowEditor(true);
    setEditPermissions({
      can_edit_era: !!char.can_edit_era,
      can_edit_razza: !!char.can_edit_razza,
    });
  };

  const buildSavePayload = () => {
    const payload = { ...formData };
    if (!payload.era) payload.era = null;
    if (!payload.prefettura) payload.prefettura = null;
    payload.prefettura_esterna = !!payload.prefettura_esterna;
    if (payload.tipologia !== undefined) {
      const parsedTipologia = parseInt(payload.tipologia, 10);
      if (!Number.isNaN(parsedTipologia)) payload.tipologia = parsedTipologia;
      else delete payload.tipologia;
    }
    if (!isCampaignMaster || isCreateMode) {
      delete payload.campagna;
    }
    if (!isCreateMode) {
      if (!editPermissions.can_edit_era) {
        delete payload.era;
        delete payload.prefettura;
        delete payload.prefettura_esterna;
      }
      if (!editPermissions.can_edit_razza) {
        delete payload.nome;
        delete payload.testo;
      }
    }
    if (!isCampaignStaffer) {
      delete payload.watch_enabled;
    } else {
      payload.watch_enabled = !!payload.watch_enabled;
    }
    if (Object.keys(impostazioniUi).length > 0) {
      payload.impostazioni_ui = impostazioniUi;
    }
    delete payload.foto_trucco_url;
    delete payload.foto_outfit_url;
    return payload;
  };

  const closeEditor = async () => {
    if (impostazioniUi?.creazione_guidata_in_corso && formData.id) {
      const discard = window.confirm(
        'Hai una bozza di personaggio avviata con la creazione guidata. Vuoi eliminare la bozza? (Annulla = la bozza resta in lista)',
      );
      if (discard) {
        try {
          await deletePersonaggio(formData.id, onLogout);
          const updated = await getPersonaggiEditList(onLogout, { mineOnly: true });
          const ordered = Array.isArray(updated)
            ? [...updated].sort((a, b) => String(a?.nome || '').localeCompare(String(b?.nome || '')))
            : [];
          setCharacters(ordered);
          await fetchPersonaggi();
        } catch (err) {
          alert(err?.message || 'Errore eliminazione bozza');
          return;
        }
      }
    }
    setShowEditor(false);
    setShowGuidedWizard(false);
    setAvatarFile(null);
    setAvatarRemoteUrl(null);
  };

  const openGuidedCreation = async () => {
    const nome = String(formData.nome || '').trim();
    if (!nome) {
      alert('Inserisci almeno il nome del personaggio prima di avviare la creazione guidata.');
      return;
    }
    setGuidedWizardLoading(true);
    try {
      const payload = buildSavePayload();
      let charId = formData.id;
      if (!charId) {
        delete payload.id;
        const created = await createPersonaggio(payload, onLogout);
        charId = created?.id;
        setFormData((prev) => ({
          ...prev,
          id: charId,
          era: created?.era ?? prev.era,
          prefettura: created?.prefettura ?? prev.prefettura,
          prefettura_esterna: created?.prefettura_esterna ?? prev.prefettura_esterna,
        }));
        setIsCreateMode(false);
      } else {
        await updatePersonaggio(charId, payload, onLogout);
      }
      const ui = { ...impostazioniUi, creazione_guidata_in_corso: true };
      setImpostazioniUi(ui);
      await updatePersonaggio(charId, { impostazioni_ui: ui }, onLogout);
      setShowGuidedWizard(true);
    } catch (err) {
      alert(err?.message || 'Impossibile salvare la bozza per il percorso guidato.');
    } finally {
      setGuidedWizardLoading(false);
    }
  };

  const handleGuidedApplied = (result) => {
    const pg = result?.personaggio;
    if (pg) {
      setFormData((prev) => ({
        ...prev,
        era: pg.era ?? prev.era,
        prefettura: pg.prefettura ?? prev.prefettura,
        prefettura_esterna: !!pg.prefettura_esterna,
        tipologia: pg.tipologia ?? prev.tipologia,
      }));
      setImpostazioniUi(pg.impostazioni_ui && typeof pg.impostazioni_ui === 'object' ? pg.impostazioni_ui : {});
    }
  };

  const saveCharacter = async () => {
    const previousCampaignId = formData.campagna ? String(formData.campagna) : null;
    const payload = buildSavePayload();
    const ui = { ...impostazioniUi };
    delete ui.creazione_guidata_in_corso;
    if (Object.keys(ui).length > 0) payload.impostazioni_ui = ui;
    else if (formData.id) payload.impostazioni_ui = { creazione_guidata_in_corso: false };
    try {
      let charId = formData.id;
      let savedCampaignId = previousCampaignId;
      if (isCreateMode) {
        delete payload.id;
        const created = await createPersonaggio(payload, onLogout);
        charId = created?.id;
        savedCampaignId = created?.campagna ? String(created.campagna) : savedCampaignId;
      } else {
        const updatedChar = await updatePersonaggio(payload.id, payload, onLogout);
        savedCampaignId = updatedChar?.campagna ? String(updatedChar.campagna) : savedCampaignId;
      }
      if (charId) {
        try {
          const preparedAvatar = await prepareProfileImageForUpload({
            file: avatarFile,
            remoteUrl: avatarRemoteUrl ? resolveMediaUrl(avatarRemoteUrl) : null,
            rotationDegrees: avatarRotation,
          });
          if (preparedAvatar) {
            const fd = new FormData();
            fd.append('foto_principale', preparedAvatar);
            await socialUpdateMyProfile(fd, charId, onLogout);
          }
        } catch (avatarErr) {
          alert(avatarErr?.message || 'Errore salvataggio avatar InstaFame.');
          return;
        }
      }
      const updated = await getPersonaggiEditList(onLogout, { mineOnly: true });
      const ordered = Array.isArray(updated)
        ? [...updated].sort((a, b) => String(a?.nome || '').localeCompare(String(b?.nome || '')))
        : [];
      setCharacters(ordered);
      await fetchPersonaggi();
      if (!isCreateMode && savedCampaignId) {
        const targetCampaign = (campaigns || []).find((c) => String(c.id) === String(savedCampaignId));
        if (
          targetCampaign?.slug &&
          normCampaignSlug(targetCampaign.slug) !== normCampaignSlug(activeCampaign)
        ) {
          await changeActiveCampaign(targetCampaign.slug);
        }
      }
      setAvatarFile(null);
      setAvatarRotation(0);
      setShowEditor(false);
    } catch (err) {
      alert(err?.message || 'Errore salvataggio personaggio');
    }
  };

  const enterCharacter = async (char) => {
    const targetCampaignId = String(char?.campagna || '');
    const targetCampaign = (campaigns || []).find((c) => String(c.id) === targetCampaignId);
    if (
      targetCampaign?.slug &&
      normCampaignSlug(targetCampaign.slug) !== normCampaignSlug(activeCampaign)
    ) {
      try {
        await changeActiveCampaign(targetCampaign.slug);
      } catch (_err) {
        alert("Impossibile cambiare campagna prima dell'accesso al personaggio.");
        return;
      }
    }
    await selectCharacter(char.id);
    setLastCharacterId(String(char.id));
    navigate('/app/play?tab=home');
  };

  const modalAvatarRemoteSrc = avatarRemoteUrl ? resolveMediaUrl(avatarRemoteUrl) : null;
  const loginMethod = String(localStorage.getItem('kor35_login_method') || 'local').toLowerCase();
  const effectiveAdStatus =
    loginMethod === 'arcana'
      ? adStatus
      : {
          code: 'not_logged',
          label: 'Non loggato con AD',
          color: 'red',
        };
  const adBadgeClass =
    effectiveAdStatus.color === 'green'
      ? 'border-emerald-700 bg-emerald-900/60 text-emerald-200'
      : effectiveAdStatus.color === 'yellow'
      ? 'border-amber-700 bg-amber-950/70 text-amber-200'
      : 'border-red-700 bg-red-950/70 text-red-200';

  const charactersGrouped = useMemo(() => {
    const activeCampaignId =
      campaigns.find((c) => normCampaignSlug(c.slug) === normCampaignSlug(activeCampaign))?.id ||
      null;
    const visibleCharacters = (characters || []).filter((char) => {
      if (!activeCampaignId) return true;
      return String(char.campagna || "") === String(activeCampaignId);
    });
    const byCampaign = new Map();
    visibleCharacters.forEach((char) => {
      const key = String(char.campagna || char.campagna_nome || 'kor35');
      if (!byCampaign.has(key)) {
        byCampaign.set(key, {
          key,
          campaignId: char.campagna || null,
          campaignName: char.campagna_nome || 'Kor35',
          rows: [],
        });
      }
      byCampaign.get(key).rows.push(char);
    });

    const pref = String(preferredCharacterId || '');
    byCampaign.forEach((group) => {
      group.rows.sort((a, b) => {
        const ap = pref && String(a?.id) === pref ? 0 : 1;
        const bp = pref && String(b?.id) === pref ? 0 : 1;
        if (ap !== bp) return ap - bp;
        return String(a?.nome || '').localeCompare(String(b?.nome || ''), 'it', { sensitivity: 'base' });
      });
    });

    return Array.from(byCampaign.values()).sort((a, b) => {
      const aHasPreferred = pref && a.rows.some((row) => String(row.id) === pref);
      const bHasPreferred = pref && b.rows.some((row) => String(row.id) === pref);
      if (aHasPreferred !== bHasPreferred) return aHasPreferred ? -1 : 1;
      const aSlug = (campaigns.find((c) => String(c.id) === String(a.campaignId))?.slug || '').toLowerCase();
      const bSlug = (campaigns.find((c) => String(c.id) === String(b.campaignId))?.slug || '').toLowerCase();
      const aIsBase = aSlug === 'kor35' || String(a.campaignName || '').toLowerCase() === 'kor35';
      const bIsBase = bSlug === 'kor35' || String(b.campaignName || '').toLowerCase() === 'kor35';
      if (aIsBase !== bIsBase) return aIsBase ? -1 : 1;
      return String(a.campaignName || '').localeCompare(String(b.campaignName || ''));
    });
  }, [characters, campaigns, activeCampaign, preferredCharacterId]);

  const manageableCampaigns = useMemo(
    () =>
      (campaigns || []).filter((c) => {
        const r = String(c.ruolo || '').trim().toUpperCase();
        return r === 'MASTER' || r === 'HEAD_MASTER';
      }),
    [campaigns]
  );

  return (
    <div className="kor-safe-shell h-dvh max-h-dvh flex flex-col overflow-hidden bg-gray-900 text-white">
      <AndroidAppUpdateBanner />
      <div className="flex-1 min-h-0 overflow-y-auto p-4 md:p-6">
      <div className="max-w-6xl mx-auto space-y-5 pb-8">
        <div className="rounded-xl border border-gray-700 bg-gray-800 p-4 md:p-5">
          <h1 className="text-2xl font-black italic text-indigo-400">Benvenuto, {playerName}</h1>
          <p className="text-sm text-gray-300 mt-1">
            Scegli un personaggio, crea un nuovo PG o entra nelle sezioni di gioco.
          </p>
          <div className="mt-3">
            <span className={`inline-flex items-center rounded-full border px-3 py-1 text-xs font-bold ${adBadgeClass}`}>
              {effectiveAdStatus.label}
            </span>
            {Array.isArray(campaigns) && campaigns.length > 1 && (
              <button
                type="button"
                onClick={() => setShowCampaignModal(true)}
                className="ml-2 inline-flex items-center gap-1 rounded-full border border-indigo-600/60 bg-indigo-950/60 px-3 py-1 text-xs font-bold text-indigo-200 hover:bg-indigo-900/80"
                title="Cambia campagna attiva"
              >
                <Globe size={12} />
                Campagna:{' '}
                {(campaigns.find((c) => normCampaignSlug(c.slug) === normCampaignSlug(activeCampaign))
                  ?.nome) || 'Kor35'}
              </button>
            )}
          </div>
        </div>

        {showReminder && (
          <div className="rounded-xl border border-gray-700 bg-gray-800 p-4 md:p-5">
            <h2 className="text-lg font-bold mb-3">Avvisi</h2>
            <div className="rounded-lg border border-amber-500/60 bg-amber-950/70 p-3 text-amber-100 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <span className="text-sm">Password locale non configurata, per inserirla cliccare qui.</span>
              <button
                onClick={() => setShowPasswordModal(true)}
                className="px-3 py-1.5 rounded bg-amber-400 text-gray-900 font-bold text-xs"
              >
                Configura
              </button>
            </div>
          </div>
        )}

        <EventSubscriptionStartPanel onLogout={onLogout} />

        <PastiInGameStartPanel onLogout={onLogout} />

        {canSeeStaffCompiti ? <StaffCompitiWidget onLogout={onLogout} /> : null}

        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          <button
            onClick={() => navigate('/app/play?tab=messaggi&sub=notifiche')}
            className="rounded-xl border border-violet-800/70 bg-violet-950/40 p-4 text-left hover:bg-violet-950/70"
          >
            <Bell size={20} className="text-violet-300 mb-2" />
            <div className="font-bold">Notifiche</div>
            <div className="text-xs text-gray-400 mt-1">Web push, Telegram, email e calendario</div>
          </button>
          <button
            onClick={() => navigate('/')}
            className="rounded-xl border border-gray-700 bg-gray-800 p-4 text-left hover:bg-gray-750"
          >
            <BookOpen size={20} className="text-blue-300 mb-2" />
            <div className="font-bold">Wiki</div>
          </button>
          {androidDownloadAvailable ? (
          <button
            onClick={() => navigate('/android')}
            className="rounded-xl border border-gray-700 bg-gray-800 p-4 text-left hover:bg-gray-750"
          >
            <BookOpen size={20} className="text-green-300 mb-2" />
            <div className="font-bold">App Android</div>
            <div className="text-xs text-gray-400 mt-1">Download APK e istruzioni</div>
          </button>
          ) : null}
          <button
            onClick={() => navigate('/app/social')}
            className="rounded-xl border border-gray-700 bg-gray-800 p-4 text-left hover:bg-gray-750"
          >
            <Sparkles size={20} className="text-pink-300 mb-2" />
            <div className="font-bold">InstaFame</div>
          </button>
          {(isCampaignStaffer || isAdmin) && (
            <button
              onClick={() => onSwitchToMaster('home')}
              className="rounded-xl border border-gray-700 bg-gray-800 p-4 text-left hover:bg-gray-750"
            >
              <Shield size={20} className="text-emerald-300 mb-2" />
              <div className="font-bold">Dashboard Staff</div>
            </button>
          )}
          <button
            onClick={onLogout}
            className="rounded-xl border border-red-900 bg-red-950/40 p-4 text-left hover:bg-red-950/60"
          >
            <LogOut size={20} className="text-red-300 mb-2" />
            <div className="font-bold text-red-100">Logout</div>
          </button>
        </div>

        <div className="rounded-xl border border-gray-700 bg-gray-800 p-4 md:p-5">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between mb-3">
            <h2 className="text-lg font-bold">I tuoi personaggi</h2>
            <div className="flex flex-wrap gap-2">
              <button
                onClick={() => navigate('/app/play?tab=personaggi')}
                className="px-3 py-2.5 text-xs font-bold rounded bg-indigo-700 hover:bg-indigo-600 touch-manipulation"
              >
                Gestione personaggi
              </button>
              <button
                onClick={openCreate}
                className="inline-flex items-center gap-1 px-3 py-2.5 text-xs font-bold rounded bg-emerald-700 hover:bg-emerald-600 touch-manipulation"
              >
                <Plus size={14} /> Nuovo PG
              </button>
            </div>
          </div>

          {isLoading ? (
            <div className="text-gray-400 text-sm">Caricamento personaggi...</div>
          ) : (
            <div className="space-y-4">
              {charactersGrouped.map((group) => (
                <div key={group.key} className="space-y-2">
                  <div className="text-xs font-black uppercase tracking-widest text-indigo-300 border-b border-gray-700 pb-1">
                    {group.campaignName}
                  </div>
                  {group.rows.map((char) => (
                <div
                  key={char.id}
                  className="rounded-lg border border-gray-700 bg-gray-900/40 p-3 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 flex items-start gap-3 flex-1">
                    <div className="w-11 h-11 rounded-full bg-indigo-800 text-indigo-100 font-black flex items-center justify-center shrink-0 overflow-hidden">
                      {char.avatar_url ? (
                        <img
                          src={resolveMediaUrl(char.avatar_url)}
                          alt=""
                          className="h-full w-full object-cover"
                        />
                      ) : (
                        (char.nome || '?').charAt(0).toUpperCase()
                      )}
                    </div>
                    <div className="min-w-0">
                      <div className="font-bold text-white flex items-center gap-1.5 min-w-0">
                        <span className="truncate">{char.nome}</span>
                        {char.impostazioni_ui?.creazione_guidata_in_corso ? (
                          <span className="shrink-0 text-xs font-bold uppercase px-1.5 py-0.5 rounded bg-amber-900/80 text-amber-200 border border-amber-700">
                            Bozza
                          </span>
                        ) : null}
                        {char.watch_enabled ? (
                          <span
                            className="inline-flex shrink-0 text-sky-400"
                            title="Smartwatch abilitato"
                            aria-label="Smartwatch abilitato"
                          >
                            <Watch size={16} strokeWidth={2.25} aria-hidden />
                          </span>
                        ) : null}
                      </div>
                      <div className="text-xs inline-flex px-2 py-0.5 rounded bg-indigo-900/70 text-indigo-200 border border-indigo-700 mt-1">
                        Campagna: {char.campagna_nome || 'Kor35'}
                      </div>
                      <div className="flex flex-wrap gap-1 mt-1.5">
                        {String(preferredCharacterId || '') === String(char.id) && (
                          <span className="text-xs px-2 py-0.5 rounded bg-amber-900/70 text-amber-200 border border-amber-700 inline-flex items-center gap-1">
                            <Star size={11} /> Preferito
                          </span>
                        )}
                        {String(lastCharacterId || '') === String(char.id) && (
                          <span className="text-xs px-2 py-0.5 rounded bg-indigo-900/70 text-indigo-200 border border-indigo-700">
                            Ultimo usato
                          </span>
                        )}
                        {char.can_edit_era ? (
                          <span className="text-xs px-2 py-0.5 rounded bg-emerald-900/70 text-emerald-200 border border-emerald-700">
                            Dati modificabili
                          </span>
                        ) : (
                          <span className="text-xs px-2 py-0.5 rounded bg-gray-800 text-gray-300 border border-gray-600 inline-flex items-center gap-1">
                            <Lock size={11} /> Dati bloccati da evento
                          </span>
                        )}
                      </div>
                    <div className="text-sm text-gray-400 mt-1.5">
                      {char.era_nome || 'Era non impostata'}
                      {char.prefettura_nome
                        ? ` - ${char.prefettura_regione_sigla ? `${char.prefettura_regione_sigla} ` : ''}${char.prefettura_nome}`
                        : ''}
                    </div>
                    <div className="text-sm text-gray-400 mt-1">
                      Segno zodiacale: {char.segno_zodiacale_nome || 'Non assegnato'}
                    </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0 self-end sm:self-center touch-manipulation">
                    <button
                      onClick={() =>
                        setPreferredCharacter(
                          String(preferredCharacterId || '') === String(char.id) ? '' : String(char.id)
                        )
                      }
                      className={`p-2.5 rounded border min-h-11 min-w-11 flex items-center justify-center ${
                        String(preferredCharacterId || '') === String(char.id)
                          ? 'bg-amber-800/60 border-amber-600 text-amber-200'
                          : 'bg-gray-800 border-gray-700 text-gray-300 hover:bg-gray-700'
                      }`}
                      title={
                        String(preferredCharacterId || '') === String(char.id)
                          ? 'Rimuovi preferito'
                          : 'Imposta come preferito'
                      }
                    >
                      <Star size={16} />
                    </button>
                    <button
                      onClick={() => openEdit(char)}
                      className="p-2.5 rounded bg-gray-700 hover:bg-gray-600 min-h-11 min-w-11 flex items-center justify-center"
                      title="Modifica dati generali"
                    >
                      <Edit3 size={16} />
                    </button>
                    <button
                      onClick={() => void enterCharacter(char)}
                      className="inline-flex items-center gap-1 px-4 py-2.5 text-sm font-bold rounded bg-indigo-700 hover:bg-indigo-600"
                    >
                      Entra <ArrowRight size={14} />
                    </button>
                  </div>
                </div>
                  ))}
                </div>
              ))}
              {characters.length === 0 && (
                <div className="text-sm text-gray-400">Nessun personaggio presente. Creane uno per iniziare.</div>
              )}
            </div>
          )}
        </div>
      </div>
      </div>

      {showEditor && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="w-full max-w-3xl bg-gray-800 border border-gray-700 rounded-xl flex flex-col max-h-[95vh]">
            <div className="px-5 py-4 border-b border-gray-700 text-lg font-bold">
              {isCreateMode ? 'Nuovo personaggio' : 'Modifica dati personaggio'}
            </div>
            <div className="p-5 overflow-y-auto space-y-4">
              {!isCreateMode && !editPermissions.can_edit_era && (
                <div className="rounded-lg border border-amber-700 bg-amber-950/60 text-amber-200 p-3 text-sm">
                  I campi Era/Prefettura sono bloccati: il primo evento associato al personaggio e gia iniziato.
                </div>
              )}
              {!isCreateMode && !editPermissions.can_edit_razza && (
                <div className="rounded-lg border border-amber-700 bg-amber-950/60 text-amber-200 p-3 text-sm">
                  Il background non e piu modificabile per questo personaggio.
                </div>
              )}
              <ProfileImageField
                label="Avatar (InstaFame e schede)"
                hint="Usato anche per InstaFame e la scheda personaggio."
                file={avatarFile}
                remoteUrl={modalAvatarRemoteSrc}
                rotation={avatarRotation}
                fallbackLetter={formData.nome || '?'}
                onFileChange={setAvatarFile}
                onRotationChange={setAvatarRotation}
              />
              <div>
                <label className="text-xs text-gray-400 uppercase">Nome</label>
                <input
                  className="mt-1 w-full bg-gray-900 border border-gray-700 rounded p-2"
                  value={formData.nome}
                  onChange={(e) => setFormData({ ...formData, nome: e.target.value })}
                  disabled={!isCreateMode && !editPermissions.can_edit_razza}
                />
              </div>
              <RichTextEditor
                label="Background"
                value={formData.testo}
                onChange={(val) =>
                  !(!isCreateMode && !editPermissions.can_edit_razza) &&
                  setFormData({ ...formData, testo: val })
                }
              />
              <PersonaggioEraPrefetturaFields
                ere={ere}
                era={formData.era}
                prefettura={formData.prefettura}
                prefetturaEsterna={formData.prefettura_esterna}
                canEditEra={isCreateMode || editPermissions.can_edit_era}
                onChange={(patch) => setFormData((prev) => ({ ...prev, ...patch }))}
              />
              {isCampaignStaffer && (
                <div className="p-4 bg-gray-900/50 rounded-xl border border-gray-700 space-y-3">
                  <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-widest text-amber-400">
                    <ShieldAlert size={14} aria-hidden />
                    Area staff
                  </div>
                  <div className="grid md:grid-cols-2 gap-3">
                    <div>
                      <label className="text-xs text-gray-400 uppercase">Tipologia</label>
                      <select
                        className="mt-1 w-full bg-gray-900 border border-gray-700 rounded p-2"
                        value={formData.tipologia}
                        onChange={(e) => setFormData({ ...formData, tipologia: parseInt(e.target.value, 10) || 1 })}
                      >
                        {tipologie.map((t) => (
                          <option key={t.id} value={t.id}>
                            {t.nome || t.label}
                          </option>
                        ))}
                      </select>
                    </div>
                    {!isCreateMode && isCampaignMaster && manageableCampaigns.length > 1 && (
                      <div>
                        <label className="text-xs text-gray-400 uppercase">Campagna personaggio</label>
                        <select
                          className="mt-1 w-full bg-gray-900 border border-gray-700 rounded p-2"
                          value={formData.campagna || ''}
                          onChange={(e) => setFormData({ ...formData, campagna: e.target.value || '' })}
                        >
                          <option value="">Seleziona campagna</option>
                          {manageableCampaigns.map((c) => (
                              <option key={c.id || c.slug} value={c.id}>
                                {c.nome}
                              </option>
                            ))}
                        </select>
                      </div>
                    )}
                  </div>
                  <div>
                    <label className="text-xs text-gray-400 uppercase">Note costume</label>
                    <textarea
                      className="mt-1 w-full bg-gray-900 border border-gray-700 rounded p-2 min-h-24"
                      value={formData.costume || ''}
                      onChange={(e) => setFormData({ ...formData, costume: e.target.value })}
                    />
                  </div>
                  <StaffCostumePhotosSection
                    personaggioId={formData.id}
                    fotoTruccoUrl={formData.foto_trucco_url}
                    fotoOutfitUrl={formData.foto_outfit_url}
                    onLogout={onLogout}
                    onUpdated={(urls) => setFormData((prev) => ({ ...prev, ...urls }))}
                  />
                  <label className="flex items-center gap-2 text-sm text-gray-200">
                    <input
                      type="checkbox"
                      checked={!!formData.watch_enabled}
                      onChange={(e) => setFormData({ ...formData, watch_enabled: e.target.checked })}
                    />
                    Abilita uso smartwatch per questo personaggio
                  </label>
                </div>
              )}
              <div className="text-xs text-gray-400">
                Segni zodiacali disponibili: {segni.length > 0 ? segni.map((s) => s.nome).join(', ') : 'n/d'}
              </div>
            </div>
            <div className="px-5 py-4 border-t border-gray-700 flex flex-wrap justify-end gap-2">
              <button
                type="button"
                onClick={closeEditor}
                className="px-4 py-2 rounded bg-gray-700 hover:bg-gray-600 text-sm"
              >
                Annulla
              </button>
              {showGuidedCreationButton && (
                <button
                  type="button"
                  onClick={openGuidedCreation}
                  disabled={guidedWizardLoading}
                  className="px-4 py-2 rounded bg-violet-800 hover:bg-violet-700 text-sm font-bold disabled:opacity-50"
                  title={
                    canUseWizardTest && wizardStato.disponibile_test && !wizardStato.disponibile_produzione
                      ? 'Percorso di test (solo staff)'
                      : undefined
                  }
                >
                  {guidedWizardLoading
                    ? 'Salvataggio...'
                    : impostazioniUi?.creazione_guidata_in_corso
                      ? 'Riprendi creazione guidata'
                      : 'Creazione guidata per nuovi giocatori'}
                </button>
              )}
              <button
                onClick={saveCharacter}
                className="px-4 py-2 rounded bg-indigo-700 hover:bg-indigo-600 text-sm font-bold"
              >
                Salva
              </button>
            </div>
          </div>
        </div>
      )}

      <CreazioneGuidataModal
        isOpen={showGuidedWizard}
        onClose={() => setShowGuidedWizard(false)}
        personaggioId={formData.id}
        onLogout={onLogout}
        onApplied={handleGuidedApplied}
        canUseWizardTest={canUseWizardTest}
      />

      <PasswordChangeModal
        isOpen={showPasswordModal}
        onClose={() => setShowPasswordModal(false)}
        onLogout={onLogout}
        forceSetMode={true}
        onSuccess={() => setShowReminder(false)}
      />

      {showCampaignModal && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-gray-800 border border-gray-700 rounded-xl">
            <div className="px-4 py-3 border-b border-gray-700 flex items-center justify-between">
              <h3 className="text-sm font-bold uppercase tracking-wider text-indigo-300">Cambia campagna</h3>
              <button
                type="button"
                onClick={() => setShowCampaignModal(false)}
                className="p-1 rounded hover:bg-gray-700 text-gray-300"
                aria-label="Chiudi"
              >
                <X size={16} />
              </button>
            </div>
            <div className="p-4 space-y-2">
              {(campaigns || []).map((c) => {
                const isCurrent = normCampaignSlug(c.slug) === normCampaignSlug(activeCampaign);
                return (
                  <button
                    key={c.id || c.slug}
                    type="button"
                    disabled={isCurrent}
                    onClick={async () => {
                      try {
                        await changeActiveCampaign(c.slug);
                        setShowCampaignModal(false);
                      } catch (e) {
                        alert(e?.message || 'Impossibile cambiare campagna');
                      }
                    }}
                    className={`w-full text-left px-3 py-2 rounded border text-sm ${
                      isCurrent
                        ? 'border-emerald-700 bg-emerald-900/40 text-emerald-200'
                        : 'border-gray-700 bg-gray-900 hover:bg-gray-700 text-gray-200'
                    }`}
                  >
                    {c.nome} ({campagnaRuoloLabel(c.ruolo)})
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
