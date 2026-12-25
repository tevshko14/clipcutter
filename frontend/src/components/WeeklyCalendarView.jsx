import React, { useState, useRef, useMemo } from 'react'
import {
  Archive,
  Calendar as CalendarIcon,
  Check,
  ChevronLeft,
  ChevronRight,
  FileText,
  Loader2,
  Plus,
  RefreshCw,
  Scissors,
  Search,
  Settings,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { Button, Input, Select, StatusDot } from '@/components/ui/primitives'
import { StagePillSelect } from '@/components/ui/StagePillSelect'
import { TickerBadge } from '@/components/ui/TickerBadge'
import { realTicker } from '@/lib/ticker'
import { KalshiAdToggle } from '@/components/ui/KalshiAdBadge'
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

export const TIER_COLORS = {
  emerald: '#10B981',
  amber: '#F59E0B',
  indigo: '#6366F1',
  sky: '#0EA5E9',
  rose: '#F43F5E',
  violet: '#8B5CF6',
  slate: '#64748B',
}

export const FALLBACK_TIERS = [
  { id: 'tier1', name: 'Tier 1 · Core', color: 'emerald', weekly_target: 3, tickers: ['SOFI', 'BMNR', 'NBIS'], is_catchall: false },
  { id: 'tier2', name: 'Tier 2 · Rising', color: 'amber', weekly_target: 2, tickers: ['ONDS', 'MU', 'TTWO', 'NOW', 'RKLB'], is_catchall: false },
  { id: 'tier3', name: 'Tier 3 · Wrappers', color: 'indigo', weekly_target: 1, tickers: ['5 STOCKS', 'MY BUYS', 'MACRO NEWS', 'MACRO', 'PORTFOLIO', 'CRYPTO'], is_catchall: false },
  { id: 'news', name: 'News & Exploratory', color: 'sky', weekly_target: 1, tickers: ['NVDA', 'AMZN', 'MSFT', 'TSLA', 'IREN'], is_catchall: true },
]

/** The content group a video counts toward, or null when it has no ticker and no group tag. */
export function matchProjectToTier(project, tiers) {
  const list = Array.isArray(tiers) && tiers.length ? tiers : FALLBACK_TIERS
  const tk = realTicker(project?.ticker).replace(/\s+/g, ' ')
  if (tk) {
    for (const passCatchall of [false, true]) {
      for (const t of list) {
        if (Boolean(t.is_catchall) !== passCatchall) continue
        if ((t.tickers || []).includes(tk)) return t
      }
    }
    for (const passCatchall of [false, true]) {
      for (const t of list) {
        if (Boolean(t.is_catchall) !== passCatchall) continue
        for (const entry of t.tickers || []) {
          if (entry.length >= 4 && (tk.includes(entry) || entry.includes(tk))) return t
        }
      }
    }
  }
  const tags = Array.isArray(project?.tags) ? project.tags : []
  if (tags.length) {
    const tagStr = tags.join(' ').toLowerCase()
    const tagCompact = tagStr.replace(/\s+/g, '')
    for (const t of list) {
      const tid = String(t.id || '').toLowerCase()
      const shortName = String(t.name || '').toLowerCase().split('·')[0].trim()
      if (tid && tagCompact.includes(tid)) return t
      if (shortName && tagStr.includes(shortName)) return t
    }
  }
  return tk ? list.find((t) => t.is_catchall) || list[list.length - 1] : null
}

export function WeeklyCalendarView({
  projects = [],
  unlinkedRoughcuts = [],
  dash = null,
  contentTiers = null,
  onOpenTierSettings,
  onOpenCard,
  onChangeStage,
  onChangeDate,
  onToggleKalshiAd,
  onQuickCreateCard,
  onDeleteProject,
  onPromoteRoughcut,
  onRoughcutStage,
  onOpenScriptPdf,
  openingPdfId = '',
  onUpdateNumbers,
}) {
  const [calMode, setCalMode] = useState(() => localStorage.getItem('cc_cal_mode_v2') || 'month') // 'month' | 'week'
  const [weekOffset, setWeekOffset] = useState(0)
  const [monthOffset, setMonthOffset] = useState(0)
  const [query, setQuery] = useState('')
  const [stageFilter, setStageFilter] = useState('')
  const [tagFilter, setTagFilter] = useState('')
  const [kalshiOnly, setKalshiOnly] = useState(false)
  const [addingDay, setAddingDay] = useState('')
  const [addTicker, setAddTicker] = useState('')
  const [addTitle, setAddTitle] = useState('')
  const [confirmDeleteId, setConfirmDeleteId] = useState('')

  React.useEffect(() => {
    if (!confirmDeleteId) return
    const t = setTimeout(() => setConfirmDeleteId(''), 4000)
    return () => clearTimeout(t)
  }, [confirmDeleteId])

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
      if (kalshiOnly && !p.kalshi_ad) return false
      if (q) {
        const hay = `${p.ticker || ''} ${p.title || ''} ${p.pitch_text || ''} ${(p.tags || []).join(' ')}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [projects, query, stageFilter, tagFilter, kalshiOnly])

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
  const periodDaySet = useMemo(() => new Set(periodDays.map((d) => d.iso)), [periodDays])
  const periodCardsTotal = periodDays.reduce((acc, d) => acc + (cardsByDay[d.iso]?.length || 0), 0)
  const periodPublishedTotal = periodDays.reduce(
    (acc, d) => acc + (cardsByDay[d.iso] || []).filter((p) => p.stage === 'published').length,
    0
  )
  const periodIdeasTotal = periodDays.reduce(
    (acc, d) => acc + (cardsByDay[d.iso] || []).filter((p) => (p.stage || 'idea') === 'idea').length,
    0
  )
  const noTicker = periodDays.reduce((acc, d) => acc + (cardsByDay[d.iso] || []).filter((p) => !realTicker(p.ticker)).length, 0)
  const periodKalshiTotal = useMemo(
    () =>
      projects.filter((p) => {
        if (p.stage === 'archived' || !p.kalshi_ad) return false
        const td = (p.target_date || '').slice(0, 10)
        return td && periodDaySet.has(td)
      }).length,
    [projects, periodDaySet]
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

  // Channel KPI stats + Dynamic Ticker-Driven Tier Quotas (auto-scales Weekly vs Monthly ×4)
  const pm = dash?.post_mortem || {}
  const activeTiers = useMemo(() => {
    if (Array.isArray(contentTiers) && contentTiers.length) return contentTiers
    if (Array.isArray(dash?.content_tiers) && dash.content_tiers.length) return dash.content_tiers
    return FALLBACK_TIERS
  }, [contentTiers, dash])

  const periodMultiplier = calMode === 'month' ? 4 : 1

  const tierStats = useMemo(() => {
    const daySet = new Set(periodDays.map((d) => d.iso))
    const buckets = {}
    activeTiers.forEach((t) => {
      buckets[t.id] = {
        tier: t,
        done: 0,
        planned: 0,
        ideas: 0,
        total: 0,
        target: Math.max(0, Number(t.weekly_target) || 0) * periodMultiplier,
        tickerCounts: {},
      }
    })
    projects.forEach((p) => {
      if (p.stage === 'archived') return
      const td = (p.target_date || '').slice(0, 10)
      if (!td || !daySet.has(td)) return
      const matched = matchProjectToTier(p, activeTiers)
      const b = buckets[matched?.id]
      if (!b) return
      if (p.stage === 'published') b.done += 1
      else if ((p.stage || 'idea') === 'idea') { b.ideas += 1; return }
      else b.planned += 1
      b.total += 1
      const tk = realTicker(p.ticker) || 'No ticker'
      b.tickerCounts[tk] = (b.tickerCounts[tk] || 0) + 1
    })
    return activeTiers.map((t) => {
      const b = buckets[t.id]
      const tickerBreakdown = Object.entries(b.tickerCounts)
        .sort((a, z) => z[1] - a[1] || a[0].localeCompare(z[0]))
        .map(([tk, cnt]) => (cnt > 1 ? `${tk} ×${cnt}` : tk))
      return { ...b, tickerBreakdown }
    })
  }, [projects, periodDays, activeTiers, periodMultiplier])

  const totalPeriodTarget = tierStats.reduce((acc, s) => acc + s.target, 0)
  const totalPeriodCount = tierStats.reduce((acc, s) => acc + s.total, 0)
  const tierGridClass =
    tierStats.length <= 2
      ? 'grid-cols-2'
      : tierStats.length === 3
        ? 'grid-cols-1 sm:grid-cols-3'
        : tierStats.length === 4
          ? 'grid-cols-2 lg:grid-cols-4'
          : tierStats.length === 5
            ? 'grid-cols-2 lg:grid-cols-5'
            : 'grid-cols-2 md:grid-cols-3 lg:grid-cols-6'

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
        {/* Row 1: Company Logo + Brand-Colored Ticker + Kalshi Ad Tick + Delete (hover) */}
        <div className="flex items-center justify-between gap-1 min-w-0">
          <TickerBadge ticker={p.ticker || 'VID'} size="sm" className="min-w-0 max-w-[74%]" />
          <div className="flex items-center gap-0.5 shrink-0">
            <KalshiAdToggle
              variant="compact"
              checked={Boolean(p.kalshi_ad)}
              onToggle={(v) => onToggleKalshiAd?.(p.id, v)}
            />
            {confirmDeleteId === p.id ? (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  setConfirmDeleteId('')
                  onDeleteProject?.(p.id, true)
                }}
                title="Click again to permanently remove card"
                className="h-5 px-1.5 inline-flex items-center justify-center rounded bg-[var(--brand)] text-white text-[11px] font-semibold hover:brightness-110 cursor-pointer shrink-0 transition-colors"
              >
                Delete?
              </button>
            ) : (
              <button
                type="button"
                onClick={(e) => { e.stopPropagation(); setConfirmDeleteId(p.id) }}
                title="Delete card"
                className="opacity-45 group-hover:opacity-100 inline-flex h-5 w-5 items-center justify-center rounded hover:bg-[var(--brand-soft)] text-[var(--ink-muted)] hover:text-[var(--brand)] cursor-pointer shrink-0 transition-opacity"
              >
                <Trash2 className="h-3 w-3" />
              </button>
            )}
          </div>
        </div>

        {/* Row 2: Dedicated Stage Tag Pill (6 distinct semantic colors, dead-center text) */}
        <StagePillSelect
          value={st}
          onChange={(nextStage) => onChangeStage?.(p.id, nextStage)}
          variant="compact"
          fullWidth
          title="Stage tag (click to change)"
        />

        {/* Row 3: Video Title + Optional Notes/Description Snippet */}
        <div className="space-y-0.5 min-w-0">
          <div className="text-[13px] font-medium text-[var(--ink)] leading-snug line-clamp-2 break-words">
            {p.title || p.ticker || 'Untitled Video'}
          </div>
          {(() => {
            const np = (p.pitch_text || '').trim()
            if (!np || np.toUpperCase() === (p.ticker || '').trim().toUpperCase() || np === (p.title || '').trim()) return null
            return (
              <div className="text-[12px] text-[var(--ink-muted)] leading-snug line-clamp-2 break-words">
                {np}
              </div>
            )
          })()}
        </div>

        {/* Optional Pretty Date Pill (shown in Unscheduled/list contexts) */}
        {prettyDate && (
          <div className="inline-flex items-center gap-1 text-[12px] text-[var(--ink-muted)]">
            <CalendarIcon className="h-2.5 w-2.5 shrink-0" />
            <span className="truncate">{prettyDate}</span>
          </div>
        )}

        {/* Row 4: Pre-Prod Progress (0/3..3/3) OR Post-Record Flow Milestone + Tags */}
        <div className="space-y-1 min-w-0">
          {postRecord ? (
            <div className="flex items-center gap-1.5 min-w-0">
              <span className={cn('h-1.5 w-1.5 rounded-full shrink-0', meta.dot)} />
              <span className="text-[12px] text-[var(--ink-muted)] truncate">
                {st === 'editing'
                  ? 'Editing'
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
              <span className="font-mono-ui text-[11px] text-[var(--ink-muted)] shrink-0">
                {pre.done}/{pre.total}
              </span>
            </div>
          )}
          {(p.tags || []).length > 0 && (
            <div className="flex flex-wrap gap-1 min-w-0">
              {(p.tags || []).slice(0, 2).map((t) => (
                <span key={t} className="text-[11px] px-1.5 py-0.2 rounded bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--ink-muted)] truncate max-w-full">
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
                'mt-0.5 w-full h-6 rounded-[7px] border px-1.5 inline-flex items-center justify-center gap-1 text-[12px] font-medium leading-normal cursor-pointer transition-colors',
                st === 'ready_to_record'
                  ? 'border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink)] hover:bg-[var(--surface-hover)]'
                  : 'border-[var(--border)] bg-[var(--surface-subtle)] text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:border-[var(--border-strong)]'
              )}
            >
              {openingPdfId === p.id ? <Loader2 className="h-2.5 w-2.5 animate-spin shrink-0" /> : <FileText className="h-2.5 w-2.5 shrink-0" />}
              <span className="truncate">Script</span>
            </button>
          )}
        </div>
      </div>
    )
  }

  function renderMonthChip(p) {
    const st = p.stage || 'idea'
    const meta = getStageMeta(st)
    const rawNote = (p.pitch_text || '').trim()
    const notePreview =
      rawNote &&
      rawNote.toUpperCase() !== (p.ticker || '').trim().toUpperCase() &&
      rawNote !== (p.title || '').trim()
        ? rawNote
        : ''
    return (
      <div
        key={p.id}
        onPointerDown={(e) => startPointerDrag(e, p)}
        onClick={() => { if (!justDraggedRef.current) onOpenCard?.(p.id) }}
        title={`${realTicker(p.ticker) || 'No ticker'} · ${meta.label} — ${p.title || ''}${notePreview ? `\n${notePreview}` : ''}`}
        className={cn(
          'group/chip @container/card min-w-0 w-full overflow-hidden rounded-[6px] border px-1.5 py-1 space-y-0.5 cursor-pointer select-none transition-all hover:brightness-110',
          stagePillStyle(st),
          st === 'published' && 'opacity-85',
          dragState?.proj?.id === p.id && 'opacity-35'
        )}
      >
        <div className="flex items-center justify-between gap-1 min-w-0">
          <TickerBadge ticker={p.ticker || 'VID'} size="xs" className="min-w-0 max-w-[58%] @max-[124px]/card:max-w-[80%]" />
          <div className="flex items-center gap-0.5 shrink-0">
            <KalshiAdToggle
              variant="chip"
              checked={Boolean(p.kalshi_ad)}
              onToggle={(v) => onToggleKalshiAd?.(p.id, v)}
            />
            {(p.has_script_source || p.pdf_path || p.script_text || p.folder_path) && onOpenScriptPdf && st !== 'published' && st !== 'archived' && (
              <button
                type="button"
                disabled={openingPdfId === p.id}
                onClick={(e) => { e.stopPropagation(); onOpenScriptPdf(p.id) }}
                title="Open Recording Script PDF"
                className="hidden group-hover/chip:inline-flex focus:inline-flex h-4 w-4 items-center justify-center rounded bg-[var(--surface)]/90 text-[var(--ink)] hover:scale-105 cursor-pointer"
              >
                {openingPdfId === p.id ? <Loader2 className="h-2.5 w-2.5 animate-spin" /> : <FileText className="h-2.5 w-2.5" />}
              </button>
            )}
            {confirmDeleteId === p.id ? (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  setConfirmDeleteId('')
                  onDeleteProject?.(p.id, true)
                }}
                title="Click again to permanently delete card"
                className="h-4 px-1.5 inline-flex items-center justify-center rounded bg-[var(--brand)] text-white text-[11px] font-semibold hover:brightness-110 cursor-pointer shrink-0"
              >
                Del?
              </button>
            ) : (
              <>
                <span className="text-[11px] font-medium opacity-90 leading-normal @max-[124px]/card:hidden group-hover/chip:hidden">
                  {meta.shortLabel}
                </span>
                <button
                  type="button"
                  onClick={(e) => { e.stopPropagation(); setConfirmDeleteId(p.id) }}
                  title="Delete card"
                  className="hidden group-hover/chip:inline-flex focus:inline-flex h-4 w-4 items-center justify-center rounded bg-[var(--surface)]/90 text-[var(--ink-muted)] hover:text-[var(--brand)] cursor-pointer shrink-0"
                >
                  <Trash2 className="h-2.5 w-2.5" />
                </button>
              </>
            )}
          </div>
        </div>
        {p.title && p.title.toUpperCase() !== (p.ticker || '').toUpperCase() && (
          <div className="text-[12px] leading-tight truncate text-[var(--ink)]/90 font-normal">
            {p.title}
          </div>
        )}
        {notePreview && (
          <div className="text-[11px] leading-tight truncate text-[var(--ink-muted)] font-normal">
            {notePreview}
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="flex-1 min-w-0 overflow-y-auto bg-[var(--bg)]">
      {/* Dynamic Ticker-Driven Content Tier Quotas (Auto-Scales Monthly ×4 vs Weekly) */}
      <section className="border-b border-[var(--border)] bg-[var(--surface)]">
        {/* Compact Period + Channel Telemetry Bar */}
        <div className="flex items-center justify-between gap-2 px-3.5 xl:px-5 py-1.5 border-b border-[var(--border)]/70 bg-[var(--surface-subtle)]/50 flex-wrap">
          <div className="flex items-center gap-2 text-[12px] min-w-0">
            <span className="font-semibold  text-[var(--ink-secondary)] whitespace-nowrap">
              {calMode === 'month' ? 'Monthly targets' : 'Weekly targets'}
            </span>
            <span className="text-[var(--ink-muted)] truncate">
              {periodLabel}
            </span>
            <span className="rounded-full bg-[var(--surface)] border border-[var(--border)] px-2 py-0.5 text-[12px] font-semibold text-[var(--ink)] tabular-nums whitespace-nowrap">
              {totalPeriodCount} of {totalPeriodTarget}
            </span>
            <button
              type="button"
              onClick={() => setKalshiOnly((v) => !v)}
              title={kalshiOnly ? 'Showing Kalshi Ad videos only — click to show all' : 'Kalshi sponsored ads in this period — click to filter'}
              className={cn(
                'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[12px] font-semibold tabular-nums whitespace-nowrap cursor-pointer transition-colors',
                kalshiOnly
                  ? 'border-[#00D285] bg-[#00D285] text-[#041A11]'
                  : 'border-[#00D285]/45 bg-[#00D285]/12 text-[#00D285] hover:bg-[#00D285]/20'
              )}
            >
              <span
                className={cn(
                  'inline-flex h-3.5 w-3.5 items-center justify-center rounded-[3px] font-black text-[11px] leading-none',
                  kalshiOnly ? 'bg-[#041A11] text-[#00D285]' : 'bg-[#00D285] text-[#041A11]'
                )}
              >
                K
              </span>
              <span>{periodKalshiTotal} Kalshi</span>
            </button>
          </div>
          <div className="flex items-center gap-3 text-[12px] text-[var(--ink-secondary)] shrink-0 flex-wrap">
            {dash && (
              <>
                <span className="inline-flex items-center gap-1.5 whitespace-nowrap tabular-nums" title={`90d median ${fmtNum(pm.channel_median_views)}. Videos from the last week are still collecting views, so this can still go up.`}>
                  <StatusDot tone={medDelta >= 0 ? 'ok' : 'warn'} />
                  <span className="text-[var(--ink-muted)]">Typical views, 14 days</span>
                  <span className="font-semibold text-[var(--ink)]">{fmtNum(pm.recent_median_views)}</span>
                  <span className="text-[12px] text-[var(--ink-muted)]">({medDelta >= 0 ? '+' : ''}{medDelta}%)</span>
                </span>
                <span className="inline-flex items-center gap-1.5 whitespace-nowrap tabular-nums" title={`Target ≥6.0% · 90d ${pm.channel_avg_ctr ? pm.channel_avg_ctr.toFixed(2) + '%' : '—'}`}>
                  <StatusDot tone={(pm.recent_avg_ctr || 0) >= 6.0 ? 'ok' : 'warn'} />
                  <span className="text-[var(--ink-muted)]">Click rate</span>
                  <span className="font-semibold text-[var(--ink)]">{pm.recent_avg_ctr ? `${pm.recent_avg_ctr.toFixed(2)}%` : '—'}</span>
                </span>
              </>
            )}
            {onOpenTierSettings && (
              <button
                type="button"
                onClick={onOpenTierSettings}
                className="inline-flex items-center gap-1 rounded-[7px] border border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-hover)] px-2 py-0.5 text-[12px] font-medium text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer transition-colors whitespace-nowrap"
                title="Change the groups, tickers and weekly targets in Settings"
              >
                <Settings className="h-3 w-3" />
                Edit targets
              </button>
            )}
          </div>
        </div>

        {/* Dynamic Tier Cells */}
        <div className={cn('grid divide-y sm:divide-y-0 sm:divide-x divide-[var(--border)]', tierGridClass)}>
          {tierStats.map((s) => {
            const hex = TIER_COLORS[s.tier.color] || TIER_COLORS.slate
            const donePct = s.target > 0 ? Math.min(100, Math.round((s.done / s.target) * 100)) : 0
            const totalPct = s.target > 0 ? Math.min(100, Math.round((s.total / s.target) * 100)) : 0
            const overCap = s.tier.is_catchall && s.target > 0 && s.total > s.target
            const met = !s.tier.is_catchall && s.target > 0 && s.total >= s.target
            const remaining = Math.max(0, s.target - s.total)
            const configHint = (s.tier.tickers || []).length
              ? s.tier.tickers.slice(0, 5).join(' · ') + (s.tier.tickers.length > 5 ? ` +${s.tier.tickers.length - 5}` : '')
              : (s.tier.is_catchall ? 'Any unlisted news ticker' : 'No tickers assigned')

            return (
              <div key={s.tier.id} className="min-w-0 px-3.5 xl:px-4 py-2.5 flex flex-col gap-1">
                <div className="flex items-center justify-between gap-1.5 min-w-0">
                  <div className="flex items-center gap-1.5 text-[12px] font-semibold  text-[var(--ink-muted)] min-w-0">
                    <span className="h-2 w-2 rounded-full shrink-0" style={{ backgroundColor: hex }} />
                    <span className="truncate">{s.tier.name}</span>
                  </div>
                  {s.tier.is_catchall && (
                    <span className="text-[11px] font-medium  px-1.5 py-0.2 rounded bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--ink-muted)] shrink-0">
                      Auto
                    </span>
                  )}
                </div>

                <div className="flex items-baseline justify-between gap-2 min-w-0">
                  <div className="text-[18px] font-semibold tracking-[-0.02em] text-[var(--ink)] tabular-nums leading-tight">
                    {s.total}
                    {s.target > 0 ? (
                      <span className="text-[13px] font-normal text-[var(--ink-muted)]"> / {s.target}</span>
                    ) : (
                      <span className="text-[12px] font-normal text-[var(--ink-muted)]"> logged</span>
                    )}
                  </div>
                  <div className="text-[12px] text-[var(--ink-secondary)] tabular-nums shrink-0">
                    {s.total + s.ideas > 0 ? (
                      <span>
                        {[s.done && `${s.done} published`, s.planned && `${s.planned} in progress`, s.ideas && `${s.ideas} idea${s.ideas > 1 ? 's' : ''}`].filter(Boolean).join(' · ')}
                      </span>
                    ) : s.target > 0 ? (
                      <span className="text-[var(--ink-muted)]">{remaining} left</span>
                    ) : null}
                  </div>
                </div>

                {s.target > 0 && (
                  <div className="relative h-1.5 w-full rounded-full bg-[var(--surface-subtle)] overflow-hidden">
                    <div
                      className="absolute inset-y-0 left-0 rounded-full transition-all duration-300"
                      style={{
                        width: `${totalPct}%`,
                        backgroundColor: overCap ? '#F43F5E' : hex,
                        opacity: 0.35,
                      }}
                    />
                    <div
                      className="absolute inset-y-0 left-0 rounded-full transition-all duration-300"
                      style={{
                        width: `${donePct}%`,
                        backgroundColor: overCap ? '#F43F5E' : hex,
                      }}
                    />
                  </div>
                )}

                <div className="flex items-center justify-between gap-1.5 text-[12px] text-[var(--ink-secondary)] min-w-0">
                  <span className="truncate" title={s.tickerBreakdown.length ? s.tickerBreakdown.join(', ') : configHint}>
                    {s.tickerBreakdown.length ? s.tickerBreakdown.join(' · ') : configHint}
                  </span>
                  {met && <span className="text-emerald-500 font-semibold shrink-0">On pace</span>}
                  {overCap && <span className="text-rose-500 font-semibold shrink-0">Over target</span>}
                </div>
              </div>
            )
          })}
        </div>
      </section>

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
                  'h-6 px-2.5 rounded-[7px] text-[13px] leading-normal inline-flex items-center justify-center cursor-pointer transition-colors whitespace-nowrap',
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
          <span className="text-[13px] font-semibold text-[var(--ink)] tabular-nums whitespace-nowrap">{periodLabel}</span>
          <span className="text-[12px] text-[var(--ink-muted)] tabular-nums whitespace-nowrap">
            {[`${periodPublishedTotal} published`, periodCardsTotal - periodPublishedTotal - periodIdeasTotal > 0 && `${periodCardsTotal - periodPublishedTotal - periodIdeasTotal} in progress`, periodIdeasTotal > 0 && `${periodIdeasTotal} ideas`, noTicker > 0 && `${noTicker} without a ticker`].filter(Boolean).join(' · ')}
          </span>
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          <div className="relative">
            <Search className="h-3 w-3 text-[var(--ink-muted)] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search…"
              className="h-7 pl-7 text-[13px] w-[116px] xl:w-[144px]"
            />
          </div>
          <Select value={stageFilter} onChange={(e) => setStageFilter(e.target.value)} className="h-7 text-[13px]">
            <option value="">Any status</option>
            {ALL_STAGE_OPTIONS.map((o) => (
              <option key={o.id} value={o.id}>{o.label}</option>
            ))}
          </Select>
          {allTags.length > 0 && (
            <Select value={tagFilter} onChange={(e) => setTagFilter(e.target.value)} className="h-7 text-[13px]">
              <option value="">Any tag</option>
              {allTags.map((t) => <option key={t} value={t}>#{t}</option>)}
            </Select>
          )}
          <Button variant="ghost" size="xs" onClick={onUpdateNumbers} title="Add a new YouTube Studio export">
            <RefreshCw className="h-3 w-3" /> Update stats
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
                        <span className={cn('text-[13px] font-semibold', d.isToday ? 'text-amber-500' : 'text-[var(--ink)]')}>
                          {d.dayName}
                        </span>
                        <span className="text-[12px] text-[var(--ink-muted)] whitespace-nowrap">
                          <span className="hidden xl:inline">{d.monthShort} </span>{d.dayNum}
                        </span>
                        {d.isPrime && (
                          <span className="text-[12px] text-amber-500 shrink-0" title="One of your best days for views">★</span>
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
                          className="h-6 px-2 text-[12px] font-mono-ui uppercase"
                          autoFocus
                        />
                        <Input
                          value={addTitle}
                          onChange={(e) => setAddTitle(e.target.value)}
                          placeholder="Idea / angle…"
                          className="h-6 px-2 text-[12px]"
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
                          className="w-full py-5 px-1 text-center text-[12px] leading-snug text-[var(--ink-muted)] hover:text-[var(--ink-secondary)] cursor-pointer whitespace-nowrap"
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
            <div className="flex items-center justify-between gap-2 flex-wrap px-0.5 text-[12px] text-[var(--ink-muted)]">
              <div className="flex items-center gap-3 flex-wrap">
                {[...KANBAN_ACTIVE_STAGES, STAGE_META.published].map((st) => (
                  <span key={st.id} className="inline-flex items-center gap-1.5">
                    <span className={cn('h-2 w-2 rounded-full', st.dot)} />
                    <span>{st.shortLabel}</span>
                  </span>
                ))}
              </div>
              <span className="hidden xl:inline">Drag to move · + to add · ★ days with your best views</span>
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
                        className="px-2.5 py-2 text-[12px] font-semibold text-[var(--ink-secondary)] flex items-center gap-1 border-r last:border-r-0 border-[var(--border)]"
                      >
                        <span>{dn}</span>
                        {isPrimeDow && <span className="text-[11px] text-amber-500" title="One of your best days for views">★</span>}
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
                              'inline-flex items-center justify-center text-[12px] font-medium tabular-nums leading-none',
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
                              className="h-6 px-1.5 text-[12px] font-mono-ui uppercase"
                              autoFocus
                            />
                            <Input
                              value={addTitle}
                              onChange={(e) => setAddTitle(e.target.value)}
                              placeholder="Idea…"
                              className="h-6 px-1.5 text-[12px]"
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
              <span className="text-[13px] font-semibold text-[var(--ink)]">
                Unscheduled Active Cards &amp; Rough Cuts ({unscheduledActive.length + unlinkedRoughcuts.length})
              </span>
              <span className="text-[12px] text-[var(--ink-muted)]">
                Drag any card up onto a day to schedule it, or drop scheduled cards here to unschedule
              </span>
            </div>
          </div>

          {unscheduledActive.length === 0 && unlinkedRoughcuts.length === 0 ? (
            <div className="text-[13px] text-[var(--ink-muted)] py-1">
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
                    <span className="flex items-center gap-1 font-mono-ui text-[12px] font-semibold text-[var(--ink-secondary)]">
                      <Scissors className="h-3 w-3" /> {rc.ticker || 'RAW'} · {rc.runtime_min || 0}m
                    </span>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => onRoughcutStage?.(rc.id, 'published')}
                        title="Mark Published"
                        className="h-5 w-5 inline-flex items-center justify-center rounded hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer"
                      >
                        <Check className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        onClick={() => onRoughcutStage?.(rc.id, 'archived')}
                        title="Archive recording"
                        className="h-5 w-5 inline-flex items-center justify-center rounded hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer"
                      >
                        <Archive className="h-3 w-3" />
                      </button>
                    </div>
                  </div>
                  <div className="text-[13px] font-medium text-[var(--ink)] truncate" title={rc.filename}>{rc.filename}</div>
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
          className="fixed z-50 pointer-events-none rounded-[9px] border border-[var(--ink)] bg-[var(--surface)] px-3 py-2 text-[13px] max-w-[230px] shadow-lg"
          style={{ left: dragState.x + 12, top: dragState.y + 12 }}
        >
          <div className="flex items-center gap-1.5">
            <span className="font-mono-ui text-[12px] font-semibold text-[var(--ink)]">{realTicker(dragState.proj.ticker) || 'No ticker'}</span>
            <span className="text-[12px] text-[var(--ink-muted)]">{stageShortLabel(dragState.proj.stage)}</span>
          </div>
          <div className="text-[13px] text-[var(--ink-secondary)] truncate">{dragState.proj.title || ''}</div>
        </div>
      )}
    </div>
  )
}
