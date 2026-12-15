import React, { useState, useEffect, useMemo, useCallback, memo } from 'react';
import { 
    getEventi, associaQrAVista, getRisorseEditor, getAVistaDisponibili,
    createEvento, updateEvento, deleteEvento, archiviaEvento, ripristinaEvento, iniziaEvento, terminaEvento, reportRicompenseEvento, riallineaIscrizioniEvento, riassegnaPremiMancantiEvento,
    createGiorno, updateGiorno, deleteGiorno,
    createQuest, updateQuest, deleteQuest,
    addPngToQuest, addMostroToQuest, addVistaToQuest,
    removePngFromQuest, removeMostroFromQuest, removeVistaFromQuest,
    addFaseToQuest, removeFaseFromQuest,updateFase,
    addTaskToFase, updateTask, removeTaskFromFase,
    // AGGIUNTI GLI IMPORT MANCANTI PER LO STAFF:
    staffCreateOffGame, staffDeleteOffGame,
    fetchAuthenticated,
    getActiveCampaignSlug,
    plotRisorseCacheKey,
} from '../api';
import { useCharacter } from './CharacterContext';
import { Plus, X, Save, Printer, Calendar, Archive, RotateCcw } from 'lucide-react';
import EventoSection from './EventoSection';
import GiornoSection from './GiornoSection';
import StaffQrTab from './StaffQrTab';
import RichTextEditor from './RichTextEditor';
import EventoCoordinatePicker from './editors/EventoCoordinatePicker';
import { normalizeCoordinatesForSave } from '../utils/eventoCoordinates';
import { localDateTimeToApiIso, localDateToApiIso } from '../utils/italianDateTime';
import ConfirmDialog from './editors/ConfirmDialog';
import QrAssociationConflictBody from './editors/QrAssociationConflictBody';
import useStaffMinigiocoQr from '../hooks/useStaffMinigiocoQr';
import {
    ItalianDateInput,
    ItalianDateTimeInput,
    ItalianTimeInput,
} from './ItalianDateTimeInputs';
import {
    StaffToolBody,
    StaffToolHeader,
    StaffToolShell,
} from '../staff/StaffToolShell';
import { UiLoadingState } from './ui/AsyncState';
import { emitToast } from '../utils/toastBus';
import { ordinaPlot, plotArchiviato, plotConcluso, plotPredefinito } from '../lib/plotSelezione';

const plotToastError = (message) => {
    emitToast({
        type: 'error',
        title: 'Plot',
        message: String(message || 'Operazione non riuscita.'),
        durationMs: 4500,
    });
};

// Cache risorse plot: solo anteprima immediata; i dati freschi arrivano sempre dal server.
const RISORSE_CACHE_TIMEOUT = 5 * 60 * 1000; // 5 minuti

const readPlotRisorseCache = (campaignSlug) => {
    try {
        const cached = sessionStorage.getItem(plotRisorseCacheKey(campaignSlug));
        if (!cached) return null;
        const { data, timestamp } = JSON.parse(cached);
        if (Date.now() - timestamp >= RISORSE_CACHE_TIMEOUT) return null;
        return data;
    } catch (e) {
        console.warn('PlotTab: errore lettura cache risorse:', e);
        return null;
    }
};

const EMPTY_RISORSE = { png: [], templates: [], manifesti: [], inventari: [], staff: [], a_vista: [] };

const PlotTab = ({ onLogout }) => {
    const { isCampaignMaster, isCampaignStaffer, activeCampaign } = useCharacter();
    const { openMinigioco, minigiocoModal } = useStaffMinigiocoQr(onLogout);
    const canManagePlot = isCampaignMaster;
    const canResolveTasks = isCampaignMaster || isCampaignStaffer;
    const [eventi, setEventi] = useState([]);
    const [selectedEvento, setSelectedEvento] = useState(null);
    const [loading, setLoading] = useState(true);
    const [risorse, setRisorse] = useState(() => readPlotRisorseCache(getActiveCampaignSlug()) || EMPTY_RISORSE);
    const [risorseLoading, setRisorseLoading] = useState(false);
    
    const [editMode, setEditMode] = useState(null);
    const [formData, setFormData] = useState({});
    const [scanningForVista, setScanningForVista] = useState(null);
    const [pendingQrPlotReplace, setPendingQrPlotReplace] = useState(null);
    const [pendingArchivio, setPendingArchivio] = useState(null);
    const [archivioBusy, setArchivioBusy] = useState(false);

    const loadRisorseEditor = useCallback(async (campaignSlug = activeCampaign) => {
        setRisorseLoading(true);
        try {
            const [risData, aVistaData] = await Promise.all([
                getRisorseEditor(onLogout),
                getAVistaDisponibili(onLogout),
            ]);
            const risorseData = {
                ...(risData || {}),
                a_vista: aVistaData?.a_vista || [],
            };
            setRisorse(risorseData);
            try {
                sessionStorage.setItem(plotRisorseCacheKey(campaignSlug), JSON.stringify({
                    data: risorseData,
                    timestamp: Date.now(),
                }));
            } catch (e) {
                console.warn('PlotTab: errore salvataggio cache risorse:', e);
            }
            return risorseData;
        } catch (risError) {
            console.error('PlotTab: errore caricamento risorse editor:', risError);
            throw risError;
        } finally {
            setRisorseLoading(false);
        }
    }, [onLogout, activeCampaign]);

    const loadInitialData = useCallback(async () => {
        try {
            console.log("PlotTab: Inizio caricamento eventi...");
            
            const evData = await getEventi(onLogout);
            
            if (!Array.isArray(evData)) {
                console.error("PlotTab: evData non è un array:", evData);
                setEventi([]);
                setLoading(false);
                return;
            }
            
            const sortedEvents = ordinaPlot(evData);
            const nextEvent = plotPredefinito(sortedEvents);
            
            setEventi(sortedEvents);
            if (nextEvent) {
                console.log("PlotTab: Evento selezionato:", nextEvent.id, nextEvent.titolo);
                setSelectedEvento(nextEvent);
            } else {
                console.warn("PlotTab: Nessun evento trovato");
            }
            
            setLoading(false);

            // Sempre ricarica dal server (membership campagna / staff possono cambiare).
            await loadRisorseEditor(activeCampaign);
        } catch (e) { 
            console.error("PlotTab: Errore caricamento plot:", e);
            plotToastError(`Errore nel caricamento dei dati plot: ${e.message || e}`);
            setEventi([]);
            setRisorse(EMPTY_RISORSE);
            setLoading(false);
        }
    }, [onLogout, activeCampaign, loadRisorseEditor]);

    useEffect(() => { loadInitialData(); }, [loadInitialData]);

    const refreshData = useCallback(async () => {
        const data = await getEventi(onLogout);
        const sorted = ordinaPlot(Array.isArray(data) ? data : []);
        setEventi(sorted);
        setSelectedEvento(prev => {
            if (prev) {
                const updated = sorted.find((e) => String(e.id) === String(prev.id));
                if (updated) return updated;
            }
            return plotPredefinito(sorted);
        });
    }, [onLogout]);

    const startEdit = useCallback((tipo, oggetto = {}) => {
        setEditMode(tipo);
        setFormData({ ...oggetto });
    }, []);

    const handleEditTask = useCallback((task) => {
        const sid = task.staffer_details?.id ?? task.staffer;
        startEdit('task', {
            id: task.id,
            ruolo: task.ruolo,
            staffer: sid != null ? String(sid) : '',
            personaggio: task.personaggio_details?.id ?? task.personaggio ?? '',
            mostro_template: task.mostro_details?.id ?? task.mostro_template ?? '',
            compito_offgame: task.compito_offgame || 'REG',
            istruzioni: task.istruzioni || '',
        });
    }, [startEdit]);

    /** PnG dello staffer selezionato (stesso filtro del form task in fase). */
    const taskPngFiltrati = useMemo(() => {
        if (editMode !== 'task' || !formData.staffer) return [];
        const stafferId = parseInt(formData.staffer, 10);
        const stafferObj = risorse.staff?.find((s) => s.id === stafferId);
        const stafferName = stafferObj ? stafferObj.username : '';
        return (
            risorse.png?.filter((p) => {
                let isMio = false;
                if (p.proprietario_id !== undefined) isMio = p.proprietario_id === stafferId;
                else if (typeof p.proprietario === 'object' && p.proprietario !== null)
                    isMio = p.proprietario.id === stafferId;
                else if (typeof p.proprietario === 'string') isMio = p.proprietario === stafferName;
                else isMio = p.proprietario == stafferId;
                const isPnG = p.giocante === false || p.giocante === undefined;
                return isMio && isPnG;
            }) || []
        );
    }, [editMode, formData.staffer, risorse.png, risorse.staff]);

    const handleSaveMain = useCallback(async () => {
        try {
            if (editMode === 'evento') {
                const raw = { ...formData };
                delete raw.giorni;
                delete raw.staff_details;
                delete raw.partecipanti_details;
                ['iscrizione_apertura', 'iscrizione_chiusura'].forEach((k) => {
                    if (raw[k] === '' || raw[k] === undefined) raw[k] = null;
                    else if (raw[k]) raw[k] = localDateTimeToApiIso(raw[k]);
                });
                ['data_inizio', 'data_fine'].forEach((k) => {
                    if (!raw[k]) return;
                    const v = String(raw[k]).trim();
                    raw[k] = /^\d{4}-\d{2}-\d{2}$/.test(v) ? localDateToApiIso(v) : localDateTimeToApiIso(v);
                });
                const cost = parseFloat(String(raw.iscrizione_costo_euro ?? '0').replace(',', '.'));
                raw.iscrizione_costo_euro = Number.isFinite(cost) ? cost : 0;
                const credEvBase = parseFloat(String(raw.crediti_base_inizio_evento ?? '0').replace(',', '.'));
                raw.crediti_base_inizio_evento = Number.isFinite(credEvBase) ? credEvBase : 0;
                const prEv = parseInt(String(raw.prestigio_base_inizio_evento ?? '0'), 10);
                raw.prestigio_base_inizio_evento = Number.isFinite(prEv) ? prEv : 0;
                const pcEv = parseInt(String(raw.pc_guadagnati ?? '1'), 10);
                raw.pc_guadagnati = Number.isFinite(pcEv) && pcEv >= 0 ? pcEv : 1;
                raw.iscrizione_test_attiva = !!raw.iscrizione_test_attiva;
                raw.data_da_definire = !!raw.data_da_definire;
                try {
                    const coords = normalizeCoordinatesForSave(raw.latitudine, raw.longitudine);
                    raw.latitudine = coords.latitudine;
                    raw.longitudine = coords.longitudine;
                } catch (coordErr) {
                    plotToastError(coordErr.message || 'Coordinate non valide.');
                    return;
                }
                raw.iscrizione_opzioni = Array.isArray(raw.iscrizione_opzioni)
                    ? raw.iscrizione_opzioni.map((op, idx) => ({
                          sync_id: op.sync_id || undefined,
                          nome: (op.nome || '').trim(),
                          descrizione: op.descrizione || '',
                          costo_euro: parseFloat(String(op.costo_euro ?? '0').replace(',', '.')) || 0,
                          ordine: Number.isFinite(parseInt(op.ordine, 10)) ? parseInt(op.ordine, 10) : idx,
                          scelta_giocatore: op.scelta_giocatore !== false,
                          obbligatoria: !!op.obbligatoria,
                          posti_limite:
                              op.posti_limite === '' || op.posti_limite === null || op.posti_limite === undefined
                                  ? null
                                  : parseInt(op.posti_limite, 10) || null,
                          attiva: op.attiva !== false,
                      }))
                    : [];
                raw.pasti_in_game_attivi = !!raw.pasti_in_game_attivi;
                raw.pasti_in_game_testo = raw.pasti_in_game_testo || '';
                raw.pasti_in_game_paypal_url = String(raw.pasti_in_game_paypal_url || '').trim();
                raw.pasti_in_game = Array.isArray(raw.pasti_in_game)
                    ? raw.pasti_in_game.map((pasto, idx) => ({
                          sync_id: pasto.sync_id || undefined,
                          nome: (pasto.nome || '').trim(),
                          costo_euro: parseFloat(String(pasto.costo_euro ?? '0').replace(',', '.')) || 0,
                          ordine: Number.isFinite(parseInt(pasto.ordine, 10)) ? parseInt(pasto.ordine, 10) : idx,
                          attiva: pasto.attiva !== false,
                      })).filter((pasto) => pasto.nome)
                    : [];
                if (!raw.id) {
                    raw.staff_assegnato = (risorse.staff || []).map((s) => s.id).filter((id) => id != null);
                }
                if (raw.id) await updateEvento(raw.id, raw, onLogout);
                else await createEvento(raw, onLogout);
            } else if (editMode === 'giorno') {
                const data = { ...formData, evento: selectedEvento.id };
                ['data_ora_inizio', 'data_ora_fine'].forEach((k) => {
                    if (data[k]) data[k] = localDateTimeToApiIso(data[k]);
                });
                if (formData.id) await updateGiorno(formData.id, data, onLogout);
                else await createGiorno(data, onLogout);
            } else if (editMode === 'quest') {
                if (formData.id) await updateQuest(formData.id, formData, onLogout);
                else await createQuest(formData, onLogout);
            } else if (editMode === 'fase') { // <--- NUOVO BLOCCO
                if (formData.id) {
                    await updateFase(formData.id, formData, onLogout);
                }
            } else if (editMode === 'task' && formData.id) {
                const stafferId = parseInt(String(formData.staffer), 10);
                if (!Number.isFinite(stafferId)) {
                    plotToastError('Seleziona un membro dello staff.');
                    return;
                }
                const payload = {
                    staffer: stafferId,
                    ruolo: formData.ruolo,
                    istruzioni: formData.istruzioni || '',
                };
                if (formData.ruolo === 'PNG') {
                    payload.personaggio = formData.personaggio ? parseInt(String(formData.personaggio), 10) : null;
                    payload.mostro_template = null;
                    payload.compito_offgame = null;
                } else if (formData.ruolo === 'MOSTRO') {
                    payload.mostro_template = formData.mostro_template
                        ? parseInt(String(formData.mostro_template), 10)
                        : null;
                    payload.personaggio = null;
                    payload.compito_offgame = null;
                } else {
                    payload.compito_offgame = formData.compito_offgame || 'REG';
                    payload.personaggio = null;
                    payload.mostro_template = null;
                }
                await updateTask(formData.id, payload, onLogout);
            }
            setEditMode(null);
            refreshData();
        } catch (e) { plotToastError("Errore durante il salvataggio."); console.error(e); }
    }, [editMode, formData, selectedEvento, onLogout, refreshData, risorse.staff]);

    const handleDeleteEvento = useCallback(async (id) => { 
        if(window.confirm("Eliminare intero evento?")) { 
            await deleteEvento(id, onLogout); 
            refreshData(); 
        } 
    }, [onLogout, refreshData]);

    const confermaArchivio = useCallback(async () => {
        if (!pendingArchivio || !selectedEvento?.id) return;
        setArchivioBusy(true);
        try {
            if (pendingArchivio === 'archivia') {
                await archiviaEvento(selectedEvento.id, onLogout);
            } else {
                await ripristinaEvento(selectedEvento.id, onLogout);
            }
            setPendingArchivio(null);
            await refreshData();
        } catch (e) {
            plotToastError(e?.message || 'Operazione sull\'archivio non riuscita.');
        } finally {
            setArchivioBusy(false);
        }
    }, [pendingArchivio, selectedEvento, onLogout, refreshData]);
    
    const handleDeleteGiorno = useCallback(async (id) => { 
        if(window.confirm("Eliminare giorno?")) { 
            await deleteGiorno(id, onLogout); 
            refreshData(); 
        } 
    }, [onLogout, refreshData]);

    const questHandlers = useMemo(() => ({
    onAddSub: async (tipo, payload) => {
        try {
            if (tipo === 'fase') await addFaseToQuest(payload, onLogout);
            if (tipo === 'task') await addTaskToFase(payload, onLogout);
            if (tipo === 'vista') {
                // Passa direttamente tipo e a_vista_id
                const vistaPayload = { 
                    tipo: payload.tipo, 
                    a_vista_id: payload.a_vista_id
                };
                await addVistaToQuest(payload.quest, vistaPayload, onLogout);
            }
            refreshData();
        } catch (error) {
            console.error("Errore aggiunta:", error);
            plotToastError("Errore nell'operazione: " + error.message);
        }
    },
    onRemoveSub: async (tipo, id) => {
        if (tipo === 'fase') await removeFaseFromQuest(id, onLogout);
        if (tipo === 'task') await removeTaskFromFase(id, onLogout);
        if (tipo === 'vista') await removeVistaFromQuest(id, onLogout);
        if (tipo === 'quest') { if (window.confirm("Eliminare quest?")) await deleteQuest(id, onLogout); }
        refreshData();
    },
    onStatChange: async (id, field, delta) => {
        // Cerchiamo il task nell'albero dei dati per avere il valore attuale
        const allTasks = selectedEvento.giorni
            .flatMap(g => g.quests)
            .flatMap(q => q.fasi || [])
            .flatMap(f => f.tasks || []);
        
        const task = allTasks.find(t => t.id === id);
        if (!task) return;

        await fetchAuthenticated(`/api/plot/api/tasks/${id}/`, { 
            method: 'PATCH', 
            body: JSON.stringify({ [field]: (task[field] || 0) + delta }) 
        }, onLogout);
        refreshData();
    },
    onScanQr: (id) => setScanningForVista(id),
    onMinigioco: (qrcodeId, label) => openMinigioco(qrcodeId, label),
}), [selectedEvento, onLogout, refreshData, openMinigioco]);

    // Callbacks per EventoSection (spostati fuori dal JSX)
    const handleUpdateEvento = useCallback(async (id, data) => {
        await updateEvento(id, data, onLogout);
        await refreshData();
    }, [onLogout, refreshData]);

    const handleAddGiorno = useCallback(() => startEdit('giorno'), [startEdit]);
    const handleIniziaEvento = useCallback(async ({ riassegnaPremi = null } = {}) => {
        if (!selectedEvento?.id) return null;
        const res = await iniziaEvento(selectedEvento.id, onLogout, { riassegnaPremi });
        await refreshData();
        return res;
    }, [selectedEvento, onLogout, refreshData]);
    const handleTerminaEvento = useCallback(async ({ force = false } = {}) => {
        if (!selectedEvento?.id) return;
        await terminaEvento(selectedEvento.id, onLogout, { force });
        await refreshData();
    }, [selectedEvento, onLogout, refreshData]);
    const handleReportRicompenseEvento = useCallback(async () => {
        if (!selectedEvento?.id) return null;
        return reportRicompenseEvento(selectedEvento.id, onLogout);
    }, [selectedEvento, onLogout]);
    const handleRiassegnaPremiMancanti = useCallback(async () => {
        if (!selectedEvento?.id) return null;
        return riassegnaPremiMancantiEvento(selectedEvento.id, onLogout);
    }, [selectedEvento, onLogout]);
    const handleRiallineaIscrizioni = useCallback(async () => {
        if (!selectedEvento?.id) return;
        const stats = await riallineaIscrizioniEvento(selectedEvento.id, onLogout);
        await refreshData();
        const msg = `Riallineamento: +${stats?.aggiunti ?? 0} iscritti`
            + ` (${stats?.gia_presenti ?? 0} già ok`
            + (stats?.conflitti ? `, ${stats.conflitti} conflitti` : '')
            + ')';
        plotToastError(msg);
        return stats;
    }, [selectedEvento, onLogout, refreshData]);

    const handleRefreshEvento = useCallback(async () => {
        await Promise.all([refreshData(), loadRisorseEditor(activeCampaign)]);
    }, [refreshData, loadRisorseEditor, activeCampaign]);
    
    // Callback per GiornoSection (spostato fuori dal JSX)
    const handleAddQuest = useCallback((gid) => startEdit('quest', { giorno: gid }), [startEdit]);

    // IMPORTANTE: handlePrintEvent deve essere definito PRIMA del return condizionale
    const handlePrintEvent = useCallback(() => {
        if (!selectedEvento || !selectedEvento.giorni) return;

        const printWindow = window.open('', '_blank');
        
        // --- FUNZIONI DI FORMATTAZIONE PER LA STAMPA ---
        const formatFullDate = (iso) => iso ? new Date(iso).toLocaleDateString('it-IT', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }) : 'Data da definire';
        const formatTime = (iso) => iso ? new Date(iso).toLocaleTimeString('it-IT', { hour: '2-digit', minute: '2-digit' }) : '--:--';
        const formatTimeSimple = (timeStr) => timeStr ? timeStr.slice(0, 5) : 'N/D';

        // --- STILI CSS AVANZATI PER STAMPA ---
        const styles = `
            <style>
                @import url('https://fonts.googleapis.com/css2?family=Roboto:wght@300;400;700;900&family=Merriweather:ital,wght@0,300;0,700;1,400&display=swap');
                
                @page { margin: 1.5cm; size: A4; }
                
                body { 
                    font-family: 'Roboto', sans-serif; 
                    color: #1a1a1a; 
                    line-height: 1.5; 
                    font-size: 10pt;
                    -webkit-print-color-adjust: exact; 
                }

                h1 { font-size: 26pt; text-transform: uppercase; border-bottom: 4px solid #000; margin-bottom: 5px; padding-bottom: 10px; font-weight: 900; }
                h2 { font-size: 18pt; margin-top: 0; background: #222; color: #fff; padding: 8px 15px; font-weight: 700; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
                h3 { font-size: 14pt; margin: 20px 0 10px 0; border-bottom: 2px solid #666; padding-bottom: 5px; color: #444; font-weight: 800; display: flex; justify-content: space-between; }
                h4 { font-size: 12pt; margin: 15px 0 5px 0; color: #2563eb; font-weight: 700; text-transform: uppercase; border-left: 4px solid #2563eb; padding-left: 10px; }

                .meta { font-size: 11pt; color: #666; margin-bottom: 20px; font-style: italic; border-bottom: 1px solid #ddd; padding-bottom: 10px; }
                
                /* Box Informativi */
                .box-synopsis { background-color: #f3f4f6; padding: 15px; border-left: 5px solid #000; margin-bottom: 30px; font-family: 'Merriweather', serif; text-align: justify; }
                .box-master { background-color: #e0e7ff; padding: 10px; border: 1px solid #c7d2fe; margin-bottom: 15px; font-size: 9pt; }
                .box-props { background-color: #fff7ed; padding: 10px; border: 1px solid #ffedd5; margin: 10px 0; font-size: 9pt; page-break-inside: avoid; }

                /* Struttura Giorni */
                .day-container { margin-bottom: 40px; page-break-before: always; }
                .day-container:first-of-type { page-break-before: auto; }
                .day-meta { font-size: 12pt; font-weight: bold; margin-bottom: 15px; color: #444; }

                /* Struttura Quest */
                .quest-block { margin-bottom: 30px; }
                .quest-desc { font-family: 'Merriweather', serif; margin-bottom: 15px; }

                /* Task Grid */
                .task-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 10px; }
                .task-card { border: 1px solid #ccc; padding: 8px; font-size: 9pt; background: #fff; page-break-inside: avoid; box-shadow: 2px 2px 0px #eee; }
                .task-header { font-weight: 900; border-bottom: 1px solid #eee; padding-bottom: 4px; margin-bottom: 4px; display: flex; justify-content: space-between; align-items: center; }
                .task-role { font-size: 7pt; color: #fff; padding: 2px 5px; border-radius: 3px; font-weight: bold; text-transform: uppercase; }
                .bg-png { background-color: #4f46e5; }
                .bg-mostro { background-color: #dc2626; }
                .bg-off { background-color: #4b5563; }
                .stats { font-family: monospace; font-weight: bold; margin-top: 5px; font-size: 8pt; color: #666; background: #f9f9f9; padding: 2px; text-align: center; }

                /* Rich Text Reset per stampa */
                .rich-text p { margin-bottom: 8px; margin-top: 0; }
                .rich-text ul, .rich-text ol { padding-left: 20px; margin: 5px 0; }
                .rich-text li { margin-bottom: 2px; }
                strong { font-weight: 900; }
            </style>
        `;

        // --- BODY HTML ---
        let content = `
            <html>
            <head><title>Report Plot: ${selectedEvento.titolo}</title>${styles}</head>
            <body>
                <h1>${selectedEvento.titolo}</h1>
                <div class="meta">
                    <strong>Periodo:</strong> ${formatFullDate(selectedEvento.data_inizio)} - ${formatFullDate(selectedEvento.data_fine)} <br/>
                    <strong>Luogo:</strong> ${selectedEvento.luogo || 'Non specificato'} | 
                    <strong>PC Globali:</strong> ${selectedEvento.pc_guadagnati || 0}
                </div>
                
                ${selectedEvento.sinossi ? `
                    <div class="box-synopsis">
                        <div style="font-weight:bold; text-transform:uppercase; font-size:9pt; color:#666; margin-bottom:5px;">Sinossi Evento</div>
                        <div class="rich-text">${selectedEvento.sinossi}</div>
                    </div>
                ` : ''}
        `;

        // Loop Giorni
        selectedEvento.giorni.forEach((giorno, idx) => {
            content += `
                <div class="day-container">
                    <h2>GIORNO ${idx + 1}: ${giorno.titolo || 'Senza Titolo'}</h2>
                    <div class="day-meta">
                        Data: ${formatFullDate(giorno.data_ora_inizio)} | 
                        Orario: ${formatTime(giorno.data_ora_inizio)} - ${formatTime(giorno.data_ora_fine)}
                    </div>

                    ${giorno.sinossi_breve ? `<p class="rich-text"><strong>Sinossi Breve:</strong> ${giorno.sinossi_breve}</p>` : ''}
                    
                    ${giorno.descrizione_completa ? `
                        <div class="box-master">
                            <strong>Note Master / Descrizione Completa:</strong><br/>
                            <div class="rich-text">${giorno.descrizione_completa}</div>
                        </div>
                    ` : ''}
            `;

            // Loop Quest (Ordinate per orario)
            if (giorno.quests && giorno.quests.length > 0) {
                // Ordina quest per orario
                const questsOrdinate = [...giorno.quests].sort((a, b) => 
                    (a.orario_indicativo || '00:00').localeCompare(b.orario_indicativo || '00:00')
                );

                questsOrdinate.forEach(quest => {
                    content += `
                        <div class="quest-block">
                            <h3>
                                <span>${quest.titolo}</span>
                                <span>${formatTimeSimple(quest.orario_indicativo)}</span>
                            </h3>
                            
                            <div class="quest-desc rich-text">
                                ${quest.descrizione_ampia || quest.descrizione || '<em style="color:#999">Nessuna descrizione disponibile.</em>'}
                            </div>

                            ${quest.props ? `
                                <div class="box-props">
                                    <strong>OGGETTI DI SCENA (PROPS):</strong>
                                    <div class="rich-text">${quest.props}</div>
                                </div>
                            ` : ''}
                    `;

                    // Loop Fasi
                    if (quest.fasi && quest.fasi.length > 0) {
                        const fasiOrdinate = [...quest.fasi].sort((a,b) => a.ordine - b.ordine);
                        
                        fasiOrdinate.forEach(fase => {
                            content += `
                                <div>
                                    <h4>FASE ${fase.ordine}: ${fase.titolo}</h4>
                                    ${fase.descrizione ? `<div class="rich-text" style="font-size:9pt; margin-bottom:5px; padding-left:10px; color:#555;">${fase.descrizione}</div>` : ''}
                            `;

                            // Loop Tasks
                            if (fase.tasks && fase.tasks.length > 0) {
                                content += `<div class="task-grid">`;
                                fase.tasks.forEach(task => {
                                    const nomeTarget = task.personaggio_details?.nome 
                                        || task.mostro_details?.nome 
                                        || (task.compito_offgame === 'REG' ? 'Gestione Regole' : task.compito_offgame === 'AIU' ? 'Aiuto Master' : 'Allestimento');
                                    
                                    let ruoloClass = 'bg-off';
                                    if(task.ruolo === 'PNG') ruoloClass = 'bg-png';
                                    if(task.ruolo === 'MOSTRO') ruoloClass = 'bg-mostro';
                                    
                                    content += `
                                        <div class="task-card">
                                            <div class="task-header">
                                                <span>${nomeTarget}</span>
                                                <span class="task-role ${ruoloClass}">${task.ruolo}</span>
                                            </div>
                                            <div style="margin-bottom:4px; font-size:8pt; color:#666;">
                                                <strong>Staff:</strong> @${task.staffer_details?.username || 'N/D'}
                                                ${task.ruolo === 'PNG' ? `(PnG di ${task.personaggio_details?.proprietario || 'N/D'})` : ''}
                                            </div>
                                            
                                            ${task.istruzioni ? `<div class="rich-text">${task.istruzioni}</div>` : ''}
                                            
                                            ${task.ruolo === 'MOSTRO' ? `
                                                <div class="stats">
                                                    PV: ${task.punti_vita} | SC: ${task.schermo || task.guscio || 0} | ARM: ${task.armatura}
                                                </div>
                                                ${task.mostro_details?.costume ? `<div style="margin-top:4px; font-size:8pt;"><strong>Costume:</strong> ${task.mostro_details.costume}</div>` : ''}
                                            ` : ''}
                                        </div>
                                    `;
                                });
                                content += `</div>`; // close grid
                            } else {
                                content += `<div style="font-style:italic; font-size:9pt; color:#aaa; margin-left:10px;">Nessun incarico assegnato.</div>`;
                            }
                            content += `</div>`; // close fase div
                        });
                    } else {
                        content += `<p style="margin-left:10px;">Nessuna fase operativa definita.</p>`;
                    }
                    content += `</div>`; // close quest-block
                });
            } else {
                content += `<p>Nessuna quest pianificata per questo giorno.</p>`;
            }
            content += `</div>`; // close day-container
        });

        content += `
            <script>
                window.onload = function() { window.print(); }
            </script>
            </body></html>
        `;

        printWindow.document.write(content);
        printWindow.document.close();
    }, [selectedEvento]);

    const eventiAttivi = useMemo(
        () => eventi.filter((ev) => !plotArchiviato(ev)),
        [eventi],
    );
    const eventiArchiviati = useMemo(
        () => eventi.filter((ev) => plotArchiviato(ev)),
        [eventi],
    );
    const solaLettura = plotArchiviato(selectedEvento);
    const etichettaStatoPlot = (ev) => {
        if (plotArchiviato(ev)) return 'Archivio';
        if (ev?.started_at && !ev?.ended_at) return 'In corso';
        if (plotConcluso(ev)) return 'Concluso';
        return 'Aperto';
    };

    // Check di loading DOPO tutti gli hook
    if (loading) {
        return (
            <StaffToolShell fill>
                <UiLoadingState label="Caricamento plot…" className="h-full" />
            </StaffToolShell>
        );
    }

    return (
        <StaffToolShell fill className="pb-20 overflow-hidden">
            <StaffToolHeader
                title="Gestione plot"
                description="Eventi, giorni, quest e associazioni QR"
                sticky
                actions={(
                    <button
                        type="button"
                        onClick={handlePrintEvent}
                        className="p-2 bg-indigo-600 hover:bg-indigo-500 text-white rounded-lg transition-colors shadow-lg shadow-indigo-900/20 flex items-center gap-2"
                        title="Stampa Report Completo"
                    >
                        <Printer size={20} aria-hidden="true" />
                        <span className="hidden md:inline font-bold text-xs uppercase">Stampa Report</span>
                    </button>
                )}
            >
                <div className="mt-3 flex gap-2">
                <select 
                    className="flex-1 min-w-0 bg-gray-900 p-3 rounded-xl border border-gray-800 font-black text-indigo-400 outline-none cursor-pointer transition-all hover:border-indigo-500"
                    value={selectedEvento ? String(selectedEvento.id) : ''} 
                    onChange={(e) => {
                        const found = eventi.find((ev) => String(ev.id) === e.target.value);
                        if (found) setSelectedEvento(found);
                    }}
                    disabled={eventi.length === 0}
                    aria-label="Seleziona evento"
                >
                    {eventi.length === 0 ? (
                        <option value="">Nessun evento disponibile</option>
                    ) : (
                        <>
                            <optgroup label="Plot aperti">
                                {eventiAttivi.length === 0 ? (
                                    <option value="" disabled>Nessun plot attivo</option>
                                ) : eventiAttivi.map((ev) => (
                                    <option key={ev.id} value={String(ev.id)}>
                                        {(ev.titolo || 'Senza titolo').toUpperCase()} · {etichettaStatoPlot(ev)}
                                    </option>
                                ))}
                            </optgroup>
                            <optgroup label="Archivio (sola consultazione)">
                                {eventiArchiviati.length === 0 ? (
                                    <option value="" disabled>Nessun plot archiviato</option>
                                ) : eventiArchiviati.map((ev) => (
                                    <option key={ev.id} value={String(ev.id)}>
                                        {(ev.titolo || 'Senza titolo').toUpperCase()} · Archivio
                                    </option>
                                ))}
                            </optgroup>
                        </>
                    )}
                </select>
                {canManagePlot && (
                    <button
                        type="button"
                        onClick={() =>
                            startEdit('evento', {
                                pc_guadagnati: 1,
                                crediti_base_inizio_evento: 0,
                                prestigio_base_inizio_evento: 0,
                                iscrizione_costo_euro: 0,
                                iscrizione_test_attiva: false,
                                data_da_definire: false,
                                iscrizione_opzioni: [],
                                pasti_in_game_attivi: false,
                                pasti_in_game_testo: '',
                                pasti_in_game_paypal_url: '',
                                pasti_in_game: [],
                            })
                        }
                        className="p-3 bg-indigo-600 rounded-xl hover:bg-indigo-500 transition-colors shadow-lg"
                        aria-label="Nuovo evento"
                    >
                        <Plus size={24} aria-hidden="true" />
                    </button>
                )}
                </div>
            </StaffToolHeader>

            <StaffToolBody className="!p-0 flex flex-col min-h-0">
            <div className="flex flex-col flex-1 min-h-0 text-white overflow-hidden">

            {editMode && (
                <div className="fixed inset-0 z-[100] bg-black/90 flex items-center justify-center p-4 backdrop-blur-sm">
                    <div className="bg-gray-800 rounded-2xl w-full max-w-3xl border-t-4 border-indigo-500 shadow-2xl max-h-[90vh] flex flex-col overflow-hidden">
                        <div className="shrink-0 flex justify-between items-center px-6 pt-5 pb-4 border-b border-gray-700/80 bg-gray-800">
                            <h3 className="text-xl font-black uppercase text-indigo-400 italic tracking-widest">Editor {editMode}</h3>
                            <button type="button" onClick={() => setEditMode(null)} className="p-2 hover:bg-gray-700 rounded-full transition-colors" aria-label="Chiudi"><X/></button>
                        </div>
                        <div className="flex-1 overflow-y-auto min-h-0 px-6 py-4 custom-scrollbar">
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                            {editMode === 'evento' && (
                                <>
                                    <div className="md:col-span-2">
                                        <label className="text-[10px] font-bold text-gray-500 uppercase px-1">Titolo</label>
                                        <input className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700 focus:border-indigo-500 outline-none" value={formData.titolo || ''} onChange={e => setFormData({...formData, titolo: e.target.value})} />
                                    </div>
                                    <div><label className="text-[10px] font-bold text-gray-500 uppercase px-1">Inizio</label><ItalianDateInput className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700" value={formData.data_inizio || ''} onChange={(v) => setFormData({ ...formData, data_inizio: v })} /></div>
                                    <div><label className="text-[10px] font-bold text-gray-500 uppercase px-1">Fine</label><ItalianDateInput className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700" value={formData.data_fine || ''} onChange={(v) => setFormData({ ...formData, data_fine: v })} /></div>
                                    <label className="md:col-span-2 flex items-start gap-3 min-h-11 cursor-pointer text-sm text-gray-300">
                                        <input
                                            type="checkbox"
                                            className="mt-1 rounded border-gray-600 shrink-0"
                                            checked={!!formData.data_da_definire}
                                            onChange={(e) =>
                                                setFormData({ ...formData, data_da_definire: e.target.checked })
                                            }
                                        />
                                        <span className="min-w-0">
                                            <span className="font-bold text-gray-200">Data da definire</span>
                                            <span className="block text-[11px] text-gray-500 leading-snug">
                                                Le date restano salvate per lo staff. Sul sito e nel calendario pubblico
                                                compare solo «Data da definire», senza le date provvisorie.
                                            </span>
                                        </span>
                                    </label>
                                    <div><label className="text-[10px] font-bold text-gray-500 uppercase px-1">Luogo</label><input className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700" value={formData.luogo || ''} onChange={e => setFormData({...formData, luogo: e.target.value})} /></div>
                                    <div>
                                        <label className="text-[10px] font-bold text-gray-500 uppercase px-1">PC premio presenza</label>
                                        <input
                                            type="number"
                                            min={0}
                                            className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700"
                                            value={formData.pc_guadagnati === undefined || formData.pc_guadagnati === null ? '' : formData.pc_guadagnati}
                                            onChange={(e) => setFormData({ ...formData, pc_guadagnati: e.target.value })}
                                        />
                                        <p className="text-[10px] text-gray-500 mt-1">Accreditati una sola volta per PG iscritto al primo login durante i giorni d&apos;evento (default 1).</p>
                                    </div>
                                    <div>
                                        <label className="text-[10px] font-bold text-gray-500 uppercase px-1">Crediti base inizio evento</label>
                                        <input
                                            type="number"
                                            min={0}
                                            step="0.01"
                                            className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700"
                                            value={
                                                formData.crediti_base_inizio_evento === undefined || formData.crediti_base_inizio_evento === null
                                                    ? ''
                                                    : formData.crediti_base_inizio_evento
                                            }
                                            onChange={(e) => setFormData({ ...formData, crediti_base_inizio_evento: e.target.value })}
                                        />
                                        <p className="text-[10px] text-gray-500 mt-1">Quota fissa assegnata all&apos;avvio; ai singoli PG si sommano bonus carriera/carica.</p>
                                    </div>
                                    <div>
                                        <label className="text-[10px] font-bold text-gray-500 uppercase px-1">Prestigio base inizio evento</label>
                                        <input
                                            type="number"
                                            step="1"
                                            className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700"
                                            value={
                                                formData.prestigio_base_inizio_evento === undefined || formData.prestigio_base_inizio_evento === null
                                                    ? ''
                                                    : formData.prestigio_base_inizio_evento
                                            }
                                            onChange={(e) => setFormData({ ...formData, prestigio_base_inizio_evento: e.target.value })}
                                        />
                                        <p className="text-[10px] text-gray-500 mt-1">Può essere negativo (malus Prestigio a tutti gli iscritti all&apos;avvio).</p>
                                    </div>
                                    <div className="md:col-span-2">
                                        <RichTextEditor label="Sinossi" value={formData.sinossi} onChange={val => setFormData({...formData, sinossi: val})} stickyToolbar editorHeightClass="min-h-[160px] max-h-[min(340px,42vh)]" />
                                    </div>
                                    <div className="md:col-span-2 rounded-lg border border-amber-800/50 bg-amber-950/20 p-4 space-y-4">
                                        <p className="text-[10px] font-black uppercase text-amber-300 tracking-widest">
                                            Informazioni logistiche (pubblico)
                                        </p>
                                        <p className="text-[11px] text-gray-400 leading-relaxed">
                                            Visibili ai giocatori dalla homepage: link «per maggiori informazioni» e pagina dedicata.
                                        </p>
                                        <RichTextEditor
                                            label="Indicazioni logistiche"
                                            value={formData.logistiche_pubbliche || ''}
                                            onChange={(val) => setFormData({ ...formData, logistiche_pubbliche: val })}
                                            stickyToolbar
                                            editorHeightClass="min-h-[160px] max-h-[min(340px,42vh)]"
                                        />
                                        <EventoCoordinatePicker
                                            latitudine={formData.latitudine}
                                            longitudine={formData.longitudine}
                                            luogo={formData.luogo}
                                            onLogout={onLogout}
                                            onChange={({ latitudine, longitudine }) =>
                                                setFormData((prev) => ({ ...prev, latitudine, longitudine }))
                                            }
                                        />
                                    </div>
                                    <div className="md:col-span-2 rounded-lg border border-indigo-800/60 bg-indigo-950/30 p-4 space-y-3">
                                        <p className="text-[10px] font-black uppercase text-indigo-300 tracking-widest">
                                            Iscrizione giocatori (PayPal)
                                        </p>
                                        <p className="text-[11px] text-gray-400 leading-snug">
                                            Imposta apertura e chiusura <span className="text-indigo-200">e</span> un costo maggiore di zero per
                                            attivare il pulsante sulla start page. Lascia le date vuote per disattivare.
                                        </p>
                                        <div>
                                            <label className="text-[10px] font-bold text-gray-500 uppercase px-1">
                                                Iscrizione — apertura
                                            </label>
                                            <ItalianDateTimeInput
                                                className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700"
                                                value={formData.iscrizione_apertura || ''}
                                                onChange={(v) =>
                                                    setFormData({ ...formData, iscrizione_apertura: v || null })
                                                }
                                            />
                                        </div>
                                        <div>
                                            <label className="text-[10px] font-bold text-gray-500 uppercase px-1">
                                                Iscrizione — chiusura
                                            </label>
                                            <ItalianDateTimeInput
                                                className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700"
                                                value={formData.iscrizione_chiusura || ''}
                                                onChange={(v) =>
                                                    setFormData({ ...formData, iscrizione_chiusura: v || null })
                                                }
                                            />
                                        </div>
                                        <div>
                                            <label className="text-[10px] font-bold text-gray-500 uppercase px-1">
                                                Costo iscrizione (EUR)
                                            </label>
                                            <input
                                                type="number"
                                                min={0}
                                                step="0.01"
                                                className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700"
                                                value={
                                                    formData.iscrizione_costo_euro === undefined ||
                                                    formData.iscrizione_costo_euro === null
                                                        ? ''
                                                        : formData.iscrizione_costo_euro
                                                }
                                                onChange={(e) =>
                                                    setFormData({ ...formData, iscrizione_costo_euro: e.target.value })
                                                }
                                            />
                                        </div>
                                        <label className="flex items-center gap-2 cursor-pointer text-sm text-gray-300">
                                            <input
                                                type="checkbox"
                                                className="rounded border-gray-600"
                                                checked={!!formData.iscrizione_test_attiva}
                                                onChange={(e) =>
                                                    setFormData({ ...formData, iscrizione_test_attiva: e.target.checked })
                                                }
                                            />
                                            <span>
                                                Test iscrizione (solo Master / Head Master campagna principale; pagamento in
                                                sandbox)
                                            </span>
                                        </label>
                                        <div className="pt-2 border-t border-indigo-800/50 space-y-2">
                                            <p className="text-[10px] font-black uppercase text-indigo-300 tracking-widest">
                                                Opzioni accessorie
                                            </p>
                                            <p className="text-[11px] text-gray-400">
                                                Costi aggiuntivi (pasto, pernottamento…). Senza «scelta giocatore» = inclusi
                                                automaticamente. «Obbligatoria» = il giocatore deve selezionarla. Posti vuoto =
                                                illimitati.
                                            </p>
                                            {(formData.iscrizione_opzioni || []).map((op, idx) => (
                                                <div
                                                    key={op.sync_id || `new-${idx}`}
                                                    className="rounded-lg border border-gray-700 bg-gray-900/80 p-3 space-y-2"
                                                >
                                                    <div className="flex gap-2">
                                                        <input
                                                            className="flex-1 bg-gray-800 p-2 rounded border border-gray-600 text-sm"
                                                            placeholder="Nome opzione"
                                                            value={op.nome || ''}
                                                            onChange={(e) => {
                                                                const list = [...(formData.iscrizione_opzioni || [])];
                                                                list[idx] = { ...list[idx], nome: e.target.value };
                                                                setFormData({ ...formData, iscrizione_opzioni: list });
                                                            }}
                                                        />
                                                        <input
                                                            type="number"
                                                            min={0}
                                                            step="0.01"
                                                            className="w-24 bg-gray-800 p-2 rounded border border-gray-600 text-sm"
                                                            placeholder="€"
                                                            value={op.costo_euro ?? ''}
                                                            onChange={(e) => {
                                                                const list = [...(formData.iscrizione_opzioni || [])];
                                                                list[idx] = { ...list[idx], costo_euro: e.target.value };
                                                                setFormData({ ...formData, iscrizione_opzioni: list });
                                                            }}
                                                        />
                                                        <button
                                                            type="button"
                                                            className="px-2 text-red-400 hover:text-red-200"
                                                            onClick={() => {
                                                                const list = (formData.iscrizione_opzioni || []).filter(
                                                                    (_, i) => i !== idx
                                                                );
                                                                setFormData({ ...formData, iscrizione_opzioni: list });
                                                            }}
                                                            aria-label="Rimuovi opzione"
                                                        >
                                                            <X size={18} />
                                                        </button>
                                                    </div>
                                                    <div className="flex flex-wrap gap-3 text-xs text-gray-300">
                                                        <label className="flex items-center gap-1">
                                                            <input
                                                                type="checkbox"
                                                                checked={op.scelta_giocatore !== false}
                                                                onChange={(e) => {
                                                                    const list = [...(formData.iscrizione_opzioni || [])];
                                                                    list[idx] = {
                                                                        ...list[idx],
                                                                        scelta_giocatore: e.target.checked,
                                                                    };
                                                                    setFormData({ ...formData, iscrizione_opzioni: list });
                                                                }}
                                                            />
                                                            Scelta giocatore
                                                        </label>
                                                        <label className="flex items-center gap-1">
                                                            <input
                                                                type="checkbox"
                                                                checked={!!op.obbligatoria}
                                                                disabled={op.scelta_giocatore === false}
                                                                onChange={(e) => {
                                                                    const list = [...(formData.iscrizione_opzioni || [])];
                                                                    list[idx] = { ...list[idx], obbligatoria: e.target.checked };
                                                                    setFormData({ ...formData, iscrizione_opzioni: list });
                                                                }}
                                                            />
                                                            Obbligatoria
                                                        </label>
                                                        <label className="flex items-center gap-1">
                                                            Posti
                                                            <input
                                                                type="number"
                                                                min={1}
                                                                className="w-16 bg-gray-800 p-1 rounded border border-gray-600"
                                                                value={op.posti_limite ?? ''}
                                                                onChange={(e) => {
                                                                    const list = [...(formData.iscrizione_opzioni || [])];
                                                                    list[idx] = {
                                                                        ...list[idx],
                                                                        posti_limite: e.target.value,
                                                                    };
                                                                    setFormData({ ...formData, iscrizione_opzioni: list });
                                                                }}
                                                            />
                                                        </label>
                                                    </div>
                                                </div>
                                            ))}
                                            <button
                                                type="button"
                                                className="text-xs font-bold text-indigo-300 hover:text-indigo-100"
                                                onClick={() =>
                                                    setFormData({
                                                        ...formData,
                                                        iscrizione_opzioni: [
                                                            ...(formData.iscrizione_opzioni || []),
                                                            {
                                                                sync_id: crypto.randomUUID(),
                                                                nome: '',
                                                                costo_euro: 0,
                                                                scelta_giocatore: true,
                                                                obbligatoria: false,
                                                                attiva: true,
                                                            },
                                                        ],
                                                    })
                                                }
                                            >
                                                + Aggiungi opzione
                                            </button>
                                        </div>
                                    </div>
                                    <div className="md:col-span-2 rounded-xl border border-amber-800/50 bg-amber-950/20 p-4 space-y-3 min-w-0">
                                        <p className="text-[10px] font-black uppercase text-amber-300 tracking-widest">
                                            Pasti in game
                                        </p>
                                        <p className="text-[11px] text-gray-400 leading-snug break-words">
                                            I giocatori già iscritti, finché il giorno di fine evento non è passato, vedono
                                            questa sezione sulla pagina iniziale insieme al disclaimer legale fisso.
                                            La quota è la somma dei pasti scelti. Il link è la raccolta PayPal creata da chi
                                            organizza i pasti. Togliere un pasto già scelto
                                            lo disattiva: resta nello storico adesioni e non è più selezionabile.
                                        </p>
                                        <label className="flex items-start gap-3 min-h-11 cursor-pointer text-sm text-gray-200">
                                            <input
                                                type="checkbox"
                                                className="mt-1 rounded border-gray-600"
                                                checked={!!formData.pasti_in_game_attivi}
                                                onChange={(e) =>
                                                    setFormData({ ...formData, pasti_in_game_attivi: e.target.checked })
                                                }
                                            />
                                            <span>Mostra la sezione ai giocatori iscritti</span>
                                        </label>
                                        <label className="block space-y-1">
                                            <span className="text-[10px] font-bold text-gray-400 uppercase">
                                                Link raccolta fondi PayPal
                                            </span>
                                            <input
                                                type="url"
                                                inputMode="url"
                                                autoComplete="off"
                                                placeholder="https://paypal.me/nome oppure link del Pool"
                                                className="w-full min-h-11 bg-gray-900 p-3 rounded-lg border border-gray-700 text-sm"
                                                value={formData.pasti_in_game_paypal_url || ''}
                                                onChange={(e) =>
                                                    setFormData({ ...formData, pasti_in_game_paypal_url: e.target.value })
                                                }
                                            />
                                            <span className="block text-[11px] text-gray-500 leading-snug">
                                                Lo crea su PayPal il giocatore che cucina (Pool o PayPal.Me) e tu incolli il link.
                                                Con PayPal.Me l’importo dei pasti selezionati viene messo nell’indirizzo.
                                            </span>
                                        </label>
                                        <RichTextEditor
                                            label="Istruzioni pasti"
                                            value={formData.pasti_in_game_testo || ''}
                                            onChange={(val) => setFormData({ ...formData, pasti_in_game_testo: val })}
                                            stickyToolbar
                                            editorHeightClass="min-h-[140px] max-h-[min(280px,40vh)]"
                                        />
                                        {(formData.pasti_in_game || []).map((pasto, idx) => (
                                            <div
                                                key={pasto.sync_id || `pasto-${idx}`}
                                                className="flex flex-col gap-2 sm:flex-row sm:items-center"
                                            >
                                                <input
                                                    className="min-h-11 w-full min-w-0 flex-1 bg-gray-900 p-2 rounded border border-gray-600 text-sm"
                                                    placeholder="Nome pasto"
                                                    value={pasto.nome || ''}
                                                    onChange={(e) => {
                                                        const list = [...(formData.pasti_in_game || [])];
                                                        list[idx] = { ...list[idx], nome: e.target.value };
                                                        setFormData({ ...formData, pasti_in_game: list });
                                                    }}
                                                />
                                                <label className="flex items-center gap-2 text-xs text-gray-400 shrink-0">
                                                    €
                                                    <input
                                                        type="number"
                                                        min={0}
                                                        step="0.01"
                                                        inputMode="decimal"
                                                        className="min-h-11 w-full sm:w-28 bg-gray-900 p-2 rounded border border-gray-600 text-sm text-white"
                                                        placeholder="0.00"
                                                        aria-label={`Costo ${pasto.nome || 'pasto'}`}
                                                        value={pasto.costo_euro ?? ''}
                                                        onChange={(e) => {
                                                            const list = [...(formData.pasti_in_game || [])];
                                                            list[idx] = { ...list[idx], costo_euro: e.target.value };
                                                            setFormData({ ...formData, pasti_in_game: list });
                                                        }}
                                                    />
                                                </label>
                                                <button
                                                    type="button"
                                                    className="min-h-11 min-w-11 px-3 text-red-300 hover:text-red-100"
                                                    aria-label="Rimuovi pasto"
                                                    onClick={() => {
                                                        const list = (formData.pasti_in_game || []).filter((_, i) => i !== idx);
                                                        setFormData({ ...formData, pasti_in_game: list });
                                                    }}
                                                >
                                                    <X size={18} />
                                                </button>
                                            </div>
                                        ))}
                                        <button
                                            type="button"
                                            className="min-h-11 text-xs font-bold text-amber-200 hover:text-amber-50"
                                            onClick={() =>
                                                setFormData({
                                                    ...formData,
                                                    pasti_in_game_attivi: formData.pasti_in_game_attivi || (formData.pasti_in_game || []).length === 0,
                                                    pasti_in_game: [
                                                        ...(formData.pasti_in_game || []),
                                                        {
                                                            sync_id: crypto.randomUUID(),
                                                            nome: '',
                                                            costo_euro: 0,
                                                            ordine: (formData.pasti_in_game || []).length,
                                                            attiva: true,
                                                        },
                                                    ],
                                                })
                                            }
                                        >
                                            + Aggiungi pasto
                                        </button>
                                    </div>
                                </>
                            )}
                            {editMode === 'giorno' && (
                                <>
                                    <div className="md:col-span-2">
                                        <label className="text-[10px] font-bold text-gray-500 uppercase px-1">Titolo Giorno</label>
                                        <input className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700 focus:border-indigo-500 outline-none" value={formData.titolo || ''} onChange={e => setFormData({...formData, titolo: e.target.value})} />
                                    </div>
                                    <div className="md:col-span-2">
                                        <RichTextEditor label="Sinossi Breve (Sottotitolo)" value={formData.sinossi_breve} onChange={val => setFormData({...formData, sinossi_breve: val})} stickyToolbar editorHeightClass="min-h-[160px] max-h-[min(340px,42vh)]" />
                                    </div>
                                    <div>
                                        <label className="text-[10px] font-bold text-gray-500 uppercase px-1">Inizio (Data/Ora)</label>
                                        <ItalianDateTimeInput className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700" value={formData.data_ora_inizio || ''} onChange={(v) => setFormData({ ...formData, data_ora_inizio: v })} />
                                    </div>
                                    <div>
                                        <label className="text-[10px] font-bold text-gray-500 uppercase px-1">Fine (Data/Ora)</label>
                                        <ItalianDateTimeInput className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700" value={formData.data_ora_fine || ''} onChange={(v) => setFormData({ ...formData, data_ora_fine: v })} />
                                    </div>
                                    <div className="md:col-span-2">
                                        <RichTextEditor label="Descrizione Plot Completa (Info Master)" value={formData.descrizione_completa} onChange={val => setFormData({...formData, descrizione_completa: val})} stickyToolbar editorHeightClass="min-h-[160px] max-h-[min(340px,42vh)]" />
                                    </div>
                                </>
                            )}
                            {editMode === 'quest' && (
                                <>
                                    <div className="md:col-span-2"><label className="text-[10px] font-bold text-gray-500 uppercase px-1">Titolo Quest</label><input className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700" value={formData.titolo || ''} onChange={e => setFormData({...formData, titolo: e.target.value})} /></div>
                                    <div><label className="text-[10px] font-bold text-gray-500 uppercase px-1">Orario</label><ItalianTimeInput className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700" value={formData.orario_indicativo || ''} onChange={(v) => setFormData({ ...formData, orario_indicativo: v })} /></div>
                                    <div className="md:col-span-2">
                                        <RichTextEditor label="Descrizione Ampia" value={formData.descrizione_ampia} onChange={val => setFormData({...formData, descrizione_ampia: val})} stickyToolbar editorHeightClass="min-h-[160px] max-h-[min(340px,42vh)]" />
                                    </div>
                                    <div className="md:col-span-2">
                                        <RichTextEditor label="Props (Materiale di scena)" value={formData.props} onChange={val => setFormData({...formData, props: val})} stickyToolbar editorHeightClass="min-h-[160px] max-h-[min(340px,42vh)]" />
                                    </div>
                                </>
                            )}
                            {editMode === 'fase' && (
                                <>
                                    <div className="md:col-span-2">
                                        <label className="text-[10px] font-bold text-gray-500 uppercase px-1">Titolo Fase</label>
                                        <input className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700" 
                                            value={formData.titolo || ''} 
                                            onChange={e => setFormData({...formData, titolo: e.target.value})} />
                                    </div>
                                    <div>
                                        <label className="text-[10px] font-bold text-gray-500 uppercase px-1">Ordine</label>
                                        <input type="number" className="w-full bg-gray-900 p-3 rounded-lg border border-gray-700" 
                                            value={formData.ordine || 0} 
                                            onChange={e => setFormData({...formData, ordine: parseInt(e.target.value)})} />
                                    </div>
                                    <div className="md:col-span-2">
                                        <RichTextEditor label="Descrizione (Opzionale)" value={formData.descrizione || ''} onChange={val => setFormData({...formData, descrizione: val})} stickyToolbar editorHeightClass="min-h-[160px] max-h-[min(340px,42vh)]" />
                                    </div>
                                </>
                            )}
                            {editMode === 'task' && (
                                <>
                                    <div className="md:col-span-2 grid grid-cols-1 sm:grid-cols-2 gap-4">
                                        <div className="space-y-1">
                                            <label className="text-[10px] font-bold text-gray-500 uppercase px-1">Membro Staff</label>
                                            <select
                                                className="w-full bg-gray-900 p-3 rounded-lg text-sm text-white border border-gray-700 focus:border-indigo-500 outline-none"
                                                value={formData.staffer}
                                                onChange={(e) =>
                                                    setFormData({ ...formData, staffer: e.target.value, personaggio: '' })
                                                }
                                            >
                                                <option value="">Seleziona Staffer...</option>
                                                {risorse.staff?.map((s) => (
                                                    <option key={s.id} value={s.id}>
                                                        {s.username}
                                                    </option>
                                                ))}
                                            </select>
                                        </div>
                                        <div className="space-y-1">
                                            <label className="text-[10px] font-bold text-gray-500 uppercase px-1">Ruolo / Tipo</label>
                                            <select
                                                className="w-full bg-gray-900 p-3 rounded-lg text-sm text-indigo-400 border border-gray-700 font-black outline-none"
                                                value={formData.ruolo}
                                                onChange={(e) => setFormData({ ...formData, ruolo: e.target.value })}
                                            >
                                                <option value="PNG">RUOLO: PnG</option>
                                                <option value="MOSTRO">RUOLO: Mostro</option>
                                                <option value="OFF">RUOLO: Off-Game</option>
                                            </select>
                                        </div>
                                    </div>
                                    {formData.ruolo === 'PNG' && (
                                        <div className="md:col-span-2 space-y-1">
                                            <label className="text-[10px] font-bold text-gray-500 uppercase px-1">Personaggio PnG</label>
                                            <select
                                                className="w-full bg-gray-900 p-3 rounded-lg text-sm border border-gray-700 outline-none"
                                                value={formData.personaggio}
                                                onChange={(e) => setFormData({ ...formData, personaggio: e.target.value })}
                                                disabled={!formData.staffer}
                                            >
                                                <option value="">
                                                    {formData.staffer ? 'Seleziona PnG dello Staffer...' : 'Prima seleziona uno staffer'}
                                                </option>
                                                {taskPngFiltrati.map((p) => (
                                                    <option key={p.id} value={p.id}>
                                                        {p.nome}
                                                    </option>
                                                ))}
                                            </select>
                                        </div>
                                    )}
                                    {formData.ruolo === 'MOSTRO' && (
                                        <div className="md:col-span-2 space-y-1">
                                            <label className="text-[10px] font-bold text-gray-500 uppercase px-1">Template Mostro</label>
                                            <select
                                                className="w-full bg-gray-900 p-3 rounded-lg text-sm border border-gray-700 outline-none"
                                                value={formData.mostro_template}
                                                onChange={(e) =>
                                                    setFormData({ ...formData, mostro_template: e.target.value })
                                                }
                                            >
                                                <option value="">Seleziona Template Mostro...</option>
                                                {risorse.templates?.map((t) => (
                                                    <option key={t.id} value={t.id}>
                                                        {t.nome}
                                                    </option>
                                                ))}
                                            </select>
                                        </div>
                                    )}
                                    {formData.ruolo === 'OFF' && (
                                        <div className="md:col-span-2 flex gap-2 justify-center bg-gray-900 p-1 rounded-lg border border-gray-700">
                                            {[
                                                ['REG', 'Regole'],
                                                ['AIU', 'Aiuto'],
                                                ['ALL', 'Allestimento'],
                                            ].map(([v, l]) => (
                                                <label
                                                    key={v}
                                                    className={`flex-1 text-center py-2 rounded-md cursor-pointer text-[10px] font-bold transition-all ${
                                                        formData.compito_offgame === v
                                                            ? 'bg-indigo-600 text-white shadow-lg'
                                                            : 'hover:bg-gray-800 text-gray-500'
                                                    }`}
                                                >
                                                    <input
                                                        type="radio"
                                                        className="hidden"
                                                        value={v}
                                                        checked={formData.compito_offgame === v}
                                                        onChange={() =>
                                                            setFormData({ ...formData, compito_offgame: v })
                                                        }
                                                    />{' '}
                                                    {l}
                                                </label>
                                            ))}
                                        </div>
                                    )}
                                    <div className="md:col-span-2 space-y-1">
                                        <label className="text-[10px] font-bold text-gray-500 uppercase px-1">Istruzioni Operative</label>
                                        <div className="min-h-[200px] max-h-[min(440px,48vh)] border border-gray-700 rounded-lg overflow-hidden bg-gray-900">
                                            <RichTextEditor
                                                value={formData.istruzioni}
                                                onChange={(val) => setFormData({ ...formData, istruzioni: val })}
                                                placeholder="Dettagli tecnici e regole..."
                                                stickyToolbar
                                                editorHeightClass="min-h-[160px] max-h-[min(340px,42vh)]"
                                            />
                                        </div>
                                    </div>
                                </>
                            )}
                        </div>
                        </div>
                        <div className="shrink-0 px-6 py-4 border-t border-gray-700 bg-gray-800">
                            <button type="button" onClick={handleSaveMain} className="w-full bg-indigo-600 py-4 rounded-xl font-black uppercase tracking-widest hover:bg-indigo-500 transition-all flex items-center justify-center gap-2">
                                <Save size={20}/> Salva {editMode}
                            </button>
                        </div>
                    </div>
                </div>
            )}

            <div className="flex-1 overflow-y-auto custom-scrollbar">
                {eventi.length > 0 && (
                    <div className="px-4 pt-4 pb-3 border-b border-gray-800 bg-gray-950/50 space-y-4">
                        <div>
                            <div className="text-[10px] font-black uppercase text-gray-500 tracking-widest mb-3 flex items-center gap-2">
                                <Calendar size={14} className="text-indigo-400 shrink-0" aria-hidden />
                                Plot aperti
                            </div>
                            {eventiAttivi.length === 0 ? (
                                <p className="text-xs text-gray-500">Nessun plot attivo.</p>
                            ) : (
                                <div className="flex gap-2 overflow-x-auto pb-1">
                                    {eventiAttivi.map((ev) => (
                                        <button
                                            key={ev.id}
                                            type="button"
                                            onClick={() => setSelectedEvento(ev)}
                                            className={`shrink-0 text-left min-h-11 min-w-[200px] max-w-[300px] rounded-xl border px-4 py-3 transition-all ${
                                                String(selectedEvento?.id) === String(ev.id)
                                                    ? 'border-indigo-500 bg-indigo-950/50 shadow-lg shadow-indigo-900/25'
                                                    : 'border-gray-800 bg-gray-900/90 hover:border-gray-600'
                                            }`}
                                        >
                                            <div className="font-black text-sm text-white uppercase tracking-tight line-clamp-2 break-words">
                                                {ev.titolo || 'Senza titolo'}
                                            </div>
                                            <div className="text-[10px] text-gray-500 mt-1.5 flex items-center gap-1 flex-wrap">
                                                <Calendar size={10} className="shrink-0 opacity-70" aria-hidden />
                                                {ev.data_inizio
                                                    ? new Date(ev.data_inizio).toLocaleDateString('it-IT')
                                                    : '—'}
                                                {ev.data_da_definire ? ' · data da definire' : ''}
                                                <span className="text-indigo-300">· {etichettaStatoPlot(ev)}</span>
                                            </div>
                                        </button>
                                    ))}
                                </div>
                            )}
                        </div>
                        <div>
                            <div className="text-[10px] font-black uppercase text-amber-200/80 tracking-widest mb-3 flex items-center gap-2">
                                <Archive size={14} className="shrink-0" aria-hidden />
                                Plot archiviati
                                <span className="text-gray-500 font-bold normal-case tracking-normal">sola consultazione</span>
                            </div>
                            {eventiArchiviati.length === 0 ? (
                                <p className="text-xs text-gray-500">Nessun plot archiviato.</p>
                            ) : (
                                <div className="flex gap-2 overflow-x-auto pb-1">
                                    {eventiArchiviati.map((ev) => (
                                        <button
                                            key={ev.id}
                                            type="button"
                                            onClick={() => setSelectedEvento(ev)}
                                            className={`shrink-0 text-left min-h-11 min-w-[200px] max-w-[300px] rounded-xl border px-4 py-3 transition-all ${
                                                String(selectedEvento?.id) === String(ev.id)
                                                    ? 'border-amber-500 bg-amber-950/40 shadow-lg shadow-amber-900/20'
                                                    : 'border-gray-800 bg-gray-900/70 hover:border-amber-800'
                                            }`}
                                        >
                                            <div className="font-black text-sm text-amber-50 uppercase tracking-tight line-clamp-2 break-words">
                                                {ev.titolo || 'Senza titolo'}
                                            </div>
                                            <div className="text-[10px] text-gray-500 mt-1.5 flex items-center gap-1 flex-wrap">
                                                <Archive size={10} className="shrink-0 opacity-70" aria-hidden />
                                                {ev.archiviato_at
                                                    ? new Date(ev.archiviato_at).toLocaleDateString('it-IT')
                                                    : 'Archivio'}
                                                {ev.data_inizio ? ` · ${new Date(ev.data_inizio).toLocaleDateString('it-IT')}` : ''}
                                            </div>
                                        </button>
                                    ))}
                                </div>
                            )}
                        </div>
                    </div>
                )}
                {eventi.length === 0 ? (
                    <div className="h-full flex flex-col items-center justify-center p-8 text-center">
                        <p className="text-xl font-bold text-gray-400 mb-4">Nessun evento disponibile</p>
                        <p className="text-sm text-gray-500 mb-6">
                            {canManagePlot 
                                ? "Crea un nuovo evento utilizzando il pulsante + sopra" 
                                : "Non hai eventi assegnati. Contatta un Master per essere assegnato a un evento."}
                        </p>
                        {canManagePlot && (
                            <button 
                                onClick={() => startEdit('evento')} 
                                className="px-6 py-3 bg-indigo-600 rounded-xl hover:bg-indigo-500 transition-colors shadow-lg font-bold uppercase"
                            >
                                Crea Primo Evento
                            </button>
                        )}
                    </div>
                ) : (
                    <>
                        {selectedEvento && solaLettura && (
                            <div className="mx-4 mt-4 rounded-xl border border-amber-800/70 bg-amber-950/40 px-4 py-3 flex flex-col sm:flex-row sm:items-center gap-3">
                                <p className="text-sm text-amber-100 min-w-0 break-words">
                                    Plot archiviato
                                    {selectedEvento.archiviato_at
                                        ? ` il ${new Date(selectedEvento.archiviato_at).toLocaleString('it-IT')}`
                                        : ''}
                                    . Sola consultazione: date, quest e iscrizioni non si modificano.
                                </p>
                                {canManagePlot && (
                                    <button
                                        type="button"
                                        onClick={() => setPendingArchivio('ripristina')}
                                        className="inline-flex min-h-11 shrink-0 items-center justify-center gap-2 rounded-lg border border-emerald-700 bg-emerald-950/60 px-4 py-2 text-xs font-black uppercase text-emerald-200 hover:bg-emerald-900"
                                    >
                                        <RotateCcw size={16} aria-hidden />
                                        Ripristina
                                    </button>
                                )}
                            </div>
                        )}
                        {selectedEvento && (
                            <EventoSection 
                                evento={selectedEvento} 
                                    isMaster={canManagePlot}
                                    solaLettura={solaLettura}
                                    canToggleTasks={canResolveTasks && !solaLettura}
                                risorse={risorse}
                                onEdit={startEdit} 
                                onDelete={handleDeleteEvento}
                                onArchivia={() => setPendingArchivio('archivia')}
                                onUpdateEvento={handleUpdateEvento}
                                onAddGiorno={handleAddGiorno}
                                onIniziaEvento={handleIniziaEvento}
                                onTerminaEvento={handleTerminaEvento}
                                onReportRicompense={handleReportRicompenseEvento}
                                onRiassegnaPremiMancanti={handleRiassegnaPremiMancanti}
                                onRiallineaIscrizioni={handleRiallineaIscrizioni}
                                onRefresh={handleRefreshEvento}
                                onRefreshRisorse={() => loadRisorseEditor(activeCampaign)}
                                risorseLoading={risorseLoading}
                                onLogout={onLogout}
                            />
                        )}
                        <div className="p-4 space-y-16">
                            {selectedEvento?.giorni?.map((giorno, gIdx) => (
                                <GiornoSection 
                                    key={giorno.id} 
                                    giorno={giorno} 
                                    gIdx={gIdx} 
                                    isMaster={canManagePlot && !solaLettura} 
                                    risorse={risorse}
                                    onEdit={startEdit} 
                                    onDelete={handleDeleteGiorno} 
                                    onAddQuest={handleAddQuest}
                                    questHandlers={questHandlers}
                                    onEditTask={handleEditTask}
                                    eventoId={selectedEvento?.id}
                                    onLogout={onLogout}
                                    canResolveTasks={canResolveTasks && !solaLettura}
                                />
                            ))}
                        </div>
                    </>
                )}
            </div>

            {scanningForVista && (
                <div className="fixed inset-0 z-50 bg-black flex flex-col">
                    <div className="p-4 flex justify-between items-center bg-gray-900 border-b border-gray-800 shadow-xl">
                        <span className="font-black text-white uppercase italic tracking-widest">Associa QR Fisico</span>
                        <button type="button" onClick={() => setScanningForVista(null)} className="px-4 py-2 bg-red-600 rounded-lg text-xs font-black shadow-lg">X ANNULLA</button>
                    </div>
                    <div className="flex-1">
                        <StaffQrTab onScanSuccess={async (qr_id) => {
                            try {
                                await associaQrAVista(scanningForVista, qr_id, onLogout, false);
                                setScanningForVista(null); 
                                refreshData();
                            } catch (error) {
                                if (error.status === 409 && error.data?.already_associated) {
                                    setPendingQrPlotReplace({
                                        vistaId: scanningForVista,
                                        qrId: qr_id,
                                        errorData: error.data,
                                    });
                                    setScanningForVista(null);
                                } else {
                                    console.error(error);
                                    plotToastError(error.message || 'Errore associazione QR');
                                }
                            }
                        }} onLogout={onLogout} />
                    </div>
                </div>
            )}

            <ConfirmDialog
                open={Boolean(pendingArchivio)}
                title={pendingArchivio === 'ripristina' ? 'Ripristina plot' : 'Archivia plot'}
                message={
                    pendingArchivio === 'ripristina'
                        ? `«${selectedEvento?.titolo || 'Plot'}» torna tra i plot aperti e si può modificare di nuovo.`
                        : `«${selectedEvento?.titolo || 'Plot'}» va in archivio: resta consultabile e non si può più modificare. Se risulta ancora in corso, non conta più come evento live.`
                }
                confirmLabel={pendingArchivio === 'ripristina' ? 'Ripristina' : 'Archivia'}
                confirmTone={pendingArchivio === 'ripristina' ? 'warning' : 'danger'}
                loading={archivioBusy}
                onCancel={() => { if (!archivioBusy) setPendingArchivio(null); }}
                onConfirm={confermaArchivio}
            />
            <ConfirmDialog
                open={Boolean(pendingQrPlotReplace)}
                title="QR già associato"
                message=""
                confirmLabel="Sostituisci associazione"
                confirmTone="warning"
                onCancel={() => setPendingQrPlotReplace(null)}
                onConfirm={async () => {
                    const p = pendingQrPlotReplace;
                    if (!p?.vistaId || !p?.qrId) return;
                    try {
                        await associaQrAVista(p.vistaId, p.qrId, onLogout, true);
                        setPendingQrPlotReplace(null);
                        setScanningForVista(null);
                        refreshData();
                    } catch (e) {
                        plotToastError(e.message || 'Errore durante la riassociazione');
                    }
                }}
            >
                {pendingQrPlotReplace?.errorData ? (
                    <QrAssociationConflictBody
                        errorData={pendingQrPlotReplace.errorData}
                        targetHint="questa vista di quest"
                    />
                ) : null}
            </ConfirmDialog>
            {minigiocoModal}
            </div>
            </StaffToolBody>
        </StaffToolShell>
    );
};

export default memo(PlotTab);