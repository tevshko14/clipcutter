import React from 'react'
import { Check } from 'lucide-react'
import { cn } from '@/lib/utils'

/**
 * Compact Kalshi Sponsor Ad badge & 1-click tick box for Studio cards.
 * Uses Kalshi's signature brand emerald (#00D285) with a crisp geometric "K" mark.
 *
 * Variants:
 * - "chip": ultra-compact for Monthly Calendar chips (always visible when active, subtle hover button when off)
 * - "card": crisp K tick pill for Weekly Calendar & Kanban Board cards
 * - "header": full checkbox + Kalshi K logo + "Kalshi Ad" pill for Card Detail header
 */
export function KalshiAdToggle({
  checked = false,
  onToggle,
  variant = 'card',
  className = '',
}) {
  const isOn = Boolean(checked)

  function handleClick(e) {
    e.stopPropagation()
    onToggle?.(!isOn)
  }

  if (variant === 'header') {
    return (
      <button
        type="button"
        role="checkbox"
        aria-checked={isOn}
        onClick={handleClick}
        title={isOn ? 'Kalshi sponsored ad included — click to uncheck' : 'Click to mark this video as including a Kalshi ad'}
        className={cn(
          'inline-flex items-center gap-1.5 h-7 rounded-full border px-2.5 text-[11.5px] font-medium cursor-pointer transition-all select-none shrink-0',
          isOn
            ? 'border-[#00D285]/70 bg-[#00D285]/16 text-[#00D285] shadow-[0_0_12px_rgba(0,210,133,0.16)]'
            : 'border-[var(--border)] bg-[var(--surface-subtle)] text-[var(--ink-secondary)] hover:border-[#00D285]/50 hover:text-[var(--ink)]',
          className
        )}
      >
        <span
          className={cn(
            'inline-flex h-3.5 w-3.5 items-center justify-center rounded-[4px] border transition-colors',
            isOn
              ? 'border-[#00D285] bg-[#00D285] text-[#041A11]'
              : 'border-[var(--border-strong)] bg-[var(--bg)] text-transparent'
          )}
        >
          <Check className="h-2.5 w-2.5 stroke-[3]" />
        </span>
        <span
          className={cn(
            'inline-flex h-4 w-4 items-center justify-center rounded-[4px] font-black text-[10px] leading-none tracking-tight',
            isOn ? 'bg-[#00D285] text-[#041A11]' : 'bg-[var(--surface-hover)] text-[var(--ink-muted)]'
          )}
        >
          K
        </span>
        <span className="whitespace-nowrap leading-none">Kalshi Ad</span>
      </button>
    )
  }

  if (variant === 'chip') {
    return (
      <button
        type="button"
        role="checkbox"
        aria-checked={isOn}
        onClick={handleClick}
        title={isOn ? 'Kalshi Ad included (click to uncheck)' : 'Mark Kalshi Ad included'}
        className={cn(
          'inline-flex h-3.5 w-3.5 items-center justify-center rounded-[3px] font-black text-[8.5px] leading-none cursor-pointer transition-all shrink-0',
          isOn
            ? 'bg-[#00D285] text-[#041A11] shadow-[0_0_6px_rgba(0,210,133,0.45)]'
            : 'hidden group-hover/chip:inline-flex focus:inline-flex border border-[var(--border-strong)] bg-[var(--surface)]/90 text-[var(--ink-muted)] hover:border-[#00D285] hover:text-[#00D285]',
          className
        )}
      >
        K
      </button>
    )
  }

  if (variant === 'compact') {
    return (
      <button
        type="button"
        role="checkbox"
        aria-checked={isOn}
        onClick={handleClick}
        title={isOn ? 'Kalshi Ad included — click to uncheck' : 'Click to tick Kalshi Ad'}
        className={cn(
          'inline-flex items-center justify-center h-[18px] w-[18px] rounded-[4px] border text-[9.5px] font-black leading-none cursor-pointer transition-all select-none shrink-0',
          isOn
            ? 'border-[#00D285] bg-[#00D285] text-[#041A11] shadow-[0_0_8px_rgba(0,210,133,0.35)]'
            : 'border-[var(--border)] bg-[var(--surface-subtle)] text-[var(--ink-muted)] hover:border-[#00D285]/60 hover:text-[#00D285]',
          className
        )}
      >
        K
      </button>
    )
  }

  // Default: "card" (Weekly Calendar cards & Kanban cards)
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={isOn}
      onClick={handleClick}
      title={isOn ? 'Kalshi Ad included — click to uncheck' : 'Click to tick Kalshi Ad'}
      className={cn(
        'inline-flex items-center gap-1 h-5 rounded-[5px] border px-1.5 text-[10px] font-bold leading-none cursor-pointer transition-all select-none shrink-0',
        isOn
          ? 'border-[#00D285] bg-[#00D285] text-[#041A11] shadow-[0_0_10px_rgba(0,210,133,0.3)]'
          : 'border-[var(--border)] bg-[var(--surface-subtle)] text-[var(--ink-muted)] hover:border-[#00D285]/60 hover:text-[#00D285]',
        className
      )}
    >
      <span className="font-black tracking-tight">K</span>
      {isOn && <Check className="h-2.5 w-2.5 stroke-[3]" />}
    </button>
  )
}
