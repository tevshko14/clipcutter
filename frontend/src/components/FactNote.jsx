import React, { useState } from 'react'
import { api } from '@/lib/api'
import { fieldText } from '@/lib/cardText'

const BTN = 'rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 py-0.5 text-[12px] text-[var(--ink)] hover:bg-[var(--surface-subtle)] cursor-pointer disabled:opacity-50'
const FIELD = 'w-full rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 py-1 text-[13px]'

function Line({ name, children }) {
  return <div className="flex gap-2"><span className="w-[84px] shrink-0 text-[12px] text-[var(--ink-muted)]">{name}</span><span className="min-w-0">{children}</span></div>
}

/** What a graphic shows next to what he said: change it, keep it, edit it or leave it out. */
export default function FactNote({ fact, props, showing, jobId, itemId, beforeApprove, onApproved, onEdit, onRemove }) {
  const [open, setOpen] = useState(null) // { key, mode: 'edit' | 'source' }
  const [draft, setDraft] = useState('')
  const [source, setSource] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  if (!fact) return null
  if (!['blocked', 'check'].includes(fact.verdict)) {
    const sums = [...new Set(fact.claims.map((c) => c.sum).filter(Boolean))]
    return sums.length ? <div className="text-[12px] text-[var(--ink-muted)]" data-fact-sums={itemId}>Worked out from your numbers: {sums.join('; ')}</div> : null
  }
  const claims = fact.claims.filter((c) => c.verdict !== 'verified')

  const show = (key, mode, text) => {
    setOpen({ key, mode })
    setDraft(text)
    setSource('')
    setError('')
  }

  const approve = async (claim, extra = {}) => {
    setBusy(true)
    setError('')
    try {
      if (!(await beforeApprove())) return
      const res = await api('POST', `/api/shorts/jobs/${jobId}/approve`, { item_id: itemId, keys: [claim.key], ...extra })
      if (res.error) {
        // Only someone else's quote can need more than an OK, so ask for the passage it came from.
        if (claim.kind === 'quote' && !extra.passage) show(claim.key, 'source', '')
        else setError(res.error)
        return
      }
      setOpen(null)
      onApproved(res.job)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="rounded-[7px] border border-amber-500/40 bg-amber-500/10 px-2.5 py-2 space-y-2 text-[13px]" data-fact-note={itemId}>
      <div className="font-semibold text-amber-300">{showing ? 'In this video, but nobody has confirmed it' : 'Left out of the video for now'}</div>
      {claims.map((c) => (
        <div key={c.key} className="space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="min-w-0 space-y-0.5 text-[var(--ink-secondary)]">
              {c.kind === 'chart' ? c.reason : (
                <>
                  <Line name="Graphic says"><strong className="text-[var(--ink)]">{c.kind === 'quote' ? `“${c.shown}”` : c.shown}</strong></Line>
                  <Line name={c.you_said ? 'You said' : 'Problem'}>{c.you_said ? <strong>{c.you_said}</strong> : c.reason}</Line>
                  {c.script_says && c.script_says !== c.you_said && <Line name="Script says"><strong>{c.script_says}</strong></Line>}
                </>
              )}
            </div>
            <span className="flex flex-wrap gap-1.5">
              {c.kind !== 'chart' && (
                <>
                  {c.new_text && <button type="button" className={BTN} disabled={busy} title={`Shows ${c.new_text} instead`} onClick={() => onEdit(c.field, c.new_text)}>Change to {c.change_to}</button>}
                  <button type="button" className={BTN} disabled={busy} title="It's right. Don't ask again." onClick={() => approve(c)}>Keep as written</button>
                  <button type="button" className={BTN} disabled={busy} onClick={() => show(c.key, 'edit', fieldText(props, c.field))}>Edit</button>
                </>
              )}
              {onRemove && <button type="button" className={BTN} disabled={busy} onClick={onRemove}>Leave it out</button>}
            </span>
          </div>
          {open?.key === c.key && open.mode === 'edit' && (
            <form
              className="flex gap-1.5"
              onSubmit={(e) => {
                e.preventDefault()
                setOpen(null)
                onEdit(c.field, draft)
              }}
            >
              <input autoFocus aria-label="New text" value={draft} onChange={(e) => setDraft(e.target.value)} className={FIELD} />
              <button type="submit" className={BTN}>Save</button>
            </form>
          )}
          {open?.key === c.key && open.mode === 'source' && (
            <form
              className="space-y-1.5"
              onSubmit={(e) => {
                e.preventDefault()
                approve(c, { source, passage: draft })
              }}
            >
              <div className="text-[var(--ink-secondary)]">This is someone else’s quote. Paste the passage it comes from.</div>
              <textarea autoFocus required rows={3} aria-label="Passage" value={draft} onChange={(e) => setDraft(e.target.value)} className={FIELD} />
              <div className="flex gap-1.5">
                <input aria-label="Source" placeholder="Link or source name (optional)" value={source} onChange={(e) => setSource(e.target.value)} className={FIELD} />
                <button type="submit" className={BTN} disabled={busy}>Confirm</button>
              </div>
            </form>
          )}
        </div>
      ))}
      {fact.said && <div className="text-[var(--ink-muted)]">Your line here: “{fact.said}”</div>}
      {error && <div role="alert" className="text-red-400">{error}</div>}
    </div>
  )
}
