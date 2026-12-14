import React, { useMemo } from 'react';
import { Easing, Img, interpolate, useCurrentFrame, useVideoConfig } from 'remotion';
import { useMotionTheme, withAlpha } from './theme';

const toF = (sec: number, fps: number) => Math.max(0, Math.round(sec * fps));

/* ── Context: Omit full-frame navy backdrop when rendering transparent floating cards ── */
export const ShortTransparentContext = React.createContext<boolean>(false);

/* ── Vertical Royal Navy & Brushed Gold Backdrop (Adapts to 1080x1920 & 1080x1100 Split) ── */
export const VerticalBackdrop: React.FC<{
  glowX?: number;
  glowY?: number;
  glowColor?: string;
  glowIntensity?: number;
}> = ({ glowX = 50, glowY = 22, glowColor, glowIntensity = 0.32 }) => {
  const isTransparent = React.useContext(ShortTransparentContext);
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const BRAND = useMotionTheme();
  if (isTransparent) return null;
  const accent = glowColor || BRAND.gold;
  const driftX = Math.sin(frame / 36) * 4;
  const driftY = Math.cos(frame / 44) * 3;

  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        background: `linear-gradient(168deg, ${BRAND.bgNavy} 0%, #040926 52%, ${BRAND.bgDeep} 100%)`,
        overflow: 'hidden',
      }}
    >
      {/* Crisp subtle architectural diagonal gold hairlines */}
      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', opacity: 0.16 }}
      >
        <line x1={-60} y1={height * 0.28} x2={width * 0.62} y2={-40} stroke={BRAND.gold} strokeWidth="1.5" />
        <line x1={-20} y1={height * 0.31} x2={width * 0.68} y2={0} stroke={BRAND.goldMuted} strokeWidth="1" />
        <line x1={width * 0.42} y1={height + 40} x2={width + 80} y2={height * 0.66} stroke={BRAND.gold} strokeWidth="1.5" />
        {/* Subtle faint editorial dot grid */}
        <defs>
          <pattern id="ccShortDots" width="36" height="36" patternUnits="userSpaceOnUse">
            <circle cx="2" cy="2" r="1.1" fill="rgba(227, 173, 91, 0.22)" />
          </pattern>
        </defs>
        <rect width={width} height={height} fill="url(#ccShortDots)" opacity="0.45" />
      </svg>

      {/* Primary radial spotlight */}
      <div
        style={{
          position: 'absolute',
          inset: -60,
          background: `radial-gradient(ellipse 82% 48% at ${glowX + driftX}% ${glowY + driftY}%, ${withAlpha(accent, glowIntensity)} 0%, ${withAlpha(accent, glowIntensity * 0.28)} 46%, transparent 78%)`,
        }}
      />

      {/* Edge contrast vignette */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background: 'radial-gradient(ellipse 96% 96% at 50% 42%, rgba(0,0,0,0) 52%, rgba(2,4,18,0.62) 100%)',
        }}
      />
    </div>
  );
};

/* ── Helper: Compact Ticker + Kicker Header Row ── */
const ShortHeaderBar: React.FC<{
  kicker?: string;
  ticker?: string;
  badge?: string;
  accent: string;
  delaySec?: number;
}> = ({ kicker, ticker, badge, accent, delaySec = 0 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const BRAND = useMotionTheme();
  const p = BRAND.spring({ frame: frame - toF(delaySec, fps), fps, config: { damping: 16, stiffness: 170 } });
  const cleanTk = String(ticker || '').replace(/^\$/, '').toUpperCase();

  return (
    <div
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 14,
        width: '100%',
        transform: `translateY(${interpolate(p, [0, 1], [-18, 0])}px)`,
        opacity: interpolate(p, [0, 0.4, 1], [0, 0.92, 1]),
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, minWidth: 0 }}>
        {cleanTk ? (
          <span
            style={{
              padding: '8px 18px',
              borderRadius: 12,
              background: withAlpha(accent, 0.18),
              border: `2px solid ${withAlpha(accent, 0.72)}`,
              fontFamily: BRAND.fontMono,
              fontSize: 26,
              fontWeight: 900,
              color: accent,
              letterSpacing: '0.04em',
              boxShadow: `0 0 22px ${withAlpha(accent, 0.25)}`,
              flexShrink: 0,
            }}
          >
            ${cleanTk}
          </span>
        ) : null}
        {kicker ? (
          <span
            style={{
              fontFamily: BRAND.fontMono,
              fontSize: 21,
              fontWeight: 800,
              color: BRAND.goldBright,
              letterSpacing: '0.12em',
              textTransform: 'uppercase',
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
            }}
          >
            {kicker}
          </span>
        ) : null}
      </div>

      {badge ? (
        <span
          style={{
            padding: '7px 16px',
            borderRadius: 999,
            background: withAlpha(accent, 0.18),
            border: `1.5px solid ${withAlpha(accent, 0.65)}`,
            fontFamily: BRAND.fontMono,
            fontSize: 20,
            fontWeight: 800,
            color: accent,
            flexShrink: 0,
          }}
        >
          {badge}
        </span>
      ) : null}
    </div>
  );
};

/* ── 1. SHORT HOOK BANNER (Transparent Top Safe-Zone Context Header) ── */
export const ShortHookBannerTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps, width, durationInFrames } = useVideoConfig();
  const BRAND = useMotionTheme();

  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const kicker = String(props.kicker || 'MARKET BREAKDOWN').toUpperCase();
  const headline = String(props.headline || 'WHY WALL STREET IS WRONG');
  const subline = String(props.subline || '');
  const badge = String(props.badge || '');
  const sentiment = String(props.sentiment || 'gold').toLowerCase();
  const accent =
    sentiment === 'bullish' ? BRAND.bullish : sentiment === 'bearish' ? BRAND.bearish : BRAND.goldBright;

  const enterSec = Number(props.enterSec ?? 0);
  const exitSec = props.exitSec !== undefined ? Number(props.exitSec) : durationInFrames / fps;
  const topY = Number(props.topY ?? 148);

  const fStart = toF(enterSec, fps);
  const fEnd = Math.min(durationInFrames, toF(exitSec, fps));
  if (frame < fStart || frame > fEnd + 10) {
    return null;
  }

  const enter = BRAND.spring({ frame: frame - fStart, fps, config: { damping: 15, stiffness: 185, mass: 0.85 } });
  const exitP =
    fEnd < durationInFrames - 2
      ? interpolate(frame, [fEnd - 8, fEnd + 4], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
      : 1;

  const yOffset = interpolate(enter, [0, 1], [-46, 0]) + interpolate(exitP, [0, 1], [-28, 0]);
  const opacity = interpolate(enter, [0, 0.35, 1], [0, 0.96, 1]) * exitP;

  return (
    <div
      style={{
        position: 'absolute',
        left: 56,
        right: 56,
        top: topY,
        display: 'flex',
        justifyContent: 'center',
        pointerEvents: 'none',
        transform: `translateY(${yOffset}px) scale(${interpolate(enter, [0, 1], [0.94, 1])})`,
        opacity,
      }}
    >
      <div
        style={{
          width: Math.min(968, width - 112),
          borderRadius: 24,
          background: `linear-gradient(135deg, rgba(6, 12, 42, 0.94) 0%, rgba(12, 20, 58, 0.92) 100%)`,
          border: `2px solid ${withAlpha(accent, 0.72)}`,
          boxShadow: `0 24px 54px rgba(2, 4, 18, 0.78), 0 0 36px ${withAlpha(accent, 0.22)}, inset 0 1px 0 rgba(255,255,255,0.16)`,
          padding: '20px 28px',
          display: 'flex',
          flexDirection: 'column',
          gap: 10,
          overflow: 'hidden',
          position: 'relative',
        }}
      >
        {/* Top brushed gold highlight bar */}
        <div
          style={{
            position: 'absolute',
            left: 0,
            right: 0,
            top: 0,
            height: 4,
            background: `linear-gradient(90deg, ${BRAND.goldBright}, ${accent}, transparent)`,
          }}
        />

        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            {ticker ? (
              <span
                style={{
                  padding: '4px 13px',
                  borderRadius: 9,
                  background: accent,
                  color: '#050B2F',
                  fontFamily: BRAND.fontMono,
                  fontSize: 21,
                  fontWeight: 900,
                  letterSpacing: '0.03em',
                }}
              >
                ${ticker}
              </span>
            ) : null}
            <span
              style={{
                fontFamily: BRAND.fontMono,
                fontSize: 18,
                fontWeight: 800,
                color: BRAND.goldBright,
                letterSpacing: '0.12em',
              }}
            >
              {kicker}
            </span>
          </div>
          {badge ? (
            <span
              style={{
                padding: '4px 12px',
                borderRadius: 8,
                background: withAlpha(accent, 0.18),
                border: `1.5px solid ${withAlpha(accent, 0.6)}`,
                fontFamily: BRAND.fontMono,
                fontSize: 18,
                fontWeight: 800,
                color: accent,
              }}
            >
              {badge}
            </span>
          ) : null}
        </div>

        <div
          style={{
            fontFamily: BRAND.fontDisplay,
            fontSize: headline.length > 34 ? 36 : 42,
            fontWeight: 900,
            color: '#FFFFFF',
            lineHeight: 1.12,
            letterSpacing: '-0.02em',
            textShadow: '0 4px 16px rgba(0,0,0,0.65)',
          }}
        >
          {headline}
        </div>

        {subline ? (
          <div
            style={{
              fontFamily: BRAND.fontSans,
              fontSize: 22,
              fontWeight: 600,
              color: BRAND.textMuted,
              lineHeight: 1.25,
            }}
          >
            {subline}
          </div>
        ) : null}
      </div>
    </div>
  );
};

/* ── 2. SHORT STOCK TRACE (Live Yahoo Finance Animated Vertical Chart) ── */
export const ShortStockTraceTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const BRAND = useMotionTheme();

  const isCompact = height < 1400; // Top-half split-screen (e.g. 1080x1080)
  const presenterSafe = Boolean(props.presenterSafe && !isCompact);

  const ticker = String(props.ticker || 'SOFI').replace(/^\$/, '').toUpperCase();
  const companyName = String(props.companyName || ticker);
  const timeframe = String(props.timeframe || '1Y').toUpperCase();
  const headline = String(props.headline || `${companyName} Price Action`);
  const callout = String(props.callout || '');
  const sourceNote = String(props.source || 'Yahoo Finance · Market Data');

  const rawPoints: number[] =
    Array.isArray(props.pricePoints) && props.pricePoints.length >= 4
      ? props.pricePoints.map((n: any) => Number(n)).filter((n: number) => Number.isFinite(n))
      : [16.4, 15.2, 14.1, 13.8, 12.6, 11.4, 10.9, 9.8, 10.4, 9.5, 8.7, 8.2, 7.6, 7.4];

  const firstVal = rawPoints[0] || 1;
  const lastVal = rawPoints[rawPoints.length - 1] || firstVal;
  const pctChange = ((lastVal - firstVal) / Math.max(0.0001, firstVal)) * 100;
  const bullish = props.positive !== undefined ? Boolean(props.positive) : pctChange >= 0;
  const accent = bullish ? BRAND.bullish : BRAND.bearish;

  const enter = BRAND.spring({ frame, fps, config: { damping: 16, stiffness: 140 } });
  const traceP = interpolate(frame, [toF(0.2, fps), toF(1.65, fps)], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });

  const curIdxFloat = traceP * (rawPoints.length - 1);
  const curIdx = Math.min(rawPoints.length - 1, Math.floor(curIdxFloat));
  const frac = curIdxFloat - curIdx;
  const curPrice =
    curIdx < rawPoints.length - 1
      ? rawPoints[curIdx] + (rawPoints[curIdx + 1] - rawPoints[curIdx]) * frac
      : lastVal;
  const curPct = ((curPrice - firstVal) / Math.max(0.0001, firstVal)) * 100;

  const chartW = width - 136;
  const chartH = isCompact ? 420 : presenterSafe ? 380 : 620;
  const padX = 28;
  const padY = 34;

  const minP = Math.min(...rawPoints);
  const maxP = Math.max(...rawPoints);
  const span = Math.max(0.01, maxP - minP);

  const coords = useMemo(() => {
    return rawPoints.map((val, i) => {
      const x = padX + (i / Math.max(1, rawPoints.length - 1)) * (chartW - padX * 2);
      const y = chartH - padY - ((val - minP) / span) * (chartH - padY * 2);
      return { x, y, val };
    });
  }, [rawPoints, chartW, chartH, minP, span]);

  // Build progressive path up to curIdxFloat
  const activeCoords = coords.slice(0, curIdx + 1);
  if (curIdx < coords.length - 1 && frac > 0.001) {
    const a = coords[curIdx];
    const b = coords[curIdx + 1];
    activeCoords.push({
      x: a.x + (b.x - a.x) * frac,
      y: a.y + (b.y - a.y) * frac,
      val: curPrice,
    });
  }
  const linePath = activeCoords.map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`).join(' ');
  const head = activeCoords[activeCoords.length - 1] || coords[0];
  const areaPath =
    activeCoords.length >= 2
      ? `${linePath} L ${head.x.toFixed(1)} ${(chartH - padY + 12).toFixed(1)} L ${activeCoords[0].x.toFixed(1)} ${(chartH - padY + 12).toFixed(1)} Z`
      : '';

  const topPad = isCompact ? 64 : presenterSafe ? 268 : 210;

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <VerticalBackdrop glowX={52} glowY={isCompact ? 38 : 26} glowColor={accent} glowIntensity={0.28} />

      <div
        style={{
          position: 'absolute',
          left: 52,
          right: 52,
          top: topPad,
          display: 'flex',
          flexDirection: 'column',
          gap: isCompact ? 20 : 26,
          opacity: interpolate(enter, [0, 0.35, 1], [0, 0.95, 1]),
          transform: `translateY(${interpolate(enter, [0, 1], [24, 0])}px)`,
        }}
      >
        <ShortHeaderBar kicker={companyName} ticker={ticker} badge={`${timeframe} CHART`} accent={accent} />

        {/* Price & Headline Hero Block */}
        <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', gap: 16 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0 }}>
            <div
              style={{
                fontFamily: BRAND.fontDisplay,
                fontSize: isCompact ? 42 : 48,
                fontWeight: 900,
                color: '#FFFFFF',
                lineHeight: 1.08,
                letterSpacing: '-0.025em',
              }}
            >
              {headline}
            </div>
          </div>

          <div style={{ textAlign: 'right', flexShrink: 0 }}>
            <div
              style={{
                fontFamily: BRAND.fontMono,
                fontSize: isCompact ? 54 : 64,
                fontWeight: 900,
                color: '#FFFFFF',
                lineHeight: 1.0,
                letterSpacing: '-0.03em',
              }}
            >
              ${curPrice.toFixed(curPrice >= 100 ? 0 : 2)}
            </div>
            <div
              style={{
                marginTop: 6,
                display: 'inline-block',
                padding: '5px 14px',
                borderRadius: 10,
                background: withAlpha(accent, 0.2),
                border: `1.5px solid ${withAlpha(accent, 0.72)}`,
                fontFamily: BRAND.fontMono,
                fontSize: 26,
                fontWeight: 900,
                color: accent,
              }}
            >
              {curPct >= 0 ? '+' : ''}
              {curPct.toFixed(1)}%
            </div>
          </div>
        </div>

        {/* Crisp Chart Surface */}
        <div
          style={{
            borderRadius: 26,
            background: 'rgba(8, 13, 38, 0.90)',
            border: `2px solid ${withAlpha(BRAND.gold, 0.36)}`,
            boxShadow: `0 24px 60px rgba(2, 4, 18, 0.72), inset 0 1px 0 rgba(255,255,255,0.08)`,
            padding: '18px 16px 14px 16px',
            position: 'relative',
          }}
        >
          <svg width={chartW} height={chartH} viewBox={`0 0 ${chartW} ${chartH}`} style={{ display: 'block', overflow: 'visible' }}>
            <defs>
              <linearGradient id="shortTraceFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={accent} stopOpacity="0.36" />
                <stop offset="100%" stopColor={accent} stopOpacity="0.01" />
              </linearGradient>
              <filter id="shortTraceGlow" x="-20%" y="-20%" width="140%" height="140%">
                <feGaussianBlur stdDeviation="5" result="blur" />
                <feMerge>
                  <feMergeNode in="blur" />
                  <feMergeNode in="SourceGraphic" />
                </feMerge>
              </filter>
            </defs>

            {/* Horizontal subtle grid lines */}
            {[0.15, 0.42, 0.68, 0.92].map((fracY, i) => {
              const gy = padY + fracY * (chartH - padY * 2);
              const labelVal = maxP - fracY * span;
              return (
                <g key={i}>
                  <line
                    x1={padX}
                    y1={gy}
                    x2={chartW - padX}
                    y2={gy}
                    stroke="rgba(154, 168, 199, 0.14)"
                    strokeWidth="1.5"
                    strokeDasharray="6 8"
                  />
                  <text
                    x={padX}
                    y={gy - 8}
                    fill="rgba(154, 168, 199, 0.62)"
                    fontFamily={BRAND.fontMono}
                    fontSize="18"
                    fontWeight="700"
                  >
                    ${labelVal.toFixed(labelVal >= 100 ? 0 : 1)}
                  </text>
                </g>
              );
            })}

            {areaPath ? <path d={areaPath} fill="url(#shortTraceFill)" /> : null}
            {linePath ? (
              <path
                d={linePath}
                fill="none"
                stroke={accent}
                strokeWidth="7"
                strokeLinecap="round"
                strokeLinejoin="round"
                filter="url(#shortTraceGlow)"
              />
            ) : null}

            {/* Moving tracer head */}
            <circle cx={head.x} cy={head.y} r="15" fill={withAlpha(accent, 0.32)} />
            <circle cx={head.x} cy={head.y} r="8" fill="#FFFFFF" stroke={accent} strokeWidth="4" />
          </svg>

          {/* Bottom Chart Footnote / Callout */}
          <div
            style={{
              marginTop: 8,
              padding: '0 12px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 12,
            }}
          >
            <span style={{ fontFamily: BRAND.fontSans, fontSize: 22, fontWeight: 700, color: BRAND.goldBright }}>
              {callout || `${ticker} · ${timeframe} Trend`}
            </span>
            <span style={{ fontFamily: BRAND.fontMono, fontSize: 16, fontWeight: 600, color: BRAND.textMuted }}>
              {sourceNote}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
};

/* ── 3. SHORT STAT PUNCH (Big Kinetic Number + Supporting Proof Tiles) ── */
export const ShortStatPunchTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps, height } = useVideoConfig();
  const BRAND = useMotionTheme();

  const isCompact = height < 1400;
  const presenterSafe = Boolean(props.presenterSafe && !isCompact);

  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const kicker = String(props.kicker || 'KEY METRIC').toUpperCase();
  const headline = String(props.headline || 'Record Quarterly Surge');
  const prefix = String(props.prefix || '');
  const suffix = String(props.suffix || '');
  const statNumber = Number(props.statNumber ?? 55);
  const decimals = Number(props.decimals ?? (Number.isInteger(statNumber) ? 0 : 1));
  const statUnit = String(props.statUnit || 'Below Peak Valuation');
  const sourceTag = String(props.sourceTag || '');
  const sentiment = String(props.sentiment || 'gold').toLowerCase();
  const accent =
    sentiment === 'bullish' ? BRAND.bullish : sentiment === 'bearish' ? BRAND.bearish : BRAND.goldBright;

  const tiles: Array<{ label: string; value: string; tone?: string }> = Array.isArray(props.tiles)
    ? props.tiles.slice(0, 3)
    : [];

  const enter = BRAND.spring({ frame, fps, config: { damping: 15, stiffness: 150 } });
  const numPop = BRAND.spring({ frame: frame - toF(0.18, fps), fps, config: { damping: 14, stiffness: 165 } });
  const curVal = interpolate(frame, [toF(0.18, fps), toF(1.1, fps)], [0, statNumber], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.exp),
  });

  const displayNum =
    decimals > 0
      ? curVal.toFixed(decimals)
      : Math.round(curVal).toLocaleString('en-US');

  const topPad = isCompact ? 64 : presenterSafe ? 268 : 260;

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <VerticalBackdrop glowX={50} glowY={isCompact ? 42 : 28} glowColor={accent} glowIntensity={0.34} />

      <div
        style={{
          position: 'absolute',
          left: 56,
          right: 56,
          top: topPad,
          display: 'flex',
          flexDirection: 'column',
          gap: isCompact ? 22 : 28,
          opacity: interpolate(enter, [0, 0.35, 1], [0, 0.95, 1]),
        }}
      >
        <ShortHeaderBar kicker={kicker} ticker={ticker} badge={sourceTag} accent={accent} />

        {/* Monumental Hero Card */}
        <div
          style={{
            borderRadius: 30,
            background: 'linear-gradient(155deg, rgba(16, 22, 62, 0.94) 0%, rgba(8, 12, 36, 0.96) 100%)',
            border: `2.5px solid ${withAlpha(accent, 0.65)}`,
            boxShadow: `0 28px 72px rgba(2, 4, 18, 0.78), 0 0 48px ${withAlpha(accent, 0.2)}`,
            padding: isCompact ? '38px 36px' : '48px 40px',
            textAlign: 'center',
            transform: `scale(${interpolate(numPop, [0, 1], [0.88, 1])})`,
          }}
        >
          <div
            style={{
              fontFamily: BRAND.fontDisplay,
              fontSize: isCompact ? 34 : 38,
              fontWeight: 800,
              color: BRAND.textMuted,
              marginBottom: 12,
              lineHeight: 1.15,
            }}
          >
            {headline}
          </div>

          <div
            style={{
              fontFamily: BRAND.fontDisplay,
              fontSize: isCompact ? 132 : 158,
              fontWeight: 900,
              letterSpacing: '-0.04em',
              lineHeight: 0.98,
              color: accent,
              textShadow: `0 0 44px ${withAlpha(accent, 0.42)}, 0 10px 28px rgba(0,0,0,0.65)`,
            }}
          >
            {prefix}
            {displayNum}
            {suffix}
          </div>

          <div
            style={{
              marginTop: 18,
              fontFamily: BRAND.fontSans,
              fontSize: isCompact ? 28 : 32,
              fontWeight: 800,
              color: '#FFFFFF',
              letterSpacing: '-0.01em',
            }}
          >
            {statUnit}
          </div>
        </div>

        {/* Supporting Metric Tiles */}
        {tiles.length > 0 ? (
          <div style={{ display: 'flex', gap: 16, width: '100%' }}>
            {tiles.map((t, idx) => {
              const tp = BRAND.spring({
                frame: frame - toF(0.45 + idx * 0.14, fps),
                fps,
                config: { damping: 16, stiffness: 155 },
              });
              const tCol =
                t.tone === 'bullish'
                  ? BRAND.bullish
                  : t.tone === 'bearish'
                  ? BRAND.bearish
                  : BRAND.goldBright;
              return (
                <div
                  key={idx}
                  style={{
                    flex: 1,
                    borderRadius: 20,
                    background: 'rgba(13, 19, 54, 0.90)',
                    border: `1.5px solid ${withAlpha(tCol, 0.45)}`,
                    padding: '20px 18px',
                    textAlign: 'center',
                    transform: `translateY(${interpolate(tp, [0, 1], [26, 0])}px)`,
                    opacity: interpolate(tp, [0, 0.4, 1], [0, 0.95, 1]),
                  }}
                >
                  <div
                    style={{
                      fontFamily: BRAND.fontMono,
                      fontSize: 17,
                      fontWeight: 700,
                      color: BRAND.textMuted,
                      textTransform: 'uppercase',
                      marginBottom: 8,
                    }}
                  >
                    {t.label}
                  </div>
                  <div
                    style={{
                      fontFamily: BRAND.fontDisplay,
                      fontSize: 36,
                      fontWeight: 900,
                      color: tCol,
                      letterSpacing: '-0.02em',
                    }}
                  >
                    {t.value}
                  </div>
                </div>
              );
            })}
          </div>
        ) : null}
      </div>
    </div>
  );
};

/* ── 4. SHORT BARS / COMPARE (Vertical Financial Bars or Then-vs-Now Split) ── */
export const ShortBarsCompareTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps, height } = useVideoConfig();
  const BRAND = useMotionTheme();

  const isCompact = height < 1400;
  const presenterSafe = Boolean(props.presenterSafe && !isCompact);

  const mode = String(props.mode || 'bars').toLowerCase(); // 'bars' | 'compare'
  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const kicker = String(props.kicker || (mode === 'compare' ? 'THEN VS. NOW' : 'FINANCIAL GROWTH')).toUpperCase();
  const title = String(props.title || 'Revenue Acceleration');
  const badge = String(props.badge || '');
  const sentiment = String(props.sentiment || 'bullish').toLowerCase();
  const accent =
    sentiment === 'bearish' ? BRAND.bearish : sentiment === 'gold' ? BRAND.goldBright : BRAND.bullish;

  const topPad = isCompact ? 64 : presenterSafe ? 268 : 230;

  if (mode === 'compare') {
    const leftTitle = String(props.leftTitle || 'THEN');
    const leftValue = String(props.leftValue || '$1.4B');
    const leftBullets: string[] = Array.isArray(props.leftBullets) ? props.leftBullets.slice(0, 3) : [];
    const rightTitle = String(props.rightTitle || 'TODAY');
    const rightValue = String(props.rightValue || '$6.8B');
    const rightBullets: string[] = Array.isArray(props.rightBullets) ? props.rightBullets.slice(0, 3) : [];

    const lp = BRAND.spring({ frame: frame - toF(0.15, fps), fps, config: { damping: 16, stiffness: 150 } });
    const rp = BRAND.spring({ frame: frame - toF(0.35, fps), fps, config: { damping: 16, stiffness: 150 } });

    return (
      <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
        <VerticalBackdrop glowX={50} glowY={30} glowColor={accent} glowIntensity={0.28} />
        <div style={{ position: 'absolute', left: 52, right: 52, top: topPad, display: 'flex', flexDirection: 'column', gap: 22 }}>
          <ShortHeaderBar kicker={kicker} ticker={ticker} badge={badge} accent={accent} />
          <div style={{ fontFamily: BRAND.fontDisplay, fontSize: 44, fontWeight: 900, color: '#FFFFFF', lineHeight: 1.1 }}>
            {title}
          </div>

          <div style={{ display: 'flex', gap: 18 }}>
            {/* Left card */}
            <div
              style={{
                flex: 1,
                borderRadius: 24,
                background: 'rgba(13, 18, 48, 0.88)',
                border: '1.8px solid rgba(154, 168, 199, 0.34)',
                padding: '28px 24px',
                transform: `translateX(${interpolate(lp, [0, 1], [-32, 0])}px)`,
                opacity: interpolate(lp, [0, 0.4, 1], [0, 0.95, 1]),
              }}
            >
              <div style={{ fontFamily: BRAND.fontMono, fontSize: 20, fontWeight: 800, color: BRAND.textMuted, letterSpacing: '0.1em' }}>
                {leftTitle}
              </div>
              <div style={{ fontFamily: BRAND.fontDisplay, fontSize: 58, fontWeight: 900, color: '#E2E8F0', marginTop: 10 }}>
                {leftValue}
              </div>
              <div style={{ marginTop: 16, display: 'flex', flexDirection: 'column', gap: 10 }}>
                {leftBullets.map((b, i) => (
                  <div key={i} style={{ fontFamily: BRAND.fontSans, fontSize: 23, fontWeight: 600, color: BRAND.textMuted, lineHeight: 1.25 }}>
                    • {b}
                  </div>
                ))}
              </div>
            </div>

            {/* Right highlight card */}
            <div
              style={{
                flex: 1,
                borderRadius: 24,
                background: `linear-gradient(155deg, rgba(16, 28, 66, 0.95) 0%, rgba(10, 18, 46, 0.95) 100%)`,
                border: `2.5px solid ${withAlpha(accent, 0.78)}`,
                boxShadow: `0 22px 54px rgba(0,0,0,0.58), 0 0 36px ${withAlpha(accent, 0.22)}`,
                padding: '28px 24px',
                transform: `translateX(${interpolate(rp, [0, 1], [32, 0])}px)`,
                opacity: interpolate(rp, [0, 0.4, 1], [0, 0.95, 1]),
              }}
            >
              <div style={{ fontFamily: BRAND.fontMono, fontSize: 20, fontWeight: 800, color: accent, letterSpacing: '0.1em' }}>
                {rightTitle}
              </div>
              <div style={{ fontFamily: BRAND.fontDisplay, fontSize: 58, fontWeight: 900, color: accent, marginTop: 10 }}>
                {rightValue}
              </div>
              <div style={{ marginTop: 16, display: 'flex', flexDirection: 'column', gap: 10 }}>
                {rightBullets.map((b, i) => (
                  <div key={i} style={{ fontFamily: BRAND.fontSans, fontSize: 23, fontWeight: 700, color: '#FFFFFF', lineHeight: 1.25 }}>
                    • {b}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  // Default: animated financial bar chart
  const bars: Array<{ label: string; value: number; display: string; highlight?: boolean }> =
    Array.isArray(props.bars) && props.bars.length
      ? props.bars.slice(0, 5)
      : [
          { label: '2023', value: 2.1, display: '$2.1B' },
          { label: '2024', value: 2.7, display: '$2.7B' },
          { label: '2025', value: 3.6, display: '$3.6B' },
          { label: '2026E', value: 4.9, display: '$4.9B', highlight: true },
        ];
  const maxVal = Math.max(0.01, ...bars.map((b) => Number(b.value) || 0));
  const maxBarH = isCompact ? 340 : presenterSafe ? 360 : 500;

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <VerticalBackdrop glowX={52} glowY={30} glowColor={accent} glowIntensity={0.28} />
      <div style={{ position: 'absolute', left: 52, right: 52, top: topPad, display: 'flex', flexDirection: 'column', gap: 22 }}>
        <ShortHeaderBar kicker={kicker} ticker={ticker} badge={badge} accent={accent} />
        <div style={{ fontFamily: BRAND.fontDisplay, fontSize: isCompact ? 42 : 48, fontWeight: 900, color: '#FFFFFF', lineHeight: 1.1 }}>
          {title}
        </div>

        <div
          style={{
            borderRadius: 26,
            background: 'rgba(9, 14, 40, 0.90)',
            border: `2px solid ${withAlpha(BRAND.gold, 0.35)}`,
            padding: '34px 28px 26px 28px',
            display: 'flex',
            alignItems: 'flex-end',
            justifyContent: 'space-around',
            gap: 20,
            height: maxBarH + 140,
          }}
        >
          {bars.map((b, idx) => {
            const bp = BRAND.spring({
              frame: frame - toF(0.18 + idx * 0.14, fps),
              fps,
              config: { damping: 14, stiffness: 120 },
            });
            const targetH = Math.max(36, (Number(b.value) / maxVal) * maxBarH);
            const curH = targetH * Math.max(0, bp);
            const isHi = Boolean(b.highlight);
            const barFill = isHi
              ? `linear-gradient(180deg, ${accent} 0%, ${withAlpha(accent, 0.48)} 100%)`
              : `linear-gradient(180deg, rgba(148, 163, 184, 0.65) 0%, rgba(71, 85, 105, 0.32) 100%)`;

            return (
              <div key={idx} style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'flex-end', height: '100%' }}>
                <div
                  style={{
                    fontFamily: BRAND.fontMono,
                    fontSize: isHi ? 30 : 25,
                    fontWeight: 900,
                    color: isHi ? accent : '#FFFFFF',
                    marginBottom: 12,
                    opacity: interpolate(bp, [0, 0.4, 1], [0, 0.9, 1]),
                  }}
                >
                  {b.display}
                </div>
                <div
                  style={{
                    width: '82%',
                    height: curH,
                    borderRadius: '16px 16px 6px 6px',
                    background: barFill,
                    border: isHi ? `2px solid ${accent}` : '1.5px solid rgba(255,255,255,0.18)',
                    boxShadow: isHi ? `0 0 32px ${withAlpha(accent, 0.36)}` : 'none',
                  }}
                />
                <div
                  style={{
                    marginTop: 14,
                    fontFamily: BRAND.fontMono,
                    fontSize: 22,
                    fontWeight: 800,
                    color: isHi ? BRAND.goldBright : BRAND.textMuted,
                  }}
                >
                  {b.label}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};

/* ── 5. SHORT EXHIBIT FRAME (Fiscal.ai / SEC Filing / Slide Vertical Showcase) ── */
export const ShortExhibitFrameTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps, height } = useVideoConfig();
  const BRAND = useMotionTheme();

  const isCompact = height < 1400;
  const presenterSafe = Boolean(props.presenterSafe && !isCompact);

  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const rawPill = String(props.sourcePill || '').trim();
  const sourcePill = (!rawPill || /^fiscal\.?ai(?:\s+data)?$/i.test(rawPill) ? 'FUNDAMENTALS OF INVESTING' : rawPill).toUpperCase();
  const headline = String(props.headline || '').trim();
  const subline = String(props.subline || '');
  const imageUrl = String(props.imageUrl || '');
  const sentiment = String(props.sentiment || 'gold').toLowerCase();
  const accent =
    sentiment === 'bullish' ? BRAND.bullish : sentiment === 'bearish' ? BRAND.bearish : BRAND.goldBright;

  const enter = BRAND.spring({ frame, fps, config: { damping: 16, stiffness: 140 } });
  const zoom = interpolate(frame, [0, Math.max(30, toF(5, fps))], [1.0, 1.045], {
    extrapolateRight: 'clamp',
  });

  const topPad = isCompact ? 54 : presenterSafe ? 268 : 200;
  const imgBoxH = isCompact ? 620 : presenterSafe ? 560 : 940;

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <VerticalBackdrop glowX={50} glowY={25} glowColor={accent} glowIntensity={0.26} />
      <div
        style={{
          position: 'absolute',
          left: 44,
          right: 44,
          top: topPad,
          display: 'flex',
          flexDirection: 'column',
          gap: 18,
          opacity: interpolate(enter, [0, 0.35, 1], [0, 0.96, 1]),
          transform: `translateY(${interpolate(enter, [0, 1], [22, 0])}px)`,
        }}
      >
        <ShortHeaderBar kicker={sourcePill} ticker={ticker} accent={accent} />

        <div
          style={{
            fontFamily: BRAND.fontDisplay,
            fontSize: isCompact ? 38 : 44,
            fontWeight: 900,
            color: '#FFFFFF',
            lineHeight: 1.12,
            letterSpacing: '-0.02em',
          }}
        >
          {headline}
        </div>

        <div
          style={{
            width: '100%',
            height: imgBoxH,
            borderRadius: 24,
            background: '#070B1E',
            border: `2.5px solid ${withAlpha(BRAND.gold, 0.56)}`,
            boxShadow: `0 26px 64px rgba(0, 0, 0, 0.72), 0 0 34px ${withAlpha(BRAND.gold, 0.16)}`,
            overflow: 'hidden',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            position: 'relative',
          }}
        >
          {imageUrl ? (
            <Img
              src={imageUrl}
              style={{
                width: '100%',
                height: '100%',
                objectFit: 'contain',
                transform: `scale(${zoom})`,
              }}
            />
          ) : (
            <div style={{ fontFamily: BRAND.fontMono, fontSize: 24, color: BRAND.textMuted }}>
              EXHIBIT PREVIEW
            </div>
          )}
        </div>

        {subline ? (
          <div style={{ fontFamily: BRAND.fontSans, fontSize: 22, fontWeight: 600, color: BRAND.textMuted, textAlign: 'center' }}>
            {subline}
          </div>
        ) : null}
      </div>
    </div>
  );
};

/* ── 6. SHORT QUOTE CARD (Executive / Analyst Soundbite with Gold Highlighter Sweep) ── */
export const ShortQuoteCardTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps, height } = useVideoConfig();
  const BRAND = useMotionTheme();

  const isCompact = height < 1400;
  const presenterSafe = Boolean(props.presenterSafe && !isCompact);

  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const kicker = String(props.kicker || 'CEO SOUNDBITE').toUpperCase();
  const speaker = String(props.speaker || 'Anthony Noto');
  const role = String(props.role || 'CEO');
  const source = String(props.source || 'Earnings Call');
  const quote = String(props.quote || '');
  const highlightPhrase = String(props.highlightPhrase || '');

  const enter = BRAND.spring({ frame, fps, config: { damping: 16, stiffness: 145 } });
  const hiP = interpolate(frame, [toF(0.45, fps), toF(1.15, fps)], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });

  const idx = highlightPhrase ? quote.toLowerCase().indexOf(highlightPhrase.toLowerCase()) : -1;
  const before = idx >= 0 ? quote.slice(0, idx) : quote;
  const mid = idx >= 0 ? quote.slice(idx, idx + highlightPhrase.length) : '';
  const after = idx >= 0 ? quote.slice(idx + highlightPhrase.length) : '';

  const topPad = isCompact ? 68 : presenterSafe ? 268 : 280;

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <VerticalBackdrop glowX={50} glowY={30} glowColor={BRAND.goldBright} glowIntensity={0.28} />
      <div
        style={{
          position: 'absolute',
          left: 52,
          right: 52,
          top: topPad,
          display: 'flex',
          flexDirection: 'column',
          gap: 24,
          opacity: interpolate(enter, [0, 0.35, 1], [0, 0.96, 1]),
          transform: `translateY(${interpolate(enter, [0, 1], [24, 0])}px)`,
        }}
      >
        <ShortHeaderBar kicker={kicker} ticker={ticker} badge={source} accent={BRAND.goldBright} />

        <div
          style={{
            borderRadius: 28,
            background: 'linear-gradient(160deg, rgba(16, 22, 60, 0.95) 0%, rgba(8, 12, 36, 0.96) 100%)',
            border: `2px solid ${withAlpha(BRAND.gold, 0.56)}`,
            boxShadow: '0 28px 70px rgba(0,0,0,0.72)',
            padding: '44px 40px',
          }}
        >
          <div
            style={{
              fontFamily: BRAND.fontSerif,
              fontSize: isCompact ? 38 : 44,
              fontWeight: 700,
              color: '#F8FAFC',
              lineHeight: 1.32,
            }}
          >
            <span style={{ color: BRAND.goldBright, fontSize: 64, lineHeight: 0, verticalAlign: '-14px', marginRight: 8 }}>
              &ldquo;
            </span>
            {before}
            {mid ? (
              <span
                style={{
                  background: `linear-gradient(90deg, ${withAlpha(BRAND.gold, 0.36 * hiP)} 0%, ${withAlpha(BRAND.goldBright, 0.44 * hiP)} 100%)`,
                  color: hiP > 0.3 ? '#FFF7E0' : '#F8FAFC',
                  padding: '2px 8px',
                  borderRadius: 8,
                  boxShadow: hiP > 0.4 ? `0 0 18px ${withAlpha(BRAND.gold, 0.25)}` : 'none',
                }}
              >
                {mid}
              </span>
            ) : null}
            {after}
            <span style={{ color: BRAND.goldBright, fontSize: 64, lineHeight: 0, verticalAlign: '-14px', marginLeft: 6 }}>
              &rdquo;
            </span>
          </div>

          <div
            style={{
              marginTop: 28,
              paddingTop: 20,
              borderTop: `1.5px solid ${withAlpha(BRAND.gold, 0.28)}`,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
            }}
          >
            <div>
              <div style={{ fontFamily: BRAND.fontDisplay, fontSize: 30, fontWeight: 900, color: BRAND.goldBright }}>
                {speaker}
              </div>
              <div style={{ fontFamily: BRAND.fontSans, fontSize: 21, fontWeight: 600, color: BRAND.textMuted }}>
                {role}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

/* ── 7. SHORT VIDEO FRAME (Transparent Chrome Overlay for External Video Inserts) ── */
export const ShortVideoFrameTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const BRAND = useMotionTheme();

  const sourceLabel = String(props.sourceLabel || 'CLIP INSERT').toUpperCase();
  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const caption = String(props.caption || '');
  const topY = Number(props.topY ?? 70);
  const enter = BRAND.spring({ frame, fps, config: { damping: 16, stiffness: 170 } });

  return (
    <div style={{ position: 'absolute', inset: 0, background: 'transparent', pointerEvents: 'none' }}>
      <div
        style={{
          position: 'absolute',
          left: 44,
          right: 44,
          top: topY,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          opacity: interpolate(enter, [0, 0.4, 1], [0, 0.96, 1]),
          transform: `translateY(${interpolate(enter, [0, 1], [-18, 0])}px)`,
        }}
      >
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 10,
            padding: '10px 20px',
            borderRadius: 14,
            background: 'rgba(5, 11, 47, 0.88)',
            border: `2px solid ${withAlpha(BRAND.gold, 0.72)}`,
            boxShadow: '0 10px 28px rgba(0,0,0,0.6)',
          }}
        >
          <span
            style={{
              width: 11,
              height: 11,
              borderRadius: 999,
              background: BRAND.bearish,
              boxShadow: `0 0 12px ${BRAND.bearish}`,
            }}
          />
          <span style={{ fontFamily: BRAND.fontMono, fontSize: 20, fontWeight: 900, color: '#FFFFFF', letterSpacing: '0.08em' }}>
            {sourceLabel}
          </span>
          {ticker ? (
            <span style={{ fontFamily: BRAND.fontMono, fontSize: 20, fontWeight: 900, color: BRAND.goldBright }}>
              · ${ticker}
            </span>
          ) : null}
        </div>
      </div>

      {caption ? (
        <div
          style={{
            position: 'absolute',
            left: 44,
            right: 44,
            top: topY + 66,
            fontFamily: BRAND.fontSans,
            fontSize: 22,
            fontWeight: 700,
            color: '#F8FAFC',
            textShadow: '0 2px 10px rgba(0,0,0,0.9)',
          }}
        >
          {caption}
        </div>
      ) : null}
    </div>
  );
};

/* ── 9. SHORT CHECKLIST SAVE (Saveable 3-Bullet Takeaway Card for IG Reels & YT Shorts) ── */
export const ShortChecklistSaveTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps, height } = useVideoConfig();
  const BRAND = useMotionTheme();

  const isCompact = height < 1400;
  const presenterSafe = Boolean(props.presenterSafe && !isCompact);

  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const kicker = String(props.kicker || 'SAVE THIS BREAKDOWN').toUpperCase();
  const title = String(props.title || props.headline || '3 Numbers That Matter');
  const badge = String(props.badge || 'SAVE FOR LATER').toUpperCase();
  const sentiment = String(props.sentiment || 'gold').toLowerCase();
  const accent =
    sentiment === 'bullish' ? BRAND.bullish : sentiment === 'bearish' ? BRAND.bearish : BRAND.goldBright;

  const rawItems: any[] = Array.isArray(props.items)
    ? props.items
    : Array.isArray(props.bullets)
    ? props.bullets
    : ['Core Thesis Catalyst', 'Margin Expansion Signal', 'Valuation Mismatch'];
  const items = rawItems.slice(0, 3).map((it) =>
    typeof it === 'string'
      ? { label: it, metric: '' }
      : { label: String(it.label || it.text || ''), metric: String(it.metric || it.value || '') }
  );

  const enter = BRAND.spring({ frame, fps, config: { damping: 16, stiffness: 155 } });
  const topPad = isCompact ? 56 : presenterSafe ? 268 : 230;

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <VerticalBackdrop glowX={50} glowY={30} glowColor={accent} glowIntensity={0.30} />
      <div
        style={{
          position: 'absolute',
          left: 52,
          right: 52,
          top: topPad,
          display: 'flex',
          flexDirection: 'column',
          gap: isCompact ? 16 : 20,
          opacity: interpolate(enter, [0, 0.35, 1], [0, 0.96, 1]),
        }}
      >
        <ShortHeaderBar kicker={kicker} ticker={ticker} badge={badge} accent={accent} />

        <div
          style={{
            fontFamily: BRAND.fontDisplay,
            fontSize: isCompact ? 40 : 46,
            fontWeight: 900,
            color: '#FFFFFF',
            lineHeight: 1.08,
            letterSpacing: '-0.02em',
          }}
        >
          {title}
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: isCompact ? 12 : 16 }}>
          {items.map((it, idx) => {
            const rp = BRAND.spring({
              frame: frame - toF(0.2 + idx * 0.16, fps),
              fps,
              config: { damping: 15, stiffness: 165 },
            });
            return (
              <div
                key={idx}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 16,
                  borderRadius: 20,
                  background: 'linear-gradient(135deg, rgba(16, 23, 64, 0.94) 0%, rgba(9, 14, 42, 0.94) 100%)',
                  border: `1.8px solid ${withAlpha(accent, 0.45)}`,
                  padding: isCompact ? '18px 22px' : '22px 26px',
                  boxShadow: '0 14px 36px rgba(2, 4, 18, 0.55)',
                  transform: `translateY(${interpolate(rp, [0, 1], [24, 0])}px)`,
                  opacity: interpolate(rp, [0, 0.35, 1], [0, 0.95, 1]),
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 16, flex: 1 }}>
                  <div
                    style={{
                      width: 38,
                      height: 38,
                      borderRadius: 11,
                      background: accent,
                      color: '#050B2F',
                      fontFamily: BRAND.fontMono,
                      fontSize: 22,
                      fontWeight: 900,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      flexShrink: 0,
                    }}
                  >
                    {idx + 1}
                  </div>
                  <div
                    style={{
                      fontFamily: BRAND.fontSans,
                      fontSize: isCompact ? 26 : 30,
                      fontWeight: 700,
                      color: '#F8FAFC',
                      lineHeight: 1.2,
                    }}
                  >
                    {it.label}
                  </div>
                </div>
                {it.metric ? (
                  <div
                    style={{
                      fontFamily: BRAND.fontDisplay,
                      fontSize: isCompact ? 32 : 36,
                      fontWeight: 900,
                      color: accent,
                      flexShrink: 0,
                      letterSpacing: '-0.02em',
                    }}
                  >
                    {it.metric}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};

/* ── 8. SHORT CAPTIONS LAYER (WhisperX 20ms Kinetic Captions + Optional Top Context Banner) ── */
interface WordTiming {
  word: string;
  start: number;
  end: number;
}

const BULL_WORDS = new Set([
  'up', 'beat', 'beats', 'record', 'growth', 'surge', 'surged', 'bullish', 'buying', 'bought',
  'profit', 'profitable', 'upside', 'discount', 'discounts', 'cheap', 'undervalued', 'double',
  'doubled', 'tripled', 'breakout', 'higher', 'strong', 'massive',
]);
const BEAR_WORDS = new Set([
  'down', 'crash', 'crashed', 'collapsed', 'drop', 'dropped', 'bearish', 'sell', 'selling',
  'sold', 'short', 'shorts', 'trap', 'trapped', 'risk', 'risks', 'debt', 'wrong', 'miss',
  'missed', 'warning', 'problem', 'delay', 'delayed', 'panic', 'bubble', 'pain', 'loss', 'cut',
]);

function classifyWordAccent(word: string, gold: string, bullish: string, bearish: string): string {
  const clean = word.trim();
  const low = clean.toLowerCase().replace(/[^a-z0-9%$+\-.]/g, '');
  if (!low) return gold;
  if (/^\+[0-9]/.test(clean)) return bullish;
  if (/^-[0-9]/.test(clean)) return bearish;
  if (/^\$[a-z]{1,5}$/i.test(clean) || /\$[0-9]/.test(clean) || /[0-9]+%/.test(clean)) return gold;
  const alpha = low.replace(/[^a-z]/g, '');
  if (BEAR_WORDS.has(alpha)) return bearish;
  if (BULL_WORDS.has(alpha)) return bullish;
  return gold;
}

function groupWordsIntoCaptionLines(words: WordTiming[], maxWords = 3, maxChars = 20): WordTiming[][] {
  const lines: WordTiming[][] = [];
  let cur: WordTiming[] = [];
  let curChars = 0;

  for (let i = 0; i < words.length; i++) {
    const w = words[i];
    const txt = String(w.word || '').trim();
    if (!txt) continue;
    const prev = cur.length > 0 ? cur[cur.length - 1] : null;
    const gap = prev ? w.start - prev.end : 0;
    const nextChars = curChars + (cur.length ? 1 : 0) + txt.length;

    const shouldBreak =
      cur.length > 0 &&
      (cur.length >= maxWords ||
        nextChars > maxChars ||
        gap > 0.42 ||
        (prev && /[.?!]$/.test(prev.word.trim())));

    if (shouldBreak) {
      lines.push(cur);
      cur = [];
      curChars = 0;
    }
    cur.push({ word: txt, start: Number(w.start), end: Number(w.end) });
    curChars += (cur.length > 1 ? 1 : 0) + txt.length;
  }
  if (cur.length > 0) lines.push(cur);
  return lines;
}

export const ShortCaptionsLayerTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps, height } = useVideoConfig();
  const BRAND = useMotionTheme();

  const t = frame / fps;
  const isCompactStrip = Boolean(props.compactStrip) || height <= 420;
  const rawWords: WordTiming[] = Array.isArray(props.words) ? props.words : [];
  const captionY = Number(props.captionY ?? 1290); // 3-platform safe zone (above YT/IG/TT bottom chrome)
  const captionStyle = String(props.captionStyle || 'clean_bold'); // 'clean_bold' (default) | 'gold_box'
  const fontSize = Number(props.fontSize ?? 64);
  const maxWords = Math.max(2, Math.min(5, Number(props.maxWordsPerLine ?? 3)));
  const maxChars = Math.max(14, Math.min(28, Number(props.maxCharsPerLine ?? 20)));
  const banner = !isCompactStrip && props.banner && typeof props.banner === 'object' ? props.banner : null;

  const lines = useMemo(
    () => groupWordsIntoCaptionLines(rawWords, maxWords, maxChars),
    [rawWords, maxWords, maxChars]
  );

  // Locate active line cleanly (with 0.14s hold tail so rapid speech never flickers blank)
  const activeLine = useMemo(() => {
    for (let i = 0; i < lines.length; i++) {
      const ln = lines[i];
      const ls = ln[0].start - 0.03;
      const nextStart = i + 1 < lines.length ? lines[i + 1][0].start - 0.03 : ln[ln.length - 1].end + 0.35;
      const le = Math.min(nextStart, ln[ln.length - 1].end + 0.18);
      if (t >= ls && t <= le) {
        return { words: ln, lineStart: ln[0].start };
      }
    }
    return null;
  }, [lines, t]);

  const linePop = activeLine
    ? BRAND.spring({
        frame: Math.max(0, Math.round((t - activeLine.lineStart) * fps)),
        fps,
        config: { damping: 16, stiffness: 260, mass: 0.65 },
      })
    : 0;

  return (
    <div style={{ position: 'absolute', inset: 0, background: 'transparent', overflow: 'hidden', pointerEvents: 'none' }}>
      {/* Optional Top Context Hook Banner in the same transparent pass */}
      {banner ? <ShortHookBannerTemplate props={banner} /> : null}

      {/* WhisperX 20ms Kinetic Word-by-Word Captions */}
      {activeLine ? (
        <div
          style={{
            position: 'absolute',
            left: 80,
            right: 80,
            ...(isCompactStrip ? { top: 0, bottom: 0 } : { top: captionY }),
            display: 'flex',
            justifyContent: 'center',
            alignItems: 'center',
            transform: `translateY(${interpolate(linePop, [0, 1], [12, 0])}px) scale(${interpolate(linePop, [0, 1], [0.94, 1])})`,
          }}
        >
          <div
            style={{
              maxWidth: 820,
              display: 'inline-flex',
              flexWrap: 'wrap',
              justifyContent: 'center',
              alignItems: 'center',
              gap: '10px 14px',
              padding: captionStyle === 'gold_box' ? '14px 24px' : '8px 16px',
              borderRadius: 22,
              background: captionStyle === 'gold_box' ? 'rgba(5, 9, 32, 0.78)' : 'transparent',
              border: captionStyle === 'gold_box' ? '1.5px solid rgba(227, 173, 91, 0.38)' : 'none',
              boxShadow: captionStyle === 'gold_box' ? '0 16px 40px rgba(0, 0, 0, 0.62)' : 'none',
            }}
          >
            {activeLine.words.map((w, wi) => {
              const isActive = t >= w.start - 0.025 && t <= w.end + 0.06;
              const isSpoken = t >= w.start - 0.025;
              const accent = classifyWordAccent(w.word, BRAND.goldBright, BRAND.bullish, BRAND.bearish);
              const wPop = isActive
                ? BRAND.spring({
                    frame: Math.max(0, Math.round((t - w.start) * fps)),
                    fps,
                    config: { damping: 14, stiffness: 320, mass: 0.55 },
                  })
                : 0;
              const scale = isActive ? interpolate(wPop, [0, 1], [1.0, 1.09]) : 1.0;

              return (
                <span
                  key={`${wi}_${w.start}`}
                  style={{
                    fontFamily: BRAND.fontDisplay,
                    fontSize,
                    fontWeight: 900,
                    textTransform: 'uppercase',
                    letterSpacing: '-0.015em',
                    lineHeight: 1.08,
                    padding: isActive && captionStyle === 'gold_box' ? '3px 12px' : '0 2px',
                    borderRadius: 12,
                    background:
                      isActive && captionStyle === 'gold_box'
                        ? accent
                        : 'transparent',
                    color:
                      isActive && captionStyle === 'gold_box'
                        ? '#050B2F'
                        : isActive
                        ? accent
                        : isSpoken
                        ? '#FFFFFF'
                        : 'rgba(248, 250, 252, 0.78)',
                    textShadow:
                      isActive && captionStyle === 'gold_box'
                        ? 'none'
                        : '0 4px 0 rgba(0,0,0,0.95), 0 8px 22px rgba(0,0,0,0.92), -2px -2px 0 rgba(0,0,0,0.92), 2px -2px 0 rgba(0,0,0,0.92), -2px 2px 0 rgba(0,0,0,0.92), 2px 2px 0 rgba(0,0,0,0.92)',
                    transform: `scale(${scale})`,
                    display: 'inline-block',
                  }}
                >
                  {w.word}
                </span>
              );
            })}
          </div>
        </div>
      ) : null}
    </div>
  );
};
