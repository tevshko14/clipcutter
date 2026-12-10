import React, { useState, useRef, useMemo } from 'react'
import {
  Archive,
  Calendar as CalendarIcon,
  Check,
  CheckCircle2,
  ChevronDown,
  FileText,
  FolderOpen,
  HardDrive,
  Loader2,
  Plus,
  RefreshCw,
  Scissors,
  Search,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { Button, Input, Select, Tag } from '@/components/ui/primitives'
import { StagePillSelect } from '@/components/ui/StagePillSelect'
import { TickerBadge } from '@/components/ui/TickerBadge'
import { KalshiAdToggle } from '@/components/ui/KalshiAdBadge'
import {
  ALL_STAGE_OPTIONS,
  KANBAN_ACTIVE_STAGES,
  formatPrettyDate,
  getPreprodProgress,
  getStageMeta,
  isPostRecordStage,
  stageDisplayLabel,
} from '@/lib/stages'

export { ALL_STAGE_OPTIONS, KANBAN_ACTIVE_STAGES, stageDisplayLabel }

export function stageBadgeTone(stage) {
  return getStageMeta(stage).tone
}

export function KanbanBoard({
  projects = [],
  unlinkedRoughcuts = [],
  embeddedInStudio = false,
  onOpenCard,
  onChangeStage,
  onToggleKalshiAd,
  onDeleteProject,
  onOpenNewVideo,
  onSyncDisk,
  onOpenFolder,
  onPromoteRoughcut,
  onRoughcutStage,
  onOpenScriptPdf,
  openingPdfId = '',
  onFreeCache,
  onSwitchToSplit,
}) {
  const [query, setQuery] = useState('')
  const [tagFilter, setTagFilter] = useState('')
  const [kalshiOnly, setKalshiOnly] = useState(false)
  const [showClosed, setShowClosed] = useState(false)
  const [confirmDeleteId, setConfirmDeleteId] = useState('')

  React.useEffect(() => {
    if (!confirmDeleteId) return
    const t = setTimeout(() => setConfirmDeleteId(''), 4000)
    return () => clearTimeout(t)
  }, [confirmDeleteId])

  // WKWebView-safe pointer drag-and-drop between Kanban columns
  const [dragState, setDragState] = useState(null) // { proj, x, y }
  const [dropStage, setDropStage] = useState('')
  const pendingRef = useRef(null)
  const activeRef = useRef(null)
  const justDraggedRef = useRef(false)

  const allTags = useMemo(() => {
    const s = new Set()
    projects.forEach((p) => (p.tags || []).forEach((t) => s.add(t)))
    return Array.from(s).sort()
  }, [projects])

  const kalshiTotalCount = useMemo(
    () => projects.filter((p) => p.stage !== 'archived' && p.kalshi_ad).length,
    [projects]
  )

  const filteredProjects = useMemo(() => {
    const q = query.trim().toLowerCase()
    return projects.filter((p) => {
      if (tagFilter && !(p.tags || []).includes(tagFilter)) return false
      if (kalshiOnly && !p.kalshi_ad) return false
      if (q) {
        const hay = `${p.ticker || ''} ${p.title || ''} ${p.pitch_text || ''} ${(p.tags || []).join(' ')}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [projects, query, tagFilter, kalshiOnly])

  const closedProjects = useMemo(
    () => filteredProjects.filter((p) => p.stage === 'published' || p.stage === 'archived'),
    [filteredProjects]
  )
  const activeCount = filteredProjects.length - closedProjects.length

  function startPointerDrag(e, proj) {
    if (e.button !== 0) return
    if (e.target.closest('button, select, input, a')) return
    pendingRef.current = { proj, startX: e.clientX, startY: e.clientY }

    const onMove = (mv) => {
      if (!activeRef.current && pendingRef.current) {
        const dx = mv.clientX - pendingRef.current.startX
        const dy = mv.clientY - pendingRef.current.startY
        if (Math.hypot(dx, dy) < 6) return
        activeRef.current = pendingRef.current.proj
        justDraggedRef.current = true
      }
      if (activeRef.current) {
        setDragState({ proj: activeRef.current, x: mv.clientX, y: mv.clientY })
        const el = document.elementFromPoint(mv.clientX, mv.clientY)
        const col = el?.closest?.('[data-kanban-stage]')
        setDropStage(col ? col.getAttribute('data-kanban-stage') : '')
      }
    }

    const onUp = (up) => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onUp)
      const dragged = activeRef.current
      pendingRef.current = null
      activeRef.current = null
      setDragState(null)
      if (dragged) {
        const el = document.elementFromPoint(up.clientX, up.clientY)
        const col = el?.closest?.('[data-kanban-stage]')
        const target = col ? col.getAttribute('data-kanban-stage') : ''
        setDropStage('')
        if (target && target !== dragged.stage) {
          onChangeStage?.(dragged.id, target)
        }
        setTimeout(() => { justDraggedRef.current = false }, 80)
      }
    }

    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onUp)
  }

  function renderCard(p) {
    const st = p.stage || 'idea'
    const meta = getStageMeta(st)
    const pre = getPreprodProgress(p)
    const prePct = Math.round((pre.done / pre.total) * 100)
    const postRecord = isPostRecordStage(st)
    const prettyDate = formatPrettyDate(p.target_date)
    const isClosed = st === 'published' || st === 'archived'
    const hasBigCache = isClosed && (p.cache_bytes || 0) > 250 * 1024 * 1024

    return (
      <div
        key={p.id}
        onPointerDown={(e) => startPointerDrag(e, p)}
        onClick={() => { if (!justDraggedRef.current) onOpenCard?.(p.id) }}
        className={cn(
          'group min-w-0 overflow-hidden rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-3 space-y-2.5 cursor-pointer select-none transition-all hover:border-[var(--border-strong)] hover:shadow-xs',
          dragState?.proj?.id === p.id && 'opacity-45'
        )}
      >
        <div className="flex items-center justify-between gap-1.5 flex-wrap min-w-0">
          <div className="flex items-center gap-1.5 min-w-0 flex-wrap">
            <TickerBadge ticker={p.ticker || 'VIDEO'} size="sm" />
            <KalshiAdToggle
              variant="card"
              checked={Boolean(p.kalshi_ad)}
              onToggle={(v) => onToggleKalshiAd?.(p.id, v)}
            />
            {prettyDate && (
              <span className="inline-flex items-center gap-1 rounded-full bg-[var(--surface-subtle)] border border-[var(--border)] px-2 py-0.5 text-[10px] font-medium text-[var(--ink-secondary)]">
                <CalendarIcon className="h-2.5 w-2.5 opacity-75 shrink-0" />
                {prettyDate}
              </span>
            )}
          </div>
          <div className="flex items-center gap-1 shrink-0">
            <StagePillSelect
              value={st}
              onChange={(nextStage) => onChangeStage?.(p.id, nextStage)}
              variant="compact"
              title="Move stage"
            />
            {confirmDeleteId === p.id ? (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  setConfirmDeleteId('')
                  onDeleteProject?.(p.id, true)
                }}
                title="Click again to permanently delete card"
                className="h-5 px-1.5 inline-flex items-center justify-center rounded bg-rose-600 text-white text-[10px] font-semibold hover:bg-rose-500 cursor-pointer shrink-0 transition-colors"
              >
                Delete?
              </button>
            ) : (
              <button
                type="button"
                onClick={(e) => { e.stopPropagation(); setConfirmDeleteId(p.id) }}
                title="Delete card"
                className="opacity-45 group-hover:opacity-100 h-5 w-5 inline-flex items-center justify-center rounded hover:bg-rose-500/15 text-[var(--ink-muted)] hover:text-rose-400 cursor-pointer transition-opacity"
              >
                <Trash2 className="h-3 w-3" />
              </button>
            )}
          </div>
        </div>

        <div className="space-y-1">
          <div className="text-[12.5px] font-medium text-[var(--ink)] leading-snug line-clamp-2">
            {p.title || p.ticker || 'Untitled Video'}
          </div>
          {(p.pitch_text || '').trim() && (
            <div className="text-[11px] text-[var(--ink-muted)] leading-snug line-clamp-2 break-words">
              {p.pitch_text.trim()}
            </div>
          )}
        </div>

        {/* Pre-Prod Checklist Bar (Idea -> Ready to Record) OR Post-Record Pipeline Status */}
        {postRecord ? (
          <div className="flex items-center justify-between gap-2 text-[10.5px] text-[var(--ink-secondary)]">
            <span className="inline-flex items-center gap-1.5">
              <span className={cn('h-1.5 w-1.5 rounded-full', meta.dot)} />
              {st === 'editing'
                ? 'Editing & Animations'
                : st === 'packaging'
                  ? 'Titles & Thumbnails'
                  : st === 'scheduled'
                    ? 'Scheduled on YouTube'
                    : st === 'published'
                      ? 'Published on YouTube'
                      : 'Archived'}
            </span>
          </div>
        ) : (
          <div className="space-y-1">
            <div className="flex items-center justify-between text-[10px] font-mono-ui text-[var(--ink-muted)]">
              <span>Pre-Prod {pre.done}/{pre.total}</span>
              <span>{pre.done >= pre.total ? 'Ready to Record' : `${prePct}%`}</span>
            </div>
            <div className="h-1.5 w-full rounded-full bg-[var(--surface-subtle)] overflow-hidden">
              <div
                className={cn('h-full rounded-full transition-all', pre.done >= pre.total ? 'bg-amber-500' : meta.bar)}
                style={{ width: `${prePct}%` }}
              />
            </div>
          </div>
        )}

        {/* Tags & Quick Metadata */}
        {((p.tags || []).length > 0 || p.script_stats?.word_count || p.visuals_summary?.rendered_count) && (
          <div className="flex flex-wrap gap-1 pt-0.5">
            {(p.tags || []).slice(0, 3).map((t) => (
              <span key={t} className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--ink-secondary)]">
                {t}
              </span>
            ))}
            {p.script_stats?.word_count ? (
              <span className="font-mono-ui text-[10px] text-[var(--ink-muted)] px-1 py-0.5">{p.script_stats.word_count}w</span>
            ) : null}
            {p.visuals_summary?.rendered_count ? (
              <span className="font-mono-ui text-[10px] text-[var(--ink-muted)] px-1 py-0.5">{p.visuals_summary.rendered_count} slides</span>
            ) : null}
          </div>
        )}

        {/* 1-Click Open Script PDF when ready to record or script/Phase 3 attached */}
        {(p.has_script_source || p.pdf_path || p.script_text || p.folder_path) && onOpenScriptPdf && !isClosed && (
          <Button
            variant={st === 'ready_to_record' ? 'primary' : 'secondary'}
            size="xs"
            className="w-full"
            disabled={openingPdfId === p.id}
            onClick={(e) => { e.stopPropagation(); onOpenScriptPdf(p.id) }}
            title="Open Recording Script PDF (pulls from Phase 3 folder automatically if needed)"
          >
            {openingPdfId === p.id ? <Loader2 className="h-3 w-3 animate-spin" /> : <FileText className="h-3 w-3" />}
            Open Script PDF
          </Button>
        )}

        {/* Post-Publish Manual Disk Space Cleanup Hint */}
        {hasBigCache && p.roughcut_job_id && (
          <div className="pt-1.5 border-t border-[var(--border)] flex items-center justify-between gap-2">
            <span className="font-mono-ui text-[10px] text-[var(--ink-muted)] flex items-center gap-1">
              <HardDrive className="h-3 w-3" /> {p.cache_label} cache
            </span>
            <Button
              variant="secondary"
              size="xs"
              onClick={(e) => { e.stopPropagation(); onFreeCache?.(p.roughcut_job_id, p.cache_label) }}
            >
              Free {p.cache_label}
            </Button>
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="flex h-full flex-col overflow-hidden bg-[var(--bg)]">
      {/* Top Board Toolbar */}
      <header
        className={cn(
          'flex shrink-0 items-center justify-between gap-3 border-b border-[var(--border)] px-5 flex-wrap',
          embeddedInStudio ? 'bg-[var(--surface)]/75 py-2.5' : 'bg-[var(--surface)] py-3'
        )}
      >
        <div className="flex items-center gap-2.5 flex-wrap">
          {embeddedInStudio ? (
            <>
              <Tag tone="ok">{activeCount} Active</Tag>
              <Tag tone="default">{closedProjects.length} Published / Archived</Tag>
              <span className="hidden md:inline text-[11.5px] text-[var(--ink-muted)]">
                Drag cards between stages or click any card to upload ChatGPT docs/folders or generate inside ClipCutter
              </span>
            </>
          ) : (
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-[15px] font-semibold tracking-[-0.015em] text-[var(--ink)]">Video Production Board</h1>
                <Tag tone="ok">{activeCount} Active</Tag>
                <Tag tone="default">{closedProjects.length} Published / Archived</Tag>
              </div>
              <p className="text-[11.5px] text-[var(--ink-secondary)]">
                Drag cards across stages or open any card to upload ChatGPT docs/folders or generate inside ClipCutter.
              </p>
            </div>
          )}
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <div className="relative">
            <Search className="h-3.5 w-3.5 text-[var(--ink-muted)] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter ticker, title, tag…"
              className="h-7 pl-8 text-[12px] w-[180px]"
            />
          </div>
          {allTags.length > 0 && (
            <Select
              value={tagFilter}
              onChange={(e) => setTagFilter(e.target.value)}
              className="h-7 text-[11.5px]"
            >
              <option value="">All Tags</option>
              {allTags.map((t) => <option key={t} value={t}>#{t}</option>)}
            </Select>
          )}
          <Button variant={showClosed ? 'primary' : 'secondary'} size="xs" onClick={() => setShowClosed((v) => !v)}>
            <CheckCircle2 className="h-3.5 w-3.5" />
            Published ({closedProjects.length})
          </Button>
          <button
            type="button"
            onClick={() => setKalshiOnly((v) => !v)}
            title={kalshiOnly ? 'Showing Kalshi Ad cards only — click to show all' : 'Filter to cards with Kalshi Ad'}
            className={cn(
              'inline-flex items-center gap-1.5 h-7 rounded-[7px] border px-2 text-[11.5px] font-semibold cursor-pointer transition-colors whitespace-nowrap',
              kalshiOnly
                ? 'border-[#00D285] bg-[#00D285] text-[#041A11]'
                : 'border-[#00D285]/45 bg-[#00D285]/12 text-[#00D285] hover:bg-[#00D285]/20'
            )}
          >
            <span
              className={cn(
                'inline-flex h-4 w-4 items-center justify-center rounded-[4px] font-black text-[10px] leading-none',
                kalshiOnly ? 'bg-[#041A11] text-[#00D285]' : 'bg-[#00D285] text-[#041A11]'
              )}
            >
              K
            </span>
            <span>Kalshi ({kalshiTotalCount})</span>
          </button>
          <Button variant="ghost" size="xs" onClick={onSwitchToSplit} title="Switch to classic Split List view">
            Split View
          </Button>
          {!embeddedInStudio && (
            <>
              <Button variant="ghost" size="icon-xs" onClick={() => onOpenFolder?.('')} title="Open Production Folder">
                <FolderOpen className="h-3.5 w-3.5" />
              </Button>
              <Button variant="ghost" size="icon-xs" onClick={() => onSyncDisk?.()} title="Sync Production Folder">
                <RefreshCw className="h-3.5 w-3.5" />
              </Button>
              <Button variant="primary" size="xs" onClick={() => onOpenNewVideo?.('card')}>
                <Plus className="h-3.5 w-3.5" /> New Card
              </Button>
            </>
          )}
        </div>
      </header>

      {/* Main Kanban Columns */}
      <div className="flex-1 overflow-auto p-5 space-y-5">
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-3 min-h-[420px]">
          {KANBAN_ACTIVE_STAGES.map((col) => {
            const colProjects = filteredProjects.filter((p) => (p.stage || 'idea') === col.id)
            const colRoughcuts = unlinkedRoughcuts.filter((r) => (r.stage || 'editing') === col.id)
            const isOver = dropStage === col.id
            return (
              <div
                key={col.id}
                data-kanban-stage={col.id}
                className={cn(
                  'rounded-[12px] border bg-[var(--surface-subtle)]/70 flex flex-col min-h-[340px] transition-colors',
                  isOver ? 'border-[var(--ink)] bg-[var(--surface-active)]/40 ring-1 ring-[var(--ink)]/30' : 'border-[var(--border)]'
                )}
              >
                <div className="px-3 py-2.5 border-b border-[var(--border)] flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className={cn('h-2 w-2 rounded-full shrink-0', col.dot)} />
                    <span className="text-[12px] font-semibold text-[var(--ink)] truncate">{col.label}</span>
                  </div>
                  <span className="font-mono-ui text-[11px] text-[var(--ink-muted)]">
                    {colProjects.length + colRoughcuts.length}
                  </span>
                </div>

                <div className="p-2.5 space-y-2.5 flex-1">
                  {colProjects.map((p) => renderCard(p))}

                  {/* Standalone Rough Cut Recordings (can be promoted to full card or marked Published/Archived) */}
                  {colRoughcuts.map((rc) => (
                    <div
                      key={`rc_${rc.id}`}
                      className="rounded-[10px] border border-dashed border-[var(--border-strong)] bg-[var(--surface)] p-3 space-y-2"
                    >
                      <div className="flex items-center justify-between gap-1.5">
                        <span className="flex items-center gap-1 font-mono-ui text-[10px] font-semibold text-[var(--ink-secondary)]">
                          <Scissors className="h-3 w-3" /> {rc.ticker || 'RAW'} · {rc.runtime_min || 0}m
                        </span>
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => onRoughcutStage?.(rc.id, 'published')}
                            title="Mark Published"
                            className="h-5 w-5 inline-flex items-center justify-center rounded hover:bg-emerald-500/15 text-[var(--ink-muted)] hover:text-emerald-500 cursor-pointer"
                          >
                            <Check className="h-3 w-3" />
                          </button>
                          <button
                            type="button"
                            onClick={() => onRoughcutStage?.(rc.id, 'archived')}
                            title="Archive recording"
                            className="h-5 w-5 inline-flex items-center justify-center rounded hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] hover:text-amber-500 cursor-pointer"
                          >
                            <Archive className="h-3 w-3" />
                          </button>
                        </div>
                      </div>
                      <div className="text-[12px] font-medium text-[var(--ink)] truncate" title={rc.filename}>{rc.filename}</div>
                      {rc.hook_preview && (
                        <div className="text-[10.5px] text-[var(--ink-secondary)] line-clamp-2">“{rc.hook_preview}”</div>
                      )}
                      <Button variant="secondary" size="xs" className="w-full" onClick={() => onPromoteRoughcut?.(rc.id)}>
                        <Sparkles className="h-3 w-3" /> Open as Video Card
                      </Button>
                    </div>
                  ))}

                  {colProjects.length === 0 && colRoughcuts.length === 0 && (
                    <div className="py-8 text-center text-[11px] text-[var(--ink-muted)]">
                      Drop card here
                    </div>
                  )}
                </div>
              </div>
            )
          })}
        </div>

        {/* Published & Archived Drawer */}
        {showClosed && (
          <div
            data-kanban-stage="published"
            className={cn(
              'rounded-[12px] border p-4 space-y-3',
              dropStage === 'published' ? 'border-emerald-500 bg-emerald-500/10' : 'border-[var(--border)] bg-[var(--surface-subtle)]/60'
            )}
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-emerald-500" />
                <span className="text-[13px] font-semibold text-[var(--ink)]">Published &amp; Archived ({closedProjects.length})</span>
                <span className="text-[11.5px] text-[var(--ink-muted)]">Hidden from Title Lab &amp; active queues automatically</span>
              </div>
            </div>
            {closedProjects.length === 0 ? (
              <div className="text-[12px] text-[var(--ink-muted)] py-3">No published or archived cards match your filter.</div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
                {closedProjects.map((p) => renderCard(p))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Floating Drag Ghost */}
      {dragState && (
        <div
          className="fixed z-50 pointer-events-none rounded-[9px] border border-[var(--ink)] bg-[var(--surface)] px-3 py-2 text-[12px] max-w-[240px] shadow-lg"
          style={{ left: dragState.x + 12, top: dragState.y + 12 }}
        >
          <div className="font-mono-ui text-[10px] font-semibold text-[var(--ink)]">{dragState.proj.ticker || 'VIDEO'}</div>
          <div className="text-[11.5px] text-[var(--ink-secondary)] truncate">{dragState.proj.title || ''}</div>
        </div>
      )}
    </div>
  )
}
