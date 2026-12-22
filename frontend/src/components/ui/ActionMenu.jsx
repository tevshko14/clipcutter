import React from 'react'
import * as Menu from '@radix-ui/react-dropdown-menu'
import { cn } from '@/lib/utils'

/** A button that opens a short list of actions. Items: { label, icon, onSelect, danger } and falsy items are skipped. */
export function ActionMenu({ children, items, align = 'end' }) {
  return (
    <Menu.Root modal={false}>
      <Menu.Trigger asChild>{children}</Menu.Trigger>
      <Menu.Portal>
        <Menu.Content
          align={align}
          sideOffset={6}
          style={{ boxShadow: 'var(--shadow-popover)' }}
          className="z-50 min-w-[210px] rounded-[10px] border border-[var(--border-strong)] bg-[var(--surface)] p-1 text-[var(--ink)] anim-fade"
        >
          {items.filter(Boolean).map(({ label, icon: Icon, onSelect, danger }) => (
            <Menu.Item
              key={label}
              onSelect={onSelect}
              className={cn(
                'flex cursor-pointer select-none items-center gap-2.5 rounded-[7px] px-2.5 py-2 text-[13px] outline-none data-[highlighted]:bg-[var(--surface-hover)]',
                danger && 'text-rose-500'
              )}
            >
              {Icon && <Icon className="h-4 w-4 shrink-0 opacity-75" />}
              {label}
            </Menu.Item>
          ))}
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  )
}
