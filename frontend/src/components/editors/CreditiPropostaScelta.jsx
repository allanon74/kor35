import { createPortal } from 'react-dom';

function testoCrediti(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value ?? '0');
  return n.toLocaleString('it-IT', { maximumFractionDigits: 2 });
}

/**
 * Scelta dello staff quando il propositore non copre il costo di creazione.
 * Il dialogo resta sopra l'editor: tornare alla compilazione non perde i campi.
 */
const CreditiPropostaScelta = ({
  open = false,
  nomePersonaggio = 'Il personaggio',
  costo,
  posseduti,
  passivo,
  loading = false,
  onContinua,
  onScarta,
  onBozza,
  onPassivo,
}) => {
  if (!open) return null;

  const dialog = (
    <div
      className="fixed inset-0 z-[12000] overflow-y-auto overscroll-contain bg-black/75"
      role="dialog"
      aria-modal="true"
      aria-labelledby="crediti-proposta-titolo"
    >
      <div className="flex min-h-full items-end sm:items-center justify-center p-0 sm:p-4">
        <div className="w-full max-w-lg bg-gray-900 border border-gray-700 rounded-t-2xl sm:rounded-xl shadow-2xl min-w-0">
          <div className="p-4 sm:p-5 border-b border-gray-700 space-y-3">
            <h3 id="crediti-proposta-titolo" className="text-white font-bold text-lg break-words">
              Crediti insufficienti
            </h3>
            <p className="text-sm text-gray-300 break-words">
              {nomePersonaggio} ha {testoCrediti(posseduti)} CR. Per creare la tecnica ne servono {testoCrediti(costo)}. Ne mancano {testoCrediti(passivo)}.
            </p>
            <p className="text-sm text-red-300 bg-red-950/50 border border-red-700/60 rounded-lg px-3 py-2 break-words">
              Scartare le modifiche cancella il lavoro fatto in questa compilazione. La proposta resta in valutazione.
            </p>
          </div>
          <div className="p-4 sm:p-5 flex flex-col gap-2 pb-[max(1rem,var(--kor-safe-bottom))] sm:pb-5">
            <button
              type="button"
              onClick={onContinua}
              disabled={loading}
              className="min-h-11 w-full px-4 py-2 bg-gray-700 hover:bg-gray-600 rounded-lg text-sm font-bold text-white disabled:opacity-60"
            >
              Torna alla compilazione
            </button>
            <button
              type="button"
              onClick={onScarta}
              disabled={loading}
              className="min-h-11 w-full px-4 py-2 bg-red-700 hover:bg-red-600 rounded-lg text-sm font-bold text-white disabled:opacity-60"
            >
              Scarta le modifiche
            </button>
            <button
              type="button"
              onClick={onPassivo}
              disabled={loading}
              className="min-h-11 w-full px-4 py-2 bg-emerald-800 hover:bg-emerald-700 rounded-lg text-sm font-bold text-white disabled:opacity-60"
            >
              Assegna in passivo
            </button>
            <button
              type="button"
              onClick={onBozza}
              disabled={loading}
              className="min-h-11 w-full px-4 py-2 bg-amber-600 hover:bg-amber-500 rounded-lg text-sm font-black text-white disabled:opacity-60"
            >
              {loading ? 'Attendere...' : 'Salva bozza'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );

  if (typeof document === 'undefined') return dialog;
  return createPortal(dialog, document.body);
};

export default CreditiPropostaScelta;
