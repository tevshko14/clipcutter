/**
 * Playing only the parts of a recording a Short uses, in its order. `at` is the part being played.
 * Returns the part to be in and where to jump: null to keep playing, a time to skip to, or 'end'.
 */
export function nextPart(segments, t, at) {
  const inside = (s) => Boolean(s) && t >= s.start - 0.3 && t < s.end - 0.05
  const now = segments[at]
  if (!now || inside(now)) return { at, to: null }
  if (t >= now.end - 0.05 && t < now.end + 1.5) {
    const next = segments[at + 1]
    return next ? { at: at + 1, to: next.start } : { at: 0, to: 'end' }
  }
  const found = segments.findIndex(inside) // he moved the slider; let him look around
  return { at: found === -1 ? at : found, to: null }
}
