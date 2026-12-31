export const TYPES = ['Video', 'Livestream', 'Short']
export const PLURAL = { Video: 'Videos', Livestream: 'Livestreams', Short: 'Shorts' }
export const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

export const none = (n) => n === null || n === undefined
export const count = (n) => (none(n) ? '–' : Math.round(n).toLocaleString('en-US'))
export const money = (n) => (none(n) ? '–' : `$${n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`)
export const percent = (n) => (none(n) ? '–' : `${n.toFixed(2)}%`)
export const many = (n, one, more = `${one}s`) => `${count(n)} ${n === 1 ? one : more}`
export const plural = (kind) => ({ Video: 'video', Livestream: 'livestream', Short: 'Short' })[kind]
export const MEASURES = [
  { value: 'views', label: 'Views', long: 'Average views', show: count }, { value: 'watch', label: 'Watch hours', long: 'Average watch hours', show: count },
  { value: 'rev', label: 'Revenue', long: 'Average revenue', show: money }, { value: 'ctr', label: 'Click rate', long: 'Average click rate', show: percent },
]
export const short = (n) => (n >= 1000 ? `${(n / 1000).toFixed(n >= 100000 ? 0 : 1).replace('.0', '')}k` : String(Math.round(n)))

export function day(iso, year = false) {
  if (!iso) return ''
  const [y, m, d] = iso.split('-').map(Number)
  return `${MONTHS[m - 1]} ${d}${year ? `, ${y}` : ''}`
}

export const OPEN = { running: 'in progress', early: 'not final' }

/** A month on a chart's axis. The one YouTube changed its counting in says which part of it this is, and January says its year. */
export function monthName({ month, part }, since) {
  const [y, m] = month.split('-').map(Number)
  const cut = Number(since.slice(8))
  if (part) return part === 'from' ? `${MONTHS[m - 1]} ${cut}+` : `${MONTHS[m - 1]} 1-${cut - 1}`
  return m === 1 ? `Jan ${y}` : MONTHS[m - 1]
}

/** Why a month's numbers will still change, or nothing. */
export function openNote({ month, open }, read) {
  if (!open) return null
  const name = MONTHS[Number(month.slice(5)) - 1]
  return { state: open, text: open === 'running'
    ? `${name} is still running. These numbers are from ${day(read)}, and the newest uploads are still collecting views.`
    : `These numbers are from ${day(read)}, when the last uploads of ${name} were still collecting views. Your next export completes them.` }
}

/** Every year in one piece: the parts of the year YouTube changed its counting in make way for the whole of it. */
export function fullYears(list, whole) {
  if (!whole) return list
  const years = list.filter((p) => p.key !== 'new' && !p.key.startsWith(whole.label))
  return [...years, whole].sort((a, b) => b.label.localeCompare(a.label))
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

/** The labels that fit what was typed: the ones that start with it first. */
export function matching(labels, text) {
  const q = text.trim().toUpperCase()
  const starts = labels.filter((l) => l.startsWith(q))
  return q ? [...starts, ...labels.filter((l) => !l.startsWith(q) && l.includes(q))] : labels
}

/** How long an upload waits before it counts, in words. */
export const waited = (days) => (days === 7 ? 'a week' : `${days} days`)

/** Ahead of the usual one, behind it, or too close to call. Outside these limits views and watch hours agreed on nearly every past upload. */
export const howItGoes = (times) => (times >= 1.25 ? 'ahead' : times <= 0.75 ? 'behind' : 'usual')

/** How long an upload has been out. */
export function ageOf(days) {
  const hours = Math.max(1, Math.round(days * 24))
  return hours < 48 ? `${many(hours, 'hour')} old` : `${Math.floor(days)} days old`
}
export const afterDays = (list) => `${listed(list.map(String))} ${list.length === 1 && list[0] === 1 ? 'day' : 'days'}`

/** Names in a sentence: "A", "A and B", "A, B and C". */
export const listed = (names) => (names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`)

/** The range of a times-your-usual axis, in doublings. The usual is always on it, and one runaway hit can't squeeze the rest. */
export function doublings(times) {
  const logs = times.map(Math.log2)
  return [Math.max(-4, Math.floor(Math.min(-1, ...logs))), Math.min(4, Math.ceil(Math.max(1, ...logs)))]
}
export const place = (times, [low, high]) => (100 * (Math.min(high, Math.max(low, Math.log2(times))) - low)) / (high - low)

const SORTS = {
  date: (v) => v.date, title: (v) => v.title.toLowerCase(), type: (v) => v.type, ticker: (v) => v.ticker, sec: (v) => v.sec, views: (v) => v.views,
  held, engaged: (v) => v.engaged, ctr: (v) => v.ctr, imp: (v) => v.imp, subs: (v) => v.subs, rev: (v) => v.rev,
}

export function find(videos, { text = '', type = '', year = '', since = '', ticker = '', by = 'date', down = true }) {
  const q = text.trim().toLowerCase()
  const of = SORTS[by]
  return videos
    .filter((v) => (!q || v.title.toLowerCase().includes(q) || v.ticker.toLowerCase().includes(q)) && (!type || v.type === type) &&
      (!year || v.date.startsWith(year)) && (!since || v.date >= since) && (!ticker || v.ticker === ticker))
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

// ---------- why a video did what it did ----------

/** What watch hours are made of, in the order it happens. */
export const PARTS = [['shown', 'Shown'], ['clicked', 'Clicked'], ['stayed', 'Stayed']]
const POOR = { clicked: 'Few clicked', stayed: 'People left early', shown: 'Shown too little', sec: 'Shorter than usual' }
const GOOD = { clicked: 'More clicked', stayed: 'People stayed longer', shown: 'YouTube showed it more', sec: 'Longer than usual' }

export function reason(v, kind) {
  if (v.how === 'usual') return 'About as usual'
  if (kind === 'Livestream' && v.why[0] === 'sec') return v.how === 'poor' ? 'You were live for less time' : 'You were live longer'
  const said = v.why.map((w) => (v.how === 'poor' ? POOR : GOOD)[w])
  if (!said.length) return v.how === 'poor' ? 'A bit less of everything' : 'A bit more of everything'
  return said.length > 1 ? `${said[0]}, and ${said[1][0].toLowerCase()}${said[1].slice(1)}` : said[0]
}

/** Whether a video belongs under a filter: one of the reasons it fell short, or that it did well. */
export const fits = (v, only) => only === 'all' || (only === 'good' ? v.how === 'good' : v.how === 'poor' && v.why.includes(only))

// ---------- where viewers leave ----------

/** A share as a whole percentage. */
export const part = (n) => (none(n) ? '–' : `${Math.round(n * 100)}%`)

/** A line through every value. */
export const curvePath = (values, x, y) => values.map((n, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(n).toFixed(1)}`).join('')
