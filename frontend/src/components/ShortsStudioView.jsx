import React, { useState, useEffect, useCallback, useRef } from 'react'
import { toast } from 'sonner'
import { replaceCaptionText } from '@/lib/replaceCaptionText'
import {
  ArrowLeft,
  ArrowUpDown,
  Calendar,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  Eye,
  Film,
  FolderOpen,
  GripVertical,
  Image as ImageIcon,
  Layers,
  Library,
  Lightbulb,
  Loader2,
  Maximize2,
  Mic,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Scissors,
  Search,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Star,
  Trash2,
  Upload,
  Video,
  Volume2,
  Wand2,
  X,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { api, apiUpload, pollBgTask } from '@/lib/api'
import { createShortSaves } from '@/lib/shortSaves'
import { slotToGraphic } from '@/lib/slotGraphic'
import { NameQuestions } from './NameQuestions'
import { useRejects } from './ShortReject'
import { usePublished } from './ShortSource'
import { heldText, listOf, nextId, reviewList, showsUnchecked } from '@/lib/shortReview'
import {
  hasBeatOrderOrOverlapIssues,
  moveBeatWithSnap,
  snapAllBeatsContiguous,
  sortBeatsByTime,
} from '@/lib/beatTimeline'
import CreateShortWorkbench from './CreateShortWorkbench'
import ShortIdeas from './ShortIdeas'
import ShortReview from './ShortReview'
import ShortsCleanup, { useShortsCleanup } from './ShortsCleanup'
import FactNote from './FactNote'
import { Button } from './ui/primitives'
import { cardMetric, withFieldText, withMetric } from '@/lib/cardText'

const LAYOUT_OPTIONS = [
  {
    id: 'presenter_cutout',
    name: 'You in front of the graphics',
    desc: 'Charts, slides and video fill the screen behind you',
  },
  {
    id: 'split_media_top',
    name: 'Graphics on top, you below',
    desc: 'The screen is split in two',
  },
  {
    id: 'full_bleed_cutaway',
    name: 'You full screen, with cutaways',
    desc: 'Graphics take over the whole screen for a moment',
  },
  {
    id: 'dual_host_stack',
    name: 'Two people, one above the other',
    desc: 'For livestreams with a guest',
  },
  {
    id: 'floating_card',
    name: 'You full screen, with a card',
    desc: 'Graphics sit in a card near the top',
  },
]

const BEAT_TEMPLATES = [
  { id: 'short_stock_trace', label: 'Live Stock Trace (Yahoo)' },
  { id: 'short_drawdown_chart', label: 'Live Drawdown Chart (Yahoo)' },
  { id: 'short_stat_punch', label: 'Stat Punch Card' },
  { id: 'short_metric_counter', label: 'Rolling Metric Counter (Odometer)' },
  { id: 'short_slider_reveal', label: 'Before / After Slider Reveal' },
  { id: 'short_verdict_stamp', label: 'Thesis Verdict Stamp' },
  { id: 'short_bars_compare', label: 'Comparison Bars' },
  { id: 'short_beat_bar', label: 'The bar to clear (expected and reported)' },
  { id: 'short_company_slice', label: 'Your slice (dilution and buybacks)' },
  { id: 'short_quote_card', label: 'CEO / Source Quote' },
  { id: 'short_checklist_save', label: 'Saveable 3-Bullet Card (IG/YT)' },
  { id: 'short_exhibit_frame', label: 'Chart / Slide Exhibit' },
]

// The figures these two cards are drawn from. The app works out the difference.
const CARD_FIGURES = {
  short_beat_bar: [['expected', 'Expected, like $33.2B'], ['actual', 'Came in at, like $35.1B']],
  short_company_slice: [['sharesBefore', 'Shares before, like 205M'], ['sharesAfter', 'Shares now, like 250M']],
}

const SHORT_BEAT_VARIANTS = {
  short_stock_trace: [
    { id: '', label: 'Portrait Trace (Default)' },
    { id: 'classic', label: 'Classic Trace' },
  ],
  short_stat_punch: [
    { id: '', label: 'Portrait Stat (Default)' },
    { id: 'classic', label: 'Classic Stat Punch' },
  ],
  short_quote_card: [
    { id: '', label: 'Spoken Quote (Default)' },
    { id: 'classic', label: 'Classic Quote' },
  ],
  short_slider_reveal: [
    { id: '', label: 'Result Split (Default)' },
    { id: 'classic', label: 'Classic Slider' },
  ],
  short_metric_counter: [
    { id: '', label: 'Exact Counter (Default)' },
    { id: 'classic', label: 'Classic Odometer' },
  ],
}

/** The card's big number. Keeps half-typed text such as "1." while the field has focus. */
function MetricInput({ props, onChange }) {
  const [draft, setDraft] = useState(null)
  return (
    <input
      value={draft ?? cardMetric(props)}
      onFocus={() => setDraft(cardMetric(props))}
      onBlur={() => setDraft(null)}
      onChange={(e) => {
        setDraft(e.target.value)
        onChange(withMetric(props, e.target.value))
      }}
      placeholder="Big Metric (e.g. +40%)"
      className="h-7 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[13px]"
    />
  )
}

function fmtDur(sec) {
  const s = Math.max(0, Math.round(Number(sec) || 0))
  const m = Math.floor(s / 60)
  const r = s % 60
  return m > 0 ? `${m}:${String(r).padStart(2, '0')}` : `${r}s`
}

function fmtShortDate(isoDate, ts) {
  let d = null
  if (isoDate && /^\d{4}-\d{2}-\d{2}/.test(isoDate)) {
    const [y, m, day] = isoDate.slice(0, 10).split('-').map(Number)
    d = new Date(y, m - 1, day)
  } else if (ts) {
    d = new Date(Number(ts) * 1000)
  }
  if (!d || Number.isNaN(d.getTime())) return ''
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
}

async function copyText(text, label = 'Copied') {
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    toast.success(`${label} copied to clipboard`)
  } catch {
    toast.error('Clipboard copy failed')
  }
}

export function ShortsStudioView({
  subView = 'studio', // 'studio' | 'library'
  onSubViewChange,
  ideasCount = 0,
  onIdeasCountChange,
  shortToOpen = '',
  onShortOpened,
  pendingClipConvert = null,
  onPendingClipHandled,
}) {
  const [jobs, setJobs] = useState([])
  const [sources, setSources] = useState({ clips: [], roughcuts: [], projects: [], headshots: [], palettes: [] })
  const [engineStatus, setEngineStatus] = useState(null)
  const [loading, setLoading] = useState(true)

  const [selectedId, setSelectedId] = useState(null)
  const [sourceFilter, setSourceFilter] = useState('all')
  const [compactPane, setCompactPane] = useState('Edit')
  const [adjusting, setAdjusting] = useState(false) // the detailed controls are open
  const [rightTab, setRightTab] = useState('design') // 'design' | 'packaging' | 'cover'
  const [previewMode, setPreviewMode] = useState('video') // 'video' | 'cover916' | 'cover45' | 'coverGuide'
  const [captionYGuidePct, setCaptionYGuidePct] = useState(null)
  const captionYGuideTimer = useRef(null)

  const flashCaptionYGuide = useCallback((pct) => {
    setCaptionYGuidePct(pct)
    if (captionYGuideTimer.current) clearTimeout(captionYGuideTimer.current)
    captionYGuideTimer.current = setTimeout(() => setCaptionYGuidePct(null), 2600)
  }, [])
  const [coverNonce, setCoverNonce] = useState(0)

  // Library sub-tabs, date filter, sort & search (default: All intermingled, Most Recent first!)
  const [libTab, setLibTab] = useState('all') // 'all' | 'clips' | 'roughcuts' | 'companion'
  const [libSearch, setLibSearch] = useState('')
  const [libShowFilter, setLibShowFilter] = useState('all')
  const [libDateRange, setLibDateRange] = useState('all') // 'all' | '7d' | '30d' | '90d' | '180d'
  const [libSort, setLibSort] = useState('newest') // 'newest' | 'oldest' | 'longest' | 'shorts'
  const [previewClipId, setPreviewClipId] = useState(null)
  const [busyMap, setBusyMap] = useState({})

  // Companion Short import form
  const [compPath, setCompPath] = useState('')
  const [compProjectId, setCompProjectId] = useState('')
  const [compTicker, setCompTicker] = useState('')
  const [compTitle, setCompTitle] = useState('')
  const [compLayout, setCompLayout] = useState('presenter_cutout')
  const [compMatting, setCompMatting] = useState('rvm')

  // Packaging & Voice Hook local form state
  const [longFormUrl, setLongFormUrl] = useState('')
  const [voiceHookText, setVoiceHookText] = useState('')
  const [customTitleInput, setCustomTitleInput] = useState('')
  const [customTitleScore, setCustomTitleScore] = useState(null)

  // Cover Studio local form state
  const [covHeadline, setCovHeadline] = useState('')
  const [covKicker, setCovKicker] = useState('')
  const [covStatBadge, setCovStatBadge] = useState('')
  const [covSentiment, setCovSentiment] = useState('bull')
  const [covPalette, setCovPalette] = useState('royal_navy_gold')
  const [covHeadshotId, setCovHeadshotId] = useState('')
  const [covSparkline, setCovSparkline] = useState(false)
  const [ytDescDraft, setYtDescDraft] = useState('')
  const [ideasNonce, setIdeasNonce] = useState(0)
  const [reviewing, setReviewing] = useState('decide') // 'rejected' | 'decide' | 'approved' | 'posted'
  // Shorts changed since their video was made. Kept across restarts, so an out-of-date video can't be approved.
  const [dirtyMap, setDirtyMap] = useState(() => {
    try { return JSON.parse(localStorage.getItem('cc_shorts_changed') || '{}') } catch { return {} }
  })
  useEffect(() => {
    localStorage.setItem('cc_shorts_changed', JSON.stringify(Object.fromEntries(Object.entries(dirtyMap).filter(([, changed]) => changed))))
  }, [dirtyMap])
  const [layoutPreviews, setLayoutPreviews] = useState(null) // { cached, elapsed_sec, layouts, moments, previews: { [layout]: [...] } }
  const [previewMomentIdx, setPreviewMomentIdx] = useState(0)
  const [includeDualHostPreview, setIncludeDualHostPreview] = useState(false)
  const [zoomPreview, setZoomPreview] = useState(null) // { layout, name, url, momentLabel }
  const [showGlossaryModal, setShowGlossaryModal] = useState(false)
  const [glossaryEntries, setGlossaryEntries] = useState([])
  const [newGlossCanon, setNewGlossCanon] = useState('')
  const [newGlossAliases, setNewGlossAliases] = useState('')

  // Automated 9-Frame Visual QA + Reference Short Blueprints (Viral Swipe File)
  const [runningVisualQa, setRunningVisualQa] = useState(false)
  const [showVisualQaModal, setShowVisualQaModal] = useState(false)
  const [visualQaNonce, setVisualQaNonce] = useState(0)
  const [showRefModal, setShowRefModal] = useState(false)
  const [references, setReferences] = useState([])
  const [refUrlInput, setRefUrlInput] = useState('')
  const [refPathInput, setRefPathInput] = useState('')
  const [refTitleInput, setRefTitleInput] = useState('')
  const [analyzingRef, setAnalyzingRef] = useState(false)
  const [expandedRefSheetId, setExpandedRefSheetId] = useState(null)

  // Bring in a Short you already edited confirmation modal (Keep Exact Cuts vs Let AI Producer Cut Further)
  const [showImportEditedModal, setShowImportEditedModal] = useState(false)
  const [importAllowAiCuts, setImportAllowAiCuts] = useState(false)
  const [importAutoRender, setImportAutoRender] = useState(false)

  const pollRef = useRef(null)
  const [namesOf, setNamesOf] = useState({}) // {shortId: names that look misspelled}
  const [factChecks, setFactChecks] = useState({}) // {shortId: {items, held}}, always worked out by the server
  const [saves] = useState(() => createShortSaves(async (id, fields) => {
    const res = await api('PUT', `/api/shorts/jobs/${id}`, fields)
    if (!res?.ok) throw new Error(res?.error || 'Could not save Short')
    if (res.job?.fact_check) setFactChecks((m) => ({ ...m, [id]: res.job.fact_check }))
  }, err => toast.error(err.message || 'Could not save Short')))
  useEffect(() => () => { void saves.flushAll() }, [saves])
  const previewVideoRef = useRef(null)
  const finalVideoRef = useRef(null)
  const soloAudioRef = useRef(null)

  // Milestone 1 — Non-Destructive Sound Design (Pre-lapped Motion SFX + Music Reverb Tail + Solo SFX Test)
  const [musicTracks, setMusicTracks] = useState([])
  const [remixingAudio, setRemixingAudio] = useState(false)
  const [auditioningSfx, setAuditioningSfx] = useState(false)
  const [soloSfxActive, setSoloSfxActive] = useState(false)
  const [soloSfxInfo, setSoloSfxInfo] = useState(null)
  const [audioCacheBust, setAudioCacheBust] = useState(0)

  const stopSoloSfx = useCallback(() => {
    try {
      if (soloAudioRef.current) {
        soloAudioRef.current.pause()
        soloAudioRef.current.currentTime = 0
      }
      const vid = finalVideoRef.current || previewVideoRef.current
      if (vid) {
        vid.muted = false
      }
    } catch {}
    setSoloSfxActive(false)
  }, [])

  useEffect(() => {
    api('GET', '/api/roughcut/motion/music')
      .then((r) => {
        if (Array.isArray(r?.tracks)) setMusicTracks(r.tracks)
      })
      .catch(() => {})
  }, [])

  useEffect(() => {
    stopSoloSfx()
    setSoloSfxInfo(null)
  }, [selectedId, stopSoloSfx])

  const runSoloSfxAudition = async () => {
    if (!selectedJob) return
    if (soloSfxActive) {
      stopSoloSfx()
      return
    }
    setAuditioningSfx(true)
    try {
      const wantMode = (selectedJob.spec?.sfx_mode && selectedJob.spec.sfx_mode !== 'off')
        ? selectedJob.spec.sfx_mode
        : 'subtle'
      const r = await api('POST', `/api/shorts/jobs/${selectedJob.id}/audition-sfx`, { sfx_mode: wantMode })
      if (!r?.ok) {
        toast.error(r?.error || 'Could not generate Solo SFX stem')
        return
      }
      setSoloSfxInfo(r)
      if (!r.cue_count) {
        toast.info('No motion beats to sound-design yet — run AI Producer first.')
        return
      }
      setPreviewMode('video')
      const url = `${r.audio_url}?v=${Date.now()}`
      if (!soloAudioRef.current) {
        soloAudioRef.current = new Audio()
      }
      const aud = soloAudioRef.current
      aud.src = url
      aud.onended = () => stopSoloSfx()
      const vid = finalVideoRef.current || previewVideoRef.current
      if (vid) {
        vid.muted = true
        vid.currentTime = 0
        await Promise.all([vid.play().catch(() => {}), aud.play().catch(() => {})])
      } else {
        await aud.play().catch(() => {})
      }
      setSoloSfxActive(true)
      toast.success(`Solo SFX Test: ${r.cue_count} pre-lapped cue${r.cue_count === 1 ? '' : 's'} (VO & music muted)`)
    } catch (err) {
      toast.error(err?.message || 'Solo SFX audition failed')
    } finally {
      setAuditioningSfx(false)
    }
  }

  const applyAudioRemix = async (overrides = null) => {
    if (!selectedJob || remixingAudio) return
    stopSoloSfx()
    setRemixingAudio(true)
    try {
      const payload = {
        sfx_mode: selectedJob.spec?.sfx_mode || 'off',
        music_mode: selectedJob.spec?.music_mode || 'off',
        music_track: selectedJob.spec?.music_track || (musicTracks[0]?.filename || '01_Royal_Ambient_Piano.wav'),
        music_reverb_tail: selectedJob.spec?.music_reverb_tail !== undefined ? !!selectedJob.spec.music_reverb_tail : true,
        ...(overrides || {}),
      }
      const r = await api('POST', `/api/shorts/jobs/${selectedJob.id}/remix-audio`, payload)
      if (!r?.ok) {
        toast.error(r?.error || 'Audio remix failed')
        return
      }
      if (r.job) {
        setJobs((prev) => prev.map((j) => (j.id === selectedJob.id ? r.job : j)))
      }
      setAudioCacheBust((v) => v + 1)
      if (r.saved_only) {
        toast.success('Audio design settings saved (will apply on Render)')
      } else if (r.restored_original) {
        toast.success('Restored original untouched voice audio (~1.5s, video untouched)')
      } else {
        const parts = []
        if (r.sfx_mode !== 'off') parts.push(`${r.cue_count || 0} pre-lapped SFX (${r.sfx_mode})`)
        if (r.music_mode !== 'off') parts.push(`music (${r.music_mode}${r.music_reverb_tail ? ' + tail reverb' : ''})`)
        toast.success(`Fast audio remix ready: ${parts.join(' + ')}`)
      }
    } catch (err) {
      toast.error(err?.message || 'Audio remix failed')
    } finally {
      setRemixingAudio(false)
    }
  }

  const [olderPosted, setOlderPosted] = useState({}) // {month: count} beyond the list
  const rejects = useRejects()
  const loadRejects = rejects.load
  const loadAll = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true)
    try {
      // The first status check after a launch takes several seconds, so the list doesn't wait for it.
      void api('GET', '/api/shorts/status').then((stRes) => { if (stRes.ok) setEngineStatus(stRes) })
      void loadRejects()
      const [jRes, sRes, rRes] = await Promise.all([
        api('GET', '/api/shorts/jobs?limit=300'),
        api('GET', '/api/shorts/sources'),
        api('GET', '/api/shorts/references').catch(() => ({ ok: false })),
      ])
      if (jRes.ok) {
        const list = jRes.jobs || []
        setOlderPosted(jRes.older_posted || {})
        setJobs(list)
        setSelectedId((prev) => (prev && list.some((x) => x.id === prev) ? prev : (reviewList(list, 'decide')[0]?.id || null)))
      }
      if (sRes.ok) {
        setSources({
          clips: sRes.clips || [],
          roughcuts: sRes.roughcuts || [],
          projects: sRes.projects || [],
          headshots: sRes.headshots || [],
          palettes: sRes.palettes || [],
        })
      }
      if (rRes?.ok && Array.isArray(rRes.references)) setReferences(rRes.references)
    } finally {
      if (!quiet) setLoading(false)
    }
  }, [loadRejects])

  useEffect(() => {
    loadAll()
  }, [loadAll])
  const published = usePublished(useCallback(() => void loadAll(true), [loadAll]))
  useEffect(() => {
    if (!shortToOpen) return
    setSelectedId(shortToOpen)
    onShortOpened?.()
    void loadAll(true) // it may be newer than this list
  }, [shortToOpen]) // eslint-disable-line react-hooks/exhaustive-deps
  const cleanup = useShortsCleanup((done) => {
    if (done.length) setDirtyMap((d) => ({ ...d, ...Object.fromEntries(done.map((id) => [id, false])) }))
    void loadAll(true)
  })
  const [showCleanup, setShowCleanup] = useState(false)
  const renderTimes = jobs.map((j) => Number(j.render_meta?.elapsed_sec || 0)).filter(Boolean)
  const minutesEach = renderTimes.length ? Math.max(2, renderTimes.reduce((a, b) => a + b, 0) / renderTimes.length / 60) : 3
  const keepVersion = async (version) => {
    const res = await api('POST', `/api/shorts/jobs/${selectedId}/version`, { keep: version })
    if (res.error) { toast.error(res.error); return }
    setJobs((prev) => prev.map((j) => (j.id === res.job.id ? res.job : j)))
    if (version === 'old') setDirtyMap((d) => ({ ...d, [res.job.id]: res.edited }))
    void cleanup.load()
    toast.success(version === 'new' ? 'Kept the new version' : 'Back to the old version')
  }

  // Lightweight render-progress poller: ONLY merges render status/progress/output paths (NEVER overwrites edits in progress!)
  const writingTexts = (j) => j.posting?.texts?.state === 'writing'
  const waiting = jobs.some((j) => j.status === 'rendering' || writingTexts(j))
  useEffect(() => {
    if (!waiting) {
      if (pollRef.current) clearInterval(pollRef.current)
      pollRef.current = null
      return
    }
    pollRef.current = setInterval(async () => {
      try {
        const jRes = await api('GET', '/api/shorts/jobs')
        if (!jRes.ok || !Array.isArray(jRes.jobs)) return
        const byId = new Map(jRes.jobs.map((x) => [x.id, x]))
        setJobs((prev) =>
          prev.map((cur) => {
            const fresh = byId.get(cur.id)
            if (!fresh) return cur
            if (!cur.spec?.producer_brief && fresh.spec?.producer_brief) return fresh // the AI edit finished meanwhile
            // Preserve user's in-flight layout/title/spec edits while syncing render progress & output files
            if (cur.status === 'rendering' && fresh.status === 'ready') {
              toast.success('Your Short is ready to watch', { description: fresh.title })
            }
            if (writingTexts(cur) && !fresh.posting?.texts) {
              toast.success('Your titles, captions and post for X are ready', { description: fresh.title })
            }
            return {
              ...cur,
              ...(writingTexts(cur) ? { packaging: fresh.packaging } : {}),
              posting: fresh.posting,
              status: fresh.status,
              progress: fresh.progress,
              status_message: fresh.status_message,
              error_text: fresh.error_text,
              output_mp4_path: fresh.output_mp4_path,
              fcpxml_path: fresh.fcpxml_path,
              srt_path: fresh.srt_path,
              render_meta: fresh.render_meta,
              updated_at: fresh.updated_at,
            }
          })
        )
      } catch {}
    }, 1800)
    return () => {
      if (pollRef.current) clearInterval(pollRef.current)
    }
  }, [waiting])

  const selectedJob = jobs.find((j) => j.id === selectedId) || null
  const factCheck = factChecks[selectedId] || { items: {}, held: 0 }
  const unconfirmed = [...new Set(Object.values(factCheck.items).filter((f) => ['blocked', 'check'].includes(f.verdict))
    .flatMap((f) => f.claims.filter((c) => c.verdict !== 'verified' && c.kind !== 'chart').map((c) => c.shown)))]
  // Re-check after any change to the Short, including ones the AI producer or a render made.
  useEffect(() => {
    if (!selectedId) return undefined
    let stale = false
    const timer = setTimeout(async () => {
      const res = await api('GET', `/api/shorts/jobs/${selectedId}`)
      if (!stale && res.job?.fact_check) setFactChecks((m) => ({ ...m, [selectedId]: res.job.fact_check }))
      if (!stale && res.names) setNamesOf((m) => ({ ...m, [selectedId]: res.names }))
    }, 700)
    return () => {
      stale = true
      clearTimeout(timer)
    }
  }, [selectedId, selectedJob?.spec, selectedJob?.status])
  // For code that resumes after an await and must not work from the render it started in.
  const jobsRef = useRef(jobs)
  jobsRef.current = jobs

  // Texts that were written while this Short was open also show up in Adjust.
  const textsAt = selectedJob?.packaging?.generated_at
  useEffect(() => {
    const { youtube_shorts: yt, cover_brief: cb = {} } = selectedJob?.packaging || {}
    if (!yt) return
    setYtDescDraft(yt.description || '')
    setCustomTitleInput(yt.best_title || selectedJob.title || '')
    if (cb.headline) setCovHeadline(cb.headline)
    if (cb.kicker) setCovKicker(cb.kicker)
    setCovStatBadge(cb.stat_badge || '')
    if (cb.sentiment) setCovSentiment(cb.sentiment)
    if (cb.recommended_palette) setCovPalette(cb.recommended_palette)
  }, [selectedId, textsAt]) // eslint-disable-line react-hooks/exhaustive-deps

  // Sync Cover Studio & Voice Hook form inputs when switching selected Short
  useEffect(() => {
    if (!selectedJob) return
    const pkg = selectedJob.packaging || {}
    const cb = pkg.cover_brief || {}
    const ban = selectedJob.spec?.banner || {}
    setCovHeadline(cb.headline || ban.headline || selectedJob.title || '')
    setCovKicker(cb.kicker || ban.kicker || (selectedJob.ticker ? `${selectedJob.ticker} BREAKDOWN` : 'MARKET SIGNAL'))
    setCovStatBadge(cb.stat_badge || ban.badge || '')
    setCovSentiment(cb.sentiment || ban.sentiment || 'neutral')
    setCovPalette(cb.recommended_palette || (selectedJob.ticker === 'SOFI' ? 'sofi_teal' : 'royal_navy_gold'))
    setVoiceHookText(selectedJob.spec?.voice_hook?.text || selectedJob.spec?.optional_voice_hook || '')
    setCustomTitleInput(pkg.youtube_shorts?.best_title || selectedJob.title || '')
    setYtDescDraft(pkg.youtube_shorts?.description || '')
    setCustomTitleScore(null)
    setLayoutPreviews(null)
    setPreviewMomentIdx(0)
    setZoomPreview(null)
    let cancelled = false
    api('GET', `/api/shorts/jobs/${selectedJob.id}/layout-previews`)
      .then((res) => {
        if (!cancelled && res?.ok && res?.cached && res?.previews && Object.keys(res.previews).length > 0) {
          setLayoutPreviews(res)
        }
      })
      .catch(() => {})
    if (selectedJob.output_mp4_path) {
      setPreviewMode('video')
    } else if (pkg.cover?.cover_916_path) {
      setPreviewMode('cover916')
    } else {
      setPreviewMode('video')
    }
    return () => {
      cancelled = true
    }
  }, [selectedJob?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const generateLayoutPreviews = async (includeDualOverride = null) => {
    if (!selectedJob) return
    const key = `layout_prev:${selectedJob.id}`
    const incDual = includeDualOverride !== null ? includeDualOverride : includeDualHostPreview
    setBusyMap((m) => ({ ...m, [key]: 'Rendering 3 frames per layout…' }))
    try {
      const start = await api('POST', `/api/shorts/jobs/${selectedJob.id}/layout-previews`, {
        include_dual_host: incDual,
        use_remotion: true,
        async: true,
      })
      const res = await pollBgTask(start, (st) => {
        if (st.message) setBusyMap((m) => ({ ...m, [key]: `${st.message} (${Math.round(st.elapsed_sec || 0)}s)` }))
      })
      if (res?.error) {
        toast.error(res.error)
        return
      }
      if (res?.previews) {
        setLayoutPreviews(res)
        setPreviewMomentIdx(0)
        toast.success(`Generated ${res.moments?.length || 3} preview frames across ${Object.keys(res.previews).length} layouts in ${res.elapsed_sec || '?'}s`, {
          description: 'Click any layout card below to select it before rendering the full Short.',
        })
      }
    } catch (err) {
      toast.error(err?.message || 'Failed to render layout preview frames')
    } finally {
      setBusyMap((m) => {
        const next = { ...m }
        delete next[key]
        return next
      })
    }
  }

  const openGlossaryModal = async () => {
    setShowGlossaryModal(true)
    try {
      const r = await api('GET', '/api/glossary')
      if (r?.ok && Array.isArray(r.entries)) setGlossaryEntries(r.entries)
    } catch {}
  }

  const addGlossaryTerm = async () => {
    const canon = newGlossCanon.trim()
    if (!canon) return
    try {
      const r = await api('POST', '/api/glossary', { canonical: canon, aliases: newGlossAliases })
      if (r?.ok && Array.isArray(r.entries)) {
        setGlossaryEntries(r.entries)
        setNewGlossCanon('')
        setNewGlossAliases('')
        toast.success(`Added "${canon}" to Finance Whisper Glossary`)
      }
    } catch (err) {
      toast.error(err?.message || 'Could not save glossary term')
    }
  }

  const removeGlossaryTerm = async (canonical) => {
    const next = glossaryEntries.filter((e) => e.canonical !== canonical)
    setGlossaryEntries(next)
    try {
      await api('PUT', '/api/glossary', { entries: next })
    } catch {}
  }

  const [fixingGlossary, setFixingGlossary] = useState(false)

  const applyGlossaryToSelected = async () => {
    if (!selectedJob || fixingGlossary) return
    setFixingGlossary(true)
    try {
      const r = await api('POST', `/api/shorts/jobs/${selectedJob.id}/apply-glossary`, { use_ai: true })
      if (r?.error) {
        toast.error(r.error)
        return
      }
      if (r?.job) {
        setJobs((prev) => prev.map((j) => (j.id === selectedJob.id ? r.job : j)))
      }
      if ((r?.fixes || 0) > 0 || r?.title_changed) {
        const aiTag = (r?.ai_fixes || 0) > 0 ? ' (Glossary + AI Context)' : ''
        toast.success(`Fixed ${r.fixes || 0} caption term${r.fixes === 1 ? '' : 's'}${r.title_changed ? ' + title' : ''}${aiTag} — 20ms timing preserved`)
      } else {
        toast.info('All finance terms in this Short already look accurate!')
      }
    } catch (err) {
      toast.error(err?.message || 'Glossary apply failed')
    } finally {
      setFixingGlossary(false)
    }
  }

  const pollMineTask = useCallback(async (taskId, busyKey, label) => {
    const startTs = Date.now()
    while (Date.now() - startTs < 1_200_000) {
      await new Promise((r) => setTimeout(r, 1200))
      const st = await api('GET', `/api/shorts/mine-tasks/${taskId}`)
      if (st.error) throw new Error(st.error)
      if (st.status === 'running') {
        const secs = Math.max(1, Math.round(st.elapsed_sec || (Date.now() - startTs) / 1000))
        const liveMsg = typeof st.message === 'string' && st.message.trim() ? st.message.trim() : label
        setBusyMap((m) => ({ ...m, [busyKey]: `${liveMsg} (${secs}s)…` }))
        continue
      }
      if (st.status === 'error') {
        throw new Error(st.error || 'Short mining failed')
      }
      if (st.status === 'done') {
        return st.result || { ok: true, count: 0, jobs: [] }
      }
    }
    throw new Error('Timed out waiting for Shorts mining — refresh Shorts to check results.')
  }, [])

  // After a yes: wait for the AI edit in the background, then show the finished edit in the queue.
  const followMake = async (idea, taskId) => {
    await loadAll(true)
    try {
      await pollMineTask(taskId, `make:${idea.id}`, 'AI edit')
    } catch (err) {
      toast.error(`${idea.title}: ${err?.message || 'AI edit failed'}`)
    }
    await loadAll(true)
  }

  // Handle "Send to Shorts" handoff from legacy Clips / History tabs
  const convertClipToShorts = useCallback(async (clipId, note = '', count = 0) => {
    if (!clipId) return
    const key = `clip:${clipId}`
    setBusyMap((m) => ({ ...m, [key]: 'Analyzing script & mining (Auto)…' }))
    try {
      const start = await api('POST', `/api/shorts/mine/clip/${clipId}`, { count, use_llm: true, async: true })
      if (start.error) {
        toast.error(start.error)
        return
      }
      const res = start.task_id
        ? await pollMineTask(start.task_id, key, 'Mining Clip')
        : start
      if (res.error) {
        toast.error(res.error)
        return
      }
      toast.success(`Found ${res.count || 0} idea${res.count === 1 ? '' : 's'} in "${note || 'Livestream Clip'}"`, {
        description: res.editorial_decision || (res.is_multi_host
          ? '2-host stream detected · Dual-Host Stack + DeepFilterNet3 enabled'
          : `Powered by ${res.engine || 'Gemini Flash'} · Script-driven Auto mode`),
      })
      await loadAll(true)
      if (res.jobs?.[0]?.id) {
        setIdeasNonce((n) => n + 1)
        if (onSubViewChange) onSubViewChange('ideas')
      }
    } catch (err) {
      toast.error(err?.message || 'Failed to mine Shorts from clip')
    } finally {
      setBusyMap((m) => {
        const next = { ...m }
        delete next[key]
        return next
      })
    }
  }, [loadAll, onSubViewChange, pollMineTask])

  useEffect(() => {
    if (!pendingClipConvert) return
    const batch = Array.isArray(pendingClipConvert.clips) && pendingClipConvert.clips.length > 0
      ? pendingClipConvert.clips
      : (pendingClipConvert.clipId ? [{ clipId: pendingClipConvert.clipId, note: pendingClipConvert.note || '' }] : [])
    if (batch.length === 0) return
    if (onPendingClipHandled) onPendingClipHandled()
    // Mine sequentially when multiple clips finish together so GPU/Whisper stays smooth
    ;(async () => {
      for (const item of batch) {
        if (item?.clipId) {
          await convertClipToShorts(item.clipId, item.note || '', 0)
        }
      }
    })()
  }, [pendingClipConvert, onPendingClipHandled, convertClipToShorts])

  const mineFromRoughcut = async (rcJob) => {
    const key = `rc:${rcJob.id}`
    setBusyMap((m) => ({ ...m, [key]: 'Reading full script (Auto)…' }))
    try {
      const start = await api('POST', `/api/shorts/mine/roughcut/${rcJob.id}`, { count: 0, use_llm: true, async: true })
      if (start.error) {
        toast.error(start.error)
        return
      }
      const res = start.task_id
        ? await pollMineTask(start.task_id, key, 'Mining Shorts')
        : start
      if (res.error) {
        toast.error(res.error)
        return
      }
      toast.success(`Found ${res.count || 0} idea${res.count === 1 ? '' : 's'} in ${rcJob.ticker || rcJob.title}`, {
        description: res.editorial_decision || 'Say yes to the ones you want made.',
      })
      await loadAll(true)
      if (res.jobs?.[0]?.id) {
        setIdeasNonce((n) => n + 1)
        if (onSubViewChange) onSubViewChange('ideas')
      }
    } catch (err) {
      toast.error(err?.message || 'Failed to mine Shorts from studio video')
    } finally {
      setBusyMap((m) => {
        const next = { ...m }
        delete next[key]
        return next
      })
    }
  }

  const quickClipAction = async (clip, kind) => {
    const key = `q:${clip.id}:${kind}`
    setBusyMap((m) => ({ ...m, [key]: true }))
    try {
      if (kind === 'clean_voice') {
        const r = await api('POST', `/api/clips/${clip.id}/clean-voice`, {})
        if (r.error) toast.error(r.error)
        else toast.success('Polishing voice with DeepFilterNet3 (saves sidecar next to clip)…')
      } else {
        const layout = kind === 'dual_host_stack' ? 'dual_host_stack' : 'active_speaker'
        const r = await api('POST', `/api/clips/${clip.id}/short-916`, { layout })
        if (r.error) toast.error(r.error)
        else toast.success('Making the Short…')
      }
    } finally {
      setBusyMap((m) => {
        const next = { ...m }
        delete next[key]
        return next
      })
    }
  }

  const createCompanionJob = async () => {
    if (!compPath.trim()) {
      toast.error('Paste or drop the path to your recorded 50s Companion Short video (.mp4 / .mov)')
      return
    }
    setBusyMap((m) => ({ ...m, companion: true }))
    try {
      const res = await api('POST', '/api/shorts/jobs', {
        mode: 'companion',
        video_path: compPath.trim(),
        project_id: compProjectId,
        ticker: compTicker.trim().toUpperCase(),
        title: compTitle.trim(),
        layout: compLayout,
        matting_mode: compMatting,
      })
      if (res.error) {
        toast.error(res.error)
        return
      }
      toast.success('Companion Short loaded into Shorts!')
      setCompPath('')
      setCompTitle('')
      await loadAll(true)
      if (res.job?.id) {
        setSelectedId(res.job.id)
        if (onSubViewChange) onSubViewChange('studio')
      }
    } finally {
      setBusyMap((m) => ({ ...m, companion: false }))
    }
  }

  const openImportEditedModal = () => {
    if (!compPath.trim()) {
      toast.error('Select or paste the path to your already-edited Short MP4 from DaVinci Resolve')
      return
    }
    setImportAllowAiCuts(false)
    setImportAutoRender(false)
    setShowImportEditedModal(true)
  }

  const importEditedShortKeepCut = async (opts = {}) => {
    if (!compPath.trim()) {
      toast.error('Select or paste the path to your already-edited Short MP4 from DaVinci Resolve')
      return
    }
    const allowAiCuts = Boolean(opts.allowAiCuts ?? importAllowAiCuts)
    const autoRender = Boolean(opts.autoRender ?? importAutoRender)
    setShowImportEditedModal(false)
    const key = 'import_edited'
    setBusyMap((m) => ({
      ...m,
      [key]: allowAiCuts
        ? 'Aligning, tightening cuts & directing…'
        : 'Aligning & directing (keeping exact cuts)…',
    }))
    try {
      const start = await api('POST', '/api/shorts/import-edited', {
        video_path: compPath.trim(),
        project_id: compProjectId,
        ticker: compTicker.trim().toUpperCase(),
        title: compTitle.trim(),
        layout: compLayout,
        matting_mode: compMatting,
        allow_ai_cuts: allowAiCuts,
        auto_direct: true,
        auto_render: autoRender,
        use_llm: true,
        async: true,
      })
      const res = await pollBgTask(start, (st) => {
        if (st.message) setBusyMap((m) => ({ ...m, [key]: `${st.message} (${Math.round(st.elapsed_sec || 0)}s)` }))
      })
      if (res.error) {
        toast.error(res.error)
        return
      }
      toast.success(
        res.message ||
          (allowAiCuts
            ? 'Imported edited Short & tightened via AI Producer!'
            : 'Imported edited Short — 100% of your Resolve cuts preserved!')
      )
      setCompPath('')
      await loadAll(true)
      if (res.job?.id) {
        setSelectedId(res.job.id)
        if (onSubViewChange) onSubViewChange('studio')
      }
    } catch (err) {
      toast.error(err?.message || 'Failed to import edited Short')
    } finally {
      setBusyMap((m) => {
        const next = { ...m }
        delete next[key]
        return next
      })
    }
  }

  const pickRawVideoFile = async () => {
    try {
      const r = await api('POST', '/api/snipcut/pick-file', {})
      if (r?.path) {
        setCompPath(r.path)
        if (!compTitle.trim()) {
          const base = r.path.split('/').pop()?.replace(/\.[^.]+$/, '')?.replace(/[_-]+/g, ' ')?.trim()
          if (base) setCompTitle(base)
        }
      } else if (r?.error && !/cancel/i.test(r.error)) {
        toast.error(r.error)
      }
    } catch (err) {
      toast.error(err?.message || 'Could not open Finder picker — paste the file path directly.')
    }
  }

  const mineFromEditedVideo = async () => {
    if (!compPath.trim()) {
      toast.error('Select or paste the path to your raw livestream or video file (.mp4 / .mov / .mkv)')
      return
    }
    const key = 'edited_vid'
    setBusyMap((m) => ({ ...m, [key]: 'Transcribing & scanning full video…' }))
    try {
      const start = await api('POST', '/api/shorts/mine/video', {
        video_path: compPath.trim(),
        project_id: compProjectId,
        ticker: compTicker.trim().toUpperCase(),
        title: compTitle.trim(),
        count: 0,
        use_llm: true,
        async: true,
      })
      if (start.error) {
        toast.error(start.error)
        return
      }
      const res = start.task_id ? await pollMineTask(start.task_id, key, 'Mining Raw Video') : start
      if (res.error) {
        toast.error(res.error)
        return
      }
      toast.success(`Found ${res.count || 0} idea${res.count === 1 ? '' : 's'} in video!`, {
        description: res.editorial_decision || (res.is_multi_host
          ? '2-host stream detected · Dual-Host Stack + DeepFilterNet3 enabled'
          : `Powered by ${res.engine || 'Gemini Flash'} · 50s–2m45s (<3m) window`),
      })
      setCompPath('')
      await loadAll(true)
      if (res.jobs?.[0]?.id) {
        setIdeasNonce((n) => n + 1)
        if (onSubViewChange) onSubViewChange('ideas')
      }
    } catch (err) {
      toast.error(err?.message || 'Failed to mine Shorts from edited video')
    } finally {
      setBusyMap((m) => {
        const next = { ...m }
        delete next[key]
        return next
      })
    }
  }

  const directorV2 = engineStatus?.director_version === 'v2' // slower, and checks its own facts

  const [directorError, setDirectorError] = useState(null)

  const runAiProducer = async (director) => {
    if (!selectedJob) return
    setDirectorError(null)
    const targetId = selectedJob.id
    if (!(await saves.flush(targetId))) return
    const key = `dir:${targetId}`
    setBusyMap((m) => ({ ...m, [key]: 'Directing…' }))
    try {
      const keepFull = !!selectedJob.spec?.keep_full_cut
      const density = selectedJob.spec?.motion_density || 'balanced'
      const start = await api('POST', `/api/shorts/jobs/${targetId}/direct`, {
        use_llm: true,
        auto_apply_layout: !keepFull,
        tighten_script: !keepFull,
        motion_density: density,
        ...(director ? { director } : {}),
        async: true,
      })
      if (start.error) {
        toast.error(start.error)
        return
      }
      const res = start.task_id ? await pollMineTask(start.task_id, key, 'AI Producer') : start
      if (res.error) {
        toast.error(res.error)
        return
      }
      if (res.job) {
        setJobs((prev) => prev.map((j) => (j.id === targetId ? res.job : j)))
        if (res.job.output_mp4_path) setDirtyMap((d) => ({ ...d, [targetId]: true }))
      }
      const pb = res.producer_brief || {}
      toast.success(`AI Producer directed ${pb.beats_count || 0} word-synced beats (Score ${pb.overall_score || 0}/100)`, {
        description: pb.layout_rationale || 'Tightened pauses/fillers & synced visuals to spoken triggers',
      })
    } catch (err) {
      if (directorV2 && !director) {
        setDirectorError({ jobId: targetId, text: `${err?.message || 'The director failed.'} Your Short is unchanged.` })
      } else {
        toast.error(err?.message || 'AI Producer failed')
      }
    } finally {
      setBusyMap((m) => {
        const next = { ...m }
        delete next[key]
        return next
      })
    }
  }

  const [adjustingBounds, setAdjustingBounds] = useState(false)
  const [editingCaptions, setEditingCaptions] = useState(false)
  const [showRedlineDiff, setShowRedlineDiff] = useState(false)
  const [captionDraftWords, setCaptionDraftWords] = useState([])
  const [editingWordIdx, setEditingWordIdx] = useState(-1)
  const [findText, setFindText] = useState('')
  const [replaceText, setReplaceText] = useState('')
  const [savingCaptions, setSavingCaptions] = useState(false)

  // Descript-style Cut by words (sentence & word-level Cut / Restore)
  const [editingScriptCuts, setEditingScriptCuts] = useState(false)
  const [loadingScriptEditor, setLoadingScriptEditor] = useState(false)
  const [savingScriptCuts, setSavingScriptCuts] = useState(false)
  const [scriptEditorData, setScriptEditorData] = useState(null)
  const [keptWidSet, setKeptWidSet] = useState(() => new Set())
  const [initialKeptWids, setInitialKeptWids] = useState([])
  const [lastClickedWid, setLastClickedWid] = useState(null)
  const [lastClickTargetKeep, setLastClickTargetKeep] = useState(false)
  const [scriptPadBefore, setScriptPadBefore] = useState(12)
  const [scriptPadAfter, setScriptPadAfter] = useState(12)
  const [showContextLines, setShowContextLines] = useState(true)

  // Keep caption & script cut drafts synced whenever user switches to a different Short
  useEffect(() => {
    setEditingCaptions(false)
    setEditingWordIdx(-1)
    setCaptionDraftWords([])
    setFindText('')
    setReplaceText('')
    setEditingScriptCuts(false)
    setScriptEditorData(null)
    setKeptWidSet(new Set())
    setInitialKeptWids([])
    setLastClickedWid(null)
    setScriptPadBefore(12)
    setScriptPadAfter(12)
  }, [selectedJob?.id])

  const loadScriptEditor = async (padBefore = 12, padAfter = 12, preserveSelection = false) => {
    if (!selectedJob) return
    const targetId = selectedJob.id
    setLoadingScriptEditor(true)
    try {
      const res = await api('GET', `/api/shorts/jobs/${targetId}/script-editor?pad_before=${padBefore}&pad_after=${padAfter}`)
      if (res.error) {
        toast.error(res.error)
        return
      }
      setScriptEditorData(res)
      setScriptPadBefore(padBefore)
      setScriptPadAfter(padAfter)
      const serverKept = []
      for (const s of (res.sentences || [])) {
        for (const w of (s.words || [])) {
          if (w.kept) serverKept.push(w.wid)
        }
      }
      if (!preserveSelection) {
        setKeptWidSet(new Set(serverKept))
        setInitialKeptWids(serverKept)
        setLastClickedWid(null)
      }
      setEditingCaptions(false)
      setEditingScriptCuts(true)
    } finally {
      setLoadingScriptEditor(false)
    }
  }

  const toggleSentenceKept = (sent, forceKeep = null) => {
    const wids = (sent.words || []).map((w) => w.wid)
    if (!wids.length) return
    setKeptWidSet((prev) => {
      const next = new Set(prev)
      const keptCount = wids.filter((id) => next.has(id)).length
      const targetKeep = forceKeep !== null ? forceKeep : keptCount < wids.length
      for (const id of wids) {
        if (targetKeep) next.add(id)
        else next.delete(id)
      }
      return next
    })
    setLastClickedWid(null)
  }

  const toggleWordKept = (wid, shiftKey = false) => {
    setKeptWidSet((prev) => {
      const next = new Set(prev)
      if (shiftKey && lastClickedWid !== null && scriptEditorData?.sentences?.length) {
        const allWids = []
        for (const s of scriptEditorData.sentences) {
          for (const w of (s.words || [])) allWids.push(w.wid)
        }
        const i0 = allWids.indexOf(lastClickedWid)
        const i1 = allWids.indexOf(wid)
        if (i0 !== -1 && i1 !== -1) {
          const lo = Math.min(i0, i1)
          const hi = Math.max(i0, i1)
          for (let k = lo; k <= hi; k++) {
            if (lastClickTargetKeep) next.add(allWids[k])
            else next.delete(allWids[k])
          }
          return next
        }
      }
      const nextKeep = !next.has(wid)
      if (nextKeep) next.add(wid)
      else next.delete(wid)
      setLastClickedWid(wid)
      setLastClickTargetKeep(nextKeep)
      return next
    })
  }

  const applyScriptCuts = async (alsoRerender = false) => {
    if (!selectedJob) return
    const targetId = selectedJob.id
    if (!(await saves.flush(targetId))) return
    const keptArr = Array.from(keptWidSet).sort((a, b) => a - b)
    if (keptArr.length === 0) {
      toast.error('Keep at least one sentence or word before saving.')
      return
    }
    setSavingScriptCuts(true)
    try {
      const res = await api('POST', `/api/shorts/jobs/${targetId}/apply-script-cuts`, {
        kept_wids: keptArr,
        also_rerender: alsoRerender,
      })
      if (res.error) {
        toast.error(res.error)
        return
      }
      if (res.job) {
        setJobs((prev) => prev.map((j) => (j.id === targetId ? res.job : j)))
        setDirtyMap((d) => ({ ...d, [targetId]: !alsoRerender && !!res.job.output_mp4_path }))
      }
      toast.success(res.message || 'Updated Short script cuts')
      if (alsoRerender) {
        setEditingScriptCuts(false)
      } else {
        // Refresh editor snapshot so initial baseline matches newly saved cuts
        await loadScriptEditor(scriptPadBefore, scriptPadAfter, false)
      }
    } finally {
      setSavingScriptCuts(false)
    }
  }

  const openCaptionEditor = () => {
    if (!selectedJob) return
    const ws = (selectedJob.spec?.words || []).map((w) => ({
      word: String(w.word || ''),
      start: Number(w.start || 0),
      end: Number(w.end || 0),
    }))
    setEditingScriptCuts(false)
    setCaptionDraftWords(ws)
    setEditingWordIdx(-1)
    setEditingCaptions(true)
  }

  const applyCaptionFindReplace = () => {
    const q = findText.trim()
    if (!q) return
    const { words, hits } = replaceCaptionText(captionDraftWords, q, replaceText)
    if (hits) setCaptionDraftWords(words)
    if (hits > 0) toast.success(`Replaced ${hits} word(s) — click Save & Fast Re-Burn to apply`)
    else toast.error(`No caption words matched "${q}"`)
  }

  const saveCaptionWords = async (alsoRerender = true) => {
    if (!selectedJob) return
    const targetId = selectedJob.id
    if (!(await saves.flush(targetId))) return
    setSavingCaptions(true)
    try {
      const cleaned = captionDraftWords.filter((w) => String(w.word || '').trim().length > 0)
      const res = await api('PUT', `/api/shorts/jobs/${targetId}/words`, {
        words: cleaned,
        also_rerender: alsoRerender,
      })
      if (res.error) {
        toast.error(res.error)
        return
      }
      if (res.job) {
        setJobs((prev) => prev.map((j) => (j.id === targetId ? res.job : j)))
        setDirtyMap((d) => ({ ...d, [targetId]: !alsoRerender && !!res.job.output_mp4_path }))
      }
      setEditingCaptions(false)
      setEditingWordIdx(-1)
      toast.success(
        alsoRerender
          ? 'Captions saved. Updating the video, about 15 seconds.'
          : 'Saved caption edits & synced .srt (click Re-Render when ready)'
      )
    } finally {
      setSavingCaptions(false)
    }
  }

  const adjustClipBounds = async ({ deltaStart = 0, deltaEnd = 0, finishSentence = false, through = 0 }) => {
    if (!selectedJob) return
    const targetId = selectedJob.id
    if (!(await saves.flush(targetId))) return
    setAdjustingBounds(true)
    try {
      const res = await api('POST', `/api/shorts/jobs/${targetId}/adjust-bounds`, {
        delta_start_sec: deltaStart,
        delta_end_sec: deltaEnd,
        extend_to_sentence_end: finishSentence,
        through_sec: through,
      })
      if (res.error) {
        toast.error(res.error)
        return
      }
      if (res.job) {
        setJobs((prev) => prev.map((j) => (j.id === targetId ? res.job : j)))
        if (res.job.output_mp4_path) setDirtyMap((d) => ({ ...d, [targetId]: true }))
        if (editingCaptions) {
          setCaptionDraftWords((res.job.spec?.words || []).map((w) => ({ ...w })))
        }
      }
      toast.success(res.old_dur_sec === res.new_dur_sec ? 'The length stayed the same' : `Now ${res.new_dur_sec} seconds long, was ${res.old_dur_sec}`)
    } finally {
      setAdjustingBounds(false)
    }
  }

  const toggleTightenMode = async (tighten) => {
    if (!selectedJob) return
    const targetId = selectedJob.id
    if (!(await saves.flush(targetId))) return
    const res = await api('POST', `/api/shorts/jobs/${targetId}/tighten`, { tighten })
    if (res.error) {
      toast.error(res.error)
      return
    }
    if (res.job) {
      setJobs((prev) => prev.map((j) => (j.id === targetId ? res.job : j)))
      if (res.job.output_mp4_path) setDirtyMap((d) => ({ ...d, [targetId]: true }))
    }
    toast.success(tighten ? 'Switched to Tightened Cut (pauses & fillers trimmed)' : 'Restored Original Uncut timing')
  }

  const patchSelected = async (fields, quiet = false, debounceMs = 0) => {
    if (!selectedJob) return
    const targetId = selectedJob.id
    const { typed_ids: _typed, ...shown } = fields
    // Optimistic zero-lag local state update so clicks & typing respond immediately
    // `fields.spec` holds only the changed keys; the server merges it the same way.
    setJobs((prev) => prev.map((j) => (j.id === targetId
      ? { ...j, ...shown, ...(fields.spec ? { spec: { ...(j.spec || {}), ...fields.spec } } : {}) }
      : j)))
    const visualKeys = ['layout', 'matting_mode', 'spec', 'title', 'ticker']
    if (selectedJob.output_mp4_path && visualKeys.some((k) => k in fields)) {
      setDirtyMap((d) => ({ ...d, [targetId]: true }))
    }

    const saved = await saves.save(targetId, fields, debounceMs)
    if (saved && !quiet) toast.success('Short settings saved')
    return saved
  }

  const updateSpecField = async (patchObj, topPatch = {}, debounceMs = 0) => {
    if (!selectedJob) return
    await patchSelected({ ...topPatch, spec: patchObj }, true, debounceMs)
  }

  const startRender = async () => {
    if (!selectedJob) return
    const targetId = selectedJob.id
    if (!(await saves.flush(targetId))) return
    const res = await api('POST', `/api/shorts/jobs/${targetId}/render`, { also_export_fcpxml: true })
    if (res.error) {
      toast.error(res.error)
      return
    }
    setDirtyMap((d) => ({ ...d, [targetId]: false }))
    toast.success('Making your video')
    setJobs((prev) => prev.map((j) => j.id !== targetId ? j : {
      ...j, status: res.job.status, progress: res.job.progress, status_message: res.job.status_message,
      error_text: res.job.error_text,
    }))
  }

  const [exportingXml, setExportingXml] = useState(false)
  const [exportXmlStatus, setExportXmlStatus] = useState('')
  const [downloadingMp4, setDownloadingMp4] = useState(false)

  const exportResolveXml = async () => {
    if (!selectedJob) return
    if (!(await saves.flush(selectedJob.id))) return
    setExportingXml(true)
    setExportXmlStatus('Packaging all layers…')
    try {
      const start = await api('POST', `/api/shorts/jobs/${selectedJob.id}/export-fcpxml`, {
        reveal_finder: true,
        async: true,
      })
      if (start.error) {
        toast.error(start.error)
        return
      }
      const res = start.task_id
        ? await pollBgTask(start, (st) => {
            if (st?.message) setExportXmlStatus(st.message)
          })
        : start
      if (res?.error) {
        toast.error(res.error)
        return
      }
      const msg = res?.resolve?.message || 'Resolve project saved and shown in Finder.'
      toast.success(msg)
      if (res?.job) setJobs((prev) => prev.map((j) => (j.id === selectedJob.id ? res.job : j)))
    } finally {
      setExportingXml(false)
      setExportXmlStatus('')
    }
  }

  const downloadShortMp4 = async () => {
    if (!selectedJob) return
    if (!selectedJob.output_mp4_path) {
      toast.error('Make the video first, then save a copy.')
      return
    }
    setDownloadingMp4(true)
    try {
      const res = await api('POST', `/api/shorts/jobs/${selectedJob.id}/download-mp4`, {})
      if (res.error) {
        toast.error(res.error)
        return
      }
      if (res.copied_to_downloads) setJobs((cur) => cur.map((j) => (j.id === selectedJob.id ? { ...j, posting: { ...j.posting, copy: { name: res.filename, path: res.path } } } : j)))
      toast.success(res.message)
    } finally {
      setDownloadingMp4(false)
    }
  }

  const revealOutput = async () => {
    if (!selectedJob) return
    const res = await api('POST', `/api/shorts/jobs/${selectedJob.id}/reveal`, {})
    if (res.error) toast.error(res.error)
  }

  // Keep sidebar active count badge synced whenever jobs mutate

  const reviewJobs = reviewList(jobs, reviewing, sourceFilter)

  // Whatever opens a Short (a new one, an undo, another screen) also brings up the list it's in.
  useEffect(() => {
    if (!selectedJob) return
    setReviewing(listOf(selectedJob))
    if (sourceFilter !== 'all' && selectedJob.source_kind !== sourceFilter) setSourceFilter('all')
  }, [selectedId, selectedJob && listOf(selectedJob)]) // eslint-disable-line react-hooks/exhaustive-deps

  const showList = (list, source) => {
    setReviewing(list)
    setSourceFilter(source)
    const shown = reviewList(jobs, list, source)
    if (!shown.some((j) => j.id === selectedId)) setSelectedId(shown[0]?.id || null)
  }

  const setJobLifecycle = async (jobObj, nextStage, extraFields = {}) => {
    if (!jobObj?.id || !(await saves.flush(jobObj.id))) return
    const before = { lifecycle_stage: jobObj.lifecycle_stage || 'active', posted_at: jobObj.posted_at || '' }
    for (const key of Object.keys(extraFields)) before[key] = jobObj[key] ? 1 : 0
    const after = nextId(reviewJobs, jobObj.id)
    const res = await api('PUT', `/api/shorts/jobs/${jobObj.id}`, { lifecycle_stage: nextStage, ...extraFields })
    if (res.error) {
      toast.error(res.error)
      return
    }
    setJobs((cur) => cur.map((j) => (j.id === jobObj.id ? res.job : j)))
    setSelectedId((cur) => (cur === jobObj.id ? after : cur))
    toast.success({ active: 'Back in To decide', posted: `Posted in ${new Date().toLocaleDateString('en-US', { month: 'long' })}` }[nextStage], {
      description: jobObj.title,
      action: {
        label: 'Undo',
        onClick: async () => {
          const undo = await api('PUT', `/api/shorts/jobs/${jobObj.id}`, before)
          if (!undo?.job) { toast.error(undo?.error || 'Could not undo that'); return }
          setJobs((cur) => cur.map((j) => (j.id === jobObj.id ? undo.job : j)))
          setSelectedId(jobObj.id)
        },
      },
    })
  }

  // Yes to a finished video. It stays on screen, now under Approved, with its file in Downloads and its texts on the way.
  const approving = useRef(false)
  const approveSelected = async () => {
    if (!selectedJob || approving.current) return
    const { id, title } = selectedJob
    approving.current = true
    try {
      if (!(await saves.flush(id))) return
      const res = await api('POST', `/api/shorts/jobs/${id}/yes`)
      if (res.error) { toast.error(res.error); return }
      setJobs((cur) => cur.map((j) => (j.id === id ? res.job : j)))
      toast.success(res.job.posting?.copy?.name ? 'Approved and saved to Downloads' : 'Approved', {
        description: title,
        action: {
          label: 'Undo',
          onClick: async () => {
            const undo = await api('PUT', `/api/shorts/jobs/${id}`, { lifecycle_stage: 'active' })
            if (!undo?.job) { toast.error(undo?.error || 'Could not undo that'); return }
            setJobs((cur) => cur.map((j) => (j.id === id ? undo.job : j)))
            setSelectedId(id)
          },
        },
      })
    } finally {
      approving.current = false
    }
  }

  // No to a finished Short. The next one comes up, and why goes to the AI that makes the next ones.
  const answerReject = async (id, body) => {
    const res = await api('POST', `/api/shorts/jobs/${id}/reject`, body)
    if (res.error) { toast.error(res.error); return false }
    setJobs((cur) => cur.map((j) => (j.id === id ? res.job : j)))
    rejects.took(res)
    return true
  }
  const rejectSelected = async (reasons, note) => {
    if (!selectedJob || !(await saves.flush(selectedJob.id))) return
    const { id, title } = selectedJob
    const after = nextId(reviewJobs, id)
    if (!(await answerReject(id, { reasons, note }))) return
    setSelectedId((cur) => (cur === id ? after : cur))
    toast.success('Moved to Rejected', { description: title, action: { label: 'Undo', onClick: async () => { if (await answerReject(id, { undo: true })) setSelectedId(id) } } })
  }
  const bringBack = async () => {
    const { id, title } = selectedJob
    if (await answerReject(id, { undo: true })) toast.success('Back in To decide', { description: title })
  }
  const sayWhy = async (reasons, note) => {
    const ok = await answerReject(selectedJob.id, { reasons, note })
    if (ok) toast.success('Saved. The next Shorts are made with this in mind.')
    return ok
  }

  const tookJob = (res) => {
    if (res?.job) setJobs((cur) => cur.map((j) => (j.id === res.job.id ? { ...j, packaging: res.job.packaging, posting: res.job.posting } : j)))
    if (res?.error) toast.error(res.error)
    return !!res?.job
  }
  const writeTexts = async () => tookJob(await api('POST', `/api/shorts/jobs/${selectedJob.id}/texts`))
  const saveXPost = async (side, text, id = selectedJob.id) => tookJob(await api('PUT', `/api/shorts/jobs/${id}/x-post`, { side, text }))
  const rewriteXPost = async (side, note, before) => {
    const { id } = selectedJob
    if (!tookJob(await pollBgTask(await api('POST', `/api/shorts/jobs/${id}/x-post`, { side, note })))) return false
    toast.success('Written again', { action: { label: 'Undo', onClick: () => void saveXPost(side, before, id) } })
    return true
  }

  const deleteSelected = async () => {
    if (!selectedJob || !(await saves.flush(selectedJob.id))) return
    const { id } = selectedJob
    const after = nextId(reviewJobs, id)
    const res = await api('DELETE', `/api/shorts/jobs/${id}`)
    if (res.error) {
      toast.error(res.error)
      return
    }
    setJobs((cur) => cur.filter((j) => j.id !== id))
    setSelectedId((cur) => (cur === id ? after : cur))
    toast.success('Short deleted')
  }

  const tickPosted = ({ lifecycle_stage: stage, ...ticks }) => {
    const now = { ...selectedJob, ...ticks, lifecycle_stage: stage || selectedJob.lifecycle_stage }
    if (listOf(now) === 'posted' && listOf(selectedJob) !== 'posted') void setJobLifecycle(selectedJob, stage, ticks)
    else void patchSelected({ ...ticks, ...(stage && { lifecycle_stage: stage }) }, true)
  }

  // Adjust opens on the part he asked for: 'design', 'packaging', or a section inside Design.
  const openAdjust = (part = 'design') => {
    const section = { graphics: 'short-graphics', script: 'short-script' }[part]
    setRightTab(section ? 'design' : part)
    setCompactPane('Edit')
    setAdjusting(true)
    if (section) setTimeout(() => {
      const waiting = part === 'graphics' && document.querySelector('#short-graphics [data-fact-note]')
      if (waiting) waiting.scrollIntoView({ block: 'center' })
      else document.getElementById(section)?.scrollIntoView({ block: 'start' })
    }, 60)
  }
  useEffect(() => { if (subView !== 'studio') setAdjusting(false) }, [subView])

  const runVoiceHook = async () => {
    if (!selectedJob || !voiceHookText.trim()) {
      toast.error('Enter a crisp 1-sentence hook line first')
      return
    }
    setBusyMap((m) => ({ ...m, voiceHook: true }))
    try {
      const start = await api('POST', `/api/shorts/jobs/${selectedJob.id}/voice-hook`, {
        text: voiceHookText.trim(),
        async: true,
      })
      const res = await pollBgTask(start)
      if (res.error) toast.error(res.error)
      else {
        toast.success(`Chatterbox voice hook ready (${res.voice_hook?.duration_sec || 2}s WAV)!`)
        setJobs((prev) => prev.map((j) => (j.id === selectedJob.id ? res.job : j)))
      }
    } finally {
      setBusyMap((m) => ({ ...m, voiceHook: false }))
    }
  }

  const runPackagingPack = async () => {
    if (!selectedJob) return
    setBusyMap((m) => ({ ...m, packaging: true }))
    try {
      const start = await api('POST', `/api/shorts/jobs/${selectedJob.id}/package`, {
        use_llm: true,
        long_form_url: longFormUrl.trim(),
        async: true,
      })
      const res = await pollBgTask(start)
      if (res.error) {
        toast.error(res.error)
        return
      }
      setJobs((prev) => prev.map((j) => (j.id === selectedJob.id ? res.job : j)))
      if (res.packaging?.youtube_shorts?.description) {
        setYtDescDraft(res.packaging.youtube_shorts.description)
      }
      const cb = res.packaging?.cover_brief || {}
      if (cb.headline) setCovHeadline(cb.headline)
      if (cb.kicker) setCovKicker(cb.kicker)
      if (cb.stat_badge !== undefined) setCovStatBadge(cb.stat_badge)
      if (cb.sentiment) setCovSentiment(cb.sentiment)
      if (cb.recommended_palette) setCovPalette(cb.recommended_palette)
      toast.success('Titles and captions are ready')
    } finally {
      setBusyMap((m) => ({ ...m, packaging: false }))
    }
  }

  const runCoverRender = async (targetPreview = 'cover916', { aiPolish = false } = {}) => {
    if (!selectedJob) return
    setBusyMap((m) => ({ ...m, cover: aiPolish ? 'ai' : 'local' }))
    try {
      const res = await api('POST', `/api/shorts/jobs/${selectedJob.id}/cover`, {
        headline: covHeadline.trim(),
        kicker: covKicker.trim(),
        stat_badge: covStatBadge.trim(),
        sentiment: covSentiment,
        palette_id: covPalette,
        headshot_id: covHeadshotId,
        include_sparkline: covSparkline,
        ai_polish: aiPolish,
      })
      if (res.error) {
        toast.error(res.error)
        return
      }
      setJobs((prev) => prev.map((j) => (j.id === selectedJob.id ? res.job : j)))
      setCoverNonce((n) => n + 1)
      setPreviewMode(targetPreview)
      toast.success(
        aiPolish
          ? 'Polished covers are ready'
          : 'Covers are ready'
      )
    } finally {
      setBusyMap((m) => ({ ...m, cover: false }))
    }
  }

  const defaultCaptionYForLayout = useCallback((layoutId) => {
    if (layoutId === 'presenter_cutout') return 1120
    if (layoutId === 'split_media_top') return 1015
    if (layoutId === 'dual_host_stack') return 905
    return 1380
  }, [])

  const switchJobLayout = useCallback((nextLayout, { openSim = false } = {}) => {
    if (!selectedJob || !nextLayout) return
    const prevLayout = selectedJob.layout || 'floating_card'
    const curSpec = selectedJob.spec || {}
    const prevMap = { ...(curSpec.caption_y_by_layout || {}) }
    const curY = Number(curSpec.caption_y || defaultCaptionYForLayout(prevLayout))
    prevMap[prevLayout] = curY
    const nextY = Number(prevMap[nextLayout] || defaultCaptionYForLayout(nextLayout))
    updateSpecField(
      { layout: nextLayout, caption_y: nextY, caption_y_by_layout: prevMap },
      { layout: nextLayout }
    )
    if (openSim || (selectedJob.output_mp4_path && selectedJob.status === 'ready' && nextLayout !== prevLayout)) {
      setPreviewMode('layout_sim')
    }
  }, [selectedJob, defaultCaptionYForLayout, updateSpecField])

  const switchPreviewMode = async (nextMode) => {
    if (nextMode === 'video' || nextMode === 'layout_sim') {
      setPreviewMode(nextMode)
      return
    }
    // Auto-render the $0 0.4s Cover if the user clicks Cover 9:16 / IG 4:5 / Safe Zone before rendering one!
    if (selectedJob && !selectedJob.packaging?.cover?.cover_916_path) {
      await runCoverRender(nextMode)
      return
    }
    setPreviewMode(nextMode)
  }

  const scoreCustomTitle = async () => {
    if (!customTitleInput.trim()) return
    const res = await api('POST', '/api/shorts/score-title', {
      title: customTitleInput.trim(),
      ticker: selectedJob?.ticker || '',
    })
    if (res.ok) setCustomTitleScore(res)
  }

  const beatAssetPickerRef = useRef(null)
  const [beatUploadTarget, setBeatUploadTarget] = useState(null)
  const [uploadingBeatAsset, setUploadingBeatAsset] = useState(false)
  const [draggingBeatIdx, setDraggingBeatIdx] = useState(null)
  const [dropSlotIdx, setDropSlotIdx] = useState(null)
  const [recentBeatId, setRecentBeatId] = useState(null)

  const handleSortBeatsByTime = () => {
    if (!selectedJob) return
    const sorted = sortBeatsByTime(selectedJob.spec?.beats || [])
    updateSpecField({ beats: sorted })
    toast.success('Sorted beats chronologically by start time')
  }

  const handleSnapAllBeats = () => {
    if (!selectedJob) return
    const totalDur = Number(selectedJob.spec?.duration_est_sec || 0)
    const snapped = snapAllBeatsContiguous(selectedJob.spec?.beats || [], totalDur)
    updateSpecField({ beats: snapped })
    toast.success('Snapped all beat timestamps end-to-end (zero gaps or overlaps)')
  }

  const handleMoveBeatWithSnap = (fromIdx, insertBeforeIdx) => {
    if (!selectedJob || fromIdx === null || fromIdx === undefined) return
    const beats = selectedJob.spec?.beats || []
    const totalDur = Number(selectedJob.spec?.duration_est_sec || 0)
    const nextBeats = moveBeatWithSnap(beats, fromIdx, insertBeforeIdx, totalDur)
    const movedId = beats[fromIdx]?.id
    updateSpecField({ beats: nextBeats })
    if (movedId) {
      const placed = nextBeats.find((x) => x.id === movedId)
      if (placed) {
        toast.success(`Snapped beat to ${placed.start}s – ${placed.end}s`)
      }
    }
    setDraggingBeatIdx(null)
    setDropSlotIdx(null)
    setRecentBeatId(null)
  }

  const insertBeatNonOverlapping = (existingBeats, newBeat) => {
    const ns = Number(newBeat.start || 0)
    const ne = Number(newBeat.end || ns + 4.0)
    const adjusted = []
    for (const b of existingBeats) {
      const bs = Number(b.start || 0)
      const be = Number(b.end || bs + 3.0)
      // Drop a motion beat completely covered by the new custom beat; trim partial overlaps
      if (be <= ns || bs >= ne) {
        adjusted.push(b)
      } else if (bs < ns && be > ne) {
        adjusted.push({ ...b, end: Number(ns.toFixed(2)) })
      } else if (bs < ns) {
        if (ns - bs >= 0.8) adjusted.push({ ...b, end: Number(ns.toFixed(2)) })
      } else if (be > ne) {
        if (be - ne >= 0.8) adjusted.push({ ...b, start: Number(ne.toFixed(2)) })
      }
    }
    adjusted.push(newBeat)
    adjusted.sort((a, b) => Number(a.start || 0) - Number(b.start || 0))
    return adjusted
  }

  const triggerBeatAssetUpload = (target) => {
    setBeatUploadTarget(target)
    if (beatAssetPickerRef.current) {
      beatAssetPickerRef.current.value = ''
      beatAssetPickerRef.current.click()
    }
  }

  const handleBeatAssetFilePicked = async (file) => {
    if (!file || !selectedJob || !beatUploadTarget) return
    const targetId = selectedJob.id
    const targetBeat = beatUploadTarget.mode === 'beat' ? selectedJob.spec?.beats?.[beatUploadTarget.idx] : null
    setUploadingBeatAsset(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      const res = await apiUpload('/api/shorts/upload-asset', fd)
      if (!res || res.error) {
        toast.error(res?.error || 'Could not upload visual asset')
        return
      }
      // Beats may have been edited, moved or deleted while the file uploaded.
      const liveSpec = jobsRef.current.find((j) => j.id === targetId)?.spec || {}
      const beats = [...(liveSpec.beats || [])]
      if (beatUploadTarget.mode === 'beat') {
        const idx = targetBeat?.id ? beats.findIndex((b) => b.id === targetBeat.id) : beatUploadTarget.idx
        if (idx < 0) {
          toast.error('That beat was removed while the file was uploading')
          return
        }
        const cur = beats[idx] || {}
        const nextKind = res.kind === 'video' ? 'video' : 'image'
        beats[idx] = {
          ...cur,
          kind: nextKind,
          asset_id: res.id,
          source_label: res.filename || file.name,
          preview_url: res.preview_url || '',
          fit: cur.fit || 'contain',
          ...(nextKind === 'video'
            ? { video_path: res.path, video_start: cur.video_start ?? 0, audio_mode: cur.audio_mode || 'broll_muted' }
            : { image_path: res.path }),
        }
        updateSpecField({ beats })
        toast.success(`Loaded ${res.filename} into beat`)
      } else if (beatUploadTarget.mode === 'slot') {
        const slot = beatUploadTarget.slot
        const nextKind = res.kind === 'video' ? 'video' : 'image'
        const newBeat = {
          id: `${nextKind[0]}${Date.now().toString(36).slice(-4)}`,
          start: Number(slot.start || 0),
          end: Number(slot.end || Number(slot.start || 0) + 4.2),
          kind: nextKind,
          asset_id: res.id,
          fit: 'contain',
          source_label: res.filename || file.name,
          preview_url: res.preview_url || '',
          trigger_phrase: slot.trigger_phrase || '',
          trigger_matched: !!slot.trigger_matched,
          purpose: slot.title || slot.asset_hint || '',
          ...(nextKind === 'video'
            ? { video_path: res.path, video_start: 0, audio_mode: 'broll_muted' }
            : { image_path: res.path }),
        }
        const nextBeats = insertBeatNonOverlapping(beats, newBeat)
        const nextSlots = (liveSpec.suggested_slots || []).filter((s) => s.id !== slot.id)
        updateSpecField({ beats: nextBeats, suggested_slots: nextSlots })
        toast.success(`Inserted ${res.filename} at ${slot.start}s–${slot.end}s`)
      }
    } catch (err) {
      toast.error(err?.message || 'Asset upload failed')
    } finally {
      setUploadingBeatAsset(false)
      setBeatUploadTarget(null)
    }
  }

  const convertSlotToMotionBeat = (slot) => {
    if (!selectedJob || !slot) return
    const beats = [...(selectedJob.spec?.beats || [])]
    const graphic = slotToGraphic(slot, selectedJob.ticker || '')
    const newBeat = {
      id: `b${Date.now().toString(36).slice(-4)}`,
      start: Number(slot.start || 0),
      end: Number(slot.end || Number(slot.start || 0) + 4.2),
      kind: 'motion',
      template: graphic.template,
      trigger_phrase: slot.trigger_phrase || '',
      trigger_matched: !!slot.trigger_matched,
      purpose: slot.why || slot.title || '',
      props: graphic.props,
      user_edited: true,
    }
    const nextBeats = insertBeatNonOverlapping(beats, newBeat)
    const nextSlots = (selectedJob.spec?.suggested_slots || []).filter((s) => s.id !== slot.id)
    updateSpecField({ beats: nextBeats, suggested_slots: nextSlots })
    toast.success(`Added a graphic at ${slot.start}s–${slot.end}s`)
  }

  const addLeftOutBeat = (item) => {
    const spec = selectedJob?.spec || {}
    const beat = { ...item.beat, id: `b${Date.now().toString(36).slice(-4)}`, user_edited: true }
    updateSpecField({
      beats: insertBeatNonOverlapping(spec.beats || [], beat),
      left_out_beats: (spec.left_out_beats || []).filter((x) => x.id !== item.id),
    })
    toast.success(`Added at ${beat.start}s`)
  }

  const dismissSuggestedSlot = (slotId) => {
    if (!selectedJob) return
    const nextSlots = (selectedJob.spec?.suggested_slots || []).filter((s) => s.id !== slotId)
    updateSpecField({ suggested_slots: nextSlots })
  }

  const addBeat = (kind = 'motion') => {
    if (!selectedJob) return
    const beats = [...(selectedJob.spec?.beats || [])]
    const lastEnd = beats.length ? Number(beats[beats.length - 1].end || 0) : 2.0
    const start = Math.round(lastEnd * 10) / 10
    const end = Math.round((start + 5.0) * 10) / 10
    const nextBeat =
      kind === 'video'
        ? {
            id: `v${Date.now().toString(36).slice(-4)}`,
            start,
            end,
            kind: 'video',
            video_path: '',
            video_start: 0,
            fit: 'contain',
            audio_mode: 'broll_muted',
            source_label: 'CLIP',
          }
        : kind === 'image'
          ? {
              id: `i${Date.now().toString(36).slice(-4)}`,
              start,
              end,
              kind: 'image',
              image_path: '',
              fit: 'contain',
              source_label: 'IMAGE',
            }
          : {
              id: `b${Date.now().toString(36).slice(-4)}`,
              start,
              end,
              kind: 'motion',
              template: 'short_stat_punch',
              props: {
                kicker: selectedJob.ticker || 'KEY METRIC',
                sentiment: 'bull',
              },
            }
    updateSpecField({ beats: [...beats, nextBeat] })
    setRecentBeatId(nextBeat.id)
  }

  const updateBeat = (idx, patch, typed = false) => {
    if (!selectedJob) return
    const beats = [...(selectedJob.spec?.beats || [])]
    beats[idx] = { ...beats[idx], ...patch, user_edited: true } // the director keeps these when it runs again
    // Words he types himself count as confirmed; nothing else does.
    updateSpecField({ beats }, typed ? { typed_ids: [beatKey(beats[idx], idx)] } : {}, 450)
  }
  const beatKey = (beat, idx) => String(beat.id || `b${idx + 1}`)

  // Everything a held graphic needs to be confirmed, edited or removed in place.
  const factNote = (itemId, props, onEdit, onRemove) => (
    <FactNote
      key={`${selectedJob.id}:${itemId}`}
      fact={factCheck.items[itemId]}
      props={props}
      jobId={selectedJob.id}
      itemId={itemId}
      showing={showsUnchecked(selectedJob, dirtyMap[selectedJob.id])}
      beforeApprove={() => saves.flush(selectedJob.id)}
      onApproved={(job) => {
        setFactChecks((m) => ({ ...m, [job.id]: job.fact_check }))
        if (job.output_mp4_path) setDirtyMap((d) => ({ ...d, [job.id]: true }))
      }}
      onEdit={onEdit}
      onRemove={onRemove}
    />
  )

  const answerName = async (word, right) => {
    const id = selectedJob?.id
    if (!id) return
    try {
      await saves.flush(id)
      const res = await api('POST', `/api/shorts/jobs/${id}/name`, { word, right })
      if (res?.error) throw new Error(res.error)
      setJobs((prev) => prev.map((j) => (j.id === id ? res.job : j)))
      setNamesOf((m) => ({ ...m, [id]: res.names }))
      if (word !== right && res.job.output_mp4_path) setDirtyMap((d) => ({ ...d, [id]: true }))
      toast.success(word === right ? `Kept “${word}”` : `Changed to “${right}” everywhere in this Short`)
    } catch (err) {
      toast.error(err?.message || "That couldn't be saved. Try again.")
    }
  }

  const removeBeat = (idx) => {
    if (!selectedJob) return
    const beats = (selectedJob.spec?.beats || []).filter((_, i) => i !== idx)
    updateSpecField({ beats })
  }

  const listCounts = { rejected: 0, decide: 0, approved: 0, posted: Object.values(olderPosted).reduce((a, b) => a + b, 0) }
  for (const j of jobs) listCounts[listOf(j)] += 1

  // Distinct show names (ordered by most recent clip first) + date-range & sort logic
  const showNames = Array.from(new Set(sources.clips.map((c) => c.show_title).filter(Boolean)))
  const nowSec = Math.floor(Date.now() / 1000)
  const rangeDaysMap = { '7d': 7, '30d': 30, '90d': 90, '180d': 180 }
  const minTs = rangeDaysMap[libDateRange] ? nowSec - rangeDaysMap[libDateRange] * 86400 : 0

  const sortSources = (arr) => {
    const copy = [...arr]
    copy.sort((a, b) => {
      if (libSort === 'oldest') {
        const diff = (a.recorded_ts || 0) - (b.recorded_ts || 0)
        return diff !== 0 ? diff : (a.start_seconds || 0) - (b.start_seconds || 0)
      }
      if (libSort === 'longest') {
        return (b.duration_sec || 0) - (a.duration_sec || 0) || (b.recorded_ts || 0) - (a.recorded_ts || 0)
      }
      if (libSort === 'shorts') {
        return (b.shorts_count || 0) - (a.shorts_count || 0) || (b.recorded_ts || 0) - (a.recorded_ts || 0)
      }
      // Default: Most Recent first (tie-break by clip order within same show)
      const diff = (b.recorded_ts || 0) - (a.recorded_ts || 0)
      return diff !== 0 ? diff : (a.start_seconds || 0) - (b.start_seconds || 0)
    })
    return copy
  }

  const filteredClips = sortSources(
    sources.clips.filter((c) => {
      if (libShowFilter !== 'all' && c.show_title !== libShowFilter) return false
      if (minTs > 0 && (c.recorded_ts || 0) < minTs) return false
      if (!libSearch.trim()) return true
      const q = libSearch.toLowerCase()
      return (
        (c.note || '').toLowerCase().includes(q) ||
        (c.show_title || '').toLowerCase().includes(q) ||
        (c.recorded_date || '').includes(q)
      )
    })
  )
  const filteredRoughcuts = sortSources(
    sources.roughcuts.filter((r) => {
      if (minTs > 0 && (r.recorded_ts || 0) < minTs) return false
      if (!libSearch.trim()) return true
      const q = libSearch.toLowerCase()
      return (
        (r.title || '').toLowerCase().includes(q) ||
        (r.ticker || '').toLowerCase().includes(q) ||
        (r.recorded_date || '').includes(q)
      )
    })
  )

  const filteredAllSources = sortSources([
    ...filteredClips.map((c) => ({ ...c, _libKind: 'clip' })),
    ...(libShowFilter === 'all' ? filteredRoughcuts.map((r) => ({ ...r, _libKind: 'roughcut' })) : []),
  ])

  const renderClipCard = (c, showTypeBadge = false) => {
    const busyMsg = busyMap[`clip:${c.id}`]
    const isPreviewOpen = previewClipId === c.id
    return (
      <div key={`clip-${c.id}`} className="surface-card rounded-[11px] p-4 transition-colors">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              {showTypeBadge && (
                <span className="rounded-[5px] bg-indigo-500/15 px-1.5 py-0.5 text-[12px] font-semibold  text-indigo-400">
                  Livestream
                </span>
              )}
              {fmtShortDate(c.recorded_date, c.recorded_ts) && (
                <span className="inline-flex items-center gap-1 font-mono-ui text-[12px] text-[var(--ink-secondary)]">
                  <Calendar className="h-3 w-3 opacity-65" />
                  {fmtShortDate(c.recorded_date, c.recorded_ts)}
                </span>
              )}
              <span className="rounded-[5px] bg-blue-500/15 px-1.5 py-0.5 text-[12px] font-medium text-blue-400">
                {c.show_title}
              </span>
              <span className="font-mono-ui text-[12px] text-[var(--ink-muted)]">
                {fmtDur(c.duration_sec)}
              </span>
              {c.has_transcript && (
                <span className="rounded-[5px] bg-emerald-500/15 px-1.5 py-0.5 text-[12px] text-emerald-400">
                  Transcript
                </span>
              )}
              {c.shorts_count > 0 && (
                <span className="rounded-[5px] bg-amber-500/15 px-1.5 py-0.5 text-[12px] font-medium text-amber-400">
                  {c.shorts_count} Short{c.shorts_count > 1 ? 's' : ''} Created
                </span>
              )}
              {!c.file_exists && (
                <span className="rounded-[5px] bg-red-500/15 px-1.5 py-0.5 text-[12px] text-red-400">
                  File missing on disk
                </span>
              )}
            </div>
            <h3 className="mt-1 text-[14px] font-medium text-[var(--ink)] truncate">{c.note}</h3>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {c.file_exists && (
              <button
                type="button"
                onClick={() => setPreviewClipId(isPreviewOpen ? null : c.id)}
                className="flex items-center gap-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 py-1.5 text-[13px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
              >
                <Play className="h-3.5 w-3.5" />
                <span>{isPreviewOpen ? 'Hide' : 'Preview'}</span>
              </button>
            )}
            <button
              type="button"
              disabled={!c.file_exists || !!busyMap[`q:${c.id}:dual_host_stack`]}
              onClick={() => quickClipAction(c, 'dual_host_stack')}
              title="Both people stacked, with no cuts"
              className="rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 py-1.5 text-[13px] text-[var(--ink-secondary)] hover:text-[var(--ink)] disabled:opacity-40 cursor-pointer"
            >
              Two people, stacked
            </button>
            <button
              type="button"
              disabled={!c.file_exists || !!busyMap[`q:${c.id}:clean_voice`]}
              onClick={() => quickClipAction(c, 'clean_voice')}
              title="Clean up the sound of your livestream mic"
              className="rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 py-1.5 text-[13px] text-[var(--ink)] hover:bg-[var(--surface-hover)] disabled:opacity-40 cursor-pointer"
            >
              Clean up voice
            </button>
            <button
              type="button"
              disabled={!c.file_exists || !!busyMsg}
              onClick={() => convertClipToShorts(c.id, c.note, 2)}
              className="flex items-center gap-1.5 rounded-[7px] bg-[var(--cta-bg)] px-3 py-1.5 text-[13px] font-medium text-[var(--cta-ink)] hover:bg-[var(--cta-hover)] disabled:opacity-45 cursor-pointer"
            >
              {busyMsg ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
              <span>{busyMsg || 'Make Shorts →'}</span>
            </button>
          </div>
        </div>

        {isPreviewOpen && (
          <div className="mt-3 overflow-hidden rounded-[9px] border border-[var(--border)] bg-black">
            <video
              src={`/api/clips/${c.id}/video`}
              controls
              className="mx-auto max-h-[300px] w-full object-contain"
            />
          </div>
        )}
      </div>
    )
  }

  const renderRoughcutCard = (r, showTypeBadge = false) => {
    const busyMsg = busyMap[`rc:${r.id}`]
    return (
      <div key={`rc-${r.id}`} className="surface-card flex flex-wrap items-center justify-between gap-3 rounded-[11px] p-4">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            {showTypeBadge && (
              <span className="rounded-[5px] bg-purple-500/15 px-1.5 py-0.5 text-[12px] font-semibold  text-purple-400">
                Studio Video
              </span>
            )}
            {fmtShortDate(r.recorded_date, r.recorded_ts) && (
              <span className="inline-flex items-center gap-1 font-mono-ui text-[12px] text-[var(--ink-secondary)]">
                <Calendar className="h-3 w-3 opacity-65" />
                {fmtShortDate(r.recorded_date, r.recorded_ts)}
              </span>
            )}
            {r.ticker && (
              <span className="font-mono-ui rounded-[5px] bg-amber-500/15 px-1.5 py-0.5 text-[12px] font-semibold text-amber-400">
                ${r.ticker}
              </span>
            )}
            <span className="font-mono-ui text-[12px] text-[var(--ink-muted)]">
              {fmtDur(r.duration_sec)}
            </span>
            {r.shorts_count > 0 && (
              <span className="rounded-[5px] bg-emerald-500/15 px-1.5 py-0.5 text-[12px] text-emerald-400">
                {r.shorts_count} Short{r.shorts_count > 1 ? 's' : ''} Mined
              </span>
            )}
          </div>
          <h3 className="mt-1 text-[14px] font-medium truncate">{r.title}</h3>
          <p className="text-[13px] text-[var(--ink-muted)] truncate">{r.video_filename}</p>
        </div>
        <button
          type="button"
          disabled={!r.file_exists || !!busyMsg}
          onClick={() => mineFromRoughcut(r)}
          className="flex items-center gap-1.5 rounded-[7px] bg-[var(--cta-bg)] px-3.5 py-2 text-[13px] font-medium text-[var(--cta-ink)] hover:bg-[var(--cta-hover)] disabled:opacity-45 cursor-pointer"
        >
          {busyMsg ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Wand2 className="h-3.5 w-3.5" />}
          <span>{busyMsg || 'Find Shorts →'}</span>
        </button>
      </div>
    )
  }

  async function runVisualQaCheck() {
    if (!selectedJob) return
    setRunningVisualQa(true)
    try {
      const res = await api('POST', `/api/shorts/jobs/${selectedJob.id}/visual-qa`, { use_vision: true })
      if (!res?.ok) throw new Error(res?.error || 'Visual QA check failed')
      if (res.job) {
        setJobs((prev) => prev.map((j) => (j.id === res.job.id ? res.job : j)))
      }
      setVisualQaNonce((n) => n + 1)
      setShowVisualQaModal(true)
      const vqa = res.visual_qa || {}
      if (vqa.status === 'pass') toast.success(`Visual QA passed (${vqa.score}/100)`)
      else toast.warning(`Visual QA flagged ${(vqa.issues || []).length} issue(s) (${vqa.score}/100)`)
    } catch (e) {
      toast.error(e.message || 'Visual QA failed')
    } finally {
      setRunningVisualQa(false)
    }
  }

  async function analyzeReferenceShort() {
    const url = refUrlInput.trim()
    const video_path = refPathInput.trim()
    if (!url && !video_path) {
      toast.error('Paste a YouTube Shorts / IG Reel / TikTok URL or a local MP4 path first')
      return
    }
    setAnalyzingRef(true)
    try {
      const res = await api('POST', '/api/shorts/references/analyze', {
        url,
        video_path,
        title: refTitleInput.trim(),
        use_llm: true,
        transcribe: true,
      })
      if (!res?.ok) throw new Error(res?.error || 'Reference analysis failed')
      if (Array.isArray(res.references)) setReferences(res.references)
      setRefUrlInput('')
      setRefPathInput('')
      setRefTitleInput('')
      toast.success(`Analyzed reference blueprint: ${res.reference?.title || 'Saved'}`)
    } catch (e) {
      toast.error(e.message || 'Reference analysis failed')
    } finally {
      setAnalyzingRef(false)
    }
  }

  async function toggleReferenceActive(refItem) {
    try {
      const nextActive = !refItem.active
      const res = await api('POST', `/api/shorts/references/${refItem.id}/activate`, { active: nextActive })
      if (!res?.ok) throw new Error(res?.error || 'Could not update reference blueprint')
      if (Array.isArray(res.references)) setReferences(res.references)
      toast.success(nextActive ? `Shorts Director now models pacing after "${refItem.title}"` : 'Cleared active reference blueprint')
    } catch (e) {
      toast.error(e.message || 'Failed to update reference blueprint')
    }
  }

  async function deleteReferenceItem(refItem) {
    try {
      const res = await api('DELETE', `/api/shorts/references/${refItem.id}`)
      if (!res?.ok) throw new Error(res?.error || 'Could not delete reference')
      if (Array.isArray(res.references)) setReferences(res.references)
      toast.success('Removed reference blueprint')
    } catch (e) {
      toast.error(e.message || 'Delete failed')
    }
  }

  const activeReference = references.find((r) => r.active) || null

  // ---------- RENDER ----------
  return (
    <div className="flex h-full w-full flex-col overflow-hidden bg-[var(--bg)] text-[var(--ink)]">
      {/* Top Header Bar */}
      <header className="flex shrink-0 items-center justify-between gap-4 border-b border-[var(--border)] bg-[var(--surface)] px-5 py-3">
        <div className="flex items-center gap-3 min-w-0">
          <h1 className="text-[16px] font-semibold tracking-[-0.015em]">Shorts</h1>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {/* Segmented Switch: Create Short vs Shorts Studio vs Source videos */}
          <div className="flex rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] p-0.5 text-[13px]">
            <button
              type="button"
              onClick={() => onSubViewChange && onSubViewChange('create')}
              className={cn(
                'flex items-center gap-1.5 rounded-[7px] px-2.5 py-1 cursor-pointer transition-colors',
                subView === 'create'
                  ? 'bg-[var(--surface-active)] text-[var(--ink)] font-medium shadow-2xs'
                  : 'text-[var(--ink-secondary)] hover:text-[var(--ink)]'
              )}
            >
              <Upload className="h-3.5 w-3.5" />
              <span>Make a Short</span>
            </button>
            <button
              type="button"
              onClick={() => onSubViewChange && onSubViewChange('ideas')}
              className={cn(
                'flex items-center gap-1.5 rounded-[7px] px-2.5 py-1 cursor-pointer transition-colors',
                subView === 'ideas'
                  ? 'bg-[var(--surface-active)] text-[var(--ink)] font-medium shadow-2xs'
                  : 'text-[var(--ink-secondary)] hover:text-[var(--ink)]'
              )}
            >
              <Lightbulb className="h-3.5 w-3.5" />
              <span>Ideas</span>
              <span className="font-mono-ui text-[12px] opacity-70">{ideasCount}</span>
            </button>
            <button
              type="button"
              onClick={() => onSubViewChange && onSubViewChange('studio')}
              className={cn(
                'flex items-center gap-1.5 rounded-[7px] px-2.5 py-1 cursor-pointer transition-colors',
                subView === 'studio'
                  ? 'bg-[var(--surface-active)] text-[var(--ink)] font-medium shadow-2xs'
                  : 'text-[var(--ink-secondary)] hover:text-[var(--ink)]'
              )}
            >
              <Smartphone className="h-3.5 w-3.5" />
              <span>Review</span>
              {!loading && <span className="font-mono-ui text-[12px] opacity-70">{listCounts.decide}</span>}
            </button>
            <button
              type="button"
              onClick={() => onSubViewChange && onSubViewChange('library')}
              className={cn(
                'flex items-center gap-1.5 rounded-[7px] px-2.5 py-1 cursor-pointer transition-colors',
                subView === 'library'
                  ? 'bg-[var(--surface-active)] text-[var(--ink)] font-medium shadow-2xs'
                  : 'text-[var(--ink-secondary)] hover:text-[var(--ink)]'
              )}
            >
              <Library className="h-3.5 w-3.5" />
              <span>Source videos</span>
              {!loading && <span className="font-mono-ui text-[12px] opacity-70">{sources.clips.length + sources.roughcuts.length}</span>}
            </button>
          </div>

          <button
            type="button"
            onClick={() => setShowRefModal(true)}
            title="Shorts you like, used as a guide for pace and look"
            className={cn(
              'flex items-center gap-1.5 h-8 rounded-[7px] border px-2.5 text-[13px] cursor-pointer transition-colors',
              activeReference
                ? 'border-[var(--ink-secondary)] bg-[var(--surface-active)] text-[var(--ink)] font-medium'
                : 'border-[var(--border-strong)] bg-[var(--surface-subtle)] text-[var(--ink-secondary)] hover:text-[var(--ink)]'
            )}
          >
            <Star className={cn('h-3.5 w-3.5', activeReference && 'fill-amber-400 text-amber-400')} />
            <span>{activeReference ? `Style: ${activeReference.title.slice(0, 18)}` : 'Style examples'}</span>
            {references.length > 0 && (
              <span className="font-mono-ui text-[12px] opacity-75">{references.length}</span>
            )}
          </button>

          <button
            type="button"
            onClick={() => loadAll()}
            title="Refresh"
            className="flex h-8 w-8 items-center justify-center rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
          >
            <RefreshCw className={cn('h-3.5 w-3.5', loading && 'animate-spin')} />
          </button>
        </div>
      </header>

      {/* ==================== VIEW 0: OPUSCLIP-STYLE CREATE SHORT WORKBENCH ==================== */}
      {subView === 'create' ? (
        <CreateShortWorkbench
          projects={sources.projects || []}
          pollMineTask={pollMineTask}
          onCreated={async (jobId, isIdea) => {
            await loadAll(true)
            if (jobId && !isIdea) setSelectedId(jobId)
            if (onSubViewChange) onSubViewChange(isIdea ? 'ideas' : 'studio')
          }}
        />
      ) : subView === 'ideas' ? (
        <ShortIdeas
          published={published}
          refresh={ideasNonce}
          onCount={onIdeasCountChange}
          onYes={followMake}
          onOpenLibrary={() => onSubViewChange('library')}
        />
      ) : subView === 'library' ? (
        <div className="flex flex-1 min-h-0 flex-col overflow-hidden">
          {/* Sub-tab bar + Search */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface-subtle)] px-5 py-2.5">
            <div className="flex flex-wrap items-center gap-1.5">
              {[
                { id: 'all', label: 'All', count: sources.clips.length + sources.roughcuts.length, icon: Layers },
                { id: 'clips', label: 'Livestream clips', count: sources.clips.length, icon: Film },
                { id: 'roughcuts', label: 'Your videos', count: sources.roughcuts.length, icon: Scissors },
                { id: 'companion', label: 'A recording', count: null, icon: Upload },
              ].map((t) => {
                const Icon = t.icon
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setLibTab(t.id)}
                    className={cn(
                      'flex items-center gap-1.5 rounded-[7px] px-3 py-1.5 text-[13px] cursor-pointer transition-colors border',
                      libTab === t.id
                        ? 'bg-[var(--surface-active)] border-[var(--border-strong)] text-[var(--ink)] font-medium'
                        : 'border-transparent text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:bg-[var(--surface-hover)]'
                    )}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    <span>{t.label}</span>
                    {t.count !== null && (
                      <span className="font-mono-ui text-[12px] text-[var(--ink-muted)]">{t.count}</span>
                    )}
                  </button>
                )
              })}
            </div>

            {libTab !== 'companion' && (
              <div className="flex flex-wrap items-center gap-2">
                {libTab === 'clips' && showNames.length > 1 && (
                  <select
                    value={libShowFilter}
                    onChange={(e) => setLibShowFilter(e.target.value)}
                    className="h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 text-[13px] text-[var(--ink)] cursor-pointer"
                  >
                    <option value="all">All Shows ({sources.clips.length})</option>
                    {showNames.map((sn) => (
                      <option key={sn} value={sn}>{sn}</option>
                    ))}
                  </select>
                )}

                <div className="relative flex items-center">
                  <Calendar className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-[var(--ink-muted)]" />
                  <select
                    value={libDateRange}
                    onChange={(e) => setLibDateRange(e.target.value)}
                    title="Filter by recording date"
                    className="h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] pl-7 pr-2.5 text-[13px] text-[var(--ink)] cursor-pointer"
                  >
                    <option value="all">All Dates</option>
                    <option value="7d">Last 7 Days</option>
                    <option value="30d">Last 30 Days</option>
                    <option value="90d">Last 90 Days</option>
                    <option value="180d">Last 6 Months</option>
                  </select>
                </div>

                <div className="relative flex items-center">
                  <ArrowUpDown className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-[var(--ink-muted)]" />
                  <select
                    value={libSort}
                    onChange={(e) => setLibSort(e.target.value)}
                    title="Sort clips"
                    className="h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] pl-7 pr-2.5 text-[13px] text-[var(--ink)] cursor-pointer"
                  >
                    <option value="newest">Most Recent</option>
                    <option value="oldest">Oldest First</option>
                    <option value="longest">Longest First</option>
                    <option value="shorts">Most Shorts</option>
                  </select>
                </div>

                <div className="relative">
                  <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[var(--ink-muted)]" />
                  <input
                    value={libSearch}
                    onChange={(e) => setLibSearch(e.target.value)}
                    placeholder="Filter clips, tickers, or YYYY-MM…"
                    className="h-8 w-48 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] pl-8 pr-2.5 text-[13px] text-[var(--ink)] placeholder:text-[var(--ink-muted)]"
                  />
                </div>
              </div>
            )}
          </div>

          <div className="flex-1 overflow-y-auto p-5">
            {/* Sub-tab 0: All Sources Intermingled Chronologically (Default) */}
            {libTab === 'all' && (
              <div className="mx-auto max-w-5xl space-y-3">
                {filteredAllSources.length === 0 ? (
                  <div className="surface-card rounded-[12px] p-10 text-center">
                    <Library className="mx-auto h-8 w-8 text-[var(--ink-muted)] mb-2" />
                    <div className="text-[14px] font-medium">No matching clips or studio videos</div>
                    <p className="mt-1 text-[13px] text-[var(--ink-secondary)]">
                      Try widening the Date filter or clearing your search query.
                    </p>
                  </div>
                ) : (
                  filteredAllSources.map((item) =>
                    item._libKind === 'roughcut' ? renderRoughcutCard(item, true) : renderClipCard(item, true)
                  )
                )}
              </div>
            )}

            {/* Sub-tab 1: Livestream Source videos */}
            {libTab === 'clips' && (
              <div className="mx-auto max-w-5xl space-y-3">
                {filteredClips.length === 0 ? (
                  <div className="surface-card rounded-[12px] p-10 text-center">
                    <Film className="mx-auto h-8 w-8 text-[var(--ink-muted)] mb-2" />
                    <div className="text-[14px] font-medium">No exported Livestream Clips found yet</div>
                    <p className="mt-1 text-[13px] text-[var(--ink-secondary)]">
                      Clip segments in <strong>Livestreams → Clips</strong> and they will automatically appear in this library ready to convert into Shorts.
                    </p>
                  </div>
                ) : (
                  filteredClips.map((c) => renderClipCard(c, false))
                )}
              </div>
            )}

            {/* Sub-tab 2: Studio Long-Form Rough Cuts */}
            {libTab === 'roughcuts' && (
              <div className="mx-auto max-w-5xl space-y-3">
                {filteredRoughcuts.length === 0 ? (
                  <div className="surface-card rounded-[12px] p-10 text-center">
                    <Scissors className="mx-auto h-8 w-8 text-[var(--ink-muted)] mb-2" />
                    <div className="text-[14px] font-medium">No analyzed Rough Cuts found yet</div>
                    <p className="mt-1 text-[13px] text-[var(--ink-secondary)]">
                      Analyze any studio video in <strong>Rough Cut</strong> and AI will dynamically mine every complete-arc Short (50s–2m45s) with zero re-transcription.
                    </p>
                  </div>
                ) : (
                  filteredRoughcuts.map((r) => renderRoughcutCard(r, false))
                )}
              </div>
            )}

            {/* Sub-tab 3: Mine Raw Video / Livestream or Import Companion Short */}
            {libTab === 'companion' && (
              <div className="mx-auto max-w-2xl surface-card rounded-[12px] p-6 space-y-4">
                <div>
                  <h2 className="text-[16px] font-semibold">Find Shorts in a recording, or bring in one you edited</h2>
                  <p className="mt-1 text-[13px] text-[var(--ink-secondary)]">
                    Drop any raw recording — including <strong>2–4 hour livestreams</strong> (<code>.mp4</code>, <code>.mov</code>, <code>.mkv</code>) — and AI transcribes once on M4 GPU, scans the full timeline in parallel chapters, and extracts standalone <strong>50s–2m45s (&lt;3 min)</strong> Shorts automatically.
                  </p>
                </div>

                <div className="space-y-3">
                  <div>
                    <label className="block text-[13px] font-medium text-[var(--ink-secondary)] mb-1">
                      Recording (.mp4, .mov or .mkv)
                    </label>
                    <div className="flex items-center gap-2">
                      <input
                        value={compPath}
                        onChange={(e) => setCompPath(e.target.value)}
                        placeholder="/Users/Tevis_1/Movies/power_hour_2hr_livestream.mp4"
                        className="h-9 flex-1 rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-3 text-[13px]"
                      />
                      <button
                        type="button"
                        onClick={pickRawVideoFile}
                        className="flex h-9 shrink-0 items-center gap-1.5 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-3 text-[13px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] cursor-pointer"
                      >
                        <FolderOpen className="h-3.5 w-3.5" />
                        <span>Browse…</span>
                      </button>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-[13px] font-medium text-[var(--ink-secondary)] mb-1">
                        Video it belongs to (optional)
                      </label>
                      <select
                        value={compProjectId}
                        onChange={(e) => {
                          const pid = e.target.value
                          setCompProjectId(pid)
                          const p = sources.projects.find((x) => x.id === pid)
                          if (p) {
                            if (p.ticker) setCompTicker(p.ticker)
                            if (!compTitle) setCompTitle(`${p.ticker ? p.ticker + ' ' : ''}Companion Short`)
                          }
                        }}
                        className="h-9 w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-3 text-[13px]"
                      >
                        <option value="">None</option>
                        {sources.projects.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.ticker ? `[${p.ticker}] ` : ''}{p.title}{p.has_companion_short ? ' ✓ Script' : ''}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-[13px] font-medium text-[var(--ink-secondary)] mb-1">
                        Ticker
                      </label>
                      <input
                        value={compTicker}
                        onChange={(e) => setCompTicker(e.target.value.toUpperCase())}
                        placeholder="SOFI"
                        className="h-9 w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-3 text-[13px] font-mono-ui"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="block text-[13px] font-medium text-[var(--ink-secondary)] mb-1">
                      Title
                    </label>
                    <input
                      value={compTitle}
                      onChange={(e) => setCompTitle(e.target.value)}
                      placeholder="SoFi Q3 Fee Revenue Surge"
                      className="h-9 w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-3 text-[13px]"
                    />
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-[13px] font-medium text-[var(--ink-secondary)] mb-1">
                        Layout
                      </label>
                      <select
                        value={compLayout}
                        onChange={(e) => setCompLayout(e.target.value)}
                        className="h-9 w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-3 text-[13px]"
                      >
                        {LAYOUT_OPTIONS.map((l) => (
                          <option key={l.id} value={l.id}>{l.name}</option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-[13px] font-medium text-[var(--ink-secondary)] mb-1">
                        Background removal
                      </label>
                      <select
                        value={compMatting}
                        onChange={(e) => setCompMatting(e.target.value)}
                        className="h-9 w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-3 text-[13px]"
                      >
                        <option value="rvm">AI (no green screen)</option>
                        <option value="chromakey">Real green screen</option>
                      </select>
                    </div>
                  </div>
                </div>

                <div className="pt-2 flex flex-wrap justify-end gap-2">
                  <button
                    type="button"
                    disabled={!!busyMap.import_edited}
                    onClick={openImportEditedModal}
                    title="Bring in a clip you already edited, up to 3 minutes, to add captions and graphics"
                    className="flex items-center gap-1.5 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-3.5 py-2 text-[13px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] disabled:opacity-45 cursor-pointer"
                  >
                    {busyMap.import_edited ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                    <span>{busyMap.import_edited || 'Bring in an edited Short'}</span>
                  </button>
                  <button
                    type="button"
                    disabled={!!busyMap.edited_vid}
                    onClick={mineFromEditedVideo}
                    title="Transcribe on M4 GPU & scan full recording (supports 2–4 hr raw livestreams) to dynamically extract standalone 50s–2m45s (<3 min) Shorts"
                    className="flex items-center gap-1.5 rounded-[7px] bg-[var(--cta-bg)] px-4 py-2 text-[13px] font-medium text-[var(--cta-ink)] hover:bg-[var(--cta-hover)] disabled:opacity-45 cursor-pointer"
                  >
                    {busyMap.edited_vid ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}
                    <span>{busyMap.edited_vid || 'Find Shorts in this recording'}</span>
                  </button>
                  <button
                    type="button"
                    disabled={!!busyMap.companion}
                    onClick={createCompanionJob}
                    className="flex items-center gap-1.5 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-3.5 py-2 text-[13px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] disabled:opacity-45 cursor-pointer"
                  >
                    {busyMap.companion ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
                    <span>Import 50s Companion Short</span>
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      ) : showCleanup && !adjusting ? (
        <ShortsCleanup cleanup={cleanup} editedMap={dirtyMap} minutesEach={minutesEach} onBack={() => setShowCleanup(false)} />
      ) : !adjusting || !selectedJob ? (
        <ShortReview
          cleanup={cleanup}
          rejects={rejects}
          olderPosted={olderPosted}
          published={published}
          onCleanup={() => { void cleanup.load(); setShowCleanup(true) }}
          titleOf={(id) => jobs.find((j) => j.id === id)?.title || ''}
          jobs={reviewJobs}
          list={reviewing}
          counts={listCounts}
          onList={(list) => showList(list, sourceFilter)}
          source={sourceFilter}
          onSource={(source) => showList(reviewing, source)}
          job={selectedJob}
          onSelect={setSelectedId}
          held={factCheck.held}
          names={namesOf[selectedId]}
          unconfirmed={unconfirmed}
          editedMap={dirtyMap}
          layouts={LAYOUT_OPTIONS}
          loading={loading}
          trimming={adjustingBounds}
          directing={selectedJob ? busyMap[`dir:${selectedJob.id}`] || '' : ''}
          directorError={directorError && directorError.jobId === selectedId ? directorError.text : ''}
          slowAi={directorV2}
          exporting={exportingXml ? exportXmlStatus || 'Exporting…' : downloadingMp4 ? 'Saving a copy…' : ''}
          checking={runningVisualQa}
          version={[selectedJob?.render_meta?.elapsed_sec, selectedJob?.render_meta?.file_size_mb, audioCacheBust].join('-')}
          paused={showRefModal || showVisualQaModal || showImportEditedModal}
          onAdd={() => onSubViewChange?.('library')}
          act={{
            approve: approveSelected,
            reject: rejectSelected,
            sayWhy,
            bringBack,
            move: (stage, fields) => setJobLifecycle(selectedJob, stage, fields),
            skip: () => setSelectedId((cur) => nextId(reviewJobs, cur) || cur),
            make: startRender,
            name: answerName,
            keepVersion,
            trim: adjustClipBounds,
            layout: (id) => switchJobLayout(id),
            direct: runAiProducer,
            saveFirst: () => saves.flush(selectedJob.id),
            changeGraphic: (idx, patch) => updateBeat(idx, patch, true),
            // [{ index, patch }] in one save. Taking a graphic off puts him on camera for that time.
            changeGraphics: (changes, done) => {
              const before = selectedJob.spec?.beats || []
              const beats = [...before]
              for (const { index, patch } of changes) beats[index] = { ...beats[index], ...patch, user_edited: true }
              updateSpecField({ beats }, { typed_ids: changes.map(({ index }) => beatKey(beats[index], index)) })
              toast.success(done, { action: { label: 'Undo', onClick: () => updateSpecField({ beats: before }) } })
            },
            cutWords: () => { openAdjust('script'); void loadScriptEditor(12, 12, false) },
            captions: () => { openAdjust('script'); openCaptionEditor() },
            adjust: openAdjust,
            copy: copyText,
            write: writeTexts,
            xSave: saveXPost,
            xAgain: rewriteXPost,
            tick: tickPosted,
            reveal: revealOutput,
            download: downloadShortMp4,
            resolve: exportResolveXml,
            check: runVisualQaCheck,
            remove: deleteSelected,
          }}
        />
      ) : (
        /* ==================== ADJUST: every detailed control for one Short ==================== */
        <>
        <div className="flex shrink-0 items-center gap-3 border-b border-[var(--border)] bg-[var(--surface)] px-5 py-2">
          <Button onClick={() => setAdjusting(false)}><ArrowLeft className="h-4 w-4" />Done adjusting</Button>
          <span className="min-w-0 truncate text-[14px] font-medium">{selectedJob.title}</span>
        </div>
        <nav aria-label="Shorts workspace" className="flex shrink-0 gap-2 border-b border-[var(--border)] p-2 min-[1100px]:hidden">
          {['Preview', 'Edit'].map((pane) => (
            <button key={pane} type="button" aria-pressed={compactPane === pane}
              onClick={() => setCompactPane(pane)}
              className="flex-1 rounded-md py-1.5 text-xs cursor-pointer aria-pressed:bg-[var(--cta-bg)] aria-pressed:text-[var(--cta-ink)]">
              {pane}
            </button>
          ))}
        </nav>
        <div className="grid flex-1 min-h-0 grid-cols-1 min-[1100px]:grid-cols-[316px_minmax(0,1fr)] overflow-hidden">
          {/* CENTER STAGE: 9:16 Vertical Preview + Render Controls */}
          <section className={cn("flex min-h-0 flex-col items-center justify-between border-r border-[var(--border)] bg-[var(--bg)] p-4 overflow-y-auto", compactPane !== 'Preview' && 'max-[1100px]:hidden')}>
            {!selectedJob ? (
              <div className="my-auto text-center text-[13px] text-[var(--ink-muted)] px-4">
                Select a Short from the queue or convert a Livestream Clip in <strong>Source videos</strong>.
              </div>
            ) : (
              <>
                {/* Preview Mode Pills — all clickable (Layout Sim lets you compare layouts & position captions before rendering!) */}
                <div className="flex w-full flex-wrap items-center justify-center gap-1 text-[12px] mb-2">
                  {[
                    { id: 'video', label: selectedJob.output_mp4_path && selectedJob.status === 'ready' ? 'Finished video' : 'Recording' },
                    ...(selectedJob.spec?.source_video ? [{ id: 'layout_sim', label: 'Try layouts' }] : []),
                    { id: 'cover916', label: 'Cover' },
                    { id: 'cover45', label: 'Instagram cover' },
                    { id: 'coverGuide', label: 'Cover guides' },
                  ].map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      disabled={!!busyMap.cover && m.id !== 'video' && m.id !== 'layout_sim'}
                      onClick={() => switchPreviewMode(m.id)}
                      className={cn(
                        'rounded-[7px] px-2 py-1 cursor-pointer transition-colors disabled:opacity-50',
                        previewMode === m.id
                          ? 'bg-[var(--surface-active)] text-[var(--ink)] font-medium border border-[var(--border-strong)]'
                          : 'text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:bg-[var(--surface-hover)]'
                      )}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>

                {/* Quick Layout Toggle Pills right above phone when previewing Layout Sim or Draft */}
                {(previewMode === 'layout_sim' || (previewMode === 'video' && !(selectedJob.output_mp4_path && selectedJob.status === 'ready'))) && (
                  <div className="mb-2 flex w-full flex-wrap items-center justify-center gap-1">
                    {[
                      { id: 'floating_card', label: 'With a card' },
                      { id: 'presenter_cutout', label: 'In front of graphics' },
                      { id: 'split_media_top', label: 'Split' },
                      { id: 'full_bleed_cutaway', label: 'Cutaways' },
                    ].map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => switchJobLayout(opt.id, { openSim: previewMode === 'layout_sim' })}
                        className={cn(
                          'rounded-full border px-2 py-0.5 text-[11px] font-medium cursor-pointer transition-colors',
                          selectedJob.layout === opt.id
                            ? 'border-[var(--ink-secondary)] bg-[var(--surface-active)] text-[var(--ink)] font-semibold'
                            : 'border-[var(--border-strong)] bg-[var(--surface-subtle)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                        )}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                )}

                {/* Phone Frame Preview — ALWAYS playable video (final 9:16 MP4 once ready, or live multi-layout simulation!) */}
                <div className="relative w-full max-w-[264px] shrink-0 aspect-[9/16] overflow-hidden rounded-[18px] border border-[var(--border-strong)] bg-[#050b2f] shadow-lg flex items-center justify-center">
                  {(previewMode === 'video' || previewMode === 'layout_sim') ? (
                    previewMode === 'video' && selectedJob.output_mp4_path && selectedJob.status === 'ready' ? (
                      <div className="relative h-full w-full">
                        <video
                          ref={finalVideoRef}
                          key={`final-${selectedJob.id}-${selectedJob.updated_at}-${audioCacheBust}`}
                          src={`/api/shorts/jobs/${selectedJob.id}/video?v=${encodeURIComponent(String(selectedJob.updated_at || ''))}-${audioCacheBust}`}
                          controls
                          playsInline
                          onPause={() => {
                            if (soloSfxActive && soloAudioRef.current) {
                              try { soloAudioRef.current.pause() } catch {}
                            }
                          }}
                          onPlay={() => {
                            if (soloSfxActive && soloAudioRef.current && finalVideoRef.current) {
                              try {
                                soloAudioRef.current.currentTime = finalVideoRef.current.currentTime
                                soloAudioRef.current.play().catch(() => {})
                              } catch {}
                            }
                          }}
                          onSeeked={() => {
                            if (soloSfxActive && soloAudioRef.current && finalVideoRef.current) {
                              try { soloAudioRef.current.currentTime = finalVideoRef.current.currentTime } catch {}
                            }
                          }}
                          className="h-full w-full object-cover"
                        />
                        {soloSfxActive && (
                          <div className="pointer-events-none absolute top-2.5 inset-x-2 flex justify-center z-20">
                            <span className="rounded-full bg-amber-500/95 px-2.5 py-0.5 font-mono-ui text-[11px] font-bold tracking-wider text-black shadow">
                              SOLO SFX TEST · VO &amp; MUSIC MUTED
                            </span>
                          </div>
                        )}
                        {captionYGuidePct !== null && (
                          <div
                            className="pointer-events-none absolute inset-x-0 flex items-center justify-center border-y border-dashed border-amber-400 bg-amber-400/15 py-2 transition-all"
                            style={{ top: `${captionYGuidePct}%`, transform: 'translateY(-50%)' }}
                          >
                            <span className="rounded bg-black/85 px-2.5 py-0.5 font-mono-ui text-[12px] font-bold tracking-wider text-amber-300 shadow">
                              CAPTIONS HERE · {captionYGuidePct}%
                            </span>
                          </div>
                        )}
                      </div>
                    ) : (() => {
                      const simLayout = selectedJob.layout || 'floating_card'
                      const simCapY = Number(selectedJob.spec?.caption_y || defaultCaptionYForLayout(simLayout))
                      const simCapPct = Math.max(20, Math.min(88, Math.round((simCapY / 1920) * 100)))
                      const sampleWords = (selectedJob.spec?.words || []).slice(0, 3).map((w) => w.word).join(' ') || 'LIVE CAPTIONS HERE'
                      return (
                        <div
                          className="relative h-full w-full overflow-hidden"
                          style={{
                            background: (simLayout === 'presenter_cutout' || simLayout === 'split_media_top')
                              ? 'radial-gradient(circle at 50% 24%, #101D5E 0%, #050B2F 64%, #03061C 100%)'
                              : '#050b2f',
                          }}
                        >
                          {/* Top Motion Graphic Stage for Virtual Green Screen & Split Top */}
                          {(simLayout === 'presenter_cutout' || simLayout === 'split_media_top') && (
                            <div
                              className="pointer-events-none absolute inset-x-2.5 flex flex-col justify-between rounded-[10px] border border-amber-400/45 bg-[#09123B]/92 p-2.5 shadow-lg z-10"
                              style={{ top: '6%', height: simLayout === 'split_media_top' ? '43%' : '44%' }}
                            >
                              <div className="flex items-center justify-between gap-1">
                                <span className="rounded bg-amber-400 px-1 py-0.5 font-mono-ui text-[11px] font-extrabold text-[#050b2f]">
                                  ${selectedJob.ticker || 'STAT'}
                                </span>
                                <span className="font-mono-ui text-[11px] uppercase text-amber-300/90">
                                  MOTION STAGE
                                </span>
                              </div>
                              <div className="my-auto text-center">
                                <div className="text-[12px] font-bold text-white leading-tight line-clamp-2">
                                  {selectedJob.spec?.banner?.headline || selectedJob.title}
                                </div>
                              </div>
                              <div className="flex items-end justify-center gap-1 h-7 px-2">
                                {[35, 55, 70, 100].map((h, i) => (
                                  <div
                                    key={i}
                                    className="flex-1 rounded-t"
                                    style={{ height: `${h}%`, background: i === 3 ? '#F3CC7E' : 'rgba(227,173,91,0.35)' }}
                                  />
                                ))}
                              </div>
                            </div>
                          )}

                          {/* Gold split seam */}
                          {simLayout === 'split_media_top' && (
                            <div
                              className="pointer-events-none absolute inset-x-0 z-10 h-[2px] bg-gradient-to-r from-amber-500/30 via-amber-300 to-amber-500/30"
                              style={{ top: '53%' }}
                            />
                          )}

                          {/* Live Source Video positioned to match the active layout */}
                          {selectedJob.spec?.source_video ? (
                            simLayout === 'presenter_cutout' ? (
                              <div
                                className="absolute bottom-0 left-1/2 -translate-x-1/2 overflow-hidden z-10"
                                style={{
                                  width: '78%',
                                  height: '44%',
                                  borderTopLeftRadius: '44% 34%',
                                  borderTopRightRadius: '44% 34%',
                                  boxShadow: '0 -8px 22px rgba(5,11,47,0.85)',
                                  borderTop: '1.5px solid rgba(243,204,126,0.35)',
                                }}
                              >
                                <video
                                  ref={previewVideoRef}
                                  key={`src-${selectedJob.id}-cutout`}
                                  src={`/api/shorts/jobs/${selectedJob.id}/source-video`}
                                  controls
                                  playsInline
                                  onLoadedMetadata={(e) => {
                                    const firstStart = Number(selectedJob.spec?.segments?.[0]?.start || 0)
                                    if (firstStart > 0 && Math.abs(e.currentTarget.currentTime - firstStart) > 1) {
                                      try { e.currentTarget.currentTime = firstStart } catch {}
                                    }
                                  }}
                                  style={{
                                    objectPosition: `${
                                      selectedJob.spec?.speaker_focus === 'left'
                                        ? '25%'
                                        : selectedJob.spec?.speaker_focus === 'right'
                                          ? '75%'
                                          : '50%'
                                    } 26%`,
                                  }}
                                  className="h-full w-full object-cover"
                                />
                              </div>
                            ) : simLayout === 'split_media_top' ? (
                              <div className="absolute inset-x-0 bottom-0 overflow-hidden" style={{ height: '47%' }}>
                                <video
                                  ref={previewVideoRef}
                                  key={`src-${selectedJob.id}-split`}
                                  src={`/api/shorts/jobs/${selectedJob.id}/source-video`}
                                  controls
                                  playsInline
                                  onLoadedMetadata={(e) => {
                                    const firstStart = Number(selectedJob.spec?.segments?.[0]?.start || 0)
                                    if (firstStart > 0 && Math.abs(e.currentTarget.currentTime - firstStart) > 1) {
                                      try { e.currentTarget.currentTime = firstStart } catch {}
                                    }
                                  }}
                                  style={{
                                    objectPosition: `${
                                      selectedJob.spec?.speaker_focus === 'left'
                                        ? '25%'
                                        : selectedJob.spec?.speaker_focus === 'right'
                                          ? '75%'
                                          : '50%'
                                    } 30%`,
                                  }}
                                  className="h-full w-full object-cover"
                                />
                              </div>
                            ) : (
                              <video
                                ref={previewVideoRef}
                                key={`src-${selectedJob.id}-full`}
                                src={`/api/shorts/jobs/${selectedJob.id}/source-video`}
                                controls
                                playsInline
                                onLoadedMetadata={(e) => {
                                  const firstStart = Number(selectedJob.spec?.segments?.[0]?.start || 0)
                                  if (firstStart > 0 && Math.abs(e.currentTarget.currentTime - firstStart) > 1) {
                                    try { e.currentTarget.currentTime = firstStart } catch {}
                                  }
                                }}
                                style={{
                                  objectPosition: `${
                                    selectedJob.spec?.speaker_focus === 'left'
                                      ? '25%'
                                      : selectedJob.spec?.speaker_focus === 'right'
                                        ? '75%'
                                        : '50%'
                                  } 50%`,
                                }}
                                className="h-full w-full object-cover"
                              />
                            )
                          ) : null}

                          {/* Top floating card banner preview for Floating Card / Cutaway */}
                          {(simLayout !== 'presenter_cutout' && simLayout !== 'split_media_top') && (
                            <div className="pointer-events-none absolute inset-x-0 top-0 p-2.5 bg-gradient-to-b from-black/70 via-black/25 to-transparent z-10">
                              <div className="rounded-[8px] border border-amber-400/40 bg-[#040924]/85 px-2.5 py-1.5 text-left backdrop-blur-xs">
                                <div className="flex items-center justify-between gap-1">
                                  <div className="flex items-center gap-1 min-w-0">
                                    {selectedJob.ticker && (
                                      <span className="rounded bg-amber-400 px-1 py-0.5 font-mono-ui text-[11px] font-bold text-[#050b2f]">
                                        ${selectedJob.ticker}
                                      </span>
                                    )}
                                    <span className="text-[11px] font-semibold text-slate-300 truncate">
                                      {selectedJob.spec?.banner?.kicker || 'FLOATING CARD'}
                                    </span>
                                  </div>
                                  <span className="rounded bg-white/10 px-1.5 py-0.5 text-[11px] font-medium text-amber-300 shrink-0">
                                    {selectedJob.status === 'rendering' ? `${Math.round(selectedJob.progress || 0)}%` : 'PREVIEW'}
                                  </span>
                                </div>
                                <div className="mt-0.5 text-[12px] font-bold text-white leading-tight line-clamp-2">
                                  {selectedJob.spec?.banner?.headline || selectedJob.title}
                                </div>
                              </div>
                            </div>
                          )}

                          {/* Live Caption Position Preview right at exact caption_y % */}
                          {selectedJob.spec?.caption_style !== 'off' && (
                            <div
                              className="pointer-events-none absolute inset-x-2 flex justify-center z-20 transition-all"
                              style={{ top: `${captionYGuidePct ?? simCapPct}%`, transform: 'translateY(-50%)' }}
                            >
                              <span
                                className="rounded px-2 py-0.5 text-[13px] font-black  text-amber-300 text-center"
                                style={{
                                  background: selectedJob.spec?.caption_style === 'gold_box' ? 'rgba(5,9,32,0.82)' : 'rgba(0,0,0,0.45)',
                                  textShadow: '0 2px 6px rgba(0,0,0,0.95)',
                                  border: captionYGuidePct !== null ? '1px dashed #FBBF24' : '1px solid rgba(243,204,126,0.35)',
                                }}
                              >
                                {sampleWords}
                              </span>
                            </div>
                          )}
                        </div>
                      )
                    })()
                  ) : (
                    <img
                      src={`/api/shorts/jobs/${selectedJob.id}/cover-image?variant=${
                        previewMode === 'cover45' ? 'ig45' : previewMode === 'coverGuide' ? 'guide' : '916'
                      }&v=${coverNonce}`}
                      alt="Vertical Short Cover"
                      className={cn(
                        'w-full',
                        previewMode === 'cover45' ? 'h-auto object-contain' : 'h-full object-cover'
                      )}
                    />
                  )}
                </div>

                {dirtyMap[selectedJob.id] && selectedJob.status === 'ready' && (
                  <div className="mt-2 w-full rounded-[6px] border border-amber-500/35 bg-amber-500/10 px-2.5 py-1 text-center text-[12px] text-amber-300">
                    You changed this Short. Make it again to see it.
                  </div>
                )}

                {/* Progress / Error banner */}
                {selectedJob.status === 'rendering' && (
                  <div className="mt-3 w-full space-y-1">
                    <div className="flex justify-between text-[12px] text-amber-400">
                      <span className="truncate">{selectedJob.status_message || 'Rendering…'}</span>
                      <span className="font-mono-ui">{Math.round(selectedJob.progress || 0)}%</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--surface-hover)]">
                      <div
                        className="h-full bg-amber-400 transition-all duration-300"
                        style={{ width: `${Math.max(4, selectedJob.progress || 0)}%` }}
                      />
                    </div>
                  </div>
                )}
                {selectedJob.status === 'error' && selectedJob.error_text && (
                  <div className="mt-2 w-full rounded-[7px] border border-red-500/30 bg-red-500/10 p-2 text-[12px] text-red-400 break-words">
                    {selectedJob.error_text}
                  </div>
                )}

                {/* Primary Render & Export Actions */}
                <div className="mt-3 w-full space-y-2">
                  <button
                    type="button"
                    disabled={selectedJob.status === 'rendering'}
                    onClick={startRender}
                    className="flex w-full items-center justify-center gap-2 rounded-[7px] bg-[var(--cta-bg)] px-3 py-2 text-[13px] font-medium text-[var(--cta-ink)] hover:bg-[var(--cta-hover)] disabled:opacity-45 cursor-pointer"
                  >
                    {selectedJob.status === 'rendering' ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Video className="h-3.5 w-3.5" />
                    )}
                    <span>{selectedJob.output_mp4_path ? 'Make it again' : 'Make the video'}</span>
                  </button>

                  {selectedJob.output_mp4_path && (
                    <button
                      type="button"
                      disabled={downloadingMp4 || selectedJob.status === 'rendering'}
                      onClick={downloadShortMp4}
                      className="flex w-full items-center justify-center gap-1.5 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-3 py-1.5 text-[13px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] disabled:opacity-45 cursor-pointer"
                      title="Save a flattened 1080×1920 MP4 copy into Downloads & reveal in Finder to drag into DaVinci Resolve"
                    >
                      {downloadingMp4 ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Download className="h-3.5 w-3.5" />
                      )}
                      <span>{downloadingMp4 ? 'Saving a copy…' : 'Save a copy to Downloads'}</span>
                    </button>
                  )}

                  <div className="grid grid-cols-2 gap-1.5">
                    <button
                      type="button"
                      disabled={exportingXml}
                      onClick={exportResolveXml}
                      title="A Resolve project with the video, graphics, cutout and captions on their own tracks"
                      className="flex items-center justify-center gap-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 py-1.5 text-[13px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] disabled:opacity-45 cursor-pointer"
                    >
                      {exportingXml ? <Loader2 className="h-3 w-3 animate-spin" /> : <Layers className="h-3 w-3" />}
                      <span className="truncate">{exportingXml ? (exportXmlStatus || 'Exporting…') : 'For Resolve'}</span>
                    </button>
                    <button
                      type="button"
                      onClick={revealOutput}
                      className="flex items-center justify-center gap-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 py-1.5 text-[13px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
                    >
                      <FolderOpen className="h-3 w-3" />
                      <span>Show the file</span>
                    </button>
                  </div>

                  {/* Automated 9-Frame Contact Sheet + Visual Defect QA Strip */}
                  {selectedJob.output_mp4_path && (() => {
                    const vqa = selectedJob.render_meta?.visual_qa || null
                    const vStatus = vqa?.status || ''
                    const vIssues = Array.isArray(vqa?.issues) ? vqa.issues : []
                    return (
                      <div className={cn(
                        'rounded-[8px] border p-2 text-[12px] space-y-1.5',
                        vStatus === 'fail'
                          ? 'border-red-500/40 bg-red-500/10'
                          : vStatus === 'warn'
                            ? 'border-amber-500/40 bg-amber-500/10'
                            : vStatus === 'pass'
                              ? 'border-emerald-500/35 bg-emerald-500/8'
                              : 'border-[var(--border)] bg-[var(--surface)]'
                      )}>
                        <div className="flex items-center justify-between gap-1.5">
                          <div className="flex items-center gap-1.5 min-w-0">
                            {vStatus === 'pass' ? (
                              <ShieldCheck className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
                            ) : (
                              <ShieldAlert className={cn('h-3.5 w-3.5 shrink-0', vStatus === 'fail' ? 'text-red-400' : vStatus === 'warn' ? 'text-amber-400' : 'text-[var(--ink-muted)]')} />
                            )}
                            <span className="font-semibold truncate text-[var(--ink)]">
                              {vqa
                                ? (vStatus === 'pass' ? 'Checked' : `${vIssues.length} thing${vIssues.length === 1 ? '' : 's'} to look at`)
                                : 'Not checked yet'}
                            </span>
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            {vqa?.contact_sheet_path && (
                              <button
                                type="button"
                                onClick={() => setShowVisualQaModal(true)}
                                className="rounded px-1.5 py-0.5 text-[12px] border border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink)] hover:bg-[var(--surface-hover)] cursor-pointer"
                              >
                                See the frames
                              </button>
                            )}
                            <button
                              type="button"
                              disabled={runningVisualQa || selectedJob.status === 'rendering'}
                              onClick={runVisualQaCheck}
                              className="rounded px-1.5 py-0.5 text-[12px] border border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink-secondary)] hover:text-[var(--ink)] disabled:opacity-45 cursor-pointer"
                            >
                              {runningVisualQa ? 'Checking…' : (vqa ? 'Check again' : 'Check it')}
                            </button>
                          </div>
                        </div>
                        {vqa?.summary && (
                          <p className="text-[12px] text-[var(--ink-secondary)] leading-snug line-clamp-2">{vqa.summary}</p>
                        )}
                      </div>
                    )
                  })()}

                </div>
              </>
            )}
          </section>

          {/* RIGHT WORKBENCH: Design & Beats | 3-Platform Pack | 9:16 Cover Studio */}
          <main className={cn("flex min-h-0 flex-col overflow-hidden bg-[var(--bg)]", compactPane !== 'Edit' && 'max-[1100px]:hidden')}>
            {!selectedJob ? (
              <div className="m-auto text-center p-8 max-w-md space-y-2">
                <Smartphone className="mx-auto h-9 w-9 text-[var(--ink-muted)]" />
                <h2 className="text-[16px] font-semibold">Start a Vertical Short</h2>
                <p className="text-[13px] text-[var(--ink-secondary)]">
                  Head to <strong>Source videos</strong> to convert any 5-minute Livestream Clip, mine 3–5 Shorts from a Studio Rough Cut, or import a freshly recorded 50s Companion Short.
                </p>
                <button
                  type="button"
                  onClick={() => onSubViewChange && onSubViewChange('library')}
                  className="mt-2 inline-flex items-center gap-1.5 rounded-[7px] bg-[var(--cta-bg)] px-4 py-2 text-[13px] font-medium text-[var(--cta-ink)] cursor-pointer"
                >
                  <Library className="h-3.5 w-3.5" />
                  <span>Go to Source videos →</span>
                </button>
              </div>
            ) : (
              <>
                {/* Workbench Tabs */}
                <div className="flex items-center justify-between border-b border-[var(--border)] bg-[var(--surface)] px-5 py-2">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    {[
                      { id: 'design', label: 'Cuts, layout, graphics and sound', icon: Layers },
                      { id: 'packaging', label: 'YouTube, Instagram and TikTok text', icon: Sparkles },
                      { id: 'cover', label: 'Cover picture', icon: ImageIcon },
                    ].map((t) => {
                      const Icon = t.icon
                      return (
                        <button
                          key={t.id}
                          type="button"
                          onClick={() => setRightTab(t.id)}
                          title={t.label}
                          className={cn(
                            'flex items-center gap-1.5 rounded-[7px] px-3 py-1.5 text-[13px] cursor-pointer transition-colors',
                            rightTab === t.id
                              ? 'bg-[var(--surface-active)] text-[var(--ink)] font-medium'
                              : 'text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:bg-[var(--surface-hover)]'
                          )}
                        >
                          <Icon className="h-3.5 w-3.5" />
                          <span>{({design: 'Edit', packaging: 'Titles and captions', cover: 'Cover'})[t.id]}</span>
                        </button>
                      )
                    })}
                  </div>
                </div>

                {/* Tab Content */}
                <div className="flex-1 overflow-y-auto p-5 space-y-5">
                  {/* ===== TAB 1: DESIGN, BEATS & VIDEO INSERTS ===== */}
                  {rightTab === 'design' && (
                    <>
                      {/* AI Shorts Producer & YT/IG Algorithm Scorecard */}
                      <div className="surface-card rounded-[11px] p-4 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <div className="flex items-center gap-2">
                              <h3 className="text-[13px] font-semibold flex items-center gap-1.5">
                                <Wand2 className="h-3.5 w-3.5 text-[var(--ink-secondary)]" />
                                <span>AI edit</span>
                              </h3>
                              {selectedJob.spec?.producer_brief?.overall_score != null && (
                                <span
                                  className={cn(
                                    'font-mono-ui rounded-full px-2 py-0.5 text-[12px] font-semibold',
                                    selectedJob.spec.producer_brief.overall_score >= 82
                                      ? 'bg-emerald-500/15 text-emerald-400'
                                      : 'bg-amber-500/15 text-amber-400'
                                  )}
                                >
                                  AI score {selectedJob.spec.producer_brief.overall_score}/100
                                </span>
                              )}
                              {selectedJob.spec?.producer_brief?.outtakes_guarded && (
                                <span className="rounded-full bg-emerald-500/10 px-2 py-0.5 text-[12px] text-emerald-400">
                                  Outtakes removed
                                </span>
                              )}
                            </div>
                            <p className="text-[12px] text-[var(--ink-muted)] mt-0.5">
                              Trims pauses and filler words, picks a layout and times graphics to what you say.
                            </p>
                          </div>
                          <div className="flex items-center gap-2 shrink-0">
                            <select
                              value={selectedJob.spec?.motion_density || 'balanced'}
                              onChange={(e) => updateSpecField({ motion_density: e.target.value })}
                              title="Motion Graphics Volume — pick Every Stat so every spoken metric gets its own graphic"
                              className="h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 text-[13px] font-medium"
                            >
                              <option value="light">Graphics: Light</option>
                              <option value="balanced">Graphics: Balanced</option>
                              <option value="high">Graphics: Many</option>
                              <option value="every_stat">Graphics: Every number</option>
                            </select>
                            <button
                              type="button"
                              disabled={!!busyMap[`dir:${selectedJob.id}`]}
                              onClick={() => runAiProducer()}
                              className="flex items-center gap-1.5 rounded-[7px] bg-[var(--cta-bg)] px-3 py-1.5 text-[13px] font-medium text-[var(--cta-ink)] hover:bg-[var(--cta-hover)] disabled:opacity-45 cursor-pointer shrink-0"
                            >
                              {busyMap[`dir:${selectedJob.id}`] ? (
                                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                              ) : (
                                <Sparkles className="h-3.5 w-3.5" />
                              )}
                              <span>
                                {busyMap[`dir:${selectedJob.id}`] ||
                                  `${selectedJob.spec?.producer_brief ? 'Edit it again' : 'Edit it'}${directorV2 ? ' (few minutes)' : ''}`}
                              </span>
                            </button>
                          </div>
                        </div>
                        {directorError?.jobId === selectedJob.id && (
                          <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-rose-500/45 p-2.5 text-[13px]">
                            <span className="min-w-0">{directorError.text}</span>
                            <span className="flex gap-1.5">
                              {[['Try again', undefined], ['Use the quick editor', 'v1']].map(([label, director]) => (
                                <button
                                  key={label}
                                  type="button"
                                  onClick={() => runAiProducer(director)}
                                  className="h-7 rounded-[7px] border border-[var(--border-strong)] px-2.5 text-[13px] font-medium cursor-pointer"
                                >
                                  {label}
                                </button>
                              ))}
                            </span>
                          </div>
                        )}

                        {selectedJob.spec?.producer_brief && (
                          <div className="space-y-2.5 pt-1 border-t border-[var(--border)]">
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[13px]">
                              <div className="rounded-[7px] bg-[var(--surface-subtle)] p-2.5">
                                <div className="text-[12px] font-semibold  text-[var(--ink-muted)]">
                                  The point
                                </div>
                                <div className="mt-0.5 text-[var(--ink)]">
                                  {selectedJob.spec.producer_brief.core_thesis}
                                </div>
                              </div>
                              <div className="rounded-[7px] bg-[var(--surface-subtle)] p-2.5">
                                <div className="flex items-center justify-between gap-1">
                                  <span className="text-[12px] font-semibold  text-[var(--ink-muted)]">
                                    Suggested layout
                                  </span>
                                  <span className="text-[12px] font-semibold text-[var(--ink)]">
                                    {LAYOUT_OPTIONS.find((l) => l.id === selectedJob.spec.producer_brief.recommended_layout)?.name ||
                                      selectedJob.spec.producer_brief.recommended_layout}
                                  </span>
                                </div>
                                <div className="mt-0.5 text-[var(--ink-secondary)]">
                                  {selectedJob.spec.producer_brief.layout_rationale}
                                </div>
                                {selectedJob.layout !== selectedJob.spec.producer_brief.recommended_layout && (
                                  <button
                                    type="button"
                                    onClick={() =>
                                      updateSpecField(
                                        { layout: selectedJob.spec.producer_brief.recommended_layout },
                                        { layout: selectedJob.spec.producer_brief.recommended_layout }
                                      )
                                    }
                                    className="mt-1.5 rounded bg-[var(--surface)] px-2 py-0.5 text-[12px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] cursor-pointer"
                                  >
                                    Use this layout
                                  </button>
                                )}
                              </div>
                            </div>

                            {selectedJob.spec.producer_brief.algorithm_scores && (
                              <div className="grid grid-cols-5 gap-1.5 text-center">
                                {[
                                  { k: 'swipe_hook', lbl: 'Opening' },
                                  { k: 'pacing_tightness', lbl: 'Tightness' },
                                  { k: 'single_idea_payoff', lbl: 'Payoff' },
                                  { k: 'share_save_value', lbl: 'Share/Save' },
                                  { k: 'loop_discovery', lbl: 'Ending' },
                                ].map((s) => {
                                  const v = selectedJob.spec.producer_brief.algorithm_scores[s.k] ?? 0
                                  return (
                                    <div key={s.k} className="rounded-[6px] bg-[var(--surface-subtle)] px-1.5 py-1.5">
                                      <div className="font-mono-ui text-[13px] font-bold text-[var(--ink)]">{v}</div>
                                      <div className="text-[11px] text-[var(--ink-muted)] truncate">{s.lbl}</div>
                                    </div>
                                  )
                                })}
                              </div>
                            )}

                            {selectedJob.spec.producer_brief.loop_note && (
                              <div className="text-[12px] text-[var(--ink-secondary)]">
                                <strong className="text-[var(--ink)]">Tip:</strong>{' '}
                                {selectedJob.spec.producer_brief.loop_note}
                              </div>
                            )}
                          </div>
                        )}
                      </div>

                      {/* Identity & Core Controls */}
                      <div className="surface-card rounded-[11px] p-4 space-y-3">
                        <div className="grid grid-cols-[1fr_110px] gap-3">
                          <div>
                            <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">Title</label>
                            <input
                              value={selectedJob.title || ''}
                              onChange={(e) => {
                                const val = e.target.value
                                setJobs((prev) => prev.map((j) => (j.id === selectedJob.id ? { ...j, title: val } : j)))
                              }}
                              onBlur={() => patchSelected({ title: selectedJob.title }, true)}
                              className="h-8 w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px]"
                            />
                          </div>
                          <div>
                            <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">Ticker</label>
                            <input
                              value={selectedJob.ticker || ''}
                              onChange={(e) => {
                                const val = e.target.value.toUpperCase()
                                setJobs((prev) => prev.map((j) => (j.id === selectedJob.id ? { ...j, ticker: val } : j)))
                              }}
                              onBlur={() => patchSelected({ ticker: selectedJob.ticker }, true)}
                              className="h-8 w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px] font-mono-ui"
                            />
                          </div>
                        </div>

                        {/* 5 Visual Layout Switcher + Multi-Layout Still Frame Comparison */}
                        <div className="space-y-2.5">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <label className="text-[12px] font-medium text-[var(--ink-muted)]">
                              Layout
                            </label>
                            <div className="flex flex-wrap items-center gap-2">
                              <label
                                title="Include Dual-Host Stack variant (for 2-person split-screen livestreams)"
                                className="flex items-center gap-1 text-[12px] text-[var(--ink-muted)] cursor-pointer select-none"
                              >
                                <input
                                  type="checkbox"
                                  checked={includeDualHostPreview}
                                  onChange={(e) => setIncludeDualHostPreview(e.target.checked)}
                                  className="h-3 w-3 accent-[var(--ink-secondary)] cursor-pointer"
                                />
                                <span>Include two people</span>
                              </label>
                              <button
                                type="button"
                                disabled={!!busyMap[`layout_prev:${selectedJob.id}`]}
                                onClick={() => generateLayoutPreviews()}
                                title="Render 3 real preview frames (Hook, Mid, Closing) for each layout in ~4 seconds so you can compare them side-by-side before full video render"
                                className="flex items-center gap-1.5 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 py-1 text-[12px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] disabled:opacity-45 cursor-pointer"
                              >
                                {busyMap[`layout_prev:${selectedJob.id}`] ? (
                                  <Loader2 className="h-3 w-3 animate-spin" />
                                ) : (
                                  <Eye className="h-3 w-3" />
                                )}
                                <span>
                                  {busyMap[`layout_prev:${selectedJob.id}`] ||
                                    (layoutPreviews?.previews ? 'Refresh previews' : 'Compare layouts')}
                                </span>
                              </button>
                            </div>
                          </div>

                          {/* Lockstep Hook / Mid / Closing Frame Switcher when previews are ready */}
                          {layoutPreviews?.previews && Object.keys(layoutPreviews.previews).length > 0 && (
                            <div className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] px-2.5 py-1.5">
                              <div className="flex items-center gap-1">
                                <span className="text-[12px] text-[var(--ink-muted)] mr-1">Moment:</span>
                                {(layoutPreviews.moments || []).map((m, i) => (
                                  <button
                                    key={m.idx ?? i}
                                    type="button"
                                    onClick={() => setPreviewMomentIdx(i)}
                                    className={cn(
                                      'rounded-[7px] px-2 py-0.5 text-[12px] font-medium cursor-pointer transition-colors',
                                      previewMomentIdx === i
                                        ? 'bg-[var(--surface-active)] text-[var(--ink)] border border-[var(--ink-secondary)]'
                                        : 'text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:bg-[var(--surface-hover)] border border-transparent'
                                    )}
                                  >
                                    {m.label} ({m.t_local}s)
                                  </button>
                                ))}
                              </div>
                              <span className="text-[12px] text-[var(--ink-muted)]">
                                Click one to use it, or the corner to zoom in
                              </span>
                            </div>
                          )}

                          <div
                            className={cn(
                              'grid gap-2.5',
                              layoutPreviews?.previews && Object.keys(layoutPreviews.previews).length > 0
                                ? 'grid-cols-2 lg:grid-cols-4'
                                : 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-3'
                            )}
                          >
                            {LAYOUT_OPTIONS.filter((opt) => {
                              if (!layoutPreviews?.previews || Object.keys(layoutPreviews.previews).length === 0) return true
                              // When visual previews are shown, hide dual_host_stack unless it has a preview or is currently selected
                              if (opt.id === 'dual_host_stack' && !layoutPreviews.previews[opt.id] && selectedJob.layout !== opt.id) {
                                return false
                              }
                              return true
                            }).map((opt) => {
                              const active = selectedJob.layout === opt.id
                              const frames = layoutPreviews?.previews?.[opt.id] || null
                              const curFrame = frames ? (frames[previewMomentIdx] || frames[0]) : null
                              return (
                                <div
                                  key={opt.id}
                                  role="button"
                                  tabIndex={0}
                                  onClick={() => switchJobLayout(opt.id)}
                                  onKeyDown={(e) => {
                                    if (e.key === 'Enter' || e.key === ' ') {
                                      e.preventDefault()
                                      switchJobLayout(opt.id)
                                    }
                                  }}
                                  className={cn(
                                    'group relative rounded-[9px] border p-2 text-left cursor-pointer transition-all',
                                    active
                                      ? 'border-[var(--ink-secondary)] bg-[var(--surface-active)]'
                                      : 'border-[var(--border)] bg-[var(--surface-subtle)] hover:border-[var(--border-strong)]'
                                  )}
                                >
                                  {curFrame?.url && (
                                    <div className="relative mb-2 overflow-hidden rounded-[6px] border border-[var(--border)] bg-black aspect-[9/16]">
                                      <img
                                        src={curFrame.url}
                                        alt={`${opt.name} — ${curFrame.label}`}
                                        className="h-full w-full object-cover"
                                        loading="lazy"
                                      />
                                      <button
                                        type="button"
                                        title={`Zoom ${opt.name} (${curFrame.label})`}
                                        onClick={(e) => {
                                          e.stopPropagation()
                                          setZoomPreview({
                                            layout: opt.id,
                                            name: opt.name,
                                            frames,
                                            idx: previewMomentIdx,
                                          })
                                        }}
                                        className="absolute right-1.5 top-1.5 flex h-6 w-6 items-center justify-center rounded-full bg-black/70 text-white/90 opacity-0 group-hover:opacity-100 hover:bg-black transition-opacity cursor-pointer"
                                      >
                                        <Maximize2 className="h-3 w-3" />
                                      </button>
                                      {active && (
                                        <span className="absolute left-1.5 top-1.5 flex items-center gap-0.5 rounded bg-amber-400 px-1.5 py-0.5 text-[11px] font-bold text-black">
                                          <Check className="h-2.5 w-2.5" />
                                          Selected
                                        </span>
                                      )}
                                    </div>
                                  )}
                                  <div className="flex items-center justify-between gap-1">
                                    <div className="text-[13px] font-medium text-[var(--ink)] leading-tight">{opt.name}</div>
                                    {active && !curFrame?.url && (
                                      <span className="rounded-[5px] bg-[var(--surface-active)] px-1.5 py-0.5 text-[12px] font-medium text-[var(--ink)]">
                                        Active
                                      </span>
                                    )}
                                  </div>
                                  <div className="mt-0.5 text-[12px] text-[var(--ink-muted)] leading-snug">{opt.desc}</div>
                                </div>
                              )
                            })}
                          </div>

                          {/* Who to show Lock */}
                          {selectedJob.layout !== 'dual_host_stack' && (
                            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2">
                              <div>
                                <div className="text-[13px] font-medium text-[var(--ink)]">Who to show</div>
                                <div className="text-[12px] text-[var(--ink-muted)]">
                                  Follow whoever is talking, or stay on one person.
                                </div>
                              </div>
                              <div className="flex items-center gap-1">
                                {[
                                  { id: 'auto', label: 'Whoever talks' },
                                  { id: 'left', label: 'Left person' },
                                  { id: 'right', label: 'Right person' },
                                ].map((opt) => {
                                  const active = (selectedJob.spec?.speaker_focus || 'auto') === opt.id
                                  return (
                                    <button
                                      key={opt.id}
                                      type="button"
                                      onClick={() => updateSpecField({ speaker_focus: opt.id })}
                                      className={cn(
                                        'h-7 rounded-[7px] border px-2 text-[12px] font-medium cursor-pointer transition-colors',
                                        active
                                          ? 'border-[var(--ink-secondary)] bg-[var(--surface-active)] text-[var(--ink)] font-semibold'
                                          : 'border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                                      )}
                                    >
                                      {opt.label}
                                    </button>
                                  )
                                })}
                              </div>
                            </div>
                          )}
                        </div>

                        {/* Click-to-Zoom Lightbox for Layout Preview Frames */}
                        {zoomPreview && (
                          <div
                            onClick={() => setZoomPreview(null)}
                            className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
                          >
                            <div
                              onClick={(e) => e.stopPropagation()}
                              className="flex max-h-[92vh] w-full max-w-md flex-col overflow-hidden rounded-[14px] border border-[var(--border-strong)] bg-[var(--surface)] shadow-2xl"
                            >
                              <div className="flex items-center justify-between border-b border-[var(--border)] px-4 py-2.5">
                                <div>
                                  <div className="text-[13px] font-semibold text-[var(--ink)]">{zoomPreview.name}</div>
                                  <div className="text-[12px] text-[var(--ink-muted)]">
                                    {(zoomPreview.frames?.[zoomPreview.idx] || zoomPreview.frames?.[0])?.label} ·{' '}
                                    {(zoomPreview.frames?.[zoomPreview.idx] || zoomPreview.frames?.[0])?.t_local}s
                                  </div>
                                </div>
                                <button
                                  type="button"
                                  onClick={() => setZoomPreview(null)}
                                  className="rounded-md p-1 text-[var(--ink-muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)] cursor-pointer"
                                >
                                  <X className="h-4 w-4" />
                                </button>
                              </div>
                              <div className="flex flex-1 min-h-0 items-center justify-center bg-black p-3">
                                <img
                                  src={(zoomPreview.frames?.[zoomPreview.idx] || zoomPreview.frames?.[0])?.url}
                                  alt={zoomPreview.name}
                                  className="max-h-[68vh] w-auto rounded-[8px] object-contain"
                                />
                              </div>
                              <div className="flex items-center justify-between gap-2 border-t border-[var(--border)] px-4 py-2.5">
                                <div className="flex items-center gap-1">
                                  {(zoomPreview.frames || []).map((fr, i) => (
                                    <button
                                      key={fr.idx ?? i}
                                      type="button"
                                      onClick={() => {
                                        setZoomPreview((z) => (z ? { ...z, idx: i } : null))
                                        setPreviewMomentIdx(i)
                                      }}
                                      className={cn(
                                        'rounded px-2 py-1 text-[12px] font-medium cursor-pointer',
                                        zoomPreview.idx === i
                                          ? 'bg-[var(--surface-active)] text-[var(--ink)] border border-[var(--ink-secondary)]'
                                          : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] border border-transparent'
                                      )}
                                    >
                                      {fr.label}
                                    </button>
                                  ))}
                                </div>
                                <button
                                  type="button"
                                  onClick={() => {
                                    updateSpecField({ layout: zoomPreview.layout }, { layout: zoomPreview.layout })
                                    setZoomPreview(null)
                                    toast.success(`Selected layout: ${zoomPreview.name}`)
                                  }}
                                  className="rounded-[7px] bg-[var(--cta-bg)] px-3 py-1.5 text-[13px] font-semibold text-[var(--cta-ink)] hover:bg-[var(--cta-hover)] cursor-pointer"
                                >
                                  Use this layout
                                </button>
                              </div>
                            </div>
                          </div>
                        )}

                        {/* Matting, Captions & Audio Toggles */}
                        <div className="flex flex-wrap items-center gap-3 pt-1">
                          {selectedJob.layout === 'presenter_cutout' && (
                            <div className="flex items-center gap-1.5 text-[13px]">
                              <span className="text-[var(--ink-muted)]">Background removal:</span>
                              <select
                                value={selectedJob.matting_mode || 'rvm'}
                                onChange={(e) =>
                                  updateSpecField({ matting_mode: e.target.value }, { matting_mode: e.target.value })
                                }
                                className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 text-[13px]"
                              >
                                <option value="rvm">AI (no green screen)</option>
                                <option value="chromakey">Real green screen</option>
                              </select>
                            </div>
                          )}

                          <div className="flex items-center gap-1.5 text-[13px]">
                            <span className="text-[var(--ink-muted)]">Color:</span>
                            <select
                              value={selectedJob.spec?.color_look || 'look1'}
                              onChange={(e) => updateSpecField({ color_look: e.target.value })}
                              title="Color look for the previews and the finished video"
                              className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 text-[13px]"
                            >
                              <option value="look1">Clean (default)</option>
                              <option value="look2">Rich</option>
                              <option value="raw">None</option>
                            </select>
                          </div>

                          <div className="flex items-center gap-1.5 text-[13px]">
                            <span className="text-[var(--ink-muted)]">Captions:</span>
                            <select
                              value={selectedJob.spec?.caption_style === 'bold_white' ? 'clean_bold' : (selectedJob.spec?.caption_style || 'clean_bold')}
                              onChange={(e) => {
                                const st = e.target.value
                                updateSpecField({
                                  caption_style: st,
                                  ...(st === 'word_cut' ? { max_words_per_line: 1, caption_font_size: 70 } : {}),
                                })
                              }}
                              className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 text-[13px]"
                            >
                              <option value="word_cut">One word at a time</option>
                              <option value="clean_bold">Bold with shadow</option>
                              <option value="marker_sweep">Highlighted word</option>
                              <option value="karaoke">Karaoke, green</option>
                              <option value="gold_box">Gold box</option>
                              <option value="off">Off</option>
                            </select>
                            {selectedJob.spec?.caption_style !== 'off' && (
                              <>
                                <select
                                  value={Number(selectedJob.spec?.caption_word_gap || 26)}
                                  onChange={(e) => updateSpecField({ caption_word_gap: Number(e.target.value) })}
                                  title="Horizontal word spacing"
                                  className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-1.5 font-mono-ui text-[12px]"
                                >
                                  {[18, 22, 26, 30, 36].map((g) => (
                                    <option key={g} value={g}>Gap {g}px</option>
                                  ))}
                                </select>
                                <select
                                  value={Number(selectedJob.spec?.caption_font_size || (selectedJob.spec?.caption_style === 'word_cut' ? 70 : 60))}
                                  onChange={(e) => updateSpecField({ caption_font_size: Number(e.target.value) })}
                                  title="Caption font size"
                                  className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-1.5 font-mono-ui text-[12px]"
                                >
                                  {[48, 54, 60, 66, 70, 76].map((fs) => (
                                    <option key={fs} value={fs}>{fs}px</option>
                                  ))}
                                </select>
                              </>
                            )}
                          </div>

                          {selectedJob.spec?.caption_style !== 'off' && (() => {
                            const defaultY =
                              selectedJob.layout === 'presenter_cutout' ? 1120
                                : selectedJob.layout === 'split_media_top' ? 1015
                                : selectedJob.layout === 'dual_host_stack' ? 905
                                : 1380
                            const curY = Number(selectedJob.spec?.caption_y || defaultY)
                            const curPct = Math.max(20, Math.min(88, Math.round((curY / 1920) * 100)))
                            const setYFromPct = (pct) => {
                              const clamped = Math.max(20, Math.min(88, Math.round(pct)))
                              flashCaptionYGuide(clamped)
                              updateSpecField({ caption_y: Math.round((clamped / 100) * 1920) })
                            }
                            return (
                              <div className="flex flex-wrap items-center gap-1.5 text-[13px] rounded-[7px] border border-[var(--border)] bg-[var(--surface-subtle)] px-2.5 py-1">
                                <span className="text-[var(--ink-muted)]">Caption height:</span>
                                <button
                                  type="button"
                                  onClick={() => setYFromPct(curPct - 3)}
                                  title="Move captions higher"
                                  className="h-6 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-1.5 text-[12px] hover:bg-[var(--surface-hover)] cursor-pointer"
                                >
                                  ▲ Higher
                                </button>
                                <input
                                  type="range"
                                  min={20}
                                  max={88}
                                  step={1}
                                  value={curPct}
                                  onChange={(e) => setYFromPct(Number(e.target.value))}
                                  className="w-24 accent-[var(--ink-secondary)] cursor-pointer"
                                  title="Drag to move captions higher or lower"
                                />
                                <button
                                  type="button"
                                  onClick={() => setYFromPct(curPct + 3)}
                                  title="Move captions lower"
                                  className="h-6 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-1.5 text-[12px] hover:bg-[var(--surface-hover)] cursor-pointer"
                                >
                                  ▼ Lower
                                </button>
                                <span className="font-mono-ui text-[12px] text-amber-300 w-8 text-right">{curPct}%</span>
                                {[
                                  { label: 'Top', pct: 28 },
                                  { label: 'Mid', pct: 50 },
                                  selectedJob.layout === 'presenter_cutout' ? { label: 'Above Head', pct: 58 } : { label: 'Below Face', pct: 75 },
                                  { label: 'Low', pct: 83 },
                                ].map((pos) => (
                                  <button
                                    key={pos.label}
                                    type="button"
                                    onClick={() => setYFromPct(pos.pct)}
                                    className={cn(
                                      'h-6 rounded border px-1.5 text-[12px] cursor-pointer transition-colors',
                                      Math.abs(curPct - pos.pct) <= 2
                                        ? 'border-[var(--ink-secondary)] bg-[var(--surface-active)] text-[var(--ink)] font-semibold'
                                        : 'border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                                    )}
                                  >
                                    {pos.label}
                                  </button>
                                ))}
                              </div>
                            )
                          })()}

                          <label className="flex items-center gap-1.5 text-[13px] cursor-pointer select-none">
                            <input
                              type="checkbox"
                              checked={!!selectedJob.spec?.clean_voice}
                              onChange={(e) => updateSpecField({ clean_voice: e.target.checked })}
                              className="accent-sky-400 cursor-pointer"
                            />
                            <span className="text-[var(--ink-secondary)]">Clean up my voice</span>
                          </label>

                          <label
                            className="flex items-center gap-1.5 text-[13px] cursor-pointer select-none"
                            title="Pins a crisp Subscribe / @FunOfInvesting badge over the bottom-left OBS name-tag cutout region"
                          >
                            <input
                              type="checkbox"
                              checked={
                                selectedJob.spec?.show_subscribe_badge !== undefined
                                  ? !!selectedJob.spec.show_subscribe_badge
                                  : (selectedJob.layout === 'presenter_cutout' || selectedJob.layout === 'split_media_top')
                              }
                              onChange={(e) => updateSpecField({ show_subscribe_badge: e.target.checked })}
                              className="accent-red-500 cursor-pointer"
                            />
                            <span className="text-[var(--ink-secondary)]">Cover the name tag with a Subscribe badge</span>
                          </label>

                          <label
                            className="flex items-center gap-1.5 text-[13px] cursor-pointer select-none"
                            title="Adds a subtle 160ms directional whip-pan glide between consecutive visual beats & cutaways (exact caption sync preserved)"
                          >
                            <input
                              type="checkbox"
                              checked={selectedJob.spec?.whip_pan !== undefined ? !!selectedJob.spec.whip_pan : true}
                              onChange={(e) => updateSpecField({ whip_pan: e.target.checked })}
                              className="accent-[var(--ink-secondary)] cursor-pointer"
                            />
                            <span className="text-[var(--ink-secondary)]">Quick swipe between graphics</span>
                          </label>
                        </div>
                      </div>

                      {/* Milestone 1 — Non-Destructive Sound Design (Opt-In: Pre-Lapped SFX + Tail-Reverb Music + Solo SFX Test) */}
                      <div className="surface-card rounded-[11px] p-3.5 space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <Volume2 className="h-3.5 w-3.5 text-amber-400" />
                            <span className="text-[13px] font-semibold">Sound effects and music</span>
                            <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-300">
                              Optional
                            </span>
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <button
                              type="button"
                              onClick={runSoloSfxAudition}
                              disabled={auditioningSfx}
                              title="Mute VO & music and audition ONLY the pre-lapped motion SFX stem synced to video (#12 Solo Effects Test)"
                              className={cn(
                                'inline-flex items-center gap-1 rounded-[7px] border px-2 py-1 text-[12px] font-medium cursor-pointer transition-colors',
                                soloSfxActive
                                  ? 'border-[var(--ink-secondary)] bg-[var(--surface-active)] text-[var(--ink)]'
                                  : 'border-[var(--border-strong)] bg-[var(--surface-subtle)] text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                              )}
                            >
                              {auditioningSfx ? <Loader2 className="h-3 w-3 animate-spin" /> : <Volume2 className="h-3 w-3" />}
                              <span>{soloSfxActive ? 'Stop' : 'Hear effects only'}</span>
                            </button>
                            {selectedJob.output_mp4_path && selectedJob.status === 'ready' && (
                              <button
                                type="button"
                                onClick={() => applyAudioRemix()}
                                disabled={remixingAudio}
                                title="Fast ~1.5s audio-only remix (-c:v copy). Setting both to Off restores your original untouched voice track."
                                className="inline-flex items-center gap-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 py-1 text-[12px] font-semibold text-[var(--ink)] hover:bg-[var(--surface-hover)] disabled:opacity-50 cursor-pointer"
                              >
                                {remixingAudio ? <Loader2 className="h-3 w-3 animate-spin" /> : <Sparkles className="h-3 w-3" />}
                                <span>{remixingAudio ? 'Applying…' : 'Apply sound'}</span>
                              </button>
                            )}
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center gap-2 text-[12px]">
                          <label className="flex items-center gap-1.5">
                            <span className="text-[var(--ink-muted)]">Sound effects:</span>
                            <select
                              value={selectedJob.spec?.sfx_mode || 'off'}
                              onChange={(e) => updateSpecField({ sfx_mode: e.target.value })}
                              title="Pre-lapped whooshes, ticks & sub-hits aligned so sonic peaks hit card spring apexes (Off by default)"
                              className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 text-[12px] font-medium"
                            >
                              <option value="off">Off</option>
                              <option value="subtle">Subtle</option>
                              <option value="punchy">Punchy</option>
                            </select>
                          </label>

                          <label className="flex items-center gap-1.5">
                            <span className="text-[var(--ink-muted)]">Music:</span>
                            <select
                              value={selectedJob.spec?.music_mode || 'off'}
                              onChange={(e) => updateSpecField({ music_mode: e.target.value })}
                              title="Optional dry royalty-free music bed under voice (Off by default)"
                              className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 text-[12px] font-medium"
                            >
                              <option value="off">Off</option>
                              <option value="subtle">Quiet</option>
                              <option value="balanced">Balanced</option>
                            </select>
                          </label>

                          {(selectedJob.spec?.music_mode && selectedJob.spec.music_mode !== 'off') && (
                            <>
                              {musicTracks.length > 0 && (
                                <select
                                  value={selectedJob.spec?.music_track || musicTracks[0]?.filename || ''}
                                  onChange={(e) => updateSpecField({ music_track: e.target.value })}
                                  className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 text-[12px] max-w-[180px]"
                                >
                                  {musicTracks.map((tr) => (
                                    <option key={tr.filename} value={tr.filename}>
                                      {tr.name}
                                    </option>
                                  ))}
                                </select>
                              )}
                              <label
                                className="flex items-center gap-1 cursor-pointer select-none"
                                title="Keeps music 100% dry until the final beat, then blooms only that last beat into a lush reverb tail"
                              >
                                <input
                                  type="checkbox"
                                  checked={selectedJob.spec?.music_reverb_tail !== undefined ? !!selectedJob.spec.music_reverb_tail : true}
                                  onChange={(e) => updateSpecField({ music_reverb_tail: e.target.checked })}
                                  className="accent-[var(--ink-secondary)] cursor-pointer"
                                />
                                <span className="text-[var(--ink-secondary)]">Echo on the last beat</span>
                              </label>
                            </>
                          )}
                        </div>

                        {soloSfxInfo && soloSfxInfo.cue_count > 0 && (
                          <div className="rounded-[6px] bg-[var(--surface-subtle)] px-2.5 py-1.5 text-[12px] text-[var(--ink-muted)] flex flex-wrap items-center gap-x-3 gap-y-1">
                            <span className="font-semibold text-amber-300">
                              {soloSfxInfo.cue_count} pre-lapped cue{soloSfxInfo.cue_count === 1 ? '' : 's'} ({soloSfxInfo.sfx_mode})
                            </span>
                            {(soloSfxInfo.cues || []).slice(0, 5).map((c, ci) => (
                              <span key={ci} className="font-mono-ui text-[12px]">
                                {c.start_sec.toFixed(2)}s {c.sfx.replace('_', ' ')} ({c.prelap_ms}ms pre-lap)
                              </span>
                            ))}
                            {(soloSfxInfo.cues || []).length > 5 && (
                              <span>+{soloSfxInfo.cues.length - 5} more</span>
                            )}
                          </div>
                        )}
                      </div>

                      {/* Text Behind Head (0-2.5s RVM Depth Scroll-Stopper Hook) */}
                      <div className="surface-card rounded-[11px] p-4 space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <label className="flex items-center gap-2 text-[13px] font-semibold cursor-pointer select-none">
                            <input
                              type="checkbox"
                              checked={!!selectedJob.spec?.text_behind_head?.enabled}
                              onChange={(e) => {
                                const prev = selectedJob.spec?.text_behind_head || {}
                                const fallbackTxt = (prev.text || (selectedJob.spec?.banner?.headline || selectedJob.title || '').split(/\s+/).slice(0, 2).join(' ')).toUpperCase()
                                updateSpecField({
                                  text_behind_head: {
                                    ...prev,
                                    enabled: e.target.checked,
                                    text: fallbackTxt,
                                    subtext: prev.subtext || selectedJob.spec?.banner?.kicker || '',
                                    accent: prev.accent || 'white',
                                    duration_sec: prev.duration_sec || 2.5,
                                  },
                                })
                              }}
                              className="accent-[var(--ink-secondary)] cursor-pointer"
                            />
                            <span>Big words behind your head at the start</span>
                          </label>
                          <span className="text-[12px] text-[var(--ink-muted)]">
                            For the first 2.5 seconds. Compare layouts shows it.
                          </span>
                        </div>
                        {selectedJob.spec?.text_behind_head?.enabled && (
                          <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
                            <input
                              value={selectedJob.spec?.text_behind_head?.text || ''}
                              onChange={(e) =>
                                updateSpecField(
                                  {
                                    text_behind_head: {
                                      ...(selectedJob.spec?.text_behind_head || { enabled: true }),
                                      text: e.target.value.toUpperCase(),
                                    },
                                  },
                                  { typed_ids: ['text_behind_head'] },
                                  400
                                )
                              }
                              placeholder="1–3 WORDS (e.g. $118B RISK)"
                              className="h-8 sm:col-span-2 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px] font-semibold tracking-wide"
                            />
                            <input
                              value={selectedJob.spec?.text_behind_head?.subtext || ''}
                              onChange={(e) =>
                                updateSpecField(
                                  {
                                    text_behind_head: {
                                      ...(selectedJob.spec?.text_behind_head || { enabled: true }),
                                      subtext: e.target.value.toUpperCase(),
                                    },
                                  },
                                  { typed_ids: ['text_behind_head'] },
                                  400
                                )
                              }
                              placeholder="Small line above (optional)"
                              className="h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px]"
                            />
                            <select
                              value={selectedJob.spec?.text_behind_head?.accent || 'white'}
                              onChange={(e) =>
                                updateSpecField({
                                  text_behind_head: {
                                    ...(selectedJob.spec?.text_behind_head || { enabled: true }),
                                    accent: e.target.value,
                                  },
                                })
                              }
                              className="h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 text-[13px]"
                            >
                              <option value="white">White</option>
                              <option value="gold">Gold</option>
                              <option value="red">Red</option>
                              <option value="green">Green</option>
                            </select>
                          </div>
                        )}
                        {selectedJob.spec?.text_behind_head?.enabled && factNote(
                          'text_behind_head',
                          selectedJob.spec.text_behind_head,
                          (field, text) => updateSpecField(
                            { text_behind_head: withFieldText(selectedJob.spec.text_behind_head, field, text.toUpperCase()) },
                            { typed_ids: ['text_behind_head'] },
                          ),
                          () => updateSpecField({ text_behind_head: { ...selectedJob.spec.text_behind_head, enabled: false } }),
                        )}
                      </div>

                      {/* Top Context Banner (Solves Missing Context in 0-3s) */}
                      <div className="surface-card rounded-[11px] p-4 space-y-2.5">
                        <div className="flex items-center justify-between">
                          <h3 className="text-[13px] font-semibold">Opening title</h3>
                          <span className="text-[12px] text-[var(--ink-muted)]">Shown for the first 3 seconds</span>
                        </div>
                        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                          <input
                            value={selectedJob.spec?.banner?.kicker || ''}
                            onChange={(e) =>
                              updateSpecField(
                                { banner: { ...(selectedJob.spec?.banner || {}), kicker: e.target.value } },
                                { typed_ids: ['banner'] },
                                450
                              )
                            }
                            placeholder="Kicker (e.g. Q3 EARNINGS)"
                            className="h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px]"
                          />
                          <input
                            value={selectedJob.spec?.banner?.headline || ''}
                            onChange={(e) =>
                              updateSpecField(
                                { banner: { ...(selectedJob.spec?.banner || {}), headline: e.target.value } },
                                { typed_ids: ['banner'] },
                                450
                              )
                            }
                            placeholder="Punchy 3–6 word banner headline"
                            className="h-8 sm:col-span-2 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px]"
                          />
                        </div>
                        {factNote(
                          'banner',
                          selectedJob.spec?.banner || {},
                          (field, text) => updateSpecField(
                            { banner: withFieldText(selectedJob.spec?.banner || {}, field, text) },
                            { typed_ids: ['banner'] },
                          ),
                        )}
                      </div>

                      {/* Mined Spoken Script, Redline Tightener & Click-to-Seek Clip Segments */}
                      {/* Spoken Script, Inline Caption Editor & Trim/Extend Clip Bounds */}
                      {((selectedJob.spec?.segments || []).length > 0 || (selectedJob.spec?.words || []).length > 0) && (
                        <div id="short-script" className="surface-card scroll-mt-3 rounded-[11px] p-4 space-y-3">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-2">
                              <h3 className="text-[13px] font-semibold">Words, captions and length</h3>
                              {(() => {
                                const durSec = Number(selectedJob.spec?.duration_est_sec || selectedJob.render_meta?.duration_sec || 0)
                                const fmtDur = durSec >= 60.0
                                  ? `${Math.floor(durSec / 60)}m ${Math.round(durSec % 60)}s (${durSec.toFixed(0)}s)`
                                  : `${durSec.toFixed(1)}s`
                                return (
                                  <>
                                    <span className="font-mono-ui rounded bg-[var(--surface-subtle)] border border-[var(--border)] px-1.5 py-0.5 text-[12px] text-[var(--ink-secondary)]">
                                      {fmtDur}
                                    </span>
                                    {durSec >= 60.0 && durSec <= 175.0 && (
                                      <span
                                        title="Valid under the 3-minute limit on YouTube Shorts, Instagram Reels, and TikTok"
                                        className="font-mono-ui rounded bg-emerald-500/15 border border-emerald-500/30 px-1.5 py-0.5 text-[12px] text-emerald-300"
                                      >
                                        Under 3 min
                                      </span>
                                    )}
                                    {durSec > 175.0 && (
                                      <span
                                        title="Over the 3-minute platform cap — trim a few seconds to stay under 3m for YT Shorts / IG / TikTok"
                                        className="font-mono-ui rounded bg-amber-500/15 border border-amber-500/30 px-1.5 py-0.5 text-[12px] text-amber-300"
                                      >
                                        Trim ~{Math.ceil(durSec - 172)}s (&lt;3m cap)
                                      </span>
                                    )}
                                  </>
                                )
                              })()}
                              {selectedJob.spec?.redline && (
                                <span className="font-mono-ui rounded bg-emerald-500/15 px-1.5 py-0.5 text-[12px] text-emerald-400">
                                  {selectedJob.spec.tightened_mode
                                    ? `-${selectedJob.spec.redline.saved_sec}s (${selectedJob.spec.redline.fillers_removed} fillers · ${selectedJob.spec.redline.pauses_trimmed} pauses)`
                                    : `Uncut (${selectedJob.spec.redline.raw_dur_sec}s)`}
                                </span>
                              )}
                            </div>
                            <div className="flex flex-wrap items-center gap-1.5">
                              <button
                                type="button"
                                disabled={loadingScriptEditor}
                                onClick={() => (editingScriptCuts ? setEditingScriptCuts(false) : loadScriptEditor(12, 12, false))}
                                title="View full surrounding transcript, see cut/crossed-out sentences, cut or restore any sentence or phrase, and re-clip video"
                                className={cn(
                                  'inline-flex items-center gap-1 rounded-[7px] border px-2 py-0.5 text-[12px] font-semibold cursor-pointer transition-colors',
                                  editingScriptCuts
                                    ? 'border-[var(--ink-secondary)] bg-[var(--surface-active)] text-[var(--ink)]'
                                    : 'border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink)] hover:bg-[var(--surface-hover)]'
                                )}
                              >
                                {loadingScriptEditor ? <Loader2 className="h-3 w-3 animate-spin" /> : <Scissors className="h-3 w-3" />}
                                <span>{editingScriptCuts ? 'Close word cuts' : 'Cut or bring back words'}</span>
                              </button>
                              {(selectedJob.spec?.words || []).length > 0 && (
                                <button
                                  type="button"
                                  onClick={() => (editingCaptions ? setEditingCaptions(false) : openCaptionEditor())}
                                  className={cn(
                                    'rounded-[7px] border px-2 py-0.5 text-[12px] font-medium cursor-pointer',
                                    editingCaptions
                                      ? 'border-[var(--ink-secondary)] bg-[var(--surface-active)] text-[var(--ink)]'
                                      : 'border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink)] hover:bg-[var(--surface-hover)]'
                                  )}
                                >
                                  {editingCaptions ? 'Close captions' : 'Correct captions'}
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={applyGlossaryToSelected}
                                disabled={fixingGlossary}
                                title="Fixes misheard tickers and names, like CoreWeave or Nebius, using your word list and AI"
                                className="inline-flex items-center gap-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 py-0.5 text-[12px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] disabled:opacity-60 cursor-pointer"
                              >
                                {fixingGlossary && <Loader2 className="h-3 w-3 animate-spin" />}
                                <span>{fixingGlossary ? 'Fixing…' : 'Fix finance words'}</span>
                              </button>
                              <button
                                type="button"
                                onClick={openGlossaryModal}
                                title="Edit your Words it should know (used automatically on all future Shorts & Long-Form transcripts)"
                                className="rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 py-0.5 text-[12px] font-medium text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
                              >
                                Word list
                              </button>
                              {(selectedJob.spec?.redline?.tokens || []).length > 0 && (
                                <button
                                  type="button"
                                  onClick={() => setShowRedlineDiff((v) => !v)}
                                  className={cn(
                                    'rounded-[7px] border px-2 py-0.5 text-[12px] font-medium cursor-pointer',
                                    showRedlineDiff
                                      ? 'border-red-400/50 bg-red-500/15 text-red-300'
                                      : 'border-[var(--border-strong)] bg-[var(--surface-subtle)] text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                                  )}
                                >
                                  {showRedlineDiff ? 'Show captions' : 'Show what was cut'}
                                </button>
                              )}
                              {selectedJob.spec?.original_segments && (
                                <button
                                  type="button"
                                  onClick={() => toggleTightenMode(!selectedJob.spec?.tightened_mode)}
                                  className="rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 py-0.5 text-[12px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] cursor-pointer"
                                >
                                  {selectedJob.spec?.tightened_mode ? 'Put the pauses back' : 'Trim the pauses'}
                                </button>
                              )}
                              {(selectedJob.spec?.segments || []).slice(0, 4).map((seg, i) => (
                                <button
                                  key={i}
                                  type="button"
                                  onClick={() => {
                                    setPreviewMode('video')
                                    if (previewVideoRef.current) {
                                      try {
                                        previewVideoRef.current.currentTime = Number(seg.start || 0)
                                        previewVideoRef.current.play()
                                      } catch {}
                                    }
                                  }}
                                  title="Click to jump live preview to this clip segment"
                                  className="font-mono-ui rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 py-0.5 text-[12px] text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:border-[var(--ink-secondary)] cursor-pointer"
                                >
                                  {fmtDur(seg.start)}–{fmtDur(seg.end)}
                                </button>
                              ))}
                            </div>
                          </div>

                          {/* Producer V4 Take Brief: Instant 3-second sanity check (Score + Tevis's Take + Literal Opener & Closer) */}
                          {(selectedJob.spec?.take_summary || selectedJob.spec?.editorial_score || selectedJob.spec?.hook_line || selectedJob.spec?.closing_line) && (
                            <div className="rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2.5 space-y-1.5 text-[13px]">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span className="text-[12px] font-semibold text-[var(--ink)]">
                                    Why this clip
                                  </span>
                                  {Number.isFinite(Number(selectedJob.spec?.editorial_score)) && Number(selectedJob.spec?.editorial_score) > 0 && (
                                    <span
                                      className={cn(
                                        'font-mono-ui rounded px-1.5 py-0.5 text-[12px] font-bold',
                                        Number(selectedJob.spec.editorial_score) >= 85
                                          ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30'
                                          : 'bg-[var(--surface-active)] text-[var(--ink-secondary)] border border-[var(--border)]'
                                      )}
                                    >
                                      {selectedJob.spec.editorial_score}/100
                                    </span>
                                  )}
                                </div>
                                {selectedJob.spec?.score_breakdown && Object.keys(selectedJob.spec.score_breakdown).length > 0 && (
                                  <div className="flex flex-wrap items-center gap-1.5 font-mono-ui text-[11px] text-[var(--ink-muted)]">
                                    {selectedJob.spec.score_breakdown.take_strength != null && (
                                      <span>Take {selectedJob.spec.score_breakdown.take_strength}/30</span>
                                    )}
                                    {selectedJob.spec.score_breakdown.catalyst_clarity != null && (
                                      <span>· Catalyst {selectedJob.spec.score_breakdown.catalyst_clarity}/20</span>
                                    )}
                                    {selectedJob.spec.score_breakdown.data_backing != null && (
                                      <span>· Data {selectedJob.spec.score_breakdown.data_backing}/20</span>
                                    )}
                                    {selectedJob.spec.score_breakdown.topic_purity != null && (
                                      <span>· Focus {selectedJob.spec.score_breakdown.topic_purity}/20</span>
                                    )}
                                  </div>
                                )}
                              </div>
                              {selectedJob.spec?.take_summary && (
                                <p className="text-[13px] text-[var(--ink)] leading-snug">
                                  <span className="font-semibold text-[var(--ink)]">Take: </span>
                                  {selectedJob.spec.take_summary}
                                </p>
                              )}
                              <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 pt-0.5 text-[12px] text-[var(--ink-secondary)]">
                                {selectedJob.spec?.hook_line && (
                                  <div className="rounded bg-[var(--surface-subtle)] px-2 py-1 border border-[var(--border)]">
                                    <span className="text-[11px] font-semibold text-[var(--ink)] mr-1">Opens:</span>
                                    <span className="line-clamp-2">&ldquo;{selectedJob.spec.hook_line}&rdquo;</span>
                                  </div>
                                )}
                                {selectedJob.spec?.closing_line && (
                                  <div className="rounded bg-[var(--surface-subtle)] px-2 py-1 border border-[var(--border)]">
                                    <span className="text-[11px] font-semibold text-[var(--ink)] mr-1">Ends:</span>
                                    <span className="line-clamp-2">&ldquo;{selectedJob.spec.closing_line}&rdquo;</span>
                                  </div>
                                )}
                              </div>
                            </div>
                          )}

                          {/* Trim / Extend Start & End WITHOUT regenerating beats! */}
                          {(selectedJob.spec?.segments || []).length > 0 && (
                            <div className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] px-2.5 py-2 text-[12px]">
                              <div className="flex flex-wrap items-center gap-1">
                                <span className="text-[12px] font-medium text-[var(--ink-muted)] mr-1">Start:</span>
                                {[
                                  { lbl: '-2s', d: -2 },
                                  { lbl: '-0.5s', d: -0.5 },
                                  { lbl: '+0.5s', d: 0.5 },
                                  { lbl: '+2s', d: 2 },
                                ].map((b) => (
                                  <button
                                    key={`s_${b.lbl}`}
                                    type="button"
                                    disabled={adjustingBounds}
                                    onClick={() => adjustClipBounds({ deltaStart: b.d })}
                                    className="font-mono-ui rounded border border-[var(--border-strong)] bg-[var(--surface)] px-1.5 py-0.5 text-[12px] text-[var(--ink-secondary)] hover:text-[var(--ink)] disabled:opacity-45 cursor-pointer"
                                  >
                                    {b.lbl}
                                  </button>
                                ))}
                              </div>
                              <div className="flex flex-wrap items-center gap-1">
                                <span className="text-[12px] font-medium text-[var(--ink-muted)] mr-1">End:</span>
                                {[
                                  { lbl: '-2s', d: -2 },
                                  { lbl: '-0.5s', d: -0.5 },
                                  { lbl: '+0.5s', d: 0.5 },
                                  { lbl: '+1s', d: 1 },
                                  { lbl: '+2s', d: 2 },
                                  { lbl: '+4s', d: 4 },
                                ].map((b) => (
                                  <button
                                    key={`e_${b.lbl}`}
                                    type="button"
                                    disabled={adjustingBounds}
                                    onClick={() => adjustClipBounds({ deltaEnd: b.d })}
                                    className="font-mono-ui rounded border border-[var(--border-strong)] bg-[var(--surface)] px-1.5 py-0.5 text-[12px] text-[var(--ink-secondary)] hover:text-[var(--ink)] disabled:opacity-45 cursor-pointer"
                                  >
                                    {b.lbl}
                                  </button>
                                ))}
                                <button
                                  type="button"
                                  disabled={adjustingBounds}
                                  onClick={() => adjustClipBounds({ finishSentence: true })}
                                  title="Automatically extend the ending to complete a cut-off last sentence (keeps all existing motion beats!)"
                                  className="ml-1 flex items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 py-0.5 text-[12px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] disabled:opacity-45 cursor-pointer"
                                >
                                  {adjustingBounds ? <Loader2 className="h-3 w-3 animate-spin" /> : <Sparkles className="h-3 w-3" />}
                                  <span>Finish the last sentence</span>
                                </button>
                              </div>
                            </div>
                          )}

                          {/* Descript-Style Script Cut Editor OR Inline Caption Word Editor OR Read-Only Transcript / Redline */}
                          {editingScriptCuts && scriptEditorData ? (
                            (() => {
                              const allSents = scriptEditorData.sentences || []
                              // Estimate live duration from kept words' spans cleanly
                              let estSec = 0
                              let keptSentCount = 0
                              let cutInsideCount = 0
                              const keptWordList = []
                              for (const s of allSents) {
                                const kw = (s.words || []).filter((w) => keptWidSet.has(w.wid))
                                if (kw.length > 0) keptSentCount += 1
                                else if (s.region === 'inside') cutInsideCount += 1
                                for (const w of kw) keptWordList.push(w)
                              }
                              for (let i = 0; i < keptWordList.length; i++) {
                                const w = keptWordList[i]
                                const d = Math.max(0.06, Number(w.end || 0) - Number(w.start || 0))
                                estSec += d
                                if (i > 0) {
                                  const prev = keptWordList[i - 1]
                                  if (w.wid === prev.wid + 1) {
                                    const gap = Math.max(0, Number(w.start || 0) - Number(prev.end || 0))
                                    estSec += Math.min(gap, 1.2)
                                  }
                                }
                              }
                              const hasChanges = (() => {
                                if (keptWidSet.size !== initialKeptWids.length) return true
                                for (const id of initialKeptWids) {
                                  if (!keptWidSet.has(id)) return true
                                }
                                return false
                              })()
                              const visibleSents = showContextLines
                                ? allSents
                                : allSents.filter((s) => s.region === 'inside' || (s.words || []).some((w) => keptWidSet.has(w.wid)))

                              return (
                                <div className="space-y-2.5 rounded-[9px] border border-amber-500/35 bg-[var(--surface-subtle)] p-3">
                                  {/* Sticky Header Controls */}
                                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-2">
                                    <div className="space-y-0.5">
                                      <div className="flex flex-wrap items-center gap-1.5">
                                        <span className="text-[13px] font-semibold text-amber-300">
                                          Cut by words
                                        </span>
                                        <span className="font-mono-ui rounded bg-[var(--surface)] border border-[var(--border)] px-1.5 py-0.5 text-[12px] text-[var(--ink)]">
                                          ~{fmtDur(estSec)}
                                        </span>
                                        <span className="font-mono-ui text-[12px] text-emerald-400">
                                          {keptSentCount} kept
                                        </span>
                                        {cutInsideCount > 0 && (
                                          <span className="font-mono-ui text-[12px] text-red-400/90">
                                            · {cutInsideCount} cut inside
                                          </span>
                                        )}
                                        {hasChanges && (
                                          <span className="rounded-[5px] bg-[var(--surface-active)] px-1.5 py-0.5 text-[12px] font-medium text-[var(--ink)]">
                                            Unsaved edits
                                          </span>
                                        )}
                                      </div>
                                      <p className="text-[12px] text-[var(--ink-muted)]">
                                        Click a sentence pill to cut/restore the whole sentence · Click any word (or <strong>Shift-click</strong> a range) to cut/restore part of a sentence.
                                      </p>
                                    </div>
                                    <div className="flex flex-wrap items-center gap-1.5">
                                      {scriptEditorData.has_parent_context && (
                                        <button
                                          type="button"
                                          onClick={() => setShowContextLines((v) => !v)}
                                          className="rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 py-1 text-[12px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
                                        >
                                          {showContextLines ? 'Hide Before/After' : 'Show Before/After'}
                                        </button>
                                      )}
                                      {hasChanges && (
                                        <button
                                          type="button"
                                          onClick={() => {
                                            setKeptWidSet(new Set(initialKeptWids))
                                            setLastClickedWid(null)
                                          }}
                                          className="inline-flex items-center gap-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 py-1 text-[12px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
                                        >
                                          <RotateCcw className="h-3 w-3" />
                                          <span>Reset</span>
                                        </button>
                                      )}
                                      <button
                                        type="button"
                                        disabled={savingScriptCuts || keptWidSet.size === 0}
                                        onClick={() => applyScriptCuts(false)}
                                        className="rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 py-1 text-[12px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] disabled:opacity-45 cursor-pointer"
                                      >
                                        {savingScriptCuts ? 'Saving…' : 'Save cuts'}
                                      </button>
                                      <button
                                        type="button"
                                        disabled={savingScriptCuts || keptWidSet.size === 0}
                                        onClick={() => applyScriptCuts(true)}
                                        className="inline-flex items-center gap-1 rounded-[7px] bg-[var(--cta-bg)] text-[var(--cta-ink)] px-2.5 py-1 text-[12px] font-semibold hover:bg-[var(--cta-hover)] disabled:opacity-45 cursor-pointer"
                                      >
                                        {savingScriptCuts ? <Loader2 className="h-3 w-3 animate-spin" /> : <Scissors className="h-3 w-3" />}
                                        <span>Save and make the video</span>
                                      </button>
                                    </div>
                                  </div>

                                  {/* Load Earlier Context Button */}
                                  {showContextLines && scriptEditorData.has_more_before && (
                                    <button
                                      type="button"
                                      disabled={loadingScriptEditor}
                                      onClick={() => loadScriptEditor(scriptPadBefore + 15, scriptPadAfter, true)}
                                      className="w-full rounded-[7px] border border-dashed border-[var(--border-strong)] bg-[var(--surface)] py-1.5 text-[12px] font-medium text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:border-[var(--ink-secondary)] cursor-pointer"
                                    >
                                      {loadingScriptEditor ? 'Loading earlier sentences…' : '↑ Load 15 earlier sentences from source transcript'}
                                    </button>
                                  )}

                                  {/* Scrollable Sentence + Word Script List */}
                                  <div className="max-h-[400px] overflow-y-auto space-y-1.5 pr-1">
                                    {visibleSents.map((sent, idx) => {
                                      const prevRegion = idx > 0 ? visibleSents[idx - 1].region : null
                                      const showDivider = sent.region !== prevRegion && showContextLines && scriptEditorData.has_parent_context
                                      const wordsArr = sent.words || []
                                      const keptCnt = wordsArr.filter((w) => keptWidSet.has(w.wid)).length
                                      const isAllKept = keptCnt === wordsArr.length && wordsArr.length > 0
                                      const isPartial = keptCnt > 0 && keptCnt < wordsArr.length
                                      const isAllCut = keptCnt === 0

                                      return (
                                        <React.Fragment key={sent.sid}>
                                          {showDivider && (
                                            <div className="flex items-center gap-2 pt-1.5 pb-0.5 text-[11px] font-semibold text-[var(--ink-muted)]">
                                              <div className="h-px flex-1 bg-[var(--border)]" />
                                              <span className={sent.region === 'inside' ? 'text-emerald-400' : 'text-[var(--ink-muted)]'}>
                                                {sent.region === 'before'
                                                  ? 'Trimmed Before Start (click to restore)'
                                                  : sent.region === 'inside'
                                                  ? 'Short Script (crossed-out = cut)'
                                                  : 'Trimmed After End (click to extend)'}
                                              </span>
                                              <div className="h-px flex-1 bg-[var(--border)]" />
                                            </div>
                                          )}

                                          <div
                                            className={cn(
                                              'group flex items-start gap-2 rounded-[7px] border-l-2 px-2.5 py-1.5 transition-colors',
                                              isAllKept
                                                ? 'border-l-emerald-400 bg-[var(--bg)] border border-[var(--border)]'
                                                : isPartial
                                                ? 'border-l-amber-400 bg-[var(--bg)] border border-amber-500/30'
                                                : 'border-l-transparent bg-[var(--surface)]/50 border border-transparent hover:border-[var(--border)]'
                                            )}
                                          >
                                            {/* Left gutter: Sentence Cut/Restore Pill + Timestamp */}
                                            <div className="flex shrink-0 flex-col items-start gap-0.5 pt-0.5 w-[72px]">
                                              <div className="flex items-center gap-1">
                                                <button
                                                  type="button"
                                                  onClick={() => toggleSentenceKept(sent, isAllKept ? false : true)}
                                                  title={isAllKept ? 'Cut entire sentence' : isPartial ? 'Restore all words in this sentence' : 'Restore entire sentence'}
                                                  className={cn(
                                                    'rounded px-1.5 py-0.5 text-[11px] font-semibold  cursor-pointer transition-colors',
                                                    isAllKept
                                                      ? 'bg-emerald-500/20 text-emerald-300 hover:bg-red-500/25 hover:text-red-300'
                                                      : isPartial
                                                      ? 'bg-amber-500/20 text-amber-300 hover:bg-emerald-500/25 hover:text-emerald-300'
                                                      : 'bg-[var(--surface-active)] text-[var(--ink-muted)] hover:bg-emerald-500/20 hover:text-emerald-300'
                                                  )}
                                                >
                                                  {isAllKept ? 'Keep' : isPartial ? `${keptCnt}/${wordsArr.length}` : 'Cut'}
                                                </button>
                                                {isPartial && (
                                                  <button
                                                    type="button"
                                                    onClick={() => toggleSentenceKept(sent, false)}
                                                    title="Cut entire sentence"
                                                    className="rounded p-0.5 text-[var(--ink-muted)] hover:bg-red-500/20 hover:text-red-300 cursor-pointer"
                                                  >
                                                    <X className="h-2.5 w-2.5" />
                                                  </button>
                                                )}
                                              </div>
                                              <span className="font-mono-ui text-[11px] text-[var(--ink-muted)]">
                                                {fmtDur(sent.start)} · {sent.dur}s
                                              </span>
                                            </div>

                                            {/* Interactive Word Tokens (click any word or Shift-click a range!) */}
                                            <div className="flex-1 flex flex-wrap items-baseline gap-x-1 gap-y-0.5 text-[13px] leading-relaxed select-none">
                                              {wordsArr.map((w) => {
                                                const wKept = keptWidSet.has(w.wid)
                                                return (
                                                  <button
                                                    key={w.wid}
                                                    type="button"
                                                    onClick={(e) => toggleWordKept(w.wid, e.shiftKey)}
                                                    title={`${wKept ? 'Click to cut' : 'Click to restore'} "${w.word}" (${fmtDur(w.start)}) · Shift-click for range`}
                                                    className={cn(
                                                      'rounded-[3px] px-0.5 py-0 transition-colors cursor-pointer text-left',
                                                      wKept
                                                        ? 'text-[var(--ink)] hover:bg-red-500/20 hover:text-red-200 hover:line-through'
                                                        : 'text-[var(--ink-muted)]/60 line-through decoration-red-400/60 hover:bg-emerald-500/20 hover:text-emerald-200 hover:no-underline'
                                                    )}
                                                  >
                                                    {w.word}
                                                  </button>
                                                )
                                              })}
                                            </div>
                                          </div>
                                        </React.Fragment>
                                      )
                                    })}
                                  </div>

                                  {/* Load Later Context Button */}
                                  {showContextLines && scriptEditorData.has_more_after && (
                                    <button
                                      type="button"
                                      disabled={loadingScriptEditor}
                                      onClick={() => loadScriptEditor(scriptPadBefore, scriptPadAfter + 15, true)}
                                      className="w-full rounded-[7px] border border-dashed border-[var(--border-strong)] bg-[var(--surface)] py-1.5 text-[12px] font-medium text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:border-[var(--ink-secondary)] cursor-pointer"
                                    >
                                      {loadingScriptEditor ? 'Loading later sentences…' : '↓ Load 15 later sentences from source transcript'}
                                    </button>
                                  )}
                                </div>
                              )
                            })()
                          ) : editingCaptions ? (
                            <div className="space-y-2.5 rounded-[8px] border border-sky-500/30 bg-[var(--surface-subtle)] p-3">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="text-[12px] text-[var(--ink-secondary)]">
                                  Click a word to fix it, or clear it to remove it. The timing stays the same.
                                </span>
                                <div className="flex items-center gap-1.5">
                                  <input
                                    value={findText}
                                    onChange={(e) => setFindText(e.target.value)}
                                    placeholder="Find word…"
                                    className="h-7 w-28 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[12px]"
                                  />
                                  <input
                                    value={replaceText}
                                    onChange={(e) => setReplaceText(e.target.value)}
                                    onKeyDown={(e) => e.key === 'Enter' && applyCaptionFindReplace()}
                                    placeholder="Replace with…"
                                    className="h-7 w-28 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[12px]"
                                  />
                                  <button
                                    type="button"
                                    onClick={applyCaptionFindReplace}
                                    className="h-7 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[12px] hover:text-[var(--ink)] cursor-pointer"
                                  >
                                    Replace all
                                  </button>
                                </div>
                              </div>

                              <div className="max-h-44 overflow-y-auto rounded-[7px] border border-[var(--border)] bg-[var(--bg)] p-2 flex flex-wrap gap-1">
                                {captionDraftWords.map((w, idx) =>
                                  editingWordIdx === idx ? (
                                    <input
                                      key={idx}
                                      autoFocus
                                      value={w.word}
                                      onChange={(e) => {
                                        const val = e.target.value
                                        setCaptionDraftWords((prev) =>
                                          prev.map((item, j) => (j === idx ? { ...item, word: val } : item))
                                        )
                                      }}
                                      onBlur={() => setEditingWordIdx(-1)}
                                      onKeyDown={(e) => {
                                        if (e.key === 'Enter' || e.key === 'Escape') setEditingWordIdx(-1)
                                        if (e.key === 'Tab') {
                                          e.preventDefault()
                                          setEditingWordIdx(Math.min(captionDraftWords.length - 1, idx + 1))
                                        }
                                      }}
                                      style={{ width: `${Math.max(4, (w.word || '').length + 2)}ch` }}
                                      className="rounded border border-sky-400 bg-sky-500/15 px-1.5 py-0.5 text-[13px] text-[var(--ink)] focus:outline-none"
                                    />
                                  ) : (
                                    <button
                                      key={idx}
                                      type="button"
                                      onClick={() => setEditingWordIdx(idx)}
                                      title={`${w.start.toFixed(2)}s – ${w.end.toFixed(2)}s (click to edit)`}
                                      className={cn(
                                        'rounded px-1.5 py-0.5 text-[13px] transition-colors cursor-pointer',
                                        !String(w.word || '').trim()
                                          ? 'line-through bg-red-500/15 text-red-400'
                                          : 'bg-[var(--surface)] text-[var(--ink)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)] border border-transparent hover:border-[var(--ink-secondary)]'
                                      )}
                                    >
                                      {String(w.word || '').trim() || '[deleted]'}
                                    </button>
                                  )
                                )}
                              </div>

                              <div className="flex flex-wrap items-center justify-end gap-2">
                                <button
                                  type="button"
                                  onClick={() => setEditingCaptions(false)}
                                  className="rounded-[7px] border border-[var(--border-strong)] px-2.5 py-1 text-[13px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
                                >
                                  Cancel
                                </button>
                                <button
                                  type="button"
                                  disabled={savingCaptions}
                                  onClick={() => saveCaptionWords(false)}
                                  className="rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 py-1 text-[13px] hover:text-[var(--ink)] disabled:opacity-45 cursor-pointer"
                                >
                                  Save words
                                </button>
                                <button
                                  type="button"
                                  disabled={savingCaptions || selectedJob.status === 'rendering'}
                                  onClick={() => saveCaptionWords(true)}
                                  className="flex items-center gap-1.5 rounded-[7px] bg-[var(--cta-bg)] text-[var(--cta-ink)] px-3 py-1 text-[13px] font-medium hover:bg-[var(--cta-hover)] disabled:opacity-45 cursor-pointer"
                                >
                                  {savingCaptions ? <Loader2 className="h-3 w-3 animate-spin" /> : <Sparkles className="h-3 w-3" />}
                                  <span>Save and update the captions</span>
                                </button>
                              </div>
                            </div>
                          ) : showRedlineDiff && (selectedJob.spec?.redline?.tokens || []).length > 0 ? (
                            <p className="max-h-28 overflow-y-auto rounded-[7px] bg-[var(--surface-subtle)] p-2.5 text-[13px] leading-relaxed">
                              {selectedJob.spec.redline.tokens.map((tk, idx) =>
                                tk.kept ? (
                                  <span key={idx} className="text-[var(--ink-secondary)]">{tk.word} </span>
                                ) : (
                                  <span
                                    key={idx}
                                    title={`Trimmed (${tk.reason || 'filler'})`}
                                    className="line-through text-red-400/75 bg-red-500/10 rounded px-0.5 mr-0.5"
                                  >
                                    {tk.word}
                                  </span>
                                )
                              )}
                            </p>
                          ) : (selectedJob.spec?.words || []).length > 0 ? (
                            <p
                              onClick={openCaptionEditor}
                              title="Live burned captions — click anywhere to edit typos"
                              className="max-h-32 overflow-y-auto rounded-[7px] bg-[var(--surface-subtle)] p-2.5 text-[13px] leading-relaxed text-[var(--ink-secondary)] border border-transparent hover:border-sky-400/35 cursor-pointer"
                            >
                              {(selectedJob.spec?.words || []).map((w) => w.word).join(' ')}
                            </p>
                          ) : null}
                        </div>
                      )}

                      {/* Hidden multi-media asset picker for Visual Beats & Suggested Visual Aid Slots */}
                      <input
                        ref={beatAssetPickerRef}
                        type="file"
                        accept=".png,.jpg,.jpeg,.webp,.mp4,.mov,.m4v,.webm,.mkv"
                        className="hidden"
                        onChange={(e) => {
                          const f = e.target.files?.[0]
                          if (f) handleBeatAssetFilePicked(f)
                          e.target.value = ''
                        }}
                      />

                      <NameQuestions key={selectedJob.id} names={namesOf[selectedJob.id]} onAnswer={answerName} />

                      {/* Timed Visual Beats & External Video/Image Inserts */}
                      <div id="short-graphics" className="scroll-mt-3 surface-card rounded-[11px] p-4 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <h3 className="text-[13px] font-semibold">Graphics, pictures and video</h3>
                            <p className="text-[12px] text-[var(--ink-muted)]">
                              Drag a card between two others to move it. Its times adjust.
                            </p>
                            {factCheck.held > 0 && (
                              <p className="mt-1 text-[13px] font-medium text-amber-300">
                                {heldText(selectedJob, factCheck.held, dirtyMap[selectedJob.id])}
                              </p>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            {(selectedJob.spec?.beats || []).length > 1 && (
                              <>
                                <button
                                  type="button"
                                  onClick={handleSortBeatsByTime}
                                  title="Sort all beats chronologically by start time"
                                  className={cn(
                                    'flex items-center gap-1 rounded-[7px] border px-2 py-1 text-[12px] cursor-pointer transition-colors',
                                    hasBeatOrderOrOverlapIssues(selectedJob.spec?.beats || [])
                                      ? 'border-[var(--ink-secondary)] bg-[var(--surface-active)] text-[var(--ink)] font-medium'
                                      : 'border-[var(--border-strong)] bg-[var(--surface-subtle)] text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                                  )}
                                >
                                  <ArrowUpDown className="h-3 w-3" />
                                  <span>Sort</span>
                                </button>
                                <button
                                  type="button"
                                  onClick={handleSnapAllBeats}
                                  title="Snap every beat end-to-end so each start matches the previous beat's end"
                                  className="flex items-center gap-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 py-1 text-[12px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
                                >
                                  <Sparkles className="h-3 w-3" />
                                  <span>Close gaps</span>
                                </button>
                              </>
                            )}
                            <button
                              type="button"
                              onClick={() => addBeat('motion')}
                              className="flex items-center gap-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 py-1 text-[13px] hover:text-[var(--ink)] cursor-pointer"
                            >
                              <Plus className="h-3 w-3" />
                              <span>Motion Graphic</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => addBeat('image')}
                              className="flex items-center gap-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 py-1 text-[13px] text-[var(--ink)] hover:bg-[var(--surface-hover)] cursor-pointer"
                            >
                              <ImageIcon className="h-3 w-3" />
                              <span>+ Image / Chart</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => addBeat('video')}
                              className="flex items-center gap-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 py-1 text-[13px] text-[var(--ink)] hover:bg-[var(--surface-hover)] cursor-pointer"
                            >
                              <Film className="h-3 w-3" />
                              <span>+ Video Insert</span>
                            </button>
                          </div>
                        </div>

                        {(selectedJob.spec?.beats || []).length === 0 ? (
                          <div className="rounded-[8px] border border-dashed border-[var(--border-strong)] p-4 text-center text-[13px] text-[var(--ink-muted)]">
                            Nothing here yet. Add a graphic, picture or video above.
                          </div>
                        ) : (
                          <div
                            className="space-y-1"
                            onDragLeave={(e) => {
                              if (!e.currentTarget.contains(e.relatedTarget)) {
                                setDropSlotIdx(null)
                              }
                            }}
                          >
                            {(() => {
                              const beatsList = selectedJob.spec?.beats || []
                              const renderDropSlot = (slotIdx) => {
                                const isDragging = draggingBeatIdx !== null
                                const isNoOp =
                                  draggingBeatIdx === slotIdx || draggingBeatIdx === slotIdx - 1
                                const isHot = isDragging && !isNoOp && dropSlotIdx === slotIdx
                                const prevB = slotIdx > 0 ? beatsList[slotIdx - 1] : null
                                const nextB = slotIdx < beatsList.length ? beatsList[slotIdx] : null
                                const snapHint =
                                  prevB && nextB
                                    ? `Drop to snap between ${prevB.end}s and ${nextB.start}s`
                                    : nextB
                                      ? `Drop to snap before ${nextB.start}s`
                                      : prevB
                                        ? `Drop to snap after ${prevB.end}s`
                                        : 'Drop here'
                                return (
                                  <div
                                    key={`drop-slot-${slotIdx}`}
                                    onDragOver={(e) => {
                                      if (!isDragging || isNoOp) return
                                      e.preventDefault()
                                      e.dataTransfer.dropEffect = 'move'
                                      if (dropSlotIdx !== slotIdx) setDropSlotIdx(slotIdx)
                                    }}
                                    onDrop={(e) => {
                                      e.preventDefault()
                                      if (isDragging && !isNoOp) {
                                        handleMoveBeatWithSnap(draggingBeatIdx, slotIdx)
                                      } else {
                                        setDraggingBeatIdx(null)
                                        setDropSlotIdx(null)
                                      }
                                    }}
                                    className={cn(
                                      'flex items-center justify-center rounded-[6px] transition-all',
                                      isHot
                                        ? 'h-8 border-2 border-dashed border-amber-400 bg-amber-500/18 text-[12px] font-semibold text-amber-200 my-1'
                                        : isDragging && !isNoOp
                                          ? 'h-3.5 border border-dashed border-amber-400/30 bg-amber-500/5'
                                          : 'h-1.5'
                                    )}
                                  >
                                    {isHot ? <span>{snapHint}</span> : null}
                                  </div>
                                )
                              }

                              return (
                                <>
                                  {renderDropSlot(0)}
                                  {beatsList.map((b, idx) => {
                                    const isBeingDragged = draggingBeatIdx === idx
                                    const isRecent = recentBeatId && b.id === recentBeatId
                                    return (
                                      <React.Fragment key={b.id || idx}>
                                        <div
                                          draggable
                                          onDragStart={(e) => {
                                            if (e.target.closest('input, select, textarea, button')) {
                                              e.preventDefault()
                                              return
                                            }
                                            setDraggingBeatIdx(idx)
                                            e.dataTransfer.effectAllowed = 'move'
                                            try {
                                              e.dataTransfer.setData('text/plain', String(idx))
                                            } catch {}
                                          }}
                                          onDragEnd={() => {
                                            setDraggingBeatIdx(null)
                                            setDropSlotIdx(null)
                                          }}
                                          onDragOver={(e) => {
                                            if (draggingBeatIdx === null || draggingBeatIdx === idx) return
                                            e.preventDefault()
                                            e.dataTransfer.dropEffect = 'move'
                                            const rect = e.currentTarget.getBoundingClientRect()
                                            const inTopHalf = e.clientY - rect.top < rect.height / 2
                                            const nextSlot = inTopHalf ? idx : idx + 1
                                            if (nextSlot !== draggingBeatIdx && nextSlot !== draggingBeatIdx + 1) {
                                              if (dropSlotIdx !== nextSlot) setDropSlotIdx(nextSlot)
                                            }
                                          }}
                                          onDrop={(e) => {
                                            e.preventDefault()
                                            if (draggingBeatIdx === null || draggingBeatIdx === idx) {
                                              setDraggingBeatIdx(null)
                                              setDropSlotIdx(null)
                                              return
                                            }
                                            const rect = e.currentTarget.getBoundingClientRect()
                                            const inTopHalf = e.clientY - rect.top < rect.height / 2
                                            const targetSlot = inTopHalf ? idx : idx + 1
                                            if (targetSlot !== draggingBeatIdx && targetSlot !== draggingBeatIdx + 1) {
                                              handleMoveBeatWithSnap(draggingBeatIdx, targetSlot)
                                            } else {
                                              setDraggingBeatIdx(null)
                                              setDropSlotIdx(null)
                                            }
                                          }}
                                          className={cn(
                                            'rounded-[8px] border bg-[var(--surface-subtle)] p-3 space-y-2 transition-all',
                                            isBeingDragged
                                              ? 'opacity-45 border-amber-400/70 scale-[0.99]'
                                              : isRecent
                                                ? 'border-emerald-400/70 ring-1 ring-emerald-400/30'
                                                : 'border-[var(--border)] hover:border-[var(--border-strong)]'
                                          )}
                                        >
                                          <div className="flex flex-wrap items-center justify-between gap-2">
                                            <div className="flex flex-wrap items-center gap-2">
                                              <span
                                                title="Drag between any two cards to reorder & snap timestamps"
                                                className="flex h-6 w-5 items-center justify-center rounded text-[var(--ink-muted)] hover:bg-[var(--surface)] hover:text-amber-300 cursor-grab active:cursor-grabbing"
                                              >
                                                <GripVertical className="h-3.5 w-3.5" />
                                              </span>
                                              <span
                                                className={cn(
                                                  'rounded px-1.5 py-0.5 text-[12px] font-semibold uppercase',
                                                  b.kind === 'video'
                                                    ? 'bg-amber-500/15 text-amber-400'
                                                    : b.kind === 'image'
                                                      ? 'bg-emerald-500/15 text-emerald-400'
                                                      : 'bg-blue-500/15 text-blue-400'
                                                )}
                                              >
                                                {b.kind === 'video' ? 'Video' : b.kind === 'image' ? 'Picture' : b.kind === 'camera' ? 'You on camera' : 'Graphic'}
                                              </span>
                                              <div className="flex items-center gap-1 font-mono-ui text-[12px]">
                                                <input
                                                  type="number"
                                                  step="0.5"
                                                  value={b.start ?? 0}
                                                  onChange={(e) => updateBeat(idx, { start: parseFloat(e.target.value) || 0 })}
                                                  className="w-14 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-1.5 py-0.5 text-center"
                                                />
                                                <span className="text-[var(--ink-muted)]">to</span>
                                                <input
                                                  type="number"
                                                  step="0.5"
                                                  value={b.end ?? 5}
                                                  onChange={(e) => updateBeat(idx, { end: parseFloat(e.target.value) || 5 })}
                                                  className="w-14 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-1.5 py-0.5 text-center"
                                                />
                                                <span className="text-[var(--ink-muted)]">s</span>
                                              </div>
                                              {isRecent && (
                                                <span className="rounded-full border border-emerald-400/40 bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
                                                  Drag between cards to snap
                                                </span>
                                              )}
                                              {b.trigger_phrase && (
                                                <span
                                                  title={b.trigger_matched ? 'Lands on the exact word' : 'Timing is a best guess'}
                                                  className={cn(
                                                    'rounded px-1.5 py-0.5 text-[12px] truncate max-w-[180px]',
                                                    b.trigger_matched
                                                      ? 'bg-emerald-500/15 text-emerald-400'
                                                      : 'bg-[var(--surface)] text-[var(--ink-muted)]'
                                                  )}
                                                >
                                                  “{b.trigger_phrase}”
                                                </span>
                                              )}
                                            </div>
                                            <div className="flex items-center gap-1">
                                              {b.taken_off && <Button size="sm" onClick={() => updateBeat(idx, { kind: 'motion', taken_off: undefined })}>Put the graphic back</Button>}
                                              {beatsList.length > 1 && (
                                                <>
                                                  <button
                                                    type="button"
                                                    disabled={idx === 0}
                                                    onClick={() => handleMoveBeatWithSnap(idx, idx - 1)}
                                                    title="Move up & snap timestamps"
                                                    className="flex h-6 w-6 items-center justify-center rounded border border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink-muted)] hover:text-[var(--ink)] disabled:opacity-30 cursor-pointer disabled:cursor-not-allowed"
                                                  >
                                                    <ChevronUp className="h-3.5 w-3.5" />
                                                  </button>
                                                  <button
                                                    type="button"
                                                    disabled={idx === beatsList.length - 1}
                                                    onClick={() => handleMoveBeatWithSnap(idx, idx + 2)}
                                                    title="Move down & snap timestamps"
                                                    className="flex h-6 w-6 items-center justify-center rounded border border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink-muted)] hover:text-[var(--ink)] disabled:opacity-30 cursor-pointer disabled:cursor-not-allowed"
                                                  >
                                                    <ChevronDown className="h-3.5 w-3.5" />
                                                  </button>
                                                </>
                                              )}
                                              <button
                                                type="button"
                                                onClick={() => removeBeat(idx)}
                                                title="Remove beat"
                                                className="ml-0.5 flex h-6 w-6 items-center justify-center text-[var(--ink-muted)] hover:text-[var(--brand)] cursor-pointer"
                                              >
                                                <Trash2 className="h-3.5 w-3.5" />
                                              </button>
                                            </div>
                                          </div>

                                {b.kind === 'video' ? (
                                  <div className="flex flex-wrap items-center gap-2">
                                    <button
                                      type="button"
                                      disabled={uploadingBeatAsset}
                                      onClick={() => triggerBeatAssetUpload({ mode: 'beat', idx })}
                                      className="flex h-7 shrink-0 items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[12px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] cursor-pointer disabled:opacity-50"
                                    >
                                      <Upload className="h-3 w-3" />
                                      <span>Pick Video</span>
                                    </button>
                                    <input
                                      value={b.video_path || ''}
                                      onChange={(e) => updateBeat(idx, { video_path: e.target.value })}
                                      placeholder="/path/to/davinci_graphic_or_broll.mp4"
                                      className="h-7 min-w-[180px] flex-1 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[13px]"
                                    />
                                    <select
                                      value={b.fit || 'contain'}
                                      onChange={(e) => updateBeat(idx, { fit: e.target.value })}
                                      title="Frame fit"
                                      className="h-7 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[12px]"
                                    >
                                      <option value="contain">Contain</option>
                                      <option value="cover">Fill</option>
                                    </select>
                                    <select
                                      value={b.audio_mode || 'broll_muted'}
                                      onChange={(e) => updateBeat(idx, { audio_mode: e.target.value })}
                                      className="h-7 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[12px]"
                                    >
                                      <option value="broll_muted">Muted</option>
                                      <option value="featured_clip">Its own sound</option>
                                      <option value="ducked">Quieter</option>
                                    </select>
                                  </div>
                                ) : b.kind === 'image' ? (
                                  <div className="flex flex-wrap items-center gap-2">
                                    {b.preview_url && (
                                      <img
                                        src={b.preview_url}
                                        alt={b.source_label || 'Custom image'}
                                        className="h-9 w-9 shrink-0 rounded border border-[var(--border)] bg-[#050B2F] object-cover"
                                      />
                                    )}
                                    <button
                                      type="button"
                                      disabled={uploadingBeatAsset}
                                      onClick={() => triggerBeatAssetUpload({ mode: 'beat', idx })}
                                      className="flex h-7 shrink-0 items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[12px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] cursor-pointer disabled:opacity-50"
                                    >
                                      <Upload className="h-3 w-3" />
                                      <span>Pick Image</span>
                                    </button>
                                    <input
                                      value={b.image_path || ''}
                                      onChange={(e) => updateBeat(idx, { image_path: e.target.value })}
                                      placeholder="/path/to/chart_or_filing_screenshot.png"
                                      className="h-7 min-w-[180px] flex-1 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[13px]"
                                    />
                                    <select
                                      value={b.fit || 'contain'}
                                      onChange={(e) => updateBeat(idx, { fit: e.target.value })}
                                      title="Frame fit"
                                      className="h-7 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[12px]"
                                    >
                                      <option value="contain">Contain</option>
                                      <option value="cover">Fill</option>
                                    </select>
                                  </div>
                                ) : b.kind === 'camera' ? (
                                  <p className="text-[13px] text-[var(--ink-secondary)]">This graphic was taken off, so you fill the screen here.</p>
                                ) : (
                                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                                    <select
                                      value={b.template || 'short_stat_punch'}
                                      onChange={(e) => updateBeat(idx, { template: e.target.value })}
                                      className="h-7 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[13px]"
                                    >
                                      {BEAT_TEMPLATES.map((bt) => (
                                        <option key={bt.id} value={bt.id}>{bt.label}</option>
                                      ))}
                                    </select>
                                    {SHORT_BEAT_VARIANTS[b.template || 'short_stat_punch'] && (
                                      <select
                                        value={b.props?.variant || ''}
                                        onChange={(e) => {
                                          const nextProps = { ...(b.props || {}) }
                                          if (e.target.value) nextProps.variant = e.target.value
                                          else delete nextProps.variant
                                          updateBeat(idx, { props: nextProps })
                                        }}
                                        title="Visual Variant"
                                        className="h-7 rounded border border-amber-500/35 bg-[var(--surface)] px-2 text-[12px] text-amber-200"
                                      >
                                        {SHORT_BEAT_VARIANTS[b.template || 'short_stat_punch'].map((sv) => (
                                          <option key={sv.id || 'default'} value={sv.id}>{sv.label}</option>
                                        ))}
                                      </select>
                                    )}
                                    {(b.template === 'short_stock_trace' || b.template === 'short_drawdown_chart') ? (
                                      <input
                                        value={b.props?.ticker || ''}
                                        onChange={(e) => updateBeat(idx, { props: { ...(b.props || {}), ticker: e.target.value.toUpperCase() } }, true)}
                                        placeholder="Ticker (e.g. HOOD)"
                                        className="h-7 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[13px]"
                                      />
                                    ) : ['short_stat_punch', 'short_metric_counter'].includes(b.template || 'short_stat_punch') && (
                                      <MetricInput
                                        key={`${selectedJob.id}:${b.id || idx}`}
                                        props={b.props || {}}
                                        onChange={(props) => updateBeat(idx, { props }, true)}
                                      />
                                    )}
                                    {(CARD_FIGURES[b.template] || []).map(([field, hint]) => (
                                      <input
                                        key={field}
                                        value={b.props?.[field] || ''}
                                        aria-label={hint}
                                        placeholder={hint}
                                        onChange={(e) => {
                                          const next = { ...(b.props || {}), [field]: e.target.value }
                                          // New counts decide which way it goes, so an old "more" can't contradict them.
                                          if (b.template === 'short_company_slice') Object.assign(next, { change: '', direction: '' })
                                          updateBeat(idx, { props: next }, true)
                                        }}
                                        className="h-7 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[13px]"
                                      />
                                    ))}
                                    {(() => {
                                      // Edit the line this card draws, not a field it ignores.
                                      const isQuote = b.template === 'short_quote_card'
                                      if (CARD_FIGURES[b.template]) {
                                        return (
                                          <input
                                            value={b.props?.title || ''}
                                            onChange={(e) => updateBeat(idx, { props: { ...(b.props || {}), title: e.target.value } }, true)}
                                            placeholder="Headline"
                                            aria-label="Headline"
                                            className="h-7 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[13px]"
                                          />
                                        )
                                      }
                                      return (
                                        <input
                                          value={(isQuote ? b.props?.quote : b.props?.label || b.props?.headline) || ''}
                                          onChange={(e) =>
                                            updateBeat(idx, {
                                              props: {
                                                ...(b.props || {}),
                                                ...(isQuote ? { quote: e.target.value } : { label: e.target.value, headline: e.target.value }),
                                              },
                                            }, true)
                                          }
                                          placeholder={isQuote ? 'Quote, word for word' : 'Short caption / subtitle'}
                                          className="h-7 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[13px]"
                                        />
                                      )
                                    })()}
                                  </div>
                                )}
                                          {factNote(
                                            beatKey(b, idx),
                                            b.props || {},
                                            (field, text) => updateBeat(idx, { props: withFieldText(b.props || {}, field, text) }, true),
                                            () => removeBeat(idx),
                                          )}
                                        </div>
                                        {renderDropSlot(idx + 1)}
                                      </React.Fragment>
                                    )
                                  })}
                                </>
                              )
                            })()}
                          </div>
                        )}
                      </div>

                      {(selectedJob.spec?.left_out_beats || []).length > 0 && (
                        <details className="surface-card rounded-[11px] p-3.5">
                          <summary className="cursor-pointer text-[13px] font-semibold">
                            Considered but left out ({selectedJob.spec.left_out_beats.length})
                          </summary>
                          <ul className="mt-2.5 space-y-2">
                            {selectedJob.spec.left_out_beats.map((item) => (
                              <li
                                key={item.id}
                                className="flex items-center justify-between gap-2.5 rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] p-2.5"
                              >
                                <div className="min-w-0 text-[13px]">
                                  <span className="font-mono-ui text-[12px] text-[var(--ink-muted)]">{item.beat.start}s</span>{' '}
                                  {item.beat.purpose || item.beat.trigger_phrase}
                                  <div className="text-[12px] text-[var(--ink-muted)]">{item.reason}</div>
                                </div>
                                <button
                                  type="button"
                                  onClick={() => addLeftOutBeat(item)}
                                  aria-label={`Add: ${item.beat.purpose || item.beat.trigger_phrase}`}
                                  className="h-7 shrink-0 rounded-[7px] border border-[var(--border-strong)] px-2.5 text-[12px] font-medium cursor-pointer"
                                >
                                  Add
                                </button>
                              </li>
                            ))}
                          </ul>
                        </details>
                      )}

                      {/* AI-Suggested Visual Aid Slots (Long-Form style optional visual callouts!) */}
                      {(selectedJob.spec?.suggested_slots || []).length > 0 && (
                        <div className="surface-card rounded-[11px] border border-emerald-500/25 p-4 space-y-2.5">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div>
                              <h3 className="text-[13px] font-semibold flex items-center gap-1.5 text-emerald-300">
                                <Sparkles className="h-3.5 w-3.5" />
                                <span>Places for a picture ({selectedJob.spec.suggested_slots.length})</span>
                              </h3>
                              <p className="text-[12px] text-[var(--ink-muted)]">
                                Moments the AI thinks need a visual. Drop in your own, or turn one into a graphic.
                              </p>
                            </div>
                          </div>

                          <div className="space-y-2">
                            {selectedJob.spec.suggested_slots.map((slot) => (
                              <div
                                key={slot.id}
                                className="flex flex-wrap items-start justify-between gap-2.5 rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] p-2.5"
                              >
                                <div className="min-w-0 flex-1 space-y-1">
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 font-mono-ui text-[12px] font-semibold text-emerald-300">
                                      {slot.start}s – {slot.end}s
                                    </span>
                                    <span className="text-[13px] font-semibold text-[var(--ink)]">{slot.title}</span>
                                    {slot.trigger_phrase && (
                                      <span className="rounded bg-[var(--surface)] px-1.5 py-0.5 text-[12px] text-[var(--ink-muted)] truncate max-w-[200px]">
                                        “{slot.trigger_phrase}”
                                      </span>
                                    )}
                                  </div>
                                  <div className="text-[12px] text-amber-200/90">
                                    Idea: {slot.asset_hint}
                                  </div>
                                  {slot.why && (
                                    <div className="text-[12px] text-[var(--ink-muted)]">{slot.why}</div>
                                  )}
                                </div>

                                <div className="flex shrink-0 items-center gap-1.5">
                                  <button
                                    type="button"
                                    disabled={uploadingBeatAsset}
                                    onClick={() => triggerBeatAssetUpload({ mode: 'slot', slot })}
                                    className="flex h-7 items-center gap-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[12px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] cursor-pointer disabled:opacity-50"
                                  >
                                    <Upload className="h-3 w-3" />
                                    <span>Add picture or video</span>
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => convertSlotToMotionBeat(slot)}
                                    className="flex h-7 items-center gap-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[12px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] cursor-pointer"
                                  >
                                    <Wand2 className="h-3 w-3" />
                                    <span>Make it a graphic</span>
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => dismissSuggestedSlot(slot.id)}
                                    title="Dismiss suggestion"
                                    className="flex h-7 w-7 items-center justify-center rounded-[7px] border border-[var(--border-strong)] text-[var(--ink-muted)] hover:text-[var(--brand)] cursor-pointer"
                                  >
                                    <X className="h-3 w-3" />
                                  </button>
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Research / Exact Script Notes (keeps unrounded stats exact across Re-Direct!) */}
                      <div className="surface-card rounded-[11px] p-3.5 space-y-1.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[13px] font-semibold text-[var(--ink-secondary)]">
                            Exact numbers and notes for the AI
                          </span>
                          <span className="text-[12px] text-[var(--ink-muted)]">
                            Saved as you type. Used the next time the AI edits it.
                          </span>
                        </div>
                        <textarea
                          rows={2}
                          value={selectedJob.spec?.research_notes || ''}
                          onChange={(e) => updateSpecField({ research_notes: e.target.value }, {}, 500)}
                          placeholder="Paste exact unrounded numbers (e.g. '5.8% vs 6%'), script lines, or research facts..."
                          className="w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 py-1.5 text-[13px] leading-relaxed placeholder:text-[var(--ink-muted)] resize-y"
                        />
                      </div>

                      {/* Optional 2s Chatterbox Voice Hook */}
                      <div className="surface-card rounded-[11px] p-4 space-y-2">
                        <div className="flex items-center justify-between">
                          <h3 className="text-[13px] font-semibold flex items-center gap-1.5">
                            <Mic className="h-3.5 w-3.5 text-amber-400" />
                            <span>Spoken opener in your AI voice</span>
                          </h3>
                          <span className="text-[12px] text-[var(--ink-muted)]">
                            {selectedJob.spec?.voice_hook?.wav_path ? 'Ready' : 'For a Short that starts too suddenly'}
                          </span>
                        </div>
                        <div className="flex gap-2">
                          <input
                            value={voiceHookText}
                            onChange={(e) => setVoiceHookText(e.target.value)}
                            placeholder="e.g. Here is the one SoFi number Wall Street completely missed."
                            className="h-8 flex-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px]"
                          />
                          <button
                            type="button"
                            disabled={!!busyMap.voiceHook}
                            onClick={runVoiceHook}
                            className="flex items-center gap-1.5 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-3 text-[13px] font-medium hover:bg-[var(--surface-hover)] disabled:opacity-45 cursor-pointer"
                          >
                            {busyMap.voiceHook ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Mic className="h-3.5 w-3.5" />}
                            <span>Make it</span>
                          </button>
                        </div>
                      </div>
                    </>
                  )}

                  {/* ===== TAB 2: 3-PLATFORM PACKAGING PACK ===== */}
                  {rightTab === 'packaging' && (
                    <div className="space-y-4">
                      <div className="surface-card rounded-[11px] p-4 flex flex-wrap items-center justify-between gap-3">
                        <div className="flex-1 min-w-[200px]">
                          <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">
                            Link to the full video (optional)
                          </label>
                          <input
                            value={longFormUrl}
                            onChange={(e) => setLongFormUrl(e.target.value)}
                            placeholder="https://youtu.be/..."
                            className="h-8 w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px]"
                          />
                        </div>
                        <button
                          type="button"
                          disabled={!!busyMap.packaging}
                          onClick={runPackagingPack}
                          className="mt-4 flex items-center gap-1.5 rounded-[7px] bg-[var(--cta-bg)] px-4 py-2 text-[13px] font-medium text-[var(--cta-ink)] hover:bg-[var(--cta-hover)] disabled:opacity-45 cursor-pointer"
                        >
                          {busyMap.packaging ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                          <span>{selectedJob.packaging?.youtube_shorts ? 'Write them again' : 'Write them with AI'}</span>
                        </button>
                      </div>

                      {/* Live Shorts Title Playbook Scorer */}
                      <div className="surface-card rounded-[11px] p-4 space-y-2">
                        <div className="flex items-center justify-between">
                          <span className="text-[13px] font-semibold">Score a title</span>
                          {customTitleScore && (
                            <span
                              className={cn(
                                'font-mono-ui rounded px-2 py-0.5 text-[12px] font-semibold',
                                customTitleScore.score >= 82
                                  ? 'bg-emerald-500/15 text-emerald-400'
                                  : customTitleScore.score >= 70
                                  ? 'bg-amber-500/15 text-amber-400'
                                  : 'bg-red-500/15 text-red-400'
                              )}
                            >
                              {customTitleScore.score}/100 ({customTitleScore.grade}) · {customTitleScore.chars} chars
                            </span>
                          )}
                        </div>
                        <div className="flex gap-2">
                          <input
                            value={customTitleInput}
                            onChange={(e) => setCustomTitleInput(e.target.value)}
                            placeholder="Test any Shorts title against Tevis's historical playbook…"
                            className="h-8 flex-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px]"
                          />
                          <button
                            type="button"
                            onClick={scoreCustomTitle}
                            className="rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-3 text-[13px] hover:bg-[var(--surface-hover)] cursor-pointer"
                          >
                            Score
                          </button>
                          <button
                            type="button"
                            onClick={() => copyText(customTitleInput, 'Shorts Title')}
                            className="rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 text-[13px] hover:bg-[var(--surface-hover)] cursor-pointer"
                          >
                            <Copy className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>

                      {selectedJob.packaging?.youtube_shorts && (
                        <>
                          {/* YouTube Shorts Card */}
                          <div className="surface-card rounded-[11px] p-4 space-y-3">
                            <div className="flex items-center justify-between">
                              <h3 className="text-[13px] font-semibold text-red-400">YouTube Shorts</h3>
                              <button
                                type="button"
                                onClick={() => copyText(ytDescDraft || selectedJob.packaging.youtube_shorts.description, 'YT Shorts Description')}
                                className="flex items-center gap-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 py-1 text-[12px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] cursor-pointer"
                              >
                                <Copy className="h-3 w-3" /> Copy description
                              </button>
                            </div>
                            <div className="space-y-1.5">
                              <div className="text-[12px] font-medium text-[var(--ink-muted)]">Titles</div>
                              {(selectedJob.packaging.youtube_shorts.titles || []).map((t, idx) => (
                                <div
                                  key={idx}
                                  className="flex items-center justify-between gap-2 rounded-[7px] border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2"
                                >
                                  <div className="min-w-0">
                                    <div className="text-[13px] font-medium">{t.title}</div>
                                    {t.why_it_works && (
                                      <div className="text-[12px] text-[var(--ink-muted)]">{t.why_it_works}</div>
                                    )}
                                  </div>
                                  <div className="flex items-center gap-2 shrink-0">
                                    <span className="font-mono-ui rounded bg-emerald-500/15 px-1.5 py-0.5 text-[12px] font-semibold text-emerald-400">
                                      {t.score}
                                    </span>
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setCustomTitleInput(t.title)
                                        copyText(t.title, 'YT Title')
                                      }}
                                      className="text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer"
                                    >
                                      <Copy className="h-3.5 w-3.5" />
                                    </button>
                                  </div>
                                </div>
                              ))}
                            </div>
                            <div className="space-y-1.5">
                              <div className="flex items-center justify-between">
                                <label className="text-[12px] font-medium text-[var(--ink-muted)]">
                                  YouTube description
                                </label>
                                <span className="font-mono-ui text-[12px] text-[var(--ink-muted)]">
                                  {(ytDescDraft || '').length} chars
                                </span>
                              </div>
                              <textarea
                                value={ytDescDraft}
                                onChange={(e) => setYtDescDraft(e.target.value)}
                                onBlur={() => {
                                  if (selectedJob.packaging?.youtube_shorts) {
                                    patchSelected({
                                      packaging: {
                                        ...selectedJob.packaging,
                                        youtube_shorts: {
                                          ...selectedJob.packaging.youtube_shorts,
                                          description: ytDescDraft,
                                        },
                                      },
                                    })
                                  }
                                }}
                                rows={4}
                                placeholder="YouTube Shorts description with hook, key stat, Subscribe CTA & #Shorts hashtags…"
                                className="w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] p-2.5 text-[13px] leading-relaxed text-[var(--ink)] focus:outline-none focus:border-red-400/60"
                              />
                            </div>
                            <div className="flex items-center justify-between gap-2 rounded-[7px] border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2 text-[13px]">
                              <span className="truncate">
                                <strong className="text-[var(--ink)]">Pinned comment:</strong>{' '}
                                <span className="text-[var(--ink-secondary)]">{selectedJob.packaging.youtube_shorts.pinned_comment}</span>
                              </span>
                              <button
                                type="button"
                                onClick={() => copyText(selectedJob.packaging.youtube_shorts.pinned_comment, 'Pinned Comment')}
                                className="shrink-0 text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer"
                              >
                                <Copy className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          </div>

                          {/* Instagram Reels Card */}
                          <div className="surface-card rounded-[11px] p-4 space-y-2.5">
                            <div className="flex items-center justify-between">
                              <h3 className="text-[13px] font-semibold text-pink-400">Instagram Reels</h3>
                              <button
                                type="button"
                                onClick={() => copyText(selectedJob.packaging.instagram_reels?.caption, 'IG Caption')}
                                className="flex items-center gap-1 text-[13px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
                              >
                                <Copy className="h-3 w-3" /> Copy caption
                              </button>
                            </div>
                            <pre className="whitespace-pre-wrap rounded-[7px] bg-[var(--surface-subtle)] p-2.5 text-[13px] text-[var(--ink-secondary)] font-sans">
                              {selectedJob.packaging.instagram_reels?.caption}
                            </pre>
                            <div className="text-[12px] text-[var(--ink-muted)]">
                              Instagram cover text:{' '}
                              <strong className="text-[var(--ink)]">{selectedJob.packaging.instagram_reels?.cover_headline}</strong>
                            </div>
                          </div>

                          {/* TikTok Card */}
                          <div className="surface-card rounded-[11px] p-4 space-y-2.5">
                            <div className="flex items-center justify-between">
                              <h3 className="text-[13px] font-semibold text-cyan-400">TikTok</h3>
                              <button
                                type="button"
                                onClick={() => copyText(selectedJob.packaging.tiktok?.caption, 'TikTok Caption')}
                                className="flex items-center gap-1 text-[13px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
                              >
                                <Copy className="h-3 w-3" /> Copy caption
                              </button>
                            </div>
                            <pre className="whitespace-pre-wrap rounded-[7px] bg-[var(--surface-subtle)] p-2.5 text-[13px] text-[var(--ink-secondary)] font-sans">
                              {selectedJob.packaging.tiktok?.caption}
                            </pre>
                            <div className="flex flex-wrap gap-1.5">
                              {(selectedJob.packaging.tiktok?.search_keywords || []).map((kw, i) => (
                                <span
                                  key={i}
                                  className="rounded-full bg-[var(--surface-subtle)] border border-[var(--border)] px-2 py-0.5 text-[12px] text-[var(--ink-secondary)]"
                                >
                                  {kw}
                                </span>
                              ))}
                            </div>
                          </div>
                        </>
                      )}
                    </div>
                  )}

                  {/* ===== TAB 3: 9:16 COVER STUDIO (IG 4:5 SAFE ZONE) ===== */}
                  {rightTab === 'cover' && (
                    <div className="space-y-4">
                      <div className="surface-card rounded-[11px] p-4 space-y-3">
                        <div className="flex items-center justify-between">
                          <div>
                            <h3 className="text-[13px] font-semibold">Cover picture</h3>
                            <p className="text-[12px] text-[var(--ink-muted)]">
                              Make a cover instantly for free, or have AI polish it.
                            </p>
                          </div>
                          {selectedJob.packaging?.cover?.audit && (
                            <span
                              className={cn(
                                'inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[12px] font-semibold',
                                selectedJob.packaging.cover.audit.ig_45_safe
                                  ? 'bg-emerald-500/15 text-emerald-400'
                                  : 'bg-red-500/15 text-red-400'
                              )}
                            >
                              <CheckCircle2 className="h-3 w-3" />
                              {selectedJob.packaging.cover.audit.ig_45_safe ? 'IG 4:5 Safe' : 'Check Safe Zone'}
                            </span>
                          )}
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                          <div>
                            <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">
                              Headline (2 to 4 words)
                            </label>
                            <input
                              value={covHeadline}
                              onChange={(e) => setCovHeadline(e.target.value)}
                              placeholder="WALL ST MISSED THIS"
                              className="h-8 w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px] uppercase font-semibold"
                            />
                          </div>
                          <div>
                            <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">
                              Small line above
                            </label>
                            <input
                              value={covKicker}
                              onChange={(e) => setCovKicker(e.target.value)}
                              placeholder="Q3 FEE SURGE"
                              className="h-8 w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px]"
                            />
                          </div>
                          <div>
                            <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">
                              Number badge (optional)
                            </label>
                            <input
                              value={covStatBadge}
                              onChange={(e) => setCovStatBadge(e.target.value)}
                              placeholder="+40% FEES"
                              className="h-8 w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px]"
                            />
                          </div>
                          <div>
                            <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">
                              Badge color
                            </label>
                            <select
                              value={covSentiment}
                              onChange={(e) => setCovSentiment(e.target.value)}
                              className="h-8 w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px]"
                            >
                              <option value="bull">Green</option>
                              <option value="bear">Red</option>
                              <option value="neutral">Gold</option>
                            </select>
                          </div>
                          <div>
                            <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">
                              Colors
                            </label>
                            <select
                              value={covPalette}
                              onChange={(e) => setCovPalette(e.target.value)}
                              className="h-8 w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px]"
                            >
                              {(sources.palettes.length
                                ? sources.palettes
                                : [{ id: 'royal_navy_gold', name: 'Royal Navy & Gold' }]
                              ).map((p) => (
                                <option key={p.id} value={p.id}>{p.name}</option>
                              ))}
                            </select>
                          </div>
                          <div>
                            <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">
                              Your photo
                            </label>
                            <select
                              value={covHeadshotId}
                              onChange={(e) => setCovHeadshotId(e.target.value)}
                              className="h-8 w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px]"
                            >
                              <option value="">Pick for me</option>
                              {sources.headshots.map((h) => (
                                <option key={h.id} value={h.id}>
                                  {h.label}{h.emotion ? ` (${h.emotion})` : ''}
                                </option>
                              ))}
                            </select>
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                          <label className="flex items-center gap-1.5 text-[13px] cursor-pointer select-none">
                            <input
                              type="checkbox"
                              checked={covSparkline}
                              onChange={(e) => setCovSparkline(e.target.checked)}
                              className="accent-emerald-500 cursor-pointer"
                            />
                            <span className="text-[var(--ink-secondary)]">Show the six-month price line</span>
                          </label>

                          <div className="flex items-center gap-2 flex-wrap">
                            <button
                              type="button"
                              disabled={!!busyMap.cover}
                              onClick={() => runCoverRender('cover916', { aiPolish: false })}
                              className="flex items-center gap-1.5 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-3.5 py-2 text-[13px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] disabled:opacity-45 cursor-pointer"
                            >
                              {busyMap.cover === 'local' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ImageIcon className="h-3.5 w-3.5" />}
                              <span>Make cover (free)</span>
                            </button>
                            <button
                              type="button"
                              disabled={!!busyMap.cover}
                              onClick={() => runCoverRender('cover916', { aiPolish: true })}
                              className="flex items-center gap-1.5 rounded-[7px] bg-[var(--cta-bg)] px-4 py-2 text-[13px] font-medium text-[var(--cta-ink)] hover:bg-[var(--cta-hover)] disabled:opacity-45 cursor-pointer"
                              title="AI makes a more cinematic cover from your headline and photo"
                            >
                              {busyMap.cover === 'ai' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                              <span>{busyMap.cover === 'ai' ? 'Polishing…' : 'Polish with AI'}</span>
                            </button>
                          </div>
                        </div>
                      </div>

                      {selectedJob.packaging?.cover?.cover_916_path && (
                        <div className="surface-card rounded-[11px] p-4 flex items-center justify-between gap-3 text-[13px]">
                          <div className="space-y-0.5">
                            <div className="font-medium text-emerald-400 flex items-center gap-1.5">
                              <Check className="h-3.5 w-3.5" />
                              Cover PNGs Saved (1080×1920 + 1080×1350 IG 4:5)
                            </div>
                            <div className="text-[12px] text-[var(--ink-muted)]">
                              Use the buttons on the left to see the <strong>cover</strong>, the <strong>Instagram cover</strong> or the <strong>guides</strong>.
                            </div>
                          </div>
                          <button
                            type="button"
                            onClick={revealOutput}
                            className="rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-3 py-1.5 text-[13px] hover:text-[var(--ink)] cursor-pointer shrink-0"
                          >
                            Show in Finder
                          </button>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </>
            )}
          </main>
        </div>
        </>
      )}
      {/* Finance Whisper Glossary Modal */}
      {showGlossaryModal && (
        <div
          onClick={() => setShowGlossaryModal(false)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="flex max-h-[85vh] w-full max-w-xl flex-col overflow-hidden rounded-[14px] border border-[var(--border-strong)] bg-[var(--surface)] shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[var(--border)] px-4 py-3">
              <div>
                <h3 className="text-[14px] font-semibold text-[var(--ink)]">Words it should know</h3>
                <p className="text-[12px] text-[var(--ink-muted)]">
                  Fixes tickers and names in the captions of your Shorts and long videos.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowGlossaryModal(false)}
                className="rounded-md p-1 text-[var(--ink-muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)] cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="border-b border-[var(--border)] bg-[var(--surface-subtle)] p-3 flex flex-wrap gap-2">
              <input
                value={newGlossCanon}
                onChange={(e) => setNewGlossCanon(e.target.value)}
                placeholder="Correct word (e.g. Nscale)"
                className="h-8 flex-1 min-w-[140px] rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 text-[13px]"
              />
              <input
                value={newGlossAliases}
                onChange={(e) => setNewGlossAliases(e.target.value)}
                placeholder="How it gets misheard, separated by commas (e.g. enscale, en scale)"
                className="h-8 flex-[1.6] min-w-[200px] rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 text-[13px]"
              />
              <button
                type="button"
                onClick={addGlossaryTerm}
                className="h-8 rounded-[7px] bg-[var(--cta-bg)] px-3 text-[13px] font-semibold text-[var(--cta-ink)] hover:bg-[var(--cta-hover)] cursor-pointer"
              >
                Add
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-3 space-y-1.5">
              {glossaryEntries.map((e) => (
                <div
                  key={e.canonical}
                  className="flex items-center justify-between gap-2 rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-1.5"
                >
                  <div className="min-w-0">
                    <span className="text-[13px] font-semibold text-[var(--ink)]">{e.canonical}</span>
                    {e.aliases?.length > 0 && (
                      <span className="ml-2 text-[12px] text-[var(--ink-muted)]">← {e.aliases.join(', ')}</span>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => removeGlossaryTerm(e.canonical)}
                    title={`Remove ${e.canonical}`}
                    className="rounded p-1 text-[var(--ink-muted)] hover:bg-red-500/15 hover:text-red-300 cursor-pointer"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* 9-Frame Contact Sheet & Visual Defect QA Modal */}
      {showVisualQaModal && selectedJob && (() => {
        const vqa = selectedJob.render_meta?.visual_qa || null
        const vIssues = Array.isArray(vqa?.issues) ? vqa.issues : []
        return (
          <div
            onClick={() => setShowVisualQaModal(false)}
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
          >
            <div
              onClick={(e) => e.stopPropagation()}
              className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-[14px] border border-[var(--border-strong)] bg-[var(--surface)] shadow-2xl"
            >
              <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] px-4 py-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <h3 className="text-[14px] font-semibold text-[var(--ink)]">Picture check</h3>
                    {vqa && (
                      <span className={cn(
                        'font-mono-ui text-[12px] font-semibold px-2 py-0.5 rounded-full border',
                        vqa.status === 'pass'
                          ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                          : vqa.status === 'fail'
                            ? 'border-red-500/40 bg-red-500/15 text-red-300'
                            : 'border-amber-500/40 bg-amber-500/15 text-amber-300'
                      )}>
                        {vqa.score}/100 · {vqa.status?.toUpperCase()}
                      </span>
                    )}
                    {vqa?.vision_used && (
                      <span className="font-mono-ui text-[12px] text-[var(--ink-muted)]">Vision: {vqa.vision_model}</span>
                    )}
                  </div>
                  <p className="text-[13px] text-[var(--ink-secondary)] mt-0.5 truncate">
                    {vqa?.summary || 'Samples 9 timestamps across intro, banner handoff, body beats & ending.'}
                  </p>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    disabled={runningVisualQa}
                    onClick={runVisualQaCheck}
                    className="h-7 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px] text-[var(--ink)] hover:bg-[var(--surface-hover)] disabled:opacity-45 cursor-pointer"
                  >
                    {runningVisualQa ? 'Checking…' : 'Check again'}
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowVisualQaModal(false)}
                    className="rounded-md p-1 text-[var(--ink-muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)] cursor-pointer"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
              </div>

              <div className="flex-1 overflow-y-auto p-4 grid grid-cols-1 lg:grid-cols-[1.35fr_1fr] gap-4">
                <div className="rounded-[10px] border border-[var(--border)] bg-[#050B20] overflow-hidden flex items-center justify-center">
                  {vqa?.contact_sheet_path ? (
                    <img
                      src={`/api/shorts/jobs/${selectedJob.id}/visual-qa/sheet?n=${visualQaNonce}&ts=${encodeURIComponent(vqa.checked_at || '')}`}
                      alt="9-frame contact sheet"
                      className="w-full h-auto block"
                    />
                  ) : (
                    <div className="p-8 text-[13px] text-[var(--ink-muted)]">Choose Check again to see the nine frames.</div>
                  )}
                </div>

                <div className="space-y-3">
                  <div className="flex items-center justify-between text-[13px] font-semibold text-[var(--ink)]">
                    <span>Found ({vIssues.length})</span>
                    {vqa && (
                      <span className={cn('font-mono-ui text-[12px]', vqa.audio_ok ? 'text-emerald-400' : 'text-red-400')}>
                        {vqa.audio_ok ? `Audio OK${vqa.mean_volume_db != null ? ` (${vqa.mean_volume_db} dB)` : ''}` : 'No sound'}
                      </span>
                    )}
                  </div>

                  {vIssues.length === 0 ? (
                    <div className="rounded-[9px] border border-emerald-500/35 bg-emerald-500/10 p-3 text-[13px] text-emerald-200">
                      Nothing wrong in the nine frames. The sound is fine too.
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {vIssues.map((it, idx) => (
                        <div
                          key={idx}
                          className={cn(
                            'rounded-[9px] border p-2.5 space-y-1 text-[13px]',
                            it.severity === 'fail'
                              ? 'border-red-500/40 bg-red-500/10'
                              : 'border-amber-500/40 bg-amber-500/10'
                          )}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono-ui text-[12px] font-semibold uppercase text-[var(--ink)]">
                              {it.timestamp || '0:00.0'} · {(it.category || 'visual').replace(/_/g, ' ')}
                            </span>
                            <span className={cn('font-mono-ui text-[12px] uppercase', it.severity === 'fail' ? 'text-red-300' : 'text-amber-300')}>
                              {it.severity}
                            </span>
                          </div>
                          <div className="text-[var(--ink)] leading-snug">{it.description}</div>
                          {it.fix && <div className="text-[12px] text-[var(--ink-secondary)]">Fix: {it.fix}</div>}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>
        )
      })()}

      {/* Reference Short Blueprints Modal (`rea-video`-style Viral Shorts Swipe Library) */}
      {showRefModal && (
        <div
          onClick={() => setShowRefModal(false)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="flex max-h-[88vh] w-full max-w-4xl flex-col overflow-hidden rounded-[14px] border border-[var(--border-strong)] bg-[var(--surface)] shadow-2xl"
          >
            <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] px-4 py-3">
              <div>
                <h3 className="text-[14px] font-semibold text-[var(--ink)]">Shorts you like</h3>
                <p className="text-[13px] text-[var(--ink-secondary)]">
                  Add a Short you like. ClipCutter studies its pace and opening, and can use it as a guide.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowRefModal(false)}
                className="rounded-md p-1 text-[var(--ink-muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)] cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Analyze Input Bar */}
            <div className="border-b border-[var(--border)] bg-[var(--surface-subtle)] p-3.5 space-y-2">
              <div className="grid grid-cols-1 md:grid-cols-[1.4fr_1fr_180px] gap-2">
                <input
                  value={refUrlInput}
                  onChange={(e) => setRefUrlInput(e.target.value)}
                  placeholder="Link from YouTube, Instagram or TikTok"
                  className="h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 text-[13px] text-[var(--ink)]"
                />
                <input
                  value={refPathInput}
                  onChange={(e) => setRefPathInput(e.target.value)}
                  placeholder="Or local .mp4/.mov path…"
                  className="h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 text-[13px] font-mono-ui text-[var(--ink)]"
                />
                <input
                  value={refTitleInput}
                  onChange={(e) => setRefTitleInput(e.target.value)}
                  placeholder="Optional label"
                  className="h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 text-[13px] text-[var(--ink)]"
                />
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-[12px] text-[var(--ink-muted)]">
                  Looks at the cuts, how fast they talk, and nine frames.
                </span>
                <button
                  type="button"
                  disabled={analyzingRef || (!refUrlInput.trim() && !refPathInput.trim())}
                  onClick={analyzeReferenceShort}
                  className="inline-flex items-center gap-1.5 h-8 rounded-[7px] bg-[var(--cta-bg)] px-3.5 text-[13px] font-semibold text-[var(--cta-ink)] hover:bg-[var(--cta-hover)] disabled:opacity-45 cursor-pointer"
                >
                  {analyzingRef ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                  <span>{analyzingRef ? 'Studying…' : 'Study this Short'}</span>
                </button>
              </div>
            </div>

            {/* Saved Blueprints List */}
            <div className="flex-1 overflow-y-auto p-4 space-y-3">
              {references.length === 0 ? (
                <div className="rounded-[10px] border border-dashed border-[var(--border-strong)] p-8 text-center text-[13px] text-[var(--ink-muted)]">
                  None yet. Paste a link above to add one.
                </div>
              ) : (
                references.map((ref) => {
                  const bp = ref.blueprint || {}
                  const sheetOpen = expandedRefSheetId === ref.id
                  return (
                    <div
                      key={ref.id}
                      className={cn(
                        'rounded-[10px] border p-3.5 space-y-2.5',
                        ref.active
                          ? 'border-amber-500/50 bg-amber-500/[0.06]'
                          : 'border-[var(--border)] bg-[var(--surface-subtle)]'
                      )}
                    >
                      <div className="flex items-start justify-between gap-3 flex-wrap">
                        <div className="min-w-0 space-y-1">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="text-[13px] font-semibold text-[var(--ink)]">{ref.title}</span>
                            {ref.active && (
                              <span className="font-mono-ui text-[12px] font-semibold px-2 py-0.5 rounded-full bg-amber-500/20 border border-amber-500/45 text-amber-300">
                                In use
                              </span>
                            )}
                            <span className="font-mono-ui text-[12px] px-1.5 py-0.5 rounded border border-[var(--border)] bg-[var(--surface)] text-[var(--ink-secondary)]">
                              {bp.hook_type || 'Reference'}
                            </span>
                          </div>
                          <div className="flex items-center gap-2.5 flex-wrap font-mono-ui text-[12px] text-[var(--ink-muted)]">
                            <span>{Math.round(ref.duration_sec || 0)}s</span>
                            <span>·</span>
                            <span>{bp.cut_count ?? 0} cuts ({bp.avg_shot_sec ?? 0}s avg shot)</span>
                            <span>·</span>
                            <span>{bp.cuts_first_5s ?? 0} cuts in first 5s</span>
                            {bp.words_per_min > 0 && <><span>·</span><span>{bp.words_per_min} WPM</span></>}
                            <span>·</span>
                            <span className="text-amber-300">Beat every ~{bp.beat_cadence_sec ?? 4.2}s</span>
                            <span>·</span>
                            <span>Layout: {bp.recommended_layout || 'presenter_cutout'}</span>
                          </div>
                        </div>

                        <div className="flex items-center gap-1.5 shrink-0">
                          {ref.has_sheet && (
                            <button
                              type="button"
                              onClick={() => setExpandedRefSheetId(sheetOpen ? null : ref.id)}
                              className="h-7 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[12px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
                            >
                              {sheetOpen ? 'Hide 9 Frames' : '9-Frame Sheet'}
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => toggleReferenceActive(ref)}
                            className={cn(
                              'h-7 rounded-[7px] border px-2.5 text-[12px] font-medium cursor-pointer',
                              ref.active
                                ? 'border-amber-500/45 bg-amber-500/20 text-amber-200 hover:bg-amber-500/30'
                                : 'border-emerald-500/40 bg-emerald-500/12 text-emerald-300 hover:bg-emerald-500/20'
                            )}
                          >
                            {ref.active ? 'Stop using' : 'Use as a guide'}
                          </button>
                          <button
                            type="button"
                            onClick={() => deleteReferenceItem(ref)}
                            title="Delete reference blueprint"
                            className="h-7 w-7 inline-flex items-center justify-center rounded-[7px] border border-[var(--border)] text-[var(--ink-muted)] hover:bg-red-500/15 hover:text-red-300 cursor-pointer"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>

                      {bp.opening_hook_text && (
                        <div className="rounded-[7px] border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1.5 text-[13px] text-[var(--ink-secondary)]">
                          <span className="font-mono-ui text-[12px] uppercase text-[var(--ink-muted)] mr-1.5">Opening:</span>
                          “{bp.opening_hook_text}”
                        </div>
                      )}

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-[13px]">
                        <div className="space-y-1">
                          <div className="text-[12px] font-semibold  text-[var(--ink-muted)]">Why people keep watching</div>
                          {(bp.why_it_retains || []).map((w, i) => (
                            <div key={i} className="text-[var(--ink-secondary)]">• {w}</div>
                          ))}
                        </div>
                        <div className="space-y-1">
                          <div className="text-[12px] font-semibold  text-[var(--ink-muted)]">Pacing</div>
                          {(bp.director_directives || []).map((d, i) => (
                            <div key={i} className="text-[var(--ink)]">→ {d}</div>
                          ))}
                        </div>
                      </div>

                      {sheetOpen && ref.has_sheet && (
                        <div className="rounded-[8px] border border-[var(--border)] bg-[#050B20] overflow-hidden">
                          <img
                            src={`/api/shorts/references/${ref.id}/sheet`}
                            alt={`Reference sheet ${ref.title}`}
                            className="w-full max-w-[680px] mx-auto block"
                          />
                        </div>
                      )}
                    </div>
                  )
                })
              )}
            </div>
          </div>
        </div>
      )}

      {/* ==================== IMPORT ALREADY-EDITED SHORT CHOICE MODAL ==================== */}
      {showImportEditedModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
          onClick={() => setShowImportEditedModal(false)}
        >
          <div
            className="w-full max-w-[540px] rounded-[14px] border border-[var(--border-strong)] bg-[var(--surface)] shadow-2xl overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-[var(--border)] px-5 py-3.5">
              <div>
                <div className="text-[14px] font-semibold text-[var(--ink)]">
                  Bring in a Short you already edited
                </div>
                <div className="text-[13px] text-[var(--ink-muted)] mt-0.5 truncate max-w-[440px]">
                  {compPath.split('/').pop() || compPath}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowImportEditedModal(false)}
                className="h-7 w-7 inline-flex items-center justify-center rounded-[7px] text-[var(--ink-muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)] cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="p-5 space-y-3.5">
              <div className="text-[13px] font-medium text-[var(--ink)]">
                Should the AI Producer cut this footage further?
              </div>

              <button
                type="button"
                onClick={() => setImportAllowAiCuts(false)}
                className={`w-full text-left rounded-[10px] border p-3.5 transition-colors cursor-pointer ${
                  !importAllowAiCuts
                    ? 'border-emerald-500/60 bg-emerald-500/10'
                    : 'border-[var(--border-strong)] bg-[var(--surface-subtle)] hover:bg-[var(--surface-hover)]'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[13px] font-semibold text-[var(--ink)]">
                    No, keep my cuts and add graphics
                  </span>
                  <span className="rounded-[4px] bg-emerald-500/20 px-1.5 py-0.5 text-[12px] font-mono-ui text-emerald-300">
                    Recommended
                  </span>
                </div>
                <div className="mt-1 text-[13px] text-[var(--ink-secondary)]">
                  Your edit stays exactly as it is. ClipCutter adds captions and graphics.
                </div>
              </button>

              <button
                type="button"
                onClick={() => setImportAllowAiCuts(true)}
                className={`w-full text-left rounded-[10px] border p-3.5 transition-colors cursor-pointer ${
                  importAllowAiCuts
                    ? 'border-[#E3AD5B]/70 bg-[#E3AD5B]/10'
                    : 'border-[var(--border-strong)] bg-[var(--surface-subtle)] hover:bg-[var(--surface-hover)]'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[13px] font-semibold text-[var(--ink)]">
                    Yes, let AI tighten it
                  </span>
                  <span className="rounded-[4px] bg-[var(--surface-hover)] px-1.5 py-0.5 text-[12px] font-mono-ui text-[var(--ink-muted)]">
                    Optional
                  </span>
                </div>
                <div className="mt-1 text-[13px] text-[var(--ink-secondary)]">
                  Removes pauses and filler words, then adds graphics. You can put them back any time.
                </div>
              </button>

              <label className="flex items-center gap-2.5 pt-1 text-[13px] text-[var(--ink-secondary)] cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={importAutoRender}
                  onChange={(e) => setImportAutoRender(e.target.checked)}
                  className="h-3.5 w-3.5 rounded accent-[#E3AD5B]"
                />
                <span>Make the video right away (leave this off to look it over first)</span>
              </label>
            </div>

            <div className="flex items-center justify-end gap-2 border-t border-[var(--border)] px-5 py-3 bg-[var(--surface-subtle)]">
              <button
                type="button"
                onClick={() => setShowImportEditedModal(false)}
                className="rounded-[7px] border border-[var(--border-strong)] px-3 py-1.5 text-[13px] font-medium text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => importEditedShortKeepCut({ allowAiCuts: importAllowAiCuts, autoRender: importAutoRender })}
                className="flex items-center gap-1.5 rounded-[7px] bg-[var(--cta-bg)] text-[var(--cta-ink)] px-4 py-1.5 text-[13px] font-semibold hover:bg-[var(--cta-hover)] cursor-pointer"
              >
                <Sparkles className="h-3.5 w-3.5" />
                <span>{importAutoRender ? 'Bring in and make video' : 'Bring in'}</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
