import React, { useEffect, useRef, useState } from 'react';
import { Html5Qrcode } from 'html5-qrcode';
import { Check, ChevronDown, ChevronUp, Loader, Scan, X } from 'lucide-react';
import RichHtml from './RichHtml';
import { normalizeScannedQrId } from '../utils/qrScan';
import {
  enigmaAggiungi,
  enigmaAttiva,
  enigmaChiudi,
  enigmaInvia,
  enigmaRimuovi,
  enigmaRiordina,
  getQrCodeData,
} from '../api';
import { useCharacter } from './CharacterContext';

const EffettoScan = React.lazy(() => import('./QrResultModal'));

const bottone = 'w-full min-h-11 rounded-lg px-3 py-2 text-sm font-bold';

/**
 * Schermata post-scansione di un QR enigma.
 * In sequenza le scansioni entrano nell'ordine e, a soluzione giusta,
 * gli effetti dei QR partono uno alla volta.
 */
const EnigmaQrView = ({ data, onLogout, onReplace, onStealSuccess, onPilotRipara, onPilotRicarica, onPilotSabota, pilotRepairing, pilotRecharging, pilotSaboting }) => {
  const dati = data?.dati || {};
  const { selectedCharacterId, isCampaignStaffer, isDjangoStaff, isGlobalSuperuser } = useCharacter();
  const puoInserireCodice = Boolean(isCampaignStaffer || isDjangoStaff || isGlobalSuperuser);
  const [risposte, setRisposte] = useState({});
  const [busy, setBusy] = useState(false);
  const [errore, setErrore] = useState('');
  const [manuale, setManuale] = useState('');
  const [scanning, setScanning] = useState(false);
  const scannerRef = useRef(null);
  const readerId = `enigma-reader-${dati.sessione_id || 'x'}`;

  useEffect(() => () => {
    const scanner = scannerRef.current;
    scannerRef.current = null;
    if (scanner && scanner.isScanning) {
      scanner.stop().catch(() => {});
    }
  }, []);

  const applica = (payload) => {
    if (payload && onReplace) onReplace(payload);
  };

  const esegui = async (lavoro) => {
    setBusy(true);
    setErrore('');
    try {
      const payload = await lavoro();
      applica(payload);
    } catch (e) {
      setErrore(e.message || 'Operazione non riuscita.');
    } finally {
      setBusy(false);
    }
  };

  const stopScan = async () => {
    const scanner = scannerRef.current;
    if (scanner && scanner.isScanning) {
      try {
        await scanner.stop();
      } catch {
        /* già fermo */
      }
    }
    scannerRef.current = null;
    setScanning(false);
  };

  const onDecoded = async (raw) => {
    const qrId = normalizeScannedQrId(raw);
    if (!qrId || !selectedCharacterId) return;
    await stopScan();
    await esegui(() => getQrCodeData(qrId, onLogout, selectedCharacterId));
  };

  const startScan = () => {
    setScanning(true);
    setErrore('');
    window.setTimeout(() => {
      try {
        const scanner = new Html5Qrcode(readerId);
        scannerRef.current = scanner;
        scanner.start(
          { facingMode: 'environment' },
          { fps: 8, qrbox: { width: 220, height: 220 } },
          (decoded) => { onDecoded(decoded); },
          () => {},
        ).catch(() => {
          setErrore('Impossibile avviare la fotocamera.');
          setScanning(false);
        });
      } catch {
        setErrore('Scanner non disponibile.');
        setScanning(false);
      }
    }, 80);
  };

  const sposta = (index, delta) => {
    const pezzi = [...(dati.pezzi || [])];
    const j = index + delta;
    if (j < 0 || j >= pezzi.length) return;
    const [row] = pezzi.splice(index, 1);
    pezzi.splice(j, 0, row);
    esegui(() => enigmaRiordina(dati.sessione_id, pezzi.map((p) => p.qr_code_id), onLogout));
  };

  const domande = (dati.domande && dati.domande.length)
    ? dati.domande
    : [{ id: 'legacy', testo: '', modalita_risposta: dati.modalita_risposta, opzioni: dati.opzioni || [] }];

  const aggiornaRisposta = (domandaId, patch) => {
    setRisposte((prev) => ({ ...prev, [domandaId]: { ...(prev[domandaId] || {}), ...patch } }));
  };

  const inviaDomanda = () => {
    const payload = domande.map((domanda) => {
      const data = risposte[domanda.id] || {};
      const riga = { domanda_id: domanda.id };
      if (domanda.modalita_risposta === 'testo') riga.testo = data.testo || '';
      else if (domanda.modalita_risposta === 'singola') riga.opzione_id = data.scelta || '';
      else riga.opzione_ids = [...(data.scelte || [])];
      return riga;
    });
    const body = domande.length === 1 && domande[0].id === 'legacy'
      ? payload[0]
      : { risposte: payload };
    esegui(() => enigmaInvia(dati.sessione_id, body, onLogout));
  };

  const risolto = dati.stato === 'risolta';
  const inAttivazione = dati.stato === 'attivazione';
  const sequenza = dati.tipo === 'sequenza';
  const esito = dati.esito || {};

  return (
    <div className="space-y-4 text-left">
      <p className="text-[11px] font-black uppercase tracking-[0.2em] text-fuchsia-300">Enigma</p>
      <h3 className="text-2xl font-black text-white">{dati.nome || 'Enigma'}</h3>
      {data?.messaggio ? <p className="text-sm text-amber-200">{data.messaggio}</p> : null}
      {dati.testo ? <RichHtml content={dati.testo} className="prose prose-invert prose-sm max-w-none text-gray-200" /> : null}

      {esito.premio_negato ? (
        <p className="text-sm text-amber-300">Il premio di questo enigma non è più disponibile.</p>
      ) : null}
      {esito.premi?.length ? (
        <ul className="rounded-lg border border-emerald-800/60 bg-emerald-950/40 p-3 text-sm text-emerald-100 space-y-1">
          {esito.premi.map((p, i) => (
            <li key={`${p.kind}-${p.nome}-${i}`}>
              {p.gia_posseduta ? `Possedevi già: ${p.nome}` : `Ricevi: ${p.nome}`}
            </li>
          ))}
        </ul>
      ) : null}
      {esito.task ? (
        <p className={`text-sm ${esito.task.ok ? 'text-emerald-300' : 'text-amber-300'}`}>
          Task «{esito.task.titolo}»: {esito.task.dettaglio}
        </p>
      ) : null}

      {sequenza && !risolto ? (
        <div className="space-y-2">
          <p className="text-xs text-gray-400">
            {dati.ordine_rilevante ? "L'ordine conta." : "L'ordine non conta."}
            {' '}
            {dati.modalita_soluzione === 'parziale'
              ? `Ne servono almeno ${dati.soglia}.`
              : 'Servono tutti i QR previsti.'}
            {' '}
            {dati.extra === 'ignora'
              ? 'Un QR che non c’entra non viene calcolato.'
              : 'Un QR che non c’entra fa fallire il tentativo.'}
            {' '}
            {dati.riordino_su_dispositivo
              ? 'Puoi riordinare i QR da questa lista.'
              : 'Se la soluzione è sbagliata devi scansionare di nuovo tutti i QR.'}
          </p>
          <ol className="space-y-2">
            {(dati.pezzi || []).map((p, index) => (
              <li key={p.qr_code_id} className="flex items-center gap-2 rounded-lg border border-gray-700 bg-gray-900/70 p-2">
                <span className="w-6 text-center text-xs text-gray-500">{index + 1}</span>
                <span className="min-w-0 flex-1 text-sm">
                  {p.etichetta}
                  {p.attivato ? <span className="ml-2 text-[10px] uppercase text-emerald-400">attivato</span> : null}
                </span>
                {dati.stato === 'aperta' && dati.riordino_su_dispositivo ? (
                  <span className="flex shrink-0 gap-1">
                    <button type="button" className="min-h-11 min-w-11 rounded bg-gray-800" aria-label="Sposta su" onClick={() => sposta(index, -1)}><ChevronUp size={16} /></button>
                    <button type="button" className="min-h-11 min-w-11 rounded bg-gray-800" aria-label="Sposta giù" onClick={() => sposta(index, 1)}><ChevronDown size={16} /></button>
                    <button type="button" className="min-h-11 min-w-11 rounded bg-gray-800 text-red-300" aria-label="Togli" onClick={() => esegui(() => enigmaRimuovi(dati.sessione_id, p.qr_code_id, onLogout))}><X size={16} /></button>
                  </span>
                ) : null}
              </li>
            ))}
          </ol>
          {(dati.pezzi || []).length === 0 ? <p className="text-sm text-gray-500">Nessun QR inserito.</p> : null}
        </div>
      ) : null}

      {sequenza && dati.stato === 'aperta' && dati.cattura ? (
        <div className="space-y-2">
          {scanning ? (
            <div>
              <div id={readerId} className="overflow-hidden rounded-lg bg-black" />
              <button type="button" className={`${bottone} mt-2 bg-gray-700`} onClick={stopScan}>Ferma scansione</button>
            </div>
          ) : (
            <button type="button" className={`${bottone} bg-fuchsia-800`} onClick={startScan}>
              <Scan className="mr-2 inline" size={16} /> Scansiona un pezzo
            </button>
          )}
          {puoInserireCodice ? (
            <div className="flex gap-2">
              <input
                value={manuale}
                onChange={(e) => setManuale(e.target.value)}
                placeholder="oppure incolla l'id del QR"
                className="min-w-0 flex-1 rounded-lg border border-gray-600 bg-gray-900 px-3 py-2 text-sm"
              />
              <button
                type="button"
                className="min-h-11 shrink-0 rounded-lg bg-gray-700 px-3 text-sm font-bold"
                onClick={() => {
                  const id = normalizeScannedQrId(manuale);
                  if (!id) return;
                  setManuale('');
                  esegui(() => enigmaAggiungi(dati.sessione_id, id, onLogout));
                }}
              >
                Aggiungi
              </button>
            </div>
          ) : null}
          <p className="text-xs text-gray-500">
            Finché la sessione è aperta, anche lo scanner principale mette i QR in questa sequenza e non ne attiva l’effetto.
          </p>
        </div>
      ) : null}

      {!sequenza && dati.stato === 'aperta' ? (
        <div className="space-y-4">
          {dati.modalita_domande === 'una' && domande.length > 1 ? (
            <p className="text-xs text-gray-400">Basta rispondere bene a una domanda.</p>
          ) : null}
          {dati.modalita_domande === 'tutte' && domande.length > 1 ? (
            <p className="text-xs text-gray-400">Servono tutte le risposte giuste.</p>
          ) : null}
          {domande.map((domanda, indice) => {
            const data = risposte[domanda.id] || {};
            const scelte = new Set(data.scelte || []);
            return (
              <div key={domanda.id} className="space-y-2">
                {domanda.testo ? <p className="text-sm font-semibold text-white">{domande.length > 1 ? `${indice + 1}. ` : ''}{domanda.testo}</p> : null}
                {domanda.modalita_risposta === 'testo' ? (
                  <textarea
                    value={data.testo || ''}
                    onChange={(e) => aggiornaRisposta(domanda.id, { testo: e.target.value })}
                    rows={3}
                    className="w-full rounded-lg border border-gray-600 bg-gray-900 px-3 py-2 text-base"
                    placeholder="La tua risposta"
                  />
                ) : null}
                {domanda.modalita_risposta === 'singola' ? (domanda.opzioni || []).map((op) => (
                  <label key={op.id} className="flex min-h-11 items-center gap-3 rounded-lg border border-gray-700 px-3 py-2">
                    <input type="radio" name={`enigma-opzione-${domanda.id}`} checked={data.scelta === op.id} onChange={() => aggiornaRisposta(domanda.id, { scelta: op.id })} />
                    <span className="text-sm">{op.testo}</span>
                  </label>
                )) : null}
                {domanda.modalita_risposta === 'multipla' ? (domanda.opzioni || []).map((op) => (
                  <label key={op.id} className="flex min-h-11 items-center gap-3 rounded-lg border border-gray-700 px-3 py-2">
                    <input
                      type="checkbox"
                      checked={scelte.has(op.id)}
                      onChange={() => {
                        const next = new Set(scelte);
                        if (next.has(op.id)) next.delete(op.id);
                        else next.add(op.id);
                        aggiornaRisposta(domanda.id, { scelte: [...next] });
                      }}
                    />
                    <span className="text-sm">{op.testo}</span>
                  </label>
                )) : null}
              </div>
            );
          })}
        </div>
      ) : null}

      {dati.effetto ? (
        <div className="rounded-lg border border-fuchsia-800/70 bg-black/30 p-2">
          <p className="mb-2 text-xs uppercase tracking-wide text-fuchsia-300">Effetto del QR {dati.effetto_qr_id}</p>
          <React.Suspense fallback={<Loader className="animate-spin" />}>
            <EffettoScan
              embedded
              data={dati.effetto}
              onClose={() => {}}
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
          </React.Suspense>
        </div>
      ) : null}

      {errore ? <p className="text-sm text-red-400">{errore}</p> : null}

      <div className="space-y-2">
        {dati.stato === 'aperta' && !sequenza ? (
          <button type="button" disabled={busy} className={`${bottone} bg-emerald-700 disabled:opacity-50`} onClick={inviaDomanda}>
            {busy ? <Loader className="inline animate-spin" size={16} /> : <Check className="mr-1 inline" size={16} />} Invia risposta
          </button>
        ) : null}
        {sequenza && dati.stato === 'aperta' ? (
          <button type="button" disabled={busy} className={`${bottone} bg-emerald-700 disabled:opacity-50`} onClick={() => esegui(() => enigmaInvia(dati.sessione_id, {}, onLogout))}>
            Verifica sequenza
          </button>
        ) : null}
        {inAttivazione ? (
          <button type="button" disabled={busy} className={`${bottone} bg-fuchsia-700 disabled:opacity-50`} onClick={() => esegui(() => enigmaAttiva(dati.sessione_id, onLogout))}>
            {dati.effetto ? 'Conferma e passa al successivo' : 'Attiva il prossimo QR'}
          </button>
        ) : null}
        {sequenza && dati.cattura && dati.stato === 'aperta' ? (
          <button type="button" className={`${bottone} bg-gray-700`} onClick={() => esegui(() => enigmaChiudi(dati.sessione_id, onLogout, false))}>
            Sospendi sessione
          </button>
        ) : null}
        {inAttivazione ? (
          <button type="button" className={`${bottone} bg-gray-800 text-amber-200`} onClick={() => esegui(() => enigmaChiudi(dati.sessione_id, onLogout, true))}>
            Salta i QR rimasti
          </button>
        ) : null}
      </div>
    </div>
  );
};

export default EnigmaQrView;
