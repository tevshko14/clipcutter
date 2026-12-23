import { useState } from 'react'
import { Film, Loader2, Search } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { shortDay, sinceText } from '@/lib/receipts'
import { Button, Input } from '@/components/ui/primitives'

/** Find something said in an earlier video and turn it into a receipt. */
export function ReceiptFinder({ props, onUse }) {
  const [ticker, setTicker] = useState('')
  const [words, setWords] = useState('')
  const [lines, setLines] = useState(null)
  const [busy, setBusy] = useState('')
  const [picked, setPicked] = useState(null)
  const [note, setNote] = useState('')

  const search = async () => {
    if (!ticker.trim() || busy) return
    setBusy('search')
    try {
      const d = await api('GET', `/api/receipts?${new URLSearchParams({ ticker: ticker.trim(), words })}`)
      setLines(d.lines)
    } catch (e) {
      toast.error(e.message || 'The search didn’t work')
    } finally {
      setBusy('')
    }
  }

  const use = async (line, video = '') => {
    setBusy(`${line.job_id}:${line.uid}`)
    try {
      const d = await api('POST', '/api/receipts/use', { ticker: ticker.trim(), job_id: line.job_id, uid: line.uid, video })
      setPicked(line)
      setNote(d.clip === 'ok' ? '' : d.clip === 'pick' ? 'pick' : d.clip)
      onUse(d.props)
    } catch (e) {
      toast.error(e.message || 'That line couldn’t be used')
    } finally {
      setBusy('')
    }
  }

  const addClip = async () => {
    const d = await api('POST', '/api/snipcut/pick-file', {}).catch((e) => toast.error(e.message))
    if (d?.path) use(picked, d.path)
  }

  const newDate = async (day) => {
    onUse({ ...props, saidOn: day })
    if (!/^20\d\d-\d\d-\d\d$/.test(day)) return
    try {
      const { ok: _ok, ...prices } = await api('POST', '/api/receipts/prices', { ticker: props.ticker, date: day })
      onUse({ ...props, saidOn: day, ...prices })
    } catch (e) {
      toast.error(e.message)
    }
  }

  return (
    <section className="space-y-2.5 rounded-[9px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] p-3">
      <p className="text-[13px] font-semibold text-[var(--ink)]">Find something you said</p>
      <form
        className="flex gap-1.5"
        onSubmit={(e) => {
          e.preventDefault()
          search()
        }}
      >
        <Input value={ticker} onChange={(e) => setTicker(e.target.value.toUpperCase())} placeholder="NVDA" aria-label="Ticker" className="h-8 w-20 shrink-0 text-[13px]" />
        <Input value={words} onChange={(e) => setWords(e.target.value)} placeholder="Words you used (optional)" aria-label="Words you used" className="h-8 min-w-0 flex-1 text-[13px]" />
        <Button type="submit" variant="secondary" size="xs" className="h-8 shrink-0" disabled={!ticker.trim() || Boolean(busy)}>
          {busy === 'search' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Search className="h-3.5 w-3.5" />}
          <span>Search</span>
        </Button>
      </form>
      {lines && !lines.length && <p className="text-[13px] text-[var(--ink-muted)]">No calls on {ticker} in your past rough cuts. Try other words.</p>}
      {lines?.length > 0 && (
        <ul className="max-h-[300px] divide-y divide-[var(--border)] overflow-y-auto rounded-[8px] border border-[var(--border)] bg-[var(--surface)]">
          {lines.map((l) => {
            const on = picked?.job_id === l.job_id && picked?.uid === l.uid
            return (
              <li key={`${l.job_id}:${l.uid}`}>
                <button
                  type="button"
                  onClick={() => use(l)}
                  disabled={Boolean(busy)}
                  aria-pressed={on}
                  className={`w-full cursor-pointer px-3 py-2 text-left hover:bg-[var(--surface-active)] ${on ? 'bg-[var(--surface-active)]' : ''}`}
                >
                  <span className="block text-[13px] leading-snug text-[var(--ink)]">{l.quote}</span>
                  <span className="mt-1 flex justify-between gap-3 text-[12px] text-[var(--ink-muted)]">
                    <span className="truncate">{shortDay(l.date)} · {l.video}</span>
                    <span className="shrink-0 tabular-nums">{sinceText(l.since)}</span>
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      )}
      {picked && note && (
        <div className="space-y-2 text-[13px] text-[var(--ink-secondary)]">
          <p>{note === 'pick' ? 'Want to see yourself saying it? Choose that recording and the moment is cut out for you.' : note}</p>
          <Button variant="outline" size="sm" onClick={addClip} disabled={Boolean(busy)}>
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Film className="h-3.5 w-3.5" />}
            <span>Choose the recording</span>
          </Button>
        </div>
      )}
      <label className="block text-[12px] font-medium text-[var(--ink-muted)]">
        The day you said it
        <Input type="date" value={props?.saidOn || ''} onChange={(e) => newDate(e.target.value)} className="mt-1 h-8 text-[13px]" />
      </label>
    </section>
  )
}
