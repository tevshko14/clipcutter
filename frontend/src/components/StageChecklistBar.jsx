import React, { useState } from 'react'
import {
  ArrowRight,
  CalendarCheck,
  Check,
  CheckCircle2,
  CheckSquare,
  ExternalLink,
  FileText,
  Film,
  FolderOpen,
  Link2,
  Loader2,
  Scissors,
  Sparkles,
  Upload,
} from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { Button, Input, Select, Tag } from '@/components/ui/primitives'
import { getStageMeta } from '@/lib/stages'

const PREPROD_ITEMS = [
  {
    key: 'research',
    num: 1,
    label: 'Brief / Angle & Notes',
    stageLabel: 'Idea → Scripting',
    hint: 'Upload research notes or a ChatGPT briefing doc, paste a link, or generate 3 angles in ClipCutter.',
    accept: 'doc',
    uploadLabel: 'Upload Notes',
    genLabel: 'Generate Angles',
    stepTab: 1,
  },
  {
    key: 'script',
    num: 2,
    label: 'Script Document',
    stageLabel: 'Scripting → Ready to Record',
    hint: 'Upload your ChatGPT script (.txt/.md/.pdf/.docx), link a Google Doc, or draft in ClipCutter.',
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
]

export function StageChecklistBar({
  project,
  compact = false,
  onProjectUpdated,
  onJumpStep,
  onMarkScheduled,
  onMarkPublished,
  onOpenScriptPdf,
  openingPdf = false,
  onOpenRoughcutStudio,
  onOpenRoughcutJob,
  onStartRoughcut,
  startingRoughcut = false,
  onOpenTitleLab,
}) {
  const [busyKey, setBusyKey] = useState('')
  const [linkKey, setLinkKey] = useState('')
  const [linkVal, setLinkVal] = useState('')
  const [rcSyncMs, setRcSyncMs] = useState('300')
  const [showNewCutForm, setShowNewCutForm] = useState(false)

  if (!project) return null
  const checklist = project.checklist || {}
  const doneCount = PREPROD_ITEMS.filter((spec) => checklist[spec.key]?.done).length
  const totalCount = PREPROD_ITEMS.length
  const pct = Math.round((doneCount / totalCount) * 100)
  const st = project.stage || 'idea'
  const isScheduled = st === 'scheduled'
  const isPublished = st === 'published'
  const hasRoughcut = !!project.roughcut_job_id
  const rcJob = project.roughcut_job || null
  const stagedVideoPath = (checklist.raw_video?.path_or_url || '').trim()
  const stagedVideoLabel = checklist.raw_video?.label || (stagedVideoPath ? stagedVideoPath.split('/').pop() : '')
  const phase3Path = (project.folder_path || checklist.visuals?.path_or_url || '').trim()
  const phase3Label = checklist.visuals?.label || (phase3Path ? phase3Path.split('/').pop() : '')
  const hasTitles = (project.packaging?.titles || []).length > 0
  const hasScriptSource = Boolean(
    project.has_script_source || project.pdf_path || project.script_text || project.folder_path || checklist.script?.path_or_url
  )

  async function stageRawVideoNative() {
    setBusyKey('raw_video')
    try {
      const d = await api('POST', `/api/pipeline/projects/${project.id}/attach`, {
        key: 'raw_video',
        pick: true,
        stage_only: true,
      })
      if (d.cancelled) return
      if (d.error) { toast.error(d.error); return }
      if (d.project) onProjectUpdated?.(d.project)
      toast.success(d.message || 'Attached raw video — click Analyze & Build Rough Cut when ready')
    } catch (e) {
      toast.error(String(e))
    } finally {
      setBusyKey('')
    }
  }

  function formatAutomationSuffix(d) {
    const parts = []
    const autoN = Array.isArray(d?.auto_completed_keys) ? d.auto_completed_keys.length : 0
    if (autoN > 0) {
      parts.push(`auto-completed ${autoN} prior step${autoN === 1 ? '' : 's'}`)
    }
    if (d?.advanced && d?.stage) {
      parts.push(`stage → ${getStageMeta(d.stage).label}`)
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

  // Compact 1-line Pre-Prod progress strip shown when inside Steps 1–4
  if (compact) {
    return (
      <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface-subtle)]/70 px-5 py-2 flex-wrap">
        <div className="flex items-center gap-2.5 min-w-0 flex-wrap">
          <button
            type="button"
            onClick={() => onJumpStep?.(0)}
            className="inline-flex items-center gap-1.5 text-[12px] font-medium text-[var(--ink)] hover:underline cursor-pointer shrink-0"
          >
            <CheckSquare className="h-3.5 w-3.5 text-amber-500" />
            <span>Pre-Prod {doneCount}/{totalCount}</span>
          </button>
          <div className="hidden sm:flex items-center gap-1">
            {PREPROD_ITEMS.map((spec) => {
              const done = !!checklist[spec.key]?.done
              return (
                <button
                  key={spec.key}
                  type="button"
                  onClick={() => toggleItem(spec.key, !done)}
                  title={`${spec.num}. ${spec.label} (${done ? 'Done — click to uncheck' : 'Click to check off'})`}
                  className={cn(
                    'h-5 px-2 rounded text-[10px] font-mono-ui border cursor-pointer transition-colors',
                    done
                      ? 'border-amber-500/45 bg-amber-500/15 text-amber-400'
                      : 'border-[var(--border)] bg-[var(--surface)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                  )}
                >
                  {done ? '✓ ' : `${spec.num}. `}{spec.key === 'research' ? 'Brief' : spec.key === 'script' ? 'Script' : 'Slides'}
                </button>
              )
            })}
          </div>
        </div>
        <Button variant="ghost" size="xs" onClick={() => onJumpStep?.(0)}>
          Card Overview &amp; Pre-Prod →
        </Button>
      </div>
    )
  }

  // Full Card Home (Step 0):
  // 1) Pre-Production Checklist (Idea -> Ready to Record: 3 upload/link or generate steps)
  // 2) Post-Record Pipeline Handoff (Rough Cut Studio -> Title Lab -> Published)
  return (
    <div className="space-y-4">
      {/* SECTION 1: PRE-PRODUCTION CHECKLIST (Idea -> Ready to Record) */}
      <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] overflow-hidden">
        <div className="flex items-center justify-between gap-3 px-4 py-3 border-b border-[var(--border)] bg-[var(--surface-subtle)]/60 flex-wrap">
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-[13.5px] font-semibold text-[var(--ink)]">Pre-Production Checklist</h2>
              <Tag tone={doneCount === totalCount ? 'ok' : 'warn'}>
                {doneCount === totalCount ? '3/3 Ready to Record' : `${doneCount}/${totalCount} Complete`}
              </Tag>
            </div>
            <p className="text-[11.5px] text-[var(--ink-secondary)] mt-0.5">
              Drop your ChatGPT deliverables up to <strong>Phase 3</strong> (or generate in ClipCutter) — uploading a later step auto-completes earlier steps.
            </p>
          </div>
          <div className="flex items-center gap-2.5 shrink-0 flex-wrap">
            {hasScriptSource && onOpenScriptPdf && (
              <Button
                variant={st === 'ready_to_record' ? 'primary' : 'secondary'}
                size="xs"
                disabled={openingPdf}
                onClick={() => onOpenScriptPdf()}
                title="Open Recording Script PDF (auto-pulls from Phase 3 folder if no script was uploaded separately)"
              >
                {openingPdf ? <Loader2 className="h-3 w-3 animate-spin" /> : <FileText className="h-3 w-3" />}
                Open Script PDF
              </Button>
            )}
            <div className="flex items-center gap-2 w-[112px]">
              <div className="h-1.5 flex-1 rounded-full bg-[var(--border)] overflow-hidden">
                <div
                  className={cn('h-full rounded-full transition-all', pct >= 100 ? 'bg-amber-500' : 'bg-sky-500')}
                  style={{ width: `${pct}%` }}
                />
              </div>
              <span className="font-mono-ui text-[11px] text-[var(--ink-muted)] tabular-nums">{doneCount}/{totalCount}</span>
            </div>
          </div>
        </div>

        <div className="divide-y divide-[var(--border)]">
          {PREPROD_ITEMS.map((spec) => {
            const item = checklist[spec.key] || {}
            const done = !!item.done
            const isBusy = busyKey === spec.key
            const showLinkInput = linkKey === spec.key
            return (
              <div
                key={spec.key}
                className={cn(
                  'px-4 py-3 transition-colors space-y-2',
                  done ? 'bg-amber-500/[0.03]' : 'hover:bg-[var(--surface-hover)]/40'
                )}
              >
                <div className="flex items-start justify-between gap-3 flex-wrap sm:flex-nowrap">
                  <div className="flex items-start gap-3 min-w-0 flex-1">
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => toggleItem(spec.key, !done)}
                      aria-label={done ? `Uncheck ${spec.label}` : `Check off ${spec.label}`}
                      className={cn(
                        'mt-0.5 h-[18px] w-[18px] rounded-[5px] border flex items-center justify-center shrink-0 cursor-pointer transition-colors',
                        done
                          ? 'bg-amber-500 border-amber-500 text-black'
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

                  <div className="flex items-center gap-1.5 shrink-0 flex-wrap pl-7 sm:pl-0">
                    <Button variant="secondary" size="xs" disabled={isBusy} onClick={() => attachNative(spec.key)}>
                      {spec.accept === 'folder' ? <FolderOpen className="h-3 w-3" /> : <Upload className="h-3 w-3" />}
                      {spec.uploadLabel}
                    </Button>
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
      </div>

      {/* SECTION 2: POST-RECORD PIPELINE HANDOFF (Editing & Animations -> Packaging -> Scheduled -> Published) */}
      <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] overflow-hidden">
        <div className="px-4 py-3 border-b border-[var(--border)] bg-[var(--surface-subtle)]/60">
          <h2 className="text-[13px] font-semibold text-[var(--ink)]">After Recording · ClipCutter Pipeline</h2>
          <p className="text-[11.5px] text-[var(--ink-secondary)] mt-0.5">
            Continue in ClipCutter after recording: <strong>Editing &amp; Animations</strong> → <strong>Packaging</strong> (Titles &amp; Thumbnails) → <strong>Scheduled</strong> → <strong>Published</strong>.
          </p>
        </div>

        <div className="p-3.5 space-y-3">
          {/* Step 4 (Featured Full-Width Row): Editing & Animations — Inline Raw Video + Rough Cut Launcher */}
          <div className={cn(
            'min-w-0 overflow-hidden rounded-[10px] border p-3.5 space-y-3',
            st === 'editing' || st === 'ready_to_record'
              ? 'border-violet-500/45 bg-violet-500/[0.05]'
              : 'border-[var(--border)] bg-[var(--surface-subtle)]/50'
          )}>
            <div className="flex items-start justify-between gap-2.5 flex-wrap">
              <div className="space-y-0.5 min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="h-2 w-2 rounded-full bg-violet-500 shrink-0" />
                  <span className="text-[13px] font-semibold text-[var(--ink)]">4. Editing &amp; Animations</span>
                  {phase3Path ? (
                    <span
                      title={phase3Path}
                      className="inline-flex items-center gap-1 rounded-full border border-emerald-500/35 bg-emerald-500/10 px-2 py-0.5 text-[10.5px] font-medium text-emerald-400 max-w-[260px]"
                    >
                      <Check className="h-2.5 w-2.5 shrink-0" />
                      <span className="truncate">Phase 3: {phase3Label}</span>
                    </span>
                  ) : (
                    <span className="inline-flex items-center rounded-full border border-[var(--border)] bg-[var(--surface)] px-2 py-0.5 text-[10.5px] text-[var(--ink-muted)]">
                      No Phase 3 folder linked yet
                    </span>
                  )}
                </div>
                <p className="text-[11.5px] text-[var(--ink-secondary)]">
                  {hasRoughcut && !showNewCutForm
                    ? 'Connected to Rough Cut Studio — reopen your timeline, Remotion animations & DaVinci Resolve export.'
                    : 'Upload your raw recording here — your linked Phase 3 folder & script attach automatically when you start Rough Cut.'}
                </p>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                {hasRoughcut && (
                  <Button
                    variant="ghost"
                    size="xs"
                    onClick={() => setShowNewCutForm((v) => !v)}
                    title="Attach a new recording to re-run Rough Cut for this card"
                  >
                    {showNewCutForm ? 'Back to Active Cut' : 'New Recording'}
                  </Button>
                )}
                {onOpenRoughcutStudio && (
                  <Button
                    variant="ghost"
                    size="xs"
                    onClick={() => onOpenRoughcutStudio(project)}
                    title="Open Rough Cut tab pre-filled with this card's Phase 3 folder"
                  >
                    Rough Cut Tab
                    <ArrowRight className="h-3 w-3 shrink-0" />
                  </Button>
                )}
              </div>
            </div>

            {hasRoughcut && !showNewCutForm ? (
              <div className="flex items-center justify-between gap-3 rounded-[8px] border border-[var(--border)] bg-[var(--surface)] px-3 py-2.5 flex-wrap">
                <div className="flex items-center gap-2.5 min-w-0">
                  <Film className="h-4 w-4 text-violet-400 shrink-0" />
                  <div className="min-w-0">
                    <div className="text-[12.5px] font-medium text-[var(--ink)] truncate">
                      {rcJob?.video_filename || stagedVideoLabel || `Rough Cut #${project.roughcut_job_id}`}
                    </div>
                    <div className="text-[11px] text-[var(--ink-muted)] truncate">
                      {rcJob?.status === 'ready'
                        ? (rcJob.fcpxml_path ? 'Exported to DaVinci Resolve ✓' : 'Ready to review & animate')
                        : rcJob?.status === 'error'
                          ? 'Rough Cut error — open to retry'
                          : rcJob?.status
                            ? `${rcJob.status_message || rcJob.status}${rcJob.progress ? ` (${Math.round(rcJob.progress)}%)` : ''}`
                            : 'Linked Rough Cut job'}
                    </div>
                  </div>
                </div>
                <Button
                  variant="primary"
                  size="xs"
                  onClick={() => onOpenRoughcutJob?.(project.roughcut_job_id)}
                >
                  <Scissors className="h-3 w-3 shrink-0" />
                  Open Rough Cut Studio
                  <ArrowRight className="h-3 w-3 shrink-0" />
                </Button>
              </div>
            ) : (
              <div className="flex items-center justify-between gap-2.5 rounded-[8px] border border-[var(--border)] bg-[var(--surface)] p-2.5 flex-wrap">
                <div className="flex items-center gap-2 min-w-0 flex-1 flex-wrap">
                  {stagedVideoPath ? (
                    <div className="inline-flex items-center gap-1.5 min-w-0 max-w-[300px] rounded-[6px] border border-violet-500/35 bg-violet-500/10 px-2.5 py-1 text-[11.5px] font-mono-ui text-[var(--ink)]" title={stagedVideoPath}>
                      <Film className="h-3.5 w-3.5 text-violet-400 shrink-0" />
                      <span className="truncate">{stagedVideoLabel}</span>
                    </div>
                  ) : (
                    <span className="text-[11.5px] text-[var(--ink-muted)] pl-1">
                      Drop a raw video on this card or click Upload Raw Video
                    </span>
                  )}
                  <Button
                    variant="secondary"
                    size="xs"
                    disabled={busyKey === 'raw_video' || startingRoughcut}
                    onClick={stageRawVideoNative}
                  >
                    {busyKey === 'raw_video' ? <Loader2 className="h-3 w-3 animate-spin shrink-0" /> : <Upload className="h-3 w-3 shrink-0" />}
                    {stagedVideoPath ? 'Change Video' : 'Upload Raw Video'}
                  </Button>
                </div>

                <div className="flex items-center gap-2 shrink-0 flex-wrap">
                  <Select
                    value={rcSyncMs}
                    onChange={(e) => setRcSyncMs(e.target.value)}
                    className="h-7 text-[11px] font-mono-ui"
                  >
                    <option value="300">+300ms (StreamYard)</option>
                    <option value="333">+333ms (+10f)</option>
                    <option value="267">+267ms (+8f)</option>
                    <option value="0">0ms (No shift)</option>
                  </Select>
                  <Button
                    variant="primary"
                    size="xs"
                    disabled={startingRoughcut || busyKey === 'raw_video'}
                    onClick={() => {
                      if (!stagedVideoPath) {
                        stageRawVideoNative()
                        return
                      }
                      setShowNewCutForm(false)
                      onStartRoughcut?.(stagedVideoPath, parseInt(rcSyncMs, 10) || 300)
                    }}
                    title={stagedVideoPath ? 'Start Rough Cut with this raw video + card Phase 3 folder' : 'Select your raw recording first'}
                  >
                    {startingRoughcut ? <Loader2 className="h-3 w-3 animate-spin shrink-0" /> : <Scissors className="h-3 w-3 shrink-0" />}
                    <span>{startingRoughcut ? 'Starting…' : 'Analyze & Build Rough Cut'}</span>
                    <ArrowRight className="h-3 w-3 shrink-0" />
                  </Button>
                </div>
              </div>
            )}
          </div>

          {/* Steps 5–7 (Clean 3-Column Row): Packaging -> Scheduled -> Published */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">

          {/* Step 5: Packaging — Titles & Thumbnails */}
          <div className={cn(
            'min-w-0 overflow-hidden rounded-[10px] border p-3.5 flex flex-col justify-between gap-3',
            st === 'packaging' ? 'border-rose-500/50 bg-rose-500/[0.06]' : 'border-[var(--border)] bg-[var(--surface-subtle)]/50'
          )}>
            <div className="space-y-1 min-w-0">
              <div className="flex items-center gap-1.5 min-w-0">
                <span className="h-2 w-2 rounded-full bg-rose-500 shrink-0" />
                <span className="text-[12.5px] font-semibold text-[var(--ink)] truncate">5. Packaging</span>
              </div>
              <p className="text-[11.5px] text-[var(--ink-secondary)] leading-relaxed">
                {hasTitles
                  ? 'Titles & description ready — compare LLMs or polish your thumbnail.'
                  : 'Titles, thumbnails & YouTube description — race Claude, Gemini & ChatGPT.'}
              </p>
            </div>
            <div className="grid grid-cols-[1fr_auto] items-center gap-1.5 pt-1 min-w-0">
              <Button
                variant={st === 'packaging' ? 'primary' : 'secondary'}
                size="xs"
                className="w-full min-w-0"
                onClick={() => (onOpenTitleLab ? onOpenTitleLab() : onJumpStep?.(4))}
              >
                <Sparkles className="h-3 w-3 shrink-0" />
                <span className="truncate">Title Lab</span>
                <ArrowRight className="h-3 w-3 shrink-0" />
              </Button>
              <Button variant="ghost" size="xs" className="shrink-0" onClick={() => onJumpStep?.(4)}>
                Publish Kit
              </Button>
            </div>
          </div>

          {/* Step 6: Scheduled for Launch on YouTube */}
          <div className={cn(
            'min-w-0 overflow-hidden rounded-[10px] border p-3.5 flex flex-col justify-between gap-3',
            isScheduled ? 'border-teal-400/50 bg-teal-400/[0.08]' : 'border-[var(--border)] bg-[var(--surface-subtle)]/50'
          )}>
            <div className="space-y-1 min-w-0">
              <div className="flex items-center gap-1.5 min-w-0">
                <span className="h-2 w-2 rounded-full bg-teal-400 shrink-0" />
                <span className="text-[12.5px] font-semibold text-[var(--ink)] truncate">6. Scheduled</span>
              </div>
              <p className="text-[11.5px] text-[var(--ink-secondary)] leading-relaxed">
                {isScheduled
                  ? 'All done & scheduled on YouTube — waiting for launch day!'
                  : 'Everything finished & uploaded — scheduled for launch on YouTube.'}
              </p>
            </div>
            <div className="flex items-center gap-1.5 pt-1 min-w-0">
              {isScheduled ? (
                <div className="h-7 w-full rounded-[6px] border border-teal-400/35 bg-teal-400/12 inline-flex items-center justify-center gap-1.5 text-[11.5px] font-semibold text-teal-300">
                  <CalendarCheck className="h-3.5 w-3.5 shrink-0" />
                  <span className="truncate">Scheduled on YT</span>
                </div>
              ) : (
                <Button
                  variant={st === 'packaging' ? 'primary' : 'secondary'}
                  size="xs"
                  className="w-full min-w-0"
                  disabled={isPublished}
                  onClick={() => onMarkScheduled?.()}
                >
                  <CalendarCheck className="h-3 w-3 shrink-0" />
                  <span className="truncate">{isPublished ? 'Already Live' : 'Mark Scheduled'}</span>
                </Button>
              )}
            </div>
          </div>

          {/* Step 7: Published */}
          <div className={cn(
            'min-w-0 overflow-hidden rounded-[10px] border p-3.5 flex flex-col justify-between gap-3',
            isPublished ? 'border-emerald-500/50 bg-emerald-500/[0.08]' : 'border-[var(--border)] bg-[var(--surface-subtle)]/50'
          )}>
            <div className="space-y-1 min-w-0">
              <div className="flex items-center gap-1.5 min-w-0">
                <span className="h-2 w-2 rounded-full bg-emerald-500 shrink-0" />
                <span className="text-[12.5px] font-semibold text-[var(--ink)] truncate">7. Published</span>
              </div>
              <p className="text-[11.5px] text-[var(--ink-secondary)] leading-relaxed">
                {isPublished
                  ? 'Shipped! Hidden from active queues and Title Lab automatically.'
                  : 'Once live on YouTube, mark Published to clear active queues.'}
              </p>
            </div>
            <div className="flex items-center gap-1.5 pt-1 min-w-0">
              {isPublished ? (
                <div className="h-7 w-full rounded-[6px] border border-emerald-500/30 bg-emerald-500/10 inline-flex items-center justify-center gap-1.5 text-[11.5px] font-semibold text-emerald-400">
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                  <span className="truncate">Live on YouTube</span>
                </div>
              ) : (
                <Button variant={isScheduled ? 'primary' : 'secondary'} size="xs" className="w-full min-w-0" onClick={() => onMarkPublished?.()}>
                  <Check className="h-3 w-3 shrink-0" />
                  <span className="truncate">Mark Published</span>
                </Button>
              )}
            </div>
          </div>
          </div>
        </div>
      </div>
    </div>
  )
}
