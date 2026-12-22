import React, { useState, useEffect, useCallback, useRef } from 'react'
import {
  ArrowRight,
  CalendarPlus,
  Check,
  ChevronLeft,
  ChevronRight,
  FileText,
  Loader2,
  Pin,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn, fmtNum } from '@/lib/utils'
import { realTicker } from '@/lib/ticker'
import { formatPrettyDate } from '@/lib/stages'
import { Button, Input, Modal, SegmentedControl, Select, StatusDot, Tag, Textarea } from '@/components/ui/primitives'

export function PlannerView({
  onOpenNewVideo,
  onJumpToProducer,
  externalCsvDrop,
  externalBriefDrop,
  marketDeskOnly = false,
  onCardsChanged = null,
}) {
  const [dash, setDash] = useState(null)
  const [brief, setBrief] = useState(null)
  const [briefs, setBriefs] = useState([])
  const [weekOffset, setWeekOffset] = useState(0)
  const [subTab, setSubTab] = useState('ideas') // 'ideas' | 'brief' | 'scorecard'
  const [loading, setLoading] = useState(true)

  // Modals
  const [importOpen, setImportOpen] = useState(false)
  const [pasteText, setPasteText] = useState('')
  const [slotModalDay, setSlotModalDay] = useState(null) // { date_iso, dow, label, is_prime }
  const [slotTicker, setSlotTicker] = useState('')
  const [slotTitle, setSlotTitle] = useState('')
  const [slotTier, setSlotTier] = useState('Tier 1 Core')
  const [slotNotes, setSlotNotes] = useState('')

  // Weekly Schedule pointer-based drag-and-drop (WKWebView-safe — never triggers Cocoa NSDraggingSession)
  const [dragState, setDragState] = useState(null) // { payload, x, y }
  const [dragOverDay, setDragOverDay] = useState(null)
  const dragPendingRef = useRef(null)
  const dragActiveRef = useRef(null)
  const justDraggedRef = useRef(false)
  const dropHandlerRef = useRef(null)

  const load = useCallback(async (briefId = '', silent = false) => {
    if (!silent) setLoading((prev) => prev && !dash)
    const qs = `?week_offset=${weekOffset}${briefId ? `&brief_id=${encodeURIComponent(briefId)}` : ''}`
    const d = await api('GET', `/api/planner/dashboard${qs}`)
    setLoading(false)
    if (d.error) {
      if (!silent) toast.error(d.error)
      return
    }
    setDash(d.dashboard)
    setBrief(d.brief || null)
    setBriefs(d.briefs || [])
  }, [weekOffset])

  useEffect(() => {
    load('', false)
  }, [load])

  // Poll while brief is generating
  useEffect(() => {
    if (brief?.status !== 'generating') return
    const t = setInterval(() => load(brief.id, true), 2600)
    return () => clearInterval(t)
  }, [brief?.status, brief?.id, load])

  // External native drag-drop hooks from App shell
  useEffect(() => {
    if (!externalCsvDrop) return
    const path = String(externalCsvDrop).split('::')[0]
    ;(async () => {
      const d = await api('POST', '/api/planner/analytics/import-csv', { path })
      if (d.error) toast.error(d.error)
      else {
        setDash(d.dashboard)
        const upd = d.dashboard?.tracker_sync?.updated || 0
        toast.success(upd ? `Analytics refreshed · ${upd} tracker rows backfilled` : 'Analytics CSV refreshed')
      }
    })()
  }, [externalCsvDrop])

  useEffect(() => {
    if (!externalBriefDrop) return
    const file_path = String(externalBriefDrop).split('::')[0]
    ;(async () => {
      const d = await api('POST', '/api/planner/brief/import', { file_path })
      if (d.error) toast.error(d.error)
      else {
        setBrief(d.brief)
        toast.success('Importing Market Briefing & scoring ideas…')
      }
    })()
  }, [externalBriefDrop])

  const isGen = brief?.status === 'generating'
  const ideas = brief?.ideas || []
  const briefObj = brief?.brief || {}
  const pm = dash?.post_mortem || {}

  const resolveRecDayIso = (recDayStr) => {
    if (!dash?.calendar_days) return dash?.today_iso || ''
    const low = (recDayStr || '').toLowerCase()
    const hit = dash.calendar_days.find((d) => d.date_iso >= dash.today_iso && low.includes(d.dow.toLowerCase()))
    if (hit) return hit.date_iso
    const prime = dash.calendar_days.find((d) => d.is_prime && d.date_iso >= dash.today_iso)
    return prime ? prime.date_iso : dash.today_iso
  }

  async function handleGenerateBrief() {
    const d = await api('POST', '/api/planner/brief/generate', {})
    if (d.error) { toast.error(d.error); return }
    setBrief(d.brief)
    toast.success("Scanning today's market news & scoring video ideas…")
  }

  async function handlePickCsv() {
    const d = await api('POST', '/api/planner/analytics/pick-csv', {})
    if (d.error) { toast.error(d.error); return }
    if (d.dashboard) {
      setDash(d.dashboard)
      const upd = d.dashboard.tracker_sync?.updated || 0
      toast.success(upd ? `CSV refreshed · ${upd} Experiment Tracker rows updated` : 'YouTube analytics refreshed')
    }
  }

  async function handleSyncTracker() {
    const d = await api('POST', '/api/planner/analytics/sync-tracker', {})
    if (d.error) { toast.error(d.error); return }
    if (d.dashboard) setDash(d.dashboard)
    const upd = d.tracker_sync?.updated || 0
    toast.success(upd ? `Updated ${upd} rows in Experiment_Tracker.md` : 'Experiment_Tracker.md is up to date')
  }

  async function handlePickBriefPdf() {
    const d = await api('POST', '/api/planner/brief/pick-file', {})
    if (d.path) {
      const imp = await api('POST', '/api/planner/brief/import', { file_path: d.path })
      if (imp.error) { toast.error(imp.error); return }
      setImportOpen(false)
      setBrief(imp.brief)
      toast.success('Importing briefing PDF & scoring ideas…')
    }
  }

  async function handleSubmitPastedBrief() {
    if (!pasteText.trim()) { toast.error('Paste briefing text or pick a PDF'); return }
    const d = await api('POST', '/api/planner/brief/import', { raw_text: pasteText.trim() })
    if (d.error) { toast.error(d.error); return }
    setImportOpen(false)
    setPasteText('')
    setBrief(d.brief)
    toast.success('Parsing briefing & scoring ideas…')
  }

  async function handleAddSlot() {
    if (!slotModalDay) return
    const dayIso = typeof slotModalDay === 'string' ? slotModalDay : slotModalDay.date_iso
    const tk = (slotTicker.trim() || 'VIDEO').toUpperCase()
    const tl = slotTitle.trim() || tk
    const d = await api('POST', '/api/planner/slots', {
      day_iso: dayIso,
      ticker: tk,
      title: tl,
      tier: slotTier || 'Tier 1 Core',
      notes: slotNotes.trim(),
    })
    if (d.error) { toast.error(d.error); return }
    setSlotModalDay(null)
    setSlotTicker('')
    setSlotTitle('')
    setSlotNotes('')
    load(brief?.id || '', true)
    toast.success(`Scheduled ${tk} on ${d.slot.day_iso}`)
  }

  async function handleDropOnDay(targetDay, explicitPayload) {
    setDragOverDay(null)
    const payload = explicitPayload
    if (!payload || !targetDay) return
    const targetIso = targetDay.date_iso
    if (payload.fromDay && payload.fromDay === targetIso) return

    if (payload.type === 'idea') {
      const idea = payload.item
      const d = await api('POST', '/api/planner/slots', {
        day_iso: targetIso,
        ticker: idea.ticker,
        tier: idea.tier,
        title: idea.title,
        notes: idea.pitch_seed,
      })
      if (d.error) { toast.error(d.error); return }
      load(brief?.id || '', true)
      toast.success(`Pinned ${idea.ticker} to ${targetDay.dow} ${targetDay.label}`)
      return
    }

    // Optimistic UI move across calendar_days so drag feels instantaneous
    if (dash?.calendar_days) {
      setDash((prev) => {
        if (!prev) return prev
        const nextDays = prev.calendar_days.map((d) => {
          let items = d.items.filter((x) => !(x.kind === payload.item.kind && x.id === payload.item.id))
          if (d.date_iso === targetIso) {
            items = [...items, payload.item]
          }
          return { ...d, items }
        })
        return { ...prev, calendar_days: nextDays }
      })
    }

    if (payload.type === 'slot') {
      const d = await api('PUT', `/api/planner/slots/${payload.id}`, { day_iso: targetIso })
      if (d.error) { toast.error(d.error); load(brief?.id || '', true); return }
      load(brief?.id || '', true)
      toast.success(`Moved ${payload.item.ticker || 'card'} to ${targetDay.dow} ${targetDay.label}`)
    } else if (payload.type === 'producer') {
      const d = await api('POST', '/api/planner/slots/move-project', {
        project_id: payload.id,
        day_iso: targetIso,
      })
      if (d.error) { toast.error(d.error); load(brief?.id || '', true); return }
      load(brief?.id || '', true)
      toast.success(`Moved ${payload.item.ticker || 'video'} to ${targetDay.dow} ${targetDay.label}`)
    }
  }

  dropHandlerRef.current = (dayIso, payload) => {
    const targetDay = (dash?.calendar_days || []).find((d) => d.date_iso === dayIso)
    if (targetDay) handleDropOnDay(targetDay, payload)
  }

  function startPointerDrag(e, payload) {
    if (e.button !== 0) return
    if (e.target.closest('button, input, a, select, textarea')) return
    dragPendingRef.current = { startX: e.clientX, startY: e.clientY, payload }
  }

  useEffect(() => {
    const cancel = () => {
      dragPendingRef.current = null
      dragActiveRef.current = null
      setDragState(null)
      setDragOverDay(null)
    }
    const onMove = (e) => {
      if (dragPendingRef.current && !dragActiveRef.current) {
        const dx = e.clientX - dragPendingRef.current.startX
        const dy = e.clientY - dragPendingRef.current.startY
        if (Math.hypot(dx, dy) >= 6) {
          dragActiveRef.current = dragPendingRef.current.payload
          dragPendingRef.current = null
          setDragState({ payload: dragActiveRef.current, x: e.clientX, y: e.clientY })
        }
        return
      }
      if (!dragActiveRef.current) return
      setDragState({ payload: dragActiveRef.current, x: e.clientX, y: e.clientY })
      const hit = document.elementsFromPoint(e.clientX, e.clientY).find((el) => el.dataset?.dropDay)
      setDragOverDay(hit ? hit.dataset.dropDay : null)
    }
    const onUp = (e) => {
      const active = dragActiveRef.current
      dragPendingRef.current = null
      dragActiveRef.current = null
      if (!active) return
      justDraggedRef.current = true
      setTimeout(() => { justDraggedRef.current = false }, 100)
      const hit = document.elementsFromPoint(e.clientX, e.clientY).find((el) => el.dataset?.dropDay)
      const dayIso = hit?.dataset?.dropDay
      setDragState(null)
      setDragOverDay(null)
      if (dayIso) dropHandlerRef.current?.(dayIso, active)
    }
    const onKey = (e) => { if (e.key === 'Escape') cancel() }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('blur', cancel)
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('blur', cancel)
      window.removeEventListener('keydown', onKey)
    }
  }, [])

  async function handleToggleSlot(slotId, done) {
    await api('PUT', `/api/planner/slots/${slotId}`, { status: done ? 'done' : 'planned' })
    load(brief?.id || '', true)
  }

  async function handleDeleteSlot(slotId) {
    await api('DELETE', `/api/planner/slots/${slotId}`)
    load(brief?.id || '', true)
  }

  async function handlePinIdea(idea) {
    const dayIso = resolveRecDayIso(idea.recommended_day)
    const d = await api('POST', '/api/pipeline/cards', {
      ticker: idea.ticker,
      title: idea.title,
      target_date: dayIso,
      stage: 'idea',
      tags: idea.tier ? [idea.tier] : [],
      pitch_text: idea.pitch_seed || '',
    })
    if (d.error) { toast.error(d.error); return }
    load(brief?.id || '', true)
    onCardsChanged?.()
    toast.success(`Pinned ${idea.ticker} to Calendar (${dayIso})`)
  }

  async function handleStartIdea(idea) {
    const dayIso = resolveRecDayIso(idea.recommended_day)
    const d = await api('POST', '/api/planner/send-to-producer', {
      ticker: idea.ticker,
      tier: idea.tier,
      title: idea.title,
      pitch_seed: idea.pitch_seed,
      day_iso: dayIso,
    })
    if (d.error) { toast.error(d.error); return }
    onCardsChanged?.()
    toast.success(`Started ${idea.ticker} in Studio`)
    onJumpToProducer(d.project_id, 1)
  }

  async function handleStartSlot(item) {
    if (item.producer_project_id) {
      onJumpToProducer(item.producer_project_id)
      return
    }
    // Open the modular New Video picker pre-filled with this card so Tevis chooses
    // whether to start from Pitch, Research, Script -> Slides, or Publish (never blindly auto-running Angles!)
    onOpenNewVideo('script', {
      ticker: item.ticker || '',
      title: item.title || '',
      notes: item.notes || item.title || '',
      slot_id: item.id,
    })
  }

  async function handleToggleOnAir(idx, checked) {
    if (!brief) return
    const prev = Array.isArray(brief.checked_on_air) ? brief.checked_on_air : []
    const next = checked ? Array.from(new Set([...prev, idx])) : prev.filter((x) => x !== idx)
    setBrief({ ...brief, checked_on_air: next })
    await api('PUT', `/api/planner/brief/${brief.id}/checklist`, { checked: next })
  }

  async function handleOpenBriefPdf() {
    if (!brief) return
    const d = await api('POST', `/api/planner/brief/${brief.id}/open-pdf`, {})
    if (d.error) toast.error(d.error)
    else toast.success('Opened Market News Desk PDF in Preview')
  }

  if (loading || !dash) {
    return (
      <div className="flex h-full items-center justify-center text-[13px] text-[var(--ink-muted)] gap-2">
        <Loader2 className="h-4 w-4 animate-spin" />
        Loading…
      </div>
    )
  }

  const tier1 = (dash.quotas || []).find((q) => q.key === 'tier1') || (dash.quotas || [])[0] || { label: 'Tier 1 · Core', done: 0, planned: 0, max: 3 }
  const tier2 = (dash.quotas || []).find((q) => q.key === 'tier2') || (dash.quotas || [])[1] || { label: 'Tier 2 · Rising', done: 0, planned: 0, max: 2 }
  const [by, bm, bd] = String(brief?.brief_date || '').split('-').map(Number)
  const briefAge = by ? Math.floor((new Date().setHours(0, 0, 0, 0) - new Date(by, bm - 1, bd)) / 86400000 + 0.5) : 0
  const urgentCore = (dash.core_pillars || []).find((c) => c.state === 'urgent' || c.state === 'below_floor')
  const topVal = (dash.validation_cohort || []).find((v) => v.ready) || (dash.validation_cohort || [])[0]
  const medDelta =
    pm.channel_median_views > 0
      ? Math.round(((pm.recent_median_views - pm.channel_median_views) / pm.channel_median_views) * 100)
      : 0

  return (
    <div className="flex h-full flex-col overflow-hidden bg-[var(--bg)]">
      {/* Top Bar (Full header in standalone mode, compact Market Desk bar when embedded in Studio) */}
      {marketDeskOnly ? (
        <div className="flex shrink-0 items-center justify-between gap-3 border-b border-[var(--border)] px-5 py-2.5 bg-[var(--surface)]/80 flex-wrap">
          <div className="flex items-center gap-2 min-w-0">
            <span className="text-[12.5px] font-semibold text-[var(--ink)]">Market Desk</span>
            <span className="text-[11.5px] text-[var(--ink-muted)] hidden sm:inline">
              Video ideas from the day&apos;s market news
            </span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <Button variant="ghost" size="xs" onClick={handlePickCsv} title="Import YouTube Studio CSV">
              <RefreshCw className="h-3 w-3" />
              Update stats
            </Button>
            <Button variant="secondary" size="xs" onClick={() => setImportOpen(true)}>
              <Upload className="h-3 w-3" />
              Import Brief
            </Button>
            <Button variant="primary" size="xs" onClick={handleGenerateBrief} disabled={isGen}>
              {isGen ? <Loader2 className="h-3 w-3 animate-spin" /> : <Sparkles className="h-3 w-3" />}
              {isGen ? 'Scanning…' : "Today's Brief"}
            </Button>
          </div>
        </div>
      ) : (
        <header className="flex h-[52px] shrink-0 items-center justify-between gap-4 border-b border-[var(--border)] px-6 bg-[var(--surface)]">
          <div className="flex items-center gap-2 min-w-0">
            <h1 className="text-[14px] font-semibold tracking-[-0.015em] text-[var(--ink)]">Channel Planner</h1>
            <span className="text-[var(--ink-muted)] text-[13px]">/</span>
            <span className="text-[13px] text-[var(--ink-secondary)] tabular-nums truncate">{dash.week_label}</span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <Button variant="ghost" size="sm" onClick={handlePickCsv} title="Import YouTube Studio CSV">
              <RefreshCw className="h-3.5 w-3.5" />
              Update CSV
            </Button>
            <Button variant="secondary" size="sm" onClick={() => setImportOpen(true)}>
              <Upload className="h-3.5 w-3.5" />
              Import Brief
            </Button>
            <Button variant="secondary" size="sm" onClick={handleGenerateBrief} disabled={isGen}>
              {isGen ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
              {isGen ? 'Scanning…' : "Today's Brief"}
            </Button>
            <Button variant="primary" size="sm" onClick={() => onOpenNewVideo('pitch')}>
              <Plus className="h-3.5 w-3.5" />
              New Video
            </Button>
          </div>
        </header>
      )}

      {/* Live Status Strip when Generating or Error */}
      {(isGen || brief?.status === 'error') && (
        <div
          className={cn(
            'flex items-center justify-between gap-3 border-b border-[var(--border)] px-6 py-2 text-[12.5px]',
            brief?.status === 'error' ? 'bg-[var(--brand-soft)] text-[var(--brand)]' : 'bg-[var(--surface-subtle)] text-[var(--ink-secondary)]'
          )}
        >
          <div className="flex items-center gap-2 min-w-0">
            {isGen ? <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--info)] shrink-0" /> : <StatusDot tone="danger" />}
            <span className="truncate">
              {isGen ? brief.status_message || 'Scanning market news & scoring ideas…' : brief.error_text || 'Brief generation failed'}
            </span>
          </div>
          {brief?.status === 'error' && (
            <Button variant="secondary" size="xs" onClick={handleGenerateBrief}>
              Retry
            </Button>
          )}
        </div>
      )}

      {briefAge > 0 && !isGen && (
        <div role="status" className="flex items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface-subtle)] px-6 py-2.5 text-[13px] text-[var(--ink-secondary)]">
          <span>
            This brief is from {formatPrettyDate(brief.brief_date)}, {briefAge === 1 ? 'yesterday' : `${briefAge} days ago`}. The news and ideas below may be out of date.
          </span>
        </div>
      )}

      {/* Scrollable Body */}
      <div className="flex-1 overflow-y-auto">
        {/* 4-Column Full-Bleed Hairline KPI Strip */}
        <section className="grid grid-cols-2 lg:grid-cols-4 border-b border-[var(--border)] bg-[var(--surface)]">
          <MetricCell
            label={tier1.label || 'Tier 1 · Core'}
            dotTone={urgentCore ? 'danger' : 'ok'}
            value={`${tier1.done}${tier1.planned ? `+${tier1.planned}` : ''} / ${tier1.max}`}
            sub={urgentCore ? `${urgentCore.ticker} ${urgentCore.uploads_30d}/3 · ${urgentCore.days_since}d` : 'All core pillars on pace'}
          />
          <MetricCell
            label={tier2.label || 'Tier 2 · Rising'}
            dotTone={topVal?.ready ? 'info' : 'ok'}
            value={`${tier2.done}${tier2.planned ? `+${tier2.planned}` : ''} / ${tier2.max}`}
            sub={topVal ? `${topVal.ticker} ${topVal.tests_done}/4 · ${topVal.subs_1k}s/1k` : 'Cohort on track'}
          />
          <MetricCell
            label="14d Median Views"
            dotTone={medDelta >= 0 ? 'ok' : 'warn'}
            value={fmtNum(pm.recent_median_views)}
            sub={`${medDelta >= 0 ? '+' : ''}${medDelta}% vs ${fmtNum(pm.channel_median_views)} 90d`}
          />
          <MetricCell
            label="Recent Avg CTR"
            dotTone={(pm.recent_avg_ctr || 0) >= 6.0 ? 'ok' : 'warn'}
            value={pm.recent_avg_ctr ? `${pm.recent_avg_ctr.toFixed(2)}%` : '—'}
            sub={`Target ≥6.0% · 90d ${pm.channel_avg_ctr ? pm.channel_avg_ctr.toFixed(2) + '%' : '—'}`}
            last
          />
        </section>

        {/* Compact Week Navigation + 7-Day Full-Bleed Calendar (Hidden in Studio Market Desk mode) */}
        {!marketDeskOnly && (
        <section className="border-b border-[var(--border)] bg-[var(--bg)]">
          <div className="flex items-center justify-between px-6 py-2.5 border-b border-[var(--border)]">
            <div className="flex items-center gap-3 text-[12px]">
              <span className="font-medium text-[var(--ink)]">Weekly Schedule</span>
              <span className="text-[var(--ink-muted)] tabular-nums">
                {dash.weekly_total_done} done{dash.weekly_total_planned ? ` · ${dash.weekly_total_planned} planned` : ''} / 5–6 wk
              </span>
              <span className="hidden sm:inline text-[11px] text-[var(--ink-muted)]">· ★ Prime lift (+106%) · Click a day to add · Drag cards to reschedule</span>
            </div>
            <div className="flex items-center gap-1">
              <Button variant="ghost" size="icon-xs" onClick={() => setWeekOffset((w) => w - 1)} aria-label="Previous week">
                <ChevronLeft className="h-3.5 w-3.5" />
              </Button>
              <Button variant="ghost" size="xs" onClick={() => setWeekOffset(0)}>
                Today
              </Button>
              <Button variant="ghost" size="icon-xs" onClick={() => setWeekOffset((w) => w + 1)} aria-label="Next week">
                <ChevronRight className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>

          <div className="grid grid-cols-7 divide-x divide-[var(--border)] select-none">
            {(dash.calendar_days || []).map((day) => {
              const isDropTarget = dragOverDay === day.date_iso
              return (
              <div
                key={day.date_iso}
                data-drop-day={day.date_iso}
                onClick={() => { if (!justDraggedRef.current) setSlotModalDay(day) }}
                className={cn(
                  'group min-h-[124px] p-2.5 flex flex-col gap-1.5 transition-colors cursor-pointer',
                  day.is_today ? 'bg-[var(--surface)]' : 'bg-transparent hover:bg-[var(--surface-hover)]',
                  isDropTarget && 'bg-[var(--surface-active)] ring-1 ring-inset ring-[var(--ink)]'
                )}
              >
                <div className="flex items-center justify-between text-[11.5px] tabular-nums mb-0.5">
                  <div className="flex items-center gap-1">
                    <span className={cn('font-medium', day.is_today ? 'text-[var(--ink)]' : 'text-[var(--ink-secondary)]')}>
                      {day.dow}
                    </span>
                    {day.is_prime && <span className="text-[var(--warn)] text-[10px]" title="Prime Tentpole Day">★</span>}
                  </div>
                  <div className="flex items-center gap-1">
                    <span className={cn('text-[11px]', day.is_today ? 'text-[var(--brand)] font-semibold' : 'text-[var(--ink-muted)]')}>
                      {day.label.split(' ')[1]}
                    </span>
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); setSlotModalDay(day) }}
                      aria-label={`Schedule on ${day.dow}`}
                      className="opacity-0 group-hover:opacity-100 focus:opacity-100 h-4 w-4 inline-flex items-center justify-center rounded hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer transition-opacity"
                    >
                      <Plus className="h-3 w-3" />
                    </button>
                  </div>
                </div>

                {day.items.length === 0 ? (
                  <div className="my-auto text-center text-[10.5px] text-[var(--ink-muted)] opacity-55 group-hover:opacity-90 transition-opacity">
                    {isDropTarget ? 'Drop here' : (day.is_prime ? '+ Open prime' : '+ Add')}
                  </div>
                ) : (
                  day.items.map((it) => {
                    const isDone = it.status === 'done'
                    const dotTone = isDone ? 'ok' : it.status === 'in_progress' ? 'warn' : 'info'
                    const canDrag = it.kind === 'slot' || it.kind === 'producer'
                    const isDraggingThis =
                      dragState?.payload && dragState.payload.id === it.id && dragState.payload.type === it.kind
                    return (
                      <div
                        key={`${it.kind}-${it.id}`}
                        onPointerDown={(e) => {
                          if (canDrag) startPointerDrag(e, { type: it.kind, id: it.id, fromDay: day.date_iso, item: it })
                        }}
                        onClick={(e) => {
                          e.stopPropagation()
                          if (justDraggedRef.current) return
                          if (it.producer_project_id) onJumpToProducer(it.producer_project_id)
                        }}
                        className={cn(
                          'group/item rounded-[6px] border border-[var(--border)] bg-[var(--surface)] px-2 py-1.5 text-[11px] leading-snug transition-[border-color,opacity] hover:border-[var(--border-strong)] touch-none',
                          canDrag && 'cursor-grab active:cursor-grabbing',
                          isDone && 'opacity-65',
                          isDraggingThis && 'opacity-30'
                        )}
                      >
                        <div className="flex items-center justify-between gap-1 mb-0.5">
                          <div className="flex items-center gap-1.5 min-w-0">
                            {it.kind === 'slot' ? (
                              <button
                                type="button"
                                onClick={(e) => { e.stopPropagation(); handleToggleSlot(it.id, !isDone) }}
                                aria-label={isDone ? 'Mark planned' : 'Mark done'}
                                className={cn(
                                  'h-3.5 w-3.5 shrink-0 inline-flex items-center justify-center rounded-[4px] border cursor-pointer transition-colors',
                                  isDone
                                    ? 'bg-[var(--ok)] border-[var(--ok)] text-white'
                                    : 'border-[var(--border-strong)] bg-transparent hover:border-[var(--ink-secondary)]'
                                )}
                              >
                                {isDone && <Check className="h-2.5 w-2.5 stroke-[3]" />}
                              </button>
                            ) : (
                              <StatusDot tone={dotTone} />
                            )}
                            <span className="font-mono-ui text-[10px] font-semibold text-[var(--ink)] truncate">
                              {realTicker(it.ticker) || 'No ticker'}
                            </span>
                          </div>
                          <div className="flex items-center gap-0.5 opacity-0 group-hover/item:opacity-100 transition-opacity">
                            {(it.kind === 'slot' || it.producer_project_id) && (
                              <button
                                type="button"
                                onClick={(e) => { e.stopPropagation(); handleStartSlot(it) }}
                                title={it.producer_project_id ? 'Open in Producer' : 'Start in Producer'}
                                className="h-4 w-4 inline-flex items-center justify-center rounded hover:bg-[var(--surface-hover)] text-[var(--ink-secondary)] cursor-pointer"
                              >
                                <ArrowRight className="h-2.5 w-2.5" />
                              </button>
                            )}
                            {it.kind === 'slot' && (
                              <button
                                type="button"
                                onClick={(e) => { e.stopPropagation(); handleDeleteSlot(it.id) }}
                                title="Remove slot"
                                className="h-4 w-4 inline-flex items-center justify-center rounded hover:bg-[var(--brand-soft)] text-[var(--ink-muted)] hover:text-[var(--brand)] cursor-pointer"
                              >
                                <Trash2 className="h-2.5 w-2.5" />
                              </button>
                            )}
                          </div>
                        </div>
                        <div className={cn('text-[10.5px] text-[var(--ink-secondary)] line-clamp-2', isDone && 'line-through')}>
                          {it.title}
                        </div>
                      </div>
                    )
                  })
                )}
              </div>
              )
            })}
          </div>
        </section>
        )}

        {/* Bottom Workspace: Clean Underline Tabs */}
        <section className="bg-[var(--surface)] min-h-[380px]">
          <div className="flex items-center justify-between gap-4 border-b border-[var(--border)] px-6">
            <div className="flex items-center gap-6" role="tablist">
              {[
                ['ideas', `Ideas (${ideas.length})`],
                ['brief', 'News'],
                ['scorecard', 'Scorecard'],
              ].map(([id, lbl]) => {
                const active = subTab === id
                return (
                  <button
                    key={id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setSubTab(id)}
                    className={cn(
                      'py-3 text-[12.5px] border-b-[1.5px] -mb-px cursor-pointer transition-colors whitespace-nowrap',
                      active
                        ? 'border-[var(--ink)] text-[var(--ink)] font-medium'
                        : 'border-transparent text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                    )}
                  >
                    {lbl}
                  </button>
                )
              })}
            </div>

            <div className="flex items-center gap-2 py-2">
              {subTab === 'scorecard' ? (
                <Button variant="ghost" size="xs" onClick={handleSyncTracker}>
                  <RefreshCw className="h-3 w-3" />
                  Sync Tracker
                </Button>
              ) : (
                <>
                  {briefs.length > 1 && (
                    <Select
                      value={brief?.id || ''}
                      onChange={(e) => load(e.target.value, false)}
                      className="h-7 font-mono-ui text-[11px] text-[var(--ink-secondary)]"
                    >
                      {briefs.map((br) => (
                        <option key={br.id} value={br.id}>
                          {br.brief_date} · {(br.title || 'Brief').slice(0, 26)}
                        </option>
                      ))}
                    </Select>
                  )}
                  {brief?.pdf_path && (
                    <Button variant="ghost" size="xs" onClick={handleOpenBriefPdf}>
                      <FileText className="h-3 w-3" />
                      Brief PDF
                    </Button>
                  )}
                  {dash.csv_latest_date && (
                    <span className="hidden md:inline font-mono-ui text-[11px] text-[var(--ink-muted)]">
                      Stats through {formatPrettyDate(dash.csv_latest_date)}
                    </span>
                  )}
                </>
              )}
            </div>
          </div>

          {/* Tab 1: Scored Video Ideas (Clean Linear Table Rows) */}
          {subTab === 'ideas' && (
            <div>
              {ideas.length === 0 ? (
                <div className="py-16 text-center px-6">
                  <p className="text-[13.5px] font-medium text-[var(--ink)]">No daily market brief loaded yet</p>
                  <p className="mt-1 text-[12.5px] text-[var(--ink-secondary)] max-w-md mx-auto">
                    Run Today&apos;s Brief to scan the market against your 5-tier quota, or import your ChatGPT briefing PDF.
                  </p>
                  <div className="mt-4 flex items-center justify-center gap-2">
                    <Button variant="primary" size="sm" onClick={handleGenerateBrief} disabled={isGen}>
                      <Sparkles className="h-3.5 w-3.5" />
                      Generate Today&apos;s Brief
                    </Button>
                    <Button variant="secondary" size="sm" onClick={() => setImportOpen(true)}>
                      Import Brief PDF
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="overflow-x-auto">
                <div className="divide-y divide-[var(--border)] min-w-[660px]">
                  <div className="grid grid-cols-[74px_minmax(220px,1fr)_118px_76px_132px] gap-3 px-4 xl:px-6 py-2 text-[11px] font-medium uppercase tracking-[0.05em] text-[var(--ink-muted)] bg-[var(--surface-subtle)]">
                    <div>Ticker</div>
                    <div>Video idea</div>
                    <div>Tier</div>
                    <div>Best day</div>
                    <div className="text-right">Action</div>
                  </div>
                  {ideas.map((idea, idx) => {
                    const prio = (idea.priority || '').toLowerCase()
                    const tone = prio.includes('urgent') || prio.includes('1') ? 'danger' : prio.includes('high') ? 'warn' : 'info'
                    return (
                      <div
                        key={idea.id || idx}
                        onPointerDown={(e) => startPointerDrag(e, { type: 'idea', id: idea.id || String(idx), fromDay: null, item: idea })}
                        className="grid grid-cols-[74px_minmax(220px,1fr)_118px_76px_132px] items-center gap-3 px-4 xl:px-6 py-3 hover:bg-[var(--surface-hover)] transition-colors cursor-grab active:cursor-grabbing select-none"
                      >
                        <div className="flex items-center gap-2 font-mono-ui text-[12px] font-semibold text-[var(--ink)]">
                          <StatusDot tone={tone} />
                          {idea.ticker}
                        </div>
                        <div className="min-w-0">
                          <div className="text-[13.5px] font-medium text-[var(--ink)] leading-snug">{idea.title}</div>
                          <div className="mt-0.5 text-[12px] text-[var(--ink-secondary)] leading-relaxed">
                            <span className="font-mono-ui text-[11px] text-[var(--ink-muted)] mr-2">Thumbnail: {idea.thumbnail_hook}</span>
                            {idea.why_now}
                          </div>
                          {idea.guardrail && (
                            <div className="mt-1 text-[11.5px] text-[var(--warn)]">Watch out: {idea.guardrail}</div>
                          )}
                        </div>
                        <div className="font-mono-ui text-[11.5px] text-[var(--ink-secondary)] truncate">{idea.tier}</div>
                        <div className="font-mono-ui text-[11.5px] text-[var(--ink-secondary)]">{briefAge > 0 ? String(idea.recommended_day || '').split(',')[0] : idea.recommended_day}</div>
                        <div className="flex items-center justify-end gap-1.5">
                          <Button variant="ghost" size="xs" onClick={() => handlePinIdea(idea)} title="Pin to Calendar">
                            <Pin className="h-3 w-3" />
                            Pin
                          </Button>
                          <Button variant="secondary" size="xs" onClick={() => handleStartIdea(idea)}>
                            Start
                            <ArrowRight className="h-3 w-3" />
                          </Button>
                        </div>
                      </div>
                    )
                  })}
                </div>
                </div>
              )}
            </div>
          )}

          {/* Tab 2: Market News Desk (Clean 2-Column Editorial Split) */}
          {subTab === 'brief' && (
            <div className="px-6 py-5">
              {!(briefObj.sections || []).length ? (
                <div className="py-12 text-center text-[13px] text-[var(--ink-muted)]">
                  Generate or import a Market Briefing to view the News Desk and On-Air Checklist.
                </div>
              ) : (
                <div className="grid grid-cols-1 lg:grid-cols-[1.55fr_1fr] gap-8">
                  <div className="space-y-6">
                    <div>
                      <h2 className="text-[17px] font-semibold tracking-[-0.02em] text-[var(--ink)]">
                        {briefObj.brief_title || 'Market Close | News Desk'}
                      </h2>
                      <p className="font-mono-ui text-[11.5px] text-[var(--ink-muted)] mt-0.5">
                        {briefObj.brief_subtitle || brief?.brief_date}
                      </p>
                    </div>
                    {(briefObj.sections || []).map((sec, si) => (
                      <div key={si} className="space-y-3">
                        <div className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)] pb-1.5 border-b border-[var(--border)]">
                          {sec.name}
                        </div>
                        <div className="divide-y divide-[var(--border)]">
                          {(sec.items || []).map((it, ii) => (
                            <div key={ii} className="py-3 first:pt-1">
                              <div className="flex items-baseline justify-between gap-3">
                                <div className="text-[13.5px] font-medium text-[var(--ink)]">
                                  <span className="font-mono-ui text-[var(--ink-muted)] mr-1.5">{it.num}</span>
                                  {it.headline}
                                </div>
                                {(it.tickers || []).length > 0 && (
                                  <span className="font-mono-ui text-[11px] text-[var(--ink-muted)] shrink-0">
                                    {it.tickers.join(' · ')}
                                  </span>
                                )}
                              </div>
                              <ul className="mt-1.5 space-y-1 pl-4 list-disc text-[12.5px] text-[var(--ink-secondary)] leading-relaxed">
                                {(it.bullets || []).map((bl, bi) => (
                                  <li key={bi}>{bl}</li>
                                ))}
                              </ul>
                            </div>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>

                  <aside className="lg:border-l lg:border-[var(--border)] lg:pl-6 space-y-6">
                    <div>
                      <div className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)] pb-2 border-b border-[var(--border)]">
                        Catalyst Calendar
                      </div>
                      <div className="divide-y divide-[var(--border)]">
                        {(briefObj.catalysts || []).map((c, ci) => (
                          <div key={ci} className="grid grid-cols-[68px_1fr] gap-3 py-2 text-[12px]">
                            <span className="font-mono-ui font-semibold text-[var(--ink)]">{c.date}</span>
                            <span className="text-[var(--ink-secondary)]">{c.event}</span>
                          </div>
                        ))}
                      </div>
                    </div>

                    <div>
                      <div className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)] pb-2 border-b border-[var(--border)]">
                        On-Air Livestream Checklist
                      </div>
                      <div className="mt-1 space-y-0.5">
                        {(briefObj.on_air_checklist || []).map((item, idx) => {
                          const checked = (brief?.checked_on_air || []).includes(idx)
                          return (
                            <label
                              key={idx}
                              className={cn(
                                'flex items-start gap-2.5 rounded-[7px] px-2 py-1.5 text-[12.5px] cursor-pointer hover:bg-[var(--surface-hover)] transition-colors',
                                checked ? 'text-[var(--ink-muted)] line-through' : 'text-[var(--ink)]'
                              )}
                            >
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={(e) => handleToggleOnAir(idx, e.target.checked)}
                                className="mt-0.5 h-3.5 w-3.5 rounded accent-[var(--ink)] cursor-pointer"
                              />
                              <span>{item}</span>
                            </label>
                          )
                        })}
                      </div>
                    </div>
                  </aside>
                </div>
              )}
            </div>
          )}

          {/* Tab 3: Scorecard & Stage-2 Graduation Watch */}
          {subTab === 'scorecard' && (
            <div>
              {/* Stage-2 Graduation Hairline Strip */}
              <div className="px-6 py-4 border-b border-[var(--border)]">
                <div className="flex items-center justify-between mb-3">
                  <span className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)]">
                    Stage-2 Validation Graduation Watch
                  </span>
                  <span className="font-mono-ui text-[11px] text-[var(--ink-muted)]">
                    Goal: 4 tests · Med ≥15k · CTR ≥6.0% · Subs/1k ≥2.0
                  </span>
                </div>
                <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
                  {(dash.validation_cohort || []).map((v) => (
                    <div
                      key={v.ticker}
                      className="rounded-[10px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3 flex flex-col gap-2"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-mono-ui text-[13px] font-semibold text-[var(--ink)]">{v.ticker}</span>
                        <span className="font-mono-ui text-[11.5px] text-[var(--ink-secondary)]">{v.tests_done}/4</span>
                      </div>
                      <div className="h-[4px] rounded-full bg-[var(--border)] overflow-hidden">
                        <div
                          className={cn('h-full rounded-full', v.graduation_ready ? 'bg-[var(--ok)]' : 'bg-[var(--ink)]')}
                          style={{ width: `${v.progress_pct || 0}%` }}
                        />
                      </div>
                      <div className="flex items-center justify-between text-[11px] font-mono-ui text-[var(--ink-secondary)]">
                        <span className={v.meets_views ? 'text-[var(--ok)]' : ''}>{(v.median_views / 1000).toFixed(1)}k</span>
                        <span className={v.meets_ctr ? 'text-[var(--ok)]' : ''}>{v.avg_ctr ? `${v.avg_ctr.toFixed(1)}%` : '—'}</span>
                        <span className={v.meets_subs ? 'text-[var(--ok)]' : ''}>{v.subs_1k}s</span>
                      </div>
                      <div className="text-[11px] text-[var(--ink-muted)]">
                        {v.graduation_ready
                          ? 'Ready for Tier 1'
                          : v.ready
                          ? `Ready · Test #${v.tests_done + 1}`
                          : `Space ${Math.max(0, 10 - v.days_since)}d`}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Recent Long-Form Video Scorecard Table */}
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-[var(--border)] bg-[var(--surface-subtle)] text-[11px] uppercase tracking-[0.05em] text-[var(--ink-muted)]">
                      <th className="py-2.5 pl-6 pr-3 font-medium">Date</th>
                      <th className="py-2.5 px-3 font-medium">Ticker</th>
                      <th className="py-2.5 px-3 font-medium">Title</th>
                      <th className="py-2.5 px-3 font-medium text-right">Views</th>
                      <th className="py-2.5 px-3 font-medium text-right">CTR</th>
                      <th className="py-2.5 px-3 font-medium text-right">Subs/1k</th>
                      <th className="py-2.5 pl-3 pr-6 font-medium text-right">Verdict</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)] text-[12.5px]">
                    {(pm.recent_videos || []).map((v) => {
                      const tone =
                        v.verdict === 'STRONG PASS'
                          ? 'ok'
                          : v.verdict === 'PASS'
                          ? 'info'
                          : v.verdict === 'MIXED'
                          ? 'warn'
                          : 'danger'
                      return (
                        <tr key={v.id} className="hover:bg-[var(--surface-hover)] transition-colors">
                          <td className="py-2.5 pl-6 pr-3 font-mono-ui text-[11.5px] text-[var(--ink-muted)] whitespace-nowrap">{v.date_iso}</td>
                          <td className="py-2.5 px-3 font-mono-ui text-[12px] font-semibold text-[var(--ink)]">{v.ticker}</td>
                          <td className="py-2.5 px-3 text-[var(--ink)] max-w-[380px] truncate" title={v.title}>{v.title}</td>
                          <td className="py-2.5 px-3 font-mono-ui text-right text-[var(--ink)]">{fmtNum(v.views)}</td>
                          <td className="py-2.5 px-3 font-mono-ui text-right text-[var(--ink-secondary)]">
                            {v.ctr != null ? `${v.ctr.toFixed(2)}%` : '—'}
                          </td>
                          <td className="py-2.5 px-3 font-mono-ui text-right text-[var(--ink-secondary)]">{v.subs_1k.toFixed(2)}</td>
                          <td className="py-2.5 pl-3 pr-6 text-right">
                            <span className="inline-flex items-center gap-1.5 font-mono-ui text-[11px] text-[var(--ink-secondary)]">
                              <StatusDot tone={tone} />
                              {v.verdict}
                            </span>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </section>
      </div>

      {/* Import Brief Modal */}
      <Modal
        open={importOpen}
        onOpenChange={setImportOpen}
        title="Import Market Briefing"
        description="Browse a ChatGPT briefing PDF/text file or paste the briefing below to extract the On-Air Checklist and scored video ideas."
      >
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-[12px] text-[var(--ink-secondary)]">Or drag &amp; drop a PDF straight onto the Planner window.</span>
            <Button variant="secondary" size="xs" onClick={handlePickBriefPdf}>
              <FileText className="h-3.5 w-3.5" />
              Browse PDF / TXT…
            </Button>
          </div>
          <Textarea
            rows={7}
            value={pasteText}
            onChange={(e) => setPasteText(e.target.value)}
            placeholder="Paste your ChatGPT Market News Desk briefing text here…"
          />
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" size="sm" onClick={() => setImportOpen(false)}>Cancel</Button>
            <Button variant="primary" size="sm" onClick={handleSubmitPastedBrief}>Parse &amp; Score Ideas</Button>
          </div>
        </div>
      </Modal>

      {/* Schedule Slot Modal */}
      <Modal
        open={Boolean(slotModalDay)}
        onOpenChange={(o) => !o && setSlotModalDay(null)}
        title={
          slotModalDay && typeof slotModalDay === 'object'
            ? `Schedule Video · ${slotModalDay.dow}, ${slotModalDay.label}${slotModalDay.is_prime ? ' ★ Prime' : ''}`
            : `Schedule Video · ${slotModalDay || ''}`
        }
        description="Plan a slot on your weekly schedule. You can drag it between days or launch it into Producer anytime."
        maxWidth="max-w-[480px]"
      >
        <div className="space-y-3.5">
          <div>
            <label className="block text-[11.5px] font-medium text-[var(--ink-secondary)] mb-1.5">Tier Slot</label>
            <SegmentedControl
              value={slotTier}
              onChange={setSlotTier}
              options={[
                { value: 'Tier 1 Core', label: 'Tier 1 Core' },
                { value: 'Tier 2 Validation', label: 'Tier 2 Val' },
                { value: 'Tier 3 Wrapper', label: 'Tier 3 Wrap' },
                { value: 'Exploratory', label: 'Exploratory' },
              ]}
            />
          </div>
          <div className="grid grid-cols-[130px_1fr] gap-2.5">
            <div>
              <label className="block text-[11.5px] font-medium text-[var(--ink-secondary)] mb-1">Ticker</label>
              <Input
                value={slotTicker}
                onChange={(e) => setSlotTicker(e.target.value.toUpperCase())}
                placeholder="SOFI, MU…"
                className="font-mono-ui uppercase"
                autoFocus
              />
            </div>
            <div>
              <label className="block text-[11.5px] font-medium text-[var(--ink-secondary)] mb-1">Working Title / Topic</label>
              <Input
                value={slotTitle}
                onChange={(e) => setSlotTitle(e.target.value)}
                placeholder="Angle or video title…"
                onKeyDown={(e) => e.key === 'Enter' && handleAddSlot()}
              />
            </div>
          </div>
          <div>
            <label className="block text-[11.5px] font-medium text-[var(--ink-secondary)] mb-1">Notes / Seed Pitch (optional)</label>
            <Textarea
              rows={2}
              value={slotNotes}
              onChange={(e) => setSlotNotes(e.target.value)}
              placeholder="Optional talking points — passed directly to Producer when you click →"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2 border-t border-[var(--border)]">
            <Button variant="ghost" size="sm" onClick={() => setSlotModalDay(null)}>Cancel</Button>
            <Button variant="primary" size="sm" onClick={handleAddSlot}>
              <CalendarPlus className="h-3.5 w-3.5" />
              Add to Schedule
            </Button>
          </div>
        </div>
      </Modal>

      {/* Silky floating pointer-drag ghost card (zero WKWebView Cocoa drag involvement!) */}
      {dragState && (
        <div
          className="fixed z-50 pointer-events-none rounded-[8px] border border-[var(--ink)] bg-[var(--surface)] px-3 py-2 text-[11.5px] max-w-[210px]"
          style={{
            left: dragState.x + 12,
            top: dragState.y + 12,
            boxShadow: 'var(--shadow-popover)',
          }}
        >
          <div className="font-mono-ui text-[10px] font-semibold text-[var(--ink)]">
            {realTicker(dragState.payload.item?.ticker) || 'No ticker'}
          </div>
          <div className="text-[11px] text-[var(--ink-secondary)] truncate">
            {dragState.payload.item?.title || ''}
          </div>
        </div>
      )}
    </div>
  )
}

function MetricCell({ label, dotTone, value, sub, last }) {
  return (
    <div className={cn('px-6 py-3.5', !last && 'border-r border-[var(--border)]')}>
      <div className="flex items-center justify-between text-[11.5px] text-[var(--ink-secondary)] mb-1">
        <span>{label}</span>
        <StatusDot tone={dotTone} />
      </div>
      <div className="flex items-baseline gap-2.5 flex-wrap">
        <span className="text-[19px] font-semibold tracking-[-0.025em] text-[var(--ink)] tabular-nums">{value}</span>
        <span className="text-[11.5px] text-[var(--ink-muted)] truncate">{sub}</span>
      </div>
    </div>
  )
}
