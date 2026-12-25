import React, { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Check } from 'lucide-react'
import { TYPES, matching } from '@/lib/channel'
import { cn } from '@/lib/utils'
import { ShowTag } from '@/components/ui/ShowTag'
import { TickerBadge } from '@/components/ui/TickerBadge'
import { Button, Input, Select } from '@/components/ui/primitives'

/** A stock gets its badge, a show or a topic its tag. */
export function Label({ ticker }) {
  if (!ticker) return <span className="text-[var(--ink-muted)]">No label</span>
  return /^[A-Z]{1,5}$/.test(ticker) && !['OTHER', 'SOLO', 'BUYS'].includes(ticker) ? <TickerBadge ticker={ticker} /> : <ShowTag key={ticker} name={ticker} />
}

/** A box to type a label in, with the ones already used right under it. Our own list, because the app's window shows the browser's one in a corner. */
function LabelInput({ value, onChange, labels }) {
  const box = useRef(null)
  const menu = useRef(null)
  const [at, setAt] = useState(null) // where the list is, nothing when it's closed
  const [typed, setTyped] = useState(false) // before he types, the list shows every label
  const [on, setOn] = useState(-1)
  const list = matching(labels, typed ? value : '')

  function open(more = false) {
    const r = box.current.getBoundingClientRect()
    const up = window.innerHeight - r.bottom < 240 && r.top > 240
    setAt({ left: r.left, minWidth: r.width, ...(up ? { bottom: window.innerHeight - r.top + 5 } : { top: r.bottom + 5 }) })
    setTyped(more)
    setOn(-1)
  }
  function pick(label) {
    onChange(label)
    setAt(null)
  }
  function onKeyDown(e) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      if (!at) open()
      else if (list.length) setOn((n) => (n < 0 ? (e.key === 'ArrowDown' ? 0 : list.length - 1) : (n + (e.key === 'ArrowDown' ? 1 : -1) + list.length) % list.length))
    } else if (e.key === 'Enter' && at && list[on]) {
      e.preventDefault()
      pick(list[on])
    } else if (e.key === 'Escape' && at) {
      e.stopPropagation()
      setAt(null)
    }
  }

  const shown = Boolean(at)
  useEffect(() => {
    if (!shown) return
    const away = (e) => { if (!menu.current?.contains(e.target) && !box.current?.contains(e.target)) setAt(null) }
    const names = ['pointerdown', 'scroll', 'resize']
    names.forEach((n) => window.addEventListener(n, away, true))
    return () => names.forEach((n) => window.removeEventListener(n, away, true))
  }, [shown])
  useEffect(() => { menu.current?.children[on]?.scrollIntoView({ block: 'nearest' }) }, [on])

  return (
    <span ref={box} className="inline-flex">
      <Input role="combobox" aria-expanded={shown} aria-label="Ticker or show" placeholder="Ticker or show" autoComplete="off" spellCheck={false} value={value}
        onChange={(e) => { onChange(e.target.value); open(true) }} onFocus={() => open()} onClick={() => { if (!at) open() }} onBlur={() => setAt(null)} onKeyDown={onKeyDown}
        className="h-8 w-[150px] rounded-[7px] uppercase placeholder:normal-case" />
      {at && list.length > 0 && createPortal(
        <div ref={menu} role="listbox" aria-label="Labels" onMouseDown={(e) => e.preventDefault()} style={{ ...at, boxShadow: 'var(--shadow-popover)' }}
          className="fixed z-[9999] max-h-[230px] overflow-y-auto rounded-[10px] border border-[var(--border-strong)] bg-[var(--surface)] p-1 text-[13px]">
          {list.map((l, i) => (
            <button key={l} type="button" role="option" tabIndex={-1} aria-selected={i === on} onClick={() => pick(l)}
              className={cn('block w-full cursor-pointer rounded-[7px] px-2.5 py-1.5 text-left', i === on ? 'bg-[var(--surface-active)] text-[var(--ink)]' : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]')}>{l}</button>
          ))}
        </div>, document.body)}
    </span>
  )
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
      <LabelInput value={text} onChange={setText} labels={labels} />
      <Button type="submit" size="sm" disabled={busy || !text.trim()}><Check className="h-3.5 w-3.5" />{button}</Button>
      {onCancel && <Button type="button" size="sm" variant="ghost" onClick={onCancel}>Cancel</Button>}
    </form>
  )
}
