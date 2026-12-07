import React from 'react'

/**
 * Shared high-craft visual prop & typography renderers for ClipCutter Thumbnail Lab.
 * Provides 100% WYSIWYG parity between the live 16:9 Composer preview (JSX/SVG)
 * and the exact 1280x720 offscreen HTML5 <canvas> exporter (for Direct Save & AI Blueprints).
 */

export const STAMP_OPTIONS = ['', 'TRAP', 'BUY?', 'EXPOSED', 'HIDDEN', 'CATALYST', 'WARNING']

export const SPARKLINE_RANGES = ['1mo', '3mo', '6mo', '1y']

export function resolveVerdictColor(verdictColor, palette) {
  if (verdictColor === 'green') return palette?.verdict_bull || '#14A44D'
  if (verdictColor === 'gold') return palette?.accent || '#E3AD5B'
  if (verdictColor === 'cyan') return '#0EA5E9'
  return palette?.verdict_box || '#E62020'
}

export function CanvasPropWidget({
  propType,
  sparkline,
  ticker,
  ticker2,
  wordmark1Uri,
  wordmark2Uri,
  statBadge,
  proofIdea,
  calendarMonth,
  foregroundUrl,
  palette,
  verdictHex,
}) {
  if (propType === 'none') return null

  if (propType === 'custom_image') {
    if (!foregroundUrl) {
      return (
        <div className="h-full w-full rounded-[10px] border border-dashed border-white/25 bg-black/35 flex flex-col items-center justify-center text-center px-3 pointer-events-none">
          <span className="text-[11px] font-semibold text-white/80">Slide / CEO Cutout Slot</span>
          <span className="text-[9.5px] text-white/50 mt-0.5">Pick a video slide or upload with 1-click Remove BG</span>
        </div>
      )
    }
    return (
      <img
        src={foregroundUrl}
        alt="Proof Ingredient"
        className="max-h-full max-w-full object-contain rounded-[8px] drop-shadow-[0_14px_28px_rgba(0,0,0,0.85)] pointer-events-none"
      />
    )
  }

  if (propType === 'live_chart') {
    const pts = sparkline?.points?.length >= 4 ? sparkline.points : [0.22, 0.28, 0.24, 0.36, 0.42, 0.38, 0.55, 0.62, 0.58, 0.78, 0.92]
    const isUp = (sparkline?.direction || 'up') === 'up'
    const lineCol = isUp ? '#2BE36F' : '#FF3B3B'
    const fillId = `sparkFill_${isUp ? 'up' : 'dn'}`
    const vw = 340
    const vh = 190
    const padL = 18
    const padR = 18
    const padT = 46
    const padB = 20
    const coords = pts.map((v, i) => {
      const x = padL + (i / Math.max(1, pts.length - 1)) * (vw - padL - padR)
      const y = padT + (1 - v) * (vh - padT - padB)
      return [x, y]
    })
    const poly = coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
    const area = `${padL},${vh - padB} ${poly} ${(vw - padR).toFixed(1)},${vh - padB}`
    const [lastX, lastY] = coords[coords.length - 1]
    const pctText = statBadge || sparkline?.pct_label || (isUp ? '+42.8%' : '-28.4%')

    return (
      <div
        className="relative h-full w-full rounded-[12px] overflow-hidden border border-white/15 shadow-[0_14px_34px_rgba(0,0,0,0.8)] pointer-events-none"
        style={{
          background: 'linear-gradient(155deg, rgba(7,15,34,0.94) 0%, rgba(3,8,20,0.96) 100%)',
          transform: 'rotate(-1.2deg)',
        }}
      >
        <svg viewBox={`0 0 ${vw} ${vh}`} className="h-full w-full" preserveAspectRatio="none">
          <defs>
            <linearGradient id={fillId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={lineCol} stopOpacity="0.38" />
              <stop offset="100%" stopColor={lineCol} stopOpacity="0.02" />
            </linearGradient>
          </defs>
          {[0.25, 0.5, 0.75].map((g) => (
            <line
              key={g}
              x1={padL}
              y1={padT + g * (vh - padT - padB)}
              x2={vw - padR}
              y2={padT + g * (vh - padT - padB)}
              stroke="rgba(255,255,255,0.08)"
              strokeDasharray="4 4"
            />
          ))}
          <polygon points={area} fill={`url(#${fillId})`} />
          <polyline
            points={poly}
            fill="none"
            stroke={lineCol}
            strokeWidth="5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <circle cx={lastX} cy={lastY} r="10" fill={lineCol} opacity="0.28" />
          <circle cx={lastX} cy={lastY} r="5" fill="#FFFFFF" stroke={lineCol} strokeWidth="3" />
        </svg>
        <div className="absolute top-2 left-2.5 right-2.5 flex items-center justify-between gap-2">
          <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] font-bold tracking-wider text-white/90 uppercase">
            {ticker || 'STOCK'} · {(sparkline?.range || '6mo').toUpperCase()}
          </span>
          <span
            className="rounded px-2 py-0.5 font-black text-[12px] tracking-tight shadow"
            style={{ backgroundColor: lineCol, color: isUp ? '#05150C' : '#FFFFFF' }}
          >
            {pctText}
          </span>
        </div>
      </div>
    )
  }

  if (propType === 'calendar') {
    const month = (calendarMonth || 'DECEMBER').toUpperCase()
    const badge = statBadge || '$35B'
    return (
      <div
        className="relative h-full w-full flex items-center justify-center pointer-events-none"
        style={{ transform: 'rotate(-3deg)' }}
      >
        <div className="relative w-[88%] h-[92%] rounded-[14px] overflow-hidden bg-[#F4EFE4] shadow-[0_18px_38px_rgba(0,0,0,0.85)] border border-white/30 flex flex-col">
          {/* Calendar Header */}
          <div
            className="h-[26%] flex items-center justify-center relative"
            style={{ background: `linear-gradient(180deg, ${palette?.bg_center || '#0E2A6E'}, ${palette?.bg_deep || '#07143A'})` }}
          >
            <span className="h-3.5 w-2 rounded-full bg-zinc-300 shadow absolute top-1 left-[22%]" />
            <span className="h-3.5 w-2 rounded-full bg-zinc-300 shadow absolute top-1 right-[22%]" />
            <span className="text-white font-black tracking-[0.14em] text-[13px]">{month}</span>
          </div>
          {/* Grid */}
          <div className="flex-1 grid grid-cols-5 grid-rows-4 gap-1 p-2 relative">
            {Array.from({ length: 20 }).map((_, idx) => (
              <div key={idx} className="rounded-[3px] bg-black/[0.06] flex items-center justify-center">
                <span className="h-1 w-3 rounded-full bg-black/15" />
              </div>
            ))}
            {/* Red Circled Catalyst Stat */}
            <div className="absolute right-[10%] bottom-[12%] px-3 py-1.5 rounded-full border-[4px] border-[#E62020] bg-[#F4EFE4] shadow-md flex items-center justify-center">
              <span className="font-black text-[#090D16] tracking-tight leading-none" style={{ fontSize: 'clamp(16px, 2.2vw, 30px)' }}>
                {badge}
              </span>
            </div>
            {/* Curved White/Red Arrow */}
            <svg viewBox="0 0 100 60" className="absolute left-[14%] bottom-[-4%] w-[44%] h-[42%] drop-shadow-[0_3px_6px_rgba(0,0,0,0.6)]">
              <path d="M8 52 Q 36 44, 62 16" fill="none" stroke="#FFFFFF" strokeWidth="7" strokeLinecap="round" />
              <path d="M8 52 Q 36 44, 62 16" fill="none" stroke="#E62020" strokeWidth="3.5" strokeLinecap="round" />
              <polygon points="69,9 51,14 63,26" fill="#FFFFFF" stroke="#E62020" strokeWidth="1.5" />
            </svg>
          </div>
        </div>
      </div>
    )
  }

  if (propType === 'sec_filing') {
    const headline = (proofIdea || statBadge || '$35B BUYBACK AUTHORIZED').toUpperCase()
    return (
      <div
        className="relative h-full w-full flex items-center justify-center pointer-events-none"
        style={{ transform: 'rotate(-2.2deg)' }}
      >
        <div className="w-[94%] h-[90%] rounded-[10px] bg-[#F8FAFC] text-[#0F172A] shadow-[0_18px_36px_rgba(0,0,0,0.85)] border border-white/40 p-3 flex flex-col justify-between overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-300 pb-1.5">
            <span className="rounded bg-[#E62020] px-1.5 py-0.5 text-[9px] font-black tracking-wider text-white uppercase">
              SEC FORM 10-K
            </span>
            <span className="text-[9.5px] font-mono font-bold text-slate-500">{ticker || 'FILING'} · ITEM 7</span>
          </div>
          <div className="space-y-1.5 my-1">
            <div className="h-2 w-[88%] rounded bg-slate-300/80" />
            <div className="rounded-[4px] bg-[#FEF08A] px-2 py-1 border-l-4 border-[#E62020]">
              <div className="font-black text-[#090D16] leading-tight tracking-tight" style={{ fontSize: 'clamp(12px, 1.55vw, 20px)' }}>
                {headline}
              </div>
            </div>
            <div className="h-2 w-[74%] rounded bg-slate-300/70" />
            <div className="h-2 w-[62%] rounded bg-slate-200/80" />
          </div>
          <div className="text-[8.5px] font-mono text-slate-400 uppercase tracking-wider">
            EDGAR VERIFIED · INSTITUTIONAL SUMMARY
          </div>
        </div>
      </div>
    )
  }

  if (propType === 'stat_hero') {
    const bigVal = statBadge || '$35B'
    const sub = (proofIdea || 'CATALYST').toUpperCase().slice(0, 26)
    return (
      <div className="relative h-full w-full flex flex-col items-start justify-center pointer-events-none px-1">
        <div
          className="font-black leading-[0.88] tracking-tight"
          style={{
            fontFamily: 'Anton, Montserrat, Impact, sans-serif',
            fontSize: 'clamp(44px, 7.6vw, 114px)',
            color: palette?.accent_bright || palette?.accent || '#F3CC7E',
            textShadow: '0 8px 26px rgba(0,0,0,0.92), 0 0 28px rgba(227,173,91,0.35)',
          }}
        >
          {bigVal}
        </div>
        {sub && (
          <div
            className="mt-1 rounded px-2 py-0.5 text-[10px] font-extrabold tracking-[0.14em] uppercase"
            style={{ backgroundColor: 'rgba(255,255,255,0.12)', color: '#F8FAFC' }}
          >
            {sub}
          </div>
        )}
      </div>
    )
  }

  if (propType === 'versus_card') {
    return (
      <div className="relative h-full w-full flex items-center justify-between gap-2 pointer-events-none px-1">
        <div className="flex-1 h-[84%] rounded-[11px] border border-white/20 bg-black/60 backdrop-blur-sm flex flex-col items-center justify-center p-2.5 shadow-xl">
          {wordmark1Uri ? (
            <img src={wordmark1Uri} alt={ticker} className="max-h-[64%] max-w-[92%] object-contain" />
          ) : (
            <span className="font-black text-white text-[22px]">{ticker || 'NVDA'}</span>
          )}
        </div>
        <div
          className="shrink-0 h-10 w-10 rounded-full flex items-center justify-center font-black text-[14px] text-white shadow-[0_0_24px_rgba(230,32,32,0.85)] border-2 border-white/80 z-10"
          style={{ backgroundColor: verdictHex || '#E62020' }}
        >
          VS
        </div>
        <div className="flex-1 h-[84%] rounded-[11px] border border-white/20 bg-black/60 backdrop-blur-sm flex flex-col items-center justify-center p-2.5 shadow-xl">
          {wordmark2Uri ? (
            <img src={wordmark2Uri} alt={ticker2} className="max-h-[64%] max-w-[92%] object-contain" />
          ) : (
            <span className="font-black text-white text-[22px]">{ticker2 || 'AMD'}</span>
          )}
        </div>
      </div>
    )
  }

  return null
}

export function CanvasHeadline({ line1, line2, textStyle, verdictHex, verdictColor, palette }) {
  const styleId = textStyle || 'skewed_slab'

  if (styleId === 'institutional_gold') {
    return (
      <div className="flex flex-col items-start gap-0.5 pointer-events-none">
        {line1 && (
          <div
            className="font-black uppercase leading-[0.92] tracking-tight text-white"
            style={{
              fontFamily: 'Montserrat, Impact, sans-serif',
              fontSize: 'clamp(22px, 3.6vw, 52px)',
              textShadow: '0 4px 16px rgba(0,0,0,0.92)',
            }}
          >
            {line1}
          </div>
        )}
        {line2 && (
          <div
            className="font-black uppercase leading-[0.92] tracking-tight"
            style={{
              fontFamily: 'Montserrat, Impact, sans-serif',
              fontSize: 'clamp(26px, 4.3vw, 62px)',
              color: palette?.accent_bright || '#F3CC7E',
              textShadow: '0 5px 18px rgba(0,0,0,0.95)',
            }}
          >
            {line2}
          </div>
        )}
        <div className="mt-1 h-[4px] w-[62%] rounded-full" style={{ backgroundColor: palette?.accent || '#E3AD5B' }} />
      </div>
    )
  }

  if (styleId === 'outlined_giant') {
    return (
      <div className="flex flex-col items-start gap-0.5 pointer-events-none">
        {line1 && (
          <div
            className="uppercase leading-[0.9] tracking-wide text-white"
            style={{
              fontFamily: 'Anton, Impact, sans-serif',
              fontSize: 'clamp(28px, 4.5vw, 66px)',
              WebkitTextStroke: '2px #050814',
              textShadow: '0 6px 18px rgba(0,0,0,0.95)',
            }}
          >
            {line1}
          </div>
        )}
        {line2 && (
          <div
            className="uppercase leading-[0.9] tracking-wide"
            style={{
              fontFamily: 'Anton, Impact, sans-serif',
              fontSize: 'clamp(32px, 5.2vw, 76px)',
              color: verdictHex,
              WebkitTextStroke: '2px #050814',
              textShadow: `0 6px 22px rgba(0,0,0,0.95), 0 0 24px ${verdictHex}66`,
            }}
          >
            {line2}
          </div>
        )}
      </div>
    )
  }

  if (styleId === 'breaking_tape') {
    return (
      <div className="flex flex-col items-start gap-1 pointer-events-none">
        {line1 && (
          <div
            className="px-2.5 py-0.5 font-black uppercase leading-none tracking-wider shadow-lg"
            style={{
              fontFamily: 'Oswald, Montserrat, sans-serif',
              backgroundColor: '#FACC15',
              color: '#090B10',
              fontSize: 'clamp(16px, 2.4vw, 34px)',
            }}
          >
            {line1}
          </div>
        )}
        {line2 && (
          <div
            className="px-3 py-1 font-black uppercase leading-[0.95] tracking-tight text-white shadow-xl border-l-4 border-[#FACC15]"
            style={{
              fontFamily: 'Anton, Impact, sans-serif',
              backgroundColor: verdictHex,
              fontSize: 'clamp(26px, 4.2vw, 60px)',
            }}
          >
            {line2}
          </div>
        )}
      </div>
    )
  }

  if (styleId === 'minimal_editorial') {
    return (
      <div className="flex flex-col items-start gap-0.5 pointer-events-none">
        {line1 && (
          <div
            className="font-extrabold uppercase leading-[0.95] tracking-[0.04em] text-white/95"
            style={{
              fontFamily: 'Montserrat, sans-serif',
              fontSize: 'clamp(20px, 3.2vw, 46px)',
              textShadow: '0 4px 14px rgba(0,0,0,0.9)',
            }}
          >
            {line1}
          </div>
        )}
        {line2 && (
          <div
            className="font-black uppercase leading-[0.95] tracking-tight text-white"
            style={{
              fontFamily: 'Montserrat, sans-serif',
              fontSize: 'clamp(28px, 4.5vw, 64px)',
              textShadow: '0 5px 18px rgba(0,0,0,0.95)',
            }}
          >
            {line2}
          </div>
        )}
      </div>
    )
  }

  // Default: Future Investing Skewed Slab
  return (
    <div className="flex flex-col items-start gap-1 pointer-events-none">
      {line1 && (
        <div
          className="font-black uppercase leading-[0.92] tracking-tight text-white"
          style={{
            fontFamily: 'Anton, Montserrat, Impact, sans-serif',
            fontSize: 'clamp(24px, 4vw, 58px)',
            textShadow: '0 4px 16px rgba(0,0,0,0.92)',
          }}
        >
          {line1}
        </div>
      )}
      {line2 && (
        <div
          className="inline-block px-3 py-1 font-black uppercase leading-[0.94] tracking-tight shadow-xl"
          style={{
            fontFamily: 'Anton, Montserrat, Impact, sans-serif',
            backgroundColor: verdictHex,
            color: verdictColor === 'gold' ? '#090B10' : '#FFFFFF',
            transform: 'skewX(-10deg) rotate(-1.5deg)',
            fontSize: 'clamp(28px, 4.4vw, 64px)',
          }}
        >
          {line2}
        </div>
      )}
    </div>
  )
}

export function CanvasStampAndArrow({ stampText, showArrow, verdictHex }) {
  return (
    <>
      {stampText && (
        <div
          className="pointer-events-none absolute top-3 left-[46%] -translate-x-1/2 rounded-[6px] border-[3px] px-2.5 py-0.5 font-black uppercase tracking-[0.12em] shadow-xl z-20"
          style={{
            borderColor: verdictHex,
            color: '#FFFFFF',
            backgroundColor: `${verdictHex}DD`,
            transform: 'rotate(-8deg)',
            fontSize: 'clamp(11px, 1.5vw, 18px)',
          }}
        >
          {stampText}
        </div>
      )}
      {showArrow && (
        <svg
          viewBox="0 0 140 80"
          className="pointer-events-none absolute left-[38%] top-[52%] w-[16%] h-[16%] drop-shadow-[0_6px_12px_rgba(0,0,0,0.85)] z-20"
        >
          <path d="M120 14 Q 68 8, 22 56" fill="none" stroke="#FFFFFF" strokeWidth="10" strokeLinecap="round" />
          <path d="M120 14 Q 68 8, 22 56" fill="none" stroke={verdictHex} strokeWidth="5.5" strokeLinecap="round" />
          <polygon points="10,66 36,60 20,42" fill="#FFFFFF" stroke={verdictHex} strokeWidth="2" />
        </svg>
      )}
    </>
  )
}

/* ==================== 1280x720 OFFSCREEN CANVAS EXPORTER HELPERS ==================== */

function roundRectPath(ctx, x, y, w, h, r) {
  const rr = Math.min(r, w / 2, h / 2)
  ctx.beginPath()
  ctx.moveTo(x + rr, y)
  ctx.arcTo(x + w, y, x + w, y + h, rr)
  ctx.arcTo(x + w, y + h, x, y + h, rr)
  ctx.arcTo(x, y + h, x, y, rr)
  ctx.arcTo(x, y, x + w, y, rr)
  ctx.closePath()
}

export async function drawPropOnCanvas(ctx, {
  propType,
  slot,
  W,
  H,
  sparkline,
  ticker,
  ticker2,
  wordmark1Img,
  wordmark2Img,
  foregroundImg,
  statBadge,
  proofIdea,
  calendarMonth,
  palette,
  verdictHex,
}) {
  if (!slot || propType === 'none') return
  const px = (slot.x / 100) * W
  const py = (slot.y / 100) * H
  const pw = (slot.w / 100) * W
  const ph = (slot.h / 100) * H

  if (propType === 'custom_image' && foregroundImg) {
    ctx.save()
    ctx.shadowColor = 'rgba(0,0,0,0.72)'
    ctx.shadowBlur = 28
    const scale = Math.min(pw / Math.max(1, foregroundImg.width), ph / Math.max(1, foregroundImg.height))
    const dw = foregroundImg.width * scale
    const dh = foregroundImg.height * scale
    ctx.drawImage(foregroundImg, px + (pw - dw) / 2, py + (ph - dh) / 2, dw, dh)
    ctx.restore()
    return
  }

  if (propType === 'live_chart') {
    const pts = sparkline?.points?.length >= 4 ? sparkline.points : [0.22, 0.28, 0.24, 0.36, 0.42, 0.38, 0.55, 0.62, 0.58, 0.78, 0.92]
    const isUp = (sparkline?.direction || 'up') === 'up'
    const lineCol = isUp ? '#2BE36F' : '#FF3B3B'
    const pctText = statBadge || sparkline?.pct_label || (isUp ? '+42.8%' : '-28.4%')

    ctx.save()
    ctx.translate(px + pw / 2, py + ph / 2)
    ctx.rotate(-0.022)
    ctx.translate(-pw / 2, -ph / 2)
    ctx.shadowColor = 'rgba(0,0,0,0.75)'
    ctx.shadowBlur = 32
    roundRectPath(ctx, 0, 0, pw, ph, 18)
    const bgG = ctx.createLinearGradient(0, 0, pw, ph)
    bgG.addColorStop(0, 'rgba(7,15,34,0.95)')
    bgG.addColorStop(1, 'rgba(3,8,20,0.97)')
    ctx.fillStyle = bgG
    ctx.fill()
    ctx.shadowBlur = 0
    ctx.strokeStyle = 'rgba(255,255,255,0.18)'
    ctx.lineWidth = 2
    ctx.stroke()

    // Gridlines
    const padL = 24
    const padR = 24
    const padT = 64
    const padB = 26
    ctx.strokeStyle = 'rgba(255,255,255,0.09)'
    ctx.lineWidth = 1.5
    ctx.setLineDash([6, 6])
    for (const g of [0.25, 0.5, 0.75]) {
      const gy = padT + g * (ph - padT - padB)
      ctx.beginPath()
      ctx.moveTo(padL, gy)
      ctx.lineTo(pw - padR, gy)
      ctx.stroke()
    }
    ctx.setLineDash([])

    // Area + Line
    const coords = pts.map((v, i) => [
      padL + (i / Math.max(1, pts.length - 1)) * (pw - padL - padR),
      padT + (1 - v) * (ph - padT - padB),
    ])
    const areaG = ctx.createLinearGradient(0, padT, 0, ph - padB)
    areaG.addColorStop(0, isUp ? 'rgba(43,227,111,0.38)' : 'rgba(255,59,59,0.38)')
    areaG.addColorStop(1, 'rgba(0,0,0,0.02)')
    ctx.beginPath()
    ctx.moveTo(padL, ph - padB)
    coords.forEach(([x, y]) => ctx.lineTo(x, y))
    ctx.lineTo(pw - padR, ph - padB)
    ctx.closePath()
    ctx.fillStyle = areaG
    ctx.fill()

    ctx.beginPath()
    coords.forEach(([x, y], i) => (i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)))
    ctx.strokeStyle = lineCol
    ctx.lineWidth = 7
    ctx.lineCap = 'round'
    ctx.lineJoin = 'round'
    ctx.shadowColor = lineCol
    ctx.shadowBlur = 16
    ctx.stroke()
    ctx.shadowBlur = 0

    const [lx, ly] = coords[coords.length - 1]
    ctx.beginPath()
    ctx.arc(lx, ly, 9, 0, Math.PI * 2)
    ctx.fillStyle = '#FFFFFF'
    ctx.fill()
    ctx.lineWidth = 4
    ctx.strokeStyle = lineCol
    ctx.stroke()

    // Header tags
    ctx.font = '800 18px Montserrat, sans-serif'
    ctx.fillStyle = 'rgba(255,255,255,0.88)'
    ctx.fillText(`${ticker || 'STOCK'} · ${(sparkline?.range || '6mo').toUpperCase()}`, 22, 38)

    ctx.font = '900 24px Montserrat, sans-serif'
    const pm = ctx.measureText(pctText)
    const bw = pm.width + 24
    roundRectPath(ctx, pw - bw - 18, 14, bw, 34, 7)
    ctx.fillStyle = lineCol
    ctx.fill()
    ctx.fillStyle = isUp ? '#05150C' : '#FFFFFF'
    ctx.fillText(pctText, pw - bw - 6, 39)
    ctx.restore()
    return
  }

  if (propType === 'calendar') {
    const month = (calendarMonth || 'DECEMBER').toUpperCase()
    const badge = statBadge || '$35B'
    const cw = pw * 0.88
    const ch = ph * 0.92
    ctx.save()
    ctx.translate(px + pw / 2, py + ph / 2)
    ctx.rotate(-0.05)
    ctx.translate(-cw / 2, -ch / 2)

    ctx.shadowColor = 'rgba(0,0,0,0.82)'
    ctx.shadowBlur = 34
    roundRectPath(ctx, 0, 0, cw, ch, 22)
    ctx.fillStyle = '#F4EFE4'
    ctx.fill()
    ctx.shadowBlur = 0

    // Header
    const hh = ch * 0.26
    ctx.save()
    roundRectPath(ctx, 0, 0, cw, hh, 22)
    ctx.clip()
    const hg = ctx.createLinearGradient(0, 0, 0, hh)
    hg.addColorStop(0, palette?.bg_center || '#0E2A6E')
    hg.addColorStop(1, palette?.bg_deep || '#07143A')
    ctx.fillStyle = hg
    ctx.fillRect(0, 0, cw, hh)
    ctx.restore()

    ctx.font = '900 26px Montserrat, sans-serif'
    ctx.fillStyle = '#FFFFFF'
    ctx.textAlign = 'center'
    ctx.fillText(month, cw / 2, hh * 0.68)
    ctx.textAlign = 'left'

    // Grid cells
    const cols = 5
    const rows = 4
    const gp = 16
    const cellW = (cw - gp * 2 - (cols - 1) * 10) / cols
    const cellH = (ch - hh - gp * 2 - (rows - 1) * 10) / rows
    ctx.fillStyle = 'rgba(0,0,0,0.08)'
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        roundRectPath(ctx, gp + c * (cellW + 10), hh + gp + r * (cellH + 10), cellW, cellH, 6)
        ctx.fill()
      }
    }

    // Circled catalyst badge
    const bx = cw * 0.64
    const by = hh + (ch - hh) * 0.66
    ctx.save()
    ctx.beginPath()
    ctx.ellipse(bx, by, cw * 0.24, (ch - hh) * 0.22, -0.05, 0, Math.PI * 2)
    ctx.fillStyle = '#F4EFE4'
    ctx.fill()
    ctx.lineWidth = 8
    ctx.strokeStyle = '#E62020'
    ctx.stroke()
    ctx.font = '900 44px Montserrat, Impact, sans-serif'
    ctx.fillStyle = '#090D16'
    ctx.textAlign = 'center'
    ctx.fillText(badge, bx, by + 16)
    ctx.restore()
    ctx.restore()
    return
  }

  if (propType === 'sec_filing') {
    const headline = (proofIdea || statBadge || '$35B BUYBACK AUTHORIZED').toUpperCase()
    const cw = pw * 0.94
    const ch = ph * 0.9
    ctx.save()
    ctx.translate(px + pw / 2, py + ph / 2)
    ctx.rotate(-0.038)
    ctx.translate(-cw / 2, -ch / 2)
    ctx.shadowColor = 'rgba(0,0,0,0.82)'
    ctx.shadowBlur = 32
    roundRectPath(ctx, 0, 0, cw, ch, 16)
    ctx.fillStyle = '#F8FAFC'
    ctx.fill()
    ctx.shadowBlur = 0

    // Header pill
    roundRectPath(ctx, 20, 18, 146, 28, 6)
    ctx.fillStyle = '#E62020'
    ctx.fill()
    ctx.font = '900 15px Montserrat, sans-serif'
    ctx.fillStyle = '#FFFFFF'
    ctx.fillText('SEC FORM 10-K', 30, 37)

    // Highlight strip
    ctx.fillStyle = '#FEF08A'
    ctx.fillRect(20, ch * 0.36, cw - 40, ch * 0.32)
    ctx.fillStyle = '#E62020'
    ctx.fillRect(20, ch * 0.36, 8, ch * 0.32)

    ctx.font = '900 30px Montserrat, Impact, sans-serif'
    ctx.fillStyle = '#090D16'
    ctx.fillText(headline.slice(0, 26), 38, ch * 0.56)
    ctx.restore()
    return
  }

  if (propType === 'stat_hero') {
    const bigVal = statBadge || '$35B'
    ctx.save()
    ctx.font = '900 152px Anton, Montserrat, Impact, sans-serif'
    ctx.fillStyle = palette?.accent_bright || palette?.accent || '#F3CC7E'
    ctx.shadowColor = 'rgba(0,0,0,0.88)'
    ctx.shadowBlur = 28
    ctx.fillText(bigVal, px, py + Math.min(ph * 0.78, 155))
    ctx.restore()
    return
  }

  if (propType === 'versus_card') {
    const cardW = (pw - 26) / 2
    const cardH = ph * 0.84
    const cy = py + (ph - cardH) / 2
    const drawSide = (sx, img, fallbackTxt) => {
      ctx.save()
      roundRectPath(ctx, sx, cy, cardW, cardH, 16)
      ctx.fillStyle = 'rgba(6,12,26,0.78)'
      ctx.fill()
      ctx.strokeStyle = 'rgba(255,255,255,0.22)'
      ctx.lineWidth = 2
      ctx.stroke()
      if (img) {
        const sc = Math.min((cardW * 0.84) / Math.max(1, img.width), (cardH * 0.52) / Math.max(1, img.height))
        const dw = img.width * sc
        const dh = img.height * sc
        ctx.drawImage(img, sx + (cardW - dw) / 2, cy + (cardH - dh) / 2, dw, dh)
      } else {
        ctx.font = '900 38px Montserrat, sans-serif'
        ctx.fillStyle = '#FFFFFF'
        ctx.textAlign = 'center'
        ctx.fillText(fallbackTxt, sx + cardW / 2, cy + cardH / 2 + 12)
        ctx.textAlign = 'left'
      }
      ctx.restore()
    }
    drawSide(px, wordmark1Img, ticker || 'NVDA')
    drawSide(px + cardW + 26, wordmark2Img, ticker2 || 'AMD')

    // VS badge
    ctx.save()
    ctx.beginPath()
    ctx.arc(px + pw / 2, py + ph / 2, 34, 0, Math.PI * 2)
    ctx.fillStyle = verdictHex || '#E62020'
    ctx.shadowColor = verdictHex || '#E62020'
    ctx.shadowBlur = 24
    ctx.fill()
    ctx.lineWidth = 4
    ctx.strokeStyle = '#FFFFFF'
    ctx.stroke()
    ctx.font = '900 28px Montserrat, Impact, sans-serif'
    ctx.fillStyle = '#FFFFFF'
    ctx.textAlign = 'center'
    ctx.fillText('VS', px + pw / 2, py + ph / 2 + 10)
    ctx.restore()
  }
}

export function drawHeadlineOnCanvas(ctx, { line1, line2, slot, W, H, textStyle, verdictHex, verdictColor, palette }) {
  if (!slot) return
  const hx = (slot.x / 100) * W
  const hy = (slot.y / 100) * H
  const styleId = textStyle || 'skewed_slab'

  ctx.save()
  ctx.shadowColor = 'rgba(0,0,0,0.85)'
  ctx.shadowBlur = 20

  if (styleId === 'institutional_gold') {
    ctx.font = '900 84px Montserrat, Impact, sans-serif'
    if (line1) {
      ctx.fillStyle = '#FFFFFF'
      ctx.fillText(line1.toUpperCase(), hx, hy + 82)
    }
    if (line2) {
      ctx.font = '900 96px Montserrat, Impact, sans-serif'
      ctx.fillStyle = palette?.accent_bright || '#F3CC7E'
      ctx.fillText(line2.toUpperCase(), hx, hy + (line1 ? 176 : 94))
    }
    ctx.fillStyle = palette?.accent || '#E3AD5B'
    ctx.fillRect(hx, hy + (line1 ? 196 : 114), 320, 7)
  } else if (styleId === 'outlined_giant') {
    ctx.lineJoin = 'round'
    if (line1) {
      ctx.font = '900 104px Anton, Impact, sans-serif'
      ctx.lineWidth = 10
      ctx.strokeStyle = '#050814'
      ctx.strokeText(line1.toUpperCase(), hx, hy + 96)
      ctx.fillStyle = '#FFFFFF'
      ctx.fillText(line1.toUpperCase(), hx, hy + 96)
    }
    if (line2) {
      ctx.font = '900 116px Anton, Impact, sans-serif'
      ctx.lineWidth = 10
      ctx.strokeStyle = '#050814'
      const y2 = hy + (line1 ? 202 : 108)
      ctx.strokeText(line2.toUpperCase(), hx, y2)
      ctx.fillStyle = verdictHex
      ctx.fillText(line2.toUpperCase(), hx, y2)
    }
  } else if (styleId === 'breaking_tape') {
    if (line1) {
      ctx.font = '700 52px Oswald, Montserrat, sans-serif'
      const m1 = ctx.measureText(line1.toUpperCase())
      ctx.fillStyle = '#FACC15'
      ctx.fillRect(hx, hy + 10, m1.width + 32, 66)
      ctx.fillStyle = '#090B10'
      ctx.fillText(line1.toUpperCase(), hx + 16, hy + 61)
    }
    if (line2) {
      ctx.font = '900 96px Anton, Impact, sans-serif'
      const m2 = ctx.measureText(line2.toUpperCase())
      const y2 = hy + (line1 ? 86 : 14)
      ctx.fillStyle = verdictHex
      ctx.fillRect(hx, y2, m2.width + 44, 108)
      ctx.fillStyle = '#FACC15'
      ctx.fillRect(hx, y2, 10, 108)
      ctx.fillStyle = '#FFFFFF'
      ctx.fillText(line2.toUpperCase(), hx + 22, y2 + 88)
    }
  } else if (styleId === 'minimal_editorial') {
    if (line1) {
      ctx.font = '800 72px Montserrat, sans-serif'
      ctx.fillStyle = 'rgba(255,255,255,0.95)'
      ctx.fillText(line1.toUpperCase(), hx, hy + 72)
    }
    if (line2) {
      ctx.font = '900 100px Montserrat, sans-serif'
      ctx.fillStyle = '#FFFFFF'
      ctx.fillText(line2.toUpperCase(), hx, hy + (line1 ? 168 : 96))
    }
  } else {
    // Default Skewed Slab
    ctx.font = '900 92px Anton, Montserrat, Impact, sans-serif'
    if (line1) {
      ctx.fillStyle = '#FFFFFF'
      ctx.fillText(line1.toUpperCase(), hx, hy + 88)
    }
    if (line2) {
      const txt = line2.toUpperCase()
      const m = ctx.measureText(txt)
      const bx = hx - 8
      const by = hy + (line1 ? 104 : 16)
      const bw = m.width + 46
      const bh = 104
      ctx.save()
      ctx.transform(1, 0, -0.18, 1, 18, 0)
      ctx.fillStyle = verdictHex
      ctx.fillRect(bx, by, bw, bh)
      ctx.restore()
      ctx.fillStyle = verdictColor === 'gold' ? '#090B10' : '#FFFFFF'
      ctx.fillText(txt, hx + 14, by + 84)
    }
  }
  ctx.restore()
}

export function drawStampAndArrowOnCanvas(ctx, { stampText, showArrow, verdictHex, W, H }) {
  if (stampText) {
    ctx.save()
    ctx.translate(W * 0.46, H * 0.09)
    ctx.rotate(-0.14)
    ctx.font = '900 28px Montserrat, Impact, sans-serif'
    const m = ctx.measureText(stampText)
    const bw = m.width + 32
    roundRectPath(ctx, -bw / 2, -24, bw, 46, 8)
    ctx.fillStyle = verdictHex
    ctx.shadowColor = 'rgba(0,0,0,0.7)'
    ctx.shadowBlur = 16
    ctx.fill()
    ctx.lineWidth = 4
    ctx.strokeStyle = '#FFFFFF'
    ctx.stroke()
    ctx.fillStyle = '#FFFFFF'
    ctx.textAlign = 'center'
    ctx.fillText(stampText, 0, 9)
    ctx.restore()
  }
  if (showArrow) {
    ctx.save()
    ctx.translate(W * 0.38, H * 0.52)
    ctx.shadowColor = 'rgba(0,0,0,0.8)'
    ctx.shadowBlur = 14
    ctx.lineCap = 'round'
    ctx.beginPath()
    ctx.moveTo(165, 18)
    ctx.quadraticCurveTo(90, 10, 32, 74)
    ctx.strokeStyle = '#FFFFFF'
    ctx.lineWidth = 14
    ctx.stroke()
    ctx.strokeStyle = verdictHex
    ctx.lineWidth = 7
    ctx.stroke()
    ctx.beginPath()
    ctx.moveTo(16, 88)
    ctx.lineTo(50, 78)
    ctx.lineTo(28, 54)
    ctx.closePath()
    ctx.fillStyle = '#FFFFFF'
    ctx.fill()
    ctx.restore()
  }
}
