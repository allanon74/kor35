import React, { useState, useEffect, useRef } from 'react';
import { X, Loader, Scan, Eye, Grab, Sparkles, User, FileText, Bot, Timer, ArrowRightLeft, Wrench, CheckCircle2, AlertTriangle, Zap, BatteryCharging, Package, Volume2 } from 'lucide-react';
import { richiediTransazione, rubaOggetto, acquisisciItem, createTransazioneAvanzata, resolveMediaUrl, salvaDocumentoArchivio, prendiDaInventarioQr } from '../api'; 
import { useCharacter } from './CharacterContext';
import { useTimers } from '../hooks/useTimers';
import PropostaEditorModal from './PropostaEditorModal';
import RichHtml from './RichHtml';
import EnigmaQrView from './EnigmaQrView';
import { emitToast } from '../utils/toastBus';

const PersonaggioDuelloQrView = React.lazy(() => import('./PersonaggioDuelloQrView'));
// Lazy a livello di modulo: dentro al render ogni passaggio crea un tipo nuovo
// e il negozio (o bustina, contratto, scontro) si smonta e ricarica di continuo.
const NegozioMercanteModal = React.lazy(() => import('./NegozioMercanteModal'));
const BustinaCarteQrView = React.lazy(() => import('./BustinaCarteQrView'));
const ContrattoQrView = React.lazy(() => import('./ContrattoQrView'));
const ScontroCarteQrView = React.lazy(() => import('./ScontroCarteQrView'));
import ComponentiRiparazionePicker, {
  selezioneToArray,
  validateSelezioneComponenti,
} from './ComponentiRiparazionePicker.jsx';

//##################################################################
// ## COMPONENTE HELPER 1: MODALE "VEDI OGGETTO" ##
//##################################################################
const OggettoDetailModal = ({ oggetto, onClose }) => {
  return (
    // Overlay (z-index 60, sopra la modale QR che è z-50)
    <div className="fixed inset-0 z-60 flex items-center justify-center bg-black bg-opacity-80 p-4">
      <div className="flex flex-col w-full max-w-md bg-gray-900 rounded-lg shadow-2xl overflow-hidden border border-indigo-500">
        
        {/* Header */}
        <div className="flex items-center justify-between p-4 border-b border-gray-700">
          <h2 className="text-xl font-bold text-indigo-400">{oggetto.nome}</h2>
          <button
            onClick={onClose}
            className="p-2 text-gray-400 rounded-full hover:bg-gray-700 hover:text-white"
            aria-label="Chiudi"
          >
            <X className="w-6 h-6" />
          </button>
        </div>

        {/* Contenuto */}
        <div className="p-6 overflow-y-auto text-white space-y-4 max-h-[60vh]">
          <p className="text-gray-300">{oggetto.descrizione || "Nessuna descrizione."}</p>
          
          {/* Mostra tutti i dati grezzi dell'oggetto */}
          <details className="mt-4 bg-gray-950 rounded-lg">
            <summary className="text-sm font-semibold text-gray-500 p-2 cursor-pointer">Mostra Dati Grezzi Oggetto</summary>
            <pre className="p-3 overflow-x-auto text-xs text-yellow-300">
              {JSON.stringify(oggetto, null, 2)}
            </pre>
          </details>
        </div>

      </div>
    </div>
  );
};


//##################################################################
// ## FUNZIONE HELPER 2: LOGICA AURA ##
//##################################################################
const getOggettiVisibili = (oggettiDaFiltrare, personaggioAttivo) => {
  if (!personaggioAttivo || !oggettiDaFiltrare || oggettiDaFiltrare.length === 0) {
    return [];
  }

  // !!! --- ASSUNZIONE AURA 1 --- !!!
  // Assumo che i punteggi di aura del PG ATTIVO (che scansiona) 
  // si trovino in `personaggioAttivo.modificatori_calcolati`.
  const aurePersonaggio = personaggioAttivo.modificatori_calcolati;
  
  if (!aurePersonaggio) {
    console.warn("Dati 'modificatori_calcolati' non trovati nel personaggio attivo. Impossibile filtrare per aura.");
    return [];
  }

  return oggettiDaFiltrare.filter(obj => {
    // !!! --- ASSUNZIONE AURA 2 --- !!!
    // Assumo che ogni OGGETTO scansionato abbia un campo stringa 'aura_richiesta'
    const auraRichiesta = obj.aura_richiesta; 

    if (!auraRichiesta) {
      // Se l'oggetto non ha un'aura_richiesta, è visibile a tutti.
      return true;
    }

    const punteggioAura = aurePersonaggio[auraRichiesta] || 0;
    return punteggioAura >= 1;
  });
};


//##################################################################
// ## VISTE QR: TIPO MANIFESTO / A_VISTA (3a, 3e) - MODIFICATO ##
//##################################################################

/** Gate volume: i browser non permettono di alzare il volume di sistema; serve un tap + reminder. */
const ManifestoMediaPlayer = ({ audioUrl, videoUrl }) => {
  const audioSrc = resolveMediaUrl(audioUrl);
  const videoSrc = resolveMediaUrl(videoUrl);
  const [unlocked, setUnlocked] = useState(false);
  const audioRef = useRef(null);
  const videoRef = useRef(null);

  if (!audioSrc && !videoSrc) return null;

  const startPlayback = () => {
    try {
      if (typeof navigator !== 'undefined' && navigator.vibrate) {
        navigator.vibrate([40, 60, 40]);
      }
    } catch (_e) {
      /* ignore */
    }
    setUnlocked(true);
    const playSafe = (el) => {
      if (!el) return;
      try {
        el.currentTime = 0;
      } catch (_err) {
        /* ignore */
      }
      const p = el.play();
      if (p && typeof p.catch === 'function') p.catch(() => {});
    };
    // Media già in DOM sotto l'overlay: play nello stesso gesto utente (iOS/Android)
    playSafe(videoRef.current);
    playSafe(audioRef.current);
  };

  return (
    <div className="mb-4 relative rounded-lg overflow-hidden border border-amber-900/40 bg-stone-950">
      <div className="space-y-2 p-2">
        {videoSrc && (
          <video
            ref={videoRef}
            src={videoSrc}
            controls={unlocked}
            playsInline
            preload="metadata"
            className="w-full max-h-[50vh] rounded-md bg-black"
          />
        )}
        {audioSrc && (
          <audio
            ref={audioRef}
            src={audioSrc}
            controls={unlocked}
            preload="metadata"
            className="w-full"
          />
        )}
      </div>
      {!unlocked && (
        <div className="absolute inset-0 z-10 flex flex-col items-center justify-center bg-gradient-to-b from-amber-950/95 to-stone-950/95 p-4 text-center">
          <div className="mb-3 flex h-14 w-14 items-center justify-center rounded-full bg-amber-500/20 text-amber-200 animate-pulse">
            <Volume2 className="h-8 w-8" aria-hidden />
          </div>
          <p className="text-amber-100 font-semibold text-base">
            Alza il volume del telefono
          </p>
          <p className="mt-1 text-sm text-amber-100/75 max-w-xs">
            Poi tocca il pulsante per ascoltare o vedere il contenuto.
          </p>
          <button
            type="button"
            onClick={startPlayback}
            className="mt-4 w-full max-w-sm rounded-md bg-amber-600 px-4 py-3 text-sm font-bold text-stone-950 hover:bg-amber-500 active:scale-[0.99] transition"
          >
            Ho alzato il volume — Riproduci
          </button>
        </div>
      )}
    </div>
  );
};

const manifestoHasVisibleText = (html) => {
  if (!html) return false;
  const plain = String(html)
    .replace(/<[^>]*>/g, ' ')
    .replace(/&nbsp;/gi, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  return plain.length > 0;
};

const SalvaInArchivioButton = ({ disabled, onClick, busy }) => (
  <button
    type="button"
    disabled={disabled || busy}
    onClick={onClick}
    className="mt-4 w-full sm:w-auto px-4 py-2 rounded-lg bg-violet-700 hover:bg-violet-600 disabled:opacity-50 font-bold text-sm"
  >
    {busy ? 'Salvataggio…' : 'Salva in Serie e testi'}
  </button>
);

const ManifestoView = ({ data, onSalva, canSalva }) => {
  const [busy, setBusy] = useState(false);
  const canRead = data.puo_leggere !== false;
  const blockMsg = data.messaggio_accesso;
  const showCond = canRead && data.mostra_testo_condizionato && data.testo_condizionato;
  const imageSrc = canRead ? resolveMediaUrl(data.immagine_url) : null;
  const hasAvMedia = canRead && Boolean(data.audio_url || data.video_url);
  const hasMedia = hasAvMedia || Boolean(imageSrc);
  const hasBaseText = canRead && manifestoHasVisibleText(data.testo);
  const showParchment = canRead && (hasBaseText || showCond || !hasMedia);
  const bodyHtml = canRead
    ? [
        hasBaseText
          ? data.testo
          : hasMedia
            ? ''
            : '<i>Nessun testo per questo manifesto.</i>',
        showCond
          ? `<hr style="border:none;border-top:1px solid #d6d3d1;margin:1.25rem 0;" /><div style="opacity:0.95">${data.testo_condizionato}</div>`
          : '',
      ].join('')
    : '<p><i>Contenuto non disponibile per il tuo personaggio.</i></p>';

  // Creiamo un template HTML completo da passare all'iframe.
  // Questo ci permette di controllare STILI e COMPORTAMENTO del testo.
  const htmlContent = `
    <!DOCTYPE html>
    <html>
    <head>
      <style>
        /* Stile pergamena */
        body {
          background-color: #FFFBEB; /* Colore bg-amber-50 */
          font-family: serif;      /* Font pergamena */
          color: #1f2937;         /* Colore text-gray-800 */
          padding: 1rem;
          font-size: 1.125rem;     /* text-lg */
          margin: 0;               /* Rimuove margini default */
          
          /* --- I FIX PER IL WRAPPING (ora applicati DENTRO l'iframe) --- */
          
          /* 1. Rispetta i <br> e \n E fa il wrap del testo */
          white-space: pre-wrap;
          
          /* 2. Forza l'interruzione di parole molto lunghe */
          overflow-wrap: break-word;
          word-break: break-word;
        }
        
        /* Regola "martello" per forzare il wrapping anche
           dentro tag <p> o <pre> che arrivano dal DB.
        */
        * {
          white-space: pre-wrap !important;
          overflow-wrap: break-word !important;
          word-break: break-word !important;
        }
      </style>
    </head>
    <body>
      ${bodyHtml}
    </body>
    </html>
  `;

  return (
    <div>
      {/* Titolo */}
      <h3 className="text-2xl font-bold mb-4 text-amber-200 text-center">
        {data.nome || 'Manifesto'}
      </h3>
      {!canRead && blockMsg && (
        <p className="text-center text-amber-100/90 mb-3 text-sm border border-amber-700/50 rounded-md p-2 bg-amber-950/40">
          {blockMsg}
        </p>
      )}

      {canRead && imageSrc && (
        <div className="mb-4 rounded-lg overflow-hidden border border-amber-900/40 bg-stone-950">
          <img
            src={imageSrc}
            alt={data.nome || 'Manifesto'}
            className="w-full max-h-[45vh] object-contain bg-black"
          />
        </div>
      )}

      {canRead && hasAvMedia && (
        <ManifestoMediaPlayer audioUrl={data.audio_url} videoUrl={data.video_url} />
      )}
      
      {/* Usiamo un iframe per isolare completamente lo stile 
        dell'HTML del manifesto dal resto dell'app.
      */}
      {canRead ? (
        showParchment && bodyHtml.trim() ? (
      <iframe
        srcDoc={htmlContent}
        title={data.nome || 'Manifesto'}
        // Applichiamo bordo e ombra all'iframe stesso
        className="w-full rounded-md shadow-inner"
        style={{
          height: hasMedia ? '40vh' : '60vh',
          border: '4px solid rgba(120, 53, 15, 0.3)', // Bordo pergamena (amber-900/30)
          backgroundColor: '#FFFBEB' // Sfondo se l'iframe è lento
        }}
        // Sandbox per sicurezza
        sandbox="allow-same-origin" 
      />
        ) : null
      ) : (
        <p className="text-center text-gray-400 py-12">Manifesto non leggibile con questo personaggio.</p>
      )}
      {canRead && canSalva && onSalva ? (
        <div className="text-center">
          <SalvaInArchivioButton
            busy={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await onSalva();
              } finally {
                setBusy(false);
              }
            }}
          />
        </div>
      ) : null}
      {canRead && data.non_salvabile ? (
        <p className="text-center text-xs text-gray-500 mt-3">Questo manifesto non è salvabile.</p>
      ) : null}
    </div>
  );
};

//##################################################################
// ## VISTA QR: INVENTARIO — ATTESA SECONDA SCANSIONE (30s) ##
//##################################################################
const InventarioAttesaConfermaView = ({ data }) => {
  const [secLeft, setSecLeft] = useState(0);
  useEffect(() => {
    const tick = () => {
      const t = data.pronto_dopo ? new Date(data.pronto_dopo).getTime() : 0;
      setSecLeft(Math.max(0, Math.ceil((t - Date.now()) / 1000)));
    };
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, [data.pronto_dopo]);

  return (
    <div className="text-center space-y-4 py-4">
      <Timer className="mx-auto text-amber-500 mb-2" size={48} />
      <h3 className="text-xl font-bold text-amber-200">{data.nome || 'Inventario'}</h3>
      <p className="text-gray-300 px-2">
        Attendi ancora{' '}
        <span className="font-mono text-amber-400 text-3xl font-black">{secLeft}</span> s,
        poi <strong className="text-white">scansiona di nuovo lo stesso QR</strong> per aprire l&apos;inventario.
      </p>
    </div>
  );
};

//##################################################################
// ## VISTA QR: TIPO INVENTARIO (3b) ##
//##################################################################
const InventarioView = ({ data, onLogout }) => {
  const [cooldownEnd, setCooldownEnd] = useState(0); 
  const [cooldownTimer, setCooldownTimer] = useState(0);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [viewingOggetto, setViewingOggetto] = useState(null);
  const [creditiLeft, setCreditiLeft] = useState(
    data.crediti_deposito_contenuti ?? data.crediti_deposito
  );
  const [consumabili, setConsumabili] = useState(data.consumabili || []);
  const [oggetti, setOggetti] = useState(data.oggetti || []);
  
  const { selectedCharacterId } = useCharacter();
  const isInCooldown = Date.now() < cooldownEnd;

  useEffect(() => {
    if (isInCooldown) {
      const updateTimer = () => {
        const secondsLeft = Math.ceil((cooldownEnd - Date.now()) / 1000);
        setCooldownTimer(secondsLeft > 0 ? secondsLeft : 0);
      };
      updateTimer();
      const interval = setInterval(updateTimer, 1000);
      return () => clearInterval(interval);
    } else {
      setCooldownTimer(0);
    }
  }, [cooldownEnd, isInCooldown]);

  const startCooldown = () => setCooldownEnd(Date.now() + 3000);

  const handlePrendi = async (oggettoId, oggettoNome) => {
    if (isInCooldown || !selectedCharacterId) return;
    setMessage('Elaborazione...');
    setError('');
    startCooldown();
    try {
      const response = await prendiDaInventarioQr(
        { personaggio_id: selectedCharacterId, inventario_id: data.id, tipo: 'oggetto', oggetto_id: oggettoId },
        onLogout,
      );
      setMessage(response?.success || `Hai preso «${oggettoNome}».`);
      setOggetti((prev) => prev.filter((o) => o.id !== oggettoId));
    } catch (err) {
      setError(err.message || 'Errore imprevisto.');
      setMessage('');
      setCooldownEnd(0);
    }
  };

  const handlePrendiConsumabile = async (cons) => {
    if (isInCooldown || !selectedCharacterId) return;
    setMessage('Elaborazione...');
    setError('');
    startCooldown();
    try {
      const response = await prendiDaInventarioQr(
        { personaggio_id: selectedCharacterId, inventario_id: data.id, tipo: 'consumabile', consumabile_id: cons.id },
        onLogout,
      );
      setMessage(response?.success || `Hai preso «${cons.nome}».`);
      setConsumabili((prev) => prev.filter((c) => c.id !== cons.id));
    } catch (err) {
      setError(err.message || 'Errore imprevisto.');
      setMessage('');
      setCooldownEnd(0);
    }
  };

  const handlePrendiCrediti = async () => {
    if (isInCooldown || !selectedCharacterId) return;
    setMessage('Elaborazione...');
    setError('');
    startCooldown();
    try {
      const response = await prendiDaInventarioQr(
        { personaggio_id: selectedCharacterId, inventario_id: data.id, tipo: 'crediti' },
        onLogout,
      );
      setMessage(response?.success || 'Crediti accreditati sul deposito.');
      setCreditiLeft('0');
    } catch (err) {
      setError(err.message || 'Errore imprevisto.');
      setMessage('');
      setCooldownEnd(0);
    }
  };

  const oggettiLista = (oggetti || []).filter((o) => o.visibile_inventario_qr !== false);
  const creditiNum = Number(creditiLeft || 0);

  return (
    <div>
      {viewingOggetto && (
        <OggettoDetailModal 
          oggetto={viewingOggetto} 
          onClose={() => setViewingOggetto(null)} 
        />
      )}

      <h3 className="text-2xl font-bold mb-4">{data.nome || 'Inventario'}</h3>
      {data.inventario_qr_confermato && (
        <p className="text-xs text-emerald-400/90 mb-2">Accesso inventario confermato (doppia scansione).</p>
      )}
      {error && <p className="text-red-400 mb-4 bg-red-900 bg-opacity-30 p-2 rounded">{error}</p>}
      {message && <p className="text-green-400 mb-4 bg-green-900 bg-opacity-30 p-2 rounded">{message}</p>}
      {isInCooldown && (
         <p className="text-yellow-400 mb-4 flex items-center">
           <Timer size={16} className="mr-2" />
           Cooldown &quot;Prendi&quot; attivo: {cooldownTimer}s
         </p>
      )}

      {creditiNum > 0 && (
        <div className="mb-4 p-3 bg-emerald-900/30 border border-emerald-700/50 rounded-md flex items-center justify-between gap-2">
          <span className="text-sm text-emerald-200">Crediti deposito: <strong>{creditiLeft}</strong></span>
          <button
            type="button"
            onClick={handlePrendiCrediti}
            disabled={isInCooldown}
            className="px-3 py-2 bg-emerald-600 hover:bg-emerald-500 rounded text-sm font-bold disabled:opacity-50"
          >
            Prendi
          </button>
        </div>
      )}

      {(consumabili || []).length > 0 && (
        <ul className="space-y-2 mb-4">
          {consumabili.map((c) => (
            <li key={c.id} className="flex justify-between items-center p-3 bg-amber-950/40 border border-amber-800/40 rounded-md">
              <span className="text-sm">{c.nome} <span className="text-xs text-gray-400">×{c.utilizzi_rimanenti}</span></span>
              <button
                type="button"
                onClick={() => handlePrendiConsumabile(c)}
                disabled={isInCooldown}
                className="p-2 bg-green-600 rounded hover:bg-green-700 disabled:opacity-50"
                title="Prendi consumabile"
              >
                <Grab size={18} />
              </button>
            </li>
          ))}
        </ul>
      )}
      
      {oggettiLista.length === 0 && creditiNum <= 0 && (consumabili || []).length === 0 && (
        <p className="text-gray-500 italic">Nessun contenuto visibile in questo inventario.</p>
      )}

      <ul className="space-y-3">
        {oggettiLista.map(obj => (
          <li key={obj.id} className="flex flex-col gap-2 p-3 bg-gray-700 rounded-md">
            <div className="flex justify-between items-center w-full gap-2">
              <span className="font-semibold min-w-0 break-words">{obj.nome}</span>
              <div className="flex shrink-0 gap-2">
                <button 
                  onClick={() => setViewingOggetto(obj)}
                  className="p-2 bg-blue-600 rounded hover:bg-blue-700" 
                  title="Vedi Dettagli"
                >
                  <Eye size={18} />
                </button>
                <button 
                  onClick={() => handlePrendi(obj.id, obj.nome)}
                  disabled={isInCooldown || obj.puo_prendere === false}
                  className={`p-2 bg-green-600 rounded hover:bg-green-700 ${isInCooldown || obj.puo_prendere === false ? 'opacity-50 cursor-not-allowed' : ''}`}
                  title={obj.puo_prendere === false ? 'Non puoi prendere questo oggetto' : 'Prendi'}
                >
                  <Grab size={18} />
                </button>
              </div>
            </div>
            {obj.categoria_visibilita && (
              <p className="text-[10px] text-gray-400">Tipo: {obj.categoria_visibilita}</p>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
};

const CreditoDepositoView = ({ data }) => (
  <div className="text-center space-y-3">
    <h3 className="text-2xl font-bold text-emerald-300">{data?.nome || 'Crediti deposito'}</h3>
    {data?.testo ? <RichHtml content={data.testo} className="prose prose-invert prose-sm max-w-none" /> : null}
    <p className="text-3xl font-black text-white">+{data?.importo}</p>
    <p className="text-sm text-emerald-200/90">Accreditati sul conto deposito.</p>
    {data?.usi_illimitati ? (
      <p className="text-xs text-gray-400">Usi illimitati</p>
    ) : data?.usi_residui != null ? (
      <p className="text-xs text-gray-400">Usi residui: {data.usi_residui}</p>
    ) : null}
  </div>
);

const UsiQrHint = ({ data }) => {
  if (!data) return null;
  if (data.usi_illimitati) {
    return <p className="text-xs text-gray-400 mb-2">Usi illimitati su questo QR.</p>;
  }
  if (data.usi_residui != null) {
    return <p className="text-xs text-amber-200/80 mb-2">Usi residui su questo QR: {data.usi_residui}</p>;
  }
  return null;
};

//##################################################################
// ## VISTA QR: TIPO PERSONAGGIO (3c) ##
//##################################################################
const PersonaggioView = ({ data, qrcodeId, onLogout, onStealSuccess }) => {
  const [isLoading, setIsLoading] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [viewingOggetto, setViewingOggetto] = useState(null);
  const [showScambioModal, setShowScambioModal] = useState(false);
  const [selectedOggetto, setSelectedOggetto] = useState(null);

  const { selectedCharacterData, selectedCharacterId, transazioniGiocatoreAbilitate, bypassEventoGate } = useCharacter();
  const transazioniAbilitate = transazioniGiocatoreAbilitate;
  
  const handleRuba = async (oggettoId, oggettoNome) => {
     if (isLoading || !transazioniAbilitate) return;
     if (!navigator.onLine) {
       setError('Furto non disponibile offline: serve conferma dal server.');
       return;
     }
     setIsLoading(true);
     setMessage('Tentativo di furto in corso...');
     setError('');

     try {
       const response = await rubaOggetto(oggettoId, data.id, onLogout, selectedCharacterId);
       setMessage(response.success || `Oggetto '${oggettoNome}' rubato!`);
       onStealSuccess(); 
     } catch (err) {
       setError(err.message || 'Errore imprevisto.');
       setMessage('');
     } finally {
       setIsLoading(false);
     }
  }

  const handleScambio = (oggetto) => {
    if (!transazioniAbilitate) return;
    if (!navigator.onLine) {
      setError('Scambio non disponibile offline: serve conferma dal server.');
      return;
    }
    if (!data.id) {
      alert("Impossibile determinare il personaggio destinatario.");
      return;
    }
    setSelectedOggetto(oggetto);
    setShowScambioModal(true);
  };

  const handleSaveScambio = async (propostaData) => {
    if (!data.id) {
      throw new Error("Destinatario non specificato");
    }

    // Aggiungi l'oggetto selezionato agli oggetti da ricevere se non è già presente
    const oggettiDaRicevere = propostaData.oggetti_da_ricevere || [];
    if (selectedOggetto && !oggettiDaRicevere.includes(selectedOggetto.id)) {
      oggettiDaRicevere.push(selectedOggetto.id);
    }

    const propostaCompleta = {
      ...propostaData,
      oggetti_da_ricevere: oggettiDaRicevere
    };

    try {
      await createTransazioneAvanzata(data.id, propostaCompleta, onLogout);
      setMessage(`Scambio proposto! ${data.nome} riceverà la tua proposta.`);
      setShowScambioModal(false);
      setSelectedOggetto(null);
    } catch (error) {
      throw error;
    }
  };

  const oggettiVisibili = getOggettiVisibili(data.oggetti, selectedCharacterData);

  return (
    <div>
      {viewingOggetto && (
        <OggettoDetailModal 
          oggetto={viewingOggetto} 
          onClose={() => setViewingOggetto(null)} 
        />
      )}

      <h3 className="text-2xl font-bold mb-4 flex items-center"><User className="mr-2"/> {data.nome || 'Personaggio'}</h3>
      {!transazioniAbilitate && !bypassEventoGate && (
        <p className="text-amber-300/90 text-sm mb-4 bg-amber-950/40 border border-amber-800/50 rounded p-2">
          Furti e scambi sono disponibili solo durante un evento aperto.
        </p>
      )}
      {error && <p className="text-red-400 mb-4 bg-red-900 bg-opacity-30 p-2 rounded">{error}</p>}
      {message && <p className="text-green-400 mb-4 bg-green-900 bg-opacity-30 p-2 rounded">{message}</p>}
      
      {oggettiVisibili.length === 0 && (
        <p className="text-gray-500 italic">Nessun oggetto visibile su questo personaggio.</p>
      )}

      <ul className="space-y-3">
        {oggettiVisibili.map(obj => (
          <li key={obj.id} className="flex justify-between items-center p-3 bg-gray-700 rounded-md">
            <span className="font-semibold">{obj.nome}</span>
            <div className="space-x-2">
              <button 
                onClick={() => setViewingOggetto(obj)}
                className="p-2 bg-blue-600 rounded hover:bg-blue-700" 
                title="Vedi Dettagli"
              >
                <Eye size={18} />
              </button>
              <button 
                onClick={() => handleRuba(obj.id, obj.nome)}
                disabled={isLoading || !transazioniAbilitate}
                className={`p-2 bg-red-600 rounded hover:bg-red-700 ${isLoading || !transazioniAbilitate ? 'opacity-50 cursor-not-allowed' : ''}`}
                title={transazioniAbilitate ? 'Ruba' : 'Disponibile solo in evento aperto'}
              >
                {isLoading ? <Loader size={18} className="animate-spin" /> : <Bot size={18} />}
              </button>
              <button 
                onClick={() => handleScambio(obj)}
                disabled={isLoading || selectedCharacterId === data.id || !transazioniAbilitate}
                className={`p-2 bg-indigo-600 rounded hover:bg-indigo-700 ${isLoading || selectedCharacterId === data.id || !transazioniAbilitate ? 'opacity-50 cursor-not-allowed' : ''}`}
                title={transazioniAbilitate ? 'Proponi Scambio' : 'Disponibile solo in evento aperto'}
              >
                <ArrowRightLeft size={18} />
              </button>
            </div>
          </li>
        ))}
      </ul>

      {qrcodeId && data?.id && String(data.id) !== String(selectedCharacterId) && (
        <React.Suspense fallback={null}>
          <PersonaggioDuelloQrView
            avversario={data}
            qrcodeId={qrcodeId}
            onLogout={onLogout}
          />
        </React.Suspense>
      )}

      {/* Modal Scambio */}
      {showScambioModal && selectedOggetto && data.id && (
        <PropostaEditorModal
          transazione={null} // Nuova transazione
          onClose={() => {
            setShowScambioModal(false);
            setSelectedOggetto(null);
          }}
          onSave={handleSaveScambio}
          onLogout={onLogout}
        />
      )}
    </div>
  );
};

//##################################################################
// ## VISTA QR: TIPO OGGETTO / ATTIVATA (3d) ##
//##################################################################
const TecnicaAcquisizioneView = ({ qrId, tipo, data, onLogout, minigiocoSessionId = null }) => {
  const [isLoading, setIsLoading] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const { selectedCharacterId } = useCharacter();
  const canUse = data.tecnica_usabile !== false;
  const greyed = !canUse || data.gia_posseduta;

  const handleAcquisisci = async () => {
    if (!qrId) {
      setError("Errore: ID del QrCode non trovato per l'acquisizione.");
      return;
    }
    setIsLoading(true);
    setError('');
    try {
      const response = await acquisisciItem(
        qrId,
        onLogout,
        selectedCharacterId,
        minigiocoSessionId || data?._minigioco_session_id || null,
      );
      setMessage(response.success || 'Tecnica aggiunta alle tue possedute!');
    } catch (err) {
      setError(err.message || 'Errore imprevisto.');
      setIsLoading(false);
    }
  };

  return (
    <div>
      <h3 className="text-2xl font-bold mb-4 flex items-center">
        <Sparkles className="mr-2" />
        {data.nome || 'Tecnica'}
        <span className="ml-2 text-xs uppercase text-gray-500">({tipo})</span>
      </h3>
      <UsiQrHint data={data} />
      {greyed && (
        <p className="text-sm text-amber-200/90 mb-3 border border-amber-800/50 rounded p-2 bg-amber-950/30">
          {data.gia_posseduta
            ? 'Già nelle tue tecniche possedute.'
            : (data.tecnica_usabilita_messaggio || 'Requisiti non soddisfatti: la tecnica resterà inattiva in scheda.')}
        </p>
      )}
      {data.TestoFormattato && (
        <RichHtml
          content={data.TestoFormattato}
          className="prose prose-invert prose-sm max-w-none mb-4 max-h-[40vh] overflow-y-auto border border-gray-700 rounded p-3 bg-gray-900/50 custom-scrollbar"
        />
      )}
      {error && <p className="text-red-400 mb-4 bg-red-900 bg-opacity-30 p-2 rounded">{error}</p>}
      {message && <p className="text-green-400 mb-4 bg-green-900 bg-opacity-30 p-2 rounded">{message}</p>}
      {!message && (
        <button
          onClick={handleAcquisisci}
          disabled={isLoading || data.gia_posseduta}
          className={`w-full mt-4 px-4 py-3 text-white text-lg font-bold rounded-md shadow-lg disabled:opacity-50 ${
            greyed ? 'bg-gray-600 hover:bg-gray-600' : 'bg-purple-600 hover:bg-purple-700'
          }`}
        >
          {isLoading ? <Loader className="animate-spin mx-auto" /> : data.gia_posseduta ? 'Già posseduta' : 'Aggiungi alle tecniche possedute'}
        </button>
      )}
    </div>
  );
};

const AcquisizioneView = ({ qrId, data, tipo, onLogout, minigiocoSessionId = null }) => {
  const [isLoading, setIsLoading] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const { selectedCharacterId } = useCharacter();
  const canAcquireOggetto = tipo !== 'oggetto' || data.puo_acquisire_da_qr !== false;

  const handleAcquisisci = async () => {
    if (!qrId) {
        setError("Errore: ID del QrCode non trovato per l'acquisizione.");
        return;
    }
    setIsLoading(true);
    setError('');
    try {
      const response = await acquisisciItem(
        qrId,
        onLogout,
        selectedCharacterId,
        minigiocoSessionId || data?._minigioco_session_id || null,
      );
      setMessage(response.success || "Oggetto acquisito!");
    } catch (err) {
      setError(err.message || 'Errore imprevisto.');
      setIsLoading(false);
    }
  };

  return (
    <div>
      <h3 className="text-2xl font-bold mb-4 flex items-center">
        {tipo === 'oggetto' ? <Package className="mr-2" /> : <Sparkles className="mr-2" />}
        {data.nome || 'Oggetto Raro'}
      </h3>
      <UsiQrHint data={data} />
      {error && <p className="text-red-400 mb-4 bg-red-900 bg-opacity-30 p-2 rounded">{error}</p>}
      {message && <p className="text-green-400 mb-4 bg-green-900 bg-opacity-30 p-2 rounded">{message}</p>}
      
      <p className="text-gray-300 mb-4">{data.descrizione || 'Nessuna descrizione.'}</p>
      
      <details className="mt-4 bg-gray-900 rounded-lg">
        <summary className="text-sm font-semibold text-gray-500 p-2 cursor-pointer">Mostra Dati Grezzi</summary>
        <pre className="p-3 overflow-x-auto text-xs text-yellow-300">
          {JSON.stringify(data, null, 2)}
        </pre>
      </details>
      
      {!message && ( // Nascondi il pulsante dopo l'acquisizione
        <button 
          onClick={handleAcquisisci}
          disabled={isLoading || !canAcquireOggetto}
          className="w-full mt-6 px-4 py-3 bg-purple-600 text-white text-lg font-bold rounded-md shadow-lg hover:bg-purple-700 disabled:opacity-50"
        >
          {isLoading ? <Loader className="animate-spin mx-auto" /> : 'Acquisisci'}
        </button>
      )}
      {tipo === 'oggetto' && data.puo_acquisire_da_qr === false && data.messaggio_acquisizione_qr && (
        <p className="text-amber-200 text-sm mt-2">{data.messaggio_acquisizione_qr}</p>
      )}
    </div>
  );
};

//##################################################################
// ## VISTA QR: SOTTOSSISTEMA PILOTAGGIO (runtime + riparazione) ##
//##################################################################
const TELEMETRIA_CLASSI = {
  ok: 'text-emerald-400',
  warning: 'text-amber-400',
  danger: 'text-red-400',
  muted: 'text-gray-400',
};

const PilotSottosistemaView = ({
  data,
  qrId,
  onPilotRipara,
  onPilotRicarica,
  onPilotSabota,
  repairing,
  recharging,
  sabotaging,
}) => {
  const [componentiSelection, setComponentiSelection] = useState({});
  const [ricaricaSelection, setRicaricaSelection] = useState({});

  useEffect(() => {
    setComponentiSelection({});
    setRicaricaSelection({});
  }, [qrId, data?.qrcode_id]);

  const d = data?.dati || {};
  const navSigle = d.statistiche_navigazione_sigle || {};
  const siglaRiparazione = navSigle.riparazione || '0RI';
  const siglaSabotaggio = navSigle.sabotaggio || '0SA';
  const sottos = d.sottosistema || {};
  const stato = d.stato || {};
  const telemetria = d.telemetria || {};
  const guasto = d.guasto;
  const inRipristino = d.in_ripristino;
  const puoRiparare = d.puo_riparare;
  const puoSabotare = d.puo_sabotare;
  const minigiocoRiparazione = d.minigioco_riparazione;
  const reqComponenti = d.requisiti_componenti;
  const richiedeComponenti = Boolean(reqComponenti?.richiede_componenti);
  const vincoliComponenti = reqComponenti?.vincoli || [];
  const stivaComponenti = reqComponenti?.stiva;
  const reqRicarica = d.requisiti_ricarica_componenti;
  const richiedeRicarica = Boolean(reqRicarica?.richiede_componenti);
  const vincoliRicarica = reqRicarica?.vincoli || [];
  const stivaRicarica = reqRicarica?.stiva || stivaComponenti;
  const puoRicaricare = Boolean(d.puo_ricaricare);
  const selezioneValida = !richiedeComponenti
    || validateSelezioneComponenti(vincoliComponenti, componentiSelection, stivaComponenti?.righe).ok;
  const selezioneRicaricaValida = !richiedeRicarica
    || validateSelezioneComponenti(vincoliRicarica, ricaricaSelection, stivaRicarica?.righe).ok;
  const sessioneAttiva = d.sessione_attiva;
  const espulso = d.espulso;
  const riparato = data?.azione === 'riparato';
  const ricaricato = data?.azione === 'ricaricato';
  const sabotato = data?.azione === 'sabotato';
  const colore = stato.colore_livello_attuale || '#6366f1';
  const livello = stato.livello_attuale ?? '—';
  const statusLabel = telemetria.etichetta || (guasto ? 'Fault critico' : 'Operativo');
  const statusClass = TELEMETRIA_CLASSI[telemetria.classe] || 'text-gray-300';

  return (
    <div className="space-y-5">
      {riparato && (
        <div className="flex items-center gap-3 p-3 rounded-lg bg-emerald-950/50 border border-emerald-700/50">
          <CheckCircle2 className="text-emerald-400 shrink-0" size={28} />
          <p className="text-emerald-200 text-sm">{data.messaggio || 'Subsistema riparato.'}</p>
        </div>
      )}
      {ricaricato && (
        <div className="flex items-center gap-3 p-3 rounded-lg bg-cyan-950/50 border border-cyan-700/50">
          <BatteryCharging className="text-cyan-400 shrink-0" size={28} />
          <p className="text-cyan-200 text-sm">{data.messaggio || 'Ricarica completata.'}</p>
        </div>
      )}
      {sabotato && (
        <div className="flex items-center gap-3 p-3 rounded-lg bg-red-950/50 border border-red-700/50">
          <Zap className="text-red-400 shrink-0" size={28} />
          <p className="text-red-200 text-sm">{data.messaggio || 'Subsistema sabotato.'}</p>
        </div>
      )}

      <div className="text-center">
        <span
          className="inline-block font-mono text-3xl font-black px-4 py-2 rounded-lg border-2"
          style={{ borderColor: colore, color: colore }}
        >
          {sottos.codice || '?'}
        </span>
        <h3 className="text-xl font-bold text-white mt-3">{sottos.nome || 'Subsistema'}</h3>
        {sottos.gruppo ? (
          <p className="text-xs text-gray-500 uppercase tracking-widest mt-1">{sottos.gruppo}</p>
        ) : null}
        {sottos.tipo && (
          <p className="text-[10px] text-indigo-400/80 uppercase tracking-widest mt-0.5">{sottos.tipo}</p>
        )}
      </div>

      <div className="rounded-lg border border-indigo-900/50 bg-indigo-950/20 p-3 text-center">
        <div className={`text-lg font-bold tracking-wide ${statusClass}`}>{statusLabel}</div>
        {telemetria.descrizione ? (
          <p className="text-xs text-gray-400 mt-1 leading-relaxed">{telemetria.descrizione}</p>
        ) : null}
      </div>

      <div className="grid grid-cols-2 gap-3 text-sm">
        <div className="bg-gray-900/60 rounded-lg p-3 border border-gray-700">
          <div className="text-gray-500 text-xs uppercase mb-1">Erogazione attuale</div>
          <div className="text-2xl font-bold font-mono" style={{ color: colore }}>
            {sessioneAttiva ? livello : '—'}
          </div>
        </div>
        <div className="bg-gray-900/60 rounded-lg p-3 border border-gray-700">
          <div className="text-gray-500 text-xs uppercase mb-1">Setpoint plancia</div>
          <div className="text-2xl font-bold font-mono text-gray-300">
            {sessioneAttiva && stato.livello_target != null ? stato.livello_target : '—'}
          </div>
        </div>
      </div>

      {inRipristino && (
        <div className="text-amber-300/90 text-xs text-center border border-amber-800/40 rounded-md p-2 bg-amber-950/30">
          Ricalibrazione automatica — {stato.recovery_remaining_seconds ?? 0}s rimanenti
        </div>
      )}

      {!sessioneAttiva && !d.bus_telemetria_attivo && (
        <p className="text-amber-200/90 text-sm text-center border border-amber-800/40 rounded-md p-2 bg-amber-950/30">
          Nessuna sessione console attiva: telemetria da registro nave se disponibile.
        </p>
      )}

      {data?._minigioco_messaggio && (
        <p className="text-cyan-300/90 text-sm text-center">{data._minigioco_messaggio}</p>
      )}

      {richiedeComponenti && puoRiparare && !riparato ? (
        <ComponentiRiparazionePicker
          vincoli={vincoliComponenti}
          stiva={stivaComponenti}
          selection={componentiSelection}
          onSelectionChange={setComponentiSelection}
          title="Componenti per riparazione"
          hintOk="Selezione completa — puoi riparare."
        />
      ) : null}

      {richiedeRicarica && puoRicaricare && !ricaricato ? (
        <ComponentiRiparazionePicker
          vincoli={vincoliRicarica}
          stiva={stivaRicarica}
          selection={ricaricaSelection}
          onSelectionChange={setRicaricaSelection}
          title={`Componenti per ricarica (${reqRicarica?.unita_label || 'energia'})`}
          hintOk={`Selezione completa — ricarica totale +${reqRicarica?.ricarica_totale_configurata ?? '?'}.`}
        />
      ) : null}

      {d.manifesto_testo && (
        <details className="bg-gray-900/40 rounded-lg border border-gray-700">
          <summary className="cursor-pointer p-3 text-sm text-gray-400">Scheda tecnica</summary>
          <RichHtml
            content={d.manifesto_testo}
            className="px-3 pb-3 text-sm text-gray-300 prose prose-invert max-w-none"
          />
        </details>
      )}

      <div className="flex flex-col gap-2">
        {puoSabotare && onPilotSabota && !sabotato && (
          <button
            type="button"
            disabled={sabotaging || repairing || recharging}
            onClick={() => onPilotSabota(qrId)}
            className="w-full flex items-center justify-center gap-2 py-3 px-4 font-bold text-white bg-red-700 rounded-lg hover:bg-red-600 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {sabotaging ? <Loader className="animate-spin" size={20} /> : <Zap size={20} />}
            Sabota
          </button>
        )}
        {puoRiparare && onPilotRipara && !riparato && (
          <button
            type="button"
            disabled={repairing || recharging || sabotaging || !selezioneValida}
            onClick={() => onPilotRipara(
              qrId,
              minigiocoRiparazione,
              richiedeComponenti ? selezioneToArray(componentiSelection) : null,
            )}
            className="w-full flex items-center justify-center gap-2 py-3 px-4 font-bold text-white bg-emerald-600 rounded-lg hover:bg-emerald-500 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {repairing ? <Loader className="animate-spin" size={20} /> : <Wrench size={20} />}
            {minigiocoRiparazione ? 'Ripara (minigioco)' : 'Ripara'}
          </button>
        )}
        {puoRicaricare && onPilotRicarica && !ricaricato && (
          <button
            type="button"
            disabled={recharging || repairing || sabotaging || !selezioneRicaricaValida}
            onClick={() => onPilotRicarica(
              qrId,
              richiedeRicarica ? selezioneToArray(ricaricaSelection) : null,
            )}
            className="w-full flex items-center justify-center gap-2 py-3 px-4 font-bold text-white bg-cyan-700 rounded-lg hover:bg-cyan-600 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {recharging ? <Loader className="animate-spin" size={20} /> : <BatteryCharging size={20} />}
            Ricarica a componenti
          </button>
        )}
      </div>

      {sessioneAttiva && guasto && !puoRiparare && !inRipristino && !espulso && (
        <p className="text-gray-500 text-xs text-center">
          Riparazione disponibile con competenza <span className="font-mono text-gray-400">{siglaRiparazione}</span>.
        </p>
      )}
      {espulso && (
        <p className="text-amber-200/90 text-xs text-center border border-amber-800/40 rounded-md p-2 bg-amber-950/30">
          Modulo espulso: reintegrazione solo dalla console di pilotaggio master.
        </p>
      )}
      {!sessioneAttiva && d.bus_telemetria_attivo && (
        <p className="text-gray-500 text-xs text-center">
          Telemetria da registro nave (nessuna sessione console collegata).
        </p>
      )}
      {d.fase_operativa === 'riposo' && sessioneAttiva && (
        <p className="text-indigo-300/80 text-xs text-center">
          Nave in riposo — sabotaggio e riparazione disponibili.
        </p>
      )}

      {sessioneAttiva && !guasto && !puoSabotare && !espulso && (
        <p className="text-gray-500 text-xs text-center">
          Sabotaggio disponibile con competenza <span className="font-mono text-gray-400">{siglaSabotaggio}</span>.
        </p>
      )}
    </div>
  );
};


//##################################################################
// ## COMPONENTE MODALE PRINCIPALE (EXPORT) ##
//##################################################################
const QrResultModal = ({ data, onClose, onLogout, onStealSuccess, onPilotRipara, onPilotRicarica, onPilotSabota, pilotRepairing, pilotRecharging, pilotSaboting, embedded = false, onReplace }) => {
  
  const { addTimer } = useTimers(); // <--- Accediamo alla logica dei timer
  const { selectedCharacterId } = useCharacter();
  const [salvaBusy, setSalvaBusy] = useState(false);
  const lastProcessedQr = useRef(null); // Per evitare che il timer scatti multipli in caso di re-render

  // La finestra resta finché il giocatore non preme Chiudi. Allo scadere dei 10 minuti si chiude da sola.
  useEffect(() => {
    if (embedded || !data || typeof onClose !== 'function') return undefined;
    const timerId = window.setTimeout(() => {
      onClose();
    }, 10 * 60 * 1000);
    return () => window.clearTimeout(timerId);
  }, [data, onClose, embedded]);

  const salvaManifestoInArchivio = async (dati) => {
    if (!selectedCharacterId || !dati) return;
    try {
      await salvaDocumentoArchivio(
        {
          personaggio_id: selectedCharacterId,
          tipo: 'manifesto',
          titolo: dati.nome || 'Manifesto',
          testo: dati.testo || '',
          testo_condizionato: dati.mostra_testo_condizionato ? (dati.testo_condizionato || '') : '',
          manifesto_id: dati.id,
          immagine_url: dati.immagine_url || '',
          audio_url: dati.audio_url || '',
          video_url: dati.video_url || '',
        },
        onLogout,
      );
      emitToast({
        type: 'success',
        title: 'Salvato',
        message: 'Manifesto archiviato in Serie e testi.',
      });
    } catch (e) {
      emitToast({
        type: 'error',
        title: 'Salvataggio fallito',
        message: e.message || 'Operazione non riuscita.',
      });
    }
  };

  const salvaTestoInArchivio = async (dati) => {
    if (!selectedCharacterId || !dati) return;
    try {
      await salvaDocumentoArchivio(
        {
          personaggio_id: selectedCharacterId,
          tipo: 'testo',
          titolo: dati.nome || 'Testo',
          testo: dati.testo || '',
        },
        onLogout,
      );
      emitToast({
        type: 'success',
        title: 'Salvato',
        message: 'Testo archiviato in Serie e testi.',
      });
    } catch (e) {
      emitToast({
        type: 'error',
        title: 'Salvataggio fallito',
        message: e.message || 'Operazione non riuscita.',
      });
    }
  };

  useEffect(() => {
    if (!data) return;

    // Identifichiamo i dati del timer in base alla struttura del backend
    let timerToActivate = null;

    // Casi mutuamente esclusivi: un solo timerToActivate per risposta QR
    // CASO A: Il QR è di tipo timer puro (tipo_modello: "timer_attivato")
    if (data.tipo_modello === 'timer_attivato' && data.dati) {
      timerToActivate = {
        nome: data.dati.nome,
        endsAt: data.dati.scadenza, // Backend manda "scadenza" ISO
        alert_suono: true, // Fallback se non definiti
        notifica_push: true,
        messaggio_in_app: true
      };
    } else if (data.tipo_modello === 'timer_innesco' && data.dati) {
      const ids = (data.dati.recipient_personaggio_ids || []).map((id) => Number(id));
      const myId = parseInt(selectedCharacterId, 10);
      const perMe = !ids.length || ids.includes(myId);
      if (perMe) {
        timerToActivate = {
          id: data.dati.id,
          nome: data.dati.nome,
          istanza: data.dati.istanza,
          endsAt: data.dati.scadenza,
          alert_suono: true,
          // Push scadenza gestita server-side (dispatch_timer_expiry)
          notifica_push: false,
          messaggio_in_app: true,
          segnale_luminoso: data.dati.segnale_luminoso !== false,
          source: 'innesco_timer',
        };
      }
    } else if (data.tipo_modello === 'trappola' && data.dati?.timer_attivo && data.dati?.scadenza) {
      timerToActivate = {
        nome: data.dati.nome || 'Trappola',
        endsAt: data.dati.scadenza,
        alert_suono: true,
        notifica_push: true,
        messaggio_in_app: true,
        variant: 'danger',
      };
    } else if (data.timer || data.dati?.timer_config) {
      // CASO B: timer associato come extra (es. Manifesto + Timer)
      const config = data.timer || data.dati.timer_config;
      timerToActivate = {
        nome: config.nome,
        duration: config.durata_secondi, // Qui il backend usa durata_secondi
        alert_suono: config.alert_suono,
        notifica_push: config.notifica_push,
        messaggio_in_app: config.messaggio_in_app
      };
    }

    const qrId = data.qrcode_id || data.dati?.qr_code_id || (data.tipo_modello === 'timer_attivato' ? data.dati?.nome : null);

    if (timerToActivate && qrId && lastProcessedQr.current !== qrId) {
      try {
        addTimer(timerToActivate);
        lastProcessedQr.current = qrId;
        console.log("⏱️ Timer innescato con successo");
      } catch (e) {
        console.error("Errore nell'innesco del timer:", e);
      }
    }
  }, [data, addTimer, selectedCharacterId]);

  const renderContent = () => {
    if (!data) {
      return (
        <div className="flex justify-center items-center h-full">
          <Loader className="animate-spin text-indigo-400" size={48} />
        </div>
      );
    }
    
    const qrId = data.dati?.qr_code_id || data.qrcode_id; 

    switch (data.tipo_modello) {
      case 'negozio_mercante':
        return (
          <React.Suspense fallback={<Loader className="animate-spin mx-auto" />}>
            <NegozioMercanteModal
              negozioId={data.dati?.negozio_id}
              listinoIniziale={data.dati}
              onClose={onClose}
              onLogout={onLogout}
              embedded
            />
          </React.Suspense>
        );

      case 'bustina_carte':
        return (
          <React.Suspense fallback={<Loader className="animate-spin mx-auto" />}>
            <BustinaCarteQrView data={data.dati} onClose={onClose} onLogout={onLogout} />
          </React.Suspense>
        );

      case 'contratto':
        return (
          <React.Suspense fallback={<Loader className="animate-spin mx-auto" />}>
            <ContrattoQrView data={data.dati} onClose={onClose} onLogout={onLogout} />
          </React.Suspense>
        );

      case 'scontro_carte':
        return (
          <React.Suspense fallback={<Loader className="animate-spin mx-auto" />}>
            <ScontroCarteQrView
              data={data.dati}
              qrcodeId={data.qrcode_id}
              onClose={onClose}
              onLogout={onLogout}
            />
          </React.Suspense>
        );

      case 'manifesto':
      case 'a_vista':
        return (
          <ManifestoView
            data={data.dati}
            canSalva={
              Boolean(selectedCharacterId)
              && data.dati?.puo_leggere !== false
              && data.dati?.salvabile !== false
              && !data.dati?.non_salvabile
            }
            onSalva={() => salvaManifestoInArchivio(data.dati)}
          />
        );

      case 'inventario_attesa_conferma':
        return <InventarioAttesaConfermaView data={data.dati} />;
      
      case 'inventario':
        return <InventarioView data={data.dati} onLogout={onLogout} />;

      case 'credito_deposito':
        return <CreditoDepositoView data={data.dati || data} />;

      case 'infusione':
      case 'tessitura':
      case 'cerimoniale':
        if (!qrId) {
          return <p className="text-red-400">Errore: Manca l&apos;ID del QrCode per l&apos;acquisizione.</p>;
        }
        return (
          <TecnicaAcquisizioneView
            qrId={qrId}
            tipo={data.tipo_modello}
            data={data.dati}
            onLogout={onLogout}
            minigiocoSessionId={data._minigioco_session_id || null}
          />
        );
        
      case 'personaggio':
        return (
          <PersonaggioView
            data={data.dati}
            qrcodeId={data.qrcode_id}
            onLogout={onLogout}
            onStealSuccess={onStealSuccess}
          />
        );

      case 'oggetto':
        if (!qrId) { 
            return <p className="text-red-400">Errore: Manca l'ID del QrCode per l'acquisizione.</p>
        }
        return (
          <AcquisizioneView
            qrId={qrId}
            data={data.dati}
            tipo="oggetto"
            onLogout={onLogout}
            minigiocoSessionId={data._minigioco_session_id || null}
          />
        );
      
      case 'attivata':
        if (!qrId) { 
            return <p className="text-red-400">Errore: Manca l'ID del QrCode per l'acquisizione.</p>
        }
        return (
          <AcquisizioneView
            qrId={qrId}
            data={data.dati}
            tipo="attivata"
            onLogout={onLogout}
            minigiocoSessionId={data._minigioco_session_id || null}
          />
        );

      // AGGIUNTO IL CASO MANCANTE PER IL TIMER PURO
      case 'timer_attivato':
      case 'timer_innesco':
        return (
          <div className="text-center py-10">
            <Timer size={80} className="mx-auto text-amber-500 mb-6 animate-pulse" />
            <h3 className="text-3xl font-black text-amber-400 uppercase tracking-tighter mb-4">{data.dati?.nome}</h3>
            <p className="text-gray-300 text-lg italic">{data.messaggio}</p>
            <div className="mt-8 pt-6 border-t border-white/10 text-[10px] text-gray-500 uppercase font-bold tracking-widest">
                Sincronizzazione Cronometro Eseguita
            </div>
          </div>
        );

      case 'trappola':
        return (
          <div className="text-center py-8 px-2">
            <div className="mx-auto mb-4 w-20 h-20 rounded-full bg-red-950/80 border-4 border-red-500 flex items-center justify-center animate-pulse shadow-[0_0_30px_rgba(239,68,68,0.55)]">
              <Timer size={40} className="text-red-400" />
            </div>
            <p className="text-[11px] font-black uppercase tracking-[0.25em] text-red-400 mb-2">Trappola</p>
            <h3 className="text-3xl font-black text-red-300 uppercase tracking-tight mb-3">
              {data.dati?.nome || data.messaggio || 'Trappola'}
            </h3>
            {data.dati?.testo ? (
              <RichHtml
                content={data.dati.testo}
                className="text-left text-gray-200 prose prose-invert prose-sm max-w-none bg-red-950/30 border border-red-800/50 rounded-lg p-4"
              />
            ) : (
              <p className="text-gray-300">{data.messaggio}</p>
            )}
            {data.dati?.timer_attivo && data.dati?.scadenza ? (
              <p className="mt-6 text-lg font-mono font-bold text-red-400">
                Timer attivo fino a {new Date(data.dati.scadenza).toLocaleTimeString()}
              </p>
            ) : null}
          </div>
        );

      case 'serie': {
        const serieImg = resolveMediaUrl(data.dati?.immagine_url);
        const giaRiscattato = Boolean(data.dati?.gia_riscattato);
        return (
          <div className="text-center py-8">
            <Package size={56} className="mx-auto text-violet-400 mb-4" />
            <h3 className="text-2xl font-black text-violet-300 uppercase tracking-tight">
              {data.dati?.etichetta || data.messaggio || 'Serie'}
            </h3>
            <p className="text-gray-300 mt-3">
              {data.dati?.nome} — pezzo {data.dati?.indice} di {data.dati?.totale}
            </p>
            {serieImg ? (
              <div className="mt-5 mx-auto max-w-sm rounded-lg overflow-hidden border border-violet-800/50 bg-black">
                <img
                  src={serieImg}
                  alt={data.dati?.etichetta || 'Pezzo serie'}
                  className="w-full max-h-[45vh] object-contain"
                />
              </div>
            ) : null}
            <p className="text-xs text-gray-500 mt-4">
              {giaRiscattato
                ? (data.dati?.messaggio || data.messaggio || 'Hai già riscosso questo QR della serie.')
                : "Il pezzo è stato aggiunto al tuo inventario serie."}
            </p>
            {typeof data.dati?.rimanenti === 'number' ? (
              <p className="text-xs text-gray-400 mt-2">Pezzi ancora disponibili: {data.dati.rimanenti}</p>
            ) : null}
          </div>
        );
      }

      case 'serie_esaurita':
        return (
          <div className="text-center py-8">
            <X size={56} className="mx-auto text-amber-500 mb-4" />
            <h3 className="text-2xl font-bold text-amber-300 mb-2">Serie esaurita</h3>
            <p className="text-gray-300">{data.dati?.messaggio || data.messaggio}</p>
          </div>
        );

      case 'pool_testo':
        return (
          <div className="text-center py-6">
            <Scan size={48} className="mx-auto text-indigo-400 mb-4" />
            <h3 className="text-2xl font-bold mb-3">{data.dati?.nome || data.messaggio}</h3>
            {data.dati?.testo ? (
              <RichHtml
                content={data.dati.testo}
                className="text-left text-gray-200 prose prose-invert prose-sm max-w-none"
              />
            ) : null}
            {selectedCharacterId && data.dati?.salvabile !== false ? (
              <SalvaInArchivioButton
                busy={salvaBusy}
                onClick={async () => {
                  setSalvaBusy(true);
                  try {
                    await salvaTestoInArchivio(data.dati);
                  } finally {
                    setSalvaBusy(false);
                  }
                }}
              />
            ) : null}
          </div>
        );

      case 'pool_loot':
        return (
          <div className="text-center py-8">
            <Package size={56} className="mx-auto text-emerald-400 mb-4" />
            <h3 className="text-2xl font-black text-emerald-300 uppercase tracking-tight">
              {data.dati?.nome || data.messaggio || 'Ricompensa'}
            </h3>
            <p className="text-gray-300 mt-3">
              {data.dati?.messaggio || data.messaggio}
            </p>
            {data.dati?.kind === 'oggetto' ? (
              <p className="text-xs text-gray-500 mt-4">L&apos;oggetto è stato aggiunto al tuo inventario.</p>
            ) : (
              <p className="text-xs text-gray-500 mt-4">
                {data.dati?.gia_posseduta
                  ? 'La tecnica era già nel tuo grimorio.'
                  : 'La tecnica è stata aggiunta al tuo grimorio.'}
              </p>
            )}
          </div>
        );

      case 'pool_errore':
        return (
          <div className="text-center py-8">
            <h3 className="text-2xl font-bold text-red-400 mb-2">Pool QR</h3>
            <p className="text-gray-300">{data.messaggio || 'Configurazione pool incompleta.'}</p>
          </div>
        );

      case 'pool_cooldown':
        return (
          <div className="text-center py-8">
            <h3 className="text-2xl font-bold text-amber-300 mb-2">QR spento</h3>
            <p className="text-gray-300">
              {data.messaggio || 'Questo QR è temporaneamente spento. Riprova più tardi.'}
            </p>
            {data.dati?.cooldown_until ? (
              <p className="text-xs text-gray-500 mt-3">
                Disponibile da {new Date(data.dati.cooldown_until).toLocaleString()}
              </p>
            ) : null}
          </div>
        );

      case 'nodo':
        return (
          <div className="text-center py-8">
            <Sparkles size={56} className="mx-auto text-cyan-400 mb-4" />
            <h3 className="text-2xl font-black text-cyan-300 uppercase tracking-tight">{data.dati?.nome || 'Nodo'}</h3>
            <p className="text-gray-300 mt-2">{data.messaggio}</p>
            {!!data.dati?.reward?.pool && (
              <p className="text-sm text-emerald-300 mt-4">
                +{data.dati.reward.pool.delta} {data.dati.reward.pool.sigla}
              </p>
            )}
            {!!data.dati?.reward?.crediti && (
              <p className="text-sm text-emerald-300 mt-4">+{data.dati.reward.crediti} crediti</p>
            )}
            {data.dati?.cooldown_until && (
              <p className="text-xs text-gray-500 mt-4">Cooldown fino a: {new Date(data.dati.cooldown_until).toLocaleString()}</p>
            )}
            {data.dati?.remaining_seconds > 0 && (
              <p className="text-xs text-amber-300 mt-3">Tempo residuo: {data.dati.remaining_seconds}s</p>
            )}
          </div>
        );

      case 'qrcode_scollegato':
        return (
          <div className="text-center">
            <Scan size={48} className="mx-auto text-yellow-400 mb-4" />
            <h3 className="text-2xl font-bold mb-2">QR Code non collegato</h3>
            <p className="text-gray-300">{data.messaggio}</p>
            <p className="text-xs text-gray-500 mt-2">ID: {data.qrcode_id}</p>
          </div>
        );

      case 'minigioco_bloccato':
        return (
          <div className="text-center py-8">
            <X size={56} className="mx-auto text-red-500 mb-4" />
            <h3 className="text-2xl font-bold text-red-400 mb-2">Accesso negato</h3>
            <p className="text-gray-300">{data.messaggio || 'Questo QR non è più disponibile per il tuo personaggio.'}</p>
          </div>
        );

      case 'minigioco_errore':
        return (
          <div className="text-center py-8">
            <X size={56} className="mx-auto text-red-500 mb-4" />
            <h3 className="text-2xl font-bold text-red-400 mb-2">Minigioco</h3>
            <p className="text-gray-300">{data.messaggio || data.error || 'Sessione minigioco non valida.'}</p>
          </div>
        );

      case 'minigioco_superato':
        return (
          <div className="text-center py-8">
            <Sparkles size={56} className="mx-auto text-emerald-400 mb-4" />
            <h3 className="text-2xl font-bold text-emerald-300 mb-2">Minigioco superato</h3>
            <p className="text-gray-300">
              {data.messaggio || 'Puoi procedere con l\'effetto del QR.'}
            </p>
          </div>
        );

      case 'pilot_sottosistema':
        return (
          <PilotSottosistemaView
            data={data}
            qrId={qrId}
            onPilotRipara={onPilotRipara}
            onPilotRicarica={onPilotRicarica}
            onPilotSabota={onPilotSabota}
            repairing={pilotRepairing}
            recharging={pilotRecharging}
            sabotaging={pilotSaboting}
          />
        );

      case 'enigma':
        return (
          <EnigmaQrView
            data={data}
            onLogout={onLogout}
            onReplace={onReplace}
            onStealSuccess={onStealSuccess}
            onPilotRipara={onPilotRipara}
            onPilotRicarica={onPilotRicarica}
            onPilotSabota={onPilotSabota}
            pilotRepairing={pilotRepairing}
            pilotRecharging={pilotRecharging}
            pilotSaboting={pilotSaboting}
          />
        );

      case 'errore':
        return (
          <div className="text-center py-8">
            <h3 className="text-2xl font-bold text-red-400 mb-2">Errore</h3>
            <p className="text-gray-300">{data.messaggio || data.error || 'Operazione non riuscita.'}</p>
          </div>
        );

      default:
        return (
          <div className="text-center">
            <h3 className="text-2xl font-bold mb-2 text-red-400">Errore</h3>
            <p className="text-gray-300">Tipo di QR Code non riconosciuto: {data.tipo_modello}</p>
            <pre className="text-xs text-left bg-gray-900 p-2 rounded-md mt-4 overflow-auto">
              {JSON.stringify(data, null, 2)}
            </pre>
          </div>
        );
    }
  };

  if (embedded) {
    return <div className="text-white">{renderContent()}</div>;
  }

  return (
    // Overlay (z-index 50)
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black bg-opacity-75 p-4">
      <div className="flex flex-col w-full h-full max-w-lg max-h-[90dvh] bg-gray-800 rounded-lg shadow-2xl overflow-hidden">
        
        {/* Header */}
        <div className="flex items-center justify-between p-4 border-b border-gray-700">
          <h2 className="text-xl font-bold text-white">{data?.tipo_modello === 'enigma' ? 'Enigma' : 'Risultato Scansione'}</h2>
          <button
            onClick={onClose}
            className="p-2 text-gray-400 rounded-full hover:bg-gray-700 hover:text-white"
            aria-label="Chiudi"
          >
            <X className="w-6 h-6" />
          </button>
        </div>

        {/* Contenuto Dinamico. Il negozio riempie il riquadro: niente secondo dialogo sopra. */}
        <div className={data?.tipo_modello === 'negozio_mercante'
          ? 'grow min-h-0 overflow-hidden text-white'
          : 'grow p-6 overflow-y-auto text-white'}>
          {renderContent()}
        </div>

        {/* Footer */}
        <div className="p-4 border-t border-gray-700 text-center shrink-0">
           <button
            onClick={onClose}
            className="px-6 py-2 font-bold text-white bg-indigo-600 rounded-md shadow-lg hover:bg-indigo-700"
          >
            Chiudi
          </button>
        </div>
      </div>
    </div>
  );
};

export default React.memo(QrResultModal);