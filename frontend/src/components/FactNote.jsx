import React, { useState } from 'react'
import { api } from '@/lib/api'
import { fieldText } from '@/lib/cardText'

const BTN = 'rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 py-0.5 text-[11px] text-[var(--ink)] hover:bg-[var(--surface-subtle)] cursor-pointer disabled:opacity-50'
const FIELD = 'w-full rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 py-1 text-[11.5px]'

/** Why a graphic was left out of the video, with Correct / Edit / Remove for each unconfirmed claim. */
export default function FactNote({ fact, props, showing, jobId, itemId, beforeApprove, onApproved, onEdit, onRemove }) {
  const [open, setOpen] = useState(null) // { key, mode: 'edit' | 'source' }
  const [draft, setDraft] = useState('')
  const [source, setSource] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  if (!fact) return null
  if (!['blocked', 'check'].includes(fact.verdict)) {
    const sums = [...new Set(fact.claims.map((c) => c.sum).filter(Boolean))]
    return sums.length ? <div className="text-[11px] text-[var(--ink-muted)]" data-fact-sums={itemId}>Worked out from your numbers: {sums.join('; ')}</div> : null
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
    <div className="rounded-[7px] border border-amber-500/40 bg-amber-500/10 px-2.5 py-2 space-y-2 text-[11.5px]" data-fact-note={itemId}>
      <div className="font-semibold text-amber-300">{showing ? 'In this video, but nobody has confirmed it' : 'Left out of the video for now'}</div>
      {claims.map((c) => (
        <div key={c.key} className="space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="min-w-0 text-[var(--ink-secondary)]">
              {c.kind !== 'chart' && <strong className="text-[var(--ink)]">“{c.shown}” </strong>}
              {c.reason}
            </span>
            <span className="flex gap-1.5">
              {c.kind !== 'chart' && (
                <>
                  <button type="button" className={BTN} disabled={busy} onClick={() => approve(c)}>Correct</button>
                  <button type="button" className={BTN} disabled={busy} onClick={() => show(c.key, 'edit', fieldText(props, c.field))}>Edit</button>
                </>
              )}
              {onRemove && <button type="button" className={BTN} disabled={busy} onClick={onRemove}>Remove</button>}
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
      {fact.said && <div className="text-[var(--ink-muted)]">You said here: “{fact.said}”</div>}
      {error && <div role="alert" className="text-red-400">{error}</div>}
    </div>
  )
}
