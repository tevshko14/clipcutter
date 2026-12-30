/** What Market Desk shows first: which stories are new since the day's first run or the check before, and in what order. */

const TOP = 5

export function clock(iso, day) {
  const m = /^(\d{4}-\d\d-\d\d)T(\d\d):(\d\d)/.exec(iso || '')
  if (!m) return ''
  const h = Number(m[2])
  const time = `${h % 12 || 12}:${m[3]} ${h < 12 ? 'AM' : 'PM'}`
  if (m[1] === day) return time
  const [y, mo, d] = m[1].split('-').map(Number)
  return `${new Date(y, mo - 1, d).toLocaleDateString('en-US', { weekday: 'short' })} ${time}`
}

/** The first run that brought anything. Later things are "new since" that one. */
export function firstBatch(data) {
  const used = new Set((data.stories || []).map((s) => s.batch))
  return (data.batches || []).find((b) => used.has(b.id)) || null
}

/** What came in after the day's first list. Only what really happened after it is "New". */
export const sinceFirstList = (data) => {
  const first = firstBatch(data)
  return first && { from: first.started || '', has: (batch) => batch !== first.id }
}

/** What the latest check brought, and when the check before it began, on this day or an earlier one. */
export function latestCheck(data) {
  const used = new Set((data.stories || []).flatMap((s) => [s.batch, ...(s.updates || []).map((u) => u.batch)]))
  const runs = (data.batches || []).filter((b) => used.has(b.id) || (b.finished && !b.problem && !b.slept))
  const last = runs[runs.length - 1]
  const from = runs[runs.length - 2]?.started || data.last_before || ''
  return last && from ? { from, has: (batch) => batch === last.id } : null
}

/** New, Updated, or Found later: it wasn't on the list yet, but it's from before then. Without a time it counts as new. */
export function mark(story, since) {
  if (!since) return ''
  const from = since.from.slice(0, 16)
  const fresh = (x) => since.has(x.batch) && (!from || !x.time || x.time >= from)
  const updates = story.updates || []
  if (hadBefore(story)) return ''
  if (since.has(story.batch)) return fresh(story) || updates.some(fresh) ? 'New' : 'Found later'
  return updates.some((u) => since.has(u.batch)) ? 'Updated' : ''
}

/** He had this on an earlier day, and nothing came in about it since. */
export const hadBefore = (story) => Boolean(story.again) && !(story.updates || []).length

/** When something last happened in a story: its own time, or its newest update's. */
export function lastTime(story) {
  return [story.time, ...(story.updates || []).map((u) => u.time)].filter(Boolean).sort().pop() || ''
}

const byRank = (a, b) => b.rank - a.rank || lastTime(b).localeCompare(lastTime(a))
const byTime = (a, b) => lastTime(b).localeCompare(lastTime(a)) || b.rank - a.rank

/** Stories can be narrowed to one ticker, and to the latest check, the last hours or the day itself. */
export function matches(story, { ticker = '', time = '' } = {}, day = '', now = '', check = null) {
  if (ticker && !story.tickers.includes(ticker)) return false
  if (!time) return true
  if (time === 'new') return Boolean(check) && (check.has(story.batch) || Boolean(mark(story, check)))
  const at = lastTime(story)
  if (!at) return false
  if (time === 'day') return at.slice(0, 10) === day
  const minutes = (iso) => Date.parse(`${iso.slice(0, 16)}:00Z`) / 60000
  return minutes(now) - minutes(at) <= Number(time) * 60
}

const FILLER = /^(january|february|march|april|may|june|july|august|september|october|november|december|weekly|monthly|report|data|the|for|and|of|a|m|p|am|pm|eastern|et|\d+)$/
const words = (text) => new Set(String(text).toLowerCase().match(/[a-z0-9]+/g)?.filter((w) => !FILLER.test(w)) || [])
const within = (a, b) => a.size > 0 && [...a].every((w) => b.has(w))

/** A time written into the text ("8:30 a.m. Eastern") and the text without it. Older lists have it there. */
function splitTime(what) {
  const m = /,?\s*(?:at\s+)?\b(\d{1,2})(?::(\d\d))?\s*([ap])\.?m\.?(?:\s*(?:Eastern|ET))?/i.exec(what)
  if (!m) return { time: '', what }
  const h = (Number(m[1]) % 12) + (m[3].toLowerCase() === 'p' ? 12 : 0)
  return { time: `${String(h).padStart(2, '0')}:${m[2] || '00'}`, what: (what.slice(0, m.index) + what.slice(m.index + m[0].length)).trim() }
}

/** What's on the calendar: the day itself by the clock, with results where they exist, and the dates after it. */
export function agenda(data) {
  const dates = (data.coming || []).map((c) => ({ ...c, ...(c.time ? {} : splitTime(c.what)) }))
  const reports = (data.releases || []).map((r) => ({
    what: r.name, time: (r.time || '').slice(11, 16), tickers: [], report: r.rows.some((x) => x.expected || x.actual),
    rows: r.rows.filter((x) => x.expected || x.actual), out: r.rows.some((x) => x.actual),
  }))
  const known = reports.map((r) => words(r.what))
  const rest = dates.filter((c) => c.date === data.day && !known.some((k) => within(k, words(c.what)) || within(words(c.what), k)))
  const now = data.day === data.today ? (data.now || '').slice(11, 16) : ''
  const today = [...reports, ...rest.map((c) => ({ ...c, rows: [], report: false, out: false }))]
    .map((x) => ({ ...x, past: Boolean(now && x.time && x.time <= now) }))
    .sort((a, b) => (a.time || '99').localeCompare(b.time || '99'))
  return { today, later: dates.filter((c) => c.date > data.day) }
}

/** Every ticker on the list, the most mentioned first. */
export function tickerCounts(stories) {
  const n = new Map()
  for (const s of stories || []) for (const t of s.tickers) n.set(t, (n.get(t) || 0) + 1)
  return [...n].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
}

/** Top stories are always their own block. Within each block: newest first, or most important first and by sector. */
export function arrange(data, sinceFirst, { sort = 'time', filter = {} } = {}) {
  const first = firstBatch(data)
  const check = latestCheck(data)
  const day = sinceFirstList(data)
  const latest = filter.time === 'new'
  const onlyNew = sinceFirst || latest
  const every = (data.stories || []).map((s) => ({ ...s, mark: mark(s, latest ? check : day) }))
  const all = every.filter((s) => matches(s, filter, data.day, data.now, check)).sort(byRank)
  const again = all.filter(hadBefore)
  const fresh = all.filter((s) => !hadBefore(s))
  const late = onlyNew ? fresh.filter((s) => s.mark === 'Found later') : []
  const shown = onlyNew ? fresh.filter((s) => s.mark && s.mark !== 'Found later') : fresh
  const top = shown.filter((s) => s.rank >= 6).slice(0, TOP)
  const rest = shown.filter((s) => !top.includes(s))
  if (sort === 'time') [top, rest, late].forEach((list) => list.sort(byTime))
  const count = (m) => every.filter((s) => s.mark === m).length
  return {
    first,
    shown: all.length,
    untimed: filter.time && !latest ? every.filter((s) => !lastTime(s) && matches(s, { ticker: filter.ticker })).length : 0,
    top,
    more: sort === 'time' ? rest : [],
    sectors: sort === 'time' ? [] : (data.sectors || []).map((x) => ({ ...x, stories: rest.filter((s) => s.sector === x.key) })).filter((x) => x.stories.length),
    late,
    again,
    older: onlyNew ? fresh.filter((s) => !s.mark) : [],
    added: count('New'),
    updated: count('Updated'),
    foundLater: count('Found later'),
  }
}

/** What a search found: on the day he's looking at, those that only mention it apart, and the same on other days. */
export function searchView(data, found, { sort = 'time', filter = {} } = {}) {
  const says = new Map(found.filter((x) => x.day === data.day).map((x) => [x.id, x.says]))
  const check = latestCheck(data)
  const since = filter.time === 'new' ? check : sinceFirstList(data)
  const here = (data.stories || [])
    .filter((s) => says.has(s.id) && matches(s, filter, data.day, data.now, check))
    .map((s) => ({ ...s, mark: mark(s, since), says: says.get(s.id) }))
    .sort(sort === 'time' ? byTime : byRank)
  return {
    main: here.filter((s) => !s.says),
    also: here.filter((s) => s.says),
    // A time like "last 3 hours" is about this day only.
    days: filter.time ? [] : found.filter((x) => x.day !== data.day && (!filter.ticker || x.tickers.includes(filter.ticker))),
  }
}

/** True once a run came hours after the first one: that's for the next show, so only what's new matters. */
export function laterShow(data) {
  const first = firstBatch(data)
  const last = (data.batches || []).filter((b) => b.finished).pop()
  return Boolean(first && last) && Date.parse(last.started) - Date.parse(first.started) > 3 * 3600000
}

/** Live prices, with how far each stock has moved since the day's first run. */
export function watchRows(live, before, sinceFirst) {
  const old = new Map((before?.stocks || []).map((r) => [r.symbol, r.price]))
  const rows = (live?.stocks || []).map((r) => {
    const was = old.get(r.symbol)
    return { ...r, since: was ? ((r.price - was) / was) * 100 : null }
  })
  return sinceFirst ? rows.sort((a, b) => Math.abs(b.since ?? 0) - Math.abs(a.since ?? 0)) : rows.sort((a, b) => b.pct - a.pct)
}

export function pct(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return ''
  const r = Math.round(v * 100) / 100
  return `${r > 0 ? "+" : ""}${(r || 0).toFixed(2)}%`
}

export function isoDay(from, ahead) {
  const [y, m, d] = from.split('-').map(Number)
  const t = new Date(y, m - 1, d + ahead)
  return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`
}

/** Stories that can join a video: the biggest first, by ticker or words, without the ones already in it. */
export function joinable(stories, taken, query = '') {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  return stories
    .filter((s) => !taken.includes(s.id) && words.every((w) => `${s.tickers.join(' ')} ${s.headline}`.toLowerCase().includes(w)))
    .sort(byRank)
}

/** Videos a story can still go into: not published yet, the next one up first, those without a day last. */
export function openVideos(projects) {
  return projects
    .filter((p) => !['published', 'archived'].includes(p.stage))
    .sort((a, b) => (a.target_date || '9999').localeCompare(b.target_date || '9999'))
}
