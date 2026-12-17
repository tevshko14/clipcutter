import React from 'react';
import { interpolate, useCurrentFrame, useVideoConfig } from 'remotion';
import { useMotionTheme } from './theme';

export type SvgData = Record<string, any>;
export type SvgAlign = 'start' | 'middle' | 'end';

export function formatMoney(value: number, currency?: unknown): string {
  const cur = String(currency ?? '').trim().toUpperCase();
  const num = value.toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: value < 1 ? 6 : 2,
  });
  if (!cur) return num;
  if (cur === 'USD' || cur === '$') return `$${num}`;
  return `${cur} ${num}`;
}

export function computeExitOpacity(frame: number, durationInFrames: number, fadeFrames = 10): number {
  const start = Math.max(8, durationInFrames - fadeFrames);
  return interpolate(frame, [start, durationInFrames], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
}

export function useSvgKit() {
  const b = useMotionTheme();
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const t = frame / Math.max(1, durationInFrames - 1);
  const exitOp = computeExitOpacity(frame, durationInFrames, 10);
  const id = React.useId().replace(/\W/g, '');
  const ink = b.text;
  const dim = b.textMuted;
  const gold = b.isPaper ? b.goldMid : b.goldBright;
  const up = b.isPaper ? '#006a56' : b.bullish;
  const down = b.isPaper ? '#aa263b' : '#ff8292';

  const accent = (tone: unknown) =>
    /^(bull|bullish|positive|green)$/.test(String(tone))
      ? up
      : /^(bear|bearish|negative|red)$/.test(String(tone))
        ? down
        : gold;

  const ease = (start: number, end: number, time = t) => {
    const x = Math.min(1, Math.max(0, (time - start) / Math.max(0.00001, end - start)));
    return x * x * (3 - 2 * x);
  };

  const rise = (start: number, length = 0.115, dy = 32) => {
    const progress = ease(start, start + length);
    return { opacity: progress, transform: 'translate(0 ' + dy * (1 - progress) + ')' };
  };

  const canvas = React.useMemo(
    () => (typeof document === 'undefined' ? null : document.createElement('canvas').getContext('2d')),
    []
  );

  function measure(str: string, size: number, weight = 650, font = b.fontSans): number {
    if (!canvas) return size * str.length * 0.62;
    canvas.font = weight + ' ' + size + 'px ' + font;
    return canvas.measureText(str).width;
  }

  function txt(
    value: unknown,
    x: number,
    y: number,
    size: number,
    space: number,
    color = ink,
    weight = 650,
    anchor: SvgAlign = 'start',
    font = b.fontSans
  ) {
    const s = String(value ?? '');
    const fitted = Math.min(size, (size * space) / Math.max(1, measure(s, size, weight, font) + 3));
    return (
      <text
        x={x}
        y={y}
        fontSize={fitted}
        fontWeight={weight}
        fill={color}
        fontFamily={font}
        textAnchor={anchor}
        style={{ fontVariantNumeric: 'tabular-nums' }}
      >
        {s}
      </text>
    );
  }

  const tag = (v: unknown, x: number, y: number, space: number, color = gold, size = 30, align: SvgAlign = 'start') =>
    txt(String(v ?? '').toUpperCase(), x, y, size, space, color, 650, align, b.fontMono);

  function wrap(value: unknown, size: number, space: number, count: number, weight = 650, font = b.fontSans) {
    const s = String(value ?? '').trim().replace(/\s+/g, ' ');
    let rows: string[] = [];
    for (; size > 5; size -= 1) {
      rows = [''];
      for (const word of s.split(' ')) {
        const n = rows.length - 1;
        const next = (rows[n] + ' ' + word).trim();
        if (rows[n] && measure(next, size, weight, font) > space - 4) rows.push(word);
        else rows[n] = next;
      }
      if (rows.length <= count && rows.every((row) => measure(row, size, weight, font) <= space)) break;
    }
    return { rows, size };
  }

  function block(
    value: unknown,
    x: number,
    cy: number,
    size: number,
    w: number,
    count: number,
    color = ink,
    weight = 650,
    align: SvgAlign = 'start',
    font = b.fontSans
  ) {
    const layout = wrap(value, size, w, count, weight, font);
    return layout.rows.map((s, i) => (
      <g key={i}>
        {txt(s, x, cy + layout.size * (0.34 + (i - (layout.rows.length - 1) / 2) * 1.15), layout.size, w, color, weight, align, font)}
      </g>
    ));
  }

  const rule = (x: number, y: number, w: number, c = dim, opacity = 0.35, stroke = 2) => (
    <path d={'M' + x + ' ' + y + 'h' + w} stroke={c} strokeWidth={stroke} opacity={opacity} />
  );

  const panel = (x: number, y: number, w: number, h: number, c = dim, alpha = 0.3, r = 20) => (
    <rect x={x} y={y} width={w} height={h} rx={r} fill={b.bgCard} stroke={c} strokeWidth={2.3} strokeOpacity={alpha} />
  );

  const backdrop = (
    <g>
      <defs>
        <radialGradient id={id + 'sky'} cx=".18" cy=".04" r="1.05">
          <stop stopColor={b.bgCardElevated} />
          <stop offset="1" stopColor={b.bgDeep} />
        </radialGradient>
      </defs>
      <rect width={width} height={height} fill={b.bgNavy} />
      <rect width={width} height={height} fill={'url(#' + id + 'sky)'} />
      <path d={'M0 0H' + width} stroke={gold} strokeWidth={18} opacity=".92" />
    </g>
  );

  return {
    b,
    frame,
    fps,
    durationInFrames,
    width,
    height,
    t,
    exitOp,
    id,
    ink,
    dim,
    gold,
    up,
    down,
    accent,
    ease,
    rise,
    measure,
    txt,
    tag,
    wrap,
    block,
    rule,
    panel,
    backdrop,
  };
}
