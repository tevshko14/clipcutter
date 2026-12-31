import React, { useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { api } from '@/lib/api'
import { count, day, doublings, listed, many, money, place, waited } from '@/lib/channel'
import { Label } from '@/components/ChannelLabel'
import { Way } from '@/components/Way'
import { headline, held, odd } from '@/lib/worth'
import { Tip } from '@/components/ui/Tip'
import { ToggleSwitch } from '@/components/ui/primitives'
import { toast } from 'sonner'

const WORDS = {
  Video: { one: 'video', what: 'Stock', more: 'Make more', usual: 'Keep going as you are', less: 'Make less' },
  Livestream: { one: 'livestream', what: 'Show', more: 'Above your usual livestream', usual: 'About your usual', less: 'Below your usual livestream' },
}
const cols = (live, worth) => (worth ? (live ? MORE_LIVE_COLS : MORE_COLS) : live ? LIVE_COLS : COLS)
const tone = (say) => (say === 'more' ? 'font-semibold text-[var(--ok)]' : say === 'less' ? 'font-semibold text-[var(--warn)]' : '')
const share = (n) => `${Math.round(n * 100)}%`
const times = (n) => `${n >= 10 ? Math.round(n) : n.toFixed(1)}x`
const GRID = 'grid items-center gap-x-4'
const COLS = { gridTemplateColumns: '132px minmax(170px,1fr) 56px 76px 76px 70px 142px 50px' }
const MORE_COLS = { gridTemplateColumns: '132px minmax(170px,1fr) 56px 76px 76px 70px 84px 142px 50px' }
const MORE_LIVE_COLS = { gridTemplateColumns: '158px minmax(150px,1fr) 56px 76px 76px 82px 70px 84px 142px 50px' }
const LIVE_COLS = { gridTemplateColumns: '158px minmax(170px,1fr) 56px 76px 76px 82px 70px 142px 50px' }

/** Which stocks and shows to do more and less of, with every upload behind it. */
export function ChannelAdvice({ kind }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => { void api('GET', '/api/channel/advice').then((d) => (d.error ? setError(d.error) : setData(d))) }, [])

  async function show(worth) {
    const d = await api('POST', '/api/channel/advice', { worth })
    if (d.error) toast.error(d.error)
    else setData(d)
  }

  if (error) return <p className="py-20 text-center text-[14px] text-[var(--ink-secondary)]">{error}</p>
  if (!data) return <div className="flex justify-center py-20"><Loader2 className="h-5 w-5 animate-spin text-[var(--ink-muted)]" /></div>
  return <Kind k={data.kinds[kind]} words={WORDS[kind]} live={kind === 'Livestream'} since={data.since} enough={data.enough} worth={data.worth} onWorth={show} />
}

function Kind({ k, words, live, since, enough, worth, onWorth }) {
  if (!k.n) return <p className="py-20 text-center text-[14px] text-[var(--ink-secondary)]">Not enough {words.one}s with numbers since {day(since)} yet.</p>

  const say = (what) => k.rows.filter((r) => (r.group || r.say) === what)
  const [more, usual, less, early] = ['more', 'usual', 'less', 'early'].map(say)
  const strong = more.filter((r) => r.way?.way !== 'cooling') // one that is cooling has its own line right below
  const some = early.filter((r) => r.n + r.new + (r.fresh || 0) >= 3), few = early.filter((r) => r.n + r.new + (r.fresh || 0) < 3)
  const range = doublings(k.rows.flatMap((r) => r.dots.map((d) => d.times)))
  const rows = (list) => list.map((r) => <Row key={r.label} r={r} range={range} live={live} days={k.days} worth={worth} />)
  const names = (list) => listed(list.map((r) => r.label))
  const perHour = live && k.rows.filter((r) => r.say !== 'early').sort((a, b) => b.per_hour - a.per_hour)[0]
  return (
    <>
      <div className="mt-6 flex items-start justify-between gap-6">
      <h2 className={`${live && worth ? 'max-w-[44ch]' : 'max-w-[30ch]'} text-[26px] font-semibold leading-tight tracking-[-0.025em]`}>
        {live && worth && (strong.length || less.length) ? headline(strong, less) : !strong.length && !less.length ? 'Nothing stands out yet'
          : live ? <>{strong.length > 0 && `${names(strong)} ${strong.length > 1 ? 'beat' : 'beats'} your usual`}{strong.length > 0 && less.length > 0 && ', '}{less.length > 0 && `${names(less)} ${less.length > 1 ? 'fall' : 'falls'} short`}</>
            : <>{strong.length > 0 && `Make more ${names(strong)}`}{strong.length > 0 && less.length > 0 && ', and less '}{less.length > 0 && `${strong.length ? '' : 'Make less '}${names(less)}`}</>}
      </h2>
        <div className="shrink-0 pt-1.5"><ToggleSwitch id="worth-on" checked={worth} onCheckedChange={onWorth} label="Revenue and subscribers" /></div>
      </div>
      <p className="mt-2 max-w-[78ch] text-[14px] leading-relaxed text-[var(--ink-secondary)]">
        From {many(k.n, words.one)} between {day(since)} and {day(k.through)}. Your usual one gets {count(k.watch)} watch hours and {money(k.rev)}. Each is compared with the others from the weeks around it, so a slow month doesn't count against it.
        {k.new > 0 && ` ${many(k.new, `newer ${words.one}`)} ${k.new > 1 ? 'were' : 'was'} less than ${waited(k.days)} old in your last export, so ${k.new > 1 ? 'they count' : 'it counts'} from your next one on.`}
        {k.early > 0 && ` The open dots are your newest ones, from their views so far. They don't change the advice yet.`}
        {live && ' The day, the time and the guest also play a part, not only the show.'}
      </p>
      {more.filter((r) => r.way?.way === 'cooling').map((r) => (
        <p key={r.label} className="mt-2 max-w-[78ch] text-[14px] leading-relaxed"><b className="font-semibold">{r.label} is cooling.</b> It still beats your usual, but your last 3 typically got {count(r.way.now)} watch hours, and the 4 before {count(r.way.was)}.</p>
      ))}
      {worth && k.rows.map((r) => [r, odd(r)]).filter(([, text]) => text).map(([r, text]) => (
        <p key={r.label} data-odd={r.label} className="mt-2 max-w-[78ch] text-[14px] leading-relaxed"><b className="font-semibold">{r.label}</b> {text}</p>
      ))}
      {perHour && <p className="mt-2 max-w-[78ch] text-[14px] leading-relaxed"><b className="font-semibold">{perHour.label}</b> brings the most for your time: {count(perHour.per_hour)} watch hours for every hour you're live.</p>}

      <div className="mt-5 overflow-x-auto">
        <div className={!worth ? 'min-w-[940px]' : live ? 'min-w-[1080px]' : 'min-w-[1000px]'}>
          <Head words={words} range={range} live={live} worth={worth} />
          {more.length > 0 && <Group name={live && worth ? 'Good at something' : words.more} tone="text-[var(--ok)]">{rows(more)}</Group>}
          {less.length > 0 && <Group name={words.less} tone="text-[var(--warn)]">{rows(less)}</Group>}
          {usual.length > 0 && <Group name={words.usual}>{rows(usual)}</Group>}
          {some.length > 0 && <Group name="Too early to say" note={`Fewer than ${enough} ${words.one}s old enough to count. A few good or bad ones can be luck.`}>{rows(some)}</Group>}
          {few.length > 0 && <Group name="Only one or two">{rows(few)}</Group>}
        </div>
      </div>

      <Sure k={k} words={words} enough={enough} worth={worth} />
    </>
  )
}

const Head = ({ words, range, live, worth }) => (
  <div className={`${GRID} border-b border-[var(--border)] pb-1.5 text-right text-[12px] text-[var(--ink-muted)]`} style={cols(live, worth)}>
    <span className="text-left">{words.what}</span>
    <span className="relative mx-2 h-4">
      {Array.from({ length: range[1] - range[0] + 1 }, (_, i) => range[0] + i).filter((p) => p % 2 === 0 || range[1] - range[0] <= 4).map((p) => (
        <span key={p} className={`absolute -translate-x-1/2 whitespace-nowrap ${p === 0 ? 'font-medium text-[var(--ink)]' : ''}`} style={{ left: `${place(2 ** p, range)}%` }}>{p === 0 ? 'usual' : p > 0 ? `${2 ** p}x` : `1/${2 ** -p}`}</span>
      ))}
    </span>
    <span>Typical</span><span>Beat usual</span><span>Watch hours</span>
    {live && <Tip text="Watch hours for every hour you were live, so a long show doesn't look better just for being long." className="cursor-help justify-end">Per hour live</Tip>}
    <span>Revenue</span>
    {worth && <Tip text="New subscribers a typical one brings. In green or orange, a number is reliably above or below your usual." className="cursor-help justify-end">Subscribers</Tip>}
    <Tip text={`How much of your ${words.one}s this is, and how much of their watch hours it brought.`} className="cursor-help justify-end">Share of uploads, hours</Tip>
    <span>Last one</span>
  </div>
)

const Group = ({ name, note, tone = '', children }) => (
  <section className="pt-5">
    <h3 className="border-b border-[var(--border)] pb-1.5 text-[14px]"><span className={`font-semibold ${tone}`}>{name}</span>{note && <span className="ml-2 text-[13px] text-[var(--ink-secondary)]">{note}</span>}</h3>
    {children}
  </section>
)

function Row({ r, range, live, days, worth }) {
  const fresh = r.new + (r.fresh || 0)
  return (
    <div className={`${GRID} border-b border-[var(--border)] py-2.5 text-right text-[13px] tabular-nums last:border-0`} style={cols(live, worth)}>
      <span className="truncate text-left" title={r.label}><Label ticker={r.label} />{['rising', 'cooling'].includes(r.way?.way) && <span className="mt-1 block"><Way way={r.way.way} /></span>}</span>
      <span role="img" aria-label={`${many(r.n, 'upload')}, ${r.above} above your usual, ${r.n ? `typically ${times(r.ratio)}` : 'none old enough to count'}`} className="relative mx-2 h-6">
        <span className="absolute inset-x-0 top-1/2 h-px bg-[var(--border)]" />
        <span className="absolute inset-y-0 w-px bg-[var(--ink-muted)]" style={{ left: `${place(1, range)}%` }} />
        {r.dots.map((d) => (
          <Tip key={d.id} focusable={false} text={d.views ? `${d.title}. ${day(d.date)}, ${times(d.times)} your usual ${d.days ? `after ${d.days} ${d.days === 1 ? 'day' : 'days'}` : 'so far'}, from ${count(d.views)} views. Watch hours aren't in yet` : `${d.title}. ${day(d.date)}, ${count(d.watch)} watch hours, ${times(d.times)} your usual then${d.new ? '. Too new to count yet' : ''}`} className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2 p-[3px] hover:z-10" style={{ left: `${place(d.times, range)}%` }}>
            <i className={`h-[10px] w-[10px] rounded-full border-[1.5px] ${d.new ? 'border-[var(--ink-muted)] bg-[var(--surface)]' : `border-[var(--surface)] ${d.times > 1 ? 'bg-[var(--ok)]' : 'bg-[var(--ink-muted)]'}`}`} />
          </Tip>
        ))}
      </span>
      <b className="text-[14px] font-semibold">{r.n ? times(r.ratio) : '–'}</b>
      <span>
        {r.n ? `${r.above} of ${r.n}` : '–'}
        {fresh > 0 && <span className="block"><Tip text={r.fresh ? `${many(fresh, 'newer upload')} ${fresh > 1 ? "don't" : "doesn't"} have final watch hours yet. New uploads shows how ${fresh > 1 ? 'they are' : 'it is'} doing.` : `${many(r.new, 'more upload')} ${r.new > 1 ? 'were' : 'was'} less than ${waited(days)} old in your last export. New uploads shows how ${r.new > 1 ? 'they are' : 'it is'} doing.`} className="cursor-help text-[12px] text-[var(--ink-secondary)]">+{fresh} new</Tip></span>}
      </span>
      <span className={worth ? tone(r.say) : ''}>{r.n ? count(r.watch) : '–'}</span>
      {live && <span>{r.n ? count(r.per_hour) : '–'}</span>}
      {worth ? <Side of={r.by?.rev}>{r.n ? money(r.rev) : '–'}</Side> : <span>{r.n ? money(r.rev) : '–'}</span>}
      {worth && <Side of={r.by?.subs}>{r.by?.subs ? count(r.by.subs.typical) : '–'}</Side>}
      <span>{r.n ? <>{share(r.uploads)}, <b className={`font-semibold ${r.hours > r.uploads * 1.1 ? 'text-[var(--ok)]' : ''}`}>{share(r.hours)}</b></> : '–'}</span>
      <span className="text-[var(--ink-secondary)]">{day(r.last)}</span>
    </div>
  )
}

/** Revenue or subscribers of a row, with how it compares on hover. */
const Side = ({ of, children }) => (of
  ? <Tip focusable={false} text={`Typically ${times(of.ratio)} your usual, ${of.above} of ${of.n} above it`} className={`cursor-help justify-end ${tone(of.say)}`}>{children}</Tip>
  : <span>{children}</span>)

/** What the same rule said over the last year, and how it turned out. */
function Sure({ k, words, enough, worth }) {
  const { more, less, usual } = k.record
  const line = (name, r) => (
    <tr className="border-b border-[var(--border)] last:border-0">
      <td className="py-2 pr-6">{name}</td>
      <td className="pr-6 tabular-nums">{r.n ? <><b className="font-semibold">{r.above} of {r.n}</b> beat your usual {words.one}</> : <span className="text-[var(--ink-secondary)]">Didn't come up, so it's untested</span>}</td>
      <td className="max-w-[52ch] text-[var(--ink-secondary)]">{listed(r.labels)}</td>
    </tr>
  )
  return (
    <section className="mt-9">
      <h2 className="text-[18px] font-semibold tracking-[-0.02em]">How often this was right</h2>
      <p className="mt-0.5 max-w-[78ch] text-[13px] leading-relaxed text-[var(--ink-secondary)]">
        ClipCutter replayed the last year and judged every {words.one} only by what came before it. It gives advice from {enough} uploads on, when at least three out of four are on the same side.
      </p>
      <table className="mt-3 text-left text-[13px]"><tbody>{line('It said more', more)}{line('It said less', less)}{line('It said usual', usual)}</tbody></table>
      {worth && held(k.worth?.subs) && <p className="mt-3 max-w-[78ch] text-[14px] leading-relaxed">Those are watch hours, which lead. {held(k.worth.subs)}</p>}
      {k.again && k.again.ratio >= k.again.first * 0.93 && (
        <p className="mt-3 max-w-[78ch] text-[14px] leading-relaxed">
          Doing the same one often hasn't worn it out. {many(k.again.n, words.one)} came out after at least two others on the same {words.what.toLowerCase()} within two weeks, and they did as well as the rest.
        </p>
      )}
    </section>
  )
}
