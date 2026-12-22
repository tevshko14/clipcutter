import { comparableValues, isNegative, signedBars } from './chartScale';
import React from 'react';
import { Easing, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import { BRAND as DEFAULT_BRAND, GlassPill, StageBackdrop, useMotionTheme, withAlpha } from './theme';

const toF = (sec: number, fps: number) => Math.max(0, Math.round(sec * fps));

/* ── 1. STAT HERO (3D Fanned Report Stack OR Big Kinetic Metric Counter) ── */
import { FilingCounter } from './FilingCounter';

export const StatHeroTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicStatHeroTemplate props={props} /> : <FilingCounter props={props} />;
};

const ClassicStatHeroTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pill = String(props.pill || 'KEY FIGURE');
  const docHeader = String(props.docHeader || 'Research Report');
  const docTitle = String(props.docTitle || 'Q4 ANALYSIS');
  const docSub = String(props.docSub || 'Fundamentals of Investing');
  const prefix = String(props.prefix || '');
  const suffix = String(props.suffix || '');
  const statNumber = Number(props.statNumber ?? 100);
  const statUnit = String(props.statUnit || '');
  const decimals = Math.min(12, Math.max(0, Math.trunc(Number(props.decimals ?? (Number.isInteger(statNumber) ? 0 : 1))) || 0));
  const sentiment = String(props.sentiment || 'gold'); // 'gold' | 'bullish' | 'bearish'

  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 120 } });
  const fan = spring({ frame: frame - toF(0.28, fps), fps, config: { damping: 15, stiffness: 90 } });
  const lineP = interpolate(frame, [toF(0.6, fps), toF(1.1, fps)], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });
  const curVal = interpolate(frame, [toF(0.75, fps), toF(1.5, fps)], [0, statNumber], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.poly(5)),
  });
  const numPop = spring({ frame: frame - toF(0.7, fps), fps, config: { damping: 15, stiffness: 140 } });
  const unitPop = spring({ frame: frame - toF(1.1, fps), fps, config: { damping: 16, stiffness: 130 } });

  const grad = BRAND.isPaper
    ? sentiment === 'bullish'
      ? `linear-gradient(180deg, ${BRAND.bullish} 0%, #0E6B4E 100%)`
      : sentiment === 'bearish'
      ? `linear-gradient(180deg, ${BRAND.bearish} 0%, #991B1B 100%)`
      : `linear-gradient(180deg, ${BRAND.gold} 0%, ${BRAND.goldMid} 100%)`
    : sentiment === 'bullish'
    ? `linear-gradient(180deg, #dcfff5 0%, ${BRAND.bullish} 60%, #159976 100%)`
    : sentiment === 'bearish'
    ? `linear-gradient(180deg, #ffe0e4 0%, ${BRAND.bearish} 60%, #b82b3a 100%)`
    : `linear-gradient(180deg, #fff6df 0%, ${BRAND.goldBright} 52%, ${BRAND.goldMid} 100%)`;

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <StageBackdrop glowX={55} glowY={104} glowIntensity={0.36} />
      <div
        style={{
          position: 'absolute',
          inset: 0,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          transform: `translateY(${Math.sin(frame / (fps * 0.5)) * 5}px)`,
        }}
      >
        <div
          style={{
            position: 'relative',
            width: 540,
            height: 600,
            marginLeft: -110,
            perspective: 1400,
            transform: `translateX(${interpolate(fan, [0, 1], [100, -35])}px) scale(${interpolate(enter, [0, 1], [0.86, 1])})`,
            opacity: interpolate(enter, [0, 0.35, 1], [0, 0.9, 1]),
          }}
        >
          {[5, 4, 3, 2, 1].map((d) => (
            <div
              key={d}
              style={{
                position: 'absolute',
                left: 30,
                top: 70,
                width: 420,
                height: 495,
                borderRadius: 14,
                background: `linear-gradient(155deg, rgba(${225 - d * 18},${228 - d * 16},${238 - d * 14},0.94) 0%, rgba(${175 - d * 18},${182 - d * 16},${202 - d * 14},0.9) 100%)`,
                border: `1px solid ${withAlpha(BRAND.gold, 0.28)}`,
                boxShadow: '-10px 16px 38px rgba(2,4,18,0.52)',
                transform: `translate3d(${d * 34 * fan}px, ${-d * 9 * fan}px, ${-d * 26}px) rotateY(${15 + d * 1.3}deg) scale(${1 - d * 0.022})`,
                opacity: interpolate(fan, [0, 0.2, 1], [0, 0.7, 0.94 - d * 0.09]),
              }}
            />
          ))}
          <div
            style={{
              position: 'absolute',
              left: 30,
              top: 70,
              width: 420,
              height: 495,
              borderRadius: 14,
              background: 'linear-gradient(165deg, #ffffff 0%, #f1f4fa 100%)',
              border: `2px solid ${BRAND.gold}`,
              boxShadow: `0 0 42px ${withAlpha(BRAND.gold, 0.32)}, 0 28px 65px rgba(2,4,18,0.75)`,
              transform: `rotateY(${interpolate(fan, [0, 1], [6, 15])}deg)`,
              padding: '58px 42px',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
            }}
          >
            <div style={{ fontFamily: BRAND.fontSerif, fontStyle: 'italic', fontSize: 26, color: '#141a33', marginTop: 22 }}>
              {docHeader}
            </div>
            <div style={{ marginBottom: 34 }}>
              <div style={{ fontFamily: BRAND.fontSerif, fontSize: 32, fontWeight: 700, letterSpacing: '0.12em', color: '#050B2F' }}>
                {docTitle}
              </div>
              <div style={{ fontFamily: BRAND.fontSerif, fontSize: 21, color: '#475569', marginTop: 14 }}>{docSub}</div>
            </div>
          </div>
          <div style={{ position: 'absolute', left: 68, top: 38, zIndex: 10 }}>
            <GlassPill label={pill} icon="doc" delaySec={0.2} />
          </div>
        </div>

        <svg width="165" height="120" viewBox="0 0 165 120" style={{ marginLeft: 30, marginRight: 18, overflow: 'visible' }}>
          <path
            d="M 0 78 L 60 78 L 102 42 L 160 42"
            fill="none"
            stroke={withAlpha(BRAND.goldBright, 0.72)}
            strokeWidth="2.5"
            strokeDasharray="8 7"
            strokeDashoffset={interpolate(lineP, [0, 1], [240, 0])}
            opacity={lineP}
          />
        </svg>

        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            minWidth: 360,
            transform: `translateY(${interpolate(numPop, [0, 1], [26, 0])}px) scale(${interpolate(numPop, [0, 1], [0.88, 1])})`,
            opacity: interpolate(numPop, [0, 0.4, 1], [0, 0.92, 1]),
          }}
        >
          <div
            style={{
              fontFamily: BRAND.fontDisplay,
              fontSize: 152,
              fontWeight: 800,
              lineHeight: 0.96,
              letterSpacing: '-0.04em',
              backgroundImage: grad,
              backgroundClip: 'text',
              WebkitBackgroundClip: 'text',
              WebkitTextFillColor: 'transparent',
              filter: BRAND.isPaper ? `drop-shadow(0 4px 10px ${withAlpha(BRAND.text, 0.14)})` : `drop-shadow(0 0 34px ${withAlpha(BRAND.gold, 0.34)})`,
              fontVariantNumeric: 'tabular-nums',
              whiteSpace: 'nowrap',
            }}
          >
            {prefix}
            {curVal.toFixed(decimals)}
            {suffix}
          </div>
          {statUnit && (
            <div
              style={{
                fontFamily: BRAND.fontSans,
                fontSize: 36,
                fontWeight: 600,
                color: BRAND.text,
                marginTop: 12,
                opacity: unitPop,
                transform: `translateY(${interpolate(unitPop, [0, 1], [12, 0])}px)`,
                textAlign: 'center',
              }}
            >
              {statUnit}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

/* ── 2. CHECKLIST OVERLAY (Transparent Floating Glass Card over V1 Talking Head!) ── */
import { ActiveCheck } from './ActiveCheck';

export const ChecklistOverlayTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicChecklistOverlayTemplate props={props} /> : <ActiveCheck props={props} />;
};

const ClassicChecklistOverlayTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pill = String(props.pill || 'KEY TAKEAWAYS');
  const onLeft = String(props.overlaySide || '').toLowerCase() === 'left';
  const rawItems = Array.isArray(props.items) ? props.items : [];
  const items = rawItems.slice(0, 4).map((it: any, idx: number) => ({
    text: String(it.text || ''),
    positive: it.positive !== false,
    delaySec: Number(it.delaySec ?? 0.35 + idx * 1.1),
  }));

  const cardIn = spring({ frame, fps, config: { damping: 16, stiffness: 150 } });

  return (
    <div style={{ position: 'absolute', inset: 0, background: 'transparent' }}>
      <div
        style={{
          position: 'absolute',
          ...(onLeft ? { left: 78 } : { right: 78 }),
          top: 240,
          width: 580,
          transform: `translateX(${interpolate(cardIn, [0, 1], [onLeft ? -90 : 90, 0])}px) scale(${interpolate(cardIn, [0, 1], [0.94, 1])})`,
          opacity: interpolate(cardIn, [0, 0.35, 1], [0, 0.92, 1]),
        }}
      >
        <div
          style={{
            position: 'relative',
            padding: '60px 34px 34px 34px',
            borderRadius: 26,
            background: `linear-gradient(155deg, ${withAlpha(BRAND.bgCard, 0.90)} 0%, ${withAlpha(BRAND.bgCard, 0.94)} 100%)`,
            border: `1.8px solid ${withAlpha(BRAND.gold, 0.72)}`,
            boxShadow: `0 0 36px ${withAlpha(BRAND.gold, 0.22)}, 0 28px 65px rgba(2,4,18,0.72)`,
            display: 'flex',
            flexDirection: 'column',
            gap: 20,
          }}
        >
          <div style={{ position: 'absolute', left: 30, top: -30 }}>
            <GlassPill label={pill} icon="doc" delaySec={0.05} style={{ fontSize: 22, padding: '8px 20px 8px 10px' }} />
          </div>
          {items.map((item, i) => {
            const p = spring({ frame: frame - toF(item.delaySec, fps), fps, config: { damping: 15, stiffness: 170 } });
            return (
              <div
                key={i}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 16,
                  padding: '14px 18px',
                  borderRadius: 16,
                  background: item.positive ? `${withAlpha(BRAND.bullish, 0.11)}` : `${withAlpha(BRAND.bearish, 0.12)}`,
                  border: item.positive ? `1px solid ${withAlpha(BRAND.bullish, 0.36)}` : `1px solid ${withAlpha(BRAND.bearish, 0.38)}`,
                  transform: `translateY(${interpolate(p, [0, 1], [16, 0])}px)`,
                  opacity: interpolate(p, [0, 0.35, 1], [0, 0.92, 1]),
                }}
              >
                <div
                  style={{
                    width: 36,
                    height: 36,
                    borderRadius: 10,
                    background: item.positive ? `${withAlpha(BRAND.bullish, 0.2)}` : `${withAlpha(BRAND.bearish, 0.2)}`,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    flexShrink: 0,
                    color: item.positive ? BRAND.bullish : BRAND.bearish,
                    fontWeight: 900,
                    fontSize: 22,
                    fontFamily: BRAND.fontSans,
                  }}
                >
                  {item.positive ? '✓' : '✕'}
                </div>
                <div style={{ fontFamily: BRAND.fontSans, fontSize: 29, fontWeight: 600, color: BRAND.text, letterSpacing: '-0.015em' }}>
                  {item.text}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};

/* ── 3. NEWS HEADLINE CALLOUT (Source Pill + Blurred Article + Magnified Highlight Lens) ── */
import { MarkedEdition } from './MarkedEdition';

export const NewsCalloutTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) =>
  props?.variant === 'classic'
    ? <ClassicNewsCalloutTemplate props={props} />
    : <MarkedEdition props={props} />;

const ClassicNewsCalloutTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sourcePill = String(props.sourcePill || 'Market News');
  const sectionLabel = String(props.sectionLabel || 'MARKETS');
  const headline = String(props.headline || 'Major market development reported');
  const highlight = String(props.highlight || headline.split(' ').slice(0, 4).join(' '));
  const snippet = String(props.snippet || '');
  const sentiment = String(props.sentiment || 'gold'); // 'gold' | 'bullish' | 'bearish'

  const hlColor = sentiment === 'bullish' ? BRAND.bullish : sentiment === 'bearish' ? BRAND.bearish : BRAND.goldBright;
  const cardIn = spring({ frame, fps, config: { damping: 16, stiffness: 135 } });
  const lensIn = spring({ frame: frame - toF(0.55, fps), fps, config: { damping: 14, stiffness: 160 } });
  const hlPct = interpolate(frame, [toF(0.75, fps), toF(1.25, fps)], [0, 100], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <StageBackdrop glowX={50} glowY={106} glowIntensity={0.36} />
      <div
        style={{
          position: 'absolute',
          inset: 0,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          transform: `scale(${interpolate(cardIn, [0, 1], [0.92, 1])})`,
          opacity: interpolate(cardIn, [0, 0.35, 1], [0, 0.92, 1]),
        }}
      >
        <div style={{ position: 'relative', width: 1520, height: 800 }}>
          <div style={{ position: 'absolute', left: '50%', top: -32, transform: 'translateX(-50%)', zIndex: 30 }}>
            <GlassPill label={sourcePill} icon="doc" delaySec={0.05} />
          </div>
          <div
            style={{
              width: '100%',
              height: '100%',
              borderRadius: 30,
              background: '#f7f9fc',
              border: `2.2px solid ${BRAND.gold}`,
              boxShadow: `0 0 46px ${withAlpha(BRAND.gold, 0.28)}, 0 32px 72px rgba(2,4,18,0.8)`,
              overflow: 'hidden',
              position: 'relative',
            }}
          >
            <div
              style={{
                height: 112,
                background: `linear-gradient(180deg, ${BRAND.bgCardElevated} 0%, ${BRAND.bgNavy} 100%)`,
                padding: '34px 70px 0 70px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                filter: `blur(${interpolate(lensIn, [0, 1], [0, 3.2])}px)`,
              }}
            >
              <div style={{ fontFamily: BRAND.fontDisplay, fontSize: 40, fontWeight: 800, letterSpacing: '0.07em', color: BRAND.goldBright }}>
                {sectionLabel}
              </div>
              <div style={{ fontFamily: BRAND.fontSans, fontSize: 19, color: 'rgba(255,255,255,0.55)', letterSpacing: '0.08em' }}>
                FUNDAMENTALS BRIEF
              </div>
            </div>
            <div style={{ padding: '44px 70px', fontFamily: BRAND.fontSans, filter: `blur(${interpolate(lensIn, [0, 1], [0, 2.8])}px)` }}>
              <div style={{ fontSize: 48, fontWeight: 700, lineHeight: 1.24, color: '#0b1228', letterSpacing: '-0.02em' }}>
                {headline}
              </div>
              <div style={{ marginTop: 30, paddingTop: 22, borderTop: '1px solid #d5dde8', fontSize: 26, lineHeight: 1.58, color: '#475569' }}>
                {snippet || 'Key market catalyst highlighted directly from latest filings and institutional coverage.'}
              </div>
            </div>
            <div style={{ position: 'absolute', inset: 0, background: `rgba(5, 11, 47, ${interpolate(lensIn, [0, 1], [0, 0.54])})` }} />
          </div>

          <div
            style={{
              position: 'absolute',
              left: '50%',
              top: 235,
              maxWidth: 1360,
              transform: `translateX(-50%) scale(${interpolate(lensIn, [0, 1], [0.78, 1.04])})`,
              opacity: interpolate(lensIn, [0, 0.25, 1], [0, 0.95, 1]),
              padding: '24px 48px',
              borderRadius: 999,
              background: 'linear-gradient(180deg, #ffffff 0%, #f4f7fc 100%)',
              border: `3px solid ${BRAND.gold}`,
              boxShadow: `0 0 56px ${withAlpha(BRAND.gold, 0.42)}, 0 26px 65px rgba(2,4,18,0.82)`,
              fontFamily: BRAND.fontSans,
              fontSize: 50,
              fontWeight: 800,
              color: '#050B2F',
              letterSpacing: '-0.02em',
              textAlign: 'center',
              zIndex: 40,
            }}
          >
            <span
              style={{
                padding: '6px 20px',
                borderRadius: 14,
                background: `linear-gradient(90deg, ${hlColor} ${hlPct}%, transparent ${hlPct}%)`,
                color: sentiment === 'bearish' && hlPct > 50 ? '#ffffff' : '#050B2F',
              }}
            >
              {highlight}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
};

/* ── 4. QUOTE HIGHLIGHT (Clean White Document Card + Animated Gold/Mint Highlighter Sweep) ── */
export const QuoteHighlightTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pill = String(props.pill || 'KEY QUOTE');
  const source = String(props.source || 'Management Commentary');
  const beforeText = String(props.beforeText || '');
  const highlightText = String(props.highlightText || props.quote || '');
  const afterText = String(props.afterText || '');

  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 135 } });
  const hlPct = interpolate(frame, [toF(0.65, fps), toF(1.55, fps)], [0, 100], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <StageBackdrop glowX={50} glowY={105} glowIntensity={0.34} />
      <div
        style={{
          position: 'absolute',
          inset: 0,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          transform: `scale(${interpolate(enter, [0, 1], [0.94, 1])})`,
          opacity: interpolate(enter, [0, 0.3, 1], [0, 0.92, 1]),
        }}
      >
        <div style={{ position: 'relative', width: 1460, minHeight: 680 }}>
          <div style={{ position: 'absolute', left: '50%', top: -32, transform: 'translateX(-50%)', zIndex: 20 }}>
            <GlassPill label={pill} icon="check" delaySec={0.08} />
          </div>
          <div
            style={{
              width: '100%',
              minHeight: 680,
              borderRadius: 30,
              background: '#ffffff',
              border: `2.5px solid ${BRAND.gold}`,
              boxShadow: `0 0 48px ${withAlpha(BRAND.gold, 0.28)}, 0 30px 72px rgba(2,4,18,0.8)`,
              padding: '96px 108px 72px 108px',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
            }}
          >
            <div style={{ fontFamily: BRAND.fontSerif, fontSize: 40, lineHeight: 1.56, color: '#64748b' }}>
              {beforeText && <span>{beforeText} </span>}
              <span
                style={{
                  color: '#050B2F',
                  fontWeight: 700,
                  padding: '3px 10px',
                  borderRadius: 8,
                  background: `linear-gradient(90deg, ${BRAND.goldBright} ${hlPct}%, transparent ${hlPct}%)`,
                  boxDecorationBreak: 'clone',
                  WebkitBoxDecorationBreak: 'clone',
                }}
              >
                {highlightText}
              </span>
              {afterText && <span> {afterText}</span>}
            </div>
            <div style={{ fontFamily: BRAND.fontSans, fontSize: 23, fontWeight: 600, color: '#475569', marginTop: 42, borderTop: '1px solid #e2e8f0', paddingTop: 22 }}>
              — {source}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

/* ── 5. CATALYST CHART (Real Yahoo Finance Stock Curve + Stacked Catalyst Cards!) ── */
import { EventPins } from './EventPins';

export const CatalystChartTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicCatalystChartTemplate props={props} /> : <EventPins props={props} />;
};

const ClassicCatalystChartTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const ticker = String(props.ticker || 'STOCK').toUpperCase();
  const companyName = String(props.companyName || ticker);
  const headline = String(props.headline || `${ticker} Price Action & Catalysts`);
  const priceBadge = String(props.priceBadge || '');
  const pinLabel = String(props.pinLabel || 'Key Level');
  const rightKicker = String(props.rightKicker || 'KEY CATALYSTS');
  const rightTitle = String(props.rightTitle || 'What Changed Underneath');

  // Accept real Yahoo Finance numeric price points if fetched, otherwise clean fallback curve
  const rawPts: number[] =
    Array.isArray(props.pricePoints) && props.pricePoints.length >= 6
      ? props.pricePoints.map(Number)
      : [48, 54, 46, 62, 58, 80, 96, 88, 124, 165, 220, 185, 210, 155, 118, 84];
  const minP = Math.min(...rawPts);
  const maxP = Math.max(...rawPts);
  const span = Math.max(0.01, maxP - minP);
  const svgW = 910;
  const svgH = 380;
  const coords = rawPts.map((v, idx) => {
    const x = (idx / Math.max(1, rawPts.length - 1)) * svgW;
    const y = 345 - ((v - minP) / span) * 285;
    return [Math.round(x), Math.round(y)] as [number, number];
  });
  const pathD = coords.map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt[0]} ${pt[1]}`).join(' ');
  const areaD = `${pathD} L ${svgW} 400 L 0 400 Z`;
  const lastPt = coords[coords.length - 1];
  const isUp = rawPts[rawPts.length - 1] >= rawPts[0];
  const lineColor = isUp ? BRAND.bullish : BRAND.bearish;

  const rawCats = Array.isArray(props.catalysts) ? props.catalysts : [];
  const catalysts = rawCats.slice(0, 4).map((c: any, idx: number) => ({
    title: String(c.title || ''),
    subtitle: String(c.subtitle || ''),
    tag: String(c.tag || 'CATALYST'),
    delaySec: Number(c.delaySec ?? 0.9 + idx * 0.95),
  }));

  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 135 } });
  const drawP = interpolate(frame, [toF(0.1, fps), toF(1.6, fps)], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });
  const totalLen = 2400;

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <StageBackdrop glowX={46} glowY={106} glowIntensity={0.36} />
      <div style={{ position: 'absolute', inset: 0, padding: '72px 66px', display: 'flex', gap: 40, alignItems: 'center', opacity: enter }}>
        <div style={{ position: 'relative', width: 1040, height: 830 }}>
          <div style={{ position: 'absolute', left: 36, top: -30, zIndex: 20 }}>
            <GlassPill label={`${ticker} · ${companyName}`} icon="doc" delaySec={0.05} />
          </div>
          <div
            style={{
              width: '100%',
              height: '100%',
              borderRadius: 28,
              background: `linear-gradient(165deg, ${withAlpha(BRAND.bgCard, 0.95)} 0%, ${withAlpha(BRAND.bgCard, 0.98)} 100%)`,
              border: `2px solid ${withAlpha(BRAND.gold, 0.72)}`,
              boxShadow: `0 0 42px ${withAlpha(BRAND.gold, 0.22)}, 0 28px 66px rgba(2,4,18,0.8)`,
              padding: '72px 48px 42px 48px',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', fontFamily: BRAND.fontSans }}>
              <div>
                <div style={{ fontSize: 20, color: BRAND.textMuted, letterSpacing: '0.06em', textTransform: 'uppercase' }}>
                  {props.dateRange || '1-Year Price Action'}
                </div>
                <div style={{ fontSize: 34, fontWeight: 700, color: BRAND.text, marginTop: 4 }}>{headline}</div>
              </div>
              {(priceBadge || rawPts.length > 0) && (
                <div
                  style={{
                    padding: '8px 20px',
                    borderRadius: 12,
                    background: `${withAlpha(BRAND.gold, 0.16)}`,
                    border: `1.5px solid ${withAlpha(BRAND.gold, 0.65)}`,
                    fontSize: 27,
                    fontWeight: 800,
                    color: BRAND.goldBright,
                  }}
                >
                  {priceBadge || `$${rawPts[rawPts.length - 1].toFixed(2)}`}
                </div>
              )}
            </div>

            <div style={{ position: 'relative', width: 940, height: 440, marginTop: 14 }}>
              <svg viewBox="0 0 950 420" style={{ width: '100%', height: '100%', overflow: 'visible' }}>
                <defs>
                  <linearGradient id="catArea" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={lineColor} stopOpacity="0.30" />
                    <stop offset="100%" stopColor={lineColor} stopOpacity="0.0" />
                  </linearGradient>
                </defs>
                {[60, 155, 250, 345].map((y, idx) => {
                  const val = maxP - (idx / 3) * span;
                  return (
                    <g key={y}>
                      <line x1="0" y1={y} x2={svgW} y2={y} stroke="rgba(255,255,255,0.08)" strokeWidth="1" />
                      <text x={svgW + 12} y={y + 6} fill="#7e8eb0" fontSize="17" fontFamily={BRAND.fontSans}>
                        ${val >= 100 ? val.toFixed(0) : val.toFixed(1)}
                      </text>
                    </g>
                  );
                })}
                <line x1="0" y1={lastPt[1]} x2={svgW} y2={lastPt[1]} stroke={BRAND.gold} strokeWidth="2" strokeDasharray="9 7" opacity={0.72} />
                <path d={areaD} fill="url(#catArea)" opacity={drawP * 0.85} />
                <path
                  d={pathD}
                  fill="none"
                  stroke={lineColor}
                  strokeWidth="4.5"
                  strokeLinejoin="round"
                  strokeLinecap="round"
                  strokeDasharray={totalLen}
                  strokeDashoffset={totalLen * (1 - drawP)}
                  style={{ filter: `drop-shadow(0 0 12px ${lineColor}88)` }}
                />
                <g transform={`translate(${lastPt[0]}, ${lastPt[1]})`} opacity={interpolate(drawP, [0.85, 1], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })}>
                  <circle r="18" fill={`${lineColor}38`} />
                  <circle r="8" fill="#ffffff" stroke={lineColor} strokeWidth="3.5" />
                </g>
              </svg>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', fontFamily: BRAND.fontSans, fontSize: 18, color: '#7f8eb0' }}>
              <span>{props.startLabel || '12M Ago'}</span>
              <span style={{ color: BRAND.goldBright, fontWeight: 700 }}>{pinLabel}</span>
              <span style={{ color: BRAND.text, fontWeight: 700 }}>{props.endLabel || 'Latest'}</span>
            </div>
          </div>
        </div>

        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 20 }}>
          <div style={{ fontFamily: BRAND.fontSans }}>
            <div style={{ fontSize: 18, fontWeight: 700, color: BRAND.goldBright, letterSpacing: '0.09em', textTransform: 'uppercase' }}>
              {rightKicker}
            </div>
            <div style={{ fontSize: 36, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.02em', marginTop: 4 }}>{rightTitle}</div>
          </div>

          {catalysts.map((c, idx) => {
            const p = spring({ frame: frame - toF(c.delaySec, fps), fps, config: { damping: 14, stiffness: 165 } });
            return (
              <div
                key={idx}
                style={{
                  padding: '22px 26px',
                  borderRadius: 20,
                  background: `linear-gradient(145deg, ${withAlpha(BRAND.bgCard, 0.94)} 0%, ${withAlpha(BRAND.bgCard, 0.97)} 100%)`,
                  border: `1.8px solid ${withAlpha(BRAND.gold, 0.62)}`,
                  boxShadow: `0 0 26px ${withAlpha(BRAND.gold, 0.16)}, 0 18px 42px rgba(2,4,18,0.68)`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 16,
                  transform: `translateX(${interpolate(p, [0, 1], [80, 0])}px)`,
                  opacity: interpolate(p, [0, 0.3, 1], [0, 0.92, 1]),
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
                  <div
                    style={{
                      width: 46,
                      height: 46,
                      borderRadius: 13,
                      background: `${withAlpha(BRAND.bullish, 0.14)}`,
                      border: `1.5px solid ${withAlpha(BRAND.bullish, 0.55)}`,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      color: BRAND.bullish,
                      fontFamily: BRAND.fontSans,
                      fontSize: 26,
                      fontWeight: 800,
                      flexShrink: 0,
                    }}
                  >
                    +
                  </div>
                  <div style={{ fontFamily: BRAND.fontSans }}>
                    <div style={{ fontSize: 27, fontWeight: 700, color: BRAND.text }}>{c.title}</div>
                    {c.subtitle && <div style={{ fontSize: 19, color: BRAND.textMuted, marginTop: 3 }}>{c.subtitle}</div>}
                  </div>
                </div>
                <span
                  style={{
                    fontFamily: BRAND.fontSans,
                    fontSize: 15,
                    fontWeight: 700,
                    padding: '6px 13px',
                    borderRadius: 999,
                    background: `${withAlpha(BRAND.gold, 0.16)}`,
                    border: `1px solid ${withAlpha(BRAND.gold, 0.42)}`,
                    color: BRAND.goldBright,
                    whiteSpace: 'nowrap',
                  }}
                >
                  {c.tag}
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};

/* ── 6. TIME REWIND (Date Reel + Stock Entry Ticket) ── */
import { RewindDial } from './RewindDial';

export const TimeRewindTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) =>
  props?.variant === 'classic'
    ? <ClassicTimeRewindTemplate props={props} />
    : <RewindDial props={props} />;

const ClassicTimeRewindTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pillLabel = String(props.pill || 'Rewind');
  const targetDate = String(props.targetDate || 'SEP 2025');
  const ticker = String(props.ticker || 'NBIS').toUpperCase();
  const companyName = String(props.companyName || ticker);
  const priceText = String(props.priceText || '$80');
  const subLabel = String(props.subLabel || 'per share');

  const reelItems = ['TODAY', '2 MONTHS AGO', '6 MONTHS AGO', targetDate];
  const rewindP = interpolate(frame, [toF(0.1, fps), toF(1.1, fps)], [0, reelItems.length - 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });
  const ticketIn = spring({ frame: frame - toF(1.0, fps), fps, config: { damping: 14, stiffness: 155 } });
  const itemH = 104;

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <StageBackdrop glowX={50} glowY={105} glowIntensity={0.36} />
      <div style={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 36 }}>
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 22, transform: `translateY(${interpolate(ticketIn, [0, 1], [55, -24])}px)` }}>
          <GlassPill label={pillLabel} icon="clock" delaySec={0.05} />
          <div
            style={{
              width: 680,
              height: itemH,
              borderRadius: 24,
              background: `linear-gradient(180deg, ${withAlpha(BRAND.bgCard, 0.94)} 0%, ${withAlpha(BRAND.bgCard, 0.98)} 100%)`,
              border: `2px solid ${BRAND.gold}`,
              boxShadow: `0 0 42px ${withAlpha(BRAND.gold, 0.28)}, 0 24px 60px rgba(2,4,18,0.75)`,
              overflow: 'hidden',
            }}
          >
            <div style={{ transform: `translateY(${-rewindP * itemH}px)` }}>
              {reelItems.map((m, i) => (
                <div
                  key={m}
                  style={{
                    height: itemH,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 16,
                    fontFamily: BRAND.fontDisplay,
                    fontSize: 50,
                    fontWeight: 800,
                    letterSpacing: '0.05em',
                    color: i === reelItems.length - 1 ? BRAND.goldBright : BRAND.textMuted,
                  }}
                >
                  <span style={{ fontSize: 32 }}>&#8634;</span>
                  <span>{m}</span>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div
          style={{
            width: 820,
            padding: '34px 48px',
            borderRadius: 30,
            background: BRAND.isPaper ? BRAND.panelGradient : `linear-gradient(155deg, rgba(18, 24, 64, 0.95) 0%, ${withAlpha(BRAND.bgCard, 0.98)} 100%)`,
            border: `2.2px solid ${BRAND.gold}`,
            boxShadow: `0 0 54px ${withAlpha(BRAND.gold, 0.28)}, 0 30px 70px rgba(2,4,18,0.8)`,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            transform: `translateY(${interpolate(ticketIn, [0, 1], [50, -8])}px) scale(${interpolate(ticketIn, [0, 1], [0.88, 1])})`,
            opacity: interpolate(ticketIn, [0, 0.3, 1], [0, 0.92, 1]),
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 24 }}>
            <div
              style={{
                width: 84,
                height: 84,
                borderRadius: 22,
                background: `linear-gradient(135deg, ${BRAND.goldBright} 0%, ${BRAND.goldMid} 100%)`,
                color: '#050B2F',
                fontFamily: BRAND.fontSans,
                fontSize: 34,
                fontWeight: 900,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              {ticker.slice(0, 2)}
            </div>
            <div style={{ fontFamily: BRAND.fontSans }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                <span style={{ fontSize: 44, fontWeight: 800, color: BRAND.text }}>{ticker}</span>
                <span style={{ fontSize: 17, fontWeight: 700, padding: '5px 14px', borderRadius: 999, background: `${withAlpha(BRAND.gold, 0.16)}`, border: `1px solid ${withAlpha(BRAND.gold, 0.55)}`, color: BRAND.goldBright }}>
                  KEY ENTRY
                </span>
              </div>
              <div style={{ fontSize: 24, color: BRAND.textMuted, marginTop: 4 }}>{companyName}</div>
            </div>
          </div>
          <div style={{ textAlign: 'right', fontFamily: BRAND.fontSans }}>
            <div style={{ fontSize: 76, fontWeight: 800, lineHeight: 1, color: BRAND.goldBright }}>{priceText}</div>
            <div style={{ fontSize: 20, color: BRAND.textMuted, marginTop: 6 }}>{subLabel}</div>
          </div>
        </div>
      </div>
    </div>
  );
};

/* ── 7. DRAWDOWN / ALERT OVERLAY (Transparent ProRes 4444 Mini-Chart over V1!) ── */
import { MoveBadge } from './MoveBadge';

export const DrawdownOverlayTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) =>
  props?.variant === 'classic'
    ? <ClassicDrawdownOverlayTemplate props={props} />
    : <MoveBadge props={props} />;

const ClassicDrawdownOverlayTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pill = String(props.pill || 'MARKET DRAWDOWN');
  const leftLabel = String(props.leftLabel || 'Volatility Pullback');
  const badgeText = String(props.badgeText || 'Revisit Fundamentals');
  const bullish = Boolean(props.bullish);
  const onLeft = String(props.overlaySide || '').toLowerCase() === 'left';

  const cardIn = spring({ frame, fps, config: { damping: 15, stiffness: 155 } });
  const drawP = interpolate(frame, [toF(0.18, fps), toF(0.95, fps)], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });
  const accent = bullish ? BRAND.bullish : BRAND.bearish;
  const lineD = bullish
    ? 'M 10 150 L 72 136 L 130 144 L 195 102 L 265 112 L 340 58 L 410 38'
    : 'M 10 38 L 62 28 L 112 52 L 160 44 L 222 108 L 274 96 L 348 156 L 410 144';
  const endY = bullish ? 38 : 144;

  return (
    <div style={{ position: 'absolute', inset: 0, background: 'transparent' }}>
      <div
        style={{
          position: 'absolute',
          ...(onLeft ? { left: 74 } : { right: 74 }),
          top: 245,
          width: 500,
          transform: `translateX(${interpolate(cardIn, [0, 1], [onLeft ? -80 : 80, 0])}px) scale(${interpolate(cardIn, [0, 1], [0.92, 1])})`,
          opacity: interpolate(cardIn, [0, 0.35, 1], [0, 0.92, 1]),
        }}
      >
        <div
          style={{
            position: 'relative',
            padding: '54px 32px 30px 32px',
            borderRadius: 26,
            background: `linear-gradient(155deg, ${withAlpha(BRAND.bgCard, 0.90)} 0%, ${withAlpha(BRAND.bgCard, 0.94)} 100%)`,
            border: `1.8px solid ${accent}88`,
            boxShadow: `0 0 34px ${accent}30, 0 28px 65px rgba(2,4,18,0.72)`,
          }}
        >
          <div style={{ position: 'absolute', left: 26, top: -28 }}>
            <GlassPill label={pill} icon={bullish ? 'check' : 'alert'} delaySec={0.04} accentColor={accent} style={{ fontSize: 20, padding: '7px 18px 7px 10px' }} />
          </div>
          <svg viewBox="0 0 430 185" style={{ width: '100%', height: 185, overflow: 'visible' }}>
            <line x1="0" y1="45" x2="425" y2="45" stroke="rgba(255,255,255,0.08)" strokeDasharray="5 6" />
            <line x1="0" y1="145" x2="425" y2="145" stroke={withAlpha(BRAND.gold, 0.35)} strokeDasharray="6 6" />
            <path d={lineD} fill="none" stroke={accent} strokeWidth="4.5" strokeLinecap="round" strokeLinejoin="round" strokeDasharray={620} strokeDashoffset={620 * (1 - drawP)} style={{ filter: `drop-shadow(0 0 10px ${accent}88)` }} />
            <circle cx="410" cy={endY} r="8" fill={accent} stroke="#fff" strokeWidth="2.5" opacity={interpolate(drawP, [0.85, 1], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })} />
          </svg>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 12, fontFamily: BRAND.fontSans }}>
            <span style={{ fontSize: 21, color: BRAND.textMuted }}>{leftLabel}</span>
            <span style={{ fontSize: 19, fontWeight: 700, padding: '5px 14px', borderRadius: 999, background: `${withAlpha(BRAND.gold, 0.16)}`, border: `1px solid ${withAlpha(BRAND.gold, 0.52)}`, color: BRAND.goldBright }}>
              {badgeText}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
};

/* ── 8. PRICE VS FUNDAMENTALS DIVERGENCE CHART ── */
import { PairedChange } from './PairedChange';

export const PriceVsFundamentalsTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) =>
  props?.variant === 'classic'
    ? <ClassicPriceVsFundamentalsTemplate props={props} />
    : <PairedChange props={props} />;

const ClassicPriceVsFundamentalsTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pill = String(props.pill || 'Conviction Check · Price vs. Fundamentals');
  const title = String(props.title || 'Why Drawdowns Create Mispricing');
  const subtitle = String(props.subtitle || 'Comparing where the business was then vs. today');
  const topSeries = String(props.topSeries || 'Business Fundamentals');
  const bottomSeries = String(props.bottomSeries || 'Stock Price');
  const gapTitle = String(props.gapTitle || 'THE DISCOUNT GAP');
  const gapSub = String(props.gapSub || 'Bigger business, same price');

  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 130 } });
  const priceP = interpolate(frame, [toF(0.25, fps), toF(1.75, fps)], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic) });
  const fundP = interpolate(frame, [toF(1.4, fps), toF(2.8, fps)], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic) });
  const gapPop = spring({ frame: frame - toF(2.4, fps), fps, config: { damping: 14, stiffness: 160 } });

  const pricePath = 'M 80 430 C 260 410, 410 215, 620 185 C 830 160, 960 415, 1180 430';
  const fundPath = 'M 80 430 C 330 390, 600 295, 860 200 C 1000 150, 1090 118, 1180 92';
  const len = 1600;

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <StageBackdrop glowX={50} glowY={104} glowIntensity={0.36} />
      <div style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '68px 80px', opacity: enter }}>
        <div style={{ position: 'relative', width: 1600, height: 860 }}>
          <div style={{ position: 'absolute', left: '50%', top: -32, transform: 'translateX(-50%)', zIndex: 20 }}>
            <GlassPill label={pill} icon="check" delaySec={0.05} />
          </div>
          <div
            style={{
              width: '100%',
              height: '100%',
              borderRadius: 30,
              background: `linear-gradient(165deg, ${withAlpha(BRAND.bgCard, 0.95)} 0%, ${withAlpha(BRAND.bgCard, 0.98)} 100%)`,
              border: `2.2px solid ${withAlpha(BRAND.gold, 0.72)}`,
              boxShadow: `0 0 46px ${withAlpha(BRAND.gold, 0.22)}, 0 30px 72px rgba(2,4,18,0.82)`,
              padding: '72px 68px 46px 68px',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontFamily: BRAND.fontSans }}>
              <div>
                <div style={{ fontSize: 40, fontWeight: 800, color: BRAND.text }}>{title}</div>
                <div style={{ fontSize: 22, color: BRAND.textMuted, marginTop: 4 }}>{subtitle}</div>
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 21, color: BRAND.bullish, fontWeight: 700 }}>
                  <span style={{ width: 24, height: 4, borderRadius: 2, background: BRAND.bullish }} />
                  <span>{topSeries}</span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 21, color: BRAND.textMuted, fontWeight: 600 }}>
                  <span style={{ width: 24, height: 4, borderRadius: 2, background: '#8a9ec2' }} />
                  <span>{bottomSeries}</span>
                </div>
              </div>
            </div>
            <svg viewBox="0 0 1320 510" style={{ width: '100%', height: 510, overflow: 'visible' }}>
              <defs>
                <linearGradient id="divGap" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={BRAND.bullish} stopOpacity="0.34" />
                  <stop offset="100%" stopColor={BRAND.gold} stopOpacity="0.08" />
                </linearGradient>
              </defs>
              {[110, 220, 330, 430].map((y) => (
                <line key={y} x1="60" y1={y} x2="1260" y2={y} stroke="rgba(255,255,255,0.08)" strokeWidth="1" />
              ))}
              <line x1="60" y1="430" x2="1260" y2="430" stroke={withAlpha(BRAND.gold, 0.45)} strokeWidth="2" strokeDasharray="8 8" />
              <path d={pricePath} fill="none" stroke="#8a9ec2" strokeWidth="5.5" strokeLinecap="round" strokeDasharray={len} strokeDashoffset={len * (1 - priceP)} />
              <path d={fundPath} fill="none" stroke={BRAND.bullish} strokeWidth="6.5" strokeLinecap="round" strokeDasharray={len} strokeDashoffset={len * (1 - fundP)} style={{ filter: `drop-shadow(0 0 14px ${withAlpha(BRAND.bullish, 0.58)})` }} />
              <circle cx="80" cy="430" r="9" fill="#ffffff" stroke={BRAND.gold} strokeWidth="3" />
              <text x="120" y="478" textAnchor="middle" fill={BRAND.textMuted} fontSize="22" fontWeight="600" fontFamily={BRAND.fontSans}>Then</text>
              <g opacity={gapPop}>
                <rect x="1142" y="92" width="76" height="338" rx="16" fill="url(#divGap)" stroke={withAlpha(BRAND.gold, 0.55)} strokeWidth="1.6" />
                <line x1="1180" y1="106" x2="1180" y2="416" stroke={BRAND.gold} strokeWidth="3" strokeDasharray="7 6" />
                <circle cx="1180" cy="92" r="11" fill={BRAND.bullish} stroke={BRAND.bgNavy} strokeWidth="3" />
                <circle cx="1180" cy="430" r="10" fill="#8a9ec2" stroke={BRAND.bgNavy} strokeWidth="3" />
                <rect x="850" y="226" width="286" height="76" rx="16" fill={withAlpha(BRAND.bgCard, 0.96)} stroke={BRAND.gold} strokeWidth="2" />
                <text x="993" y="260" textAnchor="middle" fill={BRAND.goldBright} fontSize="23" fontWeight="800" fontFamily={BRAND.fontSans}>{gapTitle}</text>
                <text x="993" y="286" textAnchor="middle" fill={BRAND.text} fontSize="18" fontWeight="500" fontFamily={BRAND.fontSans}>{gapSub}</text>
                <text x="1180" y="478" textAnchor="middle" fill="#ffffff" fontSize="22" fontWeight="700" fontFamily={BRAND.fontSans}>Today</text>
              </g>
            </svg>
          </div>
        </div>
      </div>
    </div>
  );
};

/* ── 9. AGENDA ROADMAP ("In This Video" 3-Part Gold & Navy Cards) ── */
import { ChapterIndex } from './ChapterIndex';

export const AgendaRoadmapTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicAgendaRoadmapTemplate props={props} /> : <ChapterIndex props={props} />;
};

const ClassicAgendaRoadmapTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const heading = String(props.heading || 'In this video');
  const rawItems = Array.isArray(props.items) ? props.items : [];
  const items = [0, 1, 2].map((i) => ({
    num: i + 1,
    title: String(rawItems[i]?.title || rawItems[i]?.label || `Part ${i + 1}`),
    sub: String(rawItems[i]?.subtitle || ''),
    delaySec: Number(rawItems[i]?.delaySec ?? 0.2 + i * 1.1),
  }));

  const titleP = spring({ frame, fps, config: { damping: 16, stiffness: 140 } });

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <StageBackdrop glowX={50} glowY={108} glowIntensity={0.38} ribbon />
      <div style={{ position: 'absolute', top: 96, left: 0, right: 0, textAlign: 'center', fontFamily: BRAND.fontDisplay, fontSize: 56, fontWeight: 800, color: BRAND.text, opacity: titleP }}>
        {heading}
      </div>
      <div style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 44, padding: '80px 90px 0 90px' }}>
        {items.map((item) => {
          const p = spring({ frame: frame - toF(item.delaySec, fps), fps, config: { damping: 15, stiffness: 150 } });
          return (
            <div
              key={item.num}
              style={{
                position: 'relative',
                flex: 1,
                height: 410,
                borderRadius: 28,
                background: BRAND.isPaper ? BRAND.panelGradient : `linear-gradient(155deg, rgba(18, 24, 64, 0.94) 0%, ${withAlpha(BRAND.bgCard, 0.98)} 100%)`,
                border: `2px solid ${BRAND.gold}`,
                boxShadow: `0 0 38px ${withAlpha(BRAND.gold, 0.22)}, 0 24px 56px rgba(2,4,18,0.78)`,
                padding: '44px 36px',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                transform: `translateY(${interpolate(p, [0, 1], [44, 0])}px) scale(${interpolate(p, [0, 1], [0.88, 1])})`,
                opacity: interpolate(p, [0, 0.35, 1], [0, 0.92, 1]),
              }}
            >
              <div style={{ fontFamily: BRAND.fontSans, fontSize: 108, fontWeight: 900, lineHeight: 0.9, color: BRAND.goldBright, textShadow: `0 0 28px ${withAlpha(BRAND.gold, 0.35)}` }}>
                0{item.num}
              </div>
              <div style={{ fontFamily: BRAND.fontSans }}>
                <div style={{ fontSize: 36, fontWeight: 700, color: BRAND.text, lineHeight: 1.2 }}>{item.title}</div>
                {item.sub && <div style={{ fontSize: 22, color: BRAND.textMuted, marginTop: 12, lineHeight: 1.4 }}>{item.sub}</div>}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

/* ── 10. METRIC COMPARE (Bull vs Bear / Then vs Now / Stock A vs Stock B) ── */
import { AlignedChange } from './AlignedChange';

export const MetricCompareTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicMetricCompareTemplate props={props} /> : <AlignedChange props={props} />;
};

const ClassicMetricCompareTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pill = String(props.pill || 'SIDE-BY-SIDE');
  const leftTitle = String(props.leftTitle || 'Then');
  const leftValue = String(props.leftValue || '');
  const leftBullets: string[] = Array.isArray(props.leftBullets) ? props.leftBullets.slice(0, 3).map(String) : [];
  const rightTitle = String(props.rightTitle || 'Now');
  const rightValue = String(props.rightValue || '');
  const rightBullets: string[] = Array.isArray(props.rightBullets) ? props.rightBullets.slice(0, 3).map(String) : [];

  const leftP = spring({ frame: frame - toF(0.15, fps), fps, config: { damping: 15, stiffness: 150 } });
  const rightP = spring({ frame: frame - toF(0.75, fps), fps, config: { damping: 15, stiffness: 150 } });

  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
      <StageBackdrop glowX={50} glowY={106} glowIntensity={0.36} />
      <div style={{ position: 'absolute', top: 76, left: '50%', transform: 'translateX(-50%)', zIndex: 20 }}>
        <GlassPill label={pill} icon="doc" delaySec={0.05} />
      </div>
      <div style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 50, padding: '120px 100px 60px 100px' }}>
        {/* Left Card */}
        <div
          style={{
            flex: 1,
            height: 680,
            borderRadius: 30,
            background: `linear-gradient(165deg, ${withAlpha(BRAND.bgCard, 0.92)} 0%, ${withAlpha(BRAND.bgCard, 0.97)} 100%)`,
            border: '2px solid rgba(154, 168, 199, 0.42)',
            boxShadow: '0 26px 64px rgba(2,4,18,0.75)',
            padding: '54px 48px',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            transform: `translateX(${interpolate(leftP, [0, 1], [-60, 0])}px)`,
            opacity: interpolate(leftP, [0, 0.35, 1], [0, 0.92, 1]),
          }}
        >
          <div style={{ fontFamily: BRAND.fontSans }}>
            <div style={{ fontSize: 22, fontWeight: 700, color: BRAND.textMuted, letterSpacing: '0.08em', textTransform: 'uppercase' }}>{leftTitle}</div>
            {leftValue && <div style={{ fontSize: 82, fontWeight: 800, color: BRAND.text, marginTop: 14 }}>{leftValue}</div>}
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
            {leftBullets.map((b, i) => (
              <div key={i} style={{ fontFamily: BRAND.fontSans, fontSize: 28, color: BRAND.textMuted, padding: '14px 20px', borderRadius: 14, background: 'rgba(255,255,255,0.05)' }}>
                &bull; {b}
              </div>
            ))}
          </div>
        </div>

        {/* Right Highlighted Gold Card */}
        <div
          style={{
            flex: 1,
            height: 680,
            borderRadius: 30,
            background: BRAND.isPaper ? BRAND.panelGradient : `linear-gradient(165deg, rgba(22, 28, 72, 0.95) 0%, ${withAlpha(BRAND.bgCard, 0.98)} 100%)`,
            border: `2.5px solid ${BRAND.gold}`,
            boxShadow: `0 0 46px ${withAlpha(BRAND.gold, 0.28)}, 0 26px 64px rgba(2,4,18,0.8)`,
            padding: '54px 48px',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            transform: `translateX(${interpolate(rightP, [0, 1], [60, 0])}px)`,
            opacity: interpolate(rightP, [0, 0.35, 1], [0, 0.92, 1]),
          }}
        >
          <div style={{ fontFamily: BRAND.fontSans }}>
            <div style={{ fontSize: 22, fontWeight: 700, color: BRAND.goldBright, letterSpacing: '0.08em', textTransform: 'uppercase' }}>{rightTitle}</div>
            {rightValue && <div style={{ fontSize: 82, fontWeight: 800, color: BRAND.bullish, marginTop: 14 }}>{rightValue}</div>}
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
            {rightBullets.map((b, i) => (
              <div key={i} style={{ fontFamily: BRAND.fontSans, fontSize: 28, fontWeight: 600, color: BRAND.text, padding: '14px 20px', borderRadius: 14, background: `${withAlpha(BRAND.gold, 0.12)}`, border: `1px solid ${withAlpha(BRAND.gold, 0.34)}` }}>
                <span style={{ color: BRAND.bullish, marginRight: 10 }}>✓</span>
                {b}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};

/* ── 11. MEDIA SHOWCASE (Clean Royal Navy & Gold Branded Wrapper for Any Chart, Filing, or Exhibit) ── */
export const MediaShowcaseTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const rawPill = String(props.sourcePill || '').trim();
  const sourcePill = /^fiscal\.?ai(?:\s+data)?$/i.test(rawPill) ? '' : rawPill;
  const ticker = String(props.ticker || '').trim();
  const rawHeadline = String(props.headline || props.caption || '').trim();
  const isGenericHeadline =
    !rawHeadline || /^(?:key\s+data\s+exhibit|fiscal\.?ai\s+(?:data|chart)\s+exhibit|visual\s+exhibit)$/i.test(rawHeadline);
  const headline = isGenericHeadline ? '' : rawHeadline;
  const subline = String(props.subline || '').trim();
  const hasCaption = Boolean(headline || subline);
  const stageFile = String(props.stageFile || '');
  const imgUrl = stageFile ? staticFile(stageFile) : String(props.imageUrl || '');

  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 120 } });
  const barP = spring({ frame: frame - toF(0.22, fps), fps, config: { damping: 16, stiffness: 135 } });
  const kenBurns = interpolate(frame, [0, Math.max(1, durationInFrames)], [1.0, 1.045], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const sheenX = interpolate(frame, [toF(0.35, fps), toF(1.35, fps)], [-260, 1880], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.inOut(Easing.cubic),
  });

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden' }}>
      <StageBackdrop />

      {/* Top Row: Clean Channel Branding (or optional custom source pill) + Optional Ticker Badge */}
      <div
        style={{
          position: 'absolute',
          top: 38,
          left: 96,
          right: 96,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          opacity: interpolate(enter, [0, 0.4, 1], [0, 0.9, 1]),
          transform: `translateY(${interpolate(enter, [0, 1], [-14, 0])}px)`,
        }}
      >
        {sourcePill ? (
          <GlassPill label={sourcePill} icon="doc" />
        ) : (
          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 12,
              padding: '9px 20px',
              borderRadius: 999,
              background: `${withAlpha(BRAND.bgCard, 0.82)}`,
              border: `1.5px solid rgba(227, 173, 91, 0.42)`,
              fontFamily: BRAND.fontMono,
              fontSize: 16,
              fontWeight: 700,
              color: BRAND.goldBright,
              letterSpacing: '0.1em',
              boxShadow: '0 8px 24px rgba(2,4,18,0.48)',
            }}
          >
            <span style={{ width: 8, height: 8, borderRadius: 999, background: BRAND.goldBright }} />
            FUNDAMENTALS OF INVESTING
          </div>
        )}
        {ticker ? (
          <div
            style={{
              padding: '10px 22px',
              borderRadius: 999,
              background: `${withAlpha(BRAND.bgCard, 0.86)}`,
              border: `1.5px solid rgba(227, 173, 91, 0.55)`,
              fontFamily: BRAND.fontMono,
              fontSize: 21,
              fontWeight: 800,
              color: BRAND.goldBright,
              letterSpacing: '0.06em',
              boxShadow: '0 8px 26px rgba(2,4,18,0.55)',
            }}
          >
            ${ticker.replace(/^\$/, '')}
          </div>
        ) : null}
      </div>

      {/* Elevated Royal Navy & Gold Glass Exhibit Frame (expands cleanly when no caption strip is needed) */}
      <div
        style={{
          position: 'absolute',
          top: 112,
          left: 96,
          width: 1728,
          height: hasCaption ? 810 : 914,
          borderRadius: 24,
          background: `linear-gradient(155deg, ${withAlpha(BRAND.bgCard, 0.94)} 0%, ${withAlpha(BRAND.bgCard, 0.98)} 100%)`,
          border: `2px solid rgba(227, 173, 91, 0.62)`,
          boxShadow: `0 34px 90px rgba(2, 4, 18, 0.86), 0 0 46px ${withAlpha(BRAND.gold, 0.18)}`,
          padding: 16,
          overflow: 'hidden',
          transform: `translateY(${interpolate(enter, [0, 1], [28, 0])}px) scale(${interpolate(enter, [0, 1], [0.965, 1])})`,
          opacity: interpolate(enter, [0, 0.35, 1], [0, 0.95, 1]),
        }}
      >
        {/* Subtle inner clipped frame for crisp Ken Burns slow zoom */}
        <div
          style={{
            position: 'relative',
            width: '100%',
            height: '100%',
            borderRadius: 16,
            overflow: 'hidden',
            background: '#080D2B',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          {imgUrl ? (
            <Img
              src={imgUrl}
              style={{
                width: '100%',
                height: '100%',
                objectFit: 'contain',
                transform: `scale(${kenBurns})`,
                transformOrigin: 'center center',
              }}
            />
          ) : null}
        </div>

        {/* Subtle Brushed-Gold Light Sheen Sweep across Glass Bezel */}
        <div
          style={{
            position: 'absolute',
            top: 0,
            bottom: 0,
            left: sheenX,
            width: 220,
            background: `linear-gradient(105deg, transparent 0%, ${withAlpha(BRAND.goldBright, 0.14)} 50%, transparent 100%)`,
            pointerEvents: 'none',
          }}
        />
      </div>

      {/* Optional Bottom Glass Caption Strip — only shown when a custom headline/subline is supplied */}
      {hasCaption ? (
        <div
          style={{
            position: 'absolute',
            bottom: 34,
            left: 96,
            right: 96,
            height: 86,
            borderRadius: 18,
            background: BRAND.isPaper ? BRAND.panelGradient : `linear-gradient(95deg, ${withAlpha(BRAND.bgCard, 0.94)} 0%, rgba(8, 13, 46, 0.92) 100%)`,
            border: `1.5px solid rgba(227, 173, 91, 0.42)`,
            boxShadow: '0 14px 36px rgba(2, 4, 18, 0.72)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '0 30px',
            gap: 24,
            transform: `translateY(${interpolate(barP, [0, 1], [22, 0])}px)`,
            opacity: interpolate(barP, [0, 0.35, 1], [0, 0.92, 1]),
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 18, minWidth: 0 }}>
            <div style={{ width: 5, height: 44, borderRadius: 4, background: `linear-gradient(180deg, ${BRAND.goldBright}, ${BRAND.gold})`, flexShrink: 0 }} />
            <div style={{ minWidth: 0, fontFamily: BRAND.fontSans }}>
              {headline ? (
                <div style={{ fontSize: 28, fontWeight: 700, color: BRAND.text, letterSpacing: '-0.015em', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {headline}
                </div>
              ) : null}
              {subline ? (
                <div style={{ fontSize: 17, color: BRAND.textMuted, marginTop: 2, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {subline}
                </div>
              ) : null}
            </div>
          </div>
          <div style={{ fontFamily: BRAND.fontMono, fontSize: 15, fontWeight: 700, color: BRAND.gold, letterSpacing: '0.08em', flexShrink: 0, opacity: 0.9 }}>
            FUNDAMENTALS OF INVESTING
          </div>
        </div>
      ) : null}
    </div>
  );
};

/* ── 12. STOCK PRICE TRACE (Signature Live Yahoo Finance Price Trace + Company Logo + Rolling Return) ── */
import { ObservedTrace } from './ObservedTrace';

export const StockPriceTraceTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicStockPriceTraceTemplate props={props} /> : <ObservedTrace props={props} />;
};

const ClassicStockPriceTraceTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const ticker = String(props.ticker || 'NVDA').replace(/^\$/, '').toUpperCase();
  const companyName = String(props.companyName || ticker);
  const exchange = String(props.exchange || 'NASDAQ');
  const timeframe = String(props.timeframe || '1Y').toUpperCase();
  const logoStageFile = String(props.logoStageFile || '');
  const logoUrl = logoStageFile ? staticFile(logoStageFile) : String(props.logoUrl || '');

  const rawPoints: number[] =
    Array.isArray(props.pricePoints) && props.pricePoints.length >= 6
      ? props.pricePoints.map((v: any) => Number(v) || 100)
      : [100, 108, 104, 118, 125, 121, 134, 142, 138, 152, 165, 158, 174, 184];
  const dateLabels: string[] =
    Array.isArray(props.dateLabels) && props.dateLabels.length >= 2
      ? props.dateLabels.map((s: any) => String(s))
      : ['Start', 'Mid', 'Latest'];

  const startPrice = rawPoints[0];
  const endPrice = rawPoints[rawPoints.length - 1];
  const minP = Math.min(...rawPoints);
  const maxP = Math.max(...rawPoints);
  const pad = Math.max((maxP - minP) * 0.14, maxP * 0.03, 1);
  const yMin = Math.max(0, minP - pad);
  const yMax = maxP + pad;

  const isPositive = endPrice >= startPrice;
  const accentColor = isPositive ? BRAND.bullish : BRAND.bearish;

  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 120 } });
  const traceStart = toF(0.35, fps);
  const traceEnd = Math.min(durationInFrames - toF(1.3, fps), toF(3.4, fps));
  const traceP = interpolate(frame, [traceStart, Math.max(traceStart + 15, traceEnd)], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.inOut(Easing.cubic),
  });

  // Chart geometry inside SVG
  const svgW = 1560;
  const svgH = 445;
  const leftAxisW = 104;
  const plotW = svgW - leftAxisW - 24;
  const plotTop = 26;
  const plotBot = svgH - 22;
  const plotH = plotBot - plotTop;

  const coords = rawPoints.map((val, idx) => {
    const x = leftAxisW + (idx / (rawPoints.length - 1)) * plotW;
    const y = plotTop + (1 - (val - yMin) / Math.max(0.001, yMax - yMin)) * plotH;
    return { x, y, val };
  });

  // Interpolate exact live tracer head along the curve
  const exactIdx = traceP * (coords.length - 1);
  const i0 = Math.min(coords.length - 2, Math.floor(exactIdx));
  const frac = exactIdx - i0;
  const curX = coords[i0].x + (coords[i0 + 1].x - coords[i0].x) * frac;
  const curY = coords[i0].y + (coords[i0 + 1].y - coords[i0].y) * frac;
  const curPrice = coords[i0].val + (coords[i0 + 1].val - coords[i0].val) * frac;
  const curDiff = curPrice - startPrice;
  const curPct = startPrice > 0 ? (curDiff / startPrice) * 100 : 0;
  const curPos = curDiff >= 0;
  const liveColor = curPos ? BRAND.bullish : BRAND.bearish;

  // Build smooth polyline path
  const linePath = coords.map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`).join(' ');
  const areaPath = `${linePath} L ${coords[coords.length - 1].x.toFixed(1)} ${plotBot.toFixed(1)} L ${coords[0].x.toFixed(1)} ${plotBot.toFixed(1)} Z`;

  // Find peak index for high-watermark pin
  let peakIdx = 0;
  for (let i = 1; i < coords.length; i++) {
    if (coords[i].val > coords[peakIdx].val) peakIdx = i;
  }
  const peakPt = coords[peakIdx];
  const peakProgress = peakIdx / Math.max(1, coords.length - 1);
  const peakShow = spring({
    frame: frame - Math.round(traceStart + peakProgress * Math.max(15, traceEnd - traceStart)),
    fps,
    config: { damping: 14, stiffness: 160 },
  });

  // 4 clean Y-axis dollar ticks
  const yTicks = [0, 0.33, 0.66, 1.0].map((r) => {
    const v = yMin + (1 - r) * (yMax - yMin);
    const y = plotTop + r * plotH;
    return { y, label: v >= 100 ? `$${Math.round(v)}` : `$${v.toFixed(2)}` };
  });

  const tfOptions = ['1M', '3M', '6M', 'YTD', '1Y', '5Y'];
  const tfLabels: Record<string, string> = {
    '1M': '1-MONTH PERFORMANCE',
    '3M': '3-MONTH PERFORMANCE',
    '6M': '6-MONTH PERFORMANCE',
    YTD: 'YEAR-TO-DATE PERFORMANCE',
    '1Y': '1-YEAR PERFORMANCE',
    '5Y': '5-YEAR PERFORMANCE',
  };

  const endPulse = interpolate(frame, [traceEnd, traceEnd + toF(0.6, fps)], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden' }}>
      <StageBackdrop />

      {/* Subtle directional ambient aura behind chart */}
      <div
        style={{
          position: 'absolute',
          right: 120,
          bottom: 80,
          width: 900,
          height: 520,
          borderRadius: '50%',
          background: `radial-gradient(circle, ${accentColor}1c 0%, transparent 68%)`,
          filter: 'blur(36px)',
          pointerEvents: 'none',
        }}
      />

      {/* Elevated Royal Navy & Gold Institutional Stock Card */}
      <div
        style={{
          position: 'absolute',
          top: 74,
          left: 96,
          width: 1728,
          height: 932,
          borderRadius: 28,
          background: `linear-gradient(155deg, ${withAlpha(BRAND.bgCard, 0.95)} 0%, ${withAlpha(BRAND.bgCard, 0.98)} 100%)`,
          border: `2px solid ${withAlpha(BRAND.gold, 0.52)}`,
          boxShadow: `0 36px 96px rgba(2, 4, 18, 0.88), 0 0 54px ${withAlpha(BRAND.gold, 0.14)}`,
          padding: '44px 56px 38px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          transform: `translateY(${interpolate(enter, [0, 1], [32, 0])}px) scale(${interpolate(enter, [0, 1], [0.97, 1])})`,
          opacity: interpolate(enter, [0, 0.35, 1], [0, 0.95, 1]),
        }}
      >
        {/* Row 1: Logo + Company Name + Ticker + Timeframe Pill Bar */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 24 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 24 }}>
            {/* Company Logo Tile (with crisp Royal Gold monogram fallback) */}
            <div
              style={{
                width: 84,
                height: 84,
                borderRadius: 20,
                background: logoUrl ? 'rgba(255, 255, 255, 0.96)' : `linear-gradient(135deg, ${withAlpha(BRAND.gold, 0.22)}, rgba(18,23,59,0.95))`,
                border: `2px solid ${BRAND.gold}`,
                boxShadow: `0 10px 30px rgba(2,4,18,0.6), 0 0 22px ${withAlpha(BRAND.gold, 0.22)}`,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                overflow: 'hidden',
                padding: logoUrl ? 12 : 0,
                flexShrink: 0,
              }}
            >
              {logoUrl ? (
                <Img src={logoUrl} style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
              ) : (
                <span style={{ fontFamily: BRAND.fontSans, fontSize: 26, fontWeight: 900, color: BRAND.goldBright, letterSpacing: '-0.02em' }}>
                  {ticker.slice(0, 4)}
                </span>
              )}
            </div>

            <div style={{ fontFamily: BRAND.fontSans }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                <span style={{ fontSize: 44, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.025em' }}>
                  {companyName}
                </span>
                <span
                  style={{
                    padding: '6px 16px',
                    borderRadius: 999,
                    background: `${withAlpha(BRAND.gold, 0.16)}`,
                    border: `1.5px solid ${withAlpha(BRAND.gold, 0.55)}`,
                    fontFamily: BRAND.fontMono,
                    fontSize: 22,
                    fontWeight: 800,
                    color: BRAND.goldBright,
                    letterSpacing: '0.05em',
                  }}
                >
                  ${ticker}
                </span>
              </div>
              <div style={{ fontSize: 18, fontWeight: 600, color: BRAND.textMuted, letterSpacing: '0.09em', marginTop: 4 }}>
                {exchange} &middot; {tfLabels[timeframe] || `${timeframe} PERFORMANCE`}
              </div>
            </div>
          </div>

          {/* Timeframe Selector Strip */}
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              padding: 6,
              borderRadius: 14,
              background: `${withAlpha(BRAND.bgCard, 0.85)}`,
              border: `1.5px solid ${withAlpha(BRAND.gold, 0.30)}`,
            }}
          >
            {tfOptions.map((tf) => {
              const active = tf === timeframe;
              return (
                <div
                  key={tf}
                  style={{
                    padding: '9px 18px',
                    borderRadius: 10,
                    background: active ? `linear-gradient(135deg, ${BRAND.goldMid}, ${BRAND.goldBright})` : 'transparent',
                    color: active ? BRAND.inkOnBrightAccent : BRAND.textMuted,
                    fontFamily: BRAND.fontMono,
                    fontSize: 18,
                    fontWeight: active ? 800 : 600,
                    boxShadow: active ? `0 4px 16px ${withAlpha(BRAND.gold, 0.38)}` : 'none',
                  }}
                >
                  {tf}
                </div>
              );
            })}
          </div>
        </div>

        {/* Row 2: Live Rolling Price + Performance Return + Period High/Low */}
        <div
          style={{
            display: 'flex',
            alignItems: 'baseline',
            justifyContent: 'space-between',
            paddingTop: 10,
            paddingBottom: 14,
            borderBottom: `1px solid ${withAlpha(BRAND.gold, 0.18)}`,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 24, fontFamily: BRAND.fontSans, fontVariantNumeric: 'tabular-nums' }}>
            <span style={{ fontSize: 82, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.035em', lineHeight: 1 }}>
              ${curPrice.toFixed(2)}
            </span>
            <div
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 10,
                padding: '10px 22px',
                borderRadius: 14,
                background: `${liveColor}20`,
                border: `1.5px solid ${liveColor}75`,
                color: liveColor,
                fontSize: 32,
                fontWeight: 800,
                letterSpacing: '-0.015em',
              }}
            >
              <span>{curPos ? '▲' : '▼'}</span>
              <span>
                {curPos ? '+' : '-'}${Math.abs(curDiff).toFixed(2)} ({curPos ? '+' : ''}
                {curPct.toFixed(1)}%)
              </span>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 18, fontFamily: BRAND.fontMono }}>
            <div style={{ padding: '10px 18px', borderRadius: 12, background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.1)' }}>
              <span style={{ fontSize: 14, color: BRAND.textMuted, marginRight: 10 }}>LOW</span>
              <span style={{ fontSize: 21, fontWeight: 700, color: BRAND.text }}>${minP.toFixed(2)}</span>
            </div>
            <div style={{ padding: '10px 18px', borderRadius: 12, background: `${withAlpha(BRAND.gold, 0.08)}`, border: `1px solid ${withAlpha(BRAND.gold, 0.34)}` }}>
              <span style={{ fontSize: 14, color: BRAND.goldBright, marginRight: 10 }}>HIGH</span>
              <span style={{ fontSize: 21, fontWeight: 700, color: BRAND.text }}>${maxP.toFixed(2)}</span>
            </div>
          </div>
        </div>

        {/* Row 3: Animated Live Price Trace SVG */}
        <div style={{ position: 'relative', flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'center', marginTop: 8 }}>
          <svg width={svgW} height={svgH} viewBox={`0 0 ${svgW} ${svgH}`} style={{ overflow: 'visible' }}>
            <defs>
              <linearGradient id="sptAreaGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={accentColor} stopOpacity="0.34" />
                <stop offset="100%" stopColor={accentColor} stopOpacity="0.0" />
              </linearGradient>
              <clipPath id="sptRevealClip">
                <rect x={leftAxisW - 4} y={0} width={Math.max(0, curX - leftAxisW + 6)} height={svgH} />
              </clipPath>
            </defs>

            {/* Horizontal Dollar Gridlines */}
            {yTicks.map((tk, i) => (
              <g key={i}>
                <line x1={leftAxisW} y1={tk.y} x2={svgW - 24} y2={tk.y} stroke={withAlpha(BRAND.gold, 0.14)} strokeWidth="1.2" strokeDasharray="6 8" />
                <text
                  x={leftAxisW - 18}
                  y={tk.y + 6}
                  textAnchor="end"
                  fill="#8B9BC0"
                  fontFamily={BRAND.fontMono}
                  fontSize="18"
                  fontWeight="600"
                >
                  {tk.label}
                </text>
              </g>
            ))}

            {/* Starting Price Reference Baseline */}
            <line
              x1={leftAxisW}
              y1={coords[0].y}
              x2={svgW - 24}
              y2={coords[0].y}
              stroke={BRAND.gold}
              strokeWidth="1.6"
              strokeDasharray="10 7"
              opacity={0.55}
            />

            {/* Area Fill + Glowing Price Line revealed cleanly left-to-right */}
            <g clipPath="url(#sptRevealClip)">
              <path d={areaPath} fill="url(#sptAreaGrad)" />
              <path
                d={linePath}
                fill="none"
                stroke={accentColor}
                strokeWidth="5.5"
                strokeLinejoin="round"
                strokeLinecap="round"
                style={{ filter: `drop-shadow(0 0 14px ${accentColor}90)` }}
              />
            </g>

            {/* Vertical Hairline + Luminous Live Tracer Head */}
            {traceP > 0.01 ? (
              <g>
                <line x1={curX} y1={curY} x2={curX} y2={plotBot} stroke={BRAND.goldBright} strokeWidth="1.5" strokeDasharray="5 5" opacity={0.55} />
                <circle cx={curX} cy={curY} r={18 + endPulse * 8} fill={`${accentColor}26`} opacity={1 - endPulse * 0.45} />
                <circle cx={curX} cy={curY} r="10" fill={BRAND.text} stroke={accentColor} strokeWidth="4" />
              </g>
            ) : null}

            {/* Period High Callout Pin (pops as trace crosses peak) */}
            {peakIdx > 2 && peakIdx < coords.length - 2 ? (
              <g
                transform={`translate(${peakPt.x}, ${Math.max(38, peakPt.y - 26)})`}
                opacity={interpolate(peakShow, [0, 0.4, 1], [0, 0.9, 1])}
              >
                <rect
                  x="-110"
                  y="-30"
                  width="220"
                  height="38"
                  rx="10"
                  fill={withAlpha(BRAND.bgCard, 0.94)}
                  stroke={BRAND.gold}
                  strokeWidth="1.6"
                />
                <text
                  x="0"
                  y="-6"
                  textAnchor="middle"
                  fill={BRAND.goldBright}
                  fontFamily={BRAND.fontMono}
                  fontSize="16"
                  fontWeight="800"
                >
                  HIGH &middot; ${peakPt.val.toFixed(2)}
                </text>
              </g>
            ) : null}
          </svg>

          {/* X-Axis Real Date Labels */}
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              paddingLeft: leftAxisW,
              paddingRight: 24,
              marginTop: 6,
              fontFamily: BRAND.fontMono,
              fontSize: 18,
              fontWeight: 600,
              color: '#8B9BC0',
            }}
          >
            {dateLabels.map((lbl, idx) => (
              <span key={idx} style={{ color: idx === dateLabels.length - 1 ? BRAND.text : BRAND.textMuted }}>
                {lbl}
              </span>
            ))}
          </div>
        </div>

        {/* Row 4: Subtle Footer Source Attribution */}
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            paddingTop: 12,
            borderTop: '1px solid rgba(255,255,255,0.07)',
            fontFamily: BRAND.fontMono,
            fontSize: 14,
            color: '#6E7FA5',
            letterSpacing: '0.06em',
          }}
        >
          <span>{String(props.priceSource || 'Supplied series')} · {timeframe}</span>
          <span style={{ color: BRAND.gold, fontWeight: 700 }}>FUNDAMENTALS OF INVESTING</span>
        </div>
      </div>
    </div>
  );
};

/* ── 12b. STOCK DRAWDOWN CHART (1920x1080 Live Yahoo Finance Underwater Peak-to-Trough Chart) ── */
export const StockDrawdownChartTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const ticker = String(props.ticker || 'HOOD').replace(/^\$/, '').toUpperCase();
  const companyName = String(props.companyName || ticker);
  const exchange = String(props.exchange || 'NASDAQ');
  const timeframe = String(props.timeframe || '1Y').toUpperCase();
  const logoStageFile = String(props.logoStageFile || '');
  const logoUrl = logoStageFile ? staticFile(logoStageFile) : String(props.logoUrl || '');

  const rawPoints: number[] =
    Array.isArray(props.pricePoints) && props.pricePoints.length >= 6
      ? props.pricePoints.map((v: any) => Number(v) || 100)
      : [88, 96, 108, 124, 138, 146, 134, 118, 122, 104, 92, 81, 76, 86];
  const dateLabels: string[] =
    Array.isArray(props.dateLabels) && props.dateLabels.length >= 2
      ? props.dateLabels.map((s: any) => String(s))
      : ['Start', 'Mid', 'Latest'];

  // Compute authentic underwater drawdown series (% off running peak, always <= 0)
  let runningPeak = rawPoints[0];
  const ddSeries = rawPoints.map((price) => {
    if (price > runningPeak) runningPeak = price;
    const ddPct = runningPeak > 0 ? ((price - runningPeak) / runningPeak) * 100 : 0;
    return { price, peak: runningPeak, ddPct: Math.min(0, ddPct) };
  });

  const periodPeak = Math.max(...rawPoints);
  const latestPrice = rawPoints[rawPoints.length - 1];
  const latestDdPct = ddSeries[ddSeries.length - 1].ddPct;

  let maxDdIdx = 0;
  for (let i = 1; i < ddSeries.length; i++) {
    if (ddSeries[i].ddPct < ddSeries[maxDdIdx].ddPct) maxDdIdx = i;
  }
  const maxDdPct = ddSeries[maxDdIdx].ddPct; // e.g. -47.9

  // Choose clean negative Y-axis floor (-20%, -30%, -45%, -60%, -75%, -90%, -100%)
  const absMax = Math.abs(maxDdPct);
  const yFloor =
    absMax <= 16 ? -20 :
    absMax <= 26 ? -30 :
    absMax <= 40 ? -45 :
    absMax <= 54 ? -60 :
    absMax <= 70 ? -75 :
    absMax <= 85 ? -90 : -100;

  const ddColor = BRAND.bearish; // Crisp semantic crimson (#F45B69)

  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 120 } });
  const traceStart = toF(0.35, fps);
  const traceEnd = Math.min(durationInFrames - toF(1.3, fps), toF(3.4, fps));
  const traceP = interpolate(frame, [traceStart, Math.max(traceStart + 15, traceEnd)], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.inOut(Easing.cubic),
  });

  // Chart geometry inside SVG
  const svgW = 1560;
  const svgH = 445;
  const leftAxisW = 104;
  const plotW = svgW - leftAxisW - 24;
  const plotTop = 34; // 0.0% Peak Waterline
  const plotBot = svgH - 26;
  const plotH = plotBot - plotTop;

  const coords = ddSeries.map((item, idx) => {
    const x = leftAxisW + (idx / (ddSeries.length - 1)) * plotW;
    const normDepth = Math.min(1, Math.max(0, item.ddPct / yFloor)); // 0 at 0%, 1 at yFloor
    const y = plotTop + normDepth * plotH;
    return { x, y, ddPct: item.ddPct, price: item.price };
  });

  // Interpolate live leading edge
  const exactIdx = traceP * (coords.length - 1);
  const i0 = Math.min(coords.length - 2, Math.floor(exactIdx));
  const frac = exactIdx - i0;
  const curX = coords[i0].x + (coords[i0 + 1].x - coords[i0].x) * frac;
  const curY = coords[i0].y + (coords[i0 + 1].y - coords[i0].y) * frac;
  const curDdPct = coords[i0].ddPct + (coords[i0 + 1].ddPct - coords[i0].ddPct) * frac;
  const curPrice = coords[i0].price + (coords[i0 + 1].price - coords[i0].price) * frac;

  // Underwater polygon hangs DOWN from 0% waterline (plotTop) to the drawdown curve
  const linePath = coords.map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`).join(' ');
  const underwaterAreaPath = `M ${coords[0].x.toFixed(1)} ${plotTop.toFixed(1)} ${coords
    .map((pt) => `L ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`)
    .join(' ')} L ${coords[coords.length - 1].x.toFixed(1)} ${plotTop.toFixed(1)} Z`;

  const troughPt = coords[maxDdIdx];
  const troughProgress = maxDdIdx / Math.max(1, coords.length - 1);
  const troughShow = spring({
    frame: frame - Math.round(traceStart + troughProgress * Math.max(15, traceEnd - traceStart)),
    fps,
    config: { damping: 14, stiffness: 160 },
  });
  const troughPinX = Math.max(leftAxisW + 145, Math.min(svgW - 160, troughPt.x));
  const troughPinAbove = troughPt.y > plotBot - 68;
  const troughPinY = troughPinAbove ? Math.max(plotTop + 44, troughPt.y - 34) : Math.min(plotBot - 10, troughPt.y + 42);

  // 4 clean negative % Y-axis ticks (0% at top down to yFloor)
  const yTicks = [0, 1 / 3, 2 / 3, 1].map((r) => {
    const v = Math.round(r * yFloor);
    const y = plotTop + r * plotH;
    return { y, v, label: v === 0 ? '0%' : `${v}%` };
  });

  const tfOptions = ['1M', '3M', '6M', 'YTD', '1Y', '5Y'];
  const statusTag =
    Math.abs(latestDdPct) < 1.5
      ? 'AT PERIOD HIGHS'
      : Math.abs(latestDdPct) >= 30
      ? 'DEEP DRAWDOWN'
      : 'OFF PERIOD HIGH';

  const endPulse = interpolate(frame, [traceEnd, traceEnd + toF(0.6, fps)], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden' }}>
      <StageBackdrop />

      {/* Subtle crimson drawdown ambient aura */}
      <div
        style={{
          position: 'absolute',
          right: 120,
          bottom: 80,
          width: 920,
          height: 520,
          borderRadius: '50%',
          background: `radial-gradient(circle, ${ddColor}22 0%, transparent 68%)`,
          filter: 'blur(38px)',
          pointerEvents: 'none',
        }}
      />

      {/* Elevated Royal Navy & Brushed Gold Institutional Drawdown Card */}
      <div
        style={{
          position: 'absolute',
          top: 74,
          left: 96,
          width: 1728,
          height: 932,
          borderRadius: 28,
          background: `linear-gradient(155deg, ${withAlpha(BRAND.bgCard, 0.96)} 0%, ${withAlpha(BRAND.bgCard, 0.99)} 100%)`,
          border: `2px solid ${withAlpha(BRAND.gold, 0.52)}`,
          boxShadow: `0 36px 96px rgba(2, 4, 18, 0.88), 0 0 54px ${withAlpha(ddColor, 0.14)}`,
          padding: '44px 56px 38px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          transform: `translateY(${interpolate(enter, [0, 1], [32, 0])}px) scale(${interpolate(enter, [0, 1], [0.97, 1])})`,
          opacity: interpolate(enter, [0, 0.35, 1], [0, 0.95, 1]),
        }}
      >
        {/* Row 1: Logo + Company Name + Ticker + Timeframe Strip */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 24 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 24 }}>
            <div
              style={{
                width: 84,
                height: 84,
                borderRadius: 20,
                background: logoUrl ? 'rgba(255, 255, 255, 0.96)' : `linear-gradient(135deg, ${withAlpha(BRAND.gold, 0.22)}, rgba(18,23,59,0.95))`,
                border: `2px solid ${BRAND.gold}`,
                boxShadow: `0 10px 30px rgba(2,4,18,0.6), 0 0 22px ${withAlpha(BRAND.gold, 0.22)}`,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                overflow: 'hidden',
                padding: logoUrl ? 12 : 0,
                flexShrink: 0,
              }}
            >
              {logoUrl ? (
                <Img src={logoUrl} style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
              ) : (
                <span style={{ fontFamily: BRAND.fontSans, fontSize: 26, fontWeight: 900, color: BRAND.goldBright, letterSpacing: '-0.02em' }}>
                  {ticker.slice(0, 4)}
                </span>
              )}
            </div>

            <div style={{ fontFamily: BRAND.fontSans }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                <span style={{ fontSize: 44, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.025em' }}>
                  {companyName}
                </span>
                <span
                  style={{
                    padding: '6px 16px',
                    borderRadius: 999,
                    background: withAlpha(BRAND.gold, 0.16),
                    border: `1.5px solid ${withAlpha(BRAND.gold, 0.55)}`,
                    fontFamily: BRAND.fontMono,
                    fontSize: 22,
                    fontWeight: 800,
                    color: BRAND.goldBright,
                    letterSpacing: '0.05em',
                  }}
                >
                  ${ticker}
                </span>
                <span
                  style={{
                    padding: '6px 15px',
                    borderRadius: 999,
                    background: withAlpha(ddColor, 0.16),
                    border: `1.5px solid ${withAlpha(ddColor, 0.58)}`,
                    fontFamily: BRAND.fontMono,
                    fontSize: 16,
                    fontWeight: 800,
                    color: ddColor,
                    letterSpacing: '0.08em',
                  }}
                >
                  DRAWDOWN CHART
                </span>
              </div>
              <div style={{ fontSize: 18, fontWeight: 600, color: BRAND.textMuted, letterSpacing: '0.09em', marginTop: 4 }}>
                {exchange} &middot; {timeframe} PERCENT OFF PEAK (UNDERWATER)
              </div>
            </div>
          </div>

          {/* Timeframe Selector Strip */}
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              padding: 6,
              borderRadius: 14,
              background: withAlpha(BRAND.bgCard, 0.85),
              border: `1.5px solid ${withAlpha(BRAND.gold, 0.30)}`,
            }}
          >
            {tfOptions.map((tf) => {
              const active = tf === timeframe;
              return (
                <div
                  key={tf}
                  style={{
                    padding: '9px 18px',
                    borderRadius: 10,
                    background: active ? `linear-gradient(135deg, ${BRAND.goldMid}, ${BRAND.goldBright})` : 'transparent',
                    color: active ? BRAND.inkOnBrightAccent : BRAND.textMuted,
                    fontFamily: BRAND.fontMono,
                    fontSize: 18,
                    fontWeight: active ? 800 : 600,
                    boxShadow: active ? `0 4px 16px ${withAlpha(BRAND.gold, 0.38)}` : 'none',
                  }}
                >
                  {tf}
                </div>
              );
            })}
          </div>
        </div>

        {/* Row 2: Live Rolling Drawdown % Hero + Peak / Max DD / Current Readouts */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            paddingTop: 10,
            paddingBottom: 14,
            borderBottom: `1px solid ${withAlpha(BRAND.gold, 0.18)}`,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 22, fontFamily: BRAND.fontSans, fontVariantNumeric: 'tabular-nums' }}>
            <span style={{ fontSize: 82, fontWeight: 900, color: ddColor, letterSpacing: '-0.035em', lineHeight: 1 }}>
              {curDdPct.toFixed(1)}%
            </span>
            <div
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 10,
                padding: '10px 22px',
                borderRadius: 14,
                background: withAlpha(ddColor, 0.16),
                border: `1.5px solid ${withAlpha(ddColor, 0.65)}`,
                color: '#FDA4AF',
                fontFamily: BRAND.fontMono,
                fontSize: 22,
                fontWeight: 800,
                letterSpacing: '0.06em',
              }}
            >
              <span>▼</span>
              <span>{statusTag}</span>
            </div>
            <span style={{ fontFamily: BRAND.fontMono, fontSize: 22, fontWeight: 600, color: BRAND.textMuted }}>
              ${curPrice.toFixed(2)} now
            </span>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 16, fontFamily: BRAND.fontMono, fontVariantNumeric: 'tabular-nums' }}>
            <div style={{ padding: '10px 18px', borderRadius: 12, background: withAlpha(BRAND.gold, 0.08), border: `1px solid ${withAlpha(BRAND.gold, 0.36)}` }}>
              <span style={{ fontSize: 14, color: BRAND.goldBright, marginRight: 10 }}>PEAK</span>
              <span style={{ fontSize: 21, fontWeight: 700, color: BRAND.text }}>${periodPeak.toFixed(2)}</span>
            </div>
            <div style={{ padding: '10px 18px', borderRadius: 12, background: withAlpha(ddColor, 0.12), border: `1px solid ${withAlpha(ddColor, 0.45)}` }}>
              <span style={{ fontSize: 14, color: '#FDA4AF', marginRight: 10 }}>MAX DD</span>
              <span style={{ fontSize: 21, fontWeight: 800, color: ddColor }}>{maxDdPct.toFixed(1)}%</span>
            </div>
            <div style={{ padding: '10px 18px', borderRadius: 12, background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.12)' }}>
              <span style={{ fontSize: 14, color: BRAND.textMuted, marginRight: 10 }}>NOW</span>
              <span style={{ fontSize: 21, fontWeight: 700, color: BRAND.text }}>${latestPrice.toFixed(2)}</span>
            </div>
          </div>
        </div>

        {/* Row 3: Animated Underwater Drawdown SVG */}
        <div style={{ position: 'relative', flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'center', marginTop: 8 }}>
          <svg width={svgW} height={svgH} viewBox={`0 0 ${svgW} ${svgH}`} style={{ overflow: 'visible' }}>
            <defs>
              <linearGradient id="sddUnderwaterGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={ddColor} stopOpacity="0.14" />
                <stop offset="55%" stopColor={ddColor} stopOpacity="0.38" />
                <stop offset="100%" stopColor={ddColor} stopOpacity="0.56" />
              </linearGradient>
              <clipPath id="sddRevealClip">
                <rect x={leftAxisW - 4} y={0} width={Math.max(0, curX - leftAxisW + 6)} height={svgH} />
              </clipPath>
            </defs>

            {/* Horizontal Negative % Gridlines */}
            {yTicks.map((tk, i) => (
              <g key={i}>
                <line
                  x1={leftAxisW}
                  y1={tk.y}
                  x2={svgW - 24}
                  y2={tk.y}
                  stroke={tk.v === 0 ? BRAND.gold : withAlpha(BRAND.gold, 0.14)}
                  strokeWidth={tk.v === 0 ? '2.0' : '1.2'}
                  strokeDasharray={tk.v === 0 ? '10 6' : '6 8'}
                  opacity={tk.v === 0 ? 0.85 : 1}
                />
                <text
                  x={leftAxisW - 18}
                  y={tk.y + 6}
                  textAnchor="end"
                  fill={tk.v === 0 ? BRAND.goldBright : '#8B9BC0'}
                  fontFamily={BRAND.fontMono}
                  fontSize="18"
                  fontWeight={tk.v === 0 ? '800' : '600'}
                >
                  {tk.label}
                </text>
              </g>
            ))}

            {/* 0% Peak Waterline Pill */}
            <g transform={`translate(${svgW - 154}, ${plotTop - 16})`}>
              <rect x="0" y="-12" width="128" height="26" rx="7" fill={withAlpha(BRAND.bgCard, 0.94)} stroke={withAlpha(BRAND.gold, 0.6)} strokeWidth="1.2" />
              <text x="64" y="5" textAnchor="middle" fill={BRAND.goldBright} fontFamily={BRAND.fontMono} fontSize="13" fontWeight="800" letterSpacing="0.06em">
                0% HIGH WATER
              </text>
            </g>

            {/* Underwater Area Fill + Glowing Crimson Drawdown Line */}
            <g clipPath="url(#sddRevealClip)">
              <path d={underwaterAreaPath} fill="url(#sddUnderwaterGrad)" />
              <path
                d={linePath}
                fill="none"
                stroke={ddColor}
                strokeWidth="5.5"
                strokeLinejoin="round"
                strokeLinecap="round"
                style={{ filter: `drop-shadow(0 0 14px ${ddColor}90)` }}
              />
            </g>

            {/* Vertical Drop Hairline from 0% Waterline to Leading Tracer */}
            {traceP > 0.01 ? (
              <g>
                <line x1={curX} y1={plotTop} x2={curX} y2={curY} stroke={BRAND.goldBright} strokeWidth="1.6" strokeDasharray="5 5" opacity={0.6} />
                <circle cx={curX} cy={curY} r={18 + endPulse * 8} fill={`${ddColor}28`} opacity={1 - endPulse * 0.45} />
                <circle cx={curX} cy={curY} r="10" fill={BRAND.text} stroke={ddColor} strokeWidth="4" />
              </g>
            ) : null}

            {/* Max Drawdown Trough Callout Pin */}
            {Math.abs(maxDdPct) >= 4.0 && maxDdIdx > 1 ? (
              <g opacity={interpolate(troughShow, [0, 0.4, 1], [0, 0.92, 1])}>
                <circle cx={troughPt.x} cy={troughPt.y} r="9" fill={BRAND.bgDeep} stroke={BRAND.goldBright} strokeWidth="3.5" />
                <g transform={`translate(${troughPinX}, ${troughPinY})`}>
                  <rect
                    x="-132"
                    y="-22"
                    width="264"
                    height="40"
                    rx="10"
                    fill={withAlpha(BRAND.bgCard, 0.96)}
                    stroke={ddColor}
                    strokeWidth="1.8"
                  />
                  <text
                    x="0"
                    y="4"
                    textAnchor="middle"
                    fill="#FFFFFF"
                    fontFamily={BRAND.fontMono}
                    fontSize="16"
                    fontWeight="800"
                  >
                    MAX DRAWDOWN &middot; {maxDdPct.toFixed(1)}%
                  </text>
                </g>
              </g>
            ) : null}
          </svg>

          {/* X-Axis Real Date Labels */}
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              paddingLeft: leftAxisW,
              paddingRight: 24,
              marginTop: 6,
              fontFamily: BRAND.fontMono,
              fontSize: 18,
              fontWeight: 600,
              color: '#8B9BC0',
            }}
          >
            {dateLabels.map((lbl, idx) => (
              <span key={idx} style={{ color: idx === dateLabels.length - 1 ? BRAND.text : BRAND.textMuted }}>
                {lbl}
              </span>
            ))}
          </div>
        </div>

        {/* Row 4: Brand Footer */}
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            paddingTop: 12,
            borderTop: '1px solid rgba(255,255,255,0.07)',
            fontFamily: BRAND.fontMono,
            fontSize: 14,
            color: '#6E7FA5',
            letterSpacing: '0.06em',
          }}
        >
          <span>{String(props.priceSource || 'Supplied series')} · {timeframe} drawdown</span>
          <span style={{ color: BRAND.gold, fontWeight: 700 }}>FUNDAMENTALS OF INVESTING</span>
        </div>
      </div>
    </div>
  );
};

/* ── 13. LOWER THIRD STAT (Transparent Alpha Overlay Ribbon over Talking Head) ── */
export const LowerThirdStatTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const kicker = String(props.kicker || props.pill || 'KEY METRIC').toUpperCase();
  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const headline = String(props.headline || '$35.1B Quarterly Revenue');
  const badge = String(props.badge || '');
  const subline = String(props.subline || '');
  const sentiment = String(props.sentiment || 'gold'); // 'gold' | 'bullish' | 'bearish'

  const accent = sentiment === 'bullish' ? BRAND.bullish : sentiment === 'bearish' ? BRAND.bearish : BRAND.goldBright;
  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 150 } });
  const sweepX = interpolate(frame, [toF(0.25, fps), toF(1.1, fps)], [-180, 1180], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.inOut(Easing.cubic),
  });

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, background: 'transparent', overflow: 'hidden' }}>
      <div
        style={{
          position: 'absolute',
          right: 76,
          bottom: 72,
          maxWidth: 1020,
          minWidth: 580,
          borderRadius: 20,
          background: `linear-gradient(100deg, ${withAlpha(BRAND.bgCard, 0.94)} 0%, ${withAlpha(BRAND.bgCard, 0.90)} 100%)`,
          border: `1.8px solid rgba(227, 173, 91, 0.58)`,
          boxShadow: `0 22px 58px rgba(2, 4, 18, 0.78), 0 0 32px ${withAlpha(BRAND.gold, 0.16)}`,
          padding: '22px 34px 22px 26px',
          display: 'flex',
          alignItems: 'center',
          gap: 22,
          overflow: 'hidden',
          transform: `translateY(${interpolate(enter, [0, 1], [68, 0])}px)`,
          opacity: interpolate(enter, [0, 0.35, 1], [0, 0.96, 1]),
        }}
      >
        {/* Left Brushed-Gold Accent Bar */}
        <div
          style={{
            width: 6,
            alignSelf: 'stretch',
            borderRadius: 6,
            background: `linear-gradient(180deg, ${BRAND.goldBright}, ${accent})`,
            boxShadow: `0 0 14px ${accent}77`,
            flexShrink: 0,
          }}
        />

        <div style={{ flex: 1, minWidth: 0, fontFamily: BRAND.fontSans }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 6 }}>
            <span style={{ fontFamily: BRAND.fontMono, fontSize: 15, fontWeight: 800, color: BRAND.goldBright, letterSpacing: '0.10em' }}>
              {kicker}
            </span>
            {ticker ? (
              <span
                style={{
                  padding: '2px 10px',
                  borderRadius: 999,
                  background: `${withAlpha(BRAND.gold, 0.16)}`,
                  border: `1px solid ${withAlpha(BRAND.gold, 0.45)}`,
                  fontFamily: BRAND.fontMono,
                  fontSize: 14,
                  fontWeight: 800,
                  color: BRAND.goldBright,
                }}
              >
                ${ticker}
              </span>
            ) : null}
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 16, flexWrap: 'wrap' }}>
            <span style={{ fontSize: 38, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.02em', lineHeight: 1.1 }}>
              {headline}
            </span>
            {badge ? (
              <span
                style={{
                  padding: '6px 14px',
                  borderRadius: 10,
                  background: `${accent}22`,
                  border: `1.5px solid ${accent}80`,
                  fontFamily: BRAND.fontMono,
                  fontSize: 22,
                  fontWeight: 800,
                  color: accent,
                }}
              >
                {badge}
              </span>
            ) : null}
          </div>

          {subline ? (
            <div style={{ fontSize: 20, color: BRAND.textMuted, marginTop: 6, lineHeight: 1.3 }}>
              {subline}
            </div>
          ) : null}
        </div>

        {/* Subtle sheen */}
        <div
          style={{
            position: 'absolute',
            top: 0,
            bottom: 0,
            left: sweepX,
            width: 180,
            background: `linear-gradient(105deg, transparent 0%, ${withAlpha(BRAND.goldBright, 0.14)} 50%, transparent 100%)`,
            pointerEvents: 'none',
          }}
        />
      </div>
    </div>
  );
};

/* ── 14. REVENUE BARS (Animated Quarterly/Annual Bar Chart) ── */
export const RevenueBarsTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const pill = String(props.pill || 'FINANCIAL GROWTH');
  const title = String(props.title || 'Quarterly Revenue Ramp');
  const subtitle = String(props.subtitle || '');
  const badgeText = String(props.badgeText || '');
  const positive = props.positive !== false;
  const rawBars: { label: string; value: number; display: string; highlight?: boolean }[] =
    Array.isArray(props.bars) && props.bars.length >= 2
      ? props.bars.slice(0, 6).map((b: any, i: number, arr: any[]) => ({
          label: String(b.label || `P${i + 1}`),
          value: Number.isFinite(Number(b.value)) ? Number(b.value) : 0,
          display: String(b.display || b.value || ''),
          highlight: b.highlight !== undefined ? Boolean(b.highlight) : i === arr.length - 1,
        }))
      : [
          { label: "Q1 '25", value: 18.1, display: '$18.1B' },
          { label: "Q2 '25", value: 22.1, display: '$22.1B' },
          { label: "Q3 '25", value: 26.0, display: '$26.0B' },
          { label: "Q4 '25", value: 30.0, display: '$30.0B' },
          { label: "Q1 '26", value: 35.1, display: '$35.1B', highlight: true },
        ];

  const values = comparableValues(rawBars) ?? rawBars.map((b) => b.value);
  const maxVal = Math.max(...values, Number.EPSILON);
  const signed = values.some((v) => v < 0) ? signedBars(values, 380) : null; // room for a label above and below
  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 120 } });
  const badgeCol = positive ? BRAND.bullish : BRAND.bearish;

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden' }}>
      <StageBackdrop />

      <div
        style={{
          position: 'absolute',
          top: 76,
          left: 96,
          width: 1728,
          height: 928,
          borderRadius: 28,
          background: `linear-gradient(155deg, ${withAlpha(BRAND.bgCard, 0.95)} 0%, ${withAlpha(BRAND.bgCard, 0.98)} 100%)`,
          border: `2px solid ${withAlpha(BRAND.gold, 0.48)}`,
          boxShadow: `0 36px 96px rgba(2, 4, 18, 0.86), 0 0 46px ${withAlpha(BRAND.gold, 0.14)}`,
          padding: '48px 60px 44px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          transform: `translateY(${interpolate(enter, [0, 1], [30, 0])}px)`,
          opacity: interpolate(enter, [0, 0.35, 1], [0, 0.95, 1]),
        }}
      >
        {/* Header */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 24 }}>
          <div style={{ fontFamily: BRAND.fontSans }}>
            <GlassPill label={pill} icon="doc" />
            <div style={{ fontSize: 50, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.025em', marginTop: 18 }}>
              {title}
            </div>
            {subtitle ? <div style={{ fontSize: 22, color: BRAND.textMuted, marginTop: 6 }}>{subtitle}</div> : null}
          </div>
          {badgeText ? (
            <div
              style={{
                padding: '14px 26px',
                borderRadius: 16,
                background: `${badgeCol}1e`,
                border: `2px solid ${badgeCol}80`,
                fontFamily: BRAND.fontMono,
                fontSize: 30,
                fontWeight: 800,
                color: badgeCol,
                boxShadow: `0 0 28px ${badgeCol}24`,
              }}
            >
              {badgeText}
            </div>
          ) : null}
        </div>

        {/* Animated Bar Plot Area */}
        <div
          style={{
            position: 'relative',
            flex: 1,
            marginTop: 34,
            marginBottom: 14,
            display: 'flex',
            alignItems: 'flex-end',
            justifyContent: 'space-around',
            gap: 36,
            padding: '64px 44px 20px',
            borderBottom: signed ? 'none' : `2px solid ${withAlpha(BRAND.gold, 0.45)}`,
          }}
        >
          {signed ? (
            <div style={{ position: 'absolute', left: 0, right: 0, bottom: 20 + 56 + signed.below, borderTop: `2px solid ${withAlpha(BRAND.gold, 0.6)}` }} />
          ) : null}
          {/* Subtle Horizontal Gridlines */}
          {(signed ? [] : [0.25, 0.5, 0.75, 1.0]).map((lvl) => (
            <div
              key={lvl}
              style={{
                position: 'absolute',
                left: 0,
                right: 0,
                bottom: `${lvl * 78 + 4}%`,
                borderTop: `1px dashed ${withAlpha(BRAND.gold, 0.14)}`,
                pointerEvents: 'none',
              }}
            />
          ))}

          {rawBars.map((bar, idx) => {
            const grow = spring({
              frame: frame - toF(0.28 + idx * 0.16, fps),
              fps,
              config: { damping: 14, stiffness: 110 },
            });
            const hPct = (values[idx] / maxVal) * 410 * Math.max(0, grow);
            const isHi = !!bar.highlight;
            if (signed) {
              const zero = 56 + signed.below;
              const h = Math.max(4, Math.abs(signed.bars[idx]) * Math.max(0, grow));
              const neg = values[idx] < 0;
              const tone = neg ? BRAND.bearish : isHi ? BRAND.goldBright : '#7C94D4';
              return (
                <div key={idx} style={{ flex: 1, maxWidth: 210, height: '100%', position: 'relative', zIndex: 2 }}>
                  <div
                    style={{
                      position: 'absolute',
                      left: 0,
                      right: 0,
                      bottom: neg ? zero - h : zero,
                      height: h,
                      borderRadius: neg ? '4px 4px 16px 16px' : '16px 16px 4px 4px',
                      background: `linear-gradient(${neg ? 0 : 180}deg, ${tone} 0%, ${withAlpha(tone, 0.6)} 100%)`,
                    }}
                  />
                  <div
                    style={{
                      position: 'absolute',
                      left: -40,
                      right: -40,
                      bottom: neg ? zero - h - 52 : zero + h + 12,
                      textAlign: 'center',
                      fontFamily: BRAND.fontMono,
                      fontSize: 34,
                      fontWeight: 800,
                      color: neg ? BRAND.bearish : isHi ? BRAND.goldBright : BRAND.text,
                      opacity: interpolate(grow, [0.4, 1], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
                    }}
                  >
                    {bar.display}
                  </div>
                </div>
              );
            }
            return (
              <div
                key={idx}
                style={{
                  flex: 1,
                  maxWidth: 210,
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  justifyContent: 'flex-end',
                  height: '100%',
                  position: 'relative',
                  zIndex: 2,
                }}
              >
                <div
                  style={{
                    fontFamily: BRAND.fontMono,
                    fontSize: isHi ? 32 : 26,
                    fontWeight: 800,
                    color: isHi ? BRAND.goldBright : BRAND.text,
                    marginBottom: 14,
                    opacity: interpolate(grow, [0.4, 1], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
                    transform: `translateY(${interpolate(grow, [0, 1], [16, 0])}px)`,
                  }}
                >
                  {bar.display}
                </div>
                <div
                  style={{
                    width: '100%',
                    height: Math.max(8, hPct),
                    borderRadius: '16px 16px 4px 4px',
                    background: isHi
                      ? (positive
                          ? `linear-gradient(180deg, ${BRAND.goldBright} 0%, ${BRAND.gold} 55%, rgba(205,157,79,0.55) 100%)`
                          : `linear-gradient(180deg, ${BRAND.bearish} 0%, ${withAlpha(BRAND.bearish, 0.55)} 100%)`)
                      : 'linear-gradient(180deg, rgba(124, 148, 212, 0.52) 0%, rgba(30, 42, 92, 0.72) 100%)',
                    border: isHi ? `2px solid ${positive ? BRAND.goldBright : BRAND.bearish}` : `1.5px solid ${withAlpha(BRAND.gold, 0.32)}`,
                    borderBottom: 'none',
                    boxShadow: isHi ? `0 0 38px ${positive ? `${withAlpha(BRAND.gold, 0.36)}` : `${withAlpha(BRAND.bearish, 0.36)}`}` : '0 10px 26px rgba(2,4,18,0.5)',
                  }}
                />
              </div>
            );
          })}
        </div>

        {/* X-Axis Period Labels */}
        <div style={{ display: 'flex', justifyContent: 'space-around', gap: 36, padding: '0 44px' }}>
          {rawBars.map((bar, idx) => (
            <div
              key={idx}
              style={{
                flex: 1,
                maxWidth: 210,
                textAlign: 'center',
                fontFamily: BRAND.fontMono,
                fontSize: 22,
                fontWeight: bar.highlight ? 800 : 600,
                color: bar.highlight ? BRAND.goldBright : '#94A3B8',
              }}
            >
              {bar.label}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};

/* ── 15. TIMELINE MILESTONES (Animated Horizontal Catalyst Timeline) ── */
import { MovingMilestone } from './MovingMilestone';

export const TimelineMilestonesTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicTimelineMilestonesTemplate props={props} /> : <MovingMilestone props={props} />;
};

const ClassicTimelineMilestonesTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const pill = String(props.pill || 'KEY TIMELINE');
  const title = String(props.title || 'Catalyst Sequence');
  const events: { date: string; title: string; subtitle?: string; sentiment?: string }[] =
    Array.isArray(props.events) && props.events.length >= 2
      ? props.events.slice(0, 4).map((ev: any) => ({
          date: String(ev.date || ''),
          title: String(ev.title || ''),
          subtitle: String(ev.subtitle || ''),
          sentiment: String(ev.sentiment || 'gold'),
        }))
      : [
          { date: 'Q3 2025', title: '10-Q Filing Delayed', subtitle: 'Internal control review begins', sentiment: 'bearish' },
          { date: 'NOV 2025', title: 'Board Inquiry Expanded', subtitle: 'Independent committee formed', sentiment: 'gold' },
          { date: 'DEC 4', title: 'WSJ Report Breaks', subtitle: 'Headline volatility hits stock', sentiment: 'bearish' },
          { date: 'DEC 9', title: 'Compliance Update', subtitle: 'Zero restatement confirmed', sentiment: 'bullish' },
        ];

  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 120 } });
  const lineP = interpolate(frame, [toF(0.25, fps), toF(0.55 + events.length * 0.42, fps)], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden' }}>
      <StageBackdrop />

      <div
        style={{
          position: 'absolute',
          top: 84,
          left: 96,
          width: 1728,
          height: 912,
          borderRadius: 28,
          background: `linear-gradient(155deg, ${withAlpha(BRAND.bgCard, 0.95)} 0%, ${withAlpha(BRAND.bgCard, 0.98)} 100%)`,
          border: `2px solid ${withAlpha(BRAND.gold, 0.48)}`,
          boxShadow: `0 36px 96px rgba(2, 4, 18, 0.86), 0 0 46px ${withAlpha(BRAND.gold, 0.14)}`,
          padding: '50px 58px 54px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          transform: `translateY(${interpolate(enter, [0, 1], [30, 0])}px)`,
          opacity: interpolate(enter, [0, 0.35, 1], [0, 0.95, 1]),
        }}
      >
        <div style={{ fontFamily: BRAND.fontSans }}>
          <GlassPill label={pill} icon="clock" />
          <div style={{ fontSize: 52, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.025em', marginTop: 18 }}>
            {title}
          </div>
        </div>

        {/* Horizontal Glowing Timeline Track + Cards */}
        <div style={{ position: 'relative', flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'center', marginTop: 18 }}>
          {/* Track Rail */}
          <div style={{ position: 'relative', height: 6, margin: '0 60px', borderRadius: 6, background: 'rgba(255,255,255,0.1)' }}>
            <div
              style={{
                width: `${lineP * 100}%`,
                height: '100%',
                borderRadius: 6,
                background: `linear-gradient(90deg, ${BRAND.goldMid}, ${BRAND.goldBright})`,
                boxShadow: `0 0 18px ${withAlpha(BRAND.gold, 0.65)}`,
              }}
            />
          </div>

          {/* Milestone Nodes & Cards */}
          <div style={{ display: 'grid', gridTemplateColumns: `repeat(${events.length}, 1fr)`, gap: 26, marginTop: -17, padding: '0 10px' }}>
            {events.map((ev, idx) => {
              const p = spring({
                frame: frame - toF(0.45 + idx * 0.45, fps),
                fps,
                config: { damping: 14, stiffness: 145 },
              });
              const dotCol = ev.sentiment === 'bullish' ? BRAND.bullish : ev.sentiment === 'bearish' ? BRAND.bearish : BRAND.goldBright;
              return (
                <div
                  key={idx}
                  style={{
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    opacity: interpolate(p, [0, 0.3, 1], [0, 0.92, 1]),
                    transform: `translateY(${interpolate(p, [0, 1], [34, 0])}px)`,
                  }}
                >
                  {/* Node Circle */}
                  <div
                    style={{
                      width: 28,
                      height: 28,
                      borderRadius: '50%',
                      background: BRAND.bgNavy,
                      border: `4px solid ${dotCol}`,
                      boxShadow: `0 0 22px ${dotCol}99`,
                      marginBottom: 24,
                    }}
                  />

                  {/* Event Card */}
                  <div
                    style={{
                      width: '100%',
                      minHeight: 248,
                      borderRadius: 22,
                      background: BRAND.isPaper ? BRAND.panelGradient : 'linear-gradient(160deg, rgba(22, 29, 74, 0.92) 0%, rgba(9, 14, 48, 0.96) 100%)',
                      border: `1.8px solid ${dotCol}66`,
                      boxShadow: '0 18px 44px rgba(2, 4, 18, 0.65)',
                      padding: '28px 26px',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 16,
                      fontFamily: BRAND.fontSans,
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <div
                        style={{
                          padding: '6px 14px',
                          borderRadius: 999,
                          background: `${dotCol}20`,
                          border: `1px solid ${dotCol}70`,
                          fontFamily: BRAND.fontMono,
                          fontSize: 16,
                          fontWeight: 800,
                          color: dotCol,
                          letterSpacing: '0.06em',
                        }}
                      >
                        {ev.date}
                      </div>
                      <span
                        style={{
                          fontFamily: BRAND.fontMono,
                          fontSize: 18,
                          fontWeight: 800,
                          color: `${withAlpha(BRAND.gold, 0.42)}`,
                        }}
                      >
                        0{idx + 1}
                      </span>
                    </div>
                    <div style={{ fontSize: 28, fontWeight: 800, color: BRAND.text, lineHeight: 1.2, letterSpacing: '-0.015em' }}>
                      {ev.title}
                    </div>
                    {ev.subtitle ? (
                      <div style={{ fontSize: 20, color: BRAND.isPaper ? BRAND.textMuted : '#B4C2DC', lineHeight: 1.45 }}>{ev.subtitle}</div>
                    ) : null}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};

/* ── 16. VERDICT GAUGE (Animated Conviction / Valuation Semicircle Meter) ── */
import { ConvictionBands } from './ConvictionBands';

export const VerdictGaugeTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicVerdictGaugeTemplate props={props} /> : <ConvictionBands props={props} />;
};

const ClassicVerdictGaugeTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const pill = String(props.pill || 'CONVICTION CHECK');
  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const title = String(props.title || 'Risk / Reward Assessment');
  const score = Math.max(0, Math.min(100, Number(props.score ?? 75)));
  const verdict = String(props.verdict || (score >= 68 ? 'HIGH CONVICTION' : score <= 34 ? 'HIGH RISK' : 'NEUTRAL / WAIT'));
  const leftLabel = String(props.leftLabel || 'BEARISH');
  const midLabel = String(props.midLabel || 'NEUTRAL');
  const rightLabel = String(props.rightLabel || 'BULLISH');
  const reasons: string[] = Array.isArray(props.reasons) ? props.reasons.slice(0, 3).map(String) : [];

  const verdictCol = score >= 65 ? BRAND.bullish : score <= 35 ? BRAND.bearish : BRAND.goldBright;
  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 120 } });
  const needleP = spring({ frame: frame - toF(0.32, fps), fps, config: { damping: 12, stiffness: 85 } });
  const curScore = score * Math.min(1.06, Math.max(0, needleP));
  // Semicircle: 0 -> -90deg (left), 50 -> 0deg (top), 100 -> +90deg (right)
  const angleDeg = -90 + (curScore / 100) * 180;
  const labelP = spring({ frame: frame - toF(0.95, fps), fps, config: { damping: 14, stiffness: 140 } });

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden' }}>
      <StageBackdrop />

      <div
        style={{
          position: 'absolute',
          top: 76,
          left: 96,
          width: 1728,
          height: 928,
          borderRadius: 28,
          background: `linear-gradient(155deg, ${withAlpha(BRAND.bgCard, 0.95)} 0%, ${withAlpha(BRAND.bgCard, 0.98)} 100%)`,
          border: `2px solid ${withAlpha(BRAND.gold, 0.50)}`,
          boxShadow: `0 36px 96px rgba(2, 4, 18, 0.88), 0 0 50px ${withAlpha(BRAND.gold, 0.14)}`,
          padding: '44px 60px 44px',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'space-between',
          transform: `translateY(${interpolate(enter, [0, 1], [30, 0])}px)`,
          opacity: interpolate(enter, [0, 0.35, 1], [0, 0.95, 1]),
        }}
      >
        {/* Top Row */}
        <div style={{ width: '100%', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <GlassPill label={pill} icon="check" />
          {ticker ? (
            <div
              style={{
                padding: '9px 22px',
                borderRadius: 999,
                background: `${withAlpha(BRAND.gold, 0.16)}`,
                border: `1.5px solid ${withAlpha(BRAND.gold, 0.55)}`,
                fontFamily: BRAND.fontMono,
                fontSize: 22,
                fontWeight: 800,
                color: BRAND.goldBright,
              }}
            >
              ${ticker}
            </div>
          ) : null}
        </div>

        <div style={{ fontFamily: BRAND.fontDisplay, fontSize: 48, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.025em', textAlign: 'center', marginTop: 4 }}>
          {title}
        </div>

        {/* Semicircle SVG Gauge */}
        <div style={{ position: 'relative', width: 760, height: 404, display: 'flex', alignItems: 'flex-end', justifyContent: 'center' }}>
          <svg width="760" height="404" viewBox="0 -26 760 416" style={{ overflow: 'visible' }}>
            <defs>
              <linearGradient id="vgArcGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                <stop offset="0%" stopColor={BRAND.bearish} />
                <stop offset="50%" stopColor={BRAND.gold} />
                <stop offset="100%" stopColor={BRAND.bullish} />
              </linearGradient>
            </defs>
            {/* Background Track Arc */}
            <path d="M 80 340 A 300 300 0 0 1 680 340" fill="none" stroke="rgba(255,255,255,0.09)" strokeWidth="38" strokeLinecap="round" />
            {/* Colored Gradient Arc */}
            <path
              d="M 80 340 A 300 300 0 0 1 680 340"
              fill="none"
              stroke="url(#vgArcGrad)"
              strokeWidth="34"
              strokeLinecap="round"
              style={{ filter: `drop-shadow(0 0 16px ${verdictCol}44)` }}
            />
            {/* Inner Gold Hairline Ring */}
            <path d="M 122 340 A 258 258 0 0 1 638 340" fill="none" stroke={withAlpha(BRAND.gold, 0.28)} strokeWidth="2" strokeDasharray="6 10" />

            {/* Labels around Arc */}
            <text x="80" y="388" textAnchor="middle" fill={BRAND.bearish} fontFamily={BRAND.fontMono} fontSize="18" fontWeight="800">
              {leftLabel}
            </text>
            <text x="380" y="-4" textAnchor="middle" fill={BRAND.goldBright} fontFamily={BRAND.fontMono} fontSize="18" fontWeight="800">
              {midLabel}
            </text>
            <text x="680" y="388" textAnchor="middle" fill={BRAND.bullish} fontFamily={BRAND.fontMono} fontSize="18" fontWeight="800">
              {rightLabel}
            </text>

            {/* Animated Metallic Gold Needle */}
            <g transform={`translate(380, 340) rotate(${angleDeg})`}>
              <polygon points="-10,0 10,0 3,-256 -3,-256" fill={BRAND.goldBright} style={{ filter: `drop-shadow(0 0 14px ${withAlpha(BRAND.goldBright, 0.75)})` }} />
              <circle cx="0" cy="0" r="24" fill={BRAND.bgNavy} stroke={BRAND.goldBright} strokeWidth="5" />
              <circle cx="0" cy="0" r="8" fill={verdictCol} />
            </g>
          </svg>
        </div>

        {/* Verdict Readout + Rationale Pills */}
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: 18,
            opacity: interpolate(labelP, [0, 0.35, 1], [0, 0.94, 1]),
            transform: `translateY(${interpolate(labelP, [0, 1], [20, 0])}px)`,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 18 }}>
            <span
              style={{
                padding: '12px 32px',
                borderRadius: 16,
                background: `${verdictCol}20`,
                border: `2px solid ${verdictCol}85`,
                fontFamily: BRAND.fontSans,
                fontSize: 38,
                fontWeight: 900,
                color: verdictCol,
                letterSpacing: '0.04em',
                boxShadow: `0 0 32px ${verdictCol}28`,
              }}
            >
              {verdict}
            </span>
            <span style={{ fontFamily: BRAND.fontMono, fontSize: 32, fontWeight: 800, color: BRAND.text }}>
              {Math.round(Math.min(100, curScore))}/100
            </span>
          </div>

          {reasons.length ? (
            <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', justifyContent: 'center' }}>
              {reasons.map((r, i) => (
                <div
                  key={i}
                  style={{
                    padding: '10px 20px',
                    borderRadius: 12,
                    background: 'rgba(255,255,255,0.05)',
                    border: `1px solid ${withAlpha(BRAND.gold, 0.32)}`,
                    fontFamily: BRAND.fontSans,
                    fontSize: 21,
                    fontWeight: 600,
                    color: BRAND.text,
                  }}
                >
                  <span style={{ color: BRAND.goldBright, marginRight: 8 }}>&bull;</span>
                  {r}
                </div>
              ))}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
};

/* ============================================================================
 * SHARED SHELL FOR TALKING-HEAD WINDOW (PiP CUTOUT SURROUND) TEMPLATES
 * Renders Royal Navy & Brushed Gold animated surround with a REAL alpha-0
 * rounded cutout window (x:820..1860, y:148..932) so Tevis on V1 shines live
 * inside the studio frame with zero repositioning in DaVinci Resolve!
 * ============================================================================ */
const PIP_WIN = { x: 820, y: 148, w: 1040, h: 784, r: 28 };

export const PipCutoutShell: React.FC<{
  maskId: string;
  ticker?: string;
  kicker?: string;
  footerNote?: string;
  accentColor?: string;
  children: React.ReactNode;
}> = ({ maskId, ticker = '', kicker = 'ANALYSIS', footerNote = 'Fundamentals of Investing', accentColor, children }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const effAccent = accentColor || BRAND.gold;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const headerP = spring({ frame, fps, config: { damping: 18, stiffness: 150, mass: 0.9 } });
  const frameP = spring({ frame: Math.max(0, frame - 3), fps, config: { damping: 16, stiffness: 140, mass: 0.9 } });
  const drift = Math.sin(frame / 28) * 18;
  const cleanTicker = String(ticker || '').replace(/^\$/, '').trim().toUpperCase();

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden', background: 'transparent' }}>
      {/* Masked Royal Navy & Brushed Gold Surround with 100% alpha-transparent cutout window */}
      <svg
        width="1920"
        height="1080"
        viewBox="0 0 1920 1080"
        style={{ position: 'absolute', inset: 0, width: 1920, height: 1080 }}
      >
        <defs>
          <mask id={maskId}>
            <rect x="0" y="0" width="1920" height="1080" fill="white" />
            <rect x={PIP_WIN.x} y={PIP_WIN.y} width={PIP_WIN.w} height={PIP_WIN.h} rx={PIP_WIN.r} ry={PIP_WIN.r} fill="black" />
          </mask>
          <linearGradient id={`${maskId}_bg`} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor={BRAND.bgNavy} />
            <stop offset="48%" stopColor={BRAND.bgNavy} />
            <stop offset="100%" stopColor={BRAND.bgDeep} />
          </linearGradient>
          <radialGradient id={`${maskId}_glow`} cx="22%" cy="85%" r="55%">
            <stop offset="0%" stopColor={effAccent} stopOpacity="0.24" />
            <stop offset="55%" stopColor={BRAND.goldMuted} stopOpacity="0.08" />
            <stop offset="100%" stopColor={BRAND.bgNavy} stopOpacity="0" />
          </radialGradient>
          <linearGradient id={`${maskId}_bezel`} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor={BRAND.goldBright} stopOpacity="0.95" />
            <stop offset="50%" stopColor={effAccent} stopOpacity="0.72" />
            <stop offset="100%" stopColor={BRAND.goldBright} stopOpacity="0.95" />
          </linearGradient>
        </defs>

        {/* Surround background with punched-out transparent window */}
        <g mask={`url(#${maskId})`}>
          <rect x="0" y="0" width="1920" height="1080" fill={`url(#${maskId}_bg)`} />
          <rect x="0" y="0" width="1920" height="1080" fill={`url(#${maskId}_glow)`} />
          {/* Architectural brushed-gold hairlines */}
          <line x1={-60 + drift} y1="900" x2={680 + drift} y2="-60" stroke={BRAND.gold} strokeWidth="1.5" opacity="0.16" />
          <line x1={40 + drift} y1="980" x2={780 + drift} y2="20" stroke={BRAND.goldMuted} strokeWidth="1" opacity="0.12" />
          {/* Subtle grid dots in left stage */}
          <rect x="44" y="148" width="740" height="784" rx="24" fill={BRAND.bgCardGlass} stroke={withAlpha(BRAND.gold, 0.24)} strokeWidth="1.5" />
        </g>

        {/* Glowing metallic bezel around Tevis's live talking-head window */}
        <rect
          x={PIP_WIN.x}
          y={PIP_WIN.y}
          width={PIP_WIN.w}
          height={PIP_WIN.h}
          rx={PIP_WIN.r}
          ry={PIP_WIN.r}
          fill="none"
          stroke={`url(#${maskId}_bezel)`}
          strokeWidth="3"
          opacity={interpolate(frameP, [0, 1], [0.2, 1])}
          style={{ filter: `drop-shadow(0 0 14px ${effAccent}44)` }}
        />
        {/* Sleek corner accents on window frame */}
        <path
          d={`M ${PIP_WIN.x + 28} ${PIP_WIN.y - 6} L ${PIP_WIN.x + 96} ${PIP_WIN.y - 6}`}
          stroke={BRAND.goldBright}
          strokeWidth="4"
          strokeLinecap="round"
        />
        <path
          d={`M ${PIP_WIN.x + PIP_WIN.w - 96} ${PIP_WIN.y + PIP_WIN.h + 6} L ${PIP_WIN.x + PIP_WIN.w - 28} ${PIP_WIN.y + PIP_WIN.h + 6}`}
          stroke={effAccent}
          strokeWidth="4"
          strokeLinecap="round"
        />
      </svg>

      {/* Top Editorial Header Bar */}
      <div
        style={{
          position: 'absolute',
          top: 38,
          left: 52,
          right: 60,
          height: 80,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          opacity: interpolate(headerP, [0, 0.35, 1], [0, 0.9, 1]),
          transform: `translateY(${interpolate(headerP, [0, 1], [-18, 0])}px)`,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          {cleanTicker ? (
            <div
              style={{
                padding: '9px 20px',
                borderRadius: 12,
                background: `${effAccent}24`,
                border: `1.5px solid ${effAccent}88`,
                fontFamily: BRAND.fontMono,
                fontSize: 22,
                fontWeight: 800,
                color: BRAND.text,
                letterSpacing: '0.06em',
              }}
            >
              ${cleanTicker}
            </div>
          ) : null}
          <div
            style={{
              padding: '9px 20px',
              borderRadius: 999,
              background: `${withAlpha(BRAND.gold, 0.14)}`,
              border: `1px solid ${withAlpha(BRAND.gold, 0.42)}`,
              fontFamily: BRAND.fontSans,
              fontSize: 18,
              fontWeight: 800,
              color: BRAND.goldBright,
              letterSpacing: '0.1em',
              textTransform: 'uppercase',
            }}
          >
            {kicker}
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <div style={{ width: 10, height: 10, borderRadius: '50%', background: effAccent, boxShadow: `0 0 12px ${effAccent}` }} />
          <span
            style={{
              fontFamily: BRAND.fontMono,
              fontSize: 17,
              fontWeight: 700,
              color: BRAND.textMuted,
              letterSpacing: '0.12em',
              textTransform: 'uppercase',
            }}
          >
            FUNDAMENTALS OF INVESTING
          </span>
        </div>
      </div>

      {/* Left Animated Data Stage (x: 56..772, y: 160..920) */}
      <div
        style={{
          position: 'absolute',
          left: 68,
          top: 172,
          width: 692,
          height: 736,
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'center',
          gap: 24,
          overflow: 'hidden',
        }}
      >
        {children}
      </div>

      {/* Bottom Editorial Footer Strip */}
      <div
        style={{
          position: 'absolute',
          left: 52,
          right: 60,
          bottom: 34,
          height: 72,
          borderTop: `1px solid ${withAlpha(BRAND.gold, 0.24)}`,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          opacity: interpolate(headerP, [0, 0.4, 1], [0, 0.9, 1]),
        }}
      >
        <span style={{ fontFamily: BRAND.fontSans, fontSize: 19, fontWeight: 600, color: BRAND.textMuted }}>
          {footerNote}
        </span>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div style={{ width: 92, height: 4, borderRadius: 999, background: `linear-gradient(90deg, ${BRAND.gold}, ${effAccent})` }} />
        </div>
      </div>
    </div>
  );
};

/* ============================================================================
 * TEMPLATE 17: Talking-Head Window + Hero Stat & Sub-Metrics (`pip_stat_frame`)
 * ============================================================================ */
export const PipStatFrameTemplate: React.FC<{ props: any }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const ticker = String(props?.ticker || '');
  const kicker = String(props?.kicker || 'KEY METRIC');
  const title = String(props?.title || 'Core Financial Driver');
  const heroValue = String(props?.heroValue || props?.statValue || '$35.1B');
  const heroLabel = String(props?.heroLabel || 'Quarterly Metric');
  const badge = String(props?.badge || '');
  const footerNote = String(props?.footerNote || 'Fundamentals of Investing · Studio Breakdown');
  const sentiment = String(props?.sentiment || 'gold').toLowerCase();
  const accent = sentiment === 'bullish' ? BRAND.bullish : sentiment === 'bearish' ? BRAND.bearish : BRAND.goldBright;

  const metrics: Array<{ label: string; value: string; highlight?: boolean }> =
    Array.isArray(props?.metrics) && props.metrics.length
      ? props.metrics.slice(0, 4).map((m: any) => ({
          label: String(m?.label || 'Metric'),
          value: String(m?.value || '—'),
          highlight: Boolean(m?.highlight),
        }))
      : [
          { label: 'Operating Leverage', value: 'Expanding', highlight: true },
          { label: 'Balance Sheet', value: 'Fortress' },
        ];

  const heroP = spring({ frame: Math.max(0, frame - 4), fps, config: { damping: 14, stiffness: 150, mass: 0.9 } });

  return (
    <PipCutoutShell maskId="pip_stat_mask" ticker={ticker} kicker={kicker} footerNote={footerNote} accentColor={accent}>
      {/* Top Title + Hero Stat Card */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
        <div
          style={{
            fontFamily: BRAND.fontSans,
            fontSize: 36,
            fontWeight: 800,
            color: BRAND.text,
            lineHeight: 1.15,
            letterSpacing: '-0.02em',
          }}
        >
          {title}
        </div>

        <div
          style={{
            padding: '28px 30px',
            borderRadius: 20,
            background: `linear-gradient(145deg, ${withAlpha(BRAND.bgCard, 0.92)}, ${withAlpha(BRAND.bgCard, 0.95)})`,
            border: `1.5px solid ${accent}66`,
            boxShadow: `0 18px 40px rgba(0,0,0,0.45), inset 0 1px 0 rgba(255,255,255,0.08)`,
            transform: `scale(${interpolate(heroP, [0, 1], [0.92, 1])})`,
            opacity: interpolate(heroP, [0, 0.3, 1], [0, 0.9, 1]),
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 8 }}>
            <span style={{ fontFamily: BRAND.fontSans, fontSize: 19, fontWeight: 700, color: BRAND.textMuted, textTransform: 'uppercase', letterSpacing: '0.07em' }}>
              {heroLabel}
            </span>
            {badge ? (
              <span
                style={{
                  padding: '6px 14px',
                  borderRadius: 999,
                  background: `${accent}24`,
                  border: `1px solid ${accent}80`,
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
              fontFamily: BRAND.fontSans,
              fontSize: heroValue.length > 7 ? 74 : 92,
              fontWeight: 900,
              color: accent,
              letterSpacing: '-0.03em',
              lineHeight: 1.02,
              textShadow: `0 0 32px ${accent}38`,
            }}
          >
            {heroValue}
          </div>
        </div>
      </div>

      {/* Supporting Sub-Metrics Stack */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div style={{ fontFamily: BRAND.fontMono, fontSize: 15, fontWeight: 700, color: BRAND.gold, letterSpacing: '0.12em', textTransform: 'uppercase', paddingLeft: 4 }}>
          SUPPORTING METRICS
        </div>
        {metrics.map((m, idx) => {
          const mp = spring({ frame: Math.max(0, frame - (12 + idx * 8)), fps, config: { damping: 16, stiffness: 160, mass: 0.85 } });
          const tone = isNegative(m.value) ? BRAND.bearish : accent; // a loss is never green
          return (
            <div
              key={idx}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '18px 24px',
                borderRadius: 14,
                background: m.highlight ? `${tone}16` : 'rgba(255,255,255,0.045)',
                border: m.highlight ? `1.5px solid ${tone}66` : '1px solid rgba(255,255,255,0.1)',
                opacity: interpolate(mp, [0, 0.35, 1], [0, 0.9, 1]),
                transform: `translateX(${interpolate(mp, [0, 1], [-28, 0])}px)`,
              }}
            >
              <span style={{ fontFamily: BRAND.fontSans, fontSize: 22, fontWeight: 600, color: '#DCE4F2' }}>{m.label}</span>
              <span style={{ fontFamily: BRAND.fontMono, fontSize: 26, fontWeight: 800, color: m.highlight ? tone : '#FFFFFF' }}>
                {m.value}
              </span>
            </div>
          );
        })}
      </div>
    </PipCutoutShell>
  );
};

/* ============================================================================
 * TEMPLATE 18: Talking-Head Window + Live Stock Chart (`pip_chart_frame`)
 * ============================================================================ */
import { DatedPip } from './DatedPip';

export const PipChartFrameTemplate: React.FC<{ props: any }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicPipChartFrameTemplate props={props} /> : <DatedPip props={props} />;
};

const ClassicPipChartFrameTemplate: React.FC<{ props: any }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const ticker = String(props?.ticker || 'NVDA').replace(/^\$/, '').toUpperCase();
  const companyName = String(props?.companyName || ticker);
  const timeframe = String(props?.timeframe || '1Y').toUpperCase();
  const headline = String(props?.headline || `${ticker} Price Action`);
  const badge = String(props?.badge || `${timeframe} CHART`);
  const callout = String(props?.callout || '');
  const logoStageFile = String(props?.logoStageFile || '');

  const rawPts: number[] =
    Array.isArray(props?.pricePoints) && props.pricePoints.length >= 4
      ? props.pricePoints.map((n: any) => Number(n)).filter((n: number) => Number.isFinite(n))
      : [100, 108, 104, 118, 126, 122, 138, 152, 147, 168, 184];

  const firstP = rawPts[0] || 1;
  const lastP = rawPts[rawPts.length - 1] || firstP;
  const pctChange = ((lastP - firstP) / Math.max(0.0001, Math.abs(firstP))) * 100;
  const bullish = pctChange >= 0;
  const lineCol = bullish ? BRAND.bullish : BRAND.bearish;

  const drawProg = interpolate(frame, [4, Math.min(54, Math.round(fps * 1.8))], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });

  const cw = 640;
  const ch = 310;
  const padX = 16;
  const padY = 24;
  const lo = Math.min(...rawPts);
  const hi = Math.max(...rawPts);
  const span = Math.max(0.01, hi - lo);
  const coords = rawPts.map((v, i) => ({
    x: padX + (i / Math.max(1, rawPts.length - 1)) * (cw - padX * 2),
    y: ch - padY - ((v - lo) / span) * (ch - padY * 2),
    v,
  }));

  const floatIdx = drawProg * (coords.length - 1);
  const fullCnt = Math.max(1, Math.floor(floatIdx) + 1);
  const frac = floatIdx - Math.floor(floatIdx);
  const visCoords = coords.slice(0, fullCnt);
  if (fullCnt < coords.length && frac > 0) {
    const a = coords[fullCnt - 1];
    const b = coords[fullCnt];
    visCoords.push({
      x: a.x + (b.x - a.x) * frac,
      y: a.y + (b.y - a.y) * frac,
      v: a.v + (b.v - a.v) * frac,
    });
  }
  const tip = visCoords[visCoords.length - 1] || coords[0];
  const pathD = visCoords.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');
  const areaD = `${pathD} L ${tip.x.toFixed(1)} ${ch - padY + 10} L ${visCoords[0].x.toFixed(1)} ${ch - padY + 10} Z`;
  const curPct = ((tip.v - firstP) / Math.max(0.0001, Math.abs(firstP))) * 100;
  const dateLabels: string[] = Array.isArray(props?.dateLabels) ? props.dateLabels.slice(0, 4) : [];

  const callP = spring({ frame: Math.max(0, frame - 18), fps, config: { damping: 16, stiffness: 150 } });

  return (
    <PipCutoutShell
      maskId="pip_chart_mask"
      ticker={ticker}
      kicker={badge}
      footerNote={`${String(props.priceSource || 'Supplied series')} (${timeframe}) · ${companyName}`}
      accentColor={lineCol}
    >
      {/* Header: Logo + Price + Change */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          {logoStageFile ? (
            <div style={{ width: 56, height: 56, borderRadius: 14, overflow: 'hidden', background: '#FFFFFF', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 6, flexShrink: 0 }}>
              <Img src={staticFile(logoStageFile)} style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
            </div>
          ) : null}
          <div style={{ minWidth: 0 }}>
            <div style={{ fontFamily: BRAND.fontSans, fontSize: 30, fontWeight: 800, color: BRAND.text, lineHeight: 1.12 }}>{headline}</div>
            <div style={{ fontFamily: BRAND.fontSans, fontSize: 18, fontWeight: 600, color: BRAND.textMuted, marginTop: 3 }}>{companyName}</div>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'baseline', gap: 16 }}>
          <span style={{ fontFamily: BRAND.fontMono, fontSize: 56, fontWeight: 900, color: BRAND.text, letterSpacing: '-0.03em' }}>
            ${tip.v.toFixed(2)}
          </span>
          <span
            style={{
              padding: '6px 14px',
              borderRadius: 10,
              background: `${lineCol}22`,
              border: `1.5px solid ${lineCol}75`,
              fontFamily: BRAND.fontMono,
              fontSize: 22,
              fontWeight: 800,
              color: lineCol,
            }}
          >
            {curPct >= 0 ? '+' : ''}{curPct.toFixed(1)}% ({timeframe})
          </span>
        </div>
      </div>

      {/* Live Animated SVG Price Trace */}
      <div
        style={{
          padding: '18px 20px 14px',
          borderRadius: 18,
          background: 'rgba(4, 8, 28, 0.85)',
          border: `1px solid ${lineCol}44`,
        }}
      >
        <svg width={cw} height={ch} viewBox={`0 0 ${cw} ${ch}`} style={{ width: '100%', height: 'auto', display: 'block' }}>
          <defs>
            <linearGradient id="pipChartFill" x1="0%" y1="0%" x2="0%" y2="100%">
              <stop offset="0%" stopColor={lineCol} stopOpacity="0.34" />
              <stop offset="100%" stopColor={lineCol} stopOpacity="0.01" />
            </linearGradient>
          </defs>
          {[0.25, 0.5, 0.75].map((r, i) => (
            <line key={i} x1={padX} y1={ch * r} x2={cw - padX} y2={ch * r} stroke="rgba(255,255,255,0.08)" strokeDasharray="5 7" />
          ))}
          <path d={areaD} fill="url(#pipChartFill)" />
          <path d={pathD} fill="none" stroke={lineCol} strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" style={{ filter: `drop-shadow(0 0 10px ${lineCol}88)` }} />
          <circle cx={tip.x} cy={tip.y} r="10" fill={lineCol} opacity="0.32" />
          <circle cx={tip.x} cy={tip.y} r="5.5" fill={BRAND.text} stroke={lineCol} strokeWidth="3" />
        </svg>
        {dateLabels.length >= 2 ? (
          <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 8, padding: '0 8px', fontFamily: BRAND.fontMono, fontSize: 14, color: BRAND.textMuted }}>
            {dateLabels.map((dl, i) => <span key={i}>{dl}</span>)}
          </div>
        ) : null}
      </div>

      {/* Key Callout Footer */}
      {callout ? (
        <div
          style={{
            padding: '16px 22px',
            borderRadius: 14,
            background: `${withAlpha(BRAND.gold, 0.12)}`,
            border: `1px solid ${withAlpha(BRAND.gold, 0.42)}`,
            fontFamily: BRAND.fontSans,
            fontSize: 21,
            fontWeight: 600,
            color: BRAND.text,
            lineHeight: 1.32,
            opacity: interpolate(callP, [0, 0.4, 1], [0, 0.9, 1]),
            transform: `translateY(${interpolate(callP, [0, 1], [14, 0])}px)`,
          }}
        >
          <span style={{ color: BRAND.goldBright, marginRight: 8 }}>&#9670;</span>
          {callout}
        </div>
      ) : null}
    </PipCutoutShell>
  );
};

/* ============================================================================
 * TEMPLATE 19: Talking-Head Window + Thesis Takeaways (`pip_bullets_frame`)
 * ============================================================================ */
export const PipBulletsFrameTemplate: React.FC<{ props: any }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const ticker = String(props?.ticker || '');
  const kicker = String(props?.kicker || 'KEY TAKEAWAYS');
  const title = String(props?.title || 'Core Investment Thesis');
  const verdictBadge = String(props?.verdictBadge || '');
  const footerNote = String(props?.footerNote || 'Fundamentals of Investing');

  const rawItems = Array.isArray(props?.items) && props.items.length
    ? props.items.slice(0, 4)
    : [
        { title: 'Structural Growth', subtitle: 'Multi-year demand inflection', tag: 'MOAT' },
        { title: 'Margin Expansion', subtitle: 'Operating leverage kicking in', tag: 'SCALE' },
        { title: 'Valuation Disconnect', subtitle: 'Asymmetric risk / reward', tag: 'VALUE' },
      ];
  const items = rawItems.map((it: any) =>
    typeof it === 'string'
      ? { title: it, subtitle: '', tag: '' }
      : { title: String(it?.title || it?.text || 'Point'), subtitle: String(it?.subtitle || ''), tag: String(it?.tag || '') }
  );

  return (
    <PipCutoutShell maskId="pip_bullets_mask" ticker={ticker} kicker={kicker} footerNote={footerNote} accentColor={BRAND.goldBright}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
          <div style={{ fontFamily: BRAND.fontSans, fontSize: 36, fontWeight: 800, color: BRAND.text, lineHeight: 1.15, letterSpacing: '-0.02em' }}>
            {title}
          </div>
          {verdictBadge ? (
            <span
              style={{
                padding: '6px 14px',
                borderRadius: 999,
                background: `${withAlpha(BRAND.bullish, 0.16)}`,
                border: `1px solid ${withAlpha(BRAND.bullish, 0.55)}`,
                fontFamily: BRAND.fontMono,
                fontSize: 15,
                fontWeight: 800,
                color: BRAND.bullish,
                letterSpacing: '0.06em',
              }}
            >
              {verdictBadge}
            </span>
          ) : null}
        </div>
      </div>

      {/* Staggered Numbered Thesis Cards */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 16, flex: 1, justifyContent: 'center', marginTop: 12 }}>
        {items.map((item: { title: string; subtitle: string; tag: string }, idx: number) => {
          const ip = spring({ frame: Math.max(0, frame - (6 + idx * 11)), fps, config: { damping: 15, stiffness: 150, mass: 0.9 } });
          return (
            <div
              key={idx}
              style={{
                display: 'flex',
                alignItems: 'flex-start',
                gap: 18,
                padding: '20px 22px',
                borderRadius: 16,
                background: `linear-gradient(135deg, rgba(19,27,68,0.92), ${withAlpha(BRAND.bgCard, 0.92)})`,
                border: `1.5px solid ${withAlpha(BRAND.gold, 0.34)}`,
                boxShadow: '0 12px 28px rgba(0,0,0,0.35)',
                opacity: interpolate(ip, [0, 0.35, 1], [0, 0.92, 1]),
                transform: `translateX(${interpolate(ip, [0, 1], [-36, 0])}px)`,
              }}
            >
              <div
                style={{
                  width: 44,
                  height: 44,
                  borderRadius: 12,
                  background: `linear-gradient(135deg, ${BRAND.goldBright}, ${BRAND.goldMid})`,
                  color: '#050B2F',
                  fontFamily: BRAND.fontMono,
                  fontSize: 21,
                  fontWeight: 900,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  flexShrink: 0,
                }}
              >
                0{idx + 1}
              </div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
                  <span style={{ fontFamily: BRAND.fontSans, fontSize: 24, fontWeight: 800, color: BRAND.text, lineHeight: 1.2 }}>
                    {item.title}
                  </span>
                  {item.tag ? (
                    <span
                      style={{
                        padding: '4px 10px',
                        borderRadius: 6,
                        background: `${withAlpha(BRAND.gold, 0.16)}`,
                        border: `1px solid ${withAlpha(BRAND.gold, 0.42)}`,
                        fontFamily: BRAND.fontMono,
                        fontSize: 13,
                        fontWeight: 800,
                        color: BRAND.goldBright,
                        flexShrink: 0,
                      }}
                    >
                      {item.tag}
                    </span>
                  ) : null}
                </div>
                {item.subtitle ? (
                  <div style={{ fontFamily: BRAND.fontSans, fontSize: 18, fontWeight: 500, color: '#B7C4DC', marginTop: 5, lineHeight: 1.32 }}>
                    {item.subtitle}
                  </div>
                ) : null}
              </div>
            </div>
          );
        })}
      </div>
    </PipCutoutShell>
  );
};
