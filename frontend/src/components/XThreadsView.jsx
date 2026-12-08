import React, { useState, useEffect, useMemo, useCallback, useRef } from 'react'
import { toast } from 'sonner'
import {
  AlertCircle,
  ArrowUpRight,
  CalendarClock,
  Check,
  ChevronDown,
  ChevronRight,
  Clock,
  Copy,
  Edit3,
  ExternalLink,
  FolderOpen,
  Image as ImageIcon,
  Layers,
  Loader2,
  MessageSquareText,
  RefreshCw,
  Search,
  Sparkles,
  Wand2,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { api } from '@/lib/api'
import { STAGE_META, formatPrettyDate, stagePillStyle, stageShortLabel } from '@/lib/stages'
import { Button, Input, SegmentedControl, Select, StatusDot, Tag, Textarea } from '@/components/ui/primitives'
import { TickerBadge } from '@/components/ui/TickerBadge'

const X_STATUS_META = {
  not_started: { label: 'Not Synthesized', short: 'Needs AI', tone: 'neutral', dot: 'muted' },
  draft_ready: { label: 'Draft Ready', short: 'Draft Ready', tone: 'warn', dot: 'warn' },
  scheduled_x: { label: 'Scheduled on X', short: 'Scheduled', tone: 'info', dot: 'info' },
  posted_x: { label: 'Posted on X', short: 'Posted', tone: 'ok', dot: 'ok' },
}

const PRIORITY_RANK = { urgent: 0, high: 1, normal: 2, evergreen: 3 }
const PRIORITY_TONE = { urgent: 'danger', high: 'warn', normal: 'info', evergreen: 'ok' }
const STAGE_RANK = { packaging: 0, scheduled: 1, published: 2 }

function copyToClipboard(text, msg = 'Copied to clipboard') {
  if (!text) return
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard
      .writeText(text)
      .then(() => toast.success(msg))
      .catch(() => fallbackCopy(text, msg))
  } else {
    fallbackCopy(text, msg)
  }
}

function fallbackCopy(text, msg) {
  const ta = document.createElement('textarea')
  ta.value = text
  ta.style.position = 'fixed'
  ta.style.opacity = '0'
  document.body.appendChild(ta)
  ta.select()
  try {
    document.execCommand('copy')
    toast.success(msg)
  } catch {
    toast.error('Copy failed — select text manually')
  }
  document.body.removeChild(ta)
}

function findMatchingSlide(slides, pickFilename) {
  if (!Array.isArray(slides) || !slides.length || !pickFilename) return null
  const needle = pickFilename.trim().toLowerCase()
  const exact = slides.find((s) => s.filename.toLowerCase() === needle)
  if (exact) return exact
  return slides.find((s) => needle.includes(s.filename.toLowerCase()) || s.filename.toLowerCase().includes(needle)) || null
}

export function XThreadsView({
  subView = 'library', // 'library' | 'cadence'
  onSubViewChange,
  onOpenInStudio,
  onCountsChange,
}) {
  const [items, setItems] = useState([])
  const [counts, setCounts] = useState({ total: 0, packaging: 0, scheduled: 0, published: 0, synthesized: 0, generating: 0, scheduled_x: 0, posted_x: 0, needs_x: 0 })
  const [playbook, setPlaybook] = useState(null)
  const [loading, setLoading] = useState(true)
  const [syncing, setSyncing] = useState(false)

  // Library filters & sort
  const [stageFilter, setStageFilter] = useState('all') // all | packaging | scheduled | published
  const [tickerFilter, setTickerFilter] = useState('all')
  const [xStatusFilter, setXStatusFilter] = useState('all')
  const [formatFilter, setFormatFilter] = useState('all')
  const [searchQuery, setSearchQuery] = useState('')
  const [sortBy, setSortBy] = useState('date_desc')

  // Active selected video
  const [selectedId, setSelectedId] = useState(null)

  // Synthesis controls
  const [formatOverride, setFormatOverride] = useState('auto')
  const [customDirection, setCustomDirection] = useState('')
  const [showSteerBox, setShowSteerBox] = useState(false)

  // Inline editing state
  const [editingPostIdx, setEditingPostIdx] = useState(null)
  const [editingPostDraft, setEditingPostDraft] = useState('')
  const [editingReply, setEditingReply] = useState(false)
  const [editingReplyDraft, setEditingReplyDraft] = useState('')
  const [showAllSlides, setShowAllSlides] = useState(false)
  const [copiedKey, setCopiedKey] = useState('')
  const [savingMeta, setSavingMeta] = useState(false)

  const notesTimerRef = useRef(null)

  const loadLibrary = useCallback(async ({ sync = false, silent = false } = {}) => {
    if (!silent) setLoading(true)
    if (sync) setSyncing(true)
    try {
      const res = await api('GET', `/api/x-threads/library${sync ? '?sync=1' : ''}`)
      if (res.error) {
        if (!silent) toast.error(res.error)
        return
      }
      const nextItems = Array.isArray(res.items) ? res.items : []
      setItems(nextItems)
      if (res.counts) {
        setCounts(res.counts)
        if (onCountsChange) onCountsChange(res.counts)
      }
      if (res.playbook) setPlaybook(res.playbook)
      setSelectedId((prev) => {
        if (prev && nextItems.some((it) => it.project_id === prev)) return prev
        return nextItems[0]?.project_id || null
      })
    } finally {
      setLoading(false)
      setSyncing(false)
    }
  }, [onCountsChange])

  useEffect(() => {
    loadLibrary({ sync: false, silent: false })
  }, [loadLibrary])

  // Poll cleanly while any video is actively synthesizing
  const hasGenerating = useMemo(
    () => items.some((it) => it.x_thread?.status === 'generating'),
    [items]
  )
  useEffect(() => {
    if (!hasGenerating) return undefined
    const timer = setInterval(() => {
      loadLibrary({ sync: false, silent: true })
    }, 2500)
    return () => clearInterval(timer)
  }, [hasGenerating, loadLibrary])

  // Unique tickers for dropdown
  const tickers = useMemo(() => {
    const s = new Set(items.map((it) => it.ticker).filter(Boolean))
    return Array.from(s).sort()
  }, [items])

  // Filtered & sorted library list
  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    const list = items.filter((it) => {
      const xt = it.x_thread || {}
      const strat = xt.strategy || {}
      if (stageFilter !== 'all' && it.stage !== stageFilter) return false
      if (tickerFilter !== 'all' && it.ticker !== tickerFilter) return false
      if (xStatusFilter !== 'all' && (xt.x_status || 'not_started') !== xStatusFilter) return false
      if (formatFilter !== 'all' && (xt.recommended_format || strat.recommended_format || '') !== formatFilter) return false
      if (q) {
        const hay = [
          it.title,
          it.ticker,
          it.stage,
          it.desc_intro,
          strat.catalyst_tag,
          strat.when_to_post,
          ...(Array.isArray(strat.main_points) ? strat.main_points : []),
        ]
          .filter(Boolean)
          .join(' ')
          .toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })

    const sorted = [...list]
    sorted.sort((a, b) => {
      const xa = a.x_thread || {}
      const xb = b.x_thread || {}
      const sa = xa.strategy || {}
      const sb = xb.strategy || {}
      if (sortBy === 'date_desc') {
        return (b.sort_date || '').localeCompare(a.sort_date || '') || (b.updated_at || '').localeCompare(a.updated_at || '')
      }
      if (sortBy === 'date_asc') {
        return (a.sort_date || '').localeCompare(b.sort_date || '')
      }
      if (sortBy === 'priority') {
        const pa = PRIORITY_RANK[sa.priority_level] ?? 9
        const pb = PRIORITY_RANK[sb.priority_level] ?? 9
        if (pa !== pb) return pa - pb
        return (b.sort_date || '').localeCompare(a.sort_date || '')
      }
      if (sortBy === 'stage') {
        const ra = STAGE_RANK[a.stage] ?? 9
        const rb = STAGE_RANK[b.stage] ?? 9
        if (ra !== rb) return ra - rb
        return (b.sort_date || '').localeCompare(a.sort_date || '')
      }
      if (sortBy === 'ticker') {
        return (a.ticker || '').localeCompare(b.ticker || '') || (b.sort_date || '').localeCompare(a.sort_date || '')
      }
      if (sortBy === 'x_status') {
        const order = { draft_ready: 0, not_started: 1, scheduled_x: 2, posted_x: 3 }
        const oa = order[xa.x_status || 'not_started'] ?? 9
        const ob = order[xb.x_status || 'not_started'] ?? 9
        if (oa !== ob) return oa - ob
        return (b.sort_date || '').localeCompare(a.sort_date || '')
      }
      return 0
    })
    return sorted
  }, [items, stageFilter, tickerFilter, xStatusFilter, formatFilter, searchQuery, sortBy])

  const selectedItem = useMemo(() => {
    if (!filteredItems.length) return items.find((i) => i.project_id === selectedId) || null
    return filteredItems.find((i) => i.project_id === selectedId) || filteredItems[0]
  }, [filteredItems, items, selectedId])

  // Reset inline editor state when switching videos
  useEffect(() => {
    setEditingPostIdx(null)
    setEditingReply(false)
    setShowAllSlides(false)
    setShowSteerBox(false)
    setCustomDirection('')
    setFormatOverride('auto')
  }, [selectedItem?.project_id])

  const patchLocalItem = useCallback((updated) => {
    if (!updated?.project_id) return
    setItems((prev) => prev.map((it) => (it.project_id === updated.project_id ? updated : it)))
  }, [])

  const handleSynthesize = async (projectId, opts = {}) => {
    const res = await api('POST', `/api/x-threads/projects/${projectId}/synthesize`, {
      format_override: opts.format_override || formatOverride || 'auto',
      custom_direction: opts.custom_direction !== undefined ? opts.custom_direction : customDirection,
    })
    if (res.error) {
      toast.error(res.error)
      return
    }
    if (res.item) patchLocalItem(res.item)
    setShowSteerBox(false)
    toast.success('Finance X Producer started synthesizing your brief & posts…')
  }

  const handleUpdateX = async (projectId, patch, quiet = false) => {
    setSavingMeta(true)
    try {
      const res = await api('PUT', `/api/x-threads/projects/${projectId}`, patch)
      if (res.error) {
        toast.error(res.error)
        return
      }
      if (res.item) patchLocalItem(res.item)
      if (!quiet) toast.success('Saved')
      // Refresh counts quietly
      loadLibrary({ sync: false, silent: true })
    } finally {
      setSavingMeta(false)
    }
  }

  const handleClearError = async (projectId) => {
    const res = await api('POST', `/api/x-threads/projects/${projectId}/clear-error`, {})
    if (res.item) patchLocalItem(res.item)
  }

  const handleRevealSlide = async (projectId, filename = '') => {
    const res = await api('POST', `/api/x-threads/projects/${projectId}/reveal-slide`, { filename })
    if (res.error) toast.error(res.error)
    else toast.success(filename ? `Revealed ${filename} in Finder` : 'Opened visuals folder in Finder')
  }

  const flashCopy = (key, text, msg) => {
    copyToClipboard(text, msg)
    setCopiedKey(key)
    setTimeout(() => setCopiedKey((cur) => (cur === key ? '' : cur)), 1400)
  }

  const copyFullThread = (item) => {
    const strat = item?.x_thread?.strategy || {}
    const posts = Array.isArray(strat.posts) ? strat.posts : []
    if (!posts.length) return
    const body = posts
      .map((p, idx) => {
        const hdr = posts.length > 1 ? `[${p.label || `Post ${idx + 1}/${posts.length}`}]` : '[Standalone Long-Form X Post]'
        return `${hdr}\n${p.text}`
      })
      .join('\n\n---\n\n')
    const reply = (strat.reply_plug || '').trim()
    const full = reply ? `${body}\n\n---\n\n[Self-Reply — Post 2–5 min later]\n${reply}` : body
    flashCopy(`full-${item.project_id}`, full, `Copied full $${item.ticker} X package`)
  }

  const handleSavePostEdit = async (item, idx) => {
    const strat = item?.x_thread?.strategy || {}
    const posts = Array.isArray(strat.posts) ? [...strat.posts] : []
    if (!posts[idx]) return
    posts[idx] = { ...posts[idx], text: editingPostDraft }
    await handleUpdateX(item.project_id, { posts }, false)
    setEditingPostIdx(null)
  }

  const handleSaveReplyEdit = async (item) => {
    await handleUpdateX(item.project_id, { reply_plug: editingReplyDraft }, false)
    setEditingReply(false)
  }

  const handleNotesChange = (projectId, val) => {
    // Update local state immediately for snappy typing, debounce DB write
    setItems((prev) =>
      prev.map((it) =>
        it.project_id === projectId
          ? { ...it, x_thread: { ...(it.x_thread || {}), user_notes: val } }
          : it
      )
    )
    if (notesTimerRef.current) clearTimeout(notesTimerRef.current)
    notesTimerRef.current = setTimeout(() => {
      handleUpdateX(projectId, { user_notes: val }, true)
    }, 650)
  }

  const clearFilters = () => {
    setStageFilter('all')
    setTickerFilter('all')
    setXStatusFilter('all')
    setFormatFilter('all')
    setSearchQuery('')
  }

  // Cadence queue sorted by Priority then X Status then Date
  const cadenceRows = useMemo(() => {
    return [...items].sort((a, b) => {
      const xa = a.x_thread || {}
      const xb = b.x_thread || {}
      const sa = xa.strategy || {}
      const sb = xb.strategy || {}
      const pa = PRIORITY_RANK[sa.priority_level] ?? 5
      const pb = PRIORITY_RANK[sb.priority_level] ?? 5
      if (pa !== pb) return pa - pb
      return (b.sort_date || '').localeCompare(a.sort_date || '')
    })
  }, [items])

  return (
    <div className="flex h-full w-full flex-col overflow-hidden bg-[var(--bg)] text-[var(--ink)]">
      {/* Top Header */}
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface)] px-5 py-3">
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[8px] bg-[var(--cta-bg)] text-[var(--cta-ink)] font-bold text-[13px]">
            X
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-[15px] font-semibold tracking-[-0.015em] text-[var(--ink)]">
                X Threads Producer
              </h1>
              <Tag tone="neutral">@FunOfInvesting</Tag>
              <span className="text-[11.5px] text-[var(--ink-muted)] hidden sm:inline">
                Packaging · Scheduled · Published only
              </span>
            </div>
            <div className="flex items-center gap-3 text-[11.5px] text-[var(--ink-secondary)] mt-0.5 tabular-nums">
              <span>{counts.total} eligible videos</span>
              <span className="text-[var(--ink-muted)]">·</span>
              <span>{counts.synthesized} synthesized</span>
              <span className="text-[var(--ink-muted)]">·</span>
              <span className="text-[var(--ok)]">{counts.scheduled_x + counts.posted_x} scheduled/posted on X</span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <SegmentedControl
            value={subView}
            onChange={(v) => onSubViewChange && onSubViewChange(v)}
            options={[
              { value: 'library', label: `Thread Library (${counts.total})` },
              { value: 'cadence', label: 'Cadence & Playbook' },
            ]}
          />
          <Button
            variant="secondary"
            size="sm"
            disabled={syncing}
            onClick={() => loadLibrary({ sync: true, silent: false })}
            title="Sync folders from Production/ and refresh library"
          >
            <RefreshCw className={cn('h-3.5 w-3.5', syncing && 'animate-spin')} />
            <span>Sync</span>
          </Button>
        </div>
      </header>

      {/* ==================== SUB-VIEW 1: THREAD LIBRARY ==================== */}
      {subView === 'library' && (
        <div className="flex flex-1 min-h-0 flex-col overflow-hidden">
          {/* Filter & Sort Toolbar */}
          <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-[var(--border)] bg-[var(--surface-subtle)] px-5 py-2.5">
            {/* Video Stage Pills (ONLY Packaging / Scheduled / Published) */}
            <div className="flex items-center gap-1 rounded-[8px] border border-[var(--border)] bg-[var(--surface)] p-0.5">
              {[
                { id: 'all', label: `All (${counts.total})`, dot: null },
                { id: 'packaging', label: `Packaging (${counts.packaging})`, dot: STAGE_META.packaging.dot },
                { id: 'scheduled', label: `Scheduled (${counts.scheduled})`, dot: STAGE_META.scheduled.dot },
                { id: 'published', label: `Published (${counts.published})`, dot: STAGE_META.published.dot },
              ].map((opt) => {
                const active = stageFilter === opt.id
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setStageFilter(opt.id)}
                    className={cn(
                      'inline-flex items-center gap-1.5 rounded-[6px] px-2.5 py-1 text-[11.5px] font-medium cursor-pointer transition-colors whitespace-nowrap',
                      active
                        ? 'bg-[var(--cta-bg)] text-[var(--cta-ink)]'
                        : 'text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:bg-[var(--surface-hover)]'
                    )}
                  >
                    {opt.dot && <span className={cn('h-1.5 w-1.5 rounded-full', opt.dot)} />}
                    <span>{opt.label}</span>
                  </button>
                )
              })}
            </div>

            {/* Search */}
            <div className="relative min-w-[180px] flex-1 max-w-[260px]">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--ink-muted)]" />
              <Input
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search ticker, title, thesis…"
                className="h-8 pl-8 text-[12px]"
              />
            </div>

            {/* Ticker Filter */}
            <Select
              value={tickerFilter}
              onChange={(e) => setTickerFilter(e.target.value)}
              className="h-8 text-[12px] min-w-[110px]"
            >
              <option value="all">All Tickers</option>
              {tickers.map((t) => (
                <option key={t} value={t}>
                  ${t}
                </option>
              ))}
            </Select>

            {/* X Queue Status Filter */}
            <Select
              value={xStatusFilter}
              onChange={(e) => setXStatusFilter(e.target.value)}
              className="h-8 text-[12px] min-w-[130px]"
            >
              <option value="all">All X States</option>
              <option value="not_started">Needs Synthesis</option>
              <option value="draft_ready">Draft Ready</option>
              <option value="scheduled_x">Scheduled on X</option>
              <option value="posted_x">Posted on X</option>
            </Select>

            {/* Recommended Format Filter */}
            <Select
              value={formatFilter}
              onChange={(e) => setFormatFilter(e.target.value)}
              className="h-8 text-[12px] min-w-[125px]"
            >
              <option value="all">All Formats</option>
              <option value="thread">Tight Thread</option>
              <option value="long_form">Long-Form Post</option>
            </Select>

            {/* Sort */}
            <div className="flex items-center gap-1.5 ml-auto">
              <span className="text-[11.5px] text-[var(--ink-muted)]">Sort:</span>
              <Select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value)}
                className="h-8 text-[12px] min-w-[140px]"
              >
                <option value="date_desc">Newest First</option>
                <option value="date_asc">Oldest First</option>
                <option value="priority">Producer Priority</option>
                <option value="stage">Video Stage</option>
                <option value="ticker">Ticker (A → Z)</option>
                <option value="x_status">X Status</option>
              </Select>
            </div>
          </div>

          {/* Master-Detail Split Body */}
          <div className="grid flex-1 min-h-0 grid-cols-1 lg:grid-cols-[340px_1fr] xl:grid-cols-[380px_1fr] overflow-hidden">
            {/* LEFT MASTER LIST */}
            <div className="flex flex-col min-h-0 border-r border-[var(--border)] bg-[var(--bg)] overflow-y-auto p-3 space-y-2">
              {loading && !items.length ? (
                <div className="flex flex-col items-center justify-center py-14 text-[12.5px] text-[var(--ink-muted)] gap-2">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Loading packaged &amp; published videos…</span>
                </div>
              ) : filteredItems.length === 0 ? (
                <div className="surface-card rounded-[11px] p-6 text-center space-y-2.5">
                  <MessageSquareText className="h-5 w-5 mx-auto text-[var(--ink-muted)]" />
                  <div className="text-[13px] font-medium text-[var(--ink)]">
                    {items.length === 0
                      ? 'No Packaging, Scheduled, or Published videos yet'
                      : 'No videos match these filters'}
                  </div>
                  <p className="text-[12px] text-[var(--ink-secondary)] leading-relaxed">
                    {items.length === 0
                      ? 'Once a video reaches Stage 5 (Packaging), Stage 6 (Scheduled), or Stage 7 (Published) in Video Studio, it automatically appears here.'
                      : 'Try clearing a filter or switching back to All eligible videos.'}
                  </p>
                  {items.length > 0 && (
                    <Button size="xs" variant="secondary" onClick={clearFilters}>
                      Clear Filters
                    </Button>
                  )}
                </div>
              ) : (
                filteredItems.map((it) => {
                  const xt = it.x_thread || {}
                  const strat = xt.strategy || {}
                  const isSelected = selectedItem?.project_id === it.project_id
                  const xMeta = X_STATUS_META[xt.x_status || 'not_started'] || X_STATUS_META.not_started
                  const isGen = xt.status === 'generating'
                  const recFmt = xt.recommended_format || strat.recommended_format || ''
                  const slotLabel = xt.scheduled_for || strat.when_to_post || ''

                  return (
                    <button
                      key={it.project_id}
                      type="button"
                      onClick={() => setSelectedId(it.project_id)}
                      className={cn(
                        'w-full text-left rounded-[10px] p-3 border transition-all cursor-pointer space-y-2',
                        isSelected
                          ? 'bg-[var(--surface)] border-[var(--ink-secondary)] shadow-xs'
                          : 'bg-[var(--surface)]/70 border-[var(--border)] hover:border-[var(--border-strong)] hover:bg-[var(--surface)]'
                      )}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <TickerBadge ticker={it.ticker} size="sm" />
                          <span
                            className={cn(
                              'inline-flex items-center rounded-[5px] border px-1.5 py-0.5 text-[10px] font-medium whitespace-nowrap',
                              stagePillStyle(it.stage)
                            )}
                          >
                            {stageShortLabel(it.stage)}
                          </span>
                          {strat.catalyst_tag && (
                            <Tag tone={PRIORITY_TONE[strat.priority_level] || 'neutral'} className="text-[10px] px-1.5 py-0">
                              {strat.catalyst_tag}
                            </Tag>
                          )}
                        </div>
                        <span className="font-mono-ui text-[10.5px] text-[var(--ink-muted)] shrink-0">
                          {formatPrettyDate(it.sort_date, { includeRelative: true }) || it.sort_date}
                        </span>
                      </div>

                      <div className="text-[13px] font-medium leading-snug text-[var(--ink)] line-clamp-2">
                        {it.title}
                      </div>

                      <div className="flex items-center justify-between gap-2 pt-1.5 border-t border-[var(--border)] text-[11px]">
                        <div className="flex items-center gap-1.5 min-w-0">
                          {isGen ? (
                            <span className="inline-flex items-center gap-1.5 text-[var(--info)] font-medium">
                              <StatusDot tone="info" pulse />
                              <span>Synthesizing…</span>
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1.5 text-[var(--ink-secondary)] font-medium">
                              <StatusDot tone={xMeta.dot} />
                              <span>{xMeta.short}</span>
                            </span>
                          )}
                          {recFmt && (
                            <span className="text-[var(--ink-muted)] truncate">
                              · {recFmt === 'long_form' ? 'Long-Form' : `${(strat.posts || []).length || '4–7'}p Thread`}
                            </span>
                          )}
                        </div>
                        {it.slides_count > 0 && (
                          <span className="inline-flex items-center gap-1 text-[var(--ink-muted)] shrink-0 tabular-nums">
                            <ImageIcon className="h-3 w-3" />
                            {it.slides_count}
                          </span>
                        )}
                      </div>

                      {slotLabel && (
                        <div className="flex items-center gap-1.5 text-[11px] text-[var(--ink-muted)] truncate">
                          <Clock className="h-3 w-3 shrink-0" />
                          <span className="truncate">{slotLabel}</span>
                        </div>
                      )}
                    </button>
                  )
                })
              )}
            </div>

            {/* RIGHT DETAIL STUDIO */}
            <div className="min-h-0 overflow-y-auto bg-[var(--bg)] p-5">
              {!selectedItem ? (
                <div className="flex h-full items-center justify-center text-[13px] text-[var(--ink-muted)]">
                  Select a packaged, scheduled, or published video from the library.
                </div>
              ) : (
                <DetailStudio
                  item={selectedItem}
                  formatOverride={formatOverride}
                  setFormatOverride={setFormatOverride}
                  customDirection={customDirection}
                  setCustomDirection={setCustomDirection}
                  showSteerBox={showSteerBox}
                  setShowSteerBox={setShowSteerBox}
                  editingPostIdx={editingPostIdx}
                  setEditingPostIdx={setEditingPostIdx}
                  editingPostDraft={editingPostDraft}
                  setEditingPostDraft={setEditingPostDraft}
                  editingReply={editingReply}
                  setEditingReply={setEditingReply}
                  editingReplyDraft={editingReplyDraft}
                  setEditingReplyDraft={setEditingReplyDraft}
                  showAllSlides={showAllSlides}
                  setShowAllSlides={setShowAllSlides}
                  copiedKey={copiedKey}
                  savingMeta={savingMeta}
                  onSynthesize={handleSynthesize}
                  onUpdateX={handleUpdateX}
                  onClearError={handleClearError}
                  onRevealSlide={handleRevealSlide}
                  onFlashCopy={flashCopy}
                  onCopyFull={copyFullThread}
                  onSavePostEdit={handleSavePostEdit}
                  onSaveReplyEdit={handleSaveReplyEdit}
                  onNotesChange={handleNotesChange}
                  onOpenInStudio={onOpenInStudio}
                />
              )}
            </div>
          </div>
        </div>
      )}

      {/* ==================== SUB-VIEW 2: CADENCE & PLAYBOOK ==================== */}
      {subView === 'cadence' && (
        <div className="flex-1 min-h-0 overflow-y-auto p-5">
          <div className="mx-auto max-w-6xl space-y-5">
            {/* Producer Playbook Card */}
            <div className="surface-card rounded-[12px] p-5 space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[var(--info)]">
                    Finance X Producer Operating System
                  </div>
                  <h2 className="text-[16px] font-semibold text-[var(--ink)] mt-0.5">
                    @FunOfInvesting Posting Frequency, Timing &amp; Format Rules
                  </h2>
                </div>
                <Tag tone="ok">{playbook?.target_cadence || '5–6 flagship posts / week'}</Tag>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {(playbook?.rules || []).map((rule) => (
                  <div
                    key={rule.id}
                    className="rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3.5 space-y-1"
                  >
                    <div className="text-[12.5px] font-semibold text-[var(--ink)]">{rule.title}</div>
                    <p className="text-[12px] text-[var(--ink-secondary)] leading-relaxed">{rule.body}</p>
                  </div>
                ))}
              </div>
            </div>

            {/* Live X Publishing Queue Table */}
            <div className="surface-card rounded-[12px] overflow-hidden">
              <div className="flex items-center justify-between gap-3 px-5 py-3.5 border-b border-[var(--border)]">
                <div>
                  <h3 className="text-[14px] font-semibold text-[var(--ink)]">
                    Active X Distribution Queue ({cadenceRows.length} Eligible Videos)
                  </h3>
                  <p className="text-[12px] text-[var(--ink-secondary)] mt-0.5">
                    Only Packaging, Scheduled, and Published videos appear here. Click any video to review or synthesize its Finance X Producer recommendation.
                  </p>
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse min-w-[760px]">
                  <thead>
                    <tr className="border-b border-[var(--border)] bg-[var(--surface-subtle)] text-[11px] uppercase tracking-[0.04em] text-[var(--ink-muted)]">
                      <th className="py-2.5 px-4 font-semibold">Recommended Slot (ET)</th>
                      <th className="py-2.5 px-3 font-semibold">Ticker</th>
                      <th className="py-2.5 px-3 font-semibold">Video &amp; Stage</th>
                      <th className="py-2.5 px-3 font-semibold">X Format</th>
                      <th className="py-2.5 px-3 font-semibold">X Queue</th>
                      <th className="py-2.5 px-4 text-right font-semibold">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)] text-[12.5px]">
                    {cadenceRows.map((it) => {
                      const xt = it.x_thread || {}
                      const strat = xt.strategy || {}
                      const xMeta = X_STATUS_META[xt.x_status || 'not_started'] || X_STATUS_META.not_started
                      const slot = xt.scheduled_for || strat.when_to_post || 'Not synthesized yet'
                      const recFmt = xt.recommended_format || strat.recommended_format || ''

                      return (
                        <tr
                          key={it.project_id}
                          className="hover:bg-[var(--surface-hover)] transition-colors"
                        >
                          <td className="py-3 px-4 whitespace-nowrap">
                            <div className={cn('font-medium', strat.when_to_post || xt.scheduled_for ? 'text-[var(--ink)]' : 'text-[var(--ink-muted)]')}>
                              {slot}
                            </div>
                            {strat.catalyst_tag && (
                              <Tag tone={PRIORITY_TONE[strat.priority_level] || 'neutral'} className="mt-1 text-[10px]">
                                {strat.catalyst_tag}
                              </Tag>
                            )}
                          </td>
                          <td className="py-3 px-3 whitespace-nowrap">
                            <TickerBadge ticker={it.ticker} size="sm" />
                          </td>
                          <td className="py-3 px-3 max-w-[300px]">
                            <div className="font-medium text-[var(--ink)] truncate">{it.title}</div>
                            <div className="flex items-center gap-2 mt-0.5 text-[11px] text-[var(--ink-muted)]">
                              <span className={cn('rounded border px-1.5 py-0 text-[10px]', stagePillStyle(it.stage))}>
                                {stageShortLabel(it.stage)}
                              </span>
                              <span>{it.sort_date}</span>
                              {it.slides_count > 0 && <span>· {it.slides_count} slides</span>}
                            </div>
                          </td>
                          <td className="py-3 px-3 whitespace-nowrap text-[12px]">
                            {recFmt ? (
                              <span className="font-medium text-[var(--info)]">
                                {strat.format_label || (recFmt === 'long_form' ? 'Standalone Long-Form' : 'Tight Thread')}
                              </span>
                            ) : (
                              <span className="text-[var(--ink-muted)]">—</span>
                            )}
                          </td>
                          <td className="py-3 px-3 whitespace-nowrap">
                            <span className="inline-flex items-center gap-1.5 text-[12px]">
                              <StatusDot tone={xt.status === 'generating' ? 'info' : xMeta.dot} pulse={xt.status === 'generating'} />
                              <span>{xt.status === 'generating' ? 'Synthesizing…' : xMeta.label}</span>
                            </span>
                          </td>
                          <td className="py-3 px-4 text-right whitespace-nowrap">
                            <Button
                              size="xs"
                              variant={xt.status === 'ready' ? 'secondary' : 'primary'}
                              onClick={() => {
                                setSelectedId(it.project_id)
                                if (onSubViewChange) onSubViewChange('library')
                              }}
                            >
                              {xt.status === 'ready' ? 'Open Posts' : 'Open & Synthesize'}
                            </Button>
                          </td>
                        </tr>
                      )
                    })}
                    {cadenceRows.length === 0 && (
                      <tr>
                        <td colSpan={6} className="py-10 text-center text-[12.5px] text-[var(--ink-muted)]">
                          No videos in Packaging, Scheduled, or Published stages yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function DetailStudio({
  item,
  formatOverride,
  setFormatOverride,
  customDirection,
  setCustomDirection,
  showSteerBox,
  setShowSteerBox,
  editingPostIdx,
  setEditingPostIdx,
  editingPostDraft,
  setEditingPostDraft,
  editingReply,
  setEditingReply,
  editingReplyDraft,
  setEditingReplyDraft,
  showAllSlides,
  setShowAllSlides,
  copiedKey,
  savingMeta,
  onSynthesize,
  onUpdateX,
  onClearError,
  onRevealSlide,
  onFlashCopy,
  onCopyFull,
  onSavePostEdit,
  onSaveReplyEdit,
  onNotesChange,
  onOpenInStudio,
}) {
  const xt = item.x_thread || {}
  const strat = xt.strategy || {}
  const isGenerating = xt.status === 'generating'
  const isReady = xt.status === 'ready' && Array.isArray(strat.posts) && strat.posts.length > 0
  const recFmt = xt.recommended_format || strat.recommended_format || 'thread'
  const isThread = recFmt === 'thread'
  const posts = Array.isArray(strat.posts) ? strat.posts : []
  const mainPoints = Array.isArray(strat.main_points) ? strat.main_points : []
  const visualPicks = Array.isArray(strat.visual_picks) ? strat.visual_picks : []

  return (
    <div className="mx-auto max-w-4xl space-y-4 pb-10">
      {/* 1. Video Header & Synthesis Action Bar */}
      <div className="surface-card rounded-[12px] p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1.5 min-w-0 flex-1">
            <div className="flex items-center gap-2 flex-wrap">
              <TickerBadge ticker={item.ticker} size="md" />
              <span
                className={cn(
                  'inline-flex items-center rounded-[5px] border px-2 py-0.5 text-[11px] font-medium',
                  stagePillStyle(item.stage)
                )}
              >
                {STAGE_META[item.stage]?.label || item.stage}
              </span>
              {item.sort_date && (
                <span className="font-mono-ui text-[11.5px] text-[var(--ink-muted)]">
                  {formatPrettyDate(item.sort_date, { includeRelative: true }) || item.sort_date}
                </span>
              )}
              {item.word_count > 0 && (
                <span className="text-[11.5px] text-[var(--ink-muted)] tabular-nums">
                  · {item.word_count.toLocaleString()} words
                </span>
              )}
              {item.slides_count > 0 && (
                <span className="text-[11.5px] text-[var(--ink-muted)] tabular-nums">
                  · {item.slides_count} slides on disk
                </span>
              )}
            </div>
            <h2 className="text-[17px] font-semibold leading-snug text-[var(--ink)]">{item.title}</h2>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {onOpenInStudio && (
              <Button
                variant="ghost"
                size="xs"
                onClick={() => onOpenInStudio(item.project_id)}
                title="Open this video in Video Studio"
              >
                <span>Open in Studio</span>
                <ArrowUpRight className="h-3.5 w-3.5" />
              </Button>
            )}
          </div>
        </div>

        {/* Synthesis Controls Row */}
        <div className="flex flex-wrap items-center gap-2 pt-3 border-t border-[var(--border)]">
          <Select
            value={formatOverride}
            onChange={(e) => setFormatOverride(e.target.value)}
            className="h-8 text-[12px] min-w-[205px]"
            disabled={isGenerating}
          >
            <option value="auto">Format: Auto (Producer Decides)</option>
            <option value="long_form">Force: Standalone Long-Form</option>
            <option value="thread">Force: Tight 4–7 Post Thread</option>
          </Select>

          <Button
            variant="secondary"
            size="sm"
            disabled={isGenerating}
            onClick={() => setShowSteerBox((s) => !s)}
          >
            <Wand2 className="h-3.5 w-3.5" />
            <span>{showSteerBox ? 'Hide Direction' : 'Steer Angle'}</span>
          </Button>

          <Button
            variant="primary"
            size="sm"
            disabled={isGenerating}
            onClick={() => onSynthesize(item.project_id)}
          >
            {isGenerating ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>Synthesizing…</span>
              </>
            ) : (
              <>
                <Sparkles className="h-3.5 w-3.5" />
                <span>{isReady ? 'Regenerate X Producer Plan' : 'Synthesize X Producer Plan'}</span>
              </>
            )}
          </Button>

          {isReady && (
            <Button
              variant="secondary"
              size="sm"
              className="ml-auto"
              onClick={() => onCopyFull(item)}
            >
              {copiedKey === `full-${item.project_id}` ? (
                <Check className="h-3.5 w-3.5 text-[var(--ok)]" />
              ) : (
                <Copy className="h-3.5 w-3.5" />
              )}
              <span>Copy Full {isThread ? 'Thread' : 'Post'} + Reply</span>
            </Button>
          )}
        </div>

        {showSteerBox && (
          <div className="space-y-2 rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3 anim-fade">
            <label className="text-[11.5px] font-medium text-[var(--ink-secondary)] block">
              Optional Producer Direction (guides synthesis)
            </label>
            <Input
              value={customDirection}
              onChange={(e) => setCustomDirection(e.target.value)}
              placeholder='e.g. "Lead with the valuation table", "Make it sharper around Dec 9 FOMC", "Keep it strictly 5 posts"'
              className="h-8 text-[12.5px]"
            />
          </div>
        )}
      </div>

      {/* Generating Banner */}
      {isGenerating && (
        <div className="surface-card rounded-[12px] p-5 border border-[var(--info)]/35 flex items-start gap-3 anim-fade">
          <Loader2 className="h-4 w-4 text-[var(--info)] animate-spin mt-0.5 shrink-0" />
          <div className="space-y-1">
            <div className="text-[13px] font-semibold text-[var(--ink)]">
              Finance X Producer is synthesizing your plan…
            </div>
            <p className="text-[12px] text-[var(--ink-secondary)] leading-relaxed">
              Reading the video script, ticker continuity memory, <code className="font-mono-ui text-[11px]">Tevis_Voice_Style.md</code>, available slides, and your active X queue to decide format, ET timing, cadence, visual picks, and ready-to-post copy ($0 local Antigravity).
            </p>
          </div>
        </div>
      )}

      {/* Error Banner */}
      {xt.status === 'error' && xt.error_text && (
        <div className="surface-card rounded-[12px] p-4 border border-[var(--brand)]/40 bg-[var(--brand-soft)]/30 flex items-start justify-between gap-3">
          <div className="flex items-start gap-2.5">
            <AlertCircle className="h-4 w-4 text-[var(--brand)] mt-0.5 shrink-0" />
            <div className="space-y-0.5">
              <div className="text-[12.5px] font-semibold text-[var(--ink)]">Synthesis failed</div>
              <p className="text-[12px] text-[var(--ink-secondary)]">{xt.error_text}</p>
            </div>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <Button size="xs" variant="secondary" onClick={() => onClearError(item.project_id)}>
              Dismiss
            </Button>
            <Button size="xs" variant="primary" onClick={() => onSynthesize(item.project_id)}>
              Retry
            </Button>
          </div>
        </div>
      )}

      {/* Empty Pre-Synthesis State */}
      {!isReady && !isGenerating && (
        <div className="surface-card rounded-[12px] p-6 space-y-4">
          <div className="space-y-1">
            <div className="text-[14px] font-semibold text-[var(--ink)]">
              Ready for Finance X Producer Synthesis
            </div>
            <p className="text-[12.5px] text-[var(--ink-secondary)] leading-relaxed">
              Click <strong>Synthesize X Producer Plan</strong> above and your X Social Media Manager will inspect this video’s script, slides, and your active posting queue to recommend whether to run a <strong>Standalone Long-Form Post</strong> or a <strong>Tight 4–7 Post Thread</strong>, exact ET timing, cadence spacing, slide picks, and full copy in your voice.
            </p>
          </div>

          {item.desc_intro && (
            <div className="rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3.5 space-y-1">
              <div className="text-[11px] font-semibold uppercase tracking-[0.05em] text-[var(--ink-muted)]">
                Packaged YouTube Intro Preview
              </div>
              <p className="text-[12.5px] text-[var(--ink-secondary)] leading-relaxed whitespace-pre-wrap">
                {item.desc_intro}
              </p>
            </div>
          )}

          {item.slides_count > 0 && (
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[11.5px] font-medium text-[var(--ink-secondary)]">
                  Available Video Slides on Disk ({item.slides_count})
                </span>
                <Button size="xs" variant="ghost" onClick={() => onRevealSlide(item.project_id, '')}>
                  <FolderOpen className="h-3.5 w-3.5" />
                  <span>Open Folder</span>
                </Button>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                {item.slides.slice(0, 4).map((s) => (
                  <div
                    key={s.filename}
                    className="rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] overflow-hidden"
                  >
                    <img
                      src={`/api/x-threads/projects/${item.project_id}/slide/${encodeURIComponent(s.filename)}`}
                      alt={s.filename}
                      className="aspect-video w-full object-cover bg-black/20"
                      loading="lazy"
                    />
                    <div className="px-2 py-1 text-[10.5px] font-mono-ui text-[var(--ink-muted)] truncate">
                      {s.filename}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* ==================== SYNTHESIZED PRODUCER BRIEF ==================== */}
      {isReady && (
        <>
          {/* 2. Producer Strategy & Queue Tracking Card */}
          <div className="surface-card rounded-[12px] p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 flex-wrap">
                <CalendarClock className="h-4 w-4 text-[var(--info)]" />
                <h3 className="text-[14px] font-semibold text-[var(--ink)]">
                  Finance X Producer Recommendation
                </h3>
                <Tag tone="info">
                  {strat.format_label || (isThread ? `Tight ${posts.length}-Post Thread` : 'Standalone Long-Form (X Premium)')}
                </Tag>
                {strat.catalyst_tag && (
                  <Tag tone={PRIORITY_TONE[strat.priority_level] || 'neutral'}>
                    {strat.catalyst_tag}
                  </Tag>
                )}
              </div>
              {xt.generated_at && (
                <span className="font-mono-ui text-[11px] text-[var(--ink-muted)]">
                  Synthesized {xt.generated_at}
                </span>
              )}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div className="rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3.5 space-y-1">
                <div className="text-[11px] font-semibold uppercase tracking-[0.05em] text-[var(--ink-muted)]">
                  When to Post
                </div>
                <div className="text-[13px] font-semibold text-[var(--ink)]">
                  {strat.when_to_post || 'See schedule slot below'}
                </div>
                {strat.timing_rationale && (
                  <p className="text-[12px] text-[var(--ink-secondary)] leading-relaxed">
                    {strat.timing_rationale}
                  </p>
                )}
              </div>

              <div className="rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3.5 space-y-1">
                <div className="text-[11px] font-semibold uppercase tracking-[0.05em] text-[var(--ink-muted)]">
                  Frequency &amp; Cadence Rule
                </div>
                <p className="text-[12.5px] text-[var(--ink)] leading-relaxed">
                  {strat.frequency_and_cadence}
                </p>
              </div>
            </div>

            {strat.format_rationale && (
              <div className="rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3.5 space-y-1">
                <div className="text-[11px] font-semibold uppercase tracking-[0.05em] text-[var(--ink-muted)]">
                  Why {isThread ? 'a Thread' : 'Standalone Long-Form'} Wins Here
                </div>
                <p className="text-[12.5px] text-[var(--ink-secondary)] leading-relaxed">
                  {strat.format_rationale}
                </p>
              </div>
            )}

            {/* Editable X Queue Tracking Bar */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 pt-3 border-t border-[var(--border)]">
              <div className="space-y-1">
                <label className="text-[11px] font-medium text-[var(--ink-muted)] block">X Queue Status</label>
                <Select
                  value={xt.x_status || 'draft_ready'}
                  onChange={(e) => onUpdateX(item.project_id, { x_status: e.target.value })}
                  className="h-8 w-full text-[12px]"
                  disabled={savingMeta}
                >
                  <option value="draft_ready">Draft Ready</option>
                  <option value="scheduled_x">Scheduled on X</option>
                  <option value="posted_x">Posted on X</option>
                  <option value="not_started">Needs Revision</option>
                </Select>
              </div>

              <div className="space-y-1">
                <label className="text-[11px] font-medium text-[var(--ink-muted)] block">Your Scheduled Slot</label>
                <Input
                  defaultValue={xt.scheduled_for || strat.when_to_post || ''}
                  key={`sched-${item.project_id}-${xt.scheduled_for}`}
                  onBlur={(e) => {
                    if (e.target.value !== (xt.scheduled_for || '')) {
                      onUpdateX(item.project_id, { scheduled_for: e.target.value }, true)
                    }
                  }}
                  placeholder="e.g. Thu, Dec 10 · 8:15 AM ET"
                  className="h-8 text-[12px]"
                />
              </div>

              <div className="space-y-1">
                <label className="text-[11px] font-medium text-[var(--ink-muted)] block">Published X URL</label>
                <div className="flex items-center gap-1.5">
                  <Input
                    defaultValue={xt.posted_url || ''}
                    key={`url-${item.project_id}-${xt.posted_url}`}
                    onBlur={(e) => {
                      if (e.target.value !== (xt.posted_url || '')) {
                        onUpdateX(item.project_id, { posted_url: e.target.value }, true)
                      }
                    }}
                    placeholder="https://x.com/FunOfInvesting/status/…"
                    className="h-8 text-[12px]"
                  />
                  {xt.posted_url && /^https?:\/\//i.test(xt.posted_url) && (
                    <a
                      href={xt.posted_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] hover:bg-[var(--surface-hover)] text-[var(--ink-secondary)]"
                      title="Open live X post"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  )}
                </div>
              </div>
            </div>
          </div>

          {/* 3. Synthesized Main Points */}
          {mainPoints.length > 0 && (
            <div className="surface-card rounded-[12px] p-5 space-y-2.5">
              <h3 className="text-[13.5px] font-semibold text-[var(--ink)]">
                Synthesized Main Points
              </h3>
              <ul className="space-y-2">
                {mainPoints.map((pt, i) => (
                  <li key={i} className="flex items-start gap-2.5 text-[12.5px] leading-relaxed text-[var(--ink-secondary)]">
                    <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-[var(--info)] shrink-0" />
                    <span>{pt}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* 4. Visual Attachment Picks (with real slide previews!) */}
          {(visualPicks.length > 0 || item.slides_count > 0) && (
            <div className="surface-card rounded-[12px] p-5 space-y-3.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <ImageIcon className="h-4 w-4 text-[var(--info)]" />
                  <h3 className="text-[13.5px] font-semibold text-[var(--ink)]">
                    Recommended Visual Attachments (1–2 Slides / Charts)
                  </h3>
                </div>
                {item.slides_count > 0 && (
                  <Button size="xs" variant="ghost" onClick={() => onRevealSlide(item.project_id, '')}>
                    <FolderOpen className="h-3.5 w-3.5" />
                    <span>Open Slides Folder</span>
                  </Button>
                )}
              </div>

              <div className="space-y-3">
                {visualPicks.map((vp, idx) => {
                  const matchedSlide = findMatchingSlide(item.slides, vp.slide_filename)
                  return (
                    <div
                      key={idx}
                      className="rounded-[10px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3.5 flex flex-col sm:flex-row gap-3.5 items-start"
                    >
                      {matchedSlide && (
                        <div className="w-full sm:w-48 shrink-0 rounded-[7px] overflow-hidden border border-[var(--border)] bg-black/25">
                          <img
                            src={`/api/x-threads/projects/${item.project_id}/slide/${encodeURIComponent(matchedSlide.filename)}`}
                            alt={matchedSlide.filename}
                            className="aspect-video w-full object-cover"
                            loading="lazy"
                          />
                        </div>
                      )}
                      <div className="min-w-0 flex-1 space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-[12.5px] font-semibold text-[var(--ink)] break-all">
                            {idx + 1}. {vp.slide_filename}
                          </span>
                          <Tag tone="info">{vp.placement}</Tag>
                        </div>
                        <p className="text-[12px] text-[var(--ink-secondary)] leading-relaxed">{vp.why}</p>
                        {matchedSlide && (
                          <div className="pt-1">
                            <Button
                              size="xs"
                              variant="secondary"
                              onClick={() => onRevealSlide(item.project_id, matchedSlide.filename)}
                            >
                              <FolderOpen className="h-3 w-3" />
                              <span>Reveal Slide in Finder</span>
                            </Button>
                          </div>
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>

              {item.slides_count > 0 && (
                <div className="pt-1">
                  <button
                    type="button"
                    onClick={() => setShowAllSlides((s) => !s)}
                    className="inline-flex items-center gap-1.5 text-[12px] font-medium text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
                  >
                    {showAllSlides ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                    <span>Browse all {item.slides_count} rendered slides from this video</span>
                  </button>
                  {showAllSlides && (
                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 mt-3 anim-fade">
                      {item.slides.map((s) => (
                        <div
                          key={s.filename}
                          className="rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] overflow-hidden group"
                        >
                          <img
                            src={`/api/x-threads/projects/${item.project_id}/slide/${encodeURIComponent(s.filename)}`}
                            alt={s.filename}
                            className="aspect-video w-full object-cover bg-black/25"
                            loading="lazy"
                          />
                          <div className="p-2 flex items-center justify-between gap-1.5">
                            <span className="font-mono-ui text-[10.5px] text-[var(--ink-secondary)] truncate" title={s.filename}>
                              {s.filename}
                            </span>
                            <button
                              type="button"
                              onClick={() => onRevealSlide(item.project_id, s.filename)}
                              className="text-[10.5px] font-medium text-[var(--info)] hover:underline shrink-0 cursor-pointer"
                            >
                              Finder
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* 5. Ready-to-Post Copy (Posts + Self-Reply Plug) */}
          <div className="surface-card rounded-[12px] p-5 space-y-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-[14px] font-semibold text-[var(--ink)]">
                  Recommended {isThread ? `Thread (${posts.length} Posts)` : 'Standalone Long-Form Post'}
                </h3>
                <p className="text-[11.5px] text-[var(--ink-muted)] mt-0.5">
                  Calibrated to @FunOfInvesting voice · Click Edit on any post to fine-tune and auto-save
                </p>
              </div>
              <Button size="xs" variant="primary" onClick={() => onCopyFull(item)}>
                {copiedKey === `full-${item.project_id}` ? (
                  <Check className="h-3.5 w-3.5" />
                ) : (
                  <Copy className="h-3.5 w-3.5" />
                )}
                <span>Copy All</span>
              </Button>
            </div>

            <div className="space-y-3">
              {posts.map((p, idx) => {
                const isEditing = editingPostIdx === idx
                const textNow = isEditing ? editingPostDraft : (p.text || '')
                const charLen = textNow.length
                const overLimit = isThread && charLen > 280
                const copyId = `post-${item.project_id}-${idx}`

                return (
                  <div
                    key={idx}
                    className="rounded-[10px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] p-4 space-y-2.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--border)]">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-[12px] font-semibold text-[var(--ink)]">
                          {p.label || (isThread ? `Post ${idx + 1}/${posts.length}` : 'Standalone Long-Form Post')}
                        </span>
                        <span
                          className={cn(
                            'font-mono-ui text-[11px]',
                            isThread
                              ? overLimit
                                ? 'text-[var(--warn)] font-semibold'
                                : 'text-[var(--ok)]'
                              : 'text-[var(--ink-muted)]'
                          )}
                        >
                          {isThread ? `${charLen} / 280 chars` : `${charLen.toLocaleString()} chars (X Premium)`}
                        </span>
                      </div>

                      <div className="flex items-center gap-1.5">
                        {isEditing ? (
                          <>
                            <Button size="xs" variant="ghost" onClick={() => setEditingPostIdx(null)}>
                              Cancel
                            </Button>
                            <Button size="xs" variant="primary" onClick={() => onSavePostEdit(item, idx)}>
                              Save
                            </Button>
                          </>
                        ) : (
                          <>
                            <Button
                              size="xs"
                              variant="ghost"
                              onClick={() => {
                                setEditingPostIdx(idx)
                                setEditingPostDraft(p.text || '')
                              }}
                            >
                              <Edit3 className="h-3 w-3" />
                              <span>Edit</span>
                            </Button>
                            <Button
                              size="xs"
                              variant="secondary"
                              onClick={() => onFlashCopy(copyId, p.text || '', `${p.label || `Post ${idx + 1}`} copied`)}
                            >
                              {copiedKey === copyId ? (
                                <Check className="h-3 w-3 text-[var(--ok)]" />
                              ) : (
                                <Copy className="h-3 w-3" />
                              )}
                              <span>{copiedKey === copyId ? 'Copied' : 'Copy'}</span>
                            </Button>
                          </>
                        )}
                      </div>
                    </div>

                    {p.attachment_hint && (
                      <div className="flex items-center gap-1.5 rounded-[6px] border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1.5 text-[11.5px] text-[var(--info)]">
                        <ImageIcon className="h-3.5 w-3.5 shrink-0" />
                        <span className="truncate">{p.attachment_hint}</span>
                      </div>
                    )}

                    {isEditing ? (
                      <Textarea
                        value={editingPostDraft}
                        onChange={(e) => setEditingPostDraft(e.target.value)}
                        rows={isThread ? 5 : 14}
                        className="text-[13px] leading-relaxed"
                      />
                    ) : (
                      <div className="whitespace-pre-wrap text-[13.5px] leading-[1.58] text-[var(--ink)] select-text">
                        {p.text}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>

            {/* Self-Reply YouTube Plug */}
            <div className="rounded-[10px] border border-[var(--ok)]/35 bg-[var(--surface-subtle)] p-4 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--border)]">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-[12px] font-semibold text-[var(--ok)]">
                    Self-Reply Plug (Post 2–5 Min Later)
                  </span>
                  <span className="text-[11px] text-[var(--ink-muted)]">
                    Keeps external YouTube links out of Post 1 to protect reach
                  </span>
                </div>
                <div className="flex items-center gap-1.5">
                  {editingReply ? (
                    <>
                      <Button size="xs" variant="ghost" onClick={() => setEditingReply(false)}>
                        Cancel
                      </Button>
                      <Button size="xs" variant="primary" onClick={() => onSaveReplyEdit(item)}>
                        Save
                      </Button>
                    </>
                  ) : (
                    <>
                      <Button
                        size="xs"
                        variant="ghost"
                        onClick={() => {
                          setEditingReply(true)
                          setEditingReplyDraft(strat.reply_plug || '')
                        }}
                      >
                        <Edit3 className="h-3 w-3" />
                        <span>Edit</span>
                      </Button>
                      <Button
                        size="xs"
                        variant="secondary"
                        onClick={() => onFlashCopy(`reply-${item.project_id}`, strat.reply_plug || '', 'Reply plug copied')}
                      >
                        {copiedKey === `reply-${item.project_id}` ? (
                          <Check className="h-3 w-3 text-[var(--ok)]" />
                        ) : (
                          <Copy className="h-3 w-3" />
                        )}
                        <span>{copiedKey === `reply-${item.project_id}` ? 'Copied' : 'Copy Reply'}</span>
                      </Button>
                    </>
                  )}
                </div>
              </div>

              {editingReply ? (
                <Textarea
                  value={editingReplyDraft}
                  onChange={(e) => setEditingReplyDraft(e.target.value)}
                  rows={3}
                  className="text-[13px]"
                />
              ) : (
                <div className="whitespace-pre-wrap text-[13px] leading-relaxed text-[var(--ink)] select-text">
                  {strat.reply_plug || 'Full video breakdown on YouTube:\n\n[Paste YouTube URL]'}
                </div>
              )}
            </div>
          </div>

          {/* 6. Engagement Playbook & Producer Notes */}
          <div className="surface-card rounded-[12px] p-5 space-y-3.5">
            {strat.engagement_playbook && (
              <div className="rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3.5 space-y-1">
                <div className="text-[11px] font-semibold uppercase tracking-[0.05em] text-[var(--ink-muted)]">
                  Engagement &amp; Follow-Up Move
                </div>
                <p className="text-[12.5px] text-[var(--ink-secondary)] leading-relaxed">
                  {strat.engagement_playbook}
                </p>
              </div>
            )}

            <div className="space-y-1.5">
              <label className="text-[11.5px] font-medium text-[var(--ink-secondary)] block">
                Your Notes (Auto-Saved)
              </label>
              <Textarea
                value={xt.user_notes || ''}
                onChange={(e) => onNotesChange(item.project_id, e.target.value)}
                rows={2}
                placeholder="Log bookmark rate, tweak ideas, or follow-up quote-tweet angle…"
                className="text-[12.5px]"
              />
            </div>
          </div>
        </>
      )}
    </div>
  )
}
