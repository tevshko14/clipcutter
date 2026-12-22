import { comparableValues } from './chartScale';
import React from 'react';
import { Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { BRAND as DEFAULT_BRAND, GlassPill, StageBackdrop, useMotionTheme, withAlpha } from './theme';
import { PipCutoutShell } from './templates';

const toF = (sec: number, fps: number) => Math.round(sec * fps);

/* ============================================================================
 * TIER 1 — HIGHEST IMPACT CORE INVESTING TEMPLATES
 * ============================================================================ */

/* ── 20. BULL VS. BEAR MATRIX (2-Column Institutional Scorecard) ── */
import { PairedTheses } from './PairedTheses';

export const BullBearMatrixTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicBullBearMatrixTemplate props={props} /> : <PairedTheses props={props} />;
};

const ClassicBullBearMatrixTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const kicker = String(props.kicker || 'THESIS TRADEOFF').toUpperCase();
  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const title = String(props.title || 'Bull Case vs. Bear Case');
  const bullTitle = String(props.bullTitle || 'BULL CASE');
  const bearTitle = String(props.bearTitle || 'BEAR CASE');
  const bullPoints: string[] = Array.isArray(props.bullPoints) && props.bullPoints.length
    ? props.bullPoints.slice(0, 4).map(String)
    : ['Contracted multi-year AI demand', 'Rapidly shrinking payback periods', 'High operating leverage at scale'];
  const bearPoints: string[] = Array.isArray(props.bearPoints) && props.bearPoints.length
    ? props.bearPoints.slice(0, 4).map(String)
    : ['Heavy upfront CapEx & financing need', 'Power grid & execution delays', 'Customer concentration risk'];
  const verdictNote = String(props.verdictNote || '');

  const headP = spring({ frame, fps, config: { damping: 18, stiffness: 150 } });
  const leftP = spring({ frame: frame - toF(0.15, fps), fps, config: { damping: 16, stiffness: 130 } });
  const rightP = spring({ frame: frame - toF(0.25, fps), fps, config: { damping: 16, stiffness: 130 } });

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden', fontFamily: BRAND.fontSans }}>
      <StageBackdrop glowX={50} glowY={104} glowIntensity={0.28} />
      <div style={{ position: 'relative', zIndex: 2, padding: '64px 96px', height: '100%', boxSizing: 'border-box', display: 'flex', flexDirection: 'column', gap: 28 }}>
        {/* Header */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', opacity: headP, transform: `translateY(${interpolate(headP, [0, 1], [-18, 0])}px)` }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 10 }}>
              <GlassPill label={kicker} icon="doc" />
              {ticker ? (
                <span style={{ padding: '7px 16px', borderRadius: 999, background: `${withAlpha(BRAND.gold, 0.16)}`, border: `1px solid ${withAlpha(BRAND.gold, 0.48)}`, fontFamily: BRAND.fontMono, fontSize: 17, fontWeight: 800, color: BRAND.goldBright }}>
                  ${ticker}
                </span>
              ) : null}
            </div>
            <div style={{ fontSize: 54, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.025em', lineHeight: 1.08 }}>
              {title}
            </div>
          </div>
          <span style={{ fontFamily: BRAND.fontMono, fontSize: 15, color: BRAND.gold, letterSpacing: '0.12em', fontWeight: 700 }}>
            FUNDAMENTALS OF INVESTING
          </span>
        </div>

        {/* Two Columns */}
        <div style={{ flex: 1, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 36, minHeight: 0 }}>
          {/* Bull Panel */}
          <div style={{
            background: BRAND.isPaper ? BRAND.panelGradient : `linear-gradient(160deg, rgba(14, 34, 54, 0.94), ${withAlpha(BRAND.bgCard, 0.94)})`,
            borderRadius: 24,
            border: `1.5px solid ${withAlpha(BRAND.bullish, 0.42)}`,
            borderTop: `6px solid ${BRAND.bullish}`,
            boxShadow: '0 24px 60px rgba(2, 4, 18, 0.72)',
            padding: '34px 36px',
            display: 'flex',
            flexDirection: 'column',
            gap: 22,
            opacity: leftP,
            transform: `translateX(${interpolate(leftP, [0, 1], [-40, 0])}px)`,
          }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', paddingBottom: 16, borderBottom: `1px solid ${withAlpha(BRAND.bullish, 0.22)}` }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                <div style={{ width: 42, height: 42, borderRadius: 12, background: `${withAlpha(BRAND.bullish, 0.18)}`, border: `1.5px solid ${withAlpha(BRAND.bullish, 0.6)}`, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 24, fontWeight: 900, color: BRAND.bullish }}>
                  +
                </div>
                <span style={{ fontSize: 28, fontWeight: 800, color: BRAND.bullish, letterSpacing: '0.06em' }}>{bullTitle}</span>
              </div>
              <span style={{ fontFamily: BRAND.fontMono, fontSize: 15, color: `${withAlpha(BRAND.bullish, 0.85)}`, fontWeight: 700 }}>UPSIDE DRIVERS</span>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 18, flex: 1, justifyContent: 'center' }}>
              {bullPoints.map((pt, i) => {
                const p = spring({ frame: frame - toF(0.35 + i * 0.22, fps), fps, config: { damping: 16, stiffness: 160 } });
                return (
                  <div key={i} style={{
                    display: 'flex', alignItems: 'flex-start', gap: 16, padding: '16px 20px', borderRadius: 14,
                    background: `${withAlpha(BRAND.bullish, 0.08)}`, border: `1px solid ${withAlpha(BRAND.bullish, 0.22)}`,
                    opacity: p, transform: `translateY(${interpolate(p, [0, 1], [18, 0])}px)`,
                  }}>
                    <span style={{ color: BRAND.bullish, fontWeight: 900, fontSize: 22, lineHeight: 1.25 }}>&#10003;</span>
                    <span style={{ fontSize: 25, fontWeight: 600, color: BRAND.text, lineHeight: 1.32 }}>{pt}</span>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Bear Panel */}
          <div style={{
            background: BRAND.isPaper ? BRAND.panelGradient : `linear-gradient(160deg, rgba(44, 16, 40, 0.92), ${withAlpha(BRAND.bgCard, 0.94)})`,
            borderRadius: 24,
            border: `1.5px solid ${withAlpha(BRAND.bearish, 0.42)}`,
            borderTop: `6px solid ${BRAND.bearish}`,
            boxShadow: '0 24px 60px rgba(2, 4, 18, 0.72)',
            padding: '34px 36px',
            display: 'flex',
            flexDirection: 'column',
            gap: 22,
            opacity: rightP,
            transform: `translateX(${interpolate(rightP, [0, 1], [40, 0])}px)`,
          }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', paddingBottom: 16, borderBottom: `1px solid ${withAlpha(BRAND.bearish, 0.22)}` }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                <div style={{ width: 42, height: 42, borderRadius: 12, background: `${withAlpha(BRAND.bearish, 0.18)}`, border: `1.5px solid ${withAlpha(BRAND.bearish, 0.6)}`, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 26, fontWeight: 900, color: BRAND.bearish }}>
                  &minus;
                </div>
                <span style={{ fontSize: 28, fontWeight: 800, color: BRAND.bearish, letterSpacing: '0.06em' }}>{bearTitle}</span>
              </div>
              <span style={{ fontFamily: BRAND.fontMono, fontSize: 15, color: `${withAlpha(BRAND.bearish, 0.85)}`, fontWeight: 700 }}>KEY RISKS</span>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 18, flex: 1, justifyContent: 'center' }}>
              {bearPoints.map((pt, i) => {
                const p = spring({ frame: frame - toF(0.45 + i * 0.22, fps), fps, config: { damping: 16, stiffness: 160 } });
                return (
                  <div key={i} style={{
                    display: 'flex', alignItems: 'flex-start', gap: 16, padding: '16px 20px', borderRadius: 14,
                    background: `${withAlpha(BRAND.bearish, 0.08)}`, border: `1px solid ${withAlpha(BRAND.bearish, 0.22)}`,
                    opacity: p, transform: `translateY(${interpolate(p, [0, 1], [18, 0])}px)`,
                  }}>
                    <span style={{ color: BRAND.bearish, fontWeight: 900, fontSize: 22, lineHeight: 1.25 }}>!</span>
                    <span style={{ fontSize: 25, fontWeight: 600, color: BRAND.text, lineHeight: 1.32 }}>{pt}</span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* Optional Bottom Verdict Bar */}
        {verdictNote ? (
          <div style={{
            padding: '16px 26px', borderRadius: 14, background: `${withAlpha(BRAND.gold, 0.12)}`,
            border: `1px solid ${withAlpha(BRAND.gold, 0.42)}`, display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          }}>
            <span style={{ fontFamily: BRAND.fontMono, fontSize: 16, fontWeight: 800, color: BRAND.goldBright, letterSpacing: '0.08em' }}>BOTTOM LINE</span>
            <span style={{ fontSize: 22, fontWeight: 700, color: BRAND.text }}>{verdictNote}</span>
          </div>
        ) : null}
      </div>
    </div>
  );
};

/* ── 21. VALUATION LADDER (Peer Comps & Multiples Table) ── */
import { ColumnFocus } from './ColumnFocus';

export const ValuationLadderTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicValuationLadderTemplate props={props} /> : <ColumnFocus props={props} />;
};

const ClassicValuationLadderTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const kicker = String(props.kicker || 'PEER VALUATION COMPS').toUpperCase();
  const title = String(props.title || 'Valuation & Growth Comparison');
  const columns: string[] = Array.isArray(props.columns) && props.columns.length
    ? props.columns.slice(0, 4).map(String)
    : ['Fwd P/E', 'EV / Sales', 'Rev Growth', 'Gross Margin'];
  const rawRows: any[] = Array.isArray(props.rows) && props.rows.length
    ? props.rows.slice(0, 5)
    : [
        { ticker: 'NBIS', name: 'Nebius Group', values: ['18.4x', '6.2x', '+140%', '58%'], highlight: true },
        { ticker: 'CRWV', name: 'CoreWeave', values: ['24.1x', '8.9x', '+115%', '54%'], highlight: false },
        { ticker: 'NVDA', name: 'Nvidia Corp', values: ['31.0x', '19.5x', '+68%', '75%'], highlight: false },
      ];
  const footerNote = String(props.footerNote || '');

  const headP = spring({ frame, fps, config: { damping: 18, stiffness: 150 } });
  const gridCols = `2.1fr ${columns.map(() => '1fr').join(' ')}`;

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden', fontFamily: BRAND.fontSans }}>
      <StageBackdrop glowX={48} glowY={106} glowIntensity={0.30} />
      <div style={{ position: 'relative', zIndex: 2, padding: '68px 104px', height: '100%', boxSizing: 'border-box', display: 'flex', flexDirection: 'column', gap: 28 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', opacity: headP, transform: `translateY(${interpolate(headP, [0, 1], [-16, 0])}px)` }}>
          <div>
            <GlassPill label={kicker} icon="doc" style={{ marginBottom: 12 }} />
            <div style={{ fontSize: 52, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.025em' }}>{title}</div>
          </div>
          <span style={{ fontFamily: BRAND.fontMono, fontSize: 15, color: BRAND.gold, fontWeight: 700, letterSpacing: '0.1em' }}>
            INSTITUTIONAL COMP SHEET
          </span>
        </div>

        {/* Table Shell */}
        <div style={{
          flex: 1, background: BRAND.bgCard, borderRadius: 24, border: `1.5px solid ${withAlpha(BRAND.gold, 0.34)}`,
          boxShadow: '0 28px 72px rgba(2,4,18,0.75)', padding: '26px 34px', display: 'flex', flexDirection: 'column', gap: 14,
        }}>
          {/* Column Headers */}
          <div style={{
            display: 'grid', gridTemplateColumns: gridCols, alignItems: 'center', padding: '12px 24px',
            borderBottom: `1.5px solid ${withAlpha(BRAND.gold, 0.28)}`, fontFamily: BRAND.fontMono,
            fontSize: 18, fontWeight: 800, color: BRAND.goldBright, letterSpacing: '0.07em', textTransform: 'uppercase',
          }}>
            <span>COMPANY / TICKER</span>
            {columns.map((col, ci) => (
              <span key={ci} style={{ textAlign: 'right' }}>{col}</span>
            ))}
          </div>

          {/* Rows */}
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'space-evenly', gap: 12 }}>
            {rawRows.map((row, idx) => {
              const p = spring({ frame: frame - toF(0.2 + idx * 0.16, fps), fps, config: { damping: 16, stiffness: 155 } });
              const hi = Boolean(row.highlight);
              const vals: string[] = Array.isArray(row.values) ? row.values.map(String) : [];
              const tk = String(row.ticker || '').replace(/^\$/, '').toUpperCase();
              return (
                <div key={idx} style={{
                  display: 'grid', gridTemplateColumns: gridCols, alignItems: 'center',
                  padding: '22px 24px', borderRadius: 16,
                  background: hi ? `linear-gradient(90deg, ${withAlpha(BRAND.gold, 0.22)}, ${withAlpha(BRAND.gold, 0.08)})` : 'rgba(255,255,255,0.035)',
                  border: hi ? `2px solid ${BRAND.goldBright}` : '1px solid rgba(255,255,255,0.08)',
                  boxShadow: hi ? `0 10px 34px ${withAlpha(BRAND.gold, 0.22)}` : 'none',
                  opacity: p, transform: `translateY(${interpolate(p, [0, 1], [22, 0])}px)`,
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 16, minWidth: 0 }}>
                    <span style={{
                      padding: '6px 14px', borderRadius: 10, fontFamily: BRAND.fontMono, fontSize: 20, fontWeight: 900,
                      background: hi ? BRAND.goldBright : 'rgba(255,255,255,0.09)', color: hi ? BRAND.inkOnBrightAccent : BRAND.text, minWidth: 84, textAlign: 'center',
                    }}>
                      {tk || `P${idx + 1}`}
                    </span>
                    <span style={{ fontSize: 26, fontWeight: hi ? 800 : 600, color: hi ? '#FFFFFF' : BRAND.textMuted, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {String(row.name || tk)}
                    </span>
                  </div>
                  {columns.map((_, ci) => {
                    const v = vals[ci] || '—';
                    const isPos = v.startsWith('+');
                    const isNeg = v.startsWith('-');
                    return (
                      <span key={ci} style={{
                        textAlign: 'right', fontFamily: BRAND.fontMono, fontVariantNumeric: 'tabular-nums',
                        fontSize: 27, fontWeight: hi ? 800 : 700,
                        color: hi ? BRAND.goldBright : (isPos ? BRAND.bullish : isNeg ? BRAND.bearish : BRAND.text),
                      }}>
                        {v}
                      </span>
                    );
                  })}
                </div>
              );
            })}
          </div>
        </div>

        {footerNote ? (
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 20, color: BRAND.textMuted }}>
            <span>{footerNote}</span>
            <span style={{ color: BRAND.gold, fontWeight: 700, fontFamily: BRAND.fontMono, fontSize: 15 }}>FUNDAMENTALS OF INVESTING</span>
          </div>
        ) : null}
      </div>
    </div>
  );
};

/* ── 22. WATERFALL BRIDGE (CapEx / Cash / Unit Economics Flow) ── */
export const WaterfallBridgeTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const kicker = String(props.kicker || 'CAPITAL & CASH BRIDGE').toUpperCase();
  const title = String(props.title || 'How the Funding Math Breaks Down');
  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const unit = String(props.unit || '$B');
  const summaryNote = String(props.summaryNote || '');
  const rawSteps: any[] = Array.isArray(props.steps) && props.steps.length >= 2
    ? props.steps.slice(0, 6)
    : [
        { label: 'Total CapEx', value: 45, display: '$45B', kind: 'start' },
        { label: 'Customer Prepay', value: -14, display: '-$14B', kind: 'sub' },
        { label: 'Asset-Backed Debt', value: -18, display: '-$18B', kind: 'sub' },
        { label: 'Operating Cash', value: -8, display: '-$8B', kind: 'sub' },
        { label: 'Equity Gap', value: 5, display: '$5B', kind: 'total' },
      ];

  const shownSteps = rawSteps.map((st) => ({ value: Number(st.value || 0), display: String(st.display || '') }));
  const drawn = comparableValues(shownSteps); // null: the steps measure different things, so no bar height would be true

  // Compute running waterfall bounds cleanly
  let running = 0;
  const computed = rawSteps.map((st, idx) => {
    const val = drawn ? drawn[idx] : Number(st.value || 0);
    const kind = String(st.kind || (idx === 0 ? 'start' : idx === rawSteps.length - 1 ? 'total' : (val >= 0 ? 'add' : 'sub')));
    let y0 = 0;
    let y1 = val;
    if (kind === 'start') {
      running = val;
      y0 = 0;
      y1 = val;
    } else if (kind === 'total') {
      y0 = 0;
      y1 = val !== 0 ? val : running;
      running = y1;
    } else {
      y0 = running;
      y1 = running + val;
      running = y1;
    }
    const disp = String(st.display || `${val > 0 && kind === 'add' ? '+' : ''}${val}${unit}`);
    return { label: String(st.label || `Step ${idx + 1}`), val, kind, y0, y1, disp };
  });

  const allY = computed.flatMap((c) => [0, c.y0, c.y1]);
  const minY = Math.min(0, ...allY);
  const maxY = Math.max(1, ...allY);
  const spanY = Math.max(1e-3, maxY - minY);

  const chartW = 1640;
  const chartH = 540;
  const padTop = 70;
  const padBot = 86;
  const plotH = chartH - padTop - padBot;
  const toPy = (v: number) => padTop + (1 - (v - minY) / spanY) * plotH;
  const zeroY = toPy(0);
  const slotW = chartW / computed.length;
  const barW = Math.min(180, slotW * 0.56);

  const headP = spring({ frame, fps, config: { damping: 18, stiffness: 150 } });

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden', fontFamily: BRAND.fontSans }}>
      <StageBackdrop glowX={52} glowY={108} glowIntensity={0.32} />
      <div style={{ position: 'relative', zIndex: 2, padding: '64px 104px', height: '100%', boxSizing: 'border-box', display: 'flex', flexDirection: 'column', gap: 24 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', opacity: headP }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 10 }}>
              <GlassPill label={kicker} icon="doc" />
              {ticker ? <span style={{ padding: '7px 14px', borderRadius: 999, background: `${withAlpha(BRAND.gold, 0.16)}`, border: `1px solid ${withAlpha(BRAND.gold, 0.45)}`, fontFamily: BRAND.fontMono, fontSize: 17, fontWeight: 800, color: BRAND.goldBright }}>${ticker}</span> : null}
            </div>
            <div style={{ fontSize: 50, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.025em' }}>{title}</div>
          </div>
          <span style={{ fontFamily: BRAND.fontMono, fontSize: 15, color: BRAND.gold, fontWeight: 700, letterSpacing: '0.1em' }}>{drawn ? 'WATERFALL BRIDGE' : 'STEP BY STEP'}</span>
        </div>

        <div style={{
          flex: 1, background: BRAND.bgCard, borderRadius: 24, border: `1.5px solid ${withAlpha(BRAND.gold, 0.32)}`,
          boxShadow: '0 26px 68px rgba(2,4,18,0.75)', padding: '26px 36px', display: 'flex', flexDirection: 'column', justifyContent: 'center',
        }}>
          {!drawn ? (
            <div style={{ display: 'flex', gap: 28, alignItems: 'stretch' }}>
              {computed.map((c, i) => {
                const p = spring({ frame: frame - toF(0.2 + i * 0.22, fps), fps, config: { damping: 16, stiffness: 140 } });
                const last = i === computed.length - 1;
                return (
                  <div key={i} style={{
                    flex: 1, minWidth: 0, padding: '44px 28px', borderRadius: 20, textAlign: 'center', opacity: p,
                    transform: `translateY(${interpolate(p, [0, 1], [24, 0])}px)`,
                    background: withAlpha(BRAND.gold, last ? 0.14 : 0.05), border: `2px solid ${withAlpha(BRAND.gold, last ? 0.7 : 0.25)}`,
                  }}>
                    <div style={{ fontSize: 32, fontWeight: 650, color: BRAND.textMuted, lineHeight: 1.25, minHeight: 120 }}>{c.label}</div>
                    <div style={{ fontSize: Math.min(72, (computed.length > 4 ? 380 : 560) / Math.max(5, c.disp.length)), fontWeight: 800, color: last ? BRAND.goldBright : BRAND.text, whiteSpace: 'nowrap' }}>{c.disp}</div>
                  </div>
                );
              })}
            </div>
          ) : <svg viewBox={`0 0 ${chartW} ${chartH}`} style={{ width: '100%', height: '100%' }}>
            {/* Baseline */}
            <line x1={20} y1={zeroY} x2={chartW - 20} y2={zeroY} stroke="rgba(255,255,255,0.22)" strokeWidth="2" />

            {computed.map((c, i) => {
              const p = spring({ frame: frame - toF(0.2 + i * 0.22, fps), fps, config: { damping: 16, stiffness: 140 } });
              const cx = i * slotW + slotW / 2;
              const x = cx - barW / 2;
              const topVal = Math.max(c.y0, c.y1);
              const botVal = Math.min(c.y0, c.y1);
              const pyTop = toPy(topVal);
              const pyBot = toPy(botVal);
              const fullH = Math.max(10, pyBot - pyTop);
              const animH = fullH * p;
              const animY = c.kind === 'sub' ? pyTop : pyBot - animH;

              const fill = c.kind === 'total'
                ? BRAND.goldBright
                : c.kind === 'start'
                  ? '#60A5FA'
                  : c.kind === 'add'
                    ? BRAND.bullish
                    : BRAND.bearish;

              // Connector to next bar
              const next = computed[i + 1];
              const connY = toPy(c.y1);
              const nextX = (i + 1) * slotW + slotW / 2 - barW / 2;

              return (
                <g key={i}>
                  {next ? (
                    <line
                      x1={x + barW}
                      y1={connY}
                      x2={nextX}
                      y2={connY}
                      stroke={withAlpha(BRAND.gold, 0.45)}
                      strokeWidth="2"
                      strokeDasharray="6 6"
                      opacity={p}
                    />
                  ) : null}
                  <rect x={x} y={animY} width={barW} height={animH} rx={12} fill={fill} opacity={0.92} />
                  <text
                    x={cx}
                    y={Math.max(36, pyTop - 16)}
                    textAnchor="middle"
                    fill={fill}
                    fontFamily={BRAND.fontMono}
                    fontSize="28"
                    fontWeight="800"
                    opacity={p}
                  >
                    {c.disp}
                  </text>
                  <text
                    x={cx}
                    y={chartH - 22}
                    textAnchor="middle"
                    fill={BRAND.text}
                    fontFamily={BRAND.fontSans}
                    fontSize="22"
                    fontWeight="700"
                  >
                    {c.label.length > 18 ? c.label.slice(0, 17) + '…' : c.label}
                  </text>
                </g>
              );
            })}
          </svg>}
        </div>

        {summaryNote ? (
          <div style={{ padding: '14px 24px', borderRadius: 14, background: `${withAlpha(BRAND.gold, 0.11)}`, border: `1px solid ${withAlpha(BRAND.gold, 0.38)}`, fontSize: 22, fontWeight: 700, color: BRAND.text, textAlign: 'center' }}>
            {summaryNote}
          </div>
        ) : null}
      </div>
    </div>
  );
};

/* ── 23. SCENARIO PROJECTOR (Bear / Base / Bull Target & CAGR Cards) ── */
import { EqualCases } from './EqualCases';

export const ScenarioProjectorTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicScenarioProjectorTemplate props={props} /> : <EqualCases props={props} />;
};

const ClassicScenarioProjectorTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const kicker = String(props.kicker || 'VALUATION SCENARIOS').toUpperCase();
  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const title = String(props.title || '3-Year Price & Return Scenarios');
  const horizon = String(props.horizon || '2028 TARGET').toUpperCase();
  const currentPrice = String(props.currentPrice || '');
  const scenarios: any[] = Array.isArray(props.scenarios) && props.scenarios.length >= 3
    ? props.scenarios.slice(0, 3)
    : [
        { tier: 'BEAR CASE', target: '$32', upside: '-18% (-6% CAGR)', assumption: 'Slower GPU buildout & margin pressure' },
        { tier: 'BASE CASE', target: '$74', upside: '+92% (+24% CAGR)', assumption: 'Contracted backlog ramps cleanly by 2027', highlight: true },
        { tier: 'BULL CASE', target: '$118', upside: '+205% (+45% CAGR)', assumption: 'Full 1GW+ capacity + multiple re-rating' },
      ];

  const headP = spring({ frame, fps, config: { damping: 18, stiffness: 150 } });

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden', fontFamily: BRAND.fontSans }}>
      <StageBackdrop glowX={50} glowY={100} glowIntensity={0.34} />
      <div style={{ position: 'relative', zIndex: 2, padding: '68px 104px', height: '100%', boxSizing: 'border-box', display: 'flex', flexDirection: 'column', gap: 32 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', opacity: headP }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 12 }}>
              <GlassPill label={kicker} icon="doc" />
              {ticker ? <span style={{ padding: '7px 16px', borderRadius: 999, background: `${withAlpha(BRAND.gold, 0.16)}`, border: `1px solid ${withAlpha(BRAND.gold, 0.45)}`, fontFamily: BRAND.fontMono, fontSize: 17, fontWeight: 800, color: BRAND.goldBright }}>${ticker}</span> : null}
              <span style={{ padding: '7px 14px', borderRadius: 999, background: 'rgba(255,255,255,0.08)', fontFamily: BRAND.fontMono, fontSize: 15, fontWeight: 700, color: BRAND.textMuted }}>{horizon}</span>
            </div>
            <div style={{ fontSize: 52, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.025em' }}>{title}</div>
          </div>
          {currentPrice ? (
            <div style={{ textAlign: 'right' }}>
              <div style={{ fontFamily: BRAND.fontMono, fontSize: 14, color: BRAND.textMuted, letterSpacing: '0.08em' }}>CURRENT PRICE</div>
              <div style={{ fontFamily: BRAND.fontMono, fontSize: 34, fontWeight: 800, color: BRAND.text }}>{currentPrice}</div>
            </div>
          ) : null}
        </div>

        <div style={{ flex: 1, display: 'grid', gridTemplateColumns: '1fr 1.08fr 1fr', gap: 30, alignItems: 'center' }}>
          {scenarios.map((sc, i) => {
            const p = spring({ frame: frame - toF(0.2 + i * 0.2, fps), fps, config: { damping: 16, stiffness: 145 } });
            const tier = String(sc.tier || (i === 0 ? 'BEAR CASE' : i === 1 ? 'BASE CASE' : 'BULL CASE')).toUpperCase();
            const isBear = tier.includes('BEAR') || i === 0;
            const isBull = tier.includes('BULL') || i === 2;
            const isBase = !isBear && !isBull;
            const accent = isBear ? BRAND.bearish : isBull ? BRAND.bullish : BRAND.goldBright;
            const upside = String(sc.upside || '');
            const isNeg = upside.trim().startsWith('-');
            return (
              <div key={i} style={{
                height: isBase ? 580 : 530,
                borderRadius: 24,
                background: BRAND.isPaper ? BRAND.panelGradient : isBase
                  ? `linear-gradient(165deg, rgba(24, 30, 74, 0.96), ${withAlpha(BRAND.bgCard, 0.96)})`
                  : `linear-gradient(165deg, ${withAlpha(BRAND.bgCard, 0.94)}, rgba(6, 10, 34, 0.94))`,
                border: isBase ? `2.5px solid ${BRAND.goldBright}` : `1.5px solid ${accent}55`,
                borderTop: `7px solid ${accent}`,
                boxShadow: isBase ? `0 30px 76px ${withAlpha(BRAND.gold, 0.22)}` : '0 22px 54px rgba(2,4,18,0.7)',
                padding: '36px 34px',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
                opacity: p,
                transform: `translateY(${interpolate(p, [0, 1], [34, 0])}px)`,
              }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 24 }}>
                    <span style={{ fontFamily: BRAND.fontMono, fontSize: 18, fontWeight: 900, color: accent, letterSpacing: '0.1em' }}>{tier}</span>
                    {isBase ? <span style={{ padding: '4px 12px', borderRadius: 999, background: BRAND.goldBright, color: BRAND.inkOnBrightAccent, fontSize: 13, fontWeight: 900 }}>PRIMARY</span> : null}
                  </div>
                  <div style={{ fontSize: isBase ? 88 : 76, fontWeight: 900, color: BRAND.text, letterSpacing: '-0.03em', lineHeight: 1.0, fontVariantNumeric: 'tabular-nums' }}>
                    {String(sc.target || '$0')}
                  </div>
                  {upside ? (
                    <div style={{
                      display: 'inline-block', marginTop: 18, padding: '8px 18px', borderRadius: 12,
                      background: isNeg ? `${withAlpha(BRAND.bearish, 0.16)}` : `${withAlpha(BRAND.bullish, 0.16)}`,
                      border: `1px solid ${isNeg ? `${withAlpha(BRAND.bearish, 0.5)}` : `${withAlpha(BRAND.bullish, 0.5)}`}`,
                      fontFamily: BRAND.fontMono, fontSize: 21, fontWeight: 800,
                      color: isNeg ? BRAND.bearish : BRAND.bullish,
                    }}>
                      {upside}
                    </div>
                  ) : null}
                </div>

                <div style={{ paddingTop: 22, borderTop: '1px solid rgba(255,255,255,0.12)' }}>
                  <div style={{ fontFamily: BRAND.fontMono, fontSize: 13, color: BRAND.textMuted, letterSpacing: '0.08em', marginBottom: 8 }}>KEY ASSUMPTION</div>
                  <div style={{ fontSize: 23, fontWeight: 600, color: BRAND.text, lineHeight: 1.38 }}>
                    {String(sc.assumption || '')}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};

/* ── 24. ECOSYSTEM FLYWHEEL (Supply Chain / Business Moat Flow) ── */
import { ReturnLoop } from './ReturnLoop';

export const EcosystemFlywheelTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) =>
  props?.variant === 'classic'
    ? <ClassicEcosystemFlywheelTemplate props={props} />
    : <ReturnLoop props={props} />;

const ClassicEcosystemFlywheelTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const kicker = String(props.kicker || 'BUSINESS FLYWHEEL').toUpperCase();
  const title = String(props.title || 'How the Value Chain Compounds');
  const nodes: any[] = Array.isArray(props.nodes) && props.nodes.length >= 2
    ? props.nodes.slice(0, 4)
    : [
        { step: '01', title: 'GPU Clusters', subtitle: 'Next-gen Nvidia Blackwell racks', metric: '1GW+ Pipeline' },
        { step: '02', title: 'AI Cloud Stack', subtitle: 'Managed inference & training', metric: 'Higher Margin' },
        { step: '03', title: 'Enterprise Lock-In', subtitle: 'Multi-year contracted backlog', metric: '$20B+ Backlog' },
      ];
  const cycleNote = String(props.cycleNote || 'Each stage reinforces pricing power and lowers unit cost');

  const headP = spring({ frame, fps, config: { damping: 18, stiffness: 150 } });
  const pulse = (Math.sin(frame / 10) + 1) / 2;

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden', fontFamily: BRAND.fontSans }}>
      <StageBackdrop glowX={50} glowY={96} glowIntensity={0.32} ribbon />
      <div style={{ position: 'relative', zIndex: 2, padding: '72px 96px', height: '100%', boxSizing: 'border-box', display: 'flex', flexDirection: 'column', gap: 36 }}>
        <div style={{ opacity: headP, transform: `translateY(${interpolate(headP, [0, 1], [-16, 0])}px)` }}>
          <GlassPill label={kicker} icon="doc" style={{ marginBottom: 12 }} />
          <div style={{ fontSize: 54, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.025em' }}>{title}</div>
        </div>

        {/* Connected Nodes */}
        <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 14 }}>
          {nodes.map((nd, i) => {
            const p = spring({ frame: frame - toF(0.2 + i * 0.25, fps), fps, config: { damping: 15, stiffness: 140 } });
            const acc = nd.accent === 'bullish' ? BRAND.bullish : nd.accent === 'blue' ? '#60A5FA' : BRAND.goldBright;
            return (
              <React.Fragment key={i}>
                <div style={{
                  flex: 1, height: 420, borderRadius: 24,
                  background: BRAND.isPaper ? BRAND.panelGradient : `linear-gradient(160deg, ${withAlpha(BRAND.bgCard, 0.95)}, rgba(6, 11, 36, 0.95))`,
                  border: `1.8px solid ${acc}66`,
                  boxShadow: `0 24px 60px rgba(2,4,18,0.75), 0 0 28px ${acc}18`,
                  padding: '32px 28px', display: 'flex', flexDirection: 'column', justifyContent: 'space-between',
                  opacity: p, transform: `translateY(${interpolate(p, [0, 1], [30, 0])}px)`,
                }}>
                  <div>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 22 }}>
                      <span style={{ fontFamily: BRAND.fontMono, fontSize: 20, fontWeight: 900, color: BRAND.inkOnAccent, background: acc, padding: '6px 14px', borderRadius: 10 }}>
                        {String(nd.step || `0${i + 1}`)}
                      </span>
                      <div style={{ width: 12, height: 12, borderRadius: '50%', background: acc, boxShadow: `0 0 14px ${acc}` }} />
                    </div>
                    <div style={{ fontSize: 32, fontWeight: 800, color: BRAND.text, lineHeight: 1.15, marginBottom: 14 }}>
                      {String(nd.title || '')}
                    </div>
                    <div style={{ fontSize: 21, fontWeight: 500, color: '#B5C2DF', lineHeight: 1.4 }}>
                      {String(nd.subtitle || '')}
                    </div>
                  </div>
                  {nd.metric ? (
                    <div style={{ padding: '12px 16px', borderRadius: 12, background: `${acc}18`, border: `1px solid ${acc}55`, fontFamily: BRAND.fontMono, fontSize: 20, fontWeight: 800, color: acc, textAlign: 'center' }}>
                      {String(nd.metric)}
                    </div>
                  ) : null}
                </div>

                {i < nodes.length - 1 ? (
                  <div style={{ width: 58, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0, opacity: p }}>
                    <svg width="56" height="32" viewBox="0 0 56 32">
                      <line x1="4" y1="16" x2="42" y2="16" stroke={BRAND.goldBright} strokeWidth="4" strokeLinecap="round" opacity={0.55 + pulse * 0.45} />
                      <polyline points="34,6 48,16 34,26" fill="none" stroke={BRAND.goldBright} strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  </div>
                ) : null}
              </React.Fragment>
            );
          })}
        </div>

        {/* Bottom Compounding Loop Bar */}
        <div style={{
          padding: '18px 28px', borderRadius: 16, background: `${withAlpha(BRAND.gold, 0.12)}`,
          border: `1px solid ${withAlpha(BRAND.gold, 0.42)}`, display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        }}>
          <span style={{ fontFamily: BRAND.fontMono, fontSize: 16, fontWeight: 800, color: BRAND.goldBright, letterSpacing: '0.1em' }}>COMPOUNDING MOAT</span>
          <span style={{ fontSize: 22, fontWeight: 700, color: BRAND.text }}>{cycleNote}</span>
        </div>
      </div>
    </div>
  );
};

/* ── 25. CHAPTER BUMPER (2.5s–4s Kinetic Section Divider) ── */
export const ChapterBumperTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const partNumber = String(props.partNumber || 'PART 02').toUpperCase();
  const numOnly = partNumber.replace(/[^0-9]/g, '') || '02';
  const title = String(props.title || 'The Funding & Valuation Catch');
  const subtitle = String(props.subtitle || '');
  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();

  const lineW = interpolate(frame, [toF(0.08, fps), toF(0.55, fps)], [0, 760], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic),
  });
  const titleP = spring({ frame: frame - toF(0.14, fps), fps, config: { damping: 16, stiffness: 150 } });
  const subP = spring({ frame: frame - toF(0.32, fps), fps, config: { damping: 18, stiffness: 140 } });

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden', fontFamily: BRAND.fontSans, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <StageBackdrop glowX={50} glowY={55} glowIntensity={0.42} ribbon />
      {/* Oversized metallic watermark numeral */}
      <div style={{
        position: 'absolute', fontFamily: BRAND.fontMono, fontSize: 460, fontWeight: 900,
        color: `${withAlpha(BRAND.gold, 0.075)}`, letterSpacing: '-0.06em', userSelect: 'none',
        transform: `scale(${interpolate(titleP, [0, 1], [0.92, 1])})`,
      }}>
        {numOnly}
      </div>

      <div style={{ position: 'relative', zIndex: 2, maxWidth: 1440, textAlign: 'center', padding: '0 80px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 22 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 14, opacity: titleP }}>
          <span style={{ padding: '8px 22px', borderRadius: 999, background: `${withAlpha(BRAND.gold, 0.18)}`, border: `1.5px solid ${BRAND.goldBright}`, fontFamily: BRAND.fontMono, fontSize: 20, fontWeight: 900, color: BRAND.goldBright, letterSpacing: '0.14em' }}>
            {partNumber}
          </span>
          {ticker ? <span style={{ padding: '8px 18px', borderRadius: 999, background: 'rgba(255,255,255,0.08)', fontFamily: BRAND.fontMono, fontSize: 19, fontWeight: 800, color: BRAND.text }}>${ticker}</span> : null}
        </div>

        <div style={{ fontSize: 78, fontWeight: 900, color: BRAND.text, letterSpacing: '-0.03em', lineHeight: 1.08, opacity: titleP, transform: `translateY(${interpolate(titleP, [0, 1], [28, 0])}px)` }}>
          {title}
        </div>

        <div style={{ width: lineW, height: 4, borderRadius: 4, background: `linear-gradient(90deg, transparent, ${BRAND.goldBright}, transparent)`, boxShadow: `0 0 22px ${BRAND.gold}` }} />

        {subtitle ? (
          <div style={{ fontSize: 30, fontWeight: 500, color: BRAND.textMuted, maxWidth: 1120, lineHeight: 1.35, opacity: subP, transform: `translateY(${interpolate(subP, [0, 1], [16, 0])}px)` }}>
            {subtitle}
          </div>
        ) : null}
      </div>
    </div>
  );
};

/* ============================================================================
 * TIER 2 — EARNINGS, PORTFOLIO & SOUNDBITES
 * ============================================================================ */

/* ── 26. EARNINGS SCORECARD (Beat / Miss Report Card) ── */
export const EarningsScorecardTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const kicker = String(props.kicker || 'EARNINGS REPORT CARD').toUpperCase();
  const ticker = String(props.ticker || 'NVDA').replace(/^\$/, '').toUpperCase();
  const quarter = String(props.quarter || 'QUARTERLY RESULTS').toUpperCase();
  const headlineNote = String(props.headlineNote || '');
  const metrics: any[] = Array.isArray(props.metrics) && props.metrics.length
    ? props.metrics.slice(0, 4)
    : [
        { label: 'Revenue', actual: '$35.1B', estimate: 'Est. $33.2B', delta: '+5.7%', status: 'beat' },
        { label: 'Adjusted EPS', actual: '$0.81', estimate: 'Est. $0.75', delta: '+8.0%', status: 'beat' },
        { label: 'Gross Margin', actual: '74.6%', estimate: 'Est. 74.0%', delta: '+60 bps', status: 'beat' },
        { label: 'Next-Q Guidance', actual: '$37.5B', estimate: 'Est. $37.0B', delta: 'RAISED', status: 'raised' },
      ];

  const headP = spring({ frame, fps, config: { damping: 18, stiffness: 150 } });
  const cols = metrics.length <= 3 ? `repeat(${metrics.length}, 1fr)` : '1fr 1fr';

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden', fontFamily: BRAND.fontSans }}>
      <StageBackdrop glowX={50} glowY={106} glowIntensity={0.30} />
      <div style={{ position: 'relative', zIndex: 2, padding: '64px 104px', height: '100%', boxSizing: 'border-box', display: 'flex', flexDirection: 'column', gap: 28 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', opacity: headP }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
            <span style={{ padding: '12px 24px', borderRadius: 14, background: BRAND.goldBright, color: BRAND.inkOnBrightAccent, fontFamily: BRAND.fontMono, fontSize: 30, fontWeight: 900 }}>
              ${ticker}
            </span>
            <div>
              <div style={{ fontFamily: BRAND.fontMono, fontSize: 16, fontWeight: 800, color: BRAND.goldBright, letterSpacing: '0.1em' }}>{kicker}</div>
              <div style={{ fontSize: 44, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.02em' }}>{quarter}</div>
            </div>
          </div>
          <span style={{ fontFamily: BRAND.fontMono, fontSize: 15, color: BRAND.textMuted, letterSpacing: '0.1em' }}>FUNDAMENTALS OF INVESTING</span>
        </div>

        <div style={{ flex: 1, display: 'grid', gridTemplateColumns: cols, gap: 26, alignContent: 'center' }}>
          {metrics.map((m, i) => {
            const p = spring({ frame: frame - toF(0.18 + i * 0.18, fps), fps, config: { damping: 15, stiffness: 155 } });
            const st = String(m.status || 'beat').toLowerCase();
            const isMiss = st === 'miss' || st === 'cut';
            const isRaised = st === 'raised';
            const col = isMiss ? BRAND.bearish : isRaised ? BRAND.goldBright : BRAND.bullish;
            const stamp = st.toUpperCase();
            return (
              <div key={i} style={{
                borderRadius: 22, background: BRAND.bgCard, border: `1.8px solid ${col}55`, borderLeft: `7px solid ${col}`,
                boxShadow: '0 22px 54px rgba(2,4,18,0.7)', padding: '30px 34px',
                display: 'flex', flexDirection: 'column', justifyContent: 'space-between', gap: 16,
                opacity: p, transform: `translateY(${interpolate(p, [0, 1], [26, 0])}px)`,
              }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span style={{ fontSize: 24, fontWeight: 700, color: BRAND.textMuted }}>{String(m.label || '')}</span>
                  <span style={{
                    padding: '6px 16px', borderRadius: 10, background: `${col}22`, border: `1.5px solid ${col}`,
                    fontFamily: BRAND.fontMono, fontSize: 18, fontWeight: 900, color: col, letterSpacing: '0.1em',
                  }}>
                    {stamp}
                  </span>
                </div>
                <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 16 }}>
                  <span style={{ fontSize: 64, fontWeight: 900, color: BRAND.text, fontVariantNumeric: 'tabular-nums', letterSpacing: '-0.03em' }}>
                    {String(m.actual || '—')}
                  </span>
                  {m.delta ? (
                    <span style={{ fontFamily: BRAND.fontMono, fontSize: 26, fontWeight: 800, color: col }}>
                      {String(m.delta)}
                    </span>
                  ) : null}
                </div>
                {m.estimate ? (
                  <div style={{ fontFamily: BRAND.fontMono, fontSize: 18, color: BRAND.textMuted }}>
                    Consensus: {String(m.estimate)}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>

        {headlineNote ? (
          <div style={{ padding: '16px 26px', borderRadius: 14, background: `${withAlpha(BRAND.gold, 0.12)}`, border: `1px solid ${withAlpha(BRAND.gold, 0.4)}`, fontSize: 23, fontWeight: 700, color: BRAND.text, textAlign: 'center' }}>
            {headlineNote}
          </div>
        ) : null}
      </div>
    </div>
  );
};

/* ── 27. PORTFOLIO ALLOCATION (Animated Donut Ring + Action Badge) ── */


export const PortfolioAllocationTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const kicker = String(props.kicker || 'PORTFOLIO BREAKDOWN').toUpperCase();
  const title = String(props.title || 'Current Position Sizing');
  const actionBadge = String(props.actionBadge || '');
  const actionTone = String(props.actionTone || 'bullish');
  const centerLabel = String(props.centerLabel || 'ALLOCATION').toUpperCase();
  const centerValue = String(props.centerValue || '100%');
  const rawSlices: any[] = Array.isArray(props.slices) && props.slices.length
    ? props.slices.slice(0, 6)
    : [
        { label: 'Core AI Infra', weight: 38, note: 'NVDA · NBIS' },
        { label: 'Fintech & Banks', weight: 26, note: 'SOFI' },
        { label: 'Cybersecurity', weight: 20, note: 'CRWD · NET' },
        { label: 'Cash Reserve', weight: 16, note: 'Dry powder' },
      ];

  const totalW = Math.max(1e-3, rawSlices.reduce((s, r) => s + Math.max(0.1, Number(r.weight || 0)), 0));
  const sweep = interpolate(frame, [toF(0.15, fps), toF(1.25, fps)], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic),
  });

  const radius = 210;
  const circ = 2 * Math.PI * radius;
  let accum = 0;
  const actCol = actionTone === 'bearish' ? BRAND.bearish : actionTone === 'gold' ? BRAND.goldBright : BRAND.bullish;

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden', fontFamily: BRAND.fontSans }}>
      <StageBackdrop glowX={35} glowY={65} glowIntensity={0.30} />
      <div style={{ position: 'relative', zIndex: 2, padding: '68px 104px', height: '100%', boxSizing: 'border-box', display: 'flex', flexDirection: 'column', gap: 28 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end' }}>
          <div>
            <GlassPill label={kicker} icon="doc" style={{ marginBottom: 12 }} />
            <div style={{ fontSize: 52, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.025em' }}>{title}</div>
          </div>
          {actionBadge ? (
            <div style={{ padding: '12px 24px', borderRadius: 14, background: `${actCol}22`, border: `2px solid ${actCol}`, fontFamily: BRAND.fontMono, fontSize: 22, fontWeight: 900, color: actCol }}>
              {actionBadge}
            </div>
          ) : null}
        </div>

        <div style={{ flex: 1, display: 'grid', gridTemplateColumns: '640px 1fr', gap: 56, alignItems: 'center' }}>
          {/* Donut Ring */}
          <div style={{ position: 'relative', width: 580, height: 580, margin: '0 auto', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <svg width="580" height="580" viewBox="0 0 580 580" style={{ transform: 'rotate(-90deg)' }}>
              <circle cx="290" cy="290" r={radius} fill="none" stroke="rgba(255,255,255,0.08)" strokeWidth="64" />
              {rawSlices.map((sl, idx) => {
                const frac = Math.max(0.01, Number(sl.weight || 0)) / totalW;
                const segLen = Math.max(2, frac * circ * sweep - 5);
                const offset = -accum * circ * sweep;
                accum += frac;
                const col = String(sl.color || BRAND.slicePalette[idx % BRAND.slicePalette.length]);
                return (
                  <circle
                    key={idx}
                    cx="290"
                    cy="290"
                    r={radius}
                    fill="none"
                    stroke={col}
                    strokeWidth="64"
                    strokeDasharray={`${segLen} ${circ}`}
                    strokeDashoffset={offset}
                  />
                );
              })}
            </svg>
            <div style={{ position: 'absolute', textAlign: 'center' }}>
              <div style={{ fontFamily: BRAND.fontMono, fontSize: 16, fontWeight: 800, color: BRAND.goldBright, letterSpacing: '0.12em' }}>{centerLabel}</div>
              <div style={{ fontSize: 64, fontWeight: 900, color: BRAND.text, letterSpacing: '-0.03em', marginTop: 4 }}>{centerValue}</div>
            </div>
          </div>

          {/* Ranked Legend */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
            {rawSlices.map((sl, idx) => {
              const p = spring({ frame: frame - toF(0.25 + idx * 0.14, fps), fps, config: { damping: 16, stiffness: 155 } });
              const col = String(sl.color || BRAND.slicePalette[idx % BRAND.slicePalette.length]);
              const pct = Math.round((Number(sl.weight || 0) / totalW) * 100);
              return (
                <div key={idx} style={{
                  display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '20px 26px', borderRadius: 16,
                  background: BRAND.bgCard, border: '1px solid rgba(255,255,255,0.1)', borderLeft: `6px solid ${col}`,
                  opacity: p, transform: `translateX(${interpolate(p, [0, 1], [32, 0])}px)`,
                }}>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontSize: 27, fontWeight: 800, color: BRAND.text }}>{String(sl.label || '')}</div>
                    {sl.note ? <div style={{ fontSize: 18, color: BRAND.textMuted, marginTop: 3 }}>{String(sl.note)}</div> : null}
                  </div>
                  <div style={{ fontFamily: BRAND.fontMono, fontSize: 34, fontWeight: 900, color: col, fontVariantNumeric: 'tabular-nums' }}>
                    {pct}%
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

/* ── 28. EXECUTIVE / ANALYST SOUNDBITE CARD ── */
import { SpeakerFirst } from './SpeakerFirst';

export const ExecQuoteCardTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicExecQuoteCardTemplate props={props} /> : <SpeakerFirst props={props} />;
};

const ClassicExecQuoteCardTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const kicker = String(props.kicker || 'EXECUTIVE SOUNDBITE').toUpperCase();
  const speaker = String(props.speaker || 'Arkady Volozh');
  const role = String(props.role || 'CEO, Nebius Group');
  const source = String(props.source || 'Investor Fireside Chat');
  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const quote = String(props.quote || 'Demand continues to outstrip supply as we scale contracted capacity through 2027.');
  const highlightPhrase = String(props.highlightPhrase || '').trim();

  const initials = speaker.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('') || 'EX';
  const cardP = spring({ frame, fps, config: { damping: 16, stiffness: 135 } });
  const hlP = interpolate(frame, [toF(0.65, fps), toF(1.3, fps)], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });

  let before = quote;
  let mid = '';
  let after = '';
  if (highlightPhrase) {
    const idx = quote.toLowerCase().indexOf(highlightPhrase.toLowerCase());
    if (idx >= 0) {
      before = quote.slice(0, idx);
      mid = quote.slice(idx, idx + highlightPhrase.length);
      after = quote.slice(idx + highlightPhrase.length);
    }
  }

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden', fontFamily: BRAND.fontSans, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <StageBackdrop glowX={50} glowY={95} glowIntensity={0.34} />
      <div style={{
        position: 'relative', zIndex: 2, width: 1580, borderRadius: 28,
        background: BRAND.isPaper ? BRAND.panelGradient : `linear-gradient(155deg, ${withAlpha(BRAND.bgCard, 0.96)}, rgba(6, 10, 34, 0.96))`,
        border: `2px solid ${withAlpha(BRAND.gold, 0.48)}`,
        boxShadow: `0 32px 84px rgba(2,4,18,0.82), 0 0 42px ${withAlpha(BRAND.gold, 0.14)}`,
        padding: '56px 72px', display: 'flex', flexDirection: 'column', gap: 36,
        opacity: cardP, transform: `translateY(${interpolate(cardP, [0, 1], [32, 0])}px)`,
      }}>
        {/* Top Row: Speaker Avatar + Source Pill */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 20 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 22 }}>
            <div style={{
              width: 84, height: 84, borderRadius: '50%',
              background: `linear-gradient(135deg, ${BRAND.goldBright}, ${BRAND.goldMuted})`,
              color: '#050B2F', fontSize: 32, fontWeight: 900, display: 'flex', alignItems: 'center', justifyContent: 'center',
              boxShadow: `0 0 26px ${withAlpha(BRAND.gold, 0.45)}`,
            }}>
              {initials}
            </div>
            <div>
              <div style={{ fontSize: 34, fontWeight: 800, color: BRAND.text }}>{speaker}</div>
              <div style={{ fontSize: 22, fontWeight: 600, color: BRAND.goldBright, marginTop: 2 }}>{role}</div>
            </div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            {ticker ? <span style={{ padding: '8px 16px', borderRadius: 999, background: `${withAlpha(BRAND.gold, 0.16)}`, border: `1px solid ${withAlpha(BRAND.gold, 0.48)}`, fontFamily: BRAND.fontMono, fontSize: 18, fontWeight: 800, color: BRAND.goldBright }}>${ticker}</span> : null}
            <GlassPill label={source || kicker} icon="doc" />
          </div>
        </div>

        {/* Quote Body */}
        <div style={{ fontFamily: BRAND.fontSerif, fontSize: 48, lineHeight: 1.38, color: BRAND.text, fontWeight: 400, position: 'relative' }}>
          <span style={{ color: BRAND.goldBright, fontSize: 72, lineHeight: 0, verticalAlign: '-18px', marginRight: 10 }}>&ldquo;</span>
          {before}
          {mid ? (
            <span style={{
              background: `linear-gradient(90deg, rgba(227,173,91,${0.32 * hlP}) 0%, rgba(227,173,91,${0.26 * hlP}) 100%)`,
              color: '#FFFBEB',
              padding: '2px 10px',
              borderRadius: 8,
              borderBottom: `3px solid rgba(243,204,126,${hlP})`,
            }}>
              {mid}
            </span>
          ) : null}
          {after}
          <span style={{ color: BRAND.goldBright, fontSize: 72, lineHeight: 0, verticalAlign: '-18px', marginLeft: 8 }}>&rdquo;</span>
        </div>

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', paddingTop: 18, borderTop: '1px solid rgba(255,255,255,0.1)', fontFamily: BRAND.fontMono, fontSize: 15, color: BRAND.textMuted }}>
          <span>{kicker}</span>
          <span style={{ color: BRAND.gold, fontWeight: 700 }}>FUNDAMENTALS OF INVESTING</span>
        </div>
      </div>
    </div>
  );
};

/* ============================================================================
 * TIER 3 — TRANSPARENT OVERLAYS & PIP TALKING-HEAD WINDOW
 * ============================================================================ */

/* ── 29. PIP VERSUS FRAME (Talking-Head Window + Bull/Bear or Versus Scorecard) ── */
import { PairedPip } from './PairedPip';

export const PipVersusFrameTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicPipVersusFrameTemplate props={props} /> : <PairedPip props={props} />;
};

const ClassicPipVersusFrameTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const kicker = String(props.kicker || 'HEAD-TO-HEAD').toUpperCase();
  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const title = String(props.title || 'Key Comparison');
  const leftLabel = String(props.leftLabel || 'BULL').toUpperCase();
  const rightLabel = String(props.rightLabel || 'BEAR').toUpperCase();
  const footerNote = String(props.footerNote || 'Side-by-side breakdown while Tevis walks through both angles');
  const rows: any[] = Array.isArray(props.rows) && props.rows.length
    ? props.rows.slice(0, 4)
    : [
        { metric: 'Growth', leftVal: '+140% YoY', rightVal: 'CapEx Heavy', winner: 'left' },
        { metric: 'Payback', leftVal: '19 Months', rightVal: 'Debt Risk', winner: 'left' },
        { metric: 'Valuation', leftVal: '6.2x Sales', rightVal: 'Execution', winner: 'tie' },
      ];

  return (
    <PipCutoutShell maskId="pip_versus_mask" kicker={kicker} ticker={ticker} footerNote={footerNote} accentColor={BRAND.goldBright}>
      <div style={{ fontFamily: BRAND.fontSans, display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div style={{ fontSize: 38, fontWeight: 800, color: BRAND.text, letterSpacing: '-0.02em', lineHeight: 1.15 }}>
        {title}
      </div>

      {/* Column Headers */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
        <div style={{ padding: '12px 16px', borderRadius: 12, background: `${withAlpha(BRAND.bullish, 0.16)}`, border: `1.5px solid ${withAlpha(BRAND.bullish, 0.55)}`, fontFamily: BRAND.fontMono, fontSize: 18, fontWeight: 900, color: BRAND.bullish, textAlign: 'center' }}>
          {leftLabel}
        </div>
        <div style={{ padding: '12px 16px', borderRadius: 12, background: `${withAlpha(BRAND.bearish, 0.16)}`, border: `1.5px solid ${withAlpha(BRAND.bearish, 0.55)}`, fontFamily: BRAND.fontMono, fontSize: 18, fontWeight: 900, color: BRAND.bearish, textAlign: 'center' }}>
          {rightLabel}
        </div>
      </div>

      {/* Rows */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        {rows.map((r, i) => {
          const p = spring({ frame: frame - toF(0.22 + i * 0.2, fps), fps, config: { damping: 16, stiffness: 155 } });
          return (
            <div key={i} style={{
              borderRadius: 16, background: 'rgba(255,255,255,0.04)', border: `1px solid ${withAlpha(BRAND.gold, 0.22)}`,
              padding: '14px 16px', opacity: p, transform: `translateY(${interpolate(p, [0, 1], [18, 0])}px)`,
            }}>
              <div style={{ fontFamily: BRAND.fontMono, fontSize: 13, fontWeight: 800, color: BRAND.goldBright, letterSpacing: '0.09em', textTransform: 'uppercase', marginBottom: 8 }}>
                {String(r.metric || '')}
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                <div style={{ fontSize: 22, fontWeight: 800, color: r.winner === 'left' ? BRAND.bullish : BRAND.text }}>
                  {String(r.leftVal || '')}
                </div>
                <div style={{ fontSize: 22, fontWeight: 800, color: r.winner === 'right' ? BRAND.bearish : BRAND.textMuted, textAlign: 'right' }}>
                  {String(r.rightVal || '')}
                </div>
              </div>
            </div>
          );
        })}
      </div>
      </div>
    </PipCutoutShell>
  );
};

/* ── 30. RISK / CATALYST ALERT OVERLAY (Transparent Alpha Banner) ── */
export const RiskAlertOverlayTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const kicker = String(props.kicker || 'HIDDEN RISK').toUpperCase();
  const ticker = String(props.ticker || '').replace(/^\$/, '').toUpperCase();
  const headline = String(props.headline || '2027 Power Grid Bottleneck');
  const detail = String(props.detail || 'Watch delivery timelines closely before assuming full run-rate revenue.');
  const severity = String(props.severity || 'bearish').toLowerCase();
  const onRight = String(props.overlaySide || '').toLowerCase() === 'right';

  const col = severity === 'bullish' ? BRAND.bullish : severity === 'gold' ? BRAND.goldBright : BRAND.bearish;
  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 155 } });
  const pulse = (Math.sin(frame / 8) + 1) / 2;

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, background: 'transparent', overflow: 'hidden', fontFamily: BRAND.fontSans }}>
      <div style={{
        position: 'absolute', ...(onRight ? { right: 72 } : { left: 72 }), bottom: 78, width: 760, borderRadius: 20,
        background: BRAND.isPaper ? BRAND.panelGradient : `linear-gradient(105deg, ${withAlpha(BRAND.bgCard, 0.95)}, rgba(18, 16, 48, 0.92))`,
        border: `2px solid ${col}99`,
        borderLeft: `8px solid ${col}`,
        boxShadow: `0 24px 62px rgba(2,4,18,0.82), 0 0 34px ${col}2a`,
        padding: '24px 30px',
        transform: `translateX(${interpolate(enter, [0, 1], [onRight ? 80 : -80, 0])}px)`,
        opacity: interpolate(enter, [0, 0.35, 1], [0, 0.96, 1]),
      }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div style={{ width: 12, height: 12, borderRadius: '50%', background: col, boxShadow: `0 0 ${8 + pulse * 10}px ${col}` }} />
            <span style={{ fontFamily: BRAND.fontMono, fontSize: 16, fontWeight: 900, color: col, letterSpacing: '0.12em' }}>
              {kicker}
            </span>
          </div>
          {ticker ? <span style={{ padding: '3px 10px', borderRadius: 999, background: 'rgba(255,255,255,0.09)', fontFamily: BRAND.fontMono, fontSize: 14, fontWeight: 800, color: BRAND.text }}>${ticker}</span> : null}
        </div>
        <div style={{ fontSize: 32, fontWeight: 800, color: BRAND.text, lineHeight: 1.18, marginBottom: 8 }}>
          {headline}
        </div>
        {detail ? (
          <div style={{ fontSize: 20, fontWeight: 500, color: BRAND.textMuted, lineHeight: 1.35 }}>
            {detail}
          </div>
        ) : null}
      </div>
    </div>
  );
};

/* ── 31. TICKER BUG OVERLAY (Broadcast Corner Glass Pill) ── */
import { PeriodBug } from './PeriodBug';

export const TickerBugOverlayTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicTickerBugOverlayTemplate props={props} /> : <PeriodBug props={props} />;
};

const ClassicTickerBugOverlayTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const ticker = String(props.ticker || 'NBIS').replace(/^\$/, '').toUpperCase();
  const price = String(props.price || '');
  const change = String(props.change || '');
  const sublabel = String(props.sublabel || 'WATCHLIST SPOTLIGHT').toUpperCase();
  const sentiment = String(props.sentiment || (change.startsWith('-') ? 'bearish' : 'bullish')).toLowerCase();
  const onRight = String(props.overlaySide || '').toLowerCase() === 'right';

  const col = sentiment === 'bearish' ? BRAND.bearish : sentiment === 'gold' ? BRAND.goldBright : BRAND.bullish;
  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 165 } });

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, background: 'transparent', overflow: 'hidden', fontFamily: BRAND.fontSans }}>
      <div style={{
        position: 'absolute', ...(onRight ? { right: 64 } : { left: 64 }), top: 60, borderRadius: 18,
        background: `linear-gradient(120deg, ${withAlpha(BRAND.bgCard, 0.94)}, ${withAlpha(BRAND.bgCard, 0.90)})`,
        border: `1.8px solid ${withAlpha(BRAND.gold, 0.58)}`,
        boxShadow: '0 18px 46px rgba(2,4,18,0.75)',
        padding: '16px 26px',
        display: 'flex', alignItems: 'center', gap: 18,
        transform: `translateY(${interpolate(enter, [0, 1], [-44, 0])}px)`,
        opacity: interpolate(enter, [0, 0.35, 1], [0, 0.95, 1]),
      }}>
        <div style={{ padding: '8px 16px', borderRadius: 11, background: BRAND.goldBright, color: BRAND.inkOnBrightAccent, fontFamily: BRAND.fontMono, fontSize: 24, fontWeight: 900 }}>
          ${ticker}
        </div>
        <div>
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 12 }}>
            {price ? <span style={{ fontFamily: BRAND.fontMono, fontSize: 30, fontWeight: 900, color: BRAND.text, fontVariantNumeric: 'tabular-nums' }}>{price}</span> : null}
            {change ? <span style={{ fontFamily: BRAND.fontMono, fontSize: 22, fontWeight: 800, color: col }}>{change}</span> : null}
          </div>
          <div style={{ fontFamily: BRAND.fontMono, fontSize: 13, fontWeight: 700, color: BRAND.goldBright, letterSpacing: '0.1em', marginTop: 2 }}>
            {sublabel}
          </div>
        </div>
      </div>
    </div>
  );
};

/* ── 32. TEXT BEHIND HEAD HOOK (1920x1080 Giant Masthead Layer Sandwiched Behind Speaker via RVM) ── */
export const TextBehindHeadHookTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const rawText = String(props.text || props.headline || 'WATCH THIS').trim().toUpperCase();
  const subtext = String(props.subtext || props.kicker || '').trim().toUpperCase();
  const accentKey = String(props.accent || 'white').toLowerCase();

  const palette: Record<string, { grad: string; glow: string; tagBg: string; tagText: string }> = {
    gold: {
      grad: 'linear-gradient(180deg, #FFF3C4 0%, #F5C451 54%, #B87D1E 100%)',
      glow: 'rgba(243, 196, 81, 0.45)',
      tagBg: 'rgba(243, 196, 81, 0.20)',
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

  const fontSize = Math.max(156, Math.min(310, Math.round(2500 / Math.max(5.5, rawText.length))));
  const pop = spring({ frame, fps, config: { damping: 14, stiffness: 185, mass: 0.78 } });
  const exitOp = 1;
  const driftScale = interpolate(frame, [0, Math.max(1, durationInFrames)], [0.98, 1.03], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <div
      style={{
        position: 'relative',
        width: 1920,
        height: 1080,
        background: 'transparent',
        overflow: 'hidden',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'flex-start',
        paddingTop: 64,
        opacity: exitOp,
      }}
    >
      {subtext ? (
        <div
          style={{
            marginBottom: 14,
            padding: '8px 24px',
            borderRadius: 999,
            background: pal.tagBg,
            border: `2px solid ${withAlpha(pal.tagText, 0.55)}`,
            fontFamily: BRAND.fontMono,
            fontSize: 24,
            fontWeight: 900,
            letterSpacing: '0.16em',
            color: pal.tagText,
            transform: `translateY(${interpolate(pop, [0, 1], [-22, 0])}px)`,
          }}
        >
          {subtext}
        </div>
      ) : null}
      <div
        style={{
          fontFamily: BRAND.fontDisplay,
          fontSize,
          fontWeight: 900,
          lineHeight: 0.88,
          letterSpacing: '-0.025em',
          textAlign: 'center',
          backgroundImage: pal.grad,
          WebkitBackgroundClip: 'text',
          WebkitTextFillColor: 'transparent',
          color: '#FFFFFF',
          whiteSpace: 'nowrap',
          transform: `translateY(${interpolate(pop, [0, 1], [54, 0])}px) scale(${interpolate(pop, [0, 1], [0.85, 1]) * driftScale})`,
          filter: `drop-shadow(0 18px 40px rgba(0,0,0,0.78)) drop-shadow(0 0 38px ${pal.glow})`,
        }}
      >
        {rawText}
      </div>
    </div>
  );
};
