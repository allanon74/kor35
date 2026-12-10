/** Bozza staff e blocco crediti sull'approvazione di una proposta tecnica. */

export function haBozzaStaff(proposta) {
  if (!proposta) return false;
  if (proposta.ha_bozza_staff) return true;
  const raw = proposta.bozza_staff;
  return raw != null && typeof raw === 'object' && !Array.isArray(raw);
}

export function datiEditorDaProposta(proposta, staffNotes = '') {
  const p = proposta || {};
  const cleanComponenti = (p.componenti || []).map((c) => ({
    caratteristica: (c.caratteristica && typeof c.caratteristica === 'object')
      ? c.caratteristica.id
      : c.caratteristica,
    valore: c.valore,
  }));
  const base = {
    nome: p.nome,
    descrizione: p.descrizione,
    testo: p.descrizione,
    aura_richiesta: (p.aura && typeof p.aura === 'object') ? p.aura.id : p.aura,
    livello: p.livello,
    liv: p.livello_proposto || p.livello || 1,
    mattoni_generici: p.mattoni_generici || 0,
    componenti: cleanComponenti,
    prerequisiti: p.prerequisiti || '',
    svolgimento: p.svolgimento || '',
    effetto: p.effetto || '',
    note_staff: staffNotes,
  };
  const bozza = haBozzaStaff(p) && p.bozza_staff && typeof p.bozza_staff === 'object' && !Array.isArray(p.bozza_staff)
    ? p.bozza_staff
    : null;
  if (!bozza) return base;
  return { ...base, ...bozza, note_staff: staffNotes };
}

export function creditiInsufficientiDaErrore(error) {
  const data = error?.data || error?.response?.data;
  if (!data || data.code !== 'crediti_insufficienti') return null;
  return {
    costo: data.costo_richiesto,
    posseduti: data.crediti_posseduti,
    passivo: data.passivo,
    message: data.error || '',
  };
}

export function messaggioErroreEditorTecnica(error, fallback = 'Errore sconosciuto') {
  if (creditiInsufficientiDaErrore(error)) {
    return { type: 'warning', message: 'Crediti insufficienti: scegli come procedere.' };
  }
  return { type: 'error', message: `Errore salvataggio: ${error?.message || fallback}` };
}
