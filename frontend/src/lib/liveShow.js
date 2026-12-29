/** Seconds since the show started, as the livestream page counts them. */
export function elapsed(show, now = Date.now()) {
  const began = Date.parse(show?.started_at || '')
  return Number.isFinite(began) ? Math.max(0, Math.floor((now - began) / 1000)) : 0
}

/** 754 -> "12:34", 3754 -> "1:02:34" */
export function hms(sec) {
  const s = Math.max(0, Math.floor(sec))
  const two = (n) => String(n).padStart(2, '0')
  const h = Math.floor(s / 3600)
  return h ? `${h}:${two(Math.floor((s % 3600) / 60))}:${two(s % 60)}` : `${Math.floor(s / 60)}:${two(s % 60)}`
}

/** The last mark that carries this headline, timestamp or clip, so a story shows when it was marked. */
export function markedAt(entries, headline) {
  const hit = (entries || []).filter((e) => e.note === headline).pop()
  return hit ? hit.elapsed_seconds : null
}

/** Which mark comes first. His market news shows are solo: he only marks clips there. */
export const marksFor = (market) => (market ? ['clip', 'timestamp'] : ['timestamp', 'clip'])

export const other = (type) => (type === 'clip' ? 'timestamp' : 'clip')

/** The marks so far, newest on top, with the one being worked on in its place even before it's saved. */
export function markRows(entries, last) {
  const rows = (entries || []).filter((e) => !last || e.id !== last.id).map((e) => ({ id: e.id, type: e.type, note: e.note || '', at: e.elapsed_seconds }))
  if (last) rows.push({ id: last.id || last.key, type: last.type, note: last.note, at: last.at, current: true })
  return rows.reverse().sort((a, b) => b.at - a.at)
}
