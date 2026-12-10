import { describe, expect, it } from 'vitest';
import {
  creditiInsufficientiDaErrore,
  datiEditorDaProposta,
  haBozzaStaff,
  messaggioErroreEditorTecnica,
} from './bozzaPropostaStaff';

describe('bozzaPropostaStaff', () => {
  const proposta = {
    nome: 'Soffio',
    descrizione: 'Dal giocatore',
    livello: 2,
    livello_proposto: 1,
    componenti: [{ caratteristica: { id: 7, nome: 'DES' }, valore: 2 }],
  };

  it('senza bozza usa i campi della proposta', () => {
    expect(haBozzaStaff(proposta)).toBe(false);
    const dati = datiEditorDaProposta(proposta, 'nota viva');
    expect(dati.nome).toBe('Soffio');
    expect(dati.testo).toBe('Dal giocatore');
    expect(dati.componenti).toEqual([{ caratteristica: 7, valore: 2 }]);
    expect(dati.note_staff).toBe('nota viva');
    expect(dati.formula).toBeUndefined();
  });

  it('la bozza staff sovrascrive la compilazione e tiene le note correnti', () => {
    const conBozza = {
      ...proposta,
      ha_bozza_staff: true,
      bozza_staff: {
        nome: 'Soffio rifinito',
        formula: 'Aura + 1d10',
        note_staff: 'nota vecchia nella bozza',
        componenti: [{ caratteristica: 7, valore: 3 }],
      },
    };
    expect(haBozzaStaff(conBozza)).toBe(true);
    const dati = datiEditorDaProposta(conBozza, '');
    expect(dati.nome).toBe('Soffio rifinito');
    expect(dati.formula).toBe('Aura + 1d10');
    expect(dati.componenti).toEqual([{ caratteristica: 7, valore: 3 }]);
    expect(dati.note_staff).toBe('');
  });

  it('riconosce il 400 crediti e non gli altri errori', () => {
    const gate = creditiInsufficientiDaErrore({
      data: {
        code: 'crediti_insufficienti',
        costo_richiesto: '200',
        crediti_posseduti: '40',
        passivo: '160',
        error: 'Crediti insufficienti',
      },
    });
    expect(gate).toEqual({
      costo: '200',
      posseduti: '40',
      passivo: '160',
      message: 'Crediti insufficienti',
    });
    expect(creditiInsufficientiDaErrore({ data: { error: 'altro' } })).toBeNull();
    expect(messaggioErroreEditorTecnica({ data: { code: 'crediti_insufficienti' } }).type).toBe('warning');
    expect(messaggioErroreEditorTecnica(new Error('boom')).type).toBe('error');
  });
});
