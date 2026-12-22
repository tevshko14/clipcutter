/** Where a preview should jump from `t`: null to keep playing, a time to skip to, or 'end'. Parts can be out of order. */
export function nextJump(segments, t) {
  if (!segments.length) return null
  if (segments.some((s) => t >= s.start - 0.3 && t < s.end - 0.05)) return null
  // Just past the end of a part: carry on with the one that follows it in the Short.
  const done = segments.findIndex((s) => t >= s.end - 0.05 && t < s.end + 1.5)
  if (done === -1) return null // he moved the slider somewhere else; let him look around
  return done + 1 < segments.length ? segments[done + 1].start : 'end'
}
