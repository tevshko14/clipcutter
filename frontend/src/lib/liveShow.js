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

/** Which mark a key press asks for. Nothing while he's typing, in a window on top, or using a shortcut like ⌘C. */
export function markKey(e) {
  if (e.repeat || e.metaKey || e.ctrlKey || e.altKey || e.defaultPrevented) return ''
  if (e.target?.closest?.('input, textarea, select, [contenteditable], [role="menu"], [role="listbox"], [role="dialog"]')) return ''
  return { t: 'timestamp', c: 'clip' }[String(e.key).toLowerCase()] || ''
}

/** The last timestamp that carries this headline, so a story shows when it was marked. */
export function markedAt(entries, headline) {
  const hit = (entries || []).filter((e) => e.type === 'timestamp' && e.note === headline).pop()
  return hit ? hit.elapsed_seconds : null
}
