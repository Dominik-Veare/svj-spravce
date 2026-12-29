/** Společné formátování pro obrazovky (česky). */
export const fmtDate = (iso) => (iso ? String(iso).slice(0, 10).split('-').reverse().map(Number).join('. ') : '—');
export const fmtCzk = (n) => Number(n ?? 0).toLocaleString('cs-CZ', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
/** Celé koruny bez haléřů, jinak vždy dvě místa (3 522,50). */
export const fmtNum = (n) => {
  const v = Math.round((Number(n) || 0) * 100) / 100;
  const digits = Number.isInteger(v) ? 0 : 2;
  return v.toLocaleString('cs-CZ', { minimumFractionDigits: digits, maximumFractionDigits: digits });
};
export const plural = (n, one, few, many) => (n === 1 ? one : n >= 2 && n <= 4 ? few : many);
