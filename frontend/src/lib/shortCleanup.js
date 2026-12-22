// The list of fixes for made-up numbers and quotes on Shorts: what each row offers, and what gets sent.

/** The answers a row offers, the suggested one first. `null` value means he hasn't answered a question yet. */
export function answersFor(change) {
  const keep = { value: 'keep', label: 'Keep it as it was' }
  const off = { value: 'off', label: 'Take it off' }
  if (change.kind === 'ask') return [{ value: 'keep', label: 'Yes, keep it' }, { value: 'off', label: 'No, take it off' }]
  if (change.kind === 'confirm') return [{ value: 'fix', label: 'Keep it' }, off]
  if (change.kind === 'off') return change.can_keep ? [off, { ...keep, label: "It's right, keep it" }] : [off]
  return [{ value: 'fix', label: change.kind === 'words' ? 'Use my words' : 'Take the line off' }, ...(change.can_keep ? [keep] : []), { ...off, label: 'Take the card off' }]
}

export const suggested = (change) => (change.kind === 'ask' ? null : change.kind === 'off' ? 'off' : 'fix')
export const answerOf = (change, picks) => picks[change.id] || suggested(change)

/** Rows worth showing. A card that was only filed under the wrong design doesn't change on screen. */
export const shownChanges = (short) => short.changes.filter((c) => c.kind !== 'design')
export const openQuestions = (short, picks = {}) => short.changes.filter((c) => !answerOf(c, picks)).length

/** How many graphics stay with his answers. The opening title isn't one of them. */
export const graphicsAfter = (short, picks = {}) => short.graphics - short.changes.filter((c) => !['banner', 'text_behind_head'].includes(c.id) && (answerOf(c, picks) || 'off') === 'off').length

/** The long stretch without graphics is worked out from the suggested fixes, so it no longer holds once he keeps one of those cards. */
export const longGap = (short, picks = {}) => (short.changes.some((c) => ['off', 'ask'].includes(c.kind) && picks[c.id] === 'keep') ? 0 : short.gap)

export function timeText(minutes) {
  if (minutes < 10) return `about ${minutes} minute${minutes === 1 ? '' : 's'}`
  if (minutes < 50) return `about ${Math.round(minutes / 5) * 5} minutes`
  const hours = Math.round(minutes / 30) / 2
  return hours === 1 ? 'about an hour' : `about ${hours} hours`
}

export function why(change) {
  if (change.kind === 'ask') return change.why[0]
  if (change.kind === 'confirm') return "You said the number, but not the $, % or x. Is it right?"
  const reasons = [...new Set(change.why)]
  return `${reasons.slice(0, 2).join('. ')}.`
}

export function totals(shorts) {
  const count = { words: 0, trim: 0, off: 0, check: 0 }
  for (const s of shorts) for (const c of shownChanges(s)) count[c.kind === 'ask' || c.kind === 'confirm' ? 'check' : c.kind] += 1
  return count
}

/** What the server needs: his answers, and the exact list he saw, so a Short changed since then is skipped. */
export function payload(shorts, picks, skipped = {}, edited = {}) {
  return shorts.filter((s) => !skipped[s.id]).map((s) => ({
    id: s.id,
    edited: !!edited[s.id], // going back to the old video brings back that it was out of date
    choices: Object.fromEntries(s.changes.map((c) => [c.id, answerOf(c, picks[s.id] || {}) || 'off'])),
    signs: Object.fromEntries(s.changes.map((c) => [c.id, c.sign])),
  }))
}

export function runText(run) {
  const made = run.done.length
  const all = made + run.failed.length + run.skipped.length + run.todo.length + (run.now ? 1 : 0)
  return { made, all, at: Math.min(all, all - run.todo.length) }
}
