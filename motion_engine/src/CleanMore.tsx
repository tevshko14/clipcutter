import React from 'react';
import { OffthreadVideo, staticFile } from 'remotion';
import { priceFacts, sweep, timeline } from './CleanCharts';
import { Clean, clamp, Data, Full, In, NUM, str, titleSize, useClean } from './cleanKit';

// The bar to clear, your slice, and the receipt. Every difference and percentage is worked out here, never typed in.
const n = (v: unknown) => Number(v) || 0;

/** "$35.1B" as its size, and the same writing for another size: "$1.9B". */
export function figure(v: unknown) {
  const t = str(v), m = t.match(/^([^\d.-]*)(\d[\d,]*(?:\.\d+)?|\.\d+)(.*)$/);
  if (!m) return { value: 0, places: 0, like: (_: number) => t, percent: false };
  const places = (m[2].split('.')[1] || '').length, tail = m[3].trimEnd();
  const like = (x: number, more = 0) => `${m[1]}${x.toLocaleString('en-US', { minimumFractionDigits: places, maximumFractionDigits: places + more })}${tail}`;
  return { value: Number(m[2].replace(/,/g, '')), places, like, percent: tail.trim().startsWith('%') };
}
const SIZE: Record<string, number> = { t: 1e12, b: 1e9, m: 1e6, k: 1e3 };
/** The real size of a figure, so "$950M" and "$1.1B" can stand on one scale. The same reading as amount() in cc_factlock.py. */
export const full = (v: unknown) => { const m = str(v).match(/(\d[\d,]*(?:\.\d+)?|\.\d+)\s*(trillion|billion|million|thousand|[kmbt](?![a-z]))?/i); return m ? Number(m[1].replace(/,/g, '')) * (SIZE[(m[2] || '').toLowerCase().replace('thousand', 'k')[0]] || 1) : 0; };

/** How far the result landed from what was expected, in the result's own units. */
export function gapOf(p: Data) {
  // "$950M" against "$1.4B" is $450M apart: the smaller unit says it exactly.
  const e = full(p.expected), a = full(p.actual), fa = figure(p.actual), fe = figure(p.expected), ua = fa.value ? a / fa.value : 1, ue = fe.value ? e / fe.value : 1, f = ue < ua ? fe : fa, unit = Math.min(ua, ue), off = Math.abs(a - e) / unit;
  const places = ua === ue ? Math.max(fa.places, fe.places) : f.places, size = Number(off.toFixed(places));
  const text = f.percent ? `${off.toLocaleString('en-US', { maximumFractionDigits: places })} ${size === 1 ? 'point' : 'points'}` : f.like(size, places - f.places);
  return { e, a, beat: a > e, level: size === 0, text, word: size === 0 ? 'Right on' : a > e ? 'above' : 'below' };
}

/** A line shows what was expected, then the real number rises and clears it, or stops short.
 *  { title, label, expected, actual, expectedLabel, actualLabel, speech?: { expected, actual } } */
export const CleanBar: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean(), g = gapOf(p), t1 = p.speech?.expected == null ? 0.5 : n(p.speech.expected), t2 = p.speech?.actual == null ? Math.max(1.8, c.d * 0.3) : n(p.speech.actual);
  const base = 930, H = 560, top = Math.max(g.e, g.a) || 1, Y = (v: number) => base - (v / top) * H, rise = sweep(c, t2, 1.5), y = Y(g.a * rise), line = c.go(t1), done = c.go(t2 + 1.35, 0.5), tone = g.beat || g.level ? c.gold : c.red;
  const f = figure(p.actual), shown = rise >= 1 ? str(p.actual) : f.like(Number((f.value * rise).toFixed(f.places))), swap = c.go(t2 + 0.05, 0.35), leave = 1 - c.go(t2 - 0.25, 0.25), who = str(p.expectedLabel) || 'Wall Street expected', result = str(p.actualLabel) || 'Reported', title = str(p.title);
  const ey = Y(g.e), hit = 1 + 0.05 * Math.sin(Math.PI * c.go(t2 + 1.35, 0.5)), Big: React.CSSProperties = { ...NUM, position: 'absolute', left: 0, top: 58, height: 230, display: 'flex', alignItems: 'center' };
  return (
    <Full c={c} title={title} size={titleSize(c, title)} sub={str(p.label)}>
      <div style={{ position: 'absolute', left: 120, top: 400, width: 850, height: 480 }}>
        <div style={{ position: 'absolute', fontSize: 44, fontWeight: 650, color: c.dim, opacity: line * leave }}>{who}</div>
        <div style={{ position: 'absolute', fontSize: 44, fontWeight: 650, color: c.dim, opacity: swap }}>{result}</div>
        <div style={{ ...Big, fontSize: c.fit(str(p.expected), 250, 830), opacity: line * leave }}>{str(p.expected)}</div>
        <div style={{ ...Big, fontSize: c.fit(str(p.actual), 250, 830), opacity: swap, color: done > 0.5 ? tone : c.ink, transform: `scale(${hit})`, transformOrigin: 'left center' }}>{shown}</div>
        <In p={done} style={{ position: 'absolute', top: 320, width: 850, fontSize: 52, fontWeight: 700, letterSpacing: '-0.025em' }}>
          {g.level ? 'Right on what was expected' : <><span style={{ color: tone }}>{g.text} {g.word}</span><span style={{ color: c.soft, fontWeight: 550 }}> what was expected</span></>}
        </In>
      </div>
      <div style={{ position: 'absolute', left: 1060, top: base, width: 740, height: 4, background: c.zero, opacity: c.go(0.2) }} />
      <div style={{ position: 'absolute', left: 1130, top: y, width: 290, height: base - y, background: done > 0.5 ? tone : c.past, borderRadius: '14px 14px 0 0', boxShadow: g.beat ? `0 0 ${90 * done}px ${c.mix(c.gold, 34 * done)}` : undefined }} />
      <div style={{ position: 'absolute', left: 1060, top: ey - 3, width: 740 * line, height: 6, background: c.ink, borderRadius: 3, boxShadow: `0 0 0 5px ${c.bg}` }} />
      <In p={c.go(t1 + 0.3)} y={14} style={{ position: 'absolute', left: 1450, top: ey + 22, width: 350, textAlign: 'right' }}>
        <div style={{ ...NUM, fontSize: 60 }}>{str(p.expected)}</div>
        <div style={{ fontSize: c.fit(who, 36, 350, 500, 0), color: c.dim, marginTop: 8, whiteSpace: 'nowrap' }}>{who}</div>
      </In>
    </Full>
  );
};

/** What the same shares are worth of the company, before and after. */
export function sliceOf(p: Data) {
  const b = full(p.sharesBefore), a = full(p.sharesAfter), pct = full(p.change) / 100, more = b && a ? a > b : !/few|less|down|buy/i.test(str(p.direction));
  const total = b && a ? a / b : more ? 1 + pct : 1 - pct, now = total > 0 ? 1 / total : 1, size = Math.abs(now - 1) * 100, extra = Math.abs(total - 1) * 100;
  const show = (v: number) => `${v.toLocaleString('en-US', { maximumFractionDigits: v < 10 ? 1 : 0 })}%`;
  return { b, a, more: total > 1, now, start: Math.min(1 / 6, 0.42 / now), size: show(size), extra: show(extra) };
}
export const wedge = (r: number, from: number, to: number) => { const at = (f: number) => `${r * Math.sin(f * 2 * Math.PI)} ${-r * Math.cos(f * 2 * Math.PI)}`; return `M0 0L${at(from)}A${r} ${r} 0 ${to - from > 0.5 ? 1 : 0} 1 ${at(to)}Z`; };

/** The pie itself: the slice stands still while the company around it is cut into more, or fewer, pieces. */
export const Pie: React.FC<{ c: Clean; p: Data; r: number; at: number }> = ({ c, p, r, at }) => {
  const s = sliceOf(p), q = sweep(c, at, 1.6), w = s.start * (1 + (s.now - 1) * q), was = s.start, mid = 0.125, a0 = mid - was / 2, lift = r * 0.09, dx = lift * Math.sin(mid * 2 * Math.PI), dy = -lift * Math.cos(mid * 2 * Math.PI), on = c.go(0.2, 0.7);
  return (
    <g opacity={on}>
      <circle r={r} fill={c.mix(c.past, 58, c.bg)} />
      <path d={wedge(r + 4, a0, a0 + Math.max(was, w))} fill={c.bg} />
      <g transform={`translate(${dx} ${dy})`}>
        {s.more ? <path d={wedge(r, a0 + w, a0 + was)} fill={c.red} opacity={0.34 * q} stroke={c.red} strokeWidth="4" strokeDasharray="12 10" /> : null}
        <path d={wedge(r, a0, a0 + w)} fill={c.gold} />
        {s.more ? null : <path d={wedge(r, a0, a0 + was)} fill="none" stroke={c.bg} strokeWidth="5" strokeDasharray="12 10" opacity={q} />}
      </g>
    </g>
  );
};

/** { title, sharesBefore, sharesAfter, change, direction: 'more' | 'fewer', beforeLabel, afterLabel, speech?: { after } } */
export const CleanSlice: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean(), s = sliceOf(p), at = p.speech?.after == null ? Math.max(1.6, c.d * 0.28) : n(p.speech.after), done = c.go(at + 1.3, 0.5), title = str(p.title), tone = s.more ? c.red : c.gold, counts = Boolean(s.b && s.a);
  const row = (when: string, text: string, on: number, y: number, bright: boolean) => (
    <In p={on} style={{ position: 'absolute', top: y, width: 860, display: 'flex', alignItems: 'baseline', gap: 26 }}>
      <span style={{ ...NUM, fontSize: 84, color: bright ? c.ink : c.soft }}>{text}</span><span style={{ fontSize: 40, color: c.dim }}>shares{when ? `, ${when}` : ''}</span>
    </In>
  );
  return (
    <Full c={c} title={title} size={titleSize(c, title)}>
      <div style={{ position: 'absolute', left: 120, top: 300, width: 900, height: 620 }}>
        {counts ? <>{row(str(p.beforeLabel) || 'before', str(p.sharesBefore), c.go(0.5), 0, false)}{row(str(p.afterLabel) || 'now', str(p.sharesAfter), c.go(at), 112, true)}</>
          : <In p={c.go(at)} style={{ fontSize: 64, fontWeight: 700, letterSpacing: '-0.03em' }}>{s.extra} {s.more ? 'more' : 'fewer'} shares</In>}
        <In p={done} style={{ position: 'absolute', top: counts ? 285 : 150 }}>
          <div style={{ fontSize: 44, fontWeight: 650, color: c.dim }}>Each share now owns</div>
          <div style={{ ...NUM, fontSize: 230, color: tone, marginTop: 14 }}>{s.size}</div>
          <div style={{ fontSize: 60, fontWeight: 700, letterSpacing: '-0.03em', marginTop: 8 }}>{s.more ? 'less' : 'more'} of the company</div>
        </In>
      </div>
      <svg width="1920" height="1080" style={{ position: 'absolute', inset: 0 }}><g transform="translate(1400 590)"><Pie c={c} p={p} r={330} at={at} /></g></svg>
      <div style={{ position: 'absolute', left: 1000, top: 980, width: 800, textAlign: 'center', fontSize: 36, color: c.dim, opacity: c.go(0.8) }}>Slice drawn large. Its change in size is exact.</div>
    </Full>
  );
};

/** Something Tevis said in an earlier video, with its date, then what the stock did after.
 *  { quote, saidOn, ticker, companyName, pricePoints, priceDates, clipFile | clipUrl } */
export const CleanReceipt: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean(), id = React.useId().replace(/\W/g, ''), quote = str(p.quote).replace(/^["“]|["”]$/g, ''), file = str(p.clipStageFile), src = file ? staticFile(file) : str(p.clipUrl);
  const f = priceFacts(p), { pts, last, money } = f, { xs } = timeline(p, pts.length), up = f.pct >= 0, tone = up ? c.gold : c.red, name = f.company || f.name;
  const t = Math.min(3.4, Math.max(1.6, c.d * 0.34)), q = sweep(c, t, 1.7), done = c.go(t + 1.6, 0.5), L = 1040, R = 1790, T = 420, B = 790;
  const lo0 = Math.min(...pts), hi0 = Math.max(...pts), pad = (hi0 - lo0 || hi0 * 0.1) * 0.08, X = (d: number) => L + ((d - xs[0]) / (xs[last] - xs[0] || 1)) * (R - L), Y = (v: number) => B - ((v - lo0 + pad) / (hi0 - lo0 + 2 * pad)) * (B - T);
  const path = `M${pts.map((v, i) => `${X(xs[i]).toFixed(1)} ${Y(v).toFixed(1)}`).join('L')}`, size = quote.length > 130 ? 40 : quote.length > 80 ? 46 : 54, title = str(p.title) || `What I said about ${name}, and what it did`;
  if (last < 1) return null;
  return (
    <Full c={c} title={title} size={titleSize(c, title)}>
      <div style={{ position: 'absolute', left: 120, top: src ? 250 : 380, width: 800 }}>
        {src ? <div style={{ position: 'relative', width: 800, height: 450, borderRadius: 16, overflow: 'hidden', opacity: c.go(0.1), marginBottom: 34, background: c.line }}>
          <OffthreadVideo src={src} muted style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
        </div> : <div style={{ fontSize: 230, height: 130, lineHeight: '210px', fontWeight: 800, color: c.gold, opacity: c.go(0.1) }}>“</div>}
        <In p={c.go(0.4)} style={{ fontSize: src ? size : size + 14, fontWeight: 650, letterSpacing: '-0.025em', lineHeight: 1.2, ...clamp(src ? 3 : 6) }}>{src ? `“${quote}”` : quote}</In>
        <In p={c.go(0.7)} style={{ fontSize: 40, color: c.gold, fontWeight: 650, marginTop: 20 }}>Me, {str(p.priceDates?.[0]) || str(p.saidOn)}</In>
      </div>
      <In p={done} y={16} style={{ position: 'absolute', left: L, top: 236, width: 780, display: 'flex', alignItems: 'baseline', gap: 24 }}>
        <span style={{ ...NUM, fontSize: 130, color: Math.abs(f.pct) < 0.05 ? c.ink : tone }}>{Math.abs(f.pct) < 0.05 ? 'Flat' : `${up ? '+' : '−'}${f.amount}`}</span><span style={{ fontSize: 44, color: c.dim }}>since then</span>
      </In>
      <svg width="1920" height="1080" style={{ position: 'absolute', inset: 0 }} fontFamily={c.font}>
        <defs><clipPath id={`${id}w`}><rect x={L - 20} y="0" width={(R - L + 20) * q} height="1080" /></clipPath><linearGradient id={`${id}f`} x1="0" x2="0" y1="0" y2="1"><stop stopColor={tone} stopOpacity=".26" /><stop offset="1" stopColor={tone} stopOpacity="0" /></linearGradient></defs>
        <line x1={L} x2={R} y1={Y(pts[0])} y2={Y(pts[0])} stroke={c.zero} strokeWidth="3" strokeDasharray="10 12" opacity={c.go(t - 0.4)} />
        <g clipPath={`url(#${id}w)`}><path d={`${path}L${R} ${B + 30}L${L} ${B + 30}Z`} fill={`url(#${id}f)`} /><path d={path} fill="none" stroke={tone} strokeWidth="8" strokeLinejoin="round" strokeLinecap="round" /></g>
        <circle cx={L} cy={Y(pts[0])} r="15" fill={c.ink} opacity={c.go(t - 0.4)} /><circle cx={R} cy={Y(pts[last])} r="17" fill={tone} opacity={done} />
      </svg>
      <In p={c.go(t - 0.4)} y={12} style={{ position: 'absolute', left: L - 16, top: B + 50 }}><div style={{ ...NUM, fontSize: 60 }}>{money(pts[0])}</div><div style={{ fontSize: 38, color: c.dim, marginTop: 8 }}>{str(p.priceDates?.[0])}</div></In>
      <In p={done} y={12} style={{ position: 'absolute', left: R - 384, top: B + 50, width: 400, textAlign: 'right' }}><div style={{ ...NUM, fontSize: 60, color: tone }}>{money(pts[last])}</div><div style={{ fontSize: 38, color: c.dim, marginTop: 8 }}>{str(p.priceDates?.[last])}</div></In>
    </Full>
  );
};
