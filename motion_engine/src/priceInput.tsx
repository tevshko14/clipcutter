import React from 'react';
import { AbsoluteFill } from 'remotion';
import { useMotionTheme } from './theme';

const thresholds = new Map([
  ['stock_price_trace', 4],
  ['stock_drawdown_chart', 4],
  ['catalyst_chart', 4],
  ['pip_chart_frame', 4],
  ['short_stock_trace', 4],
  ['short_drawdown_chart', 4],
]);

// The renderer must never substitute an example curve for a failed or missing quote series.
export function priceInputMissing(template: string, props: Record<string, unknown>): boolean {
  const minimum = thresholds.get(template);
  if (!minimum) return false;
  const points = props?.pricePoints;
  if (!String(props?.ticker ?? '').trim() || !Array.isArray(points) || points.length < minimum) return true;
  for (const point of points) {
    if (typeof point !== 'string' && typeof point !== 'number') return true;
    if (!Number.isFinite(Number(point)) || Number(point) <= 0) return true;
  }
  return false;
}

export const MissingPrice: React.FC = () => {
  const b = useMotionTheme();
  return (
    <AbsoluteFill
      style={{
        backgroundColor: b.bgDeep,
        alignItems: 'center',
        justifyContent: 'center',
        fontFamily: b.fontSans,
        padding: 48,
      }}
    >
      <div
        style={{
          padding: '28px 44px',
          borderRadius: 16,
          backgroundColor: b.bgCard,
          border: `2px solid ${b.goldMid}`,
          color: b.text,
          textAlign: 'center',
        }}
      >
        <div
          style={{
            fontFamily: b.fontMono,
            fontSize: 22,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color: b.goldBright,
            marginBottom: 10,
          }}
        >
          MARKET DATA GUARD
        </div>
        <div style={{ fontSize: 40, fontWeight: 700 }}>Price data unavailable</div>
      </div>
    </AbsoluteFill>
  );
};
