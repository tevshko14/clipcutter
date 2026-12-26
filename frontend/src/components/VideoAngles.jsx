import React, { useCallback, useEffect, useRef, useState } from 'react'
import { CalendarPlus, ChevronRight, ExternalLink, Loader2, RotateCw, Search } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { day } from '@/lib/channel'
import { STATUS, VERDICT, against, because, factsOf, notes, oldNote, ordered, toldOn } from '@/lib/angles'
import { Button, Tag } from '@/components/ui/primitives'

/** The angles for this week's stocks. Opening the page looks up the ones that have none yet. */
export function useAngles(on) {
  const [data, setData] = useState(null)
  const asked = useRef(false)
  const send = useCallback(async (body) => {
    const d = await api(body ? 'POST' : 'GET', '/api/channel/angles', body)
    if (!d.error) setData(d)
    else if (body) toast.error(d.error)
  }, [])
  useEffect(() => {
    if (!on || asked.current) return
    asked.current = true
    void send({ due: true })
  }, [on, send])
  const looking = data?.on && Object.values(data.looks).some((l) => l.looking)
  useEffect(() => {
    if (!looking) return undefined
    const t = setInterval(() => void send(), 4000)
    return () => clearInterval(t)
  }, [looking, send])
  return [data, send]
}

/** Under a move: is there enough for a new video, about what, and from which news. */
export function VideoAngles({ ticker, look, onLook, onMake }) {
  const [open, setOpen] = useState(-1)
  const [all, setAll] = useState(false)
  if (!look) return null
  const again = <Button size="xs" variant={look.at ? 'ghost' : 'secondary'} onClick={onLook}>{look.at ? <RotateCw className="h-3 w-3" /> : <Search className="h-3 w-3" />}{look.at ? 'Look again' : 'Find an angle'}</Button>
  const busy = look.looking && <p className="flex items-center gap-2 text-[13px] text-[var(--ink-secondary)]"><Loader2 className="h-3.5 w-3.5 animate-spin" />Looking for news and holding it against your {ticker} videos. This takes a few minutes, and you can leave this page.</p>
  if (!look.at) return <div className="mt-3 flex flex-wrap items-center gap-2">{busy || <>{look.problem && <span className="text-[13px] text-[var(--ink-secondary)]">{look.problem}</span>}{again}</>}</div>

  const [words, tone] = VERDICT[look.verdict]
  const used = new Set(look.angles.flatMap((a) => a.facts))
  const rest = ordered(look.facts.filter((f) => !used.has(f.id)))
  return (
    <div data-angles={ticker} className="mt-3 max-w-[760px]">
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[13px] text-[var(--ink-secondary)]">
        <Tag tone={look.old ? 'neutral' : tone}>{words}</Tag><span>{because(look)}</span>
      </div>
      {(look.old || look.problem) && <p className="mt-1 text-[13px] text-[var(--warn)]">{look.problem || oldNote(look)}</p>}
      {look.angles.length > 0 && (
        <ul className="mt-2.5 rounded-[8px] border border-[var(--border)]">
          {look.angles.map((a, i) => (
            <li key={a.question} className="border-t border-[var(--border)] first:border-t-0">
              <button type="button" aria-expanded={open === i} onClick={() => setOpen(open === i ? -1 : i)} className="flex w-full cursor-pointer items-center gap-2 px-3 py-2.5 text-left hover:bg-[var(--surface-hover)]">
                <ChevronRight className={`h-3.5 w-3.5 shrink-0 text-[var(--ink-muted)] transition-transform ${open === i ? 'rotate-90' : ''}`} />
                <span className="min-w-0 flex-1 text-[15px] font-medium leading-snug">{a.question}</span>
                {i > 0 && <Tag tone={VERDICT[a.verdict][1]}>{VERDICT[a.verdict][0]}</Tag>}
              </button>
              {open === i && <Angle look={look} angle={a} onMake={onMake && (() => onMake({ ticker, title: a.question, notes: notes(look, a) }))} />}
            </li>
          ))}
        </ul>
      )}
      {rest.length > 0 && (
        <>
          <button type="button" aria-expanded={all} onClick={() => setAll(!all)} className="mt-2 cursor-pointer text-[13px] text-[var(--info)] hover:underline">{all ? 'Hide' : 'Show'} {rest.length} more {rest.length === 1 ? 'fact' : 'facts'} that fit no angle</button>
          {all && <Facts facts={rest} />}
        </>
      )}
      {look.coming.length > 0 && (
        <div className="mt-2.5 text-[13px]">
          <h4 className="font-medium">Coming up</h4>
          <ul className="mt-0.5 space-y-0.5">{look.coming.map((c) => <li key={c.date + c.what} className="flex gap-3"><span className="w-[48px] shrink-0 tabular-nums">{day(c.date)}</span><span className="text-[var(--ink-secondary)]">{c.what}{c.sure || /confirm/i.test(c.what) ? '' : `${/[.!?]$/.test(c.what) ? '' : '.'} Date not confirmed.`}</span></li>)}</ul>
        </div>
      )}
      {busy ? <div className="mt-2">{busy}</div> : <p className="mt-1.5 flex flex-wrap items-center gap-x-1.5 text-[12px] text-[var(--ink-muted)]">Looked on {day(look.at.slice(0, 10))}. {against(look)} {again}</p>}
    </div>
  )
}

function Angle({ look, angle: a, onMake }) {
  return (
    <div className="px-3 pb-3 pl-[34px] text-[14px] leading-relaxed">
      <p className="text-[var(--ink-secondary)]">{a.why}</p>
      {a.before && <p className="mt-1.5 text-[13px] text-[var(--warn)]">Going by the title, you may have covered this before: {a.before.title} ({day(a.before.date, true)}). Make sure this one adds something new.</p>}
      {a.points.length > 0 && <ol className="mt-2 list-decimal space-y-0.5 pl-5">{a.points.map((p) => <li key={p}>{p}</li>)}</ol>}
      <h4 className="mt-3 text-[13px] font-medium">The facts behind it</h4>
      <Facts facts={ordered(factsOf(look, a))} />
      {a.counter && <p className="mt-2.5 text-[13px]"><b className="font-medium">The other side:</b> <span className="text-[var(--ink-secondary)]">{a.counter}</span></p>}
      {a.repeats && <p className="mt-1 text-[13px]"><b className="font-medium">Don't repeat:</b> <span className="text-[var(--ink-secondary)]">{a.repeats}</span></p>}
      {a.missing && <p className="mt-1 text-[13px]"><b className="font-medium">Find out first:</b> <span className="text-[var(--ink-secondary)]">{a.missing}</span></p>}
      {onMake && <Button size="sm" className="mt-3" onClick={onMake}><CalendarPlus className="h-3.5 w-3.5" />Make this video</Button>}
    </div>
  )
}

function Facts({ facts }) {
  return (
    <ul className="mt-1 space-y-1.5 text-[13px] leading-relaxed">
      {facts.map((f) => (
        <li key={f.id} className={f.covered ? 'opacity-60' : ''}>
          <span className="font-medium">{f.headline}</span>. <span className="text-[var(--ink-secondary)]">{f.what}</span>{' '}
          <span className="whitespace-nowrap text-[var(--ink-muted)]">{f.date ? day(f.date) : 'No date'} · {STATUS[f.status]} · </span>
          <a href={f.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[var(--info)] hover:underline">{f.source || 'Source'}<ExternalLink className="h-3 w-3" /></a>
          {f.covered && <span className="ml-1.5 text-[var(--ink-secondary)]">{toldOn(f)}</span>}
        </li>
      ))}
    </ul>
  )
}
