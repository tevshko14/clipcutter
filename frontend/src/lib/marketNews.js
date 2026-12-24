/** What Market Desk shows first: which stories are new since the day's first run, and in what order. */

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

export function mark(story, first) {
  if (!first) return ''
  if (story.batch !== first.id) return 'New'
  return (story.updates || []).some((u) => u.batch !== first.id) ? 'Updated' : ''
}

const byRank = (a, b) => b.rank - a.rank || String(b.time).localeCompare(String(a.time))

export function arrange(data, sinceFirst) {
  const first = firstBatch(data)
  const all = (data.stories || []).map((s) => ({ ...s, mark: mark(s, first) })).sort(byRank)
  const shown = sinceFirst ? all.filter((s) => s.mark) : all
  const top = shown.filter((s) => s.rank >= 6).slice(0, TOP)
  const rest = shown.filter((s) => !top.includes(s))
  return {
    first,
    top,
    sectors: (data.sectors || []).map((x) => ({ ...x, stories: rest.filter((s) => s.sector === x.key) })).filter((x) => x.stories.length),
    older: sinceFirst ? all.filter((s) => !s.mark) : [],
    added: all.filter((s) => s.mark === 'New').length,
    updated: all.filter((s) => s.mark === 'Updated').length,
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
