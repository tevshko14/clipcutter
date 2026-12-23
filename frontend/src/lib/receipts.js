const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "2026-12-05" as "Dec 5, 2026". */
export function shortDay(day) {
  const m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(day || '')
  return m ? `${MONTHS[m[2] - 1]} ${Number(m[3])}, ${m[1]}` : day || ''
}

/** What the stock did since, the same way for a good call and a bad one. */
export function sinceText(pct) {
  if (typeof pct !== 'number') return 'Too recent'
  if (Math.abs(pct) < 0.05) return 'Flat since'
  return `${pct > 0 ? 'Up' : 'Down'} ${Math.abs(pct)}% since`
}
