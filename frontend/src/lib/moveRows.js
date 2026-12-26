import { count, day, many } from './channel.js'
import { notes } from './angles.js'
import { perClicks, times, title } from './nextMoves.js'

const ago = (n) => (n === 0 ? 'today' : n === 1 ? 'yesterday' : `${n} days ago`)
const when = (e) => (e.sure ? `on ${day(e.date)}` : `likely around ${day(e.date)}`)
export const STEPS = { before: 'Prediction', stream: 'Livestream', after: 'Breakdown' }
const LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const month = (key) => LONG[Number(key.slice(-2)) - 1]

/** What a row is called. */
export function rowTitle(m) {
  if (m.kind === 'series') return `Make your five stocks video for ${month(m.key)}`
  if (m.kind !== 'earnings') return title(m)
  if (!m.now) return `${m.name} earnings`
  return { before: `Make your ${m.name} earnings prediction`, stream: `Go live for ${m.name} earnings`, after: `Make your ${m.name} earnings breakdown` }[m.next]
}

/** Why now, in a sentence or two. look: the news found for its stock. */
export function whyNow(m, look) {
  if (m.kind === 'series') return `It comes out in the last week of the month, ${day(m.from)} to ${day(m.to)}. Your last one was on ${day(m.last)}.`
  if (m.kind === 'earnings' && m.steps[1].gone) return `${m.name} reported on ${day(m.date)}.`
  if (m.kind === 'earnings') return `${m.name} reports ${when(m)}${m.sure && m.when ? `, ${m.when} the market ${m.when === 'before' ? 'opens' : 'closes'}` : ''}.`
  if (m.kind === 'hold') return `Your last 3 got ${count(m.now)} watch hours, the 4 before ${count(m.was)}.`
  const last = m.days === null || m.days === undefined ? '' : `Your last one was ${ago(m.days)}.`
  const fresh = look?.at && !look.old && look.angles[0]?.fresh ? ` There ${look.angles[0].fresh === 1 ? 'is' : 'are'} ${many(look.angles[0].fresh, 'new fact')} from the last 30 days.` : ''
  return `${last}${fresh}${m.earnings ? ` It reports earnings ${when(m.earnings)}.` : ''}`.trim()
}

/** How it helps the channel grow, only from his own numbers. people: the stock's new subscribers per click. streams: how his earnings livestreams do. */
export function howItGrows(m, { people, usual, streams } = {}) {
  const fans = people?.say === 'many' || people?.start ? `${perClicks(people.rate)} new subscribers per 1,000 clicks (usual ${perClicks(usual)})` : ''
  if (m.kind === 'due' || m.kind === 'rising') return `Your ${m.ticker} videos get ${times(m.times)} the watch hours of your usual video${fans ? `, and ${fans}` : ''}.`
  if (m.kind === 'people') return `It brings ${perClicks(m.rate)} new subscribers per 1,000 clicks, your usual is ${perClicks(m.usual)}. So it finds people who don't follow you yet.`
  if (m.kind === 'hold') return 'A day spent on a stock that brings more now does more for the channel.'
  if (m.kind === 'interview' || m.kind === 'money') return `${m.kind === 'interview' ? 'Your CEO interviews' : 'Videos about your own trades'} get ${times(m.times)} the watch hours their stock usually does.`
  if (m.kind === 'series') {
    if (!m.times) return 'It gives viewers a fixed date to come back for.'
    return m.times >= 1.25 ? `Your last ${m.n} got ${times(m.times)} the watch hours of your usual video.` : `It gives viewers a fixed date to come back for. Your last ${m.n} got ${m.times >= 0.8 ? 'about as many' : 'fewer'} watch hours ${m.times >= 0.8 ? 'as' : 'than'} your usual video.`
  }
  const made = Object.values(m.last).filter((v) => v.watch)
  const before = made.length > 1 ? `Last time you made ${made.length} uploads from it, together ${count(made.reduce((s, v) => s + v.watch, 0))} watch hours.` : ''
  const stock = m.times ? `Your ${m.ticker} videos get ${m.times <= 0.75 ? 'only ' : ''}${times(m.times)} your usual${m.times <= 0.75 ? ', so the livestream may be enough' : ''}.` : ''
  return [before, stock, m.now && fromEarnings(streams)].filter(Boolean).join(' ')
}

/** What earnings bring in general. On this week's row, and once above the ones that come later. */
export const fromEarnings = (streams) => `One report can be three uploads: a prediction, a livestream and a breakdown.${streams ? ` Your earnings livestreams get ${times(streams.times)} the watch hours of your usual one.` : ''}`

/** What a new card is filled in with, so only the day is left to pick. A plan brings its day too. */
export function cardFor(m, look, step) {
  if (m.kind === 'series') return { ticker: m.ticker, title: m.title, target_date: m.date }
  if (m.kind === 'earnings') {
    const s = m.steps.find((x) => x.step === (step || m.next))
    return { ticker: m.ticker, title: s.title, target_date: s.date }
  }
  const best = look?.at && look.angles[0]
  if (best) return { ticker: m.ticker, title: best.question, notes: notes(look, best) }
  return { ticker: m.ticker || '', title: { interview: 'CEO interview', money: 'My latest trade' }[m.kind] || `${m.ticker} update` }
}

export const dismissedTitle = (m) => (m.kind === 'earnings' ? `${m.name} earnings` : rowTitle(m))

/** This week's rows and the ones that come later. What has a date comes first. A stock's move is left out while its earnings video is on. */
export function rows(data) {
  const dated = data.plans?.list || []
  const open = data.moves.filter((m) => m.result.state !== 'skipped' && !m.under)
  return { now: [...dated.filter((p) => p.now), ...open], later: dated.filter((p) => !p.now) }
}
