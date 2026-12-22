import React, { useState } from 'react'
import {
  Check,
  ExternalLink,
  FileText,
  FolderOpen,
  Link2,
  Loader2,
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
    label: 'Notes and angle',
    hint: 'Upload your research, paste a link, or have ClipCutter suggest three angles.',
    accept: 'doc',
    uploadLabel: 'Upload notes',
    genLabel: 'Suggest angles',
    stepTab: 1,
  },
  {
    key: 'script',
    label: 'Script',
    hint: 'Upload your script, link a Google Doc, or write it here.',
    accept: 'script',
    uploadLabel: 'Upload script',
    genLabel: 'Write it here',
    stepTab: 2,
  },
  {
    key: 'visuals',
    label: 'Slides',
    hint: 'Choose your Phase 3 folder from ChatGPT, paste a Drive link, or make slides here.',
    accept: 'folder',
    uploadLabel: 'Choose folder',
    genLabel: 'Make slides',
    stepTab: 2,
  },
]

export function StageChecklistBar({
  project,
  onProjectUpdated,
  onJumpStep,
  onOpenScriptPdf,
  openingPdf = false,
}) {
  const [busyKey, setBusyKey] = useState('')
  const [linkKey, setLinkKey] = useState('')
  const [linkVal, setLinkVal] = useState('')

  if (!project) return null
  const checklist = project.checklist || {}
  const doneCount = PREPROD_ITEMS.filter((spec) => checklist[spec.key]?.done).length
  const totalCount = PREPROD_ITEMS.length
  const st = project.stage || 'idea'
  const hasScriptSource = Boolean(
    project.has_script_source || project.pdf_path || project.script_text || project.folder_path || checklist.script?.path_or_url
  )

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

  return (
    <div className="space-y-4">
      <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] overflow-hidden">
        <div className="flex items-center justify-between gap-3 px-4 py-3 border-b border-[var(--border)] bg-[var(--surface-subtle)]/60 flex-wrap">
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-[13.5px] font-semibold text-[var(--ink)]">Before you record</h2>
              <Tag tone={doneCount === totalCount ? 'ok' : 'warn'}>
                {doneCount === totalCount ? 'Ready to record' : `${doneCount} of ${totalCount} done`}
              </Tag>
            </div>
          </div>
          <div className="flex items-center gap-2.5 shrink-0 flex-wrap">
            {hasScriptSource && onOpenScriptPdf && (
              <Button
                variant={st === 'ready_to_record' ? 'primary' : 'secondary'}
                size="xs"
                disabled={openingPdf}
                onClick={() => onOpenScriptPdf()}
                title="Open the script to record from"
              >
                {openingPdf ? <Loader2 className="h-3 w-3 animate-spin" /> : <FileText className="h-3 w-3" />}
                Open script
              </Button>
            )}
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
                          {spec.label}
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
                            {item.source === 'auto' ? 'done for you' : item.source}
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
                    <Button variant="primary" size="xs" onClick={() => attachLink(spec.key)}>Save link</Button>
                    <Button variant="ghost" size="xs" onClick={() => setLinkKey('')}>Cancel</Button>
                  </div>
                )}
              </div>
            )
          })}
        </div>
      </div>

    </div>
  )
}
