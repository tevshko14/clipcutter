import { day, many } from './channel.js'

export const VERDICT = { enough: ['Enough for a video', 'ok'], thin: ['Thin so far', 'warn'], no: ['Not enough new yet', 'neutral'] }
export const STATUS = { confirmed: 'Confirmed', reported: 'Reported', claim: 'A claim' }

/** What stands behind the verdict: how much is new, and how much viewers already heard. */
export function because(look) {
  const best = look.angles[0]
  const since = `your last video (${day(look.last)})`
  if (!look.facts.length) return `Nothing with a link turned up since ${since}.`
  if (!best) return `${many(look.facts.length, 'fact')} turned up, but nothing that makes a video by itself.`
  const told = best.told ? ` Another ${best.told} you already told.` : ''
  return `The best angle has ${many(best.new, 'fact')} your scripts don't have, ${best.fresh || 'none'} of them from the last 30 days.${told}`
}

/** What the answer was held against. */
export function against(look) {
  if (!look.read.length) return 'ClipCutter has no script of your videos on it, so this went by titles only. Check yourself that it isn\'t a repeat.'
  return `Held against ${look.read.length === 1 ? 'your script' : 'your scripts'} from ${look.read.map((v) => day(v.date)).join(' and ').replace(/ and (?=.* and )/g, ', ')}. For older videos and livestreams it only had the titles.`
}

export const oldNote = (look) => ({ made: 'You made a video on it since, so look again before you use this.', age: 'This is a few days old, so look again before you use it.' })[look.old] || ''
export const factsOf = (look, angle) => angle.facts.map((id) => look.facts.find((f) => f.id === id)).filter(Boolean)
export const toldOn = (f) => (!f.covered ? '' : f.covered.date ? `You told this on ${day(f.covered.date)}` : 'You may have told this')
/** New facts first, the strongest on top. */
export const ordered = (facts) => [...facts].sort((a, b) => Boolean(a.covered) - Boolean(b.covered) || b.weight - a.weight)

/** The angle as a video card's description. What he already told stays out, except as a warning. */
export function notes(look, angle) {
  const facts = ordered(factsOf(look, angle)).filter((f) => !f.covered)
  return [
    angle.why,
    angle.points.length && `The steps:\n${angle.points.map((p) => `- ${p}`).join('\n')}`,
    facts.length && `The facts:\n${facts.map((f) => `- ${f.headline}${f.date ? ` (${day(f.date)})` : ''}${f.status === 'confirmed' ? '' : `, ${STATUS[f.status].toLowerCase()}`}. ${f.what}\n  ${f.url}`).join('\n')}`,
    angle.counter && `The other side: ${angle.counter}`,
    angle.before && `Maybe covered before: ${angle.before.title} (${day(angle.before.date, true)})`,
    angle.repeats && `Already said: ${angle.repeats}`,
    angle.missing && `Still to find out: ${angle.missing}`,
  ].filter(Boolean).join('\n\n')
}
