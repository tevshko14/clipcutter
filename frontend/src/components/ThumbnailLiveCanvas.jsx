import React, { useState, useRef, useEffect, useCallback, forwardRef, useImperativeHandle } from 'react'
import { FlipHorizontal2, RotateCcw, RotateCw, Move, Maximize2 } from 'lucide-react'
import { cn } from '@/lib/utils'

const PALETTE_FALLBACK = {
  bg_deep: '#03061C',
  bg_center: '#0D1E4D',
  accent: '#E3AD5B',
  verdict_box: '#E62020',
}

export const DEFAULT_LAYOUT_RECTS = {
  headshot: { x: 54, y: 4, w: 46, h: 96, flipX: false },
  focal: { x: 4, y: 6, w: 46, h: 40 },
  text: { x: 4, y: 53, w: 50, h: 40 },
  circle: { x: 30, y: 8, w: 15, h: 20, rot: -6 },
  arrow: { x: 24, y: 31, w: 15, h: 22, rot: 0, flipX: false },
  emoji: { x: 44, y: 40, w: 10, h: 16 },
}

export function defaultRectsForFacePos(pos = 'right') {
  if (pos === 'left') {
    return {
      ...DEFAULT_LAYOUT_RECTS,
      headshot: { x: 0, y: 4, w: 46, h: 96, flipX: false },
      focal: { x: 50, y: 6, w: 46, h: 40 },
      text: { x: 48, y: 53, w: 48, h: 40 },
      circle: { x: 74, y: 8, w: 15, h: 20, rot: -6 },
      arrow: { x: 66, y: 31, w: 15, h: 22, rot: 0, flipX: false },
    }
  }
  if (pos === 'center') {
    return {
      ...DEFAULT_LAYOUT_RECTS,
      headshot: { x: 28, y: 8, w: 44, h: 92, flipX: false },
      focal: { x: 4, y: 8, w: 28, h: 36 },
      text: { x: 6, y: 58, w: 88, h: 36 },
      circle: { x: 12, y: 12, w: 14, h: 18, rot: -6 },
      arrow: { x: 18, y: 34, w: 14, h: 20, rot: 0, flipX: false },
    }
  }
  if (pos === 'none') {
    return {
      ...DEFAULT_LAYOUT_RECTS,
      focal: { x: 12, y: 6, w: 76, h: 42 },
      text: { x: 8, y: 54, w: 84, h: 38 },
      circle: { x: 58, y: 10, w: 16, h: 20, rot: -6 },
      arrow: { x: 46, y: 32, w: 15, h: 22, rot: 0, flipX: false },
    }
  }
  return { ...DEFAULT_LAYOUT_RECTS }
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
  if (highlightColor === 'green') return { bg: '#22C55E', bg2: '#15803D', fg: '#0A0D12', glow: 'rgba(34,197,94,0.55)' }
  if (highlightColor === 'yellow') return { bg: '#FACC15', bg2: '#CA8A04', fg: '#0A0D12', glow: 'rgba(250,204,21,0.55)' }
  if (highlightColor === 'none') return { bg: 'transparent', bg2: 'transparent', fg: '#FFFFFF', glow: 'rgba(255,255,255,0.35)' }
  return { bg: '#E62020', bg2: '#991B1B', fg: '#FFFFFF', glow: 'rgba(230,32,32,0.55)' }
}

function parseCalendarCard(desc = '') {
  const m = (desc || '').match(/\b(JAN(?:UARY)?|FEB(?:RUARY)?|MAR(?:CH)?|APR(?:IL)?|MAY|JUN(?:E)?|JUL(?:Y)?|AUG(?:UST)?|SEP(?:T(?:EMBER)?)?|OCT(?:OBER)?|NOV(?:EMBER)?|DEC(?:EMBER)?)\s*(\d{1,2})\b/i)
  if (m) return { month: m[1].toUpperCase(), day: m[2] }
  return { month: 'CATALYST', day: '9' }
}

function parseStatHighlight(desc = '', ticker = '') {
  const m = (desc || '').match(/(\$?\d+(?:\.\d+)?[BMKT%]?|\d+X)/i)
  return {
    stat: m ? m[1].toUpperCase() : (ticker ? `$${ticker}` : '$45B'),
    sub: (desc || 'KEY CATALYST').slice(0, 28).toUpperCase(),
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

/**
 * Interactive 16:9 Live Visual Stage for Tevis's 5 Locked Thumbnail Building Blocks.
 * - 0ms reactive to Background, Headshot + HS-C Halo, Option D Typography (+3 variations),
 *   Focal Point (FP-A..D + uploaded images), and Earned A->B Accessories.
 * - Drag & resize every layer freely, then call ref.current.capturePngDataUrl() to pass the
 *   exact 1280x720 spatial blueprint straight into Nano Banana 3 / GPT Image 2.6!
 */
export const ThumbnailLiveCanvas = forwardRef(function ThumbnailLiveCanvas(
  {
    comp,
    palette,
    headshotAsset,
    ticker = '',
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
  const bgDesc = (comp?.background?.description || '').toLowerCase()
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
  const hideBranding = Boolean(foc.hide_branding)
  const brand = getBrandBannerColors(ticker)

  // Drag & resize pointer handling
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
          next.w = Math.max(8, Math.min(96, +(orig.w + dxPct).toFixed(1)))
          next.h = Math.max(8, Math.min(100, +(orig.h + dyPct).toFixed(1)))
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

  // Exact 1280x720 offscreen PNG exporter for Nano Banana 3 / GPT Image 2.6 spatial guidance
  const capturePngDataUrl = useCallback(async () => {
    const W = 1280
    const H = 720
    const canvas = document.createElement('canvas')
    canvas.width = W
    canvas.height = H
    const ctx = canvas.getContext('2d')
    if (!ctx) return ''

    // 1. Background (BG-A Dark Grid | BG-B Darker Topic Bokeh | BG-D Studio Spotlight)
    const bgGrad = ctx.createRadialGradient(W * 0.48, H * 0.48, 30, W * 0.5, H * 0.5, W * 0.72)
    if (bgMode === 'studio_mood') {
      bgGrad.addColorStop(0, pal.bg_center || '#102040')
      bgGrad.addColorStop(0.6, '#050811')
      bgGrad.addColorStop(1, '#020409')
    } else if (bgMode === 'topic_scene') {
      bgGrad.addColorStop(0, pal.bg_center || '#0D1E4D')
      bgGrad.addColorStop(0.55, '#050912')
      bgGrad.addColorStop(1, '#020408')
    } else {
      bgGrad.addColorStop(0, pal.bg_center || '#0D1E4D')
      bgGrad.addColorStop(0.65, pal.bg_deep || '#03061C')
      bgGrad.addColorStop(1, '#02040B')
    }
    ctx.fillStyle = bgGrad
    ctx.fillRect(0, 0, W, H)

    if (bgMode === 'dark_grid') {
      ctx.strokeStyle = 'rgba(255,255,255,0.06)'
      ctx.lineWidth = 1
      for (let gx = 0; gx < W; gx += 64) {
        ctx.beginPath(); ctx.moveTo(gx, 0); ctx.lineTo(gx, H); ctx.stroke()
      }
      for (let gy = 0; gy < H; gy += 64) {
        ctx.beginPath(); ctx.moveTo(0, gy); ctx.lineTo(W, gy); ctx.stroke()
      }
    } else if (bgMode === 'topic_scene') {
      // Soft bokeh orbs in deep shadows
      const orbs = [
        [0.14, 0.22, 120], [0.28, 0.34, 80], [0.44, 0.18, 95],
        [0.72, 0.26, 130], [0.85, 0.42, 90], [0.18, 0.78, 110],
      ]
      for (const [ox, oy, orad] of orbs) {
        const og = ctx.createRadialGradient(W * ox, H * oy, 4, W * ox, H * oy, orad)
        og.addColorStop(0, `${pal.accent || '#38BDF8'}28`)
        og.addColorStop(1, 'rgba(0,0,0,0)')
        ctx.fillStyle = og
        ctx.fillRect(0, 0, W, H)
      }
      // Dark vignette behind left text zone (60% shadow floor)
      const vig = ctx.createLinearGradient(0, 0, W * 0.62, 0)
      vig.addColorStop(0, 'rgba(2,4,10,0.68)')
      vig.addColorStop(1, 'rgba(2,4,10,0.0)')
      ctx.fillStyle = vig
      ctx.fillRect(0, 0, W, H)
    }

    // 2. Headshot + HS-C Atmospheric Back-Glow Halo
    if (hsPos !== 'none' && headshotAsset?.image_path) {
      const hr = rects.headshot || DEFAULT_LAYOUT_RECTS.headshot
      const hx = (hr.x / 100) * W
      const hy = (hr.y / 100) * H
      const hw = (hr.w / 100) * W
      const hh = (hr.h / 100) * H

      if (popGlow !== 'none') {
        const cx = hx + hw * 0.5
        const cy = hy + hh * 0.48
        const haloR = Math.max(hw, hh) * 0.64
        const haloColor = popGlow === 'neutral_backlight'
          ? 'rgba(220,235,255,0.42)'
          : `${pal.accent || '#E3AD5B'}66`
        const hg = ctx.createRadialGradient(cx, cy, haloR * 0.15, cx, cy, haloR)
        hg.addColorStop(0, haloColor)
        hg.addColorStop(0.55, popGlow === 'neutral_backlight' ? 'rgba(200,220,255,0.14)' : `${pal.accent || '#E3AD5B'}24`)
        hg.addColorStop(1, 'rgba(0,0,0,0)')
        ctx.fillStyle = hg
        ctx.fillRect(0, 0, W, H)
      }

      const im = await loadImg(fileUrl(headshotAsset.image_path))
      if (im) {
        const scale = Math.min(hw / im.width, hh / im.height)
        const dw = im.width * scale
        const dh = im.height * scale
        const dx = hx + (hw - dw) * 0.5
        const dy = hy + (hh - dh) // anchor bottom flush
        ctx.save()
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

    // 3. Main Focal Point
    const fr = rects.focal || DEFAULT_LAYOUT_RECTS.focal
    const fx = (fr.x / 100) * W
    const fy = (fr.y / 100) * H
    const fw = (fr.w / 100) * W
    const fh = (fr.h / 100) * H

    if (foc.source_image_path) {
      const fim = await loadImg(fileUrl(foc.source_image_path))
      if (fim) {
        const scale = Math.min(fw / fim.width, fh / fim.height)
        const dw = fim.width * scale
        const dh = fim.height * scale
        ctx.save()
        ctx.shadowColor = 'rgba(0,0,0,0.75)'
        ctx.shadowBlur = 24
        ctx.drawImage(fim, fx + (fw - dw) / 2, fy + (fh - dh) / 2, dw, dh)
        ctx.restore()
      }
    } else if (focalType === 'brand_banner' && !hideBranding) {
      const pillH = Math.min(fh * 0.54, 118)
      const pillY = fy + (fh - pillH) * 0.42
      ctx.save()
      ctx.fillStyle = brand.bg
      ctx.beginPath()
      ctx.roundRect(fx, pillY, fw * 0.94, pillH, pillH / 2)
      ctx.fill()
      ctx.fillStyle = brand.fg
      ctx.font = `900 ${Math.round(pillH * 0.58)}px "Arial Black", Impact, sans-serif`
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText(brand.name, fx + (fw * 0.94) / 2, pillY + pillH / 2 + 2)
      ctx.restore()
    } else if (focalType === 'chart_cliff' || focalType === 'chart_dip') {
      const pts = focalType === 'chart_cliff'
        ? [[0.02, 0.56], [0.16, 0.50], [0.28, 0.53], [0.42, 0.36], [0.52, 0.40], [0.64, 0.22], [0.70, 0.16], [0.76, 0.72], [0.84, 0.65], [0.96, 0.92]]
        : [[0.04, 0.28], [0.20, 0.42], [0.34, 0.58], [0.48, 0.84], [0.62, 0.64], [0.78, 0.42], [0.96, 0.18]]
      const strokeCol = focalType === 'chart_cliff' ? '#FF3B30' : '#22C55E'
      ctx.save()
      ctx.strokeStyle = strokeCol
      ctx.lineWidth = 7
      ctx.lineCap = 'round'
      ctx.lineJoin = 'round'
      ctx.shadowColor = strokeCol
      ctx.shadowBlur = 18
      ctx.beginPath()
      pts.forEach(([px, py], i) => {
        const x = fx + px * fw
        const y = fy + py * fh
        if (i === 0) ctx.moveTo(x, y)
        else ctx.lineTo(x, y)
      })
      ctx.stroke()
      ctx.restore()
      if (!hideBranding && ticker) {
        ctx.save()
        ctx.fillStyle = brand.bg
        ctx.beginPath()
        ctx.roundRect(fx + 10, fy + 8, 124, 42, 21)
        ctx.fill()
        ctx.fillStyle = brand.fg
        ctx.font = '900 22px "Arial Black", sans-serif'
        ctx.textAlign = 'center'
        ctx.textBaseline = 'middle'
        ctx.fillText(ticker.toUpperCase(), fx + 72, fy + 30)
        ctx.restore()
      }
    } else if (focalType === 'mystery_object') {
      const cx = fx + fw * 0.48
      const cy = fy + fh * 0.52
      const sz = Math.min(fw, fh) * 0.76
      ctx.save()
      ctx.translate(cx, cy)
      ctx.rotate(-0.14)
      ctx.shadowColor = pal.accent || '#22C55E'
      ctx.shadowBlur = 32
      ctx.fillStyle = '#141923'
      ctx.strokeStyle = pal.accent || '#22C55E'
      ctx.lineWidth = 4
      ctx.beginPath()
      ctx.roundRect(-sz / 2, -sz * 0.42, sz, sz * 0.84, 18)
      ctx.fill()
      ctx.stroke()
      ctx.shadowBlur = 0
      ctx.fillStyle = '#FFFFFF'
      ctx.font = `900 ${Math.round(sz * 0.56)}px "Arial Black", Impact, sans-serif`
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText('?', 0, 4)
      ctx.restore()
    } else if (focalType === 'document_quote') {
      const cal = parseCalendarCard(foc.description)
      const cw = Math.min(fw * 0.56, 280)
      const ch = Math.min(fh * 0.88, 240)
      const cx = fx + fw * 0.44
      const cy = fy + fh * 0.52
      ctx.save()
      ctx.translate(cx, cy)
      ctx.rotate(-0.07)
      ctx.shadowColor = 'rgba(0,0,0,0.7)'
      ctx.shadowBlur = 24
      ctx.fillStyle = '#F8FAFC'
      ctx.beginPath()
      ctx.roundRect(-cw / 2, -ch / 2, cw, ch, 16)
      ctx.fill()
      ctx.fillStyle = '#1E293B'
      ctx.beginPath()
      ctx.roundRect(-cw / 2, -ch / 2, cw, ch * 0.28, [16, 16, 0, 0])
      ctx.fill()
      ctx.fillStyle = '#FFFFFF'
      ctx.font = `800 ${Math.round(ch * 0.14)}px "Arial Black", sans-serif`
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText(cal.month, 0, -ch / 2 + ch * 0.14)
      ctx.fillStyle = '#0A0D12'
      ctx.font = `900 ${Math.round(ch * 0.52)}px "Arial Black", sans-serif`
      ctx.fillText(cal.day, 0, ch * 0.14)
      ctx.restore()
    } else if (focalType === 'topic_visual') {
      const st = parseStatHighlight(foc.description, ticker)
      ctx.save()
      ctx.fillStyle = 'rgba(12,18,34,0.82)'
      ctx.strokeStyle = `${pal.accent || '#E3AD5B'}80`
      ctx.lineWidth = 3
      ctx.beginPath()
      ctx.roundRect(fx, fy + fh * 0.12, fw * 0.86, fh * 0.72, 18)
      ctx.fill()
      ctx.stroke()
      ctx.fillStyle = pal.accent || '#E3AD5B'
      ctx.font = `900 ${Math.round(fh * 0.36)}px "Arial Black", Impact, sans-serif`
      ctx.textAlign = 'left'
      ctx.textBaseline = 'middle'
      ctx.fillText(st.stat, fx + 26, fy + fh * 0.44)
      ctx.fillStyle = '#E2E8F0'
      ctx.font = '700 22px Arial, sans-serif'
      ctx.fillText(st.sub, fx + 26, fy + fh * 0.68)
      ctx.restore()
    }

    // 4. Option D Locked Typography (Strict Equal Row Height + 3 Dynamic Variations)
    const tr = rects.text || DEFAULT_LAYOUT_RECTS.text
    const tx = (tr.x / 100) * W
    const ty = (tr.y / 100) * H
    const tw = (tr.w / 100) * W
    const th = (tr.h / 100) * H
    const rows = [line1, line2].filter(Boolean)
    if (rows.length) {
      const maxLen = Math.max(...rows.map((r) => r.length), 5)
      const fontSize = Math.max(54, Math.min(Math.floor(th / (rows.length * 1.15)), Math.floor((tw / (maxLen * 0.56)))))
      const lineGap = Math.round(fontSize * 1.12)
      ctx.save()
      if (boxShape === 'tannor_skew_dual') {
        ctx.translate(tx, ty)
        ctx.rotate(-0.06)
        ctx.translate(-tx, -ty)
      }
      ctx.font = `900 ${fontSize}px Impact, "Arial Black", sans-serif`
      ctx.textBaseline = 'top'
      ctx.textAlign = 'left'

      rows.forEach((rowStr, rIdx) => {
        const words = rowStr.split(/\s+/).filter(Boolean)
        let curX = tx
        const curY = ty + rIdx * lineGap
        words.forEach((word, wIdx) => {
          const isHl = hlColor !== 'none' && ((hlWord && word === hlWord) || (!hlWord && rIdx === rows.length - 1 && wIdx === words.length - 1))
          const isTannorTop = boxShape === 'tannor_skew_dual' && rIdx === 0
          const isTannorBot = boxShape === 'tannor_skew_dual' && rIdx > 0
          const m = ctx.measureText(word)
          const padX = Math.round(fontSize * 0.14)
          const padY = Math.round(fontSize * 0.06)

          if (isTannorTop) {
            ctx.fillStyle = '#FFFFFF'
            ctx.fillRect(curX - padX, curY - padY, m.width + padX * 2, fontSize + padY * 2)
            ctx.fillStyle = '#0A0D12'
            ctx.fillText(word, curX, curY)
          } else if (isTannorBot) {
            ctx.fillStyle = hlSpec.bg === 'transparent' ? '#FACC15' : hlSpec.bg
            ctx.fillRect(curX - padX, curY - padY, m.width + padX * 2, fontSize + padY * 2)
            ctx.fillStyle = hlSpec.fg
            ctx.fillText(word, curX, curY)
          } else if (isHl && boxShape !== 'none') {
            ctx.save()
            if (boxShape === 'soft_gradient') {
              const g = ctx.createLinearGradient(curX, curY, curX + m.width, curY + fontSize)
              g.addColorStop(0, hlSpec.bg)
              g.addColorStop(1, hlSpec.bg2)
              ctx.shadowColor = hlSpec.glow
              ctx.shadowBlur = 22
              ctx.fillStyle = g
              ctx.beginPath()
              ctx.roundRect(curX - padX, curY - padY, m.width + padX * 2, fontSize + padY * 2, 14)
              ctx.fill()
            } else {
              ctx.fillStyle = hlSpec.bg
              ctx.fillRect(curX - padX, curY - padY, m.width + padX * 2, fontSize + padY * 2)
            }
            ctx.restore()
            ctx.fillStyle = hlSpec.fg
            ctx.fillText(word, curX, curY)
          } else {
            ctx.save()
            ctx.shadowColor = textFinish === 'metallic_glow' && isHl ? hlSpec.glow : 'rgba(0,0,0,0.85)'
            ctx.shadowBlur = textFinish === 'metallic_glow' ? 18 : 10
            ctx.shadowOffsetY = 5
            if (isHl && boxShape === 'none') {
              ctx.fillStyle = hlSpec.bg
            } else if (textFinish === 'metallic_glow') {
              const mg = ctx.createLinearGradient(0, curY, 0, curY + fontSize)
              mg.addColorStop(0, '#FFFFFF')
              mg.addColorStop(0.55, '#E2E8F0')
              mg.addColorStop(1, '#94A3B8')
              ctx.fillStyle = mg
            } else {
              ctx.fillStyle = '#FFFFFF'
            }
            ctx.fillText(word, curX, curY)
            ctx.restore()
          }
          curX += m.width + Math.round(fontSize * 0.24)
        })
      })
      ctx.restore()
    }

    // 5. Earned A->B Accessories (Circle, Curved Arrow, Emoji)
    if (acc.circle) {
      const cr = rects.circle || DEFAULT_LAYOUT_RECTS.circle
      const cx = ((cr.x + cr.w / 2) / 100) * W
      const cy = ((cr.y + cr.h / 2) / 100) * H
      ctx.save()
      ctx.translate(cx, cy)
      ctx.rotate(((cr.rot || -6) * Math.PI) / 180)
      ctx.strokeStyle = focalType === 'document_quote' ? '#E62020' : '#FFFFFF'
      ctx.lineWidth = 7
      ctx.shadowColor = 'rgba(0,0,0,0.6)'
      ctx.shadowBlur = 8
      ctx.beginPath()
      ctx.ellipse(0, 0, (cr.w / 200) * W, (cr.h / 200) * H, 0, 0, Math.PI * 2)
      ctx.stroke()
      ctx.restore()
    }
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
      ctx.strokeStyle = '#FFFFFF'
      ctx.lineWidth = 8
      ctx.lineCap = 'round'
      ctx.lineJoin = 'round'
      ctx.shadowColor = 'rgba(0,0,0,0.6)'
      ctx.shadowBlur = 8
      ctx.beginPath()
      ctx.moveTo(-aw * 0.35, ah * 0.42)
      ctx.quadraticCurveTo(aw * 0.08, ah * 0.14, aw * 0.28, -ah * 0.38)
      ctx.stroke()
      ctx.beginPath()
      ctx.moveTo(aw * 0.06, -ah * 0.26)
      ctx.lineTo(aw * 0.29, -ah * 0.40)
      ctx.lineTo(aw * 0.34, -ah * 0.12)
      ctx.stroke()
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
  }, [bgMode, pal, hsPos, headshotAsset, popGlow, rects, foc, focalType, hideBranding, brand, ticker, line1, line2, hlColor, boxShape, textFinish, hlSpec, hlWord, acc])

  useImperativeHandle(ref, () => ({ capturePngDataUrl }), [capturePngDataUrl])

  // Render live CSS background matching locked BG-A / BG-B / BG-D
  const bgStyle = (() => {
    if (bgMode === 'studio_mood') {
      return {
        background: `radial-gradient(circle at 52% 45%, ${pal.bg_center || '#102040'} 0%, #050811 58%, #020409 100%)`,
      }
    }
    if (bgMode === 'topic_scene') {
      const tint = bgDesc.includes('emerald') || bgDesc.includes('silicon') || bgDesc.includes('circuit')
        ? '#10B981'
        : bgDesc.includes('crimson') || bgDesc.includes('crash')
          ? '#EF4444'
          : (pal.accent || '#38BDF8')
      return {
        background: `radial-gradient(circle at 22% 26%, ${tint}26 0%, transparent 32%), radial-gradient(circle at 78% 30%, ${tint}22 0%, transparent 36%), radial-gradient(circle at 50% 50%, ${pal.bg_center || '#0D1E4D'} 0%, #050811 58%, #020408 100%)`,
      }
    }
    return {
      background: `radial-gradient(circle at 48% 48%, ${pal.bg_center || '#0D1E4D'} 0%, ${pal.bg_deep || '#03061C'} 66%, #02040B 100%)`,
    }
  })()

  const hsRect = rects.headshot || DEFAULT_LAYOUT_RECTS.headshot
  const focRect = rects.focal || DEFAULT_LAYOUT_RECTS.focal
  const txtRect = rects.text || DEFAULT_LAYOUT_RECTS.text
  const cirRect = rects.circle || DEFAULT_LAYOUT_RECTS.circle
  const arrRect = rects.arrow || DEFAULT_LAYOUT_RECTS.arrow
  const emoRect = rects.emoji || DEFAULT_LAYOUT_RECTS.emoji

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
        {/* Corner Resize Handle */}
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

  const cal = parseCalendarCard(foc.description)
  const statInfo = parseStatHighlight(foc.description, ticker)
  const rows = [line1, line2].filter(Boolean)
  const longestRow = Math.max(...rows.map((r) => r.length), 5)
  // Compute responsive cqw font size tied directly to the dragged text box width & height!
  const textCqw = Math.max(3.6, Math.min((txtRect.w / Math.max(4, longestRow * 0.56)) * 0.92, (txtRect.h / Math.max(1, rows.length * 1.18)) * 0.52))

  const stageMarkup = (
    <div
      ref={stageRef}
      onPointerDown={() => setSelectedLayer('')}
      style={{ ...bgStyle, containerType: 'inline-size' }}
      className="relative w-full aspect-video rounded-[10px] overflow-hidden border border-[var(--border)] shadow-xl select-none"
    >
      {/* BG-A Faint 6% Editorial Grid */}
      {bgMode === 'dark_grid' && (
        <div
          className="absolute inset-0 pointer-events-none"
          style={{
            backgroundImage: 'linear-gradient(to right, rgba(255,255,255,0.06) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.06) 1px, transparent 1px)',
            backgroundSize: '5% 8.9%',
          }}
        />
      )}

      {/* BG-B Dark Vignette Shadow Floor for foreground pop */}
      {bgMode === 'topic_scene' && (
        <div
          className="absolute inset-0 pointer-events-none"
          style={{
            background: 'linear-gradient(90deg, rgba(2,4,10,0.68) 0%, rgba(2,4,10,0.22) 55%, rgba(2,4,10,0.12) 100%)',
          }}
        />
      )}

      {/* LAYER 2: HEADSHOT + LOCKED HS-C BACK-GLOW HALO */}
      {hsPos !== 'none' && headshotAsset?.image_path && (
        <>
          {popGlow !== 'none' && (
            <div
              className="absolute pointer-events-none rounded-full blur-[28px]"
              style={{
                left: `${hsRect.x - 4}%`,
                top: `${hsRect.y + 4}%`,
                width: `${hsRect.w + 8}%`,
                height: `${hsRect.h * 0.85}%`,
                background: popGlow === 'neutral_backlight'
                  ? 'radial-gradient(circle, rgba(225,240,255,0.45) 0%, rgba(200,220,255,0.12) 55%, transparent 75%)'
                  : `radial-gradient(circle, ${pal.accent || '#E3AD5B'}75 0%, ${pal.accent || '#E3AD5B'}22 55%, transparent 75%)`,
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
                style={{ transform: hsRect.flipX ? 'scaleX(-1)' : undefined }}
                className="max-w-full max-h-full object-contain object-bottom drop-shadow-[0_10px_24px_rgba(0,0,0,0.75)]"
              />
            </div>,
            'z-10'
          )}
        </>
      )}

      {/* LAYER 3: MAIN FOCAL POINT (FP-A..D + UPLOADED IMAGE) */}
      {renderLayerFrame(
        'focal',
        focRect,
        <div className="w-full h-full flex items-center justify-start pointer-events-none">
          {foc.source_image_path ? (
            <img
              src={fileUrl(foc.source_image_path)}
              alt="Focal Proof"
              draggable={false}
              className="max-w-full max-h-full object-contain rounded-[6px] drop-shadow-[0_12px_24px_rgba(0,0,0,0.8)]"
            />
          ) : focalType === 'brand_banner' ? (
            !hideBranding ? (
              <div
                style={{ backgroundColor: brand.bg, color: brand.fg, fontSize: 'clamp(14px, 4.6cqw, 46px)' }}
                className="w-[94%] py-[0.22em] px-[0.55em] rounded-full font-black tracking-tight text-center leading-none shadow-lg"
              >
                {brand.name}
              </div>
            ) : (
              <div className="w-full h-full rounded-[8px] border border-dashed border-white/25 bg-black/30 flex items-center justify-center text-[11px] text-white/60">
                Branding Hidden (Mystery Mode)
              </div>
            )
          ) : focalType === 'chart_cliff' || focalType === 'chart_dip' ? (
            <div className="relative w-full h-full">
              <svg viewBox="0 0 400 210" className="w-full h-full overflow-visible" preserveAspectRatio="none">
                <defs>
                  <filter id="ccGlow">
                    <feGaussianBlur stdDeviation="4" result="blur" />
                    <feMerge><feMergeNode in="blur" /><feMergeNode in="SourceGraphic" /></feMerge>
                  </filter>
                </defs>
                {focalType === 'chart_cliff' ? (
                  <polyline
                    points="6,118 64,104 112,112 168,74 208,82 256,44 282,34 306,154 338,136 386,194"
                    fill="none"
                    stroke="#FF3B30"
                    strokeWidth="6"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    filter="url(#ccGlow)"
                  />
                ) : (
                  <polyline
                    points="14,56 80,86 138,124 194,176 250,132 314,86 386,36"
                    fill="none"
                    stroke="#22C55E"
                    strokeWidth="6"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    filter="url(#ccGlow)"
                  />
                )}
              </svg>
              {!hideBranding && ticker && (
                <span
                  style={{ backgroundColor: brand.bg, color: brand.fg }}
                  className="absolute top-1 left-2 px-2.5 py-0.5 rounded-full font-black text-[11px] shadow"
                >
                  {ticker.toUpperCase()}
                </span>
              )}
            </div>
          ) : focalType === 'mystery_object' ? (
            <div className="w-full h-full flex items-center justify-center">
              <div
                style={{
                  boxShadow: `0 0 32px ${pal.accent || '#22C55E'}66, inset 0 1px 0 rgba(255,255,255,0.2)`,
                  borderColor: `${pal.accent || '#22C55E'}CC`,
                }}
                className="w-[62%] aspect-[1.2] -rotate-6 rounded-[14px] bg-gradient-to-br from-[#202736] to-[#0B0F18] border-2 flex items-center justify-center"
              >
                <span style={{ fontSize: 'clamp(22px, 8cqw, 72px)' }} className="font-black text-white leading-none drop-shadow">
                  ?
                </span>
              </div>
            </div>
          ) : focalType === 'document_quote' ? (
            <div className="w-full h-full flex items-center justify-center">
              <div className="w-[54%] aspect-[1.08] -rotate-3 rounded-[10px] overflow-hidden bg-slate-50 shadow-2xl border border-white/20 flex flex-col">
                <div className="bg-slate-800 text-white text-center font-black py-1 tracking-wider" style={{ fontSize: 'clamp(8px, 1.6cqw, 16px)' }}>
                  {cal.month}
                </div>
                <div className="flex-1 flex items-center justify-center font-black text-[#0A0D12] leading-none" style={{ fontSize: 'clamp(20px, 6.5cqw, 62px)' }}>
                  {cal.day}
                </div>
              </div>
            </div>
          ) : (
            <div
              style={{ borderColor: `${pal.accent || '#E3AD5B'}66` }}
              className="w-[88%] rounded-[10px] border bg-[#0B1120]/85 px-3 py-2.5 shadow-xl"
            >
              <div style={{ color: pal.accent || '#E3AD5B', fontSize: 'clamp(16px, 5.2cqw, 48px)' }} className="font-black leading-none">
                {statInfo.stat}
              </div>
              <div className="text-[10px] font-bold text-slate-200 truncate mt-1">{statInfo.sub}</div>
            </div>
          )}
        </div>,
        'z-20'
      )}

      {/* LAYER 4: LOCKED OPTION D TYPOGRAPHY (EQUAL ROW HEIGHT + 3 VARIATIONS) */}
      {renderLayerFrame(
        'text',
        txtRect,
        <div
          style={{
            transform: boxShape === 'tannor_skew_dual' ? 'rotate(-3.5deg)' : undefined,
            fontFamily: 'Impact, "Arial Black", "Helvetica Neue", sans-serif',
            fontSize: `${textCqw}cqw`,
          }}
          className="w-full h-full flex flex-col justify-start items-start gap-[0.1em] leading-[0.98] tracking-[-0.01em] pointer-events-none"
        >
          {rows.map((rowStr, rIdx) => {
            const words = rowStr.split(/\s+/).filter(Boolean)
            return (
              <div key={rIdx} className="flex items-center flex-wrap gap-x-[0.22em]">
                {words.map((word, wIdx) => {
                  const isHl = hlColor !== 'none' && ((hlWord && word === hlWord) || (!hlWord && rIdx === rows.length - 1 && wIdx === words.length - 1))
                  const isTannorTop = boxShape === 'tannor_skew_dual' && rIdx === 0
                  const isTannorBot = boxShape === 'tannor_skew_dual' && rIdx > 0

                  if (isTannorTop) {
                    return (
                      <span key={wIdx} className="inline-block bg-white text-[#0A0D12] px-[0.16em] py-[0.04em] font-black shadow-lg">
                        {word}
                      </span>
                    )
                  }
                  if (isTannorBot) {
                    return (
                      <span
                        key={wIdx}
                        style={{ backgroundColor: hlSpec.bg === 'transparent' ? '#FACC15' : hlSpec.bg, color: hlSpec.fg }}
                        className="inline-block px-[0.16em] py-[0.04em] font-black shadow-xl"
                      >
                        {word}
                      </span>
                    )
                  }
                  if (isHl && boxShape !== 'none') {
                    return (
                      <span
                        key={wIdx}
                        style={{
                          background: boxShape === 'soft_gradient'
                            ? `linear-gradient(135deg, ${hlSpec.bg}, ${hlSpec.bg2})`
                            : hlSpec.bg,
                          color: hlSpec.fg,
                          borderRadius: boxShape === 'soft_gradient' ? '0.16em' : '0px',
                          boxShadow: boxShape === 'soft_gradient' ? `0 0 18px ${hlSpec.glow}` : '0 4px 14px rgba(0,0,0,0.6)',
                        }}
                        className="inline-block px-[0.14em] py-[0.04em] font-black"
                      >
                        {word}
                      </span>
                    )
                  }
                  const isMetallic = textFinish === 'metallic_glow'
                  return (
                    <span
                      key={wIdx}
                      style={{
                        color: isHl && boxShape === 'none' ? hlSpec.bg : '#FFFFFF',
                        backgroundImage: isMetallic && !(isHl && boxShape === 'none')
                          ? 'linear-gradient(180deg, #FFFFFF 0%, #E2E8F0 58%, #94A3B8 100%)'
                          : undefined,
                        WebkitBackgroundClip: isMetallic && !(isHl && boxShape === 'none') ? 'text' : undefined,
                        WebkitTextFillColor: isMetallic && !(isHl && boxShape === 'none') ? 'transparent' : undefined,
                        filter: isMetallic
                          ? `drop-shadow(0 0 10px ${isHl ? hlSpec.glow : 'rgba(255,255,255,0.4)'}) drop-shadow(0 4px 8px rgba(0,0,0,0.9))`
                          : 'drop-shadow(0 4px 10px rgba(0,0,0,0.9))',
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
        </div>,
        'z-20'
      )}

      {/* LAYER 5: EARNED A->B ACCESSORIES (DRAGGABLE & RESIZABLE) */}
      {acc.circle && renderLayerFrame(
        'circle',
        cirRect,
        <svg viewBox="0 0 120 90" className="w-full h-full pointer-events-none" style={{ transform: `rotate(${cirRect.rot || -6}deg)` }}>
          <ellipse
            cx="60"
            cy="45"
            rx="50"
            ry="34"
            fill="none"
            stroke={focalType === 'document_quote' ? '#E62020' : '#FFFFFF'}
            strokeWidth="6"
            strokeLinecap="round"
          />
        </svg>,
        'z-25'
      )}

      {acc.arrow && renderLayerFrame(
        'arrow',
        arrRect,
        <svg
          viewBox="0 0 100 100"
          className="w-full h-full pointer-events-none drop-shadow-[0_3px_6px_rgba(0,0,0,0.8)]"
          style={{ transform: `rotate(${arrRect.rot || 0}deg) ${arrRect.flipX ? 'scaleX(-1)' : ''}` }}
        >
          <path d="M18 86 Q 54 62, 74 16" fill="none" stroke="#FFFFFF" strokeWidth="7.5" strokeLinecap="round" />
          <path d="M54 24 L 75 13 L 82 36" fill="none" stroke="#FFFFFF" strokeWidth="7.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>,
        'z-25'
      )}

      {acc.emoji && renderLayerFrame(
        'emoji',
        emoRect,
        <div className="w-full h-full flex items-center justify-center pointer-events-none" style={{ fontSize: 'clamp(18px, 6cqw, 58px)' }}>
          {acc.emoji}
        </div>,
        'z-25'
      )}

      {/* Subtle YouTube duration badge safe-zone reminder */}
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
            <Move className="h-3 w-3" /> Live Blueprint
          </span>
          {selectedLayer ? (
            <span className="text-[var(--ink)] font-medium capitalize">
              Selected: {selectedLayer} <span className="text-[var(--ink-muted)] font-normal">(drag to move · amber dot to resize)</span>
            </span>
          ) : (
            <span>Drag any item to reposition · drag amber corner to resize · AI will match this exact layout</span>
          )}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {selectedLayer === 'headshot' && (
            <button
              type="button"
              onClick={() => nudgeLayer('headshot', { flipX: !hsRect.flipX })}
              className="px-2 py-0.5 rounded border border-[var(--border)] text-[var(--ink-secondary)] hover:text-[var(--ink)] inline-flex items-center gap-1"
            >
              <FlipHorizontal2 className="h-3 w-3" /> Flip Face
            </button>
          )}
          {(selectedLayer === 'arrow' || selectedLayer === 'circle') && (
            <>
              <button
                type="button"
                onClick={() => nudgeLayer(selectedLayer, { rot: ((rects[selectedLayer]?.rot || 0) - 15) })}
                className="px-1.5 py-0.5 rounded border border-[var(--border)] text-[var(--ink-secondary)] hover:text-[var(--ink)]"
                title="Rotate left"
              >
                <RotateCcw className="h-3 w-3" />
              </button>
              <button
                type="button"
                onClick={() => nudgeLayer(selectedLayer, { rot: ((rects[selectedLayer]?.rot || 0) + 15) })}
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
            Reset Layout
          </button>
        </div>
      </div>
    </div>
  )
})
