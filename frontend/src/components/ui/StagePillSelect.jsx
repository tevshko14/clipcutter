import React from 'react'
import { ChevronDown } from 'lucide-react'
import { cn } from '@/lib/utils'
import {
  ALL_STAGE_OPTIONS,
  stageDisplayLabel,
  stagePillStyle,
  stageSelectStyle,
  stageShortLabel,
} from '@/lib/stages'

/**
 * Pixel-perfect vertically centered Stage Tag dropdown pill.
 * Renders real flexbox text + ChevronDown with a transparent native <select> overlay,
 * eliminating macOS WKWebView/Chromium vertical text shift and native arrow glitches.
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

  return (
    <div
      title={title}
      onClick={(e) => e.stopPropagation()}
      onPointerDown={(e) => e.stopPropagation()}
      className={cn(
        'relative inline-flex items-center justify-between rounded-full border font-semibold select-none min-w-0 transition-colors',
        variant === 'header'
          ? cn('h-7 px-2.5 gap-1.5 text-[11.5px]', stageSelectStyle(st))
          : cn('h-[22px] pl-1.5 pr-1 gap-0.5 text-[9.5px]', stagePillStyle(st)),
        fullWidth && 'w-full',
        className
      )}
    >
      <span className="truncate leading-none">{label}</span>
      <ChevronDown
        className={cn(
          'pointer-events-none shrink-0 opacity-75',
          variant === 'header' ? 'h-3 w-3' : 'h-2.5 w-2.5'
        )}
      />
      <select
        value={st}
        onChange={(e) => {
          e.stopPropagation()
          onChange?.(e.target.value)
        }}
        onClick={(e) => e.stopPropagation()}
        aria-label={title}
        className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
      >
        {ALL_STAGE_OPTIONS.map((o) => (
          <option key={o.id} value={o.id}>
            {variant === 'header' ? o.label : o.shortLabel}
          </option>
        ))}
      </select>
    </div>
  )
}
