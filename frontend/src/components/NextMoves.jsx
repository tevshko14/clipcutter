import React, { useCallback, useEffect, useState } from 'react'
import { CalendarPlus, Check, Info, Loader2, X } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { day, many } from '@/lib/channel'
import { SURE, alsoPeople, outcome, replayed, soFar, title, why } from '@/lib/nextMoves'
import { agrees, fell } from '@/lib/worth'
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
  async function skip(m) {
    if (await change({ key: m.key, skip: true })) toast('Off this week\'s list', { description: title(m), action: { label: 'Undo', onClick: () => change({ key: m.key, skip: false }) } })
  }

  if (!data) return error
    ? <p className="py-20 text-center text-[14px] text-[var(--ink-secondary)]">{error} <Button size="xs" className="ml-2" onClick={load}>Try again</Button></p>
    : <div className="flex justify-center py-20"><Loader2 className="h-5 w-5 animate-spin text-[var(--ink-muted)]" /></div>
  const knob = <ToggleSwitch id="next-moves-on" checked={data.on} onCheckedChange={(on) => change({ on })} label="Next moves" />
  if (!data.on) return <div className="mt-6 flex items-center justify-between gap-6"><p className="text-[14px] text-[var(--ink-secondary)]">Next moves is off. Everything else in Insights works as before.</p>{knob}</div>

  const list = data.moves.filter((m) => m.result.state !== 'skipped')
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
      <div className="mt-2.5 flex flex-wrap items-center gap-x-5 gap-y-2">{angles && list.some((m) => m.ticker) && <ToggleSwitch id="angles-on" checked={angles.on} onCheckedChange={(on) => askAngles(on ? { on, due: true } : { on })} label="Look up what each video could be about" />}<ToggleSwitch id="people-on" checked={data.people.on} onCheckedChange={(people) => change({ people })} label="Show who brings new people" /><Turned data={data} /></div>
      <ol className="mt-4">
        {list.map((m) => (
          <li key={m.key} data-move={m.key} className="flex flex-wrap items-start gap-x-6 gap-y-3 border-t border-[var(--border)] py-4 last:border-b">
            <div className="min-w-[280px] flex-1">
              <h3 className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[17px] font-semibold tracking-[-0.015em]">{title(m)}
                {m.kind === 'hold' ? <Way way="cooling" /> : <Tag tone={m.sure === 'strong' ? 'ok' : 'neutral'}>{SURE[m.sure]}</Tag>}
              </h3>
              <p className="mt-1 max-w-[74ch] text-[14px] leading-relaxed text-[var(--ink-secondary)]">{why(m, data.lines.Video.rows[m.ticker]?.fresh, m.fell ? fell(m.fell) : '')}{m.also ? agrees(m.also) : ''}{['due', 'rising'].includes(m.kind) ? alsoPeople(data.people.rows?.[m.ticker], data.people.usual) : ''}</p>
              {['done', 'waiting'].includes(m.result.state) && <p className="mt-1 text-[13px]"><Check className="mr-1 inline h-3.5 w-3.5 text-[var(--ok)]" />{m.result.title}</p>}
              {angles?.on && m.result.state === 'open' && <VideoAngles ticker={m.ticker} look={angles.looks[m.ticker]} onLook={() => askAngles({ ticker: m.ticker })} onMake={onMake} />}
            </div>
            <div className="flex shrink-0 items-center gap-1.5">
              {['due', 'rising', 'people'].includes(m.kind) && m.result.state === 'open' && (m.card
                ? <Button size="sm" variant="ghost" title={m.card.title} onClick={() => onOpenCard?.(m.card.id)}><Check className="h-3.5 w-3.5" />Planned for {day(m.card.date)}</Button>
                : <Button size="sm" onClick={() => onMake?.({ ticker: m.ticker })}><CalendarPlus className="h-3.5 w-3.5" />Make a video</Button>)}
              {m.result.state === 'open' && <Button size="icon" variant="ghost" title="Not this week" aria-label={`Not this week: ${title(m)}`} onClick={() => skip(m)}><X className="h-4 w-4" /></Button>}
            </div>
          </li>
        ))}
      </ol>

      <StockLines lines={data.lines} today={data.read} people={data.people} />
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
