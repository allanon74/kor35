/**
 * @vitest-environment jsdom
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, createElement } from 'react';
import { createRoot } from 'react-dom/client';
import CreditiPropostaScelta from './CreditiPropostaScelta';

function mount(element) {
  const host = document.createElement('div');
  document.body.appendChild(host);
  const root = createRoot(host);
  act(() => {
    root.render(element);
  });
  return {
    unmount() {
      act(() => root.unmount());
      host.remove();
    },
  };
}

function bottone(etichetta) {
  return [...document.body.querySelectorAll('button')].find((button) => button.textContent.includes(etichetta));
}

describe('CreditiPropostaScelta', () => {
  afterEach(() => {
    document.body.innerHTML = '';
  });

  it('mostra il passivo e le tre azioni, con lo scarto in evidenza', () => {
    const onScarta = vi.fn();
    const onBozza = vi.fn();
    const onPassivo = vi.fn();
    const onContinua = vi.fn();
    const view = mount(createElement(CreditiPropostaScelta, {
      open: true,
      nomePersonaggio: 'Ada',
      costo: '200',
      posseduti: '40',
      passivo: '160',
      onScarta,
      onBozza,
      onPassivo,
      onContinua,
    }));

    expect(document.body.textContent).toContain('Ada ha 40 CR');
    expect(document.body.textContent).toContain('ne servono 200');
    expect(document.body.textContent).toContain('Ne mancano 160');
    expect(document.body.textContent).toContain('cancella il lavoro fatto in questa compilazione');

    const scarta = bottone('Scarta le modifiche');
    expect(scarta.className).toContain('bg-red-700');
    act(() => {
      scarta.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    expect(onScarta).toHaveBeenCalledOnce();

    act(() => {
      bottone('Salva bozza').dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    expect(onBozza).toHaveBeenCalledOnce();

    act(() => {
      bottone('Assegna in passivo').dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    expect(onPassivo).toHaveBeenCalledOnce();

    act(() => {
      bottone('Torna alla compilazione').dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    expect(onContinua).toHaveBeenCalledOnce();

    view.unmount();
  });
});
