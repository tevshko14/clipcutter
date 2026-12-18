import React, { useState, useRef, useEffect, useCallback, useMemo, forwardRef, useImperativeHandle } from 'react'
import { FlipHorizontal2, RotateCcw, RotateCw, Move, Maximize2 } from 'lucide-react'
import { cn } from '@/lib/utils'

const PALETTE_FALLBACK = {
  bg_deep: '#03061C',
  bg_center: '#0D1E4D',
  accent: '#E3AD5B',
  verdict_box: '#E62020',
}

export const OPTION_D_FONT = '"Barlow Condensed", "Arial Narrow", "Arial Black", sans-serif'

export const ACCESSORY_COLORS = {
  white: '#FFFFFF',
  red: '#F62222',
  yellow: '#FACC15',
  green: '#22C55E',
}

export const DEFAULT_LAYOUT_RECTS = {
  headshot: { x: 54, y: 4, w: 46, h: 96, flipX: false },
  second_face: { x: 2, y: 12, w: 36, h: 88, flipX: false },
  focal: { x: 4, y: 5, w: 48, h: 44 },
  text: { x: 4, y: 53, w: 50, h: 40 },
  circle: { x: 28, y: 8, w: 16, h: 20, rot: -6 },
  arrow: { x: 23, y: 31, w: 15, h: 22, rot: 0, flipX: false },
  underline: { x: 4, y: 89, w: 28, h: 8, rot: -1.5 },
  highlighter: { x: 8, y: 24, w: 28, h: 9, rot: -2 },
  stat_pill: { x: 34, y: 8, w: 18, h: 14, rot: -4 },
  verdict_stamp: { x: 10, y: 14, w: 26, h: 15, rot: -6 },
  red_x: { x: 32, y: 14, w: 14, h: 22, rot: 0 },
  vs_badge: { x: 22, y: 18, w: 12, h: 18, rot: 0 },
  emoji: { x: 44, y: 40, w: 10, h: 16 },
}

export function defaultRectsForFacePos(pos = 'right', textPlacement = 'bottom_left') {
  const topText = textPlacement === 'top_left'
  if (pos === 'left') {
    return {
      ...DEFAULT_LAYOUT_RECTS,
      headshot: { x: 0, y: 4, w: 46, h: 96, flipX: false },
      second_face: { x: 60, y: 12, w: 36, h: 88, flipX: true },
      focal: topText ? { x: 48, y: 47, w: 48, h: 45 } : { x: 48, y: 5, w: 48, h: 44 },
      text: topText ? { x: 48, y: 5, w: 48, h: 38 } : { x: 48, y: 53, w: 48, h: 40 },
      circle: { x: 74, y: 8, w: 16, h: 20, rot: -6 },
      arrow: { x: 66, y: 31, w: 15, h: 22, rot: 0, flipX: false },
      underline: { x: 48, y: topText ? 42 : 89, w: 28, h: 8, rot: -1.5 },
      highlighter: { x: 54, y: 24, w: 28, h: 9, rot: -2 },
      stat_pill: { x: 76, y: 8, w: 18, h: 14, rot: -4 },
      verdict_stamp: { x: 56, y: 14, w: 26, h: 15, rot: -6 },
      red_x: { x: 74, y: 14, w: 14, h: 22, rot: 0 },
      vs_badge: { x: 44, y: 38, w: 12, h: 18, rot: 0 },
    }
  }
  if (pos === 'center') {
    return {
      ...DEFAULT_LAYOUT_RECTS,
      headshot: { x: 28, y: 8, w: 44, h: 92, flipX: false },
      second_face: { x: 2, y: 14, w: 34, h: 86, flipX: false },
      focal: topText ? { x: 4, y: 50, w: 28, h: 38 } : { x: 4, y: 8, w: 28, h: 36 },
      text: topText ? { x: 6, y: 4, w: 88, h: 34 } : { x: 6, y: 58, w: 88, h: 36 },
      circle: { x: 12, y: 12, w: 14, h: 18, rot: -6 },
      arrow: { x: 18, y: 34, w: 14, h: 20, rot: 0, flipX: false },
    }
  }
  if (pos === 'none') {
    return {
      ...DEFAULT_LAYOUT_RECTS,
      focal: topText ? { x: 12, y: 48, w: 76, h: 45 } : { x: 12, y: 5, w: 76, h: 44 },
      text: topText ? { x: 8, y: 5, w: 84, h: 38 } : { x: 8, y: 54, w: 84, h: 38 },
      circle: { x: 58, y: 10, w: 16, h: 20, rot: -6 },
      arrow: { x: 46, y: 32, w: 15, h: 22, rot: 0, flipX: false },
    }
  }
  return {
    ...DEFAULT_LAYOUT_RECTS,
    focal: topText ? { x: 4, y: 47, w: 48, h: 45 } : DEFAULT_LAYOUT_RECTS.focal,
    text: topText ? { x: 4, y: 5, w: 50, h: 38 } : DEFAULT_LAYOUT_RECTS.text,
    underline: topText ? { x: 4, y: 42, w: 28, h: 8, rot: -1.5 } : DEFAULT_LAYOUT_RECTS.underline,
  }
}

function fileUrl(path) {
  if (!path) return ''
  return `/api/thumb-studio/file?path=${encodeURIComponent(path)}`
}

function loadImg(src) {
  return new Promise((resolve) => {
    if (!src) return resolve(null)
    const im = new Image()
    im.crossOrigin = 'anonymous'
    im.onload = () => resolve(im)
    im.onerror = () => resolve(null)
    im.src = src
  })
}

function getHighlightSpec(highlightColor) {
  if (highlightColor === 'green') {
    return {
      bg: '#22C55E',
      bgTop: '#34E878',
      bgBot: '#15803D',
      fg: '#070A0F',
      glow: 'rgba(34,197,94,0.78)',
      glowInner: 'rgba(74,222,128,0.48)',
      metalStops: ['#DCFCE7', '#4ADE80', '#16A34A', '#86EFAC', '#14532D'],
      extrude: 'rgba(5,46,22,0.92)',
    }
  }
  if (highlightColor === 'yellow') {
    return {
      bg: '#FACC15',
      bgTop: '#FFF066',
      bgBot: '#CA8A04',
      fg: '#070A0F',
      glow: 'rgba(250,204,21,0.82)',
      glowInner: 'rgba(255,224,90,0.52)',
      metalStops: ['#FFF9C4', '#FFD833', '#D98900', '#FFEB73', '#A15B00'],
      extrude: 'rgba(54,30,0,0.92)',
    }
  }
  if (highlightColor === 'none') {
    return {
      bg: 'transparent',
      bgTop: 'transparent',
      bgBot: 'transparent',
      fg: '#FFFFFF',
      glow: 'rgba(255,255,255,0.42)',
      glowInner: 'rgba(255,255,255,0.22)',
      metalStops: ['#FFFFFF', '#EEF2F7', '#94A3B8', '#DCE4EE', '#758296'],
      extrude: 'rgba(10,14,22,0.92)',
    }
  }
  return {
    bg: '#E62020',
    bgTop: '#FF3B30',
    bgBot: '#B41010',
    fg: '#FFFFFF',
    glow: 'rgba(238,34,34,0.82)',
    glowInner: 'rgba(255,82,72,0.52)',
    metalStops: ['#FFD4D0', '#FF4D42', '#C41010', '#FF786E', '#7F0A0A'],
    extrude: 'rgba(56,6,6,0.92)',
  }
}

function getStatPillSpec(colorKey = 'red') {
  if (colorKey === 'green') return { bg: '#22C55E', fg: '#070A0F' }
  if (colorKey === 'yellow') return { bg: '#FACC15', fg: '#070A0F' }
  if (colorKey === 'white') return { bg: '#FFFFFF', fg: '#070A0F' }
  return { bg: '#E62020', fg: '#FFFFFF' }
}

function parseStatHighlight(desc = '', ticker = '') {
  const m = (desc || '').match(/(\$?\d+(?:\.\d+)?[BMKT%]?|\d+X)/i)
  return {
    stat: m ? m[1].toUpperCase() : (ticker ? `$${ticker}` : '$45B'),
    sub: (desc || 'KEY CATALYST').slice(0, 30).toUpperCase(),
  }
}

function getBrandBannerColors(ticker = '') {
  const tk = (ticker || '').toUpperCase()
  if (tk === 'NBIS') return { bg: '#CBF43A', fg: '#0A0D12', name: 'NEBIUS' }
  if (tk === 'NVDA') return { bg: '#76B900', fg: '#0A0D12', name: 'NVIDIA' }
  if (tk === 'SOFI') return { bg: '#00A2C7', fg: '#FFFFFF', name: 'SoFi' }
  if (tk === 'AVGO') return { bg: '#CC092F', fg: '#FFFFFF', name: 'BROADCOM' }
  if (tk === 'TSLA') return { bg: '#E31937', fg: '#FFFFFF', name: 'TESLA' }
  if (tk === 'MU') return { bg: '#0072CE', fg: '#FFFFFF', name: 'MICRON' }
  if (tk === 'AMD') return { bg: '#0F172A', fg: '#FFFFFF', name: 'AMD' }
  if (tk === 'META') return { bg: '#0866FF', fg: '#FFFFFF', name: 'META' }
  if (tk === 'GOOG' || tk === 'GOOGL') return { bg: '#FFFFFF', fg: '#0A0D12', name: 'GOOGLE' }
  if (tk === 'AMZN') return { bg: '#FF9900', fg: '#0A0D12', name: 'AMAZON' }
  if (tk === 'PLTR') return { bg: '#F8FAFC', fg: '#0A0D12', name: 'PALANTIR' }
  if (tk === 'BTC') return { bg: '#F7931A', fg: '#FFFFFF', name: 'BITCOIN' }
  return { bg: '#F8FAFC', fg: '#0A0D12', name: tk || 'STOCK' }
}

function resolveBackdropImagePath(bgMode, bgDesc, backdropId, studioPacks) {
  if (bgMode !== 'topic_scene') return ''
  const list = studioPacks?.backdrops || []
  if (!list.length) return ''
  if (backdropId) {
    const exact = list.find((b) => b.id === backdropId)
    if (exact?.image_path) return exact.image_path
  }
  const d = (bgDesc || '').toLowerCase()
  if (d.includes('silicon') || d.includes('circuit') || d.includes('wafer') || d.includes('chip') || d.includes('semi')) {
    const m = list.find((b) => b.id === 'silicon_circuit')
    if (m?.image_path) return m.image_path
  }
  if (d.includes('space') || d.includes('rocket') || d.includes('launch') || d.includes('orbit')) {
    const m = list.find((b) => b.id === 'space_launchpad')
    if (m?.image_path) return m.image_path
  }
  if (d.includes('wall') || d.includes('macro') || d.includes('fed') || d.includes('trading') || d.includes('marble')) {
    const m = list.find((b) => b.id === 'macro_fed')
    if (m?.image_path) return m.image_path
  }
  const dc = list.find((b) => b.id === 'data_center') || list[0]
  return dc?.image_path || ''
}

function resolveGridImagePath(bgMode, gridId, studioPacks) {
  if (bgMode !== 'dark_grid') return ''
  const list = studioPacks?.grids || []
  if (!list.length) return ''
  if (gridId) {
    const exact = list.find((g) => g.id === gridId)
    if (exact?.image_path) return exact.image_path
  }
  const obs = list.find((g) => g.id === 'grid_obsidian') || list[0]
  return obs?.image_path || ''
}

function resolveBuiltInPropPath(focalType, focalDesc, studioPacks) {
  const props = studioPacks?.props || []
  if (!props.length) return ''
  if (focalType === 'mystery_object') {
    return props.find((p) => p.id === 'prop_mystery_chip')?.image_path || ''
  }
  if (focalType === 'document_quote') {
    const d = (focalDesc || '').toLowerCase()
    if (d.includes('calendar') || d.includes('date') || d.includes('dec') || d.includes('countdown')) {
      return props.find((p) => p.id === 'prop_catalyst_calendar')?.image_path || ''
    }
    return props.find((p) => p.id === 'prop_sec_filing')?.image_path || ''
  }
  return ''
}

// =========================================================================
// PRO MODULAR 2x3 STOCK CHART ENGINE (Line | Candlestick × Down | Up | V)
// Deterministic realistic 84-tick market micro-volatility + 42 OHLC candles
// =========================================================================

function mulberry32(seed) {
  let a = seed >>> 0
  return function () {
    a |= 0
    a = (a + 0x6D2B79F5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function buildProChartData(trend = 'down') {
  const N = 84
  const seedMap = {
    down: 77311,
    up: 42019,
    v: 99123,
    steep_down: 51827,
    steep_up: 63409,
  }
  const rng = mulberry32(seedMap[trend] || 77311)

  const macroAnchors = {
    down: [
      [0.0, 0.56], [0.15, 0.50], [0.27, 0.54], [0.42, 0.36],
      [0.54, 0.40], [0.64, 0.14], [0.71, 0.58], [0.78, 0.51],
      [0.86, 0.80], [0.93, 0.77], [1.0, 0.90],
    ],
    up: [
      [0.0, 0.84], [0.16, 0.78], [0.28, 0.82], [0.40, 0.70],
      [0.52, 0.73], [0.64, 0.52], [0.75, 0.40], [0.87, 0.24],
      [1.0, 0.08],
    ],
    v: [
      [0.0, 0.20], [0.14, 0.38], [0.26, 0.54], [0.38, 0.72],
      [0.48, 0.88], [0.56, 0.76], [0.68, 0.54], [0.80, 0.32],
      [0.90, 0.20], [1.0, 0.09],
    ],
    // Straight dramatic cliff drop from top-left straight down to bottom-right
    steep_down: [
      [0.0, 0.09], [0.12, 0.14], [0.20, 0.11], [0.29, 0.28],
      [0.37, 0.24], [0.48, 0.48], [0.56, 0.43], [0.68, 0.68],
      [0.76, 0.62], [0.88, 0.84], [1.0, 0.93],
    ],
    // Straight volatile moonshot line surging from bottom-left to top-right
    steep_up: [
      [0.0, 0.92], [0.12, 0.86], [0.20, 0.89], [0.31, 0.71],
      [0.39, 0.75], [0.51, 0.51], [0.59, 0.56], [0.71, 0.31],
      [0.79, 0.36], [0.90, 0.15], [1.0, 0.07],
    ],
  }[trend] || [
    [0.0, 0.56], [0.64, 0.16], [1.0, 0.90],
  ]

  function interpMacro(t) {
    for (let i = 0; i < macroAnchors.length - 1; i++) {
      const [x0, y0] = macroAnchors[i]
      const [x1, y1] = macroAnchors[i + 1]
      if (t >= x0 && t <= x1) {
        const u = x1 === x0 ? 0 : (t - x0) / (x1 - x0)
        return y0 + (y1 - y0) * u
      }
    }
    return macroAnchors[macroAnchors.length - 1][1]
  }

  // Generate 84 realistic price ticks (higher volatility on steep_down / steep_up)
  const volAmp = (trend === 'steep_down' || trend === 'steep_up') ? 0.088 : 0.055
  const pts = []
  let jitter = 0
  for (let i = 0; i < N; i++) {
    const t = i / (N - 1)
    const base = interpMacro(t)
    jitter = jitter * 0.38 + (rng() - 0.5) * volAmp
    const y = Math.max(0.05, Math.min(0.94, base + jitter))
    pts.push({ x: t, y })
  }

  // Key turning point for 5A Target Ring
  let pivotIdx = Math.floor(N * 0.48)
  if (trend === 'down') {
    let bestY = 1
    for (let i = Math.floor(N * 0.5); i < Math.floor(N * 0.72); i++) {
      if (pts[i].y < bestY) { bestY = pts[i].y; pivotIdx = i }
    }
  } else if (trend === 'steep_down') {
    pivotIdx = Math.floor(N * 0.22)
  } else if (trend === 'v') {
    let maxY = 0
    for (let i = Math.floor(N * 0.36); i < Math.floor(N * 0.60); i++) {
      if (pts[i].y > maxY) { maxY = pts[i].y; pivotIdx = i }
    }
  } else if (trend === 'steep_up') {
    pivotIdx = Math.floor(N * 0.56)
  } else {
    pivotIdx = Math.floor(N * 0.52)
  }

  // Dedicated lower support pivot for 5B Support Band so SUPPORT sits on a real floor
  let supportIdx = pivotIdx
  if (trend === 'down' || trend === 'steep_down') {
    let maxY = 0
    for (let i = Math.floor(N * 0.72); i < Math.floor(N * 0.94); i++) {
      if (pts[i].y > maxY) { maxY = pts[i].y; supportIdx = i }
    }
  }

  // Build 42 realistic OHLC candlesticks paired 2-to-1 from the 84 ticks
  const candles = []
  for (let i = 0; i < N - 1; i += 2) {
    const p0 = pts[i]
    const p1 = pts[Math.min(N - 1, i + 2)]
    const o = p0.y
    const c = p1.y
    const wickUp = 0.02 + rng() * 0.045
    const wickDn = 0.02 + rng() * 0.045
    const h = Math.max(0.03, Math.min(o, c) - wickUp)
    const l = Math.min(0.96, Math.max(o, c) + wickDn)
    const up = c <= o
    candles.push({
      x: (p0.x + p1.x) * 0.5,
      o,
      c,
      h,
      l,
      up,
    })
  }

  return { pts, candles, pivot: pts[pivotIdx], pivotIdx, supportPivot: pts[supportIdx] }
}

/**
 * Publish-Ready Interactive 16:9 Live Thumbnail Canvas (Canva Replacement + AI Blueprint).
 * - Renders real studio Dark Grid packs (BG-A 1-4), real photorealistic BG-B bokeh photos,
 *   real SAM 2.1 transparent AI props, real SVG company wordmarks, modular 2x3 Pro Stock Charts
 *   (Line|Candlestick × Down|Up|V + 5A Target Ring / 5B Support Band), Barlow Condensed Black
 *   Option D typography (+Base/V1/V2/V3 exact parity), and all 8 approved accessories.
 * - Exports exact 1280x720 PNG via ref.current.capturePngDataUrl() for either Direct 0.1s Export
 *   OR Nano Banana 3 photorealistic polish!
 */
export const ThumbnailLiveCanvas = forwardRef(function ThumbnailLiveCanvas(
  {
    comp,
    palette,
    headshotAsset,
    secondFaceAsset = null,
    ticker = '',
    wordmarkBannerUri = '',
    studioPacks = null,
    rects,
    onRectsChange,
    previewMode = 'full',
    onResetLayout,
  },
  ref
) {
  const stageRef = useRef(null)
  const [selectedLayer, setSelectedLayer] = useState('')
  const [dragState, setDragState] = useState(null)

  const pal = palette || PALETTE_FALLBACK
  const bgMode = comp?.background?.mode === 'dark_studio' ? 'dark_grid' : (comp?.background?.mode || 'dark_grid')
  const bgDesc = comp?.background?.description || ''
  const backdropId = comp?.background?.backdrop_id || ''
  const gridId = comp?.background?.grid_id || 'grid_obsidian'
  const backdropPath = resolveBackdropImagePath(bgMode, bgDesc, backdropId, studioPacks)
  const gridPath = resolveGridImagePath(bgMode, gridId, studioPacks)

  const hsPos = comp?.headshot?.position || 'right'
  const popGlow = comp?.headshot?.pop_glow || 'back_glow_halo'
  const txt = comp?.text || {}
  const foc = comp?.focal_point || {}
  const acc = comp?.accessories || {}

  const hlColor = txt.highlight_color || 'red'
  const boxShape = txt.box_shape || 'sharp_rect'
  const textFinish = txt.text_finish || 'clean_matte'
  const hlSpec = getHighlightSpec(hlColor)
  const hlWord = (txt.highlight_word || '').trim().toUpperCase()
  const line1 = (txt.line1 || '').trim().toUpperCase() || 'HEADLINE'
  const line2 = (txt.line2 || '').trim().toUpperCase()
  const focalType = foc.type === 'text_only' ? 'brand_banner' : (foc.type || 'brand_banner')
  const isChartFocal = focalType === 'chart_cliff' || focalType === 'chart_dip'
  const chartStyle = foc.chart_style || 'line' // 'line' | 'candlestick'
  const chartTrend = foc.chart_trend || (focalType === 'chart_dip' ? 'v' : 'down') // 'down' | 'up' | 'v'
  const chartZone = foc.chart_zone || 'none' // 'none' | 'target_ring' (5A) | 'support_band' (5B)
  const chartZoneLabel = (foc.chart_zone_label || (chartZone === 'support_band' ? 'SUPPORT' : 'BUY ZONE')).toUpperCase()
  const hideBranding = Boolean(foc.hide_branding)
  const blurLabel = (foc.blur_label || 'REDACTED').trim().toUpperCase() || 'REDACTED'
  const blurColorSpec = getStatPillSpec(foc.blur_color || 'red')
  const brand = getBrandBannerColors(ticker)

  const chartData = useMemo(() => buildProChartData(chartTrend), [chartTrend])

  // Resolved focal PNG (user uploaded/AI generated prop OR pre-seeded photorealistic SAM 2.1 studio prop)
  const activeFocalImagePath = foc.source_image_path || resolveBuiltInPropPath(focalType, foc.description, studioPacks)
  const accColorKey = acc.color || (focalType === 'document_quote' ? 'red' : 'white')
  const accColorHex = ACCESSORY_COLORS[accColorKey] || '#FFFFFF'
  const statPillColorKey = acc.stat_color || (accColorKey === 'white' ? 'red' : accColorKey)
  const statPillSpec = getStatPillSpec(statPillColorKey)
  const statPillText = (acc.stat_text || '-54%').trim().toUpperCase() || '-54%'
  const stampText = (acc.stamp_text || 'LEAKED!').trim().toUpperCase() || 'LEAKED!'
  const stampStyle = acc.stamp_style || 'ink' // 'ink' (4A) | 'dark_backed' (4B)

  useEffect(() => {
    if (!dragState) return
    function onMove(e) {
      const box = stageRef.current?.getBoundingClientRect()
      if (!box || box.width <= 0 || box.height <= 0) return
      const dxPct = ((e.clientX - dragState.startX) / box.width) * 100
      const dyPct = ((e.clientY - dragState.startY) / box.height) * 100
      onRectsChange((prev) => {
        const orig = dragState.origRect
        const next = { ...orig }
        if (dragState.mode === 'move') {
          next.x = Math.max(-15, Math.min(95, +(orig.x + dxPct).toFixed(1)))
          next.y = Math.max(-15, Math.min(95, +(orig.y + dyPct).toFixed(1)))
        } else if (dragState.mode === 'resize') {
          next.w = Math.max(6, Math.min(96, +(orig.w + dxPct).toFixed(1)))
          next.h = Math.max(5, Math.min(100, +(orig.h + dyPct).toFixed(1)))
        }
        return { ...prev, [dragState.layer]: next }
      })
    }
    function onUp() {
      setDragState(null)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    return () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
    }
  }, [dragState, onRectsChange])

  function startPointer(e, layer, mode = 'move') {
    e.stopPropagation()
    e.preventDefault()
    setSelectedLayer(layer)
    const origRect = rects[layer] || DEFAULT_LAYOUT_RECTS[layer]
    setDragState({ layer, mode, startX: e.clientX, startY: e.clientY, origRect })
  }

  function nudgeLayer(layer, patch) {
    onRectsChange((prev) => ({
      ...prev,
      [layer]: { ...(prev[layer] || DEFAULT_LAYOUT_RECTS[layer]), ...patch },
    }))
  }

  // Exact 1280x720 pixel-accurate PNG exporter (Canva-grade direct export OR AI spatial blueprint)
  const capturePngDataUrl = useCallback(async () => {
    // Guarantee Barlow Condensed Black is loaded before canvas draw so PNG never falls back to system font!
    try {
      if (document?.fonts?.load) {
        await document.fonts.load('900 110px "Barlow Condensed"')
        await document.fonts.ready
      }
    } catch {
      // Proceed gracefully if fonts API unavailable
    }

    const W = 1280
    const H = 720
    const canvas = document.createElement('canvas')
    canvas.width = W
    canvas.height = H
    const ctx = canvas.getContext('2d')
    if (!ctx) return ''

    // 1. Background (BG-A Real Studio Dark Grid Pack | BG-B Real Photorealistic Bokeh | BG-D Studio Spotlight)
    if (bgMode === 'topic_scene' && backdropPath) {
      const bgIm = await loadImg(fileUrl(backdropPath))
      if (bgIm) {
        ctx.drawImage(bgIm, 0, 0, W, H)
        const tint = ctx.createRadialGradient(W * 0.72, H * 0.45, 40, W * 0.72, H * 0.45, W * 0.55)
        tint.addColorStop(0, `${pal.accent || '#38BDF8'}22`)
        tint.addColorStop(1, 'rgba(0,0,0,0)')
        ctx.fillStyle = tint
        ctx.fillRect(0, 0, W, H)
        const vig = ctx.createLinearGradient(0, 0, W * 0.62, 0)
        vig.addColorStop(0, 'rgba(2,4,10,0.58)')
        vig.addColorStop(1, 'rgba(2,4,10,0.0)')
        ctx.fillStyle = vig
        ctx.fillRect(0, 0, W, H)
      } else {
        ctx.fillStyle = pal.bg_deep || '#03061C'
        ctx.fillRect(0, 0, W, H)
      }
    } else if (bgMode === 'dark_grid' && gridPath) {
      const gIm = await loadImg(fileUrl(gridPath))
      if (gIm) {
        ctx.drawImage(gIm, 0, 0, W, H)
        const tint = ctx.createRadialGradient(W * 0.68, H * 0.48, 40, W * 0.68, H * 0.48, W * 0.58)
        tint.addColorStop(0, `${pal.accent || '#38BDF8'}1E`)
        tint.addColorStop(1, 'rgba(0,0,0,0)')
        ctx.fillStyle = tint
        ctx.fillRect(0, 0, W, H)
      } else {
        ctx.fillStyle = pal.bg_deep || '#03061C'
        ctx.fillRect(0, 0, W, H)
      }
    } else {
      const bgGrad = ctx.createRadialGradient(W * 0.48, H * 0.48, 30, W * 0.5, H * 0.5, W * 0.72)
      if (bgMode === 'studio_mood') {
        bgGrad.addColorStop(0, pal.bg_center || '#102040')
        bgGrad.addColorStop(0.58, '#050811')
        bgGrad.addColorStop(1, '#020409')
      } else {
        bgGrad.addColorStop(0, pal.bg_center || '#0D1E4D')
        bgGrad.addColorStop(0.65, pal.bg_deep || '#03061C')
        bgGrad.addColorStop(1, '#02040B')
      }
      ctx.fillStyle = bgGrad
      ctx.fillRect(0, 0, W, H)
      if (bgMode === 'dark_grid') {
        ctx.strokeStyle = 'rgba(255,255,255,0.065)'
        ctx.lineWidth = 1
        for (let gx = 0; gx < W; gx += 64) {
          ctx.beginPath(); ctx.moveTo(gx, 0); ctx.lineTo(gx, H); ctx.stroke()
        }
        for (let gy = 0; gy < H; gy += 64) {
          ctx.beginPath(); ctx.moveTo(0, gy); ctx.lineTo(W, gy); ctx.stroke()
        }
      }
    }

    // 2. Headshot + Multi-Layer HS-C Atmospheric Back-Glow Halo
    if (hsPos !== 'none' && headshotAsset?.image_path) {
      const hr = rects.headshot || DEFAULT_LAYOUT_RECTS.headshot
      const hx = (hr.x / 100) * W
      const hy = (hr.y / 100) * H
      const hw = (hr.w / 100) * W
      const hh = (hr.h / 100) * H

      if (popGlow !== 'none') {
        const cx = hx + hw * 0.5
        const cy = hy + hh * 0.45
        const haloR = Math.max(hw, hh) * 0.68
        const hg = ctx.createRadialGradient(cx, cy, haloR * 0.08, cx, cy, haloR)
        if (popGlow === 'neutral_backlight') {
          hg.addColorStop(0, 'rgba(225,240,255,0.48)')
          hg.addColorStop(0.5, 'rgba(200,220,255,0.15)')
          hg.addColorStop(1, 'rgba(0,0,0,0)')
        } else {
          hg.addColorStop(0, `${pal.accent || '#E3AD5B'}88`)
          hg.addColorStop(0.45, `${pal.accent || '#E3AD5B'}30`)
          hg.addColorStop(1, 'rgba(0,0,0,0)')
        }
        ctx.fillStyle = hg
        ctx.fillRect(0, 0, W, H)
      }

      const im = await loadImg(fileUrl(headshotAsset.image_path))
      if (im) {
        const scale = Math.min(hw / im.width, hh / im.height)
        const dw = im.width * scale
        const dh = im.height * scale
        const dx = hx + (hw - dw) * 0.5
        const dy = hy + (hh - dh)
        ctx.save()
        ctx.filter = 'contrast(1.06) saturate(1.04)'
        ctx.shadowColor = 'rgba(0,0,0,0.78)'
        ctx.shadowBlur = 28
        ctx.shadowOffsetY = 8
        if (hr.flipX) {
          ctx.translate(dx + dw, dy)
          ctx.scale(-1, 1)
          ctx.drawImage(im, 0, 0, dw, dh)
        } else {
          ctx.drawImage(im, dx, dy, dw, dh)
        }
        ctx.restore()
      }
    }

    // 2b. Optional 2nd Face / CEO Reaction Cutout (Multi-Face 2027 Lift)
    if (secondFaceAsset?.image_path) {
      const sr = rects.second_face || DEFAULT_LAYOUT_RECTS.second_face
      const sx = (sr.x / 100) * W
      const sy = (sr.y / 100) * H
      const sw = (sr.w / 100) * W
      const sh = (sr.h / 100) * H
      const sim = await loadImg(fileUrl(secondFaceAsset.image_path))
      if (sim) {
        const scale = Math.min(sw / sim.width, sh / sim.height)
        const dw = sim.width * scale
        const dh = sim.height * scale
        const dx = sx + (sw - dw) * 0.5
        const dy = sy + (sh - dh)
        ctx.save()
        ctx.filter = 'contrast(1.06) saturate(1.03)'
        ctx.shadowColor = 'rgba(0,0,0,0.78)'
        ctx.shadowBlur = 26
        ctx.shadowOffsetY = 8
        if (sr.flipX) {
          ctx.translate(dx + dw, dy)
          ctx.scale(-1, 1)
          ctx.drawImage(sim, 0, 0, dw, dh)
        } else {
          ctx.drawImage(sim, dx, dy, dw, dh)
        }
        ctx.restore()
      }
    }

    // 3. Main Focal Point (Real Transparent SAM 2.1 Prop / SVG Wordmark / Modular 2x3 Pro Chart)
    const fr = rects.focal || DEFAULT_LAYOUT_RECTS.focal
    const fx = (fr.x / 100) * W
    const fy = (fr.y / 100) * H
    const fw = (fr.w / 100) * W
    const fh = (fr.h / 100) * H

    if (activeFocalImagePath && (foc.source_image_path || focalType === 'mystery_object' || focalType === 'document_quote')) {
      const fim = await loadImg(fileUrl(activeFocalImagePath))
      if (fim) {
        const scale = Math.min(fw / fim.width, fh / fim.height)
        const dw = fim.width * scale
        const dh = fim.height * scale
        ctx.save()
        ctx.shadowColor = focalType === 'mystery_object' ? `${pal.accent || '#22C55E'}66` : 'rgba(0,0,0,0.82)'
        ctx.shadowBlur = 32
        ctx.shadowOffsetY = 10
        ctx.drawImage(fim, fx + (fw - dw) / 2, fy + (fh - dh) / 2, dw, dh)
        ctx.restore()
      }
    } else if (focalType === 'brand_banner' && !hideBranding) {
      let drewSvg = false
      if (wordmarkBannerUri) {
        const wim = await loadImg(wordmarkBannerUri)
        if (wim) {
          const scale = Math.min((fw * 0.96) / wim.width, (fh * 0.62) / wim.height)
          const dw = wim.width * scale
          const dh = wim.height * scale
          ctx.save()
          ctx.shadowColor = 'rgba(0,0,0,0.65)'
          ctx.shadowBlur = 20
          ctx.drawImage(wim, fx, fy + (fh - dh) * 0.42, dw, dh)
          ctx.restore()
          drewSvg = true
        }
      }
      if (!drewSvg) {
        const pillH = Math.min(fh * 0.54, 118)
        const pillY = fy + (fh - pillH) * 0.42
        ctx.save()
        ctx.shadowColor = 'rgba(0,0,0,0.65)'
        ctx.shadowBlur = 20
        ctx.fillStyle = brand.bg
        ctx.beginPath()
        ctx.roundRect(fx, pillY, fw * 0.94, pillH, pillH / 2)
        ctx.fill()
        ctx.shadowBlur = 0
        ctx.fillStyle = brand.fg
        ctx.font = `900 ${Math.round(pillH * 0.64)}px ${OPTION_D_FONT}`
        ctx.textAlign = 'center'
        ctx.textBaseline = 'middle'
        ctx.fillText(brand.name, fx + (fw * 0.94) / 2, pillY + pillH / 2 + 2)
        ctx.restore()
      }
    } else if (isChartFocal) {
      const { pts, candles, pivot, pivotIdx, supportPivot } = chartData
      const activePivot = chartZone === 'support_band' ? supportPivot : pivot
      const padL = fw * 0.02
      const padR = fw * 0.03
      const padT = fh * 0.06
      const padB = fh * 0.06
      const cw = fw - padL - padR
      const ch = fh - padT - padB
      const toX = (xn) => fx + padL + xn * cw
      const toY = (yn) => fy + padT + yn * ch
      const isBullish = chartTrend === 'up' || chartTrend === 'steep_up'

      // Optional 5B Shaded Support Band behind chart
      if (chartZone === 'support_band') {
        const py = toY(activePivot.y)
        const bandH = Math.max(34, Math.min(64, fh * 0.16))
        const bandTop = Math.min(fy + fh - bandH - 4, Math.max(fy + 4, py - bandH * 0.25))
        ctx.save()
        ctx.fillStyle = 'rgba(34,197,94,0.18)'
        ctx.fillRect(fx + padL, bandTop, cw, bandH)
        ctx.strokeStyle = 'rgba(34,197,94,0.75)'
        ctx.lineWidth = 2.5
        ctx.beginPath()
        ctx.moveTo(fx + padL, bandTop)
        ctx.lineTo(fx + padL + cw, bandTop)
        ctx.stroke()
        ctx.restore()
      }

      if (chartStyle === 'candlestick') {
        const barW = Math.max(4, Math.min(12, (cw / candles.length) * 0.58))
        candles.forEach((c) => {
          const cx = toX(c.x)
          const col = c.up ? '#22C55E' : '#FF3B30'
          ctx.save()
          ctx.strokeStyle = col
          ctx.fillStyle = col
          ctx.lineWidth = 2.2
          ctx.shadowColor = col
          ctx.shadowBlur = 10
          ctx.beginPath()
          ctx.moveTo(cx, toY(c.h))
          ctx.lineTo(cx, toY(c.l))
          ctx.stroke()
          const yTop = Math.min(toY(c.o), toY(c.c))
          const bodyH = Math.max(4, Math.abs(toY(c.c) - toY(c.o)))
          ctx.fillRect(cx - barW / 2, yTop, barW, bodyH)
          ctx.restore()
        })
      } else {
        const drawSegment = (segPts, strokeCol, areaRGBA) => {
          if (segPts.length < 2) return
          ctx.save()
          const ag = ctx.createLinearGradient(fx, fy + padT, fx, fy + fh)
          ag.addColorStop(0, areaRGBA)
          ag.addColorStop(1, 'rgba(0,0,0,0)')
          ctx.fillStyle = ag
          ctx.beginPath()
          ctx.moveTo(toX(segPts[0].x), fy + fh - padB * 0.25)
          segPts.forEach((p) => ctx.lineTo(toX(p.x), toY(p.y)))
          ctx.lineTo(toX(segPts[segPts.length - 1].x), fy + fh - padB * 0.25)
          ctx.closePath()
          ctx.fill()
          ctx.restore()

          ctx.save()
          ctx.strokeStyle = strokeCol
          ctx.lineWidth = 6
          ctx.lineCap = 'round'
          ctx.lineJoin = 'round'
          ctx.shadowColor = strokeCol
          ctx.shadowBlur = 20
          ctx.beginPath()
          segPts.forEach((p, idx) => {
            if (idx === 0) ctx.moveTo(toX(p.x), toY(p.y))
            else ctx.lineTo(toX(p.x), toY(p.y))
          })
          ctx.stroke()
          ctx.restore()
        }

        if (chartTrend === 'v') {
          drawSegment(pts.slice(0, pivotIdx + 1), '#FF3B30', 'rgba(255,59,48,0.28)')
          drawSegment(pts.slice(pivotIdx), '#22C55E', 'rgba(34,197,94,0.32)')
        } else if (isBullish) {
          drawSegment(pts, '#22C55E', 'rgba(34,197,94,0.32)')
        } else {
          drawSegment(pts, '#FF3B30', 'rgba(255,59,48,0.32)')
        }

        const last = pts[pts.length - 1]
        ctx.save()
        ctx.fillStyle = '#FFFFFF'
        ctx.shadowColor = '#FFFFFF'
        ctx.shadowBlur = 14
        ctx.beginPath()
        ctx.arc(toX(last.x), toY(last.y), 5.5, 0, Math.PI * 2)
        ctx.fill()
        ctx.restore()
      }

      // Optional 5A Target Ring OR 5B Support Label Pill snapped cleanly onto pivot
      if (chartZone === 'target_ring' || chartZone === 'support_band') {
        const px = toX(activePivot.x)
        const py = toY(activePivot.y)
        const pillColor = chartZone === 'support_band' ? '#22C55E' : '#FACC15'

        ctx.save()
        if (chartZone === 'target_ring') {
          ctx.strokeStyle = '#FACC15'
          ctx.lineWidth = 3.5
          ctx.setLineDash([12, 9])
          ctx.shadowColor = 'rgba(250,204,21,0.75)'
          ctx.shadowBlur = 12
          ctx.beginPath()
          ctx.moveTo(fx + padL, py)
          ctx.lineTo(fx + padL + cw - 114, py)
          ctx.stroke()
          ctx.setLineDash([])
          ctx.beginPath()
          ctx.arc(px, py, 16, 0, Math.PI * 2)
          ctx.lineWidth = 4
          ctx.strokeStyle = '#FACC15'
          ctx.stroke()
          ctx.fillStyle = '#FFFFFF'
          ctx.beginPath()
          ctx.arc(px, py, 7, 0, Math.PI * 2)
          ctx.fill()
        } else {
          ctx.fillStyle = '#FFFFFF'
          ctx.strokeStyle = '#22C55E'
          ctx.lineWidth = 4
          ctx.shadowColor = 'rgba(34,197,94,0.8)'
          ctx.shadowBlur = 14
          ctx.beginPath()
          ctx.arc(px, py, 8, 0, Math.PI * 2)
          ctx.fill()
          ctx.stroke()
        }

        ctx.font = `900 28px ${OPTION_D_FONT}`
        const tm = ctx.measureText(chartZoneLabel)
        const pillW = Math.max(106, tm.width + 26)
        const pillH = 38
        const pillX = fx + padL + cw - pillW
        const pillY = Math.min(fy + fh - pillH - 6, Math.max(fy + 6, py - pillH / 2))
        ctx.shadowColor = 'rgba(0,0,0,0.7)'
        ctx.shadowBlur = 14
        ctx.fillStyle = pillColor
        ctx.beginPath()
        ctx.roundRect(pillX, pillY, pillW, pillH, 8)
        ctx.fill()
        ctx.shadowBlur = 0
        ctx.fillStyle = '#070A0F'
        ctx.textAlign = 'center'
        ctx.textBaseline = 'middle'
        ctx.fillText(chartZoneLabel, pillX + pillW / 2, pillY + pillH / 2 + 1)
        ctx.restore()
      }

      if (!hideBranding && ticker) {
        ctx.save()
        ctx.fillStyle = brand.bg
        ctx.beginPath()
        ctx.roundRect(fx + 8, fy + 6, 128, 42, 21)
        ctx.fill()
        ctx.fillStyle = brand.fg
        ctx.font = `900 25px ${OPTION_D_FONT}`
        ctx.textAlign = 'center'
        ctx.textBaseline = 'middle'
        ctx.fillText(ticker.toUpperCase(), fx + 72, fy + 28)
        ctx.restore()
      }
    } else if (focalType === 'blurred_ticker') {
      // Curiosity Blur / Redacted Ticker & Buy-Order Card (2027 Blur Lift for Tier-3/Tier-5 Wrappers)
      const cx0 = fx + fw * 0.03
      const cy0 = fy + fh * 0.08
      const cw0 = fw * 0.94
      const ch0 = fh * 0.84
      ctx.save()
      ctx.shadowColor = 'rgba(0,0,0,0.78)'
      ctx.shadowBlur = 28
      ctx.fillStyle = 'rgba(8,14,28,0.92)'
      ctx.strokeStyle = 'rgba(255,255,255,0.18)'
      ctx.lineWidth = 2.5
      ctx.beginPath()
      ctx.roundRect(cx0, cy0, cw0, ch0, 18)
      ctx.fill()
      ctx.stroke()
      ctx.restore()

      // Blurred brokerage/ticker content inside card
      ctx.save()
      ctx.beginPath()
      ctx.roundRect(cx0 + 6, cy0 + 6, cw0 - 12, ch0 - 12, 14)
      ctx.clip()
      ctx.filter = 'blur(9px)'
      ctx.fillStyle = '#22C55E'
      ctx.beginPath()
      ctx.roundRect(cx0 + 24, cy0 + 22, cw0 * 0.36, 44, 22)
      ctx.fill()
      ctx.fillStyle = '#070A0F'
      ctx.font = `900 28px ${OPTION_D_FONT}`
      ctx.fillText(ticker ? `$${ticker.toUpperCase()}` : '$XXXX', cx0 + 44, cy0 + 53)
      ctx.fillStyle = '#E2E8F0'
      ctx.font = `800 34px ${OPTION_D_FONT}`
      ctx.fillText('BUY ORDER · +42.8% TARGET', cx0 + 24, cy0 + ch0 * 0.56)
      ctx.fillStyle = '#22C55E'
      ctx.font = `900 42px ${OPTION_D_FONT}`
      ctx.fillText('$142.50  ▲  STRONG BUY', cx0 + 24, cy0 + ch0 * 0.82)
      ctx.restore()

      // Razor-sharp unblurred centered REDACTED / ? pill stamp
      ctx.save()
      ctx.translate(cx0 + cw0 * 0.5, cy0 + ch0 * 0.52)
      ctx.rotate(-0.07)
      ctx.font = `900 ${Math.round(Math.min(54, ch0 * 0.28))}px ${OPTION_D_FONT}`
      const bm = ctx.measureText(blurLabel)
      const bw = Math.min(cw0 * 0.86, Math.max(150, bm.width + 52))
      const bh = Math.min(ch0 * 0.42, 76)
      ctx.shadowColor = 'rgba(0,0,0,0.85)'
      ctx.shadowBlur = 22
      ctx.fillStyle = blurColorSpec.bg
      ctx.beginPath()
      ctx.roundRect(-bw / 2, -bh / 2, bw, bh, 10)
      ctx.fill()
      ctx.shadowBlur = 0
      ctx.fillStyle = blurColorSpec.fg
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText(blurLabel, 0, 2)
      ctx.restore()
    } else if (focalType === 'topic_visual') {
      const st = parseStatHighlight(foc.description, ticker)
      ctx.save()
      ctx.shadowColor = 'rgba(0,0,0,0.72)'
      ctx.shadowBlur = 24
      ctx.fillStyle = 'rgba(10,16,32,0.88)'
      ctx.strokeStyle = `${pal.accent || '#E3AD5B'}99`
      ctx.lineWidth = 3
      ctx.beginPath()
      ctx.roundRect(fx, fy + fh * 0.12, fw * 0.88, fh * 0.72, 18)
      ctx.fill()
      ctx.stroke()
      ctx.shadowBlur = 0
      ctx.fillStyle = pal.accent || '#E3AD5B'
      ctx.font = `900 ${Math.round(fh * 0.42)}px ${OPTION_D_FONT}`
      ctx.textAlign = 'left'
      ctx.textBaseline = 'middle'
      ctx.fillText(st.stat, fx + 28, fy + fh * 0.44)
      ctx.fillStyle = '#E2E8F0'
      ctx.font = '700 22px Arial, sans-serif'
      ctx.fillText(st.sub, fx + 28, fy + fh * 0.70)
      ctx.restore()
    }

    // 4. Option D Locked Typography — Barlow Condensed Black (Exact Base / V1 / V2 / V3 Parity)
    const tr = rects.text || DEFAULT_LAYOUT_RECTS.text
    const tx = (tr.x / 100) * W
    const ty = (tr.y / 100) * H
    const tw = (tr.w / 100) * W
    const th = (tr.h / 100) * H
    const rows = [line1, line2].filter(Boolean)

    if (rows.length) {
      const maxLen = Math.max(...rows.map((r) => r.length), 5)
      const baseFontSize = Math.max(58, Math.min(Math.floor(th / (rows.length * 1.05)), Math.floor(tw / (maxLen * 0.49))))

      if (boxShape === 'tannor_skew_dual') {
        // V3: Angled Skewed Dual-Box (Nested compact white parallelogram overlapping bold skewed color banner)
        const heroStr = rows.length > 1 ? rows[1] : rows[0]
        const setupStr = rows.length > 1 ? rows[0] : ''
        const heroFontSize = Math.min(Math.floor(th * 0.68), Math.floor(tw / Math.max(4, heroStr.length * 0.46)))
        const setupScale = setupStr.length <= 4 ? 0.56 : 0.68
        const setupFontSize = Math.round(heroFontSize * setupScale)
        const bannerBg = hlSpec.bg === 'transparent' ? '#FACC15' : hlSpec.bg
        const bannerFg = hlSpec.bg === 'transparent' ? '#070A0F' : hlSpec.fg

        ctx.save()
        ctx.translate(tx + 12, ty + (setupStr ? setupFontSize * 0.78 : 8))
        ctx.rotate(-0.068) // ~ -3.9 deg
        // Draw bottom hero skewed trapezoid banner first
        ctx.save()
        ctx.transform(1, 0, -0.17, 1, 0, 0) // skewX(-9.6deg)
        ctx.font = `900 ${heroFontSize}px ${OPTION_D_FONT}`
        ctx.textBaseline = 'top'
        ctx.textAlign = 'left'
        const hm = ctx.measureText(heroStr)
        const hPadX = Math.round(heroFontSize * 0.18)
        const hPadY = Math.round(heroFontSize * 0.04)
        ctx.shadowColor = 'rgba(0,0,0,0.78)'
        ctx.shadowBlur = 24
        ctx.shadowOffsetY = 8
        ctx.fillStyle = bannerBg
        ctx.fillRect(0, 0, hm.width + hPadX * 2, heroFontSize * 0.96 + hPadY * 2)
        ctx.shadowBlur = 0
        ctx.shadowOffsetY = 0
        ctx.fillStyle = bannerFg
        ctx.fillText(heroStr, hPadX, hPadY)
        ctx.restore()

        // Draw compact overlapping white top setup parallelogram tucked over top-left edge
        if (setupStr) {
          ctx.save()
          ctx.translate(-Math.round(setupFontSize * 0.08), -Math.round(setupFontSize * 0.84))
          ctx.transform(1, 0, -0.17, 1, 0, 0)
          ctx.font = `900 ${setupFontSize}px ${OPTION_D_FONT}`
          ctx.textBaseline = 'top'
          ctx.textAlign = 'left'
          const sm = ctx.measureText(setupStr)
          const sPadX = Math.round(setupFontSize * 0.2)
          const sPadY = Math.round(setupFontSize * 0.04)
          ctx.shadowColor = 'rgba(0,0,0,0.62)'
          ctx.shadowBlur = 16
          ctx.shadowOffsetY = 5
          ctx.fillStyle = '#FFFFFF'
          ctx.fillRect(0, 0, sm.width + sPadX * 2, setupFontSize * 0.94 + sPadY * 2)
          ctx.shadowBlur = 0
          ctx.shadowOffsetY = 0
          ctx.fillStyle = '#070A0F'
          ctx.fillText(setupStr, sPadX, sPadY)
          ctx.restore()
        }
        ctx.restore()
      } else {
        // Base (Sharp Upright Box), V1 (Soft Gradient + Glow Halo), & V2 (3D Brushed Metallic Shimmer + Glow)
        const lineGap = Math.round(baseFontSize * 1.04)
        ctx.save()
        ctx.font = `900 ${baseFontSize}px ${OPTION_D_FONT}`
        ctx.textBaseline = 'top'
        ctx.textAlign = 'left'

        rows.forEach((rowStr, rIdx) => {
          const words = rowStr.split(/\s+/).filter(Boolean)
          let curX = tx
          const curY = ty + rIdx * lineGap
          words.forEach((word, wIdx) => {
            const isHl = hlColor !== 'none' && ((hlWord && word === hlWord) || (!hlWord && rIdx === rows.length - 1 && wIdx === words.length - 1))
            const m = ctx.measureText(word)
            const padX = Math.round(baseFontSize * 0.14)
            const padY = Math.round(baseFontSize * 0.03)
            const boxH = Math.round(baseFontSize * 0.94 + padY * 2)

            if (isHl && boxShape !== 'none') {
              ctx.save()
              if (boxShape === 'soft_gradient') {
                // V1: Smooth vertical crimson/green/yellow gradient + vivid outer halo glow bloom
                const g = ctx.createLinearGradient(0, curY - padY, 0, curY - padY + boxH)
                g.addColorStop(0, hlSpec.bgTop)
                g.addColorStop(0.5, hlSpec.bg)
                g.addColorStop(1, hlSpec.bgBot)
                // Pass 1: wide atmospheric outer glow
                ctx.shadowColor = hlSpec.glow
                ctx.shadowBlur = 38
                ctx.fillStyle = g
                ctx.beginPath()
                ctx.roundRect(curX - padX, curY - padY, m.width + padX * 2, boxH, Math.round(baseFontSize * 0.14))
                ctx.fill()
                // Pass 2: tight bright inner edge glow
                ctx.shadowColor = hlSpec.glowInner
                ctx.shadowBlur = 14
                ctx.fill()
              } else {
                // Base: Crisp 90° solid box
                ctx.shadowColor = 'rgba(0,0,0,0.78)'
                ctx.shadowBlur = 18
                ctx.shadowOffsetY = 6
                ctx.fillStyle = hlSpec.bg
                ctx.fillRect(curX - padX, curY - padY, m.width + padX * 2, boxH)
              }
              ctx.restore()
              ctx.fillStyle = hlSpec.fg
              ctx.fillText(word, curX, curY)
            } else if (textFinish === 'metallic_glow') {
              // V2: 3D Brushed Chrome (white words) OR 3D Brushed Gold/Accent Metallic + Luminous Glow (accented word)
              const stops = isHl ? hlSpec.metalStops : ['#FFFFFF', '#EFF4FA', '#98A4B6', '#E2E8F0', '#7B879A']
              const mg = ctx.createLinearGradient(0, curY, 0, curY + baseFontSize * 0.92)
              mg.addColorStop(0, stops[0])
              mg.addColorStop(0.28, stops[1])
              mg.addColorStop(0.54, stops[2])
              mg.addColorStop(0.76, stops[3])
              mg.addColorStop(1, stops[4])

              // Pass 1: 3D dark extrusion base + drop shadow
              ctx.save()
              ctx.fillStyle = isHl ? hlSpec.extrude : 'rgba(8,12,20,0.92)'
              ctx.shadowColor = 'rgba(0,0,0,0.92)'
              ctx.shadowBlur = 16
              ctx.shadowOffsetY = 7
              ctx.fillText(word, curX, curY + 5)
              ctx.restore()

              // Pass 2: Outer ambient luminous glow bloom
              ctx.save()
              ctx.shadowColor = isHl ? hlSpec.glow : 'rgba(220,235,255,0.45)'
              ctx.shadowBlur = isHl ? 30 : 16
              ctx.fillStyle = mg
              ctx.fillText(word, curX, curY)
              // Pass 3: Subtle bright specular rim stroke
              ctx.shadowBlur = 0
              ctx.lineWidth = 1.4
              ctx.strokeStyle = isHl ? 'rgba(255,252,220,0.55)' : 'rgba(255,255,255,0.55)'
              ctx.strokeText(word, curX, curY)
              ctx.restore()
            } else {
              // Clean Matte crisp white / two-tone no-box text
              ctx.save()
              ctx.shadowColor = 'rgba(0,0,0,0.92)'
              ctx.shadowBlur = 14
              ctx.shadowOffsetY = 6
              ctx.fillStyle = isHl && boxShape === 'none' ? hlSpec.bg : '#FFFFFF'
              ctx.fillText(word, curX, curY)
              ctx.restore()
            }
            curX += m.width + Math.round(baseFontSize * 0.21)
          })
        })
        ctx.restore()
      }
    }

    // 5. ALL 8 APPROVED ACCESSORIES (Exact Canvas Parity)
    // 5.1 ACC-C Imperfect Double-Loop Hand-Drawn Marker Circle
    if (acc.circle) {
      const cr = rects.circle || DEFAULT_LAYOUT_RECTS.circle
      const cx = ((cr.x + cr.w / 2) / 100) * W
      const cy = ((cr.y + cr.h / 2) / 100) * H
      const rx = (cr.w / 200) * W * 0.92
      const ry = (cr.h / 200) * H * 0.88
      ctx.save()
      ctx.translate(cx, cy)
      ctx.rotate(((cr.rot || -6) * Math.PI) / 180)
      ctx.strokeStyle = accColorHex
      ctx.lineCap = 'round'
      ctx.lineJoin = 'round'
      ctx.shadowColor = 'rgba(0,0,0,0.72)'
      ctx.shadowBlur = 10
      // Primary organic loop
      ctx.lineWidth = 8.5
      ctx.beginPath()
      ctx.ellipse(0, 0, rx, ry, -0.04, 0.18, Math.PI * 2.12)
      ctx.stroke()
      // Secondary slightly offset hand-drawn double-loop pass
      ctx.lineWidth = 5.5
      ctx.globalAlpha = 0.88
      ctx.beginPath()
      ctx.ellipse(rx * 0.04, -ry * 0.03, rx * 0.95, ry * 1.04, 0.06, -0.35, Math.PI * 1.52)
      ctx.stroke()
      ctx.restore()
    }

    // 5.2 ACC-A/C Organic Tapered Felt-Marker Curved Arrow
    if (acc.arrow) {
      const ar = rects.arrow || DEFAULT_LAYOUT_RECTS.arrow
      const ax = (ar.x / 100) * W
      const ay = (ar.y / 100) * H
      const aw = (ar.w / 100) * W
      const ah = (ar.h / 100) * H
      ctx.save()
      ctx.translate(ax + aw / 2, ay + ah / 2)
      ctx.rotate(((ar.rot || 0) * Math.PI) / 180)
      if (ar.flipX) ctx.scale(-1, 1)
      ctx.strokeStyle = accColorHex
      ctx.lineCap = 'round'
      ctx.lineJoin = 'round'
      ctx.shadowColor = 'rgba(0,0,0,0.75)'
      ctx.shadowBlur = 10
      // Main curved shaft
      ctx.lineWidth = 9.5
      ctx.beginPath()
      ctx.moveTo(-aw * 0.36, ah * 0.42)
      ctx.quadraticCurveTo(aw * 0.08, ah * 0.14, aw * 0.28, -ah * 0.38)
      ctx.stroke()
      // Crisp open chevron head
      ctx.lineWidth = 8.5
      ctx.beginPath()
      ctx.moveTo(aw * 0.02, -ah * 0.24)
      ctx.lineTo(aw * 0.29, -ah * 0.40)
      ctx.lineTo(aw * 0.35, -ah * 0.10)
      ctx.stroke()
      ctx.restore()
    }

    // 5.3 #1 Hand-Drawn Double Underline
    if (acc.underline) {
      const ur = rects.underline || DEFAULT_LAYOUT_RECTS.underline
      const ux = (ur.x / 100) * W
      const uy = (ur.y / 100) * H
      const uw = (ur.w / 100) * W
      const uh = (ur.h / 100) * H
      ctx.save()
      ctx.translate(ux + uw / 2, uy + uh / 2)
      ctx.rotate(((ur.rot ?? -1.5) * Math.PI) / 180)
      ctx.strokeStyle = accColorHex
      ctx.lineCap = 'round'
      ctx.shadowColor = 'rgba(0,0,0,0.72)'
      ctx.shadowBlur = 8
      ctx.lineWidth = 8
      ctx.beginPath()
      ctx.moveTo(-uw * 0.48, -uh * 0.12)
      ctx.quadraticCurveTo(0, -uh * 0.36, uw * 0.48, -uh * 0.10)
      ctx.stroke()
      ctx.lineWidth = 5.5
      ctx.beginPath()
      ctx.moveTo(-uw * 0.38, uh * 0.22)
      ctx.quadraticCurveTo(uw * 0.04, 0, uw * 0.44, uh * 0.20)
      ctx.stroke()
      ctx.restore()
    }

    // 5.4 #2 Translucent Highlighter Marker Swipe
    if (acc.highlighter) {
      const hr = rects.highlighter || DEFAULT_LAYOUT_RECTS.highlighter
      const hx = (hr.x / 100) * W
      const hy = (hr.y / 100) * H
      const hw = (hr.w / 100) * W
      const hh = (hr.h / 100) * H
      const hlSwipeCol = accColorKey === 'green' ? 'rgba(34,197,94,0.42)'
        : accColorKey === 'red' ? 'rgba(246,34,34,0.42)'
        : 'rgba(250,204,21,0.48)'
      ctx.save()
      ctx.translate(hx + hw / 2, hy + hh / 2)
      ctx.rotate(((hr.rot ?? -2) * Math.PI) / 180)
      ctx.fillStyle = hlSwipeCol
      ctx.beginPath()
      ctx.roundRect(-hw * 0.48, -hh * 0.36, hw * 0.96, hh * 0.72, hh * 0.26)
      ctx.fill()
      ctx.restore()
    }

    // 5.5 #3 Tilted Rounded Stat Pill (3B -4deg tilt + 3A 10px radius + ~85% tight text fill)
    if (acc.stat_pill) {
      const sr = rects.stat_pill || DEFAULT_LAYOUT_RECTS.stat_pill
      const sx = (sr.x / 100) * W
      const sy = (sr.y / 100) * H
      const sw = (sr.w / 100) * W
      const sh = (sr.h / 100) * H
      ctx.save()
      ctx.translate(sx + sw / 2, sy + sh / 2)
      ctx.rotate(((sr.rot ?? -4) * Math.PI) / 180)
      ctx.shadowColor = 'rgba(0,0,0,0.75)'
      ctx.shadowBlur = 18
      ctx.shadowOffsetY = 6
      ctx.fillStyle = statPillSpec.bg
      ctx.beginPath()
      ctx.roundRect(-sw / 2, -sh / 2, sw, sh, 10)
      ctx.fill()
      ctx.shadowBlur = 0
      ctx.shadowOffsetY = 0
      const fs = Math.min(Math.round(sh * 0.84), Math.round((sw * 0.90) / Math.max(2.6, statPillText.length * 0.46)))
      ctx.font = `900 ${fs}px ${OPTION_D_FONT}`
      ctx.fillStyle = statPillSpec.fg
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText(statPillText, 0, 2)
      ctx.restore()
    }

    // 5.6 #4 Editorial Verdict Stamp (4A Double-Border Translucent Ink default | 4B Dark-Backed)
    if (acc.verdict_stamp) {
      const vr = rects.verdict_stamp || DEFAULT_LAYOUT_RECTS.verdict_stamp
      const vx = (vr.x / 100) * W
      const vy = (vr.y / 100) * H
      const vw = (vr.w / 100) * W
      const vh = (vr.h / 100) * H
      const stampCol = accColorKey === 'green' ? '#22C55E' : accColorKey === 'yellow' ? '#FACC15' : '#F62222'
      ctx.save()
      ctx.translate(vx + vw / 2, vy + vh / 2)
      ctx.rotate(((vr.rot ?? -6) * Math.PI) / 180)
      ctx.shadowColor = 'rgba(0,0,0,0.72)'
      ctx.shadowBlur = 16
      ctx.fillStyle = stampStyle === 'dark_backed' ? '#0B0F19' : `${stampCol}1E`
      ctx.strokeStyle = stampCol
      ctx.lineWidth = 5
      ctx.beginPath()
      ctx.roundRect(-vw / 2, -vh / 2, vw, vh, 10)
      ctx.fill()
      ctx.stroke()
      if (stampStyle === 'ink') {
        ctx.shadowBlur = 0
        ctx.lineWidth = 2
        ctx.beginPath()
        ctx.roundRect(-vw / 2 + 7, -vh / 2 + 7, vw - 14, vh - 14, 5)
        ctx.stroke()
      }
      ctx.shadowBlur = 0
      const fs = Math.min(Math.round(vh * 0.72), Math.round((vw * 0.84) / Math.max(3, stampText.length * 0.48)))
      ctx.font = `900 ${fs}px ${OPTION_D_FONT}`
      ctx.fillStyle = stampCol
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText(stampText, 0, 2)
      ctx.restore()
    }

    // 5.7 #6A Organic Felt-Marker Red X
    if (acc.red_x) {
      const xr = rects.red_x || DEFAULT_LAYOUT_RECTS.red_x
      const xx = (xr.x / 100) * W
      const xy = (xr.y / 100) * H
      const xw = (xr.w / 100) * W
      const xh = (xr.h / 100) * H
      const xCol = accColorKey === 'white' ? '#F62222' : accColorHex
      ctx.save()
      ctx.translate(xx + xw / 2, xy + xh / 2)
      ctx.rotate(((xr.rot || 0) * Math.PI) / 180)
      ctx.strokeStyle = xCol
      ctx.lineWidth = 13
      ctx.lineCap = 'round'
      ctx.shadowColor = 'rgba(0,0,0,0.78)'
      ctx.shadowBlur = 14
      ctx.beginPath()
      ctx.moveTo(-xw * 0.36, -xh * 0.38)
      ctx.quadraticCurveTo(0, -xh * 0.02, xw * 0.38, xh * 0.38)
      ctx.stroke()
      ctx.beginPath()
      ctx.moveTo(xw * 0.36, -xh * 0.36)
      ctx.quadraticCurveTo(xw * 0.02, 0, -xw * 0.38, xh * 0.39)
      ctx.stroke()
      ctx.restore()
    }

    // 5.8 #6C Skewed High-Contrast VS Emblem
    if (acc.vs_badge) {
      const br = rects.vs_badge || DEFAULT_LAYOUT_RECTS.vs_badge
      const bx = (br.x / 100) * W
      const by = (br.y / 100) * H
      const bw = (br.w / 100) * W
      const bh = (br.h / 100) * H
      ctx.save()
      ctx.translate(bx + bw / 2, by + bh / 2)
      ctx.rotate(((br.rot || 0) * Math.PI) / 180)
      ctx.transform(1, -0.04, -0.14, 1, 0, 0)
      ctx.shadowColor = 'rgba(0,0,0,0.78)'
      ctx.shadowBlur = 18
      ctx.fillStyle = '#E62020'
      ctx.strokeStyle = '#FFFFFF'
      ctx.lineWidth = 4.5
      ctx.fillRect(-bw * 0.42, -bh * 0.42, bw * 0.84, bh * 0.84)
      ctx.strokeRect(-bw * 0.42, -bh * 0.42, bw * 0.84, bh * 0.84)
      ctx.shadowBlur = 0
      ctx.font = `900 ${Math.round(bh * 0.56)}px ${OPTION_D_FONT}`
      ctx.fillStyle = '#FFFFFF'
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText('VS', 0, 2)
      ctx.restore()
    }

    if (acc.emoji) {
      const er = rects.emoji || DEFAULT_LAYOUT_RECTS.emoji
      const ex = ((er.x + er.w / 2) / 100) * W
      const ey = ((er.y + er.h / 2) / 100) * H
      ctx.save()
      ctx.font = `${Math.round((er.h / 100) * H * 0.78)}px "Apple Color Emoji", sans-serif`
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText(acc.emoji, ex, ey)
      ctx.restore()
    }

    return canvas.toDataURL('image/png')
  }, [
    bgMode, backdropPath, gridPath, pal, hsPos, headshotAsset, secondFaceAsset, popGlow, rects, foc,
    activeFocalImagePath, focalType, isChartFocal, chartData, chartStyle, chartTrend,
    chartZone, chartZoneLabel, hideBranding, blurLabel, blurColorSpec, wordmarkBannerUri, brand, ticker,
    line1, line2, hlColor, boxShape, textFinish, hlSpec, hlWord,
    acc, accColorKey, accColorHex, statPillSpec, statPillText, stampText, stampStyle,
  ])

  useImperativeHandle(ref, () => ({ capturePngDataUrl }), [capturePngDataUrl])

  // CSS background for live stage
  const bgStyle = (() => {
    if (bgMode === 'studio_mood') {
      return { background: `radial-gradient(circle at 52% 45%, ${pal.bg_center || '#102040'} 0%, #050811 58%, #020409 100%)` }
    }
    if ((bgMode === 'topic_scene' && backdropPath) || (bgMode === 'dark_grid' && gridPath)) {
      return { backgroundColor: '#030610' }
    }
    return { background: `radial-gradient(circle at 48% 48%, ${pal.bg_center || '#0D1E4D'} 0%, ${pal.bg_deep || '#03061C'} 66%, #02040B 100%)` }
  })()

  const hsRect = rects.headshot || DEFAULT_LAYOUT_RECTS.headshot
  const sfRect = rects.second_face || DEFAULT_LAYOUT_RECTS.second_face
  const focRect = rects.focal || DEFAULT_LAYOUT_RECTS.focal
  const txtRect = rects.text || DEFAULT_LAYOUT_RECTS.text
  const cirRect = rects.circle || DEFAULT_LAYOUT_RECTS.circle
  const arrRect = rects.arrow || DEFAULT_LAYOUT_RECTS.arrow
  const undRect = rects.underline || DEFAULT_LAYOUT_RECTS.underline
  const hltRect = rects.highlighter || DEFAULT_LAYOUT_RECTS.highlighter
  const stpRect = rects.stat_pill || DEFAULT_LAYOUT_RECTS.stat_pill
  const stmRect = rects.verdict_stamp || DEFAULT_LAYOUT_RECTS.verdict_stamp
  const rdxRect = rects.red_x || DEFAULT_LAYOUT_RECTS.red_x
  const vsRect = rects.vs_badge || DEFAULT_LAYOUT_RECTS.vs_badge
  const emoRect = rects.emoji || DEFAULT_LAYOUT_RECTS.emoji

  const ROTATABLE_LAYERS = ['arrow', 'circle', 'underline', 'highlighter', 'stat_pill', 'verdict_stamp', 'red_x', 'vs_badge']

  const renderLayerFrame = (layerKey, rect, children, extraClass = '') => {
    const isSel = selectedLayer === layerKey
    return (
      <div
        onPointerDown={(e) => startPointer(e, layerKey, 'move')}
        style={{
          left: `${rect.x}%`,
          top: `${rect.y}%`,
          width: `${rect.w}%`,
          height: `${rect.h}%`,
        }}
        className={cn(
          'absolute select-none cursor-grab active:cursor-grabbing group',
          isSel ? 'ring-2 ring-amber-400/90 rounded-[6px] z-30' : 'hover:ring-1 hover:ring-white/40 rounded-[6px]',
          extraClass
        )}
      >
        {children}
        <div
          onPointerDown={(e) => startPointer(e, layerKey, 'resize')}
          title="Drag to resize"
          className={cn(
            'absolute -bottom-1.5 -right-1.5 h-3.5 w-3.5 rounded-full bg-amber-400 border-2 border-[#080B12] cursor-nwse-resize transition-opacity z-40',
            isSel ? 'opacity-100' : 'opacity-0 group-hover:opacity-90'
          )}
        />
      </div>
    )
  }

  const statInfo = parseStatHighlight(foc.description, ticker)
  const rows = [line1, line2].filter(Boolean)
  const longestRow = Math.max(...rows.map((r) => r.length), 5)
  const textCqw = Math.max(4.4, Math.min((txtRect.w / Math.max(4, longestRow * 0.46)) * 0.96, (txtRect.h / Math.max(1, rows.length * 1.05)) * 0.54))

  // Dynamic 1:1 pixel-aspect SVG coordinate space so expanding/resizing NEVER stretches circles or strokes!
  const SVG_W = Math.max(240, Math.round((focRect.w / 100) * 1280))
  const SVG_H = Math.max(140, Math.round((focRect.h / 100) * 720))
  const svgPadX = Math.round(SVG_W * 0.025)
  const svgPadY = Math.round(SVG_H * 0.06)
  const svgX = (xn) => svgPadX + xn * (SVG_W - svgPadX * 2)
  const svgY = (yn) => svgPadY + yn * (SVG_H - svgPadY * 2)
  const isBullishChart = chartTrend === 'up' || chartTrend === 'steep_up'
  const activeSvgPivot = chartZone === 'support_band' ? chartData.supportPivot : chartData.pivot

  const stageMarkup = (
    <div
      ref={stageRef}
      onPointerDown={() => setSelectedLayer('')}
      style={{ ...bgStyle, containerType: 'inline-size' }}
      className="relative w-full aspect-video rounded-[10px] overflow-hidden border border-[var(--border)] shadow-2xl select-none"
    >
      {/* BG-B Real Photorealistic Bokeh Backdrop Image */}
      {bgMode === 'topic_scene' && backdropPath && (
        <>
          <img
            src={fileUrl(backdropPath)}
            alt=""
            draggable={false}
            className="absolute inset-0 w-full h-full object-cover pointer-events-none"
          />
          <div
            className="absolute inset-0 pointer-events-none"
            style={{
              background: `linear-gradient(90deg, rgba(2,4,10,0.58) 0%, rgba(2,4,10,0.16) 58%, transparent 100%)`,
            }}
          />
        </>
      )}

      {/* BG-A Approved Studio Dark Grid Pack (GRID-A..D) */}
      {bgMode === 'dark_grid' && (
        gridPath ? (
          <>
            <img
              src={fileUrl(gridPath)}
              alt=""
              draggable={false}
              className="absolute inset-0 w-full h-full object-cover pointer-events-none"
            />
            <div
              className="absolute inset-0 pointer-events-none"
              style={{
                background: `radial-gradient(circle at 68% 48%, ${pal.accent || '#38BDF8'}1E 0%, transparent 58%)`,
              }}
            />
          </>
        ) : (
          <>
            <div
              className="absolute inset-0 pointer-events-none"
              style={{
                backgroundImage: 'linear-gradient(to right, rgba(255,255,255,0.065) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.065) 1px, transparent 1px)',
                backgroundSize: '5% 8.9%',
              }}
            />
            <div
              className="absolute inset-0 pointer-events-none"
              style={{ background: 'radial-gradient(circle at 50% 50%, transparent 40%, rgba(2,4,10,0.62) 100%)' }}
            />
          </>
        )
      )}

      {/* LAYER 2: HEADSHOT + MULTI-LAYER HS-C BACK-GLOW HALO */}
      {hsPos !== 'none' && headshotAsset?.image_path && (
        <>
          {popGlow !== 'none' && (
            <div
              className="absolute pointer-events-none rounded-full blur-[30px]"
              style={{
                left: `${hsRect.x - 5}%`,
                top: `${hsRect.y + 3}%`,
                width: `${hsRect.w + 10}%`,
                height: `${hsRect.h * 0.88}%`,
                background: popGlow === 'neutral_backlight'
                  ? 'radial-gradient(circle, rgba(225,240,255,0.48) 0%, rgba(200,220,255,0.14) 55%, transparent 76%)'
                  : `radial-gradient(circle, ${pal.accent || '#E3AD5B'}88 0%, ${pal.accent || '#E3AD5B'}2C 52%, transparent 76%)`,
              }}
            />
          )}
          {renderLayerFrame(
            'headshot',
            hsRect,
            <div className="w-full h-full flex items-end justify-center pointer-events-none">
              <img
                src={fileUrl(headshotAsset.image_path)}
                alt={headshotAsset.label || 'Host'}
                draggable={false}
                style={{
                  transform: hsRect.flipX ? 'scaleX(-1)' : undefined,
                  filter: 'contrast(1.06) saturate(1.04) drop-shadow(0 12px 26px rgba(0,0,0,0.78))',
                }}
                className="max-w-full max-h-full object-contain object-bottom"
              />
            </div>,
            'z-10'
          )}
        </>
      )}

      {/* LAYER 2B: OPTIONAL 2ND FACE / CEO REACTION CUTOUT (MULTI-FACE LIFT) */}
      {secondFaceAsset?.image_path && (
        renderLayerFrame(
          'second_face',
          sfRect,
          <div className="w-full h-full flex items-end justify-center pointer-events-none">
            <img
              src={fileUrl(secondFaceAsset.image_path)}
              alt={secondFaceAsset.label || '2nd Face'}
              draggable={false}
              style={{
                transform: sfRect.flipX ? 'scaleX(-1)' : undefined,
                filter: 'contrast(1.06) saturate(1.03) drop-shadow(0 12px 24px rgba(0,0,0,0.78))',
              }}
              className="max-w-full max-h-full object-contain object-bottom"
            />
          </div>,
          'z-10'
        )
      )}

      {/* LAYER 3: MAIN FOCAL POINT (SAM 2.1 PROPS / SVG WORDMARK / MODULAR 2x3 PRO STOCK CHARTS) */}
      {renderLayerFrame(
        'focal',
        focRect,
        <div className="w-full h-full flex items-center justify-center pointer-events-none">
          {activeFocalImagePath && (foc.source_image_path || focalType === 'mystery_object' || focalType === 'document_quote') ? (
            <img
              src={fileUrl(activeFocalImagePath)}
              alt="Focal Prop"
              draggable={false}
              style={{
                filter: focalType === 'mystery_object'
                  ? `drop-shadow(0 10px 26px ${pal.accent || '#22C55E'}55) drop-shadow(0 12px 22px rgba(0,0,0,0.8))`
                  : 'drop-shadow(0 14px 28px rgba(0,0,0,0.85))',
              }}
              className="max-w-full max-h-full object-contain"
            />
          ) : focalType === 'brand_banner' ? (
            !hideBranding ? (
              wordmarkBannerUri ? (
                <img
                  src={wordmarkBannerUri}
                  alt={brand.name}
                  draggable={false}
                  className="max-w-[96%] max-h-[64%] object-contain drop-shadow-[0_10px_20px_rgba(0,0,0,0.7)]"
                />
              ) : (
                <div
                  style={{ backgroundColor: brand.bg, color: brand.fg, fontFamily: OPTION_D_FONT, fontSize: 'clamp(16px, 5.2cqw, 52px)' }}
                  className="w-[94%] py-[0.18em] px-[0.55em] rounded-full font-black tracking-tight text-center leading-none shadow-xl"
                >
                  {brand.name}
                </div>
              )
            ) : null
          ) : isChartFocal ? (
            <div className="relative w-full h-full">
              <svg viewBox={`0 0 ${SVG_W} ${SVG_H}`} className="w-full h-full overflow-visible" preserveAspectRatio="xMidYMid meet">
                <defs>
                  <linearGradient id="ccAreaRed" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#FF3B30" stopOpacity="0.34" />
                    <stop offset="100%" stopColor="#FF3B30" stopOpacity="0" />
                  </linearGradient>
                  <linearGradient id="ccAreaGreen" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#22C55E" stopOpacity="0.34" />
                    <stop offset="100%" stopColor="#22C55E" stopOpacity="0" />
                  </linearGradient>
                  <filter id="ccChartGlow" x="-20%" y="-20%" width="140%" height="140%">
                    <feGaussianBlur stdDeviation="5" result="blur" />
                    <feMerge><feMergeNode in="blur" /><feMergeNode in="SourceGraphic" /></feMerge>
                  </filter>
                </defs>

                {/* 5B Shaded Support Band behind curve (1:1 aspect, never stretched) */}
                {chartZone === 'support_band' && (() => {
                  const bandH = Math.max(36, Math.min(68, Math.round(SVG_H * 0.17)))
                  const bandTop = Math.min(SVG_H - bandH - 4, Math.max(4, svgY(activeSvgPivot.y) - bandH * 0.25))
                  return (
                    <>
                      <rect
                        x={svgPadX}
                        y={bandTop}
                        width={SVG_W - svgPadX * 2}
                        height={bandH}
                        fill="rgba(34,197,94,0.18)"
                      />
                      <line
                        x1={svgPadX}
                        y1={bandTop}
                        x2={SVG_W - svgPadX}
                        y2={bandTop}
                        stroke="rgba(34,197,94,0.78)"
                        strokeWidth="2.5"
                      />
                    </>
                  )
                })()}

                {chartStyle === 'candlestick' ? (() => {
                  const candleW = Math.max(4.5, Math.min(12, ((SVG_W - svgPadX * 2) / chartData.candles.length) * 0.56))
                  return chartData.candles.map((c, idx) => {
                    const cx = svgX(c.x)
                    const col = c.up ? '#22C55E' : '#FF3B30'
                    const yTop = Math.min(svgY(c.o), svgY(c.c))
                    const bh = Math.max(4, Math.abs(svgY(c.c) - svgY(c.o)))
                    return (
                      <g key={`c_${idx}`} filter="url(#ccChartGlow)">
                        <line x1={cx} y1={svgY(c.h)} x2={cx} y2={svgY(c.l)} stroke={col} strokeWidth="2.2" />
                        <rect x={cx - candleW / 2} y={yTop} width={candleW} height={bh} rx="1" fill={col} />
                      </g>
                    )
                  })
                })() : chartTrend === 'v' ? (
                  <>
                    <polygon
                      points={`${svgX(chartData.pts[0].x)},${SVG_H - 4} ${chartData.pts.slice(0, chartData.pivotIdx + 1).map((p) => `${svgX(p.x).toFixed(1)},${svgY(p.y).toFixed(1)}`).join(' ')} ${svgX(chartData.pts[chartData.pivotIdx].x)},${SVG_H - 4}`}
                      fill="url(#ccAreaRed)"
                    />
                    <polyline
                      points={chartData.pts.slice(0, chartData.pivotIdx + 1).map((p) => `${svgX(p.x).toFixed(1)},${svgY(p.y).toFixed(1)}`).join(' ')}
                      fill="none"
                      stroke="#FF3B30"
                      strokeWidth="5.8"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      filter="url(#ccChartGlow)"
                    />
                    <polygon
                      points={`${svgX(chartData.pts[chartData.pivotIdx].x)},${SVG_H - 4} ${chartData.pts.slice(chartData.pivotIdx).map((p) => `${svgX(p.x).toFixed(1)},${svgY(p.y).toFixed(1)}`).join(' ')} ${svgX(chartData.pts[chartData.pts.length - 1].x)},${SVG_H - 4}`}
                      fill="url(#ccAreaGreen)"
                    />
                    <polyline
                      points={chartData.pts.slice(chartData.pivotIdx).map((p) => `${svgX(p.x).toFixed(1)},${svgY(p.y).toFixed(1)}`).join(' ')}
                      fill="none"
                      stroke="#22C55E"
                      strokeWidth="5.8"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      filter="url(#ccChartGlow)"
                    />
                    <circle
                      cx={svgX(chartData.pts[chartData.pts.length - 1].x)}
                      cy={svgY(chartData.pts[chartData.pts.length - 1].y)}
                      r="5.8"
                      fill="#FFFFFF"
                      filter="url(#ccChartGlow)"
                    />
                  </>
                ) : (
                  <>
                    <polygon
                      points={`${svgX(chartData.pts[0].x)},${SVG_H - 4} ${chartData.pts.map((p) => `${svgX(p.x).toFixed(1)},${svgY(p.y).toFixed(1)}`).join(' ')} ${svgX(chartData.pts[chartData.pts.length - 1].x)},${SVG_H - 4}`}
                      fill={isBullishChart ? 'url(#ccAreaGreen)' : 'url(#ccAreaRed)'}
                    />
                    <polyline
                      points={chartData.pts.map((p) => `${svgX(p.x).toFixed(1)},${svgY(p.y).toFixed(1)}`).join(' ')}
                      fill="none"
                      stroke={isBullishChart ? '#22C55E' : '#FF3B30'}
                      strokeWidth="5.8"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      filter="url(#ccChartGlow)"
                    />
                    <circle
                      cx={svgX(chartData.pts[chartData.pts.length - 1].x)}
                      cy={svgY(chartData.pts[chartData.pts.length - 1].y)}
                      r="5.8"
                      fill="#FFFFFF"
                      filter="url(#ccChartGlow)"
                    />
                  </>
                )}

                {/* 5A Glowing Dashed Line + Perfect Circular Target Ring */}
                {chartZone === 'target_ring' && (
                  <g filter="url(#ccChartGlow)">
                    <line
                      x1={svgPadX}
                      y1={svgY(activeSvgPivot.y)}
                      x2={SVG_W - svgPadX - 114}
                      y2={svgY(activeSvgPivot.y)}
                      stroke="#FACC15"
                      strokeWidth="3.5"
                      strokeDasharray="12 9"
                    />
                    <circle cx={svgX(activeSvgPivot.x)} cy={svgY(activeSvgPivot.y)} r="16" fill="none" stroke="#FACC15" strokeWidth="4" />
                    <circle cx={svgX(activeSvgPivot.x)} cy={svgY(activeSvgPivot.y)} r="7" fill="#FFFFFF" />
                  </g>
                )}

                {/* 5B Perfect Circular Pivot Dot */}
                {chartZone === 'support_band' && (
                  <circle
                    cx={svgX(activeSvgPivot.x)}
                    cy={svgY(activeSvgPivot.y)}
                    r="8"
                    fill="#FFFFFF"
                    stroke="#22C55E"
                    strokeWidth="4"
                    filter="url(#ccChartGlow)"
                  />
                )}
              </svg>

              {/* Inline 5A BUY ZONE / 5B SUPPORT Pill */}
              {(chartZone === 'target_ring' || chartZone === 'support_band') && (
                <span
                  style={{
                    top: `${Math.min(88, Math.max(6, ((svgY(activeSvgPivot.y) / SVG_H) * 100) - 6))}%`,
                    backgroundColor: chartZone === 'support_band' ? '#22C55E' : '#FACC15',
                    color: '#070A0F',
                    fontFamily: OPTION_D_FONT,
                    fontSize: 'clamp(11px, 2.3cqw, 22px)',
                  }}
                  className="absolute right-1 px-2 py-0.5 rounded-[5px] font-black leading-none tracking-tight shadow-lg"
                >
                  {chartZoneLabel}
                </span>
              )}

              {!hideBranding && ticker && (
                <span
                  style={{ backgroundColor: brand.bg, color: brand.fg, fontFamily: OPTION_D_FONT }}
                  className="absolute top-1 left-2 px-2.5 py-0.5 rounded-full font-black text-[13px] tracking-wide shadow-lg"
                >
                  {ticker.toUpperCase()}
                </span>
              )}
            </div>
          ) : focalType === 'blurred_ticker' ? (
            <div className="relative w-[94%] h-[86%] rounded-[14px] border border-white/20 bg-[#080E1C]/92 shadow-2xl overflow-hidden flex items-center justify-center">
              {/* Intentionally gaussian-blurred brokerage/ticker details */}
              <div className="absolute inset-0 p-4 flex flex-col justify-between blur-[7px] opacity-90 select-none">
                <div className="inline-flex items-center gap-2">
                  <span className="px-3 py-1 rounded-full bg-emerald-500 text-black font-black text-[18px] tracking-wide" style={{ fontFamily: OPTION_D_FONT }}>
                    {ticker ? `$${ticker.toUpperCase()}` : '$XXXX'}
                  </span>
                  <span className="text-slate-300 text-[13px] font-bold">MARKET ORDER</span>
                </div>
                <div className="text-slate-200 font-black tracking-tight leading-none" style={{ fontFamily: OPTION_D_FONT, fontSize: 'clamp(14px, 3cqw, 28px)' }}>
                  BUY TARGET · +42.8% UPSIDE
                </div>
                <div className="text-emerald-400 font-black tracking-tight leading-none" style={{ fontFamily: OPTION_D_FONT, fontSize: 'clamp(18px, 4cqw, 36px)' }}>
                  $142.50 ▲ STRONG BUY
                </div>
              </div>
              {/* Razor-sharp unblurred centered REDACTED / ? stamp */}
              <div
                style={{
                  backgroundColor: blurColorSpec.bg,
                  color: blurColorSpec.fg,
                  fontFamily: OPTION_D_FONT,
                  fontSize: 'clamp(16px, 4.4cqw, 44px)',
                  transform: 'rotate(-4deg)',
                }}
                className="relative z-10 px-5 py-1.5 rounded-[8px] font-black uppercase tracking-tight leading-none shadow-[0_10px_28px_rgba(0,0,0,0.85)]"
              >
                {blurLabel}
              </div>
            </div>
          ) : (
            <div
              style={{ borderColor: `${pal.accent || '#E3AD5B'}88` }}
              className="w-[88%] rounded-[12px] border bg-[#0A1020]/90 px-3.5 py-3 shadow-2xl"
            >
              <div style={{ color: pal.accent || '#E3AD5B', fontFamily: OPTION_D_FONT, fontSize: 'clamp(18px, 5.6cqw, 52px)' }} className="font-black leading-none">
                {statInfo.stat}
              </div>
              <div className="text-[10px] font-bold text-slate-200 truncate mt-1">{statInfo.sub}</div>
            </div>
          )}
        </div>,
        'z-20'
      )}

      {/* LAYER 4: OPTION D LOCKED TYPOGRAPHY — BARLOW CONDENSED BLACK (EXACT BASE / V1 / V2 / V3 PARITY) */}
      {renderLayerFrame(
        'text',
        txtRect,
        boxShape === 'tannor_skew_dual' ? (
          // V3: Angled Skewed Dual-Box (Nested white setup parallelogram overlapping bold skewed color banner)
          <div
            style={{
              fontFamily: OPTION_D_FONT,
              fontSize: `${textCqw}cqw`,
              transform: 'rotate(-3.9deg)',
              transformOrigin: 'left center',
            }}
            className="w-full h-full flex flex-col justify-center items-start pointer-events-none pl-1"
          >
            {rows.length > 1 && (
              <div
                style={{
                  transform: 'skewX(-10deg)',
                  fontSize: rows[0].length <= 4 ? '0.58em' : '0.70em',
                  marginBottom: '-0.18em',
                  marginLeft: '-0.06em',
                  boxShadow: '0 6px 16px rgba(0,0,0,0.6)',
                }}
                className="relative z-10 inline-block bg-white text-[#070A0F] px-[0.22em] py-[0.04em] font-black leading-[0.94] tracking-[-0.015em]"
              >
                {rows[0]}
              </div>
            )}
            <div
              style={{
                transform: 'skewX(-10deg)',
                backgroundColor: hlSpec.bg === 'transparent' ? '#FACC15' : hlSpec.bg,
                color: hlSpec.bg === 'transparent' ? '#070A0F' : hlSpec.fg,
                fontSize: '1.14em',
                boxShadow: '0 10px 26px rgba(0,0,0,0.78)',
              }}
              className="inline-block px-[0.20em] py-[0.04em] font-black leading-[0.94] tracking-[-0.015em]"
            >
              {rows.length > 1 ? rows[1] : rows[0]}
            </div>
          </div>
        ) : (
          // Base (Sharp Upright Box), V1 (Soft Gradient + Vivid Glow Halo), & V2 (3D Brushed Metallic Shimmer + Glow)
          <div
            style={{
              fontFamily: OPTION_D_FONT,
              fontSize: `${textCqw}cqw`,
            }}
            className="w-full h-full flex flex-col justify-start items-start gap-[0.08em] leading-[0.93] tracking-[-0.015em] pointer-events-none"
          >
            {rows.map((rowStr, rIdx) => {
              const words = rowStr.split(/\s+/).filter(Boolean)
              return (
                <div key={rIdx} className="flex items-center flex-wrap gap-x-[0.20em]">
                  {words.map((word, wIdx) => {
                    const isHl = hlColor !== 'none' && ((hlWord && word === hlWord) || (!hlWord && rIdx === rows.length - 1 && wIdx === words.length - 1))

                    if (isHl && boxShape !== 'none') {
                      const isSoft = boxShape === 'soft_gradient'
                      return (
                        <span
                          key={wIdx}
                          style={{
                            background: isSoft
                              ? `linear-gradient(180deg, ${hlSpec.bgTop} 0%, ${hlSpec.bg} 50%, ${hlSpec.bgBot} 100%)`
                              : hlSpec.bg,
                            color: hlSpec.fg,
                            borderRadius: isSoft ? '0.15em' : '0px',
                            boxShadow: isSoft
                              ? `0 0 28px 4px ${hlSpec.glow}, 0 0 12px ${hlSpec.glowInner}, 0 6px 18px rgba(0,0,0,0.75)`
                              : '0 6px 18px rgba(0,0,0,0.78)',
                          }}
                          className="inline-block px-[0.14em] py-[0.03em] font-black"
                        >
                          {word}
                        </span>
                      )
                    }

                    const isMetallic = textFinish === 'metallic_glow'
                    if (isMetallic) {
                      const stops = isHl ? hlSpec.metalStops : ['#FFFFFF', '#EFF4FA', '#98A4B6', '#E2E8F0', '#7B879A']
                      return (
                        <span
                          key={wIdx}
                          style={{
                            backgroundImage: `linear-gradient(180deg, ${stops[0]} 0%, ${stops[1]} 28%, ${stops[2]} 54%, ${stops[3]} 76%, ${stops[4]} 100%)`,
                            WebkitBackgroundClip: 'text',
                            WebkitTextFillColor: 'transparent',
                            filter: isHl
                              ? `drop-shadow(0 0 16px ${hlSpec.glow}) drop-shadow(0 3px 0 ${hlSpec.extrude}) drop-shadow(0 8px 18px rgba(0,0,0,0.92))`
                              : 'drop-shadow(0 0 10px rgba(220,235,255,0.38)) drop-shadow(0 3px 0 rgba(8,12,20,0.92)) drop-shadow(0 8px 16px rgba(0,0,0,0.92))',
                          }}
                          className="inline-block font-black"
                        >
                          {word}
                        </span>
                      )
                    }

                    return (
                      <span
                        key={wIdx}
                        style={{
                          color: isHl && boxShape === 'none' ? hlSpec.bg : '#FFFFFF',
                          filter: 'drop-shadow(0 6px 14px rgba(0,0,0,0.92))',
                        }}
                        className="inline-block font-black"
                      >
                        {word}
                      </span>
                    )
                  })}
                </div>
              )
            })}
          </div>
        ),
        'z-20'
      )}

      {/* LAYER 5: ALL 8 APPROVED HAND-DRAWN & FINANCE ACCESSORIES */}
      {/* ACC-C Imperfect Double-Loop Hand-Drawn Marker Circle */}
      {acc.circle && renderLayerFrame(
        'circle',
        cirRect,
        <svg viewBox="0 0 130 96" className="w-full h-full pointer-events-none drop-shadow-[0_4px_10px_rgba(0,0,0,0.78)]" style={{ transform: `rotate(${cirRect.rot || -6}deg)` }}>
          <path
            d="M 18 50 C 14 21, 46 10, 76 12 C 107 15, 118 35, 111 56 C 104 78, 66 86, 36 80 C 14 75, 9 58, 22 40"
            fill="none"
            stroke={accColorHex}
            strokeWidth="7.2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path
            d="M 28 24 C 52 10, 96 12, 110 34 C 120 52, 102 78, 66 82 C 36 85, 16 70, 17 48"
            fill="none"
            stroke={accColorHex}
            strokeOpacity="0.85"
            strokeWidth="4.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>,
        'z-25'
      )}

      {/* ACC-A/C Organic Tapered Felt-Marker Curved Arrow */}
      {acc.arrow && renderLayerFrame(
        'arrow',
        arrRect,
        <svg
          viewBox="0 0 100 100"
          className="w-full h-full pointer-events-none drop-shadow-[0_4px_10px_rgba(0,0,0,0.82)]"
          style={{ transform: `rotate(${arrRect.rot || 0}deg) ${arrRect.flipX ? 'scaleX(-1)' : ''}` }}
        >
          <path d="M14 86 Q 52 58, 74 14" fill="none" stroke={accColorHex} strokeWidth="8.2" strokeLinecap="round" />
          <path d="M50 25 L 75 11 L 83 38" fill="none" stroke={accColorHex} strokeWidth="7.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>,
        'z-25'
      )}

      {/* #1 Hand-Drawn Double Underline */}
      {acc.underline && renderLayerFrame(
        'underline',
        undRect,
        <svg viewBox="0 0 220 44" className="w-full h-full pointer-events-none drop-shadow-[0_3px_8px_rgba(0,0,0,0.8)]" style={{ transform: `rotate(${undRect.rot ?? -1.5}deg)` }}>
          <path d="M 8 18 Q 110 6, 212 19" fill="none" stroke={accColorHex} strokeWidth="7.5" strokeLinecap="round" />
          <path d="M 28 32 Q 118 22, 202 33" fill="none" stroke={accColorHex} strokeWidth="5.2" strokeLinecap="round" />
        </svg>,
        'z-25'
      )}

      {/* #2 Highlighter Marker Swipe */}
      {acc.highlighter && renderLayerFrame(
        'highlighter',
        hltRect,
        <div
          className="w-full h-full flex items-center justify-center pointer-events-none"
          style={{ transform: `rotate(${hltRect.rot ?? -2}deg)` }}
        >
          <div
            className="w-[96%] h-[72%] rounded-[6px]"
            style={{
              backgroundColor: accColorKey === 'green' ? 'rgba(34,197,94,0.42)'
                : accColorKey === 'red' ? 'rgba(246,34,34,0.42)'
                : 'rgba(250,204,21,0.48)',
            }}
          />
        </div>,
        'z-24'
      )}

      {/* #3 Tilted Rounded Stat Pill (3B -4deg tilt + 3A 10px corners + ~85% tight text fill) */}
      {acc.stat_pill && renderLayerFrame(
        'stat_pill',
        stpRect,
        <div
          className="w-full h-full flex items-center justify-center pointer-events-none rounded-[10px] shadow-[0_8px_20px_rgba(0,0,0,0.75)] px-2"
          style={{
            backgroundColor: statPillSpec.bg,
            color: statPillSpec.fg,
            transform: `rotate(${stpRect.rot ?? -4}deg)`,
            fontFamily: OPTION_D_FONT,
            fontSize: `clamp(16px, ${Math.min(stpRect.h * 0.44, (stpRect.w / Math.max(2.6, statPillText.length * 0.48)) * 0.92)}cqw, 68px)`,
          }}
        >
          <span className="font-black leading-none tracking-[-0.02em] whitespace-nowrap">{statPillText}</span>
        </div>,
        'z-26'
      )}

      {/* #4 Editorial Verdict Stamp (4A Double-Border Translucent Ink default | 4B Dark-Backed) */}
      {acc.verdict_stamp && renderLayerFrame(
        'verdict_stamp',
        stmRect,
        (() => {
          const stampCol = accColorKey === 'green' ? '#22C55E' : accColorKey === 'yellow' ? '#FACC15' : '#F62222'
          return (
            <div
              className="w-full h-full flex items-center justify-center pointer-events-none rounded-[9px] p-[4px] shadow-[0_8px_20px_rgba(0,0,0,0.75)]"
              style={{
                border: `3.5px solid ${stampCol}`,
                backgroundColor: stampStyle === 'dark_backed' ? '#0B0F19' : `${stampCol}1E`,
                transform: `rotate(${stmRect.rot ?? -6}deg)`,
              }}
            >
              <div
                className="w-full h-full flex items-center justify-center rounded-[4px]"
                style={{
                  border: stampStyle === 'ink' ? `1.5px solid ${stampCol}` : 'none',
                  color: stampCol,
                  fontFamily: OPTION_D_FONT,
                  fontSize: `clamp(14px, ${Math.min(stmRect.h * 0.36, (stmRect.w / Math.max(3, stampText.length * 0.50)) * 0.85)}cqw, 56px)`,
                }}
              >
                <span className="font-black leading-none tracking-[0.02em] whitespace-nowrap">{stampText}</span>
              </div>
            </div>
          )
        })(),
        'z-26'
      )}

      {/* #6A Organic Felt-Marker Red X */}
      {acc.red_x && renderLayerFrame(
        'red_x',
        rdxRect,
        <svg viewBox="0 0 100 100" className="w-full h-full pointer-events-none drop-shadow-[0_4px_12px_rgba(0,0,0,0.82)]" style={{ transform: `rotate(${rdxRect.rot || 0}deg)` }}>
          <path d="M 16 14 Q 50 48, 86 86" fill="none" stroke={accColorKey === 'white' ? '#F62222' : accColorHex} strokeWidth="12" strokeLinecap="round" />
          <path d="M 84 16 Q 52 50, 14 86" fill="none" stroke={accColorKey === 'white' ? '#F62222' : accColorHex} strokeWidth="12" strokeLinecap="round" />
        </svg>,
        'z-26'
      )}

      {/* #6C Skewed High-Contrast VS Emblem */}
      {acc.vs_badge && renderLayerFrame(
        'vs_badge',
        vsRect,
        <div
          className="w-full h-full flex items-center justify-center pointer-events-none"
          style={{ transform: `rotate(${vsRect.rot || 0}deg)` }}
        >
          <div
            style={{
              transform: 'skewX(-10deg) rotate(-2deg)',
              fontFamily: OPTION_D_FONT,
              fontSize: `clamp(16px, ${vsRect.h * 0.32}cqw, 48px)`,
            }}
            className="w-[84%] h-[84%] bg-[#E62020] border-[3px] border-white text-white flex items-center justify-center shadow-[0_8px_20px_rgba(0,0,0,0.82)]"
          >
            <span className="font-black leading-none">VS</span>
          </div>
        </div>,
        'z-26'
      )}

      {acc.emoji && renderLayerFrame(
        'emoji',
        emoRect,
        <div className="w-full h-full flex items-center justify-center pointer-events-none" style={{ fontSize: 'clamp(18px, 6cqw, 58px)' }}>
          {acc.emoji}
        </div>,
        'z-25'
      )}

      {/* Subtle YouTube duration badge safe-zone reminder (not included in 1280x720 export) */}
      <div className="absolute bottom-2 right-2 px-1.5 py-0.5 rounded bg-black/80 text-[10px] font-mono-ui font-semibold text-white/75 pointer-events-none">
        14:28
      </div>
    </div>
  )

  return (
    <div className="space-y-2.5">
      {previewMode === 'mobile' ? (
        <div className="rounded-[10px] border border-[var(--border)] bg-[#0f0f0f] p-4 flex items-center justify-center">
          <div className="w-[330px] flex gap-2.5 items-start">
            <div className="w-[168px] shrink-0">{stageMarkup}</div>
            <div className="min-w-0 flex-1 space-y-1">
              <div className="text-[12.5px] font-semibold text-white leading-snug line-clamp-2">
                {`${line1} ${line2}`.trim() || 'Live Thumbnail Preview'}
              </div>
              <div className="text-[11px] text-neutral-400">Fundamentals of Investing</div>
              <div className="text-[10.5px] text-neutral-500">168px mobile feed scale</div>
            </div>
          </div>
        </div>
      ) : (
        stageMarkup
      )}

      {/* Compact Live Layer Controls Bar */}
      <div className="flex items-center justify-between gap-2 flex-wrap rounded-[8px] border border-[var(--border)] bg-[var(--bg)] px-2.5 py-1.5 text-[11px]">
        <div className="flex items-center gap-2 text-[var(--ink-muted)] flex-wrap">
          <span className="inline-flex items-center gap-1 text-emerald-300 font-medium">
            <Move className="h-3 w-3" /> Studio Canvas
          </span>
          {selectedLayer ? (
            <span className="text-[var(--ink)] font-medium capitalize">
              Selected: {selectedLayer.replace(/_/g, ' ')} <span className="text-[var(--ink-muted)] font-normal">(drag to move · amber dot to resize)</span>
            </span>
          ) : (
            <span>Drag any item to reposition · amber dot to resize · Save Direct 1280×720 or AI Polish</span>
          )}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {(selectedLayer === 'headshot' || selectedLayer === 'second_face') && (
            <button
              type="button"
              onClick={() =>
                nudgeLayer(selectedLayer, {
                  flipX: !(selectedLayer === 'second_face' ? sfRect.flipX : hsRect.flipX),
                })
              }
              className="px-2 py-0.5 rounded border border-[var(--border)] text-[var(--ink-secondary)] hover:text-[var(--ink)] inline-flex items-center gap-1"
            >
              <FlipHorizontal2 className="h-3 w-3" /> Flip Face
            </button>
          )}
          {ROTATABLE_LAYERS.includes(selectedLayer) && (
            <>
              <button
                type="button"
                onClick={() => nudgeLayer(selectedLayer, { rot: (rects[selectedLayer]?.rot || 0) - 8 })}
                className="px-1.5 py-0.5 rounded border border-[var(--border)] text-[var(--ink-secondary)] hover:text-[var(--ink)]"
                title="Rotate left"
              >
                <RotateCcw className="h-3 w-3" />
              </button>
              <button
                type="button"
                onClick={() => nudgeLayer(selectedLayer, { rot: (rects[selectedLayer]?.rot || 0) + 8 })}
                className="px-1.5 py-0.5 rounded border border-[var(--border)] text-[var(--ink-secondary)] hover:text-[var(--ink)]"
                title="Rotate right"
              >
                <RotateCw className="h-3 w-3" />
              </button>
              {selectedLayer === 'arrow' && (
                <button
                  type="button"
                  onClick={() => nudgeLayer('arrow', { flipX: !arrRect.flipX })}
                  className="px-2 py-0.5 rounded border border-[var(--border)] text-[var(--ink-secondary)] hover:text-[var(--ink)] inline-flex items-center gap-1"
                >
                  <FlipHorizontal2 className="h-3 w-3" /> Flip
                </button>
              )}
            </>
          )}
          {selectedLayer && (
            <button
              type="button"
              onClick={() => {
                const cur = rects[selectedLayer] || DEFAULT_LAYOUT_RECTS[selectedLayer]
                nudgeLayer(selectedLayer, {
                  w: Math.min(96, +(cur.w * 1.1).toFixed(1)),
                  h: Math.min(100, +(cur.h * 1.1).toFixed(1)),
                })
              }}
              className="px-2 py-0.5 rounded border border-[var(--border)] text-[var(--ink-secondary)] hover:text-[var(--ink)] inline-flex items-center gap-1"
            >
              <Maximize2 className="h-3 w-3" /> +10%
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              setSelectedLayer('')
              onResetLayout?.()
            }}
            className="px-2 py-0.5 rounded border border-[var(--border)] text-[var(--ink-muted)] hover:text-[var(--ink)]"
          >
            Reset Positions
          </button>
        </div>
      </div>
    </div>
  )
})
