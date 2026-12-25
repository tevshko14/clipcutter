import React, { useEffect, useMemo, useState } from 'react'
import { ChevronDown, Loader2 } from 'lucide-react'
import { api } from '@/lib/api'
import { PARTS, PLURAL, TYPES, count, day, fits, length, many, money, plural, reason, waited } from '@/lib/channel'
import { cn } from '@/lib/utils'
import { Label } from '@/components/ChannelLabel'
import { Tip } from '@/components/ui/Tip'
import { SegmentedControl } from '@/components/ui/primitives'

const watched = (n) => (n < 1 ? `${Math.round(n * 60)} seconds` : `${n.toFixed(1)} minutes`)
const times = (n) => `${n >= 10 ? Math.round(n) : n.toFixed(1)}x`
const FILTERS = [['all', 'All'], ['clicked', 'Few clicked'], ['stayed', 'Left early'], ['shown', 'Shown too little'], ['good', 'Did well']]
const SAID = { // each figure in words, for its tooltip
  shown: (n) => `YouTube showed it ${count(n)} times`,
  clicked: (n) => `${n.toFixed(1)}% of the people who saw it clicked`,
  stayed: (n) => `People watched ${watched(n)}`,
}
const RAW = { shown: count, clicked: (n) => (n === null ? '–' : `${n.toFixed(1)}%`), stayed: (n) => (n === null ? '–' : n < 1 ? `${Math.round(n * 60)} sec` : `${n.toFixed(1)} min`) } // as in YouTube Studio
const Raw = ({ children }) => <span className="block text-[12px] text-[var(--ink-secondary)]">{children}</span>
const USUAL = { shown: (n) => count(n), clicked: (n) => `${n.toFixed(1)}%`, stayed: (n) => `${watched(n)} for one this long` }

/** Videos, livestreams and Shorts, each kind held next to its own. */
export function VideoReview() {
  const [kind, setKind] = useState('Video')
  return (
    <>
      <div className="mt-6"><SegmentedControl value={kind} onChange={setKind} options={TYPES.map((t) => ({ value: t, label: PLURAL[t] }))} /></div>
      <Kind key={kind} kind={kind} />
    </>
  )
}

/** Every upload of one kind with where it won or lost its watch hours, next to its thumbnail, title and opening. */
function Kind({ kind }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [only, setOnly] = useState('all')
  const [open, setOpen] = useState('')
  useEffect(() => { void api('GET', `/api/channel/review?kind=${kind}`).then((d) => (d.error ? setError(d.error) : setData(d))) }, [kind])
  const list = useMemo(() => (data ? [...data.videos, ...data.waiting] : []).filter((v) => fits(v, only)).sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : 0)), [data, only])

  if (error) return <p className="py-20 text-center text-[14px] text-[var(--ink-secondary)]">{error}</p>
  if (!data) return <div className="flex justify-center py-20"><Loader2 className="h-5 w-5 animate-spin text-[var(--ink-muted)]" /></div>
  const { videos, waiting, habits, live } = data
  const one = plural(kind), short = kind === 'Short'
  const rows = <Rows list={list} kind={kind} open={open} setOpen={setOpen} />
  if (!videos.length) return <><Few data={data} one={one} short={short} />{waiting.length > 0 && rows}</>
  const poor = videos.filter((v) => v.how === 'poor')
  const his = poor.filter((v) => v.why.some((w) => w !== 'shown')).length, topic = poor.filter((v) => v.why.includes('shown')).length
  return (
    <>
      <h2 className="mt-5 text-[26px] font-semibold leading-tight tracking-[-0.025em]">{videos.filter((v) => v.how === 'good').length} of {many(videos.length, one)} did well, {poor.length} fell well short</h2>
      <p className="mt-2 max-w-[82ch] text-[14px] leading-relaxed text-[var(--ink-secondary)]">
        {short
          ? `Judged on views, because nobody clicks a Short in the feed. In ${his} of those ${poor.length} people swiped away sooner than usual.`
          : `In ${his} of those ${poor.length} fewer people clicked or they left sooner. In ${topic} people clicked and stayed about as usual, but YouTube showed the ${one} less, which points to the topic. YouTube also shows a ${one} less when few click or stay, so those two come first.`}
        {data.new > 0 && ` ${many(data.new, `newer ${one}`)} ${data.new > 1 ? 'were' : 'was'} less than ${waited(data.days)} old in your last export. ${data.new > 1 ? 'They are' : 'It is'} in the list with the numbers so far, and compared after your next one.`}
      </p>
      {habits.clear.map((h) => (
        <p key={h.name} className="mt-2 max-w-[82ch] text-[14px] leading-relaxed">
          Titles with <b className="font-semibold">{h.name}</b> got clicked {h.times.toFixed(1)}x as often as your others {kind === 'Livestream' ? 'of the same show' : 'about the same stock'} ({h.n} of {h.of} {one}s).
          {habits.unclear.length > 0 && <Tip text={`Also checked, without a clear difference: ${habits.unclear.join(', ')}.`} className="ml-1 cursor-help text-[13px] text-[var(--ink-secondary)] underline decoration-dotted underline-offset-2">What didn't matter</Tip>}
        </p>
      ))}

      {live && <Hours live={live} />}
      {short && <Brought data={data} />}

      <div className="mt-5"><SegmentedControl value={only} onChange={setOnly} options={FILTERS.filter(([value]) => !short || value !== 'clicked').map(([value, name]) => ({ value, label: `${name} ${[...videos, ...waiting].filter((v) => fits(v, value)).length}` }))} /></div>
      {rows}
      {!list.length && <p className="py-12 text-center text-[14px] text-[var(--ink-secondary)]">None of your {one}s.</p>}
    </>
  )
}

function Rows({ list, kind, open, setOpen }) {
  return (
      <div className="mt-3 overflow-x-auto">
        <div className="min-w-[880px]">
          <div style={cols(kind)} className="grid gap-x-3 border-b border-[var(--border)] pb-1.5 text-right text-[12px] text-[var(--ink-muted)]">
            <span className="text-left">{kind}</span>{parts(kind).map(([key, name]) => <span key={key}>{name}</span>)}<span>{kind === 'Short' ? 'Views' : 'Watch hours'}</span><span className="text-left">What happened</span><span />
          </div>
          {list.map((v) => <Upload key={v.id} v={v} kind={kind} open={open === v.id} onOpen={() => setOpen(open === v.id ? '' : v.id)} />)}
        </div>
      </div>
  )
}

/** The thumbnail as it is on YouTube now. */
function Thumb({ id, className }) {
  const [gone, setGone] = useState(false)
  return <span className={cn('block aspect-video shrink-0 overflow-hidden rounded-[6px] bg-[var(--surface-active)]', className)}>{!gone && <img src={`https://i.ytimg.com/vi/${id}/mqdefault.jpg`} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setGone(true)} className="h-full w-full object-cover" />}</span>
}

// A Short's views are its result, so they aren't shown twice
const parts = (kind) => PARTS.filter(([key]) => kind !== 'Short' || key === 'stayed')
const cols = (kind) => ({ gridTemplateColumns: `minmax(300px,1fr) ${parts(kind).map(() => '84px').join(' ')} 96px 150px 20px` })
const tone = (n) => (n < 0 ? 'text-[var(--warn)]' : n > 0 ? 'text-[var(--ok)]' : '')

/** What a longer livestream brings, and what else was looked at. */
function Hours({ live }) {
  return (
    <section className="mt-6">
      <h3 className="text-[16px] font-semibold tracking-[-0.01em]">{live.double ? `A livestream twice as long brought ${times(live.double)} the watch hours` : "Longer livestreams didn't clearly bring more"}</h3>
      {live.double >= 1.8 && <p className="mt-0.5 max-w-[82ch] text-[13px] text-[var(--ink-secondary)]">So another hour live brings about as much as the one before. You may also stay on longer when it's going well, so part of this can be the day.</p>}
      <table className="mt-2 text-right text-[13px] tabular-nums">
        <thead className="text-[12px] text-[var(--ink-muted)]"><tr className="border-b border-[var(--border)]"><th className="py-1.5 pr-8 text-left font-medium">Length</th><th className="font-medium">Livestreams</th><th className="pl-6 font-medium">Watch hours</th><th className="pl-6 font-medium">Per hour live</th><th className="pl-6 font-medium">Revenue</th></tr></thead>
        <tbody>{live.rows.map((r) => <tr key={r.name} className="border-b border-[var(--border)] last:border-0"><td className="py-1.5 pr-8 text-left">{r.name}</td><td>{r.n}</td><td className="pl-6">{count(r.watch)}</td><td className="pl-6">{count(r.per_hour)}</td><td className="pl-6">{money(r.rev)}</td></tr>)}</tbody>
      </table>
      {live.clear.map((c) => <p key={c.name} className="mt-2 text-[14px]"><b className="font-semibold">{c.name[0].toUpperCase() + c.name.slice(1)}</b> brought {c.times.toFixed(1)}x the watch hours for every hour live ({c.n} of {c.of} livestreams).</p>)}
      {live.unclear.length > 0 && <p className="mt-2 max-w-[82ch] text-[13px] text-[var(--ink-secondary)]">No clear difference per hour live: {live.unclear.join(', ')}.</p>}
    </section>
  )
}

/** What Shorts bring altogether, next to everything else. */
function Brought({ data }) {
  const t = data.total, share = t.share * 100
  return <p className="mt-2 max-w-[82ch] text-[14px] leading-relaxed">Your {many(t.n, 'Short')} since {day(data.since)} brought {count(t.views)} views, {count(t.watch)} watch hours ({share < 0.1 ? 'under 0.1' : share.toFixed(1)}% of your channel's), {many(t.subs, 'subscriber')} and {money(t.rev)}. That's YouTube only, without Instagram and TikTok.</p>
}

/** Too few uploads to have a usual one. */
const Few = ({ data, one, short }) => (
  <div className="pb-2 pt-5">
    <h2 className="text-[26px] font-semibold leading-tight tracking-[-0.025em]">Too few {one}s to compare yet</h2>
    <p className="mt-2 max-w-[82ch] text-[14px] leading-relaxed text-[var(--ink-secondary)]">
      It takes {data.needed} that were at least {waited(data.days)} old in your last export. So far there {data.settled === 1 ? 'is' : 'are'} {data.settled} since {day(data.since)}, when YouTube changed how it counts views{data.new > 0 && `, and ${data.new} newer ${data.new > 1 ? 'ones' : 'one'} that will count after your next export`}. Until then, these are their own numbers.
    </p>
    {short && data.total.n > 0 && <Brought data={data} />}
  </div>
)

function Upload({ v, kind, open, onOpen }) {
  const short = kind === 'Short'
  return (
    <div className="border-b border-[var(--border)] last:border-0">
      <div onClick={onOpen} style={cols(kind)} className="grid cursor-pointer items-center gap-x-3 py-2.5 text-right text-[13px] tabular-nums hover:bg-[var(--surface-hover)]">
        <span className="flex min-w-0 items-center gap-3 text-left">
          <Thumb id={v.id} className="w-[104px]" />
          <span className="min-w-0">
            <span className="line-clamp-2 text-[14px] font-medium leading-snug">{v.title}</span>
            <span className="mt-1 flex items-center gap-2 text-[12px] text-[var(--ink-secondary)]"><Label ticker={v.label} />{day(v.date)}</span>
          </span>
        </span>
        {!v.times ? <>{parts(kind).map(([key]) => <span key={key}>{RAW[key](v.is[key])}</span>)}<span>{count(short ? v.is.shown : v.is.watch)}</span></> : <>{parts(kind).map(([key]) => <Tip key={key} focusable={false} text={`${SAID[key](v.is[key])}. Usual then: ${USUAL[key](v.usual[key])}.`} className="cursor-help flex-col items-end"><b className={cn('text-[14px] font-semibold', tone(v.mark[key]))}>{times(v.times[key])}</b><Raw>{RAW[key](v.is[key])}</Raw></Tip>)}
        <Tip focusable={false} text={`${count(short ? v.is.shown : v.is.watch)} ${short ? 'views' : 'watch hours'}. Usual then: ${count(v.usual.watch)}.`} className="cursor-help flex-col items-end"><b className={cn('text-[14px] font-semibold', v.how === 'poor' ? 'text-[var(--warn)]' : v.how === 'good' ? 'text-[var(--ok)]' : '')}>{times(v.times.watch)}</b><Raw>{count(short ? v.is.shown : v.is.watch)}</Raw></Tip></>}
        <span className={cn('text-left leading-snug', !v.times && 'text-[var(--ink-secondary)]')}>{v.times ? reason(v, kind) : v.new ? 'Too new to compare' : 'Not compared yet'}</span>
        <button type="button" aria-expanded={open} aria-label={`More about ${v.title}`} onClick={(e) => { e.stopPropagation(); onOpen() }} className="cursor-pointer text-[var(--ink-muted)]"><ChevronDown className={cn('h-4 w-4 transition-transform', open && 'rotate-180')} /></button>
      </div>
      {open && <More v={v} kind={kind} />}
    </div>
  )
}

/** One upload up close: thumbnail and title, how it opened, and one about the same stock that did the weak part better. */
function More({ v, kind }) {
  const [d, setD] = useState(null)
  const video = kind === 'Video', one = plural(kind)
  useEffect(() => { if (video) void api('GET', `/api/channel/review/${encodeURIComponent(v.id)}`).then(setD) }, [v.id, video])
  const made = d?.made, usual = d?.usual
  return (
    <div className="grid grid-cols-2 gap-x-8 gap-y-5 pb-6 pt-2 text-[13px] leading-relaxed">
      <figure>
        <Thumb id={v.id} className="w-full max-w-[380px] rounded-[10px]" />
        <figcaption className="mt-2 max-w-[380px]">
          <p className="text-[14px] font-medium leading-snug">{v.title}</p>
          <p className="mt-0.5 text-[var(--ink-secondary)]">{kind !== 'Short' && `${RAW.clicked(v.is.clicked)} clicked, `}{v.is.stayed === null ? 'no watch time yet' : `${watched(v.is.stayed)} of ${length(v.sec)} watched`}</p>
        </figcaption>
      </figure>
      {v.best ? (
        <figure>
          <Thumb id={v.best.id} className="w-full max-w-[380px] rounded-[10px]" />
          <figcaption className="mt-2 max-w-[380px]">
            <p className="text-[14px] font-medium leading-snug">{v.best.title}</p>
            <p className="mt-0.5 text-[var(--ink-secondary)]">{v.best.for === 'clicked' ? `Your best-clicked ${v.label} ${one}: ${v.best.ctr.toFixed(1)}% clicked` : `Your ${v.label} ${one} people stayed with longest for its length: ${watched(v.best.minutes)}`}, {day(v.best.date)}</p>
          </figcaption>
        </figure>
      ) : <div className="self-start text-[14px]">{v.topic > 0 && <p className="max-w-[44ch]">Your {v.label} {one}s usually get {kind === 'Short' ? `${times(v.topic)} the views of` : `shown ${times(v.topic)} as much as`} your other {one}s.</p>}</div>}
      {video && <div className="col-span-2 max-w-[86ch]">
        <h3 className="text-[14px] font-semibold">The first 30 seconds</h3>
        {!d ? <p className="mt-1 text-[var(--ink-muted)]">Reading the rough cut…</p>
          : d.error || !made ? <p className="mt-1 text-[var(--ink-secondary)]">There's no rough cut of this one in ClipCutter, so its opening and graphics aren't known here.</p>
            : (
              <>
                <p className="mt-1 text-[14px]">{made.words}</p>
                <p className="mt-2 text-[var(--ink-secondary)]">
                  {many(made.early, 'graphic or slide', 'graphics or slides')} in these 30 seconds{usual.early !== null && `, usually ${count(usual.early)}`}. {made.per_minute} per minute in the whole video{usual.per_minute !== null && `, usually ${usual.per_minute}`}.
                </p>
              </>
            )}
      </div>}
    </div>
  )
}
