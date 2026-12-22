/** Cards saved without a ticker hold one of these words instead. They aren't tickers. */
const PLACEHOLDERS = new Set(['VIDEO', 'VID', 'NEW'])

export function realTicker(ticker) {
  const sym = String(ticker || '').trim().toUpperCase()
  return PLACEHOLDERS.has(sym) ? '' : sym
}
