import React, { useState, useEffect, useRef, useCallback, useMemo } from 'react'
import {
  ArrowRight,
  Check,
  Copy,
  Download,
  ExternalLink,
  Eye,
  FlipHorizontal2,
  FolderOpen,
  Image as ImageIcon,
  ImagePlus,
  Layers,
  Loader2,
  Lock,
  Palette,
  RefreshCw,
  RotateCcw,
  Save,
  Send,
  ShieldCheck,
  Sliders,
  Sparkles,
  Star,
  Trash2,
  Upload,
  Wand2,
  X,
} from 'lucide-react'
import { toast } from 'sonner'
import { api, apiUpload } from '@/lib/api'
import { cn } from '@/lib/utils'
import { Button, Input, SegmentedControl, StatusDot, Tag } from '@/components/ui/primitives'
import {
  CALLOUT_COLORS,
  CALLOUT_PRESETS,
  CanvasCalloutItem,
  CanvasHeadline,
  CanvasPropWidget,
  CanvasStampAndArrow,
  SPARKLINE_RANGES,
  STAMP_OPTIONS,
  drawCalloutsOnCanvas,
  drawHeadlineOnCanvas,
  drawPropOnCanvas,
  drawStampAndArrowOnCanvas,
  resolveVerdictColor,
} from '@/components/ThumbPropRenderers'

const RESIZE_HANDLES = [
  { mode: 'nw', cls: '-top-1.5 -left-1.5 cursor-nwse-resize h-3 w-3 rounded-[2px]' },
  { mode: 'n', cls: '-top-1.5 left-1/2 -translate-x-1/2 cursor-ns-resize h-2.5 w-6 rounded-full' },
  { mode: 'ne', cls: '-top-1.5 -right-1.5 cursor-nesw-resize h-3 w-3 rounded-[2px]' },
  { mode: 'e', cls: 'top-1/2 -right-1.5 -translate-y-1/2 cursor-ew-resize w-2.5 h-6 rounded-full' },
  { mode: 'se', cls: '-bottom-1.5 -right-1.5 cursor-nwse-resize h-3 w-3 rounded-[2px]' },
  { mode: 's', cls: '-bottom-1.5 left-1/2 -translate-x-1/2 cursor-ns-resize h-2.5 w-6 rounded-full' },
  { mode: 'sw', cls: '-bottom-1.5 -left-1.5 cursor-nesw-resize h-3 w-3 rounded-[2px]' },
  { mode: 'w', cls: 'top-1/2 -left-1.5 -translate-y-1/2 cursor-ew-resize w-2.5 h-6 rounded-full' },
]

function TransformHandles({ onStartResize, accent = 'sky' }) {
  const borderCls = accent === 'amber' ? 'border-amber-400' : (accent === 'rose' ? 'border-rose-400' : 'border-sky-400')
  return (
    <>
      {RESIZE_HANDLES.map((h) => (
        <div
          key={h.mode}
          data-resize-handle={h.mode}
          onMouseDown={(e) => onStartResize(h.mode, e)}
          title={
            ['e', 'w'].includes(h.mode) ? 'Drag to make wider / thinner'
              : ['n', 's'].includes(h.mode) ? 'Drag to make taller / shorter'
                : 'Drag corner to resize'
          }
          className={cn(
            'absolute z-50 bg-white border-2 shadow-[0_1px_4px_rgba(0,0,0,0.85)] hover:scale-125 transition-transform',
            borderCls,
            h.cls
          )}
        />
      ))}
    </>
  )
}

const STUDIO_TABS = [
  { value: 'race', label: '1. Concept Race' },
  { value: 'filmstrip', label: '2. Fine-Tune Thread' },
  { value: 'composer', label: '3. Manual Composer' },
  { value: 'memory', label: '4. Reference Library' },
]

const FACE_MODES = [
  { value: 'clean_plate_lock', label: 'Clean Plate + Face Lock' },
  { value: 'full_ai', label: 'Full AI Blend' },
  { value: 'no_face', label: 'No Face' },
]

const LOGO_MODES = [
  { value: 'white', label: 'White' },
  { value: 'color', label: 'Color' },
  { value: 'banner', label: 'Series Banner' },
  { value: 'pill', label: 'Glass Pill' },
  { value: 'icon', label: 'Icon' },
  { value: 'hide', label: 'Hide' },
]

const FACE_POSITIONS = [
  { value: 'right', label: 'Right' },
  { value: 'left', label: 'Left' },
  { value: 'center', label: 'Center' },
  { value: 'none', label: 'No Face' },
]

const TIER_QUICK_TICKERS = [
  { tier: 'T1 Core', tickers: ['SOFI', 'BMNR', 'NBIS'] },
  { tier: 'T2', tickers: ['MU', 'RKLB', 'ONDS', 'NOW', 'TTWO'] },
  { tier: 'T3/T4', tickers: ['NVDA', 'CRWV', 'META', 'AMZN', 'MSFT', 'GOOGL', 'TSLA', 'AMD', 'PLTR', 'ANTHROPIC', 'BTC', 'ETH'] },
]

const FEED_MODES = [
  { value: 'mobile', label: 'Mobile (168px)' },
  { value: 'desktop-dark', label: 'Desktop Dark' },
  { value: 'desktop-light', label: 'Desktop Light' },
]

function fileUrl(path) {
  if (!path) return ''
  return `/api/thumb-studio/file?path=${encodeURIComponent(path)}`
}

function loadImgElement(src) {
  return new Promise((resolve) => {
    if (!src) { resolve(null); return }
    const img = new window.Image()
    img.crossOrigin = 'anonymous'
    img.onload = () => resolve(img)
    img.onerror = () => resolve(null)
    img.src = src
  })
}

function checkTitleOverlap(title, text) {
  const stop = new Set(['the', 'a', 'an', 'is', 'are', 'to', 'of', 'in', 'on', 'for', 'and', 'or', 'but', 'this', 'that', 'it', 'my', 'your', 'stock'])
  const tWords = new Set(
    (title || '')
      .toLowerCase()
      .split(/[^a-z0-9$%]+/)
      .filter((w) => w.length > 2 && !stop.has(w))
  )
  const hits = []
  for (const w of (text || '').split(/[^a-zA-Z0-9$%]+/)) {
    if (w && tWords.has(w.toLowerCase()) && !hits.includes(w)) hits.push(w)
  }
  return hits
}

export function ThumbnailStudioView({ projects = [], initialProjectId = null, onProjectUpdated }) {
  const [tab, setTab] = useState('race')
  const [selectedProjectId, setSelectedProjectId] = useState(initialProjectId || '')
  const [loading, setLoading] = useState(true)

  // Bootstrap data
  const [palettes, setPalettes] = useState([])
  const [archetypes, setArchetypes] = useState([])
  const [textStyles, setTextStyles] = useState([])
  const [propPresets, setPropPresets] = useState([])
  const [tickerBrands, setTickerBrands] = useState({})
  const [tastePills, setTastePills] = useState([])
  const [styleDna, setStyleDna] = useState({})
  const [winners, setWinners] = useState([])
  const [competitors, setCompetitors] = useState([])
  const [headshots, setHeadshots] = useState([])
  const [uploadingHeadshots, setUploadingHeadshots] = useState(false)
  const [editingHsId, setEditingHsId] = useState('')
  const [hsLabelDraft, setHsLabelDraft] = useState('')
  const [hsEmotionDraft, setHsEmotionDraft] = useState('')
  const [hsDirDraft, setHsDirDraft] = useState('right')
  const [confirmDeleteHsId, setConfirmDeleteHsId] = useState('')
  const [backgrounds, setBackgrounds] = useState([])
  const [foregrounds, setForegrounds] = useState([])
  const [generations, setGenerations] = useState([])
  const [races, setRaces] = useState([])
  const [videoCtx, setVideoCtx] = useState(null)
  const [engines, setEngines] = useState({ gemini_image_ready: false, openai_image_ready: false, contenders: [] })

  // Editable brief fields (auto-filled from selected Producer card, or standalone!)
  const [videoTitle, setVideoTitle] = useState('')
  const [ticker, setTicker] = useState('')
  const [hookText, setHookText] = useState('')
  const [scriptSummary, setScriptSummary] = useState('')

  // Hybrid Rough Composer state
  const [archetype, setArchetype] = useState('face_stat')
  const [paletteId, setPaletteId] = useState('royal_navy_gold')
  const [bgAssetId, setBgAssetId] = useState('bg_royal_navy_gold')
  const [headshotId, setHeadshotId] = useState('hs_calm_right')
  const [faceMode, setFaceMode] = useState('clean_plate_lock')
  const [facePosition, setFacePosition] = useState('right') // 'right' | 'left' | 'center' | 'none'
  const [showSafeZone, setShowSafeZone] = useState(true)
  const [showLogo, setShowLogo] = useState(true)
  const [logoMode, setLogoMode] = useState('white') // 'white' | 'color' | 'pill' | 'icon' | 'hide'
  const [ticker2, setTicker2] = useState('AMD')
  const [wordmark1, setWordmark1] = useState(null)
  const [wordmark2, setWordmark2] = useState(null)
  const [customLogoPath, setCustomLogoPath] = useState('')
  const [propType, setPropType] = useState('live_chart') // 'live_chart' | 'calendar' | 'sec_filing' | 'stat_hero' | 'versus_card' | 'custom_image' | 'none'
  const [textStyle, setTextStyle] = useState('skewed_slab')
  const [sparkline, setSparkline] = useState(null)
  const [sparkRange, setSparkRange] = useState('6mo')
  const [calendarMonth, setCalendarMonth] = useState('DECEMBER')
  const [stampText, setStampText] = useState('')
  const [showArrow, setShowArrow] = useState(false)
  const [callouts, setCallouts] = useState([]) // [{ id, type, color, x, y, w, h, rotation, flipX }]
  const [foregroundUrl, setForegroundUrl] = useState('')
  const [foregroundPath, setForegroundPath] = useState('')
  const [competitorRefId, setCompetitorRefId] = useState('')
  const [removingBg, setRemovingBg] = useState(false)
  const [upscalingAsset, setUpscalingAsset] = useState(false)
  const [batchRendering, setBatchRendering] = useState(false)
  const [directSaving, setDirectSaving] = useState(false)

  const [line1, setLine1] = useState('WATCH THIS')
  const [line2, setLine2] = useState('DATE')
  const [verdictColor, setVerdictColor] = useState('red') // 'red' | 'green' | 'gold' | 'cyan'
  const [statBadge, setStatBadge] = useState('')
  const [proofIdea, setProofIdea] = useState('')
  const [compositionBrief, setCompositionBrief] = useState('')

  // Direct manipulation slots on the 16:9 canvas (percentages 0..100)
  const [slots, setSlots] = useState({
    headshot: { x: 58, y: 7, w: 42, h: 93, flipX: false },
    logo: { x: 4, y: 5, w: 22, h: 14 },
    headline: { x: 4, y: 21, w: 52, h: 34 },
    proof: { x: 4, y: 56, w: 48, h: 37 },
  })
  const [activeLayer, setActiveLayer] = useState('headshot')
  const canvasBoxRef = useRef(null)
  const mainScrollRef = useRef(null)
  const dragRef = useRef(null)

  // Always reset workspace scroll position to top when switching tabs (e.g. Copy This Vibe -> Manual Composer)
  useEffect(() => {
    if (mainScrollRef.current) {
      mainScrollRef.current.scrollTop = 0
    }
  }, [tab])

  // Concept race & rendering state
  const [activeRaceId, setActiveRaceId] = useState('')
  const [raceStarting, setRaceStarting] = useState(false)
  const [autoRenderTopPicks, setAutoRenderTopPicks] = useState(true)
  const [renderingIds, setRenderingIds] = useState([])

  // Filmstrip & Conversational Fine-Tune Thread state
  const [selectedGenId, setSelectedGenId] = useState('')
  const [refineNote, setRefineNote] = useState('')
  const [refineEngine, setRefineEngine] = useState('gemini')
  const [refineHeadshotId, setRefineHeadshotId] = useState('')
  const [refineExtraRefB64, setRefineExtraRefB64] = useState('')
  const [refineExtraRefName, setRefineExtraRefName] = useState('')
  const [manualParentGenId, setManualParentGenId] = useState('')
  const [auditingId, setAuditingId] = useState('')
  const [feedMode, setFeedMode] = useState('mobile')
  const refineRefUploadRef = useRef(null)

  // Visual Memory inputs
  const [syncingYt, setSyncingYt] = useState(false)
  const [compUrl, setCompUrl] = useState('')
  const [compArch, setCompArch] = useState('face_stat')
  const [compNote, setCompNote] = useState('')
  const [addingComp, setAddingComp] = useState(false)
  const [savingDna, setSavingDna] = useState(false)

  // Hidden upload refs
  const headshotUploadRef = useRef(null)
  const bgUploadRef = useRef(null)
  const fgUploadRef = useRef(null)
  const cutoutUploadRef = useRef(null)
  const compUploadRef = useRef(null)
  const extGenUploadRef = useRef(null)

  // Sync incoming initialProjectId from Producer Step 4 jump
  useEffect(() => {
    if (initialProjectId) setSelectedProjectId(initialProjectId)
  }, [initialProjectId])

  const loadBootstrap = useCallback(async (pid) => {
    setLoading(true)
    try {
      const q = pid ? `?project_id=${encodeURIComponent(pid)}` : ''
      const d = await api('GET', `/api/thumb-studio/bootstrap${q}`)
      if (d.error) { toast.error(d.error); return }
      setPalettes(d.palettes || [])
      setArchetypes(d.archetypes || [])
      setTextStyles(d.text_styles || [])
      setPropPresets(d.prop_presets || [])
      setTickerBrands(d.ticker_brands || {})
      setTastePills(d.taste_pills || [])
      setStyleDna(d.style_dna || {})
      setWinners(d.winners || [])
      setCompetitors(d.competitors || [])
      setHeadshots(d.headshots || [])
      setBackgrounds(d.backgrounds || [])
      setForegrounds(d.foregrounds || [])
      setGenerations(d.generations || [])
      setRaces(d.races || [])
      setEngines(d.engines || { gemini_image_ready: false, openai_image_ready: false, contenders: [] })

      if (d.style_dna?.default_face_mode) setFaceMode(d.style_dna.default_face_mode)
      if (d.headshots?.length && !d.headshots.some((h) => h.id === headshotId)) {
        setHeadshotId(d.headshots[0].id)
      }
      if (d.generations?.length) {
        setSelectedGenId((cur) => cur || d.generations[0].id)
      }
      if (d.races?.length) {
        setActiveRaceId((cur) => cur || d.races[0].id)
      }

      if (d.video_context && d.video_context.project_id) {
        const vc = d.video_context
        setVideoCtx(vc)
        setVideoTitle(vc.title || '')
        setTicker(vc.ticker || '')
        setHookText(vc.hook_excerpt || '')
        setScriptSummary(vc.script_summary || '')
        setCustomLogoPath(vc.logo_path || '')
        if (vc.active_hook) {
          const parts = vc.active_hook.trim().split(/\s+/)
          if (parts.length >= 2) {
            const splitAt = Math.ceil(parts.length / 2)
            setLine1(parts.slice(0, splitAt).join(' ').toUpperCase())
            setLine2(parts.slice(splitAt).join(' ').toUpperCase())
          } else if (parts.length === 1 && parts[0]) {
            setLine1('')
            setLine2(parts[0].toUpperCase())
          }
        }
      } else {
        setVideoCtx(null)
      }
    } finally {
      setLoading(false)
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    loadBootstrap(selectedProjectId)
  }, [selectedProjectId, loadBootstrap])

  // Auto-fetch crisp SVG Wordmark whenever primary or versus ticker changes
  useEffect(() => {
    const tk = (ticker || 'NVDA').trim().toUpperCase()
    if (!tk) return
    let alive = true
    const t = setTimeout(async () => {
      const d = await api('GET', `/api/thumb-studio/wordmark/${encodeURIComponent(tk)}`)
      if (alive && d && d.ok) setWordmark1(d)
    }, 180)
    return () => { alive = false; clearTimeout(t) }
  }, [ticker])

  useEffect(() => {
    const tk2 = (ticker2 || 'AMD').trim().toUpperCase()
    if (!tk2) return
    let alive = true
    const t = setTimeout(async () => {
      const d = await api('GET', `/api/thumb-studio/wordmark/${encodeURIComponent(tk2)}`)
      if (alive && d && d.ok) setWordmark2(d)
    }, 220)
    return () => { alive = false; clearTimeout(t) }
  }, [ticker2])

  // Auto-fetch live Yahoo Finance price sparkline whenever ticker or timeframe changes
  useEffect(() => {
    const tk = (ticker || 'NVDA').trim().toUpperCase()
    if (!tk) return
    let alive = true
    const t = setTimeout(async () => {
      const d = await api('GET', `/api/thumb-studio/sparkline/${encodeURIComponent(tk)}?range=${encodeURIComponent(sparkRange)}`)
      if (alive && d && d.ok) setSparkline(d)
    }, 240)
    return () => { alive = false; clearTimeout(t) }
  }, [ticker, sparkRange])

  // Poll any active concept race AND any auto-rendering #1 Pick thumbnails inside it!
  const activeRace = useMemo(
    () => races.find((r) => r.id === activeRaceId) || races[0] || null,
    [races, activeRaceId]
  )

  const raceHasActiveRenders = useMemo(() => {
    if (!activeRace) return false
    if (activeRace.status === 'running') return true
    const provs = activeRace.providers || {}
    return Object.values(provs).some(
      (p) => p?.gen && (p.gen.status === 'rendering' || p.gen.status === 'queued')
    )
  }, [activeRace])

  useEffect(() => {
    if (!activeRace || !raceHasActiveRenders) return
    const timer = setInterval(async () => {
      const d = await api('GET', `/api/thumb-studio/concept-races/${activeRace.id}`)
      if (d && !d.error) {
        setRaces((prev) => prev.map((r) => (r.id === d.id ? d : r)))
        // Sync any hydrated #1 Pick generations straight into our Filmstrip/Fine-Tune list
        const hydrated = Object.values(d.providers || {})
          .map((p) => p?.gen)
          .filter((g) => g && g.id)
        if (hydrated.length) {
          setGenerations((prev) => {
            const byId = new Map(prev.map((x) => [x.id, x]))
            for (const hg of hydrated) byId.set(hg.id, hg)
            return Array.from(byId.values()).sort((a, b) => (b.created_at || '').localeCompare(a.created_at || ''))
          })
        }
      }
    }, 1300)
    return () => clearInterval(timer)
  }, [activeRace?.id, raceHasActiveRenders])

  // Poll any active rendering generations
  useEffect(() => {
    const active = generations.filter((g) => g.status === 'rendering' || g.status === 'queued')
    if (!active.length) return
    const timer = setInterval(async () => {
      let anyDone = false
      for (const g of active) {
        const d = await api('GET', `/api/thumb-studio/generations/${g.id}`)
        if (d && !d.error) {
          setGenerations((prev) => prev.map((x) => (x.id === d.id ? d : x)))
          if (d.status === 'done') {
            anyDone = true
            toast.success(`Rendered v${d.version} (${d.engine})`)
          } else if (d.status === 'error') {
            toast.error(d.error_text || 'Render failed')
          }
        }
      }
      if (anyDone) setRenderingIds([])
    }, 1400)
    return () => clearInterval(timer)
  }, [generations])

  // Position headshot + headline + proof + logo cleanly for Right / Left / Center / No-Face compositions
  const applyFacePosition = useCallback((pos, opts = {}) => {
    const p = pos || 'right'
    const nextProp = opts.propType ?? propType
    const nextText = opts.textStyle ?? textStyle
    const nextLogo = opts.logoMode ?? logoMode
    setFacePosition(p)

    if (p === 'none') {
      setFaceMode('no_face')
      setSlots({
        headshot: { x: 58, y: 7, w: 42, h: 93, flipX: false },
        logo: { x: 5, y: 4, w: 28, h: 12 },
        headline: { x: 5, y: nextLogo === 'hide' ? 7 : 18, w: 90, h: 28 },
        proof: { x: 5, y: nextLogo === 'hide' ? 38 : 48, w: 90, h: nextLogo === 'hide' ? 56 : 46 },
      })
      return
    }

    setFaceMode((cur) => (cur === 'no_face' ? 'clean_plate_lock' : cur))

    if (p === 'center') {
      if (nextText === 'word_behind_face') {
        setSlots({
          headshot: { x: 28, y: 9, w: 44, h: 91, flipX: false },
          logo: { x: 35, y: 3, w: 30, h: 11 },
          headline: { x: 2, y: 12, w: 96, h: 50 },
          proof: { x: 6, y: 60, w: 88, h: 34 },
        })
      } else if (nextProp === 'multi_drop_cards') {
        setSlots({
          headshot: { x: 29, y: 7, w: 42, h: 93, flipX: false },
          logo: { x: 36, y: 3, w: 28, h: 10 },
          headline: { x: 6, y: 75, w: 88, h: 22 },
          proof: { x: 2, y: 6, w: 96, h: 68 },
        })
      } else {
        setSlots({
          headshot: { x: 29, y: 16, w: 42, h: 84, flipX: false },
          logo: { x: 18, y: 3, w: 64, h: 18 },
          headline: { x: 8, y: 72, w: 84, h: 24 },
          proof: { x: 2, y: 34, w: 96, h: 58 },
        })
      }
      return
    }

    if (p === 'left') {
      const noLogo = nextLogo === 'hide'
      setSlots({
        headshot: { x: 0, y: 7, w: 42, h: 93, flipX: true },
        logo: { x: 45, y: 5, w: 28, h: 14 },
        headline: { x: 45, y: noLogo ? 8 : 21, w: 51, h: 30 },
        proof: { x: 45, y: noLogo ? 40 : 52, w: 51, h: noLogo ? 52 : 42 },
      })
      return
    }

    // Default: 'right' (keeps 16:24 timestamp safe under dark blazer!)
    const noLogo = nextLogo === 'hide'
    setSlots({
      headshot: { x: 58, y: 7, w: 42, h: 93, flipX: false },
      logo: { x: 4, y: 5, w: 28, h: 14 },
      headline: { x: 4, y: noLogo ? 8 : 21, w: 52, h: 30 },
      proof: { x: 4, y: noLogo ? 40 : 52, w: 52, h: noLogo ? 52 : 42 },
    })
  }, [propType, textStyle, logoMode])

  // Apply archetype preset cleanly — updates layout, prop widget, typography look, and face mode for real variety!
  const applyArchetype = useCallback((archId) => {
    setArchetype(archId)
    const found = archetypes.find((a) => a.id === archId)
    if (found?.default_slots) {
      setSlots(JSON.parse(JSON.stringify(found.default_slots)))
    }
    if (archId === 'no_face_editorial') {
      setFaceMode('no_face')
      setFacePosition('none')
      setPropType('live_chart')
      setTextStyle('institutional_gold')
    } else {
      setFaceMode((cur) => (cur === 'no_face' ? 'clean_plate_lock' : cur))
      setFacePosition('right')
      if (archId === 'filing_zoom') {
        setPropType('calendar')
        setTextStyle('skewed_slab')
        setStatBadge((v) => v || '$35B')
      } else if (archId === 'big_stat_hero') {
        setPropType('stat_hero')
        setTextStyle('outlined_giant')
        setStatBadge((v) => v || '$35B')
      } else if (archId === 'split_versus') {
        setPropType('versus_card')
        setTextStyle('breaking_tape')
      } else if (archId === 'chart_shock') {
        setPropType('v_dip_chart')
        setTextStyle('two_tone_split')
      } else if (archId === 'ceo_confrontation') {
        setPropType('custom_image')
        setTextStyle('minimal_editorial')
      } else {
        setPropType('scorecard_card')
        setTextStyle('skewed_slab')
      }
    }
  }, [archetypes])

  // Interactive Callout Annotation helpers (Arrows & Circled Highlights)
  const addCallout = useCallback((type = 'curved_arrow', color = null, overrides = {}) => {
    const preset = CALLOUT_PRESETS.find((p) => p.type === type) || CALLOUT_PRESETS[0]
    const id = `co_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`
    const item = {
      id,
      type: preset.type,
      color: color || preset.defaultColor || 'red',
      x: 34,
      y: 44,
      w: preset.w,
      h: preset.h,
      rotation: preset.rotation || 0,
      flipX: false,
      ...overrides,
    }
    setCallouts((prev) => [...prev, item])
    setActiveLayer(id)
    return id
  }, [])

  const updateCallout = useCallback((id, patch) => {
    setCallouts((prev) => prev.map((c) => (c.id === id ? { ...c, ...patch } : c)))
  }, [])

  const deleteCallout = useCallback((id) => {
    setCallouts((prev) => prev.filter((c) => c.id !== id))
    setActiveLayer((cur) => (cur === id ? 'proof' : cur))
  }, [])

  const duplicateCallout = useCallback((id) => {
    setCallouts((prev) => {
      const src = prev.find((c) => c.id === id)
      if (!src) return prev
      const nid = `co_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`
      const copy = { ...src, id: nid, x: Math.min(82, src.x + 4), y: Math.min(82, src.y + 4) }
      setActiveLayer(nid)
      return [...prev, copy]
    })
  }, [])

  const selectedCallout = useMemo(
    () => callouts.find((c) => c.id === activeLayer) || null,
    [callouts, activeLayer]
  )

  // Spawn matched interactive callouts (arrows & ovals) for a visual recipe so Tevis can drag/stretch/rotate them freely!
  const buildDefaultCalloutsForProp = useCallback((pType, facePos = 'right') => {
    const leftOffset = facePos === 'left' ? 41 : 0
    if (pType === 'v_dip_chart') {
      return [
        { id: 'co_v_oval', type: 'hand_oval', color: 'red', x: 22 + leftOffset, y: 76, w: 16, h: 14, rotation: -6, flipX: false },
        { id: 'co_v_arrow', type: 'curved_arrow', color: 'red', x: 18 + leftOffset, y: 54, w: 13, h: 22, rotation: 8, flipX: false },
      ]
    }
    if (pType === 'support_level_chart') {
      return [
        { id: 'co_sup_ring', type: 'target_ring', color: 'yellow', x: 45 + leftOffset, y: 69, w: 9, h: 16, rotation: 0, flipX: false },
        { id: 'co_sup_arrow', type: 'curved_arrow', color: 'yellow', x: 35 + leftOffset, y: 52, w: 15, h: 19, rotation: 10, flipX: false },
      ]
    }
    if (pType === 'crash_cliff_chart') {
      return [
        { id: 'co_cliff_oval', type: 'hand_oval', color: 'white', x: 43 + leftOffset, y: 42, w: 11, h: 48, rotation: 0, flipX: false },
        { id: 'co_cliff_arrow', type: 'curved_arrow', color: 'white', x: 30 + leftOffset, y: 66, w: 14, h: 19, rotation: -125, flipX: false },
      ]
    }
    if (pType === 'projection_curve') {
      return [
        { id: 'co_proj_oval', type: 'hand_oval', color: 'white', x: 40 + leftOffset, y: 42, w: 16, h: 12, rotation: -4, flipX: false },
        { id: 'co_proj_arrow', type: 'curved_arrow', color: 'white', x: 24 + leftOffset, y: 44, w: 16, h: 15, rotation: -70, flipX: false },
      ]
    }
    if (pType === 'cutoff_line_chart') {
      return [
        { id: 'co_cut_oval', type: 'hand_oval', color: 'white', x: 40 + leftOffset, y: 64, w: 15, h: 17, rotation: -8, flipX: false },
      ]
    }
    if (pType === 'bar_growth_chart') {
      return [
        { id: 'co_bar_arrow', type: 'curved_arrow', color: 'red', x: 18 + leftOffset, y: 54, w: 30, h: 24, rotation: -115, flipX: true },
      ]
    }
    return []
  }, [])

  // Direct canvas drag & 8-handle interactive resize handlers (Move + N/S/E/W/NE/NW/SE/SW on every slot & callout!)
  const onLayerMouseDown = (layerKey, e, mode = 'move') => {
    e.preventDefault()
    e.stopPropagation()
    setActiveLayer(layerKey)
    const rect = canvasBoxRef.current?.getBoundingClientRect()
    if (!rect) return
    const isCallout = String(layerKey).startsWith('co_')
    const cur = isCallout
      ? callouts.find((c) => c.id === layerKey)
      : (slots[layerKey] || { x: 10, y: 10, w: 30, h: 30 })
    if (!cur) return
    dragRef.current = {
      layerKey,
      isCallout,
      mode,
      startX: e.clientX,
      startY: e.clientY,
      origX: cur.x,
      origY: cur.y,
      origW: cur.w,
      origH: cur.h,
      rectW: rect.width,
      rectH: rect.height,
    }
  }

  useEffect(() => {
    const onMove = (e) => {
      const dr = dragRef.current
      if (!dr) return
      const dxPct = ((e.clientX - dr.startX) / dr.rectW) * 100
      const dyPct = ((e.clientY - dr.startY) / dr.rectH) * 100
      const minW = dr.isCallout ? 4 : 8
      const minH = dr.isCallout ? 4 : 6

      let nextX = dr.origX
      let nextY = dr.origY
      let nextW = dr.origW
      let nextH = dr.origH

      if (dr.mode === 'move') {
        nextX = Math.max(-18, Math.min(94, dr.origX + dxPct))
        nextY = Math.max(-14, Math.min(94, dr.origY + dyPct))
      } else {
        if (dr.mode.includes('e')) {
          nextW = Math.max(minW, Math.min(110, dr.origW + dxPct))
        }
        if (dr.mode.includes('s')) {
          nextH = Math.max(minH, Math.min(115, dr.origH + dyPct))
        }
        if (dr.mode.includes('w')) {
          const proposedW = Math.max(minW, Math.min(110, dr.origW - dxPct))
          nextX = dr.origX + (dr.origW - proposedW)
          nextW = proposedW
        }
        if (dr.mode.includes('n')) {
          const proposedH = Math.max(minH, Math.min(115, dr.origH - dyPct))
          nextY = dr.origY + (dr.origH - proposedH)
          nextH = proposedH
        }
      }

      const patch = {
        x: Math.round(nextX * 10) / 10,
        y: Math.round(nextY * 10) / 10,
        w: Math.round(nextW * 10) / 10,
        h: Math.round(nextH * 10) / 10,
      }

      if (dr.isCallout) {
        setCallouts((prev) => prev.map((c) => (c.id === dr.layerKey ? { ...c, ...patch } : c)))
      } else {
        setSlots((prev) => ({
          ...prev,
          [dr.layerKey]: {
            ...prev[dr.layerKey],
            ...patch,
          },
        }))
      }
    }
    const onUp = () => { dragRef.current = null }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
    return () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
  }, [])

  const nudgeScale = (layerKey, delta) => {
    if (!layerKey) return
    if (String(layerKey).startsWith('co_')) {
      setCallouts((prev) =>
        prev.map((c) =>
          c.id === layerKey
            ? { ...c, w: Math.round(Math.max(4, Math.min(95, c.w + delta))), h: Math.round(Math.max(4, Math.min(95, c.h + delta))) }
            : c
        )
      )
      return
    }
    setSlots((prev) => {
      const cur = prev[layerKey] || { x: 10, y: 10, w: 30, h: 30 }
      return {
        ...prev,
        [layerKey]: {
          ...cur,
          w: Math.round(Math.max(8, Math.min(100, cur.w + delta))),
          h: Math.round(Math.max(6, Math.min(108, cur.h + delta))),
        },
      }
    })
  }

  const toggleFlipHeadshot = () => {
    setSlots((prev) => ({
      ...prev,
      headshot: { ...prev.headshot, flipX: !prev.headshot?.flipX },
    }))
  }

  const curPalette = useMemo(
    () => palettes.find((p) => p.id === paletteId) || palettes[0] || {
      bg_deep: '#03061C', bg_center: '#0D1E4D', accent: '#E3AD5B', verdict_box: '#E62020', verdict_bull: '#14A44D',
    },
    [palettes, paletteId]
  )
  const curHeadshot = useMemo(() => headshots.find((h) => h.id === headshotId) || headshots[0] || null, [headshots, headshotId])
  const curBg = useMemo(() => backgrounds.find((b) => b.id === bgAssetId) || null, [backgrounds, bgAssetId])

  const verdictHex = resolveVerdictColor(verdictColor, curPalette)

  const activeWordmark1Src = useMemo(() => {
    if (logoMode === 'hide' || !showLogo) return ''
    if (logoMode === 'icon') {
      if (customLogoPath) return fileUrl(customLogoPath)
      if (wordmark1?.icon_path) return fileUrl(wordmark1.icon_path)
      return videoCtx?.logo_url || wordmark1?.svg_color_uri || ''
    }
    if (logoMode === 'banner') return wordmark1?.svg_banner_uri || wordmark1?.svg_color_uri || ''
    if (logoMode === 'color') return wordmark1?.svg_color_uri || ''
    if (logoMode === 'pill') return wordmark1?.svg_pill_uri || ''
    return wordmark1?.svg_white_uri || ''
  }, [logoMode, showLogo, customLogoPath, wordmark1, videoCtx])

  const activeWordmark2Src = useMemo(() => {
    if (logoMode === 'banner') return wordmark2?.svg_banner_uri || wordmark2?.svg_color_uri || ''
    if (logoMode === 'color') return wordmark2?.svg_color_uri || ''
    if (logoMode === 'pill') return wordmark2?.svg_pill_uri || ''
    return wordmark2?.svg_white_uri || ''
  }, [logoMode, wordmark2])

  const overlapWords = useMemo(
    () => checkTitleOverlap(videoTitle, `${line1} ${line2}`),
    [videoTitle, line1, line2]
  )

  // Export exact 1280x720 WYSIWYG composition snapshot via offscreen <canvas>
  const exportRoughCompDataUrl = async (includeFace = false) => {
    const W = 1280
    const H = 720
    const cv = document.createElement('canvas')
    cv.width = W
    cv.height = H
    const ctx = cv.getContext('2d')

    // 1. Background image or gradient
    const bgImg = curBg ? await loadImgElement(fileUrl(curBg.image_path)) : null
    if (bgImg) {
      ctx.drawImage(bgImg, 0, 0, W, H)
    } else {
      const grad = ctx.createRadialGradient(W * 0.45, H * 0.48, 40, W * 0.5, H * 0.5, W * 0.7)
      grad.addColorStop(0, curPalette.bg_center)
      grad.addColorStop(1, curPalette.bg_deep)
      ctx.fillStyle = grad
      ctx.fillRect(0, 0, W, H)
    }

    // 2. Rich Prop / Live Chart / Calendar / SEC Filing / Versus / Custom Slide
    const [fgImg, wm1Img, wm2Img] = await Promise.all([
      propType === 'custom_image' && foregroundUrl ? loadImgElement(foregroundUrl) : Promise.resolve(null),
      activeWordmark1Src ? loadImgElement(activeWordmark1Src) : Promise.resolve(null),
      propType === 'versus_card' && activeWordmark2Src ? loadImgElement(activeWordmark2Src) : Promise.resolve(null),
    ])

    await drawPropOnCanvas(ctx, {
      propType,
      slot: slots.proof,
      W,
      H,
      sparkline,
      ticker,
      ticker2,
      wordmark1Img: wm1Img,
      wordmark2Img: wm2Img,
      foregroundImg: fgImg,
      statBadge,
      proofIdea,
      calendarMonth,
      palette: curPalette,
      verdictHex,
    })

    // 3. Crisp Ticker Wordmark Logo (avoid duplicating when VS Matchup card already shows both wordmarks)
    if (propType !== 'versus_card' && activeWordmark1Src && wm1Img && slots.logo) {
      const lx = (slots.logo.x / 100) * W
      const ly = (slots.logo.y / 100) * H
      const maxW = (slots.logo.w / 100) * W
      const maxH = (slots.logo.h / 100) * H
      const sc = Math.min(maxW / Math.max(1, wm1Img.width), maxH / Math.max(1, wm1Img.height))
      ctx.save()
      ctx.shadowColor = 'rgba(0,0,0,0.72)'
      ctx.shadowBlur = 16
      ctx.drawImage(wm1Img, lx, ly, wm1Img.width * sc, wm1Img.height * sc)
      ctx.restore()
    }

    const drawHeadshotLayer = async () => {
      if (!includeFace || faceMode === 'no_face' || !curHeadshot || !slots.headshot) return
      const hImg = await loadImgElement(fileUrl(curHeadshot.image_path))
      if (!hImg) return
      const boxX = (slots.headshot.x / 100) * W
      const boxY = (slots.headshot.y / 100) * H
      const boxW = (slots.headshot.w / 100) * W
      const boxH = (slots.headshot.h / 100) * H
      const sc = Math.min(boxW / Math.max(1, hImg.width), boxH / Math.max(1, hImg.height))
      const hw = hImg.width * sc
      const hh = hImg.height * sc
      const hx = boxX + (boxW - hw) / 2
      const hy = boxY + (boxH - hh)
      ctx.save()
      ctx.shadowColor = 'rgba(0,0,0,0.78)'
      ctx.shadowBlur = 28
      if (slots.headshot.flipX) {
        ctx.translate(hx + hw, hy)
        ctx.scale(-1, 1)
        ctx.drawImage(hImg, 0, 0, hw, hh)
      } else {
        ctx.drawImage(hImg, hx, hy, hw, hh)
      }
      ctx.restore()
    }

    // 4. Headline & Headshot z-order:
    //    - word_behind_face: draw Headline FIRST so giant word sits behind Tevis's shoulders (GAIN / PAIN)
    //    - all other styles: draw Headshot BEFORE Headline so centered headlines (e.g. DON'T WAIT) sit crisply in front
    if (textStyle === 'word_behind_face') {
      drawHeadlineOnCanvas(ctx, {
        line1,
        line2,
        slot: slots.headline,
        W,
        H,
        textStyle,
        verdictHex,
        verdictColor,
        palette: curPalette,
      })
      await drawHeadshotLayer()
    } else {
      await drawHeadshotLayer()
      drawHeadlineOnCanvas(ctx, {
        line1,
        line2,
        slot: slots.headline,
        W,
        H,
        textStyle,
        verdictHex,
        verdictColor,
        palette: curPalette,
      })
    }

    // 5. Optional Verdict Stamp & Interactive Callout Annotations (Arrows & Circled Ovals)
    drawStampAndArrowOnCanvas(ctx, { stampText, showArrow: showArrow && callouts.length === 0, verdictHex, W, H })
    drawCalloutsOnCanvas(ctx, { callouts, W, H })

    return cv.toDataURL('image/png')
  }

  // Trigger 3-Way Distinct Variant Batch Render (instant real variety!)
  async function handleBatch3WayRender(targetEngine = 'gemini') {
    if (targetEngine === 'gemini' && !engines.gemini_image_ready) {
      toast.info('Configure Gemini API key in Settings -> Linked LLMs, or use Save Direct / ChatGPT Bridge ($0)')
      return
    }
    setBatchRendering(true)
    try {
      const roughDataUrl = await exportRoughCompDataUrl(faceMode === 'full_ai')
      const d = await api('POST', '/api/thumb-studio/render-batch', {
        project_id: selectedProjectId,
        engine: targetEngine,
        face_mode: faceMode,
        palette_id: paletteId,
        archetype,
        overlay_line1: line1,
        overlay_line2: line2,
        stat_badge: statBadge,
        proof_idea: proofIdea || `${propType} visual proof for ${ticker || 'stock'}`,
        composition_brief: `${compositionBrief} Typography style: ${textStyle}. Visual prop: ${propType}.`.trim(),
        headshot_id: headshotId,
        headshot_placement: slots.headshot,
        logo_path: showLogo ? (customLogoPath || wordmark1?.icon_path || videoCtx?.logo_path || '') : '',
        foreground_path: foregroundPath,
        competitor_id: competitorRefId,
        rough_comp_b64: roughDataUrl,
      })
      if (d.error) {
        toast.error(d.error)
      } else if (d.generations?.length) {
        setGenerations((prev) => [...d.generations, ...prev])
        setSelectedGenId(d.generations[0].id)
        setRenderingIds(d.generations.map((x) => x.id))
        setTab('filmstrip')
        toast.success('Generating 3 distinct visual directions side-by-side…')
      }
    } finally {
      setBatchRendering(false)
    }
  }

  // Instant Direct Canvas Save (No AI — 0.1s!)
  async function handleDirectStudioSave() {
    setDirectSaving(true)
    try {
      const dataUrl = await exportRoughCompDataUrl(faceMode !== 'no_face')
      const d = await api('POST', '/api/thumb-studio/direct-save', {
        project_id: selectedProjectId,
        image_b64: dataUrl,
        overlay_line1: line1,
        overlay_line2: line2,
        archetype,
        palette_id: paletteId,
        face_mode: faceMode,
        headshot_id: headshotId,
      })
      if (d.error) {
        toast.error(d.error)
      } else {
        setGenerations((prev) => [d, ...prev])
        setSelectedGenId(d.id)
        setTab('filmstrip')
        toast.success('Saved crisp 1280×720 Studio Thumbnail straight to Filmstrip!')
      }
    } finally {
      setDirectSaving(false)
    }
  }

  // 1-Click Local Background Removal for CEO photos / props
  async function handleUploadWithRemoveBg(file) {
    if (!file) return
    setRemovingBg(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('label', `${file.name.replace(/\.[^.]+$/, '')} (Cutout)`)
      const d = await apiUpload('/api/thumb-studio/remove-bg', fd)
      if (d.error) {
        toast.error(d.error)
      } else if (d.asset) {
        setForegrounds((prev) => [d.asset, ...prev])
        setForegroundPath(d.asset.image_path)
        setForegroundUrl(fileUrl(d.asset.image_path))
        setPropType('custom_image')
        const m = d.cutout_meta || {}
        const eng = m.engine === 'sam2.1-hiera-small' ? `SAM 2.1 (${m.elapsed_sec}s · IoU ${m.iou})` : (m.engine || 'Local')
        toast.success(`Cutout ready via ${eng} for "${d.asset.label}"!`)
      }
    } finally {
      setRemovingBg(false)
    }
  }

  // Exact Component-Matched "Copy This Vibe" from any Golden Winner or Competitor Benchmark in Tab 4
  function handleCopyVibe(item, isCompetitor = false) {
    const r = (item && item.recipe && typeof item.recipe === 'object') ? item.recipe : {}
    setCompetitorRefId(isCompetitor ? item.id : '')

    const nextArch = r.archetype || item.archetype || 'face_stat'
    if (archetypes.some((a) => a.id === nextArch)) {
      setArchetype(nextArch)
    }

    const nextProp = r.prop_type || 'v_dip_chart'
    const nextText = r.text_style || 'skewed_slab'
    const nextPalette = r.palette_id || paletteId
    const nextVerdict = r.verdict_color || 'red'
    const nextLogo = r.logo_mode || 'white'
    const nextFacePos = r.face_position || 'right'

    setPropType(nextProp)
    setTextStyle(nextText)
    setVerdictColor(nextVerdict)
    setLogoMode(nextLogo)
    setShowLogo(nextLogo !== 'hide')
    setShowArrow(false)
    setCallouts(buildDefaultCalloutsForProp(nextProp, nextFacePos))

    if (nextPalette) {
      setPaletteId(nextPalette)
      const matchedBg = backgrounds.find((b) => (b.meta?.palette_id || b.emotion) === nextPalette)
      if (matchedBg) setBgAssetId(matchedBg.id)
    }

    if (r.sample_line1 !== undefined) setLine1(r.sample_line1)
    if (r.sample_line2 !== undefined) setLine2(r.sample_line2)
    if (r.sample_stat !== undefined) setStatBadge(r.sample_stat)
    if (r.sample_proof !== undefined) setProofIdea(r.sample_proof)
    if (!ticker && item.ticker && !['AI', 'MACRO', 'CRYPTO', 'TECH', 'MARKET', 'PORTFOLIO'].includes(item.ticker.toUpperCase())) {
      setTicker(item.ticker.toUpperCase())
    }

    applyFacePosition(nextFacePos, { propType: nextProp, textStyle: nextText, logoMode: nextLogo })

    const recipeSummary = `[Recipe: prop=${nextProp}, text=${nextText}, face=${nextFacePos}, logo=${nextLogo}, palette=${nextPalette}]`
    const hint = `${item.note || `Match composition & crisp styling of "${item.title}"`} ${recipeSummary}`.trim()
    setCompositionBrief(hint)
    setTab('composer')
    toast.success(`Copied exact recipe (${nextProp.replace(/_/g, ' ')} · ${nextText.replace(/_/g, ' ')} · face ${nextFacePos})!`)
  }

  // Trigger image render from Composer
  async function handleRender(targetEngine = 'gemini') {
    const enginesToRun = targetEngine === 'both' ? ['gemini', 'openai'] : [targetEngine]
    const roughDataUrl = await exportRoughCompDataUrl(faceMode === 'full_ai')

    const created = []
    for (const eng of enginesToRun) {
      if (eng === 'openai' && !engines.openai_image_ready) {
        toast.info('OpenAI API key not set — add sk-... in Settings or use ChatGPT.app Bridge ($0)')
        continue
      }
      const d = await api('POST', '/api/thumb-studio/render', {
        project_id: selectedProjectId,
        source_mode: 'composer',
        engine: eng,
        face_mode: faceMode,
        palette_id: paletteId,
        archetype,
        prop_type: propType,
        text_style: textStyle,
        face_position: facePosition,
        logo_mode: logoMode,
        verdict_color: verdictColor,
        overlay_line1: line1,
        overlay_line2: line2,
        stat_badge: statBadge,
        proof_idea: proofIdea || `${propType} visual proof for ${ticker || 'stock'}`,
        composition_brief: `${compositionBrief} Ingredient: ${propType}, Typography: ${textStyle}, Face: ${facePosition}, Logo: ${logoMode}${callouts.length ? `, Callouts: ${callouts.map((c) => `${c.color} ${c.type}`).join(' + ')}` : ''}.`.trim(),
        headshot_id: headshotId,
        headshot_placement: slots.headshot,
        logo_path: showLogo ? (customLogoPath || wordmark1?.icon_path || videoCtx?.logo_path || '') : '',
        foreground_path: foregroundPath,
        competitor_id: competitorRefId,
        rough_comp_b64: roughDataUrl,
      })
      if (d.error) {
        toast.error(d.error)
      } else {
        created.push(d)
      }
    }
    if (created.length) {
      setGenerations((prev) => [...created, ...prev])
      setSelectedGenId(created[0].id)
      setRenderingIds(created.map((x) => x.id))
      setTab('filmstrip')
      toast.success(`Rendering ${created.length} thumbnail${created.length > 1 ? 's' : ''}…`)
    }
  }

  async function handleChatGPTBridge() {
    const roughDataUrl = await exportRoughCompDataUrl(true)
    const d = await api('POST', '/api/thumb-studio/chatgpt-bridge', {
      ticker: ticker || 'THUMB',
      palette_id: paletteId,
      archetype,
      overlay_line1: line1,
      overlay_line2: line2,
      stat_badge: statBadge,
      proof_idea: proofIdea,
      composition_brief: compositionBrief,
      face_mode: faceMode,
      headshot_id: headshotId,
      logo_path: showLogo ? (customLogoPath || videoCtx?.logo_path || '') : '',
      foreground_path: foregroundPath,
      rough_comp_b64: roughDataUrl,
      reveal: true,
    })
    if (d.error) toast.error(d.error)
    else toast.success('Prompt copied & reference images opened in Finder — drop into ChatGPT.app!')
  }

  // Stage A: Start 3-LLM Concept Race
  async function handleStartConceptRace() {
    if (!videoTitle.trim() && !ticker.trim()) {
      toast.error('Select a video card or enter a working title/ticker first.')
      return
    }
    setRaceStarting(true)
    try {
      const d = await api('POST', '/api/thumb-studio/concept-race', {
        project_id: selectedProjectId,
        title: videoTitle,
        ticker,
        hook: hookText,
        script_summary: scriptSummary,
        competitor_id: competitorRefId,
        auto_render_top_picks: autoRenderTopPicks,
        face_mode: faceMode,
        render_engine: refineEngine === 'openai' && engines.openai_image_ready ? 'openai' : 'gemini',
        logo_path: showLogo ? (customLogoPath || wordmark1?.icon_path || videoCtx?.logo_path || '') : '',
      })
      if (d.error) { toast.error(d.error); return }
      setRaces((prev) => [d, ...prev])
      setActiveRaceId(d.id)
      toast.success(
        autoRenderTopPicks
          ? '3-LLM Race started — each engine will weigh analytics + Golden Refs and auto-generate its #1 Pick!'
          : '3-LLM Concept Race started (Claude vs Gemini vs ChatGPT)…'
      )
    } finally {
      setRaceStarting(false)
    }
  }

  function loadConceptIntoComposer(c, autoRenderEngine = null) {
    const nextArch = c.archetype || 'face_stat'
    setArchetype(nextArch)

    const validPropIds = new Set(propPresets.map((p) => p.id))
    const nextProp = (c.prop_type && validPropIds.has(c.prop_type))
      ? c.prop_type
      : (c.prop_type === 'custom' ? 'custom_image' : 'v_dip_chart')
    const nextText = c.text_style || 'skewed_slab'
    const nextLogo = c.logo_mode || 'white'
    const nextFacePos = c.face_position || (nextArch === 'no_face_editorial' ? 'none' : 'right')
    const nextVerdict = c.verdict_color
      || (c.palette_id === 'bullish_emerald' ? 'green' : (c.palette_id === 'royal_navy_gold' ? 'gold' : 'red'))

    if (c.palette_id) {
      setPaletteId(c.palette_id)
      const matchedBg = backgrounds.find((b) => (b.meta?.palette_id || b.emotion) === c.palette_id)
      if (matchedBg) setBgAssetId(matchedBg.id)
    }
    setPropType(nextProp)
    setTextStyle(nextText)
    setLogoMode(nextLogo)
    setShowLogo(nextLogo !== 'hide')
    setVerdictColor(nextVerdict)
    setLine1(c.overlay_line1 || '')
    setLine2(c.overlay_line2 || '')
    setStatBadge(c.stat_badge || '')
    setProofIdea(c.proof_idea || '')
    setCompositionBrief(c.composition_brief || '')
    if (c.headshot_id) setHeadshotId(c.headshot_id)
    applyFacePosition(nextFacePos, { propType: nextProp, textStyle: nextText, logoMode: nextLogo })
    // Hydrate LLM-recommended callout arrows/ovals into interactive canvas annotations!
    if (Array.isArray(c.callouts) && c.callouts.length > 0) {
      setCallouts(
        c.callouts.slice(0, 4).map((co, idx) => {
          const preset = CALLOUT_PRESETS.find((p) => p.type === co.type) || CALLOUT_PRESETS[0]
          return {
            id: `co_llm_${idx}_${Date.now().toString(36)}`,
            type: preset.type,
            color: co.color || preset.defaultColor || 'red',
            x: 22 + idx * 14,
            y: 52 + (idx % 2) * 14,
            w: preset.w,
            h: preset.h,
            rotation: preset.rotation || 0,
            flipX: false,
          }
        })
      )
    } else {
      setCallouts(buildDefaultCalloutsForProp(nextProp, nextFacePos))
    }

    if (!autoRenderEngine) {
      setTab('composer')
      toast.success(`Loaded "${c.concept_title}" (${c.prop_type || nextProp}) into Manual Composer!`)
      return
    }

    // Immediate direct render from concept
    void (async () => {
      const d = await api('POST', '/api/thumb-studio/render', {
        project_id: selectedProjectId,
        source_mode: 'concept',
        engine: autoRenderEngine,
        face_mode: nextFacePos === 'none' ? 'no_face' : faceMode,
        palette_id: c.palette_id || paletteId,
        archetype: nextArch,
        prop_type: c.prop_type || nextProp,
        text_style: nextText,
        verdict_color: nextVerdict,
        face_position: nextFacePos,
        logo_mode: nextLogo,
        overlay_line1: c.overlay_line1 || '',
        overlay_line2: c.overlay_line2 || '',
        stat_badge: c.stat_badge || '',
        proof_idea: c.proof_idea || '',
        composition_brief: c.composition_brief || '',
        headshot_id: c.headshot_id || headshotId,
        headshot_placement: slots.headshot,
        logo_path: nextLogo !== 'hide' ? (customLogoPath || wordmark1?.icon_path || videoCtx?.logo_path || '') : '',
        competitor_id: competitorRefId,
      })
      if (d.error) toast.error(d.error)
      else {
        setGenerations((prev) => [d, ...prev])
        setSelectedGenId(d.id)
        setTab('filmstrip')
        toast.success(`Rendering "${c.concept_title}" via ${autoRenderEngine}…`)
      }
    })()
  }

  // Stage C: Refine selected generation (Phase 2 Conversational Fine-Tune Thread v1 -> v2 -> v3)
  const selectedGen = useMemo(
    () => generations.find((g) => g.id === selectedGenId) || generations[0] || null,
    [generations, selectedGenId]
  )

  const iterationThread = useMemo(() => {
    if (!selectedGen) return []
    const byId = new Map(generations.map((g) => [g.id, g]))
    const chain = []
    let cur = selectedGen
    const seen = new Set()
    while (cur && !seen.has(cur.id)) {
      chain.unshift(cur)
      seen.add(cur.id)
      cur = cur.parent_id ? byId.get(cur.parent_id) : null
    }
    return chain
  }, [generations, selectedGen])

  function handleGoManualFromGen(gen) {
    if (!gen) return
    setManualParentGenId(gen.id)
    if (gen.archetype && archetypes.some((a) => a.id === gen.archetype)) {
      applyArchetype(gen.archetype)
    }
    if (gen.palette_id) setPaletteId(gen.palette_id)
    if (gen.headshot_id) setHeadshotId(gen.headshot_id)
    if (gen.face_mode) setFaceMode(gen.face_mode)
    const parts = (gen.overlay_text || '').split(' / ')
    if (parts[0]) setLine1(parts[0])
    if (parts[1]) setLine2(parts[1])
    setTab('composer')
    toast.success(`Opened v${gen.version} in Manual Composer — move/swap anything to show your thinking!`)
  }

  async function handleSendManualSketchToThread() {
    const parentGen = generations.find((g) => g.id === manualParentGenId)
    const roughDataUrl = await exportRoughCompDataUrl(faceMode === 'full_ai')
    const d = await api('POST', '/api/thumb-studio/render', {
      project_id: selectedProjectId || parentGen?.project_id || '',
      parent_id: parentGen ? parentGen.id : '',
      source_mode: parentGen ? 'manual_refine' : 'composer',
      engine: refineEngine === 'openai' && engines.openai_image_ready ? 'openai' : 'gemini',
      face_mode: faceMode,
      palette_id: paletteId,
      archetype,
      overlay_line1: line1,
      overlay_line2: line2,
      stat_badge: statBadge,
      proof_idea: proofIdea || `${propType} visual proof`,
      composition_brief: `${compositionBrief} Follow my updated manual layout sketch precisely. Ultra-crisp zero grain.`.trim(),
      tweak_note: `Manual layout override from Composer (${line1} ${line2})`,
      headshot_id: headshotId,
      headshot_placement: slots.headshot,
      logo_path: showLogo ? (customLogoPath || wordmark1?.icon_path || videoCtx?.logo_path || '') : '',
      foreground_path: foregroundPath,
      competitor_id: competitorRefId,
      rough_comp_b64: roughDataUrl,
    })
    if (d.error) toast.error(d.error)
    else {
      setManualParentGenId('')
      setGenerations((prev) => [d, ...prev])
      setSelectedGenId(d.id)
      setTab('filmstrip')
      toast.success(`Sent your manual sketch into Fine-Tune Thread as v${d.version}…`)
    }
  }

  function handleAttachRefineRefFile(file) {
    if (!file) return
    const reader = new FileReader()
    reader.onload = () => {
      setRefineExtraRefB64(String(reader.result || ''))
      setRefineExtraRefName(file.name)
      toast.success(`Attached "${file.name}" for next iteration`)
    }
    reader.readAsDataURL(file)
  }

  async function handleRefine(customNote, overrideEngine = null) {
    if (!selectedGen) return
    const note = (customNote ?? refineNote).trim()
    const eng = overrideEngine || (refineEngine === 'openai' && engines.openai_image_ready ? 'openai' : 'gemini')
    if (!note && !refineExtraRefB64 && eng !== 'local_recomposite') {
      toast.error('Enter a tweak, attach a reference image, or click a Crisp/Taste Pill.')
      return
    }
    const d = await api('POST', '/api/thumb-studio/render', {
      project_id: selectedProjectId || selectedGen.project_id,
      parent_id: selectedGen.id,
      source_mode: 'refine',
      engine: eng,
      face_mode: selectedGen.face_mode || faceMode,
      palette_id: selectedGen.palette_id || paletteId,
      archetype: selectedGen.archetype || archetype,
      headshot_id: refineHeadshotId || selectedGen.headshot_id || headshotId,
      headshot_placement: slots.headshot,
      tweak_note: note,
      extra_ref_b64: refineExtraRefB64,
      extra_ref_label: refineExtraRefName ? `Attached Reference (${refineExtraRefName}) — incorporate cleanly` : '',
    })
    if (d.error) { toast.error(d.error); return }
    setGenerations((prev) => [d, ...prev])
    setSelectedGenId(d.id)
    setRefineNote('')
    setRefineExtraRefB64('')
    setRefineExtraRefName('')
    toast.success(`Refining v${d.version} (${eng})…`)
  }

  async function handleAuditGen(gen) {
    setAuditingId(gen.id)
    try {
      const d = await api('POST', `/api/thumb-studio/generations/${gen.id}/audit`, { title: videoTitle })
      if (d.error) toast.error(d.error)
      else {
        setGenerations((prev) => prev.map((g) => (g.id === gen.id ? d.generation : g)))
        toast.success(`CTR Audit complete: ${d.audit?.overall_score}/10`)
      }
    } finally {
      setAuditingId('')
    }
  }

  async function handleToggleStar(gen) {
    const next = !gen.starred
    const d = await api('POST', `/api/thumb-studio/generations/${gen.id}/star`, { starred: next })
    if (!d.error) {
      setGenerations((prev) => prev.map((g) => (g.id === gen.id ? d.generation : g)))
    }
  }

  async function handleApplyToProducer(gen) {
    if (!selectedProjectId) {
      toast.error('Select a Video Card in the top bar first to attach this thumbnail.')
      return
    }
    const d = await api('POST', `/api/thumb-studio/generations/${gen.id}/apply`, { project_id: selectedProjectId })
    if (d.error) toast.error(d.error)
    else {
      toast.success('Thumbnail attached to Producer Step 4 Packaging!')
      if (onProjectUpdated) onProjectUpdated(selectedProjectId)
    }
  }

  async function handleExportTop3() {
    const starredIds = generations.filter((g) => g.starred && g.status === 'done').slice(0, 3).map((g) => g.id)
    const ids = starredIds.length ? starredIds : (selectedGen?.status === 'done' ? [selectedGen.id] : [])
    if (!ids.length) {
      toast.error('Star 1–3 finished thumbnails first to export for YouTube Test & Compare.')
      return
    }
    const d = await api('POST', '/api/thumb-studio/export-ab', {
      gen_ids: ids,
      project_id: selectedProjectId,
      reveal: true,
    })
    if (d.error) toast.error(d.error)
    else toast.success(`Exported ${d.exported.length} YouTube-ready file(s) to Finder!`)
  }

  // Visual Memory handlers
  async function handleSyncYoutube() {
    setSyncingYt(true)
    try {
      const d = await api('POST', '/api/thumb-studio/library/sync-youtube', { limit: 24 })
      if (d.error) toast.error(d.error)
      else {
        setWinners(d.winners || [])
        toast.success(`Synced ${d.synced} YouTube videos (${d.downloaded} thumbnails downloaded)`)
      }
    } finally {
      setSyncingYt(false)
    }
  }

  async function handleTogglePin(item) {
    const d = await api('PATCH', `/api/thumb-studio/library/${item.id}`, { pinned: item.pinned ? 0 : 1 })
    if (d.error) { toast.error(d.error); return }
    if (item.kind === 'mine') {
      setWinners((prev) => prev.map((x) => (x.id === item.id ? d.item : x)))
    } else {
      setCompetitors((prev) => prev.map((x) => (x.id === item.id ? d.item : x)))
    }
  }

  async function handleAddCompUrl() {
    if (!compUrl.trim()) return
    setAddingComp(true)
    try {
      const d = await api('POST', '/api/thumb-studio/library/competitor', {
        youtube_url: compUrl.trim(),
        archetype: compArch,
        note: compNote.trim(),
      })
      if (d.error) toast.error(d.error)
      else {
        setCompetitors((prev) => [d.item, ...prev])
        setCompUrl('')
        setCompNote('')
        toast.success(`Added "${d.item.title}" to Swipe File`)
      }
    } finally {
      setAddingComp(false)
    }
  }

  async function handleUploadBrandAsset(kind, file, extra = {}) {
    if (!file) return
    const fd = new FormData()
    fd.append('file', file)
    fd.append('kind', kind)
    fd.append('label', extra.label || file.name.replace(/\.[^.]+$/, ''))
    if (extra.emotion) fd.append('emotion', extra.emotion)
    if (extra.direction) fd.append('direction', extra.direction)
    if (extra.autoCutout) fd.append('auto_cutout', '1')
    const d = await apiUpload('/api/thumb-studio/assets', fd)
    if (d.error) { toast.error(d.error); return }
    if (kind === 'headshot') {
      setHeadshots((prev) => [...prev, d.asset])
      setHeadshotId(d.asset.id)
    } else if (kind === 'background') {
      setBackgrounds((prev) => [...prev, d.asset])
      setBgAssetId(d.asset.id)
    } else {
      setForegrounds((prev) => [...prev, d.asset])
      setForegroundPath(d.asset.image_path)
      setForegroundUrl(fileUrl(d.asset.image_path))
    }
    const cutTag = d.asset?.meta?.cutout_engine === 'sam2.1-hiera-small' ? ' (SAM 2.1 auto-cutout)' : ''
    const emotionTag = d.asset?.emotion ? ` · tagged "${d.asset.emotion}"` : ''
    toast.success(`Added "${d.asset.label}"${cutTag}${emotionTag} to Headshot Library`)
  }

  async function handleUploadHeadshotsBatch(fileList) {
    const files = Array.from(fileList || []).filter(Boolean)
    if (!files.length) return
    setUploadingHeadshots(true)
    let added = 0
    try {
      for (const f of files) {
        const fd = new FormData()
        fd.append('file', f)
        fd.append('kind', 'headshot')
        fd.append('label', f.name.replace(/\.[^.]+$/, ''))
        fd.append('auto_cutout', '1')
        const d = await apiUpload('/api/thumb-studio/assets', fd)
        if (d.error) {
          toast.error(`${f.name}: ${d.error}`)
          continue
        }
        if (d.asset) {
          setHeadshots((prev) => [...prev, d.asset])
          setHeadshotId(d.asset.id)
          added += 1
        }
      }
      if (added > 0) {
        toast.success(`Added ${added} headshot${added > 1 ? 's' : ''} with auto-cutout & expression tagging`)
      }
    } finally {
      setUploadingHeadshots(false)
    }
  }

  function startEditHeadshot(hs) {
    if (!hs) return
    setEditingHsId(hs.id)
    setHsLabelDraft(hs.label || '')
    setHsEmotionDraft(hs.emotion || '')
    setHsDirDraft(hs.direction || 'right')
    setConfirmDeleteHsId('')
  }

  async function handleSaveHeadshotMeta(assetId) {
    if (!assetId) return
    const d = await api('PUT', `/api/thumb-studio/assets/${assetId}`, {
      label: hsLabelDraft.trim(),
      emotion: hsEmotionDraft.trim(),
      direction: hsDirDraft,
    })
    if (d.error) { toast.error(d.error); return }
    if (d.asset) {
      setHeadshots((prev) => prev.map((h) => (h.id === assetId ? d.asset : h)))
      setEditingHsId('')
      toast.success(`Updated headshot "${d.asset.label}" (${d.asset.emotion})`)
    }
  }

  async function handleDeleteHeadshot(assetId) {
    if (!assetId) return
    const d = await api('DELETE', `/api/thumb-studio/assets/${assetId}`)
    if (d.error) { toast.error(d.error); return }
    setHeadshots((prev) => {
      const next = prev.filter((h) => h.id !== assetId)
      if (headshotId === assetId) setHeadshotId(next[0]?.id || '')
      return next
    })
    if (editingHsId === assetId) setEditingHsId('')
    setConfirmDeleteHsId('')
    toast.success('Removed headshot from library')
  }

  async function handleCutoutBrandAsset(assetId) {
    if (!assetId) return
    setRemovingBg(true)
    try {
      const d = await api('POST', `/api/thumb-studio/assets/${assetId}/cutout`, { mode: 'portrait' })
      if (d.error) { toast.error(d.error); return }
      if (d.asset) {
        setHeadshots((prev) => prev.map((h) => (h.id === assetId ? d.asset : h)))
        setForegrounds((prev) => prev.map((f) => (f.id === assetId ? d.asset : f)))
        const m = d.cutout_meta || {}
        toast.success(`SAM 2.1 cutout done in ${m.elapsed_sec || '0.4'}s (IoU ${m.iou || '0.95'}) — original safely backed up`)
      }
    } finally {
      setRemovingBg(false)
    }
  }

  async function handleRestoreBrandAsset(assetId) {
    if (!assetId) return
    const d = await api('POST', `/api/thumb-studio/assets/${assetId}/restore`, {})
    if (d.error) { toast.error(d.error); return }
    if (d.asset) {
      setHeadshots((prev) => prev.map((h) => (h.id === assetId ? d.asset : h)))
      setForegrounds((prev) => prev.map((f) => (f.id === assetId ? d.asset : f)))
      if (foregroundPath && d.asset.kind !== 'headshot') {
        setForegroundPath(d.asset.image_path)
        setForegroundUrl(fileUrl(d.asset.image_path))
      }
      toast.success('Restored untouched original image')
    }
  }

  async function handleUpscaleBrandAsset(assetId, scale = 2) {
    if (!assetId) return
    setUpscalingAsset(true)
    try {
      const d = await api('POST', `/api/thumb-studio/assets/${assetId}/upscale`, { scale })
      if (d.error) { toast.error(d.error); return }
      if (d.asset) {
        setHeadshots((prev) => prev.map((h) => (h.id === assetId ? d.asset : h)))
        setForegrounds((prev) => prev.map((f) => (f.id === assetId ? d.asset : f)))
        if (d.asset.kind !== 'headshot') {
          setForegroundPath(d.asset.image_path)
          setForegroundUrl(fileUrl(d.asset.image_path))
        }
        const m = d.upscale_meta || {}
        const outSz = Array.isArray(m.output_size) ? `${m.output_size[0]}×${m.output_size[1]}` : `${scale}×`
        toast.success(`Real-ESRGAN ${scale}× done (${outSz}) in ${m.elapsed_sec || '0.4'}s — original backed up`)
      }
    } finally {
      setUpscalingAsset(false)
    }
  }

  async function handleUploadExternalGen(file) {
    if (!file) return
    const fd = new FormData()
    fd.append('file', file)
    fd.append('project_id', selectedProjectId)
    fd.append('overlay_text', `${line1} / ${line2}`)
    fd.append('archetype', archetype)
    fd.append('palette_id', paletteId)
    const d = await apiUpload('/api/thumb-studio/generations/upload', fd)
    if (d.error) toast.error(d.error)
    else {
      setGenerations((prev) => [d, ...prev])
      setSelectedGenId(d.id)
      setTab('filmstrip')
      toast.success('Imported thumbnail into Filmstrip — ready to audit or refine!')
    }
  }

  async function handleSaveStyleDna() {
    setSavingDna(true)
    try {
      const d = await api('POST', '/api/thumb-studio/style-dna', styleDna)
      if (d.error) toast.error(d.error)
      else toast.success('Channel Style DNA saved')
    } finally {
      setSavingDna(false)
    }
  }

  const pinnedWinnersCount = winners.filter((w) => w.pinned).length
  const starredCount = generations.filter((g) => g.starred && g.status === 'done').length

  return (
    <div className="flex h-full w-full flex-col overflow-hidden bg-[var(--bg)] text-[var(--ink)]">
      {/* Hidden file inputs */}
      <input ref={headshotUploadRef} type="file" multiple accept=".png,.jpg,.jpeg,.webp" className="hidden"
        onChange={(e) => { handleUploadHeadshotsBatch(e.target.files); e.target.value = '' }} />
      <input ref={bgUploadRef} type="file" accept=".png,.jpg,.jpeg,.webp" className="hidden"
        onChange={(e) => { handleUploadBrandAsset('background', e.target.files?.[0]); e.target.value = '' }} />
      <input ref={fgUploadRef} type="file" accept=".png,.jpg,.jpeg,.webp" className="hidden"
        onChange={(e) => { handleUploadBrandAsset('foreground', e.target.files?.[0]); e.target.value = '' }} />
      <input ref={cutoutUploadRef} type="file" accept=".png,.jpg,.jpeg,.webp" className="hidden"
        onChange={(e) => { handleUploadWithRemoveBg(e.target.files?.[0]); e.target.value = '' }} />
      <input ref={compUploadRef} type="file" accept=".png,.jpg,.jpeg,.webp" className="hidden"
        onChange={async (e) => {
          const f = e.target.files?.[0]
          e.target.value = ''
          if (!f) return
          const fd = new FormData()
          fd.append('file', f)
          fd.append('title', f.name.replace(/\.[^.]+$/, ''))
          fd.append('archetype', compArch)
          fd.append('note', compNote)
          const d = await apiUpload('/api/thumb-studio/library/competitor', fd)
          if (d.error) toast.error(d.error)
          else { setCompetitors((prev) => [d.item, ...prev]); toast.success('Added screenshot to Swipe File') }
        }} />
      <input ref={extGenUploadRef} type="file" accept=".png,.jpg,.jpeg,.webp" className="hidden"
        onChange={(e) => { handleUploadExternalGen(e.target.files?.[0]); e.target.value = '' }} />
      <input ref={refineRefUploadRef} type="file" accept=".png,.jpg,.jpeg,.webp" className="hidden"
        onChange={(e) => { handleAttachRefineRefFile(e.target.files?.[0]); e.target.value = '' }} />

      {/* Top Studio Header Bar */}
      <header className="shrink-0 border-b border-[var(--border)] bg-[var(--surface)] px-4 py-2.5">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-3 min-w-0">
            <div className="flex items-center gap-2">
              <div className="flex h-7 w-7 items-center justify-center rounded-[7px] bg-amber-500/15 text-amber-400">
                <ImageIcon className="h-4 w-4" />
              </div>
              <div>
                <h1 className="text-[14px] font-semibold tracking-[-0.02em] leading-none">Thumbnail Lab</h1>
                <p className="text-[10.5px] text-[var(--ink-muted)] mt-0.5">
                  Phase 1: 3-LLM Concept Race · Phase 2: Fine-Tune Thread · Manual Anytime
                </p>
              </div>
            </div>

            {/* Active Video Card Selector */}
            <select
              value={selectedProjectId}
              onChange={(e) => setSelectedProjectId(e.target.value)}
              className="h-7 max-w-[230px] rounded-[6px] border border-[var(--border-strong)] bg-[var(--bg)] px-2 text-[11.5px] text-[var(--ink)] outline-none"
              title="Link to a Video Studio card to auto-load Title, Ticker Logo & Video Slides"
            >
              <option value="">Standalone Thumbnail…</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {(p.ticker ? `[${p.ticker}] ` : '') + (p.title || 'Untitled').slice(0, 38)}
                </option>
              ))}
            </select>
          </div>

          <SegmentedControl options={STUDIO_TABS} value={tab} onChange={setTab} />

          <div className="flex items-center gap-2">
            <Tag tone={pinnedWinnersCount > 0 ? 'ok' : 'warn'}>
              <Star className="h-3 w-3" /> {pinnedWinnersCount} Golden Style
            </Tag>
            <Button variant="secondary" size="xs" onClick={handleExportTop3}>
              <Download className="h-3.5 w-3.5" />
              Export A/B {starredCount > 0 ? `(${starredCount})` : ''}
            </Button>
          </div>
        </div>
      </header>

      {/* Main Scrollable Workspace */}
      <div ref={mainScrollRef} className="flex-1 min-h-0 overflow-y-auto px-4 py-4">
        {loading ? (
          <div className="flex h-64 items-center justify-center gap-2 text-[13px] text-[var(--ink-muted)]">
            <Loader2 className="h-4 w-4 animate-spin" /> Loading Brand Kit &amp; Visual Memory…
          </div>
        ) : (
          <>
            {/* ==================== TAB 3: MANUAL COMPOSER (ESCAPE HATCH ANYTIME) ==================== */}
            {tab === 'composer' && (
              <div className="mx-auto max-w-[1360px] space-y-3">
                {manualParentGenId && (
                  <div className="rounded-[10px] border border-amber-400/40 bg-amber-500/10 px-3.5 py-2 flex items-center justify-between gap-3 flex-wrap">
                    <div className="text-[12px] text-amber-200">
                      <strong>Manual Override Mode:</strong> Move/swap props, wordmarks, text, or face to show your exact thinking — then send this sketch straight back into your Fine-Tune Thread.
                    </div>
                    <div className="flex items-center gap-2">
                      <Button variant="primary" size="xs" onClick={handleSendManualSketchToThread}>
                        <Send className="h-3.5 w-3.5" /> Send Manual Sketch Back to AI →
                      </Button>
                      <Button variant="ghost" size="xs" onClick={() => setManualParentGenId('')}>
                        <X className="h-3.5 w-3.5" /> Cancel Override
                      </Button>
                    </div>
                  </div>
                )}
                <div className="grid grid-cols-1 lg:grid-cols-[1.35fr_1fr] gap-4 items-start">
                {/* LEFT: Sticky Archetypes + Live Interactive 16:9 Canvas + Render Bar */}
                <div className="space-y-3 min-w-0 lg:sticky lg:top-0">
                  {/* Video Context Ribbon */}
                  <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] px-3 py-2 flex items-center gap-2 flex-wrap">
                    <Input
                      value={ticker}
                      onChange={(e) => setTicker(e.target.value.toUpperCase())}
                      placeholder="TICKER"
                      className="w-[82px] h-7 text-[11.5px] font-mono-ui uppercase"
                    />
                    <Input
                      value={videoTitle}
                      onChange={(e) => setVideoTitle(e.target.value)}
                      placeholder="Locked YouTube Title (used for anti-repeat check & CTR synergy)…"
                      className="flex-1 min-w-[180px] h-7 text-[12px]"
                    />
                  </div>

                  {/* 1-Click Archetype Skeleton Bar */}
                  <div className="flex flex-wrap items-center gap-1.5">
                    {archetypes.map((a) => (
                      <button
                        key={a.id}
                        type="button"
                        onClick={() => applyArchetype(a.id)}
                        title={a.desc}
                        className={cn(
                          'shrink-0 rounded-[6px] border px-2.5 py-1 text-[11px] font-medium cursor-pointer transition-colors',
                          archetype === a.id
                            ? 'border-[var(--info)] bg-[var(--info)]/15 text-[var(--ink)]'
                            : 'border-[var(--border)] bg-[var(--surface)] text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                        )}
                      >
                        {a.name}
                      </button>
                    ))}
                  </div>

                  {/* Interactive 16:9 Rough Composition Canvas (Click any layer & drag edges/corners to resize wider/thinner/taller/shorter!) */}
                  <div
                    ref={canvasBoxRef}
                    onMouseDown={() => setActiveLayer('')}
                    className="relative w-full aspect-video rounded-[12px] overflow-hidden border border-[var(--border-strong)] select-none shadow-lg"
                    style={{
                      background: `radial-gradient(ellipse 68% 78% at 45% 48%, ${curPalette.bg_center}, ${curPalette.bg_deep})`,
                    }}
                  >
                    {/* Reusable Background Layer */}
                    {curBg && (
                      <img
                        src={fileUrl(curBg.image_path)}
                        alt={curBg.label}
                        className="absolute inset-0 h-full w-full object-cover pointer-events-none"
                      />
                    )}

                    {/* Draggable + 8-Handle Resizable Proof / Chart / Card Layer */}
                    {propType !== 'none' && slots.proof && (
                      <div
                        data-canvas-layer="proof"
                        onMouseDown={(e) => onLayerMouseDown('proof', e, 'move')}
                        style={{
                          left: `${slots.proof.x}%`,
                          top: `${slots.proof.y}%`,
                          width: `${slots.proof.w}%`,
                          height: `${slots.proof.h}%`,
                        }}
                        className={cn(
                          'absolute z-10 cursor-move flex items-center justify-center rounded-[8px] transition-shadow',
                          activeLayer === 'proof' && 'ring-2 ring-sky-400/95 bg-sky-400/5'
                        )}
                      >
                        <CanvasPropWidget
                          propType={propType}
                          sparkline={sparkline}
                          ticker={ticker}
                          ticker2={ticker2}
                          wordmark1Uri={activeWordmark1Src}
                          wordmark2Uri={activeWordmark2Src}
                          statBadge={statBadge}
                          proofIdea={proofIdea}
                          calendarMonth={calendarMonth}
                          foregroundUrl={foregroundUrl}
                          palette={curPalette}
                          verdictHex={verdictHex}
                          hideBuiltInCallouts={callouts.length > 0}
                        />
                        {activeLayer === 'proof' && (
                          <TransformHandles onStartResize={(mode, e) => onLayerMouseDown('proof', e, mode)} accent="sky" />
                        )}
                      </div>
                    )}

                    {/* Draggable + 8-Handle Resizable Ticker Wordmark Logo Layer */}
                    {propType !== 'versus_card' && activeWordmark1Src && slots.logo && (
                      <div
                        data-canvas-layer="logo"
                        onMouseDown={(e) => onLayerMouseDown('logo', e, 'move')}
                        style={{
                          left: `${slots.logo.x}%`,
                          top: `${slots.logo.y}%`,
                          width: `${slots.logo.w}%`,
                          height: `${slots.logo.h}%`,
                        }}
                        className={cn(
                          'absolute z-30 cursor-move flex items-center rounded-[6px]',
                          activeLayer === 'logo' && 'ring-2 ring-sky-400/95 bg-sky-400/10'
                        )}
                      >
                        <img
                          src={activeWordmark1Src}
                          alt={ticker || 'Logo'}
                          className="h-full w-full object-contain object-left drop-shadow-[0_4px_14px_rgba(0,0,0,0.85)] pointer-events-none"
                        />
                        {activeLayer === 'logo' && (
                          <TransformHandles onStartResize={(mode, e) => onLayerMouseDown('logo', e, mode)} accent="sky" />
                        )}
                      </div>
                    )}

                    {/* Draggable + 8-Handle Resizable Headline Layer (dynamic width/height text scaling!) */}
                    {(line1 || line2) && slots.headline && (
                      <div
                        data-canvas-layer="headline"
                        onMouseDown={(e) => onLayerMouseDown('headline', e, 'move')}
                        style={{
                          left: `${slots.headline.x}%`,
                          top: `${slots.headline.y}%`,
                          width: `${slots.headline.w}%`,
                          height: `${slots.headline.h}%`,
                        }}
                        className={cn(
                          'absolute cursor-move flex flex-col rounded-[6px] p-1',
                          textStyle === 'word_behind_face' ? 'z-10 items-center' : (facePosition === 'center' ? 'z-30 items-center' : 'z-30 items-start'),
                          activeLayer === 'headline' && 'ring-2 ring-sky-400/95 bg-sky-400/5'
                        )}
                      >
                        <CanvasHeadline
                          line1={line1}
                          line2={line2}
                          textStyle={textStyle}
                          verdictHex={verdictHex}
                          verdictColor={verdictColor}
                          palette={curPalette}
                          inline={facePosition === 'center' && textStyle === 'two_tone_split'}
                          slot={slots.headline}
                        />
                        {activeLayer === 'headline' && (
                          <TransformHandles onStartResize={(mode, e) => onLayerMouseDown('headline', e, mode)} accent="sky" />
                        )}
                      </div>
                    )}

                    {/* Optional Verdict Stamp */}
                    <div className="pointer-events-none absolute inset-0 z-30">
                      <CanvasStampAndArrow stampText={stampText} showArrow={showArrow && callouts.length === 0} verdictHex={verdictHex} />
                    </div>

                    {/* Draggable + 8-Handle Resizable Studio Headshot Layer */}
                    {faceMode !== 'no_face' && curHeadshot && slots.headshot && (
                      <div
                        data-canvas-layer="headshot"
                        onMouseDown={(e) => onLayerMouseDown('headshot', e, 'move')}
                        style={{
                          left: `${slots.headshot.x}%`,
                          top: `${slots.headshot.y}%`,
                          width: `${slots.headshot.w}%`,
                          height: `${slots.headshot.h}%`,
                        }}
                        className={cn(
                          'absolute z-20 cursor-move flex items-end justify-center rounded-[6px]',
                          activeLayer === 'headshot' && 'ring-2 ring-amber-400/95'
                        )}
                      >
                        {/* Palette-matched soft studio rim glow behind portrait */}
                        <div
                          className="pointer-events-none absolute inset-x-4 bottom-0 top-6 rounded-full blur-2xl opacity-35"
                          style={{ background: curPalette.accent || '#38BDF8' }}
                        />
                        <img
                          src={fileUrl(curHeadshot.image_path)}
                          alt={curHeadshot.label}
                          className="relative max-h-full max-w-full object-contain object-bottom drop-shadow-[0_10px_28px_rgba(0,0,0,0.9)] pointer-events-none"
                          style={{ transform: slots.headshot.flipX ? 'scaleX(-1)' : 'none' }}
                        />
                        {faceMode === 'clean_plate_lock' && (
                          <span className="pointer-events-none absolute top-1.5 right-1.5 inline-flex items-center gap-1 rounded bg-emerald-500/90 px-1.5 py-0.5 text-[9.5px] font-bold text-black shadow">
                            <Lock className="h-2.5 w-2.5" /> PIXEL-LOCKED
                          </span>
                        )}
                        {activeLayer === 'headshot' && (
                          <TransformHandles onStartResize={(mode, e) => onLayerMouseDown('headshot', e, mode)} accent="amber" />
                        )}
                      </div>
                    )}

                    {/* Interactive Draggable + 8-Handle Resizable Callout Annotations (Arrows & Circled Ovals!) */}
                    {callouts.map((co) => (
                      <div
                        key={co.id}
                        data-canvas-layer={co.id}
                        onMouseDown={(e) => onLayerMouseDown(co.id, e, 'move')}
                        style={{
                          left: `${co.x}%`,
                          top: `${co.y}%`,
                          width: `${co.w}%`,
                          height: `${co.h}%`,
                        }}
                        className={cn(
                          'absolute z-35 cursor-move rounded-[4px]',
                          activeLayer === co.id && 'ring-2 ring-rose-400/95 bg-rose-400/5'
                        )}
                      >
                        <CanvasCalloutItem callout={co} />
                        {activeLayer === co.id && (
                          <TransformHandles onStartResize={(mode, e) => onLayerMouseDown(co.id, e, mode)} accent="rose" />
                        )}
                      </div>
                    ))}

                    {/* YouTube Duration Badge Safe-Zone Overlay */}
                    {showSafeZone && (
                      <div className="pointer-events-none absolute right-2 bottom-2 z-40 flex items-center gap-1.5">
                        <div className="rounded border border-dashed border-rose-400/70 bg-rose-500/15 px-2 py-1 text-[9px] font-mono-ui text-rose-200">
                          YT SAFE ZONE
                        </div>
                        <span className="rounded bg-black/85 px-1.5 py-0.5 font-mono-ui text-[11px] font-bold text-white">
                          16:24
                        </span>
                      </div>
                    )}
                  </div>

                  {/* Direct Manipulation Quick Controls + Face Position Snap */}
                  <div className="flex items-center justify-between gap-2 rounded-[9px] border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 flex-wrap">
                    <div className="flex items-center gap-1.5 text-[11px] flex-wrap">
                      <span className="text-[var(--ink-muted)]">Face:</span>
                      {FACE_POSITIONS.map((fp) => (
                        <button
                          key={fp.value}
                          type="button"
                          onClick={() => applyFacePosition(fp.value)}
                          className={cn(
                            'rounded px-1.5 py-0.5 cursor-pointer text-[10.5px] border transition-colors',
                            (faceMode === 'no_face' ? fp.value === 'none' : facePosition === fp.value)
                              ? 'border-amber-400/70 bg-amber-400/15 text-amber-200 font-semibold'
                              : 'border-transparent text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                          )}
                        >
                          {fp.label}
                        </button>
                      ))}
                      <span className="text-[var(--border-strong)] mx-0.5">|</span>
                      <span className="text-[var(--ink-muted)]">Layer:</span>
                      {['headshot', 'headline', 'proof', 'logo'].map((lk) => (
                        <button
                          key={lk}
                          type="button"
                          onClick={() => setActiveLayer(lk)}
                          className={cn(
                            'rounded px-1.5 py-0.5 capitalize cursor-pointer text-[10.5px]',
                            activeLayer === lk
                              ? 'bg-[var(--surface-active)] text-[var(--ink)] font-semibold'
                              : 'text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                          )}
                        >
                          {lk}
                        </button>
                      ))}
                    </div>
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {activeLayer && (
                        <span className="font-mono-ui text-[10px] text-[var(--ink-muted)] px-1">
                          {selectedCallout
                            ? `${Math.round(selectedCallout.w)}×${Math.round(selectedCallout.h)}%`
                            : (slots[activeLayer] ? `${Math.round(slots[activeLayer].w)}×${Math.round(slots[activeLayer].h)}%` : '')}
                        </span>
                      )}
                      <Button variant="ghost" size="xs" onClick={() => nudgeScale(activeLayer, -5)}>Size −</Button>
                      <Button variant="ghost" size="xs" onClick={() => nudgeScale(activeLayer, 5)}>Size +</Button>
                      <Button variant="ghost" size="xs" onClick={toggleFlipHeadshot} title="Flip headshot horizontally">
                        <FlipHorizontal2 className="h-3.5 w-3.5" /> Flip Face
                      </Button>
                      <Button
                        variant={showSafeZone ? 'secondary' : 'ghost'}
                        size="xs"
                        onClick={() => setShowSafeZone((v) => !v)}
                      >
                        16:24 Zone
                      </Button>
                      <Button variant="ghost" size="xs" onClick={() => applyArchetype(archetype)} title="Reset positions">
                        <RotateCcw className="h-3 w-3" />
                      </Button>
                    </div>
                  </div>
                  <div className="text-[10.5px] text-[var(--ink-muted)] px-0.5">
                    Tip: Click any element on the slide and drag its <strong>4 edges</strong> to make it wider/thinner/taller/shorter, or <strong>4 corners</strong> to scale.
                  </div>

                  {/* Render Mode + Generate Action Bar */}
                  <div className="rounded-[11px] border border-[var(--border)] bg-[var(--surface)] p-3 space-y-2.5">
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <SegmentedControl options={FACE_MODES} value={faceMode} onChange={setFaceMode} />
                      <span className="text-[11px] text-[var(--ink-muted)]">
                        {faceMode === 'no_face'
                          ? 'Zero headshot — clean institutional graphic/chart fills the full 16:9 frame'
                          : faceMode === 'clean_plate_lock'
                            ? 'AI draws graphic with right side empty → your untouched PNG headshot composites cleanly (+ Clean Plate saved)'
                            : 'AI blends & lights your real headshot directly inside the generated scene'}
                      </span>
                    </div>

                    <div className="flex items-center gap-2 flex-wrap">
                      <Button
                        variant="primary"
                        size="sm"
                        disabled={!engines.gemini_image_ready || batchRendering}
                        onClick={() => handleBatch3WayRender('gemini')}
                        title="Generate 3 genuinely different styles side-by-side: Editorial Face-Lock, High-Contrast Stat Shock, and Zero-Face Institutional"
                      >
                        {batchRendering ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                        Generate 3 Distinct Directions
                      </Button>

                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={directSaving}
                        onClick={handleDirectStudioSave}
                        title="Export this exact 1280×720 canvas directly to Filmstrip & Producer with zero AI wait (0.1s)"
                      >
                        {directSaving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
                        Save Direct (No AI)
                      </Button>

                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={!engines.gemini_image_ready}
                        onClick={() => handleRender('gemini')}
                      >
                        Polish 1× {engines.gemini_image_label || 'Nano Banana 3'}
                      </Button>

                      {engines.openai_image_ready && (
                        <Button variant="ghost" size="sm" onClick={() => handleRender('openai')}>
                          <Wand2 className="h-3.5 w-3.5" /> OpenAI
                        </Button>
                      )}

                      <Button variant="ghost" size="sm" onClick={handleChatGPTBridge} title="Copy prompt & reveal staged blueprint + headshot in Finder for ChatGPT.app ($0 extra API)">
                        <FolderOpen className="h-3.5 w-3.5" />
                        ChatGPT Bridge ($0)
                      </Button>

                      <Button variant="ghost" size="sm" onClick={() => extGenUploadRef.current?.click()}>
                        <Upload className="h-3.5 w-3.5" />
                        Import
                      </Button>
                    </div>
                  </div>
                </div>

                {/* RIGHT: Enriched Brand Ingredients (Typography · Props · Wordmarks · Palettes · Headshots · BGs) */}
                <div className="space-y-3 min-w-0">
                  {/* 1. Headline, 5 Typography Styles & Verdict Accents */}
                  <div className="rounded-[11px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                        Copy &amp; Typography Style
                      </span>
                      <div className="flex items-center gap-1">
                        {[
                          { k: 'red', c: '#E62020' },
                          { k: 'green', c: '#14A44D' },
                          { k: 'gold', c: '#E3AD5B' },
                          { k: 'cyan', c: '#0EA5E9' },
                        ].map((opt) => (
                          <button
                            key={opt.k}
                            type="button"
                            onClick={() => setVerdictColor(opt.k)}
                            title={`Accent color: ${opt.k}`}
                            className={cn(
                              'h-4 w-4 rounded-full cursor-pointer border',
                              verdictColor === opt.k ? 'ring-2 ring-white border-white' : 'border-white/25'
                            )}
                            style={{ backgroundColor: opt.c }}
                          />
                        ))}
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-2">
                      <Input value={line1} onChange={(e) => setLine1(e.target.value)} placeholder="Line 1 (Hook)" className="h-8 text-[12px] font-semibold uppercase" />
                      <Input value={line2} onChange={(e) => setLine2(e.target.value)} placeholder="Line 2 (Verdict)" className="h-8 text-[12px] font-semibold uppercase" />
                    </div>

                    {/* 7 1-Click Typography Look Presets */}
                    <div className="flex flex-wrap gap-1">
                      {(textStyles.length ? textStyles : [
                        { id: 'skewed_slab', name: 'Skewed Slab' },
                        { id: 'two_tone_split', name: 'Two-Tone Split' },
                        { id: 'word_behind_face', name: 'Word Behind Face' },
                        { id: 'institutional_gold', name: 'Gold Authority' },
                        { id: 'outlined_giant', name: 'Giant Outlined' },
                        { id: 'breaking_tape', name: 'Breaking Tape' },
                        { id: 'minimal_editorial', name: 'Clean Minimal' },
                      ]).map((ts) => (
                        <button
                          key={ts.id}
                          type="button"
                          onClick={() => {
                            setTextStyle(ts.id)
                            if (ts.id === 'word_behind_face') {
                              applyFacePosition('center', { textStyle: 'word_behind_face' })
                            }
                          }}
                          title={ts.desc || ts.name}
                          className={cn(
                            'rounded-[6px] border px-2 py-0.5 text-[10.5px] font-medium cursor-pointer transition-colors',
                            textStyle === ts.id
                              ? 'border-amber-400 bg-amber-400/15 text-amber-200'
                              : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                          )}
                        >
                          {ts.name}
                        </button>
                      ))}
                    </div>

                    {overlapWords.length > 0 && (
                      <div className="rounded-[6px] bg-amber-500/12 border border-amber-500/30 px-2.5 py-1 text-[11px] text-amber-300">
                        Repeats title word(s): <strong>{overlapWords.join(', ')}</strong> — split the job for higher CTR!
                      </div>
                    )}

                    {/* Stat & Stamp Quick Row */}
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <Input value={statBadge} onChange={(e) => setStatBadge(e.target.value)} placeholder="Stat ($35B)" className="w-[96px] h-7 text-[11.5px] font-mono-ui" />
                      <select
                        value={stampText}
                        onChange={(e) => setStampText(e.target.value)}
                        className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--bg)] px-2 text-[11px] text-[var(--ink)]"
                        title="Optional rotated verdict stamp"
                      >
                        {STAMP_OPTIONS.map((st) => (
                          <option key={st || 'none'} value={st}>{st ? `Stamp: ${st}` : 'No Stamp'}</option>
                        ))}
                      </select>
                    </div>
                  </div>

                  {/* 1B. First-Class Callout Annotations: Arrows & Circled Highlights (Draggable, Resizable, Rotatable!) */}
                  <div className="rounded-[11px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                        Arrows &amp; Circled Highlights ({callouts.length})
                      </span>
                      {callouts.length > 0 && (
                        <button
                          type="button"
                          onClick={() => { setCallouts([]); if (String(activeLayer).startsWith('co_')) setActiveLayer('proof') }}
                          className="text-[10px] text-[var(--ink-muted)] hover:text-rose-400 cursor-pointer"
                        >
                          Clear All
                        </button>
                      )}
                    </div>

                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
                      {CALLOUT_PRESETS.map((cp) => (
                        <button
                          key={cp.type}
                          type="button"
                          onClick={() => addCallout(cp.type, cp.defaultColor)}
                          className="rounded-[6px] border border-[var(--border)] bg-[var(--bg)] hover:border-rose-400/70 hover:text-[var(--ink)] px-2 py-1 text-[10.5px] font-medium text-[var(--ink-secondary)] cursor-pointer transition-colors text-center"
                        >
                          + {cp.label}
                        </button>
                      ))}
                    </div>

                    {/* Active Callout List & Transform/Color/Rotation Controls */}
                    {callouts.length > 0 && (
                      <div className="space-y-2 pt-1.5 border-t border-[var(--border)]">
                        <div className="flex items-center gap-1 flex-wrap">
                          {callouts.map((co, idx) => (
                            <button
                              key={co.id}
                              type="button"
                              onClick={() => setActiveLayer(co.id)}
                              className={cn(
                                'inline-flex items-center gap-1 rounded-[5px] border px-1.5 py-0.5 text-[10px] font-medium cursor-pointer',
                                activeLayer === co.id
                                  ? 'border-rose-400 bg-rose-500/15 text-rose-200'
                                  : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-secondary)]'
                              )}
                            >
                              <span
                                className="h-2 w-2 rounded-full shrink-0"
                                style={{ backgroundColor: CALLOUT_COLORS[co.color] || '#F61F1D' }}
                              />
                              <span>{co.type.replace(/_/g, ' ')} #{idx + 1}</span>
                            </button>
                          ))}
                        </div>

                        {selectedCallout && (
                          <div className="rounded-[8px] border border-rose-400/30 bg-rose-500/[0.06] p-2 space-y-2">
                            <div className="flex items-center justify-between gap-2 flex-wrap">
                              <div className="flex items-center gap-1.5">
                                <span className="text-[10px] text-[var(--ink-muted)]">Color:</span>
                                {Object.entries(CALLOUT_COLORS).map(([ck, hex]) => (
                                  <button
                                    key={ck}
                                    type="button"
                                    onClick={() => updateCallout(selectedCallout.id, { color: ck })}
                                    title={ck}
                                    className={cn(
                                      'h-4 w-4 rounded-full border cursor-pointer',
                                      selectedCallout.color === ck ? 'ring-2 ring-white border-white' : 'border-white/30'
                                    )}
                                    style={{ backgroundColor: hex }}
                                  />
                                ))}
                              </div>
                              <div className="flex items-center gap-1">
                                <Button
                                  variant="ghost"
                                  size="xs"
                                  onClick={() => updateCallout(selectedCallout.id, { flipX: !selectedCallout.flipX })}
                                  title="Flip callout horizontally"
                                >
                                  <FlipHorizontal2 className="h-3 w-3" /> Flip
                                </Button>
                                <Button
                                  variant="ghost"
                                  size="xs"
                                  onClick={() => duplicateCallout(selectedCallout.id)}
                                  title="Duplicate callout"
                                >
                                  <Copy className="h-3 w-3" />
                                </Button>
                                <Button
                                  variant="ghost"
                                  size="xs"
                                  onClick={() => deleteCallout(selectedCallout.id)}
                                  title="Delete callout"
                                  className="text-rose-400 hover:text-rose-300"
                                >
                                  <Trash2 className="h-3 w-3" />
                                </Button>
                              </div>
                            </div>

                            <div className="flex items-center gap-2">
                              <span className="text-[10px] text-[var(--ink-muted)] shrink-0">Rotate:</span>
                              <input
                                type="range"
                                min={-180}
                                max={180}
                                value={selectedCallout.rotation || 0}
                                onChange={(e) => updateCallout(selectedCallout.id, { rotation: Number(e.target.value) })}
                                className="flex-1 accent-rose-400 h-1.5 cursor-pointer"
                              />
                              <span className="font-mono-ui text-[10px] text-[var(--ink-secondary)] w-[34px] text-right">
                                {selectedCallout.rotation || 0}°
                              </span>
                            </div>
                          </div>
                        )}
                      </div>
                    )}
                  </div>

                  {/* 2. Labeled 16-Component Visual Ingredient Picker + Tier 1-4 Official Logos */}
                  <div className="rounded-[11px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                        Visual Ingredients ({Math.max(16, propPresets.length - 1)}) &amp; Tier 1–4 Logos
                      </span>
                      {propType === 'live_chart' && (
                        <div className="flex items-center gap-1">
                          {SPARKLINE_RANGES.map((r) => (
                            <button
                              key={r}
                              type="button"
                              onClick={() => setSparkRange(r)}
                              className={cn(
                                'rounded px-1.5 py-0.5 text-[9.5px] font-mono-ui uppercase cursor-pointer',
                                sparkRange === r ? 'bg-[var(--info)] text-black font-bold' : 'bg-[var(--bg)] text-[var(--ink-muted)]'
                              )}
                            >
                              {r}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* Categorized 16-Component Visual Prop Grid */}
                    <div className="space-y-1.5">
                      {[
                        { cat: 'charts', label: 'Charts' },
                        { cat: 'cards', label: 'Cards & Scorecards' },
                        { cat: 'brand', label: 'Brand & Custom' },
                      ].map(({ cat, label }) => {
                        const list = (propPresets.length ? propPresets : []).filter((p) => (p.cat || 'brand') === cat)
                        if (!list.length) return null
                        return (
                          <div key={cat} className="space-y-1">
                            <div className="text-[9.5px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
                              {label}
                            </div>
                            <div className="flex flex-wrap gap-1">
                              {list.map((pp) => (
                                <button
                                  key={pp.id}
                                  type="button"
                                  onClick={() => {
                                    setPropType(pp.id)
                                    if (pp.id === 'multi_drop_cards') {
                                      applyFacePosition('center', { propType: 'multi_drop_cards' })
                                    }
                                  }}
                                  title={pp.desc || pp.name}
                                  className={cn(
                                    'rounded-[6px] border px-2 py-0.5 text-[10px] font-medium cursor-pointer transition-colors',
                                    propType === pp.id
                                      ? 'border-[var(--info)] bg-[var(--info)]/15 text-[var(--ink)]'
                                      : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                                  )}
                                >
                                  {pp.name}
                                </button>
                              ))}
                            </div>
                          </div>
                        )
                      })}
                    </div>

                    {/* Contextual Ingredient Inputs */}
                    {propType === 'calendar' && (
                      <Input
                        value={calendarMonth}
                        onChange={(e) => setCalendarMonth(e.target.value)}
                        placeholder="Calendar header (e.g. DECEMBER, Q4 EARNINGS)…"
                        className="h-7 text-[11.5px] uppercase"
                      />
                    )}
                    {propType === 'versus_card' && (
                      <div className="flex items-center gap-2">
                        <span className="text-[11px] text-[var(--ink-muted)]">VS Ticker 2:</span>
                        <Input
                          value={ticker2}
                          onChange={(e) => setTicker2(e.target.value.toUpperCase())}
                          placeholder="AMD"
                          className="w-[90px] h-7 text-[11.5px] font-mono-ui uppercase"
                        />
                      </div>
                    )}
                    {['sec_filing', 'stat_hero', 'scorecard_card', 'multi_drop_cards', 'position_card', 'cutoff_line_chart', 'projection_curve', 'support_level_chart', 'bar_growth_chart'].includes(propType) && (
                      <Input
                        value={proofIdea}
                        onChange={(e) => setProofIdea(e.target.value)}
                        placeholder={
                          propType === 'scorecard_card' ? 'Scorecard rows or label (e.g. $200 Target | $27B Meta Deal)…'
                            : propType === 'multi_drop_cards' ? '4 drop percentages (e.g. -35%, -58%, -38%, -52%)…'
                              : propType === 'position_card' ? 'Position label (e.g. MY #1 POSITION · AVG $62)…'
                                : propType === 'cutoff_line_chart' ? 'Cutoff label (e.g. BMNR BUYS · ETH PRICE)…'
                                  : propType === 'projection_curve' ? 'Projection tag (e.g. PROJECTION · $4T BY 2028)…'
                                    : propType === 'support_level_chart' ? 'Support level label (e.g. 200 DAY MA · NOV 2024 LEVELS)…'
                                      : propType === 'sec_filing' ? 'Highlighted filing phrase (e.g. $35B BUYBACK UNLOCK)…'
                                        : 'Caption / label for this ingredient…'
                        }
                        className="h-7 text-[11.5px]"
                      />
                    )}

                    {/* Tier 1–4 Official Logo Library Quick Picker + Logo Style Mode */}
                    <div className="pt-2 border-t border-[var(--border)] space-y-2">
                      <div className="flex items-center justify-between gap-2 flex-wrap">
                        <div className="flex items-center gap-1.5">
                          <span className="text-[10.5px] font-semibold text-[var(--ink-muted)]">
                            {ticker || 'NVDA'} Logo
                          </span>
                          {tickerBrands[(ticker || '').toUpperCase()]?.tier && (
                            <span className="rounded bg-amber-400/15 border border-amber-400/30 px-1 py-0.2 text-[9px] font-mono-ui text-amber-300">
                              T{tickerBrands[(ticker || '').toUpperCase()].tier}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-1 flex-wrap">
                          {LOGO_MODES.map((lm) => (
                            <button
                              key={lm.value}
                              type="button"
                              onClick={() => { setLogoMode(lm.value); setShowLogo(lm.value !== 'hide') }}
                              className={cn(
                                'rounded px-1.5 py-0.5 text-[10px] font-medium cursor-pointer border',
                                logoMode === lm.value
                                  ? 'border-[var(--ok)] bg-[var(--ok)]/15 text-[var(--ink)]'
                                  : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                              )}
                            >
                              {lm.label}
                            </button>
                          ))}
                        </div>
                      </div>

                      {/* 1-Click Tier 1–4 Official Vector Logo Picker */}
                      <div className="space-y-1">
                        {TIER_QUICK_TICKERS.map((grp) => (
                          <div key={grp.tier} className="flex items-center gap-1 flex-wrap">
                            <span className="text-[9px] font-mono-ui uppercase text-[var(--ink-muted)] w-[38px] shrink-0">
                              {grp.tier}
                            </span>
                            {grp.tickers.map((tk) => (
                              <button
                                key={tk}
                                type="button"
                                onClick={() => {
                                  setTicker(tk)
                                  setShowLogo(true)
                                  if (logoMode === 'hide') setLogoMode('white')
                                }}
                                className={cn(
                                  'rounded px-1.5 py-0.5 text-[9.5px] font-mono-ui font-semibold cursor-pointer border transition-colors',
                                  (ticker || '').toUpperCase() === tk
                                    ? 'border-amber-400 bg-amber-400/15 text-amber-200'
                                    : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                                )}
                              >
                                {tk}
                              </button>
                            ))}
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>

                  {/* 2. Brand Color Palettes */}
                  <div className="rounded-[11px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)] flex items-center gap-1.5">
                        <Palette className="h-3.5 w-3.5" /> Brand Color Palette
                      </span>
                      <span className="text-[10.5px] text-[var(--ink-muted)]">{curPalette.name}</span>
                    </div>
                    <div className="grid grid-cols-3 gap-1.5">
                      {palettes.map((p) => (
                        <button
                          key={p.id}
                          type="button"
                          onClick={() => {
                            setPaletteId(p.id)
                            const matchedBg = backgrounds.find((b) => (b.meta?.palette_id || b.emotion) === p.id)
                            if (matchedBg) setBgAssetId(matchedBg.id)
                          }}
                          className={cn(
                            'flex items-center gap-2 rounded-[7px] border px-2 py-1.5 text-left cursor-pointer transition-all',
                            paletteId === p.id
                              ? 'border-[var(--info)] bg-[var(--info)]/10'
                              : 'border-[var(--border)] bg-[var(--bg)] hover:border-[var(--border-strong)]'
                          )}
                        >
                          <span
                            className="h-4 w-4 rounded-full shrink-0 border border-white/20"
                            style={{ background: `linear-gradient(135deg, ${p.bg_center} 50%, ${p.accent} 50%)` }}
                          />
                          <span className="text-[11px] font-medium truncate">{p.name}</span>
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* 3. Real Headshot Pack */}
                  <div className="rounded-[11px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                        Headshot Pack ({headshots.length})
                      </span>
                      <Button variant="ghost" size="xs" disabled={uploadingHeadshots} onClick={() => headshotUploadRef.current?.click()}>
                        {uploadingHeadshots ? <Loader2 className="h-3 w-3 animate-spin" /> : <ImagePlus className="h-3 w-3" />}
                        {uploadingHeadshots ? 'Cutting Out…' : '+ Add Headshots'}
                      </Button>
                    </div>
                    <div className="grid grid-cols-4 gap-1.5">
                      {headshots.map((hs) => (
                        <button
                          key={hs.id}
                          type="button"
                          onClick={() => setHeadshotId(hs.id)}
                          className={cn(
                            'group relative aspect-square rounded-[8px] overflow-hidden border bg-[#111520] cursor-pointer',
                            headshotId === hs.id
                              ? 'border-amber-400 ring-2 ring-amber-400/35'
                              : 'border-[var(--border)] hover:border-[var(--border-strong)]'
                          )}
                        >
                          <img src={fileUrl(hs.image_path)} alt={hs.label} className="h-full w-full object-contain" />
                          {!hs.has_transparency && (
                            <span className="absolute top-1 right-1 rounded bg-amber-500/90 px-1 py-0.2 text-[8px] font-bold text-black">
                              BG
                            </span>
                          )}
                          <span className="absolute inset-x-0 bottom-0 bg-black/75 px-1 py-0.5 text-[9px] text-zinc-200 truncate">
                            {hs.emotion || hs.label}
                          </span>
                        </button>
                      ))}
                    </div>
                    {curHeadshot && (
                      <div className="flex items-center justify-between gap-1.5 pt-1 border-t border-[var(--border)]/60 flex-wrap">
                        <span className="text-[10px] text-[var(--ink-muted)] truncate">
                          {!curHeadshot.has_transparency
                            ? `Opaque BG${curHeadshot.width ? ` · ${curHeadshot.width}×${curHeadshot.height}` : ''}`
                            : curHeadshot.meta?.upscaled_scale
                              ? `${curHeadshot.meta.upscaled_scale}× SR · ${curHeadshot.width}×${curHeadshot.height}`
                              : curHeadshot.width
                                ? `${curHeadshot.width}×${curHeadshot.height} PNG`
                                : 'Transparent PNG'}
                        </span>
                        <div className="flex items-center gap-1 shrink-0">
                          {!curHeadshot.has_transparency && (
                            <Button
                              variant="secondary"
                              size="xs"
                              disabled={removingBg || upscalingAsset}
                              onClick={() => handleCutoutBrandAsset(curHeadshot.id)}
                              title="Run Meta SAM 2.1 on M4 Max GPU to strip background (original backed up)"
                            >
                              {removingBg ? <Loader2 className="h-3 w-3 animate-spin" /> : <Wand2 className="h-3 w-3" />}
                              SAM 2 Cutout
                            </Button>
                          )}
                          <Button
                            variant="ghost"
                            size="xs"
                            disabled={removingBg || upscalingAsset}
                            onClick={() => handleUpscaleBrandAsset(curHeadshot.id, (curHeadshot.width && curHeadshot.width < 650) ? 4 : 2)}
                            title="Sharpen & upscale with Real-ESRGAN on M4 Max MPS GPU (preserves transparency, original backed up)"
                          >
                            {upscalingAsset ? <Loader2 className="h-3 w-3 animate-spin" /> : <Sparkles className="h-3 w-3" />}
                            Upscale {(curHeadshot.width && curHeadshot.width < 650) ? '4×' : '2×'}
                          </Button>
                          {curHeadshot.has_original_backup && (
                            <Button
                              variant="ghost"
                              size="xs"
                              disabled={removingBg || upscalingAsset}
                              onClick={() => handleRestoreBrandAsset(curHeadshot.id)}
                              title="Restore untouched original image"
                            >
                              Restore
                            </Button>
                          )}
                        </div>
                      </div>
                    )}
                  </div>

                  {/* 4. Common Reusable Backgrounds */}
                  <div className="rounded-[11px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                        Reusable Backgrounds ({backgrounds.length})
                      </span>
                      <Button variant="ghost" size="xs" onClick={() => bgUploadRef.current?.click()}>
                        <ImagePlus className="h-3 w-3" /> Upload BG
                      </Button>
                    </div>
                    <div className="grid grid-cols-3 gap-1.5">
                      {backgrounds.map((bg) => (
                        <button
                          key={bg.id}
                          type="button"
                          onClick={() => setBgAssetId(bg.id)}
                          className={cn(
                            'relative aspect-video rounded-[7px] overflow-hidden border cursor-pointer',
                            bgAssetId === bg.id
                              ? 'border-[var(--info)] ring-2 ring-[var(--info)]/35'
                              : 'border-[var(--border)] hover:border-[var(--border-strong)]'
                          )}
                        >
                          <img src={fileUrl(bg.image_path)} alt={bg.label} className="h-full w-full object-cover" />
                          <span className="absolute inset-x-0 bottom-0 bg-black/70 px-1 py-0.5 text-[9px] text-zinc-200 truncate">
                            {bg.label}
                          </span>
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* 5. Video Slides & CEO Cutouts (with 1-Click Remove BG!) */}
                  <div className="rounded-[11px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2">
                    <div className="flex items-center justify-between gap-1.5 flex-wrap">
                      <span className="text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                        Slides &amp; CEO Cutouts
                      </span>
                      <div className="flex items-center gap-1">
                        <Button
                          variant="secondary"
                          size="xs"
                          disabled={removingBg}
                          onClick={() => cutoutUploadRef.current?.click()}
                          title="Upload any CEO photo or prop and automatically strip its background into a clean transparent cutout"
                        >
                          {removingBg ? <Loader2 className="h-3 w-3 animate-spin" /> : <Wand2 className="h-3 w-3" />}
                          Remove BG (SAM 2)
                        </Button>
                        <Button variant="ghost" size="xs" onClick={() => fgUploadRef.current?.click()}>
                          <ImagePlus className="h-3 w-3" /> Raw Upload
                        </Button>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 flex-wrap">
                      {foregroundUrl && (
                        <Button variant="ghost" size="xs" onClick={() => { setForegroundUrl(''); setForegroundPath(''); setPropType('live_chart') }}>
                          <X className="h-3 w-3" /> Clear Image
                        </Button>
                      )}
                      {(() => {
                        const selFg = foregrounds.find((f) => f.image_path === foregroundPath)
                        if (!selFg) return null
                        return (
                          <div className="flex items-center gap-1 ml-auto">
                            {selFg.width > 0 && (
                              <span className="text-[10px] text-[var(--ink-muted)]">{selFg.width}×{selFg.height}</span>
                            )}
                            <Button
                              variant="secondary"
                              size="xs"
                              disabled={upscalingAsset || removingBg}
                              onClick={() => handleUpscaleBrandAsset(selFg.id, (selFg.width && selFg.width < 650) ? 4 : 2)}
                              title="Sharpen & upscale CEO photo or chart with Real-ESRGAN on M4 Max MPS GPU"
                            >
                              {upscalingAsset ? <Loader2 className="h-3 w-3 animate-spin" /> : <Sparkles className="h-3 w-3" />}
                              Upscale {(selFg.width && selFg.width < 650) ? '4×' : '2×'}
                            </Button>
                            {selFg.has_original_backup && (
                              <Button
                                variant="ghost"
                                size="xs"
                                disabled={upscalingAsset || removingBg}
                                onClick={() => handleRestoreBrandAsset(selFg.id)}
                              >
                                Restore
                              </Button>
                            )}
                          </div>
                        )
                      })()}
                    </div>

                    {((videoCtx?.slides?.length || 0) > 0 || foregrounds.length > 0) ? (
                      <div className="grid grid-cols-3 gap-1.5 max-h-[140px] overflow-y-auto pr-0.5">
                        {(videoCtx?.slides || []).map((sl) => (
                          <button
                            key={sl.id}
                            type="button"
                            onClick={() => { setForegroundUrl(sl.url); setForegroundPath(sl.path || ''); setPropType('custom_image') }}
                            className={cn(
                              'relative aspect-video rounded-[6px] overflow-hidden border bg-black cursor-pointer',
                              foregroundUrl === sl.url && propType === 'custom_image' ? 'border-[var(--info)] ring-2 ring-[var(--info)]/35' : 'border-[var(--border)]'
                            )}
                          >
                            <img src={sl.url} alt={sl.label} className="h-full w-full object-cover" />
                            <span className="absolute inset-x-0 bottom-0 bg-black/75 px-1 py-0.5 text-[8.5px] text-zinc-200 truncate">{sl.label}</span>
                          </button>
                        ))}
                        {foregrounds.map((fg) => {
                          const u = fileUrl(fg.image_path)
                          return (
                            <button
                              key={fg.id}
                              type="button"
                              onClick={() => { setForegroundUrl(u); setForegroundPath(fg.image_path); setPropType('custom_image') }}
                              className={cn(
                                'relative aspect-video rounded-[6px] overflow-hidden border bg-[#111] cursor-pointer',
                                foregroundUrl === u && propType === 'custom_image' ? 'border-[var(--info)] ring-2 ring-[var(--info)]/35' : 'border-[var(--border)]'
                              )}
                            >
                              <img src={u} alt={fg.label} className="h-full w-full object-contain" />
                              <span className="absolute inset-x-0 bottom-0 bg-black/75 px-1 py-0.5 text-[8.5px] text-zinc-200 truncate">{fg.label}</span>
                            </button>
                          )
                        })}
                      </div>
                    ) : (
                      <p className="text-[11px] text-[var(--ink-muted)]">
                        Click <strong>Remove BG</strong> to drop any CEO photo (Jensen, Musk, etc.) into a clean cutout, or link a Video Card for 1080p slides.
                      </p>
                    )}

                    {/* Optional Competitor Layout Reference Picker */}
                    {competitors.length > 0 && (
                      <div className="pt-1 border-t border-[var(--border)] flex items-center gap-2">
                        <span className="text-[11px] text-[var(--ink-muted)] shrink-0">Swipe Layout Ref:</span>
                        <select
                          value={competitorRefId}
                          onChange={(e) => setCompetitorRefId(e.target.value)}
                          className="h-7 flex-1 rounded-[6px] border border-[var(--border-strong)] bg-[var(--bg)] px-2 text-[11px] text-[var(--ink)] outline-none"
                        >
                          <option value="">None (use my Golden Winners only)</option>
                          {competitors.map((c) => (
                            <option key={c.id} value={c.id}>
                              [{c.archetype || 'ref'}] {(c.title || '').slice(0, 42)}
                            </option>
                          ))}
                        </select>
                      </div>
                    )}
                  </div>
                </div>
                </div>
              </div>
            )}

            {/* ==================== TAB 1: PHASE 1 — 3-LLM CONCEPT RACE ==================== */}
            {tab === 'race' && (
              <div className="mx-auto max-w-[1280px] space-y-4">
                <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
                  <div className="flex items-center justify-between gap-3 flex-wrap">
                    <div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <h2 className="text-[14px] font-semibold">Phase 1 · 3-LLM Concept Race &amp; Auto-Generated #1 Picks</h2>
                        <Tag tone="ok">{pinnedWinnersCount} Golden Refs · 16 Labeled Ingredients · Tier 1–4 Logos</Tag>
                      </div>
                      <p className="text-[12px] text-[var(--ink-secondary)] mt-0.5">
                        Each engine sees your <strong>Title + Full Script + CTR Analytics + Golden Style Library + 16-Component Ingredient Catalog</strong> (and is free to invent <code>custom</code> visuals), explains <strong>why</strong> its #1 Pick wins, and auto-generates that thumbnail side-by-side.
                      </p>
                    </div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <button
                        type="button"
                        onClick={() => setAutoRenderTopPicks((v) => !v)}
                        className={cn(
                          'h-8 rounded-[7px] border px-2.5 text-[11.5px] font-medium cursor-pointer inline-flex items-center gap-1.5 transition-colors',
                          autoRenderTopPicks
                            ? 'border-emerald-500/50 bg-emerald-500/12 text-emerald-300'
                            : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)]'
                        )}
                        title="Automatically render each engine's #1 Recommended Pick as soon as it finishes thinking"
                      >
                        <StatusDot tone={autoRenderTopPicks ? 'ok' : 'neutral'} />
                        Auto-Generate #1 Picks
                      </button>
                      <Button variant="secondary" size="sm" onClick={() => setTab('composer')}>
                        <Sliders className="h-3.5 w-3.5" /> Go Manual
                      </Button>
                      <Button variant="primary" size="sm" onClick={handleStartConceptRace} disabled={raceStarting || activeRace?.status === 'running'}>
                        {raceStarting || activeRace?.status === 'running'
                          ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          : <Sparkles className="h-3.5 w-3.5" />}
                        {activeRace?.status === 'running' ? 'Racing 3 LLMs…' : 'Run 3-LLM Race'}
                      </Button>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-[120px_1fr] gap-2">
                    <Input value={ticker} onChange={(e) => setTicker(e.target.value.toUpperCase())} placeholder="Ticker" className="h-8 text-[12px] font-mono-ui uppercase" />
                    <Input value={videoTitle} onChange={(e) => setVideoTitle(e.target.value)} placeholder="Locked YouTube Title…" className="h-8 text-[12px]" />
                  </div>
                  <div className="space-y-1">
                    <div className="flex items-center justify-between text-[11px] text-[var(--ink-muted)]">
                      <span>Full Script / Key Beats (auto-loaded from linked Video Card, or paste your script directly)</span>
                      <span className="font-mono-ui">{scriptSummary ? `${scriptSummary.trim().split(/\s+/).length} words loaded` : 'Paste script for sharpest hooks'}</span>
                    </div>
                    <textarea
                      value={scriptSummary}
                      onChange={(e) => setScriptSummary(e.target.value)}
                      rows={4}
                      placeholder="Paste your full script or key numbers/dates/tension here — all 3 LLMs lock onto your Title's exact angle and read this for the strongest supporting proof…"
                      className="w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--bg)] px-3 py-2 text-[12px] text-[var(--ink)] outline-none resize-y"
                    />
                  </div>

                  {/* Headshot Library Strip (AI Concept Race automatically selects from all poses here!) */}
                  <div className="pt-2.5 border-t border-[var(--border)] space-y-2">
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                          Headshot Library ({headshots.length})
                        </span>
                        <span className="text-[11px] text-[var(--ink-muted)] truncate">
                          AI auto-picks the best pose for your title · click any pose to edit emotion/direction
                        </span>
                      </div>
                      <Button
                        variant="secondary"
                        size="xs"
                        disabled={uploadingHeadshots}
                        onClick={() => headshotUploadRef.current?.click()}
                        title="Upload one or multiple new headshots (auto-removes background & tags emotion/direction)"
                      >
                        {uploadingHeadshots ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ImagePlus className="h-3.5 w-3.5" />}
                        {uploadingHeadshots ? 'Adding & Cutting Out…' : '+ Add Headshots'}
                      </Button>
                    </div>
                    <div className="flex items-center gap-2 overflow-x-auto pb-1">
                      {headshots.map((hs) => {
                        const isEdit = editingHsId === hs.id
                        return (
                          <button
                            key={hs.id}
                            type="button"
                            onClick={() => (isEdit ? setEditingHsId('') : startEditHeadshot(hs))}
                            title={`${hs.label} · emotion: ${hs.emotion || 'calm'} · side: ${hs.direction || 'right'} (click to edit)`}
                            className={cn(
                              'relative h-14 w-14 shrink-0 rounded-[8px] overflow-hidden border bg-[#111520] cursor-pointer transition-all',
                              isEdit
                                ? 'border-amber-400 ring-2 ring-amber-400/40'
                                : 'border-[var(--border)] hover:border-[var(--border-strong)]'
                            )}
                          >
                            <img src={fileUrl(hs.image_path)} alt={hs.label} className="h-full w-full object-contain" />
                            <span className="absolute inset-x-0 bottom-0 bg-black/80 px-1 py-0.2 text-[8.5px] text-zinc-200 truncate text-center">
                              {hs.emotion || hs.label}
                            </span>
                          </button>
                        )
                      })}
                      <button
                        type="button"
                        disabled={uploadingHeadshots}
                        onClick={() => headshotUploadRef.current?.click()}
                        className="h-14 w-14 shrink-0 rounded-[8px] border border-dashed border-[var(--border-strong)] bg-[var(--bg)] hover:border-amber-400/60 hover:text-amber-300 text-[var(--ink-muted)] flex flex-col items-center justify-center gap-0.5 cursor-pointer transition-colors"
                        title="Add one or more new headshots from your laptop"
                      >
                        <ImagePlus className="h-3.5 w-3.5" />
                        <span className="text-[9px] font-medium">Add</span>
                      </button>
                    </div>

                    {editingHsId && (() => {
                      const edHs = headshots.find((h) => h.id === editingHsId)
                      if (!edHs) return null
                      return (
                        <div className="rounded-[8px] border border-[var(--border-strong)] bg-[var(--bg)] p-2.5 flex items-end gap-2 flex-wrap">
                          <div className="flex-1 min-w-[130px] space-y-1">
                            <label className="text-[9.5px] uppercase tracking-[0.06em] text-[var(--ink-muted)]">Label</label>
                            <Input value={hsLabelDraft} onChange={(e) => setHsLabelDraft(e.target.value)} className="h-7 text-[11.5px]" placeholder="e.g. Confident Smile" />
                          </div>
                          <div className="flex-1 min-w-[130px] space-y-1">
                            <label className="text-[9.5px] uppercase tracking-[0.06em] text-[var(--ink-muted)]">Emotion / Vibe (AI reads this)</label>
                            <Input value={hsEmotionDraft} onChange={(e) => setHsEmotionDraft(e.target.value)} className="h-7 text-[11.5px]" placeholder="e.g. bullish pointing, skeptical" />
                          </div>
                          <div className="w-[115px] space-y-1">
                            <label className="text-[9.5px] uppercase tracking-[0.06em] text-[var(--ink-muted)]">Best Side</label>
                            <select
                              value={hsDirDraft}
                              onChange={(e) => setHsDirDraft(e.target.value)}
                              className="h-7 w-full rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[11.5px] text-[var(--ink)] outline-none"
                            >
                              <option value="right">Right Side</option>
                              <option value="left">Left Side</option>
                              <option value="center">Center</option>
                            </select>
                          </div>
                          <div className="flex items-center gap-1.5">
                            <Button variant="primary" size="xs" onClick={() => handleSaveHeadshotMeta(edHs.id)}>
                              <Check className="h-3 w-3" /> Save
                            </Button>
                            {confirmDeleteHsId === edHs.id ? (
                              <Button variant="ghost" size="xs" className="bg-rose-600 text-white hover:bg-rose-500" onClick={() => handleDeleteHeadshot(edHs.id)}>
                                Confirm Delete
                              </Button>
                            ) : (
                              <Button variant="ghost" size="xs" className="text-rose-400 hover:bg-rose-500/10" onClick={() => setConfirmDeleteHsId(edHs.id)} title="Remove headshot from library">
                                <Trash2 className="h-3 w-3" />
                              </Button>
                            )}
                            <Button variant="ghost" size="xs" onClick={() => setEditingHsId('')}>
                              <X className="h-3 w-3" />
                            </Button>
                          </div>
                        </div>
                      )
                    })()}
                  </div>
                </div>

                {/* Live Race Contender Columns */}
                {activeRace ? (
                  <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                    {['claude', 'gemini', 'openai'].map((cid) => {
                      const pstate = activeRace.providers?.[cid] || { status: 'idle' }
                      const pdata = activeRace.concepts?.[cid] || { strategy_note: '', concepts: [] }
                      const label = cid === 'claude' ? 'Claude' : cid === 'gemini' ? 'Gemini' : 'ChatGPT'
                      return (
                        <div key={cid} className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-3">
                          <div className="flex items-center justify-between pb-2 border-b border-[var(--border)]">
                            <div className="flex items-center gap-2">
                              <StatusDot
                                tone={pstate.status === 'done' ? 'ok' : pstate.status === 'error' ? 'danger' : 'info'}
                                pulse={pstate.status === 'running'}
                              />
                              <span className="text-[13px] font-semibold">{label}</span>
                            </div>
                            <span className="font-mono-ui text-[10px] text-[var(--ink-muted)] truncate max-w-[140px]">
                              {pstate.model || pstate.status}
                            </span>
                          </div>

                          {pstate.status === 'running' && (
                            <div className="py-10 flex items-center justify-center gap-2 text-[12px] text-[var(--ink-muted)]">
                              <Loader2 className="h-4 w-4 animate-spin" /> Designing concepts…
                            </div>
                          )}

                          {pstate.status === 'error' && (
                            <div className="rounded-[8px] bg-rose-500/10 border border-rose-500/25 p-2.5 text-[11.5px] text-rose-300">
                              {pstate.error}
                            </div>
                          )}

                          {pdata.strategy_note && (
                            <p className="text-[11.5px] text-[var(--ink-secondary)] italic">{pdata.strategy_note}</p>
                          )}

                          {(pdata.concepts || []).map((c, cIdx) => {
                            const isTopPick = cIdx === 0 || c.is_recommended
                            const hs = headshots.find((h) => h.id === c.headshot_id)
                            const topGen = isTopPick ? (pstate.gen || generations.find((g) => g.id === (pstate.gen_id || pdata.recommended_gen_id))) : null
                            return (
                              <div
                                key={c.id}
                                className={cn(
                                  'rounded-[10px] border bg-[var(--bg)] p-3 space-y-2',
                                  isTopPick ? 'border-amber-400/55 ring-1 ring-amber-400/20' : 'border-[var(--border)] opacity-90'
                                )}
                              >
                                <div className="flex items-center justify-between gap-2">
                                  <span className={cn(
                                    'inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider',
                                    isTopPick ? 'bg-amber-400/20 text-amber-300' : 'bg-[var(--surface)] text-[var(--ink-muted)]'
                                  )}>
                                    {isTopPick ? <><Star className="h-3 w-3 fill-current" /> {label}&apos;s #1 Pick</> : 'Runner-Up Option'}
                                  </span>
                                  <div className="flex items-center gap-1 flex-wrap justify-end">
                                    {c.prop_type && (
                                      <span className={cn(
                                        'rounded px-1.5 py-0.5 text-[9.5px] font-mono-ui border',
                                        c.prop_type === 'custom'
                                          ? 'border-violet-400/40 bg-violet-500/15 text-violet-200'
                                          : 'border-sky-400/35 bg-sky-500/12 text-sky-200'
                                      )}>
                                        {c.prop_type === 'custom' ? 'custom prop' : c.prop_type.replace(/_/g, ' ')}
                                      </span>
                                    )}
                                    {(c.callouts || []).slice(0, 2).map((co, cidx) => (
                                      <span key={cidx} className="rounded px-1.5 py-0.5 text-[9.5px] font-mono-ui border border-rose-400/35 bg-rose-500/12 text-rose-200">
                                        {co.type.replace(/_/g, ' ')}
                                      </span>
                                    ))}
                                    <Tag tone={c.word_count <= 4 ? 'ok' : 'warn'}>{c.word_count}w</Tag>
                                  </div>
                                </div>

                                {/* Live Auto-Rendered 16:9 Thumbnail for #1 Recommended Pick! */}
                                {isTopPick && topGen && (
                                  <div className="relative aspect-video w-full rounded-[8px] overflow-hidden border border-[var(--border-strong)] bg-black">
                                    {topGen.status === 'done' && topGen.image_path ? (
                                      <img
                                        src={fileUrl(topGen.image_path)}
                                        alt={c.concept_title}
                                        className="h-full w-full object-cover cursor-pointer"
                                        onClick={() => { setSelectedGenId(topGen.id); setTab('filmstrip') }}
                                      />
                                    ) : topGen.status === 'error' ? (
                                      <div className="h-full w-full flex flex-col items-center justify-center p-3 text-center text-[11px] text-rose-300">
                                        <span className="font-semibold">Render Failed</span>
                                        <span className="mt-0.5 line-clamp-2">{topGen.error_text}</span>
                                      </div>
                                    ) : (
                                      <div className="h-full w-full flex flex-col items-center justify-center gap-1.5 text-[11px] text-zinc-300">
                                        <Loader2 className="h-5 w-5 animate-spin text-amber-400" />
                                        <span>Auto-generating {label}&apos;s #1 Pick…</span>
                                      </div>
                                    )}
                                  </div>
                                )}

                                <div className="flex items-start justify-between gap-2">
                                  <div className="min-w-0">
                                    <div className="text-[12.5px] font-semibold">{c.concept_title}</div>
                                    {(isTopPick && (pdata.golden_ref_matched || pdata.analytics_signal)) && (
                                      <div className="flex items-center gap-1 mt-1 flex-wrap">
                                        {pdata.golden_ref_matched && (
                                          <span className="rounded bg-emerald-500/12 border border-emerald-500/25 px-1.5 py-0.5 text-[9.5px] text-emerald-300 truncate max-w-[190px]">
                                            Ref: {pdata.golden_ref_matched}
                                          </span>
                                        )}
                                        {pdata.analytics_signal && (
                                          <span className="rounded bg-sky-500/12 border border-sky-500/25 px-1.5 py-0.5 text-[9.5px] text-sky-300 truncate max-w-[190px]">
                                            {pdata.analytics_signal}
                                          </span>
                                        )}
                                      </div>
                                    )}
                                  </div>
                                  {hs && !topGen && (
                                    <img
                                      src={fileUrl(hs.image_path)}
                                      alt={hs.label}
                                      className="h-10 w-10 rounded-[6px] object-contain bg-[#111520] border border-[var(--border)] shrink-0"
                                    />
                                  )}
                                </div>

                                <div className="rounded-[7px] bg-[var(--surface)] px-2.5 py-1.5 font-black uppercase tracking-tight text-[13px] flex items-center gap-1.5 flex-wrap">
                                  {c.overlay_line1 && <span className="text-white">{c.overlay_line1}</span>}
                                  {c.overlay_line2 && (
                                    <span className="rounded bg-rose-600 px-1.5 py-0.5 text-white">{c.overlay_line2}</span>
                                  )}
                                  {c.stat_badge && <span className="font-mono-ui text-emerald-400">{c.stat_badge}</span>}
                                </div>

                                {(c.title_overlap_words || []).length > 0 && (
                                  <div className="text-[10.5px] text-amber-400">
                                    Title word overlap: {c.title_overlap_words.join(', ')}
                                  </div>
                                )}

                                {/* Explicit "Why I Recommend This" rationale box for the #1 Pick */}
                                {isTopPick && pdata.recommendation_reason && (
                                  <div className="rounded-[7px] border border-amber-400/25 bg-amber-400/[0.06] px-2.5 py-2 text-[11px] text-amber-100/90 leading-snug">
                                    <strong className="text-amber-300">Why {label} Recommends This: </strong>
                                    {pdata.recommendation_reason}
                                  </div>
                                )}

                                <p className="text-[11px] text-[var(--ink-secondary)] leading-snug">
                                  <strong className="text-[var(--ink)]">Proof:</strong> {c.proof_idea}
                                </p>
                                {!isTopPick && (
                                  <p className="text-[11px] text-[var(--ink-muted)] leading-snug">{c.why_click}</p>
                                )}

                                <div className="flex items-center gap-1.5 pt-1">
                                  {isTopPick && topGen && topGen.status === 'done' ? (
                                    <Button
                                      variant="primary"
                                      size="xs"
                                      className="flex-1"
                                      onClick={() => { setSelectedGenId(topGen.id); setTab('filmstrip') }}
                                    >
                                      <Sparkles className="h-3 w-3" /> Fine-Tune Pick (Phase 2) →
                                    </Button>
                                  ) : (
                                    <Button
                                      variant={isTopPick ? 'primary' : 'secondary'}
                                      size="xs"
                                      className="flex-1"
                                      disabled={!engines.gemini_image_ready || (topGen && topGen.status === 'rendering')}
                                      onClick={() => loadConceptIntoComposer(c, 'gemini')}
                                    >
                                      <Sparkles className="h-3 w-3" /> {isTopPick ? 'Generate #1 Pick →' : 'Generate Runner-Up'}
                                    </Button>
                                  )}
                                  <Button
                                    variant="secondary"
                                    size="xs"
                                    onClick={() => topGen && topGen.status === 'done' ? handleGoManualFromGen(topGen) : loadConceptIntoComposer(c, null)}
                                  >
                                    <Sliders className="h-3 w-3" /> Go Manual
                                  </Button>
                                </div>
                              </div>
                            )
                          })}
                        </div>
                      )
                    })}
                  </div>
                ) : (
                  <div className="rounded-[12px] border border-dashed border-[var(--border-strong)] py-14 text-center">
                    <Sparkles className="mx-auto h-6 w-6 text-[var(--ink-muted)] mb-2" />
                    <div className="text-[13.5px] font-medium">No Concept Race Yet</div>
                    <p className="text-[12px] text-[var(--ink-muted)] mt-1">
                      Click <strong>Run 3-LLM Concept Race</strong> above to get 6 anti-anchored concepts from Claude, Gemini &amp; ChatGPT.
                    </p>
                  </div>
                )}
              </div>
            )}

            {/* ==================== TAB 3: FILMSTRIP, REFINE & VISION CTR AUDIT ==================== */}
            {tab === 'filmstrip' && (
              <div className="mx-auto max-w-[1360px] space-y-4">
                {generations.length === 0 ? (
                  <div className="rounded-[12px] border border-dashed border-[var(--border-strong)] py-14 text-center space-y-2">
                    <ImageIcon className="mx-auto h-7 w-7 text-[var(--ink-muted)]" />
                    <div className="text-[13.5px] font-medium">No Rendered Thumbnails Yet</div>
                    <p className="text-[12px] text-[var(--ink-muted)]">
                      Assemble a rough composition in <strong>1. Rough Composer</strong> or pick a winner in <strong>2. Concept Race</strong>.
                    </p>
                    <div className="flex items-center justify-center gap-2 pt-2">
                      <Button variant="primary" size="sm" onClick={() => setTab('composer')}>Open Rough Composer</Button>
                      <Button variant="secondary" size="sm" onClick={() => extGenUploadRef.current?.click()}>
                        <Upload className="h-3.5 w-3.5" /> Import ChatGPT / Canva Image
                      </Button>
                    </div>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 lg:grid-cols-[1.25fr_1fr] gap-4 items-start">
                    {/* LEFT: Selected Render Preview + Feed Simulator + Filmstrip */}
                    <div className="space-y-3 min-w-0">
                      {selectedGen && (
                        <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-3">
                          <div className="flex items-center justify-between gap-2 flex-wrap">
                            <div className="flex items-center gap-2">
                              <Tag tone="info">v{selectedGen.version}</Tag>
                              <Tag tone="neutral">{selectedGen.engine}</Tag>
                              <Tag tone={selectedGen.face_mode === 'clean_plate_lock' ? 'ok' : 'neutral'}>
                                {selectedGen.face_mode === 'clean_plate_lock' ? 'Pixel-Locked Face' : 'Full AI'}
                              </Tag>
                            </div>
                            <div className="flex items-center gap-1.5 flex-wrap">
                              <Button
                                variant="secondary"
                                size="xs"
                                onClick={() => handleGoManualFromGen(selectedGen)}
                                title="Open this version in Manual Composer to move/swap elements and visually show your thinking"
                              >
                                <Sliders className="h-3.5 w-3.5" /> Go Manual
                              </Button>
                              <Button
                                variant={selectedGen.starred ? 'brand' : 'secondary'}
                                size="xs"
                                onClick={() => handleToggleStar(selectedGen)}
                              >
                                <Star className="h-3.5 w-3.5" />
                                {selectedGen.starred ? 'Starred (A/B)' : 'Star for A/B'}
                              </Button>
                              {selectedGen.clean_plate_path && (
                                <a
                                  href={fileUrl(selectedGen.clean_plate_path)}
                                  download={`CleanPlate_v${selectedGen.version}.png`}
                                  className="inline-flex h-7 items-center gap-1.5 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 text-[11.5px] font-medium hover:bg-[var(--surface-hover)]"
                                >
                                  <Download className="h-3.5 w-3.5" /> Clean Plate (Canva)
                                </a>
                              )}
                              {selectedProjectId && selectedGen.status === 'done' && (
                                <Button variant="primary" size="xs" onClick={() => handleApplyToProducer(selectedGen)}>
                                  <Check className="h-3.5 w-3.5" /> Send to Producer Step 4
                                </Button>
                              )}
                            </div>
                          </div>

                          {/* Hero Image Display */}
                          <div className="relative aspect-video w-full rounded-[10px] overflow-hidden bg-black border border-[var(--border)]">
                            {selectedGen.status === 'rendering' || selectedGen.status === 'queued' ? (
                              <div className="h-full w-full flex flex-col items-center justify-center gap-2 text-[12.5px] text-zinc-300">
                                <Loader2 className="h-6 w-6 animate-spin text-sky-400" />
                                <span>Rendering v{selectedGen.version} via {selectedGen.engine}…</span>
                              </div>
                            ) : selectedGen.status === 'error' ? (
                              <div className="h-full w-full flex flex-col items-center justify-center p-6 text-center text-rose-300 text-[12px]">
                                <div className="font-semibold mb-1">Render Failed</div>
                                <div>{selectedGen.error_text}</div>
                              </div>
                            ) : (
                              <img
                                src={`${fileUrl(selectedGen.image_path)}&v=${selectedGen.version}`}
                                alt={selectedGen.overlay_text || 'Thumbnail'}
                                className="h-full w-full object-cover block"
                              />
                            )}
                          </div>

                          {/* Live YouTube Feed Squint Simulator */}
                          {selectedGen.status === 'done' && (
                            <div className="pt-1 space-y-2">
                              <div className="flex items-center justify-between">
                                <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                                  YouTube Feed Squint Test
                                </span>
                                <SegmentedControl options={FEED_MODES} value={feedMode} onChange={setFeedMode} />
                              </div>

                              {feedMode === 'mobile' ? (
                                <div className="mx-auto max-w-[390px] rounded-[12px] bg-[#0f0f0f] text-[#f1f1f1] p-3 border border-white/10">
                                  <div className="flex gap-2.5">
                                    <div className="relative w-[168px] aspect-video rounded-[7px] overflow-hidden shrink-0">
                                      <img src={fileUrl(selectedGen.image_path)} alt="" className="h-full w-full object-cover" />
                                      <span className="absolute right-1 bottom-1 rounded bg-black/85 px-1 py-0.5 font-mono-ui text-[9.5px] font-bold">16:24</span>
                                    </div>
                                    <div className="min-w-0 flex-1">
                                      <div className="text-[12px] font-semibold leading-snug line-clamp-2">{videoTitle || 'Your YouTube Video Title'}</div>
                                      <div className="text-[10px] text-zinc-400 mt-1">Fundamentals of Investing</div>
                                      <div className="text-[10px] text-zinc-500">18K views · 2 hours ago</div>
                                    </div>
                                  </div>
                                </div>
                              ) : (
                                <div className={cn('rounded-[10px] p-3 grid grid-cols-3 gap-2.5 border', feedMode === 'desktop-light' ? 'bg-white text-[#0f0f0f] border-zinc-300' : 'bg-[#0f0f0f] text-[#f1f1f1] border-white/10')}>
                                  {(competitors[0] ? [competitors[0]] : [null]).map((comp, idx) => (
                                    <div key={idx} className="opacity-70">
                                      <div className="aspect-video rounded-[7px] overflow-hidden bg-zinc-800 mb-1">
                                        {comp?.image_path && <img src={fileUrl(comp.image_path)} alt="" className="h-full w-full object-cover" />}
                                      </div>
                                      <div className="text-[10.5px] font-semibold line-clamp-2">{comp?.title || 'Competitor Video'}</div>
                                    </div>
                                  ))}
                                  <div>
                                    <div className="relative aspect-video rounded-[7px] overflow-hidden ring-2 ring-[var(--info)] mb-1">
                                      <img src={fileUrl(selectedGen.image_path)} alt="" className="h-full w-full object-cover" />
                                      <span className="absolute right-1 bottom-1 rounded bg-black/85 px-1 py-0.5 font-mono-ui text-[9px] text-white">16:24</span>
                                    </div>
                                    <div className="text-[10.5px] font-semibold line-clamp-2">{videoTitle || 'Your YouTube Video Title'}</div>
                                  </div>
                                  {(competitors[1] ? [competitors[1]] : [null]).map((comp, idx) => (
                                    <div key={idx} className="opacity-70">
                                      <div className="aspect-video rounded-[7px] overflow-hidden bg-zinc-800 mb-1">
                                        {comp?.image_path && <img src={fileUrl(comp.image_path)} alt="" className="h-full w-full object-cover" />}
                                      </div>
                                      <div className="text-[10.5px] font-semibold line-clamp-2">{comp?.title || 'Competitor Video'}</div>
                                    </div>
                                  ))}
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      )}

                      {/* Filmstrip Strip (v1 -> v2 -> v3) */}
                      <div className="rounded-[11px] border border-[var(--border)] bg-[var(--surface)] p-3 space-y-2">
                        <div className="flex items-center justify-between">
                          <span className="text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                            Version Filmstrip ({generations.length})
                          </span>
                          <Button variant="ghost" size="xs" onClick={() => extGenUploadRef.current?.click()}>
                            <Upload className="h-3 w-3" /> Import Image
                          </Button>
                        </div>
                        <div className="grid grid-cols-4 sm:grid-cols-5 gap-2">
                          {generations.map((g) => (
                            <div
                              key={g.id}
                              onClick={() => setSelectedGenId(g.id)}
                              className={cn(
                                'group relative aspect-video rounded-[7px] overflow-hidden border bg-black cursor-pointer',
                                selectedGen?.id === g.id
                                  ? 'border-[var(--info)] ring-2 ring-[var(--info)]/35'
                                  : 'border-[var(--border)] hover:border-[var(--border-strong)]'
                              )}
                            >
                              {g.status === 'done' && g.image_path ? (
                                <img src={fileUrl(g.image_path)} alt="" className="h-full w-full object-cover" />
                              ) : (
                                <div className="h-full w-full flex items-center justify-center text-[10px] text-zinc-400">
                                  {g.status === 'error' ? 'Error' : <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                                </div>
                              )}
                              <span className="absolute left-1 top-1 rounded bg-black/80 px-1 py-0.5 font-mono-ui text-[9px] text-white">
                                v{g.version}
                              </span>
                              {g.starred ? (
                                <Star className="absolute right-1 top-1 h-3.5 w-3.5 fill-amber-400 text-amber-400" />
                              ) : null}
                            </div>
                          ))}
                        </div>
                      </div>
                    </div>

                    {/* RIGHT: Conversational Taste Refine Drawer + Vision CTR Audit */}
                    <div className="space-y-3 min-w-0">
                      {selectedGen && (
                        <>
                          {/* Phase 2: Conversational Fine-Tune Thread */}
                          <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
                            <div className="flex items-start justify-between gap-2">
                              <div>
                                <h3 className="text-[13px] font-semibold">Phase 2 · Fine-Tune Thread (v{selectedGen.version} → v{selectedGen.version + 1})</h3>
                                <p className="text-[11.5px] text-[var(--ink-secondary)] mt-0.5">
                                  {selectedGen.clean_plate_path
                                    ? 'Edits the Clean Plate with zero grain & re-composites your exact untouched face.'
                                    : 'Describe exact tweaks like ChatGPT, attach a reference photo, or click Sketch Change to show your layout.'}
                                </p>
                              </div>
                              <Button variant="secondary" size="xs" onClick={() => handleGoManualFromGen(selectedGen)}>
                                <Sliders className="h-3 w-3" /> Sketch Change
                              </Button>
                            </div>

                            {/* Iteration Chain History */}
                            {iterationThread.length > 1 && (
                              <div className="rounded-[8px] border border-[var(--border)] bg-[var(--bg)] p-2 space-y-1 max-h-[110px] overflow-y-auto">
                                {iterationThread.map((step) => (
                                  <button
                                    key={step.id}
                                    type="button"
                                    onClick={() => setSelectedGenId(step.id)}
                                    className={cn(
                                      'w-full flex items-center gap-2 rounded px-1.5 py-1 text-left text-[11px] cursor-pointer',
                                      step.id === selectedGen.id ? 'bg-[var(--surface-active)] text-[var(--ink)] font-medium' : 'text-[var(--ink-muted)] hover:text-[var(--ink)]'
                                    )}
                                  >
                                    <Tag tone={step.id === selectedGen.id ? 'info' : 'neutral'}>v{step.version}</Tag>
                                    <span className="truncate">{step.tweak_note || step.overlay_text || step.source_mode}</span>
                                  </button>
                                ))}
                              </div>
                            )}

                            {/* 1-Click Crispness & Taste Pills */}
                            <div className="flex flex-wrap gap-1.5">
                              {tastePills.map((tp) => (
                                <button
                                  key={tp.id}
                                  type="button"
                                  onClick={() => handleRefine(tp.prompt)}
                                  className="rounded-full border border-[var(--border-strong)] bg-[var(--bg)] px-2.5 py-1 text-[11px] text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:border-[var(--info)] cursor-pointer transition-colors"
                                >
                                  + {tp.label}
                                </button>
                              ))}
                            </div>

                            {/* Swap Headshot Instantly (Zero AI cost if Clean Plate exists!) */}
                            {selectedGen.clean_plate_path && (
                              <div className="rounded-[8px] border border-emerald-500/25 bg-emerald-500/[0.06] p-2.5 space-y-1.5">
                                <div className="text-[11px] font-semibold text-emerald-300">
                                  Instant Local Face Swap (0.2s · $0 AI)
                                </div>
                                <div className="flex items-center gap-2">
                                  <select
                                    value={refineHeadshotId || selectedGen.headshot_id || headshotId}
                                    onChange={(e) => setRefineHeadshotId(e.target.value)}
                                    className="h-7 flex-1 rounded-[6px] border border-[var(--border-strong)] bg-[var(--bg)] px-2 text-[11.5px]"
                                  >
                                    {headshots.map((hs) => (
                                      <option key={hs.id} value={hs.id}>{hs.label} ({hs.emotion})</option>
                                    ))}
                                  </select>
                                  <Button variant="secondary" size="xs" onClick={() => handleRefine('Swap headshot locally', 'local_recomposite')}>
                                    Swap Face Now
                                  </Button>
                                </div>
                              </div>
                            )}

                            {/* Conversational Refinement Input + Mid-Thread Reference Attachment */}
                            <div className="space-y-2">
                              <textarea
                                rows={2}
                                value={refineNote}
                                onChange={(e) => setRefineNote(e.target.value)}
                                onKeyDown={(e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) handleRefine() }}
                                placeholder='Tell it what to change (e.g. "Replace NOT DEC 9 with WATCH THIS DATE, add $35B in red circle, make background pure near-black with zero grain")…'
                                className="w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--bg)] px-2.5 py-2 text-[12px] text-[var(--ink)] outline-none resize-none"
                              />
                              <div className="flex items-center justify-between gap-2 flex-wrap">
                                <div className="flex items-center gap-1.5 flex-wrap">
                                  <Button variant="ghost" size="xs" onClick={() => refineRefUploadRef.current?.click()} title="Attach a cleaner face, CEO photo, or Fiscal chart mid-thread">
                                    <ImagePlus className="h-3.5 w-3.5" />
                                    {refineExtraRefName ? `Attached: ${refineExtraRefName.slice(0, 14)}` : 'Attach Ref Photo'}
                                  </Button>
                                  {refineExtraRefB64 && (
                                    <button
                                      type="button"
                                      onClick={() => { setRefineExtraRefB64(''); setRefineExtraRefName('') }}
                                      className="text-[10.5px] text-rose-400 hover:underline cursor-pointer"
                                    >
                                      Clear
                                    </button>
                                  )}
                                  {engines.openai_image_ready && (
                                    <select
                                      value={refineEngine}
                                      onChange={(e) => setRefineEngine(e.target.value)}
                                      className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--bg)] px-2 text-[11px]"
                                    >
                                      <option value="gemini">Gemini · {engines.gemini_image_label || 'Nano Banana 3'}</option>
                                      <option value="openai">OpenAI gpt-image-1</option>
                                    </select>
                                  )}
                                </div>
                                <Button variant="primary" size="sm" onClick={() => handleRefine()}>
                                  <Send className="h-3.5 w-3.5" /> Iterate v{selectedGen.version + 1}
                                </Button>
                              </div>
                            </div>
                          </div>

                          {/* Vision CTR Audit Scorecard */}
                          <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
                            <div className="flex items-center justify-between">
                              <h3 className="text-[13px] font-semibold flex items-center gap-1.5">
                                <ShieldCheck className="h-4 w-4 text-emerald-400" /> Vision CTR Audit
                              </h3>
                              <Button
                                variant="secondary"
                                size="xs"
                                disabled={selectedGen.status !== 'done' || auditingId === selectedGen.id}
                                onClick={() => handleAuditGen(selectedGen)}
                              >
                                {auditingId === selectedGen.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                                {selectedGen.audit?.overall_score ? 'Re-Audit' : 'Run CTR Audit'}
                              </Button>
                            </div>

                            {selectedGen.audit?.overall_score ? (
                              <div className="space-y-3">
                                <div className="flex items-center gap-3">
                                  <div className={cn(
                                    'flex h-11 w-11 shrink-0 items-center justify-center rounded-full border-2 font-mono-ui text-[14px] font-bold',
                                    selectedGen.audit.overall_score >= 8 ? 'border-[var(--ok)] text-[var(--ok)]'
                                      : selectedGen.audit.overall_score >= 6.5 ? 'border-[var(--warn)] text-[var(--warn)]'
                                        : 'border-[var(--brand)] text-[var(--brand)]'
                                  )}>
                                    {selectedGen.audit.overall_score}
                                  </div>
                                  <div className="min-w-0">
                                    <div className="text-[13px] font-semibold">{selectedGen.audit.verdict}</div>
                                    <div className="text-[11px] text-[var(--ink-muted)] truncate">
                                      vs. &ldquo;{selectedGen.audit.audited_title || videoTitle}&rdquo;
                                    </div>
                                  </div>
                                </div>

                                <div className="grid grid-cols-2 gap-1.5">
                                  {[
                                    ['Mobile 168px', selectedGen.audit.scores?.mobile_legibility],
                                    ['Title Synergy', selectedGen.audit.scores?.title_synergy],
                                    ['Hierarchy', selectedGen.audit.scores?.visual_hierarchy],
                                    ['Emotional Hook', selectedGen.audit.scores?.emotional_hook],
                                  ].map(([lbl, val]) => (
                                    <div key={lbl} className="rounded-[7px] border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1.5 flex items-center justify-between text-[11px]">
                                      <span className="text-[var(--ink-secondary)]">{lbl}</span>
                                      <span className="font-mono-ui font-semibold">{val || 0}/10</span>
                                    </div>
                                  ))}
                                </div>

                                {selectedGen.audit.title_synergy_note && (
                                  <p className="text-[11.5px] text-[var(--ink-secondary)] leading-relaxed">
                                    {selectedGen.audit.title_synergy_note}
                                  </p>
                                )}

                                {(selectedGen.audit.fixes || []).length > 0 && (
                                  <div className="space-y-1.5 pt-2 border-t border-[var(--border)]">
                                    <div className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                                      1-Click Apply Audit Fix
                                    </div>
                                    {selectedGen.audit.fixes.map((fx, i) => (
                                      <button
                                        key={i}
                                        type="button"
                                        onClick={() => handleRefine(fx.fix)}
                                        className="w-full text-left rounded-[7px] border border-[var(--border)] bg-[var(--bg)] hover:border-[var(--info)] px-2.5 py-1.5 cursor-pointer transition-colors"
                                      >
                                        <div className="text-[11.5px] font-medium text-[var(--ink)]">{fx.fix}</div>
                                        <div className="text-[10.5px] text-[var(--ink-muted)]">{fx.why}</div>
                                      </button>
                                    ))}
                                  </div>
                                )}
                              </div>
                            ) : (
                              <p className="text-[12px] text-[var(--ink-muted)]">
                                Run Gemini Vision CTR Audit to score 168px readability, title synergy, and generate 1-click fixes.
                              </p>
                            )}
                          </div>
                        </>
                      )}
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* ==================== TAB 4: CURATED VISUAL MEMORY & STYLE DNA ==================== */}
            {tab === 'memory' && (
              <div className="mx-auto max-w-[1320px] space-y-5">
                {/* 1. My YouTube Winners (Anti-Drift Golden Style Pins) */}
                <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
                  <div className="flex items-center justify-between gap-3 flex-wrap">
                    <div>
                      <h2 className="text-[14px] font-semibold">My YouTube Winners (Curated Visual Memory)</h2>
                      <p className="text-[12px] text-[var(--ink-secondary)]">
                        Auto-synced from <code>youtube_analytics_latest.csv</code> with real CTR % and views. Toggle <strong>★ Golden Style</strong> on the exact 2–5 thumbnails that define your channel look (unpinned experiments are never injected!).
                      </p>
                    </div>
                    <Button variant="primary" size="sm" onClick={handleSyncYoutube} disabled={syncingYt}>
                      {syncingYt ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
                      Sync My YouTube Winners
                    </Button>
                  </div>

                  {winners.length > 0 ? (
                    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">
                      {winners.map((w) => (
                        <div
                          key={w.id}
                          className={cn(
                            'rounded-[10px] border overflow-hidden bg-[var(--bg)] flex flex-col',
                            w.pinned ? 'border-amber-400 ring-1 ring-amber-400/40' : 'border-[var(--border)]'
                          )}
                        >
                          <div className="relative aspect-video bg-black">
                            {w.image_path ? (
                              <img src={fileUrl(w.image_path)} alt={w.title} className="h-full w-full object-cover" />
                            ) : (
                              <div className="h-full w-full flex items-center justify-center text-[10px] text-zinc-500">No Image</div>
                            )}
                            <span className="absolute left-1.5 top-1.5 rounded bg-black/85 px-1.5 py-0.5 font-mono-ui text-[10px] font-bold text-emerald-400">
                              {w.ctr > 0 ? `${w.ctr}% CTR` : (w.archetype || 'Golden Ref')}
                            </span>
                            <button
                              type="button"
                              onClick={() => handleTogglePin(w)}
                              className={cn(
                                'absolute right-1.5 top-1.5 rounded-full p-1 cursor-pointer transition-colors',
                                w.pinned ? 'bg-amber-400 text-black' : 'bg-black/75 text-zinc-300 hover:text-amber-300'
                              )}
                              title={w.pinned ? 'Unpin Golden Style' : 'Pin as Golden Style'}
                            >
                              <Star className={cn('h-3.5 w-3.5', w.pinned && 'fill-current')} />
                            </button>
                          </div>
                          <div className="p-2 space-y-1">
                            <div className="text-[11px] font-medium line-clamp-2 leading-snug">{w.title}</div>
                            {w.recipe?.prop_type && (
                              <div className="flex items-center gap-1 flex-wrap">
                                <span className="rounded bg-sky-500/12 border border-sky-500/25 px-1 py-0.2 text-[9px] font-mono-ui text-sky-300">
                                  {w.recipe.prop_type.replace(/_/g, ' ')}
                                </span>
                                {w.recipe.text_style && (
                                  <span className="rounded bg-amber-500/12 border border-amber-500/25 px-1 py-0.2 text-[9px] font-mono-ui text-amber-300">
                                    {w.recipe.text_style.replace(/_/g, ' ')}
                                  </span>
                                )}
                                {w.recipe.face_position && (
                                  <span className="rounded bg-white/5 border border-white/10 px-1 py-0.2 text-[9px] font-mono-ui text-zinc-300">
                                    face:{w.recipe.face_position}
                                  </span>
                                )}
                              </div>
                            )}
                            <div className="flex items-center justify-between text-[10px] text-[var(--ink-muted)] font-mono-ui">
                              <span>{w.ticker}</span>
                              <span>{w.views > 0 ? `${w.views.toLocaleString()} views` : 'Crisp Ref'}</span>
                            </div>
                            <button
                              type="button"
                              onClick={() => handleCopyVibe(w, false)}
                              className="w-full mt-1 rounded-[5px] border border-[var(--border)] bg-[var(--surface)] py-0.5 text-[10px] font-medium text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:border-[var(--info)] cursor-pointer transition-colors"
                            >
                              Copy This Vibe →
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="py-8 text-center text-[12px] text-[var(--ink-muted)]">
                      Click <strong>Sync My YouTube Winners</strong> to pull your top CTR thumbnails from YouTube Analytics.
                    </div>
                  )}
                </div>

                {/* 2. Competitor Swipe File */}
                <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
                  <div>
                    <h2 className="text-[14px] font-semibold">Competitor Swipe File</h2>
                    <p className="text-[12px] text-[var(--ink-secondary)]">
                      Paste any YouTube URL (auto-downloads thumbnail + title) or upload a screenshot. Used for spatial layout energy only — never copies competitor faces or logos.
                    </p>
                  </div>

                  <div className="flex items-center gap-2 flex-wrap">
                    <Input
                      value={compUrl}
                      onChange={(e) => setCompUrl(e.target.value)}
                      placeholder="Paste YouTube URL (e.g. https://youtube.com/watch?v=…)…"
                      className="flex-1 min-w-[240px] h-8 text-[12px]"
                    />
                    <select
                      value={compArch}
                      onChange={(e) => setCompArch(e.target.value)}
                      className="h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--bg)] px-2 text-[11.5px]"
                    >
                      {archetypes.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
                    </select>
                    <Input
                      value={compNote}
                      onChange={(e) => setCompNote(e.target.value)}
                      placeholder="1-line note on what works…"
                      className="w-[210px] h-8 text-[12px]"
                    />
                    <Button variant="primary" size="sm" onClick={handleAddCompUrl} disabled={addingComp || !compUrl.trim()}>
                      {addingComp ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Add URL'}
                    </Button>
                    <Button variant="secondary" size="sm" onClick={() => compUploadRef.current?.click()}>
                      <Upload className="h-3.5 w-3.5" /> Upload Screenshot
                    </Button>
                  </div>

                  {competitors.length > 0 && (
                    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3 pt-1">
                      {competitors.map((c) => (
                        <div key={c.id} className="rounded-[10px] border border-[var(--border)] overflow-hidden bg-[var(--bg)]">
                          <div className="relative aspect-video bg-black">
                            {c.image_path && <img src={fileUrl(c.image_path)} alt={c.title} className="h-full w-full object-cover" />}
                            <span className="absolute left-1.5 top-1.5 rounded bg-black/80 px-1.5 py-0.5 text-[9.5px] font-medium text-sky-300">
                              {c.archetype || 'ref'}
                            </span>
                            <button
                              type="button"
                              onClick={async () => {
                                await api('DELETE', `/api/thumb-studio/library/${c.id}`)
                                setCompetitors((prev) => prev.filter((x) => x.id !== c.id))
                              }}
                              className="absolute right-1.5 top-1.5 rounded bg-black/75 p-1 text-zinc-400 hover:text-rose-400 cursor-pointer"
                            >
                              <Trash2 className="h-3 w-3" />
                            </button>
                          </div>
                          <div className="p-2 space-y-1">
                            <div className="text-[11px] font-medium line-clamp-1">{c.title}</div>
                            {c.recipe?.prop_type && (
                              <div className="flex items-center gap-1 flex-wrap">
                                <span className="rounded bg-sky-500/12 border border-sky-500/25 px-1 py-0.2 text-[9px] font-mono-ui text-sky-300">
                                  {c.recipe.prop_type.replace(/_/g, ' ')}
                                </span>
                                {c.recipe.text_style && (
                                  <span className="rounded bg-amber-500/12 border border-amber-500/25 px-1 py-0.2 text-[9px] font-mono-ui text-amber-300">
                                    {c.recipe.text_style.replace(/_/g, ' ')}
                                  </span>
                                )}
                                {c.recipe.face_position && (
                                  <span className="rounded bg-white/5 border border-white/10 px-1 py-0.2 text-[9px] font-mono-ui text-zinc-300">
                                    face:{c.recipe.face_position}
                                  </span>
                                )}
                              </div>
                            )}
                            {c.note && <div className="text-[10px] text-[var(--ink-muted)] line-clamp-2 mt-0.5">{c.note}</div>}
                            <button
                              type="button"
                              onClick={() => handleCopyVibe(c, true)}
                              className="w-full mt-1 rounded-[5px] border border-[var(--border)] bg-[var(--surface)] py-0.5 text-[10px] font-medium text-[var(--ink-secondary)] hover:text-[var(--ink)] hover:border-[var(--info)] cursor-pointer transition-colors"
                            >
                              Copy This Vibe →
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* 3. Editable Channel Style DNA */}
                <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <h2 className="text-[14px] font-semibold">Semi-Locked Channel Style DNA</h2>
                      <p className="text-[12px] text-[var(--ink-secondary)]">
                        Injected into every Concept Race and Image Render so your channel stays cohesive across all archetypes.
                      </p>
                    </div>
                    <Button variant="primary" size="sm" onClick={handleSaveStyleDna} disabled={savingDna}>
                      <Save className="h-3.5 w-3.5" /> Save Style DNA
                    </Button>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    <div className="space-y-1">
                      <label className="text-[11px] font-medium text-[var(--ink-muted)]">Typography Rules</label>
                      <textarea
                        rows={2}
                        value={styleDna.typography || ''}
                        onChange={(e) => setStyleDna((s) => ({ ...s, typography: e.target.value }))}
                        className="w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--bg)] px-2.5 py-1.5 text-[12px]"
                      />
                    </div>
                    <div className="space-y-1">
                      <label className="text-[11px] font-medium text-[var(--ink-muted)]">Lighting &amp; Contrast</label>
                      <textarea
                        rows={2}
                        value={styleDna.lighting || ''}
                        onChange={(e) => setStyleDna((s) => ({ ...s, lighting: e.target.value }))}
                        className="w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--bg)] px-2.5 py-1.5 text-[12px]"
                      />
                    </div>
                    <div className="md:col-span-2 space-y-1">
                      <label className="text-[11px] font-medium text-[var(--ink-muted)]">Hard Packaging Guardrails</label>
                      <textarea
                        rows={2}
                        value={styleDna.rules || ''}
                        onChange={(e) => setStyleDna((s) => ({ ...s, rules: e.target.value }))}
                        className="w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--bg)] px-2.5 py-1.5 text-[12px]"
                      />
                    </div>
                  </div>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}
