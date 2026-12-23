import React from 'react';
import { useVideoConfig } from 'remotion';
import { calmCase, comparableValues, readAmount } from './chartScale';
import { dateTicks, drawn, priceFacts, sweep, timeline } from './CleanCharts';
import { figure, gapOf, Pie, sliceOf } from './CleanMore';
import { bulletsOf, clamp, Clean, Data, In, Logo, logoOf, logoRoom, loss, minus, NUM, str, useClean } from './cleanKit';

// The clean look for Shorts. A card fills the space above the captions, and everything has landed by 4.5 seconds:
// the engine renders 5.5 seconds at most and holds the last frame.
const W = 940;
const HEAD: React.CSSProperties = { fontWeight: 750, letterSpacing: '-0.035em', wordSpacing: '0.05em', lineHeight: 1.06, paddingBottom: '0.12em', textWrap: 'balance' };
const DULL = /^(key (metric|stat|number|proof|takeaway|question)|(the )?(verdict|takeaway|bottom line)|before vs\.? after|then vs\.? now|save this.*|rolling metric)$/i;

/** Where the card goes: above Tevis and the captions, in the top square, over the camera, or the whole screen. */
function useStage(p: Data, over: boolean) {
  const { height } = useVideoConfig();
  if (height < 1400) return { top: 56, h: height - 56 - 170, k: 1 };
  if (over) return { top: 120, h: 800, k: 0.66 };
  const box = p.presenterSafe ? { top: 180, h: 850, k: 1 } : { top: 290, h: 990, k: 1 }, floor = Number(p.floorY);
  // floorY is where the captions begin. Nothing on a card may go below it.
  return floor > box.top + 300 ? { ...box, h: Math.min(box.h, floor - box.top) } : box;
}
type CardProps = { props: Data; over: boolean };

const Card: React.FC<CardProps & { c: Clean; mid?: boolean; glow?: string; children: React.ReactNode }> = ({ props: p, over, c, mid, glow, children }) => {
  const box = useStage(p, over), ticker = str(p.ticker).replace(/^\$/, '').toUpperCase(), name = ticker === 'MARKET' ? '' : ticker.replace(/-USD$/, '').replace(/^\^/, '');
  const topic = DULL.test(str(p.kicker)) ? '' : calmCase(p.kicker, p), line = `${name}  ${topic}`.trim();
  return (
    <div style={{ position: 'absolute', inset: 0, background: over ? `linear-gradient(180deg, ${c.shade(96)} 0%, ${c.shade(92)} 30%, transparent 44%)` : c.bg, color: c.ink, fontFamily: c.font }}>
      {glow ? <div style={{ position: 'absolute', left: -120, right: -120, top: box.top - 60, height: box.h * box.k + 120, opacity: c.go(0.1, 1), background: `radial-gradient(closest-side, ${c.mix(glow, 17)} 0%, transparent 100%)` }} /> : null}
      <div style={{ position: 'absolute', left: 540 - W / 2, top: box.top, width: W, height: box.h, transform: box.k === 1 ? undefined : `scale(${box.k})`, transformOrigin: 'top center', display: 'flex', flexDirection: 'column' }}>
        {line ? (
          <In p={c.go(0, 0.4)} y={12} style={{ fontSize: c.fit(line, 42, W - logoRoom(p, name || p.logoOf, 68), 650, -0.01), fontWeight: 600, letterSpacing: '-0.01em', color: c.dim, whiteSpace: 'nowrap', textAlign: mid ? 'center' : 'left', flexShrink: 0, marginBottom: 26 }}>
            <Logo p={p} of={name || p.logoOf} size={68} />{name ? <span style={{ color: c.gold, fontWeight: 800, marginRight: topic ? 18 : 0 }}>{name}</span> : null}{topic}
          </In>
        ) : null}
        <div style={{ position: 'relative', flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', justifyContent: 'center', alignItems: mid ? 'center' : 'stretch', textAlign: mid ? 'center' : 'left' }}>{children}</div>
      </div>
    </div>
  );
};
const room = (p: Data, over: boolean) => useStage(p, over).h - 88;
const FELL = /\b(down|drop|fall|fell|loss|losses|decline|below|cut|cuts|crash|slash|plunge|sell-?off|outflow|burn|miss|wipe|drain|dilut|shrink|collapse|worse|delay)/i;
/** Red only for a loss: a minus sign, or a bearish card whose own words say something fell. */
const tone = (c: Clean, p: Data, shown = '') => (loss(shown) || (/^bear/i.test(str(p.sentiment)) && FELL.test([p.kicker, p.headline, p.label, p.statement, p.statUnit, p.sublabel].map(str).join(' '))) ? c.red : c.gold);
const lines = (c: Clean, t: string, size: number, width = W) => (c.fit(t, size, width, 750, -0.035) >= size ? 1 : 2);
/** A headline as large as two lines allow. */
const head = (c: Clean, t: string, max: number, width = W) => Math.max(50, Math.min(max, c.fit(t, 400, width * 1.72, 750, -0.035)));

const numberText = (p: Data, n: number, raw: unknown, places: number) => {
  const prefix = String(p.prefix ?? ''), tail = String(p.suffix ?? '').replace(/^\.0+$/, '');
  // "353" + "M Shares" is 353M with "Shares" under it. Short units ("Yrs") stay beside the number.
  const [, scale, rest] = tail.match(/^(\s?(?:[KMBT](?![a-z])|st\b|nd\b|rd\b|th\b)|)\s*([a-z&][a-z&. ]{5,})$/i) || ['', tail, ''], suffix = scale, words = rest.trim();
  const year = !prefix && !tail && n >= 1900 && n <= 2100;
  const show = (v: number) => minus(`${prefix}${year ? v : v.toLocaleString('en-US', { minimumFractionDigits: places, maximumFractionDigits: places })}${suffix}`);
  return { words: calmCase(words, p), show, whole: Number.isFinite(n) ? show(n) : minus(`${prefix}${str(raw)}${suffix}`), counts: Number.isFinite(n) && !year };
};

export const ShortStat: React.FC<CardProps> = (x) => (str(x.props.statNumber) ? <Stat {...x} /> : str(x.props.leftValue) ? <ShortCompare {...x} /> : str(x.props.statement) || str(x.props.statUnit) ? <Statement {...x} /> : <Stat {...x} />);
/** A point with no number in it: his words are the big line. */
const Statement: React.FC<CardProps> = (x) => {
  const p = x.props, c = useClean(), color = tone(c, p), raw = str(p.statement) || str(p.statUnit), solo = !/\s/.test(raw), point = solo && raw.length < 5 ? raw : calmCase(raw, p), title = calmCase(p.headline, p), under = str(p.statement) ? calmCase(p.statUnit, p) : '';
  return (
    <Card {...x} c={c} mid glow={color}>
      {title ? <In p={c.go(0.1)} style={{ ...HEAD, fontSize: head(c, title, 72), color: c.soft, marginBottom: 40, ...clamp(2) }}>{title}</In> : null}
      <In p={c.go(title ? 0.45 : 0.15, 0.6)}><div style={{ ...HEAD, fontSize: solo ? c.fit(point, 340, W - 40, 800, -0.035) : head(c, point, 190), fontWeight: 800, color, ...clamp(3) }}>{point}</div></In>
      <div style={{ width: 220 * c.go(0.9, 0.7), height: 8, borderRadius: 4, background: color, marginTop: 44 }} />
      {under ? <In p={c.go(1.2)} style={{ fontSize: 50, fontWeight: 600, letterSpacing: '-0.02em', lineHeight: 1.14, color: c.dim, marginTop: 34, ...clamp(2) }}>{under}</In> : null}
    </Card>
  );
};
const Stat: React.FC<CardProps> = (x) => {
  const p = x.props, c = useClean(), n = str(p.statNumber) ? Number(p.statNumber) : NaN, places = Number.isInteger(p.decimals) ? p.decimals : (str(p.statNumber).split('.')[1] || '').length;
  const { words, show, whole, counts } = numberText(p, n, p.statNumber, places), color = tone(c, p, whole), title = str(p.headline), under = [words, str(p.statUnit)].filter(Boolean);
  const size = c.fit(whole, 360, W), hit = 1 + 0.05 * Math.sin(Math.PI * c.go(0.95, 0.5));
  return (
    <Card {...x} c={c} mid glow={color}>
      <In p={c.go(0.1)} style={{ ...HEAD, fontSize: head(c, title, 80), ...clamp(2) }}>{title}</In>
      <In p={c.go(0.2, 0.4)}><div style={{ ...NUM, fontSize: size, color, margin: '44px 0 40px', transform: `scale(${hit})` }}>{counts ? show(Number((n * c.go(0.2, 1)).toFixed(places))) : whole}</div></In>
      {under.map((t, i) => <In key={i} p={c.go(1 + i * 0.3)} style={{ fontSize: i ? 46 : c.fit(t, 62, W * 1.7, 650, -0.025), fontWeight: 650, letterSpacing: '-0.025em', lineHeight: 1.12, color: i ? c.dim : c.ink, marginTop: i ? 14 : 0, ...clamp(2) }}>{t}</In>)}
    </Card>
  );
};

/** Every digit rolls to its place, like a meter. The starting value is only filler, so it is never shown as a fact. */
export const ShortCounter: React.FC<CardProps> = (x) => {
  const p = x.props, c = useClean(), n = str(p.toValue) ? Number(p.toValue) : NaN, own = (str(p.toValue).split('.')[1] || '').length, places = Number.isFinite(Number(p.decimals)) ? Math.max(own, Math.min(2, Number(p.decimals))) : own;
  const { words, whole } = numberText(p, n, p.toValue, places), color = tone(c, p, whole), size = c.fit(whole, 330, W - 20), chars = whole.split(''), digits = chars.filter((d) => /\d/.test(d)).length;
  const title = str(p.label || p.title), under = [words, str(p.sublabel || p.context)].filter(Boolean);
  let k = -1;
  return (
    <Card {...x} c={c} mid glow={color}>
      <In p={c.go(0.1)} style={{ ...HEAD, fontSize: head(c, title, 80), ...clamp(2) }}>{title}</In>
      <In p={c.go(0.15, 0.4)} style={{ position: 'relative', margin: '34px 0 30px' }}>
        <div style={{ ...NUM, fontSize: size, color, display: 'flex', lineHeight: 1.16, height: '1.16em', overflow: 'hidden', whiteSpace: 'pre', WebkitMaskImage: 'linear-gradient(transparent 3%, #000 16%, #000 84%, transparent 97%)' }}>
          {chars.map((d, i) => {
            if (!/\d/.test(d)) return <span key={i}>{d}</span>;
            k++;
            // The last digit turns furthest, as on a real meter.
            const turns = (Number(d) || 10) + 10 * Math.min(2, k), at = turns * c.go(0.3 + k * 0.12, 1.5 + (0.5 * k) / Math.max(1, digits));
            return <span key={i} style={{ display: 'inline-block', position: 'relative' }}><span style={{ visibility: 'hidden' }}>0</span>{[Math.floor(at), Math.floor(at) + 1].map((v) => <span key={v} style={{ position: 'absolute', left: 0, right: 0, textAlign: 'center', top: `${(v - at) * 1.16}em` }}>{v % 10}</span>)}</span>;
          })}
        </div>
      </In>
      {under.map((t, i) => <In key={i} p={c.go(1.5 + i * 0.3)} style={{ fontSize: 50, fontWeight: 600, letterSpacing: '-0.02em', lineHeight: 1.14, color: c.soft, marginTop: i ? 12 : 0, ...clamp(2) }}>{t}</In>)}
    </Card>
  );
};

/** Two things to compare: bars when they share a unit, otherwise one above the other. */
export const ShortCompare: React.FC<CardProps> = (x) => (str(x.props.statNumber) && !str(x.props.leftValue) ? <Stat {...x} /> : <Compare {...x} />);
const Compare: React.FC<CardProps> = (x) => {
  const p = x.props, c = useClean(), H = room(p, x.over);
  const list = (Array.isArray(p.bars) ? p.bars : []).filter((b: any) => b && str(b.label)).slice(0, 5);
  const rows = list.length ? list.map((b: any) => ({ name: str(b.label), shown: minus(str(b.display) || str(b.value)), value: Number(b.value), note: '', key: Boolean(b.highlight) }))
    : [['left', 'Left'], ['right', 'Right']].map(([k]) => ({ name: calmCase(p[`${k}Title`], p), shown: minus(calmCase(p[`${k}Value`], p)), value: readAmount(p[`${k}Value`])?.value ?? NaN, note: bulletsOf(p[`${k}Bullets`], 1)[0] || '', key: k === 'right' }));
  const title = str(p.title || p.headline), keyed = rows.some((r: any) => r.key), n = Math.max(1, rows.length);
  const values = list.length || rows.every((r: any) => Number.isFinite(r.value)) ? comparableValues(rows.map((r: any) => ({ value: r.value, display: r.shown }))) : null, scaled = Boolean(values && values.every((v) => v >= 0) && Math.max(...values) > 0), top = values ? Math.max(...values) : 1;
  const T = head(c, title, 68), each = (H - (title ? T * (1.06 * lines(c, title, T) + 0.12) + 34 : 0)) / n, two = n < 3, bar = Math.min(76, each * 0.22), notes = two && rows.some((r: any) => r.note) && !(scaled && each < 380);
  const size = Math.min(two ? 190 : each * 0.42, two ? (each - 64 - (scaled ? bar + 48 : 59) - (notes ? 62 : 0)) / 1.06 : 400, ...rows.map((r: any) => c.fit(r.shown, 400, two ? W : 420)));
  return (
    <Card {...x} c={c}>
      {title ? <In p={c.go(0.1)} style={{ ...HEAD, fontSize: T, marginBottom: 34, flexShrink: 0, ...clamp(2) }}>{title}</In> : null}
      {rows.map((r: any, i: number) => {
        const at = 0.4 + i * (two ? 1.1 : 0.55), main = r.key || (!keyed && i === n - 1), color = main ? (scaled ? c.gold : tone(c, {}, r.shown)) : scaled ? c.past : c.ink, num = <div style={{ ...NUM, fontSize: Math.max(60, size), lineHeight: 1.06, color: main ? (loss(r.shown) ? c.red : c.gold) : c.ink, whiteSpace: size < 60 ? 'normal' : 'nowrap' }}>{r.shown}</div>;
        return (
          <div key={i} style={{ borderTop: scaled ? 0 : `3px solid ${c.zero}`, padding: scaled ? '0 0 34px' : '26px 0 30px' }}>
            <In p={c.go(at)} style={{ display: 'flex', flexDirection: two ? 'column' : 'row', alignItems: two ? 'stretch' : 'center', justifyContent: 'space-between' }}>
              <div style={{ fontSize: c.fit(r.name, 46, (two ? W : 490) - logoRoom(p, r.name, 64), 650, -0.02), fontWeight: 650, letterSpacing: '-0.02em', color: main ? c.ink : c.dim, whiteSpace: 'nowrap', marginBottom: two ? 6 : 0 }}><Logo p={p} of={r.name} size={64} />{r.name}</div>{num}
            </In>
            {scaled ? <div style={{ height: bar, width: Math.max(14, (W * (values as number[])[i]) / top) * c.go(at + 0.2, 1), borderRadius: 10, background: color, marginTop: 14 }} /> : null}
            {notes && r.note ? <In p={c.go(at + 0.5)} style={{ fontSize: 40, color: c.dim, lineHeight: 1.18, marginTop: 14, ...clamp(1) }}>{r.note}</In> : null}
          </div>
        );
      })}
    </Card>
  );
};

/** The first side fills the card, then a gold line slides across and uncovers the second. */
export const ShortReveal: React.FC<CardProps> = (x) => {
  const p = x.props, c = useClean(), H = room(p, x.over), q = sweep(c, 1.1, 1), wide = W - (W / 2) * q, verdict = str(p.verdict || p.takeaway);
  const sides = [['left', 'before'], ['right', 'after']].map(([a, b]) => ({ name: calmCase(p[`${a}Label`] || p[`${b}Label`], p), shown: minus(calmCase(p[`${a}Value`] || p[`${b}Value`], p)), sub: str(p[`${a}Sub`] || p[`${b}Sub`]) }));
  const half = W / 2 - 60, longest = (t: string) => (/\d/.test(t) && t.length < 9 ? [t] : t.split(' '));
  const size = Math.min(...sides.map((s) => (s.shown.split(' ').length > 2 ? 57 : 128)), ...sides.map((s) => (c.fit(s.shown, 128, half) >= 84 ? c.fit(s.shown, 128, half) : Math.min(84, ...longest(s.shown).map((w) => c.fit(w, 84, half))))));
  const named = Math.min(42, ...sides.map((s) => c.fit(s.name, 42, half - 78, 650, -0.02))), marks = named >= 34 && sides.some((s) => logoOf(p, s.name));
  const panel = Math.min(520, H - (verdict ? 210 : 40)), mark = c.go(2, 0.5);
  return (
    <Card {...x} c={c} mid>
      <div style={{ position: 'relative', width: W, height: panel, borderRadius: 28, overflow: 'hidden', background: c.mix(c.gold, 15, c.bg), flexShrink: 0 }}>
        {sides.map((s, i) => (
          <div key={i} style={{ position: 'absolute', top: 0, bottom: 0, left: i ? W / 2 : 0, width: i ? W / 2 : wide, background: i ? undefined : c.mix(c.past, 30, c.bg), zIndex: i ? 0 : 1, overflow: 'hidden' }}>
            <div style={{ position: 'absolute', top: 0, bottom: 0, left: i ? 0 : (wide - W / 2) / 2, width: W / 2, padding: '0 30px', boxSizing: 'border-box', display: 'flex', flexDirection: 'column', justifyContent: 'center', alignItems: 'center', opacity: i ? q : c.go(0.1) }}>
              <div style={{ fontSize: marks ? named : Math.min(42, ...s.name.split(' ').map((w) => c.fit(w, 42, half, 650, -0.02))), fontWeight: 650, letterSpacing: '-0.02em', lineHeight: 1.1, height: 94, display: 'flex', alignItems: 'flex-end', color: i ? c.ink : c.soft }}><span>{marks ? <Logo p={p} of={s.name} size={60} /> : null}{s.name}</span></div>
              <div style={{ ...NUM, fontSize: size, lineHeight: 1.04, whiteSpace: 'normal', height: Math.max(size * 1.04, 178), display: 'flex', alignItems: 'center', color: i ? (loss(s.shown) ? c.red : c.gold) : c.ink, transform: i ? `scale(${1 + 0.06 * Math.sin(Math.PI * mark)})` : undefined }}>{s.shown}</div>
              <div style={{ fontSize: 38, lineHeight: 1.16, height: 90, color: i ? c.soft : c.dim, ...clamp(2) }}>{s.sub}</div>
            </div>
          </div>
        ))}
        <div style={{ position: 'absolute', top: 0, bottom: 0, left: wide - 4, width: 8, background: c.gold, zIndex: 2, opacity: q > 0 ? 1 : 0, boxShadow: `0 0 34px ${c.mix(c.gold, 75 * (1 - mark))}` }} />
      </div>
      {verdict ? <In p={c.go(2.4)} style={{ ...HEAD, fontSize: head(c, verdict, 58), lineHeight: 1.12, marginTop: 40, ...clamp(2) }}>{verdict}</In> : null}
    </Card>
  );
};

/** A list to screenshot: the name on the left, the answer on the right. */
export const ShortList: React.FC<CardProps> = (x) => {
  const p = x.props, c = useClean(), H = room(p, x.over), title = str(p.title || p.headline), T = head(c, title, 76);
  const items = (Array.isArray(p.items) ? p.items : Array.isArray(p.bullets) ? p.bullets : []).map((i: any) => (typeof i === 'string' ? { label: i } : i)).filter((i: any) => i && (str(i.label) || str(i.metric))).slice(0, 5)
    .map((i: any) => ({ label: str(i.label || i.text), metric: minus(calmCase(i.metric ?? i.value, p)) }));
  const n = Math.max(1, items.length), save = /save/i.test(str(p.badge)), each = Math.min(200, (H - T * 2.4 - (save ? 90 : 0)) / n), step = Math.min(0.9, 2.6 / n);
  // Side by side only when every row fits at a good size.
  const label = Math.min(...items.map((i: any) => c.fit(i.label, 50, (i.metric ? 480 : W) - logoRoom(p, i.label, 66), 650, -0.025))), metric = Math.min(...items.map((i: any) => c.fit(i.metric || '0', 84, 420))), stacked = n < 4 && (label < 40 || metric < 58 || !items.some((i: any) => /\d/.test(i.metric)));
  return (
    <Card {...x} c={c}>
      <In p={c.go(0.1)} style={{ ...HEAD, fontSize: T, marginBottom: 36, flexShrink: 0, ...clamp(2) }}>{title}</In>
      {items.map((i: any, k: number) => {
        const p1 = c.go(0.4 + k * step), draw = c.go(0.35 + k * step, 0.7);
        return (
          <div key={k} style={{ position: 'relative', height: each, display: 'flex', flexDirection: stacked ? 'column' : 'row', alignItems: stacked ? 'flex-start' : 'center', justifyContent: stacked ? 'center' : 'space-between', gap: stacked ? 4 : 20 }}>
            <div style={{ position: 'absolute', left: 0, top: 0, height: 3, width: W * draw, background: c.zero }} />
            <In p={p1} style={{ fontSize: stacked ? Math.min(42, ...items.map((t: any) => c.fit(t.label, 42, W - logoRoom(p, t.label, 46), 600, -0.02))) : label, fontWeight: 650, letterSpacing: '-0.025em', color: stacked ? c.dim : c.ink, whiteSpace: 'nowrap' }}><Logo p={p} of={i.label} size={stacked ? 46 : 66} />{i.label}</In>
            {i.metric ? <In p={c.go(0.6 + k * step)}><div style={{ ...NUM, fontSize: stacked ? Math.min(78, each * 0.44, ...items.map((t: any) => c.fit(t.metric, 78, W))) : metric, lineHeight: 1.1, color: loss(i.metric) ? c.red : c.gold }}>{i.metric}</div></In> : null}
          </div>
        );
      })}
      {save ? (
        <In p={c.go(Math.min(3.2, c.d - 0.8), 0.5)} style={{ display: 'flex', alignItems: 'center', gap: 16, marginTop: 24, fontSize: 40, fontWeight: 650, letterSpacing: '-0.02em' }}>
          <svg width="30" height="40" viewBox="0 0 30 40"><path d="M3 3H27V36L15 26L3 36Z" fill={c.gold} stroke={c.gold} strokeWidth="5" strokeLinejoin="round" /></svg>Save this
        </In>
      ) : null}
    </Card>
  );
};

/** The words arrive as if spoken, then the part that matters is marked. */
export const ShortQuote: React.FC<CardProps> = (x) => {
  const p = x.props, c = useClean(), H = room(p, x.over), quote = str(p.quote).replace(/^["“”]+|["“”]+$/g, ''), key = str(p.highlightPhrase).replace(/^["“”]+|["“”]+$/g, '');
  const from = key ? quote.toLowerCase().indexOf(key.toLowerCase()) : -1, words = quote.split(/\s+/), step = Math.min(0.11, 2 / words.length), end = 0.3 + words.length * step;
  // Tevis is on screen, so his own words need no name under them.
  const host = /^tevis\b|funofinvesting/i.test(str(p.speaker)), name = host ? '' : str(p.speaker), role = host ? '' : str(p.role);
  const space = H - 185 - (name ? 165 : 0), size = Math.max(50, Math.min(98, Math.sqrt((space * W) / (Math.max(24, quote.length) * 0.62)), ...words.map((w) => c.fit(w, 98, W, 750, -0.035))));
  let pos = 0;
  return (
    <Card {...x} c={c}>
      <svg width="104" height="76" viewBox="0 0 104 76" style={{ opacity: c.go(0, 0.4), flexShrink: 0, marginBottom: 26 }}><path d="M0 76V44C0 18 14 3 42 0V15C29 18 22 26 22 38H42V76ZM60 76V44C60 18 74 3 102 0V15C89 18 82 26 82 38H102V76Z" fill={c.gold} /></svg>
      <div style={{ ...HEAD, fontSize: size, lineHeight: 1.12 }}>
        {words.map((w, i) => {
          const at = quote.indexOf(w, pos); pos = at + w.length;
          const on = from >= 0 && pos > from && at < from + key.length, lit = on ? c.go(end + 0.1, 0.6) : 0, p1 = c.go(0.25 + i * step, 0.35);
          return <React.Fragment key={i}><span style={{ display: 'inline-block', opacity: p1, transform: `translateY(${(1 - p1) * 18}px)`, color: lit ? c.mix(c.gold, 100 * lit, c.ink) : c.ink }}>{w}</span>{' '}</React.Fragment>;
        })}
      </div>
      {name ? (
        <In p={c.go(end + 0.5)} style={{ marginTop: 40, flexShrink: 0 }}>
          <div style={{ fontSize: c.fit(name, 50, W, 750, -0.025), fontWeight: 750, letterSpacing: '-0.025em' }}>{name}</div>
          {role ? <div style={{ fontSize: 40, color: c.dim, marginTop: 4, ...clamp(1) }}>{role}</div> : null}
        </In>
      ) : null}
    </Card>
  );
};

/** The claim, then the stamp comes down on it. */
export const ShortVerdict: React.FC<CardProps> = (x) => {
  const p = x.props, c = useClean(), stamp = str(p.stamp || p.verdict).toUpperCase(), title = str(p.headline || p.title), color = /^bear/i.test(str(p.sentiment)) ? c.red : c.gold;
  const notes = bulletsOf(p.bullets, 3), q = Math.min(1, Math.max(0, (c.s - 0.9) / 0.22)), land = q * q, jolt = c.s > 1.12 ? Math.exp(-(c.s - 1.12) * 9) * Math.sin((c.s - 1.12) * 60) * 9 : 0, ring = c.go(1.12, 0.7);
  const one = c.fit(stamp, 170, 780, 850, -0.02), gaps = [...stamp].flatMap((d, i) => (d === ' ' ? [i] : [])), at = gaps.sort((a, b) => Math.abs(a - stamp.length / 2) - Math.abs(b - stamp.length / 2))[0];
  const rows = one < 100 && at ? [stamp.slice(0, at), stamp.slice(at + 1)] : [stamp], size = rows.length > 1 ? Math.min(128, ...rows.map((w) => c.fit(w, 128, 740, 850, -0.02))) : one;
  // Two lines of title and two of stamp only fit above the captions when both come closer.
  const T = head(c, title, 76), tight = rows.length > 1 && lines(c, title, T) > 1 && room(p, x.over) < 760;
  return (
    <Card {...x} c={c} mid glow={color}>
      <div style={{ width: W, transform: `translateY(${jolt}px)`, display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
        <In p={c.go(0.1)} style={{ ...HEAD, fontSize: tight ? Math.min(66, T) : T, ...clamp(2) }}>{title}</In>
        <div style={{ position: 'relative', margin: tight ? '34px 0 36px' : '62px 0 56px', transform: `rotate(-4deg) scale(${1 + 0.7 * (1 - land)})`, opacity: Math.min(1, q * 1.6) }}>
          <div style={{ position: 'absolute', inset: 0, border: `6px solid ${color}`, borderRadius: 24, transform: `scale(${1 + 0.16 * ring})`, opacity: 0.6 * (1 - ring) * (q >= 1 ? 1 : 0) }} />
          <div style={{ border: `10px solid ${color}`, borderRadius: 24, padding: '18px 40px 20px', color, fontSize: tight ? size * 0.88 : size, fontWeight: 850, letterSpacing: '-0.02em', wordSpacing: '0.06em', lineHeight: 1.04, whiteSpace: 'nowrap', background: c.mix(color, 9, c.bg), filter: `drop-shadow(0 0 ${34 * (1 - ring) + 10}px ${c.mix(color, 45)})` }}>{rows.map((r) => <div key={r}>{r}</div>)}</div>
        </div>
        {notes.slice(0, 2).map((t, i) => <In key={i} p={c.go(1.7 + i * 0.7)} style={{ fontSize: c.fit(t, 46, W * 1.75, 600, -0.02), fontWeight: 600, letterSpacing: '-0.02em', lineHeight: 1.16, color: c.soft, marginTop: i ? 22 : 0, ...clamp(2) }}>{t}</In>)}
      </div>
    </Card>
  );
};

/** One price line. For a fall, the gap from the high is the point. */
const Trace: React.FC<CardProps & { fall?: boolean }> = ({ fall, ...x }) => {
  const p = x.props, c = useClean(), H = room(p, x.over), id = React.useId().replace(/\W/g, '');
  const f = priceFacts(p), { pts, last, name, money } = f, { dated, xs } = timeline(p, pts.length), hi = Math.max(...pts), lo = Math.min(...pts), topAt = pts.indexOf(hi);
  const off = 100 * (1 - pts[last] / hi), at = off < 0.5, flat = Math.abs(f.pct) < 0.5, down = fall ? !at : f.pct < 0, span = f.spans[2];
  const color = fall ? (at ? c.gold : c.red) : down ? c.red : c.gold;
  const [lead, big, tail] = fall ? (at ? [`${name} is at its ${span}`, '', ''] : [`${name} is`, `${off.toFixed(1)}%`, `below its ${span}`]) : [`${name} is`, flat ? 'flat' : `${down ? 'down' : 'up'} ${f.amount}`, f.spans[0]];
  const plain = [lead, big, tail].filter(Boolean).join(' '), T = head(c, plain, 92), P = Math.min(150, c.fit(money(hi), 150, 620));
  const box = { L: 8, R: W - 26, T: 34, B: H - T * 2.12 - P - 150 }, X = (d: number) => box.L + ((d - xs[0]) / (xs[last] - xs[0])) * (box.R - box.L), Y = (v: number) => box.B - 10 - ((v - lo) / (hi - lo || 1)) * (box.B - box.T - 30);
  const draw = Math.min(2.4, Math.max(1, c.d - 1.4)), { v, x: ex, y: ey, path } = drawn(pts, xs, sweep(c, 0.5, draw), X, Y), ends = dateTicks(p, xs, dated, { ...box }, X, true), done = c.go(0.5 + draw, 0.6), hx = X(xs[topAt]), seen = Math.min(1, Math.max(0, (ex - hx) / 40)), left = hx > W * 0.6;
  // One subject per card: the company, not the topic label the plan wrote.
  return (
    <Card {...x} props={{ ...p, ticker: '', logoOf: name, kicker: f.company === name ? `${name} ${f.kind}` : `${f.company} ${f.kind}` }} c={c}>
      <In p={c.go(0.1)} style={{ ...HEAD, fontSize: T, flexShrink: 0 }}>{lead} {big ? <span style={{ color, whiteSpace: 'nowrap' }}>{big}</span> : null} {tail}</In>
      <In p={c.go(0.3)} style={{ ...NUM, fontSize: P, marginTop: 30, flexShrink: 0 }}>{money(v)}</In>
      <svg width={W} height={box.B + 66} style={{ marginTop: 10, overflow: 'visible', flexShrink: 0 }} fontFamily={c.font}>
        <defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={fall ? c.gold : color} stopOpacity=".3" /><stop offset="1" stopColor={fall ? c.gold : color} stopOpacity="0" /></linearGradient></defs>
        <line x1="0" x2={W} y1={box.B} y2={box.B} stroke={c.line} strokeWidth="3" />
        <path d={`${path}L${ex} ${box.B}L${box.L} ${box.B}Z`} fill={`url(#${id})`} />
        {fall && !at ? <><line x1={hx} x2={hx + (X(xs[last]) - hx) * done} y1={Y(hi)} y2={Y(hi)} stroke={c.ink} strokeWidth="4" strokeDasharray="4 12" strokeLinecap="round" /><line x1={X(xs[last])} x2={X(xs[last])} y1={Y(hi)} y2={Y(hi) + (Y(pts[last]) - Y(hi) - 24) * done} stroke={c.red} strokeWidth="8" strokeLinecap="round" opacity={done} /></> : null}
        <path d={path} fill="none" stroke={fall ? c.gold : color} strokeWidth="9" strokeLinejoin="round" strokeLinecap="round" />
        {hx < box.R - 90 ? <g opacity={seen}><circle cx={hx} cy={Y(hi)} r="11" fill={c.ink} /><text x={left ? hx - 24 : hx + 24} y={Y(hi) + (fall ? -18 : 6)} fill={c.ink} fontSize="38" fontWeight="650" textAnchor={left ? 'end' : 'start'}>High {money(hi)}</text></g> : null}
        <circle cx={ex} cy={ey} r="26" fill={color} opacity=".25" /><circle cx={ex} cy={ey} r="14" fill={color} />
        {ends.length ? [ends[0], ends[ends.length - 1]].map((m, i) => <text key={i} x={i ? W : 0} y={box.B + 52} fill={c.dim} fontSize="38" textAnchor={i ? 'end' : 'start'}>{m.text}</text>) : null}
      </svg>
    </Card>
  );
};
export const ShortPrice: React.FC<CardProps> = (x) => <Trace {...x} />;
export const ShortFall: React.FC<CardProps> = (x) => <Trace {...x} fall />;

/** What was expected is a line across the card. The real number rises past it, or stops short. */
export const ShortBar: React.FC<CardProps> = (x) => {
  const p = x.props, c = useClean(), H = room(p, x.over), g = gapOf(p), f = figure(p.actual), title = str(p.title || p.headline), T = head(c, title, 64), TH = title ? T * (1.06 * lines(c, title, T) + 0.12) + 24 : 0;
  const rise = sweep(c, 1.3, 1.3), done = c.go(2.5, 0.5), tone = g.beat || g.level ? c.gold : c.red, area = H - TH - 90, top = Math.max(g.e, g.a) || 1, h = (v: number) => (v / top) * (area - 20), ey = h(g.e), who = str(p.expectedLabel) || 'Expected', shown = rise >= 1 ? str(p.actual) : f.like(Number((f.value * rise).toFixed(f.places)));
  return (
    <Card {...x} c={c}>
      {title ? <In p={c.go(0.1)} style={{ ...HEAD, fontSize: T, marginBottom: 24, flexShrink: 0, ...clamp(2) }}>{title}</In> : null}
      <div style={{ position: 'relative', height: area, borderBottom: `4px solid ${c.zero}` }}>
        <div style={{ position: 'absolute', left: 0, bottom: 0, width: 330, height: h(g.a * rise), background: done > 0.5 ? tone : c.past, borderRadius: '16px 16px 0 0' }} />
        <div style={{ position: 'absolute', left: 0, bottom: ey - 4, width: W * c.go(0.4), height: 7, background: c.ink, borderRadius: 3, boxShadow: `0 0 0 5px ${c.bg}` }} />
        <In p={c.go(0.6)} y={12} style={{ position: 'absolute', left: 380, right: 0, bottom: Math.max(8, ey - 128), textAlign: 'right' }}>
          <div style={{ ...NUM, fontSize: 66 }}>{str(p.expected)}</div><div style={{ fontSize: c.fit(who, 40, 560, 500, 0), color: c.dim, marginTop: 6 }}>{who}</div>
        </In>
        <In p={c.go(1.3, 0.4)} style={{ position: 'absolute', left: 380, right: 0, bottom: Math.max(10, Math.min(ey - 420, area * 0.16)) }}>
          <div style={{ fontSize: 42, color: c.dim, fontWeight: 600 }}>{str(p.actualLabel) || 'Reported'}</div>
          <div style={{ ...NUM, fontSize: c.fit(str(p.actual), 190, 560), color: done > 0.5 ? tone : c.ink, lineHeight: 1.1 }}>{shown}</div>
        </In>
      </div>
      <In p={done} style={{ fontSize: 48, fontWeight: 700, letterSpacing: '-0.025em', marginTop: 22, color: tone, whiteSpace: 'nowrap' }}>{g.level ? 'Right on what was expected' : `${g.text} ${g.word} what was expected`}</In>
    </Card>
  );
};

/** One share as a slice of the company, before and after the share count changed. */
export const ShortSlice: React.FC<CardProps> = (x) => {
  const p = x.props, c = useClean(), H = room(p, x.over), s = sliceOf(p), title = str(p.title || p.headline), T = head(c, title, 64), TH = title ? T * (1.06 * lines(c, title, T) + 0.12) + 24 : 0, done = c.go(2.6, 0.5);
  const D = Math.min(560, H - TH - 300), r = D / 2 / 1.12, counts = s.b && s.a ? `${str(p.sharesBefore)} → ${str(p.sharesAfter)} shares` : `${s.extra} ${s.more ? 'more' : 'fewer'} shares`;
  return (
    <Card {...x} c={c}>
      {title ? <In p={c.go(0.1)} style={{ ...HEAD, fontSize: T, marginBottom: 24, flexShrink: 0, ...clamp(2) }}>{title}</In> : null}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <svg width={D} height={D} style={{ overflow: 'visible', flexShrink: 0 }}><g transform={`translate(${D / 2} ${D / 2})`}><Pie c={c} p={p} r={r} at={1.1} /></g></svg>
        <In p={done} style={{ width: W - D - 40 }}>
          <div style={{ fontSize: 40, color: c.dim, fontWeight: 600, lineHeight: 1.15 }}>Each share now owns</div>
          <div style={{ ...NUM, fontSize: c.fit(s.size, 190, W - D - 40), color: s.more ? c.red : c.gold, lineHeight: 1.12 }}>{s.size}</div>
          <div style={{ fontSize: 46, fontWeight: 700, letterSpacing: '-0.025em', lineHeight: 1.12 }}>{s.more ? 'less' : 'more'} of the company</div>
        </In>
      </div>
      <In p={c.go(1.1)} style={{ fontSize: c.fit(counts, 60, W, 700, -0.03), fontWeight: 700, letterSpacing: '-0.03em', marginTop: 30, whiteSpace: 'nowrap' }}>{counts}</In>
      <In p={c.go(1.4)} style={{ fontSize: 36, color: c.dim, marginTop: 14 }}>Slice drawn large. Its change in size is exact.</In>
    </Card>
  );
};

/** The opening title. Fills the empty screen above him, or sits above his head when he is on camera. */
export const ShortTitle: React.FC<CardProps> = ({ props: p }) => {
  const c = useClean(), over = Boolean(p.overCamera), top = over ? 130 : 200, floor = Number(p.floorY) || (over ? 620 : 1000), H = floor - top - 90;
  const ticker = str(p.ticker).replace(/^\$/, '').toUpperCase(), topic = DULL.test(str(p.kicker)) ? '' : calmCase(p.kicker, p), title = calmCase(p.headline || p.kicker || ticker, p), words = title.split(/\s+/);
  const name = ticker === 'MARKET' ? '' : ticker, line = `${name}  ${topic}`.trim(), one = Math.min(...words.map((w) => c.fit(w, 400, W, 800, -0.04)));
  const size = Math.max(54, ...[1, 2, 3, 4].map((n) => Math.min(over ? 104 : 148, one, (H - 30) / (n * 1.06), c.fit(title, 400, W * n * (n > 1 ? 0.84 : 1), 800, -0.04))));
  const end = Number(p.exitSec) || c.d, out = Math.min(1, Math.max(0, (end - c.s) / 0.25)), step = Math.min(0.09, 0.7 / words.length);
  return (
    <div style={{ position: 'absolute', inset: 0, color: c.ink, fontFamily: c.font, opacity: out }}>
      {over ? <div style={{ position: 'absolute', left: 0, right: 0, top: 0, height: floor + 120, opacity: c.go(0, 0.3), background: `linear-gradient(180deg, ${c.shade(94)} 0%, ${c.shade(82)} 55%, transparent 100%)` }} /> : null}
      <div style={{ position: 'absolute', left: 540 - W / 2, top, width: W, height: floor - top, display: 'flex', flexDirection: 'column', justifyContent: over ? 'flex-start' : 'center' }}>
        {line ? (
          <In p={c.go(0, 0.35)} y={12} style={{ fontSize: c.fit(line, 44, W - logoRoom(p, name, 72), 650, -0.01), fontWeight: 600, letterSpacing: '-0.01em', color: c.dim, whiteSpace: 'nowrap', marginBottom: 24 }}>
            <Logo p={p} of={name} size={72} />{name ? <span style={{ color: c.gold, fontWeight: 800, marginRight: topic ? 18 : 0 }}>{name}</span> : null}{topic}
          </In>
        ) : null}
        <div style={{ ...HEAD, fontSize: size, fontWeight: 800, letterSpacing: '-0.04em' }}>
          {words.map((w, i) => { const q = c.go(0.06 + i * step, 0.35); return <React.Fragment key={i}><span style={{ display: 'inline-block', opacity: q, transform: `translateY(${(1 - q) * 26}px)` }}>{w}</span>{' '}</React.Fragment>; })}
        </div>
        <div style={{ width: 180 * c.go(0.5, 0.6), height: 10, borderRadius: 5, background: c.gold, marginTop: 18, flexShrink: 0 }} />
      </div>
    </div>
  );
};

/** The clean version of each Shorts card. Keep in step with CLEAN_SHORT_TEMPLATES in cc_short_video.py. */
export const CLEAN_SHORTS: Record<string, React.FC<CardProps>> = {
  short_hook_banner: ShortTitle,
  short_stat_punch: ShortStat,
  short_beat_bar: ShortBar,
  short_company_slice: ShortSlice,
  short_metric_counter: ShortCounter,
  short_bars_compare: ShortCompare,
  short_slider_reveal: ShortReveal,
  short_checklist_save: ShortList,
  short_quote_card: ShortQuote,
  short_verdict_stamp: ShortVerdict,
  short_stock_trace: ShortPrice,
  short_drawdown_chart: ShortFall,
};
