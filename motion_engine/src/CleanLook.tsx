import React from 'react';
import {
  Amount, calmCase, changeLabel, comparableValues, isBeforeAfter, leadingAmount, oneIn, readAmount, sameUnit, signedBars, splitPoint,
} from './chartScale';
import { Logo, logoRoom, Beside, bulletsOf, clamp, Data, Full, In, loss, minus, Notes, NUM, sideOf, str, titleSize, useClean } from './cleanKit';

export const CleanStat: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const n = Number(p.statNumber);
  const prefix = String(p.prefix ?? ''), suffix = String(p.suffix ?? '');
  const places = (String(p.statNumber ?? '').split('.')[1] || '').length;
  const year = !prefix && !suffix && n >= 1900 && n <= 2100;
  const counts = Number.isFinite(n) && !year && !/[a-z]/i.test(prefix);
  const show = (v: number) => minus(`${prefix}${year ? v : v.toLocaleString('en-US', { minimumFractionDigits: places, maximumFractionDigits: places })}${suffix}`);
  const whole = Number.isFinite(n) ? show(n) : `${prefix}${str(p.statNumber)}${suffix}`;
  const size = c.fit(whole, 330, 620);
  const caption = str(p.statUnit), context = str(p.docHeader) ? '' : str(p.pill);
  const dots = suffix.trim() === '%' && !/[<>~+]/.test(prefix) && /^(of|share of)\b|\bof (all|total)\b/i.test(caption) ? oneIn(n) : null;
  const wide = dots && dots > 20 ? 10 : dots ? Math.min(10, dots) : 0;
  return (
    <Beside c={c} side={sideOf(p, 'left')} top={context ? 110 : 150}>
      {context ? <In p={c.go(0.05)} style={{ fontSize: 38, color: c.dim, fontWeight: 600, marginBottom: 26, ...clamp(1) }}>{calmCase(context, p)}</In> : null}
      <In p={c.go(0.1, 0.4)}>
        <div style={{ ...NUM, fontSize: size, color: loss(whole) || p.sentiment === 'bearish' ? c.red : c.gold, marginLeft: -size * 0.04 }}>
          {counts ? show(Number((n * c.go(0.15, 0.9)).toFixed(places))) : whole}
        </div>
      </In>
      <In p={c.go(0.7)} style={{ fontSize: caption.length > 44 ? 48 : 58, fontWeight: 700, letterSpacing: '-0.03em', lineHeight: 1.12, marginTop: 24, ...clamp(4) }}>{caption}</In>
      {dots ? (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: `repeat(${wide}, 36px)`, gap: 18, marginTop: 50 }}>
            {Array.from({ length: dots }, (_, i) => {
              const at = c.go(1.6 + (i * 1.4) / dots, 0.35), one = i === 0 ? c.go(3.2, 0.5) : 0;
              return <div key={i} style={{ width: 36, height: 36, borderRadius: 18, opacity: at, background: i ? c.past : c.gold, transform: `scale(${(0.4 + 0.6 * at) * (1 + 0.28 * one)})` }} />;
            })}
          </div>
          <In p={c.go(3.2)} style={{ fontSize: 40, color: c.soft, marginTop: 28 }}>That is 1 in every {dots}</In>
        </>
      ) : null}
    </Beside>
  );
};

export const CleanCompare: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const sides = [
    { name: str(p.leftTitle), shown: minus(str(p.leftValue)), notes: bulletsOf(p.leftBullets, 3) },
    { name: str(p.rightTitle), shown: minus(str(p.rightValue)), notes: bulletsOf(p.rightBullets, 3) },
  ];
  const [a, b] = sides.map((x) => readAmount(x.shown));
  const title = str(p.title) || calmCase(p.pill, p) || `${sides[0].name} and ${sides[1].name}`;
  const sub = str(p.title) ? calmCase(p.pill, p) : '';
  const scaled = sameUnit(a, b) && (a as Amount).value > 0 && (b as Amount).value > 0;
  const gone = scaled && isBeforeAfter(sides[0].name, sides[1].name) ? changeLabel(a as Amount, b as Amount) : '';
  const left = scaled ? (b as Amount).value / (a as Amount).value : 1;
  const frame = { c, title, size: titleSize(c, title), sub };

  // One bar that loses a piece: the same thing before and after a clear fall.
  if (gone && left <= 0.78 && left >= 0.25) {
    const W = 1680, keep = W * left, full = c.go(0.5, 0.9), cut = c.go(2.3, 0.8), piece = W - keep - 10;
    const A = a as Amount, B = b as Amount;
    const counted = (A.shown + (B.shown - A.shown) * cut).toLocaleString('en-US', { minimumFractionDigits: B.decimals, maximumFractionDigits: B.decimals });
    const now = cut <= 0 ? sides[0].shown : cut >= 1 ? sides[1].shown : `${B.currency}${counted}${B.scale}${B.unit === '%' ? '%' : B.unit ? ` ${B.unit}` : ''}`;
    const noted = sides[1].notes.filter((n) => n.replace(/[-–−\s]/g, '').indexOf(gone.replace(/[−\s]/g, '')) < 0);
    return (
      <Full {...frame}>
        <div style={{ position: 'absolute', left: 120, top: 390, width: W, height: 210 }}>
          <div style={{ position: 'absolute', left: 0, top: 0, bottom: 0, width: Math.min(keep, W * full), background: c.gold, borderRadius: 10 }} />
          <div style={{ position: 'absolute', left: keep + 10 * cut, top: 0, bottom: 0, width: Math.max(0, W * full - keep - 10 * cut), background: c.gold, borderRadius: 10, opacity: 1 - cut }} />
          <div style={{ position: 'absolute', left: keep + 10, top: 0, bottom: 0, width: piece, borderRadius: 10, background: c.mix(c.red, 20), boxShadow: `inset 0 0 0 4px ${c.red}`, opacity: cut }} />
          <div style={{ ...NUM, position: 'absolute', left: 40, top: 60, fontSize: c.fit(sides[1].shown, 92, keep - 70), color: c.bg, opacity: full }}>{now}</div>
          <div style={{ ...NUM, position: 'absolute', left: keep + 46, top: 60, fontSize: c.fit(gone, 92, piece - 60), opacity: cut }}>{gone}</div>
        </div>
        <div style={{ position: 'absolute', left: 120, top: 630, width: keep - 40 }}>
          <div style={{ position: 'relative', height: 54, fontSize: 42, fontWeight: 600, whiteSpace: 'nowrap' }}>
            <span style={{ position: 'absolute', opacity: full * (1 - Math.min(1, cut * 2)) }}>{sides[0].name}</span>
            <span style={{ position: 'absolute', opacity: Math.max(0, cut * 2 - 1) }}>{sides[1].name}</span>
          </div>
          <Notes c={c} rows={noted.slice(0, 2)} at={3.4} />
        </div>
      </Full>
    );
  }

  // Two bars to one scale: amounts in the same unit.
  if (scaled) {
    const top = Math.max((a as Amount).value, (b as Amount).value);
    return (
      <Full {...frame}>
        {sides.map((x, i) => {
          const at = 0.6 + i * 1.7, size = c.fit(x.shown, 104, 420), w = Math.max(14, (1230 * [a, b][i]!.value) / top) * c.go(at + 0.2, 1);
          return (
            <div key={i} style={{ position: 'absolute', left: 120, top: 330 + i * 345, width: 1680 }}>
              <In p={c.go(at)} style={{ fontSize: 44, fontWeight: 600 }}><Logo p={p} of={x.name} size={54} />{x.name}</In>
              <div style={{ position: 'relative', height: 116, marginTop: 16 }}>
                <div style={{ width: w, height: 116, borderRadius: 10, background: i ? c.gold : c.past }} />
                <div style={{ ...NUM, position: 'absolute', left: w + 28, top: (116 - size) / 2, fontSize: size, opacity: c.go(at + 0.5) }}>{x.shown}</div>
              </div>
              <Notes c={c} rows={x.notes.length ? [x.notes.slice(0, 2).join('  ·  ')] : []} at={at + 0.9} size={36} />
            </div>
          );
        })}
      </Full>
    );
  }

  // Words, ranges or different units: two plain columns.
  const size = Math.min(...sides.map((x) => c.fit(x.shown, 150, 780)));
  return (
    <Full {...frame}>
      <div style={{ position: 'absolute', left: 959, top: 340, width: 2, height: 580 * c.go(0.4, 1), background: c.zero }} />
      {sides.map((x, i) => {
        const at = 0.5 + i * 1.6;
        return (
          <div key={i} style={{ position: 'absolute', left: 120 + i * 900, top: 340, width: 780 }}>
            <In p={c.go(at)} style={{ fontSize: 44, fontWeight: 600, color: c.dim, display: 'flex', alignItems: 'center' }}><Logo p={p} of={x.name} size={80} /><span style={clamp(1)}>{x.name}</span></In>
            <In p={c.go(at + 0.2)}><div style={{ ...NUM, fontSize: Math.max(72, size), lineHeight: 1.1, marginTop: 22, color: i ? c.gold : c.ink, whiteSpace: size < 72 ? 'normal' : 'nowrap' }}>{calmCase(x.shown, p)}</div></In>
            <div style={{ marginTop: 34 }}><Notes c={c} rows={x.notes} at={at + 0.7} size={40} /></div>
          </div>
        );
      })}
    </Full>
  );
};

export const CleanBars: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const bars = (Array.isArray(p.bars) ? p.bars : []).filter((b: any) => b && typeof b === 'object').slice(0, 6)
    .map((b: any) => ({ label: str(b.label), value: Number(b.value) || 0, shown: minus(str(b.display) || String(b.value ?? '')), key: Boolean(b.highlight) }));
  const values = p.list ? null : comparableValues(bars.map((b: any) => ({ value: b.value, display: b.shown })));
  const title = str(p.title) || calmCase(p.pill, p), badge = str(p.badgeText);
  const sub = [str(p.subtitle), /\d/.test(badge) && badge.length < 24 ? badge : ''].filter(Boolean).join('  ·  ');
  const n = Math.max(1, bars.length), gap = n > 4 ? 36 : 60, w = Math.min(500, (1680 - gap * (n - 1)) / n), x0 = 120 + (1680 - w * n - gap * (n - 1)) / 2;
  const mainAt = bars.some((b: any) => b.key) ? -1 : n - 1;
  const step = Math.min(1.5, Math.max(0.35, (c.d - 3) / n)), at = (i: number) => 0.7 + i * step, end = c.go(at(n - 1) + 1, 0.8);
  if (!values) {
    // Amounts in different units can't share a scale, so they are listed.
    const room = Math.min(190, 660 / n), num = Math.min(room * 0.66, ...bars.map((b: any) => c.fit(b.shown, 124, 760)));
    return (
      <Full c={c} title={title} size={titleSize(c, title)} sub={sub}>
        {bars.map((b: any, i: number) => (
          <In key={i} p={c.go(at(i))} style={{ position: 'absolute', left: 120, top: 330 + i * room, width: 1680, height: room, borderTop: `2px solid ${c.zero}`, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <div style={{ fontSize: c.fit(b.label, 56, 860 - logoRoom(p, b.label, 80), 650, -0.025), fontWeight: 650, letterSpacing: '-0.025em', color: b.key ? c.ink : c.dim, whiteSpace: 'nowrap' }}><Logo p={p} of={b.label} size={80} />{b.label}</div>
            <div style={{ ...NUM, fontSize: num, color: b.key ? c.gold : c.ink }}>{b.shown}</div>
          </In>
        ))}
      </Full>
    );
  }
  const size = Math.min(...bars.map((b: any) => c.fit(b.shown, 96, w)), 96);
  const TOP = 420, BOTTOM = 950;
  const scale = signedBars(values || [], BOTTOM - TOP - (values?.some((v) => v < 0) ? 130 : 0));
  const zero = BOTTOM - (scale.below ? scale.below + 130 : 0);
  return (
    <Full c={c} title={title} size={titleSize(c, title)} sub={sub}>
      <div style={{ position: 'absolute', left: 120, top: zero - 2, width: 1680 * c.go(0.3, 0.7), height: 4, background: c.zero }} />
      {bars.map((b: any, i: number) => {
        const main = b.key || i === mainAt, v = scale.bars[i] ?? 0, grown = c.go(at(i), 1), h = Math.max(v ? 10 : 0, Math.abs(v)) * grown, left = x0 + i * (w + gap), shown = c.go(at(i) + 0.4);
        return (
          <div key={i} style={{ opacity: main ? 1 : 1 - 0.3 * end }}>
            <div style={{ position: 'absolute', left, width: w, height: h, top: v < 0 ? zero + 2 : zero - 2 - h, background: main ? (v < 0 ? c.red : c.gold) : c.past, borderRadius: v < 0 ? '0 0 10px 10px' : '10px 10px 0 0' }} />
            <div style={{ ...NUM, position: 'absolute', left, width: w, textAlign: 'center', fontSize: size, opacity: shown, color: c.ink,
              top: v < 0 ? zero + h + 22 : zero - h - size - 20 }}>{b.shown}</div>
            <div style={{ position: 'absolute', left: left - gap / 2 + 4, width: w + gap - 8, textAlign: 'center', fontSize: c.fit(b.label, 40, w + gap - 12 - logoRoom(p, b.label, 54), 600, 0), fontWeight: 600, color: main ? c.ink : c.dim, opacity: c.go(at(i)), top: 978, whiteSpace: 'nowrap' }}><Logo p={p} of={b.label} size={54} />{b.label}</div>
          </div>
        );
      })}
    </Full>
  );
};

export const CleanSidePanel: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const hero = minus(str(p.heroValue)), heroAmount = readAmount(hero);
  const metrics = (Array.isArray(p.metrics) ? p.metrics : []).filter((m: any) => m && str(m.value)).map((m: any) => ({ label: str(m.label), value: minus(calmCase(m.value, p)) }));
  const title = calmCase(p.title || p.kicker, p);
  // Two outcomes: one marked + and one marked −, in the same unit.
  const signed = (v: string) => /^\s*[+−]/.test(v);
  const other = metrics.find((m: any) => { const x = readAmount(m.value); return signed(hero) && signed(m.value) && sameUnit(heroAmount, x) && heroAmount!.value * x!.value < 0; });
  const Title = <In p={c.go(0.1)} style={{ fontSize: 52, fontWeight: 750, letterSpacing: '-0.03em', wordSpacing: '0.05em', lineHeight: 1.1, ...clamp(2) }}>{title}</In>;
  if (other) {
    const rows = [{ label: str(p.heroLabel), value: hero }, other], most = Math.max(...rows.map((r) => Math.abs(readAmount(r.value)!.value)));
    return (
      <Beside c={c} side={sideOf(p, 'left')} top={110}>
        {Title}
        {rows.map((r, i) => {
          const at = 0.5 + i * 2.1, down = loss(r.value);
          return (
            <div key={i} style={{ marginTop: 50 }}>
              <In p={c.go(at)} style={{ fontSize: 40, fontWeight: 600, color: c.dim, ...clamp(1) }}>{r.label}</In>
              <In p={c.go(at + 0.2)}><div style={{ ...NUM, fontSize: c.fit(r.value, 150, 600), margin: '14px 0 20px -6px' }}>{r.value}</div></In>
              <div style={{ height: 18, borderRadius: 9, background: down ? c.red : c.gold, width: Math.max(18, (600 * Math.abs(readAmount(r.value)!.value)) / most) * c.go(at + 0.4, 1.1) }} />
            </div>
          );
        })}
      </Beside>
    );
  }
  const size = c.fit(calmCase(hero, p), 190, 610), shown = metrics.slice(0, title.length > 24 ? 2 : 3);
  return (
    <Beside c={c} side={sideOf(p, 'left')} top={110}>
      {Title}
      <In p={c.go(0.5, 0.45)}><div style={{ ...NUM, fontSize: size, marginTop: 34, marginLeft: -size * 0.03, color: loss(hero) || p.sentiment === 'bearish' ? c.red : c.gold }}>{calmCase(hero, p)}</div></In>
      <In p={c.go(0.9)} style={{ fontSize: 42, fontWeight: 650, letterSpacing: '-0.02em', lineHeight: 1.15, marginTop: 14, ...clamp(2) }}>{str(p.heroLabel)}</In>
      {shown.map((m: any, i: number) => (
        <In key={i} p={c.go(2 + i * 1.1)} style={{ marginTop: i ? 20 : 38 }}>
          <div style={{ fontSize: 36, color: c.dim, ...clamp(1) }}>{m.label}</div>
          <div style={{ fontSize: c.fit(m.value, 54, 610, 750, -0.03), fontWeight: 750, letterSpacing: '-0.03em', lineHeight: 1.15, color: loss(m.value) ? c.red : c.ink, whiteSpace: 'nowrap' }}>{m.value}</div>
        </In>
      ))}
    </Beside>
  );
};

export const CleanPoints: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const items = (Array.isArray(p.items) ? p.items : []).map((x: any) => (typeof x === 'string' ? { text: x } : x)).filter((x: any) => x && str(x.text)).slice(0, 4);
  const side = sideOf(p, 'right'), step = Math.min(1.5, Math.max(0.5, (c.d - 2.5) / Math.max(1, items.length)));
  const at = (i: number) => { const d = Number(items[i].delaySec); return Number.isFinite(d) && d < c.d - 1 ? d : 0.3 + i * step; };
  const big = items.length > 3 ? 44 : 54;
  return (
    <Beside c={c} side={side} top={items.length > 3 ? 120 : 180}>
      {items.map((x: any, i: number) => {
        const [head, detail] = splitPoint(x.text), next = i + 1 < items.length ? c.go(at(i + 1), 0.5) : 0, p1 = c.go(at(i));
        return (
          <div key={i} style={{ position: 'relative', paddingLeft: 42, marginBottom: items.length > 3 ? 40 : 58, opacity: p1 * (1 - 0.4 * next) }}>
            <div style={{ position: 'absolute', left: 0, top: 6, bottom: 4, width: 10, borderRadius: 5, transformOrigin: 'top', transform: `scaleY(${c.go(at(i), 0.7)})`, background: x.positive === false ? c.red : c.gold }} />
            <div style={{ fontSize: big, fontWeight: 780, letterSpacing: '-0.03em', wordSpacing: '0.05em', lineHeight: 1.12, ...clamp(3) }}>{minus(head)}</div>
            {detail ? <div style={{ fontSize: 38, color: c.soft, lineHeight: 1.22, marginTop: 10, ...clamp(2) }}>{minus(detail)}</div> : null}
          </div>
        );
      })}
    </Beside>
  );
};

export const CleanLowerThird: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const left = p.overlaySide === 'left', [amount, rest] = leadingAmount(p.headline), badge = str(p.badge);
  const shown = minus(amount), detail = /\d/.test(badge) ? badge : str(p.subline);
  const size = amount ? c.fit(shown, 168, 560) : 0, bar = !amount && p.mark ? c.go(0.1, 0.7) : 0;
  return (
    <div style={{ position: 'absolute', inset: 0, fontFamily: c.font, color: c.ink }}>
      <div style={{ position: 'absolute', inset: 0, opacity: c.go(0, 0.4), background: `radial-gradient(ellipse 1040px 660px at ${left ? '0% 76%' : '100% 100%'}, ${c.shade(96)} 0%, ${c.shade(86)} 48%, transparent 100%)` }} />
      <div style={{ position: 'absolute', left: left ? 110 : 1290, bottom: left ? 280 : 92, width: 560, paddingLeft: !amount && p.mark ? 40 : 0, boxSizing: 'border-box' }}>
        {bar ? <div style={{ position: 'absolute', left: 0, top: 8, bottom: 6, width: 10, borderRadius: 5, transformOrigin: 'top', transform: `scaleY(${bar})`, background: p.mark === 'loss' ? c.red : c.gold }} /> : null}
        {amount ? <In p={c.go(0.15)}><div style={{ ...NUM, fontSize: size, marginLeft: -size * 0.035, color: loss(shown) || p.sentiment === 'bearish' ? c.red : c.gold }}>{shown}</div></In> : null}
        <In p={c.go(amount ? 0.55 : 0.15)} style={{ fontSize: amount ? (rest.length > 40 ? 44 : 50) : rest.length > 32 ? 52 : 64, fontWeight: 720, letterSpacing: '-0.025em', wordSpacing: '0.05em', lineHeight: 1.12, marginTop: amount ? 18 : 0, ...clamp(3) }}>{rest}</In>
        {detail ? <In p={c.go(1.4)} style={{ fontSize: detail.length > 58 ? 36 : 38, color: c.soft, lineHeight: 1.22, marginTop: 12, ...clamp(4) }}>{calmCase(detail, p)}</In> : null}
      </div>
    </div>
  );
};
