import React, { useEffect } from 'react'
import { Command } from 'cmdk'
import { realTicker } from '@/lib/ticker'
import * as Dialog from '@radix-ui/react-dialog'
import {
  Calendar,
  ChartColumn,
  Clapperboard,
  FileText,
  Film,
  History,
  Image as ImageIcon,
  Kanban,
  Layers,
  Library,
  MessageSquareText,
  Moon,
  Lightbulb,
  Newspaper,
  Plus,
  Radio,
  RefreshCw,
  Scissors,
  Search,
  Settings,
  Smartphone,
  Sparkles,
  Sun,
} from 'lucide-react'

export function CommandPalette({
  open,
  onOpenChange,
  projects = [],
  theme,
  onToggleTheme,
  onNavigate,
  onOpenNewVideo,
  onSelectProject,
}) {
  useEffect(() => {
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        onOpenChange(!open)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onOpenChange])

  const run = (fn) => {
    onOpenChange(false)
    fn()
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/50 backdrop-blur-[2px] anim-fade" />
        <Dialog.Content
          className="fixed left-1/2 top-[18%] z-50 w-[92vw] max-w-[540px] -translate-x-1/2 overflow-hidden rounded-[14px] bg-[var(--surface)] anim-sheet focus:outline-none"
          style={{ boxShadow: 'var(--shadow-popover)' }}
        >
          <Dialog.Title className="sr-only">Search</Dialog.Title>
          <Command className="flex flex-col">
            <div className="flex items-center gap-2.5 border-b border-[var(--border)] px-3.5 h-11">
              <Search className="h-4 w-4 text-[var(--ink-muted)] shrink-0" />
              <Command.Input
                placeholder="Find a video or a screen…"
                className="w-full bg-transparent text-[14px] text-[var(--ink)] placeholder:text-[var(--ink-muted)] focus:outline-none"
                autoFocus
              />
              <kbd className="font-mono-ui text-[12px] text-[var(--ink-muted)] border border-[var(--border)] rounded px-1.5 py-0.5">
                ESC
              </kbd>
            </div>
            <Command.List className="max-h-[360px] overflow-y-auto p-1.5">
              <Command.Empty className="py-8 text-center text-[13px] text-[var(--ink-muted)]">
                Nothing found.
              </Command.Empty>

              <Command.Group heading="Create" className="[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-[12px] [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-[var(--ink-muted)]">
                <CmdItem icon={Plus} onSelect={() => run(() => onOpenNewVideo('card'))}>
                  New video
                </CmdItem>
                <CmdItem icon={Sparkles} onSelect={() => run(() => onOpenNewVideo('pitch'))}>
                  New video from a voice pitch
                </CmdItem>
                <CmdItem icon={FileText} onSelect={() => run(() => onOpenNewVideo('research'))}>
                  New video from research or notes
                </CmdItem>
                <CmdItem icon={Clapperboard} onSelect={() => run(() => onOpenNewVideo('script'))}>
                  New video from a finished script
                </CmdItem>
                <CmdItem icon={Sparkles} onSelect={() => run(() => onOpenNewVideo('publish'))}>
                  Title, description and thumbnail only
                </CmdItem>
              </Command.Group>

              {projects.length > 0 && (
                <Command.Group heading="Videos" className="mt-1 [&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-[12px] [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-[var(--ink-muted)]">
                  {projects.slice(0, 8).map((p) => (
                    <CmdItem key={p.id} onSelect={() => run(() => onSelectProject(p.id))}>
                      <span className="font-mono-ui text-[12px] text-[var(--ink-muted)] w-14 shrink-0">{realTicker(p.ticker)}</span>
                      <span className="truncate">{p.title || p.ticker}</span>
                    </CmdItem>
                  ))}
                </Command.Group>
              )}

              <Command.Group heading="Go to" className="mt-1 [&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-[12px] [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-[var(--ink-muted)]">
                <CmdItem icon={Calendar} onSelect={() => run(() => onNavigate('studio:calendar'))}>Calendar</CmdItem>
                <CmdItem icon={Kanban} onSelect={() => run(() => onNavigate('studio:board'))}>Board</CmdItem>
                <CmdItem icon={Newspaper} onSelect={() => run(() => onNavigate('studio:market_desk'))}>Market Desk</CmdItem>
                <CmdItem icon={Lightbulb} onSelect={() => run(() => onNavigate('studio:ideas'))}>Ideas</CmdItem>
                <CmdItem icon={Scissors} onSelect={() => run(() => onNavigate('roughcut'))}>Rough cuts</CmdItem>
                <CmdItem icon={Layers} onSelect={() => run(() => onNavigate('motionstudio'))}>Graphics</CmdItem>
                <CmdItem icon={Sparkles} onSelect={() => run(() => onNavigate('titlelab'))}>Title Lab</CmdItem>
                <CmdItem icon={ImageIcon} onSelect={() => run(() => onNavigate('thumblab'))}>Thumbnail Lab</CmdItem>
                <CmdItem icon={Smartphone} onSelect={() => run(() => onNavigate('shorts:studio'))}>Shorts</CmdItem>
                <CmdItem icon={Plus} onSelect={() => run(() => onNavigate('shorts:create'))}>Make a Short</CmdItem>
                <CmdItem icon={Sparkles} onSelect={() => run(() => onNavigate('shorts:ideas'))}>Shorts ideas</CmdItem>
                <CmdItem icon={Library} onSelect={() => run(() => onNavigate('shorts:library'))}>Source videos for Shorts</CmdItem>
                <CmdItem icon={Radio} onSelect={() => run(() => onNavigate('live'))}>Livestreams</CmdItem>
                <CmdItem icon={Film} onSelect={() => run(() => onNavigate('clips'))}>Livestream clips</CmdItem>
                <CmdItem icon={History} onSelect={() => run(() => onNavigate('history'))}>Livestream history</CmdItem>
                <CmdItem icon={ChartColumn} onSelect={() => run(() => onNavigate('channel'))}>Channel numbers</CmdItem>
                <CmdItem icon={MessageSquareText} onSelect={() => run(() => onNavigate('xthreads'))}>X threads</CmdItem>
                <CmdItem icon={Settings} onSelect={() => run(() => onNavigate('settings'))}>Settings</CmdItem>
                <CmdItem icon={RefreshCw} onSelect={() => run(() => onNavigate('snipcut'))}>Convert a video for DaVinci Resolve</CmdItem>
                <CmdItem icon={theme === 'dark' ? Sun : Moon} onSelect={() => run(onToggleTheme)}>
                  {theme === 'dark' ? 'Light' : 'Dark'} mode
                </CmdItem>
              </Command.Group>
            </Command.List>
          </Command>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

function CmdItem({ icon: Icon, onSelect, children }) {
  return (
    <Command.Item
      onSelect={onSelect}
      className="flex items-center gap-2.5 rounded-[7px] px-2.5 py-2 text-[13px] text-[var(--ink)] cursor-pointer select-none data-[selected=true]:bg-[var(--surface-hover)]"
    >
      {Icon && <Icon className="h-3.5 w-3.5 text-[var(--ink-secondary)] shrink-0" />}
      <div className="flex items-center gap-2 min-w-0 flex-1">{children}</div>
    </Command.Item>
  )
}
