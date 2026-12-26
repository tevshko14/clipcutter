import React, { useCallback, useEffect, useState } from 'react'
import { ArrowDownRight, ArrowRight, ArrowUpRight, CalendarPlus, Check, Loader2, X } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { count, day, many } from '@/lib/channel'
import { SURE, WAYS, heading, linePoints, outcome, replayed, spell, title, told, why, yearMarks } from '@/lib/nextMoves'
import { agrees, fell } from '@/lib/worth'
import { Label } from '@/components/ChannelLabel'
import { VideoAngles, useAngles } from '@/components/VideoAngles'
import { getTickerBrand } from '@/components/ui/TickerBadge'
import { Tip } from '@/components/ui/Tip'
import { Button, Tag, ToggleSwitch } from '@/components/ui/primitives'

const ARROWS = { rising: ArrowUpRight, cooling: ArrowDownRight, steady: ArrowRight, quiet: ArrowRight }
const DAYS = 730
const COLS = { gridTemplateColumns: '78px minmax(300px,1fr) 88px 52px 58px 128px 50px' }
const OFF = 'cc_next_moves_off' // only so Insights opens on the right tab; the app itself keeps the real switch
export const movesOff = () => localStorage.getItem(OFF) === '1'

/** Rising, steady or cooling. */
export function Way({ way }) {
  if (!WAYS[way]) return null
  const Arrow = ARROWS[way]
  return <Tag tone={WAYS[way][1]}><Arrow className="h-3 w-3" />{WAYS[way][0]}</Tag>
}

/** What to do next: a few moves for the week, where every stock is heading, and how earlier moves turned out. */
export function NextMoves({ onMake, onOpenCard }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [angles, askAngles] = useAngles(Boolean(data?.on))
  const take = useCallback((d) => {
    if (d.error) return false
    setData(d)
    setError('')
    if (d.on) localStorage.removeItem(OFF)
    else localStorage.setItem(OFF, '1')
    return true
  }, [])
  const load = useCallback(async () => { const d = await api('GET', '/api/channel/moves'); if (!take(d)) setError(d.error) }, [take])
  useEffect(() => {
    void load()
    window.addEventListener('focus', load)
    return () => window.removeEventListener('focus', load)
  }, [load])

  async function change(body) {
    const d = await api('POST', '/api/channel/moves', body)
    if (!take(d)) toast.error(d.error)
    return !d.error
  }
  async function skip(m) {
    if (await change({ key: m.key, skip: true })) toast('Off this week\'s list', { description: title(m), action: { label: 'Undo', onClick: () => change({ key: m.key, skip: false }) } })
  }

  if (!data) return error
    ? <p className="py-20 text-center text-[14px] text-[var(--ink-secondary)]">{error} <Button size="xs" className="ml-2" onClick={load}>Try again</Button></p>
    : <div className="flex justify-center py-20"><Loader2 className="h-5 w-5 animate-spin text-[var(--ink-muted)]" /></div>
  const knob = <ToggleSwitch id="next-moves-on" checked={data.on} onCheckedChange={(on) => change({ on })} label="Next moves" />
  if (!data.on) return <div className="mt-6 flex items-center justify-between gap-6"><p className="text-[14px] text-[var(--ink-secondary)]">Next moves is off. Everything else in Insights works as before.</p>{knob}</div>

  const list = data.moves.filter((m) => m.result.state !== 'skipped')
  const stocks = heading(data.trends, data.read)
  return (
    <>
      <div className="mt-6 flex items-start justify-between gap-6">
        <h2 className="text-[26px] font-semibold leading-tight tracking-[-0.025em]">{list.length ? `${many(list.length, 'move')} for this week` : 'Nothing special to do this week'}</h2>
        <div className="shrink-0 pt-1.5">{knob}</div>
      </div>
      <p className="mt-2 max-w-[78ch] text-[14px] leading-relaxed text-[var(--ink-secondary)]">
        Worked out from your own watch hours, with numbers from {day(data.read)}. New moves come every Monday.
        {data.numbers_old > 14 && ` Those numbers are ${data.numbers_old} days old, so a new export makes this sharper.`}
      </p>
      {angles && list.some((m) => m.ticker) && <div className="mt-2.5"><ToggleSwitch id="angles-on" checked={angles.on} onCheckedChange={(on) => askAngles(on ? { on, due: true } : { on })} label="Look up what each video could be about" /></div>}
      <ol className="mt-4">
        {list.map((m) => (
          <li key={m.key} data-move={m.key} className="flex flex-wrap items-start gap-x-6 gap-y-3 border-t border-[var(--border)] py-4 last:border-b">
            <div className="min-w-[280px] flex-1">
              <h3 className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[17px] font-semibold tracking-[-0.015em]">{title(m)}
                {m.kind === 'hold' ? <Way way="cooling" /> : <Tag tone={m.sure === 'strong' ? 'ok' : 'neutral'}>{SURE[m.sure]}</Tag>}
              </h3>
              <p className="mt-1 max-w-[74ch] text-[14px] leading-relaxed text-[var(--ink-secondary)]">{why(m, data.trends[m.ticker]?.fresh, m.fell ? fell(m.fell) : '')}{m.also ? agrees(m.also) : ''}</p>
              {['done', 'waiting'].includes(m.result.state) && <p className="mt-1 text-[13px]"><Check className="mr-1 inline h-3.5 w-3.5 text-[var(--ok)]" />{m.result.title}</p>}
              {angles?.on && m.result.state === 'open' && <VideoAngles ticker={m.ticker} look={angles.looks[m.ticker]} onLook={() => askAngles({ ticker: m.ticker })} onMake={onMake} />}
            </div>
            <div className="flex shrink-0 items-center gap-1.5">
              {['due', 'rising'].includes(m.kind) && m.result.state === 'open' && (m.card
                ? <Button size="sm" variant="ghost" title={m.card.title} onClick={() => onOpenCard?.(m.card.id)}><Check className="h-3.5 w-3.5" />Planned for {day(m.card.date)}</Button>
                : <Button size="sm" onClick={() => onMake?.({ ticker: m.ticker })}><CalendarPlus className="h-3.5 w-3.5" />Make a video</Button>)}
              {m.result.state === 'open' && <Button size="icon" variant="ghost" title="Not this week" aria-label={`Not this week: ${title(m)}`} onClick={() => skip(m)}><X className="h-4 w-4" /></Button>}
            </div>
          </li>
        ))}
      </ol>

      {stocks.length > 0 && <Heading stocks={stocks} called={data.called} today={data.read} />}
      <Turned data={data} />
    </>
  )
}

function Heading({ stocks, called, today }) {
  const { cooling: c, rising: r } = called
  const marks = yearMarks(today, DAYS)
  return (
    <section className="mt-10">
      <h2 className="text-[18px] font-semibold tracking-[-0.02em]">Where each stock is heading</h2>
      <p className="mt-0.5 max-w-[78ch] text-[13px] leading-relaxed text-[var(--ink-secondary)]">
        Your last 3 videos on a stock against the 4 before, in watch hours. The peak is the best run of 5 in a row, so an old run doesn't pass for a current one. Each line has its own scale. A <i className="mx-0.5 inline-block h-[7px] w-[7px] rounded-full bg-[var(--ok)]" /> green dot beat your usual video of those weeks, a gray one didn't.
        {c.n + r.n >= 10 && ` Over the last year the next video agreed ${c.right} of ${c.n} times when a stock was cooling, and ${r.right} of ${r.n} times when it was rising.`}
      </p>
      <div className="mt-3 overflow-x-auto">
        <div className="min-w-[860px]">
          <div className="grid items-center gap-x-4 border-b border-[var(--border)] pb-1.5 text-right text-[12px] text-[var(--ink-muted)]" style={COLS}>
            <span className="text-left">Stock</span><span className="relative mx-1.5 h-4">
              {marks.map((m) => <span key={m.label + m.x} className={`absolute whitespace-nowrap ${m.x > 2 ? '-translate-x-1/2' : ''} ${m.year ? 'font-medium text-[var(--ink)]' : ''}`} style={{ left: `${m.x}%` }}>{m.label}</span>)}
              <span className="absolute right-0">now</span>
            </span><span className="text-left">Direction</span><span>Last 3</span><span>4 before</span><span>Peak</span><span>Last one</span>
          </div>
          {stocks.map((s) => (
            <div key={s.ticker} data-heading={s.ticker} className="grid items-center gap-x-4 border-b border-[var(--border)] py-2.5 text-right text-[13px] tabular-nums last:border-0" style={COLS}>
              <span className="text-left"><Label ticker={s.ticker} /></span>
              <Line dots={s.dots} today={today} name={s.ticker} marks={marks} />
              <span className="text-left"><Way way={s.way} /></span>
              <b className="text-[14px] font-semibold">{count(s.now)}</b>
              <span>{count(s.was)}</span>
              <span>{!s.peak ? '–' : s.peak.now ? 'Right now' : <>{count(s.peak.watch)}<span className="block text-[12px] text-[var(--ink-secondary)]">{spell(s.peak)}</span></>}</span>
              <span className="text-[var(--ink-secondary)]">{day(s.last)}</span>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}

function Line({ dots, today, name, marks }) {
  const { dots: at, path } = linePoints(dots, today, DAYS, 100, 100)
  const brand = getTickerBrand(name), above = dots.filter((d) => d.times > 1).length
  return (
    <span role="img" aria-label={`${name}, ${many(dots.length, 'video')} in two years, ${above} above your usual`} className="relative mx-1.5 my-1 h-14" style={{ '--on-dark': brand.text, '--on-light': `color-mix(in srgb, ${brand.dot} 75%, black)` }}>
      {marks.map((m) => m.x > 0 && <span key={m.x} aria-hidden="true" className={`absolute -bottom-[14px] -top-[14px] w-px bg-[var(--border)] ${m.year ? '' : 'opacity-50'}`} style={{ left: `${m.x}%` }} />)}
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true" className="absolute inset-0 h-full w-full overflow-visible"><path d={path} fill="none" className="stroke-[color:var(--on-light)] dark:stroke-[color:var(--on-dark)]" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" /></svg>
      {at.map((d) => (
        <Tip key={d.id} focusable={false} text={told(d)} className="absolute -translate-x-1/2 -translate-y-1/2 p-[3px] hover:z-10" style={{ left: `${d.x}%`, top: `${d.y}%` }}>
          <i className={`rounded-full ${d.times > 1 ? 'h-[6px] w-[6px] bg-[var(--ok)]' : 'h-[4px] w-[4px] bg-[var(--ink-muted)]'}`} />
        </Tip>
      ))}
    </span>
  )
}

function Turned({ data }) {
  const said = replayed(data.replay)
  return (
    <section className="mt-10">
      <h2 className="text-[18px] font-semibold tracking-[-0.02em]">How the moves turn out</h2>
      {said && <p className="mt-0.5 max-w-[78ch] text-[13px] leading-relaxed text-[var(--ink-secondary)]">ClipCutter replayed the last year, week by week, only with what was known then. {said}</p>}
      {data.stopped.length > 0 && <p className="mt-1 max-w-[78ch] text-[13px] leading-relaxed text-[var(--ink-secondary)]">Stopped, because it didn't work often enough: {data.stopped.map((k) => ({ due: 'videos on a stock that is due', rising: 'riding a rising stock', interview: 'CEO interviews', money: 'videos about your trades' })[k]).filter(Boolean).join(', ')}.</p>}
      {data.past.length === 0
        ? <p className="mt-3 text-[14px]">From next week on, every move shows up here with what you made and how it did.</p>
        : (
          <ul className="mt-3">
            {data.past.slice(0, 24).map((m) => {
              const [words, tone] = outcome(m.result)
              return (
                <li key={m.week + m.key} className="grid grid-cols-[92px_220px_190px_minmax(0,1fr)] items-center gap-x-4 border-t border-[var(--border)] py-2 text-[13px] last:border-b">
                  <span className="text-[var(--ink-secondary)]">{day(m.week)}</span><span>{title(m)}</span><span><Tag tone={tone}>{words}</Tag></span><span className="truncate text-[var(--ink-secondary)]" title={m.result.title}>{m.result.title}</span>
                </li>
              )
            })}
          </ul>
        )}
    </section>
  )
}
