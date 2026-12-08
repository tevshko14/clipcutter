import React, { useEffect } from 'react'
import { Command } from 'cmdk'
import * as Dialog from '@radix-ui/react-dialog'
import {
  Calendar,
  CalendarClock,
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
  Newspaper,
  Plus,
  Radio,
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
  onGenerateBrief,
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
          <Dialog.Title className="sr-only">Command Palette</Dialog.Title>
          <Command className="flex flex-col">
            <div className="flex items-center gap-2.5 border-b border-[var(--border)] px-3.5 h-11">
              <Search className="h-4 w-4 text-[var(--ink-muted)] shrink-0" />
              <Command.Input
                placeholder="Jump to project, start a video, or switch views…"
                className="w-full bg-transparent text-[13.5px] text-[var(--ink)] placeholder:text-[var(--ink-muted)] focus:outline-none"
                autoFocus
              />
              <kbd className="font-mono-ui text-[10px] text-[var(--ink-muted)] border border-[var(--border)] rounded px-1.5 py-0.5">
                ESC
              </kbd>
            </div>
            <Command.List className="max-h-[360px] overflow-y-auto p-1.5">
              <Command.Empty className="py-8 text-center text-[12.5px] text-[var(--ink-muted)]">
                No matching commands.
              </Command.Empty>

              <Command.Group heading="Create" className="[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-[var(--ink-muted)]">
                <CmdItem icon={Plus} onSelect={() => run(() => onOpenNewVideo('card'))}>
                  New Video Card — Placeholder &amp; 7-Stage Checklist
                </CmdItem>
                <CmdItem icon={Sparkles} onSelect={() => run(() => onOpenNewVideo('pitch'))}>
                  AI Workflow — Voice Pitch → Research &amp; 3 Angles
                </CmdItem>
                <CmdItem icon={FileText} onSelect={() => run(() => onOpenNewVideo('research'))}>
                  Start From Research / Notes
                </CmdItem>
                <CmdItem icon={Clapperboard} onSelect={() => run(() => onOpenNewVideo('script'))}>
                  Start From Finished Script → PDF &amp; Slides
                </CmdItem>
                <CmdItem icon={Sparkles} onSelect={() => run(() => onOpenNewVideo('publish'))}>
                  Jump to Publish Kit &amp; Thumbnail Lab
                </CmdItem>
                <CmdItem icon={Calendar} onSelect={() => run(onGenerateBrief)}>
                  Generate Today&apos;s Market News Brief
                </CmdItem>
              </Command.Group>

              {projects.length > 0 && (
                <Command.Group heading="Projects" className="mt-1 [&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-[var(--ink-muted)]">
                  {projects.slice(0, 8).map((p) => (
                    <CmdItem key={p.id} onSelect={() => run(() => onSelectProject(p.id))}>
                      <span className="font-mono-ui text-[11px] text-[var(--ink-muted)] w-14 shrink-0">{p.ticker || 'VID'}</span>
                      <span className="truncate">{p.title || p.ticker}</span>
                    </CmdItem>
                  ))}
                </Command.Group>
              )}

              <Command.Group heading="Navigation" className="mt-1 [&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-[var(--ink-muted)]">
                <CmdItem icon={Calendar} onSelect={() => run(() => onNavigate('studio:calendar'))}>Planner — Weekly Calendar</CmdItem>
                <CmdItem icon={Kanban} onSelect={() => run(() => onNavigate('studio:board'))}>Planner — Kanban Board</CmdItem>
                <CmdItem icon={Newspaper} onSelect={() => run(() => onNavigate('studio:market_desk'))}>Planner — Market Desk &amp; Brief</CmdItem>
                <CmdItem icon={Scissors} onSelect={() => run(() => onNavigate('roughcut'))}>Rough Cut Studio</CmdItem>
                <CmdItem icon={Layers} onSelect={() => run(() => onNavigate('motionstudio'))}>Motion Studio (Templates &amp; Brand Style)</CmdItem>
                <CmdItem icon={Sparkles} onSelect={() => run(() => onNavigate('titlelab'))}>Title Lab (Multi-LLM Arena)</CmdItem>
                <CmdItem icon={ImageIcon} onSelect={() => run(() => onNavigate('thumblab'))}>Thumbnail Lab (Composer &amp; AI Arena)</CmdItem>
                <CmdItem icon={Smartphone} onSelect={() => run(() => onNavigate('shorts:studio'))}>Shorts Studio (9:16 Vertical Producer)</CmdItem>
                <CmdItem icon={Library} onSelect={() => run(() => onNavigate('shorts:library'))}>Shorts Clips Library (Convert Livestream &amp; Long-Form)</CmdItem>
                <CmdItem icon={Radio} onSelect={() => run(() => onNavigate('live'))}>Live Show</CmdItem>
                <CmdItem icon={Film} onSelect={() => run(() => onNavigate('clips'))}>Clips</CmdItem>
                <CmdItem icon={History} onSelect={() => run(() => onNavigate('history'))}>History</CmdItem>
                <CmdItem icon={MessageSquareText} onSelect={() => run(() => onNavigate('xthreads:library'))}>X Threads — Thread Library (Packaged / Scheduled / Published)</CmdItem>
                <CmdItem icon={CalendarClock} onSelect={() => run(() => onNavigate('xthreads:cadence'))}>X Threads — Cadence &amp; Playbook</CmdItem>
                <CmdItem icon={Settings} onSelect={() => run(() => onNavigate('settings'))}>Settings</CmdItem>
                <CmdItem icon={theme === 'dark' ? Sun : Moon} onSelect={() => run(onToggleTheme)}>
                  Switch to {theme === 'dark' ? 'Light' : 'Dark'} Mode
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
