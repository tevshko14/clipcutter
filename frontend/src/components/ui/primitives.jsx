import React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import * as SwitchPrimitive from '@radix-ui/react-switch'
import { ChevronDown, X } from 'lucide-react'
import { cn } from '@/lib/utils'

export function Button({
  variant = 'secondary',
  size = 'md',
  className,
  children,
  ...props
}) {
  const variants = {
    primary:
      'bg-[var(--cta-bg)] text-[var(--cta-ink)] hover:bg-[var(--cta-hover)] border border-transparent font-medium shadow-xs',
    brand:
      'bg-[var(--brand)] text-white hover:brightness-110 border border-transparent font-medium shadow-xs',
    secondary:
      'bg-[var(--surface)] text-[var(--ink)] hover:bg-[var(--surface-hover)] border border-[var(--border-strong)] font-medium',
    ghost:
      'bg-transparent text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:bg-[var(--surface-hover)] border border-transparent font-medium',
    danger:
      'bg-transparent text-[var(--brand)] hover:bg-[var(--brand-soft)] border border-transparent font-medium',
  }
  const sizes = {
    xs: 'h-7 px-2.5 text-[11.5px] rounded-[6px] gap-1.5',
    sm: 'h-8 px-3 text-[12px] rounded-[7px] gap-1.5',
    md: 'h-9 px-3.5 text-[12.5px] rounded-[8px] gap-2',
    icon: 'h-8 w-8 p-0 rounded-[7px] justify-center',
    'icon-xs': 'h-6 w-6 p-0 rounded-[5px] justify-center',
  }
  return (
    <button
      type="button"
      className={cn(
        'inline-flex items-center justify-center whitespace-nowrap select-none cursor-pointer',
        'transition-[background-color,color,border-color,transform,opacity] duration-150 active:scale-[0.97]',
        'disabled:opacity-45 disabled:pointer-events-none',
        variants[variant],
        sizes[size],
        className
      )}
      {...props}
    >
      {children}
    </button>
  )
}

export function StatusDot({ tone = 'muted', pulse = false, className }) {
  const tones = {
    ok: 'bg-[var(--ok)]',
    warn: 'bg-[var(--warn)]',
    danger: 'bg-[var(--brand)]',
    info: 'bg-[var(--info)]',
    muted: 'bg-[var(--ink-muted)]',
  }
  return (
    <span className={cn('relative inline-flex h-2 w-2 shrink-0 items-center justify-center', className)}>
      {pulse && (
        <span className={cn('absolute inline-flex h-full w-full rounded-full opacity-55 animate-ping', tones[tone])} />
      )}
      <span className={cn('relative inline-flex h-[6px] w-[6px] rounded-full', tones[tone])} />
    </span>
  )
}

export function Tag({ children, tone = 'neutral', className }) {
  const styles = {
    neutral: 'bg-[var(--surface-subtle)] text-[var(--ink-secondary)] border-[var(--border)]',
    ok: 'bg-[var(--surface-subtle)] text-[var(--ok)] border-[var(--border)]',
    warn: 'bg-[var(--surface-subtle)] text-[var(--warn)] border-[var(--border)]',
    danger: 'bg-[var(--brand-soft)] text-[var(--brand)] border-transparent',
    info: 'bg-[var(--surface-subtle)] text-[var(--info)] border-[var(--border)]',
  }
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-[5px] border px-1.5 py-0.5 text-[11px] font-medium whitespace-nowrap tabular-nums',
        styles[tone],
        className
      )}
    >
      {children}
    </span>
  )
}

export function SegmentedControl({ options, value, onChange, className }) {
  return (
    <div
      className={cn(
        'inline-flex items-center rounded-[9px] bg-[var(--surface-subtle)] p-[3px] border border-[var(--border)] gap-0.5',
        className
      )}
      role="tablist"
    >
      {options.map((opt) => {
        const active = opt.value === value
        return (
          <button
            key={opt.value}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(opt.value)}
            className={cn(
              'px-2.5 py-1 text-[12px] rounded-[6px] whitespace-nowrap cursor-pointer transition-[background-color,color,box-shadow] duration-150',
              active
                ? 'bg-[var(--surface)] text-[var(--ink)] font-medium shadow-xs'
                : 'text-[var(--ink-secondary)] hover:text-[var(--ink)]'
            )}
          >
            {opt.label}
          </button>
        )
      })}
    </div>
  )
}

export function ToggleSwitch({ checked, onCheckedChange, label, id }) {
  return (
    <label htmlFor={id} className="inline-flex items-center gap-2 cursor-pointer select-none text-[12.5px] text-[var(--ink-secondary)] hover:text-[var(--ink)]">
      <SwitchPrimitive.Root
        id={id}
        checked={!!checked}
        onCheckedChange={onCheckedChange}
        className={cn(
          'relative inline-flex h-[18px] w-[32px] shrink-0 items-center rounded-full border border-transparent transition-colors duration-150 cursor-pointer',
          checked ? 'bg-[var(--cta-bg)]' : 'bg-[var(--border-strong)]'
        )}
      >
        <SwitchPrimitive.Thumb
          className={cn(
            'block h-[14px] w-[14px] rounded-full transition-transform duration-150',
            checked ? 'translate-x-[15px] bg-[var(--cta-ink)]' : 'translate-x-[2px] bg-[var(--surface)]'
          )}
        />
      </SwitchPrimitive.Root>
      {label && <span>{label}</span>}
    </label>
  )
}

export function Input({ className, ...props }) {
  return (
    <input
      className={cn(
        'h-9 w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface)] px-3 text-[13px] text-[var(--ink)]',
        'placeholder:text-[var(--ink-muted)] transition-colors duration-150 focus:border-[var(--ink-secondary)]',
        className
      )}
      {...props}
    />
  )
}

export function Textarea({ className, ...props }) {
  return (
    <textarea
      className={cn(
        'w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface)] px-3 py-2.5 text-[13px] leading-relaxed text-[var(--ink)]',
        'placeholder:text-[var(--ink-muted)] transition-colors duration-150 focus:border-[var(--ink-secondary)] resize-y',
        className
      )}
      {...props}
    />
  )
}

export function Select({ className, children, value, defaultValue, onChange, disabled, title, ...props }) {
  // Resolve the currently selected option label so the visible control uses real CSS flex centering
  // (macOS WebKit/Chromium native <select> shifts text upward when appearance:none + fixed height are set).
  const flatOptions = []
  React.Children.forEach(children, (child) => {
    if (React.isValidElement(child) && child.type === 'option') {
      flatOptions.push({
        val: child.props.value !== undefined ? String(child.props.value) : String(child.props.children ?? ''),
        label: child.props.children,
      })
    }
  })
  const curVal = value !== undefined ? String(value) : (defaultValue !== undefined ? String(defaultValue) : '')
  const matched = flatOptions.find((o) => o.val === curVal) || flatOptions[0]

  return (
    <div
      title={title}
      className={cn(
        'relative inline-flex items-center justify-between gap-2 h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] pl-3 pr-2.5 text-[12px] text-[var(--ink)]',
        'hover:bg-[var(--surface-hover)] transition-colors duration-150 focus-within:border-[var(--ink-secondary)] select-none',
        disabled && 'opacity-50 pointer-events-none',
        className
      )}
    >
      <span className="truncate leading-none">{matched ? matched.label : ''}</span>
      <ChevronDown className="pointer-events-none h-3.5 w-3.5 shrink-0 text-[var(--ink-muted)]" />
      <select
        value={value}
        defaultValue={defaultValue}
        onChange={onChange}
        disabled={disabled}
        className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
        {...props}
      >
        {children}
      </select>
    </div>
  )
}

export function Modal({ open, onOpenChange, title, description, maxWidth = 'max-w-[660px]', children }) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/50 backdrop-blur-[2px] anim-fade" />
        <Dialog.Content
          className={cn(
            'fixed left-1/2 top-1/2 z-50 w-[94vw] -translate-x-1/2 -translate-y-1/2 rounded-[14px] bg-[var(--surface)] p-5 anim-sheet focus:outline-none',
            maxWidth
          )}
          style={{ boxShadow: 'var(--shadow-popover)' }}
        >
          <div className="flex items-start justify-between gap-4 pb-3.5 border-b border-[var(--border)]">
            <div className="min-w-0">
              <Dialog.Title className="text-[15px] font-semibold tracking-[-0.015em] text-[var(--ink)]">
                {title}
              </Dialog.Title>
              {description && (
                <Dialog.Description className="mt-0.5 text-[12px] text-[var(--ink-secondary)]">
                  {description}
                </Dialog.Description>
              )}
            </div>
            <Dialog.Close asChild>
              <Button variant="ghost" size="icon-xs" aria-label="Close">
                <X className="h-3.5 w-3.5" />
              </Button>
            </Dialog.Close>
          </div>
          <div className="mt-4">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
