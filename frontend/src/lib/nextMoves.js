import { count, day, many, MONTHS } from './channel.js'

/** A figure nobody should read as exact: 412 is about 400, 3,312 about 3,300. */
export function rough(n) {
  const step = n >= 1000 ? 100 : n >= 100 ? 50 : 10
  return Math.max(step, Math.round(n / step) * step)
}
export const between = (r) => `${count(rough(r.low))} to ${count(rough(r.high))}`
export const times = (n) => `${n >= 10 ? Math.round(n) : n.toFixed(1)}x`
const ago = (n) => (n === 0 ? 'today' : n === 1 ? 'yesterday' : `${n} days ago`)

export const WAYS = { rising: ['Rising', 'ok'], cooling: ['Cooling', 'warn'], steady: ['Steady', 'neutral'], quiet: ['Not lately', 'neutral'] }
export const SURE = { strong: 'Strong record', early: 'Promising, few videos' }

export function title(m) {
  return { due: `Make a ${m.ticker} video`, people: `Make a ${m.ticker} video for new people`, rising: `Keep going with ${m.ticker}`, hold: `Ease off ${m.ticker}`, interview: 'Line up a CEO interview', money: 'Tell them about a trade you made' }[m.kind]
}

/** Why this move, in one or two sentences. fresh: the stock's videos too new to count. fell: what else fell with a cooling stock. */
export function why(m, fresh = [], fell = '') {
  const beat = `${m.above} of your last ${m.n}`
  const range = m.range ? ` The next one will likely get ${between(m.range)}.` : ''
  if (m.kind === 'due') return `Your last one was ${ago(m.days)}. ${beat} beat your usual video, typically with ${count(m.watch)} watch hours.${range}`
  if (m.kind === 'rising') return `Your last 3 typically got ${count(m.now)} watch hours, the 4 before ${count(m.was)}. Your last one was ${ago(m.days)}.${range}`
  if (m.kind === 'people') return `${m.start ? 'It started strong: y' : 'Y'}our last ${m.n} brought ${perClicks(m.rate)} new subscribers per 1,000 clicks, your usual is ${perClicks(m.usual)}. Your last one was ${ago(m.days)}.${range}`
  if (m.kind === 'hold') {
    const so = fresh.length ? ` ${fresh.length === 1 ? 'The newest has' : `The newest ${fresh.length} have`} ${fresh.map((f) => count(f.watch)).join(' and ')} so far.` : ''
    return `Your last 3 typically got ${count(m.now)} watch hours, the 4 before ${count(m.was)}.${so}${fell} It still beats your usual video, so keep it for real news.`
  }
  const best = m.best?.length ? ` Your best: ${m.best[0].title} (${count(m.best[0].watch)} watch hours).` : ''
  return `${beat} did better than their stock usually does, typically ${times(m.times)}.${m.days === null ? '' : ` The last one was ${ago(m.days)}.`}${best}`
}

/** New subscribers per 1,000 clicks. */
export const perClicks = (n) => (n < 10 ? n.toFixed(1) : String(Math.round(n)))
export const PEOPLE = { many: ['Many', 'ok'], few: ['Few', 'warn'], usual: ['Usual', 'neutral'], early: ['Too few yet', ''] }
/** The word under a stock's figure: how few videos there are when they can't say more. */
export const peopleWord = (p) => (p.start ? 'Strong start' : p.say === 'early' ? `${many(p.n, 'video')} only` : PEOPLE[p.say][0])
/** After another move about a stock: whether it also brings new people. */
export const alsoPeople = (p, usual) => (p?.say === 'many' || p?.start ? ` It also brings in new people: ${perClicks(p.rate)} new subscribers per 1,000 clicks, your usual is ${perClicks(usual)}.` : '')
/** What the column says, how it's judged and how often that held. */
export function peopleTold({ usual, held: h }) {
  const right = h.many.n >= 10 && h.few.n >= 10 ? ` Over the last year the next video agreed ${h.many.right} of ${h.many.n} times for many and ${h.few.right} of ${h.few.n} for few.` : ''
  return `New subscribers per 1,000 clicks on the thumbnail, from videos of the last 6 months. Your usual is ${perClicks(usual)}. Many and few take 3 videos or more. A strong start is a new stock, with 2 to 4 videos ever, that is far above your usual.${right}`
}

/** What came of a move, as words and a tone. */
export function outcome({ state, times: t }, kind = '') {
  if (state === 'done') return [`Made it, ${times(t)} your usual${kind === 'people' ? ' new people' : ''}`, t > 1 ? 'ok' : 'neutral']
  return { waiting: ['Made it, numbers to come', 'info'], open: ['This week', 'neutral'], missed: ['Not made', 'neutral'], skipped: ['Skipped', 'neutral'] }[state]
}

/** When a peak was, as months: "Nov to Dec 2025". */
export function spell({ from, to }) {
  const [a, b] = [from, to].map((d) => d.split('-').map(Number))
  const name = ([y, m], year) => `${MONTHS[m - 1]}${year ? ` ${y}` : ''}`
  if (a[0] === b[0] && a[1] === b[1]) return name(a, true)
  return `${name(a, a[0] !== b[0])} to ${name(b, true)}`
}

const typical = (s) => s.now ?? s.few ?? 0
const ORDER = ['cooling', 'rising', 'steady', 'quiet', '']
const known = (p) => (!p ? 0 : p.say === 'early' && !p.start ? 1 : 2) // too few videos to tell goes below the ones that say something
/** What the lines can be sorted by: the words for it, and which of two comes first. */
export const SORTS = {
  way: ['Direction', (a, b) => ORDER.indexOf(a.way) - ORDER.indexOf(b.way) || typical(b) - typical(a)],
  watch: ['Watch hours', (a, b) => typical(b) - typical(a)],
  last: ['Newest first', (a, b) => b.last.localeCompare(a.last)],
  shown: ['Most uploads', (a, b) => b.shown - a.shown || typical(b) - typical(a)],
  people: ['New people', (a, b) => known(b.people) - known(a.people) || (b.people?.times ?? 0) - (a.people?.times ?? 0)],
  name: ['Name', (a, b) => a.ticker.localeCompare(b.ticker)],
}

/** The lines to show. The highlights are the stocks with a direction and something new within a year. */
export function picked(rows, today, { all = false, by = 'way' } = {}) {
  const old = new Date(`${today}T12:00`)
  old.setFullYear(old.getFullYear() - 1)
  return Object.entries(rows).map(([ticker, s]) => ({ ticker, ...s }))
    .filter((s) => all || (s.named && s.way && new Date(`${s.last}T12:00`) >= old)).sort(SORTS[by][1])
}

const back = (iso, today) => Math.round((Date.parse(`${today}T12:00`) - Date.parse(`${iso}T12:00`)) / 864e5)

/** The marks under the lines: every New Year, and July between them. The year the lines start in goes to the left edge. x in percent. */
export function yearMarks(today, days) {
  const place = (iso) => 100 * (1 - back(iso, today) / days)
  const start = new Date(Date.parse(`${today}T12:00`) - days * 864e5), end = Number(today.slice(0, 4))
  const marks = []
  for (let y = start.getFullYear(); y <= end; y++) {
    for (const [iso, label, year] of [[`${y}-01-01`, String(y), true], [`${y}-07-01`, 'Jul', false]]) {
      const x = place(iso)
      if (x >= 0 && x <= 93) marks.push({ label, x, year })
    }
  }
  const first = marks.find((m) => m.year)
  if (!first || first.x > 8) marks.unshift({ label: String(start.getFullYear()), x: 0, year: true })
  return marks.filter((m) => m.year || marks.every((o) => !o.year || Math.abs(o.x - m.x) > 8))
}

const GAP = 120 // days without a video after which the line stops and starts again

/** Where every dot of a stock's line goes: days along the bottom, and watch hours from zero upward. A rare hit goes to the top edge so it doesn't flatten the rest. The line is the middle of three in a row. fresh: the ones too new to count, which get a dot but don't move the line. */
export function linePoints(dots, today, days, wide, high, fresh = []) {
  const every = [...dots, ...fresh.map((d) => ({ ...d, new: true }))]
  if (!every.length) return { dots: [], path: '' }
  const sorted = (dots.length ? dots : fresh).map((d) => d.watch).sort((a, b) => a - b), top = sorted[Math.floor((sorted.length - 1) * 0.92)] * 1.05
  const x = (d) => wide * (1 - Math.max(0, Math.min(days, back(d.date, today))) / days), y = (n) => (every.length === 1 ? high / 2 : high * (1 - Math.min(1, n / top))) // one alone is neither high nor low
  const middle = (xs) => (xs.length % 2 ? xs[(xs.length - 1) / 2] : (xs[xs.length / 2 - 1] + xs[xs.length / 2]) / 2)
  let from = 0
  const path = dots.map((d, i) => {
    if (i && back(dots[i - 1].date, d.date) > GAP) from = i
    const mid = middle(dots.slice(Math.max(from, i - 2), i + 1).map((o) => o.watch).sort((a, b) => a - b))
    return `${i === from ? 'M' : 'L'}${x(d).toFixed(1)} ${y(mid).toFixed(1)}`
  }).join('')
  return { dots: every.map((d) => ({ ...d, x: x(d), y: y(d.watch) })), path }
}

export const told = (d) => `${d.title}. ${day(d.date, true)}, ${count(d.watch)} watch hours${d.times ? `, ${times(d.times)} your usual then` : ''}${d.new ? '. Too new to count yet' : ''}`
/** How the moves he had so far turned out, in a sentence. */
export function soFar(past) {
  const of = (state) => past.filter((m) => m.result.state === state)
  const done = of('done'), wait = of('waiting').length
  if (!past.length) return ''
  return `So far you made ${done.length + wait} of ${many(past.length, 'move')}.${done.length ? ` ${done.filter((m) => m.result.times > 1).length} of the ${done.length} with numbers beat your usual video.` : ''}`
}
export const replayed = ({ followed: f, other: o }) => (f.n < 5 ? '' : `${f.above} of the ${many(f.n, 'video')} that fit a move beat your usual one. Of the other ${o.n}, ${o.above} did.`)
