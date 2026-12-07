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

const STUDIO_TABS = [
  { value: 'composer', label: '1. Rough Composer' },
  { value: 'race', label: '2. Concept Race' },
  { value: 'filmstrip', label: '3. Renders & Audit' },
  { value: 'memory', label: '4. Visual Memory' },
]

const FACE_MODES = [
  { value: 'clean_plate_lock', label: 'Clean Plate + Real Face Lock' },
  { value: 'full_ai', label: 'Full AI Blend' },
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
  const [tab, setTab] = useState('composer')
  const [selectedProjectId, setSelectedProjectId] = useState(initialProjectId || '')
  const [loading, setLoading] = useState(true)

  // Bootstrap data
  const [palettes, setPalettes] = useState([])
  const [archetypes, setArchetypes] = useState([])
  const [tastePills, setTastePills] = useState([])
  const [styleDna, setStyleDna] = useState({})
  const [winners, setWinners] = useState([])
  const [competitors, setCompetitors] = useState([])
  const [headshots, setHeadshots] = useState([])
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
  const [showSafeZone, setShowSafeZone] = useState(true)
  const [showLogo, setShowLogo] = useState(true)
  const [customLogoPath, setCustomLogoPath] = useState('')
  const [foregroundUrl, setForegroundUrl] = useState('')
  const [foregroundPath, setForegroundPath] = useState('')
  const [competitorRefId, setCompetitorRefId] = useState('')

  const [line1, setLine1] = useState('WATCH THIS')
  const [line2, setLine2] = useState('DATE')
  const [verdictColor, setVerdictColor] = useState('red') // 'red' | 'green' | 'gold'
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
  const dragRef = useRef(null)

  // Concept race & rendering state
  const [activeRaceId, setActiveRaceId] = useState('')
  const [raceStarting, setRaceStarting] = useState(false)
  const [renderingIds, setRenderingIds] = useState([])

  // Filmstrip & Refine drawer state
  const [selectedGenId, setSelectedGenId] = useState('')
  const [refineNote, setRefineNote] = useState('')
  const [refineHeadshotId, setRefineHeadshotId] = useState('')
  const [auditingId, setAuditingId] = useState('')
  const [feedMode, setFeedMode] = useState('mobile')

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

  // Poll any active concept race
  const activeRace = useMemo(
    () => races.find((r) => r.id === activeRaceId) || races[0] || null,
    [races, activeRaceId]
  )

  useEffect(() => {
    if (!activeRace || activeRace.status !== 'running') return
    const timer = setInterval(async () => {
      const d = await api('GET', `/api/thumb-studio/concept-races/${activeRace.id}`)
      if (d && !d.error) {
        setRaces((prev) => prev.map((r) => (r.id === d.id ? d : r)))
        if (d.status !== 'running') clearInterval(timer)
      }
    }, 1200)
    return () => clearInterval(timer)
  }, [activeRace?.id, activeRace?.status])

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

  // Apply archetype preset cleanly to canvas slots
  const applyArchetype = useCallback((archId) => {
    setArchetype(archId)
    const found = archetypes.find((a) => a.id === archId)
    if (found?.default_slots) {
      setSlots(JSON.parse(JSON.stringify(found.default_slots)))
    }
  }, [archetypes])

  // Direct canvas drag handlers
  const onLayerMouseDown = (layerKey, e) => {
    e.preventDefault()
    e.stopPropagation()
    setActiveLayer(layerKey)
    const rect = canvasBoxRef.current?.getBoundingClientRect()
    if (!rect) return
    const cur = slots[layerKey] || { x: 10, y: 10, w: 30, h: 30 }
    dragRef.current = {
      layerKey,
      startX: e.clientX,
      startY: e.clientY,
      origX: cur.x,
      origY: cur.y,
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
      setSlots((prev) => ({
        ...prev,
        [dr.layerKey]: {
          ...prev[dr.layerKey],
          x: Math.round(Math.max(-12, Math.min(88, dr.origX + dxPct))),
          y: Math.round(Math.max(-8, Math.min(88, dr.origY + dyPct))),
        },
      }))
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
    setSlots((prev) => {
      const cur = prev[layerKey] || { x: 10, y: 10, w: 30, h: 30 }
      return {
        ...prev,
        [layerKey]: {
          ...cur,
          w: Math.round(Math.max(12, Math.min(85, cur.w + delta))),
          h: Math.round(Math.max(12, Math.min(105, cur.h + delta))),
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

  const verdictHex = verdictColor === 'green'
    ? (curPalette.verdict_bull || '#14A44D')
    : verdictColor === 'gold'
      ? (curPalette.accent || '#E3AD5B')
      : (curPalette.verdict_box || '#E62020')

  const overlapWords = useMemo(
    () => checkTitleOverlap(videoTitle, `${line1} ${line2}`),
    [videoTitle, line1, line2]
  )

  // Export exact 1280x720 rough composition snapshot via offscreen <canvas>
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

    // 2. Foreground Proof / Slide
    if (foregroundUrl) {
      const fgImg = await loadImgElement(foregroundUrl)
      if (fgImg && slots.proof) {
        const px = (slots.proof.x / 100) * W
        const py = (slots.proof.y / 100) * H
        const pw = (slots.proof.w / 100) * W
        const ph = (slots.proof.h / 100) * H
        ctx.save()
        ctx.shadowColor = 'rgba(0,0,0,0.65)'
        ctx.shadowBlur = 24
        ctx.drawImage(fgImg, px, py, pw, ph)
        ctx.restore()
      }
    } else if (statBadge && slots.proof) {
      const px = (slots.proof.x / 100) * W
      const py = (slots.proof.y / 100) * H
      ctx.save()
      ctx.font = '900 132px Montserrat, Impact, sans-serif'
      ctx.fillStyle = curPalette.accent || '#2BE36F'
      ctx.shadowColor = 'rgba(0,0,0,0.75)'
      ctx.shadowBlur = 22
      ctx.fillText(statBadge, px, py + 120)
      ctx.restore()
    }

    // 3. Ticker Logo
    if (showLogo && (customLogoPath || videoCtx?.logo_url) && slots.logo) {
      const lSrc = customLogoPath ? fileUrl(customLogoPath) : videoCtx.logo_url
      const lImg = await loadImgElement(lSrc)
      if (lImg) {
        const lx = (slots.logo.x / 100) * W
        const ly = (slots.logo.y / 100) * H
        const lh = (slots.logo.h / 100) * H
        const lw = lh * (lImg.width / Math.max(1, lImg.height))
        ctx.drawImage(lImg, lx, ly, Math.min(lw, (slots.logo.w / 100) * W), lh)
      }
    }

    // 4. Headline lines (Line 1 white + Line 2 skewed verdict bar)
    if (slots.headline) {
      const hx = (slots.headline.x / 100) * W
      const hy = (slots.headline.y / 100) * H
      ctx.save()
      ctx.font = '900 84px Montserrat, Impact, sans-serif'
      ctx.shadowColor = 'rgba(0,0,0,0.75)'
      ctx.shadowBlur = 18
      if (line1) {
        ctx.fillStyle = '#FFFFFF'
        ctx.fillText(line1.toUpperCase(), hx, hy + 82)
      }
      if (line2) {
        const txt = line2.toUpperCase()
        const m = ctx.measureText(txt)
        const bx = hx - 8
        const by = hy + (line1 ? 98 : 16)
        const bw = m.width + 44
        const bh = 98
        ctx.save()
        ctx.transform(1, 0, -0.18, 1, 18, 0)
        ctx.fillStyle = verdictHex
        ctx.fillRect(bx, by, bw, bh)
        ctx.restore()
        ctx.fillStyle = verdictColor === 'gold' ? '#090B10' : '#FFFFFF'
        ctx.fillText(txt, hx + 14, by + 78)
      }
      ctx.restore()
    }

    // 5. Headshot ONLY when includeFace=true (omitted in clean_plate_lock so AI keeps host zone empty!)
    if (includeFace && curHeadshot && slots.headshot) {
      const hImg = await loadImgElement(fileUrl(curHeadshot.image_path))
      if (hImg) {
        const hx = (slots.headshot.x / 100) * W
        const hy = (slots.headshot.y / 100) * H
        const hh = (slots.headshot.h / 100) * H
        const hw = hh * (hImg.width / Math.max(1, hImg.height))
        ctx.save()
        if (slots.headshot.flipX) {
          ctx.translate(hx + hw, hy)
          ctx.scale(-1, 1)
          ctx.drawImage(hImg, 0, 0, hw, hh)
        } else {
          ctx.drawImage(hImg, hx, hy, hw, hh)
        }
        ctx.restore()
      }
    }

    return cv.toDataURL('image/png')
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
        overlay_line1: line1,
        overlay_line2: line2,
        stat_badge: statBadge,
        proof_idea: proofIdea,
        composition_brief: compositionBrief,
        headshot_id: headshotId,
        headshot_placement: slots.headshot,
        logo_path: showLogo ? (customLogoPath || videoCtx?.logo_path || '') : '',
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
      })
      if (d.error) { toast.error(d.error); return }
      setRaces((prev) => [d, ...prev])
      setActiveRaceId(d.id)
      toast.success('3-LLM Concept Race started (Claude vs Gemini vs ChatGPT)…')
    } finally {
      setRaceStarting(false)
    }
  }

  function loadConceptIntoComposer(c, autoRenderEngine = null) {
    applyArchetype(c.archetype || 'face_stat')
    if (c.palette_id) {
      setPaletteId(c.palette_id)
      const matchedBg = backgrounds.find((b) => (b.meta?.palette_id || b.emotion) === c.palette_id)
      if (matchedBg) setBgAssetId(matchedBg.id)
    }
    setLine1(c.overlay_line1 || '')
    setLine2(c.overlay_line2 || '')
    setStatBadge(c.stat_badge || '')
    setProofIdea(c.proof_idea || '')
    setCompositionBrief(c.composition_brief || '')
    if (c.headshot_id) setHeadshotId(c.headshot_id)
    if (c.palette_id === 'bullish_emerald') setVerdictColor('green')
    else if (c.palette_id === 'royal_navy_gold') setVerdictColor('gold')
    else setVerdictColor('red')

    if (!autoRenderEngine) {
      setTab('composer')
      toast.success(`Loaded "${c.concept_title}" into Rough Composer — tweak & render!`)
      return
    }

    // Immediate direct render from concept
    void (async () => {
      const d = await api('POST', '/api/thumb-studio/render', {
        project_id: selectedProjectId,
        source_mode: 'concept',
        engine: autoRenderEngine,
        face_mode: faceMode,
        palette_id: c.palette_id || paletteId,
        archetype: c.archetype || 'face_stat',
        overlay_line1: c.overlay_line1 || '',
        overlay_line2: c.overlay_line2 || '',
        stat_badge: c.stat_badge || '',
        proof_idea: c.proof_idea || '',
        composition_brief: c.composition_brief || '',
        headshot_id: c.headshot_id || headshotId,
        headshot_placement: slots.headshot,
        logo_path: showLogo ? (customLogoPath || videoCtx?.logo_path || '') : '',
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

  // Stage C: Refine selected generation (v1 -> v2 -> v3)
  const selectedGen = useMemo(
    () => generations.find((g) => g.id === selectedGenId) || generations[0] || null,
    [generations, selectedGenId]
  )

  async function handleRefine(customNote, overrideEngine = null) {
    if (!selectedGen) return
    const note = (customNote ?? refineNote).trim()
    const eng = overrideEngine || selectedGen.engine || 'gemini'
    if (!note && eng !== 'local_recomposite') {
      toast.error('Enter a tweak or click a Taste Pill.')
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
    })
    if (d.error) { toast.error(d.error); return }
    setGenerations((prev) => [d, ...prev])
    setSelectedGenId(d.id)
    setRefineNote('')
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
    toast.success(`Added "${d.asset.label}" to Brand Kit`)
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
      <input ref={headshotUploadRef} type="file" accept=".png,.jpg,.jpeg,.webp" className="hidden"
        onChange={(e) => { handleUploadBrandAsset('headshot', e.target.files?.[0], { emotion: 'custom', direction: 'right' }); e.target.value = '' }} />
      <input ref={bgUploadRef} type="file" accept=".png,.jpg,.jpeg,.webp" className="hidden"
        onChange={(e) => { handleUploadBrandAsset('background', e.target.files?.[0]); e.target.value = '' }} />
      <input ref={fgUploadRef} type="file" accept=".png,.jpg,.jpeg,.webp" className="hidden"
        onChange={(e) => { handleUploadBrandAsset('foreground', e.target.files?.[0]); e.target.value = '' }} />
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
                  Rough Composer · 3-LLM Race · Clean-Plate Face Lock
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
      <div className="flex-1 min-h-0 overflow-y-auto px-4 py-4">
        {loading ? (
          <div className="flex h-64 items-center justify-center gap-2 text-[13px] text-[var(--ink-muted)]">
            <Loader2 className="h-4 w-4 animate-spin" /> Loading Brand Kit &amp; Visual Memory…
          </div>
        ) : (
          <>
            {/* ==================== TAB 1: HYBRID ROUGH COMPOSER ==================== */}
            {tab === 'composer' && (
              <div className="mx-auto max-w-[1360px] grid grid-cols-1 lg:grid-cols-[1.35fr_1fr] gap-4 items-start">
                {/* LEFT: Archetypes + Live Interactive 16:9 Canvas + Render Bar */}
                <div className="space-y-3 min-w-0">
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

                  {/* Interactive 16:9 Rough Composition Canvas */}
                  <div
                    ref={canvasBoxRef}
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

                    {/* Draggable Proof / Video Slide / Big Stat Layer */}
                    {(foregroundUrl || statBadge) && slots.proof && (
                      <div
                        onMouseDown={(e) => onLayerMouseDown('proof', e)}
                        style={{
                          left: `${slots.proof.x}%`,
                          top: `${slots.proof.y}%`,
                          width: `${slots.proof.w}%`,
                          height: `${slots.proof.h}%`,
                        }}
                        className={cn(
                          'absolute cursor-move flex items-center justify-center rounded-[8px] transition-shadow',
                          activeLayer === 'proof' && 'ring-2 ring-sky-400/90 bg-sky-400/5'
                        )}
                      >
                        {foregroundUrl ? (
                          <img
                            src={foregroundUrl}
                            alt="Proof Ingredient"
                            className="max-h-full max-w-full object-contain rounded-[6px] shadow-xl pointer-events-none"
                          />
                        ) : (
                          <div
                            className="font-black tracking-tight leading-none drop-shadow-[0_6px_18px_rgba(0,0,0,0.85)] pointer-events-none"
                            style={{ fontSize: 'clamp(36px, 6.4vw, 94px)', color: curPalette.accent }}
                          >
                            {statBadge}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Draggable Ticker Logo Layer */}
                    {showLogo && (customLogoPath || videoCtx?.logo_url) && slots.logo && (
                      <div
                        onMouseDown={(e) => onLayerMouseDown('logo', e)}
                        style={{
                          left: `${slots.logo.x}%`,
                          top: `${slots.logo.y}%`,
                          width: `${slots.logo.w}%`,
                          height: `${slots.logo.h}%`,
                        }}
                        className={cn(
                          'absolute cursor-move flex items-center rounded-[6px]',
                          activeLayer === 'logo' && 'ring-2 ring-sky-400/90 bg-sky-400/10'
                        )}
                      >
                        <img
                          src={customLogoPath ? fileUrl(customLogoPath) : videoCtx.logo_url}
                          alt={ticker || 'Logo'}
                          className="h-full w-auto max-w-full object-contain rounded-[6px] drop-shadow-lg pointer-events-none"
                        />
                      </div>
                    )}

                    {/* Draggable Headline Layer */}
                    {(line1 || line2) && slots.headline && (
                      <div
                        onMouseDown={(e) => onLayerMouseDown('headline', e)}
                        style={{
                          left: `${slots.headline.x}%`,
                          top: `${slots.headline.y}%`,
                          width: `${slots.headline.w}%`,
                        }}
                        className={cn(
                          'absolute cursor-move flex flex-col items-start gap-1 rounded-[6px] p-1',
                          activeLayer === 'headline' && 'ring-2 ring-sky-400/90 bg-sky-400/5'
                        )}
                      >
                        {line1 && (
                          <div
                            className="font-black uppercase leading-[0.95] tracking-tight text-white drop-shadow-[0_4px_14px_rgba(0,0,0,0.9)] pointer-events-none"
                            style={{ fontSize: 'clamp(22px, 3.8vw, 54px)' }}
                          >
                            {line1}
                          </div>
                        )}
                        {line2 && (
                          <div
                            className="inline-block px-3 py-1 font-black uppercase leading-[0.95] tracking-tight shadow-xl pointer-events-none"
                            style={{
                              backgroundColor: verdictHex,
                              color: verdictColor === 'gold' ? '#090B10' : '#FFFFFF',
                              transform: 'skewX(-10deg) rotate(-1.5deg)',
                              fontSize: 'clamp(26px, 4.2vw, 60px)',
                            }}
                          >
                            {line2}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Draggable Real Studio Headshot Layer */}
                    {curHeadshot && slots.headshot && (
                      <div
                        onMouseDown={(e) => onLayerMouseDown('headshot', e)}
                        style={{
                          left: `${slots.headshot.x}%`,
                          top: `${slots.headshot.y}%`,
                          width: `${slots.headshot.w}%`,
                          height: `${slots.headshot.h}%`,
                        }}
                        className={cn(
                          'absolute cursor-move flex items-end justify-center rounded-[6px]',
                          activeLayer === 'headshot' && 'ring-2 ring-amber-400/90'
                        )}
                      >
                        <img
                          src={fileUrl(curHeadshot.image_path)}
                          alt={curHeadshot.label}
                          className="max-h-full max-w-full object-contain object-bottom drop-shadow-[0_8px_24px_rgba(0,0,0,0.85)] pointer-events-none"
                          style={{ transform: slots.headshot.flipX ? 'scaleX(-1)' : 'none' }}
                        />
                        {faceMode === 'clean_plate_lock' && (
                          <span className="absolute top-1.5 right-1.5 inline-flex items-center gap-1 rounded bg-emerald-500/90 px-1.5 py-0.5 text-[9.5px] font-bold text-black shadow">
                            <Lock className="h-2.5 w-2.5" /> PIXEL-LOCKED
                          </span>
                        )}
                      </div>
                    )}

                    {/* YouTube Duration Badge Safe-Zone Overlay */}
                    {showSafeZone && (
                      <div className="pointer-events-none absolute right-2 bottom-2 flex items-center gap-1.5">
                        <div className="rounded border border-dashed border-rose-400/70 bg-rose-500/15 px-2 py-1 text-[9px] font-mono-ui text-rose-200">
                          YT SAFE ZONE
                        </div>
                        <span className="rounded bg-black/85 px-1.5 py-0.5 font-mono-ui text-[11px] font-bold text-white">
                          16:24
                        </span>
                      </div>
                    )}
                  </div>

                  {/* Direct Manipulation Quick Controls */}
                  <div className="flex items-center justify-between gap-2 rounded-[9px] border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 flex-wrap">
                    <div className="flex items-center gap-1.5 text-[11px]">
                      <span className="text-[var(--ink-muted)]">Layer:</span>
                      {['headshot', 'headline', 'proof', 'logo'].map((lk) => (
                        <button
                          key={lk}
                          type="button"
                          onClick={() => setActiveLayer(lk)}
                          className={cn(
                            'rounded px-2 py-0.5 capitalize cursor-pointer text-[11px]',
                            activeLayer === lk
                              ? 'bg-[var(--surface-active)] text-[var(--ink)] font-semibold'
                              : 'text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                          )}
                        >
                          {lk}
                        </button>
                      ))}
                    </div>
                    <div className="flex items-center gap-1.5">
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

                  {/* Render Mode + Generate Action Bar */}
                  <div className="rounded-[11px] border border-[var(--border)] bg-[var(--surface)] p-3 space-y-2.5">
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <SegmentedControl options={FACE_MODES} value={faceMode} onChange={setFaceMode} />
                      <span className="text-[11px] text-[var(--ink-muted)]">
                        {faceMode === 'clean_plate_lock'
                          ? 'AI draws graphic with right side empty → your untouched PNG headshot composites cleanly (+ Clean Plate saved for Canva)'
                          : 'AI blends & lights your real headshot directly inside the generated scene'}
                      </span>
                    </div>

                    <div className="flex items-center gap-2 flex-wrap">
                      <Button
                        variant="primary"
                        size="sm"
                        disabled={!engines.gemini_image_ready}
                        onClick={() => handleRender('gemini')}
                      >
                        <Sparkles className="h-3.5 w-3.5" />
                        Polish with Gemini
                      </Button>

                      <Button
                        variant={engines.openai_image_ready ? 'brand' : 'secondary'}
                        size="sm"
                        onClick={() => handleRender('openai')}
                      >
                        <Wand2 className="h-3.5 w-3.5" />
                        Polish with OpenAI {engines.openai_image_ready ? '(gpt-image-1)' : '(Needs Key)'}
                      </Button>

                      {engines.gemini_image_ready && engines.openai_image_ready && (
                        <Button variant="secondary" size="sm" onClick={() => handleRender('both')}>
                          Race Both Side-by-Side
                        </Button>
                      )}

                      <Button variant="ghost" size="sm" onClick={handleChatGPTBridge} title="Copy prompt & reveal staged rough comp + headshot in Finder for ChatGPT.app ($0 extra API)">
                        <FolderOpen className="h-3.5 w-3.5" />
                        ChatGPT.app Bridge ($0)
                      </Button>

                      <Button variant="ghost" size="sm" onClick={() => extGenUploadRef.current?.click()}>
                        <Upload className="h-3.5 w-3.5" />
                        Import Result
                      </Button>
                    </div>
                  </div>
                </div>

                {/* RIGHT: Interchangeable Brand Ingredients (Motion Studio style) */}
                <div className="space-y-3 min-w-0">
                  {/* 1. Headline & Proof Hook */}
                  <div className="rounded-[11px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2.5">
                    <div className="flex items-center justify-between">
                      <span className="text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                        Overlay Copy (2–4 Words Max)
                      </span>
                      <div className="flex items-center gap-1">
                        {[
                          { k: 'red', c: '#E62020' },
                          { k: 'green', c: '#14A44D' },
                          { k: 'gold', c: '#E3AD5B' },
                        ].map((opt) => (
                          <button
                            key={opt.k}
                            type="button"
                            onClick={() => setVerdictColor(opt.k)}
                            title={`Verdict bar: ${opt.k}`}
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
                      <Input value={line1} onChange={(e) => setLine1(e.target.value)} placeholder="Line 1 (White)" className="h-8 text-[12px] font-semibold uppercase" />
                      <Input value={line2} onChange={(e) => setLine2(e.target.value)} placeholder="Line 2 (Verdict Box)" className="h-8 text-[12px] font-semibold uppercase" />
                    </div>

                    {overlapWords.length > 0 && (
                      <div className="rounded-[6px] bg-amber-500/12 border border-amber-500/30 px-2.5 py-1 text-[11px] text-amber-300">
                        Repeats title word(s): <strong>{overlapWords.join(', ')}</strong> — split the job for higher CTR!
                      </div>
                    )}

                    <div className="grid grid-cols-[110px_1fr] gap-2">
                      <Input value={statBadge} onChange={(e) => setStatBadge(e.target.value)} placeholder="Stat ($35B)" className="h-8 text-[12px] font-mono-ui" />
                      <Input value={proofIdea} onChange={(e) => setProofIdea(e.target.value)} placeholder="Proof object / scene note for AI (e.g. tilted Dec calendar)…" className="h-8 text-[12px]" />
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
                      <Button variant="ghost" size="xs" onClick={() => headshotUploadRef.current?.click()}>
                        <ImagePlus className="h-3 w-3" /> Add Pose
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
                          <span className="absolute inset-x-0 bottom-0 bg-black/75 px-1 py-0.5 text-[9px] text-zinc-200 truncate">
                            {hs.emotion || hs.label}
                          </span>
                        </button>
                      ))}
                    </div>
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

                  {/* 5. Video Ingredients (Ticker Logo + Upgraded Video Slides + Props) */}
                  <div className="rounded-[11px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                        Foreground Ingredients (Logo · Slides · Props)
                      </span>
                      <Button variant="ghost" size="xs" onClick={() => fgUploadRef.current?.click()}>
                        <ImagePlus className="h-3 w-3" /> Upload Prop/CEO
                      </Button>
                    </div>

                    <div className="flex items-center gap-2 flex-wrap">
                      {(customLogoPath || videoCtx?.logo_url) && (
                        <button
                          type="button"
                          onClick={() => setShowLogo((v) => !v)}
                          className={cn(
                            'inline-flex items-center gap-1.5 rounded-[7px] border px-2 py-1 text-[11px] cursor-pointer',
                            showLogo ? 'border-[var(--ok)] bg-[var(--ok)]/10 text-[var(--ink)]' : 'border-[var(--border)] text-[var(--ink-muted)]'
                          )}
                        >
                          <img src={customLogoPath ? fileUrl(customLogoPath) : videoCtx.logo_url} alt="" className="h-4 w-4 rounded object-contain" />
                          {ticker || 'Ticker'} Logo {showLogo ? 'ON' : 'OFF'}
                        </button>
                      )}
                      {foregroundUrl && (
                        <Button variant="ghost" size="xs" onClick={() => { setForegroundUrl(''); setForegroundPath('') }}>
                          <X className="h-3 w-3" /> Clear Foreground
                        </Button>
                      )}
                    </div>

                    {((videoCtx?.slides?.length || 0) > 0 || foregrounds.length > 0) ? (
                      <div className="grid grid-cols-3 gap-1.5 max-h-[140px] overflow-y-auto pr-0.5">
                        {(videoCtx?.slides || []).map((sl) => (
                          <button
                            key={sl.id}
                            type="button"
                            onClick={() => { setForegroundUrl(sl.url); setForegroundPath(sl.path || '') }}
                            className={cn(
                              'relative aspect-video rounded-[6px] overflow-hidden border bg-black cursor-pointer',
                              foregroundUrl === sl.url ? 'border-[var(--info)] ring-2 ring-[var(--info)]/35' : 'border-[var(--border)]'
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
                              onClick={() => { setForegroundUrl(u); setForegroundPath(fg.image_path) }}
                              className={cn(
                                'relative aspect-video rounded-[6px] overflow-hidden border bg-[#111] cursor-pointer',
                                foregroundUrl === u ? 'border-[var(--info)] ring-2 ring-[var(--info)]/35' : 'border-[var(--border)]'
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
                        Link a Video Card to auto-pull its upgraded 1080p slides &amp; ticker logo, or upload any Fiscal.ai chart / CEO cutout.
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
            )}

            {/* ==================== TAB 2: 3-LLM CONCEPT RACE ==================== */}
            {tab === 'race' && (
              <div className="mx-auto max-w-[1280px] space-y-4">
                <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
                  <div className="flex items-center justify-between gap-3 flex-wrap">
                    <div>
                      <h2 className="text-[14px] font-semibold">Anti-Anchored 3-LLM Thumbnail Concept Race ($0 Extra API)</h2>
                      <p className="text-[12px] text-[var(--ink-secondary)]">
                        Claude, Gemini &amp; ChatGPT independently pitch 2 distinct concepts using your locked title, script hook, Pinned Golden Winners, and real Headshot Pack — zero title-word repetition.
                      </p>
                    </div>
                    <Button variant="primary" size="sm" onClick={handleStartConceptRace} disabled={raceStarting || activeRace?.status === 'running'}>
                      {raceStarting || activeRace?.status === 'running'
                        ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        : <Sparkles className="h-3.5 w-3.5" />}
                      {activeRace?.status === 'running' ? 'Racing 3 LLMs…' : 'Run 3-LLM Concept Race'}
                    </Button>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-[120px_1fr] gap-2">
                    <Input value={ticker} onChange={(e) => setTicker(e.target.value.toUpperCase())} placeholder="Ticker" className="h-8 text-[12px] font-mono-ui uppercase" />
                    <Input value={videoTitle} onChange={(e) => setVideoTitle(e.target.value)} placeholder="Locked YouTube Title…" className="h-8 text-[12px]" />
                  </div>
                  <textarea
                    value={hookText}
                    onChange={(e) => setHookText(e.target.value)}
                    rows={2}
                    placeholder="Opening hook or core tension from your script (auto-loaded when linked to a Video Card)…"
                    className="w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--bg)] px-3 py-2 text-[12px] text-[var(--ink)] outline-none resize-none"
                  />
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

                          {(pdata.concepts || []).map((c) => {
                            const hs = headshots.find((h) => h.id === c.headshot_id)
                            return (
                              <div key={c.id} className="rounded-[10px] border border-[var(--border)] bg-[var(--bg)] p-3 space-y-2">
                                <div className="flex items-start justify-between gap-2">
                                  <div>
                                    <div className="text-[12.5px] font-semibold">{c.concept_title}</div>
                                    <div className="flex items-center gap-1.5 mt-1 flex-wrap">
                                      <Tag tone="info">{c.archetype}</Tag>
                                      <Tag tone="neutral">{c.palette_id}</Tag>
                                      <Tag tone={c.word_count <= 4 ? 'ok' : 'warn'}>{c.word_count}w</Tag>
                                    </div>
                                  </div>
                                  {hs && (
                                    <img
                                      src={fileUrl(hs.image_path)}
                                      alt={hs.label}
                                      className="h-10 w-10 rounded-[6px] object-contain bg-[#111520] border border-[var(--border)] shrink-0"
                                    />
                                  )}
                                </div>

                                <div className="rounded-[7px] bg-[var(--surface)] px-2.5 py-1.5 font-black uppercase tracking-tight text-[13px]">
                                  <span className="text-white">{c.overlay_line1}</span>{' '}
                                  <span className="rounded bg-rose-600 px-1.5 py-0.5 text-white">{c.overlay_line2}</span>
                                  {c.stat_badge && <span className="ml-2 font-mono-ui text-emerald-400">{c.stat_badge}</span>}
                                </div>

                                {(c.title_overlap_words || []).length > 0 && (
                                  <div className="text-[10.5px] text-amber-400">
                                    Title word overlap: {c.title_overlap_words.join(', ')}
                                  </div>
                                )}

                                <p className="text-[11.5px] text-[var(--ink-secondary)] leading-snug">
                                  <strong className="text-[var(--ink)]">Proof:</strong> {c.proof_idea}
                                </p>
                                <p className="text-[11px] text-[var(--ink-muted)] leading-snug">{c.why_click}</p>

                                <div className="flex items-center gap-1.5 pt-1">
                                  <Button variant="secondary" size="xs" className="flex-1" onClick={() => loadConceptIntoComposer(c, null)}>
                                    <Sliders className="h-3 w-3" /> Load in Composer
                                  </Button>
                                  <Button
                                    variant="primary"
                                    size="xs"
                                    disabled={!engines.gemini_image_ready}
                                    onClick={() => loadConceptIntoComposer(c, 'gemini')}
                                  >
                                    <Sparkles className="h-3 w-3" /> Render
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
                          {/* Iterative Taste Refinement */}
                          <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
                            <div>
                              <h3 className="text-[13px] font-semibold">Iterative Taste Refinement (v{selectedGen.version} → v{selectedGen.version + 1})</h3>
                              <p className="text-[11.5px] text-[var(--ink-secondary)] mt-0.5">
                                {selectedGen.clean_plate_path
                                  ? 'Edits the Clean Plate and re-composites your exact untouched face — zero AI face drift across revisions.'
                                  : 'Sends this version + your exact tweak into image-to-image refinement.'}
                              </p>
                            </div>

                            {/* 1-Click Taste Pills */}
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

                            {/* Plain-English Tweak Box */}
                            <div className="flex gap-2">
                              <Input
                                value={refineNote}
                                onChange={(e) => setRefineNote(e.target.value)}
                                onKeyDown={(e) => { if (e.key === 'Enter') handleRefine() }}
                                placeholder='e.g. "Replace text with WATCH THIS DATE + arrow to green ?"'
                                className="flex-1 h-8 text-[12px]"
                              />
                              <Button variant="primary" size="sm" onClick={() => handleRefine()}>
                                <Send className="h-3.5 w-3.5" /> Refine
                              </Button>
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
                              {w.ctr}% CTR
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
                          <div className="p-2 space-y-0.5">
                            <div className="text-[11px] font-medium line-clamp-2 leading-snug">{w.title}</div>
                            <div className="flex items-center justify-between text-[10px] text-[var(--ink-muted)] font-mono-ui">
                              <span>{w.ticker}</span>
                              <span>{(w.views || 0).toLocaleString()} views</span>
                            </div>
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
                          <div className="p-2">
                            <div className="text-[11px] font-medium line-clamp-1">{c.title}</div>
                            {c.note && <div className="text-[10px] text-[var(--ink-muted)] line-clamp-2 mt-0.5">{c.note}</div>}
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
