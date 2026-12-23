import React from 'react';
import { Img, useCurrentFrame, useVideoConfig } from 'remotion';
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
    paper: b.isPaper,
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

/** Set for full-screen slides: the background to draw, and his tag when a corner of this slide is free (cc_slide_frame.py). */
export type BackdropInput = { kind?: string; tag?: { at: 'br' | 'tr'; face: string; handle: string } | null };
/** What the app's live previews pass. */
export const PLAIN_BACKDROP: BackdropInput = { kind: 'paper' };
export const BackdropContext = React.createContext<BackdropInput | null>(null);
const LIGHT = '#2F5BFF', cover: React.CSSProperties = { position: 'absolute', inset: 0 };

/** Chart paper that drifts, with dark edges and a soft light passing over it. */
const Backdrop: React.FC<{ c: Clean }> = ({ c }) => {
  const id = React.useId().replace(/\W/g, ''), t = c.s, x = -200 + ((t * 150 + 500) % 2600);
  return (
    <div style={{ ...cover, overflow: 'hidden', background: `radial-gradient(1250px 820px at 50% 46%, ${c.mix(LIGHT, 8, c.bg)} 0%, ${c.bg} 38%, ${c.mix('#000', 80, c.bg)} 100%)` }}>
      <div style={{ ...cover, background: `radial-gradient(1000px 680px at ${960 + 420 * Math.sin(t * 0.17 + 0.6)}px ${530 + 150 * Math.cos(t * 0.13)}px, ${c.mix(LIGHT, 11)}, transparent 72%)` }} />
      <svg width={1920} height={1080} style={cover}>
        <defs>
          <pattern id={`grid${id}`} width={96} height={96} patternUnits="userSpaceOnUse" x={-((t * 6) % 96)} y={0}><path d="M96 0H0V96" fill="none" stroke={LIGHT} strokeWidth={2} /></pattern>
          <radialGradient id={`edge${id}`} cx="50%" cy="42%" r="75%"><stop offset="0" stopColor="#fff" stopOpacity={0.35} /><stop offset="1" stopColor="#fff" /></radialGradient>
          <radialGradient id={`spot${id}`}><stop offset="0" stopColor="#fff" /><stop offset="1" stopColor="#fff" stopOpacity={0} /></radialGradient>
          <mask id={`mask${id}`}><rect width={1920} height={1080} fill={`url(#edge${id})`} opacity={0.42} /><circle cx={x} cy={240 + 620 * (x / 2400)} r={620} fill={`url(#spot${id})`} /></mask>
        </defs>
        <rect width={1920} height={1080} fill={`url(#grid${id})`} mask={`url(#mask${id})`} opacity={0.34} />
      </svg>
    </div>
  );
};

/** His picture, his handle on X, and a Subscribe button that gets pressed once. */
const Tag: React.FC<{ c: Clean; tag: NonNullable<BackdropInput['tag']> }> = ({ c, tag }) => {
  const up = tag.at === 'tr', p = c.go(0.9, 0.7), k = c.s - c.d * 0.55, press = k > 0 && k < 0.35 ? Math.sin((Math.PI * k) / 0.35) : 0, glow = k > 0 ? Math.exp(-k * 2.2) : 0;
  const row: React.CSSProperties = { display: 'flex', alignItems: 'center', whiteSpace: 'nowrap' };
  return (
    <div style={{ ...row, position: 'absolute', right: 120, [up ? 'top' : 'bottom']: up ? 74 : 56, gap: 20, height: 84, padding: '0 16px 0 8px', borderRadius: 42, opacity: p, transform: `translateY(${(1 - p) * (up ? -24 : 24)}px)`,
      background: c.mix('#0D1A55', 72), boxShadow: `inset 0 0 0 1.5px ${c.mix(c.gold, 42)}`, color: c.ink }}>
      <div style={{ position: 'relative', width: 68, height: 68, borderRadius: '50%', overflow: 'hidden', flex: 'none', boxShadow: `0 0 0 3px ${c.gold}` }}>
        <Img src={tag.face} style={{ position: 'absolute', width: 77.5, height: 77.5, left: -4.75, top: -4.75 }} />
      </div>
      <div style={{ ...row, gap: 11, fontSize: 29, fontWeight: 650, letterSpacing: '-0.015em' }}>
        <svg width={24} height={24} viewBox="0 0 24 24" fill={c.ink}><path d="M18.901 1.153h3.68l-8.04 9.19L24 22.846h-7.406l-5.8-7.584-6.638 7.584H.474l8.6-9.83L0 1.154h7.594l5.243 6.932ZM17.61 20.644h2.039L6.486 3.24H4.298Z" /></svg>
        {tag.handle}
      </div>
      <div style={{ ...row, height: 52, padding: '0 22px', borderRadius: 26, background: '#FF0033', color: '#fff', fontSize: 27, fontWeight: 700, letterSpacing: '-0.01em', transform: `scale(${1 - 0.07 * press})`, boxShadow: `0 0 ${34 * glow}px rgba(255,0,51,${0.8 * glow})` }}>Subscribe</div>
    </div>
  );
};

/** The page every full-screen slide sits on. */
export const Slide: React.FC<{ c: Clean; style?: React.CSSProperties; children: React.ReactNode }> = ({ c, style, children }) => {
  const back = React.useContext(BackdropContext), on = back?.kind === 'paper' && !c.paper;
  return (
    <div style={{ position: 'absolute', inset: 0, background: c.bg, color: c.ink, fontFamily: c.font, ...style }}>
      {on ? <Backdrop c={c} /> : null}
      {children}
      {on && back?.tag ? <Tag c={c} tag={back.tag} /> : null}
    </div>
  );
};

export const Full: React.FC<{ c: Clean; title: React.ReactNode; size: number; sub?: React.ReactNode; children: React.ReactNode }> = ({ c, title, size, sub, children }) => (
  <Slide c={c}>
    <In p={c.go(0)} style={{ position: 'absolute', left: 120, top: 96, width: 1680 }}>
      <div style={{ fontSize: size, fontWeight: 750, letterSpacing: '-0.035em', wordSpacing: '0.05em', lineHeight: 1.04 }}>{title}</div>
      {sub ? <div style={{ fontSize: 38, color: c.dim, marginTop: 18, letterSpacing: '-0.01em', ...clamp(1) }}>{sub}</div> : null}
    </In>
    {children}
  </Slide>
);
export const titleSize = (c: Clean, t: string, taken = 0) => Math.max(58, c.fit(t, 84, 1680 - taken, 750, -0.035));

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

/** The confirmed logo of the company a label names. cc_logos.py decides which label is which company. */
const logoKey = (t: unknown) => str(t).toLowerCase().replace(/[^a-z0-9]/g, '');
export const logoOf = (p: Data, label: unknown): string => String(p.logos?.files?.[p.logos?.marks?.[logoKey(label)]] ?? '');
/** Width a logo takes from the line it stands in, so the text beside it still fits. */
export const logoRoom = (p: Data, label: unknown, size: number, gap = 0.28) => (logoOf(p, label) ? Math.ceil(size * (1 + gap)) : 0);
/** A small rounded tile before a name. It never makes the line taller, so nothing below it moves. */
export const Logo: React.FC<{ p: Data; of: unknown; size: number; gap?: number }> = ({ p, of, size, gap = 0.28 }) => {
  const src = logoOf(p, of);
  return src ? (
    <span style={{ display: 'inline-block', width: size, height: size, flexShrink: 0, margin: `${-size * 0.22}px ${size * gap}px ${-size * 0.22}px 0`, verticalAlign: 'middle', position: 'relative', top: '-0.05em', borderRadius: size * 0.22, overflow: 'hidden' }}>
      <Img src={src} style={{ width: '100%', height: '100%', objectFit: 'contain', display: 'block' }} />
    </span>
  ) : null;
};
