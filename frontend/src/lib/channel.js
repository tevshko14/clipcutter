export const TYPES = ['Video', 'Livestream', 'Short']
export const PLURAL = { Video: 'Videos', Livestream: 'Livestreams', Short: 'Shorts' }
export const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

const none = (n) => n === null || n === undefined
export const count = (n) => (none(n) ? '–' : Math.round(n).toLocaleString('en-US'))
export const money = (n) => (none(n) ? '–' : `$${n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`)
export const percent = (n) => (none(n) ? '–' : `${n.toFixed(2)}%`)
export const many = (n, one, more = `${one}s`) => `${count(n)} ${n === 1 ? one : more}`
export const short = (n) => (n >= 1000 ? `${(n / 1000).toFixed(n >= 100000 ? 0 : 1).replace('.0', '')}k` : String(Math.round(n)))

export function day(iso, year = false) {
  if (!iso) return ''
  const [y, m, d] = iso.split('-').map(Number)
  return `${MONTHS[m - 1]} ${d}${year ? `, ${y}` : ''}`
}

const two = (n) => String(n).padStart(2, '0')
export function length(sec) {
  const min = Math.floor(sec / 60)
  return min >= 60 ? `${Math.floor(min / 60)}:${two(min % 60)}:${two(sec % 60)}` : `${min}:${two(sec % 60)}`
}

/** Average minutes one view lasted. */
export const held = (v) => (!none(v.watch) && v.views ? (v.watch * 60) / v.views : null)

/** A new video that can be saved: labels sure or approved, and its numbers fine or accepted. The app checks the same again. */
export const ready = (n) => Boolean(n.type && n.ticker) && (n.ok || (n.sure.type && n.sure.ticker)) && (!n.why || n.use === true)

/** What "To check" shows, from what waits. */
export function sort(draft) {
  const auto = [], ask = []
  for (const n of draft.new) (n.sure.type && n.sure.ticker && !n.why ? auto : ask).push(n)
  const open = ask.filter((n) => !ready(n) && n.use !== false)
  const add = draft.new.filter(ready).length
  const settled = draft.held.filter((h) => h.use !== null).length
  const leftOut = draft.new.filter((n) => n.why && n.use === false).length
  return {
    auto, ask, open,
    suggested: ask.filter((n) => !n.ok && !n.why && n.type && n.ticker),
    add,
    update: draft.changed.length + draft.held.filter((h) => h.use === true).length,
    canSave: add + draft.changed.length + settled + leftOut > 0,
    waiting: open.length + draft.held.length - settled,
  }
}

const SORTS = {
  date: (v) => v.date, title: (v) => v.title.toLowerCase(), type: (v) => v.type, ticker: (v) => v.ticker, sec: (v) => v.sec, views: (v) => v.views,
  held, ctr: (v) => v.ctr, imp: (v) => v.imp, subs: (v) => v.subs, rev: (v) => v.rev,
}

export function find(videos, { text = '', type = '', year = '', ticker = '', by = 'date', down = true }) {
  const q = text.trim().toLowerCase()
  const of = SORTS[by]
  return videos
    .filter((v) => (!q || v.title.toLowerCase().includes(q) || v.ticker.toLowerCase().includes(q)) && (!type || v.type === type) &&
      (!year || v.date.startsWith(year)) && (!ticker || v.ticker === ticker))
    .sort((a, b) => {
      const x = of(a), y = of(b)
      if (none(x) || none(y)) return none(x) === none(y) ? 0 : none(x) ? 1 : -1 // a missing number is always last
      return (x < y ? -1 : x > y ? 1 : 0) * (down ? -1 : 1)
    })
}

/** Round numbers for a chart's axis, up to the first one that reaches the highest value. */
export function steps(highest) {
  if (!(highest > 0)) return [0, 1]
  const size = 10 ** Math.floor(Math.log10(highest / 4))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * size).find((s) => s >= highest / 4)
  const out = [0]
  while (out[out.length - 1] < highest) out.push(Number((out.length * step).toPrecision(12)))
  return out
}
