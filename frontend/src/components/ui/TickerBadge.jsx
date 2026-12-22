import React, { useState } from 'react'
import { cn } from '@/lib/utils'
import { realTicker } from '@/lib/ticker'

// Official company / sector brand colors for instant visual scanning across Calendar & Board
const TICKER_BRANDS = {
  NVDA:  { bg: 'rgba(118,185,0,0.16)',   border: 'rgba(118,185,0,0.48)',   text: '#9BE12A', dot: '#76B900' },
  SOFI:  { bg: 'rgba(0,162,199,0.16)',   border: 'rgba(0,162,199,0.48)',   text: '#38D6F5', dot: '#00A2C7' },
  MU:    { bg: 'rgba(0,119,200,0.18)',   border: 'rgba(0,119,200,0.50)',   text: '#5CB8FF', dot: '#0077C8' },
  NBIS:  { bg: 'rgba(124,92,255,0.18)',  border: 'rgba(124,92,255,0.50)',  text: '#B39DFF', dot: '#7C5CFF' },
  RKLB:  { bg: 'rgba(225,29,72,0.16)',   border: 'rgba(225,29,72,0.48)',   text: '#FB7185', dot: '#E11D48' },
  TSLA:  { bg: 'rgba(227,25,55,0.16)',   border: 'rgba(227,25,55,0.48)',   text: '#FF6B7E', dot: '#E31937' },
  PLTR:  { bg: 'rgba(148,163,184,0.16)', border: 'rgba(148,163,184,0.45)', text: '#CBD5E1', dot: '#94A3B8' },
  AMD:   { bg: 'rgba(237,28,36,0.16)',   border: 'rgba(237,28,36,0.48)',   text: '#FF7075', dot: '#ED1C24' },
  MSFT:  { bg: 'rgba(0,164,239,0.16)',   border: 'rgba(0,164,239,0.48)',   text: '#56C8FF', dot: '#00A4EF' },
  AAPL:  { bg: 'rgba(161,161,170,0.16)', border: 'rgba(161,161,170,0.42)', text: '#E4E4E7', dot: '#A1A1AA' },
  GOOG:  { bg: 'rgba(66,133,244,0.16)',  border: 'rgba(66,133,244,0.48)',  text: '#7AB0FF', dot: '#4285F4' },
  GOOGL: { bg: 'rgba(66,133,244,0.16)',  border: 'rgba(66,133,244,0.48)',  text: '#7AB0FF', dot: '#4285F4' },
  AMZN:  { bg: 'rgba(255,153,0,0.16)',   border: 'rgba(255,153,0,0.48)',   text: '#FFB84D', dot: '#FF9900' },
  META:  { bg: 'rgba(6,104,225,0.18)',   border: 'rgba(6,104,225,0.50)',   text: '#68A9FF', dot: '#0668E1' },
  COIN:  { bg: 'rgba(0,82,255,0.18)',    border: 'rgba(0,82,255,0.50)',    text: '#6B9BFF', dot: '#0052FF' },
  BTC:   { bg: 'rgba(247,147,26,0.16)',  border: 'rgba(247,147,26,0.48)',  text: '#FFB34D', dot: '#F7931A' },
  CRYPTO:{ bg: 'rgba(247,147,26,0.16)',  border: 'rgba(247,147,26,0.48)',  text: '#FFB34D', dot: '#F7931A' },
  BMNR:  { bg: 'rgba(245,158,11,0.16)',  border: 'rgba(245,158,11,0.48)',  text: '#FCD34D', dot: '#F59E0B' },
  IREN:  { bg: 'rgba(16,185,129,0.16)',  border: 'rgba(16,185,129,0.48)',  text: '#34D399', dot: '#10B981' },
  CIFR:  { bg: 'rgba(16,185,129,0.16)',  border: 'rgba(16,185,129,0.48)',  text: '#34D399', dot: '#10B981' },
  HOOD:  { bg: 'rgba(0,200,5,0.16)',     border: 'rgba(0,200,5,0.48)',     text: '#4ADE80', dot: '#00C805' },
  AVGO:  { bg: 'rgba(204,9,47,0.16)',    border: 'rgba(204,9,47,0.48)',    text: '#FB7185', dot: '#CC092F' },
  TSM:   { bg: 'rgba(217,45,32,0.16)',   border: 'rgba(217,45,32,0.48)',   text: '#F87171', dot: '#D92D20' },
  ORCL:  { bg: 'rgba(248,0,0,0.16)',     border: 'rgba(248,0,0,0.46)',     text: '#FF7575', dot: '#F80000' },
  CRWD:  { bg: 'rgba(239,68,68,0.16)',   border: 'rgba(239,68,68,0.48)',   text: '#FCA5A5', dot: '#EF4444' },
  SMCI:  { bg: 'rgba(34,197,94,0.16)',   border: 'rgba(34,197,94,0.46)',   text: '#4ADE80', dot: '#22C55E' },
  ARM:   { bg: 'rgba(0,145,189,0.16)',   border: 'rgba(0,145,189,0.48)',   text: '#38BDF8', dot: '#0091BD' },
  NFLX:  { bg: 'rgba(229,9,20,0.16)',    border: 'rgba(229,9,20,0.48)',    text: '#F87171', dot: '#E50914' },
  SPY:   { bg: 'rgba(59,130,246,0.16)',  border: 'rgba(59,130,246,0.48)',  text: '#60A5FA', dot: '#3B82F6' },
  QQQ:   { bg: 'rgba(59,130,246,0.16)',  border: 'rgba(59,130,246,0.48)',  text: '#60A5FA', dot: '#3B82F6' },
  MACRO: { bg: 'rgba(59,130,246,0.16)',  border: 'rgba(59,130,246,0.48)',  text: '#60A5FA', dot: '#3B82F6' },
}

const FALLBACK_PALETTE = [
  { bg: 'rgba(56,189,248,0.15)',  border: 'rgba(56,189,248,0.42)',  text: '#7DD3FC', dot: '#38BDF8' },
  { bg: 'rgba(167,139,250,0.15)', border: 'rgba(167,139,250,0.42)', text: '#C4B5FD', dot: '#A78BFA' },
  { bg: 'rgba(52,211,153,0.15)',  border: 'rgba(52,211,153,0.42)',  text: '#6EE7B7', dot: '#34D399' },
  { bg: 'rgba(251,146,60,0.15)',  border: 'rgba(251,146,60,0.42)',  text: '#FDBA74', dot: '#FB923C' },
  { bg: 'rgba(244,114,182,0.15)', border: 'rgba(244,114,182,0.42)', text: '#F9A8D4', dot: '#F472B6' },
]

const NON_LOGO_TICKERS = new Set(['', 'VID', 'VIDEO', 'CRYPTO', 'MACRO', 'FED', 'MARKET', 'NEWS', 'NEW'])
// Module-level cache of failed logo lookups so we never retry 404s
const failedLogoCache = new Set()

export function getTickerBrand(ticker) {
  const sym = (ticker || 'VID').trim().toUpperCase()
  if (TICKER_BRANDS[sym]) return TICKER_BRANDS[sym]
  let h = 0
  for (let i = 0; i < sym.length; i++) h = (h * 31 + sym.charCodeAt(i)) >>> 0
  return FALLBACK_PALETTE[h % FALLBACK_PALETTE.length]
}

/**
 * Brand-colored ticker pill with real cached company logo (via /api/ticker-logo/<ticker>)
 * and clean brand-dot fallback for macro/sector/non-stock tickers.
 */
export function TickerBadge({
  ticker = 'VID',
  size = 'sm', // 'xs' (month chip) | 'sm' (calendar/board card) | 'md' (card header)
  showLogo = true,
  className,
}) {
  const sym = (ticker || 'VID').trim().toUpperCase()
  const brand = getTickerBrand(sym)
  const canTryLogo = showLogo && !NON_LOGO_TICKERS.has(sym) && !failedLogoCache.has(sym)
  const [logoFailed, setLogoFailed] = useState(!canTryLogo)
  if (!realTicker(ticker)) return <span className={cn('truncate text-[11px] text-[var(--ink-muted)]', className)}>No ticker</span>

  const iconSize = size === 'md' ? 'h-4 w-4' : size === 'xs' ? 'h-3 w-3' : 'h-3.5 w-3.5'
  const dotSize = size === 'md' ? 'h-2 w-2' : 'h-1.5 w-1.5'

  return (
    <span
      style={{
        backgroundColor: brand.bg,
        borderColor: brand.border,
        '--on-dark': brand.text,
        '--on-light': `color-mix(in srgb, ${brand.dot} 55%, black)`,
      }}
      className={cn(
        'inline-flex items-center gap-1 rounded-[5px] border text-[color:var(--on-light)] dark:text-[color:var(--on-dark)] font-mono-ui font-semibold leading-normal select-none min-w-0 max-w-full',
        size === 'md'
          ? 'h-6 px-1.5 text-[11px]'
          : size === 'xs'
            ? 'h-[17px] px-1 text-[9.5px]'
            : 'h-[20px] px-1.5 text-[10px]',
        className
      )}
    >
      {!logoFailed ? (
        <img
          src={`/api/ticker-logo/${encodeURIComponent(sym)}`}
          alt=""
          loading="lazy"
          onError={() => {
            failedLogoCache.add(sym)
            setLogoFailed(true)
          }}
          className={cn(iconSize, 'rounded-[3px] bg-white/95 object-contain p-[1px] shrink-0')}
        />
      ) : (
        <span
          style={{ backgroundColor: brand.dot }}
          className={cn(dotSize, 'rounded-full shrink-0')}
        />
      )}
      <span className="truncate">{sym}</span>
    </span>
  )
}
