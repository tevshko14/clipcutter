/** Finding a cheat sheet by what he types, and how its prices and dates read. */

const plain = (s) => String(s || '').toLowerCase().replace(/[^a-z0-9 ]/g, '')

/** Other words for it, from the pattern the server knows it by: Alphabet, Gemini and Waymo for Google. */
const saidAs = (s) => String(s.said || '').replace(/\\b/g, ' ').replace(/ \?/g, '').replace(/\([^)]*\)|[.*\\?]/g, ' ').split(/[|\s]+/).map(plain).filter((w) => w.length > 2)

/** The sheets that fit what he typed: by ticker first, then by the start of a word in the name, then by how people say it. */
export function findSheets(sheets, typed) {
  const q = plain(typed).trim()
  if (!q) return sheets
  const score = (s) => {
    const name = plain(s.name)
    if (plain(s.key) === q || name === q) return 0
    if (plain(s.key).startsWith(q)) return 1
    if (name.split(' ').some((w) => w.startsWith(q)) || name.startsWith(q)) return 2
    if (q.length > 2 && saidAs(s).some((w) => w.startsWith(q))) return 3
    return 9
  }
  return sheets.map((s) => [score(s), s]).filter(([n]) => n < 9).sort((a, b) => a[0] - b[0]).map(([, s]) => s)
}

const money = (v) => {
  const digits = v < 10000 ? 2 : 0
  return `$${v.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })}`
}

/** "$3.38 trillion", from the "3.384T" the price service gives. */
export function worth(raw) {
  const m = /^([\d.]+)([TBM])$/.exec(raw || '')
  if (!m) return ''
  const v = Number(m[1])
  return `$${v >= 100 ? Math.round(v) : v >= 10 ? v.toFixed(1) : v.toFixed(2).replace(/0$/, '')} ${{ T: 'trillion', B: 'billion', M: 'million' }[m[2]]}`
}

export const priceText = (r) => ({
  price: money(r.price),
  after: r.after ? `${money(r.after.price)} ${r.after.when}` : '',
  rest: [r.off_high != null && (r.off_high <= -1 ? `${-r.off_high}% below its 12-month high` : 'at its 12-month high'), worth(r.worth) && `worth ${worth(r.worth)}`].filter(Boolean).join(', '),
})

/** How long a change's bar is, next to the biggest one on the sheet. */
export function barWidth(change, rows) {
  const size = (c) => Math.abs(parseFloat(String(c || '').replace(/[+,%]/g, ''))) || 0
  const most = Math.max(...rows.map((r) => size(r.change)), 1)
  return change ? Math.max(3, Math.round((size(change) / most) * 100)) : 0
}

const clock = (h, m) => `${+h % 12 || 12}:${m} ${+h < 12 ? 'AM' : 'PM'}`

/** "at 9:50 PM" on the same day, "on Saturday at 7:00 PM" after that. */
export function startsAgain(iso, today) {
  const [y, mo, d] = iso.slice(0, 10).split('-').map(Number)
  const time = clock(iso.slice(11, 13), iso.slice(14, 16))
  return iso.slice(0, 10) === today ? `at ${time}` : `on ${new Date(y, mo - 1, d).toLocaleDateString('en-US', { weekday: 'long' })} at ${time}`
}

/** "today at 9:12 PM", "Monday at 9:12 PM" within a week, "Dec 3" before that. The saved text is already Eastern time. */
export function checkedAt(iso, today) {
  const m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)/.exec(iso || '')
  if (!m) return ''
  const day = new Date(+m[1], m[2] - 1, +m[3])
  const [y, mo, d] = today.split('-').map(Number)
  const ago = Math.round((new Date(y, mo - 1, d) - day) / 86400000)
  const time = clock(m[4], m[5])
  if (ago === 0) return `today at ${time}`
  if (ago === 1) return `yesterday at ${time}`
  return ago < 7 ? `${day.toLocaleDateString('en-US', { weekday: 'long' })} at ${time}` : day.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}
