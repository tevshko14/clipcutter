import React from 'react';
import { useCurrentFrame, useVideoConfig } from 'remotion';
import { useMotionTheme } from './theme';

// The clean look: one point per graphic, large type, and Tevis stays full-size on camera.
// Gold marks the point, blue is context, red is only for a loss.
export type Data = Record<string, any>;
export type Side = 'left' | 'right';

const canvas = typeof document === 'undefined' ? null : document.createElement('canvas').getContext('2d');

/** Seconds added after the graphic's own length so a moving design keeps moving when the clip is stretched in Resolve. */
export const TailContext = React.createContext(0);

export function useClean() {
  const tail = React.useContext(TailContext);
  const b = useMotionTheme();
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const s = frame / fps;
  const mix = (a: string, pct: number, c = 'transparent') => `color-mix(in srgb, ${a} ${pct}%, ${c})`;
  return {
    s,
    d: durationInFrames / fps - tail,
    go: (at: number, len = 0.6) => 1 - (1 - Math.min(1, Math.max(0, (s - at) / len))) ** 3,
    font: b.fontSans,
    bg: b.bgNavy,
    ink: b.text,
    dim: b.textMuted,
    soft: mix(b.text, 82, b.textMuted),
    line: mix(b.textMuted, 22, b.bgNavy),
    zero: mix(b.textMuted, 55, b.bgNavy),
    past: b.isPaper ? mix(b.textMuted, 60, b.bgNavy) : '#5668B8',
    gold: b.isPaper ? b.goldMid : b.goldBright,
    red: b.bearish,
    shade: (pct: number) => mix(b.bgDeep, pct),
    mix,
    /** Largest size up to `max` at which `text` fits `width` on one line. */
    fit: (text: string, max: number, width: number, weight = 800, tracking = -0.045) => {
      let w = text.length * 60;
      if (canvas) {
        canvas.font = `${weight} 100px ${b.fontSans}`;
        // Digits are drawn at equal widths, so measure each as a 0.
        w = canvas.measureText(text.replace(/\d/g, '0')).width + tracking * 100 * text.length + 12 * (text.split(' ').length - 1);
      }
      return Math.min(max, Math.floor((width / Math.max(1, w)) * 100));
    },
  };
}
export type Clean = ReturnType<typeof useClean>;

export const NUM: React.CSSProperties = { fontVariantNumeric: 'tabular-nums', letterSpacing: '-0.045em', wordSpacing: '0.12em', fontWeight: 800, lineHeight: 0.98, whiteSpace: 'nowrap' };
export const str = (v: unknown) => String(v ?? '').trim();
export const loss = (v: string) => /^\s*[-−–]\s*[$€£¥]?\d/.test(v);
export const minus = (v: string) => v.replace(/^(\s*)[-–](?=\s*[$€£¥]?\d)/, '$1−');
export const clamp = (lines: number): React.CSSProperties => ({ display: '-webkit-box', WebkitBoxOrient: 'vertical', WebkitLineClamp: lines, overflow: 'hidden' });

export const In: React.FC<{ p: number; y?: number; style?: React.CSSProperties; children?: React.ReactNode }> = ({ p, y = 26, style, children }) => (
  <div style={{ opacity: p, transform: `translateY(${(1 - p) * y}px)`, ...style }}>{children}</div>
);

export const Full: React.FC<{ c: Clean; title: React.ReactNode; size: number; sub?: string; children: React.ReactNode }> = ({ c, title, size, sub, children }) => (
  <div style={{ position: 'absolute', inset: 0, background: c.bg, color: c.ink, fontFamily: c.font }}>
    <In p={c.go(0)} style={{ position: 'absolute', left: 120, top: 96, width: 1680 }}>
      <div style={{ fontSize: size, fontWeight: 750, letterSpacing: '-0.035em', wordSpacing: '0.05em', lineHeight: 1.04 }}>{title}</div>
      {sub ? <div style={{ fontSize: 38, color: c.dim, marginTop: 18, letterSpacing: '-0.01em', ...clamp(1) }}>{sub}</div> : null}
    </In>
    {children}
  </div>
);
export const titleSize = (c: Clean, t: string) => Math.max(58, c.fit(t, 84, 1680, 750, -0.035));

/** Text beside Tevis. The shading stops above the name tag burned into the lower left of his recordings. */
export const Beside: React.FC<{ c: Clean; side: Side; top?: number; children: React.ReactNode }> = ({ c, side, top = 140, children }) => {
  const mask = side === 'left' ? 'linear-gradient(#000 70%, transparent 83%)' : undefined;
  return (
    <div style={{ position: 'absolute', inset: 0, color: c.ink, fontFamily: c.font }}>
      <div style={{ position: 'absolute', inset: 0, opacity: c.go(0, 0.4), WebkitMaskImage: mask, maskImage: mask,
        background: `linear-gradient(${side === 'left' ? 90 : 270}deg, ${c.shade(93)} 0%, ${c.shade(82)} 24%, transparent 46%)` }} />
      <div style={{ position: 'absolute', left: side === 'left' ? 110 : 1225, top, width: 620 }}>{children}</div>
    </div>
  );
};
export const sideOf = (p: Data, fallback: Side): Side => (p.overlaySide === 'left' || p.overlaySide === 'right' ? p.overlaySide : fallback);

export const bulletsOf = (v: unknown, n: number) => (Array.isArray(v) ? v.map(str).filter(Boolean).slice(0, n) : []);
export const Notes: React.FC<{ c: Clean; rows: string[]; at: number; size?: number }> = ({ c, rows, at, size = 38 }) => (
  <>{rows.map((r, i) => <In key={i} p={c.go(at + i * 0.7)} style={{ fontSize: size, color: c.dim, lineHeight: 1.25, marginTop: 14, ...clamp(2) }}>{r}</In>)}</>
);
