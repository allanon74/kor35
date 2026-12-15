import React, { useCallback, useEffect, useState } from 'react';
import { StaffFullscreenEditor, StaffToolShell, staffPageTitleClass, staffPrimaryBtnClass, staffSecondaryBtnClass } from '../../staff/StaffToolShell';
import StaffQrTab from '../StaffQrTab';
import StaffQrBadge from './StaffQrBadge';
import ConfirmDialog from './ConfirmDialog';
import QrAssociationConflictBody from './QrAssociationConflictBody';
import { useStaffQrAssociation } from '../../hooks/useStaffQrAssociation';
import { unwrapStaffList } from '../../utils/staffMinigiocoDefaults';
import {
  staffCercaCatalogoEnigma,
  staffCercaQrEnigma,
  staffCreateEnigma,
  staffDeleteEnigma,
  staffGetEnigma,
  staffGetEnigmi,
  staffUpdateEnigma,
} from '../../api';

const inputClass = 'w-full min-h-11 rounded-lg border border-gray-600 bg-gray-900 px-3 py-2 text-sm';

const vuoto = () => ({
  nome: '',
  testo: '',
  testo_successo: '',
  testo_fallimento: '',
  tipo: 'domanda',
  modalita_risposta: 'singola',
  ordine_rilevante: true,
  modalita_soluzione: 'esatta',
  soglia_parziale: 3,
  extra: 'fallisce',
  missione_id: null,
  missione_titolo: '',
  opzioni: [{ testo: '', corretta: true }, { testo: '', corretta: false }],
  risposte: [''],
  pezzi: [],
  premi: [],
});

const EnigmiManager = ({ onLogout }) => {
  const [items, setItems] = useState([]);
  const [editing, setEditing] = useState(null);
  const [msg, setMsg] = useState('');
  const [loading, setLoading] = useState(true);
  const [qrQuery, setQrQuery] = useState('');
  const [qrTipo, setQrTipo] = useState('');
  const [qrHits, setQrHits] = useState([]);
  const [catKind, setCatKind] = useState('oggetto_base');
  const [catQuery, setCatQuery] = useState('');
  const [catHits, setCatHits] = useState([]);
  const [taskQuery, setTaskQuery] = useState('');
  const [taskHits, setTaskHits] = useState([]);
  const [scanning, setScanning] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await staffGetEnigmi(onLogout);
      setItems(unwrapStaffList(data));
    } catch (e) {
      setMsg(e.message || 'Errore caricamento');
    } finally {
      setLoading(false);
    }
  }, [onLogout]);

  useEffect(() => { load(); }, [load]);

  const associazione = useStaffQrAssociation({
    onLogout,
    onReload: async () => {
      if (!editing?.id) return;
      const full = await staffGetEnigma(editing.id, onLogout);
      setEditing((prev) => ({ ...prev, ...full }));
      load();
    },
  });

  const apri = async (row) => {
    setMsg('');
    if (!row) {
      setEditing(vuoto());
      return;
    }
    const full = await staffGetEnigma(row.id, onLogout);
    setEditing({
      ...vuoto(),
      ...full,
      opzioni: full.opzioni?.length ? full.opzioni : vuoto().opzioni,
      risposte: full.risposte?.length ? full.risposte : [''],
      pezzi: full.pezzi || [],
      premi: full.premi || [],
    });
  };

  const salva = async () => {
    if (!editing) return;
    const payload = {
      nome: editing.nome,
      testo: editing.testo,
      testo_successo: editing.testo_successo,
      testo_fallimento: editing.testo_fallimento,
      tipo: editing.tipo,
      modalita_risposta: editing.modalita_risposta,
      ordine_rilevante: editing.ordine_rilevante,
      modalita_soluzione: editing.modalita_soluzione,
      soglia_parziale: Number(editing.soglia_parziale) || null,
      extra: editing.extra,
      missione_id: editing.missione_id,
      opzioni: editing.opzioni,
      risposte: (editing.risposte || []).map((r) => (typeof r === 'string' ? r : r.testo)).filter(Boolean),
      pezzi: editing.pezzi,
      premi: editing.premi,
    };
    try {
      const saved = editing.id
        ? await staffUpdateEnigma(editing.id, payload, onLogout)
        : await staffCreateEnigma(payload, onLogout);
      setEditing({ ...vuoto(), ...saved, opzioni: saved.opzioni?.length ? saved.opzioni : vuoto().opzioni, risposte: saved.risposte?.length ? saved.risposte : [''] });
      setMsg('Salvato.');
      load();
    } catch (e) {
      const detail = e.data?.error || e.message || 'Errore salvataggio';
      setMsg(typeof detail === 'string' ? detail : JSON.stringify(detail));
    }
  };

  const cercaQr = async () => {
    try {
      const rows = await staffCercaQrEnigma(qrQuery, qrTipo, onLogout);
      setQrHits(Array.isArray(rows) ? rows : []);
    } catch (e) {
      setMsg(e.message || 'Ricerca QR fallita');
    }
  };

  const aggiungiPezzo = (row) => {
    setEditing((prev) => {
      if (prev.pezzi.some((p) => p.qr_code_id === row.id)) return prev;
      return { ...prev, pezzi: [...prev.pezzi, { qr_code_id: row.id, etichetta: row.etichetta || row.id }] };
    });
  };

  const cercaCatalogo = async () => {
    try {
      const rows = await staffCercaCatalogoEnigma(catKind, catQuery, onLogout);
      setCatHits(Array.isArray(rows) ? rows : []);
    } catch (e) {
      setMsg(e.message || 'Ricerca fallita');
    }
  };

  const aggiungiPremio = (row) => {
    const premio = { tipo: row.kind, nome: row.nome };
    if (row.kind === 'oggetto_base') premio.oggetto_base_id = row.id;
    if (row.kind === 'tessitura') premio.tessitura_id = row.id;
    if (row.kind === 'cerimoniale') premio.cerimoniale_id = row.id;
    if (row.kind === 'infusione') premio.infusione_id = row.id;
    setEditing((prev) => ({ ...prev, premi: [...prev.premi, premio] }));
  };

  const cercaTask = async () => {
    try {
      const rows = await staffCercaCatalogoEnigma('missione', taskQuery, onLogout);
      setTaskHits(Array.isArray(rows) ? rows : []);
    } catch (e) {
      setMsg(e.message || 'Ricerca task fallita');
    }
  };

  return (
    <StaffToolShell>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 className={staffPageTitleClass}>QR — Enigmi</h2>
        <button type="button" className={staffPrimaryBtnClass} onClick={() => apri(null)}>Nuovo</button>
      </div>
      <p className="mb-4 text-sm text-gray-400">
        Un enigma è un QR: la scansione apre la risoluzione. Domanda oppure sequenza di altri QR.
        Il confronto del testo ignora maiuscole, accenti e caratteri che non sono lettere o numeri.
      </p>
      {msg ? <p className="mb-3 text-sm text-amber-300">{msg}</p> : null}
      {loading ? <p className="text-gray-400">Caricamento…</p> : (
        <ul className="divide-y divide-gray-800 rounded-xl border border-gray-700">
          {items.map((row) => (
            <li key={row.id} className="flex flex-wrap items-center gap-2 p-3">
              <StaffQrBadge hasQr={row.has_qrcode} />
              <div className="min-w-0 flex-1">
                <div className="font-semibold">{row.nome}</div>
                <div className="text-xs text-gray-500">{row.tipo}{row.qrcode_id ? ` · QR ${row.qrcode_id}` : ''}</div>
              </div>
              <button type="button" className={staffSecondaryBtnClass} onClick={() => apri(row)}>Apri</button>
              <button
                type="button"
                className="min-h-11 rounded-lg px-3 text-sm text-red-300"
                onClick={async () => {
                  if (!window.confirm('Eliminare questo enigma?')) return;
                  await staffDeleteEnigma(row.id, onLogout);
                  load();
                }}
              >
                Elimina
              </button>
            </li>
          ))}
          {items.length === 0 ? <li className="p-4 text-sm text-gray-500">Nessun enigma.</li> : null}
        </ul>
      )}

      <StaffFullscreenEditor open={Boolean(editing)} onBack={() => setEditing(null)} backLabel="Torna agli enigmi">
        {editing ? (
          <div className="mx-auto max-w-3xl space-y-4 pb-16">
            <label className="block text-sm">Nome
              <input className={inputClass} value={editing.nome} onChange={(e) => setEditing({ ...editing, nome: e.target.value })} />
            </label>
            <label className="block text-sm">Testo mostrato al giocatore
              <textarea className={inputClass} rows={5} value={editing.testo || ''} onChange={(e) => setEditing({ ...editing, testo: e.target.value })} />
            </label>
            <label className="block text-sm">Testo se la soluzione è giusta
              <textarea className={inputClass} rows={3} value={editing.testo_successo || ''} onChange={(e) => setEditing({ ...editing, testo_successo: e.target.value })} />
            </label>
            <label className="block text-sm">Testo se è sbagliata
              <textarea className={inputClass} rows={2} value={editing.testo_fallimento || ''} onChange={(e) => setEditing({ ...editing, testo_fallimento: e.target.value })} />
            </label>
            <label className="block text-sm">Tipo
              <select className={inputClass} value={editing.tipo} onChange={(e) => setEditing({ ...editing, tipo: e.target.value })}>
                <option value="domanda">Domanda</option>
                <option value="sequenza">Sequenza</option>
              </select>
            </label>

            {editing.tipo === 'domanda' ? (
              <div className="space-y-3 rounded-xl border border-gray-700 p-3">
                <label className="block text-sm">Risposta
                  <select className={inputClass} value={editing.modalita_risposta} onChange={(e) => setEditing({ ...editing, modalita_risposta: e.target.value })}>
                    <option value="singola">Singola</option>
                    <option value="multipla">Multipla</option>
                    <option value="testo">Testo libero</option>
                  </select>
                </label>
                {editing.modalita_risposta === 'testo' ? (
                  <div className="space-y-2">
                    <p className="text-xs text-gray-400">Più risposte accettate. Maiuscole, accenti e simboli non contano. ß vale s.</p>
                    {(editing.risposte || ['']).map((risposta, i) => (
                      <input
                        key={i}
                        className={inputClass}
                        value={risposta}
                        placeholder={`Risposta ${i + 1}`}
                        onChange={(e) => {
                          const risposte = [...editing.risposte];
                          risposte[i] = e.target.value;
                          setEditing({ ...editing, risposte });
                        }}
                      />
                    ))}
                    <button type="button" className={staffSecondaryBtnClass} onClick={() => setEditing({ ...editing, risposte: [...editing.risposte, ''] })}>Altra risposta</button>
                  </div>
                ) : (
                  <div className="space-y-2">
                    <p className="text-xs text-gray-400">
                      {editing.modalita_risposta === 'singola'
                        ? 'Una sola opzione è quella giusta.'
                        : 'Puoi marcarne più di una, oppure nessuna: in quel caso la risposta giusta è non selezionarne.'}
                    </p>
                    {editing.opzioni.map((op, i) => (
                      <div key={i} className="flex flex-wrap items-center gap-2">
                        <input
                          className={`${inputClass} min-w-0 flex-1`}
                          value={op.testo}
                          placeholder={`Opzione ${i + 1}`}
                          onChange={(e) => {
                            const opzioni = editing.opzioni.map((row, j) => (j === i ? { ...row, testo: e.target.value } : row));
                            setEditing({ ...editing, opzioni });
                          }}
                        />
                        <label className="flex min-h-11 items-center gap-2 text-xs">
                          <input
                            type={editing.modalita_risposta === 'singola' ? 'radio' : 'checkbox'}
                            name="corretta"
                            checked={Boolean(op.corretta)}
                            onChange={() => {
                              const opzioni = editing.opzioni.map((row, j) => {
                                if (editing.modalita_risposta === 'singola') return { ...row, corretta: j === i };
                                if (j !== i) return row;
                                return { ...row, corretta: !row.corretta };
                              });
                              setEditing({ ...editing, opzioni });
                            }}
                          />
                          Corretta
                        </label>
                      </div>
                    ))}
                    <button type="button" className={staffSecondaryBtnClass} onClick={() => setEditing({ ...editing, opzioni: [...editing.opzioni, { testo: '', corretta: false }] })}>Altra opzione</button>
                  </div>
                )}
              </div>
            ) : (
              <div className="space-y-3 rounded-xl border border-gray-700 p-3">
                <label className="flex min-h-11 items-center gap-2 text-sm">
                  <input type="checkbox" checked={editing.ordine_rilevante} onChange={(e) => setEditing({ ...editing, ordine_rilevante: e.target.checked })} />
                  L&apos;ordine è rilevante
                </label>
                <label className="block text-sm">Soluzione
                  <select className={inputClass} value={editing.modalita_soluzione} onChange={(e) => setEditing({ ...editing, modalita_soluzione: e.target.value })}>
                    <option value="esatta">Esatta: tutti i QR scelti e solo quelli</option>
                    <option value="parziale">Parziale: almeno N tra quelli scelti</option>
                  </select>
                </label>
                {editing.modalita_soluzione === 'parziale' ? (
                  <label className="block text-sm">Quanti, almeno
                    <input type="number" min={1} className={inputClass} value={editing.soglia_parziale} onChange={(e) => setEditing({ ...editing, soglia_parziale: e.target.value })} />
                  </label>
                ) : null}
                <label className="block text-sm">QR che non sono nella soluzione
                  <select className={inputClass} value={editing.extra} onChange={(e) => setEditing({ ...editing, extra: e.target.value })}>
                    <option value="fallisce">Fanno fallire l&apos;enigma</option>
                    <option value="ignora">Non vengono calcolati</option>
                  </select>
                </label>
                <div className="flex flex-wrap gap-2">
                  <input className={`${inputClass} min-w-0 flex-1`} placeholder="Cerca QR per id, nome o testo" value={qrQuery} onChange={(e) => setQrQuery(e.target.value)} />
                  <select className={`${inputClass} sm:w-40`} value={qrTipo} onChange={(e) => setQrTipo(e.target.value)}>
                    <option value="">Tutti i tipi</option>
                    <option value="manifesto">Manifesto</option>
                    <option value="testo">Con testo</option>
                    <option value="oggetto">Oggetto</option>
                    <option value="tessitura">Tessitura</option>
                    <option value="infusione">Infusione</option>
                    <option value="cerimoniale">Cerimoniale</option>
                    <option value="nodo">Nodo</option>
                    <option value="negozio">Negozio</option>
                    <option value="trappola">Trappola</option>
                    <option value="serie">Serie</option>
                    <option value="inventario">Inventario</option>
                    <option value="enigma">Enigma</option>
                  </select>
                  <button type="button" className={staffSecondaryBtnClass} onClick={cercaQr}>Cerca</button>
                </div>
                <ul className="max-h-48 space-y-1 overflow-y-auto">
                  {qrHits.map((row) => (
                    <li key={row.id}>
                      <button type="button" className="w-full min-h-11 rounded-lg px-2 text-left text-sm hover:bg-gray-800" onClick={() => aggiungiPezzo(row)}>
                        <span className="font-mono text-fuchsia-300">{row.id}</span> · {row.etichetta}
                      </button>
                    </li>
                  ))}
                </ul>
                <ol className="space-y-1">
                  {editing.pezzi.map((p, i) => (
                    <li key={p.qr_code_id} className="flex items-center gap-2 text-sm">
                      <span className="w-5 text-gray-500">{i + 1}</span>
                      <span className="min-w-0 flex-1">{p.etichetta} <span className="font-mono text-xs text-gray-500">{p.qr_code_id}</span></span>
                      <button type="button" className="min-h-11 px-2" onClick={() => {
                        const pezzi = [...editing.pezzi];
                        if (i === 0) return;
                        [pezzi[i - 1], pezzi[i]] = [pezzi[i], pezzi[i - 1]];
                        setEditing({ ...editing, pezzi });
                      }}>Su</button>
                      <button type="button" className="min-h-11 px-2 text-red-300" onClick={() => setEditing({ ...editing, pezzi: editing.pezzi.filter((row) => row.qr_code_id !== p.qr_code_id) })}>Togli</button>
                    </li>
                  ))}
                </ol>
                <p className="text-xs text-gray-500">Almeno tre QR. Il QR scatenante, quello che apre l&apos;enigma, non va in questo elenco.</p>
              </div>
            )}

            <div className="space-y-2 rounded-xl border border-gray-700 p-3">
              <p className="text-sm font-bold">Premi alla soluzione</p>
              <div className="flex flex-wrap gap-2">
                <select className={`${inputClass} sm:w-44`} value={catKind} onChange={(e) => setCatKind(e.target.value)}>
                  <option value="oggetto_base">Oggetto</option>
                  <option value="tessitura">Tessitura</option>
                  <option value="cerimoniale">Cerimoniale</option>
                  <option value="infusione">Infusione</option>
                </select>
                <input className={`${inputClass} min-w-0 flex-1`} placeholder="Cerca per nome" value={catQuery} onChange={(e) => setCatQuery(e.target.value)} />
                <button type="button" className={staffSecondaryBtnClass} onClick={cercaCatalogo}>Cerca</button>
              </div>
              <ul className="max-h-40 space-y-1 overflow-y-auto">
                {catHits.map((row) => (
                  <li key={`${row.kind}-${row.id}`}>
                    <button type="button" className="w-full min-h-11 rounded px-2 text-left text-sm hover:bg-gray-800" onClick={() => aggiungiPremio(row)}>{row.nome}</button>
                  </li>
                ))}
              </ul>
              <ul className="text-sm">
                {editing.premi.map((p, i) => (
                  <li key={`${p.tipo}-${p.nome}-${i}`} className="flex items-center justify-between gap-2">
                    <span>{p.nome} <span className="text-xs text-gray-500">({p.tipo})</span></span>
                    <button type="button" className="min-h-11 text-red-300" onClick={() => setEditing({ ...editing, premi: editing.premi.filter((_, j) => j !== i) })}>Togli</button>
                  </li>
                ))}
              </ul>
              <p className="text-sm font-bold pt-2">Task da risolvere</p>
              <div className="flex flex-wrap gap-2">
                <input className={`${inputClass} min-w-0 flex-1`} placeholder="Cerca task" value={taskQuery} onChange={(e) => setTaskQuery(e.target.value)} />
                <button type="button" className={staffSecondaryBtnClass} onClick={cercaTask}>Cerca</button>
              </div>
              {editing.missione_id ? (
                <p className="text-sm text-emerald-300">
                  {editing.missione_titolo || editing.missione_id}
                  <button type="button" className="ml-2 min-h-11 text-red-300" onClick={() => setEditing({ ...editing, missione_id: null, missione_titolo: '' })}>Togli</button>
                </p>
              ) : null}
              <ul className="max-h-40 space-y-1 overflow-y-auto">
                {taskHits.map((row) => (
                  <li key={row.id}>
                    <button type="button" className="w-full min-h-11 rounded px-2 text-left text-sm hover:bg-gray-800" onClick={() => setEditing({ ...editing, missione_id: row.id, missione_titolo: row.nome })}>{row.nome}</button>
                  </li>
                ))}
              </ul>
            </div>

            {editing.id ? (
              <div className="space-y-2">
                <p className="text-sm">QR scatenante: {editing.qrcode_id || 'non collegato'}</p>
                {scanning ? (
                  <StaffQrTab
                    onLogout={onLogout}
                    onScanSuccess={(qrId) => associazione.handleQrScan(editing.id, qrId, {
                      closeScan: () => setScanning(false),
                      onMessage: setMsg,
                    })}
                  />
                ) : (
                  <button type="button" className={staffSecondaryBtnClass} onClick={() => setScanning(true)}>Associa QR scatenante</button>
                )}
                {editing.risoluzioni?.length ? (
                  <div className="text-xs text-gray-400">
                    Risolto da: {editing.risoluzioni.map((r) => r.personaggio).join(', ')}
                  </div>
                ) : null}
              </div>
            ) : (
              <p className="text-xs text-gray-500">Salva l&apos;enigma per collegare il QR che lo apre.</p>
            )}

            <button type="button" className={`${staffPrimaryBtnClass} w-full justify-center py-3`} onClick={salva}>Salva</button>
            {msg ? <p className="text-sm text-amber-300">{msg}</p> : null}
          </div>
        ) : null}
      </StaffFullscreenEditor>

      <ConfirmDialog
        open={Boolean(associazione.pendingQrConflict)}
        title="QR già associato"
        confirmLabel="Sostituisci"
        onConfirm={() => associazione.confirmConflict(setMsg)}
        onCancel={associazione.cancelConflict}
        loading={associazione.conflictLoading}
      >
        <QrAssociationConflictBody errorData={associazione.pendingQrConflict?.errorData} />
      </ConfirmDialog>
    </StaffToolShell>
  );
};

export default EnigmiManager;
