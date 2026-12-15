export function replaceCaptionText(draft, q, replacement) {
  if (!q) return { words: draft, hits: 0 }
  const esc = q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const re = new RegExp(esc, 'gi')
  let hits = 0
  const words = draft.map(w => {
    let found = false
    const word = String(w.word ?? '').replace(re, () => {
      found = true
      return replacement
    })
    if (!found) return w
    hits += 1
    return { ...w, word }
  })
  return { words, hits }
}
