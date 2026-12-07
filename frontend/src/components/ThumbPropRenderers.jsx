import React from 'react'

/**
 * Shared 16-Component + 7-Typography-Style WYSIWYG renderer for ClipCutter Thumbnail Lab.
 * Modeled directly on Tevis's 13 Crisp Modern Winners + 7 Future Investing Benchmarks + 43-Page Teardown.
 * Keeps 100% parity between the live 16:9 Composer preview (JSX/SVG) and the 1280x720 offscreen <canvas> exporter.
 */

export const STAMP_OPTIONS = ['', 'TRAP', 'BUY?', 'EXPOSED', 'HIDDEN', 'CATALYST', 'WARNING']

export const SPARKLINE_RANGES = ['1mo', '3mo', '6mo', '1y']

export const CALLOUT_COLORS = {
  red: '#F61F1D',
  yellow: '#FACC15',
  white: '#FFFFFF',
  green: '#2BE36F',
  cyan: '#38BDF8',
}

export const CALLOUT_PRESETS = [
  { type: 'curved_arrow', label: 'Curved Arrow', defaultColor: 'red', w: 16, h: 20, rotation: 0 },
  { type: 'straight_arrow', label: 'Straight Arrow', defaultColor: 'green', w: 18, h: 12, rotation: -20 },
  { type: 'hand_oval', label: 'Circled Oval', defaultColor: 'white', w: 18, h: 18, rotation: -6 },
  { type: 'target_ring', label: 'Target Ring', defaultColor: 'yellow', w: 11, h: 19, rotation: 0 },
]

export function resolveVerdictColor(verdictColor, palette) {
  if (verdictColor === 'green') return '#2BE36F'
  if (verdictColor === 'gold') return palette?.accent_bright || palette?.accent || '#F3CC7E'
  if (verdictColor === 'cyan') return '#38BDF8'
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
  hideBuiltInCallouts = false,
}) {
  if (propType === 'none') return null

  if (propType === 'custom_image') {
    if (!foregroundUrl) {
      return (
        <div className="h-full w-full rounded-[10px] border border-dashed border-white/25 bg-black/35 flex flex-col items-center justify-center text-center px-3 pointer-events-none">
          <span className="text-[11px] font-semibold text-white/80">Slide / CEO Cutout Slot</span>
          <span className="text-[9.5px] text-white/50 mt-0.5">Pick a video slide or click Remove BG</span>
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

  /* 1. V-Bottom Dip Chart (BUY NOW +432% / NVIDIA BOTTOM?) */
  if (propType === 'v_dip_chart') {
    const badge = statBadge || ''
    return (
      <div className="relative h-full w-full rounded-[10px] overflow-hidden pointer-events-none">
        <svg viewBox="0 0 360 200" className="h-full w-full" preserveAspectRatio="none">
          {[40, 80, 120, 160].map((y) => (
            <line key={y} x1="0" y1={y} x2="360" y2={y} stroke="rgba(255,255,255,0.06)" strokeWidth="1" />
          ))}
          {/* Red falling leg */}
          <polyline
            points="10,42 42,68 62,56 96,102 118,88 152,146 174,166"
            fill="none"
            stroke="#FF3B30"
            strokeWidth="5.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          {/* Green rising rebound leg */}
          <polyline
            points="174,166 205,134 226,144 260,96 284,104 318,52 348,24"
            fill="none"
            stroke="#2BE36F"
            strokeWidth="6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <polygon points="354,18 336,20 349,35" fill="#2BE36F" />
          {/* Red hand-drawn oval + glowing white dot at exact bottom */}
          {!hideBuiltInCallouts && (
            <ellipse cx="174" cy="164" rx="44" ry="20" fill="none" stroke="#E62020" strokeWidth="4.5" transform="rotate(-6 174 164)" />
          )}
          <circle cx="174" cy="166" r="10" fill="#FFFFFF" opacity="0.28" />
          <circle cx="174" cy="166" r="5.5" fill="#FFFFFF" />
          {/* Curved red callout arrow pointing at the dip */}
          {!hideBuiltInCallouts && (
            <>
              <path d="M134 52 Q 168 88, 168 134" fill="none" stroke="#E62020" strokeWidth="6" strokeLinecap="round" />
              <polygon points="168,144 156,126 178,128" fill="#E62020" />
            </>
          )}
        </svg>
        {badge && (
          <span className="absolute top-2 right-2 rounded bg-[#2BE36F] px-2 py-0.5 font-black text-[12px] text-[#05140B] shadow">
            {badge}
          </span>
        )}
      </div>
    )
  }

  /* 2. Crash Cliff Drop (AI BREAKS CRYPTO) */
  if (propType === 'crash_cliff_chart') {
    return (
      <div className="relative h-full w-full rounded-[10px] overflow-hidden bg-[#060B15]/80 border border-white/10 pointer-events-none">
        <svg viewBox="0 0 360 200" className="h-full w-full" preserveAspectRatio="none">
          {[40, 80, 120, 160].map((y) => (
            <line key={y} x1="0" y1={y} x2="360" y2={y} stroke="rgba(255,255,255,0.07)" strokeWidth="1" />
          ))}
          {[60, 120, 180, 240, 300].map((x) => (
            <line key={x} x1={x} y1="0" x2={x} y2="200" stroke="rgba(255,255,255,0.06)" strokeWidth="1" />
          ))}
          <polyline
            points="10,148 45,112 72,126 112,86 146,102 184,56 216,74 252,38 286,44 304,24 316,174"
            fill="none"
            stroke="#FF2E2E"
            strokeWidth="5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <circle cx="316" cy="174" r="6" fill="#FF2E2E" />
          {!hideBuiltInCallouts && (
            <>
              {/* Tall crisp white oval around the cliff */}
              <ellipse cx="310" cy="100" rx="24" ry="82" fill="none" stroke="#FFFFFF" strokeWidth="4.5" />
              {/* Curved white arrow pointing into the oval */}
              <path d="M214 186 Q 240 132, 276 122" fill="none" stroke="#FFFFFF" strokeWidth="6" strokeLinecap="round" />
              <polygon points="286,120 268,110 272,132" fill="#FFFFFF" />
            </>
          )}
        </svg>
        {statBadge && (
          <span className="absolute top-2 left-2.5 rounded bg-[#E62020] px-2 py-0.5 font-black text-[11.5px] text-white shadow">
            {statBadge}
          </span>
        )}
      </div>
    )
  }

  /* 3. 200-DMA / Support Level Chart (NEBIUS 200 DAY MA / NOV 2024 LEVELS) */
  if (propType === 'support_level_chart') {
    const lbl = (proofIdea || statBadge || '200 DAY MA').toUpperCase().slice(0, 18)
    return (
      <div className="relative h-full w-full rounded-[10px] overflow-hidden bg-[#060C18]/75 border border-white/10 pointer-events-none">
        <svg viewBox="0 0 360 200" className="h-full w-full" preserveAspectRatio="none">
          {[40, 80, 120, 160].map((y) => (
            <line key={y} x1="0" y1={y} x2="360" y2={y} stroke="rgba(255,255,255,0.07)" strokeWidth="1" />
          ))}
          {/* Ascending support trendline */}
          <line x1="8" y1="178" x2="342" y2="112" stroke="#FACC15" strokeWidth="3.5" />
          {/* Jagged neon-green price line bouncing off support */}
          <polyline
            points="12,172 48,142 74,162 118,96 154,132 192,48 232,108 268,54 302,118 328,114"
            fill="none"
            stroke="#2BE36F"
            strokeWidth="4.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          {/* Circled touchpoints */}
          <circle cx="74" cy="162" r="10" fill="none" stroke="#FACC15" strokeWidth="3" />
          <circle cx="232" cy="128" r="10" fill="none" stroke="#FACC15" strokeWidth="3" />
          {!hideBuiltInCallouts && (
            <>
              <circle cx="328" cy="114" r="16" fill="none" stroke="#FACC15" strokeWidth="4.5" />
              {/* Curved yellow arrow to current touch */}
              <path d="M226 36 Q 312 36, 330 88" fill="none" stroke="#FACC15" strokeWidth="6" strokeLinecap="round" />
              <polygon points="332,98 318,82 340,80" fill="#FACC15" />
            </>
          )}
        </svg>
        <span className="absolute bottom-2.5 left-1/2 -translate-x-1/2 font-black text-[12px] tracking-wider text-[#FACC15] drop-shadow">
          {lbl}
        </span>
      </div>
    )
  }

  /* 4. Index Cutoff / Threshold Card (FORCE SELLING) */
  if (propType === 'cutoff_line_chart') {
    const lbl = (proofIdea || statBadge || 'INDEX CUTOFF').toUpperCase().slice(0, 20)
    return (
      <div className="relative h-full w-full rounded-[10px] overflow-hidden bg-[#08101C]/92 border border-white/20 shadow-xl pointer-events-none">
        <svg viewBox="0 0 360 190" className="h-full w-full" preserveAspectRatio="none">
          {[42, 84, 126, 168].map((y) => (
            <line key={y} x1="0" y1={y} x2="360" y2={y} stroke="rgba(255,255,255,0.07)" strokeWidth="1" />
          ))}
          {[60, 120, 180, 240, 300].map((x) => (
            <line key={x} x1={x} y1="0" x2={x} y2="190" stroke="rgba(255,255,255,0.06)" strokeWidth="1" />
          ))}
          {/* Thick dashed white threshold line */}
          <line x1="0" y1="68" x2="360" y2="68" stroke="#FFFFFF" strokeWidth="4.5" strokeDasharray="9 10" />
          {/* Red line hovering below cutoff */}
          <polyline
            points="10,164 46,144 82,152 124,124 162,138 206,118 248,136 292,126 326,112"
            fill="none"
            stroke="#FF3B30"
            strokeWidth="5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <circle cx="326" cy="112" r="6" fill="#FF3B30" />
          {!hideBuiltInCallouts && (
            <ellipse cx="312" cy="118" rx="36" ry="22" fill="none" stroke="#FFFFFF" strokeWidth="4.5" transform="rotate(-10 312 118)" />
          )}
        </svg>
        <div className="absolute top-2 inset-x-0 text-center font-black text-[15px] tracking-wider text-white uppercase drop-shadow">
          {lbl}
        </div>
      </div>
    )
  }

  /* 5. Dashed Projection Curve (HYPERSCALER CAPEX $1T -> $4T) */
  if (propType === 'projection_curve') {
    const peakLbl = statBadge || '$4T'
    const subLbl = (proofIdea || 'PROJECTION').toUpperCase().slice(0, 18)
    return (
      <div className="relative h-full w-full rounded-[10px] overflow-hidden bg-[#060D1B]/80 border border-white/10 pointer-events-none">
        <svg viewBox="0 0 360 200" className="h-full w-full" preserveAspectRatio="none">
          {[36, 74, 112, 150, 180].map((y) => (
            <line key={y} x1="36" y1={y} x2="348" y2={y} stroke="rgba(255,255,255,0.09)" strokeWidth="1" />
          ))}
          <line x1="36" y1="18" x2="36" y2="180" stroke="rgba(255,255,255,0.45)" strokeWidth="2" />
          <line x1="36" y1="180" x2="348" y2="180" stroke="rgba(255,255,255,0.45)" strokeWidth="2" />
          {/* Muted baseline alternatives */}
          <path d="M36 176 Q 190 165, 336 132" fill="none" stroke="rgba(255,255,255,0.22)" strokeWidth="2" />
          <path d="M36 176 Q 190 170, 336 146" fill="none" stroke="rgba(255,255,255,0.16)" strokeWidth="2" />
          {/* Solid blue historical */}
          <path d="M36 176 Q 115 170, 178 156" fill="none" stroke="#2E9BFF" strokeWidth="6" strokeLinecap="round" />
          {/* Dashed bright orange exponential projection */}
          <path d="M178 156 Q 262 128, 314 34" fill="none" stroke="#FF7A1A" strokeWidth="6" strokeDasharray="11 8" strokeLinecap="round" />
          <circle cx="178" cy="156" r="6" fill="#FFFFFF" stroke="#2E9BFF" strokeWidth="3.5" />
          <circle cx="314" cy="34" r="6" fill="#FFFFFF" stroke="#FF7A1A" strokeWidth="3.5" />
          {!hideBuiltInCallouts && (
            <>
              {/* Crisp white oval circling peak + curved white arrow */}
              <ellipse cx="308" cy="34" rx="34" ry="16" fill="none" stroke="#FFFFFF" strokeWidth="4.5" />
              <path d="M148 92 Q 194 28, 260 32" fill="none" stroke="#FFFFFF" strokeWidth="5" strokeLinecap="round" />
              <polygon points="270,32 252,22 254,42" fill="#FFFFFF" />
            </>
          )}
        </svg>
        <span className="absolute top-3 left-2 font-mono font-bold text-[10px] text-white/85">{peakLbl}</span>
        <span className="absolute top-[42%] left-[44%] font-black italic text-[12px] text-[#FF7A1A] tracking-wide drop-shadow">
          {subLbl}
        </span>
      </div>
    )
  }

  /* 6. Ascending Glowing Bar Chart (ANTHROPIC / Bloom Energy / ETH-BMNR) */
  if (propType === 'bar_growth_chart') {
    const barCol = verdictHex === '#2BE36F' ? '#2BE36F' : (verdictHex === '#E62020' ? '#22D3EE' : '#E07A4B')
    const heights = [12, 18, 25, 34, 52, 76, 94]
    return (
      <div className="relative h-full w-full rounded-[10px] overflow-hidden bg-black/55 border border-white/10 p-3 flex items-end gap-2 pointer-events-none">
        {heights.map((h, i) => (
          <div
            key={i}
            className="flex-1 rounded-t-[4px]"
            style={{
              height: `${h}%`,
              background: `linear-gradient(180deg, ${barCol}, ${barCol}55)`,
              boxShadow: i >= 5 ? `0 0 18px ${barCol}88` : 'none',
            }}
          />
        ))}
        {!hideBuiltInCallouts && (
          <svg viewBox="0 0 320 180" className="absolute inset-0 h-full w-full">
            <path d="M24 148 Q 160 124, 286 24" fill="none" stroke="#FF3B30" strokeWidth="6" strokeLinecap="round" />
            <polygon points="296,16 274,20 288,36" fill="#FF3B30" />
          </svg>
        )}
        {statBadge && (
          <span className="absolute top-2 left-2.5 rounded bg-black/80 border border-white/15 px-2 py-0.5 font-black text-[12px] text-white">
            {statBadge}
          </span>
        )}
      </div>
    )
  }

  /* 7. Scorecard / Checklist Card (7/11 CORRECT) */
  if (propType === 'scorecard_card') {
    const score = statBadge || '7/11'
    const rows = [
      { ok: true, w: '88%' },
      { ok: true, w: '78%' },
      { ok: true, w: '84%' },
      { ok: false, w: '66%' },
      { ok: true, w: '92%' },
    ]
    return (
      <div
        className="relative h-full w-full flex items-center justify-center pointer-events-none"
        style={{ transform: 'rotate(-2.5deg)' }}
      >
        <div className="w-[92%] h-[92%] rounded-[12px] bg-[#0B1222]/95 border border-white/20 shadow-[0_18px_36px_rgba(0,0,0,0.85)] p-3 flex flex-col justify-between">
          <div className="flex items-center justify-between border-b border-white/10 pb-1.5">
            <span className="text-[10px] font-black uppercase tracking-widest text-zinc-300">SCORECARD</span>
            <span className="rounded-full border-2 border-[#E3AD5B] bg-[#E3AD5B]/15 px-2.5 py-0.5 font-black text-[14px] text-[#F3CC7E]">
              {score}
            </span>
          </div>
          <div className="space-y-1.5 my-1">
            {rows.map((r, i) => (
              <div key={i} className="flex items-center gap-2">
                <span
                  className="h-4 w-4 rounded-full flex items-center justify-center text-[10px] font-black shrink-0"
                  style={{ backgroundColor: r.ok ? '#2BE36F' : '#E62020', color: r.ok ? '#05150C' : '#FFFFFF' }}
                >
                  {r.ok ? '✓' : '✕'}
                </span>
                <div className="flex-1 h-2.5 rounded-full bg-white/10 overflow-hidden">
                  <div
                    className="h-full rounded-full"
                    style={{ width: r.w, backgroundColor: r.ok ? '#2BE36F' : '#E62020' }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    )
  }

  /* 8. Multi-Drop Stat Cards (Future Investing -35% -58% -38% -52% DON'T WAIT) */
  if (propType === 'multi_drop_cards') {
    const rawItems = (proofIdea || '-35%,-58%,-38%,-52%').split(',').map((s) => s.trim()).filter(Boolean)
    const vals = rawItems.length >= 2 ? rawItems.slice(0, 4) : ['-35%', '-58%', '-38%', '-52%']
    return (
      <div className="relative h-full w-full grid grid-cols-2 gap-2.5 p-2 items-center pointer-events-none">
        {vals.map((v, i) => (
          <div
            key={i}
            className="rounded-[9px] border border-rose-500/45 bg-black/80 px-2.5 py-2 flex items-center justify-center gap-1.5 shadow-[0_10px_24px_rgba(0,0,0,0.85)]"
            style={{ transform: i % 2 === 0 ? 'rotate(-5deg)' : 'rotate(4deg)' }}
          >
            <span className="font-black text-white tracking-tight" style={{ fontSize: 'clamp(16px, 2.3vw, 30px)' }}>
              {v}
            </span>
            <span className="text-[#FF3B30] text-[14px] leading-none">▼</span>
          </div>
        ))}
      </div>
    )
  }

  /* 9. Blurred Brokerage Trade Log (BOUGHT THIS / SOLD THIS) */
  if (propType === 'blurred_trades') {
    return (
      <div className="relative h-full w-full rounded-[12px] bg-[#0B1220]/95 border border-white/15 p-3 flex flex-col justify-between shadow-2xl pointer-events-none">
        {[
          { label: 'BUY', col: '#76FF03', ring: true },
          { label: 'HOLD', col: '#38BDF8', ring: false },
          { label: 'SELL', col: '#FF3B30', ring: true },
        ].map((row, idx) => (
          <div key={idx} className="relative flex items-center justify-between border-b last:border-b-0 border-white/10 py-1.5">
            <div className="relative px-3 py-1">
              <div className="h-3.5 w-16 rounded bg-white/40 blur-[3px]" />
              {row.ring && (
                <div
                  className="absolute inset-0 rounded-full border-[3.5px]"
                  style={{ borderColor: row.col }}
                />
              )}
            </div>
            <div className="flex flex-col items-end gap-1">
              <div className="h-3 w-20 rounded blur-[3px]" style={{ backgroundColor: `${row.col}88` }} />
              <div className="h-2 w-14 rounded bg-white/25 blur-[2.5px]" />
            </div>
          </div>
        ))}
      </div>
    )
  }

  /* 10. My Position Card (BIG BET AMZN $100K+) */
  if (propType === 'position_card') {
    const amt = statBadge || '$100K+'
    const isBuy = verdictHex !== '#E62020'
    const c = isBuy ? '#2BE36F' : '#FF3B30'
    return (
      <div
        className="relative h-full w-full rounded-[12px] bg-[#0E131B]/95 p-3.5 flex flex-col justify-between shadow-2xl pointer-events-none"
        style={{ border: `2.5px solid ${c}` }}
      >
        <div className="flex items-center justify-between">
          <span className="text-[10px] font-bold tracking-widest text-zinc-400 uppercase">MY POSITION</span>
          <span
            className="rounded px-2 py-0.5 text-[10px] font-black uppercase"
            style={{ backgroundColor: c, color: isBuy ? '#05150C' : '#FFFFFF' }}
          >
            {isBuy ? 'BUYING' : 'SELLING'}
          </span>
        </div>
        <div className="flex items-baseline justify-between gap-2 my-1">
          <span className="font-black text-white tracking-tight" style={{ fontFamily: 'Anton, Impact, sans-serif', fontSize: 'clamp(22px, 3vw, 42px)' }}>
            {ticker || 'AMZN'}
          </span>
          <span className="font-black tracking-tight" style={{ fontFamily: 'Anton, Impact, sans-serif', fontSize: 'clamp(26px, 3.6vw, 48px)', color: c }}>
            {amt}
          </span>
        </div>
        <div className="h-1.5 w-full rounded-full overflow-hidden bg-white/10">
          <div className="h-full w-[78%] rounded-full" style={{ backgroundColor: c }} />
        </div>
      </div>
    )
  }

  /* 11. Live Yahoo Finance Stock Chart */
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
          <polyline points={poly} fill="none" stroke={lineCol} strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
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

  /* 12. Catalyst Calendar */
  if (propType === 'calendar') {
    const month = (calendarMonth || 'DECEMBER').toUpperCase()
    const badge = statBadge || '$35B'
    return (
      <div className="relative h-full w-full flex items-center justify-center pointer-events-none" style={{ transform: 'rotate(-3deg)' }}>
        <div className="relative w-[88%] h-[92%] rounded-[14px] overflow-hidden bg-[#F4EFE4] shadow-[0_18px_38px_rgba(0,0,0,0.85)] border border-white/30 flex flex-col">
          <div
            className="h-[26%] flex items-center justify-center relative"
            style={{ background: `linear-gradient(180deg, ${palette?.bg_center || '#0E2A6E'}, ${palette?.bg_deep || '#07143A'})` }}
          >
            <span className="h-3.5 w-2 rounded-full bg-zinc-300 shadow absolute top-1 left-[22%]" />
            <span className="h-3.5 w-2 rounded-full bg-zinc-300 shadow absolute top-1 right-[22%]" />
            <span className="text-white font-black tracking-[0.14em] text-[13px]">{month}</span>
          </div>
          <div className="flex-1 grid grid-cols-5 grid-rows-4 gap-1 p-2 relative">
            {Array.from({ length: 20 }).map((_, idx) => (
              <div key={idx} className="rounded-[3px] bg-black/[0.06] flex items-center justify-center">
                <span className="h-1 w-3 rounded-full bg-black/15" />
              </div>
            ))}
            <div className="absolute right-[10%] bottom-[12%] px-3 py-1.5 rounded-full border-[4px] border-[#E62020] bg-[#F4EFE4] shadow-md flex items-center justify-center">
              <span className="font-black text-[#090D16] tracking-tight leading-none" style={{ fontSize: 'clamp(16px, 2.2vw, 30px)' }}>
                {badge}
              </span>
            </div>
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

  /* 13. SEC / News Tear Card */
  if (propType === 'sec_filing') {
    const headline = (proofIdea || statBadge || '$35B BUYBACK AUTHORIZED').toUpperCase()
    return (
      <div className="relative h-full w-full flex items-center justify-center pointer-events-none" style={{ transform: 'rotate(-2.2deg)' }}>
        <div className="w-[94%] h-[90%] rounded-[10px] bg-[#F8FAFC] text-[#0F172A] shadow-[0_18px_36px_rgba(0,0,0,0.85)] border border-white/40 p-3 flex flex-col justify-between overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-300 pb-1.5">
            <span className="rounded bg-[#E62020] px-1.5 py-0.5 text-[9px] font-black tracking-wider text-white uppercase">
              SEC FORM 10-K
            </span>
            <span className="text-[9.5px] font-mono font-bold text-slate-500">{ticker || 'FILING'} · NEWS</span>
          </div>
          <div className="space-y-1.5 my-1">
            <div className="h-2 w-[88%] rounded bg-slate-300/80" />
            <div className="rounded-[4px] bg-[#FEF08A] px-2 py-1 border-l-4 border-[#E62020]">
              <div className="font-black text-[#090D16] leading-tight tracking-tight" style={{ fontSize: 'clamp(12px, 1.55vw, 20px)' }}>
                {headline}
              </div>
            </div>
            <div className="h-2 w-[74%] rounded bg-slate-300/70" />
          </div>
          <div className="text-[8.5px] font-mono text-slate-400 uppercase tracking-wider">VERIFIED FILING · SUMMARY</div>
        </div>
      </div>
    )
  }

  /* 14. Giant Stat Hero */
  if (propType === 'stat_hero') {
    const bigVal = statBadge || '+66%'
    const sub = (proofIdea || 'CATALYST').toUpperCase().slice(0, 26)
    return (
      <div className="relative h-full w-full flex flex-col items-start justify-center pointer-events-none px-1">
        <div
          className="font-black leading-[0.88] tracking-tight"
          style={{
            fontFamily: 'Anton, Montserrat, Impact, sans-serif',
            fontSize: 'clamp(44px, 7.6vw, 114px)',
            color: verdictHex || palette?.accent_bright || '#2BE36F',
            textShadow: '0 8px 26px rgba(0,0,0,0.92)',
          }}
        >
          {bigVal}
        </div>
        {sub && (
          <div className="mt-1 rounded px-2 py-0.5 text-[10px] font-extrabold tracking-[0.14em] uppercase bg-white/12 text-slate-100">
            {sub}
          </div>
        )}
      </div>
    )
  }

  /* 15. Dual Wordmark VS Matchup */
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

export function CanvasHeadline({ line1, line2, textStyle, verdictHex, verdictColor, palette, inline = false, slot = null }) {
  const styleId = textStyle || 'skewed_slab'
  // Compute dynamic horizontal & vertical scale from the dragged headline box so dragging wider/thinner/taller/shorter resizes text live!
  const baseW = styleId === 'word_behind_face' ? 96 : (inline ? 88 : 52)
  const baseH = styleId === 'word_behind_face' ? 50 : (inline ? 22 : 30)
  const sx = slot?.w ? Math.max(0.45, Math.min(2.2, slot.w / baseW)) : 1
  const sy = slot?.h ? Math.max(0.45, Math.min(2.2, slot.h / baseH)) : 1
  const scaleWrapStyle = (Math.abs(sx - 1) > 0.02 || Math.abs(sy - 1) > 0.02)
    ? {
        transform: `scale(${sx.toFixed(3)}, ${sy.toFixed(3)})`,
        transformOrigin: styleId === 'word_behind_face' || inline ? 'center top' : 'left top',
      }
    : undefined

  const wrap = (inner) => (
    <div style={scaleWrapStyle} className={styleId === 'word_behind_face' || inline ? 'w-full' : ''}>
      {inner}
    </div>
  )

  /* NEW: Massive Single Word Behind Centered Face (GAIN / PAIN / IT'S TIME) */
  if (styleId === 'word_behind_face') {
    const big = `${line1 || ''} ${line2 || ''}`.trim() || 'GAIN'
    return wrap(
      <div className="w-full flex items-center justify-center pointer-events-none">
        <div
          className="uppercase leading-[0.85] tracking-tight text-center select-none"
          style={{
            fontFamily: 'Anton, Impact, sans-serif',
            fontSize: 'clamp(74px, 13.5vw, 195px)',
            color: verdictColor === 'red' ? '#FF1E1E' : (verdictColor === 'green' ? '#FFFFFF' : '#FFFFFF'),
            textShadow: '0 10px 34px rgba(0,0,0,0.85)',
          }}
        >
          {big}
        </div>
      </div>
    )
  }

  /* NEW: Two-Tone Split — White Line 1 + Vivid Colored Line 2, ZERO Box (DEBT FEARS / OVER?, DON'T WAIT) */
  if (styleId === 'two_tone_split') {
    if (inline) {
      return wrap(
        <div className="flex flex-row items-baseline justify-center gap-2.5 flex-nowrap pointer-events-none">
          {line1 && (
            <span
              className="uppercase leading-[0.9] tracking-tight text-white whitespace-nowrap"
              style={{
                fontFamily: 'Anton, Montserrat, Impact, sans-serif',
                fontSize: 'clamp(32px, 5.2vw, 76px)',
                textShadow: '0 6px 20px rgba(0,0,0,0.95)',
              }}
            >
              {line1}
            </span>
          )}
          {line2 && (
            <span
              className="uppercase leading-[0.9] tracking-tight whitespace-nowrap"
              style={{
                fontFamily: 'Anton, Montserrat, Impact, sans-serif',
                fontSize: 'clamp(32px, 5.2vw, 76px)',
                color: verdictHex,
                textShadow: `0 6px 22px rgba(0,0,0,0.95), 0 0 24px ${verdictHex}55`,
              }}
            >
              {line2}
            </span>
          )}
        </div>
      )
    }
    return wrap(
      <div className="flex flex-col items-start gap-0.5 pointer-events-none">
        {line1 && (
          <div
            className="uppercase leading-[0.9] tracking-tight text-white"
            style={{
              fontFamily: 'Anton, Montserrat, Impact, sans-serif',
              fontSize: 'clamp(28px, 4.4vw, 66px)',
              textShadow: '0 5px 18px rgba(0,0,0,0.95)',
            }}
          >
            {line1}
          </div>
        )}
        {line2 && (
          <div
            className="uppercase leading-[0.9] tracking-tight"
            style={{
              fontFamily: 'Anton, Montserrat, Impact, sans-serif',
              fontSize: 'clamp(34px, 5.4vw, 82px)',
              color: verdictHex,
              textShadow: `0 6px 22px rgba(0,0,0,0.95), 0 0 24px ${verdictHex}55`,
            }}
          >
            {line2}
          </div>
        )}
      </div>
    )
  }

  if (styleId === 'institutional_gold') {
    return wrap(
      <div className="flex flex-col items-start gap-0.5 pointer-events-none">
        {line1 && (
          <div
            className="font-black uppercase leading-[0.92] tracking-tight text-white"
            style={{ fontFamily: 'Montserrat, Impact, sans-serif', fontSize: 'clamp(22px, 3.6vw, 52px)', textShadow: '0 4px 16px rgba(0,0,0,0.92)' }}
          >
            {line1}
          </div>
        )}
        {line2 && (
          <div
            className="font-black uppercase leading-[0.92] tracking-tight"
            style={{ fontFamily: 'Montserrat, Impact, sans-serif', fontSize: 'clamp(26px, 4.3vw, 62px)', color: palette?.accent_bright || '#F3CC7E', textShadow: '0 5px 18px rgba(0,0,0,0.95)' }}
          >
            {line2}
          </div>
        )}
        <div className="mt-1 h-[4px] w-[62%] rounded-full" style={{ backgroundColor: palette?.accent || '#E3AD5B' }} />
      </div>
    )
  }

  if (styleId === 'outlined_giant') {
    return wrap(
      <div className="flex flex-col items-start gap-0.5 pointer-events-none">
        {line1 && (
          <div
            className="uppercase leading-[0.9] tracking-wide text-white"
            style={{ fontFamily: 'Anton, Impact, sans-serif', fontSize: 'clamp(28px, 4.5vw, 66px)', WebkitTextStroke: '2px #050814', textShadow: '0 6px 18px rgba(0,0,0,0.95)' }}
          >
            {line1}
          </div>
        )}
        {line2 && (
          <div
            className="uppercase leading-[0.9] tracking-wide"
            style={{ fontFamily: 'Anton, Impact, sans-serif', fontSize: 'clamp(32px, 5.2vw, 76px)', color: verdictHex, WebkitTextStroke: '2px #050814', textShadow: `0 6px 22px rgba(0,0,0,0.95), 0 0 24px ${verdictHex}66` }}
          >
            {line2}
          </div>
        )}
      </div>
    )
  }

  if (styleId === 'breaking_tape') {
    return wrap(
      <div className="flex flex-col items-start gap-1 pointer-events-none">
        {line1 && (
          <div
            className="px-2.5 py-0.5 font-black uppercase leading-none tracking-wider shadow-lg"
            style={{ fontFamily: 'Oswald, Montserrat, sans-serif', backgroundColor: '#FACC15', color: '#090B10', fontSize: 'clamp(16px, 2.4vw, 34px)' }}
          >
            {line1}
          </div>
        )}
        {line2 && (
          <div
            className="px-3 py-1 font-black uppercase leading-[0.95] tracking-tight text-white shadow-xl border-l-4 border-[#FACC15]"
            style={{ fontFamily: 'Anton, Impact, sans-serif', backgroundColor: verdictHex, fontSize: 'clamp(26px, 4.2vw, 60px)' }}
          >
            {line2}
          </div>
        )}
      </div>
    )
  }

  if (styleId === 'minimal_editorial') {
    return wrap(
      <div className="flex flex-col items-start gap-0.5 pointer-events-none">
        {line1 && (
          <div
            className="uppercase leading-[0.9] tracking-tight text-white"
            style={{ fontFamily: 'Anton, Montserrat, sans-serif', fontSize: 'clamp(26px, 4.2vw, 62px)', textShadow: '0 5px 18px rgba(0,0,0,0.92)' }}
          >
            {line1}
          </div>
        )}
        {line2 && (
          <div
            className="uppercase leading-[0.9] tracking-tight text-white"
            style={{ fontFamily: 'Anton, Montserrat, sans-serif', fontSize: 'clamp(30px, 4.8vw, 70px)', textShadow: '0 5px 18px rgba(0,0,0,0.95)' }}
          >
            {line2}
          </div>
        )}
      </div>
    )
  }

  // Default: Skewed Slab (box ONLY on Line 2!)
  return wrap(
    <div className="flex flex-col items-start gap-1 pointer-events-none">
      {line1 && (
        <div
          className="font-black uppercase leading-[0.92] tracking-tight text-white"
          style={{ fontFamily: 'Anton, Montserrat, Impact, sans-serif', fontSize: 'clamp(24px, 4vw, 58px)', textShadow: '0 4px 16px rgba(0,0,0,0.92)' }}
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
            color: verdictColor === 'gold' || verdictColor === 'green' ? '#090B10' : '#FFFFFF',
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

export function CanvasCalloutItem({ callout }) {
  if (!callout) return null
  const hex = CALLOUT_COLORS[callout.color] || callout.color || '#F61F1D'
  const rot = Number(callout.rotation || 0)
  const flip = Boolean(callout.flipX)
  const transform = `rotate(${rot}deg)${flip ? ' scaleX(-1)' : ''}`

  if (callout.type === 'hand_oval') {
    return (
      <svg
        viewBox="0 0 200 120"
        preserveAspectRatio="none"
        className="h-full w-full pointer-events-none overflow-visible drop-shadow-[0_6px_14px_rgba(0,0,0,0.85)]"
        style={{ transform }}
      >
        {/* Subtle outer dark halo + crisp hand-drawn irregular oval */}
        <path
          d="M 18 62 C 14 22, 62 8, 108 10 C 164 12, 192 34, 188 64 C 184 98, 138 112, 92 110 C 40 108, 12 88, 22 54"
          fill="none"
          stroke="rgba(0,0,0,0.55)"
          strokeWidth="12"
          strokeLinecap="round"
        />
        <path
          d="M 18 62 C 14 22, 62 8, 108 10 C 164 12, 192 34, 188 64 C 184 98, 138 112, 92 110 C 40 108, 12 88, 22 54"
          fill="none"
          stroke={hex}
          strokeWidth="7.5"
          strokeLinecap="round"
        />
      </svg>
    )
  }

  if (callout.type === 'target_ring') {
    return (
      <svg
        viewBox="0 0 120 120"
        preserveAspectRatio="none"
        className="h-full w-full pointer-events-none overflow-visible drop-shadow-[0_6px_14px_rgba(0,0,0,0.85)]"
        style={{ transform }}
      >
        <ellipse cx="60" cy="60" rx="48" ry="48" fill={hex} fillOpacity="0.14" stroke={hex} strokeWidth="9" />
        <ellipse cx="60" cy="60" rx="10" ry="10" fill="#FFFFFF" />
      </svg>
    )
  }

  if (callout.type === 'straight_arrow') {
    return (
      <svg
        viewBox="0 0 180 80"
        preserveAspectRatio="none"
        className="h-full w-full pointer-events-none overflow-visible drop-shadow-[0_6px_14px_rgba(0,0,0,0.85)]"
        style={{ transform }}
      >
        <line x1="12" y1="40" x2="132" y2="40" stroke="rgba(0,0,0,0.55)" strokeWidth="18" strokeLinecap="round" />
        <line x1="12" y1="40" x2="132" y2="40" stroke={hex} strokeWidth="12" strokeLinecap="round" />
        <polygon points="172,40 120,12 132,40 120,68" fill={hex} stroke="rgba(0,0,0,0.45)" strokeWidth="2.5" strokeLinejoin="round" />
      </svg>
    )
  }

  // Default: curved_arrow (bold hand-drawn curved pointer arrow — BUY NOW / NEBIUS / CAPEX / SOFI)
  return (
    <svg
      viewBox="0 0 160 140"
      preserveAspectRatio="none"
      className="h-full w-full pointer-events-none overflow-visible drop-shadow-[0_6px_14px_rgba(0,0,0,0.85)]"
      style={{ transform }}
    >
      <path d="M 18 22 Q 110 18, 122 104" fill="none" stroke="rgba(0,0,0,0.55)" strokeWidth="17" strokeLinecap="round" />
      <path d="M 18 22 Q 110 18, 122 104" fill="none" stroke={hex} strokeWidth="11" strokeLinecap="round" />
      <polygon points="126,128 96,94 121,100 144,88" fill={hex} stroke="rgba(0,0,0,0.45)" strokeWidth="2.5" strokeLinejoin="round" />
    </svg>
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

  if (propType === 'v_dip_chart') {
    ctx.save()
    ctx.translate(px, py)
    const sx = pw / 360
    const sy = ph / 200
    const drawPts = (pts, col, lw) => {
      ctx.beginPath()
      pts.forEach(([x, y], i) => (i === 0 ? ctx.moveTo(x * sx, y * sy) : ctx.lineTo(x * sx, y * sy)))
      ctx.strokeStyle = col
      ctx.lineWidth = lw
      ctx.lineCap = 'round'
      ctx.lineJoin = 'round'
      ctx.stroke()
    }
    drawPts([[10, 42], [42, 68], [62, 56], [96, 102], [118, 88], [152, 146], [174, 166]], '#FF3B30', 8)
    drawPts([[174, 166], [205, 134], [226, 144], [260, 96], [284, 104], [318, 52], [348, 24]], '#2BE36F', 9)
    ctx.beginPath()
    ctx.ellipse(174 * sx, 164 * sy, 44 * sx, 20 * sy, -0.1, 0, Math.PI * 2)
    ctx.strokeStyle = '#E62020'
    ctx.lineWidth = 6
    ctx.stroke()
    ctx.beginPath()
    ctx.arc(174 * sx, 166 * sy, 9, 0, Math.PI * 2)
    ctx.fillStyle = '#FFFFFF'
    ctx.fill()
    ctx.restore()
    return
  }

  if (propType === 'crash_cliff_chart' || propType === 'support_level_chart' || propType === 'cutoff_line_chart' || propType === 'projection_curve') {
    ctx.save()
    roundRectPath(ctx, px, py, pw, ph, 14)
    ctx.fillStyle = 'rgba(6,11,21,0.88)'
    ctx.fill()
    ctx.strokeStyle = 'rgba(255,255,255,0.14)'
    ctx.lineWidth = 2
    ctx.stroke()
    const sx = pw / 360
    const sy = ph / 200
    ctx.translate(px, py)
    ctx.strokeStyle = 'rgba(255,255,255,0.07)'
    ctx.lineWidth = 1
    for (const gy of [40, 80, 120, 160]) {
      ctx.beginPath()
      ctx.moveTo(0, gy * sy)
      ctx.lineTo(pw, gy * sy)
      ctx.stroke()
    }
    if (propType === 'crash_cliff_chart') {
      ctx.beginPath()
      ;[[10, 148], [72, 126], [112, 86], [184, 56], [252, 38], [304, 24], [316, 174]].forEach(([x, y], i) => (i === 0 ? ctx.moveTo(x * sx, y * sy) : ctx.lineTo(x * sx, y * sy)))
      ctx.strokeStyle = '#FF2E2E'
      ctx.lineWidth = 7
      ctx.stroke()
      ctx.beginPath()
      ctx.ellipse(310 * sx, 100 * sy, 24 * sx, 82 * sy, 0, 0, Math.PI * 2)
      ctx.strokeStyle = '#FFFFFF'
      ctx.lineWidth = 6
      ctx.stroke()
    } else if (propType === 'support_level_chart') {
      ctx.beginPath()
      ctx.moveTo(8 * sx, 178 * sy)
      ctx.lineTo(342 * sx, 112 * sy)
      ctx.strokeStyle = '#FACC15'
      ctx.lineWidth = 5
      ctx.stroke()
      ctx.beginPath()
      ;[[12, 172], [48, 142], [74, 162], [118, 96], [192, 48], [232, 108], [268, 54], [328, 114]].forEach(([x, y], i) => (i === 0 ? ctx.moveTo(x * sx, y * sy) : ctx.lineTo(x * sx, y * sy)))
      ctx.strokeStyle = '#2BE36F'
      ctx.lineWidth = 6.5
      ctx.stroke()
      ctx.beginPath()
      ctx.arc(328 * sx, 114 * sy, 20, 0, Math.PI * 2)
      ctx.strokeStyle = '#FACC15'
      ctx.lineWidth = 6
      ctx.stroke()
    } else if (propType === 'cutoff_line_chart') {
      ctx.setLineDash([12, 12])
      ctx.beginPath()
      ctx.moveTo(0, 68 * sy)
      ctx.lineTo(pw, 68 * sy)
      ctx.strokeStyle = '#FFFFFF'
      ctx.lineWidth = 6
      ctx.stroke()
      ctx.setLineDash([])
      ctx.beginPath()
      ;[[10, 164], [82, 152], [124, 124], [206, 118], [292, 126], [326, 112]].forEach(([x, y], i) => (i === 0 ? ctx.moveTo(x * sx, y * sy) : ctx.lineTo(x * sx, y * sy)))
      ctx.strokeStyle = '#FF3B30'
      ctx.lineWidth = 7
      ctx.stroke()
      ctx.font = '900 24px Montserrat, sans-serif'
      ctx.fillStyle = '#FFFFFF'
      ctx.textAlign = 'center'
      ctx.fillText((proofIdea || statBadge || 'INDEX CUTOFF').toUpperCase(), pw / 2, 36)
      ctx.textAlign = 'left'
    } else {
      // projection_curve
      ctx.beginPath()
      ctx.moveTo(36 * sx, 176 * sy)
      ctx.quadraticCurveTo(115 * sx, 170 * sy, 178 * sx, 156 * sy)
      ctx.strokeStyle = '#2E9BFF'
      ctx.lineWidth = 8
      ctx.stroke()
      ctx.setLineDash([14, 10])
      ctx.beginPath()
      ctx.moveTo(178 * sx, 156 * sy)
      ctx.quadraticCurveTo(262 * sx, 128 * sy, 314 * sx, 34 * sy)
      ctx.strokeStyle = '#FF7A1A'
      ctx.lineWidth = 8
      ctx.stroke()
      ctx.setLineDash([])
      ctx.beginPath()
      ctx.ellipse(308 * sx, 34 * sy, 34 * sx, 16 * sy, 0, 0, Math.PI * 2)
      ctx.strokeStyle = '#FFFFFF'
      ctx.lineWidth = 6
      ctx.stroke()
    }
    ctx.restore()
    return
  }

  if (propType === 'bar_growth_chart') {
    const barCol = verdictHex === '#2BE36F' ? '#2BE36F' : (verdictHex === '#E62020' ? '#22D3EE' : '#E07A4B')
    const heights = [0.14, 0.2, 0.28, 0.38, 0.56, 0.78, 0.94]
    ctx.save()
    roundRectPath(ctx, px, py, pw, ph, 14)
    ctx.fillStyle = 'rgba(6,10,18,0.75)'
    ctx.fill()
    const pad = 20
    const gap = 12
    const bw = (pw - pad * 2 - gap * (heights.length - 1)) / heights.length
    heights.forEach((hf, i) => {
      const bh = (ph - pad * 2) * hf
      roundRectPath(ctx, px + pad + i * (bw + gap), py + ph - pad - bh, bw, bh, 6)
      ctx.fillStyle = barCol
      ctx.fill()
    })
    ctx.restore()
    return
  }

  if (propType === 'scorecard_card' || propType === 'multi_drop_cards' || propType === 'blurred_trades' || propType === 'position_card') {
    ctx.save()
    roundRectPath(ctx, px, py, pw, ph, 16)
    ctx.fillStyle = 'rgba(11,18,34,0.95)'
    ctx.fill()
    ctx.strokeStyle = propType === 'position_card' ? verdictHex : 'rgba(255,255,255,0.22)'
    ctx.lineWidth = 3
    ctx.stroke()
    ctx.font = '900 42px Anton, Montserrat, sans-serif'
    ctx.fillStyle = '#FFFFFF'
    const label = propType === 'scorecard_card'
      ? `SCORECARD  ${statBadge || '7/11'}`
      : propType === 'multi_drop_cards'
        ? (proofIdea || '-35%  -58%  -52%')
        : propType === 'blurred_trades'
          ? 'BOUGHT / SOLD TRADES'
          : `${ticker || 'AMZN'}  ${statBadge || '$100K+'}`
    ctx.fillText(label.slice(0, 24), px + 26, py + ph * 0.56)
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
    ctx.fillStyle = 'rgba(7,15,34,0.96)'
    ctx.fill()
    ctx.shadowBlur = 0
    ctx.strokeStyle = 'rgba(255,255,255,0.18)'
    ctx.lineWidth = 2
    ctx.stroke()
    const padL = 24
    const padR = 24
    const padT = 64
    const padB = 26
    const coords = pts.map((v, i) => [
      padL + (i / Math.max(1, pts.length - 1)) * (pw - padL - padR),
      padT + (1 - v) * (ph - padT - padB),
    ])
    ctx.beginPath()
    coords.forEach(([x, y], i) => (i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)))
    ctx.strokeStyle = lineCol
    ctx.lineWidth = 7
    ctx.lineCap = 'round'
    ctx.lineJoin = 'round'
    ctx.stroke()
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
    roundRectPath(ctx, 0, 0, cw, ch, 22)
    ctx.fillStyle = '#F4EFE4'
    ctx.fill()
    const hh = ch * 0.26
    roundRectPath(ctx, 0, 0, cw, hh, 22)
    ctx.fillStyle = palette?.bg_deep || '#07143A'
    ctx.fill()
    ctx.font = '900 26px Montserrat, sans-serif'
    ctx.fillStyle = '#FFFFFF'
    ctx.textAlign = 'center'
    ctx.fillText(month, cw / 2, hh * 0.68)
    ctx.beginPath()
    ctx.ellipse(cw * 0.64, hh + (ch - hh) * 0.66, cw * 0.24, (ch - hh) * 0.22, -0.05, 0, Math.PI * 2)
    ctx.lineWidth = 8
    ctx.strokeStyle = '#E62020'
    ctx.stroke()
    ctx.font = '900 44px Montserrat, Impact, sans-serif'
    ctx.fillStyle = '#090D16'
    ctx.fillText(badge, cw * 0.64, hh + (ch - hh) * 0.66 + 16)
    ctx.restore()
    return
  }

  if (propType === 'sec_filing') {
    const headline = (proofIdea || statBadge || '$35B BUYBACK AUTHORIZED').toUpperCase()
    ctx.save()
    roundRectPath(ctx, px, py, pw, ph, 16)
    ctx.fillStyle = '#F8FAFC'
    ctx.fill()
    ctx.fillStyle = '#FEF08A'
    ctx.fillRect(px + 20, py + ph * 0.36, pw - 40, ph * 0.32)
    ctx.font = '900 30px Montserrat, Impact, sans-serif'
    ctx.fillStyle = '#090D16'
    ctx.fillText(headline.slice(0, 26), px + 34, py + ph * 0.56)
    ctx.restore()
    return
  }

  if (propType === 'stat_hero') {
    ctx.save()
    ctx.font = '900 152px Anton, Montserrat, Impact, sans-serif'
    ctx.fillStyle = verdictHex || palette?.accent_bright || '#2BE36F'
    ctx.shadowColor = 'rgba(0,0,0,0.88)'
    ctx.shadowBlur = 28
    ctx.fillText(statBadge || '+66%', px, py + Math.min(ph * 0.78, 155))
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
        ctx.drawImage(img, sx + (cardW - img.width * sc) / 2, cy + (cardH - img.height * sc) / 2, img.width * sc, img.height * sc)
      } else {
        ctx.font = '900 38px Montserrat, sans-serif'
        ctx.fillStyle = '#FFFFFF'
        ctx.textAlign = 'center'
        ctx.fillText(fallbackTxt, sx + cardW / 2, cy + cardH / 2 + 12)
      }
      ctx.restore()
    }
    drawSide(px, wordmark1Img, ticker || 'NVDA')
    drawSide(px + cardW + 26, wordmark2Img, ticker2 || 'AMD')
    ctx.save()
    ctx.beginPath()
    ctx.arc(px + pw / 2, py + ph / 2, 34, 0, Math.PI * 2)
    ctx.fillStyle = verdictHex || '#E62020'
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
  const baseW = styleId === 'word_behind_face' ? 96 : 52
  const baseH = styleId === 'word_behind_face' ? 50 : 30
  const sx = slot.w ? Math.max(0.45, Math.min(2.2, slot.w / baseW)) : 1
  const sy = slot.h ? Math.max(0.45, Math.min(2.2, slot.h / baseH)) : 1

  ctx.save()
  ctx.shadowColor = 'rgba(0,0,0,0.85)'
  ctx.shadowBlur = 20

  if (styleId === 'word_behind_face') {
    const big = `${line1 || ''} ${line2 || ''}`.trim() || 'GAIN'
    ctx.translate(W / 2, hy + ((slot.h || 50) / 100) * H * 0.72)
    ctx.scale(sx, sy)
    ctx.font = '900 290px Anton, Impact, sans-serif'
    ctx.fillStyle = verdictColor === 'red' ? '#FF1E1E' : '#FFFFFF'
    ctx.textAlign = 'center'
    ctx.fillText(big.toUpperCase(), 0, 0)
    ctx.restore()
    return
  }

  // Apply independent horizontal & vertical scaling around headline top-left anchor!
  ctx.translate(hx, hy)
  ctx.scale(sx, sy)
  ctx.translate(-hx, -hy)

  if (styleId === 'two_tone_split') {
    if (line1) {
      ctx.font = '900 100px Anton, Montserrat, Impact, sans-serif'
      ctx.fillStyle = '#FFFFFF'
      ctx.fillText(line1.toUpperCase(), hx, hy + 94)
    }
    if (line2) {
      ctx.font = '900 124px Anton, Montserrat, Impact, sans-serif'
      ctx.fillStyle = verdictHex
      ctx.fillText(line2.toUpperCase(), hx, hy + (line1 ? 212 : 114))
    }
  } else if (styleId === 'institutional_gold') {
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
      ctx.font = '900 92px Anton, Montserrat, sans-serif'
      ctx.fillStyle = '#FFFFFF'
      ctx.fillText(line1.toUpperCase(), hx, hy + 86)
    }
    if (line2) {
      ctx.font = '900 108px Anton, Montserrat, sans-serif'
      ctx.fillStyle = '#FFFFFF'
      ctx.fillText(line2.toUpperCase(), hx, hy + (line1 ? 186 : 102))
    }
  } else {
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
      ctx.fillStyle = verdictColor === 'gold' || verdictColor === 'green' ? '#090B10' : '#FFFFFF'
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

export function drawCalloutsOnCanvas(ctx, { callouts = [], W, H }) {
  for (const co of callouts) {
    if (!co) continue
    const hex = CALLOUT_COLORS[co.color] || co.color || '#F61F1D'
    const cx = ((co.x + co.w / 2) / 100) * W
    const cy = ((co.y + co.h / 2) / 100) * H
    const cw = (co.w / 100) * W
    const ch = (co.h / 100) * H
    ctx.save()
    ctx.translate(cx, cy)
    if (co.rotation) ctx.rotate((Number(co.rotation) * Math.PI) / 180)
    if (co.flipX) ctx.scale(-1, 1)
    ctx.shadowColor = 'rgba(0,0,0,0.8)'
    ctx.shadowBlur = 16
    ctx.lineCap = 'round'
    ctx.lineJoin = 'round'

    if (co.type === 'hand_oval') {
      ctx.beginPath()
      ctx.ellipse(0, 0, Math.max(8, cw * 0.44), Math.max(8, ch * 0.44), 0, 0, Math.PI * 2)
      ctx.strokeStyle = 'rgba(0,0,0,0.55)'
      ctx.lineWidth = 14
      ctx.stroke()
      ctx.strokeStyle = hex
      ctx.lineWidth = 8.5
      ctx.stroke()
    } else if (co.type === 'target_ring') {
      ctx.beginPath()
      ctx.ellipse(0, 0, Math.max(8, cw * 0.4), Math.max(8, ch * 0.4), 0, 0, Math.PI * 2)
      ctx.fillStyle = `${hex}24`
      ctx.fill()
      ctx.strokeStyle = hex
      ctx.lineWidth = 10
      ctx.stroke()
      ctx.beginPath()
      ctx.arc(0, 0, 10, 0, Math.PI * 2)
      ctx.fillStyle = '#FFFFFF'
      ctx.fill()
    } else if (co.type === 'straight_arrow') {
      const x0 = -cw * 0.44
      const x1 = cw * 0.24
      ctx.beginPath()
      ctx.moveTo(x0, 0)
      ctx.lineTo(x1, 0)
      ctx.strokeStyle = 'rgba(0,0,0,0.55)'
      ctx.lineWidth = 18
      ctx.stroke()
      ctx.strokeStyle = hex
      ctx.lineWidth = 12
      ctx.stroke()
      ctx.beginPath()
      ctx.moveTo(cw * 0.46, 0)
      ctx.lineTo(cw * 0.16, -ch * 0.36)
      ctx.lineTo(cw * 0.24, 0)
      ctx.lineTo(cw * 0.16, ch * 0.36)
      ctx.closePath()
      ctx.fillStyle = hex
      ctx.fill()
    } else {
      // curved_arrow
      const sx = -cw * 0.4
      const sy = -ch * 0.34
      const cpx = cw * 0.2
      const cpy = -ch * 0.36
      const ex = cw * 0.26
      const ey = ch * 0.24
      ctx.beginPath()
      ctx.moveTo(sx, sy)
      ctx.quadraticCurveTo(cpx, cpy, ex, ey)
      ctx.strokeStyle = 'rgba(0,0,0,0.55)'
      ctx.lineWidth = 18
      ctx.stroke()
      ctx.strokeStyle = hex
      ctx.lineWidth = 11
      ctx.stroke()
      ctx.beginPath()
      ctx.moveTo(cw * 0.3, ch * 0.42)
      ctx.lineTo(cw * 0.08, ch * 0.18)
      ctx.lineTo(cw * 0.26, ch * 0.22)
      ctx.lineTo(cw * 0.4, ch * 0.14)
      ctx.closePath()
      ctx.fillStyle = hex
      ctx.fill()
    }
    ctx.restore()
  }
}
