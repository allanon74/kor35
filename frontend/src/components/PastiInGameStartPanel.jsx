import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { UtensilsCrossed } from 'lucide-react';
import {
  annullaAdesionePastiInGame,
  getPastiInGameMiei,
  salvaAdesionePastiInGame,
} from '../api';
import { RichTextViewer } from './RichTextDisplay';
import { linkRaccoltaConQuota, raccoltaPaypalMe } from '../lib/paypalRaccolta';

const METODI = [
  { id: 'PAYPAL', label: 'Raccolta PayPal' },
  { id: 'CONTANTI', label: 'Contanti all’evento' },
  { id: 'ALTRO', label: 'Altro' },
];

function euro(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '0,00 €';
  return `${n.toLocaleString('it-IT', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;
}

function RaccoltaPayPal({ url, importo }) {
  const link = linkRaccoltaConQuota(url, importo);
  if (!link) {
    return (
      <p className="text-sm text-amber-100/90 break-words">
        Chi organizza i pasti non ha ancora inserito il link della raccolta PayPal.
        Puoi registrare l’adesione e versare quando il link compare, oppure scegliere un altro metodo.
      </p>
    );
  }
  if (!(Number(importo) > 0)) {
    return (
      <p className="text-sm text-amber-100/90 break-words">
        Seleziona i pasti: la quota da versare sulla raccolta è la somma dei costi.
      </p>
    );
  }
  const paypalMe = raccoltaPaypalMe(link);
  return (
    <div className="space-y-2 rounded-lg border border-sky-800/50 bg-sky-950/30 p-3">
      <p className="text-sm text-sky-50 break-words">
        La quota di {euro(importo)} si versa sulla raccolta PayPal di chi organizza i pasti.
      </p>
      <a
        href={link}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex min-h-11 items-center justify-center rounded-lg bg-sky-600 px-4 text-sm font-black uppercase text-white hover:bg-sky-500"
      >
        Apri la raccolta PayPal
      </a>
      <p className="text-xs text-sky-100/80 break-words">
        {paypalMe
          ? 'PayPal.Me si apre con questo importo già impostato.'
          : `Nella raccolta inserisci esattamente ${euro(importo)}.`}
      </p>
    </div>
  );
}

function SchedaEvento({ evento, disclaimer, onLogout, onSaved }) {
  const adesione = evento.adesione;
  const [selezionati, setSelezionati] = useState(() => adesione?.pasto_sync_ids || []);
  const [metodo, setMetodo] = useState(adesione?.metodo_pagamento || 'PAYPAL');
  const [metodoAltro, setMetodoAltro] = useState(adesione?.metodo_altro || '');
  const [note, setNote] = useState(adesione?.note || '');
  const [busy, setBusy] = useState(false);
  const [errore, setErrore] = useState('');
  const [ok, setOk] = useState('');

  useEffect(() => {
    setSelezionati(adesione?.pasto_sync_ids || []);
    setMetodo(adesione?.metodo_pagamento || 'PAYPAL');
    setMetodoAltro(adesione?.metodo_altro || '');
    setNote(adesione?.note || '');
  }, [adesione]);

  const pasti = Array.isArray(evento.pasti) ? evento.pasti : [];
  const totale = useMemo(() => {
    const scelti = new Set(selezionati);
    return pasti.reduce((sum, pasto) => {
      if (!scelti.has(pasto.sync_id)) return sum;
      return sum + (Number(pasto.costo_euro) || 0);
    }, 0);
  }, [pasti, selezionati]);

  const pastiNonPiuAttivi = (adesione?.pasti || []).filter((p) => p.attiva === false);

  const toggle = (syncId) => {
    setSelezionati((prev) => (
      prev.includes(syncId) ? prev.filter((id) => id !== syncId) : [...prev, syncId]
    ));
    setOk('');
  };

  const salva = async () => {
    setErrore('');
    setOk('');
    if (selezionati.length === 0) {
      setErrore('Seleziona almeno un pasto.');
      return;
    }
    if (metodo === 'ALTRO' && !metodoAltro.trim()) {
      setErrore('Specifica il metodo di pagamento nel campo «Altro».');
      return;
    }
    setBusy(true);
    try {
      const aggiornato = await salvaAdesionePastiInGame({
        evento_id: evento.evento_id,
        pasto_sync_ids: selezionati,
        metodo_pagamento: metodo,
        metodo_altro: metodo === 'ALTRO' ? metodoAltro.trim() : '',
        note,
      }, onLogout);
      onSaved?.(aggiornato);
      setOk('Adesione registrata.');
    } catch (e) {
      const msg = e?.data?.detail || e?.message || 'Salvataggio non riuscito.';
      setErrore(typeof msg === 'string' ? msg : 'Salvataggio non riuscito.');
    } finally {
      setBusy(false);
    }
  };

  const annulla = async () => {
    if (!adesione) return;
    if (!window.confirm('Annullare l’adesione ai pasti di questo evento?')) return;
    setBusy(true);
    setErrore('');
    setOk('');
    try {
      await annullaAdesionePastiInGame(evento.evento_id, onLogout);
      onSaved?.({ ...evento, adesione: null });
      setSelezionati([]);
      setNote('');
      setMetodoAltro('');
      setOk('Adesione annullata.');
    } catch (e) {
      const msg = e?.data?.detail || e?.message || 'Annullamento non riuscito.';
      setErrore(typeof msg === 'string' ? msg : 'Annullamento non riuscito.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <article className="rounded-xl border border-amber-900/50 bg-gray-900/60 p-4 space-y-4 min-w-0">
      <header className="min-w-0">
        <h3 className="text-base font-black text-amber-100 break-words">{evento.titolo}</h3>
        {adesione ? (
          <p className="mt-1 text-xs font-semibold text-emerald-300">Sei registrato ai pasti.</p>
        ) : (
          <p className="mt-1 text-xs text-gray-400">L’adesione è facoltativa.</p>
        )}
      </header>

      <div className="rounded-lg border border-amber-700/50 bg-amber-950/40 p-3 text-xs leading-relaxed text-amber-50 whitespace-pre-line break-words">
        {disclaimer}
      </div>

      {evento.testo ? (
        <div className="text-sm text-gray-200 min-w-0 overflow-hidden">
          <RichTextViewer content={evento.testo} />
        </div>
      ) : null}

      {pastiNonPiuAttivi.length > 0 ? (
        <p className="text-xs text-amber-200 break-words">
          Non più in elenco:
          {' '}
          {pastiNonPiuAttivi.map((p) => p.nome).join(', ')}
          . Al prossimo salvataggio queste voci escono dalla tua adesione.
        </p>
      ) : null}

      <fieldset className="space-y-2 min-w-0" disabled={busy}>
        <legend className="text-[10px] font-black uppercase tracking-widest text-amber-300">
          Pasti a cui aderisci
        </legend>
        {pasti.length === 0 ? (
          <p className="text-sm text-gray-400">Nessun pasto disponibile al momento.</p>
        ) : pasti.map((pasto) => {
          const checked = selezionati.includes(pasto.sync_id);
          return (
            <label
              key={pasto.sync_id}
              className={`flex min-h-11 items-center gap-3 rounded-lg border px-3 py-2 cursor-pointer ${
                checked
                  ? 'border-amber-500/60 bg-amber-950/40 text-amber-50'
                  : 'border-gray-700 bg-gray-950/40 text-gray-200'
              }`}
            >
              <input
                type="checkbox"
                className="h-4 w-4 shrink-0 rounded border-gray-500 text-amber-500 focus:ring-amber-500"
                checked={checked}
                onChange={() => toggle(pasto.sync_id)}
              />
              <span className="min-w-0 flex-1 break-words text-sm font-semibold">{pasto.nome}</span>
              <span className="shrink-0 text-sm font-mono text-amber-200">{euro(pasto.costo_euro)}</span>
            </label>
          );
        })}
        <p className="text-sm font-bold text-amber-100">
          Rimborso selezionato: {euro(totale)}
        </p>
      </fieldset>

      <fieldset className="space-y-2" disabled={busy}>
        <legend className="text-[10px] font-black uppercase tracking-widest text-amber-300">
          Pagamento
        </legend>
        {METODI.map((voce) => (
          <label key={voce.id} className="flex min-h-11 items-center gap-3 text-sm text-gray-100 cursor-pointer">
            <input
              type="radio"
              name={`pagamento-pasti-${evento.evento_id}`}
              className="h-4 w-4 shrink-0 text-amber-500 focus:ring-amber-500"
              checked={metodo === voce.id}
              onChange={() => {
                setMetodo(voce.id);
                setOk('');
              }}
            />
            <span className="break-words">{voce.label}</span>
          </label>
        ))}
        {metodo === 'ALTRO' ? (
          <input
            type="text"
            maxLength={200}
            value={metodoAltro}
            onChange={(e) => setMetodoAltro(e.target.value)}
            placeholder="Specifica il metodo"
            className="w-full min-h-11 rounded-lg border border-gray-600 bg-gray-950 px-3 text-sm text-white"
            aria-label="Specifica il metodo di pagamento"
          />
        ) : null}
        {metodo === 'PAYPAL' ? (
          <RaccoltaPayPal url={evento.paypal_raccolta_url} importo={totale} />
        ) : null}
      </fieldset>

      <label className="block space-y-1">
        <span className="text-[10px] font-black uppercase tracking-widest text-amber-300">
          Note
        </span>
        <textarea
          value={note}
          onChange={(e) => setNote(e.target.value)}
          rows={4}
          maxLength={4000}
          placeholder="Allergie, intolleranze o altre indicazioni"
          className="w-full rounded-lg border border-gray-600 bg-gray-950 px-3 py-2 text-sm text-white"
        />
      </label>

      {errore ? <p className="text-sm text-red-300 break-words">{errore}</p> : null}
      {ok ? <p className="text-sm text-emerald-300">{ok}</p> : null}

      <div className="flex flex-col gap-2 sm:flex-row">
        <button
          type="button"
          onClick={salva}
          disabled={busy || pasti.length === 0}
          className="min-h-11 flex-1 rounded-lg bg-amber-600 px-4 text-sm font-black uppercase text-gray-950 hover:bg-amber-500 disabled:opacity-50"
        >
          {busy ? 'Salvataggio…' : adesione ? 'Aggiorna adesione' : 'Registra adesione'}
        </button>
        {adesione ? (
          <button
            type="button"
            onClick={annulla}
            disabled={busy}
            className="min-h-11 rounded-lg border border-gray-600 px-4 text-sm font-bold text-gray-200 hover:bg-gray-800 disabled:opacity-50"
          >
            Annulla adesione
          </button>
        ) : null}
      </div>
    </article>
  );
}

/**
 * Pagina iniziale: pasti in game per gli eventi a cui il giocatore è iscritto.
 */
export default function PastiInGameStartPanel({ onLogout }) {
  const [loading, setLoading] = useState(true);
  const [errore, setErrore] = useState('');
  const [data, setData] = useState(null);

  const carica = useCallback(async () => {
    setLoading(true);
    setErrore('');
    try {
      const payload = await getPastiInGameMiei(onLogout);
      setData(payload && typeof payload === 'object' ? payload : null);
    } catch (e) {
      setData(null);
      setErrore(e?.message || 'Errore nel caricamento dei pasti.');
    } finally {
      setLoading(false);
    }
  }, [onLogout]);

  useEffect(() => {
    void carica();
  }, [carica]);

  const eventi = Array.isArray(data?.eventi) ? data.eventi : [];
  if (!loading && !errore && eventi.length === 0) return null;

  const onSaved = (aggiornato) => {
    if (!aggiornato?.evento_id) return;
    setData((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        eventi: (prev.eventi || []).map((ev) => (
          ev.evento_id === aggiornato.evento_id ? { ...ev, ...aggiornato } : ev
        )),
      };
    });
  };

  return (
    <section className="rounded-xl border border-amber-800/60 bg-gray-800 p-4 md:p-5 space-y-4 min-w-0">
      <div className="flex items-center gap-2 min-w-0">
        <UtensilsCrossed className="text-amber-300 shrink-0" size={20} aria-hidden />
        <h2 className="text-lg font-black text-amber-200">Pasti in game</h2>
      </div>
      {loading ? <p className="text-sm text-gray-400">Caricamento…</p> : null}
      {errore ? <p className="text-sm text-red-300 break-words">{errore}</p> : null}
      {eventi.map((evento) => (
        <SchedaEvento
          key={evento.evento_id}
          evento={evento}
          disclaimer={data?.disclaimer || ''}
          onLogout={onLogout}
          onSaved={onSaved}
        />
      ))}
    </section>
  );
}
