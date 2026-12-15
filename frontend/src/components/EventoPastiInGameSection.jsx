import React, { useCallback, useEffect, useState } from 'react';
import { RefreshCw, UtensilsCrossed } from 'lucide-react';
import { getEventoPastiAdesioni } from '../api';
import { RichTextViewer } from './RichTextDisplay';

function euro(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '0,00 €';
  return `${n.toLocaleString('it-IT', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;
}

function pagamentoLabel(riga) {
  if (riga.metodo_pagamento === 'ALTRO' && riga.metodo_altro) {
    return `${riga.metodo_pagamento_label}: ${riga.metodo_altro}`;
  }
  return riga.metodo_pagamento_label || riga.metodo_pagamento || '—';
}

/**
 * Riepilogo staff sull'evento: listino e adesioni con scelte, pagamento e note.
 */
export default function EventoPastiInGameSection({ evento, onLogout }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [errore, setErrore] = useState('');

  const carica = useCallback(async () => {
    if (!evento?.id) return;
    setLoading(true);
    setErrore('');
    try {
      const payload = await getEventoPastiAdesioni(evento.id, onLogout);
      setData(payload);
    } catch (e) {
      setErrore(e?.data?.detail || e?.message || 'Errore nel caricamento delle adesioni.');
    } finally {
      setLoading(false);
    }
  }, [evento?.id, onLogout]);

  useEffect(() => {
    void carica();
  }, [carica]);

  const pasti = data?.pasti || evento?.pasti_in_game || [];
  const adesioni = data?.adesioni || [];
  const attivi = data ? !!data.attivi : !!evento?.pasti_in_game_attivi;
  const testo = data?.testo ?? evento?.pasti_in_game_testo ?? '';

  return (
    <div className="border-t border-gray-800/50 pt-4 space-y-3 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-[10px] font-black text-amber-300 uppercase tracking-widest min-w-0">
          <UtensilsCrossed size={14} aria-hidden />
          <span className="break-words">Pasti in game</span>
          <span className="text-gray-500 font-bold normal-case tracking-normal">
            {attivi ? 'visibili ai giocatori' : 'non attivi'}
            {' · '}
            {data?.n_adesioni ?? adesioni.length} adesioni
          </span>
        </div>
        <button
          type="button"
          onClick={() => void carica()}
          disabled={loading}
          className="inline-flex min-h-11 items-center gap-1 rounded px-2 text-[10px] font-bold uppercase text-amber-200 hover:bg-amber-950/40 disabled:opacity-50"
        >
          <RefreshCw size={12} className={loading ? 'animate-spin' : ''} aria-hidden />
          Aggiorna
        </button>
      </div>

      {data?.paypal_raccolta_url || evento?.pasti_in_game_paypal_url ? (
        <p className="text-[11px] text-sky-200 break-all">
          Raccolta PayPal di chi organizza i pasti:{' '}
          <a
            href={data?.paypal_raccolta_url || evento.pasti_in_game_paypal_url}
            target="_blank"
            rel="noopener noreferrer"
            className="underline"
          >
            {data?.paypal_raccolta_url || evento.pasti_in_game_paypal_url}
          </a>
        </p>
      ) : (
        <p className="text-[11px] text-gray-500">
          Nessun link di raccolta PayPal. Va creata da chi organizza i pasti e incollata nell’editor.
        </p>
      )}

      {testo ? (
        <div className="text-sm text-gray-300 min-w-0 overflow-hidden rounded-lg border border-gray-800 bg-gray-950/40 p-3">
          <RichTextViewer content={testo} />
        </div>
      ) : (
        <p className="text-[11px] text-gray-500">
          Nessun testo. Listino e istruzioni si compilano dall’editor dell’evento.
        </p>
      )}

      {pasti.length > 0 ? (
        <ul className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {pasti.map((pasto) => (
            <li
              key={pasto.sync_id}
              className="rounded-lg border border-amber-900/40 bg-amber-950/20 px-3 py-2 text-xs text-amber-50 min-w-0"
            >
              <div className="flex items-baseline justify-between gap-2">
                <span className="font-bold break-words min-w-0">{pasto.nome}</span>
                <span className="shrink-0 font-mono">{euro(pasto.costo_euro)}</span>
              </div>
              <div className="mt-1 text-[10px] uppercase tracking-wide text-amber-200/80">
                {pasto.n_adesioni ?? 0} adesioni
                {pasto.attiva === false ? ' · non più selezionabile' : ''}
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-[11px] text-gray-500 italic">Nessun pasto in elenco.</p>
      )}

      {errore ? <p className="text-xs text-red-300 break-words">{errore}</p> : null}
      {loading && !data ? <p className="text-xs text-gray-400">Caricamento adesioni…</p> : null}

      {adesioni.length === 0 && data ? (
        <p className="text-[11px] text-gray-500 italic">Nessuna adesione registrata.</p>
      ) : (
        <ul className="space-y-2">
          {adesioni.map((riga) => (
            <li
              key={riga.id}
              className="rounded-lg border border-gray-800 bg-gray-950/50 p-3 space-y-2 min-w-0"
            >
              <div className="flex flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between">
                <div className="min-w-0">
                  <p className="text-sm font-bold text-white break-words">{riga.utente_nome || riga.utente_username}</p>
                  {riga.personaggi?.length ? (
                    <p className="text-[11px] text-gray-400 break-words">{riga.personaggi.join(', ')}</p>
                  ) : null}
                </div>
                <p className="text-xs font-mono text-amber-200 shrink-0">{euro(riga.totale_euro)}</p>
              </div>
              <p className="text-xs text-gray-200 break-words">
                <span className="font-semibold text-gray-400">Pagamento: </span>
                {pagamentoLabel(riga)}
              </p>
              <ul className="flex flex-wrap gap-1.5">
                {(riga.pasti || []).map((pasto) => (
                  <li
                    key={pasto.sync_id}
                    className="rounded-full border border-amber-800/60 bg-amber-950/30 px-2 py-1 text-[11px] text-amber-100 break-words"
                  >
                    {pasto.nome}
                    {pasto.attiva === false ? ' (non più in elenco)' : ''}
                    {' · '}
                    {euro(pasto.costo_euro)}
                  </li>
                ))}
              </ul>
              {riga.note ? (
                <p className="text-xs text-gray-300 whitespace-pre-wrap break-words">
                  <span className="font-semibold text-gray-400">Note: </span>
                  {riga.note}
                </p>
              ) : (
                <p className="text-[11px] text-gray-500">Nessuna nota.</p>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
