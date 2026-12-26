import React, { useState } from 'react'
import { count, day, many } from '@/lib/channel'
import { PEOPLE, SORTS, linePoints, peopleTold, peopleWord, perClicks, picked, spell, told, yearMarks } from '@/lib/nextMoves'
import { Label } from '@/components/ChannelLabel'
import { Way } from '@/components/Way'
import { getTickerBrand } from '@/components/ui/TickerBadge'
import { Tip } from '@/components/ui/Tip'
import { SegmentedControl, Select } from '@/components/ui/primitives'

const DAYS = 730
const COLS = { gridTemplateColumns: '132px minmax(280px,1fr) 92px 60px 58px 128px 50px' }
const PEOPLE_COLS = { gridTemplateColumns: '132px minmax(250px,1fr) 92px 60px 58px 128px 50px 84px' }
const LIVE_COLS = { gridTemplateColumns: '176px minmax(260px,1fr) 92px 60px 58px 128px 50px' }
const WORDS = {
  Video: { one: 'video', what: 'Stock', title: 'Where each stock is heading', on: 'on a stock' },
  Livestream: { one: 'livestream', what: 'Show', title: 'Where each show is heading', on: 'of a show' },
}
const KEPT = 'cc_stock_lines' // how he last had it
const start = { kind: 'Video', all: false, by: 'way' }
function kept() {
  try {
    const k = JSON.parse(localStorage.getItem(KEPT)) || {}
    return { kind: WORDS[k.kind] ? k.kind : start.kind, all: k.all === true, by: SORTS[k.by] ? k.by : start.by }
  } catch { return start }
}

/** Every stock's videos, or every show's livestreams, as a line over two years. */
export function StockLines({ lines, today, people }) {
  const [view, setView] = useState(kept)
  const change = (part) => {
    const next = { ...view, ...part }
    setView(next)
    localStorage.setItem(KEPT, JSON.stringify(next))
  }
  const { kind, all } = view
  const fans = kind === 'Video' && people?.usual ? people : null
  const by = view.by === 'people' && !fans ? start.by : view.by
  const { rows: plain, older, called: { cooling: c, rising: r } } = lines[kind]
  const words = WORDS[kind], live = kind === 'Livestream', cols = live ? LIVE_COLS : fans ? PEOPLE_COLS : COLS
  const rows = fans ? Object.fromEntries(Object.entries(plain).map(([t, s]) => [t, { ...s, people: fans.rows[t] }])) : plain
  const list = picked(rows, today, { all, by })
  const marks = yearMarks(today, DAYS)
  const total = Object.keys(rows).length
  return (
    <section className="mt-10">
      <h2 className="text-[18px] font-semibold tracking-[-0.02em]">{words.title}</h2>
      <p className="mt-0.5 max-w-[78ch] text-[13px] leading-relaxed text-[var(--ink-secondary)]">
        Your last 3 {words.one}s {words.on} against the 4 before, in watch hours.{live && ' A longer show brings more of them.'} The peak is the best run of 5 in a row, so an old run doesn't pass for a current one. Each line has its own scale. A <i className="mx-0.5 inline-block h-[7px] w-[7px] rounded-full bg-[var(--ok)]" /> green dot beat your usual {words.one} of those weeks, a gray one didn't, and a hollow one is too new to count.
        {c.n + r.n >= 10 && ` Over the last year the next ${words.one} agreed ${c.right} of ${c.n} times when a ${words.what.toLowerCase()} was cooling, and ${r.right} of ${r.n} times when it was rising.`}
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <SegmentedControl value={kind} onChange={(v) => change({ kind: v })} options={[{ value: 'Video', label: 'Videos' }, { value: 'Livestream', label: 'Livestreams' }]} />
        <SegmentedControl value={all ? 'all' : 'some'} onChange={(v) => change({ all: v === 'all' })} options={[{ value: 'some', label: 'Highlights' }, { value: 'all', label: `All (${total})` }]} />
        <label className="ml-auto flex items-center gap-2 text-[13px] text-[var(--ink-secondary)]">Sort by
          <Select value={by} onChange={(e) => change({ by: e.target.value })} title="Sort by" className="w-[170px]">
            {Object.entries(SORTS).filter(([k]) => k !== 'people' || fans).map(([k, [label]]) => <option key={k} value={k}>{label}</option>)}
          </Select>
        </label>
      </div>
      {list.length === 0 && <p className="mt-4 text-[14px] text-[var(--ink-secondary)]">{total ? `No ${words.what.toLowerCase()} has enough ${words.one}s for a direction yet. All shows what there is.` : `No ${words.one}s with numbers in the last two years.`}</p>}
      {list.length > 0 && (
        <div className="mt-3 overflow-x-auto">
          <div className={live ? 'min-w-[960px]' : fans ? 'min-w-[990px]' : 'min-w-[920px]'}>
            <div className="grid items-center gap-x-4 border-b border-[var(--border)] pb-1.5 text-right text-[12px] text-[var(--ink-muted)]" style={cols}>
              <span className="text-left">{words.what}</span><span className="relative mx-1.5 h-4">
                {marks.map((m) => <span key={m.label + m.x} className={`absolute whitespace-nowrap ${m.x > 2 ? '-translate-x-1/2' : ''} ${m.year ? 'font-medium text-[var(--ink)]' : ''}`} style={{ left: `${m.x}%` }}>{m.label}</span>)}
                <span className="absolute right-0">now</span>
              </span><span className="text-left">Direction</span><span>Last 3</span><span>4 before</span><span>Peak</span><span>Last one</span>{fans && <Tip text={peopleTold(fans)} className="cursor-help justify-end underline decoration-dotted underline-offset-2">New people</Tip>}
            </div>
            {list.map((s) => (
              <div key={s.ticker} data-heading={s.ticker} className="grid items-center gap-x-4 border-b border-[var(--border)] py-2.5 text-right text-[13px] tabular-nums last:border-0" style={cols}>
                <span className="min-w-0 text-left" title={s.ticker}><Label ticker={s.ticker} /><span className="mt-1 block text-[12px] text-[var(--ink-muted)]">{many(s.shown, words.one)}{s.before > 0 && `, ${count(s.before)} older`}</span></span>
                <Line s={s} today={today} marks={marks} one={words.one} />
                <span className="text-left">{s.way ? <Way way={s.way} /> : <Tip text={`It takes 7 ${words.one}s to say where ${s.ticker || 'this'} is heading.`} className="cursor-help text-[12px] text-[var(--ink-muted)]">Too few yet</Tip>}</span>
                {s.now === null
                  ? <span>{count(s.few)}<span className="block text-[12px] text-[var(--ink-muted)]">{s.shown === 1 ? 'only one' : `of ${s.shown}`}</span></span>
                  : <b className="text-[14px] font-semibold">{count(s.now)}</b>}
                <span>{count(s.was)}</span>
                <span>{!s.peak || !s.way ? '–' : s.peak.now ? 'Right now' : <>{count(s.peak.watch)}<span className="block text-[12px] text-[var(--ink-secondary)]">{spell(s.peak)}</span></>}</span>
                <span className="text-[var(--ink-secondary)]">{day(s.last)}{s.last.slice(0, 4) !== today.slice(0, 4) && <span className="block text-[12px] text-[var(--ink-muted)]">{s.last.slice(0, 4)}</span>}</span>
                {fans && <People p={s.people} />}
              </div>
            ))}
          </div>
        </div>
      )}
      {all && older > 0 && <p className="mt-2 text-[12px] text-[var(--ink-muted)]">{many(older, words.what.toLowerCase())} with nothing in the last two years {older === 1 ? 'is' : 'are'} left out.</p>}
    </section>
  )
}

function People({ p }) {
  if (!p) return <span className="text-[var(--ink-muted)]" title="No video in the last 6 months">–</span>
  const tone = p.start ? 'ok' : PEOPLE[p.say][1]
  return <span data-people={p.say} title={`From ${many(p.n, 'video')} in the last 6 months`}><b className={tone ? 'text-[14px] font-semibold' : 'font-normal text-[var(--ink-muted)]'}>{perClicks(p.rate)}</b><span className={`block text-[12px] ${{ ok: 'text-[var(--ok)]', warn: 'text-[var(--warn)]' }[tone] || 'text-[var(--ink-muted)]'}`}>{peopleWord(p)}</span></span>
}

function Line({ s, today, marks, one }) {
  const { dots: at, path } = linePoints(s.dots, today, DAYS, 100, 100, s.fresh)
  const brand = getTickerBrand(s.ticker), above = s.dots.filter((d) => d.times > 1).length
  return (
    <span role="img" aria-label={`${s.ticker || 'No label'}, ${many(s.shown, one)} in two years, ${above} above your usual`} className="relative mx-1.5 my-1 h-14" style={{ '--on-dark': brand.text, '--on-light': `color-mix(in srgb, ${brand.dot} 75%, black)` }}>
      {marks.map((m) => m.x > 0 && <span key={m.x} aria-hidden="true" className={`absolute -bottom-[14px] -top-[14px] w-px bg-[var(--border)] ${m.year ? '' : 'opacity-50'}`} style={{ left: `${m.x}%` }} />)}
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true" className="absolute inset-0 h-full w-full overflow-visible"><path d={path} fill="none" className="stroke-[color:var(--on-light)] dark:stroke-[color:var(--on-dark)]" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" /></svg>
      {at.map((d) => (
        <Tip key={d.id} focusable={false} text={told(d)} className="absolute -translate-x-1/2 -translate-y-1/2 p-[3px] hover:z-10" style={{ left: `${d.x}%`, top: `${d.y}%` }}>
          <i className={`rounded-full ${d.new ? 'h-[7px] w-[7px] border-[1.5px] border-[var(--ink-muted)] bg-[var(--surface)]' : d.times > 1 ? 'h-[6px] w-[6px] bg-[var(--ok)]' : 'h-[4px] w-[4px] bg-[var(--ink-muted)]'}`} />
        </Tip>
      ))}
    </span>
  )
}
