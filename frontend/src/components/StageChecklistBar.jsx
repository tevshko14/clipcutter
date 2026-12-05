import React, { useState } from 'react'
import {
  Check,
  CheckSquare,
  ExternalLink,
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
  {
    key: 'research',
    num: 1,
    label: 'Brief / Angle & Notes',
    stageLabel: 'Idea → Scripting',
    hint: 'Upload research notes/briefing doc, paste a ChatGPT link, or generate 3 angles in ClipCutter.',
    accept: 'doc',
    uploadLabel: 'Upload Notes',
    genLabel: 'Generate Angles',
    stepTab: 1,
  },
  {
    key: 'script',
    num: 2,
    label: 'Script Document',
    stageLabel: 'Scripting → Record',
    hint: 'Upload your ChatGPT script (.txt/.md/.pdf/.docx), link a Google Doc, or write in ClipCutter.',
    accept: 'script',
    uploadLabel: 'Upload Script',
    genLabel: 'Script Studio',
    stepTab: 2,
  },
  {
    key: 'visuals',
    num: 3,
    label: 'Phase 3 Slides & Exhibits',
    stageLabel: 'Ready to Record',
    hint: 'Link your local ChatGPT Phase 3 folder, paste a Drive link, or generate 1080p slides in ClipCutter.',
    accept: 'folder',
    uploadLabel: 'Link Phase 3 Folder',
    genLabel: 'Build Slides',
    stepTab: 2,
  },
  {
    key: 'raw_video',
    num: 4,
    label: 'Raw Recording Video',
    stageLabel: 'Record → Editing',
    hint: 'Attach your recorded .mp4/.mov file to move into Editing & Rough Cut.',
    accept: 'video',
    uploadLabel: 'Attach Raw Video',
    genLabel: 'Rough Cut',
    stepTab: 3,
  },
  {
    key: 'roughcut_export',
    num: 5,
    label: 'Rough Cut / Resolve Export',
    stageLabel: 'Editing → Packaging',
    hint: 'Mark exported after cutting in Rough Cut or DaVinci Resolve, or paste final cut link.',
    accept: 'manual',
    uploadLabel: 'Mark Exported',
    genLabel: 'Rough Cut',
    stepTab: 3,
  },
  {
    key: 'title',
    num: 6,
    label: 'Winning Title',
    stageLabel: 'Packaging',
    hint: 'Mark title locked if written externally, or race Claude vs Gemini vs ChatGPT in Title Lab.',
    accept: 'manual',
    uploadLabel: 'Mark Locked',
    genLabel: 'Title Lab',
    stepTab: 4,
  },
  {
    key: 'thumbnail_desc',
    num: 7,
    label: 'Thumbnail & YouTube Description',
    stageLabel: 'Packaging → Ready',
    hint: 'Upload a finished thumbnail image (.png/.jpg) or build your description & thumbnail check in Publish Kit.',
    accept: 'image',
    uploadLabel: 'Upload Thumb',
    genLabel: 'Publish Kit',
    stepTab: 4,
  },
]

export function StageChecklistBar({
  project,
  compact = false,
  onProjectUpdated,
  onJumpStep,
  onMarkPublished,
}) {
  const [busyKey, setBusyKey] = useState('')
  const [linkKey, setLinkKey] = useState('')
  const [linkVal, setLinkVal] = useState('')

  if (!project) return null
  const checklist = project.checklist || {}
  const doneCount = project.checklist_done ?? Object.values(checklist).filter((x) => x?.done).length
  const totalCount = CHECKLIST_ITEMS.length
  const pct = Math.round((doneCount / totalCount) * 100)

  function formatAutomationSuffix(d) {
    const parts = []
    const autoN = Array.isArray(d?.auto_completed_keys) ? d.auto_completed_keys.length : 0
    if (autoN > 0) {
      parts.push(`auto-completed ${autoN} prior step${autoN === 1 ? '' : 's'}`)
    }
    if (d?.advanced && d?.stage) {
      parts.push(`stage → ${d.stage.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())}`)
    }
    return parts.length ? ` · ${parts.join(' · ')}` : ''
  }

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
      const suffix = formatAutomationSuffix(d)
      if (suffix) {
        toast.success(`${nextDone ? 'Step completed' : 'Step unchecked'}${suffix}`)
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
      toast.success(`${d.message || 'Attached'}${formatAutomationSuffix(d)}`)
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
      toast.success(`${d.message || 'Linked'}${formatAutomationSuffix(d)}`)
    } catch (e) {
      toast.error(String(e))
    } finally {
      setBusyKey('')
    }
  }

  function handleOpenAttachment(pathOrUrl) {
    if (!pathOrUrl) return
    if (/^https?:\/\//i.test(pathOrUrl)) {
      window.open(pathOrUrl, '_blank', 'noopener,noreferrer')
    } else {
      api('POST', '/api/open-folder', { path: pathOrUrl })
    }
  }

  // Compact 1-line progress strip shown when inside Steps 1–4
  if (compact) {
    return (
      <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface-subtle)]/70 px-5 py-2 flex-wrap">
        <div className="flex items-center gap-2.5 min-w-0 flex-wrap">
          <button
            type="button"
            onClick={() => onJumpStep?.(0)}
            className="inline-flex items-center gap-1.5 text-[12px] font-medium text-[var(--ink)] hover:underline cursor-pointer shrink-0"
          >
            <CheckSquare className="h-3.5 w-3.5 text-emerald-500" />
            <span>Checklist {doneCount}/{totalCount}</span>
          </button>
          <div className="hidden sm:flex items-center gap-1">
            {CHECKLIST_ITEMS.map((spec) => {
              const done = !!checklist[spec.key]?.done
              return (
                <button
                  key={spec.key}
                  type="button"
                  onClick={() => toggleItem(spec.key, !done)}
                  title={`${spec.num}. ${spec.label} (${done ? 'Done — click to uncheck' : 'Click to check off'})`}
                  className={cn(
                    'h-5 px-1.5 rounded text-[10px] font-mono-ui border cursor-pointer transition-colors',
                    done
                      ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-400'
                      : 'border-[var(--border)] bg-[var(--surface)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                  )}
                >
                  {done ? '✓' : spec.num}
                </button>
              )
            })}
          </div>
        </div>
        <Button variant="ghost" size="xs" onClick={() => onJumpStep?.(0)}>
          Upload / Link All Stages →
        </Button>
      </div>
    )
  }

  // Full Card Checklist Home (Step 0): clean scannable rows with equal Upload/Link OR Generate in ClipCutter paths
  return (
    <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] overflow-hidden">
      <div className="flex items-center justify-between gap-3 px-4 py-3 border-b border-[var(--border)] bg-[var(--surface-subtle)]/60 flex-wrap">
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <h2 className="text-[13.5px] font-semibold text-[var(--ink)]">Stage Checklist &amp; Deliverables</h2>
            <Tag tone={doneCount === totalCount ? 'ok' : 'warn'}>{doneCount}/{totalCount} Complete</Tag>
          </div>
          <p className="text-[11.5px] text-[var(--ink-secondary)] mt-0.5">
            <strong>Upload / Link</strong> or <strong>Generate in ClipCutter</strong> at any step — completing a later stage automatically checks off all prior steps and updates the card&apos;s stage.
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0 w-[140px]">
          <div className="h-1.5 flex-1 rounded-full bg-[var(--border)] overflow-hidden">
            <div
              className={cn('h-full rounded-full transition-all', pct >= 100 ? 'bg-emerald-500' : 'bg-amber-500')}
              style={{ width: `${pct}%` }}
            />
          </div>
          <span className="font-mono-ui text-[11px] text-[var(--ink-muted)] tabular-nums">{pct}%</span>
        </div>
      </div>

      <div className="divide-y divide-[var(--border)]">
        {CHECKLIST_ITEMS.map((spec) => {
          const item = checklist[spec.key] || {}
          const done = !!item.done
          const isBusy = busyKey === spec.key
          const showLinkInput = linkKey === spec.key
          return (
            <div
              key={spec.key}
              className={cn(
                'px-4 py-3 transition-colors space-y-2',
                done ? 'bg-emerald-500/[0.03]' : 'hover:bg-[var(--surface-hover)]/40'
              )}
            >
              <div className="flex items-start justify-between gap-3 flex-wrap sm:flex-nowrap">
                {/* Left: Checkbox + Deliverable Info + Attached File/Link */}
                <div className="flex items-start gap-3 min-w-0 flex-1">
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => toggleItem(spec.key, !done)}
                    aria-label={done ? `Uncheck ${spec.label}` : `Check off ${spec.label}`}
                    className={cn(
                      'mt-0.5 h-[18px] w-[18px] rounded-[5px] border flex items-center justify-center shrink-0 cursor-pointer transition-colors',
                      done
                        ? 'bg-emerald-500 border-emerald-500 text-white'
                        : 'border-[var(--border-strong)] bg-[var(--surface)] hover:border-[var(--ink)]'
                    )}
                  >
                    {isBusy ? <Loader2 className="h-3 w-3 animate-spin" /> : done ? <Check className="h-3 w-3 stroke-[3]" /> : null}
                  </button>

                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className={cn('text-[13px] font-medium', done ? 'line-through text-[var(--ink-secondary)]' : 'text-[var(--ink)]')}>
                        {spec.num}. {spec.label}
                      </span>
                      <span className="font-mono-ui text-[10px] text-[var(--ink-muted)]">
                        {spec.stageLabel}
                      </span>
                      {item.source && (
                        <span
                          className={cn(
                            'font-mono-ui text-[9.5px] uppercase px-1.5 py-0.5 rounded border',
                            item.source === 'upload' || item.source === 'uploaded' || item.source === 'link' || item.source === 'linked'
                              ? 'border-sky-500/35 bg-sky-500/10 text-sky-400'
                              : item.source === 'generated'
                                ? 'border-amber-500/35 bg-amber-500/10 text-amber-400'
                                : item.source === 'auto'
                                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400'
                                  : 'border-[var(--border)] bg-[var(--surface-subtle)] text-[var(--ink-muted)]'
                          )}
                        >
                          {item.source === 'auto' ? 'auto-done' : item.source}
                        </span>
                      )}
                    </div>

                    {item.label ? (
                      <button
                        type="button"
                        onClick={() => handleOpenAttachment(item.path_or_url)}
                        title={item.path_or_url || item.label}
                        className="mt-1 inline-flex items-center gap-1.5 max-w-full rounded-[6px] border border-[var(--border)] bg-[var(--surface-subtle)] px-2 py-0.5 text-[11px] font-mono-ui text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:border-[var(--border-strong)] cursor-pointer"
                      >
                        <ExternalLink className="h-3 w-3 shrink-0 opacity-70" />
                        <span className="truncate">{item.label}</span>
                      </button>
                    ) : (
                      <div className="text-[11.5px] text-[var(--ink-muted)] mt-0.5 leading-snug">
                        {spec.hint}
                      </div>
                    )}
                  </div>
                </div>

                {/* Right: Equal Dual Paths — Upload/Link OR Generate in ClipCutter */}
                <div className="flex items-center gap-1.5 shrink-0 flex-wrap pl-7 sm:pl-0">
                  {spec.accept !== 'manual' ? (
                    <Button variant="secondary" size="xs" disabled={isBusy} onClick={() => attachNative(spec.key)}>
                      {spec.accept === 'folder' ? <FolderOpen className="h-3 w-3" /> : <Upload className="h-3 w-3" />}
                      {spec.uploadLabel}
                    </Button>
                  ) : (
                    <Button variant="secondary" size="xs" disabled={isBusy} onClick={() => toggleItem(spec.key, !done)}>
                      <Check className="h-3 w-3" />
                      {done ? 'Done' : spec.uploadLabel}
                    </Button>
                  )}

                  <Button
                    variant="ghost"
                    size="xs"
                    onClick={() => { setLinkKey(showLinkInput ? '' : spec.key); setLinkVal(item.path_or_url || '') }}
                    title="Paste ChatGPT / Google Doc URL or local file path"
                  >
                    <Link2 className="h-3 w-3" />
                    Link
                  </Button>

                  <Button
                    variant="ghost"
                    size="xs"
                    onClick={() => onJumpStep?.(spec.stepTab)}
                    title={`Open ${spec.genLabel} inside ClipCutter`}
                  >
                    <Sparkles className="h-3 w-3 text-amber-500" />
                    {spec.genLabel}
                  </Button>
                </div>
              </div>

              {showLinkInput && (
                <div className="flex items-center gap-2 pl-7 pt-1">
                  <Input
                    value={linkVal}
                    onChange={(e) => setLinkVal(e.target.value)}
                    placeholder="Paste Google Doc / ChatGPT URL or /Users/... local path…"
                    className="h-7 text-[11.5px] font-mono-ui flex-1"
                    autoFocus
                    onKeyDown={(e) => { if (e.key === 'Enter') attachLink(spec.key) }}
                  />
                  <Button variant="primary" size="xs" onClick={() => attachLink(spec.key)}>Save Link</Button>
                  <Button variant="ghost" size="xs" onClick={() => setLinkKey('')}>Cancel</Button>
                </div>
              )}
            </div>
          )
        })}
      </div>

      {/* Ready to Publish Prompt when all 7/7 deliverables are complete */}
      {doneCount >= totalCount && project.stage !== 'published' && onMarkPublished && (
        <div className="flex items-center justify-between gap-3 px-4 py-3 border-t border-emerald-500/30 bg-emerald-500/10 flex-wrap">
          <div className="flex items-center gap-2 text-[12.5px] font-medium text-emerald-400">
            <Check className="h-4 w-4" />
            <span>All 7 deliverables complete — ready to mark Published when live on YouTube!</span>
          </div>
          <Button variant="primary" size="xs" onClick={onMarkPublished}>
            <Check className="h-3.5 w-3.5" /> Mark Published
          </Button>
        </div>
      )}
    </div>
  )
}
