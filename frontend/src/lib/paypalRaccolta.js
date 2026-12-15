/**
 * Link della raccolta PayPal di chi organizza i pasti.
 * PayPal.Me riceve l'importo della quota nel percorso; un Pool si apre così com'è.
 * Allineato a normalizza_link_raccolta_paypal / link_raccolta_con_quota nel backend.
 */

export function linkRaccoltaConQuota(url, importo) {
  const base = String(url || '').trim();
  if (!base) return '';
  const n = Number(importo);
  const quota = Number.isFinite(n) && n > 0 ? n.toFixed(2) : '';
  let parsed;
  try {
    parsed = new URL(base);
  } catch {
    return base;
  }
  const host = parsed.hostname.toLowerCase();
  if ((host === 'paypal.me' || host === 'www.paypal.me') && quota) {
    const username = parsed.pathname.split('/').filter(Boolean)[0];
    if (!username) return base;
    return `https://paypal.me/${username}/${quota}EUR`;
  }
  return base;
}

export function raccoltaPaypalMe(url) {
  return String(url || '').includes('://paypal.me/') || String(url || '').includes('://www.paypal.me/');
}
