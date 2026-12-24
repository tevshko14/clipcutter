import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { Bookmark, RotateCw, Scissors, Undo2 } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { elapsed, hms, markKey } from '@/lib/liveShow'
import { Button } from '@/components/ui/primitives'

const Live = createContext({ show: null, entries: [], last: null, mark: () => {} })
export const useLive = () => useContext(Live)

const EVERY = 10_000
const NAME = { timestamp: 'Timestamp', clip: 'Clip' }

/** Knows whether a show is live on any screen, and saves marks to the same lists as the livestream page. */
export function LiveProvider({ view, children }) {
  const [show, setShow] = useState(null)
  const [entries, setEntries] = useState([])
  const [last, setLast] = useState(null) // the newest mark made here: { key, id, type, at, note, state }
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

  const value = useMemo(() => ({ show, entries, last, setLast, mark, save, refresh }), [show, entries, last, mark, save, refresh])
  return <Live.Provider value={value}>{children}</Live.Provider>
}

/** The strip at the bottom while a show is live. The livestream page has its own, so it's hidden there. */
export function LiveBar({ hidden, onOpenShow }) {
  const { show, entries, last, setLast, mark, save, refresh } = useLive()
  const off = !show || hidden
  useEffect(() => {
    if (off) return
    const press = (e) => {
      const type = markKey(e)
      if (!type) return
      e.preventDefault()
      mark(type)
    }
    window.addEventListener('keydown', press)
    return () => window.removeEventListener('keydown', press)
  }, [off, mark])
  if (off) return null

  async function undo() {
    if (last.id) {
      const d = await api('DELETE', `/api/show-entries/${last.id}`)
      if (d.error) { toast.error(d.error); return }
    }
    setLast(null)
    void refresh()
  }

  const n = (type) => entries.filter((e) => e.type === type).length
  const count = (k, one) => `${k} ${one}${k === 1 ? '' : 's'}`
  return (
    <div role="region" aria-label="Live show" className="flex h-[52px] shrink-0 items-center gap-3 border-t border-[var(--border-strong)] bg-[var(--surface)] px-4 text-[14px] text-[var(--ink)]">
      <span className="flex shrink-0 items-center gap-2 font-semibold" title={show.title}>
        <span className="h-2 w-2 rounded-full bg-[var(--brand)]" />Live <Clock show={show} />
      </span>
      <Button size="sm" className="shrink-0" onClick={() => mark('timestamp')} title="Mark this moment (T)"><Bookmark className="h-3.5 w-3.5" />Timestamp<Key>T</Key></Button>
      <Button variant="secondary" size="sm" className="shrink-0" onClick={() => mark('clip')} title="Mark a moment for a Short (C)"><Scissors className="h-3.5 w-3.5" />Clip<Key>C</Key></Button>
      {last ? (
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <span className="shrink-0 tabular-nums text-[var(--ink-secondary)]">{NAME[last.type]} at {hms(last.at)}</span>
          <Note key={last.key} last={last} refresh={refresh} />
          {last.state === 'failed'
            ? <Button variant="ghost" size="xs" className="shrink-0" onClick={() => save(last)}><RotateCw className="h-3 w-3" />Save again</Button>
            : <Button variant="ghost" size="xs" className="shrink-0" disabled={last.state === 'saving'} onClick={undo}><Undo2 className="h-3 w-3" />Undo</Button>}
        </div>
      ) : <span className="min-w-0 flex-1 truncate text-[13px] text-[var(--ink-secondary)]">Press T or C at the moment, then type a note if you want one.</span>}
      <button type="button" onClick={onOpenShow} title="Open the livestream page" className="shrink-0 cursor-pointer rounded-[7px] px-2 py-1 text-[13px] text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]">
        {count(n('timestamp'), 'timestamp')}, {count(n('clip'), 'clip')}
      </button>
    </div>
  )
}

function Clock({ show }) {
  const [, tick] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => tick((x) => x + 1), 500)
    return () => clearInterval(timer)
  }, [])
  return <span className="min-w-[52px] tabular-nums">{hms(elapsed(show))}</span>
}

const Key = ({ children }) => <kbd className="ml-0.5 rounded border border-current px-1 font-mono-ui text-[12px] font-normal opacity-50">{children}</kbd>

/** The note of the newest mark. It saves on Enter, when he clicks away, and when the next mark replaces it. */
function Note({ last, refresh }) {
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
    setLast((l) => (l?.key === last.key ? { ...l, note } : l)) // "Save again" sends the note along
    void store()
  }
  return (
    <input ref={box} value={text} maxLength={500} aria-label="Note" placeholder="Add a note, Enter saves"
      onChange={(e) => { setText(e.target.value); now.current.text = e.target.value }}
      onBlur={finish}
      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === 'Escape') { e.preventDefault(); e.currentTarget.blur() } }}
      className="h-8 min-w-0 max-w-[560px] flex-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--bg)] px-2.5 text-[14px] text-[var(--ink)] outline-none placeholder:text-[var(--ink-muted)] focus:border-[var(--info)]" />
  )
}
