import React, { useState, useRef, useMemo } from 'react'
import {
  Archive,
  Calendar as CalendarIcon,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  FileText,
  Loader2,
  Plus,
  RefreshCw,
  Scissors,
  Search,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { Button, Input, Select, StatusDot } from '@/components/ui/primitives'
import { StagePillSelect } from '@/components/ui/StagePillSelect'
import { TickerBadge } from '@/components/ui/TickerBadge'
import {
  ALL_STAGE_OPTIONS,
  KANBAN_ACTIVE_STAGES,
  STAGE_META,
  formatPrettyDate,
  getPreprodProgress,
  getStageMeta,
  isPostRecordStage,
  stagePillStyle,
  stageShortLabel,
} from '@/lib/stages'

const PRIME_WEEKDAYS = new Set([2, 4, 6, 0]) // Tue, Thu, Sat, Sun (JS getDay(): 0=Sun..6=Sat)
const DAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

function isoFromDate(d) {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

function buildWeekDays(weekOffset = 0) {
  const now = new Date()
  const todayIso = isoFromDate(now)
  const dayOfWeek = now.getDay() // 0=Sun, 1=Mon..6=Sat
  const diffToMon = (dayOfWeek === 0 ? -6 : 1 - dayOfWeek) + weekOffset * 7
  const mon = new Date(now.getFullYear(), now.getMonth(), now.getDate() + diffToMon)
  const days = []
  for (let i = 0; i < 7; i++) {
    const dt = new Date(mon.getFullYear(), mon.getMonth(), mon.getDate() + i)
    const iso = isoFromDate(dt)
    days.push({
      iso,
      dayName: DAY_NAMES[i],
      dayNum: dt.getDate(),
      monthShort: dt.toLocaleString('en-US', { month: 'short' }),
      isToday: iso === todayIso,
      isPrime: PRIME_WEEKDAYS.has(dt.getDay()),
    })
  }
  const label = `${days[0].monthShort} ${days[0].dayNum} – ${days[6].monthShort} ${days[6].dayNum}, ${mon.getFullYear()}`
  return { days, label, todayIso }
}

function buildMonthGrid(monthOffset = 0) {
  const now = new Date()
  const todayIso = isoFromDate(now)
  const firstOfMonth = new Date(now.getFullYear(), now.getMonth() + monthOffset, 1)
  const targetYear = firstOfMonth.getFullYear()
  const targetMonth = firstOfMonth.getMonth()
  const lastOfMonth = new Date(targetYear, targetMonth + 1, 0)

  // Start on Monday on or before the 1st
  const firstDow = firstOfMonth.getDay() // 0=Sun..6=Sat
  const startDiff = firstDow === 0 ? -6 : 1 - firstDow
  const gridStart = new Date(targetYear, targetMonth, 1 + startDiff)

  // End on Sunday on or after the last day of month (35 or 42 cells)
  const lastDow = lastOfMonth.getDay()
  const endDiff = lastDow === 0 ? 0 : 7 - lastDow
  const gridEnd = new Date(targetYear, targetMonth, lastOfMonth.getDate() + endDiff)

  const days = []
  for (let dt = new Date(gridStart); dt <= gridEnd; dt = new Date(dt.getFullYear(), dt.getMonth(), dt.getDate() + 1)) {
    const iso = isoFromDate(dt)
    days.push({
      iso,
      dayName: DAY_NAMES[(dt.getDay() + 6) % 7],
      dayNum: dt.getDate(),
      monthShort: dt.toLocaleString('en-US', { month: 'short' }),
      isCurrentMonth: dt.getMonth() === targetMonth && dt.getFullYear() === targetYear,
      isToday: iso === todayIso,
      isPrime: PRIME_WEEKDAYS.has(dt.getDay()),
    })
  }
  const label = firstOfMonth.toLocaleString('en-US', { month: 'long', year: 'numeric' })
  return { days, label, todayIso }
}

function fmtNum(n) {
  if (!n) return '—'
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`
  return String(n)
}

export function WeeklyCalendarView({
  projects = [],
  unlinkedRoughcuts = [],
  dash = null,
  onOpenCard,
  onChangeStage,
  onChangeDate,
  onQuickCreateCard,
  onDeleteProject,
  onPromoteRoughcut,
  onRoughcutStage,
  onOpenScriptPdf,
  openingPdfId = '',
  onPickCsv,
}) {
  const [calMode, setCalMode] = useState(() => localStorage.getItem('cc_cal_mode_v2') || 'month') // 'month' | 'week'
  const [weekOffset, setWeekOffset] = useState(0)
  const [monthOffset, setMonthOffset] = useState(0)
  const [query, setQuery] = useState('')
  const [stageFilter, setStageFilter] = useState('')
  const [tagFilter, setTagFilter] = useState('')
  const [addingDay, setAddingDay] = useState('')
  const [addTicker, setAddTicker] = useState('')
  const [addTitle, setAddTitle] = useState('')

  // WKWebView-safe pointer drag-and-drop between days & unscheduled tray
  const [dragState, setDragState] = useState(null) // { proj, x, y }
  const [dropDay, setDropDay] = useState(null) // dayIso or '__unscheduled__'
  const pendingRef = useRef(null)
  const activeRef = useRef(null)
  const justDraggedRef = useRef(false)

  const weekData = useMemo(() => buildWeekDays(weekOffset), [weekOffset])
  const monthData = useMemo(() => buildMonthGrid(monthOffset), [monthOffset])
  const days = calMode === 'month' ? monthData.days : weekData.days
  const periodLabel = calMode === 'month' ? monthData.label : weekData.label

  function switchCalMode(next) {
    setCalMode(next)
    setAddingDay('')
    try { localStorage.setItem('cc_cal_mode_v2', next) } catch {}
  }

  const allTags = useMemo(() => {
    const s = new Set()
    projects.forEach((p) => (p.tags || []).forEach((t) => s.add(t)))
    return Array.from(s).sort()
  }, [projects])

  const filteredProjects = useMemo(() => {
    const q = query.trim().toLowerCase()
    return projects.filter((p) => {
      if (p.stage === 'archived' && stageFilter !== 'archived') return false
      if (stageFilter && (p.stage || 'idea') !== stageFilter) return false
      if (tagFilter && !(p.tags || []).includes(tagFilter)) return false
      if (q) {
        const hay = `${p.ticker || ''} ${p.title || ''} ${(p.tags || []).join(' ')}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [projects, query, stageFilter, tagFilter])

  // Cards scheduled inside the currently displayed week or month
  const cardsByDay = useMemo(() => {
    const map = {}
    days.forEach((d) => { map[d.iso] = [] })
    filteredProjects.forEach((p) => {
      const td = (p.target_date || '').slice(0, 10)
      if (td && map[td]) map[td].push(p)
    })
    return map
  }, [filteredProjects, days])

  // Active cards not scheduled on any day
  const unscheduledActive = useMemo(() => {
    return filteredProjects.filter((p) => {
      if (p.stage === 'published' || p.stage === 'archived') return false
      const td = (p.target_date || '').slice(0, 10)
      return !td
    })
  }, [filteredProjects])

  const periodDays = calMode === 'month' ? days.filter((d) => d.isCurrentMonth) : days
  const periodCardsTotal = periodDays.reduce((acc, d) => acc + (cardsByDay[d.iso]?.length || 0), 0)
  const periodPublishedTotal = periodDays.reduce(
    (acc, d) => acc + (cardsByDay[d.iso] || []).filter((p) => p.stage === 'published').length,
    0
  )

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
        const cell = el?.closest?.('[data-cal-day]')
        setDropDay(cell ? cell.getAttribute('data-cal-day') : null)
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
        const cell = el?.closest?.('[data-cal-day]')
        const target = cell ? cell.getAttribute('data-cal-day') : null
        setDropDay(null)
        if (target) {
          const nextDate = target === '__unscheduled__' ? '' : target
          if ((dragged.target_date || '') !== nextDate) {
            onChangeDate?.(dragged.id, nextDate)
          }
        }
        setTimeout(() => { justDraggedRef.current = false }, 80)
      }
    }

    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onUp)
  }

  async function submitQuickAdd(dayIso) {
    const tk = addTicker.trim().toUpperCase() || 'VIDEO'
    const ttl = addTitle.trim() || tk
    await onQuickCreateCard?.({ ticker: tk, title: ttl, target_date: dayIso, stage: 'idea' })
    setAddingDay('')
    setAddTicker('')
    setAddTitle('')
  }

  // Channel KPI stats (from Planner dashboard when available)
  const pm = dash?.post_mortem || {}
  const quotas = dash?.quotas || []
  const tier1 = quotas.find((q) => q.key === 'tier1') || { done: 0, planned: 0, max: 3 }
  const tier2 = quotas.find((q) => q.key === 'tier2') || { done: 0, planned: 0, max: 2 }
  const urgentCore = (dash?.core_pillars || []).find((c) => c.state === 'urgent' || c.state === 'below_floor')
  const topVal = (dash?.validation_cohort || []).find((v) => v.ready) || (dash?.validation_cohort || [])[0]
  const medDelta =
    pm.channel_median_views > 0
      ? Math.round(((pm.recent_median_views - pm.channel_median_views) / pm.channel_median_views) * 100)
      : 0

  function renderCalendarCard(p, showPrettyDate = false) {
    const st = p.stage || 'idea'
    const meta = getStageMeta(st)
    const pre = getPreprodProgress(p)
    const prePct = Math.round((pre.done / pre.total) * 100)
    const postRecord = isPostRecordStage(st)
    const prettyDate = showPrettyDate ? formatPrettyDate(p.target_date) : ''

    return (
      <div
        key={p.id}
        onPointerDown={(e) => startPointerDrag(e, p)}
        onClick={() => { if (!justDraggedRef.current) onOpenCard?.(p.id) }}
        className={cn(
          'group min-w-0 w-full overflow-hidden rounded-[9px] border border-[var(--border)] bg-[var(--surface)] p-2 space-y-1.5 cursor-pointer select-none transition-all hover:border-[var(--border-strong)] hover:shadow-xs',
          st === 'published' && 'opacity-85',
          dragState?.proj?.id === p.id && 'opacity-40'
        )}
      >
        {/* Row 1: Company Logo + Brand-Colored Ticker + Delete (hover) */}
        <div className="flex items-center justify-between gap-1 min-w-0">
          <TickerBadge ticker={p.ticker || 'VID'} size="sm" className="max-w-full" />
          <button
            type="button"
            onClick={(e) => { e.stopPropagation(); onDeleteProject?.(p.id) }}
            title="Remove card"
            className="hidden group-hover:inline-flex h-4 w-4 items-center justify-center rounded hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] hover:text-rose-500 cursor-pointer shrink-0"
          >
            <Trash2 className="h-2.5 w-2.5" />
          </button>
        </div>

        {/* Row 2: Dedicated Stage Tag Pill (6 distinct semantic colors, dead-center text) */}
        <StagePillSelect
          value={st}
          onChange={(nextStage) => onChangeStage?.(p.id, nextStage)}
          variant="compact"
          fullWidth
          title="Stage tag (click to change)"
        />

        {/* Row 3: Video Title */}
        <div className="text-[11.5px] font-medium text-[var(--ink)] leading-snug line-clamp-2 break-words">
          {p.title || p.ticker || 'Untitled Video'}
        </div>

        {/* Optional Pretty Date Pill (shown in Unscheduled/list contexts) */}
        {prettyDate && (
          <div className="inline-flex items-center gap-1 text-[10px] text-[var(--ink-muted)]">
            <CalendarIcon className="h-2.5 w-2.5 shrink-0" />
            <span className="truncate">{prettyDate}</span>
          </div>
        )}

        {/* Row 4: Pre-Prod Progress (0/3..3/3) OR Post-Record Flow Milestone + Tags */}
        <div className="space-y-1 min-w-0">
          {postRecord ? (
            <div className="flex items-center gap-1.5 min-w-0">
              <span className={cn('h-1.5 w-1.5 rounded-full shrink-0', meta.dot)} />
              <span className="text-[10px] text-[var(--ink-muted)] truncate">
                {st === 'editing'
                  ? 'Editing & Animations'
                  : st === 'packaging'
                    ? 'Titles & Thumbnails'
                    : st === 'scheduled'
                      ? 'Scheduled ✓'
                      : st === 'published'
                        ? 'Published ✓'
                        : 'Archived'}
              </span>
            </div>
          ) : (
            <div className="flex items-center gap-1.5 min-w-0" title={`Pre-Production checklist: ${pre.done}/${pre.total} (Brief, Script, Slides)`}>
              <div className="h-1 flex-1 min-w-0 rounded-full bg-[var(--surface-subtle)] overflow-hidden">
                <div
                  className={cn('h-full rounded-full transition-all', pre.done >= pre.total ? 'bg-amber-500' : meta.bar)}
                  style={{ width: `${prePct}%` }}
                />
              </div>
              <span className="font-mono-ui text-[9.5px] text-[var(--ink-muted)] shrink-0">
                {pre.done}/{pre.total}
              </span>
            </div>
          )}
          {(p.tags || []).length > 0 && (
            <div className="flex flex-wrap gap-1 min-w-0">
              {(p.tags || []).slice(0, 2).map((t) => (
                <span key={t} className="text-[9.5px] px-1.5 py-0.2 rounded bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--ink-muted)] truncate max-w-full">
                  #{t}
                </span>
              ))}
            </div>
          )}
          {(p.has_script_source || p.pdf_path || p.script_text || p.folder_path) && onOpenScriptPdf && st !== 'published' && st !== 'archived' && (
            <button
              type="button"
              disabled={openingPdfId === p.id}
              onClick={(e) => { e.stopPropagation(); onOpenScriptPdf(p.id) }}
              title="Open Recording Script PDF"
              className={cn(
                'mt-0.5 w-full h-6 rounded-[6px] border px-1.5 inline-flex items-center justify-center gap-1 text-[10px] font-medium leading-normal cursor-pointer transition-colors',
                st === 'ready_to_record'
                  ? 'border-amber-500/45 bg-amber-500/15 text-amber-300 hover:bg-amber-500/25'
                  : 'border-[var(--border)] bg-[var(--surface-subtle)] text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:border-[var(--border-strong)]'
              )}
            >
              {openingPdfId === p.id ? <Loader2 className="h-2.5 w-2.5 animate-spin shrink-0" /> : <FileText className="h-2.5 w-2.5 shrink-0" />}
              <span className="truncate">Script PDF</span>
            </button>
          )}
        </div>
      </div>
    )
  }

  function renderMonthChip(p) {
    const st = p.stage || 'idea'
    const meta = getStageMeta(st)
    return (
      <div
        key={p.id}
        onPointerDown={(e) => startPointerDrag(e, p)}
        onClick={() => { if (!justDraggedRef.current) onOpenCard?.(p.id) }}
        title={`${p.ticker || 'VID'} · ${meta.label} — ${p.title || ''}`}
        className={cn(
          'group/chip min-w-0 w-full overflow-hidden rounded-[6px] border px-1.5 py-1 space-y-0.5 cursor-pointer select-none transition-all hover:brightness-110',
          stagePillStyle(st),
          st === 'published' && 'opacity-85',
          dragState?.proj?.id === p.id && 'opacity-35'
        )}
      >
        <div className="flex items-center justify-between gap-1 min-w-0">
          <TickerBadge ticker={p.ticker || 'VID'} size="xs" className="max-w-[66%]" />
          <div className="flex items-center gap-1 shrink-0">
            {(p.has_script_source || p.pdf_path || p.script_text || p.folder_path) && onOpenScriptPdf && st !== 'published' && st !== 'archived' && (
              <button
                type="button"
                disabled={openingPdfId === p.id}
                onClick={(e) => { e.stopPropagation(); onOpenScriptPdf(p.id) }}
                title="Open Recording Script PDF"
                className="opacity-0 group-hover/chip:opacity-100 focus:opacity-100 h-4 w-4 inline-flex items-center justify-center rounded bg-[var(--surface)]/90 text-[var(--ink)] hover:scale-105 cursor-pointer transition-opacity"
              >
                {openingPdfId === p.id ? <Loader2 className="h-2.5 w-2.5 animate-spin" /> : <FileText className="h-2.5 w-2.5" />}
              </button>
            )}
            <span className="text-[9px] font-medium opacity-90 leading-normal">
              {st === 'published' ? 'Pub' : st === 'scheduled' ? 'Sched' : meta.shortLabel}
            </span>
          </div>
        </div>
        {p.title && p.title.toUpperCase() !== (p.ticker || '').toUpperCase() && (
          <div className="text-[10px] leading-tight truncate text-[var(--ink)]/90 font-normal">
            {p.title}
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="flex-1 min-w-0 overflow-y-auto bg-[var(--bg)]">
      {/* 4-Column Channel Health & Weekly Quota KPI Strip */}
      {dash && (
        <section className="grid grid-cols-2 lg:grid-cols-4 border-b border-[var(--border)] bg-[var(--surface)]">
          <div className="min-w-0 px-3.5 xl:px-5 py-2.5 border-r border-b lg:border-b-0 border-[var(--border)]">
            <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.06em] text-[var(--ink-muted)] whitespace-nowrap">
              <StatusDot tone={urgentCore ? 'danger' : 'ok'} />
              <span className="truncate">Tier 1 Core</span>
            </div>
            <div className="text-[17px] font-semibold tracking-[-0.02em] text-[var(--ink)] mt-0.5 tabular-nums">
              {tier1.done}{tier1.planned ? `+${tier1.planned}` : ''} / {tier1.max}
            </div>
            <div className="text-[11px] text-[var(--ink-secondary)] truncate">
              {urgentCore ? `${urgentCore.ticker} ${urgentCore.uploads_30d}/3 · ${urgentCore.days_since}d` : 'All 3 pillars on pace'}
            </div>
          </div>
          <div className="min-w-0 px-3.5 xl:px-5 py-2.5 lg:border-r border-b lg:border-b-0 border-[var(--border)]">
            <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.06em] text-[var(--ink-muted)] whitespace-nowrap">
              <StatusDot tone={topVal?.ready ? 'info' : 'ok'} />
              <span className="truncate">Tier 2 Validation</span>
            </div>
            <div className="text-[17px] font-semibold tracking-[-0.02em] text-[var(--ink)] mt-0.5 tabular-nums">
              {tier2.done}{tier2.planned ? `+${tier2.planned}` : ''} / {tier2.max}
            </div>
            <div className="text-[11px] text-[var(--ink-secondary)] truncate">
              {topVal ? `${topVal.ticker} ${topVal.tests_done}/4 · ${topVal.subs_1k}s/1k` : 'Cohort on track'}
            </div>
          </div>
          <div className="min-w-0 px-3.5 xl:px-5 py-2.5 border-r border-[var(--border)]">
            <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.06em] text-[var(--ink-muted)] whitespace-nowrap">
              <StatusDot tone={medDelta >= 0 ? 'ok' : 'warn'} />
              <span className="truncate">14d Median Views</span>
            </div>
            <div className="text-[17px] font-semibold tracking-[-0.02em] text-[var(--ink)] mt-0.5 tabular-nums">
              {fmtNum(pm.recent_median_views)}
            </div>
            <div className="text-[11px] text-[var(--ink-secondary)] truncate">
              {medDelta >= 0 ? '+' : ''}{medDelta}% vs {fmtNum(pm.channel_median_views)} 90d
            </div>
          </div>
          <div className="min-w-0 px-3.5 xl:px-5 py-2.5">
            <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.06em] text-[var(--ink-muted)] whitespace-nowrap">
              <StatusDot tone={(pm.recent_avg_ctr || 0) >= 6.0 ? 'ok' : 'warn'} />
              <span className="truncate">Recent Avg CTR</span>
            </div>
            <div className="text-[17px] font-semibold tracking-[-0.02em] text-[var(--ink)] mt-0.5 tabular-nums">
              {pm.recent_avg_ctr ? `${pm.recent_avg_ctr.toFixed(2)}%` : '—'}
            </div>
            <div className="text-[11px] text-[var(--ink-secondary)] truncate">
              Target ≥6.0% · 90d {pm.channel_avg_ctr ? `${pm.channel_avg_ctr.toFixed(2)}%` : '—'}
            </div>
          </div>
        </section>
      )}

      {/* Week / Month Navigation & Filter Toolbar */}
      <div className="flex items-center justify-between gap-2.5 px-3.5 xl:px-5 py-2 border-b border-[var(--border)] bg-[var(--surface)]/70 flex-wrap">
        <div className="flex items-center gap-2 min-w-0 flex-wrap">
          {/* Month | Week Switcher (Month default) */}
          <div className="inline-flex items-center rounded-[7px] border border-[var(--border)] bg-[var(--surface-subtle)] p-[2px] shrink-0">
            {[
              { id: 'month', label: 'Month' },
              { id: 'week', label: 'Week' },
            ].map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => switchCalMode(m.id)}
                className={cn(
                  'h-6 px-2.5 rounded-[5px] text-[11.5px] leading-normal inline-flex items-center justify-center cursor-pointer transition-colors whitespace-nowrap',
                  calMode === m.id
                    ? 'bg-[var(--surface)] text-[var(--ink)] font-semibold shadow-2xs'
                    : 'text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                )}
              >
                {m.label}
              </button>
            ))}
          </div>

          <div className="inline-flex items-center gap-0.5 rounded-[7px] border border-[var(--border)] bg-[var(--surface)] p-0.5 shrink-0">
            <Button
              variant="ghost"
              size="icon-xs"
              onClick={() => (calMode === 'month' ? setMonthOffset((m) => m - 1) : setWeekOffset((w) => w - 1))}
              title={calMode === 'month' ? 'Previous month' : 'Previous week'}
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </Button>
            <Button
              variant="ghost"
              size="xs"
              onClick={() => (calMode === 'month' ? setMonthOffset(0) : setWeekOffset(0))}
            >
              Today
            </Button>
            <Button
              variant="ghost"
              size="icon-xs"
              onClick={() => (calMode === 'month' ? setMonthOffset((m) => m + 1) : setWeekOffset((w) => w + 1))}
              title={calMode === 'month' ? 'Next month' : 'Next week'}
            >
              <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
          <span className="text-[12.5px] font-semibold text-[var(--ink)] tabular-nums whitespace-nowrap">{periodLabel}</span>
          <span className="text-[11px] text-[var(--ink-muted)] tabular-nums whitespace-nowrap">
            · {periodCardsTotal} scheduled ({periodPublishedTotal} pub)
          </span>
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          <div className="relative">
            <Search className="h-3 w-3 text-[var(--ink-muted)] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search…"
              className="h-7 pl-7 text-[11.5px] w-[116px] xl:w-[144px]"
            />
          </div>
          <Select value={stageFilter} onChange={(e) => setStageFilter(e.target.value)} className="h-7 text-[11.5px]">
            <option value="">All Stages</option>
            {ALL_STAGE_OPTIONS.map((o) => (
              <option key={o.id} value={o.id}>{o.label}</option>
            ))}
          </Select>
          {allTags.length > 0 && (
            <Select value={tagFilter} onChange={(e) => setTagFilter(e.target.value)} className="h-7 text-[11.5px]">
              <option value="">All Tags</option>
              {allTags.map((t) => <option key={t} value={t}>#{t}</option>)}
            </Select>
          )}
          <Button variant="ghost" size="xs" onClick={onPickCsv} title="Update YouTube Analytics CSV">
            <RefreshCw className="h-3 w-3" /> CSV
          </Button>
        </div>
      </div>

      {/* Main Calendar Canvas: Weekly 7-Day Strip OR Full Monthly Matrix */}
      <div className="p-3 xl:p-4 space-y-4">
        {calMode === 'week' ? (
          <div className="overflow-x-auto pb-1">
            <div className="grid grid-cols-7 gap-2 min-w-[810px]">
              {days.map((d) => {
                const dayCards = cardsByDay[d.iso] || []
                const isOver = dropDay === d.iso
                const isAdding = addingDay === d.iso
                return (
                  <div
                    key={d.iso}
                    data-cal-day={d.iso}
                    className={cn(
                      'min-w-0 overflow-hidden rounded-[11px] border flex flex-col min-h-[250px] xl:min-h-[300px] transition-colors',
                      isOver
                        ? 'border-[var(--ink)] bg-[var(--surface-active)]/50 ring-1 ring-[var(--ink)]/30'
                        : d.isToday
                          ? 'border-amber-500/45 bg-[var(--surface-subtle)]/90'
                          : 'border-[var(--border)] bg-[var(--surface-subtle)]/55'
                    )}
                  >
                    {/* Day Header */}
                    <div className="px-2 py-2 border-b border-[var(--border)] flex items-center justify-between gap-1 min-w-0">
                      <div className="flex items-center gap-1 min-w-0">
                        <span className={cn('text-[11.5px] font-semibold', d.isToday ? 'text-amber-500' : 'text-[var(--ink)]')}>
                          {d.dayName}
                        </span>
                        <span className="text-[10.5px] text-[var(--ink-muted)] whitespace-nowrap">
                          <span className="hidden xl:inline">{d.monthShort} </span>{d.dayNum}
                        </span>
                        {d.isPrime && (
                          <span className="text-[10px] text-amber-500 shrink-0" title="Prime Tentpole Release Day (+106% lift)">★</span>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() => { setAddingDay(isAdding ? '' : d.iso); setAddTicker(''); setAddTitle('') }}
                        title={`Schedule video on ${d.dayName} ${d.dayNum}`}
                        className="h-5 w-5 shrink-0 inline-flex items-center justify-center rounded hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer"
                      >
                        <Plus className="h-3.5 w-3.5" />
                      </button>
                    </div>

                    {/* Inline Quick-Add Card Form */}
                    {isAdding && (
                      <div className="p-2 border-b border-[var(--border)] bg-[var(--surface)] space-y-1.5">
                        <Input
                          value={addTicker}
                          onChange={(e) => setAddTicker(e.target.value.toUpperCase())}
                          placeholder="Ticker (NBIS)"
                          className="h-6 px-2 text-[11px] font-mono-ui uppercase"
                          autoFocus
                        />
                        <Input
                          value={addTitle}
                          onChange={(e) => setAddTitle(e.target.value)}
                          placeholder="Idea / angle…"
                          className="h-6 px-2 text-[11px]"
                          onKeyDown={(e) => { if (e.key === 'Enter') submitQuickAdd(d.iso) }}
                        />
                        <div className="flex items-center justify-end gap-1">
                          <Button variant="ghost" size="xs" onClick={() => setAddingDay('')}>Cancel</Button>
                          <Button variant="primary" size="xs" onClick={() => submitQuickAdd(d.iso)}>Add</Button>
                        </div>
                      </div>
                    )}

                    {/* Day Cards */}
                    <div className="p-1.5 space-y-1.5 flex-1 min-w-0">
                      {dayCards.map((p) => renderCalendarCard(p))}
                      {dayCards.length === 0 && !isAdding && (
                        <button
                          type="button"
                          onClick={() => { setAddingDay(d.iso); setAddTicker(''); setAddTitle('') }}
                          className="w-full py-5 px-1 text-center text-[10.5px] leading-snug text-[var(--ink-muted)] hover:text-[var(--ink-secondary)] cursor-pointer whitespace-nowrap"
                        >
                          {d.isPrime ? '★ Prime · +' : '+ Add'}
                        </button>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        ) : (
          <div className="space-y-2">
            {/* Compact Stage Color Legend */}
            <div className="flex items-center justify-between gap-2 flex-wrap px-0.5 text-[10.5px] text-[var(--ink-muted)]">
              <div className="flex items-center gap-3 flex-wrap">
                {[...KANBAN_ACTIVE_STAGES, STAGE_META.published].map((st) => (
                  <span key={st.id} className="inline-flex items-center gap-1.5">
                    <span className={cn('h-2 w-2 rounded-full', st.dot)} />
                    <span>{st.shortLabel}</span>
                  </span>
                ))}
              </div>
              <span className="hidden xl:inline">Drag chips between days · Click + on any day to add · ★ Prime Tentpole</span>
            </div>

            {/* Full Monthly 7-Column Calendar Matrix */}
            <div className="overflow-x-auto pb-1">
              <div className="min-w-[760px] rounded-[11px] border border-[var(--border)] bg-[var(--surface-subtle)]/40 overflow-hidden">
                {/* Weekday Header Strip */}
                <div className="grid grid-cols-7 border-b border-[var(--border)] bg-[var(--surface)]">
                  {DAY_NAMES.map((dn, idx) => {
                    const isPrimeDow = idx === 1 || idx === 3 || idx === 5 || idx === 6
                    return (
                      <div
                        key={dn}
                        className="px-2.5 py-2 text-[11px] font-semibold text-[var(--ink-secondary)] flex items-center gap-1 border-r last:border-r-0 border-[var(--border)]"
                      >
                        <span>{dn}</span>
                        {isPrimeDow && <span className="text-[9.5px] text-amber-500" title="Prime Tentpole Day">★</span>}
                      </div>
                    )
                  })}
                </div>

                {/* Month Day Cells */}
                <div className="grid grid-cols-7">
                  {days.map((d, idx) => {
                    const dayCards = cardsByDay[d.iso] || []
                    const isOver = dropDay === d.iso
                    const isAdding = addingDay === d.iso
                    const isLastCol = (idx + 1) % 7 === 0
                    const isFirstRow = idx < 7
                    return (
                      <div
                        key={d.iso}
                        data-cal-day={d.iso}
                        className={cn(
                          'group/cell min-w-0 overflow-hidden min-h-[108px] xl:min-h-[122px] p-1.5 flex flex-col gap-1 transition-colors',
                          !isLastCol && 'border-r border-[var(--border)]',
                          !isFirstRow && 'border-t border-[var(--border)]',
                          !d.isCurrentMonth && 'bg-[var(--bg)]/65 opacity-55',
                          d.isCurrentMonth && !d.isToday && 'bg-[var(--surface-subtle)]/45 hover:bg-[var(--surface-hover)]/40',
                          d.isToday && 'bg-amber-500/[0.06] ring-1 ring-inset ring-amber-500/45',
                          isOver && 'bg-[var(--surface-active)]/70 ring-1 ring-inset ring-[var(--ink)]'
                        )}
                      >
                        {/* Cell Top Row: Date number + hover '+' quick-add */}
                        <div className="flex items-center justify-between gap-1 px-0.5">
                          <span
                            className={cn(
                              'inline-flex items-center justify-center text-[11px] font-medium tabular-nums leading-none',
                              d.isToday
                                ? 'h-5 min-w-5 px-1.5 rounded-full bg-amber-500 text-black font-bold'
                                : d.isCurrentMonth
                                  ? 'text-[var(--ink)]'
                                  : 'text-[var(--ink-muted)]'
                            )}
                          >
                            {d.dayNum === 1 || !d.isCurrentMonth ? `${d.monthShort} ${d.dayNum}` : d.dayNum}
                          </span>
                          <button
                            type="button"
                            onClick={() => { setAddingDay(isAdding ? '' : d.iso); setAddTicker(''); setAddTitle('') }}
                            title={`Schedule video on ${d.monthShort} ${d.dayNum}`}
                            className="opacity-0 group-hover/cell:opacity-100 focus:opacity-100 h-5 w-5 shrink-0 inline-flex items-center justify-center rounded hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer transition-opacity"
                          >
                            <Plus className="h-3 w-3" />
                          </button>
                        </div>

                        {/* Inline Quick-Add Form */}
                        {isAdding && (
                          <div className="p-1.5 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] space-y-1">
                            <Input
                              value={addTicker}
                              onChange={(e) => setAddTicker(e.target.value.toUpperCase())}
                              placeholder="Ticker"
                              className="h-6 px-1.5 text-[10.5px] font-mono-ui uppercase"
                              autoFocus
                            />
                            <Input
                              value={addTitle}
                              onChange={(e) => setAddTitle(e.target.value)}
                              placeholder="Idea…"
                              className="h-6 px-1.5 text-[10.5px]"
                              onKeyDown={(e) => { if (e.key === 'Enter') submitQuickAdd(d.iso) }}
                            />
                            <div className="flex items-center justify-end gap-1">
                              <Button variant="ghost" size="xs" onClick={() => setAddingDay('')}>✕</Button>
                              <Button variant="primary" size="xs" onClick={() => submitQuickAdd(d.iso)}>Add</Button>
                            </div>
                          </div>
                        )}

                        {/* Month Card Chips */}
                        <div className="space-y-1 flex-1 min-w-0">
                          {dayCards.map((p) => renderMonthChip(p))}
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Unscheduled Active Cards + Standalone Rough Cut Recordings Tray */}
        <div
          data-cal-day="__unscheduled__"
          className={cn(
            'rounded-[12px] border p-4 space-y-3 transition-colors',
            dropDay === '__unscheduled__'
              ? 'border-[var(--ink)] bg-[var(--surface-active)]/40'
              : 'border-[var(--border)] bg-[var(--surface-subtle)]/50'
          )}
        >
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <div className="flex items-center gap-2">
              <span className="text-[12.5px] font-semibold text-[var(--ink)]">
                Unscheduled Active Cards &amp; Rough Cuts ({unscheduledActive.length + unlinkedRoughcuts.length})
              </span>
              <span className="text-[11px] text-[var(--ink-muted)]">
                Drag any card up onto a day to schedule it, or drop scheduled cards here to unschedule
              </span>
            </div>
          </div>

          {unscheduledActive.length === 0 && unlinkedRoughcuts.length === 0 ? (
            <div className="text-[12px] text-[var(--ink-muted)] py-1">
              All active video cards are scheduled on your calendar! Click <strong>+</strong> on any day or <strong>+ New Video</strong> to add more.
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-5 gap-2.5">
              {unscheduledActive.map((p) => renderCalendarCard(p, true))}

              {unlinkedRoughcuts.map((rc) => (
                <div
                  key={`rc_${rc.id}`}
                  className="rounded-[9px] border border-dashed border-[var(--border-strong)] bg-[var(--surface)] p-2.5 space-y-2"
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
                  <Button variant="secondary" size="xs" className="w-full" onClick={() => onPromoteRoughcut?.(rc.id)}>
                    <Sparkles className="h-3 w-3" /> Promote to Calendar Card
                  </Button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Floating Drag Ghost */}
      {dragState && (
        <div
          className="fixed z-50 pointer-events-none rounded-[9px] border border-[var(--ink)] bg-[var(--surface)] px-3 py-2 text-[12px] max-w-[230px] shadow-lg"
          style={{ left: dragState.x + 12, top: dragState.y + 12 }}
        >
          <div className="flex items-center gap-1.5">
            <span className="font-mono-ui text-[10px] font-semibold text-[var(--ink)]">{dragState.proj.ticker || 'VID'}</span>
            <span className="text-[10px] text-[var(--ink-muted)]">{stageShortLabel(dragState.proj.stage)}</span>
          </div>
          <div className="text-[11.5px] text-[var(--ink-secondary)] truncate">{dragState.proj.title || ''}</div>
        </div>
      )}
    </div>
  )
}
