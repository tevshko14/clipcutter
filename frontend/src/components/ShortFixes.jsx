import React, { useEffect, useRef, useState } from 'react'
import { ChevronRight, Loader2, Plus, Trash2, Wand2 } from 'lucide-react'
import { cn } from '@/lib/utils'
import { cardFields, cardLine, graphicsOf } from '@/lib/shortReview'
import { fieldText, withFieldText } from '@/lib/cardText'
import { Button } from './ui/primitives'
import { api } from '@/lib/api'

const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
const field = 'w-full rounded-[7px] border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1.5 text-[13px] text-[var(--ink)]'

/** What he says after the Short ends. Picking a sentence adds it and any before it. */
export function NextLines({ job, off, onAdd }) {
  const [lines, setLines] = useState([])
  const segments = job.spec?.segments || []
  const end = segments[segments.length - 1]?.end
  useEffect(() => {
    let gone = false
    setLines([])
    api('GET', `/api/shorts/jobs/${job.id}/next-lines`).then((res) => { if (!gone) setLines(res?.lines || []) }).catch(() => {})
    return () => { gone = true }
  }, [job.id, end])
  if (!lines.length) return null
  return (
    <div className="space-y-1">
      <p className="text-[13px] text-[var(--ink-secondary)]">You say next. Click how far to go:</p>
      <ul className="overflow-hidden rounded-[8px] border border-[var(--border)]">
        {lines.map((l) => (
          <li key={l.through} className="border-t border-[var(--border)] first:border-t-0">
            <button type="button" disabled={off} onClick={() => onAdd(l.through)}
              className="flex w-full cursor-pointer items-start gap-2 px-2.5 py-2 text-left text-[13px] hover:bg-[var(--surface-hover)] disabled:cursor-default disabled:opacity-50">
              <Plus className="mt-0.5 h-3.5 w-3.5 shrink-0" /><span className="min-w-0 flex-1">{l.text}</span>
              <span className="shrink-0 text-[var(--ink-muted)]">+{l.seconds < 1 ? '1' : Math.round(l.seconds)}s</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

function Graphic({ job, beat, index, open, onOpen, act, off }) {
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [idea, setIdea] = useState(null)
  const latest = useRef(0)
  const row = useRef(null)
  const id = String(beat.id || `b${index + 1}`)

  useEffect(() => { if (open) row.current?.scrollIntoView({ block: 'nearest' }) }, [open])

  const ask = async () => {
    if (!note.trim() || busy) return
    const mine = ++latest.current
    setBusy(true)
    setError('')
    setIdea(null)
    try {
      if (!(await act.saveFirst())) return
      const res = await api('POST', `/api/shorts/jobs/${job.id}/graphics/${encodeURIComponent(id)}/suggest`, { note })
      if (mine !== latest.current) return
      if (res?.error) setError(res.error)
      else setIdea(res)
    } catch (e) {
      if (mine === latest.current) setError(e?.message || "That didn't work. Try again.")
    } finally {
      if (mine === latest.current) setBusy(false)
    }
  }
  const use = () => {
    act.changeGraphic(index, { template: idea.template, props: idea.props })
    setIdea(null)
    setNote('')
  }

  return (
    <li ref={row} className="border-t border-[var(--border)] first:border-t-0">
      <button type="button" aria-expanded={open} onClick={onOpen} className="flex w-full cursor-pointer items-center gap-2 px-2.5 py-2 text-left text-[13px] hover:bg-[var(--surface-hover)]">
        <ChevronRight className={cn('h-3.5 w-3.5 shrink-0 transition-transform', open && 'rotate-90')} />
        <span className="w-9 shrink-0 font-mono-ui text-[var(--ink-muted)]">{clock(beat.start || 0)}</span>
        <span className="min-w-0 flex-1 truncate">{cardLine(beat)}</span>
      </button>
      {open && (
        <div className="space-y-3 px-3 pb-3 pt-1">
          <label className="block space-y-1 text-[13px]">
            <span className="font-medium">What's wrong with it?</span>
            <textarea value={note} disabled={busy} rows={2} maxLength={600} onChange={(e) => setNote(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void ask() } }}
              placeholder="There's no number here, just show the word IF" className={cn(field, 'resize-y')} />
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="primary" disabled={off || busy || !note.trim()} onClick={ask}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}{busy ? 'Working on it' : 'Fix it'}</Button>
            <Button disabled={off || busy} onClick={() => act.removeGraphic(index)}><Trash2 className="h-4 w-4" />Take it off</Button>
          </div>
          {error && <p role="alert" className="text-[13px] text-rose-500">{error}</p>}
          {idea && (
            <div className="space-y-2 rounded-[10px] border border-[var(--border-strong)] p-2.5">
              <div className="grid grid-cols-2 gap-2 text-[13px]">
                {[['before', 'Now'], ['after', 'New']].map(([k, label]) => (
                  <figure key={k} className="min-w-0 space-y-1">
                    <figcaption className="text-[var(--ink-secondary)]">{label}</figcaption>
                    {idea.pictures?.[k]
                      ? <img src={idea.pictures[k]} alt={`${label}: ${cardLine(k === 'after' ? idea : beat)}`} className="w-full rounded-[7px]" />
                      : <p className="rounded-[7px] border border-[var(--border)] p-2">{cardLine(k === 'after' ? idea : beat)}</p>}
                  </figure>
                ))}
              </div>
              {idea.unsaid?.length > 0 && <p className="text-[13px] text-[var(--ink-secondary)]">You don't say this in the video: {idea.unsaid.join(', ')}. Use it only if it's right.</p>}
              <div className="flex flex-wrap gap-2">
                <Button variant="primary" onClick={use}>Use this</Button>
                <Button onClick={() => setIdea(null)}>Keep the old one</Button>
              </div>
            </div>
          )}
          {!idea && cardFields(beat).length > 0 && (
            <div className="space-y-1.5">
              <p className="text-[13px] text-[var(--ink-secondary)]">Or change the words yourself</p>
              {cardFields(beat).map(({ path, name }) => (
                <input key={path} aria-label={name} title={name} value={fieldText(beat.props, path)} disabled={off || busy} className={field}
                  onChange={(e) => act.changeGraphic(index, { props: withFieldText(beat.props, path, e.target.value) })} />
              ))}
            </div>
          )}
        </div>
      )}
    </li>
  )
}

/** Every graphic in the Short, opened at the one he stopped the video on. */
export function GraphicFixes({ job, act, off, videoRef, live }) {
  const list = graphicsOf(job.spec)
  const at = () => (live && videoRef.current?.currentTime) || 0
  const [open, setOpen] = useState(() => {
    const now = at()
    return now ? list.find(({ beat }) => now >= (beat.start || 0) && now < (beat.end || 0))?.key ?? null : null
  })
  if (!list.length) return null
  const show = (key, beat) => {
    setOpen(open === key ? null : key)
    const video = live && videoRef.current
    if (open !== key && video) {
      video.pause()
      video.currentTime = Math.min((beat.start || 0) + 4, (beat.end || 0) - 0.3) // by then everything on it has appeared
    }
  }
  return (
    <div className="space-y-1.5">
      <h4 className="text-[13px] font-medium">Graphics</h4>
      <ul className="overflow-hidden rounded-[8px] border border-[var(--border)]">
        {list.map(({ key, beat, index }) => (
          <Graphic key={key} job={job} beat={beat} index={index} open={open === key} onOpen={() => show(key, beat)} act={act} off={off} />
        ))}
      </ul>
    </div>
  )
}
