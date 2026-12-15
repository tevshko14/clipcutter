import React, { useState, useEffect, useMemo, useCallback, useRef } from 'react'
import { toast } from 'sonner'
import {
  AlertCircle,
  ArrowLeft,
  ArrowUpRight,
  Bookmark,
  Check,
  Copy,
  ExternalLink,
  FolderOpen,
  Heart,
  Image as ImageIcon,
  ImagePlus,
  Loader2,
  MessageCircle,
  MessageSquareText,
  RefreshCw,
  Repeat2,
  Search,
  Send,
  SlidersHorizontal,
  Sparkles,
  Wand2,
  X,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { api } from '@/lib/api'
import { STAGE_META, formatPrettyDate, stagePillStyle, stageShortLabel } from '@/lib/stages'
import { Button, Input, Select, StatusDot, Tag, Textarea } from '@/components/ui/primitives'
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

const X_NUMBER_RE = /(?:\$\s?\d[\d,.]*\s*[KMBTkmbt]?|\b\d+(?:\.\d+)?\s*(?:%|x\b|X\b|B\b|M\b|K\b|T\b|bps|MW|GW|billion|million|trillion|thousand|shares|quarters|months|years|days|weeks)\b|\b\d{1,3}(?:,\d{3})+\b)/i
const X_CLOCK_RE = /\b(?:202[4-9]|203\d|Q[1-4](?:\s*'?\d{2,4})?|next\s+\d+\s+(?:days|weeks|months|quarters|years)|last\s+\d+\s+(?:days|weeks|months|quarters|years)|past\s+\d+\s+(?:days|weeks|months|years)|by\s+20\d\d|within\s+\d+|over\s+the\s+next|this\s+(?:week|month|quarter|year)|today|tomorrow|yesterday|tonight|earnings|lock-?up|10-?Q|10-?K|8-?K|FOMC|Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|pre-?market|after\s+hours|\d+\s*(?:days|weeks|months|years)\s+(?:ago|out|left|away))\b/i
const X_CLICK_REASON_RE = /(?:\?|:\s*$|\b(?:why|how|what|here'?s|missed|missing|wrong|backwards|catch|trap|mistake|real\s+story|actually|nobody|most\s+investors|wall\s+street|consensus|math|breakdown|risk|asymmetry|hidden|thread|look\s+closer|matters|ignores?|underestimat\w+|overlook\w+|mispric\w+|truth)\b)/im
const X_SLOP_PHRASES = [
  ["let's dive in", 'Avoid cliché "Let\'s dive in"'],
  ["here's what you need to know", 'Avoid generic "Here\'s what you need to know"'],
  ['buckle up', 'Avoid hype filler "Buckle up"'],
  ['fast forward to today', 'Avoid LLM cliché "Fast forward to today"'],
  ['game changer', 'Avoid hype buzzword "game changer"'],
  ['a thread', 'Drop "a thread" label'],
]
const X_EMOJI_SPAM_RE = /[🔥🚨🧵👇🚀💥🤯💰⚡]/g

/** Live client-side mirror of `cc_x_threads.score_x_hook` for instant feedback as Tevis edits Post 1. */
function scoreXHookLive(text) {
  const raw = (text || '').trim()
  if (!raw) {
    return {
      score: 0,
      grade: 'weak',
      first_line_chars: 0,
      checks: [
        { id: 'real_number', label: 'Concrete Number', passed: false },
        { id: 'short_first_line', label: 'Punchy Opener', passed: false },
        { id: 'click_reason', label: 'Reason to Read', passed: false },
        { id: 'timeframe_clock', label: 'Clock / Horizon', passed: false },
      ],
      slop_warnings: [],
    }
  }
  const win = raw.slice(0, 360)
  const firstLine = raw.split(/\r?\n/).map((l) => l.trim()).find(Boolean) || raw
  const firstLineChars = firstLine.length
  const hasNumber = X_NUMBER_RE.test(win)
  const shortOpener = firstLineChars >= 18 && firstLineChars <= 115
  const hasClickReason = X_CLICK_REASON_RE.test(win)
  const hasClock = X_CLOCK_RE.test(win)
  const lower = win.toLowerCase()
  const slopWarnings = []
  for (const [phrase, msg] of X_SLOP_PHRASES) {
    if (lower.includes(phrase)) slopWarnings.push(msg)
  }
  const emojiMatches = win.match(X_EMOJI_SPAM_RE) || []
  if (emojiMatches.length >= 2) slopWarnings.push('Trim hype emojis for clean institutional voice')
  const score = Math.max(
    0,
    Math.min(
      100,
      (hasNumber ? 25 : 0) +
        (shortOpener ? 25 : 0) +
        (hasClickReason ? 25 : 0) +
        (hasClock ? 25 : 0) -
        (slopWarnings.length ? 15 : 0)
    )
  )
  const grade = score >= 75 ? 'strong' : score >= 50 ? 'solid' : 'weak'
  return {
    score,
    grade,
    first_line_chars: firstLineChars,
    checks: [
      { id: 'real_number', label: 'Concrete Number', passed: hasNumber },
      { id: 'short_first_line', label: 'Punchy Opener', passed: shortOpener },
      { id: 'click_reason', label: 'Reason to Read', passed: hasClickReason },
      { id: 'timeframe_clock', label: 'Clock / Horizon', passed: hasClock },
    ],
    slop_warnings: slopWarnings,
  }
}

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

/** Auto-growing seamless textarea that looks and feels like native X post text. */
function AutoGrowPostInput({ value, onChange, onBlur, placeholder, disabled, className }) {
  const ref = useRef(null)

  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.max(el.scrollHeight, 52)}px`
  }, [value])

  return (
    <textarea
      ref={ref}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      onBlur={onBlur}
      disabled={disabled}
      placeholder={placeholder}
      rows={2}
      className={cn(
        'w-full min-w-0 resize-none overflow-hidden rounded-[8px] border border-transparent bg-transparent px-1.5 py-1 -mx-1.5',
        'text-[14.5px] leading-[1.48] text-[var(--ink)] placeholder:text-[var(--ink-muted)] break-words',
        'hover:bg-[var(--surface-hover)]/60 focus:bg-[var(--surface)] focus:border-[var(--border-strong)] focus:outline-none',
        'transition-colors duration-150',
        disabled && 'opacity-60',
        className
      )}
    />
  )
}

/** Authentic X-style media preview grid (1-up 16:9, 2-up side-by-side, 3-4-up 2x2). */
function XMediaPreviewGrid({ projectId, filenames, onRemove, onReveal, onZoom }) {
  if (!Array.isArray(filenames) || filenames.length === 0) return null
  const imgs = filenames.slice(0, 4)

  return (
    <div
      className={cn(
        'mt-2.5 w-full min-w-0 overflow-hidden rounded-[14px] border border-[var(--border-strong)] bg-black/20 grid gap-[2px]',
        imgs.length === 1 ? 'grid-cols-1' : 'grid-cols-2'
      )}
    >
      {imgs.map((fn, i) => {
        const src = `/api/x-threads/projects/${projectId}/slide/${encodeURIComponent(fn)}`
        const spanFirst = imgs.length === 3 && i === 0
        return (
          <div
            key={fn}
            className={cn(
              'relative group min-w-0 overflow-hidden bg-black/30',
              imgs.length === 1 ? 'aspect-video' : spanFirst ? 'row-span-2 min-h-[180px]' : 'aspect-video'
            )}
          >
            <img
              src={src}
              alt={fn}
              loading="lazy"
              onClick={() => onZoom && onZoom({ fn, src })}
              className="h-full w-full object-cover cursor-zoom-in transition-transform duration-200 group-hover:scale-[1.01]"
            />
            <div className="absolute top-2 right-2 flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onReveal && onReveal(fn)
                }}
                title="Reveal slide in Finder to drag into X"
                className="inline-flex items-center gap-1 rounded-full bg-black/75 backdrop-blur-xs px-2 py-1 text-[10.5px] font-medium text-white hover:bg-black/90 cursor-pointer"
              >
                <FolderOpen className="h-3 w-3" />
                <span>Finder</span>
              </button>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onRemove && onRemove(fn)
                }}
                title="Remove image from this post"
                className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-black/75 backdrop-blur-xs text-white hover:bg-black/90 cursor-pointer"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
            <div className="pointer-events-none absolute bottom-1.5 left-1.5 max-w-[85%] rounded bg-black/65 px-1.5 py-0.5 font-mono-ui text-[10px] text-white/90 truncate opacity-0 group-hover:opacity-100 transition-opacity">
              {fn}
            </div>
          </div>
        )
      })}
    </div>
  )
}

export function XThreadsView({
  onOpenInStudio,
  onCountsChange,
}) {
  const rootRef = useRef(null)
  const [containerWidth, setContainerWidth] = useState(1200)

  // Measure the true canvas width (excluding the app sidebar) so layout never breaks at any window size
  useEffect(() => {
    const el = rootRef.current
    if (!el) return undefined
    const measure = () => {
      const w = el.getBoundingClientRect().width
      if (w > 0) setContainerWidth(Math.round(w))
    }
    measure()
    if (typeof ResizeObserver === 'undefined') return undefined
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const isCompactMode = containerWidth < 780
  const isWideToolbar = containerWidth >= 1140
  const masterWidth = containerWidth >= 1140 ? 336 : containerWidth >= 960 ? 290 : 264

  const [items, setItems] = useState([])
  const [counts, setCounts] = useState({ total: 0, packaging: 0, scheduled: 0, published: 0, synthesized: 0, generating: 0, scheduled_x: 0, posted_x: 0, needs_x: 0 })
  const [loading, setLoading] = useState(true)
  const [syncing, setSyncing] = useState(false)

  // Library filters & sort
  const [stageFilter, setStageFilter] = useState('all')
  const [tickerFilter, setTickerFilter] = useState('all')
  const [xStatusFilter, setXStatusFilter] = useState('all')
  const [formatFilter, setFormatFilter] = useState('all')
  const [searchQuery, setSearchQuery] = useState('')
  const [sortBy, setSortBy] = useState('date_desc')
  const [filtersExpanded, setFiltersExpanded] = useState(false)

  // Active selected video + compact-mode detail drill-in state
  const [selectedId, setSelectedId] = useState(null)
  const [compactDetailOpen, setCompactDetailOpen] = useState(false)

  // Whole-thread synthesis controls
  const [formatOverride, setFormatOverride] = useState('auto')
  const [customDirection, setCustomDirection] = useState('')
  const [showSteerBox, setShowSteerBox] = useState(false)

  // Per-post Ask AI queries & busy state
  const [aiQueries, setAiQueries] = useState({})
  const [rewritingMap, setRewritingMap] = useState({})

  // Slide picker popover & lightbox
  const [pickerPostIdx, setPickerPostIdx] = useState(null)
  const [lightboxSlide, setLightboxSlide] = useState(null)

  // Copy feedback & auto-save indicator
  const [copiedKey, setCopiedKey] = useState('')
  const [saveBadge, setSaveBadge] = useState('')
  const saveTimerRef = useRef(null)
  const notesTimerRef = useRef(null)

  const activeSecondaryFilterCount =
    (tickerFilter !== 'all' ? 1 : 0) +
    (xStatusFilter !== 'all' ? 1 : 0) +
    (formatFilter !== 'all' ? 1 : 0)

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

  const tickers = useMemo(() => {
    const s = new Set(items.map((it) => it.ticker).filter(Boolean))
    return Array.from(s).sort()
  }, [items])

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

  useEffect(() => {
    setPickerPostIdx(null)
    setShowSteerBox(false)
    setCustomDirection('')
    setFormatOverride('auto')
  }, [selectedItem?.project_id])

  const handleSelectItem = (projectId) => {
    setSelectedId(projectId)
    if (isCompactMode) setCompactDetailOpen(true)
  }

  const patchLocalItem = useCallback((updated) => {
    if (!updated?.project_id) return
    setItems((prev) => prev.map((it) => (it.project_id === updated.project_id ? updated : it)))
  }, [])

  const showSavedFlash = useCallback(() => {
    setSaveBadge('Saved')
    setTimeout(() => setSaveBadge((cur) => (cur === 'Saved' ? '' : cur)), 1500)
  }, [])

  const persistPatch = useCallback(async (projectId, patch, { toastMsg = '' } = {}) => {
    const res = await api('PUT', `/api/x-threads/projects/${projectId}`, patch)
    if (res.error) {
      toast.error(res.error)
      return false
    }
    if (res.item) patchLocalItem(res.item)
    if (toastMsg) toast.success(toastMsg)
    else showSavedFlash()
    return true
  }, [patchLocalItem, showSavedFlash])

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
    toast.success('Synthesizing X format recommendation & draft posts…')
  }

  const handleClearError = async (projectId) => {
    const res = await api('POST', `/api/x-threads/projects/${projectId}/clear-error`, {})
    if (res.item) patchLocalItem(res.item)
  }

  const handleRevealSlide = async (projectId, filename = '') => {
    const res = await api('POST', `/api/x-threads/projects/${projectId}/reveal-slide`, { filename })
    if (res.error) toast.error(res.error)
    else toast.success(filename ? `Revealed ${filename} in Finder` : 'Opened slides folder in Finder')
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
    const full = reply ? `${body}\n\n---\n\n[Self-Reply]\n${reply}` : body
    flashCopy(`full-${item.project_id}`, full, `Copied full $${item.ticker} X package`)
  }

  const handlePostTextChange = (projectId, postIdx, nextText) => {
    let nextPosts = null
    setItems((prev) =>
      prev.map((it) => {
        if (it.project_id !== projectId) return it
        const xt = it.x_thread || {}
        const strat = { ...(xt.strategy || {}) }
        const posts = Array.isArray(strat.posts) ? [...strat.posts] : []
        if (!posts[postIdx]) return it
        posts[postIdx] = { ...posts[postIdx], text: nextText }
        strat.posts = posts
        nextPosts = posts
        return { ...it, x_thread: { ...xt, strategy: strat } }
      })
    )
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current)
    saveTimerRef.current = setTimeout(() => {
      if (nextPosts) persistPatch(projectId, { posts: nextPosts })
    }, 600)
  }

  const handlePostBlur = (item) => {
    if (saveTimerRef.current) {
      clearTimeout(saveTimerRef.current)
      saveTimerRef.current = null
      const posts = item?.x_thread?.strategy?.posts
      if (Array.isArray(posts)) persistPatch(item.project_id, { posts })
    }
  }

  const handleApplyHookVariant = (item, hookText) => {
    const cleanHook = (hookText || '').trim()
    if (!cleanHook) return
    const strat = item?.x_thread?.strategy || {}
    const posts = Array.isArray(strat.posts) ? strat.posts.map((p) => ({ ...p })) : []
    if (!posts.length) return
    const recFmt = item?.x_thread?.recommended_format || strat.recommended_format || 'thread'
    if (recFmt === 'long_form') {
      const cur = (posts[0].text || '').trim()
      const splitIdx = cur.indexOf('\n\n')
      posts[0].text = splitIdx > 0 ? `${cleanHook}\n\n${cur.slice(splitIdx + 2).trimStart()}` : cleanHook
    } else {
      posts[0].text = cleanHook
    }
    setItems((prev) =>
      prev.map((it) =>
        it.project_id === item.project_id
          ? { ...it, x_thread: { ...(it.x_thread || {}), strategy: { ...(it.x_thread?.strategy || {}), posts } } }
          : it
      )
    )
    persistPatch(item.project_id, { posts }, { toastMsg: 'Applied opening hook to Post 1' })
  }

  const handleTogglePostSlide = (item, postIdx, filename) => {
    const posts = Array.isArray(item?.x_thread?.strategy?.posts)
      ? item.x_thread.strategy.posts.map((p) => ({ ...p, attachments: Array.isArray(p.attachments) ? [...p.attachments] : [] }))
      : []
    if (!posts[postIdx]) return
    const cur = posts[postIdx].attachments
    if (cur.includes(filename)) {
      posts[postIdx].attachments = cur.filter((f) => f !== filename)
    } else {
      if (cur.length >= 4) {
        toast.error('X allows up to 4 images per post')
        return
      }
      posts[postIdx].attachments = [...cur, filename]
    }
    setItems((prev) =>
      prev.map((it) =>
        it.project_id === item.project_id
          ? { ...it, x_thread: { ...(it.x_thread || {}), strategy: { ...(it.x_thread?.strategy || {}), posts } } }
          : it
      )
    )
    persistPatch(item.project_id, { posts })
  }

  const handleReplyTextChange = (projectId, nextText) => {
    setItems((prev) =>
      prev.map((it) => {
        if (it.project_id !== projectId) return it
        const xt = it.x_thread || {}
        const strat = { ...(xt.strategy || {}), reply_plug: nextText }
        return { ...it, x_thread: { ...xt, strategy: strat } }
      })
    )
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current)
    saveTimerRef.current = setTimeout(() => {
      persistPatch(projectId, { reply_plug: nextText })
    }, 600)
  }

  const handleReplyBlur = (item) => {
    if (saveTimerRef.current) {
      clearTimeout(saveTimerRef.current)
      saveTimerRef.current = null
      const rp = item?.x_thread?.strategy?.reply_plug ?? ''
      persistPatch(item.project_id, { reply_plug: rp })
    }
  }

  const handleAskAiPost = async (item, target, explicitPrompt = null) => {
    const key = `${item.project_id}:${target}`
    const instruction = (explicitPrompt !== null ? explicitPrompt : (aiQueries[key] || '')).trim()
    if (!instruction) {
      toast.error('Enter an instruction for how AI should improve this post')
      return
    }
    const strat = item?.x_thread?.strategy || {}
    const currentText = target === 'reply'
      ? (strat.reply_plug || '')
      : (strat.posts?.[target]?.text || '')

    setRewritingMap((m) => ({ ...m, [key]: true }))
    try {
      const res = await api('POST', `/api/x-threads/projects/${item.project_id}/rewrite-post`, {
        target,
        instruction,
        current_text: currentText,
      })
      if (res.error) {
        toast.error(res.error)
        return
      }
      if (res.item) patchLocalItem(res.item)
      setAiQueries((q) => ({ ...q, [key]: '' }))
      toast.success(target === 'reply' ? 'Updated self-reply plug' : `Updated Post ${Number(target) + 1}`)
    } finally {
      setRewritingMap((m) => ({ ...m, [key]: false }))
    }
  }

  const handleNotesChange = (projectId, val) => {
    setItems((prev) =>
      prev.map((it) =>
        it.project_id === projectId
          ? { ...it, x_thread: { ...(it.x_thread || {}), user_notes: val } }
          : it
      )
    )
    if (notesTimerRef.current) clearTimeout(notesTimerRef.current)
    notesTimerRef.current = setTimeout(() => {
      persistPatch(projectId, { user_notes: val })
    }, 650)
  }

  const clearFilters = () => {
    setStageFilter('all')
    setTickerFilter('all')
    setXStatusFilter('all')
    setFormatFilter('all')
    setSearchQuery('')
  }

  const showMaster = !isCompactMode || !compactDetailOpen
  const showDetail = !isCompactMode || compactDetailOpen

  return (
    <div ref={rootRef} className="flex h-full w-full min-w-0 flex-col overflow-hidden bg-[var(--bg)] text-[var(--ink)]">
      {/* Top Header */}
      <header className="flex shrink-0 items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface)] px-4 sm:px-5 py-2.5 min-w-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[8px] bg-[var(--cta-bg)] text-[var(--cta-ink)] font-bold text-[13px]">
            X
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2 min-w-0">
              <h1 className="text-[15px] font-semibold tracking-[-0.015em] text-[var(--ink)] truncate">
                X Threads
              </h1>
              <Tag tone="neutral" className="shrink-0">@FunOfInvesting</Tag>
              {containerWidth >= 900 && (
                <span className="text-[11.5px] text-[var(--ink-muted)] truncate">
                  Packaging · Scheduled · Published
                </span>
              )}
            </div>
            <div className="flex items-center gap-2 text-[11.5px] text-[var(--ink-secondary)] mt-0.5 tabular-nums truncate">
              <span>{counts.total} eligible</span>
              <span className="text-[var(--ink-muted)]">·</span>
              <span>{counts.synthesized} synthesized</span>
              <span className="text-[var(--ink-muted)]">·</span>
              <span className="text-[var(--ok)]">{counts.posted_x} posted</span>
              {saveBadge && (
                <>
                  <span className="text-[var(--ink-muted)]">·</span>
                  <span className="text-[var(--ok)] font-medium">{saveBadge}</span>
                </>
              )}
            </div>
          </div>
        </div>

        <Button
          variant="secondary"
          size="sm"
          disabled={syncing}
          onClick={() => loadLibrary({ sync: true, silent: false })}
          title="Sync folders from Production/ and refresh library"
          className="shrink-0"
        >
          <RefreshCw className={cn('h-3.5 w-3.5', syncing && 'animate-spin')} />
          <span>Sync</span>
        </Button>
      </header>

      {/* Responsive Filter & Sort Toolbar (Zero awkward orphan wraps!) */}
      <div className="shrink-0 border-b border-[var(--border)] bg-[var(--surface-subtle)] px-4 sm:px-5 py-2 space-y-2 min-w-0">
        <div className="flex items-center gap-2 min-w-0 flex-wrap">
          {/* Stage Pills — scrollable horizontally on tight screens */}
          <div className="flex items-center gap-0.5 rounded-[8px] border border-[var(--border)] bg-[var(--surface)] p-0.5 overflow-x-auto max-w-full shrink-0">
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
                    'inline-flex items-center gap-1.5 rounded-[6px] px-2 py-1 text-[11.5px] font-medium cursor-pointer transition-colors whitespace-nowrap',
                    active
                      ? 'bg-[var(--cta-bg)] text-[var(--cta-ink)]'
                      : 'text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:bg-[var(--surface-hover)]'
                  )}
                >
                  {opt.dot && <span className={cn('h-1.5 w-1.5 rounded-full shrink-0', opt.dot)} />}
                  <span>{opt.label}</span>
                </button>
              )
            })}
          </div>

          {/* Search Input */}
          <div className="relative min-w-[140px] flex-1 max-w-[260px]">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--ink-muted)]" />
            <Input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={containerWidth < 720 ? 'Search…' : 'Search ticker, title…'}
              className="h-8 pl-8 text-[12px]"
            />
          </div>

          {/* Wide monitors: inline secondary selects on the same single row */}
          {isWideToolbar ? (
            <>
              <Select
                value={tickerFilter}
                onChange={(e) => setTickerFilter(e.target.value)}
                className="h-8 text-[12px] min-w-[104px]"
              >
                <option value="all">All Tickers</option>
                {tickers.map((t) => (
                  <option key={t} value={t}>${t}</option>
                ))}
              </Select>

              <Select
                value={xStatusFilter}
                onChange={(e) => setXStatusFilter(e.target.value)}
                className="h-8 text-[12px] min-w-[122px]"
              >
                <option value="all">All X States</option>
                <option value="not_started">Needs AI</option>
                <option value="draft_ready">Draft Ready</option>
                <option value="scheduled_x">Scheduled</option>
                <option value="posted_x">Posted</option>
              </Select>

              <Select
                value={formatFilter}
                onChange={(e) => setFormatFilter(e.target.value)}
                className="h-8 text-[12px] min-w-[116px]"
              >
                <option value="all">All Formats</option>
                <option value="thread">Tight Thread</option>
                <option value="long_form">Long-Form</option>
              </Select>
            </>
          ) : (
            <Button
              size="sm"
              variant={filtersExpanded || activeSecondaryFilterCount > 0 ? 'primary' : 'secondary'}
              onClick={() => setFiltersExpanded((v) => !v)}
              className="h-8 px-2.5 text-[12px] shrink-0"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              <span>Filters{activeSecondaryFilterCount > 0 ? ` (${activeSecondaryFilterCount})` : ''}</span>
            </Button>
          )}

          {/* Sort */}
          <div className="flex items-center gap-1.5 ml-auto shrink-0">
            {containerWidth >= 700 && (
              <span className="text-[11.5px] text-[var(--ink-muted)]">Sort:</span>
            )}
            <Select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              className="h-8 text-[12px] min-w-[124px]"
            >
              <option value="date_desc">Newest First</option>
              <option value="date_asc">Oldest First</option>
              <option value="priority">Priority</option>
              <option value="stage">Video Stage</option>
              <option value="ticker">Ticker (A → Z)</option>
              <option value="x_status">X Status</option>
            </Select>
          </div>
        </div>

        {/* Collapsible Secondary Filters Drawer on Narrow/Medium Windows */}
        {!isWideToolbar && filtersExpanded && (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-2 border-t border-[var(--border)] anim-fade">
            <Select
              value={tickerFilter}
              onChange={(e) => setTickerFilter(e.target.value)}
              className="h-8 w-full text-[12px]"
            >
              <option value="all">All Tickers</option>
              {tickers.map((t) => (
                <option key={t} value={t}>${t}</option>
              ))}
            </Select>

            <Select
              value={xStatusFilter}
              onChange={(e) => setXStatusFilter(e.target.value)}
              className="h-8 w-full text-[12px]"
            >
              <option value="all">All X States</option>
              <option value="not_started">Needs Synthesis</option>
              <option value="draft_ready">Draft Ready</option>
              <option value="scheduled_x">Scheduled on X</option>
              <option value="posted_x">Posted on X</option>
            </Select>

            <Select
              value={formatFilter}
              onChange={(e) => setFormatFilter(e.target.value)}
              className="h-8 w-full text-[12px]"
            >
              <option value="all">All Formats</option>
              <option value="thread">Tight Thread</option>
              <option value="long_form">Standalone Long-Form</option>
            </Select>
          </div>
        )}
      </div>

      {/* Responsive Master-Detail Workspace (Container-Width Driven with minmax(0, 1fr)) */}
      <div
        className="grid flex-1 min-h-0 min-w-0 overflow-hidden"
        style={{
          gridTemplateColumns: isCompactMode ? 'minmax(0, 1fr)' : `${masterWidth}px minmax(0, 1fr)`,
        }}
      >
        {/* LEFT MASTER LIST */}
        {showMaster && (
          <div className={cn(
            'min-h-0 min-w-0 bg-[var(--bg)] overflow-y-auto overflow-x-hidden p-3',
            !isCompactMode && 'border-r border-[var(--border)]'
          )}>
            <div className="flex flex-col gap-2">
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
                    ? 'Once a video reaches Packaging, Scheduled, or Published in Video Studio, it appears here.'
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

                return (
                  <button
                    key={it.project_id}
                    type="button"
                    onClick={() => handleSelectItem(it.project_id)}
                    className={cn(
                      'shrink-0 w-full min-w-0 overflow-hidden text-left rounded-[10px] p-3 border transition-all cursor-pointer space-y-2',
                      isSelected && !isCompactMode
                        ? 'bg-[var(--surface)] border-[var(--ink-secondary)] shadow-xs'
                        : 'bg-[var(--surface)]/75 border-[var(--border)] hover:border-[var(--border-strong)] hover:bg-[var(--surface)]'
                    )}
                  >
                    {/* Row 1: Ticker + Stage (left, never squished) | Date (right, never overlapped) */}
                    <div className="flex items-center justify-between gap-2 min-w-0">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <TickerBadge ticker={it.ticker} size="sm" className="shrink-0" />
                        <span
                          className={cn(
                            'inline-flex items-center rounded-[5px] border px-1.5 py-0.5 text-[10px] font-medium whitespace-nowrap shrink-0',
                            stagePillStyle(it.stage)
                          )}
                        >
                          {stageShortLabel(it.stage)}
                        </span>
                      </div>
                      <span className="font-mono-ui text-[10.5px] text-[var(--ink-muted)] shrink-0 whitespace-nowrap">
                        {formatPrettyDate(it.sort_date, { includeRelative: true }) || it.sort_date}
                      </span>
                    </div>

                    {/* Row 2: Title */}
                    <div className="text-[13px] font-medium leading-snug text-[var(--ink)] line-clamp-2 break-words">
                      {it.title}
                    </div>

                    {/* Optional Row 2.5: Catalyst tag on its own clean truncated line */}
                    {strat.catalyst_tag && (
                      <div className="min-w-0">
                        <span
                          title={strat.catalyst_tag}
                          className={cn(
                            'inline-block max-w-full truncate rounded-[5px] border px-1.5 py-0.5 text-[10px] font-medium align-middle',
                            PRIORITY_TONE[strat.priority_level] === 'danger'
                              ? 'bg-[var(--brand-soft)] text-[var(--brand)] border-transparent'
                              : PRIORITY_TONE[strat.priority_level] === 'warn'
                                ? 'bg-[var(--surface-subtle)] text-[var(--warn)] border-[var(--border)]'
                                : PRIORITY_TONE[strat.priority_level] === 'ok'
                                  ? 'bg-[var(--surface-subtle)] text-[var(--ok)] border-[var(--border)]'
                                  : 'bg-[var(--surface-subtle)] text-[var(--info)] border-[var(--border)]'
                          )}
                        >
                          {strat.catalyst_tag}
                        </span>
                      </div>
                    )}

                    {/* Row 3: X Status + Format | Slide Count */}
                    <div className="flex items-center justify-between gap-2 pt-1.5 border-t border-[var(--border)] text-[11px] min-w-0">
                      <div className="flex items-center gap-1.5 min-w-0 truncate">
                        {isGen ? (
                          <span className="inline-flex items-center gap-1.5 text-[var(--info)] font-medium shrink-0">
                            <StatusDot tone="info" pulse />
                            <span>Synthesizing…</span>
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 text-[var(--ink-secondary)] font-medium shrink-0">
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
                  </button>
                )
              })
            )}
            </div>
          </div>
        )}

        {/* RIGHT DETAIL STUDIO */}
        {showDetail && (
          <div className="min-h-0 min-w-0 w-full overflow-y-auto overflow-x-hidden bg-[var(--bg)] p-3.5 sm:p-5">
            {isCompactMode && (
              <div className="mb-3">
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => setCompactDetailOpen(false)}
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  <span>Back to Thread Library ({filteredItems.length})</span>
                </Button>
              </div>
            )}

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
                aiQueries={aiQueries}
                setAiQueries={setAiQueries}
                rewritingMap={rewritingMap}
                pickerPostIdx={pickerPostIdx}
                setPickerPostIdx={setPickerPostIdx}
                copiedKey={copiedKey}
                onSynthesize={handleSynthesize}
                onPersistPatch={persistPatch}
                onClearError={handleClearError}
                onRevealSlide={handleRevealSlide}
                onFlashCopy={flashCopy}
                onCopyFull={copyFullThread}
                onPostTextChange={handlePostTextChange}
                onPostBlur={handlePostBlur}
                onApplyHookVariant={handleApplyHookVariant}
                onTogglePostSlide={handleTogglePostSlide}
                onReplyTextChange={handleReplyTextChange}
                onReplyBlur={handleReplyBlur}
                onAskAiPost={handleAskAiPost}
                onNotesChange={handleNotesChange}
                onOpenInStudio={onOpenInStudio}
                onZoomSlide={setLightboxSlide}
              />
            )}
          </div>
        )}
      </div>

      {/* Full-size Image Lightbox */}
      {lightboxSlide && (
        <div
          onClick={() => setLightboxSlide(null)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-xs p-6 anim-fade"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="relative max-w-5xl w-full rounded-[14px] overflow-hidden border border-white/15 bg-black shadow-2xl"
          >
            <img src={lightboxSlide.src} alt={lightboxSlide.fn} className="w-full h-auto max-h-[82vh] object-contain" />
            <div className="flex items-center justify-between gap-3 px-4 py-2.5 bg-black/90 text-white text-[12px]">
              <span className="font-mono-ui truncate">{lightboxSlide.fn}</span>
              <div className="flex items-center gap-2 shrink-0">
                {selectedItem && (
                  <button
                    type="button"
                    onClick={() => handleRevealSlide(selectedItem.project_id, lightboxSlide.fn)}
                    className="inline-flex items-center gap-1.5 rounded-[7px] bg-white/12 px-2.5 py-1 text-[11.5px] font-medium hover:bg-white/20 cursor-pointer"
                  >
                    <FolderOpen className="h-3.5 w-3.5" />
                    <span>Reveal in Finder</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setLightboxSlide(null)}
                  className="inline-flex h-7 w-7 items-center justify-center rounded-[7px] bg-white/12 hover:bg-white/20 cursor-pointer"
                >
                  <X className="h-4 w-4" />
                </button>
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
  aiQueries,
  setAiQueries,
  rewritingMap,
  pickerPostIdx,
  setPickerPostIdx,
  copiedKey,
  onSynthesize,
  onPersistPatch,
  onClearError,
  onRevealSlide,
  onFlashCopy,
  onCopyFull,
  onPostTextChange,
  onPostBlur,
  onApplyHookVariant,
  onTogglePostSlide,
  onReplyTextChange,
  onReplyBlur,
  onAskAiPost,
  onNotesChange,
  onOpenInStudio,
  onZoomSlide,
}) {
  const xt = item.x_thread || {}
  const strat = xt.strategy || {}
  const isGenerating = xt.status === 'generating'
  const isReady = xt.status === 'ready' && Array.isArray(strat.posts) && strat.posts.length > 0
  const recFmt = xt.recommended_format || strat.recommended_format || 'thread'
  const isThread = recFmt === 'thread'
  const posts = Array.isArray(strat.posts) ? strat.posts : []
  const mainPoints = Array.isArray(strat.main_points) ? strat.main_points : []
  const hookVariants = Array.isArray(strat.hook_variants) ? strat.hook_variants.filter((h) => h && h.hook_text) : []
  const post1Text = posts[0]?.text || ''
  const liveHookAudit = useMemo(() => scoreXHookLive(post1Text), [post1Text])

  const replyKey = `${item.project_id}:reply`
  const isRewritingReply = !!rewritingMap[replyKey]

  return (
    <div className="mx-auto w-full max-w-[780px] min-w-0 space-y-4 pb-12">
      {/* 1. Video Header & Synthesis Action Bar */}
      <div className="surface-card rounded-[12px] p-4 sm:p-5 space-y-3.5 min-w-0 overflow-hidden">
        <div className="flex flex-wrap items-start justify-between gap-2.5 min-w-0">
          <div className="space-y-1.5 min-w-0 flex-1">
            <div className="flex items-center gap-2 flex-wrap min-w-0">
              <TickerBadge ticker={item.ticker} size="md" className="shrink-0" />
              <span
                className={cn(
                  'inline-flex items-center rounded-[5px] border px-2 py-0.5 text-[11px] font-medium shrink-0',
                  stagePillStyle(item.stage)
                )}
              >
                {STAGE_META[item.stage]?.label || item.stage}
              </span>
              {item.sort_date && (
                <span className="font-mono-ui text-[11.5px] text-[var(--ink-muted)] whitespace-nowrap">
                  {formatPrettyDate(item.sort_date, { includeRelative: true }) || item.sort_date}
                </span>
              )}
              {item.slides_count > 0 && (
                <span className="inline-flex items-center gap-1 text-[11.5px] text-[var(--ink-muted)] tabular-nums whitespace-nowrap">
                  <ImageIcon className="h-3 w-3" />
                  <span>{item.slides_count} slides</span>
                </span>
              )}
            </div>
            <h2 className="text-[16px] sm:text-[17px] font-semibold leading-snug text-[var(--ink)] break-words">
              {item.title}
            </h2>
          </div>

          <div className="flex items-center gap-1.5 shrink-0 flex-wrap">
            {item.slides_count > 0 && (
              <Button
                variant="ghost"
                size="xs"
                onClick={() => onRevealSlide(item.project_id, '')}
                title="Open 04_Visual_Assets/PNGs folder in Finder"
              >
                <FolderOpen className="h-3.5 w-3.5" />
                <span>Slides</span>
              </Button>
            )}
            {onOpenInStudio && (
              <Button
                variant="ghost"
                size="xs"
                onClick={() => onOpenInStudio(item.project_id)}
              >
                <span>Video Studio</span>
                <ArrowUpRight className="h-3.5 w-3.5" />
              </Button>
            )}
          </div>
        </div>

        {/* Synthesis Controls Row — wraps cleanly at every width */}
        <div className="flex flex-wrap items-center gap-2 pt-3 border-t border-[var(--border)] min-w-0">
          <Select
            value={formatOverride}
            onChange={(e) => setFormatOverride(e.target.value)}
            className="h-8 text-[12px] min-w-0 max-w-full sm:min-w-[185px]"
            disabled={isGenerating}
          >
            <option value="auto">Format: Auto (AI Decides)</option>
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
            <span>{showSteerBox ? 'Hide Angle' : 'Steer Angle'}</span>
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
                <span>{isReady ? 'Regenerate All' : 'Synthesize X Post'}</span>
              </>
            )}
          </Button>

          {isReady && (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => onCopyFull(item)}
            >
              {copiedKey === `full-${item.project_id}` ? (
                <Check className="h-3.5 w-3.5 text-[var(--ok)]" />
              ) : (
                <Copy className="h-3.5 w-3.5" />
              )}
              <span>Copy All</span>
            </Button>
          )}
        </div>

        {showSteerBox && (
          <div className="space-y-1.5 rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3 anim-fade min-w-0">
            <label className="text-[11.5px] font-medium text-[var(--ink-secondary)] block">
              Optional Direction (for full synthesis)
            </label>
            <Input
              value={customDirection}
              onChange={(e) => setCustomDirection(e.target.value)}
              placeholder='e.g. "Lead with the valuation table", "Keep it strictly 5 posts"'
              className="h-8 text-[12.5px]"
            />
          </div>
        )}
      </div>

      {/* Generating Banner */}
      {isGenerating && (
        <div className="surface-card rounded-[12px] p-4 sm:p-5 border border-[var(--info)]/35 flex items-start gap-3 anim-fade min-w-0">
          <Loader2 className="h-4 w-4 text-[var(--info)] animate-spin mt-0.5 shrink-0" />
          <div className="space-y-1 min-w-0">
            <div className="text-[13px] font-semibold text-[var(--ink)]">
              Synthesizing format recommendation, main points &amp; X draft…
            </div>
            <p className="text-[12px] text-[var(--ink-secondary)] leading-relaxed">
              Reading the video script, ticker continuity notes, <code className="font-mono-ui text-[11px]">Tevis_Voice_Style.md</code>, and rendered slides ($0 local Antigravity).
            </p>
          </div>
        </div>
      )}

      {/* Error Banner */}
      {xt.status === 'error' && xt.error_text && (
        <div className="surface-card rounded-[12px] p-4 border border-[var(--brand)]/40 bg-[var(--brand-soft)]/30 flex flex-wrap items-start justify-between gap-3 min-w-0">
          <div className="flex items-start gap-2.5 min-w-0 flex-1">
            <AlertCircle className="h-4 w-4 text-[var(--brand)] mt-0.5 shrink-0" />
            <div className="space-y-0.5 min-w-0">
              <div className="text-[12.5px] font-semibold text-[var(--ink)]">Synthesis failed</div>
              <p className="text-[12px] text-[var(--ink-secondary)] break-words">{xt.error_text}</p>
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
        <div className="surface-card rounded-[12px] p-5 space-y-4 min-w-0 overflow-hidden">
          <div className="space-y-1">
            <div className="text-[14px] font-semibold text-[var(--ink)]">
              Ready to synthesize your X post
            </div>
            <p className="text-[12.5px] text-[var(--ink-secondary)] leading-relaxed">
              Click <strong>Synthesize X Post</strong> above to get a clean format call (Standalone Long-Form vs. Tight Thread), synthesized main points, attached slide previews, and live editable X-formatted posts.
            </p>
          </div>

          {item.slides_count > 0 && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {item.slides.slice(0, 4).map((s) => (
                <div
                  key={s.filename}
                  className="rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] overflow-hidden min-w-0"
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
          )}
        </div>
      )}

      {/* ==================== SYNTHESIZED X WORKSPACE ==================== */}
      {isReady && (
        <>
          {/* 2. Format Justification + X Status */}
          <div className="surface-card rounded-[12px] p-4 sm:p-5 space-y-3 min-w-0 overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 min-w-0">
              <div className="flex items-center gap-2 flex-wrap min-w-0 flex-1">
                <Tag tone="info" className="shrink-0">
                  {strat.format_label || (isThread ? `Tight ${posts.length}-Post Thread` : 'Standalone Long-Form (X Premium)')}
                </Tag>
                {strat.catalyst_tag && (
                  <span
                    title={strat.catalyst_tag}
                    className={cn(
                      'inline-block max-w-full truncate rounded-[5px] border px-2 py-0.5 text-[11px] font-medium',
                      PRIORITY_TONE[strat.priority_level] === 'danger'
                        ? 'bg-[var(--brand-soft)] text-[var(--brand)] border-transparent'
                        : PRIORITY_TONE[strat.priority_level] === 'warn'
                          ? 'bg-[var(--surface-subtle)] text-[var(--warn)] border-[var(--border)]'
                          : PRIORITY_TONE[strat.priority_level] === 'ok'
                            ? 'bg-[var(--surface-subtle)] text-[var(--ok)] border-[var(--border)]'
                            : 'bg-[var(--surface-subtle)] text-[var(--info)] border-[var(--border)]'
                    )}
                  >
                    {strat.catalyst_tag}
                  </span>
                )}
              </div>

              <div className="shrink-0">
                <Select
                  value={xt.x_status || 'draft_ready'}
                  onChange={(e) => onPersistPatch(item.project_id, { x_status: e.target.value })}
                  className="h-7 text-[11.5px] min-w-[126px]"
                >
                  <option value="draft_ready">Draft Ready</option>
                  <option value="scheduled_x">Scheduled on X</option>
                  <option value="posted_x">Posted on X</option>
                  <option value="not_started">Needs Revision</option>
                </Select>
              </div>
            </div>

            {strat.format_rationale && (
              <p className="text-[12.5px] text-[var(--ink-secondary)] leading-relaxed break-words">
                <span className="font-semibold text-[var(--ink)]">
                  Why {isThread ? 'a Thread' : 'Standalone Long-Form'}:{' '}
                </span>
                {strat.format_rationale}
              </p>
            )}

            <div className="flex items-center gap-2 pt-1 min-w-0">
              <Input
                defaultValue={xt.posted_url || ''}
                key={`url-${item.project_id}-${xt.posted_url}`}
                onBlur={(e) => {
                  if (e.target.value !== (xt.posted_url || '')) {
                    onPersistPatch(item.project_id, { posted_url: e.target.value })
                  }
                }}
                placeholder="Paste live X URL after posting (optional)…"
                className="h-7 text-[11.5px] min-w-0 flex-1"
              />
              {xt.posted_url && /^https?:\/\//i.test(xt.posted_url) && (
                <a
                  href={xt.posted_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] hover:bg-[var(--surface-hover)] text-[var(--ink-secondary)]"
                  title="Open live X post"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                </a>
              )}
            </div>
          </div>

          {/* 3. Synthesized Main Points */}
          {mainPoints.length > 0 && (
            <div className="surface-card rounded-[12px] p-4 sm:p-5 space-y-2.5 min-w-0 overflow-hidden">
              <h3 className="text-[13px] font-semibold text-[var(--ink)]">
                Synthesized Main Points
              </h3>
              <ul className="space-y-1.5">
                {mainPoints.map((pt, i) => (
                  <li key={i} className="flex items-start gap-2.5 text-[12.5px] leading-relaxed text-[var(--ink-secondary)] min-w-0">
                    <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-[var(--info)] shrink-0" />
                    <span className="break-words min-w-0">{pt}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* 3.5. 4-Part Hook Scorecard + Selectable Opening Hook Variants */}
          <div className="surface-card rounded-[12px] p-4 sm:p-5 space-y-3 min-w-0 overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 min-w-0">
              <div className="flex items-center gap-2 min-w-0 flex-wrap">
                <h3 className="text-[13px] font-semibold text-[var(--ink)]">
                  Post 1 Hook Scorecard
                </h3>
                <span
                  className={cn(
                    'inline-flex items-center rounded-full border px-2 py-0.5 font-mono-ui text-[11px] font-semibold tabular-nums',
                    liveHookAudit.grade === 'strong'
                      ? 'border-emerald-500/35 bg-emerald-500/12 text-emerald-400'
                      : liveHookAudit.grade === 'solid'
                        ? 'border-amber-500/35 bg-amber-500/12 text-amber-400'
                        : 'border-rose-500/35 bg-rose-500/12 text-rose-400'
                  )}
                >
                  {liveHookAudit.score}/100
                </span>
                <span className="font-mono-ui text-[11px] text-[var(--ink-muted)] tabular-nums">
                  Line 1: {liveHookAudit.first_line_chars}ch
                </span>
              </div>
              <Button
                size="xs"
                variant="ghost"
                disabled={!!rewritingMap[`${item.project_id}:0`]}
                onClick={() =>
                  onAskAiPost(
                    item,
                    0,
                    'Rewrite Post 1 using the 4-Part X Hook Engine: (1) lead with a verified concrete number from the script, (2) keep Line 1 punchy and under 105 characters, (3) give an explicit curiosity/contradiction reason to keep reading, and (4) anchor a real clock, date, filing, or timeframe. Zero hype or emojis.'
                  )
                }
              >
                <Sparkles className="h-3 w-3" />
                <span>Upgrade Hook (4-Part)</span>
              </Button>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {liveHookAudit.checks.map((c) => (
                <span
                  key={c.id}
                  className={cn(
                    'inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium',
                    c.passed
                      ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                      : 'border-[var(--border)] bg-[var(--surface-subtle)] text-[var(--ink-muted)]'
                  )}
                >
                  <span>{c.passed ? '✓' : '○'}</span>
                  <span>{c.label}</span>
                </span>
              ))}
              {liveHookAudit.slop_warnings.map((w, wi) => (
                <span
                  key={wi}
                  className="inline-flex items-center gap-1 rounded-full border border-rose-500/35 bg-rose-500/10 px-2.5 py-0.5 text-[11px] font-medium text-rose-300"
                >
                  <span>!</span>
                  <span>{w}</span>
                </span>
              ))}
            </div>

            {hookVariants.length > 0 && (
              <div className="pt-2 border-t border-[var(--border)] space-y-2">
                <div className="text-[11.5px] font-medium text-[var(--ink-secondary)]">
                  3 Selectable Opening Hooks (click to swap into Post 1):
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  {hookVariants.slice(0, 3).map((hv, hi) => {
                    const hScore = scoreXHookLive(hv.hook_text)
                    const isActive =
                      post1Text.trim().startsWith((hv.hook_text || '').trim().slice(0, 60)) &&
                      (hv.hook_text || '').trim().length > 0
                    return (
                      <div
                        key={hi}
                        className={cn(
                          'flex flex-col justify-between gap-2 rounded-[10px] border p-2.5 transition-colors min-w-0',
                          isActive
                            ? 'border-emerald-500/45 bg-emerald-500/[0.06]'
                            : 'border-[var(--border)] bg-[var(--surface-subtle)] hover:border-[var(--border-strong)]'
                        )}
                      >
                        <div className="space-y-1.5 min-w-0">
                          <div className="flex items-center justify-between gap-1.5">
                            <span className="inline-flex items-center rounded bg-sky-500/15 border border-sky-400/30 px-1.5 py-0.5 text-[10px] font-semibold text-sky-300 truncate">
                              {hv.angle_tag || `Hook ${hi + 1}`}
                            </span>
                            <span className="font-mono-ui text-[10.5px] font-semibold text-[var(--ink-secondary)] tabular-nums shrink-0">
                              {hScore.score}/100
                            </span>
                          </div>
                          <p className="text-[12px] leading-[1.42] text-[var(--ink)] whitespace-pre-line break-words">
                            {hv.hook_text}
                          </p>
                          {hv.why_it_works && (
                            <p className="text-[10.5px] leading-snug text-[var(--ink-muted)] break-words">
                              {hv.why_it_works}
                            </p>
                          )}
                        </div>
                        <Button
                          size="xs"
                          variant={isActive ? 'secondary' : 'primary'}
                          className="w-full justify-center"
                          onClick={() => onApplyHookVariant(item, hv.hook_text)}
                        >
                          {isActive ? (
                            <>
                              <Check className="h-3 w-3 text-emerald-400" />
                              <span>Active in Post 1</span>
                            </>
                          ) : (
                            <span>Use in Post 1</span>
                          )}
                        </Button>
                      </div>
                    )
                  })}
                </div>
              </div>
            )}
          </div>

          {/* 4. Authentic X-Formatted Live Thread / Post Preview */}
          <div className="surface-card rounded-[14px] overflow-hidden min-w-0">
            <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-[var(--border)] bg-[var(--surface-subtle)] min-w-0">
              <div className="flex items-center gap-2 min-w-0 flex-wrap">
                <span className="text-[13px] font-semibold text-[var(--ink)]">
                  X Preview · {isThread ? `${posts.length}-Post Thread` : 'Standalone Long-Form'}
                </span>
                <span className="text-[11.5px] text-[var(--ink-muted)]">
                  Edit directly · Ask AI per post
                </span>
              </div>
              <Button size="xs" variant="primary" onClick={() => onCopyFull(item)} className="shrink-0">
                {copiedKey === `full-${item.project_id}` ? (
                  <Check className="h-3.5 w-3.5" />
                ) : (
                  <Copy className="h-3.5 w-3.5" />
                )}
                <span>Copy All</span>
              </Button>
            </div>

            {/* X Feed Stream */}
            <div className="divide-y divide-[var(--border)]">
              {posts.map((p, idx) => {
                const postKey = `${item.project_id}:${idx}`
                const copyId = `post-${item.project_id}-${idx}`
                const textVal = p.text || ''
                const charLen = textVal.length
                const overLimit = isThread && charLen > 280
                const attached = Array.isArray(p.attachments) ? p.attachments : []
                const isRewriting = !!rewritingMap[postKey]
                const isPickerOpen = pickerPostIdx === idx

                return (
                  <div key={idx} className="px-3.5 sm:px-4 py-3.5 bg-[var(--surface)] min-w-0">
                    <div className="flex gap-2.5 sm:gap-3 min-w-0">
                      {/* Left Column: Avatar + X Thread Spine */}
                      <div className="flex flex-col items-center shrink-0">
                        <div className="flex h-9 w-9 sm:h-10 sm:w-10 items-center justify-center rounded-full bg-[var(--cta-bg)] text-[var(--cta-ink)] text-[11px] sm:text-[12px] font-bold tracking-tight select-none">
                          FOI
                        </div>
                        <div className="w-[2px] flex-1 mt-1.5 rounded-full bg-[var(--border-strong)] min-h-[20px]" />
                      </div>

                      {/* Right Column: X Header + Editable Body + Attached Images + Per-Post Ask AI */}
                      <div className="min-w-0 flex-1 pb-1">
                        {/* X Author & Controls Row */}
                        <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1.5 mb-1 min-w-0">
                          <div className="flex items-center gap-1.5 min-w-0 text-[13px] sm:text-[13.5px]">
                            <span className="font-bold text-[var(--ink)] truncate">
                              Fundamentals of Investing
                            </span>
                            <span className="text-[var(--ink-muted)] truncate hidden sm:inline">@FunOfInvesting</span>
                            <span className="text-[var(--ink-muted)] shrink-0">·</span>
                            <span className="text-[11.5px] text-[var(--ink-muted)] shrink-0 whitespace-nowrap">
                              {isThread ? `${idx + 1}/${posts.length}` : 'Long-Form'}
                            </span>
                          </div>

                          <div className="flex items-center gap-1.5 shrink-0">
                            <span
                              className={cn(
                                'font-mono-ui text-[11px] px-1.5 py-0.5 rounded whitespace-nowrap',
                                isThread
                                  ? overLimit
                                    ? 'text-[var(--warn)] bg-[var(--warn)]/12 font-semibold'
                                    : 'text-[var(--ok)] bg-[var(--ok)]/10'
                                  : 'text-[var(--ink-muted)]'
                              )}
                            >
                              {isThread ? `${charLen}/280` : `${charLen.toLocaleString()} chars`}
                            </span>

                            {item.slides_count > 0 && (
                              <Button
                                size="xs"
                                variant={isPickerOpen ? 'primary' : 'ghost'}
                                onClick={() => setPickerPostIdx(isPickerOpen ? null : idx)}
                                title="Attach or swap rendered video slides on this post"
                              >
                                <ImagePlus className="h-3.5 w-3.5" />
                                <span>{attached.length > 0 ? `Slides (${attached.length})` : 'Attach'}</span>
                              </Button>
                            )}

                            <Button
                              size="xs"
                              variant="secondary"
                              onClick={() => onFlashCopy(copyId, textVal, `${p.label || `Post ${idx + 1}`} copied`)}
                            >
                              {copiedKey === copyId ? (
                                <Check className="h-3 w-3 text-[var(--ok)]" />
                              ) : (
                                <Copy className="h-3 w-3" />
                              )}
                              <span>{copiedKey === copyId ? 'Copied' : 'Copy'}</span>
                            </Button>
                          </div>
                        </div>

                        {/* Directly Editable X Post Body */}
                        <div className="relative min-w-0">
                          <AutoGrowPostInput
                            value={textVal}
                            disabled={isRewriting}
                            onChange={(val) => onPostTextChange(item.project_id, idx, val)}
                            onBlur={() => onPostBlur(item)}
                            placeholder="Write your post…"
                          />
                          {isRewriting && (
                            <div className="mt-1 inline-flex items-center gap-1.5 text-[11.5px] text-[var(--info)] font-medium">
                              <Loader2 className="h-3 w-3 animate-spin" />
                              <span>AI is rewriting this post…</span>
                            </div>
                          )}
                        </div>

                        {/* X-Formatted Attached Media Preview Grid */}
                        <XMediaPreviewGrid
                          projectId={item.project_id}
                          filenames={attached}
                          onRemove={(fn) => onTogglePostSlide(item, idx, fn)}
                          onReveal={(fn) => onRevealSlide(item.project_id, fn)}
                          onZoom={onZoomSlide}
                        />

                        {attached.length === 0 && p.attachment_hint && item.slides_count === 0 && (
                          <div className="mt-2 flex items-center gap-1.5 rounded-[9px] border border-dashed border-[var(--border-strong)] bg-[var(--surface-subtle)] px-3 py-2 text-[11.5px] text-[var(--ink-secondary)] min-w-0">
                            <ImageIcon className="h-3.5 w-3.5 text-[var(--info)] shrink-0" />
                            <span className="break-words min-w-0">Suggested visual: {p.attachment_hint}</span>
                          </div>
                        )}

                        {/* Inline Slide Picker Popover for This Post */}
                        {isPickerOpen && item.slides_count > 0 && (
                          <div className="mt-2.5 rounded-[10px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] p-3 space-y-2 anim-fade min-w-0">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-[11.5px] font-semibold text-[var(--ink)]">
                                Attach slides to this post (up to 4)
                              </span>
                              <button
                                type="button"
                                onClick={() => setPickerPostIdx(null)}
                                className="text-[11px] text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer shrink-0"
                              >
                                Done
                              </button>
                            </div>
                            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 max-h-[260px] overflow-y-auto pr-0.5">
                              {item.slides.map((s) => {
                                const selected = attached.includes(s.filename)
                                return (
                                  <button
                                    key={s.filename}
                                    type="button"
                                    onClick={() => onTogglePostSlide(item, idx, s.filename)}
                                    className={cn(
                                      'relative min-w-0 rounded-[7px] overflow-hidden border text-left cursor-pointer transition-all',
                                      selected
                                        ? 'border-[var(--info)] ring-2 ring-[var(--info)]/40'
                                        : 'border-[var(--border)] hover:border-[var(--border-strong)]'
                                    )}
                                  >
                                    <img
                                      src={`/api/x-threads/projects/${item.project_id}/slide/${encodeURIComponent(s.filename)}`}
                                      alt={s.filename}
                                      className="aspect-video w-full object-cover bg-black/25"
                                      loading="lazy"
                                    />
                                    {selected && (
                                      <span className="absolute top-1.5 right-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-[var(--info)] text-white shadow">
                                        <Check className="h-3 w-3" />
                                      </span>
                                    )}
                                    <div className="px-1.5 py-1 font-mono-ui text-[10px] text-[var(--ink-secondary)] truncate bg-[var(--surface)]">
                                      {s.filename}
                                    </div>
                                  </button>
                                )
                              })}
                            </div>
                          </div>
                        )}

                        {/* Subtle X Engagement Strip */}
                        <div className="mt-2.5 flex items-center justify-between max-w-[340px] text-[var(--ink-muted)]/60 select-none">
                          <span className="inline-flex items-center gap-1 text-[11px]"><MessageCircle className="h-3.5 w-3.5" /></span>
                          <span className="inline-flex items-center gap-1 text-[11px]"><Repeat2 className="h-3.5 w-3.5" /></span>
                          <span className="inline-flex items-center gap-1 text-[11px]"><Heart className="h-3.5 w-3.5" /></span>
                          <span className="inline-flex items-center gap-1 text-[11px]"><Bookmark className="h-3.5 w-3.5" /></span>
                        </div>

                        {/* Per-Post Inline "Ask AI" Query Bar */}
                        <div className="mt-2.5 rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] p-2 space-y-1.5 min-w-0">
                          <div className="flex items-center gap-1.5 min-w-0">
                            <Sparkles className="h-3.5 w-3.5 text-[var(--info)] shrink-0 ml-1" />
                            <input
                              type="text"
                              value={aiQueries[postKey] || ''}
                              disabled={isRewriting}
                              onChange={(e) => setAiQueries((q) => ({ ...q, [postKey]: e.target.value }))}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter' && !e.shiftKey) {
                                  e.preventDefault()
                                  onAskAiPost(item, idx)
                                }
                              }}
                              placeholder="Ask AI to change just this post…"
                              className="h-7 min-w-0 flex-1 bg-transparent text-[12px] text-[var(--ink)] placeholder:text-[var(--ink-muted)] focus:outline-none"
                            />
                            <Button
                              size="xs"
                              variant="secondary"
                              className="shrink-0"
                              disabled={isRewriting || !(aiQueries[postKey] || '').trim()}
                              onClick={() => onAskAiPost(item, idx)}
                            >
                              {isRewriting ? (
                                <Loader2 className="h-3 w-3 animate-spin" />
                              ) : (
                                <Send className="h-3 w-3" />
                              )}
                              <span>Ask AI</span>
                            </Button>
                          </div>

                          <div className="flex flex-wrap items-center gap-1 pl-1">
                            {[
                              ...(idx === 0
                                ? [{
                                    label: '4-Part Hook',
                                    prompt: 'Rewrite Post 1 using the 4-Part X Hook Engine: concrete verified number, short punchy first line under 105 chars, clear contradiction/reason to read, and a real clock/timeframe. Zero hype or emojis.',
                                  }]
                                : []),
                              { label: 'Tighter', prompt: 'Tighten this post by ~20% while keeping every concrete number and core insight.' },
                              { label: 'Punchier', prompt: 'Make the opening line sharper and more scroll-stopping in Tevis voice without hype or clickbait.' },
                              { label: 'More conversational', prompt: 'Rewrite to sound more like Tevis thinking out loud to a smart friend — zero essay phrasing.' },
                              ...(isThread && overLimit
                                ? [{ label: 'Fix <=280 chars', prompt: 'Trim cleanly to strictly under 265 characters while preserving the key numbers and point.' }]
                                : []),
                            ].map((chip) => (
                              <button
                                key={chip.label}
                                type="button"
                                disabled={isRewriting}
                                onClick={() => onAskAiPost(item, idx, chip.prompt)}
                                className="rounded-full border border-[var(--border)] bg-[var(--surface)] px-2 py-0.5 text-[10.5px] font-medium text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:border-[var(--border-strong)] cursor-pointer disabled:opacity-45 transition-colors"
                              >
                                {chip.label}
                              </button>
                            ))}
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                )
              })}

              {/* Self-Reply YouTube Plug (Connected as an X Reply) */}
              <div className="px-3.5 sm:px-4 py-3.5 bg-[var(--surface-subtle)]/55 min-w-0">
                <div className="flex gap-2.5 sm:gap-3 min-w-0">
                  <div className="flex flex-col items-center shrink-0">
                    <div className="flex h-9 w-9 sm:h-10 sm:w-10 items-center justify-center rounded-full bg-[var(--cta-bg)] text-[var(--cta-ink)] text-[11px] sm:text-[12px] font-bold tracking-tight select-none">
                      FOI
                    </div>
                  </div>

                  <div className="min-w-0 flex-1 space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2 min-w-0">
                      <div className="flex items-center gap-1.5 text-[13px] min-w-0 flex-wrap">
                        <span className="font-bold text-[var(--ink)] truncate">Fundamentals of Investing</span>
                        <Tag tone="ok" className="text-[10px] shrink-0">Self-Reply · YouTube Link</Tag>
                      </div>
                      <Button
                        size="xs"
                        variant="secondary"
                        className="shrink-0"
                        onClick={() => onFlashCopy(`reply-${item.project_id}`, strat.reply_plug || '', 'Reply plug copied')}
                      >
                        {copiedKey === `reply-${item.project_id}` ? (
                          <Check className="h-3 w-3 text-[var(--ok)]" />
                        ) : (
                          <Copy className="h-3 w-3" />
                        )}
                        <span>{copiedKey === `reply-${item.project_id}` ? 'Copied' : 'Copy Reply'}</span>
                      </Button>
                    </div>

                    <div className="text-[11.5px] text-[var(--ink-muted)]">
                      Replying to <span className="text-[var(--info)]">@FunOfInvesting</span> · Keeps external links out of Post 1
                    </div>

                    <AutoGrowPostInput
                      value={strat.reply_plug || ''}
                      disabled={isRewritingReply}
                      onChange={(val) => onReplyTextChange(item.project_id, val)}
                      onBlur={() => onReplyBlur(item)}
                      placeholder="Full breakdown on YouTube: [Paste YouTube URL]"
                      className="text-[13.5px]"
                    />

                    <div className="rounded-[9px] border border-[var(--border)] bg-[var(--surface)] p-1.5 flex items-center gap-1.5 min-w-0">
                      <Sparkles className="h-3.5 w-3.5 text-[var(--info)] shrink-0 ml-1" />
                      <input
                        type="text"
                        value={aiQueries[replyKey] || ''}
                        disabled={isRewritingReply}
                        onChange={(e) => setAiQueries((q) => ({ ...q, [replyKey]: e.target.value }))}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' && !e.shiftKey) {
                            e.preventDefault()
                            onAskAiPost(item, 'reply')
                          }
                        }}
                        placeholder="Ask AI to tweak this YouTube reply plug…"
                        className="h-7 min-w-0 flex-1 bg-transparent text-[12px] text-[var(--ink)] placeholder:text-[var(--ink-muted)] focus:outline-none"
                      />
                      <Button
                        size="xs"
                        variant="secondary"
                        className="shrink-0"
                        disabled={isRewritingReply || !(aiQueries[replyKey] || '').trim()}
                        onClick={() => onAskAiPost(item, 'reply')}
                      >
                        {isRewritingReply ? (
                          <Loader2 className="h-3 w-3 animate-spin" />
                        ) : (
                          <Send className="h-3 w-3" />
                        )}
                        <span>Ask AI</span>
                      </Button>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* 5. Optional Personal Notes */}
          <div className="surface-card rounded-[12px] p-4 space-y-1.5 min-w-0 overflow-hidden">
            <label className="text-[11.5px] font-medium text-[var(--ink-secondary)] block">
              Your Notes (Auto-Saved)
            </label>
            <Textarea
              value={xt.user_notes || ''}
              onChange={(e) => onNotesChange(item.project_id, e.target.value)}
              rows={2}
              placeholder="Optional notes, follow-up angles, or performance observations…"
              className="text-[12.5px]"
            />
          </div>
        </>
      )}
    </div>
  )
}
