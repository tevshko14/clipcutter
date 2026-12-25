import { listed } from './channel.js'

const NAMES = { rev: 'revenue', subs: 'subscribers' }
const called = (say) => say === 'more' || say === 'less'

/** What a show is good at: "A brings subscribers, B brings watch hours and revenue". */
export function headline(more, less) {
  const good = (r) => [r.say === 'more' && 'watch hours', ...['rev', 'subs'].map((w) => r.by?.[w]?.say === 'more' && NAMES[w])].filter(Boolean)
  const parts = more.map((r) => `${r.label} brings ${listed(good(r))}`)
  if (less.length) parts.push(`${listed(less.map((r) => r.label))} ${less.length > 1 ? 'fall' : 'falls'} short`)
  return parts.join(', ')
}

/** Where revenue or subscribers say something else than the watch hours, in one sentence after the name. Empty when they don't. */
export function odd(r) {
  if (!r.by || r.say === 'early') return ''
  const same = [], other = []
  for (const w of ['rev', 'subs']) {
    const x = r.by[w]
    if (!x || !called(x.say)) continue
    if (x.say === r.say) same.push(NAMES[w])
    else other.push(`${x.say === 'more' ? 'more' : w === 'rev' ? 'less' : 'fewer'} ${NAMES[w]} (${x.above} of ${x.n} beat your usual)`)
  }
  if (!other.length) return ''
  const hours = { more: 'gets more watch hours', less: 'gets fewer watch hours', usual: 'gets about your usual watch hours' }[r.say]
  return `${hours}${same.length ? ` and ${r.say === 'more' ? 'more' : 'less'} ${same.join(' and ')}` : ''}, but ${other.join(' and ')}.`
}

/** How often the subscriber verdicts held over the last year. */
export function held(r) {
  if (!r || r.more.n < 10) return ''
  const less = r.less.n >= 10 ? `, and ${r.less.right} of ${r.less.n} times when they said fewer` : ''
  return `Subscribers jump around more: they were right ${r.more.right} of ${r.more.n} times when they said more${less}. ClipCutter only points out what held at least 6 times out of 10.`
}

/** After a move to make: whether revenue and subscribers back it. */
export function agrees(also) {
  const parts = ['rev', 'subs'].filter((w) => also[w]).map((w) => [NAMES[w], also[w]])
  if (!parts.length) return ''
  const [a, b] = parts
  const cap = (s) => s[0].toUpperCase() + s.slice(1)
  if (b && a[1].above === b[1].above && a[1].n === b[1].n) return ` Revenue and subscribers beat your usual ${a[1].above} of ${a[1].n} times${a[1].above > a[1].n / 2 ? ' too' : ''}.`
  return ` ${cap(parts.map(([name, x]) => `${name} beat your usual ${x.above} of ${x.n} times`).join(', '))}.`
}

/** After a cooling stock: what else fell, and what held up. */
export function fell(f) {
  const drop = (w) => f[w] !== undefined && f[w] <= 0.8
  const down = ['rev', 'subs'].filter(drop), up = ['rev', 'subs'].filter((w) => f[w] !== undefined && !drop(w))
  const cap = (s) => s[0].toUpperCase() + s.slice(1)
  let out = ''
  if (down.length) out += ` ${cap(down.map((w) => NAMES[w]).join(' and '))} fell too.`
  if (up.length) out += ` ${cap(up.map((w) => NAMES[w]).join(' and '))} held up.`
  if (f.views !== undefined) out += f.views > 0.95 ? ' Views held up, so it may turn.' : ` Views fell by ${Math.round((1 - f.views) * 100)}%.`
  return out
}
