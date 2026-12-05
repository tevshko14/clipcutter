import React, { useState } from 'react'
import {
  Check,
  FolderOpen,
  Link2,
  Loader2,
  Sparkles,
  Upload,
} from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { Button, Input, Tag } from '@/components/ui/primitives'

const CHECKLIST_ITEMS = [
  { key: 'research', label: '1. Brief / Angle', accept: 'doc', uploadLabel: 'Upload / Link Notes', genLabel: 'Angles', stepTab: 1 },
  { key: 'script', label: '2. Script Doc', accept: 'script', uploadLabel: 'Upload ChatGPT Script', genLabel: 'Generate', stepTab: 2 },
  { key: 'visuals', label: '3. Phase 3 Slides', accept: 'folder', uploadLabel: 'Link Phase 3 Folder', genLabel: 'Build Slides', stepTab: 2 },
  { key: 'raw_video', label: '4. Raw Video', accept: 'video', uploadLabel: 'Attach Raw Video', genLabel: 'Rough Cut', stepTab: 3 },
  { key: 'roughcut_export', label: '5. Resolve Export', accept: 'manual', uploadLabel: 'Mark Exported', genLabel: 'Rough Cut', stepTab: 3 },
  { key: 'title', label: '6. Winning Title', accept: 'manual', uploadLabel: 'Mark Locked', genLabel: 'Title Lab', stepTab: 4 },
  { key: 'thumbnail_desc', label: '7. Thumb & Desc', accept: 'image', uploadLabel: 'Upload Thumb', genLabel: 'Publish Kit', stepTab: 4 },
]

export function StageChecklistBar({
  project,
  onProjectUpdated,
  onJumpStep,
}) {
  const [busyKey, setBusyKey] = useState('')
  const [linkKey, setLinkKey] = useState('')
  const [linkVal, setLinkVal] = useState('')

  if (!project) return null
  const checklist = project.checklist || {}
  const doneCount = project.checklist_done || Object.values(checklist).filter((x) => x?.done).length
  const totalCount = CHECKLIST_ITEMS.length

  async function toggleItem(key, nextDone) {
    setBusyKey(key)
    try {
      const d = await api('POST', `/api/pipeline/projects/${project.id}/checklist`, {
        key,
        done: nextDone,
        source: 'manual',
        auto_advance: true,
      })
      if (d.error) { toast.error(d.error); return }
      if (d.project) onProjectUpdated?.(d.project)
      if (d.advanced) {
        toast.success(`Checklist updated → Auto-moved stage to ${d.stage.replace(/_/g, ' ').toUpperCase()}`)
      }
    } catch (e) {
      toast.error(String(e))
    } finally {
      setBusyKey('')
    }
  }

  async function attachNative(key) {
    setBusyKey(key)
    try {
      const d = await api('POST', `/api/pipeline/projects/${project.id}/attach`, {
        key,
        pick: true,
      })
      if (d.cancelled) return
      if (d.error) { toast.error(d.error); return }
      if (d.project) onProjectUpdated?.(d.project)
      const adv = d.advanced ? ` · Moved to ${d.stage.replace(/_/g, ' ')}` : ''
      toast.success(`${d.message || 'Attached'}${adv}`)
    } catch (e) {
      toast.error(String(e))
    } finally {
      setBusyKey('')
    }
  }

  async function attachLink(key) {
    const val = linkVal.trim()
    if (!val) { toast.error('Paste a Google Doc/ChatGPT URL or local file path'); return }
    setBusyKey(key)
    try {
      const d = await api('POST', `/api/pipeline/projects/${project.id}/attach`, {
        key,
        path_or_url: val,
      })
      if (d.error) { toast.error(d.error); return }
      if (d.project) onProjectUpdated?.(d.project)
      setLinkKey('')
      setLinkVal('')
      const adv = d.advanced ? ` · Moved to ${d.stage.replace(/_/g, ' ')}` : ''
      toast.success(`${d.message || 'Linked'}${adv}`)
    } catch (e) {
      toast.error(String(e))
    } finally {
      setBusyKey('')
    }
  }

  return (
    <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-[13px] font-semibold text-[var(--ink)]">Stage Checklist &amp; Deliverables</span>
            <Tag tone={doneCount === totalCount ? 'ok' : 'warn'}>{doneCount}/{totalCount} Complete</Tag>
          </div>
          <p className="text-[11.5px] text-[var(--ink-secondary)]">
            Upload/link external docs &amp; ChatGPT Phase 3 folders OR generate inside ClipCutter—checking off deliverables auto-advances the card.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-2">
        {CHECKLIST_ITEMS.map((spec) => {
          const item = checklist[spec.key] || {}
          const done = !!item.done
          const isBusy = busyKey === spec.key
          const showLinkInput = linkKey === spec.key
          return (
            <div
              key={spec.key}
              className={cn(
                'rounded-[9px] border p-2.5 space-y-2 transition-colors',
                done
                  ? 'border-emerald-500/35 bg-emerald-500/5'
                  : 'border-[var(--border)] bg-[var(--surface-subtle)]'
              )}
            >
              <div className="flex items-start justify-between gap-2">
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => toggleItem(spec.key, !done)}
                  className="flex items-center gap-2 text-left cursor-pointer min-w-0"
                >
                  <span
                    className={cn(
                      'h-4 w-4 rounded-[4px] border flex items-center justify-center shrink-0 transition-colors',
                      done ? 'bg-emerald-500 border-emerald-500 text-white' : 'border-[var(--border-strong)] bg-[var(--surface)]'
                    )}
                  >
                    {isBusy ? <Loader2 className="h-2.5 w-2.5 animate-spin" /> : done ? <Check className="h-3 w-3" /> : null}
                  </span>
                  <span className={cn('text-[12px] font-medium truncate', done ? 'line-through text-[var(--ink-secondary)]' : 'text-[var(--ink)]')}>
                    {spec.label}
                  </span>
                </button>
                {item.source && (
                  <span className="font-mono-ui text-[9.5px] uppercase px-1.5 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)] text-[var(--ink-muted)] shrink-0">
                    {item.source}
                  </span>
                )}
              </div>

              {item.label && (
                <div className="text-[10.5px] font-mono-ui text-[var(--ink-secondary)] truncate" title={item.path_or_url || item.label}>
                  {item.label}
                </div>
              )}

              <div className="flex items-center gap-1 flex-wrap">
                {spec.accept !== 'manual' && (
                  <Button variant="secondary" size="xs" disabled={isBusy} onClick={() => attachNative(spec.key)}>
                    {spec.accept === 'folder' ? <FolderOpen className="h-3 w-3" /> : <Upload className="h-3 w-3" />}
                    {spec.uploadLabel}
                  </Button>
                )}
                <Button
                  variant="ghost"
                  size="xs"
                  onClick={() => { setLinkKey(showLinkInput ? '' : spec.key); setLinkVal(item.path_or_url || '') }}
                  title="Paste URL or local file path"
                >
                  <Link2 className="h-3 w-3" />
                </Button>
                <Button
                  variant="ghost"
                  size="xs"
                  className="ml-auto"
                  onClick={() => onJumpStep?.(spec.stepTab)}
                >
                  <Sparkles className="h-3 w-3" /> {spec.genLabel}
                </Button>
              </div>

              {showLinkInput && (
                <div className="flex items-center gap-1 pt-1 border-t border-[var(--border)]">
                  <Input
                    value={linkVal}
                    onChange={(e) => setLinkVal(e.target.value)}
                    placeholder="Paste URL or /path/to/file…"
                    className="h-6 text-[11px] font-mono-ui flex-1"
                    onKeyDown={(e) => { if (e.key === 'Enter') attachLink(spec.key) }}
                  />
                  <Button variant="primary" size="xs" onClick={() => attachLink(spec.key)}>Save</Button>
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
