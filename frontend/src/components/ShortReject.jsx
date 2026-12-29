import React, { useCallback, useState } from 'react'
import { Loader2, RotateCcw, ThumbsDown } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { shareText, whyText } from '@/lib/shortReview'
import { Button, ToggleSwitch } from './ui/primitives'

/** Why each Short was rejected, how many he approves lately, and the switch for the move after three days. */
export function useRejects() {
  const [state, setState] = useState({ on: false, days: 3, reasons: {}, rows: {}, share: null })
  const took = useCallback((res) => { if (res?.ok) setState((s) => ({ ...s, on: res.on, days: res.days, rows: res.rows, share: res.share, reasons: res.reasons ? Object.fromEntries(res.reasons) : s.reasons })) }, [])
  const load = useCallback(async () => took(await api('GET', '/api/shorts/rejected')), [took])
  const turn = async (on) => {
    const res = await api('POST', '/api/shorts/rejected', { on })
    if (res?.error) { toast.error(res.error); return }
    took(res)
    toast.success(on ? `Shorts move here after ${res.days} days without an answer` : 'Shorts wait in To decide until you answer')
  }
  return { ...state, load, took, turn }
}

/** Above the Rejected list: are fewer of them turned down, and does the list fill itself. */
export function RejectedHead({ rejects }) {
  const { line, before, why } = shareText(rejects.share)
  return (
    <div className="space-y-2 border-b border-[var(--border)] p-3 text-[13px] text-[var(--ink-secondary)]">
      {line && <p><span className="font-medium text-[var(--ink)]">{line}</span>{before && ` ${before}`}</p>}
      {why && <p>{why}</p>}
      <ToggleSwitch id="shorts-move" checked={rejects.on} onCheckedChange={rejects.turn} label={`Move here after ${rejects.days} days`} />
    </div>
  )
}

/** Everything that is wrong with it, in one go. He can also reject without saying why. */
export function RejectPanel({ reasons, picked = [], text = '', saving = false, onDone, onClose }) {
  const [on, setOn] = useState(picked)
  const [note, setNote] = useState(text)
  const [busy, setBusy] = useState(false)
  const done = async () => {
    if (busy) return
    setBusy(true)
    await onDone(on, note.trim())
    setBusy(false)
  }
  return (
    <section aria-label={saving ? 'Say why' : 'Reject this Short'} className="space-y-3 rounded-[12px] border border-[var(--border-strong)] bg-[var(--surface)] p-4">
      <div>
        <h3 className="text-[13px] font-semibold">What's wrong with it?</h3>
        <p className="mt-0.5 text-[13px] text-[var(--ink-secondary)]">Pick everything that fits. The next Shorts are made with this in mind.</p>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {Object.entries(reasons).map(([key, label]) => (
          <Button key={key} size="sm" aria-pressed={on.includes(key)} onClick={() => setOn((l) => (l.includes(key) ? l.filter((k) => k !== key) : [...l, key]))}
            className={cn(on.includes(key) && 'border-[var(--ink)] bg-[var(--surface-active)]')}>{label}</Button>
        ))}
      </div>
      <input value={note} onChange={(e) => setNote(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') void done() }} maxLength={300} aria-label="In your own words"
        placeholder="In your own words (optional)" className="h-9 w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 text-[13px]" />
      <div className="flex gap-2">
        <Button variant="primary" disabled={busy || (saving && !on.length && !note.trim())} onClick={done}>
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : !saving && <ThumbsDown className="h-4 w-4" />}{saving ? 'Save' : 'Reject'}
        </Button>
        <Button variant="ghost" onClick={onClose}>Back</Button>
      </div>
    </section>
  )
}

/** A rejected Short: why, and the way back. */
export function RejectedCard({ rejects, id, onWhy, onBack }) {
  const [saying, setSaying] = useState(false)
  const row = rejects.rows[id]
  const { head, why } = whyText(row, rejects.reasons, rejects.days)
  if (saying) return <RejectPanel saving reasons={rejects.reasons} picked={row?.reasons} text={row?.note} onClose={() => setSaying(false)} onDone={async (r, n) => { if (await onWhy(r, n)) setSaying(false) }} />
  return (
    <section aria-label="Why it was rejected" className="space-y-3 rounded-[12px] border border-[var(--border-strong)] bg-[var(--surface)] p-4 text-[13px]">
      <p><span className="font-medium">{head}</span>{why && <span className="text-[var(--ink-secondary)]"> {why}</span>}</p>
      <div className="flex flex-wrap gap-2">
        <Button onClick={onBack}><RotateCcw className="h-4 w-4" />Bring back</Button>
        <Button variant="ghost" onClick={() => setSaying(true)}>{why ? 'Change why' : 'Say why'}</Button>
      </div>
    </section>
  )
}
