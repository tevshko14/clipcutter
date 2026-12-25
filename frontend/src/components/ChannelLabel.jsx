import React, { useState } from 'react'
import { Check } from 'lucide-react'
import { TYPES } from '@/lib/channel'
import { TickerBadge } from '@/components/ui/TickerBadge'
import { Button, Input, Select } from '@/components/ui/primitives'

/** A stock gets its badge, a show or a topic is plain text. */
export function Label({ ticker }) {
  if (!ticker) return <span className="text-[var(--ink-muted)]">No label</span>
  return /^[A-Z]{1,5}$/.test(ticker) && !['OTHER', 'SOLO', 'BUYS'].includes(ticker) ? <TickerBadge ticker={ticker} /> : <span className="text-[12px] font-medium">{ticker}</span>
}

/** Type and ticker in one row. Whatever is submitted here counts as final. */
export function LabelForm({ type, ticker, labels, button, busy, onSubmit, onCancel }) {
  const [kind, setKind] = useState(type || 'Video')
  const [text, setText] = useState(ticker)
  return (
    <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim()) onSubmit(kind, text.trim().toUpperCase()) }}>
      <Select value={kind} onChange={(e) => setKind(e.target.value)} title="Kind of video" className="w-[112px]">
        {TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
      </Select>
      <Input list="channel-labels" aria-label="Ticker or show" placeholder="Ticker or show" value={text} onChange={(e) => setText(e.target.value)}
        className="h-8 w-[150px] rounded-[7px] uppercase placeholder:normal-case" />
      <datalist id="channel-labels">{labels.map((l) => <option key={l} value={l} />)}</datalist>
      <Button type="submit" size="sm" disabled={busy || !text.trim()}><Check className="h-3.5 w-3.5" />{button}</Button>
      {onCancel && <Button type="button" size="sm" variant="ghost" onClick={onCancel}>Cancel</Button>}
    </form>
  )
}
