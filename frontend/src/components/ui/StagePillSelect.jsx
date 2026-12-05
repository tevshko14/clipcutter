import React, { useState, useRef, useEffect } from 'react'
import { createPortal } from 'react-dom'
import { Check, ChevronDown } from 'lucide-react'
import { cn } from '@/lib/utils'
import {
  ALL_STAGE_OPTIONS,
  stageDisplayLabel,
  stagePillStyle,
  stageSelectStyle,
  stageShortLabel,
} from '@/lib/stages'

/**
 * Custom React Portal Stage Tag dropdown pill.
 * Zero native macOS <select> NSMenu popup — guarantees crisp SF Pro / Inter sans-serif typography
 * (never Times New Roman), colored semantic stage dots on every option, and pixel-perfect centering.
 */
export function StagePillSelect({
  value = 'idea',
  onChange,
  variant = 'compact', // 'compact' (Calendar/Board cards) | 'header' (Card Detail top bar)
  fullWidth = false,
  className,
  title = 'Change stage',
}) {
  const st = value || 'idea'
  const label = variant === 'header' ? stageDisplayLabel(st) : stageShortLabel(st)
  const [open, setOpen] = useState(false)
  const [pos, setPos] = useState({ top: 0, left: 0, width: 176, openUp: false })
  const triggerRef = useRef(null)
  const menuRef = useRef(null)

  function toggleMenu(e) {
    e.stopPropagation()
    if (open) {
      setOpen(false)
      return
    }
    const rect = triggerRef.current?.getBoundingClientRect()
    if (rect) {
      const menuW = Math.max(222, Math.round(rect.width))
      const estH = ALL_STAGE_OPTIONS.length * 32 + 12
      const spaceBelow = window.innerHeight - rect.bottom
      const openUp = spaceBelow < estH + 12 && rect.top > estH + 12
      const left = Math.max(8, Math.min(rect.left, window.innerWidth - menuW - 8))
      const top = openUp ? rect.top - 6 : rect.bottom + 6
      setPos({ top, left, width: menuW, openUp })
    }
    setOpen(true)
  }

  useEffect(() => {
    if (!open) return
    const onDown = (e) => {
      if (triggerRef.current?.contains(e.target) || menuRef.current?.contains(e.target)) return
      setOpen(false)
    }
    const onKey = (e) => {
      if (e.key === 'Escape') setOpen(false)
    }
    const onScroll = () => setOpen(false)
    window.addEventListener('pointerdown', onDown, true)
    window.addEventListener('keydown', onKey)
    window.addEventListener('scroll', onScroll, true)
    window.addEventListener('resize', onScroll)
    return () => {
      window.removeEventListener('pointerdown', onDown, true)
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('scroll', onScroll, true)
      window.removeEventListener('resize', onScroll)
    }
  }, [open])

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        title={title}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={toggleMenu}
        onPointerDown={(e) => e.stopPropagation()}
        className={cn(
          'relative inline-flex items-center justify-between rounded-full border font-semibold select-none min-w-0 cursor-pointer transition-colors',
          variant === 'header'
            ? cn('h-7 px-2.5 gap-1.5 text-[11.5px]', stageSelectStyle(st))
            : cn('h-[22px] pl-1.5 pr-1 gap-0.5 text-[9.5px]', stagePillStyle(st)),
          fullWidth && 'w-full',
          className
        )}
      >
        <span className="truncate leading-normal">{label}</span>
        <ChevronDown
          className={cn(
            'pointer-events-none shrink-0 opacity-75 transition-transform duration-150',
            variant === 'header' ? 'h-3 w-3' : 'h-2.5 w-2.5',
            open && 'rotate-180'
          )}
        />
      </button>

      {open &&
        createPortal(
          <div
            ref={menuRef}
            role="listbox"
            onClick={(e) => e.stopPropagation()}
            onPointerDown={(e) => e.stopPropagation()}
            style={{
              position: 'fixed',
              left: pos.left,
              top: pos.top,
              width: pos.width,
              transform: pos.openUp ? 'translateY(-100%)' : undefined,
              boxShadow: 'var(--shadow-popover)',
            }}
            className="z-[9999] rounded-[10px] border border-[var(--border-strong)] bg-[var(--surface)] p-1 text-[12px] font-sans text-[var(--ink)] anim-fade"
          >
            {ALL_STAGE_OPTIONS.map((opt) => {
              const selected = opt.id === st
              return (
                <button
                  key={opt.id}
                  type="button"
                  role="option"
                  aria-selected={selected}
                  onClick={(e) => {
                    e.stopPropagation()
                    setOpen(false)
                    if (opt.id !== st) onChange?.(opt.id)
                  }}
                  className={cn(
                    'flex w-full items-center justify-between gap-2 rounded-[6px] px-2.5 py-1.5 text-left text-[12px] leading-snug cursor-pointer transition-colors',
                    selected
                      ? 'bg-[var(--surface-active)] text-[var(--ink)] font-medium'
                      : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]'
                  )}
                >
                  <span className="flex items-center gap-2 min-w-0">
                    <span className={cn('h-2 w-2 rounded-full shrink-0', opt.dot)} />
                    <span className="truncate">{opt.label}</span>
                  </span>
                  {selected && <Check className="h-3.5 w-3.5 shrink-0 text-[var(--ink)]" />}
                </button>
              )
            })}
          </div>,
          document.body
        )}
    </>
  )
}
