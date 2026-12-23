import React, { useEffect, useRef, useState } from 'react'
import { ChevronRight, Loader2, Plus, Trash2, Wand2 } from 'lucide-react'
import { cn } from '@/lib/utils'
import { cardFields, cardLine, graphicsOf } from '@/lib/shortReview'
import { fieldText, withFieldText } from '@/lib/cardText'
import { Button } from './ui/primitives'
import { api } from '@/lib/api'

const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
const OFF = { kind: 'camera' } // he fills the screen instead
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

function BeforeAfter({ beat, next, pictures }) {
  return (
    <div className="grid grid-cols-2 gap-2 text-[13px]">
      {[['before', 'Now', beat], ['after', 'New', next]].map(([k, label, card]) => (
        <figure key={k} className="min-w-0 space-y-1">
          <figcaption className="text-[var(--ink-secondary)]">{label}</figcaption>
          {pictures?.[k]
            ? <img src={pictures[k]} alt={`${label}: ${cardLine(card)}`} className="w-full rounded-[7px]" />
            : <p className="rounded-[7px] border border-[var(--border)] p-2">{card ? cardLine(card) : 'No graphic here. You fill the screen.'}</p>}
        </figure>
      ))}
    </div>
  )
}

/** Graphics that say very little, written again from his own words. Nothing changes until he picks one. */
function WeakGraphics({ job, list, act, off }) {
  const [weak, setWeak] = useState({})
  const [ideas, setIdeas] = useState([])
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const alive = useRef(true)
  const url = `/api/shorts/jobs/${job.id}/graphics`
  const cards = JSON.stringify(list.map(({ beat }) => [beat.template, beat.props]))

  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])
  useEffect(() => {
    let gone = false
    const wait = setTimeout(() => api('GET', `${url}/weak`).then((res) => { if (!gone) setWeak(res?.weak || {}) }).catch(() => {}), 700) // after a change is saved
    return () => { gone = true; clearTimeout(wait) }
  }, [url, cards])

  const rewrite = async () => {
    setBusy(true)
    setError('')
    setNote('')
    try {
      if (!(await act.saveFirst())) return
      const res = await api('POST', `${url}/weak`)
      if (!alive.current) return
      if (res?.error) return setError(res.error)
      setIdeas(res?.ideas || [])
      if (!res?.ideas?.length) {
        setWeak({})
        setNote('Nothing better came up, so your graphics stay as they are.')
      }
    } catch (e) {
      if (alive.current) setError(e?.message || "That didn't work. Try again.")
    } finally {
      if (alive.current) setBusy(false)
    }
  }
  const settle = (picked) => {
    const ids = picked.map((i) => i.id)
    setIdeas((all) => all.filter((i) => !ids.includes(i.id)))
    setWeak((all) => Object.fromEntries(Object.entries(all).filter(([id]) => !ids.includes(id))))
  }
  const use = (picked) => {
    const changes = picked.map((i) => ({ index: list.find(({ key }) => key === i.id)?.index, patch: i.new || OFF })).filter((c) => c.index !== undefined)
    if (changes.length) act.changeGraphics(changes, changes.length === 1 ? 'Graphic changed' : `${changes.length} graphics changed`)
    settle(picked)
  }
  const keep = (idea) => {
    settle([idea])
    api('POST', `${url}/keep`, { signs: [idea.sign] }).catch(() => {})
  }

  const shown = ideas.map((i) => ({ ...i, beat: list.find(({ key }) => key === i.id)?.beat })).filter((i) => i.beat)
  const count = list.filter(({ key }) => weak[key]).length
  if (note) return <p role="status" className="text-[13px] text-[var(--ink-secondary)]">{note}</p>
  if (!shown.length && !count) return null
  return (
    <div className="space-y-2 rounded-[10px] border border-[var(--border-strong)] p-2.5 text-[13px]">
      <div className="flex flex-wrap items-center gap-2">
        <p className="min-w-0 flex-1 font-medium">{shown.length ? 'Written again from what you say' : count === 1 ? "1 graphic doesn't say much" : `${count} graphics don't say much`}</p>
        {shown.length
          ? shown.length > 1 && <Button variant="primary" disabled={off} onClick={() => use(shown)}>Use all {shown.length}</Button>
          : <Button disabled={off || busy} onClick={rewrite}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}{busy ? 'Working on it' : count === 1 ? 'Rewrite it' : 'Rewrite them'}</Button>}
      </div>
      {!shown.length && (
        <ul className="space-y-0.5 text-[var(--ink-secondary)]">
          {list.filter(({ key }) => weak[key]).map(({ key, beat }) => <li key={key}>{clock(beat.start || 0)} {weak[key]}</li>)}
        </ul>
      )}
      {error && <p role="alert" className="text-rose-500">{error}</p>}
      {shown.map((i) => (
        <div key={i.id} className="space-y-2 border-t border-[var(--border)] pt-2">
          <p className="text-[var(--ink-secondary)]">{clock(i.beat.start || 0)} {i.why}</p>
          <BeforeAfter beat={i.beat} next={i.new} pictures={i.pictures} />
          <div className="flex flex-wrap gap-2">
            <Button variant={shown.length > 1 ? undefined : 'primary'} disabled={off} onClick={() => use([i])}>{i.new ? 'Use this' : 'Take it off'}</Button>
            <Button onClick={() => keep(i)}>Keep the old one</Button>
          </div>
        </div>
      ))}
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
            <Button disabled={off || busy} onClick={() => act.changeGraphics([{ index, patch: OFF }], 'Graphic taken off')}><Trash2 className="h-4 w-4" />Take it off</Button>
          </div>
          {error && <p role="alert" className="text-[13px] text-rose-500">{error}</p>}
          {idea && (
            <div className="space-y-2 rounded-[10px] border border-[var(--border-strong)] p-2.5">
              <BeforeAfter beat={beat} next={idea} pictures={idea.pictures} />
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
      <WeakGraphics job={job} list={list} act={act} off={off} />
      <ul className="overflow-hidden rounded-[8px] border border-[var(--border)]">
        {list.map(({ key, beat, index }) => (
          <Graphic key={key} job={job} beat={beat} index={index} open={open === key} onOpen={() => show(key, beat)} act={act} off={off} />
        ))}
      </ul>
    </div>
  )
}
