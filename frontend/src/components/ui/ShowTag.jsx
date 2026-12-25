import React, { useState } from 'react'
import { cn } from '@/lib/utils'

/** Each show in the lettering of its thumbnail. The pictures are on Tevis's Mac, never in the repo. */
const SHOWS = {
  'POWER HOUR': { background: '#06140a', borderColor: 'rgba(34,197,94,0.55)' },
  'BEFORE THE BELL': { background: '#091430', borderColor: 'rgba(245,158,11,0.55)' },
  'FIESTA FRIDAY': { background: 'linear-gradient(#ffe257, #f7bd1f)', borderColor: '#d99a0b' },
  'BOOTLEG WEEKLY': { background: '#0a0a0c', borderColor: 'rgba(255,82,86,0.55)' },
}
const missing = new Set() // pictures that aren't there, so they're asked for once

const BOX = 'inline-flex h-[22px] max-w-full select-none items-center rounded-[5px] border align-middle'

/** A show's tag. One without its own lettering, or a topic, gets a plain one of the same size. */
export function ShowTag({ name, className }) {
  const [gone, setGone] = useState(missing.has(name))
  if (!SHOWS[name] || gone) return <span className={cn(BOX, 'border-[var(--border-strong)] bg-[var(--surface-hover)] px-1.5 text-[11px] font-semibold tracking-[0.01em] text-[var(--ink-secondary)]', className)}><span className="truncate">{name}</span></span>
  return (
    <span style={SHOWS[name]} className={cn(BOX, 'shrink-0 px-[5px]', className)}>
      <img src={`/api/show-tag/${encodeURIComponent(name)}`} alt={name} draggable={false} className="h-[16px] w-auto max-w-none" onError={() => { missing.add(name); setGone(true) }} />
    </span>
  )
}
