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
        // Vertical cards use white headings on dark panels. Keep a dark canvas
        // under those headings even when the parent selects a paper preset.
        background: BRAND.isPaper ? '#091229' : `linear-gradient(168deg, ${BRAND.bgNavy} 0%, #040926 52%, ${BRAND.bgDeep} 100%)`,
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
import { ConciseHook } from './ConciseHook';

export const ShortHookBannerTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const transparent = React.useContext(ShortTransparentContext);
  return props?.variant === 'classic' ? <ClassicShortHookBannerTemplate props={props} /> : <ConciseHook props={props} transparent={transparent} />;
};

const ClassicShortHookBannerTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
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
import { PortraitTrace } from './PortraitTrace';

export const ShortStockTraceTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const transparent = React.useContext(ShortTransparentContext);
  return props?.variant === 'classic' ? <ClassicShortStockTraceTemplate props={props} /> : <PortraitTrace props={props} transparent={transparent} />;
};

const ClassicShortStockTraceTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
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
  const sourceNote = String(props.priceSource || props.source || 'Supplied series');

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

/* ── 2b. Live Yahoo Finance Underwater Drawdown Chart (Vertical 9:16 / Split / PresenterSafe) ── */
export const ShortDrawdownChartTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const BRAND = useMotionTheme();

  const isCompact = height < 1400; // Top-half split-screen (1080x1080)
  const presenterSafe = Boolean(props.presenterSafe && !isCompact);

  const ticker = String(props.ticker || 'HOOD').replace(/^\$/, '').toUpperCase();
  const companyName = String(props.companyName || ticker);
  const timeframe = String(props.timeframe || '1Y').toUpperCase();
  const headline = String(props.headline || `${companyName} Drawdown`);
  const callout = String(props.callout || '');

  const rawPoints: number[] =
    Array.isArray(props.pricePoints) && props.pricePoints.length >= 4
      ? props.pricePoints.map((n: any) => Number(n)).filter((n: number) => Number.isFinite(n))
      : [88, 96, 108, 124, 138, 146, 134, 118, 122, 104, 92, 81, 76, 86];

  let runningPeak = rawPoints[0] || 1;
  const ddSeries = rawPoints.map((price) => {
    if (price > runningPeak) runningPeak = price;
    const ddPct = runningPeak > 0 ? ((price - runningPeak) / runningPeak) * 100 : 0;
    return { price, peak: runningPeak, ddPct: Math.min(0, ddPct) };
  });

  const periodPeak = Math.max(...rawPoints);
  const latestPrice = rawPoints[rawPoints.length - 1];
  let maxDdIdx = 0;
  for (let i = 1; i < ddSeries.length; i++) {
    if (ddSeries[i].ddPct < ddSeries[maxDdIdx].ddPct) maxDdIdx = i;
  }
  const maxDdPct = ddSeries[maxDdIdx].ddPct;

  const absMax = Math.abs(maxDdPct);
  const yFloor =
    absMax <= 16 ? -20 :
    absMax <= 26 ? -30 :
    absMax <= 40 ? -45 :
    absMax <= 54 ? -60 :
    absMax <= 70 ? -75 :
    absMax <= 85 ? -90 : -100;

  const accent = BRAND.bearish;
  const enter = BRAND.spring({ frame, fps, config: { damping: 16, stiffness: 140 } });
  const traceP = interpolate(frame, [toF(0.2, fps), toF(1.65, fps)], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });

  const curIdxFloat = traceP * (ddSeries.length - 1);
  const curIdx = Math.min(ddSeries.length - 1, Math.floor(curIdxFloat));
  const frac = curIdxFloat - curIdx;
  const curDdPct =
    curIdx < ddSeries.length - 1
      ? ddSeries[curIdx].ddPct + (ddSeries[curIdx + 1].ddPct - ddSeries[curIdx].ddPct) * frac
      : ddSeries[ddSeries.length - 1].ddPct;

  const chartW = width - 136;
  const chartH = isCompact ? 390 : presenterSafe ? 360 : 580;
  const padX = 28;
  const plotTop = 36;
  const plotBot = chartH - 36;
  const plotH = plotBot - plotTop;

  const coords = useMemo(() => {
    return ddSeries.map((d, i) => {
      const x = padX + (i / Math.max(1, ddSeries.length - 1)) * (chartW - padX * 2);
      const normDepth = Math.min(1, Math.max(0, d.ddPct / yFloor));
      const y = plotTop + normDepth * plotH;
      return { x, y, ddPct: d.ddPct };
    });
  }, [ddSeries, chartW, plotH, yFloor]);

  const activeCoords = coords.slice(0, curIdx + 1);
  if (curIdx < coords.length - 1 && frac > 0.001) {
    const a = coords[curIdx];
    const b = coords[curIdx + 1];
    activeCoords.push({
      x: a.x + (b.x - a.x) * frac,
      y: a.y + (b.y - a.y) * frac,
      ddPct: curDdPct,
    });
  }
  const linePath = activeCoords.map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`).join(' ');
  const head = activeCoords[activeCoords.length - 1] || coords[0];
  const areaPath =
    activeCoords.length >= 2
      ? `M ${activeCoords[0].x.toFixed(1)} ${plotTop.toFixed(1)} ${activeCoords
          .map((pt) => `L ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`)
          .join(' ')} L ${head.x.toFixed(1)} ${plotTop.toFixed(1)} Z`
      : '';

  const troughPt = coords[maxDdIdx];
  const showTrough = Math.abs(maxDdPct) >= 4.0 && curIdxFloat >= maxDdIdx - 0.1;
  const troughPinX = Math.max(padX + 95, Math.min(chartW - padX - 95, troughPt.x));
  const troughPinY = troughPt.y > plotBot - 52 ? Math.max(plotTop + 34, troughPt.y - 32) : troughPt.y + 34;

  const topPad = isCompact ? 62 : presenterSafe ? 256 : 206;

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <VerticalBackdrop glowX={52} glowY={isCompact ? 38 : 26} glowColor={accent} glowIntensity={0.3} />

      <div
        style={{
          position: 'absolute',
          left: 52,
          right: 52,
          top: topPad,
          display: 'flex',
          flexDirection: 'column',
          gap: isCompact ? 18 : 22,
          opacity: interpolate(enter, [0, 0.35, 1], [0, 0.95, 1]),
          transform: `translateY(${interpolate(enter, [0, 1], [24, 0])}px)`,
        }}
      >
        <ShortHeaderBar kicker={companyName} ticker={ticker} badge={`${timeframe} DRAWDOWN`} accent={accent} />

        {/* Headline + Rolling Drawdown % Hero */}
        <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', gap: 16 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0 }}>
            <div
              style={{
                fontFamily: BRAND.fontDisplay,
                fontSize: isCompact ? 40 : 46,
                fontWeight: 900,
                color: '#FFFFFF',
                lineHeight: 1.08,
                letterSpacing: '-0.025em',
              }}
            >
              {headline}
            </div>
            <div style={{ fontFamily: BRAND.fontMono, fontSize: 20, fontWeight: 700, color: BRAND.goldBright }}>
              PEAK ${periodPeak.toFixed(periodPeak >= 100 ? 0 : 2)} → ${latestPrice.toFixed(latestPrice >= 100 ? 0 : 2)}
            </div>
          </div>

          <div style={{ textAlign: 'right', flexShrink: 0, fontVariantNumeric: 'tabular-nums' }}>
            <div
              style={{
                fontFamily: BRAND.fontMono,
                fontSize: isCompact ? 56 : 66,
                fontWeight: 900,
                color: accent,
                lineHeight: 1.0,
                letterSpacing: '-0.03em',
                textShadow: `0 6px 26px ${withAlpha(accent, 0.45)}`,
              }}
            >
              {curDdPct.toFixed(1)}%
            </div>
            <div
              style={{
                marginTop: 6,
                display: 'inline-block',
                padding: '4px 12px',
                borderRadius: 9,
                background: withAlpha(accent, 0.18),
                border: `1.5px solid ${withAlpha(accent, 0.65)}`,
                fontFamily: BRAND.fontMono,
                fontSize: 19,
                fontWeight: 800,
                color: '#FDA4AF',
                letterSpacing: '0.06em',
              }}
            >
              OFF {timeframe} HIGH
            </div>
          </div>
        </div>

        {/* Underwater Drawdown Chart Surface */}
        <div
          style={{
            borderRadius: 26,
            background: 'rgba(8, 13, 38, 0.92)',
            border: `2px solid ${withAlpha(BRAND.gold, 0.4)}`,
            boxShadow: `0 24px 60px rgba(2, 4, 18, 0.72), inset 0 1px 0 rgba(255,255,255,0.08)`,
            padding: '16px 16px 14px 16px',
            position: 'relative',
          }}
        >
          <svg width={chartW} height={chartH} viewBox={`0 0 ${chartW} ${chartH}`} style={{ display: 'block', overflow: 'visible' }}>
            <defs>
              <linearGradient id="shortDdFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={accent} stopOpacity="0.14" />
                <stop offset="55%" stopColor={accent} stopOpacity="0.38" />
                <stop offset="100%" stopColor={accent} stopOpacity="0.58" />
              </linearGradient>
              <filter id="shortDdGlow" x="-20%" y="-20%" width="140%" height="140%">
                <feGaussianBlur stdDeviation="5" result="blur" />
                <feMerge>
                  <feMergeNode in="blur" />
                  <feMergeNode in="SourceGraphic" />
                </feMerge>
              </filter>
            </defs>

            {/* 0% Gold Waterline + Negative % Gridlines */}
            {[0, 1 / 3, 2 / 3, 1].map((r, i) => {
              const gy = plotTop + r * plotH;
              const v = Math.round(r * yFloor);
              const isZero = v === 0;
              return (
                <g key={i}>
                  <line
                    x1={padX}
                    y1={gy}
                    x2={chartW - padX}
                    y2={gy}
                    stroke={isZero ? BRAND.gold : 'rgba(154, 168, 199, 0.16)'}
                    strokeWidth={isZero ? '2.5' : '1.5'}
                    strokeDasharray={isZero ? '10 6' : '6 8'}
                    opacity={isZero ? 0.9 : 1}
                  />
                  <text
                    x={padX}
                    y={gy - 8}
                    fill={isZero ? BRAND.goldBright : 'rgba(154, 168, 199, 0.68)'}
                    fontFamily={BRAND.fontMono}
                    fontSize="18"
                    fontWeight={isZero ? '800' : '700'}
                  >
                    {isZero ? '0% PEAK' : `${v}%`}
                  </text>
                </g>
              );
            })}

            {areaPath ? <path d={areaPath} fill="url(#shortDdFill)" /> : null}
            {linePath ? (
              <path
                d={linePath}
                fill="none"
                stroke={accent}
                strokeWidth="7"
                strokeLinecap="round"
                strokeLinejoin="round"
                filter="url(#shortDdGlow)"
              />
            ) : null}

            {/* Max Drawdown Trough Marker */}
            {showTrough ? (
              <g>
                <circle cx={troughPt.x} cy={troughPt.y} r="9" fill={BRAND.bgDeep} stroke={BRAND.goldBright} strokeWidth="3.5" />
                <g transform={`translate(${troughPinX}, ${troughPinY})`}>
                  <rect x="-92" y="-18" width="184" height="34" rx="9" fill="rgba(5, 11, 47, 0.95)" stroke={accent} strokeWidth="1.8" />
                  <text x="0" y="5" textAnchor="middle" fill="#FFFFFF" fontFamily={BRAND.fontMono} fontSize="16" fontWeight="800">
                    MAX {maxDdPct.toFixed(1)}%
                  </text>
                </g>
              </g>
            ) : null}

            {/* Leading Tracer */}
            <circle cx={head.x} cy={head.y} r="15" fill={withAlpha(accent, 0.32)} />
            <circle cx={head.x} cy={head.y} r="8" fill="#FFFFFF" stroke={accent} strokeWidth="4" />
          </svg>

          {/* Bottom Callout + Branding Strip */}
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
              {callout || `Max Drawdown: ${maxDdPct.toFixed(1)}%`}
            </span>
            <span style={{ fontFamily: BRAND.fontMono, fontSize: 16, fontWeight: 700, color: BRAND.textMuted }}>
              FUNDAMENTALS OF INVESTING
            </span>
          </div>
        </div>
      </div>
    </div>
  );
};

/* ── 3. SHORT STAT PUNCH (Big Kinetic Number + Supporting Proof Tiles) ── */
import { PortraitStat } from './PortraitStat';

export const ShortStatPunchTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const transparent = React.useContext(ShortTransparentContext);
  return props?.variant === 'classic' ? <ClassicShortStatPunchTemplate props={props} /> : <PortraitStat props={props} transparent={transparent} />;
};

const ClassicShortStatPunchTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps, height, durationInFrames } = useVideoConfig();
  const BRAND = useMotionTheme();

  const isCompact = height < 1400;
  const presenterSafe = Boolean(props.presenterSafe && !isCompact);

  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const kicker = String(props.kicker || 'KEY METRIC').toUpperCase();
  const headline = String(props.headline || 'Record Quarterly Surge');
  const prefix = String(props.prefix || '');
  const suffix = String(props.suffix || '');
  const statNumber = Number(props.statNumber ?? 55);
  const decimals = Math.min(12, Math.max(0, Math.trunc(Number(props.decimals ?? (Number.isInteger(statNumber) ? 0 : 1))) || 0));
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
  const curVal = interpolate(frame, [toF(0.18, fps), Math.min(toF(1.1, fps), Math.floor(durationInFrames * 0.68))], [0, statNumber], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.poly(5)),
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
import { SpokenQuote } from './SpokenQuote';

export const ShortQuoteCardTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const transparent = React.useContext(ShortTransparentContext);
  return props?.variant === 'classic' ? <ClassicShortQuoteCardTemplate props={props} /> : <SpokenQuote props={props} transparent={transparent} />;
};

const ClassicShortQuoteCardTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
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
import { ContrastStrip } from './ContrastStrip';

export const ShortVideoFrameTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const transparent = React.useContext(ShortTransparentContext);
  return props?.variant === 'classic' ? <ClassicShortVideoFrameTemplate props={props} /> : <ContrastStrip props={props} transparent={transparent} />;
};

const ClassicShortVideoFrameTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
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

const _CURRENCY_PREFIX_RE = /^[+\-~]?[$€£]$/;
const _SPLIT_DEC_NEXT_RE = /^\.?\d+(?:[%kmbtxKMBTX]|bps)?[.,?!:;]?$/i;
const _LEADING_DEC_RE = /^\.\d+(?:[%kmbtxKMBTX]|bps)?[.,?!:;]?$/i;
const _DETACHED_NUM_SUFFIX_RE = /^(?:%|bps|[kmbtx])[.,?!:;]?$/i;
const _SPOKEN_NUM_UNIT_RE = /^(?:percent|billion|million|trillion|thousand|dollars?|cents?|bps|basis|points?)[.,?!:;]?$/i;

const _ATOMIC_BRAND_PAIRS: Array<[RegExp, RegExp, string]> = [
  [/^click-?$/i, /^-?(?:house|houses|hows|how's|nows|now's)(?:'s|’s)?[.,?!:;]?$/i, 'ClickHouse'],
  [/^core-?$/i, /^-?(?:weave|weaves|wave|waves|we've|weve|reef|reefs|wreath|leaf|eve|e)(?:'s|’s)?[.,?!:;]?$/i, 'CoreWeave'],
  [/^cor-?$/i, /^-?(?:weave|weaves|wave|waves|reef|e)(?:'s|’s)?[.,?!:;]?$/i, 'CoreWeave'],
  [/^neo-?$/i, /^-?clouds?(?:'s|’s)?[.,?!:;]?$/i, 'Neocloud'],
  [/^cap-?$/i, /^-?ex[.,?!:;]?$/i, 'CapEx'],
  [/^op-?$/i, /^-?ex[.,?!:;]?$/i, 'OpEx'],
  [/^space-?$/i, /^-?x(?:'s|’s)?[.,?!:;]?$/i, 'SpaceX'],
  [/^so-?$/i, /^-?fi(?:'s|’s)?[.,?!:;]?$/i, 'SoFi'],
];

/**
 * Merge Whisper/WhisperX-split financial tokens and compound brand names so numbers,
 * decimals, currency prefixes, percentages, and terms like "ClickHouse" & "CoreWeave"
 * NEVER break halfway across caption lines or 1-word pops!
 */
function normalizeCaptionWords(words: WordTiming[]): WordTiming[] {
  const out: WordTiming[] = [];
  for (let i = 0; i < words.length; i++) {
    const raw = words[i];
    const txt = String(raw.word || '').trim();
    if (!txt) continue;
    const start = Number(raw.start);
    const end = Number(raw.end);

    if (out.length > 0) {
      const prev = out[out.length - 1];
      const pTxt = prev.word;
      const gap = start - prev.end;
      if (gap <= 0.55) {
        // 0. Atomic compound brand names (e.g. "Click" + "House" -> "ClickHouse", "Core" + "Weave's" -> "CoreWeave's")
        let mergedBrand = false;
        const pClean = pTxt.replace(/^[^A-Za-z0-9]+/, '');
        const pLead = pTxt.slice(0, pTxt.length - pClean.length);
        for (const [reA, reB, canon] of _ATOMIC_BRAND_PAIRS) {
          if (reA.test(pClean) && reB.test(txt)) {
            const trailMatch = txt.match(/([.,?!:;]+)$/);
            const trail = trailMatch ? trailMatch[1] : '';
            const body = trail ? txt.slice(0, -trail.length) : txt;
            const poss = /(?:'s|’s)$/i.test(body) ? "'s" : '';
            const pluralS = canon === 'Neocloud' && /s$/i.test(body) && !poss ? 's' : '';
            prev.word = `${pLead}${canon}${pluralS}${poss}${trail}`;
            prev.end = Math.max(prev.end, end);
            mergedBrand = true;
            break;
          }
        }
        if (mergedBrand) continue;

        // 0b. WhisperX split-hyphen words ("pre" + "-market" -> "pre-market", "Core-" + "Weave" -> "Core-Weave")
        if ((txt.startsWith('-') && txt.length > 1) || (pTxt.endsWith('-') && pTxt.length > 1 && /^[A-Za-z0-9]/.test(txt))) {
          prev.word = `${pTxt}${txt}`;
          prev.end = Math.max(prev.end, end);
          continue;
        }
      }
      if (gap <= 0.45) {
        // 1. Standalone currency/sign prefix + numeric token: "$" + "1.53" -> "$1.53"
        if (_CURRENCY_PREFIX_RE.test(pTxt) && /^\d/.test(txt)) {
          prev.word = `${pTxt}${txt}`;
          prev.end = Math.max(prev.end, end);
          continue;
        }
        // 2. Split decimal where prev ends with digit + "." and next is digits/decimal: "$1." + ".53" or "$1." + "53" -> "$1.53"
        if (/\d\.$/.test(pTxt) && _SPLIT_DEC_NEXT_RE.test(txt)) {
          prev.word = `${pTxt}${txt.startsWith('.') ? txt.slice(1) : txt}`;
          prev.end = Math.max(prev.end, end);
          continue;
        }
        // 3. Split decimal where prev ends with digit and next is "." or ".<digits>": "$1" + "." + "53" or "$1" + ".53" -> "$1.53"
        if (/\d$/.test(pTxt) && (txt === '.' || _LEADING_DEC_RE.test(txt))) {
          prev.word = `${pTxt}${txt}`;
          prev.end = Math.max(prev.end, end);
          continue;
        }
        // 4. Split comma-grouped thousands: "$100," + "000" or "$100" + ",000" -> "$100,000"
        if ((/\d,$/.test(pTxt) && /^\d{3}(?:[.,?!:;]|[%kmbtxKMBTX])?$/.test(txt)) || (/\d$/.test(pTxt) && /^,\d{3}/.test(txt))) {
          prev.word = `${pTxt}${txt}`;
          prev.end = Math.max(prev.end, end);
          continue;
        }
        // 5. Detached percentage / magnitude suffix: "40" + "%" -> "40%", "$118" + "B" -> "$118B"
        if (/\d$/.test(pTxt) && _DETACHED_NUM_SUFFIX_RE.test(txt)) {
          prev.word = `${pTxt}${txt}`;
          prev.end = Math.max(prev.end, end);
          continue;
        }
      }
    }
    out.push({ word: txt, start, end });
  }
  return out;
}

function groupWordsIntoCaptionLines(words: WordTiming[], maxWords = 3, maxChars = 20): WordTiming[][] {
  const cleanWords = normalizeCaptionWords(words);
  const lines: WordTiming[][] = [];
  let cur: WordTiming[] = [];
  let curChars = 0;

  for (let i = 0; i < cleanWords.length; i++) {
    const w = cleanWords[i];
    const txt = w.word;
    const prev = cur.length > 0 ? cur[cur.length - 1] : null;
    const gap = prev ? w.start - prev.end : 0;
    const nextChars = curChars + (cur.length ? 1 : 0) + txt.length;

    // Keep number + spoken unit together on the same line (e.g. "$118" + "billion", "40" + "percent")
    const isNumberUnitPair =
      Boolean(prev && /\d/.test(prev.word) && !/[.?!]$/.test(prev.word) && _SPOKEN_NUM_UNIT_RE.test(txt) && gap <= 0.35);

    const shouldBreak =
      cur.length > 0 &&
      !isNumberUnitPair &&
      (cur.length >= maxWords ||
        nextChars > maxChars ||
        gap > 0.42 ||
        (prev && /[.?!]$/.test(prev.word.trim())));

    if (shouldBreak) {
      // Avoid stranding a bare number at the end of a line when the very next token is its spoken unit
      const nextTok = i + 1 < cleanWords.length ? cleanWords[i + 1] : null;
      if (
        cur.length >= 2 &&
        /\d/.test(prev!.word) &&
        !/[.?!]$/.test(prev!.word) &&
        _SPOKEN_NUM_UNIT_RE.test(txt)
      ) {
        const carried = cur.pop()!;
        lines.push(cur);
        cur = [carried];
        curChars = carried.word.length;
      } else {
        lines.push(cur);
        cur = [];
        curChars = 0;
      }
      void nextTok;
    }
    cur.push({ word: txt, start: w.start, end: w.end });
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
  const rawStyle = String(props.captionStyle || 'clean_bold').toLowerCase();
  const captionStyle = rawStyle === 'bold_white' ? 'clean_bold' : rawStyle;
  // Styles: 'word_cut' | 'clean_bold' | 'marker_sweep' | 'karaoke' | 'gold_box'
  const isWordCut = captionStyle === 'word_cut';
  const isMarker = captionStyle === 'marker_sweep';
  const isKaraoke = captionStyle === 'karaoke';
  const isGoldBox = captionStyle === 'gold_box';

  const fontSize = Math.max(38, Math.min(92, Number(props.fontSize ?? (isWordCut ? 70 : 60))));
  const defaultMaxWords = isWordCut ? 1 : 3;
  const maxWords = Math.max(1, Math.min(5, Number(props.maxWordsPerLine ?? defaultMaxWords)));
  const maxChars = Math.max(10, Math.min(30, Number(props.maxCharsPerLine ?? (isWordCut ? 14 : 22))));
  // Generous word spacing & positive letter tracking so words never look squished together
  const wordGapPx = Math.max(14, Math.min(48, Number(props.wordGap ?? 26)));
  const letterSpacingEm = Math.max(0, Math.min(0.1, Number(props.letterSpacingEm ?? 0.025)));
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

  // Captions are always one line: a line that would be too wide is set a little smaller instead of wrapping.
  const fit = useMemo(() => {
    if (!activeLine) return 1;
    const pen = document.createElement('canvas').getContext('2d');
    if (!pen) return 1;
    pen.font = `${isWordCut ? 800 : 900} ${fontSize}px ${isWordCut ? BRAND.fontSans : BRAND.fontDisplay}`;
    const pad = isGoldBox || isMarker ? 32 : 8;
    const wide = activeLine.words.reduce((sum, w) => {
      const txt = isWordCut ? w.word : w.word.toUpperCase();
      return sum + pen.measureText(txt).width + txt.length * letterSpacingEm * fontSize + pad;
    }, (activeLine.words.length - 1) * wordGapPx + (isGoldBox ? 60 : 40));
    return Math.max(0.55, Math.min(1, 900 / wide));
  }, [activeLine, fontSize, isWordCut, isGoldBox, isMarker, letterSpacingEm, wordGapPx]);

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
            left: 72,
            right: 72,
            ...(isCompactStrip ? { top: 0, bottom: 0 } : { top: captionY }),
            display: 'flex',
            justifyContent: 'center',
            alignItems: 'center',
            transform: `translateY(${interpolate(linePop, [0, 1], [10, 0])}px) scale(${interpolate(linePop, [0, 1], [0.95, 1])})`,
          }}
        >
          <div
            style={{
              maxWidth: 900,
              display: 'inline-flex',
              flexWrap: 'nowrap',
              justifyContent: 'center',
              alignItems: 'center',
              columnGap: Math.round(wordGapPx * fit),
              padding: isGoldBox ? '16px 28px' : '10px 20px',
              borderRadius: 22,
              background: isGoldBox ? 'rgba(5, 9, 32, 0.80)' : 'transparent',
              border: isGoldBox ? '1.5px solid rgba(227, 173, 91, 0.42)' : 'none',
              boxShadow: isGoldBox ? '0 16px 40px rgba(0, 0, 0, 0.62)' : 'none',
            }}
          >
            {activeLine.words.map((w, wi) => {
              const isActive = t >= w.start - 0.025 && t <= w.end + 0.06;
              const isSpoken = t >= w.start - 0.025;
              const accent = isKaraoke
                ? '#22C55E'
                : isMarker
                ? '#A78BFA'
                : classifyWordAccent(w.word, BRAND.goldBright, BRAND.bullish, BRAND.bearish);
              const wPop = isActive
                ? BRAND.spring({
                    frame: Math.max(0, Math.round((t - w.start) * fps)),
                    fps,
                    config: { damping: 14, stiffness: 300, mass: 0.55 },
                  })
                : 0;
              const scale = isActive ? interpolate(wPop, [0, 1], [1.0, isWordCut ? 1.07 : 1.05]) : 1.0;

              const hasPillBg = isActive && (isGoldBox || isMarker);
              const pillBg = isMarker ? '#A78BFA' : accent;
              const textColor = hasPillBg
                ? '#070B1E'
                : isWordCut
                ? '#FFFFFF'
                : isActive
                ? accent
                : isSpoken
                ? '#FFFFFF'
                : 'rgba(248, 250, 252, 0.82)';

              const strokeShadow = hasPillBg
                ? 'none'
                : isWordCut
                ? '0 4px 18px rgba(0,0,0,0.88), 0 2px 4px rgba(0,0,0,0.95)'
                : isKaraoke
                ? '0 5px 0 rgba(0,0,0,0.98), -3px -3px 0 rgba(0,0,0,0.95), 3px -3px 0 rgba(0,0,0,0.95), -3px 3px 0 rgba(0,0,0,0.95), 3px 3px 0 rgba(0,0,0,0.95), 0 10px 24px rgba(0,0,0,0.9)'
                : '0 4px 0 rgba(0,0,0,0.92), 0 8px 22px rgba(0,0,0,0.88), -2px -2px 0 rgba(0,0,0,0.88), 2px -2px 0 rgba(0,0,0,0.88), -2px 2px 0 rgba(0,0,0,0.88), 2px 2px 0 rgba(0,0,0,0.88)';

              return (
                <span
                  key={`${wi}_${w.start}`}
                  style={{
                    fontFamily: isWordCut ? BRAND.fontSans : BRAND.fontDisplay,
                    fontSize: fontSize * fit,
                    fontWeight: isWordCut ? 800 : 900,
                    textTransform: isWordCut ? 'none' : 'uppercase',
                    letterSpacing: `${letterSpacingEm}em`,
                    lineHeight: 1.24,
                    padding: hasPillBg ? '4px 16px' : '2px 4px',
                    borderRadius: isMarker ? 8 : 12,
                    background: hasPillBg ? pillBg : 'transparent',
                    color: textColor,
                    textShadow: strokeShadow,
                    transform: `scale(${scale})`,
                    display: 'inline-block',
                    whiteSpace: 'nowrap',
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


/* ── 10. Text Behind Head Hook (Transparent 1080x1920 Layer Sandwiched Between Camera & RVM Presenter) ── */
export const ShortTextBehindHeadTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const BRAND = useMotionTheme();

  const rawText = String(props.text || props.headline || 'WATCH THIS').trim().toUpperCase();
  const subtext = String(props.subtext || props.kicker || '').trim().toUpperCase();
  const accentKey = String(props.accent || 'white').toLowerCase();

  const palette: Record<string, { grad: string; glow: string; tagBg: string; tagText: string }> = {
    gold: {
      grad: 'linear-gradient(180deg, #FFF3C4 0%, #F5C451 54%, #B87D1E 100%)',
      glow: 'rgba(243, 196, 81, 0.45)',
      tagBg: 'rgba(243, 196, 81, 0.18)',
      tagText: '#F5C451',
    },
    red: {
      grad: 'linear-gradient(180deg, #FFE4E6 0%, #FB7185 45%, #E11D48 100%)',
      glow: 'rgba(225, 29, 72, 0.48)',
      tagBg: 'rgba(225, 29, 72, 0.22)',
      tagText: '#FDA4AF',
    },
    green: {
      grad: 'linear-gradient(180deg, #DCFCE7 0%, #4ADE80 50%, #16A34A 100%)',
      glow: 'rgba(34, 197, 94, 0.45)',
      tagBg: 'rgba(34, 197, 94, 0.20)',
      tagText: '#86EFAC',
    },
    white: {
      grad: 'linear-gradient(180deg, #FFFFFF 0%, #E2E8F0 65%, #94A3B8 100%)',
      glow: 'rgba(255, 255, 255, 0.36)',
      tagBg: 'rgba(15, 23, 42, 0.72)',
      tagText: '#F3CC7E',
    },
  };
  const pal = palette[accentKey] || palette.white;

  // Split into 1 or 2 punchy lines and size cleanly to span behind presenter's head without clipping edges
  const words = rawText.split(/\s+/).filter(Boolean);
  let lines: string[] = [rawText];
  if (rawText.length > 10 && words.length >= 2) {
    const mid = Math.ceil(words.length / 2);
    lines = [words.slice(0, mid).join(' '), words.slice(mid).join(' ')];
  }
  // Measure the selected typeface at a reference size. Reserve padding and the
  // largest drift/pop scale so an edit cannot cut off the first or last glyph.
  const fontSize = useMemo(() => {
    const context = typeof document !== 'undefined'
      ? document.createElement('canvas').getContext('2d') : null;
    if (context) context.font = '900 100px ' + BRAND.fontDisplay;
    const measure = (text: string) => context?.measureText(text).width ?? text.length * 100;
    const widest = Math.max(1, ...lines.map(measure));
    return Math.min(220, Math.max(1, Math.floor((width * 0.90 - 56) * 100 / widest)));
  }, [rawText, BRAND.fontDisplay, width]);

  const pop = BRAND.spring({ frame, fps, config: { damping: 14, stiffness: 190, mass: 0.75 } });
  const exitStart = Math.max(12, durationInFrames - 10);
  const exitOp = interpolate(frame, [exitStart, durationInFrames], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const driftScale = interpolate(frame, [0, Math.max(1, durationInFrames)], [0.98, 1.03], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <div
      style={{
        position: 'relative',
        width,
        height,
        background: 'transparent',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'flex-start',
        paddingTop: Math.round(height * 0.08),
        opacity: exitOp,
      }}
    >
      {subtext ? (
        <div
          style={{
            marginBottom: 12,
            padding: '7px 22px',
            borderRadius: 999,
            background: pal.tagBg,
            border: `2px solid ${withAlpha(pal.tagText, 0.6)}`,
            fontFamily: BRAND.fontMono,
            fontSize: 24,
            fontWeight: 900,
            letterSpacing: '0.16em',
            color: pal.tagText,
            boxShadow: '0 8px 24px rgba(0,0,0,0.55)',
            transform: `translateY(${interpolate(pop, [0, 1], [-18, 0])}px)`,
            opacity: interpolate(pop, [0, 0.5, 1], [0, 0.9, 1]),
          }}
        >
          {subtext}
        </div>
      ) : null}

      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          transform: `translateY(${interpolate(pop, [0, 1], [44, 0])}px) scale(${interpolate(pop, [0, 1], [0.86, 1]) * driftScale})`,
          filter: `drop-shadow(0 8px 18px rgba(0,0,0,0.88)) drop-shadow(0 0 8px ${withAlpha(pal.tagText, 0.20)})`,
        }}
      >
        {lines.map((ln, idx) => (
          <div
            key={idx}
            style={{
              fontFamily: BRAND.fontDisplay,
              fontSize,
              fontWeight: 900,
              lineHeight: 0.9,
              letterSpacing: '-0.025em',
              textAlign: 'center',
              backgroundImage: pal.grad,
              WebkitBackgroundClip: 'text',
              WebkitTextFillColor: 'transparent',
              color: '#FFFFFF',
              padding: '0 28px',
              whiteSpace: 'nowrap',
            }}
          >
            {ln}
          </div>
        ))}
      </div>
    </div>
  );
};


/* ── 11. Before / After Slider Reveal (Expected vs Actual, Bull vs Bear, 2025 vs 2026) ── */
import { ResultSplit } from './ResultSplit';

export const ShortSliderRevealTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const transparent = React.useContext(ShortTransparentContext);
  return props?.variant === 'classic' ? <ClassicShortSliderRevealTemplate props={props} /> : <ResultSplit props={props} transparent={transparent} />;
};

const ClassicShortSliderRevealTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const BRAND = useMotionTheme();

  const isSquare = height <= 1150;
  const isPresenterSafe = !isSquare && Boolean(props.presenterSafe);
  const ticker = String(props.ticker || '').toUpperCase();
  const kicker = String(props.kicker || 'BEFORE VS. AFTER').toUpperCase();
  const leftLabel = String(props.leftLabel || props.beforeLabel || 'EXPECTED').toUpperCase();
  const leftValue = String(props.leftValue || props.beforeValue || '$2.10');
  const leftSub = String(props.leftSub || props.beforeSub || 'Wall Street consensus');
  const rightLabel = String(props.rightLabel || props.afterLabel || 'ACTUAL').toUpperCase();
  const rightValue = String(props.rightValue || props.afterValue || '$2.85');
  const rightSub = String(props.rightSub || props.afterSub || 'Reported beat');
  const verdict = String(props.verdict || props.takeaway || '').trim();
  const sentiment = String(props.sentiment || 'bull').toLowerCase();
  const rightAccent = sentiment === 'bear' ? BRAND.bearish : BRAND.bullish;

  // Crisp gold divider sweeps from 85% -> 14% -> settles cleanly at 50% split so BOTH sides read effortlessly!
  const sweep1 = interpolate(frame, [8, 42], [0.84, 0.16], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.inOut(Easing.cubic),
  });
  const settle = interpolate(frame, [46, 74], [0.16, 0.50], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });
  const splitPct = frame < 46 ? sweep1 : settle;

  const cardH = isSquare ? 680 : isPresenterSafe ? 610 : 880;
  const topPad = isSquare ? 82 : isPresenterSafe ? 268 : 300;
  const enter = BRAND.spring({ frame, fps, config: { damping: 16, stiffness: 165 } });
  const maxValLen = Math.max(leftValue.length, rightValue.length, 4);
  const valFontSize = maxValLen <= 4 ? (isSquare || isPresenterSafe ? 106 : 118) : maxValLen <= 6 ? (isSquare || isPresenterSafe ? 82 : 92) : (isSquare || isPresenterSafe ? 66 : 74);

  return (
    <div style={{ position: 'relative', width, height, overflow: 'hidden' }}>
      <VerticalBackdrop glowX={50} glowY={isPresenterSafe ? 25 : 42} glowColor={rightAccent} glowIntensity={0.28} />
      <div
        style={{
          position: 'relative',
          zIndex: 2,
          padding: `${topPad}px 56px 0`,
          display: 'flex',
          flexDirection: 'column',
          gap: 22,
          transform: `translateY(${interpolate(enter, [0, 1], [32, 0])}px)`,
          opacity: interpolate(enter, [0, 0.4, 1], [0, 0.9, 1]),
        }}
      >
        <ShortHeaderBar kicker={kicker} ticker={ticker} badge="SLIDER REVEAL" accent={BRAND.gold} />

        <div
          style={{
            position: 'relative',
            width: '100%',
            height: cardH,
            borderRadius: 30,
            overflow: 'hidden',
            border: `2px solid ${withAlpha(BRAND.gold, 0.42)}`,
            boxShadow: '0 24px 64px rgba(0,0,0,0.62)',
          }}
        >
          {/* Right / After Layer (Full Width Underneath — content aligned cleanly inside right 44% half) */}
          <div
            style={{
              position: 'absolute',
              inset: 0,
              background: `linear-gradient(155deg, ${withAlpha(rightAccent, 0.24)} 0%, #071429 68%, #040B1B 100%)`,
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'flex-end',
              justifyContent: 'center',
              padding: '40px 36px 40px 54%',
              textAlign: 'right',
            }}
          >
            <div
              style={{
                padding: '8px 18px',
                borderRadius: 10,
                background: withAlpha(rightAccent, 0.22),
                border: `1.5px solid ${withAlpha(rightAccent, 0.72)}`,
                fontFamily: BRAND.fontMono,
                fontSize: 22,
                fontWeight: 900,
                color: rightAccent,
                letterSpacing: '0.1em',
              }}
            >
              {rightLabel}
            </div>
            <div
              style={{
                marginTop: 18,
                fontFamily: BRAND.fontDisplay,
                fontSize: valFontSize,
                fontWeight: 900,
                lineHeight: 0.96,
                color: '#FFFFFF',
                textShadow: `0 8px 34px ${withAlpha(rightAccent, 0.45)}`,
                whiteSpace: 'nowrap',
              }}
            >
              {rightValue}
            </div>
            <div
              style={{
                marginTop: 14,
                fontFamily: BRAND.fontSans,
                fontSize: 24,
                fontWeight: 700,
                color: '#CBD5E1',
                lineHeight: 1.25,
              }}
            >
              {rightSub}
            </div>
          </div>

          {/* Left / Before Layer (Clipped by Animated Gold Slider — content aligned cleanly inside left 44% half) */}
          <div
            style={{
              position: 'absolute',
              inset: 0,
              clipPath: `inset(0 ${Math.round((1 - splitPct) * 1000) / 10}% 0 0)`,
              background: 'linear-gradient(155deg, rgba(148,163,184,0.18) 0%, #0A1328 65%, #050918 100%)',
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'flex-start',
              justifyContent: 'center',
              padding: '40px 54% 40px 36px',
              textAlign: 'left',
            }}
          >
            <div
              style={{
                padding: '8px 18px',
                borderRadius: 10,
                background: 'rgba(148,163,184,0.16)',
                border: '1.5px solid rgba(148,163,184,0.5)',
                fontFamily: BRAND.fontMono,
                fontSize: 22,
                fontWeight: 900,
                color: '#CBD5E1',
                letterSpacing: '0.1em',
              }}
            >
              {leftLabel}
            </div>
            <div
              style={{
                marginTop: 18,
                fontFamily: BRAND.fontDisplay,
                fontSize: valFontSize,
                fontWeight: 900,
                lineHeight: 0.96,
                color: '#E2E8F0',
                whiteSpace: 'nowrap',
              }}
            >
              {leftValue}
            </div>
            <div
              style={{
                marginTop: 14,
                fontFamily: BRAND.fontSans,
                fontSize: 24,
                fontWeight: 700,
                color: '#94A3B8',
                lineHeight: 1.25,
              }}
            >
              {leftSub}
            </div>
          </div>

          {/* Glowing Brushed-Gold Vertical Slider Handle */}
          <div
            style={{
              position: 'absolute',
              top: 0,
              bottom: 0,
              left: `${splitPct * 100}%`,
              width: 5,
              transform: 'translateX(-50%)',
              background: BRAND.goldBright,
              boxShadow: `0 0 24px ${BRAND.goldBright}, 0 0 48px ${withAlpha(BRAND.gold, 0.7)}`,
            }}
          >
            <div
              style={{
                position: 'absolute',
                top: '50%',
                left: '50%',
                transform: 'translate(-50%, -50%)',
                width: 56,
                height: 56,
                borderRadius: 999,
                background: '#050B2F',
                border: `3.5px solid ${BRAND.goldBright}`,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontFamily: BRAND.fontMono,
                fontSize: 24,
                fontWeight: 900,
                color: BRAND.goldBright,
                boxShadow: '0 8px 24px rgba(0,0,0,0.8)',
              }}
            >
              ⇄
            </div>
          </div>
        </div>

        {verdict ? (
          <div
            style={{
              padding: '16px 26px',
              borderRadius: 18,
              background: 'rgba(6, 12, 34, 0.85)',
              border: `1.5px solid ${withAlpha(BRAND.gold, 0.36)}`,
              fontFamily: BRAND.fontSans,
              fontSize: 28,
              fontWeight: 800,
              color: '#F8FAFC',
              textAlign: 'center',
            }}
          >
            {verdict}
          </div>
        ) : null}
      </div>
    </div>
  );
};


/* ── 12. Rolling Big-Number Metric Odometer Counter ── */
import { ExactCounter } from './ExactCounter';

export const ShortMetricCounterTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const transparent = React.useContext(ShortTransparentContext);
  return props?.variant === 'classic' ? <ClassicShortMetricCounterTemplate props={props} /> : <ExactCounter props={props} transparent={transparent} />;
};

const ClassicShortMetricCounterTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const BRAND = useMotionTheme();

  const isSquare = height <= 1150;
  const isPresenterSafe = !isSquare && Boolean(props.presenterSafe);
  const ticker = String(props.ticker || '').toUpperCase();
  const kicker = String(props.kicker || 'KEY METRIC').toUpperCase();
  const label = String(props.label || props.title || 'Annual Run Rate');
  const sublabel = String(props.sublabel || props.context || '');
  const prefix = String(props.prefix ?? '');
  const suffix = String(props.suffix ?? '');
  const fromVal = Number.isFinite(Number(props.fromValue)) ? Number(props.fromValue) : 0;
  const toVal = Number.isFinite(Number(props.toValue)) ? Number(props.toValue) : 100;
  const decimals = Number.isFinite(Number(props.decimals)) ? Math.max(0, Math.min(2, Number(props.decimals))) : (Number.isInteger(toVal) ? 0 : 1);
  const sentiment = String(props.sentiment || 'gold').toLowerCase();
  const accent = sentiment === 'bull' ? BRAND.bullish : sentiment === 'bear' ? BRAND.bearish : BRAND.goldBright;

  const landAt = Math.min(52, Math.floor(durationInFrames * 0.68));
  const progress = interpolate(frame, [6, landAt], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.poly(5)),
  });
  const currentNum = fromVal + (toVal - fromVal) * progress;
  const formatted = decimals > 0 ? currentNum.toFixed(decimals) : Math.round(currentNum).toLocaleString('en-US');
  const displayStr = `${prefix}${formatted}${suffix}`;

  const landBump = frame >= landAt - 4
    ? BRAND.spring({ frame: frame - (landAt - 4), fps, config: { damping: 12, stiffness: 260, mass: 0.6 } })
    : 0;
  const numScale = 1 + interpolate(landBump, [0, 0.5, 1], [0, 0.06, 0]);
  const topPad = isSquare ? 88 : isPresenterSafe ? 270 : 340;

  return (
    <div style={{ position: 'relative', width, height, overflow: 'hidden' }}>
      <VerticalBackdrop glowX={50} glowY={isPresenterSafe ? 28 : 44} glowColor={accent} glowIntensity={0.34} />
      <div
        style={{
          position: 'relative',
          zIndex: 2,
          padding: `${topPad}px 58px 0`,
          display: 'flex',
          flexDirection: 'column',
          gap: 24,
        }}
      >
        <ShortHeaderBar kicker={kicker} ticker={ticker} accent={accent} />

        <div
          style={{
            borderRadius: 30,
            padding: isSquare || isPresenterSafe ? '42px 40px' : '64px 48px',
            background: 'linear-gradient(160deg, rgba(10, 19, 46, 0.92) 0%, rgba(5, 10, 26, 0.96) 100%)',
            border: `2px solid ${withAlpha(accent, 0.52)}`,
            boxShadow: `0 26px 64px rgba(0,0,0,0.62), 0 0 44px ${withAlpha(accent, 0.16)}`,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            textAlign: 'center',
          }}
        >
          <div
            style={{
              fontFamily: BRAND.fontDisplay,
              fontSize: displayStr.length > 7 ? 132 : 178,
              fontWeight: 900,
              lineHeight: 0.95,
              color: accent,
              fontVariantNumeric: 'tabular-nums',
              transform: `scale(${numScale})`,
              textShadow: `0 10px 36px ${withAlpha(accent, 0.48)}`,
            }}
          >
            {displayStr}
          </div>

          {/* Animated Progress Meter */}
          <div
            style={{
              marginTop: 26,
              width: '86%',
              height: 14,
              borderRadius: 999,
              background: 'rgba(255,255,255,0.10)',
              overflow: 'hidden',
            }}
          >
            <div
              style={{
                width: `${Math.round(progress * 100)}%`,
                height: '100%',
                borderRadius: 999,
                background: `linear-gradient(90deg, ${withAlpha(accent, 0.7)}, ${accent})`,
                boxShadow: `0 0 18px ${accent}`,
              }}
            />
          </div>

          <div
            style={{
              marginTop: 26,
              fontFamily: BRAND.fontSans,
              fontSize: 38,
              fontWeight: 900,
              color: '#FFFFFF',
              lineHeight: 1.18,
            }}
          >
            {label}
          </div>

          {sublabel ? (
            <div
              style={{
                marginTop: 10,
                fontFamily: BRAND.fontSans,
                fontSize: 26,
                fontWeight: 600,
                color: '#94A3B8',
                lineHeight: 1.3,
              }}
            >
              {sublabel}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
};


/* ── 13. Institutional Thesis Verdict Stamp (High-Conviction Slam Card) ── */
export const ShortVerdictStampTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const BRAND = useMotionTheme();

  const isSquare = height <= 1150;
  const isPresenterSafe = !isSquare && Boolean(props.presenterSafe);
  const ticker = String(props.ticker || '').toUpperCase();
  const kicker = String(props.kicker || 'THE VERDICT').toUpperCase();
  const stamp = String(props.stamp || props.verdict || 'MISPRICED').toUpperCase();
  const headline = String(props.headline || props.title || '');
  const bullets: string[] = Array.isArray(props.bullets)
    ? props.bullets.map((b: any) => String(b || '').trim()).filter(Boolean).slice(0, 3)
    : [];
  const sentiment = String(props.sentiment || 'gold').toLowerCase();
  const accent = sentiment === 'bull' ? BRAND.bullish : sentiment === 'bear' ? BRAND.bearish : BRAND.goldBright;

  // Stamp slams cleanly onto canvas at frame 8..22
  const slam = BRAND.spring({ frame: Math.max(0, frame - 8), fps, config: { damping: 12, stiffness: 290, mass: 0.7 } });
  const stampScale = interpolate(slam, [0, 1], [1.95, 1.0]);
  const stampOp = interpolate(frame, [6, 13], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const topPad = isSquare ? 82 : isPresenterSafe ? 268 : 330;

  return (
    <div style={{ position: 'relative', width, height, overflow: 'hidden' }}>
      <VerticalBackdrop glowX={50} glowY={isPresenterSafe ? 28 : 42} glowColor={accent} glowIntensity={0.32} />
      <div
        style={{
          position: 'relative',
          zIndex: 2,
          padding: `${topPad}px 56px 0`,
          display: 'flex',
          flexDirection: 'column',
          gap: 24,
        }}
      >
        <ShortHeaderBar kicker={kicker} ticker={ticker} accent={accent} />

        <div
          style={{
            borderRadius: 30,
            padding: isSquare || isPresenterSafe ? '38px 40px' : '56px 46px',
            background: 'linear-gradient(160deg, rgba(11, 20, 46, 0.94) 0%, rgba(5, 10, 26, 0.97) 100%)',
            border: `2px solid ${withAlpha(accent, 0.44)}`,
            boxShadow: '0 24px 64px rgba(0,0,0,0.65)',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: 24,
          }}
        >
          {/* Tilted Institutional Stamp */}
          <div
            style={{
              padding: '16px 42px',
              borderRadius: 18,
              border: `6px solid ${accent}`,
              background: withAlpha(accent, 0.14),
              boxShadow: `0 0 42px ${withAlpha(accent, 0.36)}`,
              transform: `rotate(-4.5deg) scale(${stampScale})`,
              opacity: stampOp,
            }}
          >
            <div
              style={{
                fontFamily: BRAND.fontDisplay,
                fontSize: stamp.length > 12 ? 78 : 104,
                fontWeight: 900,
                letterSpacing: '0.04em',
                lineHeight: 0.96,
                color: accent,
                textAlign: 'center',
              }}
            >
              {stamp}
            </div>
          </div>

          {headline ? (
            <div
              style={{
                fontFamily: BRAND.fontSans,
                fontSize: 34,
                fontWeight: 900,
                color: '#FFFFFF',
                textAlign: 'center',
                lineHeight: 1.2,
              }}
            >
              {headline}
            </div>
          ) : null}

          {bullets.length > 0 ? (
            <div style={{ width: '100%', display: 'flex', flexDirection: 'column', gap: 12 }}>
              {bullets.map((b, i) => {
                const bp = BRAND.spring({ frame: Math.max(0, frame - (18 + i * 7)), fps, config: { damping: 16, stiffness: 190 } });
                return (
                  <div
                    key={i}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 14,
                      padding: '12px 18px',
                      borderRadius: 14,
                      background: 'rgba(255,255,255,0.05)',
                      borderLeft: `4px solid ${accent}`,
                      transform: `translateX(${interpolate(bp, [0, 1], [-22, 0])}px)`,
                      opacity: interpolate(bp, [0, 0.5, 1], [0, 0.85, 1]),
                    }}
                  >
                    <span style={{ fontFamily: BRAND.fontSans, fontSize: 26, fontWeight: 700, color: '#E2E8F0', lineHeight: 1.25 }}>
                      {b}
                    </span>
                  </div>
                );
              })}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
};
