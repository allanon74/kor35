import React, { useState, useEffect } from 'react';
import { useCharacter } from '../CharacterContext';
import { getStatisticheList, staffCreateInfusione, staffUpdateInfusione, getBodySlots, getMattoniAura, staffGetAbilitaListAll } from '../../api';
import CharacteristicInline from './inlines/CharacteristicInline';
import StatBaseInline from './inlines/StatBaseInline';
import StatModInline from './inlines/StatModInline';
import MultiSelectBodySlots from './MultiSelectBodySlots';
import RichTextEditor from '../RichTextEditor';
import EditorSaveActions from './EditorSaveActions';
import StaffMinigiocoQrSection from './StaffMinigiocoQrSection';
import FormulaBuilderModal from './FormulaBuilderModal';
import SearchableSelect from './SearchableSelect';
import CatalogoAccademiaFlags from './CatalogoAccademiaFlags';
import ActivationCostInline from './inlines/ActivationCostInline';
import SezioniCondizionaliEditor from './inlines/SezioniCondizionaliEditor';
import { staffEditorShellClass, StaffEditorHeader } from '../../staff/StaffToolShell';
import { etichettaMattone, paletteAuraId } from '../../lib/paletteMattoni';
import { AbilitaConferiteEditor, BonusContestoEditor } from './inlines/BonusContestoEditor';
import {
  bonusContestualiCompleti,
  normalizzaAbilitaConferite,
  normalizzaBonusContestuali,
  serializeAbilitaConferite,
  serializeBonusContestuali,
} from '../../lib/bonusContesto';
import { caratteristichePersonaggio } from '../../lib/caratteristicheScheda';
import { messaggioErroreEditorTecnica } from '../../lib/bozzaPropostaStaff';

const InfusioneEditor = ({ onBack, onCancel, onSave, onSaveDraft, onLogout, initialData = null }) => {
  const { punteggiList } = useCharacter();
  const [statsOptions, setStatsOptions] = useState([]);
  const allBodySlots = getBodySlots();
  
  // FIX: Unione corretta con defaults per evitare 'undefined' su array mancanti
  const defaultData = {
    nome: '', testo: '', formula_attacco: '',
    aura_richiesta: null, aura_infusione: null,
    tipo_risultato: 'POT', is_pesante: false, non_acquistabile: false,
    escluso_negozio_ufficiale: false, non_vendibile: false,
    statistica_cariche: null, metodo_ricarica: '',
    costo_ricarica_crediti: 0, durata_attivazione: 0,
    slot_corpo_permessi: '', 
    componenti: [],
    statistiche_base: [],
    modificatori: [],
    costi_attivazione: [],
    sezioni_condizionali: [],
    bonus_caratteristica_contestuali: [],
    abilita_conferite: [],
  };

  const [formData, setFormData] = useState({
    ...defaultData,
    ...initialData,
    sezioni_condizionali: initialData?.sezioni_condizionali || [],
    bonus_caratteristica_contestuali: normalizzaBonusContestuali(initialData?.bonus_caratteristica_contestuali),
    abilita_conferite: normalizzaAbilitaConferite(initialData?.abilita_conferite),
  });
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState({ type: 'success', message: '' });
  const [isFormulaBuilderOpen, setIsFormulaBuilderOpen] = useState(false);
  const [mattoneOptions, setMattoneOptions] = useState([]);
  const [abilitaOptions, setAbilitaOptions] = useState([]);

  // Alias per chiusura
  const handleClose = onCancel || onBack;

  const hasChargesData = !!(
    formData.statistica_cariche || 
    formData.costo_ricarica_crediti > 0 || 
    formData.durata_attivazione > 0 || 
    (formData.metodo_ricarica && formData.metodo_ricarica !== '')
  );
  const [isChargesOpen, setIsChargesOpen] = useState(hasChargesData);

  useEffect(() => {
    getStatisticheList(onLogout).then(setStatsOptions);
    staffGetAbilitaListAll(onLogout).then((rows) => setAbilitaOptions(rows || [])).catch(() => setAbilitaOptions([]));
  }, [onLogout]);

  const auraRichiestaId = formData.aura_richiesta?.id || formData.aura_richiesta || null;
  const auraInfusioneId = formData.aura_infusione?.id || formData.aura_infusione || null;
  const primaria = (punteggiList || []).find((p) => String(p.id) === String(auraRichiestaId)) || null;
  const paletteId = paletteAuraId({
    isInfusion: true,
    primaria,
    secondariaId: auraInfusioneId,
  });

  useEffect(() => {
    if (!paletteId) {
      setMattoneOptions([]);
      return undefined;
    }
    let attivo = true;
    getMattoniAura(paletteId)
      .then(({ mattoni }) => {
        if (!attivo) return;
        setMattoneOptions((mattoni || []).map((mattone) => {
          const caratteristica = mattone.caratteristica_associata || {};
          return {
            id: caratteristica.id,
            nome: etichettaMattone(mattone.nome, caratteristica.sigla),
            sigla: caratteristica.sigla,
            tipo: 'CA',
          };
        }).filter((opt) => opt.id));
      })
      .catch(() => {
        if (attivo) setMattoneOptions([]);
      });
    return () => {
      attivo = false;
    };
  }, [paletteId]);

  const opzioniComponenti = (() => {
    const byId = new Map((mattoneOptions || []).filter((opt) => opt.id).map((opt) => [String(opt.id), opt]));
    (formData.componenti || []).forEach((row) => {
      const id = row?.caratteristica?.id || row?.caratteristica;
      if (!id || byId.has(String(id))) return;
      const nota = (punteggiList || []).find((p) => String(p.id) === String(id));
      byId.set(String(id), {
        id,
        nome: nota ? etichettaMattone(nota.nome, nota.sigla) : `Caratteristica ${id}`,
        sigla: nota?.sigla,
        tipo: 'CA',
      });
    });
    return [...byId.values()];
  })();

  const updateInline = (key, index, field, value) => {
    const newList = [...(formData[key] || [])];
    if (index === -1 && key === 'statistiche_base') {
      const exists = newList.find(it => (it.statistica?.id || it.statistica) === value.statId);
      if (!exists) newList.push({ statistica: value.statId, valore_base: value.value });
    } else {
      newList[index] = { ...newList[index], [field]: value };
    }
    setFormData({ ...formData, [key]: newList });
  };

  const handleSave = async (mode = 'save_close') => {
    try {
      setSaving(true);
      if (!bonusContestualiCompleti(formData.bonus_caratteristica_contestuali)) {
        setStatus({ type: 'warning', message: 'Ogni bonus contestuale deve valere per almeno un ambito.' });
        return;
      }
      // 1. DEDUPLICAZIONE MODIFICATORI
      const modsMap = new Map();
      (formData.modificatori || []).forEach(mod => {
        const sId = mod.statistica?.id || mod.statistica;
        if (sId) {
          modsMap.set(sId, { 
            ...mod, 
            statistica: sId,
            valore: Number.parseFloat(mod.valore) || 0,
            id: undefined 
          });
        }
      });

      // 2. DEDUPLICAZIONE STATISTICHE BASE
      const baseMap = new Map();
      (formData.statistiche_base || []).forEach(sb => {
        const sId = sb.statistica?.id || sb.statistica;
        if (sId) {
          baseMap.set(sId, { 
            statistica: sId, 
            valore_base: sb.valore_base,
            id: undefined 
          });
        }
      });

      const costiMap = new Map();
      (formData.costi_attivazione || []).forEach((row) => {
        const sId = row.statistica?.id || row.statistica;
        const costo = parseInt(row.costo ?? 1, 10) || 1;
        if (sId && costo > 0) {
          costiMap.set(sId, { statistica: sId, costo, id: undefined });
        }
      });

      const sezioni = (formData.sezioni_condizionali || []).map((sez, idx) => ({
        ordine: idx,
        testo: sez.testo || '',
        condizioni: sez.condizioni && typeof sez.condizioni === 'object' ? sez.condizioni : { operator: 'AND', requisiti: [] },
        statistiche_base: (sez.statistiche_base || [])
          .map((sb) => {
            const sId = sb.statistica?.id || sb.statistica;
            if (!sId) return null;
            return { statistica: sId, valore_base: Number(sb.valore_base) || 0 };
          })
          .filter(Boolean),
        modificatori: (sez.modificatori || [])
          .map((mod) => {
            const sId = mod.statistica?.id || mod.statistica;
            if (!sId) return null;
            return {
              statistica: sId,
              valore: Number.parseFloat(mod.valore) || 0,
              tipo_modificatore: mod.tipo_modificatore || 'ADD',
              solo_oggetto_ospitante: !!mod.solo_oggetto_ospitante,
            };
          })
          .filter(Boolean),
      }));

      const dataToSend = { 
        ...formData,
        statistica_cariche: formData.statistica_cariche?.id || formData.statistica_cariche || null,
        aura_richiesta: formData.aura_richiesta?.id || formData.aura_richiesta || null,
        aura_infusione: formData.aura_infusione?.id || formData.aura_infusione || null,
        modificatori: Array.from(modsMap.values()),
        statistiche_base: Array.from(baseMap.values()),
        costi_attivazione: Array.from(costiMap.values()),
        sezioni_condizionali: sezioni,
        bonus_caratteristica_contestuali: serializeBonusContestuali(formData.bonus_caratteristica_contestuali),
        abilita_conferite: serializeAbilitaConferite(formData.abilita_conferite),
      };

      if (mode === 'save_draft') {
        await onSaveDraft(dataToSend);
        setStatus({ type: 'success', message: 'Bozza salvata sulla proposta. Non è acquistabile e si riapre solo da qui.' });
        return;
      }
      
      if (onSave) {
        // APPROVAL MODE
        await onSave(dataToSend);
      } else {
        // STANDARD MODE
        const isSaveAsNew = mode === 'save_as_new';
        const isExisting = !!formData.id && !isSaveAsNew;
        const saved = isExisting
          ? await staffUpdateInfusione(formData.id, dataToSend, onLogout)
          : await staffCreateInfusione(dataToSend, onLogout);
        const recordName = saved?.nome || dataToSend.nome || 'Record';
        if (mode === 'save_as_new') setStatus({ type: 'success', message: `Nuovo record "${recordName}" inserito.` });
        if (mode === 'save_continue') setStatus({ type: 'success', message: `"${recordName}" salvato.` });
        if (mode === 'save_new_blank') {
          setFormData({ ...defaultData });
          setIsChargesOpen(false);
          setStatus({ type: 'success', message: `"${recordName}" salvato. Pronto per un nuovo inserimento.` });
        }
        if (mode === 'save_close' && handleClose) handleClose();
        if (mode !== 'save_close' && mode !== 'save_new_blank' && saved?.id) {
          setFormData((prev) => ({ ...prev, ...saved }));
        }
      }
    } catch (e) {
      console.error(e);
      setStatus(messaggioErroreEditorTecnica(e, 'Controlla i dati.'));
    } finally {
      setSaving(false);
    }
  };

  const currentCaricheId = formData.statistica_cariche?.id || formData.statistica_cariche;

  const handleApplyFormulaBuilder = ({ statsByParam, formulaText, customText, controlledParams, formulaBuilderSelezioni }) => {
    const controlledSet = new Set(controlledParams || []);
    const byParam = new Map((statsOptions || []).map((s) => [s.parametro, s]));
    const current = formData.statistiche_base || [];
    const kept = current.filter((item) => {
      const statId = item.statistica?.id || item.statistica;
      const stat = (statsOptions || []).find((s) => String(s.id) === String(statId));
      return !(stat?.parametro && controlledSet.has(stat.parametro));
    });

    const fromBuilder = Object.entries(statsByParam || {})
      .filter(([param, value]) => byParam.get(param) && Number(value) > 0)
      .map(([param, value]) => ({ statistica: byParam.get(param).id, valore_base: Number(value) }));

    const mergedFormula = [formulaText, customText].filter(Boolean).join(' ').trim();
    setFormData((prev) => ({
      ...prev,
      formula_attacco: mergedFormula,
      statistiche_base: [...kept, ...fromBuilder],
      formula_builder_selezioni: formulaBuilderSelezioni || {},
    }));
  };

  return (
    <div className={`${staffEditorShellClass} max-w-7xl`}>
      
      {/* HEADER */}
      <StaffEditorHeader
        title={formData.id ? `Editing: ${formData.nome}` : 'Nuova Infusione'}
        titleClassName="text-indigo-400"
        actions={(
          <EditorSaveActions
            onSave={() => handleSave('save_close')}
            onSaveAndContinue={onSave ? null : () => handleSave('save_continue')}
            onSaveAsNew={onSave || !formData.id ? null : () => handleSave('save_as_new')}
            onSaveAndNew={onSave ? null : () => handleSave('save_new_blank')}
            onSaveDraft={onSaveDraft ? () => handleSave('save_draft') : null}
            onCancel={handleClose}
            saving={saving}
            saveLabel={onSave ? 'Approva e crea' : 'Salva tecnica'}
            statusMessage={status.message}
            statusType={status.type}
          />
        )}
      />

      {/* 2. IDENTITÀ, AURE E FORMULA */}
      <div className="bg-gray-900/40 p-3 sm:p-5 rounded-xl border border-gray-700/50 shadow-inner space-y-5 min-w-0">
        
        {/* RIGA 1: AURE */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Select 
            label="Aura Richiesta (Requisito)" 
            value={formData.aura_richiesta?.id || formData.aura_richiesta} 
            options={punteggiList.filter(p => p.tipo === 'AU')} 
            onChange={v => setFormData({...formData, aura_richiesta: v ? parseInt(v, 10) : null})} 
          />
          <Select 
            label="Aura Infusione (Occupazione Slot)" 
            value={formData.aura_infusione?.id || formData.aura_infusione} 
            options={punteggiList.filter(p => p.tipo === 'AU')} 
            onChange={v => setFormData({...formData, aura_infusione: v ? parseInt(v, 10) : null})} 
          />
        </div>

        {/* RIGA 2: Formula Attacco */}
        <div className="bg-indigo-500/5 p-3 rounded-lg border border-indigo-500/20">
            <Input label="Formula Attacco (Parametri e Dadi)" placeholder="es. @for + 1d10 + @potenza_materia" value={formData.formula_attacco} onChange={v => setFormData({...formData, formula_attacco: v})} />
            <div className="mt-2 flex justify-stretch sm:justify-end">
              <button
                type="button"
                onClick={() => setIsFormulaBuilderOpen(true)}
                className="w-full sm:w-auto min-h-11 px-3 py-2 rounded bg-indigo-700 hover:bg-indigo-600 text-xs font-bold uppercase tracking-wide"
              >
                Costruisci formula
              </button>
            </div>
        </div>
        
        {/* RIGA 3: Nome, Tipo e Flag */}
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div className="md:col-span-2">
            <Input label="Nome Infusione" value={formData.nome} onChange={v => setFormData({...formData, nome: v})} />
          </div>
          <Select label="Tipo Risultato" value={formData.tipo_risultato} 
                  options={[{id: 'POT', nome: 'Potenziamento'}, {id: 'AUM', nome: 'Aumento Corporeo'}]} 
                  onChange={v => setFormData({...formData, tipo_risultato: v})} />
          <div className="flex items-center gap-3 pt-6 justify-start sm:justify-center bg-black/20 rounded-lg px-3 min-h-11">
              <input type="checkbox" className="w-5 h-5 rounded accent-indigo-500 cursor-pointer" id="is_pesante" checked={formData.is_pesante} onChange={e => setFormData({...formData, is_pesante: e.target.checked})} />
              <label htmlFor="is_pesante" className="text-[10px] font-black uppercase text-gray-400 tracking-widest cursor-pointer">Oggetto Pesante</label>
          </div>
        </div>
        <div className="space-y-2">
          <label className="text-[10px] font-black uppercase text-gray-400 tracking-widest cursor-pointer flex items-center gap-2 justify-start sm:justify-end min-h-11">
            <input
              type="checkbox"
              className="w-4 h-4 rounded accent-indigo-500 cursor-pointer"
              checked={!!formData.non_acquistabile}
              onChange={(e) => setFormData({ ...formData, non_acquistabile: e.target.checked })}
            />
            Non acquistabile (tab Accademia)
          </label>
          <CatalogoAccademiaFlags formData={formData} setFormData={setFormData} syncTecnicaNonAcquistabile />
        </div>
      </div>

      {/* 3. DESCRIZIONE */}
      <RichTextEditor label="Descrizione Narrativa e Tecnica" value={formData.testo} onChange={v => setFormData({...formData, testo: v})} />

      {/* 4. SLOT CORPOREI */}
      {formData.tipo_risultato === 'AUM' && (
        <div className="animate-in fade-in slide-in-from-top-2 duration-300">
            <MultiSelectBodySlots value={formData.slot_corpo_permessi} allSlots={allBodySlots} onChange={v => setFormData({...formData, slot_corpo_permessi: v})} />
        </div>
      )}

      {/* 5. SEZIONE CARICHE */}
      <div className="border border-indigo-500/20 rounded-xl min-w-0 shadow-lg">
        <button type="button" onClick={() => setIsChargesOpen(!isChargesOpen)} className="w-full flex justify-between items-center gap-2 p-3 sm:p-4 bg-indigo-900/20 hover:bg-indigo-900/30 transition-colors min-h-11">
          <h3 className="text-xs font-black uppercase tracking-widest text-indigo-300 text-left break-words">{isChargesOpen ? '▼' : '▶'} Gestione Cariche e Ricarica</h3>
          <span className="text-[9px] text-indigo-500 uppercase shrink-0">{isChargesOpen ? 'Chiudi' : 'Espandi'}</span>
        </button>
        {isChargesOpen && (
          <div className="p-3 sm:p-5 bg-indigo-900/5 space-y-4 border-t border-indigo-500/10 animate-in slide-in-from-top-2 duration-200 min-w-0">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
                <Select label="Statistica Cariche" value={currentCaricheId} options={statsOptions} onChange={v => setFormData({...formData, statistica_cariche: v ? parseInt(v, 10) : null})} />
                <Input label="Costo ricarica completa (CR)" type="number" value={formData.costo_ricarica_crediti} onChange={v => setFormData({...formData, costo_ricarica_crediti: v})} />
                <Input label="Durata Attivazione (sec)" type="number" value={formData.durata_attivazione} onChange={v => setFormData({...formData, durata_attivazione: v})} />
            </div>
            <RichTextEditor label="Metodo e Note di Ricarica" value={formData.metodo_ricarica} onChange={v => setFormData({...formData, metodo_ricarica: v})} />
            <ActivationCostInline
              items={formData.costi_attivazione || []}
              options={statsOptions}
              onAdd={() => setFormData({
                ...formData,
                costi_attivazione: [...(formData.costi_attivazione || []), { statistica: null, costo: 1 }],
              })}
              onChange={(i, field, value) => {
                const list = [...(formData.costi_attivazione || [])];
                list[i] = { ...list[i], [field]: value };
                setFormData({ ...formData, costi_attivazione: list });
              }}
              onRemove={(i) => setFormData({
                ...formData,
                costi_attivazione: (formData.costi_attivazione || []).filter((_, idx) => idx !== i),
              })}
            />
          </div>
        )}
      </div>

      {/* 6. COMPONENTI: in DB la caratteristica, a video il mattone dell'aura palette */}
      {!paletteId && primaria ? (
        <p className="text-[11px] text-amber-300/90">
          Scegli l&apos;aura di infusione per vedere i mattoni (magica, sacra, arcana, psionica).
        </p>
      ) : null}
      <CharacteristicInline 
        items={formData.componenti || []} 
        options={opzioniComponenti}
        onAdd={() => setFormData({...formData, componenti: [...(formData.componenti || []), {caratteristica:'', valore:1}]})}
        onChange={(i, f, v) => updateInline('componenti', i, f, v)}
        onRemove={(i) => setFormData({...formData, componenti: formData.componenti.filter((_, idx) => idx !== i)})}
      />

      {/* 7. STATISTICHE BASE */}
      <StatBaseInline 
        items={formData.statistiche_base || []} 
        options={statsOptions} 
        onChange={(i, f, v) => updateInline('statistiche_base', i, f, v)} 
      />

      {/* 8. MODIFICATORI */}
      <StatModInline 
        items={formData.modificatori || []} 
        options={statsOptions}
        auraOptions={punteggiList.filter(p => p.tipo === 'AU')}
        elementOptions={punteggiList.filter(p => p.tipo === 'EL')}
        showSoloOggettoOspitante
        onAdd={() => setFormData({...formData, modificatori: [...(formData.modificatori || []), {statistica: null, valore: 0, tipo_modificatore:'ADD', usa_limitazione_aura: false, limit_a_aure: [], usa_limitazione_elemento: false, limit_a_elementi: [], usa_condizione_text: false, condizione_text: '', solo_oggetto_ospitante: false}]})}
        onChange={(i, f, v) => updateInline('modificatori', i, f, v)}
        onRemove={(i) => setFormData({...formData, modificatori: formData.modificatori.filter((_, idx) => idx !== i)})}
      />

      <SezioniCondizionaliEditor
        items={formData.sezioni_condizionali || []}
        statsOptions={statsOptions}
        onLogout={onLogout}
        onChange={(sezioni_condizionali) => setFormData({ ...formData, sezioni_condizionali })}
      />

      <BonusContestoEditor
        rows={formData.bonus_caratteristica_contestuali || []}
        onChange={(bonus_caratteristica_contestuali) => setFormData({ ...formData, bonus_caratteristica_contestuali })}
        caratteristiche={caratteristichePersonaggio(punteggiList)}
        aure={(punteggiList || []).filter((p) => p.tipo === 'AU')}
      />
      <AbilitaConferiteEditor
        rows={formData.abilita_conferite || []}
        onChange={(abilita_conferite) => setFormData({ ...formData, abilita_conferite })}
        abilitaOptions={abilitaOptions}
      />

      <StaffMinigiocoQrSection qrcodeId={formData.qrcode_id} onLogout={onLogout} />

      <FormulaBuilderModal
        open={isFormulaBuilderOpen}
        onClose={() => setIsFormulaBuilderOpen(false)}
        onApply={handleApplyFormulaBuilder}
        onLogout={onLogout}
        statsOptions={statsOptions}
        statisticheBase={formData.statistiche_base || []}
        formulaValue={formData.formula_attacco}
        entityName={formData.nome}
        defaultFormulaType="attack"
        savedSelections={formData.formula_builder_selezioni}
        savedFormulaType={formData.formula_builder_selezioni?.formula_type}
      />
    </div>
  );
};

const Input = ({ label, value, onChange, type="text", placeholder="" }) => (
  <div className="w-full text-left">
    <label className="text-[10px] text-gray-500 uppercase font-black block mb-1 tracking-tighter">{label}</label>
    <input type={type} placeholder={placeholder} className="w-full min-h-11 bg-gray-950 p-2 rounded border border-gray-700 text-sm text-white focus:border-indigo-500 outline-none shadow-inner" value={value || ""} onChange={e => onChange(e.target.value)} />
  </div>
);

const Select = ({ label, value, options, onChange }) => (
  <div className="w-full text-left">
    <label className="text-[10px] text-gray-500 uppercase font-black block mb-1 tracking-tighter">{label}</label>
    <SearchableSelect
      options={options}
      value={value ? String(value) : ''}
      onChange={onChange}
      placeholder="- SELEZIONA -"
    />
  </div>
);

export default InfusioneEditor;