import React, { useCallback, useEffect, useState } from 'react'
import { CalendarPlus, Check, ChevronDown, Info, Loader2, SlidersHorizontal, X } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { VERDICT } from '@/lib/angles'
import { day, many } from '@/lib/channel'
import { STEPS, cardFor, dismissedTitle, fromEarnings, howItGrows, rowTitle, rows, whyNow } from '@/lib/moveRows'
import { SURE, outcome, replayed, soFar, title, why } from '@/lib/nextMoves'
import { agrees, fell } from '@/lib/worth'
import { Label } from '@/components/ChannelLabel'
import { StockLines } from '@/components/StockLines'
import { VideoAngles, useAngles } from '@/components/VideoAngles'
import { Way } from '@/components/Way'
import { Tip } from '@/components/ui/Tip'
import { Button, Modal, Tag, ToggleSwitch } from '@/components/ui/primitives'

const OFF = 'cc_next_moves_off' // only so Insights opens on the right tab; the app itself keeps the real switch
export const movesOff = () => localStorage.getItem(OFF) === '1'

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
  async function dismiss(m) {
    const d = await api('POST', '/api/channel/moves', { dismiss: m.key })
    if (!take(d)) return toast.error(d.error)
    const gone = d.gone.find((g) => g.key === m.key)
    return toast('Dismissed', { description: rowTitle(m), action: gone && { label: 'Undo', onClick: () => change({ back: gone.about }) } })
  }

  const loading = data?.plans?.loading // the earnings dates are on their way
  useEffect(() => {
    if (!loading) return undefined
    const t = setTimeout(load, 3000)
    return () => clearTimeout(t)
  }, [loading, data, load])

  if (!data) return error
    ? <p className="py-20 text-center text-[14px] text-[var(--ink-secondary)]">{error} <Button size="xs" className="ml-2" onClick={load}>Try again</Button></p>
    : <div className="flex justify-center py-20"><Loader2 className="h-5 w-5 animate-spin text-[var(--ink-muted)]" /></div>
  const knob = <ToggleSwitch id="next-moves-on" checked={data.on} onCheckedChange={(on) => change({ on })} label="Next moves" />
  if (!data.on) return <div className="mt-6 flex items-center justify-between gap-6"><p className="text-[14px] text-[var(--ink-secondary)]">Next moves is off. Everything else in Insights works as before.</p>{knob}</div>

  const { now, later } = rows(data)
  const row = (m) => {
    const look = angles?.on ? angles.looks[m.ticker] : null
    return <Move key={m.key} m={m} data={data} look={look} onLook={() => askAngles({ ticker: m.ticker })} onMake={onMake} onOpenCard={onOpenCard} onDismiss={() => dismiss(m)} />
  }
  return (
    <>
      <div className="mt-6 flex items-start justify-between gap-6">
        <h2 className="text-[26px] font-semibold leading-tight tracking-[-0.025em]">{now.length ? `${many(now.length, 'move')} for this week` : 'Nothing special to do this week'}</h2>
        <div className="shrink-0 pt-1.5">{knob}</div>
      </div>
      <p className="mt-2 max-w-[104ch] text-[14px] leading-relaxed text-[var(--ink-secondary)]">
        Worked out from your own numbers of {day(data.read)}{data.plans.on && ', your monthly series and coming earnings'}. Click one to see more.
        {data.numbers_old > 14 && ` Those numbers are ${data.numbers_old} days old, so a new export makes this sharper.`}
      </p>
      <div className="mt-2.5 flex flex-wrap items-center gap-x-5 gap-y-2"><Options data={data} angles={angles} askAngles={askAngles} change={change} /><Turned data={data} /></div>
      <ol className="mt-3 divide-y divide-[var(--border)] border-y border-[var(--border)]">{now.map(row)}</ol>
      {later.length > 0 && (
        <section className="mt-8">
          <h2 className="text-[18px] font-semibold tracking-[-0.02em]">Coming up</h2>
          <p className="mt-0.5 max-w-[100ch] text-[13px] leading-relaxed text-[var(--ink-secondary)]">{fromEarnings(data.plans.streams)}</p>
          <ol className="mt-2 divide-y divide-[var(--border)] border-y border-[var(--border)]">{later.map(row)}</ol>
        </section>
      )}

      <StockLines lines={data.lines} today={data.read} people={data.people} />
    </>
  )
}

/** One move: closed it says what, why now and what it does for the channel. The rest is a click away. */
function Move({ m, data, look, onLook, onMake, onOpenCard, onDismiss }) {
  const [open, setOpen] = useState(false)
  const plan = m.kind === 'series' || m.kind === 'earnings'
  const step = m.kind === 'earnings' ? m.steps.find((s) => s.step === m.next) : null
  const card = plan ? (step ? step.card : m.card) : m.card
  const made = !plan && ['done', 'waiting'].includes(m.result.state)
  const waits = plan ? m.now && m.next !== 'stream' : m.kind !== 'hold' && m.result.state === 'open'
  const now = whyNow(m, look), grows = howItGrows(m, { people: data.people.rows?.[m.ticker], usual: data.people.usual, streams: data.plans.streams })
  const make = (seed) => onMake?.(seed)
  // The whole row opens and closes it, except its buttons and links, or when he is selecting text.
  const click = (e) => {
    if (e.target.closest('a, button:not([data-toggle])') || (window.getSelection()?.toString() && !e.target.closest('[data-toggle]'))) return
    setOpen(!open)
  }
  return (
    <li data-move={m.key} className={open ? 'pb-5' : ''}>
      <div onClick={click} className={`-mx-3 flex cursor-pointer items-start gap-3 px-3 py-3.5 transition-colors ${open ? '' : 'hover:bg-[var(--surface-hover)]'}`}>
        <button type="button" data-toggle aria-expanded={open} className="flex min-w-0 flex-1 cursor-pointer items-start gap-3 text-left">
          <ChevronDown className={`mt-1 h-4 w-4 shrink-0 text-[var(--ink-muted)] transition-transform ${open ? '' : '-rotate-90'}`} />
          <span className="min-w-0 flex-1">
            <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="text-[16px] font-semibold leading-[1.4]">{rowTitle(m)}</span>
              {m.ticker && m.kind !== 'series' && <Label ticker={m.ticker} />}
              {m.kind === 'hold' ? <Way way="cooling" /> : !plan && <Tag tone={m.sure === 'strong' ? 'ok' : 'neutral'}>{SURE[m.sure]}</Tag>}
              {look?.at && !look.old && !plan && m.kind !== 'hold' && <Tag tone={VERDICT[look.verdict][1]}>{VERDICT[look.verdict][0]}</Tag>}
            </span>
            <span className="mt-1 block max-w-[104ch] text-[14px] leading-normal text-[var(--ink-secondary)]">{now} {grows}</span>
            {made && <span className="mt-1 block text-[13px]"><Check className="mr-1 inline h-3.5 w-3.5 text-[var(--ok)]" />{m.result.title}</span>}
          </span>
        </button>
        <div className="flex shrink-0 items-center gap-1.5">
          {waits && (card
            ? <Button size="sm" variant="ghost" title={card.title} onClick={() => onOpenCard?.(card.id)}><Check className="h-3.5 w-3.5" />Planned for {day(card.date)}</Button>
            : <Button size="sm" onClick={() => make(cardFor(m, look))}><CalendarPlus className="h-3.5 w-3.5" />Make a video</Button>)}
          {!made && <Button size="icon" variant="ghost" title="Dismiss" aria-label={`Dismiss: ${rowTitle(m)}`} onClick={onDismiss}><X className="h-4 w-4" /></Button>}
        </div>
      </div>
      {open && (
        <div className="pl-7">
          {m.kind === 'earnings' && <Steps m={m} onMake={(s) => make(cardFor(m, look, s))} onOpenCard={onOpenCard} />}
          {m.kind === 'series' && <p className="max-w-[74ch] text-[14px] leading-relaxed text-[var(--ink-secondary)]">The card is filled in as "{m.title}", like your last one. Change it as you like.</p>}
          {!plan && <p className="max-w-[74ch] text-[14px] leading-relaxed text-[var(--ink-secondary)]">{why(m, data.lines.Video.rows[m.ticker]?.fresh, m.fell ? fell(m.fell) : '')}{m.also ? agrees(m.also) : ''}</p>}
          {look && (plan ? m.now && look.at : m.result.state === 'open') && <VideoAngles ticker={m.ticker} look={look} onLook={onLook} onMake={onMake} />}
        </div>
      )}
    </li>
  )
}

/** The uploads one earnings report can bring, each with its day. */
function Steps({ m, onMake, onOpenCard }) {
  return (
    <ul className="max-w-[760px] divide-y divide-[var(--border)] rounded-[8px] border border-[var(--border)] text-[14px]">
      {m.steps.map((s) => {
        const last = m.last[s.step]
        return (
          <li key={s.step} data-step={s.step} className={`flex items-center gap-4 px-3 py-2.5 ${s.gone ? 'opacity-60' : ''}`}>
            <span className="w-[52px] shrink-0 tabular-nums text-[var(--ink-secondary)]">{day(s.date)}</span>
            <span className="min-w-0 flex-1"><span className="font-medium">{STEPS[s.step]}</span>
              <span className="block text-[13px] text-[var(--ink-secondary)]">{s.done ? s.done : last ? `Last time: ${last.title}` : 'You didn\'t make one last time.'}</span></span>
            {s.done ? <span className="inline-flex shrink-0 items-center gap-1 text-[13px] text-[var(--ok)]"><Check className="h-3.5 w-3.5" />Out</span>
              : s.gone ? <span className="shrink-0 text-[13px] text-[var(--ink-muted)]">{s.step === 'stream' ? 'Over' : 'Not made'}</span>
                : s.step === 'stream' ? <span className="shrink-0 text-[13px] text-[var(--ink-muted)]">On the day</span>
                  : s.card ? <Button size="xs" variant="ghost" title={s.card.title} onClick={() => onOpenCard?.(s.card.id)}><Check className="h-3 w-3" />Planned for {day(s.card.date)}</Button>
                    : <Button size="xs" variant="secondary" onClick={() => onMake(s.step)}><CalendarPlus className="h-3 w-3" />Make a video</Button>}
          </li>
        )
      })}
    </ul>
  )
}

/** The parts he can turn off, and what he dismissed. */
function Options({ data, angles, askAngles, change }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className="inline-flex cursor-pointer items-center gap-1.5 text-[13px] text-[var(--ink-secondary)] hover:text-[var(--ink)]"><SlidersHorizontal className="h-3.5 w-3.5" />Options{data.gone.length > 0 && ` and ${data.gone.length} dismissed`}</button>
      <Modal open={open} onOpenChange={setOpen} title="What Next moves shows" maxWidth="max-w-[560px]">
        <div className="flex flex-col items-start gap-3">
          <ToggleSwitch id="plans-on" checked={data.plans.on} onCheckedChange={(plans) => change({ plans })} label="Your monthly series and coming earnings" />
          <ToggleSwitch id="people-on" checked={data.people.on} onCheckedChange={(people) => change({ people })} label="Who brings new people" />
          {angles && <ToggleSwitch id="angles-on" checked={angles.on} onCheckedChange={(on) => askAngles(on ? { on, due: true } : { on })} label="Look up what each video could be about" />}
        </div>
        <h3 className="mt-6 text-[14px] font-semibold">Dismissed</h3>
        <p className="mt-0.5 text-[13px] text-[var(--ink-secondary)]">These stay away. One only comes back after you made that video yourself, when a stock cools again, or for the next earnings.</p>
        {data.gone.length === 0 && <p className="mt-2 text-[13px] text-[var(--ink-muted)]">Nothing so far.</p>}
        <ul className="mt-2 max-h-[40vh] divide-y divide-[var(--border)] overflow-y-auto">
          {data.gone.map((g) => <li key={g.about} className="flex items-center justify-between gap-4 py-1.5 text-[14px]"><span>{dismissedTitle(g)} <span className="text-[13px] text-[var(--ink-muted)]">{day(g.at)}</span></span><Button size="xs" variant="ghost" onClick={() => change({ back: g.about })}>Bring back</Button></li>)}
        </ul>
      </Modal>
    </>
  )
}

const KINDS = { due: 'videos on a stock that is due', rising: 'riding a rising stock', people: 'videos for new people', interview: 'CEO interviews', money: 'videos about your trades' }

/** How earlier moves turned out: in short on hover, and move by move once there are some. */
function Turned({ data }) {
  const [open, setOpen] = useState(false)
  const said = replayed(data.replay)
  const stopped = data.stopped.map((k) => KINDS[k]).filter(Boolean).join(', ')
  const text = [said && `Replayed over the last year, only with what was known then: ${said}`, soFar(data.past) || 'From next week on you can click here to see every move with what you made and how it did.', stopped && `Stopped, because it didn't work often enough: ${stopped}.`].filter(Boolean).join(' ')
  const face = <><Info className="h-3.5 w-3.5" />How they turn out</>
  const look = 'items-center gap-1.5 text-[13px] text-[var(--ink-secondary)]'
  if (!data.past.length) return <Tip text={text} className={`cursor-help rounded-[6px] ${look}`}>{face}</Tip>
  return (
    <>
      <Tip text={text} focusable={false}><button type="button" onClick={() => setOpen(true)} className={`inline-flex cursor-pointer hover:text-[var(--ink)] ${look}`}>{face}</button></Tip>
      <Modal open={open} onOpenChange={setOpen} title="How the moves turned out" description={text} maxWidth="max-w-[860px]">
        <ul className="max-h-[60vh] overflow-y-auto">
          {data.past.slice(0, 52).map((m) => {
            const [words, tone] = outcome(m.result, m.kind)
            return (
              <li key={m.week + m.key} className="grid grid-cols-[60px_210px_190px_minmax(0,1fr)] items-center gap-x-4 border-t border-[var(--border)] py-2 text-[13px] first:border-t-0">
                <span className="text-[var(--ink-secondary)]">{day(m.week)}</span><span>{title(m)}</span><span><Tag tone={tone}>{words}</Tag></span><span className="truncate text-[var(--ink-secondary)]" title={m.result.title}>{m.result.title}</span>
              </li>
            )
          })}
        </ul>
      </Modal>
    </>
  )
}
