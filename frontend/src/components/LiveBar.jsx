import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { Bookmark, ExternalLink, RotateCw, Scissors, Undo2, X } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { elapsed, hms, markRows, marksFor, other } from '@/lib/liveShow'
import { Button } from '@/components/ui/primitives'

const Live = createContext({ show: null, entries: [], last: null, mark: () => {} })
export const useLive = () => useContext(Live)

const EVERY = 10_000
const NAME = { timestamp: 'Timestamp', clip: 'Clip' }
const ICON = { timestamp: Bookmark, clip: Scissors }
const WHY = { timestamp: 'Mark this moment', clip: 'Mark a moment for a Short' }
const THERE = { timestamp: 'To timestamps', clip: 'To clips' }

/** Knows whether a show is live on any screen, and saves marks to the same lists as the livestream page. */
export function LiveProvider({ view, onOpenShow, children }) {
  const [show, setShow] = useState(null)
  const [entries, setEntries] = useState([])
  const [last, setLast] = useState(null) // the newest mark made here: { key, id, type, at, note, state }
  const [panel, setPanel] = useState(false) // the side bar panel is on screen, so the strip at the bottom isn't needed
  const [market, setMarket] = useState(false) // Market Desk is on screen
  const asked = useRef(0)

  const refresh = useCallback(async () => {
    const mine = ++asked.current
    const d = await api('GET', '/api/live-now')
    if (d.error || mine !== asked.current) return // a hiccup must not make the bar disappear mid-show
    setShow(d.show)
    setEntries(d.entries || [])
    if (!d.show) setLast(null)
  }, [])

  useEffect(() => {
    void refresh()
    const timer = setInterval(refresh, EVERY)
    window.addEventListener('focus', refresh)
    return () => { clearInterval(timer); window.removeEventListener('focus', refresh) }
  }, [refresh, view])

  const save = useCallback(async (m) => {
    setLast({ ...m, state: 'saving' })
    let d
    for (let go = 0; go < 3; go += 1) { // a moment on stream can't be repeated, so it tries again by itself first
      if (go) await new Promise((r) => setTimeout(r, 1500))
      d = await api('POST', `/api/shows/${m.show}/entries`, { type: m.type, note: m.note, elapsed_seconds: m.at })
      if (!d.error) break
    }
    if (d.error) toast.error(`${NAME[m.type]} at ${hms(m.at)} isn't saved yet. ${d.error}`)
    setLast((l) => (l?.key === m.key ? { ...l, id: d.entry_id || '', state: d.error ? 'failed' : 'saved' } : l))
    void refresh()
    return d.entry_id || ''
  }, [refresh])

  // The time is the moment of the click. The mark is saved right away, the note can follow.
  const mark = useCallback((type, note = '') => {
    if (!show) return
    void save({ key: Date.now() + Math.random(), show: show.id, type, note, at: elapsed(show), typing: !note })
  }, [show, save])

  const undo = useCallback(async () => {
    if (last?.id) {
      const d = await api('DELETE', `/api/show-entries/${last.id}`)
      if (d.error) { toast.error(d.error); return }
    }
    setLast(null)
    void refresh()
  }, [last, refresh])

  // Clicked the wrong button: the mark changes lists and keeps its note and time.
  const move = useCallback(async (id, type) => {
    const d = await api('PUT', `/api/show-entries/${id}`, { type })
    if (d.error) { toast.error(`That mark isn't moved. ${d.error}`); return }
    setLast((l) => (l?.id === id ? { ...l, type } : l))
    setEntries((list) => list.map((e) => (e.id === id ? { ...e, type } : e)))
    void refresh()
  }, [refresh])

  const value = useMemo(() => ({ show, entries, last, setLast, mark, save, undo, move, refresh, panel, setPanel, market, setMarket, onOpenShow }), [show, entries, last, mark, save, undo, move, refresh, panel, market, onOpenShow])
  return <Live.Provider value={value}>{children}</Live.Provider>
}

/** The strip at the bottom while a show is live. The livestream page has its own, so it's hidden there. */
export function LiveBar({ hidden }) {
  const { show, entries, last, save, undo, move, refresh, panel, onOpenShow } = useLive()
  // No hot keys on purpose: during a show Tevis works in other windows, and a stray key must never leave a mark.
  if (!show || hidden || panel) return null

  const n = (type) => entries.filter((e) => e.type === type).length
  const count = (k, one) => `${k} ${one}${k === 1 ? '' : 's'}`
  return (
    <div role="region" aria-label="Live show" className="flex h-[52px] shrink-0 items-center gap-3 border-t border-[var(--border-strong)] bg-[var(--surface)] px-4 text-[14px] text-[var(--ink)]">
      <span className="flex shrink-0 items-center gap-2 font-semibold" title={show.title}>
        <span className="h-2 w-2 rounded-full bg-[var(--brand)]" />Live <Clock show={show} />
      </span>
      <MarkButtons className="shrink-0" />
      {last ? (
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <span className="shrink-0 tabular-nums text-[var(--ink-secondary)]"><span className="hidden lg:inline">{NAME[last.type]} at </span>{hms(last.at)}</span>
          <Note key={last.key} last={last} refresh={refresh} />
          {last.state === 'failed'
            ? <Button variant="ghost" size="xs" className="shrink-0" onClick={() => save(last)}><RotateCw className="h-3 w-3" />Save again</Button>
            : <>
              <Button variant="ghost" size="xs" className="shrink-0" disabled={last.state === 'saving'} title="Keeps its note and time" onClick={() => move(last.id, other(last.type))}>{THERE[other(last.type)]}</Button>
              <Button variant="ghost" size="xs" className="shrink-0" disabled={last.state === 'saving'} onClick={undo}><Undo2 className="h-3 w-3" />Undo</Button>
            </>}
        </div>
      ) : <span className="min-w-0 flex-1 truncate text-[13px] text-[var(--ink-secondary)]">Click at the moment, then type a note if you want one.</span>}
      <button type="button" onClick={onOpenShow} title="Open the livestream page" className="hidden shrink-0 cursor-pointer lg:block rounded-[7px] px-2 py-1 text-[13px] text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]">
        {count(n('timestamp'), 'timestamp')}, {count(n('clip'), 'clip')}
      </button>
    </div>
  )
}

/** The two buttons, with the one he uses most in this place first. */
function MarkButtons({ className }) {
  const { mark, market } = useLive()
  return marksFor(market).map((type, i) => {
    const Icon = ICON[type]
    return <Button key={type} variant={i ? 'secondary' : 'primary'} size="sm" className={className} onClick={() => mark(type)} title={WHY[type]}><Icon className="h-3.5 w-3.5" />{NAME[type]}</Button>
  })
}

/** Moves a mark to the other list. On a timestamp it always shows, because that is the mistake that happens. */
function Move({ id, type, disabled, onMove }) {
  return (
    <button type="button" disabled={disabled} title={`Move ${THERE[other(type)].toLowerCase()}, with its note and time`} onClick={() => onMove(id, other(type))}
      className={cn('shrink-0 cursor-pointer rounded-[5px] px-1.5 py-0.5 text-[12px] text-[var(--ink-secondary)] hover:bg-[var(--surface-active)] hover:text-[var(--ink)] disabled:opacity-45', type === 'clip' && 'hidden group-focus-within/mark:block group-hover/mark:block')}>
      {THERE[other(type)]}
    </button>
  )
}

/** The same controls for Market Desk's side bar: clock, buttons, and the marks so far, newest on top. */
export function LivePanel() {
  const { show, entries, last, setLast, save, undo, move, refresh, setPanel, setMarket, onOpenShow } = useLive()
  const wide = useWide()
  const on = Boolean(show && wide)
  useEffect(() => {
    setPanel(on)
    return () => setPanel(false)
  }, [on, setPanel])
  useEffect(() => {
    setMarket(true)
    return () => setMarket(false)
  }, [setMarket])
  if (!on) return null

  const rows = markRows(entries, last)
  return (
    <section aria-label="Live show" className="sticky top-0 z-10 -mx-6 -mt-5 border-b border-[var(--border-strong)] bg-[var(--surface)] px-6 pb-3 pt-4">
      <div className="flex items-center justify-between gap-3">
        <span className="flex items-center gap-2 text-[13px] font-semibold text-[var(--ink)]"><span className="h-2 w-2 rounded-full bg-[var(--brand)]" />Live</span>
        <span className="text-[22px] font-semibold leading-none tracking-[-0.02em] text-[var(--ink)]"><Clock show={show} /></span>
      </div>
      <button type="button" onClick={onOpenShow} title={`${show.title}. Open the livestream page`}
        className="group mt-1.5 flex w-full cursor-pointer items-center gap-1.5 text-left text-[13px] text-[var(--ink-secondary)] hover:text-[var(--ink)]">
        <span className="truncate">{show.title}</span><ExternalLink className="h-3 w-3 shrink-0 opacity-60" />
      </button>
      <div className="mt-3 grid grid-cols-2 gap-2">
        <MarkButtons className="w-full px-2" />
      </div>
      {rows.length === 0 && <p className="mt-2.5 text-[12px] text-[var(--ink-muted)]">Your clips and timestamps show up here.</p>}
      {rows.length > 0 && (
        <ul className="-mx-2 mt-2 max-h-[168px] overflow-y-auto">
          {rows.map((r) => {
            const Icon = ICON[r.type] || Bookmark
            const time = <span className="w-[50px] shrink-0 tabular-nums text-[var(--ink-secondary)]">{hms(r.at)}</span>
            if (!r.current) {
              return (
                <li key={r.id} className="group/mark flex h-7 items-center rounded-[6px] pr-1 hover:bg-[var(--surface-hover)]">
                  <button type="button" title={r.note ? `${r.note} (click to edit)` : 'Add a note'} onClick={() => setLast({ key: r.id, id: r.id, show: show.id, type: r.type, at: r.at, note: r.note, state: 'saved', typing: true })}
                    className="flex h-7 min-w-0 flex-1 cursor-pointer items-center gap-2 rounded-[6px] px-2 text-left text-[13px]">
                    {time}
                    <Icon className="h-3 w-3 shrink-0 text-[var(--ink-muted)]" aria-label={NAME[r.type]} />
                    <span className={cn('min-w-0 truncate', r.note ? 'text-[var(--ink)]' : 'text-[var(--ink-muted)]')}>{r.note || 'No note'}</span>
                  </button>
                  <Move id={r.id} type={r.type} onMove={move} />
                </li>
              )
            }
            return (
              <li key={last.key} className="group/mark flex h-8 items-center gap-2 px-2 text-[13px]">
                {time}
                <Icon className="h-3 w-3 shrink-0 text-[var(--ink-muted)]" aria-label={NAME[r.type]} />
                {last.typing
                  ? <Note last={last} refresh={refresh} small />
                  : <button type="button" title="Edit the note" onClick={() => setLast((l) => ({ ...l, typing: true }))} className={cn('min-w-0 flex-1 cursor-pointer truncate text-left', r.note ? 'text-[var(--ink)]' : 'text-[var(--ink-muted)]')}>{r.note || 'No note'}</button>}
                {last.state !== 'failed' && !(last.typing && r.type === 'clip') && <Move id={last.id} type={r.type} disabled={last.state === 'saving'} onMove={move} />}
                {last.state === 'failed'
                  ? <button type="button" title="Not saved. Save again" aria-label="Save again" onClick={() => save(last)} className="shrink-0 cursor-pointer p-1 text-[var(--danger)]"><RotateCw className="h-3.5 w-3.5" /></button>
                  : <button type="button" title="Remove this mark" aria-label="Remove this mark" disabled={last.state === 'saving'} onClick={undo} className="shrink-0 cursor-pointer p-1 text-[var(--ink-muted)] hover:text-[var(--ink)]"><X className="h-3.5 w-3.5" /></button>}
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

/** Below this width the side bar sits under the news, so the strip at the bottom stays. */
function useWide() {
  const [wide, setWide] = useState(() => window.matchMedia('(min-width: 1024px)').matches)
  useEffect(() => {
    const m = window.matchMedia('(min-width: 1024px)')
    const see = () => setWide(m.matches)
    m.addEventListener('change', see)
    see()
    return () => m.removeEventListener('change', see)
  }, [])
  return wide
}

function Clock({ show }) {
  const [, tick] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => tick((x) => x + 1), 500)
    return () => clearInterval(timer)
  }, [])
  return <span className="min-w-[52px] tabular-nums">{hms(elapsed(show))}</span>
}

/** The note of the newest mark. It saves on Enter, when he clicks away, and when the next mark replaces it. */
function Note({ last, refresh, small = false }) {
  const { setLast } = useLive()
  const [text, setText] = useState(last.note)
  const box = useRef(null)
  const now = useRef({ text: last.note, saved: last.note, id: last.id })
  now.current.id = last.id || now.current.id

  const store = useCallback(async () => {
    const n = now.current
    const note = n.text.trim()
    if (!n.id || note === n.saved) return
    const before = n.saved
    n.saved = note
    const d = await api('PUT', `/api/show-entries/${n.id}`, { note })
    if (d.error) {
      n.saved = before
      toast.error(`The note "${note}" isn't saved. ${d.error}`)
      return
    }
    void refresh()
  }, [refresh])

  useEffect(() => { if (last.typing) box.current?.focus() }, [last.typing])
  // Typed before the mark itself was saved: the note goes out as soon as there is something to attach it to.
  useEffect(() => { if (last.id) void store() }, [last.id, store])
  useEffect(() => () => { void store() }, [store])

  const finish = () => {
    const note = now.current.text.trim()
    setLast((l) => (l?.key === last.key ? { ...l, note, typing: small ? false : l.typing } : l)) // "Save again" sends the note along
    void store()
  }
  return (
    <input ref={box} value={text} maxLength={500} aria-label="Note" placeholder={small ? 'Add a note' : 'Add a note, Enter saves'}
      onChange={(e) => { setText(e.target.value); now.current.text = e.target.value }}
      onBlur={finish}
      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === 'Escape') { e.preventDefault(); e.currentTarget.blur() } }}
      className={cn('min-w-0 max-w-[560px] flex-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--bg)] text-[var(--ink)] outline-none placeholder:text-[var(--ink-muted)] focus:border-[var(--info)]', small ? 'h-7 px-2 text-[13px]' : 'h-8 px-2.5 text-[14px]')} />
  )
}
