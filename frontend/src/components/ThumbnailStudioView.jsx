import React, { useState, useEffect, useRef, useCallback, useMemo } from 'react'
import {
  ArrowRight,
  Check,
  Download,
  ExternalLink,
  Eye,
  Image as ImageIcon,
  ImagePlus,
  Layers,
  Loader2,
  Lock,
  Palette,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldCheck,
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
import { Button, Input, SegmentedControl, Tag } from '@/components/ui/primitives'
import { ThumbnailLiveCanvas, DEFAULT_LAYOUT_RECTS, defaultRectsForFacePos } from '@/components/ThumbnailLiveCanvas'

const STUDIO_TABS = [
  { value: 'studio', label: '1. Thumbnail Director' },
  { value: 'library', label: '2. Headshots & Style Library' },
]

const SURGICAL_CHIPS = [
  { id: 'circle_arrow', label: '+ Circle & A→B Arrow', note: 'Add one slightly imperfect hand-drawn white circle around the exact focal turning point and ONE crisp curved white arrow starting from above the lower-left headline and pointing up into the circle (strict A->B connection).' },
  { id: 'calmer_face', label: 'Calmer Expression', note: 'Tone down Tevis\'s facial expression to a calmer, serious, natural direct stare (less animated, keep exact face likeness).' },
  { id: 'text_spacing', label: 'Bigger Text / Fix Spacing', note: 'Make the bottom-left headline 15% larger with equal row height, uniform letter spacing, and crisp punctuation (no squished question mark).' },
  { id: 'harmonize', label: 'Boost Back-Glow Halo', note: 'Strengthen the smooth atmospheric colored back-glow halo (HS-C) behind Tevis\'s head and dark blazer harmonized strictly to the accent palette for strong contrast.' },
  { id: 'darker_contrast', label: 'Darker Crisp Contrast', note: 'Darken the outer background field to 60% near-black shadows with zero grain so the focal point, text, and face pop cleanly at 168px mobile width.' },
]

const FALLBACK_COMPONENT_OPTIONS = {
  background_modes: [
    { id: 'dark_grid', label: 'Dark Grid', desc: 'Deep near-black obsidian/navy with subtle 6% grid — #1 for charts & graphics' },
    { id: 'topic_scene', label: 'Topic Bokeh', desc: 'Deeply darkened f/1.4 bokeh scene tied to the video (data center, silicon, launchpad)' },
    { id: 'studio_mood', label: 'Studio Mood', desc: 'Clean minimal cinema-black studio with subtle harmonized directional spotlight' },
  ],
  topic_scene_presets: [
    { id: 'auto', label: 'Auto', prompt: '' },
    { id: 'data_center', label: 'AI Data Center', prompt: 'Deeply darkened AI GPU data center server corridor with heavy f/1.4 bokeh and faint distant rack LEDs' },
    { id: 'silicon_circuit', label: 'Silicon / Chip', prompt: 'Deeply darkened macro semiconductor wafer & circuit board bokeh receding into near-black shadows' },
    { id: 'space_launchpad', label: 'Space / Launch', prompt: 'Deeply darkened night rocket launchpad horizon with heavy shallow bokeh' },
    { id: 'macro_fed', label: 'Macro / Wall St', prompt: 'Deeply darkened institutional trading-floor bokeh receding into near-black shadows' },
  ],
  pop_glows: [
    { id: 'back_glow_halo', label: 'Back-Glow Halo (Default)' },
    { id: 'neutral_backlight', label: 'Neutral Backlight' },
    { id: 'none', label: 'Clean Dark' },
  ],
  highlight_colors: [
    { id: 'red', label: 'Red (White)' },
    { id: 'green', label: 'Green (Black)' },
    { id: 'yellow', label: 'Yellow (Black)' },
    { id: 'none', label: 'White Only' },
  ],
  box_shapes: [
    { id: 'sharp_rect', label: 'Sharp Box' },
    { id: 'soft_gradient', label: 'Soft Gradient' },
    { id: 'tannor_skew_dual', label: 'Angled Dual' },
    { id: 'none', label: 'No Box' },
  ],
  text_finishes: [
    { id: 'clean_matte', label: 'Clean Matte' },
    { id: 'metallic_glow', label: 'Metallic / Glow' },
  ],
  highlight_modes: [
    { id: 'red_box', label: 'Red Box' },
    { id: 'green_box', label: 'Green Box' },
    { id: 'gold_box', label: 'Gold Box' },
    { id: 'two_tone', label: 'Two-Tone' },
    { id: 'pure_white', label: 'Pure White' },
  ],
  focal_types: [
    { id: 'brand_banner', label: 'Brand Banner' },
    { id: 'chart_cliff', label: 'Cliff Chart' },
    { id: 'mystery_object', label: 'Mystery ? Prop' },
    { id: 'document_quote', label: 'Calendar / Filing' },
    { id: 'chart_dip', label: 'Dip / Level' },
    { id: 'ceo_or_photo', label: 'Photo / CEO' },
    { id: 'topic_visual', label: 'Topic / Stat' },
    { id: 'blurred_ticker', label: 'Curiosity Blur' },
  ],
  puzzle_roles: [
    { id: 'complete_story', label: 'Complete the Story' },
    { id: 'one_word_verdict', label: '1-Word Power Verdict' },
    { id: 'curiosity_blur_loop', label: 'Curiosity Blur Loop' },
    { id: 'binary_question', label: 'Binary Gut Question' },
    { id: 'concrete_stakes', label: 'Concrete Stakes / Proof' },
    { id: 'double_down', label: 'Double Down on Play' },
    { id: 'visual_anchor', label: 'Visual / Time Anchor' },
  ],
  emojis: ['', '🚨', '📉', '📈', '🔥', '👀', '⚠️', '🤯'],
}

const DEFAULT_COMPONENTS = {
  background: { mode: 'dark_grid', grid_id: 'grid_obsidian', description: 'Deep near-black navy studio with faint 6% editorial gridlines', palette_id: 'royal_navy_gold' },
  headshot: { headshot_id: '', second_face_id: '', emotion: 'serious', position: 'right', pop_glow: 'back_glow_halo' },
  text: { line1: '', line2: '', highlight_mode: 'red_box', highlight_color: 'red', box_shape: 'sharp_rect', text_finish: 'clean_matte', highlight_word: '', placement: 'bottom_left' },
  focal_point: { type: 'brand_banner', description: '', hide_branding: false, source_image_path: '', chart_style: 'line', chart_trend: 'down', chart_zone: 'none', chart_zone_label: '', blur_label: 'REDACTED', blur_color: 'red' },
  accessories: { circle: false, arrow: false, underline: false, highlighter: false, stat_pill: false, stat_text: '-54%', stat_color: 'red', verdict_stamp: false, stamp_text: 'LEAKED!', stamp_style: 'ink', red_x: false, vs_badge: false, emoji: '', color: 'white', note: '' },
  narrative: { puzzle_role: 'complete_story', loop_check: '' },
}

const OVERLAP_STOP_WORDS = new Set([
  'THE', 'AND', 'FOR', 'THIS', 'THAT', 'WITH', 'FROM', 'INTO', 'ABOUT', 'YOUR', 'WHAT', 'WHEN',
  'WILL', 'ARE', 'WAS', 'NOT', 'BUT', 'ALL', 'NOW', 'HOW', 'WHY', 'WHO', 'ITS', 'HAS', 'HAVE',
  'STOCK', 'STOCKS', 'SHARE', 'SHARES',
])

function auditThumbnailPackaging(videoTitle = '', line1 = '', line2 = '') {
  const rawThumb = `${line1 || ''} ${line2 || ''}`.trim()
  const thumbWords = rawThumb.split(/\s+/).filter(Boolean)
  const normTokens = (s) =>
    (s || '')
      .toUpperCase()
      .replace(/[^A-Z0-9\s]/g, ' ')
      .split(/\s+/)
      .filter((w) => w.length >= 3 && !OVERLAP_STOP_WORDS.has(w))
  const titleSet = new Set(normTokens(videoTitle))
  const repeated = [...new Set(normTokens(rawThumb).filter((w) => titleSet.has(w)))]
  return {
    wordCount: thumbWords.length,
    repeatedWords: repeated,
    hasQuestion: rawThumb.includes('?'),
    hasTitle: Boolean((videoTitle || '').trim()),
  }
}

function normalizePopGlow(val) {
  const v = (val || 'back_glow_halo').toLowerCase()
  if (v === 'none') return 'none'
  if (v === 'neutral_backlight' || v === 'studio_white') return 'neutral_backlight'
  return 'back_glow_halo'
}

function normalizeFocalType(val) {
  const v = (val || 'brand_banner').toLowerCase()
  if (v === 'text_only') return 'brand_banner'
  return v
}

function fileUrl(path) {
  if (!path) return ''
  return `/api/thumb-studio/file?path=${encodeURIComponent(path)}`
}

function engineLabel(gen) {
  if (!gen) return ''
  const m = (gen.model_used || '').toLowerCase()
  if (m.includes('direct_canvas')) return 'Direct 1280×720'
  if (m.includes('sunburst')) return 'GPT Image 2.6 Sunburst'
  if (m.includes('flare')) return 'GPT Image 2.6 Flare'
  if (m.includes('gpt-image')) return 'GPT Image'
  if (m.includes('nano-banana-3')) return 'Nano Banana 3'
  if (m.includes('nano-banana')) return 'Nano Banana'
  if (gen.engine === 'openai') return 'GPT Image 2.6'
  if (gen.engine === 'chatgpt_bridge') return 'ChatGPT Import'
  return 'Nano Banana 3'
}

function puzzleRoleLabel(roleId, options) {
  const found = (options?.puzzle_roles || FALLBACK_COMPONENT_OPTIONS.puzzle_roles).find((x) => x.id === roleId)
  return found ? found.label : (roleId || 'Complementary Angle').replace(/_/g, ' ')
}

function getComponentDiffBadges(prevComp, nextComp) {
  if (!prevComp || !Object.keys(prevComp).length) return []
  const badges = []
  const p = prevComp || {}
  const n = nextComp || {}
  const pBg = p.background?.mode === 'dark_studio' ? 'dark_grid' : (p.background?.mode || '')
  const nBg = n.background?.mode === 'dark_studio' ? 'dark_grid' : (n.background?.mode || '')
  if (pBg !== nBg) badges.push(`BG: ${nBg.replace('_', ' ')}`)
  else if ((p.background?.description || '') !== (n.background?.description || '')) badges.push('BG scene edited')
  if ((p.background?.palette_id || '') !== (n.background?.palette_id || '')) badges.push(`Palette: ${(n.background?.palette_id || '').split('_')[0]}`)

  if ((p.headshot?.headshot_id || '') !== (n.headshot?.headshot_id || '')) badges.push('Headshot swapped')
  if (normalizePopGlow(p.headshot?.pop_glow) !== normalizePopGlow(n.headshot?.pop_glow)) badges.push(`Glow: ${normalizePopGlow(n.headshot?.pop_glow).replace(/_/g, ' ')}`)
  if ((p.headshot?.position || '') !== (n.headshot?.position || '')) badges.push(`Face: ${n.headshot?.position || 'right'}`)

  const prevTxt = `${p.text?.line1 || ''} ${p.text?.line2 || ''}`.trim()
  const nextTxt = `${n.text?.line1 || ''} ${n.text?.line2 || ''}`.trim()
  if (prevTxt !== nextTxt) badges.push(`Text: "${nextTxt}"`)
  if ((p.text?.highlight_color || '') !== (n.text?.highlight_color || '')) badges.push(`Color: ${n.text?.highlight_color || 'red'}`)
  if ((p.text?.box_shape || '') !== (n.text?.box_shape || '')) {
    const bs = n.text?.box_shape || 'sharp_rect'
    badges.push(`Box: ${bs === 'tannor_skew_dual' ? 'Angled Dual' : bs.replace(/_/g, ' ')}`)
  }
  if ((p.text?.text_finish || '') !== (n.text?.text_finish || '')) badges.push(`Finish: ${(n.text?.text_finish || 'clean_matte').replace('_', ' ')}`)
  if ((p.text?.highlight_word || '') !== (n.text?.highlight_word || '')) badges.push(`Word: ${n.text?.highlight_word || ''}`)

  if (normalizeFocalType(p.focal_point?.type) !== normalizeFocalType(n.focal_point?.type)) badges.push(`Focal: ${normalizeFocalType(n.focal_point?.type).replace(/_/g, ' ')}`)
  else if ((p.focal_point?.description || '') !== (n.focal_point?.description || '')) badges.push('Focal edited')
  if ((p.focal_point?.source_image_path || '') !== (n.focal_point?.source_image_path || '')) badges.push('Focal photo changed')
  if (Boolean(p.focal_point?.hide_branding) !== Boolean(n.focal_point?.hide_branding)) badges.push(n.focal_point?.hide_branding ? 'Hide Logo: ON' : 'Show Logo')

  if (
    Boolean(p.accessories?.circle) !== Boolean(n.accessories?.circle) ||
    Boolean(p.accessories?.arrow) !== Boolean(n.accessories?.arrow) ||
    (p.accessories?.emoji || '') !== (n.accessories?.emoji || '')
  ) {
    const bits = []
    if (n.accessories?.circle) bits.push('Circle')
    if (n.accessories?.arrow) bits.push('Arrow')
    if (n.accessories?.emoji) bits.push(n.accessories.emoji)
    badges.push(bits.length ? `Accessories: ${bits.join('+')}` : 'Accessories: Off')
  }
  return badges
}

function buildComponentDiffSummary(prevComp, nextComp) {
  const diffs = []
  const p = prevComp || {}
  const n = nextComp || {}
  if ((p.background?.mode || '') !== (n.background?.mode || '') || (p.background?.description || '') !== (n.background?.description || '') || (p.background?.palette_id || '') !== (n.background?.palette_id || '')) {
    diffs.push(`Change Background to ${n.background?.mode === 'topic_scene' ? 'topic scene' : 'dark studio'}: ${n.background?.description || n.background?.palette_id}.`)
  }
  if ((p.headshot?.headshot_id || '') !== (n.headshot?.headshot_id || '')) {
    diffs.push('Replace Tevis\'s portrait using the newly attached Host Portrait reference image while preserving lighting harmony.')
  }
  if ((p.headshot?.pop_glow || '') !== (n.headshot?.pop_glow || '') || (p.headshot?.position || '') !== (n.headshot?.position || '')) {
    diffs.push(`Update portrait position to "${n.headshot?.position || 'right'}" and rim glow to "${n.headshot?.pop_glow || 'harmonized'}".`)
  }
  const prevTxt = `${p.text?.line1 || ''} ${p.text?.line2 || ''}`.trim()
  const nextTxt = `${n.text?.line1 || ''} ${n.text?.line2 || ''}`.trim()
  if (
    prevTxt !== nextTxt ||
    (p.text?.highlight_color || '') !== (n.text?.highlight_color || '') ||
    (p.text?.box_shape || '') !== (n.text?.box_shape || '') ||
    (p.text?.text_finish || '') !== (n.text?.text_finish || '') ||
    (p.text?.highlight_word || '') !== (n.text?.highlight_word || '')
  ) {
    diffs.push(
      `Update bottom-left Option D headline (EQUAL row height) to Line 1: "${n.text?.line1 || ''}" / Line 2: "${n.text?.line2 || ''}" ` +
      `— color=${n.text?.highlight_color || 'red'}, box_shape=${n.text?.box_shape || 'sharp_rect'}, finish=${n.text?.text_finish || 'clean_matte'} on "${n.text?.highlight_word || ''}".`
    )
  }
  if ((p.focal_point?.type || '') !== (n.focal_point?.type || '') || (p.focal_point?.description || '') !== (n.focal_point?.description || '') || (p.focal_point?.source_image_path || '') !== (n.focal_point?.source_image_path || '')) {
    diffs.push(`Update upper-left Main Focal Point (${n.focal_point?.type || 'chart'}): ${n.focal_point?.description || 'use attached focal image'}.`)
  }
  if (Boolean(p.focal_point?.hide_branding) !== Boolean(n.focal_point?.hide_branding)) {
    diffs.push(n.focal_point?.hide_branding ? 'Remove ALL company names, tickers, and brand logos.' : 'Include a small clean company logo near the focal point.')
  }
  if (
    Boolean(p.accessories?.circle) !== Boolean(n.accessories?.circle) ||
    Boolean(p.accessories?.arrow) !== Boolean(n.accessories?.arrow) ||
    (p.accessories?.emoji || '') !== (n.accessories?.emoji || '') ||
    (p.accessories?.note || '') !== (n.accessories?.note || '')
  ) {
    const accBits = []
    if (n.accessories?.circle) accBits.push('imperfect hand-drawn circle')
    if (n.accessories?.arrow) accBits.push('curved arrow')
    if (n.accessories?.emoji) accBits.push(`emoji ${n.accessories.emoji}`)
    diffs.push(accBits.length ? `Accessories: include ${accBits.join(' + ')} (${n.accessories?.note || 'pointing to focal point'}).` : 'Remove circles, arrows, and emojis for a clean minimal look.')
  }
  return diffs.join(' ')
}

export function ThumbnailStudioView({
  projects = [],
  initialProjectId = null,
  onProjectUpdated,
  onOpenTitleLab,
  embedded = false,
  syncKey = '',
}) {
  const [tab, setTab] = useState('studio')
  const [selectedProjectId, setSelectedProjectId] = useState(initialProjectId || '')
  const [loading, setLoading] = useState(true)

  // Bootstrap state
  const [palettes, setPalettes] = useState([])
  const [componentOptions, setComponentOptions] = useState(FALLBACK_COMPONENT_OPTIONS)
  const [winners, setWinners] = useState([])
  const [headshots, setHeadshots] = useState([])
  const [foregrounds, setForegrounds] = useState([])
  const [studioPacks, setStudioPacks] = useState({ backdrops: [], grids: [], props: [] })
  const [wordmarkBannerUri, setWordmarkBannerUri] = useState('')
  const [generations, setGenerations] = useState([])
  const [races, setRaces] = useState([])
  const [engines, setEngines] = useState({})
  const [videoCtx, setVideoCtx] = useState(null)

  // Title Creative Brief Gate state
  const [titleDraft, setTitleDraft] = useState('')
  const [tickerDraft, setTickerDraft] = useState('')
  const [lockingTitle, setLockingTitle] = useState(false)
  const [editingLockedTitle, setEditingLockedTitle] = useState(false)

  // Concept Race state
  const [activeRace, setActiveRace] = useState(null)
  const [racingConcepts, setRacingConcepts] = useState(false)
  const [selectedConceptId, setSelectedConceptId] = useState('')

  // The 5 Cyclable Building Blocks
  const [comp, setComp] = useState(DEFAULT_COMPONENTS)
  const [styleAnchorId, setStyleAnchorId] = useState('')
  const [faceMode, setFaceMode] = useState('full_ai')
  const [openaiTier, setOpenaiTier] = useState('flare')
  const [uploadingFocal, setUploadingFocal] = useState(false)
  const [generatingProp, setGeneratingProp] = useState(false)
  const [savingDirect, setSavingDirect] = useState(false)
  const [showSlidePicker, setShowSlidePicker] = useState(false)

  // Stage, Live Interactive Blueprint, Dual-Model Comparison & Surgical Iteration state
  const [stageView, setStageView] = useState('live') // 'live' | 'render'
  const [layoutRects, setLayoutRects] = useState(DEFAULT_LAYOUT_RECTS)
  const [activeGenId, setActiveGenId] = useState('')
  const [dualCompareIds, setDualCompareIds] = useState([])
  const [previewMode, setPreviewMode] = useState('full') // 'full' | 'mobile'
  const [tweakNote, setTweakNote] = useState('')
  const [rendering, setRendering] = useState(false)
  const [auditingGenId, setAuditingGenId] = useState('')
  const [applyingGenId, setApplyingGenId] = useState('')
  const [importingExternal, setImportingExternal] = useState(false)
  const [stagingBridge, setStagingBridge] = useState(false)

  // Headshots & Reference Library tab state
  const [uploadingHeadshots, setUploadingHeadshots] = useState(false)
  const [editingHsId, setEditingHsId] = useState('')
  const [hsLabelDraft, setHsLabelDraft] = useState('')
  const [hsEmotionDraft, setHsEmotionDraft] = useState('')
  const [hsDirDraft, setHsDirDraft] = useState('right')
  const [confirmDeleteHsId, setConfirmDeleteHsId] = useState('')
  const [syncingYt, setSyncingYt] = useState(false)

  const liveCanvasRef = useRef(null)
  const focalFileInputRef = useRef(null)
  const importGenInputRef = useRef(null)
  const hsUploadInputRef = useRef(null)

  const loadBootstrap = useCallback(async (pid = selectedProjectId, quiet = false) => {
    if (!quiet) setLoading(true)
    try {
      const q = pid ? `?project_id=${encodeURIComponent(pid)}` : ''
      const d = await api('GET', `/api/thumb-studio/bootstrap${q}`)
      if (d?.ok) {
        setPalettes(d.palettes || [])
        setComponentOptions(d.component_options || FALLBACK_COMPONENT_OPTIONS)
        setWinners(d.winners || [])
        const hsList = d.headshots || []
        setHeadshots(hsList)
        setForegrounds(d.foregrounds || [])
        setStudioPacks(d.studio_packs || { backdrops: [], grids: [], props: [] })
        setGenerations(d.generations || [])
        setRaces(d.races || [])
        setEngines(d.engines || {})
        setVideoCtx(d.video_context || null)

        const vc = d.video_context
        if (vc) {
          setTitleDraft(vc.title || '')
          setTickerDraft(vc.ticker || '')
          const brief = vc.title_brief || {}
          setComp((prev) => ({
            ...prev,
            headshot: {
              ...prev.headshot,
              headshot_id: prev.headshot.headshot_id || hsList[0]?.id || '',
            },
            focal_point: {
              ...prev.focal_point,
              hide_branding: Boolean(brief.hide_ticker_branding),
            },
          }))
        } else {
          setComp((prev) => ({
            ...prev,
            headshot: {
              ...prev.headshot,
              headshot_id: prev.headshot.headshot_id || hsList[0]?.id || '',
            },
          }))
        }

        // Hydrate latest race & generation scoped to this project
        const projRaces = pid ? (d.races || []).filter((r) => r.project_id === pid) : (d.races || [])
        if (projRaces.length) setActiveRace(projRaces[0])
        else setActiveRace(null)

        const projGens = pid ? (d.generations || []).filter((g) => g.project_id === pid) : (d.generations || [])
        if (projGens.length) {
          const firstDone = projGens.find((g) => g.status === 'done') || projGens[0]
          setActiveGenId((cur) => (cur && projGens.some((g) => g.id === cur) ? cur : firstDone.id))
          if (!quiet) {
            setStageView(projGens.some((g) => g.status === 'done') ? 'render' : 'live')
          }
        } else {
          setActiveGenId('')
          if (!quiet) setStageView('live')
        }
      }
    } catch (e) {
      toast.error(`Thumbnail Studio load failed: ${e}`)
    } finally {
      if (!quiet) setLoading(false)
    }
  }, [selectedProjectId])

  useEffect(() => {
    if (initialProjectId && initialProjectId !== selectedProjectId) {
      setSelectedProjectId(initialProjectId)
    }
  }, [initialProjectId])

  useEffect(() => {
    setDualCompareIds([])
    setSelectedConceptId('')
    setEditingLockedTitle(false)
    loadBootstrap(selectedProjectId)
  }, [selectedProjectId])

  useEffect(() => {
    if (syncKey && selectedProjectId) {
      loadBootstrap(selectedProjectId, true)
    }
  }, [syncKey])

  // Fetch crisp real SVG company wordmark banner whenever ticker changes
  const activeTicker = (tickerDraft || videoCtx?.ticker || '').trim().toUpperCase()
  useEffect(() => {
    let alive = true
    if (!activeTicker) {
      setWordmarkBannerUri('')
      return () => { alive = false }
    }
    api('GET', `/api/thumb-studio/wordmark/${encodeURIComponent(activeTicker)}`)
      .then((d) => {
        if (alive && d?.ok) {
          setWordmarkBannerUri(d.svg_banner_uri || d.svg_color_uri || d.svg_white_uri || '')
        }
      })
      .catch(() => {})
    return () => { alive = false }
  }, [activeTicker])

  // Poll while any concept race or generation is running/rendering
  const anyGenRendering = useMemo(
    () => generations.some((g) => g.status === 'rendering' || g.status === 'queued'),
    [generations]
  )
  const raceRunning = useMemo(() => {
    if (!activeRace) return false
    const provs = Object.values(activeRace.providers || {})
    return activeRace.status === 'running' || provs.some((p) => p?.status === 'running' || p?.gen?.status === 'rendering')
  }, [activeRace])

  useEffect(() => {
    if (!anyGenRendering && !raceRunning) return
    const timer = setInterval(async () => {
      if (raceRunning && activeRace?.id) {
        const rd = await api('GET', `/api/thumb-studio/concept-races/${activeRace.id}`)
        if (rd?.id) setActiveRace(rd)
      }
      if (anyGenRendering) {
        const q = selectedProjectId ? `?project_id=${encodeURIComponent(selectedProjectId)}` : ''
        const bd = await api('GET', `/api/thumb-studio/bootstrap${q}`)
        if (bd?.ok) {
          setGenerations(bd.generations || [])
        }
      }
    }, 2400)
    return () => clearInterval(timer)
  }, [anyGenRendering, raceRunning, activeRace?.id, selectedProjectId])

  const projectGens = useMemo(() => {
    if (!selectedProjectId) return generations
    return generations.filter((g) => g.project_id === selectedProjectId)
  }, [generations, selectedProjectId])

  const activeGen = useMemo(
    () => projectGens.find((g) => g.id === activeGenId) || projectGens[0] || null,
    [projectGens, activeGenId]
  )

  const dualPair = useMemo(() => {
    if (dualCompareIds.length < 2) return []
    return dualCompareIds
      .map((id) => projectGens.find((g) => g.id === id))
      .filter(Boolean)
  }, [dualCompareIds, projectGens])

  const titleBrief = videoCtx?.title_brief || null
  const isTitleLocked = selectedProjectId
    ? Boolean(videoCtx?.title_locked || titleBrief?.title_locked)
    : Boolean(titleDraft.trim())

  const flatConcepts = useMemo(() => {
    if (!activeRace?.concepts) return []
    const out = []
    for (const cid of ['claude', 'gemini', 'openai']) {
      const bundle = activeRace.concepts[cid]
      const prov = activeRace.providers?.[cid] || {}
      const list = bundle?.concepts || []
      if (list[0]) {
        out.push({
          ...list[0],
          _provider: cid,
          _providerLabel: cid === 'claude' ? 'Claude' : cid === 'gemini' ? 'Gemini' : 'ChatGPT',
          _reason: bundle?.recommendation_reason || bundle?.strategy_note || '',
          _gen: prov.gen || null,
        })
      }
    }
    return out
  }, [activeRace])

  const headlineWords = useMemo(() => {
    return `${comp.text.line1 || ''} ${comp.text.line2 || ''}`
      .trim()
      .split(/\s+/)
      .filter(Boolean)
  }, [comp.text.line1, comp.text.line2])

  const livePackagingAudit = useMemo(() => {
    const activeTitle = (titleBrief?.locked_title || titleDraft || '').trim()
    return auditThumbnailPackaging(activeTitle, comp.text.line1, comp.text.line2)
  }, [titleBrief?.locked_title, titleDraft, comp.text.line1, comp.text.line2])

  const setTextPlacementMode = useCallback((nextPlacement) => {
    const mode = nextPlacement === 'top_left' ? 'top_left' : 'bottom_left'
    setComp((prev) => ({ ...prev, text: { ...prev.text, placement: mode } }))
    setLayoutRects(defaultRectsForFacePos(comp.headshot.position || 'right', mode))
  }, [comp.headshot.position])

  const pendingDiffBadges = useMemo(() => {
    if (!activeGen || activeGen.status !== 'done') return []
    return getComponentDiffBadges(activeGen.components, comp)
  }, [activeGen, comp])

  function applyConceptToComponents(c, { renderNow = true } = {}) {
    if (!c) return null
    setSelectedConceptId(c.id || '')
    const cc = c.components || {}
    const next = {
      background: {
        mode: cc.background?.mode === 'dark_studio' ? 'dark_grid' : (cc.background?.mode || 'dark_grid'),
        description: cc.background?.description || c.composition_brief || '',
        palette_id: cc.background?.palette_id || c.palette_id || 'royal_navy_gold',
      },
      headshot: {
        headshot_id: cc.headshot?.headshot_id || c.headshot_id || headshots[0]?.id || '',
        emotion: cc.headshot?.emotion || c.headshot_emotion || 'serious',
        position: cc.headshot?.position || c.face_position || 'right',
        pop_glow: normalizePopGlow(cc.headshot?.pop_glow),
      },
      text: {
        line1: (cc.text?.line1 ?? c.overlay_line1 ?? '').toUpperCase(),
        line2: (cc.text?.line2 ?? c.overlay_line2 ?? '').toUpperCase(),
        highlight_mode: cc.text?.highlight_mode || (c.verdict_color === 'green' ? 'green_box' : 'red_box'),
        highlight_color: cc.text?.highlight_color || (c.verdict_color === 'green' ? 'green' : c.verdict_color === 'gold' ? 'yellow' : 'red'),
        box_shape: cc.text?.box_shape || (cc.text?.highlight_mode === 'pure_white' || cc.text?.highlight_mode === 'two_tone' ? 'none' : 'sharp_rect'),
        text_finish: cc.text?.text_finish || 'clean_matte',
        highlight_word: (cc.text?.highlight_word || '').toUpperCase(),
        placement: cc.text?.placement || 'bottom_left',
      },
      focal_point: {
        type: normalizeFocalType(cc.focal_point?.type || 'brand_banner'),
        description: cc.focal_point?.description || c.proof_idea || '',
        hide_branding: Boolean(cc.focal_point?.hide_branding || c.hide_branding || titleBrief?.hide_ticker_branding || cc.focal_point?.type === 'mystery_object'),
        source_image_path: cc.focal_point?.source_image_path || comp.focal_point.source_image_path || '',
        chart_style: cc.focal_point?.chart_style || 'line',
        chart_trend: cc.focal_point?.chart_trend || (cc.focal_point?.type === 'chart_dip' ? 'v' : 'down'),
        chart_zone: cc.focal_point?.chart_zone || 'none',
        chart_zone_label: cc.focal_point?.chart_zone_label || '',
      },
      accessories: {
        ...DEFAULT_COMPONENTS.accessories,
        circle: cc.accessories?.circle ?? false,
        arrow: cc.accessories?.arrow ?? false,
        emoji: cc.accessories?.emoji || '',
        note: cc.accessories?.note || '',
      },
      narrative: {
        puzzle_role: cc.narrative?.puzzle_role || c.puzzle_role || 'complete_story',
        loop_check: cc.narrative?.loop_check || c.loop_check || c.why_click || '',
      },
    }
    setComp(next)
    setLayoutRects(defaultRectsForFacePos(next.headshot.position || 'right'))
    if (c._gen?.id && c._gen?.status === 'done') {
      setActiveGenId(c._gen.id)
      setDualCompareIds([])
      setStageView('render')
      toast.success(`Loaded "${c.concept_title}"`)
      return next
    }
    if (renderNow) {
      handleRender({ mode: 'dual', parentGen: null, compOverride: next })
    } else {
      setStageView('live')
      toast.success(`Loaded "${c.concept_title}" onto Live Canvas — drag/resize or click Polish!`)
    }
    return next
  }

  function selectGeneration(g) {
    if (!g) return
    setActiveGenId(g.id)
    setDualCompareIds([])
    setStageView(g.status === 'done' ? 'render' : 'live')
    if (g.components && Object.keys(g.components).length > 0) {
      setComp((prev) => ({
        background: { ...prev.background, ...(g.components.background || {}) },
        headshot: {
          ...prev.headshot,
          ...(g.components.headshot || {}),
          pop_glow: normalizePopGlow(g.components.headshot?.pop_glow ?? prev.headshot.pop_glow),
        },
        text: { ...prev.text, ...(g.components.text || {}) },
        focal_point: {
          ...prev.focal_point,
          ...(g.components.focal_point || {}),
          type: normalizeFocalType(g.components.focal_point?.type ?? prev.focal_point.type),
        },
        accessories: { ...prev.accessories, ...(g.components.accessories || {}) },
        narrative: { ...prev.narrative, ...(g.components.narrative || {}) },
      }))
    }
  }

  async function handleLockTitle() {
    const clean = titleDraft.trim()
    if (!clean) {
      toast.error('Enter or pick a video title first')
      return
    }
    if (!selectedProjectId) {
      setEditingLockedTitle(false)
      toast.success('Title brief locked for this session')
      return
    }
    setLockingTitle(true)
    try {
      const d = await api('POST', '/api/thumb-studio/lock-title', {
        project_id: selectedProjectId,
        title: clean,
        source: 'thumb_studio_lock',
      })
      if (d?.error) {
        toast.error(d.error)
        return
      }
      setEditingLockedTitle(false)
      onProjectUpdated?.(d.project)
      await loadBootstrap(selectedProjectId, true)
      toast.success('Title & Creative Brief locked — ready to design thumbnails!')
    } finally {
      setLockingTitle(false)
    }
  }

  async function handleGenerateConcepts(autoRender = false) {
    const activeTitle = (titleBrief?.locked_title || titleDraft || '').trim()
    if (!activeTitle) {
      toast.error('Lock a video title first')
      return
    }
    setRacingConcepts(true)
    try {
      const d = await api('POST', '/api/thumb-studio/concept-race', {
        project_id: selectedProjectId,
        title: activeTitle,
        ticker: (tickerDraft || videoCtx?.ticker || '').trim().toUpperCase(),
        hook: videoCtx?.hook_excerpt || '',
        script_summary: videoCtx?.script_summary || '',
        title_brief: titleBrief || undefined,
        style_anchor_id: styleAnchorId,
        auto_render_top_picks: autoRender,
        face_mode: faceMode,
        render_engine: 'gemini',
        openai_tier: openaiTier,
      })
      if (d?.error) {
        toast.error(d.error)
        return
      }
      setActiveRace(d)
      toast.success('Generating 3 complementary narrative concepts from your Title Brief…')
    } finally {
      setRacingConcepts(false)
    }
  }

  function buildRenderPayload({ parentGen = null, engine = 'gemini', customNote = '', compOverride = null, roughCompB64 = '' } = {}) {
    const activeComp = compOverride || comp
    const isRef = Boolean(parentGen)
    const autoDiff = isRef ? buildComponentDiffSummary(parentGen?.components, activeComp) : ''
    const mergedTweak = [autoDiff, (customNote || '').trim()].filter(Boolean).join('\n')
    const hideBrand = Boolean(activeComp.focal_point.hide_branding)
    return {
      project_id: selectedProjectId,
      parent_id: parentGen?.id || '',
      source_mode: isRef ? `refine_${engine}` : (roughCompB64 ? `blueprint_${engine}` : `director_${engine}`),
      engine,
      openai_tier: openaiTier,
      face_mode: activeComp.headshot.position === 'none' ? 'no_face' : faceMode,
      palette_id: activeComp.background.palette_id || 'royal_navy_gold',
      archetype: activeComp.focal_point.type === 'document_quote' ? 'filing_zoom' : activeComp.focal_point.type === 'chart_cliff' ? 'chart_shock' : 'face_stat',
      overlay_line1: (activeComp.text.line1 || '').trim().toUpperCase(),
      overlay_line2: (activeComp.text.line2 || '').trim().toUpperCase(),
      proof_idea: activeComp.focal_point.description || '',
      composition_brief: activeComp.background.description || '',
      tweak_note: mergedTweak,
      headshot_id: activeComp.headshot.headshot_id || headshots[0]?.id || '',
      foreground_path: activeComp.focal_point.source_image_path || '',
      logo_path: hideBrand ? '' : (videoCtx?.logo_path || ''),
      style_anchor_id: styleAnchorId,
      rough_comp_b64: roughCompB64 || '',
      components: activeComp,
      title_brief: titleBrief || {
        locked_title: titleDraft.trim(),
        ticker: tickerDraft.trim().toUpperCase(),
        hide_ticker_branding: hideBrand,
      },
    }
  }

  async function handleRender({ mode = 'dual', parentGen = null, customNote = '', compOverride = null, includeBlueprint = false } = {}) {
    const hasTitle = Boolean((titleBrief?.locked_title || titleDraft || '').trim())
    if (!hasTitle) {
      toast.error('Lock your Title first before rendering')
      return
    }
    setRendering(true)
    try {
      let roughCompB64 = ''
      if ((includeBlueprint || stageView === 'live') && !compOverride && liveCanvasRef.current?.capturePngDataUrl) {
        try {
          roughCompB64 = await liveCanvasRef.current.capturePngDataUrl()
        } catch {
          roughCompB64 = ''
        }
      }
      if (mode === 'dual') {
        const targetEngines = engines.openai_image_ready ? ['gemini', 'openai'] : ['gemini']
        const d = await api('POST', '/api/thumb-studio/render-dual', {
          ...buildRenderPayload({ parentGen, engine: 'dual', customNote, compOverride, roughCompB64 }),
          engines: targetEngines,
        })
        if (d?.error) {
          toast.error(d.error)
          return
        }
        const created = d.generations || []
        if (created.length) {
          setGenerations((prev) => [...created, ...prev])
          setActiveGenId(created[0].id)
          setStageView('render')
          if (created.length >= 2) setDualCompareIds(created.map((g) => g.id))
          else setDualCompareIds([])
          if (parentGen) setTweakNote('')
          toast.success(
            roughCompB64
              ? 'Polishing your Live Canvas layout with Nano Banana 3…'
              : (created.length >= 2
                ? 'Racing Nano Banana 3 vs. GPT Image 2.6 side-by-side…'
                : 'Rendering with Gemini Nano Banana 3…')
          )
        }
      } else {
        const d = await api('POST', '/api/thumb-studio/render', buildRenderPayload({ parentGen, engine: mode, customNote, compOverride, roughCompB64 }))
        if (d?.error) {
          toast.error(d.error)
          return
        }
        setGenerations((prev) => [d, ...prev])
        setActiveGenId(d.id)
        setDualCompareIds([])
        setStageView('render')
        if (parentGen) setTweakNote('')
        toast.success(
          parentGen
            ? `Running surgical v${d.version} refinement via ${mode === 'openai' ? 'GPT Image 2.6' : 'Nano Banana 3'}…`
            : (roughCompB64
              ? `Polishing your Live Canvas layout via ${mode === 'openai' ? 'GPT Image 2.6' : 'Nano Banana 3'}…`
              : `Rendering via ${mode === 'openai' ? 'GPT Image 2.6' : 'Nano Banana 3'}…`)
        )
      }
    } finally {
      setRendering(false)
    }
  }

  async function handleStageChatGPTBridge() {
    setStagingBridge(true)
    try {
      let roughCompB64 = ''
      if (stageView === 'live' && liveCanvasRef.current?.capturePngDataUrl) {
        try {
          roughCompB64 = await liveCanvasRef.current.capturePngDataUrl()
        } catch {
          roughCompB64 = ''
        }
      }
      const payload = buildRenderPayload({ parentGen: stageView === 'render' ? activeGen : null, engine: 'openai', customNote: tweakNote, roughCompB64 })
      const d = await api('POST', '/api/thumb-studio/chatgpt-bridge', {
        ...payload,
        ticker: tickerDraft || videoCtx?.ticker || '',
      })
      if (d?.error) {
        toast.error(d.error)
        return
      }
      toast.success('Prompt copied & reference folder opened for ChatGPT — drop the result back with "Import PNG"!')
    } finally {
      setStagingBridge(false)
    }
  }

  async function handleUploadFocalFile(e) {
    const file = e.target.files?.[0]
    if (!file) return
    setUploadingFocal(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('label', file.name)
      const d = await apiUpload('/api/thumb-studio/upload-focal', fd)
      if (d?.error) {
        toast.error(d.error)
        return
      }
      const imgPath = d.asset?.image_path || ''
      if (imgPath) {
        setComp((prev) => ({
          ...prev,
          focal_point: {
            ...prev.focal_point,
            source_image_path: imgPath,
            type: prev.focal_point.type === 'text_only' ? 'ceo_or_photo' : prev.focal_point.type,
          },
        }))
        toast.success(`Attached "${file.name}" to Main Focal Point`)
      }
    } finally {
      setUploadingFocal(false)
      if (e.target) e.target.value = ''
    }
  }

  function handleResetAll() {
    const keepHide = Boolean(titleBrief?.hide_ticker_branding)
    setComp({
      ...DEFAULT_COMPONENTS,
      background: { ...DEFAULT_COMPONENTS.background },
      headshot: {
        ...DEFAULT_COMPONENTS.headshot,
        headshot_id: headshots[0]?.id || '',
      },
      text: { ...DEFAULT_COMPONENTS.text },
      focal_point: {
        ...DEFAULT_COMPONENTS.focal_point,
        type: keepHide ? 'mystery_object' : 'brand_banner',
        hide_branding: keepHide,
      },
      accessories: { ...DEFAULT_COMPONENTS.accessories },
      narrative: { ...DEFAULT_COMPONENTS.narrative },
    })
    setLayoutRects(DEFAULT_LAYOUT_RECTS)
    setTweakNote('')
    setSelectedConceptId('')
    setDualCompareIds([])
    setStageView('live')
    toast.success('Reset canvas & all 5 components to a clean slate')
  }

  async function handleGenerateFocalProp() {
    const prompt = (comp.focal_point.description || '').trim()
    if (!prompt) {
      toast.error('Describe the focal prop to generate first (e.g. "NVIDIA Form 10-Q with yellow highlight")')
      return
    }
    setGeneratingProp(true)
    try {
      const d = await api('POST', '/api/thumb-studio/generate-focal-prop', {
        prompt,
        label: prompt.slice(0, 32),
        remove_bg: true,
      })
      if (d?.error) {
        toast.error(d.error)
        return
      }
      if (d?.asset?.image_path) {
        setForegrounds((prev) => [d.asset, ...prev])
        setComp((prev) => ({
          ...prev,
          focal_point: {
            ...prev.focal_point,
            source_image_path: d.asset.image_path,
          },
        }))
        setStageView('live')
        toast.success(`Generated transparent AI prop "${d.asset.label}" & saved to your Props Shelf!`)
      }
    } finally {
      setGeneratingProp(false)
    }
  }

  async function handleDirectSaveCanvas() {
    if (!liveCanvasRef.current?.capturePngDataUrl) {
      toast.error('Switch to Live Canvas first to save directly')
      return
    }
    setSavingDirect(true)
    try {
      const dataUrl = await liveCanvasRef.current.capturePngDataUrl()
      if (!dataUrl) {
        toast.error('Could not capture 1280×720 canvas')
        return
      }
      const d = await api('POST', '/api/thumb-studio/direct-save', {
        project_id: selectedProjectId,
        image_b64: dataUrl,
        overlay_line1: (comp.text.line1 || '').trim().toUpperCase(),
        overlay_line2: (comp.text.line2 || '').trim().toUpperCase(),
        archetype: comp.focal_point.type === 'document_quote' ? 'filing_zoom' : comp.focal_point.type === 'chart_cliff' ? 'chart_shock' : 'face_stat',
        palette_id: comp.background.palette_id || 'royal_navy_gold',
        face_mode: comp.headshot.position === 'none' ? 'no_face' : 'direct_canvas',
        headshot_id: comp.headshot.headshot_id || headshots[0]?.id || '',
        components: comp,
      })
      if (d?.error) {
        toast.error(d.error)
        return
      }
      setGenerations((prev) => [d, ...prev])
      setActiveGenId(d.id)
      setDualCompareIds([])
      setStageView('render')
      toast.success(`Saved exact 1280×720 thumbnail v${d.version || 1} — ready to Export or Lock Final!`)
    } finally {
      setSavingDirect(false)
    }
  }

  async function handleImportExternalGen(e) {
    const file = e.target.files?.[0]
    if (!file) return
    setImportingExternal(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('project_id', selectedProjectId)
      fd.append('overlay_text', `${comp.text.line1} / ${comp.text.line2}`.trim())
      fd.append('engine', 'chatgpt_bridge')
      const d = await apiUpload('/api/thumb-studio/generations/upload', fd)
      if (d?.error) {
        toast.error(d.error)
        return
      }
      setGenerations((prev) => [d, ...prev])
      setActiveGenId(d.id)
      setDualCompareIds([])
      toast.success('Imported external thumbnail — you can now iterate on it with Nano Banana 3 or GPT Image 2.6!')
    } finally {
      setImportingExternal(false)
      if (e.target) e.target.value = ''
    }
  }

  async function handleApplyToProject(gen) {
    if (!gen?.id || !selectedProjectId) {
      toast.error('Select a video card first to apply this thumbnail')
      return
    }
    setApplyingGenId(gen.id)
    try {
      const d = await api('POST', `/api/thumb-studio/generations/${gen.id}/apply`, { project_id: selectedProjectId })
      if (d?.error) {
        toast.error(d.error)
        return
      }
      onProjectUpdated?.(d.project)
      await loadBootstrap(selectedProjectId, true)
      toast.success('Locked as final thumbnail on your video card!')
    } finally {
      setApplyingGenId('')
    }
  }

  async function handleToggleStar(gen) {
    if (!gen?.id) return
    const nextStar = !gen.starred
    const d = await api('POST', `/api/thumb-studio/generations/${gen.id}/star`, { starred: nextStar })
    if (d?.generation) {
      setGenerations((prev) => prev.map((g) => (g.id === gen.id ? { ...g, starred: d.generation.starred } : g)))
    }
  }

  async function handleDeleteGen(gen) {
    if (!gen?.id) return
    await api('DELETE', `/api/thumb-studio/generations/${gen.id}`)
    setGenerations((prev) => prev.filter((g) => g.id !== gen.id))
    setDualCompareIds((prev) => prev.filter((id) => id !== gen.id))
    if (activeGenId === gen.id) setActiveGenId('')
    toast.success('Removed version')
  }

  async function handleVisionAudit(gen) {
    if (!gen?.id) return
    setAuditingGenId(gen.id)
    try {
      const d = await api('POST', `/api/thumb-studio/generations/${gen.id}/audit`, {
        title: titleBrief?.locked_title || titleDraft || '',
      })
      if (d?.error) {
        toast.error(d.error)
        return
      }
      setGenerations((prev) => prev.map((g) => (g.id === gen.id ? { ...g, audit: d.audit || d } : g)))
      toast.success('Vision CTR audit complete')
    } finally {
      setAuditingGenId('')
    }
  }

  async function handleExportAB() {
    const ids = dualPair.length >= 2
      ? dualPair.map((g) => g.id)
      : (projectGens.filter((g) => g.starred && g.status === 'done').slice(0, 3).map((g) => g.id))
    const finalIds = ids.length ? ids : (activeGen?.status === 'done' ? [activeGen.id] : [])
    if (!finalIds.length) {
      toast.error('Render or star at least one thumbnail first')
      return
    }
    const d = await api('POST', '/api/thumb-studio/export-ab', { gen_ids: finalIds, project_id: selectedProjectId })
    if (d?.error) {
      toast.error(d.error)
      return
    }
    toast.success(`Exported ${d.exported?.length || 1} YouTube-ready JPEG(s) & revealed in Finder`)
  }

  // Headshot Library handlers (preserved from multi-upload + inline edit)
  async function handleUploadHeadshots(e) {
    const files = Array.from(e.target.files || [])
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
        if (d?.ok) added += 1
      }
      await loadBootstrap(selectedProjectId, true)
      toast.success(`Added ${added} headshot${added === 1 ? '' : 's'} with auto cutout & emotion tags`)
    } finally {
      setUploadingHeadshots(false)
      if (e.target) e.target.value = ''
    }
  }

  async function handleSaveHeadshotMeta(hsId) {
    const d = await api('PUT', `/api/thumb-studio/assets/${hsId}`, {
      label: hsLabelDraft.trim(),
      emotion: hsEmotionDraft.trim() || 'serious',
      direction: hsDirDraft || 'right',
    })
    if (d?.ok) {
      setHeadshots((prev) => prev.map((h) => (h.id === hsId ? { ...h, ...d.asset } : h)))
      setEditingHsId('')
      toast.success('Updated headshot metadata')
    }
  }

  async function handleDeleteHeadshot(hsId) {
    await api('DELETE', `/api/thumb-studio/assets/${hsId}`)
    setHeadshots((prev) => prev.filter((h) => h.id !== hsId))
    setConfirmDeleteHsId('')
    toast.success('Deleted headshot')
  }

  async function handleSyncYtWinners() {
    setSyncingYt(true)
    try {
      const d = await api('POST', '/api/thumb-studio/library/sync-youtube', { limit: 24 })
      if (d?.error) {
        toast.error(d.error)
        return
      }
      await loadBootstrap(selectedProjectId, true)
      toast.success(`Synced ${d.synced || 0} YouTube channel thumbnails`)
    } finally {
      setSyncingYt(false)
    }
  }

  async function handleTogglePinWinner(w) {
    const d = await api('PATCH', `/api/thumb-studio/library/${w.id}`, { pinned: w.pinned ? 0 : 1 })
    if (d?.ok) {
      setWinners((prev) => prev.map((x) => (x.id === w.id ? { ...x, pinned: d.item.pinned } : x)))
    }
  }

  function cycleNextHeadshot() {
    if (!headshots.length) return
    const idx = headshots.findIndex((h) => h.id === comp.headshot.headshot_id)
    const next = headshots[(idx + 1) % headshots.length]
    setComp((prev) => ({ ...prev, headshot: { ...prev.headshot, headshot_id: next.id, emotion: next.emotion || prev.headshot.emotion } }))
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-[60vh] text-[var(--ink-muted)] gap-2 text-[13px]">
        <Loader2 className="h-4 w-4 animate-spin" /> Loading Thumbnail Studio…
      </div>
    )
  }

  const pinnedWinners = winners.filter((w) => w.pinned && w.image_path)

  const content = (
    <div className={cn(embedded ? 'w-full space-y-4' : 'max-w-[1440px] mx-auto px-4 py-4 pb-16 space-y-4')}>
      {/* TOP BAR: Video Card Picker (standalone only) + 2 Clean Tabs + Engine Status */}
      <div className="flex items-center justify-between gap-3 flex-wrap pb-3 border-b border-[var(--border)]">
        <div className="flex items-center gap-3 flex-wrap min-w-0">
          <div className="flex items-center gap-2">
            {embedded ? (
              <span className="font-mono-ui text-[11px] font-bold px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-400">03</span>
            ) : (
              <span className="h-7 w-7 rounded-[8px] bg-rose-500/15 border border-rose-500/30 text-rose-400 inline-flex items-center justify-center">
                <ImageIcon className="h-4 w-4" />
              </span>
            )}
            <div>
              <h1 className="text-[15px] font-semibold text-[var(--ink)] leading-tight">Thumbnail Studio</h1>
              <p className="text-[11px] text-[var(--ink-muted)]">Title Brief → 5 Building Blocks → Nano Banana 3 &amp; GPT Image 2.6</p>
            </div>
          </div>

          {!embedded && (
            <select
              value={selectedProjectId}
              onChange={(e) => setSelectedProjectId(e.target.value)}
              className="h-8 max-w-[300px] rounded-[8px] border border-[var(--border)] bg-[var(--surface)] px-2.5 text-[12px] text-[var(--ink)] focus:outline-none focus:border-rose-400"
            >
              <option value="">Scratchpad (No Video Card)</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.ticker ? `[${p.ticker}] ` : ''}{p.title || p.id}
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <div className="hidden md:flex items-center gap-1.5 text-[11px]">
            <span className={cn('px-2 py-0.5 rounded-full border font-mono-ui', engines.gemini_image_ready ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300' : 'border-[var(--border)] text-[var(--ink-muted)]')}>
              {engines.gemini_image_label || 'Nano Banana 3'} {engines.gemini_image_ready ? '●' : '○'}
            </span>
            <span className={cn('px-2 py-0.5 rounded-full border font-mono-ui', engines.openai_image_ready ? 'border-sky-500/35 bg-sky-500/10 text-sky-300' : 'border-[var(--border)] text-[var(--ink-muted)]')}>
              {engines.openai_image_label || 'GPT Image 2.6'} {engines.openai_image_ready ? '●' : 'Handoff'}
            </span>
          </div>
          {tab === 'studio' && (
            <Button variant="ghost" size="xs" onClick={handleResetAll} title="Reset all 5 building blocks and canvas layout to a clean slate">
              <RotateCcw className="h-3 w-3" /> Reset All
            </Button>
          )}
          <SegmentedControl value={tab} onChange={setTab} options={STUDIO_TABS} />
        </div>
      </div>

      {/* ===================== TAB 1: THUMBNAIL DIRECTOR ===================== */}
      {tab === 'studio' && (
        <div className="space-y-4">
          {/* STEP 0: TITLE-FIRST GATE & CREATIVE BRIEF */}
          {(!isTitleLocked || editingLockedTitle) ? (
            <div className="rounded-[12px] border border-amber-500/40 bg-amber-500/[0.06] p-4 space-y-3">
              <div className="flex items-start justify-between gap-3 flex-wrap">
                <div className="flex items-start gap-2.5">
                  <span className="h-8 w-8 rounded-full bg-amber-500/15 text-amber-400 inline-flex items-center justify-center shrink-0 mt-0.5">
                    <Lock className="h-4 w-4" />
                  </span>
                  <div>
                    <h2 className="text-[13.5px] font-semibold text-[var(--ink)]">
                      {editingLockedTitle ? 'Update Locked Title Brief' : 'Lock Your Video Title First'}
                    </h2>
                    <p className="text-[12px] text-[var(--ink-secondary)] mt-0.5">
                      The Title (plus its emotional angle, primary open loop, and do-not-spoil rules) acts as the Creative Brief for your thumbnail.
                    </p>
                  </div>
                </div>
                {onOpenTitleLab && (
                  <Button variant="secondary" size="xs" onClick={onOpenTitleLab}>
                    Open Title Lab
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Button>
                )}
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                <Input
                  value={tickerDraft}
                  onChange={(e) => setTickerDraft(e.target.value.toUpperCase())}
                  placeholder="TICKER"
                  className="w-[96px] h-9 font-mono-ui uppercase text-[12px]"
                />
                <Input
                  value={titleDraft}
                  onChange={(e) => setTitleDraft(e.target.value)}
                  placeholder="Enter your locked YouTube title (e.g., I'm BUYING This AI Semiconductor Stock BEFORE 2027)…"
                  className="flex-1 min-w-[260px] h-9 text-[12.5px]"
                />
                <Button variant="primary" size="sm" disabled={lockingTitle || !titleDraft.trim()} onClick={handleLockTitle}>
                  {lockingTitle ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Lock className="h-3.5 w-3.5" />}
                  Lock Title &amp; Unlock Brief
                </Button>
                {editingLockedTitle && (
                  <Button variant="ghost" size="sm" onClick={() => setEditingLockedTitle(false)}>Cancel</Button>
                )}
              </div>
            </div>
          ) : (
            <div className="rounded-[12px] border border-emerald-500/30 bg-emerald-500/[0.04] px-4 py-3 space-y-2">
              <div className="flex items-center justify-between gap-3 flex-wrap">
                <div className="flex items-center gap-2 min-w-0 flex-wrap">
                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 border border-emerald-500/35 px-2 py-0.5 text-[10.5px] font-semibold text-emerald-300 shrink-0">
                    <Lock className="h-3 w-3" /> TITLE BRIEF LOCKED
                  </span>
                  {(tickerDraft || videoCtx?.ticker) && (
                    <span className="font-mono-ui text-[11px] font-bold px-1.5 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)] text-[var(--ink)]">
                      {tickerDraft || videoCtx?.ticker}
                    </span>
                  )}
                  <span className="text-[13.5px] font-semibold text-[var(--ink)] truncate">
                    &ldquo;{titleBrief?.locked_title || titleDraft}&rdquo;
                  </span>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <Button variant="ghost" size="xs" onClick={() => setEditingLockedTitle(true)}>
                    Edit Title
                  </Button>
                  <Button
                    variant="primary"
                    size="xs"
                    disabled={racingConcepts || raceRunning}
                    onClick={() => handleGenerateConcepts(false)}
                  >
                    {(racingConcepts || raceRunning) ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                    {flatConcepts.length ? 'Re-Pitch 3 Concepts' : 'Pitch 3 Narrative Concepts'}
                  </Button>
                </div>
              </div>
              <div className="flex items-center gap-2 flex-wrap text-[11px] text-[var(--ink-secondary)]">
                {titleBrief?.emotional_driver && (
                  <span className="px-2 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)]">
                    Stance: <strong className="text-[var(--ink)]">{titleBrief.emotional_driver}</strong>
                  </span>
                )}
                {titleBrief?.thumbnail_hook && (
                  <span className="px-2 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)]">
                    Title-Lab Hook Seed: <strong className="text-amber-300">{titleBrief.thumbnail_hook}</strong>
                  </span>
                )}
                {titleBrief?.open_loop && (
                  <span className="px-2 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)] truncate max-w-[460px]">
                    Open Loop: <strong className="text-[var(--ink)]">{titleBrief.open_loop}</strong>
                  </span>
                )}
                {comp.focal_point.hide_branding && (
                  <span className="px-2 py-0.5 rounded bg-rose-500/15 border border-rose-500/35 text-rose-300 font-medium">
                    Mystery Mode · Hide Ticker/Logo ON
                  </span>
                )}
              </div>
            </div>
          )}

          {/* CONCEPT PITCH STRIP (3 Complementary Puzzle-Piece Concepts) */}
          {(flatConcepts.length > 0 || raceRunning) && isTitleLocked && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
              {['claude', 'gemini', 'openai'].map((cid) => {
                const c = flatConcepts.find((x) => x._provider === cid)
                const prov = activeRace?.providers?.[cid] || {}
                const lbl = cid === 'claude' ? 'Claude' : cid === 'gemini' ? 'Gemini' : 'ChatGPT'
                const selected = c && selectedConceptId === c.id
                return (
                  <div
                    key={cid}
                    onClick={() => c && applyConceptToComponents(c, { renderNow: false })}
                    className={cn(
                      'text-left rounded-[10px] border p-3 transition-all space-y-2 flex flex-col justify-between',
                      c ? 'cursor-pointer' : 'opacity-70',
                      selected
                        ? 'border-emerald-400 bg-emerald-500/[0.08] ring-1 ring-emerald-400/40'
                        : 'border-[var(--border)] bg-[var(--surface)] hover:border-[var(--ink-muted)]'
                    )}
                  >
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[11px] font-semibold text-[var(--ink)]">{lbl} Concept</span>
                        {c ? (
                          <div className="flex items-center gap-1 flex-wrap justify-end">
                            {c.outlier_format_label && (
                              <span className="text-[9.5px] font-mono-ui px-1.5 py-0.5 rounded bg-sky-500/12 border border-sky-400/35 text-sky-300">
                                {c.outlier_format_label}
                              </span>
                            )}
                            <span className="text-[10px] font-mono-ui px-1.5 py-0.5 rounded bg-[var(--bg)] border border-[var(--border)] text-amber-300">
                              {puzzleRoleLabel(c.puzzle_role, componentOptions)}
                            </span>
                          </div>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-[10.5px] text-[var(--ink-muted)]">
                            {prov.status === 'error' ? 'Error' : <><Loader2 className="h-3 w-3 animate-spin" /> Designing…</>}
                          </span>
                        )}
                      </div>
                      {c ? (
                        <>
                          <div className="text-[13px] font-bold tracking-tight text-[var(--ink)]">
                            &ldquo;{`${c.overlay_line1 || ''} ${c.overlay_line2 || ''}`.trim()}&rdquo;
                          </div>
                          <div className="text-[11px] text-[var(--ink-secondary)] line-clamp-2">
                            {c.loop_check || c.why_click}
                          </div>
                          <div className="text-[10px] text-[var(--ink-muted)] truncate">
                            Focal: {c.proof_idea || c.focal_type}
                          </div>
                          {((c.title_overlap_words || []).length > 0 || c.has_question || (c.word_count > 0 && c.word_count <= 2)) && (
                            <div className="flex flex-wrap gap-1 pt-0.5">
                              {(c.title_overlap_words || []).length > 0 && (
                                <span className="text-[9.5px] font-mono-ui px-1.5 py-0.5 rounded border border-amber-500/40 bg-amber-500/12 text-amber-300">
                                  ⚠ Repeats: {c.title_overlap_words.slice(0, 2).join(', ')}
                                </span>
                              )}
                              {c.has_question && (
                                <span className="text-[9.5px] font-mono-ui px-1.5 py-0.5 rounded border border-amber-500/40 bg-amber-500/12 text-amber-300">
                                  ⚠ Thumb ?
                                </span>
                              )}
                              {c.word_count > 0 && c.word_count <= 2 && !c.has_question && (c.title_overlap_words || []).length === 0 && (
                                <span className="text-[9.5px] font-mono-ui px-1.5 py-0.5 rounded border border-emerald-500/35 bg-emerald-500/10 text-emerald-300">
                                  ✓ {c.word_count}w Zero Overlap
                                </span>
                              )}
                            </div>
                          )}
                        </>
                      ) : (
                        <div className="text-[11px] text-[var(--ink-muted)]">
                          {prov.error || 'Building complementary puzzle piece from your locked Title Brief…'}
                        </div>
                      )}
                    </div>
                    {c && (
                      <div className="flex items-center justify-between gap-1.5 pt-1.5 border-t border-[var(--border)]/60">
                        <Button
                          variant="secondary"
                          size="xs"
                          onClick={(e) => {
                            e.stopPropagation()
                            applyConceptToComponents(c, { renderNow: false })
                          }}
                        >
                          Preview on Canvas
                        </Button>
                        <Button
                          variant="primary"
                          size="xs"
                          disabled={rendering}
                          onClick={(e) => {
                            e.stopPropagation()
                            applyConceptToComponents(c, { renderNow: true })
                          }}
                        >
                          <Sparkles className="h-3 w-3" />
                          {c._gen?.status === 'done' ? 'View Render' : 'Polish Now →'}
                        </Button>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          )}

          {/* MAIN 2-COLUMN WORKSPACE: LEFT = 5 CYCLABLE COMPONENTS · RIGHT = DUAL-MODEL STAGE & ITERATION */}
          <div inert={!isTitleLocked} className={cn('grid grid-cols-1 lg:grid-cols-12 gap-4', !isTitleLocked && 'opacity-50 pointer-events-none select-none')}>
            {/* LEFT COLUMN (5 cols): TEVIS'S 5 THUMBNAIL BUILDING BLOCKS */}
            <div className="lg:col-span-5 space-y-3">
              {/* COMPONENT 1: BACKGROUND (LOCKED COMPONENT 2: DARK GRID | DARKER TOPIC BOKEH | STUDIO SPOTLIGHT) */}
              <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2.5">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span className="text-[11.5px] font-semibold uppercase tracking-wide text-[var(--ink)] whitespace-nowrap">
                    1 · Background <span className="text-[10px] font-mono-ui text-emerald-300 font-normal normal-case">· Locked</span>
                  </span>
                  <div className="inline-flex rounded-[7px] border border-[var(--border)] bg-[var(--bg)] p-0.5 shrink-0">
                    {(componentOptions.background_modes || FALLBACK_COMPONENT_OPTIONS.background_modes).map((m) => (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => setComp((prev) => ({
                          ...prev,
                          background: {
                            ...prev.background,
                            mode: m.id,
                            description: m.id === 'dark_grid'
                              ? 'Deep near-black obsidian navy with faint 6% editorial gridlines'
                              : m.id === 'studio_mood'
                                ? 'Minimal dark cinema studio with subtle harmonized directional spotlight'
                                : prev.background.description,
                          },
                        }))}
                        className={cn(
                          'px-2 py-0.5 rounded-[5px] text-[11px] font-medium whitespace-nowrap transition-colors',
                          (comp.background.mode === 'dark_studio' ? 'dark_grid' : comp.background.mode) === m.id
                            ? 'bg-rose-500/20 text-rose-300'
                            : 'text-[var(--ink-muted)] hover:text-[var(--ink)]'
                        )}
                      >
                        {m.label}
                      </button>
                    ))}
                  </div>
                </div>
                {(comp.background.mode === 'dark_grid' || comp.background.mode === 'dark_studio') && (
                  <div className="flex items-center gap-1 flex-wrap">
                    <span className="text-[10px] uppercase tracking-wide text-[var(--ink-muted)] mr-0.5">Grid</span>
                    {[
                      { id: 'grid_obsidian', label: 'Obsidian' },
                      { id: 'grid_royal_navy', label: 'Royal Navy' },
                      { id: 'grid_perspective', label: '3D Horizon' },
                      { id: 'grid_dot_beam', label: 'Dot Matrix' },
                    ].map((gp) => (
                      <button
                        key={gp.id}
                        type="button"
                        onClick={() => setComp((prev) => ({
                          ...prev,
                          background: {
                            ...prev.background,
                            grid_id: gp.id,
                          },
                        }))}
                        className={cn(
                          'px-2 py-0.5 rounded-[6px] border text-[10.5px] whitespace-nowrap transition-all',
                          (comp.background.grid_id || 'grid_obsidian') === gp.id
                            ? 'border-rose-400 bg-rose-500/15 text-rose-300'
                            : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                        )}
                      >
                        {gp.label}
                      </button>
                    ))}
                  </div>
                )}
                {comp.background.mode === 'topic_scene' && (
                  <div className="flex items-center gap-1 flex-wrap">
                    <span className="text-[10px] uppercase tracking-wide text-[var(--ink-muted)] mr-0.5">Scene</span>
                    {(componentOptions.topic_scene_presets || FALLBACK_COMPONENT_OPTIONS.topic_scene_presets).map((sp) => (
                      <button
                        key={sp.id}
                        type="button"
                        onClick={() => setComp((prev) => ({
                          ...prev,
                          background: {
                            ...prev.background,
                            backdrop_id: sp.id === 'auto' ? '' : sp.id,
                            description: sp.prompt || prev.background.description,
                          },
                        }))}
                        className={cn(
                          'px-2 py-0.5 rounded-[6px] border text-[10.5px] whitespace-nowrap transition-all',
                          (comp.background.backdrop_id ? comp.background.backdrop_id === sp.id : (sp.prompt && comp.background.description === sp.prompt))
                            ? 'border-rose-400 bg-rose-500/15 text-rose-300'
                            : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                        )}
                      >
                        {sp.label}
                      </button>
                    ))}
                  </div>
                )}
                <Input
                  value={comp.background.description}
                  onChange={(e) => setComp((prev) => ({ ...prev, background: { ...prev.background, description: e.target.value } }))}
                  placeholder={comp.background.mode === 'topic_scene' ? 'e.g. Deeply darkened AI data center corridor (heavy bokeh)' : comp.background.mode === 'studio_mood' ? 'Subtle harmonized directional studio spotlight' : 'Deep near-black navy with faint 6% editorial gridlines'}
                  className="h-8 text-[12px]"
                />
                <div className="flex items-center gap-1.5 flex-wrap">
                  <span className="text-[10.5px] text-[var(--ink-muted)] mr-1">Palette:</span>
                  {palettes.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      title={`${p.name} — ${p.mood}`}
                      onClick={() => setComp((prev) => ({ ...prev, background: { ...prev.background, palette_id: p.id } }))}
                      className={cn(
                        'inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full border text-[10.5px] transition-all',
                        comp.background.palette_id === p.id
                          ? 'border-[var(--ink)] bg-[var(--bg)] text-[var(--ink)] font-medium'
                          : 'border-[var(--border)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                      )}
                    >
                      <span className="h-2.5 w-2.5 rounded-full border border-white/25" style={{ background: p.accent }} />
                      {p.name.split(' ')[0]}
                    </button>
                  ))}
                </div>
              </div>

              {/* COMPONENT 2: HEADSHOT + POP GLOW (LOCKED HS-C BACK-GLOW HALO) */}
              <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2.5">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span className="text-[11.5px] font-semibold uppercase tracking-wide text-[var(--ink)] whitespace-nowrap">
                    2 · Headshot + Pop <span className="text-[10px] font-mono-ui text-emerald-300 font-normal normal-case">· Locked</span>
                  </span>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <Button variant="ghost" size="xs" onClick={cycleNextHeadshot} disabled={!headshots.length}>
                      <RefreshCw className="h-3 w-3" /> Cycle Face
                    </Button>
                    <Button variant="ghost" size="xs" onClick={() => setTab('library')}>
                      + Add
                    </Button>
                  </div>
                </div>
                <div className="flex items-center gap-2 overflow-x-auto pb-1">
                  {headshots.map((hs) => {
                    const active = comp.headshot.headshot_id === hs.id && comp.headshot.position !== 'none'
                    return (
                      <button
                        key={hs.id}
                        type="button"
                        onClick={() => setComp((prev) => ({
                          ...prev,
                          headshot: {
                            ...prev.headshot,
                            headshot_id: hs.id,
                            emotion: hs.emotion || prev.headshot.emotion,
                            position: prev.headshot.position === 'none' ? 'right' : prev.headshot.position,
                          },
                        }))}
                        title={`${hs.label} (${hs.emotion || 'serious'})`}
                        className={cn(
                          'relative h-14 w-14 rounded-[8px] border overflow-hidden shrink-0 bg-[#0b1020] transition-all',
                          active ? 'border-rose-400 ring-2 ring-rose-400/35' : 'border-[var(--border)] opacity-75 hover:opacity-100'
                        )}
                      >
                        <img src={fileUrl(hs.image_path)} alt={hs.label} className="w-full h-full object-contain" />
                      </button>
                    )
                  })}
                  <button
                    type="button"
                    onClick={() => {
                      setComp((prev) => ({ ...prev, headshot: { ...prev.headshot, position: 'none' } }))
                      setLayoutRects(defaultRectsForFacePos('none'))
                    }}
                    className={cn(
                      'h-14 px-2.5 rounded-[8px] border text-[10.5px] font-medium shrink-0 transition-all',
                      comp.headshot.position === 'none'
                        ? 'border-rose-400 bg-rose-500/15 text-rose-300'
                        : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                    )}
                  >
                    No Face
                  </button>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-[10.5px] text-[var(--ink-muted)] mb-1">Pop / Rim Glow</label>
                    <select
                      value={comp.headshot.pop_glow}
                      onChange={(e) => setComp((prev) => ({ ...prev, headshot: { ...prev.headshot, pop_glow: e.target.value } }))}
                      className="w-full h-8 rounded-[7px] border border-[var(--border)] bg-[var(--bg)] px-2 text-[11.5px] text-[var(--ink)]"
                    >
                      {(componentOptions.pop_glows || FALLBACK_COMPONENT_OPTIONS.pop_glows).map((g) => (
                        <option key={g.id} value={g.id}>{g.label}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-[10.5px] text-[var(--ink-muted)] mb-1">Placement</label>
                    <div className="grid grid-cols-3 gap-1">
                      {['right', 'center', 'left'].map((pos) => (
                        <button
                          key={pos}
                          type="button"
                          onClick={() => {
                            setComp((prev) => ({ ...prev, headshot: { ...prev.headshot, position: pos } }))
                            setLayoutRects(defaultRectsForFacePos(pos, comp.text.placement || 'bottom_left'))
                          }}
                          className={cn(
                            'h-8 rounded-[7px] border text-[11px] capitalize font-medium',
                            comp.headshot.position === pos
                              ? 'border-rose-400 bg-rose-500/15 text-rose-300'
                              : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)]'
                          )}
                        >
                          {pos}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
                {/* Optional 2nd Face / CEO Reaction Cutout (2027 Multi-Face Lift) */}
                <div className="pt-2 border-t border-[var(--border)]/60 flex items-center gap-2 flex-wrap">
                  <span className="text-[10.5px] text-[var(--ink-muted)] shrink-0">2nd Face / CEO:</span>
                  <select
                    value={comp.headshot.second_face_id || ''}
                    onChange={(e) => setComp((prev) => ({ ...prev, headshot: { ...prev.headshot, second_face_id: e.target.value } }))}
                    className="flex-1 min-w-[140px] h-7 rounded-[6px] border border-[var(--border)] bg-[var(--bg)] px-2 text-[11px] text-[var(--ink)]"
                  >
                    <option value="">None (Single Face)</option>
                    {headshots.map((hs) => (
                      <option key={`sf_${hs.id}`} value={hs.id}>
                        {hs.label || hs.emotion || 'Cutout'}
                      </option>
                    ))}
                  </select>
                  {comp.headshot.second_face_id && (
                    <button
                      type="button"
                      onClick={() => setComp((prev) => ({ ...prev, accessories: { ...prev.accessories, vs_badge: !prev.accessories.vs_badge } }))}
                      className={cn(
                        'px-2 h-7 rounded-[6px] border text-[10.5px] font-semibold cursor-pointer',
                        comp.accessories.vs_badge
                          ? 'border-amber-400 bg-amber-500/20 text-amber-300'
                          : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                      )}
                    >
                      {comp.accessories.vs_badge ? '✓ VS Badge' : '+ VS Badge'}
                    </button>
                  )}
                </div>
              </div>

              {/* COMPONENT 3: TEXT / HOOK (OPTION D LOCKED + 3 CYCLABLE VARIATIONS) */}
              <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2.5">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span className="text-[11.5px] font-semibold uppercase tracking-wide text-[var(--ink)] whitespace-nowrap">
                    3 · Text Hook <span className="text-[10px] font-mono-ui text-emerald-300 font-normal normal-case">· Option D Locked</span>
                  </span>
                  <span className={cn(
                    'text-[10.5px] font-mono-ui px-1.5 py-0.5 rounded border',
                    headlineWords.length === 0 ? 'border-[var(--border)] text-[var(--ink-muted)]'
                      : headlineWords.length <= 3 ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300'
                      : headlineWords.length === 4 ? 'border-amber-500/35 bg-amber-500/10 text-amber-300'
                      : 'border-rose-500/40 bg-rose-500/15 text-rose-300'
                  )}>
                    {headlineWords.length} word{headlineWords.length === 1 ? '' : 's'} {headlineWords.length <= 3 ? '✓' : '(aim 1–3)'}
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <Input
                    value={comp.text.line1}
                    onChange={(e) => setComp((prev) => ({ ...prev, text: { ...prev.text, line1: e.target.value.toUpperCase() } }))}
                    placeholder="Line 1 (e.g. DILUTION)"
                    className="h-8 font-bold uppercase tracking-wide text-[12px]"
                  />
                  <Input
                    value={comp.text.line2}
                    onChange={(e) => setComp((prev) => ({ ...prev, text: { ...prev.text, line2: e.target.value.toUpperCase() } }))}
                    placeholder="Line 2 (e.g. NOT GOOD)"
                    className="h-8 font-bold uppercase tracking-wide text-[12px]"
                  />
                </div>
                <div className="space-y-1.5">
                  <div className="flex items-center gap-1 flex-wrap">
                    <span className="text-[10px] uppercase tracking-wide text-[var(--ink-muted)] w-[46px] shrink-0">Color</span>
                    {(componentOptions.highlight_colors || FALLBACK_COMPONENT_OPTIONS.highlight_colors).map((hc) => (
                      <button
                        key={hc.id}
                        type="button"
                        onClick={() => setComp((prev) => ({ ...prev, text: { ...prev.text, highlight_color: hc.id } }))}
                        className={cn(
                          'px-2 py-0.5 rounded-[6px] border text-[10.5px] font-medium whitespace-nowrap transition-all',
                          (comp.text.highlight_color || 'red') === hc.id
                            ? (hc.id === 'green' ? 'border-emerald-400 bg-emerald-500 text-black font-semibold'
                              : hc.id === 'yellow' ? 'border-amber-400 bg-amber-400 text-black font-semibold'
                              : hc.id === 'red' ? 'border-red-500 bg-red-600 text-white font-semibold'
                              : 'border-white/70 bg-white/15 text-white font-semibold')
                            : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                        )}
                      >
                        {hc.label}
                      </button>
                    ))}
                  </div>
                  <div className="flex items-center gap-1 flex-wrap">
                    <span className="text-[10px] uppercase tracking-wide text-[var(--ink-muted)] w-[46px] shrink-0">Box</span>
                    {(componentOptions.box_shapes || FALLBACK_COMPONENT_OPTIONS.box_shapes).map((bs) => (
                      <button
                        key={bs.id}
                        type="button"
                        onClick={() => setComp((prev) => ({ ...prev, text: { ...prev.text, box_shape: bs.id } }))}
                        className={cn(
                          'px-2 py-0.5 rounded-[6px] border text-[10.5px] font-medium whitespace-nowrap transition-all',
                          (comp.text.box_shape || 'sharp_rect') === bs.id
                            ? 'border-rose-400 bg-rose-500/15 text-rose-300'
                            : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                        )}
                      >
                        {bs.label}
                      </button>
                    ))}
                  </div>
                  <div className="flex items-center gap-1 flex-wrap">
                    <span className="text-[10px] uppercase tracking-wide text-[var(--ink-muted)] w-[46px] shrink-0">Finish</span>
                    {(componentOptions.text_finishes || FALLBACK_COMPONENT_OPTIONS.text_finishes).map((tf) => (
                      <button
                        key={tf.id}
                        type="button"
                        onClick={() => setComp((prev) => ({ ...prev, text: { ...prev.text, text_finish: tf.id } }))}
                        className={cn(
                          'px-2 py-0.5 rounded-[6px] border text-[10.5px] font-medium whitespace-nowrap transition-all',
                          (comp.text.text_finish || 'clean_matte') === tf.id
                            ? 'border-amber-400 bg-amber-500/15 text-amber-300'
                            : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                        )}
                      >
                        {tf.label}
                      </button>
                    ))}
                  </div>
                  <div className="flex items-center gap-1 flex-wrap">
                    <span className="text-[10px] uppercase tracking-wide text-[var(--ink-muted)] w-[46px] shrink-0">Position</span>
                    {[
                      { id: 'bottom_left', label: 'Bottom (Classic)' },
                      { id: 'top_left', label: 'Top (TV-Safe)' },
                    ].map((tp) => (
                      <button
                        key={tp.id}
                        type="button"
                        onClick={() => setTextPlacementMode(tp.id)}
                        title={tp.id === 'top_left' ? '2027 TV Browse layout: places headline at top above TV scroll fold and proof below' : 'Classic bottom-left Option D headline with proof upper-left'}
                        className={cn(
                          'px-2 py-0.5 rounded-[6px] border text-[10.5px] font-medium whitespace-nowrap transition-all',
                          (comp.text.placement || 'bottom_left') === tp.id
                            ? 'border-emerald-400 bg-emerald-500/15 text-emerald-300'
                            : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                        )}
                      >
                        {tp.label}
                      </button>
                    ))}
                  </div>
                </div>
                {/* Real-Time Title <-> Thumbnail 2027 Packaging Guardrail Strip */}
                {livePackagingAudit.wordCount > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                    {livePackagingAudit.hasTitle && (
                      livePackagingAudit.repeatedWords.length > 0 ? (
                        <span
                          title="2027 Study: Thumbnails with ZERO repeated title words earn +25% median views"
                          className="text-[10px] font-mono-ui px-1.5 py-0.5 rounded border border-amber-500/45 bg-amber-500/12 text-amber-300"
                        >
                          ⚠ Repeats Title: {livePackagingAudit.repeatedWords.slice(0, 3).join(', ')}
                        </span>
                      ) : (
                        <span
                          title="Title and thumbnail split the job cleanly (+25% median views in 2027 study)"
                          className="text-[10px] font-mono-ui px-1.5 py-0.5 rounded border border-emerald-500/35 bg-emerald-500/10 text-emerald-300"
                        >
                          ✓ Zero Title Overlap (+25%)
                        </span>
                      )
                    )}
                    {livePackagingAudit.wordCount <= 2 && !livePackagingAudit.hasQuestion && (
                      <span
                        title="2027 Study: 1–2 word declarative text beats multi-word phrases by +42%"
                        className="text-[10px] font-mono-ui px-1.5 py-0.5 rounded border border-emerald-500/35 bg-emerald-500/10 text-emerald-300"
                      >
                        ✓ {livePackagingAudit.wordCount}-Word Punch (+42%)
                      </span>
                    )}
                    {livePackagingAudit.hasQuestion && (
                      <span
                        title="2027 Study: Questions on thumbnails underperform declarative verdicts (advisory only)"
                        className="text-[10px] font-mono-ui px-1.5 py-0.5 rounded border border-amber-500/45 bg-amber-500/12 text-amber-300"
                      >
                        ⚠ Thumb Question (?) — declarative verdict usually wins
                      </span>
                    )}
                  </div>
                )}
                {(comp.text.highlight_color || 'red') !== 'none' && headlineWords.length > 0 && (
                  <div className="flex items-center gap-1.5 flex-wrap pt-0.5">
                    <span className="text-[10.5px] text-[var(--ink-muted)]">Highlight word:</span>
                    {headlineWords.map((w, idx) => (
                      <button
                        key={`${w}_${idx}`}
                        type="button"
                        onClick={() => setComp((prev) => ({ ...prev, text: { ...prev.text, highlight_word: w } }))}
                        className={cn(
                          'px-2 py-0.5 rounded text-[11px] font-bold uppercase border transition-all',
                          comp.text.highlight_word === w
                            ? (comp.text.highlight_color === 'green' ? 'bg-emerald-500 border-emerald-400 text-black' : comp.text.highlight_color === 'yellow' ? 'bg-amber-400 border-amber-300 text-black' : 'bg-red-600 border-red-500 text-white')
                            : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-secondary)]'
                        )}
                      >
                        {w}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* COMPONENT 4: MAIN FOCAL POINT (LOCKED 4 ARCHETYPES FP-A..D) */}
              <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11.5px] font-semibold uppercase tracking-wide text-[var(--ink)]">
                    4 · Main Focal Point <span className="text-[10px] font-mono-ui text-emerald-300 font-normal normal-case">· Locked</span>
                  </span>
                  <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--ink-secondary)] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={Boolean(comp.focal_point.hide_branding)}
                      onChange={(e) => setComp((prev) => ({ ...prev, focal_point: { ...prev.focal_point, hide_branding: e.target.checked } }))}
                      className="rounded border-[var(--border)] accent-rose-500"
                    />
                    Hide Ticker/Logo
                  </label>
                </div>
                <div className="grid grid-cols-3 gap-1">
                  {(componentOptions.focal_types || FALLBACK_COMPONENT_OPTIONS.focal_types).map((ft) => (
                    <button
                      key={ft.id}
                      type="button"
                      onClick={() => setComp((prev) => {
                        const changedType = normalizeFocalType(prev.focal_point.type) !== ft.id
                        return {
                          ...prev,
                          focal_point: {
                            ...prev.focal_point,
                            type: ft.id,
                            hide_branding: ft.id === 'mystery_object' ? true : prev.focal_point.hide_branding,
                            chart_trend: ft.id === 'chart_dip' ? 'v' : ft.id === 'chart_cliff' ? 'down' : (prev.focal_point.chart_trend || 'down'),
                            // Clear stale mismatched prop image & description when switching focal archetype!
                            source_image_path: changedType && ft.id !== 'ceo_or_photo' ? '' : prev.focal_point.source_image_path,
                            description: changedType ? '' : prev.focal_point.description,
                          },
                        }
                      })}
                      className={cn(
                        'px-2 py-1 rounded-[6px] border text-[10.5px] font-medium truncate transition-all',
                        normalizeFocalType(comp.focal_point.type) === ft.id
                          ? 'border-rose-400 bg-rose-500/15 text-rose-300'
                          : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                      )}
                    >
                      {ft.label}
                    </button>
                  ))}
                </div>
                {normalizeFocalType(comp.focal_point.type) === 'blurred_ticker' && (
                  <div className="rounded-[8px] border border-[var(--border)] bg-[var(--bg)] p-2.5 space-y-2">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="text-[10px] uppercase tracking-wide text-[var(--ink-muted)] shrink-0">Stamp</span>
                      {['REDACTED', 'MY #1 BUY', 'HIDDEN PICK', '?'].map((preset) => (
                        <button
                          key={preset}
                          type="button"
                          onClick={() => setComp((prev) => ({ ...prev, focal_point: { ...prev.focal_point, blur_label: preset } }))}
                          className={cn(
                            'px-2 py-0.5 rounded-[5px] border text-[10.5px] font-semibold',
                            (comp.focal_point.blur_label || 'REDACTED') === preset
                              ? 'border-rose-400 bg-rose-500/15 text-rose-300'
                              : 'border-[var(--border)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                          )}
                        >
                          {preset}
                        </button>
                      ))}
                      <Input
                        value={comp.focal_point.blur_label ?? 'REDACTED'}
                        onChange={(e) => setComp((prev) => ({ ...prev, focal_point: { ...prev.focal_point, blur_label: e.target.value.toUpperCase() } }))}
                        placeholder="REDACTED"
                        className="h-6 w-[110px] text-[10.5px] font-bold uppercase"
                      />
                    </div>
                    <div className="flex items-center gap-1 flex-wrap">
                      <span className="text-[10px] uppercase tracking-wide text-[var(--ink-muted)] shrink-0">Accent</span>
                      {['red', 'green', 'yellow', 'white'].map((col) => (
                        <button
                          key={col}
                          type="button"
                          onClick={() => setComp((prev) => ({ ...prev, focal_point: { ...prev.focal_point, blur_color: col } }))}
                          className={cn(
                            'px-2 py-0.5 rounded-[5px] border text-[10.5px] capitalize',
                            (comp.focal_point.blur_color || 'red') === col
                              ? 'border-emerald-400 bg-emerald-500/15 text-emerald-300 font-semibold'
                              : 'border-[var(--border)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                          )}
                        >
                          {col}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                {(normalizeFocalType(comp.focal_point.type) === 'chart_cliff' || normalizeFocalType(comp.focal_point.type) === 'chart_dip') && (
                  <div className="rounded-[8px] border border-[var(--border)] bg-[var(--bg)] p-2.5 space-y-2">
                    <div className="flex items-center gap-1 flex-wrap">
                      <span className="text-[10px] uppercase tracking-wide text-[var(--ink-muted)] w-[44px] shrink-0">Style</span>
                      {[
                        { id: 'line', label: 'Line Chart' },
                        { id: 'candlestick', label: 'Candlestick' },
                      ].map((cs) => (
                        <button
                          key={cs.id}
                          type="button"
                          onClick={() => setComp((prev) => ({ ...prev, focal_point: { ...prev.focal_point, chart_style: cs.id } }))}
                          className={cn(
                            'px-2 py-0.5 rounded-[5px] border text-[10.5px] font-medium transition-all',
                            (comp.focal_point.chart_style || 'line') === cs.id
                              ? 'border-emerald-400 bg-emerald-500/15 text-emerald-300'
                              : 'border-[var(--border)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                          )}
                        >
                          {cs.label}
                        </button>
                      ))}
                    </div>
                    <div className="flex items-center gap-1 flex-wrap">
                      <span className="text-[10px] uppercase tracking-wide text-[var(--ink-muted)] w-[44px] shrink-0">Trend</span>
                      {[
                        { id: 'down', label: 'Downtrend' },
                        { id: 'steep_down', label: 'Steep Crash' },
                        { id: 'up', label: 'Uptrend' },
                        { id: 'steep_up', label: 'Rocket Surge' },
                        { id: 'v', label: 'V-Shape' },
                      ].map((ct) => (
                        <button
                          key={ct.id}
                          type="button"
                          onClick={() => setComp((prev) => ({ ...prev, focal_point: { ...prev.focal_point, chart_trend: ct.id } }))}
                          className={cn(
                            'px-2 py-0.5 rounded-[5px] border text-[10.5px] font-medium transition-all',
                            (comp.focal_point.chart_trend || (normalizeFocalType(comp.focal_point.type) === 'chart_dip' ? 'v' : 'down')) === ct.id
                              ? 'border-rose-400 bg-rose-500/15 text-rose-300'
                              : 'border-[var(--border)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                          )}
                        >
                          {ct.label}
                        </button>
                      ))}
                    </div>
                    <div className="flex items-center gap-1 flex-wrap">
                      <span className="text-[10px] uppercase tracking-wide text-[var(--ink-muted)] w-[44px] shrink-0">Zone</span>
                      {[
                        { id: 'none', label: 'None' },
                        { id: 'target_ring', label: 'Target Ring (5A)' },
                        { id: 'support_band', label: 'Support Band (5B)' },
                      ].map((cz) => (
                        <button
                          key={cz.id}
                          type="button"
                          onClick={() => setComp((prev) => ({
                            ...prev,
                            focal_point: {
                              ...prev.focal_point,
                              chart_zone: cz.id,
                              chart_zone_label: cz.id === 'support_band' ? 'SUPPORT' : cz.id === 'target_ring' ? 'BUY ZONE' : '',
                            },
                          }))}
                          className={cn(
                            'px-2 py-0.5 rounded-[5px] border text-[10.5px] font-medium transition-all',
                            (comp.focal_point.chart_zone || 'none') === cz.id
                              ? 'border-amber-400 bg-amber-500/15 text-amber-300'
                              : 'border-[var(--border)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                          )}
                        >
                          {cz.label}
                        </button>
                      ))}
                      {(comp.focal_point.chart_zone === 'target_ring' || comp.focal_point.chart_zone === 'support_band') && (
                        <Input
                          value={comp.focal_point.chart_zone_label || ''}
                          onChange={(e) => setComp((prev) => ({ ...prev, focal_point: { ...prev.focal_point, chart_zone_label: e.target.value.toUpperCase() } }))}
                          placeholder="BUY ZONE"
                          className="h-6 w-[96px] text-[10.5px] font-bold uppercase px-1.5"
                        />
                      )}
                    </div>
                  </div>
                )}
                <div className="flex items-center gap-1.5">
                  <Input
                    value={comp.focal_point.description}
                    onChange={(e) => setComp((prev) => ({ ...prev, focal_point: { ...prev.focal_point, description: e.target.value } }))}
                    placeholder="Describe a custom prop (e.g. NVIDIA 10-Q with yellow $518B highlight)…"
                    className="h-8 text-[12px] flex-1"
                  />
                  <Button
                    variant="secondary"
                    size="xs"
                    disabled={generatingProp || !comp.focal_point.description.trim()}
                    onClick={handleGenerateFocalProp}
                    title="Generate an isolated transparent PNG prop via Nano Banana 3 + SAM 2.1 and place it on the Live Canvas"
                    className="shrink-0 h-8"
                  >
                    {generatingProp ? <Loader2 className="h-3 w-3 animate-spin" /> : <Sparkles className="h-3 w-3 text-amber-300" />}
                    AI Prop
                  </Button>
                </div>
                {/* Reusable Studio Props Shelf (Built-In Cutouts + Saved AI Props) */}
                {((studioPacks?.props?.length || 0) > 0 || foregrounds.some((f) => f.emotion === 'ai_prop')) && (
                  <div className="space-y-1">
                    <div className="text-[10px] uppercase tracking-wide text-[var(--ink-muted)]">Reusable Transparent Props (Click to Place)</div>
                    <div className="flex items-center gap-1.5 overflow-x-auto pb-1">
                      {[
                        ...(studioPacks?.props || []),
                        ...foregrounds.filter((f) => f.emotion === 'ai_prop').slice(0, 8),
                      ].map((pr) => {
                        const active = comp.focal_point.source_image_path === pr.image_path
                        return (
                          <button
                            key={pr.id}
                            type="button"
                            title={pr.label}
                            onClick={() => {
                              setComp((prev) => ({
                                ...prev,
                                focal_point: {
                                  ...prev.focal_point,
                                  type: pr.focal_type || prev.focal_point.type,
                                  source_image_path: pr.image_path,
                                },
                              }))
                              setStageView('live')
                            }}
                            className={cn(
                              'flex flex-col items-center gap-0.5 p-1 rounded-[7px] border shrink-0 w-[68px] bg-[#0a0f1c] transition-all',
                              active ? 'border-emerald-400 ring-1 ring-emerald-400/40' : 'border-[var(--border)] hover:border-[var(--ink-muted)]'
                            )}
                          >
                            <img src={fileUrl(pr.image_path)} alt={pr.label} className="h-9 w-12 object-contain" />
                            <span className="text-[9px] text-[var(--ink-secondary)] truncate w-full text-center">{pr.label}</span>
                          </button>
                        )
                      })}
                    </div>
                  </div>
                )}
                <div className="flex items-center gap-2 flex-wrap">
                  <input ref={focalFileInputRef} type="file" accept="image/*" className="hidden" onChange={handleUploadFocalFile} />
                  <Button variant="secondary" size="xs" disabled={uploadingFocal} onClick={() => focalFileInputRef.current?.click()}>
                    {uploadingFocal ? <Loader2 className="h-3 w-3 animate-spin" /> : <ImagePlus className="h-3 w-3" />}
                    {comp.focal_point.source_image_path ? 'Swap Photo / Screenshot' : 'Attach Real Photo / Quote'}
                  </Button>
                  {(videoCtx?.slides?.length || 0) > 0 && (
                    <Button variant="ghost" size="xs" onClick={() => setShowSlidePicker((s) => !s)}>
                      <Layers className="h-3 w-3" /> Video Slides ({videoCtx.slides.length})
                    </Button>
                  )}
                  {comp.focal_point.source_image_path && (
                    <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-emerald-500/10 border border-emerald-500/30 text-[10.5px] text-emerald-300">
                      <img src={fileUrl(comp.focal_point.source_image_path)} alt="" className="h-4 w-6 object-cover rounded-[2px]" />
                      Attached
                      <button
                        type="button"
                        onClick={() => setComp((prev) => ({ ...prev, focal_point: { ...prev.focal_point, source_image_path: '' } }))}
                        className="hover:text-white"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </div>
                  )}
                </div>
                {showSlidePicker && (videoCtx?.slides?.length || 0) > 0 && (
                  <div className="grid grid-cols-3 gap-1.5 pt-1 max-h-[140px] overflow-y-auto">
                    {videoCtx.slides.filter((s) => s.path).map((s) => (
                      <button
                        key={s.id}
                        type="button"
                        onClick={() => {
                          setComp((prev) => ({ ...prev, focal_point: { ...prev.focal_point, source_image_path: s.path, type: 'document_quote' } }))
                          setShowSlidePicker(false)
                          toast.success(`Attached slide "${s.label}"`)
                        }}
                        className="rounded border border-[var(--border)] overflow-hidden hover:border-rose-400"
                      >
                        <img src={s.url} alt={s.label} className="w-full aspect-video object-cover" />
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* COMPONENT 5: ACCESSORIES (ALL 8 LOCKED STUDIO ACCESSORIES) */}
              <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2.5">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span className="text-[11.5px] font-semibold uppercase tracking-wide text-[var(--ink)]">
                    5 · Accessories <span className="text-[10px] font-mono-ui text-emerald-300 font-normal normal-case">· 8 Locked</span>
                  </span>
                  <div className="inline-flex items-center gap-1">
                    {[
                      { id: 'white', bg: '#FFFFFF' },
                      { id: 'red', bg: '#F62222' },
                      { id: 'yellow', bg: '#FACC15' },
                      { id: 'green', bg: '#22C55E' },
                    ].map((ac) => (
                      <button
                        key={ac.id}
                        type="button"
                        title={`Accessory color: ${ac.id}`}
                        onClick={() => setComp((prev) => ({ ...prev, accessories: { ...prev.accessories, color: ac.id } }))}
                        className={cn(
                          'h-4 w-4 rounded-full border-2 transition-transform',
                          (comp.accessories.color || 'white') === ac.id ? 'border-white scale-110' : 'border-transparent opacity-60 hover:opacity-100'
                        )}
                        style={{ backgroundColor: ac.bg }}
                      />
                    ))}
                  </div>
                </div>
                <div className="flex items-center gap-1.5 flex-wrap">
                  {[
                    { key: 'circle', label: '○ Circle' },
                    { key: 'arrow', label: '↗ Arrow' },
                    { key: 'underline', label: '═ Underline' },
                    { key: 'highlighter', label: '▬ Highlighter' },
                    { key: 'stat_pill', label: '🏷 Stat Pill' },
                    { key: 'verdict_stamp', label: '📌 Stamp' },
                    { key: 'red_x', label: '✕ Red X' },
                    { key: 'vs_badge', label: '⚡ VS' },
                  ].map((item) => (
                    <button
                      key={item.key}
                      type="button"
                      onClick={() => setComp((prev) => ({
                        ...prev,
                        accessories: { ...prev.accessories, [item.key]: !prev.accessories[item.key] },
                      }))}
                      className={cn(
                        'px-2 py-1 rounded-[6px] border text-[10.5px] font-medium transition-all',
                        comp.accessories[item.key]
                          ? 'border-rose-400 bg-rose-500/15 text-rose-300'
                          : 'border-[var(--border)] bg-[var(--bg)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                      )}
                    >
                      {item.label}
                    </button>
                  ))}
                  <select
                    value={comp.accessories.emoji || ''}
                    onChange={(e) => setComp((prev) => ({ ...prev, accessories: { ...prev.accessories, emoji: e.target.value } }))}
                    className="h-7 rounded-[6px] border border-[var(--border)] bg-[var(--bg)] px-2 text-[10.5px] text-[var(--ink)]"
                  >
                    {(componentOptions.emojis || FALLBACK_COMPONENT_OPTIONS.emojis).map((em) => (
                      <option key={em || 'none'} value={em}>{em ? `Emoji: ${em}` : 'No Emoji'}</option>
                    ))}
                  </select>
                </div>

                {/* Inline Editor: #3 Tilted Rounded Stat Pill */}
                {comp.accessories.stat_pill && (
                  <div className="flex items-center gap-1.5 flex-wrap rounded-[7px] border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5">
                    <span className="text-[10px] uppercase tracking-wide text-[var(--ink-muted)]">Stat Pill</span>
                    <Input
                      value={comp.accessories.stat_text ?? '-54%'}
                      onChange={(e) => setComp((prev) => ({ ...prev, accessories: { ...prev.accessories, stat_text: e.target.value.toUpperCase() } }))}
                      placeholder="-54%"
                      className="h-6 w-[88px] text-[11px] font-bold uppercase px-1.5"
                    />
                    {['red', 'green', 'yellow', 'white'].map((sc) => (
                      <button
                        key={sc}
                        type="button"
                        onClick={() => setComp((prev) => ({ ...prev, accessories: { ...prev.accessories, stat_color: sc } }))}
                        className={cn(
                          'px-1.5 py-0.5 rounded text-[10px] capitalize border',
                          (comp.accessories.stat_color || 'red') === sc
                            ? 'border-rose-400 bg-rose-500/15 text-rose-300'
                            : 'border-[var(--border)] text-[var(--ink-muted)]'
                        )}
                      >
                        {sc}
                      </button>
                    ))}
                  </div>
                )}

                {/* Inline Editor: #4 Editorial Verdict Stamp (4A Ink | 4B Dark-Backed) */}
                {comp.accessories.verdict_stamp && (
                  <div className="flex items-center gap-1.5 flex-wrap rounded-[7px] border border-[var(--border)] bg-[var(--bg)] px-2 py-1.5">
                    <span className="text-[10px] uppercase tracking-wide text-[var(--ink-muted)]">Stamp</span>
                    <Input
                      value={comp.accessories.stamp_text ?? 'LEAKED!'}
                      onChange={(e) => setComp((prev) => ({ ...prev, accessories: { ...prev.accessories, stamp_text: e.target.value.toUpperCase() } }))}
                      placeholder="LEAKED!"
                      className="h-6 w-[104px] text-[11px] font-bold uppercase px-1.5"
                    />
                    {[
                      { id: 'ink', label: 'Ink (4A)' },
                      { id: 'dark_backed', label: 'Dark-Backed (4B)' },
                    ].map((st) => (
                      <button
                        key={st.id}
                        type="button"
                        onClick={() => setComp((prev) => ({ ...prev, accessories: { ...prev.accessories, stamp_style: st.id } }))}
                        className={cn(
                          'px-1.5 py-0.5 rounded text-[10px] border',
                          (comp.accessories.stamp_style || 'ink') === st.id
                            ? 'border-rose-400 bg-rose-500/15 text-rose-300'
                            : 'border-[var(--border)] text-[var(--ink-muted)]'
                        )}
                      >
                        {st.label}
                      </button>
                    ))}
                  </div>
                )}

                {(comp.accessories.circle || comp.accessories.arrow || comp.accessories.emoji) && (
                  <div className="space-y-1">
                    {comp.accessories.arrow && (
                      <div className="text-[10.5px] text-[var(--ink-muted)]">
                        A→B rule: arrow starts cleanly above the lower-left headline and points up into the circled target.
                      </div>
                    )}
                    <Input
                      value={comp.accessories.note}
                      onChange={(e) => setComp((prev) => ({ ...prev, accessories: { ...prev.accessories, note: e.target.value } }))}
                      placeholder="Where to point (e.g. Circle cliff peak + white curved arrow from headline up to circle)"
                      className="h-8 text-[11.5px]"
                    />
                  </div>
                )}
              </div>

              {/* STYLE ANCHOR + GENERATE BAR */}
              <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2.5">
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-[10.5px] text-[var(--ink-muted)] mb-1">Style Anchor Template</label>
                    <select
                      value={styleAnchorId}
                      onChange={(e) => setStyleAnchorId(e.target.value)}
                      className="w-full h-8 rounded-[7px] border border-[var(--border)] bg-[var(--bg)] px-2 text-[11.5px] text-[var(--ink)]"
                    >
                      <option value="">Auto-Match Crisp Winner</option>
                      {pinnedWinners.map((w) => (
                        <option key={w.id} value={w.id}>{w.title?.slice(0, 42)}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-[10.5px] text-[var(--ink-muted)] mb-1">Face Blending</label>
                    <select
                      value={faceMode}
                      onChange={(e) => setFaceMode(e.target.value)}
                      className="w-full h-8 rounded-[7px] border border-[var(--border)] bg-[var(--bg)] px-2 text-[11.5px] text-[var(--ink)]"
                    >
                      <option value="full_ai">Full AI Blend (Recommended)</option>
                      <option value="clean_plate_lock">Clean Plate + Pixel Lock</option>
                      <option value="no_face">No Face Editorial</option>
                    </select>
                  </div>
                </div>

                <div className="flex items-center gap-2 flex-wrap pt-1">
                  <Button
                    variant="primary"
                    size="sm"
                    className="flex-1 min-w-[180px]"
                    disabled={rendering}
                    onClick={() => handleRender({ mode: 'dual', parentGen: null })}
                  >
                    {rendering ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                    {engines.openai_image_ready ? 'Race Nano Banana 3 + GPT 2.6' : 'Generate · Nano Banana 3'}
                  </Button>
                  {engines.openai_image_ready ? (
                    <select
                      value={openaiTier}
                      onChange={(e) => setOpenaiTier(e.target.value)}
                      title="OpenAI GPT Image 2.6 quality tier"
                      className="h-8 rounded-[7px] border border-[var(--border)] bg-[var(--bg)] px-2 text-[11px] text-[var(--ink)]"
                    >
                      <option value="flare">GPT 2.6 Flare (~$0.05)</option>
                      <option value="sunburst">GPT 2.6 Sunburst (~$0.18)</option>
                    </select>
                  ) : (
                    <Button variant="secondary" size="sm" disabled={stagingBridge} onClick={handleStageChatGPTBridge}>
                      <ExternalLink className="h-3.5 w-3.5" />
                      ChatGPT Handoff
                    </Button>
                  )}
                </div>
              </div>
            </div>

            {/* RIGHT COLUMN (7 cols, STICKY): LIVE INTERACTIVE CANVAS + AI POLISHED STAGE + FILMSTRIP */}
            <div className="lg:col-span-7 lg:sticky lg:top-4 lg:self-start space-y-3">
              {/* ACTIVE PREVIEW STAGE */}
              <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div className="flex items-center gap-2 flex-wrap">
                    <div className="inline-flex rounded-[7px] border border-[var(--border)] bg-[var(--bg)] p-0.5">
                      <button
                        type="button"
                        onClick={() => setStageView('live')}
                        className={cn(
                          'px-2.5 py-0.5 rounded-[5px] text-[11px] font-medium transition-colors',
                          stageView === 'live' ? 'bg-emerald-500/20 text-emerald-300' : 'text-[var(--ink-muted)] hover:text-[var(--ink)]'
                        )}
                      >
                        Live Canvas
                      </button>
                      <button
                        type="button"
                        onClick={() => setStageView('render')}
                        className={cn(
                          'px-2.5 py-0.5 rounded-[5px] text-[11px] font-medium transition-colors',
                          stageView === 'render' ? 'bg-rose-500/20 text-rose-300' : 'text-[var(--ink-muted)] hover:text-[var(--ink)]'
                        )}
                      >
                        {activeGen ? `AI Render v${activeGen.version || 1}` : 'AI Render'}
                      </button>
                    </div>
                    {activeGen?.status === 'rendering' && (
                      <span className="inline-flex items-center gap-1 text-[11px] text-amber-300">
                        <Loader2 className="h-3 w-3 animate-spin" /> Rendering…
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5 flex-wrap">
                    {stageView === 'live' && (
                      <Button
                        variant="secondary"
                        size="xs"
                        disabled={savingDirect}
                        onClick={handleDirectSaveCanvas}
                        title="Save this exact 1280×720 Live Canvas straight into Version History ($0, 0.1s, zero AI drift)"
                      >
                        {savingDirect ? <Loader2 className="h-3 w-3 animate-spin" /> : <Download className="h-3 w-3 text-emerald-300" />}
                        Save 1280×720 Direct
                      </Button>
                    )}
                    <Button
                      variant="primary"
                      size="xs"
                      disabled={rendering}
                      onClick={() => handleRender({ mode: 'dual', parentGen: null, includeBlueprint: stageView === 'live' })}
                    >
                      {rendering ? <Loader2 className="h-3 w-3 animate-spin" /> : <Sparkles className="h-3 w-3" />}
                      {stageView === 'live'
                        ? (engines.openai_image_ready ? 'AI Polish (Both)' : 'AI Polish Pass →')
                        : 'New Fresh Render'}
                    </Button>
                    <div className="inline-flex rounded-[7px] border border-[var(--border)] bg-[var(--bg)] p-0.5">
                      <button
                        type="button"
                        onClick={() => setPreviewMode('full')}
                        className={cn('px-2 py-0.5 rounded-[5px] text-[11px]', previewMode === 'full' ? 'bg-[var(--surface)] text-[var(--ink)] font-medium' : 'text-[var(--ink-muted)]')}
                      >
                        16:9 Full
                      </button>
                      <button
                        type="button"
                        onClick={() => setPreviewMode('mobile')}
                        className={cn('px-2 py-0.5 rounded-[5px] text-[11px]', previewMode === 'mobile' ? 'bg-[var(--surface)] text-[var(--ink)] font-medium' : 'text-[var(--ink-muted)]')}
                      >
                        168px Mobile
                      </button>
                    </div>
                    {stageView === 'live' && (
                      <div className="inline-flex rounded-[7px] border border-[var(--border)] bg-[var(--bg)] p-0.5" title="1-click A/B flip between Classic Bottom-Left text and 2027 TV-Safe Top-Left text">
                        <button
                          type="button"
                          onClick={() => setTextPlacementMode('bottom_left')}
                          className={cn('px-2 py-0.5 rounded-[5px] text-[11px]', (comp.text.placement || 'bottom_left') !== 'top_left' ? 'bg-[var(--surface)] text-[var(--ink)] font-medium' : 'text-[var(--ink-muted)]')}
                        >
                          Text Bottom
                        </button>
                        <button
                          type="button"
                          onClick={() => setTextPlacementMode('top_left')}
                          className={cn('px-2 py-0.5 rounded-[5px] text-[11px]', comp.text.placement === 'top_left' ? 'bg-emerald-500/20 text-emerald-300 font-medium' : 'text-[var(--ink-muted)]')}
                        >
                          Text Top (TV)
                        </button>
                      </div>
                    )}
                    <input ref={importGenInputRef} type="file" accept="image/*" className="hidden" onChange={handleImportExternalGen} />
                    <Button variant="ghost" size="xs" disabled={importingExternal} onClick={() => importGenInputRef.current?.click()}>
                      <Upload className="h-3 w-3" /> Import PNG
                    </Button>
                    {stageView === 'render' && activeGen?.status === 'done' && (
                      <>
                        <Button variant="ghost" size="xs" onClick={() => handleToggleStar(activeGen)}>
                          <Star className={cn('h-3.5 w-3.5', activeGen.starred ? 'fill-amber-400 text-amber-400' : '')} />
                        </Button>
                        <Button variant="ghost" size="xs" disabled={auditingGenId === activeGen.id} onClick={() => handleVisionAudit(activeGen)}>
                          {auditingGenId === activeGen.id ? <Loader2 className="h-3 w-3 animate-spin" /> : <Eye className="h-3 w-3" />}
                          Audit
                        </Button>
                        <Button variant="secondary" size="xs" onClick={handleExportAB}>
                          <Download className="h-3 w-3" /> Export
                        </Button>
                        {selectedProjectId && (
                          <Button
                            variant="primary"
                            size="xs"
                            disabled={applyingGenId === activeGen.id}
                            onClick={() => handleApplyToProject(activeGen)}
                          >
                            {applyingGenId === activeGen.id ? <Loader2 className="h-3 w-3 animate-spin" /> : <Check className="h-3 w-3" />}
                            Lock Final
                          </Button>
                        )}
                      </>
                    )}
                  </div>
                </div>

                {/* LIVE INTERACTIVE 5-COMPONENT BLUEPRINT OR AI POLISHED RENDER */}
                {stageView === 'live' ? (
                  <ThumbnailLiveCanvas
                    ref={liveCanvasRef}
                    comp={comp}
                    palette={palettes.find((p) => p.id === comp.background.palette_id) || palettes[0]}
                    headshotAsset={headshots.find((h) => h.id === comp.headshot.headshot_id) || headshots[0]}
                    secondFaceAsset={comp.headshot.second_face_id ? headshots.find((h) => h.id === comp.headshot.second_face_id) || null : null}
                    ticker={activeTicker}
                    wordmarkBannerUri={wordmarkBannerUri}
                    studioPacks={studioPacks}
                    rects={layoutRects}
                    onRectsChange={setLayoutRects}
                    previewMode={previewMode}
                    onResetLayout={() => setLayoutRects(defaultRectsForFacePos(comp.headshot.position || 'right', comp.text.placement || 'bottom_left'))}
                  />
                ) : dualPair.length >= 2 ? (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {dualPair.map((g) => (
                      <div key={g.id} className="rounded-[10px] border border-[var(--border)] bg-[var(--bg)] p-2 space-y-2">
                        <div className="flex items-center justify-between text-[11px]">
                          <span className="font-semibold text-[var(--ink)]">{engineLabel(g)}</span>
                          <span className="font-mono-ui text-[10px] text-[var(--ink-muted)]">
                            {g.status === 'done' ? 'Ready ✓' : g.status === 'error' ? 'Error' : 'Rendering…'}
                          </span>
                        </div>
                        <div className="aspect-video rounded-[7px] overflow-hidden border border-[var(--border)] bg-black/50 flex items-center justify-center">
                          {g.status === 'done' && g.image_path ? (
                            <img src={fileUrl(g.image_path)} alt={g.overlay_text || ''} className="w-full h-full object-cover" />
                          ) : g.status === 'error' ? (
                            <span className="text-[11px] text-rose-400 px-3 text-center">{g.error_text || 'Render failed'}</span>
                          ) : (
                            <div className="flex items-center gap-1.5 text-[11.5px] text-[var(--ink-muted)]">
                              <Loader2 className="h-4 w-4 animate-spin" /> Generating…
                            </div>
                          )}
                        </div>
                        {g.status === 'done' && (
                          <Button variant="secondary" size="xs" className="w-full" onClick={() => selectGeneration(g)}>
                            Pick as Base to Iterate →
                          </Button>
                        )}
                      </div>
                    ))}
                  </div>
                ) : activeGen ? (
                  previewMode === 'mobile' ? (
                    <div className="rounded-[10px] border border-[var(--border)] bg-[#0f0f0f] p-4 space-y-3">
                      <div className="text-[10.5px] font-mono-ui text-[var(--ink-muted)] uppercase">YouTube Mobile Feed Check (168px Thumb + Locked Title)</div>
                      <div className="flex items-start gap-3 max-w-[420px]">
                        <div className="relative w-[168px] shrink-0 aspect-video rounded-[8px] overflow-hidden bg-black">
                          {activeGen.image_path && (
                            <img src={fileUrl(activeGen.image_path)} alt="" className="w-full h-full object-cover" />
                          )}
                          <span className="absolute bottom-1 right-1 bg-black/85 text-white text-[9.5px] font-mono-ui px-1 rounded">14:22</span>
                        </div>
                        <div className="min-w-0 space-y-1">
                          <div className="text-[13px] font-semibold text-white leading-snug line-clamp-2">
                            {titleBrief?.locked_title || titleDraft || 'Your Locked Video Title'}
                          </div>
                          <div className="text-[11px] text-zinc-400">Fundamentals of Investing · 18K views · 3 hours ago</div>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <div className="aspect-video rounded-[10px] overflow-hidden border border-[var(--border)] bg-black/60 flex items-center justify-center relative">
                      {activeGen.status === 'done' && activeGen.image_path ? (
                        <img src={fileUrl(activeGen.image_path)} alt={activeGen.overlay_text || ''} className="w-full h-full object-cover" />
                      ) : activeGen.status === 'error' ? (
                        <div className="text-center px-6 space-y-2">
                          <div className="text-[12.5px] text-rose-400">{activeGen.error_text || 'Render failed'}</div>
                          <Button variant="secondary" size="xs" onClick={() => handleRender({ mode: activeGen.engine || 'gemini' })}>
                            Retry Render
                          </Button>
                        </div>
                      ) : (
                        <div className="flex items-center gap-2 text-[12.5px] text-[var(--ink-muted)]">
                          <Loader2 className="h-4 w-4 animate-spin" /> Rendering via {engineLabel(activeGen)}…
                        </div>
                      )}
                    </div>
                  )
                ) : (
                  <div className="aspect-video rounded-[10px] border border-dashed border-[var(--border)] bg-[var(--bg)] flex flex-col items-center justify-center text-center px-6 space-y-2">
                    <Sparkles className="h-6 w-6 text-rose-400/70" />
                    <div className="text-[13px] font-medium text-[var(--ink)]">Ready to Build Your Starting Point</div>
                    <p className="text-[11.5px] text-[var(--ink-muted)] max-w-sm">
                      Click <strong>Pitch 3 Narrative Concepts</strong> above or tweak the 5 Building Blocks on the left, then hit <strong>Generate</strong> to race Nano Banana 3 &amp; GPT Image 2.6.
                    </p>
                  </div>
                )}

                {/* Vision CTR Audit inline readout if present */}
                {activeGen?.audit?.overall_score != null && (
                  <div className="rounded-[8px] border border-[var(--border)] bg-[var(--bg)] p-3 text-[11.5px] space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-[var(--ink)]">Vision CTR Audit: {activeGen.audit.overall_score}/100 · {activeGen.audit.verdict}</span>
                      {activeGen.audit.suggested_text_swap && (
                        <span className="text-amber-300 font-mono-ui text-[10.5px]">Suggested Text: {activeGen.audit.suggested_text_swap}</span>
                      )}
                    </div>
                    {activeGen.audit.title_synergy_note && (
                      <div className="text-[var(--ink-secondary)]">{activeGen.audit.title_synergy_note}</div>
                    )}
                  </div>
                )}
              </div>

              {/* LIVE MODULAR DIFF BANNER (Lights up whenever you change a component on the left while viewing a render!) */}
              {activeGen?.status === 'done' && pendingDiffBadges.length > 0 && (
                <div className="rounded-[10px] border border-amber-400/50 bg-amber-500/[0.08] px-3.5 py-2.5 flex items-center justify-between gap-3 flex-wrap">
                  <div className="space-y-1 min-w-0">
                    <div className="text-[11.5px] font-semibold text-amber-200 flex items-center gap-1.5">
                      <Wand2 className="h-3.5 w-3.5 text-amber-400 shrink-0" />
                      {pendingDiffBadges.length} modular change{pendingDiffBadges.length === 1 ? '' : 's'} queued for v{activeGen.version || 1}
                    </div>
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {pendingDiffBadges.map((b, i) => (
                        <span key={i} className="px-1.5 py-0.5 rounded bg-black/40 border border-amber-400/30 text-[10.5px] font-mono-ui text-amber-100">
                          {b}
                        </span>
                      ))}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {stageView === 'render' && (
                      <Button
                        variant="secondary"
                        size="xs"
                        onClick={() => setStageView('live')}
                      >
                        Preview Live Canvas
                      </Button>
                    )}
                    <Button
                      variant="ghost"
                      size="xs"
                      onClick={() => selectGeneration(activeGen)}
                    >
                      Reset
                    </Button>
                    <Button
                      variant="primary"
                      size="xs"
                      disabled={rendering}
                      onClick={() => handleRender({ mode: 'gemini', parentGen: activeGen, customNote: tweakNote, includeBlueprint: stageView === 'live' })}
                    >
                      {rendering ? <Loader2 className="h-3 w-3 animate-spin" /> : <Sparkles className="h-3 w-3" />}
                      Apply Changes to v{activeGen.version || 1} →
                    </Button>
                    {engines.openai_image_ready && (
                      <Button
                        variant="secondary"
                        size="xs"
                        disabled={rendering}
                        onClick={() => handleRender({ mode: 'openai', parentGen: activeGen, customNote: tweakNote })}
                      >
                        via GPT 2.6
                      </Button>
                    )}
                  </div>
                </div>
              )}

              {/* SURGICAL CROSS-MODEL ITERATION PANEL */}
              {activeGen?.status === 'done' && (
                <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <div>
                      <div className="text-[12.5px] font-semibold text-[var(--ink)] flex items-center gap-1.5">
                        <Wand2 className="h-3.5 w-3.5 text-rose-400" />
                        Surgical Iteration on v{activeGen.version || 1} ({engineLabel(activeGen)})
                      </div>
                      <p className="text-[11px] text-[var(--ink-muted)]">
                        Swap any component on the left and/or type a surgical fix below — untouched elements &amp; your face stay locked.
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5 flex-wrap">
                    {SURGICAL_CHIPS.map((ch) => (
                      <button
                        key={ch.id}
                        type="button"
                        onClick={() => setTweakNote((prev) => (prev ? `${prev}\n${ch.note}` : ch.note))}
                        className="px-2 py-1 rounded-full border border-[var(--border)] bg-[var(--bg)] text-[10.5px] text-[var(--ink-secondary)] hover:border-rose-400 hover:text-[var(--ink)] transition-colors"
                      >
                        {ch.label}
                      </button>
                    ))}
                  </div>

                  <textarea
                    rows={2}
                    value={tweakNote}
                    onChange={(e) => setTweakNote(e.target.value)}
                    placeholder='e.g. "Add a ? after CRYPTO, move the circle to the top of the cliff, and put a small flat Bitcoin logo top-left"'
                    className="w-full rounded-[8px] border border-[var(--border)] bg-[var(--bg)] px-3 py-2 text-[12px] text-[var(--ink)] placeholder:text-[var(--ink-muted)] focus:outline-none focus:border-rose-400"
                  />

                  <div className="flex items-center gap-2 flex-wrap">
                    <Button
                      variant="primary"
                      size="xs"
                      disabled={rendering}
                      onClick={() => handleRender({ mode: 'gemini', parentGen: activeGen, customNote: tweakNote })}
                    >
                      <Send className="h-3 w-3" /> Iterate · Nano Banana 3
                    </Button>
                    {engines.openai_image_ready ? (
                      <>
                        <Button
                          variant="secondary"
                          size="xs"
                          disabled={rendering}
                          onClick={() => handleRender({ mode: 'openai', parentGen: activeGen, customNote: tweakNote })}
                        >
                          <Send className="h-3 w-3" /> Iterate · GPT 2.6 ({openaiTier === 'sunburst' ? 'Sunburst' : 'Flare'})
                        </Button>
                        <Button
                          variant="ghost"
                          size="xs"
                          disabled={rendering}
                          onClick={() => handleRender({ mode: 'dual', parentGen: activeGen, customNote: tweakNote })}
                        >
                          <Sparkles className="h-3 w-3" /> Both Side-by-Side
                        </Button>
                      </>
                    ) : (
                      <Button variant="secondary" size="xs" disabled={stagingBridge} onClick={handleStageChatGPTBridge}>
                        <ExternalLink className="h-3 w-3" /> Iterate in ChatGPT Web
                      </Button>
                    )}
                  </div>
                </div>
              )}

              {/* VERSION FILMSTRIP (v1 -> v2 -> v3) */}
              {projectGens.length > 0 && (
                <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2">
                  <div className="flex items-center justify-between text-[11.5px]">
                    <span className="font-semibold text-[var(--ink)]">Version History ({projectGens.length})</span>
                    <span className="text-[10.5px] text-[var(--ink-muted)]">Click any version to restore its 5 components &amp; continue iterating</span>
                  </div>
                  <div className="flex items-center gap-2.5 overflow-x-auto pb-1">
                    {projectGens.map((g) => {
                      const isSel = activeGen?.id === g.id && dualPair.length < 2
                      return (
                        <div
                          key={g.id}
                          onClick={() => selectGeneration(g)}
                          className={cn(
                            'group relative w-[148px] shrink-0 rounded-[8px] border p-1.5 cursor-pointer transition-all space-y-1',
                            isSel ? 'border-rose-400 bg-rose-500/[0.08]' : 'border-[var(--border)] bg-[var(--bg)] hover:border-[var(--ink-muted)]'
                          )}
                        >
                          <div className="aspect-video rounded-[5px] overflow-hidden bg-black/50 flex items-center justify-center relative">
                            {g.status === 'done' && g.image_path ? (
                              <img src={fileUrl(g.image_path)} alt="" className="w-full h-full object-cover" />
                            ) : g.status === 'error' ? (
                              <span className="text-[10px] text-rose-400">Error</span>
                            ) : (
                              <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--ink-muted)]" />
                            )}
                            <span className="absolute top-1 left-1 bg-black/80 text-white text-[9px] font-mono-ui px-1 rounded">
                              v{g.version || 1}
                            </span>
                            {g.starred ? (
                              <Star className="absolute top-1 right-1 h-3 w-3 fill-amber-400 text-amber-400" />
                            ) : null}
                            <button
                              type="button"
                              onClick={(e) => { e.stopPropagation(); handleDeleteGen(g) }}
                              className="opacity-0 group-hover:opacity-100 absolute bottom-1 right-1 h-5 w-5 rounded bg-black/80 text-zinc-300 hover:text-rose-400 inline-flex items-center justify-center transition-opacity"
                              title="Delete version"
                            >
                              <Trash2 className="h-3 w-3" />
                            </button>
                          </div>
                          <div className="text-[10px] font-mono-ui text-[var(--ink-muted)] truncate">
                            {engineLabel(g)}
                          </div>
                        </div>
                      )
                    })}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* ===================== TAB 2: HEADSHOTS & STYLE LIBRARY ===================== */}
      {tab === 'library' && (
        <div className="space-y-5">
          {/* HEADSHOT LIBRARY */}
          <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
            <div className="flex items-center justify-between gap-3 flex-wrap">
              <div>
                <h2 className="text-[13.5px] font-semibold text-[var(--ink)]">My Headshot Library ({headshots.length})</h2>
                <p className="text-[11.5px] text-[var(--ink-muted)]">
                  Upload new studio headshots (auto-cutout + emotion tagging). Click any card to edit label, emotion, or gaze side.
                </p>
              </div>
              <div>
                <input ref={hsUploadInputRef} type="file" accept="image/*" multiple className="hidden" onChange={handleUploadHeadshots} />
                <Button variant="primary" size="xs" disabled={uploadingHeadshots} onClick={() => hsUploadInputRef.current?.click()}>
                  {uploadingHeadshots ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
                  + Add Headshots
                </Button>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-3">
              {headshots.map((hs) => {
                const isEd = editingHsId === hs.id
                return (
                  <div key={hs.id} className="rounded-[10px] border border-[var(--border)] bg-[var(--bg)] p-2 space-y-2">
                    <div className="aspect-square rounded-[7px] overflow-hidden bg-[#0a0f1f] flex items-center justify-center">
                      <img src={fileUrl(hs.image_path)} alt={hs.label} className="w-full h-full object-contain" />
                    </div>
                    {isEd ? (
                      <div className="space-y-1.5">
                        <Input value={hsLabelDraft} onChange={(e) => setHsLabelDraft(e.target.value)} className="h-7 text-[11px]" placeholder="Label" />
                        <Input value={hsEmotionDraft} onChange={(e) => setHsEmotionDraft(e.target.value)} className="h-7 text-[11px]" placeholder="serious / skeptical" />
                        <select value={hsDirDraft} onChange={(e) => setHsDirDraft(e.target.value)} className="w-full h-7 rounded border border-[var(--border)] bg-[var(--surface)] px-1.5 text-[11px] text-[var(--ink)]">
                          <option value="right">Right</option>
                          <option value="center">Center</option>
                          <option value="left">Left</option>
                        </select>
                        <div className="flex items-center gap-1">
                          <Button variant="primary" size="xs" className="flex-1" onClick={() => handleSaveHeadshotMeta(hs.id)}>Save</Button>
                          <Button variant="ghost" size="xs" onClick={() => setEditingHsId('')}>Cancel</Button>
                        </div>
                      </div>
                    ) : (
                      <div className="space-y-1">
                        <div className="text-[11.5px] font-medium text-[var(--ink)] truncate">{hs.label}</div>
                        <div className="text-[10px] font-mono-ui text-[var(--ink-muted)] truncate">
                          {hs.emotion || 'serious'} · {hs.direction || 'right'}
                        </div>
                        <div className="flex items-center justify-between pt-0.5">
                          <button
                            type="button"
                            onClick={() => {
                              setEditingHsId(hs.id)
                              setHsLabelDraft(hs.label || '')
                              setHsEmotionDraft(hs.emotion || 'serious')
                              setHsDirDraft(hs.direction || 'right')
                            }}
                            className="text-[10.5px] text-sky-400 hover:underline"
                          >
                            Edit
                          </button>
                          {confirmDeleteHsId === hs.id ? (
                            <button type="button" onClick={() => handleDeleteHeadshot(hs.id)} className="text-[10.5px] text-rose-400 font-semibold">
                              Confirm
                            </button>
                          ) : (
                            <button type="button" onClick={() => setConfirmDeleteHsId(hs.id)} className="text-[10.5px] text-[var(--ink-muted)] hover:text-rose-400">
                              Delete
                            </button>
                          )}
                        </div>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </div>

          {/* STYLE ANCHORS (YOUR CHANNEL WINNERS) */}
          <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
            <div className="flex items-center justify-between gap-3 flex-wrap">
              <div>
                <h2 className="text-[13.5px] font-semibold text-[var(--ink)]">Style Anchor Templates ({winners.length})</h2>
                <p className="text-[11.5px] text-[var(--ink-muted)]">
                  Pin your crispest long-form thumbnails so Nano Banana 3 &amp; GPT Image 2.6 anchor typography, dark contrast, and spacing to your real look.
                </p>
              </div>
              <Button variant="secondary" size="xs" disabled={syncingYt} onClick={handleSyncYtWinners}>
                {syncingYt ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
                Sync YouTube Analytics
              </Button>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
              {winners.filter((w) => w.image_path).slice(0, 16).map((w) => (
                <div key={w.id} className="rounded-[9px] border border-[var(--border)] bg-[var(--bg)] p-2 space-y-1.5">
                  <div className="aspect-video rounded-[6px] overflow-hidden bg-black/50">
                    <img src={fileUrl(w.image_path)} alt={w.title} className="w-full h-full object-cover" />
                  </div>
                  <div className="flex items-center justify-between gap-1.5">
                    <div className="min-w-0">
                      <div className="text-[11px] font-medium text-[var(--ink)] truncate">{w.title}</div>
                      {w.ctr ? <div className="text-[10px] font-mono-ui text-emerald-300">{w.ctr}% CTR</div> : null}
                    </div>
                    <button
                      type="button"
                      onClick={() => handleTogglePinWinner(w)}
                      className={cn(
                        'px-2 py-0.5 rounded text-[10px] font-medium border shrink-0',
                        w.pinned ? 'border-amber-400/50 bg-amber-500/15 text-amber-300' : 'border-[var(--border)] text-[var(--ink-muted)]'
                      )}
                    >
                      {w.pinned ? 'Pinned ★' : 'Pin'}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  )

  if (embedded) return content
  return <div className="h-full w-full overflow-y-auto">{content}</div>
}
