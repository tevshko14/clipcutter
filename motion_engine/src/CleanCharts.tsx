import React from 'react';
import { calmCase, readAmount, roundTicks, sameUnit, splitPoint } from './chartScale';
import { CleanBars, CleanCompare } from './CleanLook';
import { Logo, logoRoom, Beside, clamp, Clean, Data, Full, In, loss, minus, NUM, sideOf, str, titleSize, useClean } from './cleanKit';

const SPAN: Record<string, [string, string, string]> = {
  '1M': ['in a month', 'past month', 'one-month high'], '3M': ['in three months', 'past 3 months', 'three-month high'], '6M': ['in six months', 'past 6 months', 'six-month high'],
  YTD: ['this year', 'this year so far', 'high this year'], '1Y': ['in a year', 'past 12 months', 'one-year high'], '2Y': ['in two years', 'past 2 years', 'two-year high'], '5Y': ['in five years', 'past 5 years', 'five-year high'],
};
const MONTH = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const pointsOf = (p: Data): number[] => (Array.isArray(p.pricePoints) ? p.pricePoints : []).map(Number);

/** What a price chart says about its series: names, money and change. */
export function priceFacts(p: Data) {
  const pts = pointsOf(p), last = pts.length - 1;
  const cur = str(p.currency).toUpperCase(), sign = !cur || cur === 'USD' ? '$' : `${cur} `;
  const raw = str(p.ticker).replace(/^\$/, '').toUpperCase(), coin = /-USD$/.test(raw), index = raw[0] === '^';
  const company = str(p.companyName), name = index && company ? company.replace(/ Index$/i, '') : raw.replace(/-USD$/, '').replace(/^\^/, '');
  const lead = index ? '' : sign;
  const money = (v: number) => `${lead}${v.toLocaleString('en-US', v >= 1000 ? { maximumFractionDigits: 0 } : { minimumFractionDigits: 2, maximumFractionDigits: v < 1 ? 4 : 2 })}`;
  const short = (v: number) => `${lead}${v >= 10000 ? `${v / 1000}K` : v.toLocaleString('en-US')}`;
  const pct = 100 * (pts[last] / pts[0] - 1), size = Math.abs(pct);
  const amount = `${size.toLocaleString('en-US', { maximumFractionDigits: size >= 100 ? 0 : 1 })}%`;
  const spans = SPAN[str(p.timeframe).toUpperCase()] || ['', str(p.timeframe), 'high'];
  return { pts, last, name, company: company || name, kind: coin || index ? 'price' : 'share price', money, short, pct, amount, spans };
}

/** Where each point sits in time. Even steps when the dates are missing or out of order. */
export function timeline(p: Data, n: number) {
  const parsed: number[] = Array.isArray(p.priceDates) && p.priceDates.length === n ? p.priceDates.map((d: string) => Date.parse(`${str(d)} 12:00 UTC`)) : [];
  const dated = parsed.length > 1 && parsed.every((d, i) => Number.isFinite(d) && (!i || d > parsed[i - 1]));
  return { dated, xs: dated ? parsed : Array.from({ length: n }, (_, i) => i) };
}

type Box = { L: number; R: number; T: number; B: number };

/** The part of a line drawn so far, and its moving end. */
export function drawn(vals: number[], xs: number[], q: number, X: (d: number) => number, Y: (v: number) => number) {
  const last = vals.length - 1, now = xs[0] + q * (xs[last] - xs[0]);
  let i = 0;
  while (i < last - 1 && xs[i + 1] <= now) i++;
  const v = q >= 1 ? vals[last] : vals[i] + (vals[i + 1] - vals[i]) * Math.min(1, (now - xs[i]) / (xs[i + 1] - xs[i]));
  const x = X(now), y = Y(v);
  return { v, x, y, path: `M${vals.slice(0, i + 1).map((n, j) => `${X(xs[j])} ${Y(n)}`).join('L')}L${x} ${y}` };
}
export const sweep = (c: Clean, at: number, len: number) => { const q = Math.min(1, Math.max(0, (c.s - at) / len)); return q * q * (3 - 2 * q); };

export function dateTicks(p: Data, xs: number[], dated: boolean, box: Box, X: (d: number) => number, endsOnly = false) {
  const last = xs.length - 1, out: { x: number; text: string }[] = [];
  if (dated) {
    // The full date at each end, months in between.
    out.push({ x: box.L, text: str(p.priceDates[0]) }, { x: box.R, text: str(p.priceDates[last]) });
    const from = new Date(xs[0]), months = (xs[last] - xs[0]) / 2.63e9, every = months > 30 ? 12 : months > 8 ? 3 : months > 4 ? 2 : 1;
    for (let k = 1; !endsOnly && months > 1.5 && k < 80; k++) {
      const d = Date.UTC(from.getUTCFullYear(), from.getUTCMonth() + k, 1), m = new Date(d).getUTCMonth();
      if (d > xs[last]) break;
      if (X(d) < box.L + 210 || X(d) > box.R - 210) continue;
      if (every === 12 ? m === 0 : m % every === (every === 3 ? 2 : 0)) out.push({ x: X(d), text: every === 12 ? String(new Date(d).getUTCFullYear()) : MONTH[m] });
    }
  } else if (Array.isArray(p.dateLabels)) {
    p.dateLabels.forEach((t: string, k: number, all: string[]) => { if (!endsOnly || !k || k === all.length - 1) out.push({ x: box.L + (k / Math.max(1, all.length - 1)) * (box.R - box.L), text: str(t) }); });
  }
  return out;
}

export const CleanPrice: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const id = React.useId().replace(/\W/g, '');
  const f = priceFacts(p), { pts, last, name, money } = f, { dated, xs } = timeline(p, pts.length);
  const flat = Math.abs(f.pct) < 0.5, dir = f.pct < 0 ? 'down' : 'up';
  const plain = `${name} is ${flat ? 'flat' : `${dir} ${f.amount}`} ${f.spans[0]}`.trim();
  const sub = [`${f.company} ${f.kind}${f.spans[1] ? `, ${f.spans[1]}` : ''}`, str(p.priceSource)].filter(Boolean).join('  ·  ');
  const box = { L: 250, R: 1560, T: 350, B: 930 }, { L, R, T, B } = box;
  const lo0 = Math.min(...pts), hi0 = Math.max(...pts), pad = (hi0 - lo0 || hi0 * 0.1) * 0.12, lo = Math.max(0, lo0 - pad), hi = hi0 + pad;
  const X = (d: number) => L + ((d - xs[0]) / (xs[last] - xs[0])) * (R - L), Y = (v: number) => B - ((v - lo) / (hi - lo)) * (B - T);
  const draw = Math.max(2.5, Math.min(8, c.d - 3)), { v, x, y, path } = drawn(pts, xs, sweep(c, 0.6, draw), X, Y);
  const done = c.go(0.6 + draw, 0.5), topX = X(xs[pts.indexOf(hi0)]);
  const topShown = topX < R - 330 ? Math.min(1, Math.max(0, (x - topX) / 60)) : 0;
  const tag = c.fit(money(hi0).length > money(pts[last]).length ? money(hi0) : money(pts[last]), 98, 285);
  return (
    <Full c={c} size={titleSize(c, plain, logoRoom(p, name, 96))} sub={sub}
      title={<><Logo p={p} of={name} size={96} />{name} is {flat ? 'flat' : <>{dir} <span style={{ color: f.pct < 0 ? c.red : c.gold }}>{f.amount}</span></>} {f.spans[0]}</>}>
      <svg width="1920" height="1080" style={{ position: 'absolute', inset: 0 }} fontFamily={c.font}>
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={c.gold} stopOpacity=".28" /><stop offset="1" stopColor={c.gold} stopOpacity="0" /></linearGradient>
        </defs>
        {roundTicks(lo, hi).map((g) => (
          <g key={g} opacity={c.go(0.2)}>
            <line x1={L} x2={R} y1={Y(g)} y2={Y(g)} stroke={c.line} strokeWidth="2" />
            <text x={L - 24} y={Y(g) + 12} fill={c.dim} fontSize="36" textAnchor="end">{f.short(g)}</text>
          </g>
        ))}
        {dateTicks(p, xs, dated, box, X).map((m, k) => <text key={k} x={m.x} y="1000" fill={c.dim} fontSize="36" textAnchor="middle" opacity={c.go(0.3)}>{m.text}</text>)}
        <path d={`${path}L${x} ${B}L${L} ${B}Z`} fill={`url(#${id})`} />
        <path d={path} fill="none" stroke={c.gold} strokeWidth="8" strokeLinejoin="round" strokeLinecap="round" />
        <g opacity={topShown}>
          <circle cx={topX} cy={Y(hi0)} r="11" fill={c.ink} />
          <text x={topX + 4} y={Y(hi0) - 30} fill={c.ink} fontSize="40" fontWeight="650">High {money(hi0)}</text>
        </g>
        <circle cx={x} cy={y} r={15 + 5 * done} fill={c.gold} stroke={c.bg} strokeWidth="5" />
      </svg>
      <div style={{ ...NUM, position: 'absolute', left: x + 34, top: y - (tag * (0.74 + 0.26 * done)) / 2, fontSize: tag * (0.74 + 0.26 * done) }}>{money(v)}</div>
    </Full>
  );
};

/** How far below its high the price has been. */
export const CleanDrawdown: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const id = React.useId().replace(/\W/g, '');
  const f = priceFacts(p), { pts, last, name } = f, { dated, xs } = timeline(p, pts.length);
  let high = 0;
  const down = pts.map((v) => { high = Math.max(high, v); return 100 * (v / high - 1); });
  const now = Math.abs(down[last]), show = (v: number) => (Math.abs(v) < 0.05 ? '0%' : `−${Math.abs(v).toFixed(1)}%`), at = now < 0.5;
  const span = f.spans[2], plain = at ? `${name} is at its ${span}` : `${name} is ${now.toFixed(1)}% below its ${span}`;
  const box = { L: 250, R: 1560, T: 330, B: 920 }, { L, R, T, B } = box, low = Math.min(...down, -4) * 1.14;
  const X = (d: number) => L + ((d - xs[0]) / (xs[last] - xs[0])) * (R - L), Y = (v: number) => T + (v / low) * (B - T);
  const draw = Math.max(2.5, Math.min(8, c.d - 3)), { v, x, y, path } = drawn(down, xs, sweep(c, 0.6, draw), X, Y);
  const num = c.fit(show(Math.min(...down)), 92, 285), done = c.go(0.6 + draw, 0.5), worst = down.indexOf(Math.min(...down)), wx = X(xs[worst]);
  const wShown = wx < R - 260 && Math.abs(down[worst] - down[last]) > 1.5 ? Math.min(1, Math.max(0, (x - wx) / 60)) : 0;
  return (
    <Full c={c} size={titleSize(c, plain, logoRoom(p, name, 96))} sub={[`${f.company}, ${f.money(pts[last])} now, ${f.money(Math.max(...pts))} at the high`, str(p.priceSource)].filter(Boolean).join('  ·  ')}
      title={at ? <><Logo p={p} of={name} size={96} />{plain}</> : <><Logo p={p} of={name} size={96} />{name} is <span style={{ color: c.red }}>{now.toFixed(1)}%</span> below its {span}</>}>
      <svg width="1920" height="1080" style={{ position: 'absolute', inset: 0 }} fontFamily={c.font}>
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={c.red} stopOpacity=".05" /><stop offset="1" stopColor={c.red} stopOpacity=".38" /></linearGradient>
        </defs>
        {roundTicks(low, 0).map((g) => (
          <g key={g} opacity={c.go(0.2)}>
            <line x1={L} x2={R} y1={Y(g)} y2={Y(g)} stroke={g ? c.line : c.zero} strokeWidth={g ? 2 : 4} />
            <text x={L - 24} y={Y(g) + 12} fill={c.dim} fontSize="36" textAnchor="end">{g ? `−${Math.abs(g)}%` : 'High'}</text>
          </g>
        ))}
        {dateTicks(p, xs, dated, box, X).map((m, k) => <text key={k} x={m.x} y="1000" fill={c.dim} fontSize="36" textAnchor="middle" opacity={c.go(0.3)}>{m.text}</text>)}
        <path d={`${path}L${x} ${T}L${L} ${T}Z`} fill={`url(#${id})`} />
        <path d={path} fill="none" stroke={c.red} strokeWidth="8" strokeLinejoin="round" strokeLinecap="round" />
        <g opacity={wShown}>
          <circle cx={wx} cy={Y(down[worst])} r="11" fill={c.ink} />
          <text x={Math.max(L + 130, wx)} y={Y(down[worst]) + 54} fill={c.ink} fontSize="40" fontWeight="650" textAnchor="middle">Low {show(down[worst])}</text>
        </g>
        <circle cx={x} cy={y} r={15 + 5 * done} fill={c.red} stroke={c.bg} strokeWidth="5" />
      </svg>
      <div style={{ ...NUM, position: 'absolute', left: x + 34, top: y - (num * (0.74 + 0.26 * done)) / 2, fontSize: num * (0.74 + 0.26 * done) }}>{show(v)}</div>
    </Full>
  );
};

/** A small price line beside Tevis. */
export const CleanChartBeside: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const id = React.useId().replace(/\W/g, '');
  const f = priceFacts(p), { pts, last } = f, { dated, xs } = timeline(p, pts.length), down = f.pct < 0;
  const box = { L: 8, R: 602, T: 12, B: 238 }, lo = Math.min(...pts), hi = Math.max(...pts);
  const X = (d: number) => box.L + ((d - xs[0]) / (xs[last] - xs[0])) * (box.R - box.L), Y = (v: number) => box.B - ((v - lo) / (hi - lo || 1)) * (box.B - box.T);
  const draw = Math.max(2, Math.min(5, c.d - 3)), { v, x, y, path } = drawn(pts, xs, sweep(c, 0.7, draw), X, Y);
  const title = str(p.headline) || `${f.name} ${f.spans[1]}`, change = `${down ? 'Down' : 'Up'} ${f.amount} ${f.spans[0]}`.trim();
  const ends = dateTicks(p, xs, dated, box, X, true).sort((a, b) => a.x - b.x), widest = [f.money(lo), f.money(hi), f.money(pts[last])].sort((a, b) => b.length - a.length)[0];
  return (
    <Beside c={c} side={sideOf(p, 'left')} top={100}>
      <In p={c.go(0.1)} style={{ fontSize: 50, fontWeight: 750, letterSpacing: '-0.03em', wordSpacing: '0.05em', lineHeight: 1.1, ...clamp(2) }}>{title}</In>
      <In p={c.go(0.4)}><div style={{ ...NUM, fontSize: c.fit(widest, 128, 600), marginTop: 28, marginLeft: -4, color: down ? c.red : c.gold }}>{f.money(v)}</div></In>
      <In p={c.go(0.7)} style={{ fontSize: 40, fontWeight: 650, marginTop: 18 }}><Logo p={p} of={f.name} size={60} />{f.name}: {change.charAt(0).toLowerCase() + change.slice(1)}</In>
      <svg width="620" height="296" viewBox="0 0 620 296" style={{ display: 'block', marginTop: 24, overflow: 'visible' }} fontFamily={c.font}>
        <defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={down ? c.red : c.gold} stopOpacity=".34" /><stop offset="1" stopColor={down ? c.red : c.gold} stopOpacity="0" /></linearGradient></defs>
        <path d={`${path}L${x} ${box.B}L${box.L} ${box.B}Z`} fill={`url(#${id})`} />
        <path d={path} fill="none" stroke={down ? c.red : c.gold} strokeWidth="7" strokeLinejoin="round" strokeLinecap="round" />
        <circle cx={x} cy={y} r="13" fill={down ? c.red : c.gold} />
        {ends.length ? [ends[0], ends[ends.length - 1]].map((m, i) => <text key={i} x={i ? 606 : 4} y="286" fill={c.soft} fontSize="36" textAnchor={i ? 'end' : 'start'} opacity={c.go(0.4)}>{m.text}</text>) : null}
      </svg>
      {str(p.callout) ? <In p={c.go(Math.min(c.d - 1.5, 0.9 + draw))} style={{ fontSize: 38, color: c.soft, lineHeight: 1.2, marginTop: 18, ...clamp(2) }}>{str(p.callout)}</In> : null}
    </Beside>
  );
};

/** The price and its chart in one panel, with the events that go with it. Only events with a real date are pinned to the line. */
export const CleanCatalysts: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const id = React.useId().replace(/\W/g, '');
  const f = priceFacts(p), { pts, last } = f, { dated, xs } = timeline(p, pts.length);
  const items = (Array.isArray(p.catalysts) ? p.catalysts : []).filter((x: any) => x && str(x.title)).slice(0, 4);
  const title = str(p.headline) || str(p.rightTitle) || f.company, down = f.pct < 0, tone = down ? c.red : c.gold;
  const box = { L: 180, R: 980, T: 560, B: dated || (Array.isArray(p.dateLabels) && p.dateLabels.length) ? 850 : 900 }, lo = Math.min(...pts), hi = Math.max(...pts);
  const X = (d: number) => box.L + ((d - xs[0]) / (xs[last] - xs[0])) * (box.R - box.L), Y = (v: number) => box.B - ((v - lo) / (hi - lo || 1)) * (box.B - box.T);
  const { v, x, y, path } = drawn(pts, xs, sweep(c, 0.5, Math.max(2, Math.min(4, c.d - 3))), X, Y), panel = c.go(0.1, 0.6);
  const step = Math.min(1.4, Math.max(0.5, (c.d - 2.5) / Math.max(1, items.length))), room = 690 / Math.max(2, items.length), many = items.length > 3;
  const ends = dateTicks(p, xs, dated, box, X, true), widest = [f.money(lo), f.money(hi), f.money(pts[last])].sort((q, r) => r.length - q.length)[0];
  return (
    <Full c={c} title={title} size={titleSize(c, title)}>
      <div style={{ position: 'absolute', left: 120, top: 270, width: 920, height: 690, borderRadius: 24, background: c.mix(c.past, 15, c.bg), opacity: panel }} />
      <In p={c.go(0.25)} style={{ position: 'absolute', left: 180, top: 308, width: 800 }}>
        <div style={{ fontSize: c.fit(`${f.company} ${f.kind}`, 40, 800, 600, -0.01), fontWeight: 600, color: c.dim, whiteSpace: 'nowrap' }}>{f.company} {f.kind}</div>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 34, marginTop: 14 }}>
          <div style={{ ...NUM, fontSize: c.fit(widest, 136, 540) }}>{f.money(v)}</div>
          <div style={{ fontSize: 50, fontWeight: 750, letterSpacing: '-0.03em', color: tone, whiteSpace: 'nowrap', opacity: c.go(0.8) }}>{down ? '−' : '+'}{f.amount}</div>
        </div>
      </In>
      <svg width="1920" height="1080" style={{ position: 'absolute', inset: 0 }} fontFamily={c.font} opacity={panel}>
        <defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={tone} stopOpacity=".34" /><stop offset="1" stopColor={tone} stopOpacity="0" /></linearGradient></defs>
        {[0, 1, 2, 3].map((k) => <line key={k} x1={box.L} x2={box.R} y1={box.T + (k * (box.B - box.T)) / 3} y2={box.T + (k * (box.B - box.T)) / 3} stroke={c.line} strokeWidth="2" />)}
        <path d={`${path}L${x} ${box.B}L${box.L} ${box.B}Z`} fill={`url(#${id})`} />
        <path d={path} fill="none" stroke={tone} strokeWidth="8" strokeLinejoin="round" strokeLinecap="round" />
        <circle cx={x} cy={y} r="28" fill={tone} opacity=".25" /><circle cx={x} cy={y} r="14" fill={tone} />
        {ends.length ? [ends[0], ends[ends.length - 1]].map((m, i) => <text key={i} x={i ? box.R : box.L} y="918" fill={c.dim} fontSize="36" textAnchor={i ? 'end' : 'start'}>{m.text}</text>) : null}
        {items.map((e: any, i: number) => {
          const k = dated && str(e.date) ? p.priceDates.indexOf(str(e.date)) : -1;
          return k < 0 ? null : <g key={i} opacity={c.go(0.6 + i * step)}><circle cx={X(xs[k])} cy={Y(pts[k])} r="26" fill={c.gold} /><text x={X(xs[k])} y={Y(pts[k]) + 13} fill={c.bg} fontSize="36" fontWeight="800" textAnchor="middle">{i + 1}</text></g>;
        })}
      </svg>
      {items.map((e: any, i: number) => (
        <In key={i} p={c.go(0.6 + i * step)} style={{ position: 'absolute', left: 1110, top: 270 + i * room, width: 690, height: room, borderTop: `3px solid ${c.zero}`, paddingTop: many ? 18 : 30 }}>
          <div style={{ ...NUM, position: 'absolute', left: 0, fontSize: many ? 52 : 64, color: c.gold }}>{i + 1}</div>
          <div style={{ marginLeft: 82 }}>
            <div style={{ fontSize: many ? 44 : 54, fontWeight: 750, letterSpacing: '-0.03em', wordSpacing: '0.05em', lineHeight: 1.1, ...clamp(2) }}>{str(e.title)}</div>
            {str(e.subtitle) ? <div style={{ fontSize: 38, color: c.dim, lineHeight: 1.22, marginTop: 10, ...clamp(many ? 1 : 2) }}>{str(e.subtitle)}</div> : null}
          </div>
        </In>
      ))}
    </Full>
  );
};

/** A company's revenue or profit against its share price, from filings and real closes (cc_figures.py). Both start at zero on the same day. */
export const CleanFigures: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const pts = pointsOf(p), { dated, xs } = timeline(p, pts.length), title = str(p.figuresTitle) || str(p.title);
  const told = p.business.map((b: any) => ({ x: Date.parse(`${str(b.date)} 12:00 UTC`), v: Number(b.value) }));
  const bx = told.map((b: any) => b.x), last = xs.length - 1, change = (vals: number[]) => vals.map((v) => 100 * (v / vals[0] - 1));
  const lines = [{ v: change(told.map((b: any) => b.v)), xs: [xs[0], ...bx.slice(1)], name: str(p.businessName), color: c.gold, ink: c.gold }, { v: change(pts), xs, name: str(p.priceName), color: c.past, ink: c.ink }];
  const all = lines.flatMap((l) => l.v), lo = Math.min(0, ...all), hi = Math.max(0, ...all), pad = (hi - lo || 10) * 0.08;
  const box = { L: 250, R: 1400, T: 350, B: 930 }, X = (d: number) => box.L + ((d - xs[0]) / (xs[last] - xs[0])) * (box.R - box.L), Y = (v: number) => box.B - ((v - lo + pad) / (hi - lo + 2 * pad)) * (box.B - box.T);
  const pc = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(0)}%`, long = Math.max(2.5, Math.min(7, c.d - 3)), now = xs[0] + sweep(c, 0.6, long) * (xs[last] - xs[0]);
  const ends = lines.map((l) => Y(l.v[l.v.length - 1])), top = ends[0] <= ends[1] ? 0 : 1, gap = 190, spread = Math.max(0, gap - Math.abs(ends[0] - ends[1])) / 2;
  return (
    <Full c={c} title={title} size={titleSize(c, title)} sub={str(p.figuresSub)}>
      <svg width="1920" height="1080" style={{ position: 'absolute', inset: 0 }} fontFamily={c.font}>
        {roundTicks(lo - pad, hi + pad).map((g) => <g key={g} opacity={c.go(0.2)}><line x1={box.L} x2={box.R} y1={Y(g)} y2={Y(g)} stroke={g ? c.line : c.zero} strokeWidth={g ? 2 : 4} /><text x={box.L - 24} y={Y(g) + 12} fill={c.dim} fontSize="36" textAnchor="end">{pc(g)}</text></g>)}
        {dateTicks(p, xs, dated, box, X).map((m, k) => <text key={k} x={m.x} y="1000" fill={c.dim} fontSize="36" textAnchor="middle" opacity={c.go(0.3)}>{m.text}</text>)}
        {[1, 0].map((i) => { const l = lines[i], end = l.xs[l.xs.length - 1], d = drawn(l.v, l.xs, Math.min(1, Math.max(0, (now - l.xs[0]) / (end - l.xs[0]))), X, Y); return (
          <g key={i}>
            <path d={d.path} fill="none" stroke={l.color} strokeWidth="8" strokeLinejoin="round" strokeLinecap="round" />
            {i === 0 && l.xs.map((x, k) => (k && x <= now ? <circle key={k} cx={X(x)} cy={Y(l.v[k])} r="10" fill={l.color} /> : null))}
            <circle cx={d.x} cy={d.y} r="15" fill={l.color} />
          </g>
        ); })}
      </svg>
      {lines.map((l, i) => (
        <In key={i} p={c.go(Math.min(c.d - 1.6, 0.6 + long + i * 0.4))} style={{ position: 'absolute', left: box.R + 50, width: 440, top: ends[i] + (i === top ? -spread : spread) - 80 }}>
          <div style={{ ...NUM, fontSize: 92, color: l.ink }}>{pc(l.v[l.v.length - 1])}</div>
          <div style={{ fontSize: 38, color: c.soft, lineHeight: 1.15, marginTop: 6, ...clamp(2) }}>{l.name}</div>
        </In>
      ))}
    </Full>
  );
};

/** Two things pulling apart: real lines or bars when there are figures, otherwise the gap in words. No invented curves. */
export const CleanGap: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const rows = (Array.isArray(p.observations) ? p.observations : []).map((r: any) => ({ period: str(r?.period), a: Number(r?.a), b: Number(r?.b) })).filter((r: any) => r.period && r.a > 0 && r.b > 0);
  const names = [str(p.topSeries), str(p.bottomSeries)], title = str(p.title) || calmCase(p.pill, p);
  if (Array.isArray(p.business) && p.business.length >= 3 && pointsOf(p).length >= 2) return <CleanFigures props={p} />;
  if (rows.length >= 2) {
    const lines = [rows.map((r: any) => 100 * (r.a / rows[0].a - 1)), rows.map((r: any) => 100 * (r.b / rows[0].b - 1))], xs = rows.map((_: any, i: number) => i), last = rows.length - 1;
    const lo = Math.min(0, ...lines[0], ...lines[1]), hi = Math.max(0, ...lines[0], ...lines[1]), pad = (hi - lo || 10) * 0.08;
    const box = { L: 250, R: 1420, T: 350, B: 930 }, X = (i: number) => box.L + (i / last) * (box.R - box.L), Y = (v: number) => box.B - ((v - lo + pad) / (hi - lo + 2 * pad)) * (box.B - box.T);
    const pc = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(Math.abs(v) >= 100 ? 0 : 1)}%`, q = sweep(c, 0.6, Math.max(2.5, Math.min(7, c.d - 3)));
    const ends = lines.map((l) => Y(l[last])), mid = (ends[0] + ends[1]) / 2, apart = Math.abs(ends[0] - ends[1]) < 170;
    return (
      <Full c={c} title={title} size={titleSize(c, title)} sub={str(p.subtitle) || `Change since ${rows[0].period}`}>
        <svg width="1920" height="1080" style={{ position: 'absolute', inset: 0 }} fontFamily={c.font}>
          {roundTicks(lo - pad, hi + pad).map((g) => <g key={g} opacity={c.go(0.2)}><line x1={box.L} x2={box.R} y1={Y(g)} y2={Y(g)} stroke={g ? c.line : c.zero} strokeWidth={g ? 2 : 4} /><text x={box.L - 24} y={Y(g) + 12} fill={c.dim} fontSize="36" textAnchor="end">{pc(g).replace('.0%', '%')}</text></g>)}
          {rows.map((r: any, i: number) => (i === 0 || i === last || rows.length <= 6 ? <text key={i} x={X(i)} y="1000" fill={c.dim} fontSize="36" textAnchor="middle" opacity={c.go(0.3)}>{r.period}</text> : null))}
          {lines.map((l, i) => { const d = drawn(l, xs, q, X, Y); return <g key={i}><path d={d.path} fill="none" stroke={i ? c.past : c.gold} strokeWidth="8" strokeLinejoin="round" strokeLinecap="round" /><circle cx={d.x} cy={d.y} r="15" fill={i ? c.past : c.gold} /></g>; })}
        </svg>
        {lines.map((l, i) => (
          <In key={i} p={c.go(Math.min(c.d - 1.6, 3.4 + i * 0.4))} style={{ position: 'absolute', left: box.R + 40, width: 400, top: (apart ? mid + (ends[i] <= ends[1 - i] && (i === 0 || ends[0] !== ends[1]) ? -170 : 10) : ends[i] - 80) }}>
            <div style={{ ...NUM, fontSize: 84, color: i ? c.ink : c.gold }}>{pc(l[last])}</div>
            <div style={{ fontSize: 36, color: c.soft, lineHeight: 1.15, marginTop: 6, ...clamp(2) }}>{names[i]}</div>
          </In>
        ))}
      </Full>
    );
  }
  const read = names.map((n) => { const [head, inside] = splitPoint(n), a = readAmount(inside); return a && a.value > 0 ? { head, inside, a } : null; });
  if (read[0] && read[1] && sameUnit(read[0].a, read[1].a)) {
    return <CleanCompare props={{ ...p, pill: '', title, leftTitle: read[0].head, leftValue: read[0].inside, leftBullets: [], rightTitle: read[1].head, rightValue: read[1].inside, rightBullets: [calmCase(p.gapTitle, p)] }} />;
  }
  const gap = calmCase(p.gapTitle, p), size = c.fit(gap, 104, 1480), grow = c.go(1.6, 0.9);
  const line = (text: string, top: number, at: number, main: boolean) => (
    <In p={c.go(at)} style={{ position: 'absolute', left: 120, top, width: 1680, display: 'flex', alignItems: 'center', gap: 34 }}>
      <div style={{ width: 28, height: 28, borderRadius: 14, flexShrink: 0, background: main ? c.gold : c.past }} />
      <div style={{ fontSize: c.fit(text, 66, 1600, 750, -0.03), fontWeight: 750, letterSpacing: '-0.03em', wordSpacing: '0.05em', whiteSpace: 'nowrap' }}>{text}</div>
    </In>
  );
  return (
    <Full c={c} title={title} size={titleSize(c, title)} sub={str(p.subtitle)}>
      {line(names[0], 345, 0.5, true)}
      <div style={{ position: 'absolute', left: 132, top: 440, width: 4, height: 390 * grow, background: c.zero }} />
      <In p={c.go(2)} style={{ position: 'absolute', left: 210, top: 505, width: 1560 }}>
        <div style={{ fontSize: size, fontWeight: 800, letterSpacing: '-0.04em', wordSpacing: '0.08em', lineHeight: 1.05, color: c.gold, whiteSpace: 'nowrap' }}>{gap}</div>
        <div style={{ fontSize: 44, color: c.soft, lineHeight: 1.25, marginTop: 22, ...clamp(2) }}>{str(p.gapSub)}</div>
      </In>
      {line(names[1], 850, 1.1, false)}
    </Full>
  );
};

/** Start, what was added or taken away, and the result. Falls back to plain bars when the steps don't add up. */
export const CleanBridge: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const steps = (Array.isArray(p.steps) ? p.steps : []).filter((x: any) => x && str(x.label)).slice(0, 6).map((x: any) => ({ label: str(x.label), v: Number(x.value) || 0, shown: minus(str(x.display) || str(x.value)), kind: str(x.kind) }));
  const n = steps.length, title = str(p.title) || calmCase(p.kicker, p), sub = str(p.summaryNote);
  const middle = steps.slice(1, -1), moves = middle.map((x: any) => (x.kind === 'sub' && x.v > 0 && steps[n - 1].v < steps[0].v ? -x.v : x.v));
  const sum = n ? steps[0].v + moves.reduce((a: number, v: number) => a + v, 0) : 0;
  const pct = steps.filter((x: any) => x.shown.includes('%')).length, mixed = pct > 0 && pct < n, most = Math.max(...steps.map((x: any) => x.v));
  const adds = !mixed && n >= 3 && steps[0].v > 0 && steps[n - 1].kind === 'total' && !middle.some((x: any) => x.kind === 'total') && Math.abs(sum - steps[n - 1].v) <= Math.abs(steps[n - 1].v) * 0.02 + 1e-9;
  if (!adds) return <CleanBars props={{ title, subtitle: sub, list: mixed, bars: steps.map((x: any, i: number) => ({ label: x.label, value: x.v, display: x.shown, highlight: mixed ? i === n - 1 : x.v === most })) }} />;
  let run = steps[0].v;
  const spans = steps.map((x: any, i: number) => { if (!i || i === n - 1) return [0, x.v]; const from = run; run += moves[i - 1]; return [from, run]; });
  const hi = Math.max(...spans.flat()), lo = Math.min(0, ...spans.flat()), TOP = 430, BOTTOM = lo < 0 ? 840 : 950, Y = (v: number) => BOTTOM - ((v - lo) / (hi - lo)) * (BOTTOM - TOP);
  const gap = 60, w = Math.min(440, (1680 - gap * (n - 1)) / n), x0 = 120 + (1680 - w * n - gap * (n - 1)) / 2, step = Math.min(1.5, Math.max(0.4, (c.d - 3) / n));
  const size = Math.min(92, ...steps.map((x: any) => c.fit(x.shown, 92, w)));
  return (
    <Full c={c} title={title} size={titleSize(c, title)} sub={sub}>
      <div style={{ position: 'absolute', left: 120, top: Y(0), width: 1680 * c.go(0.3, 0.7), height: 4, background: c.zero }} />
      {steps.map((x: any, i: number) => {
        const [a, b] = spans[i], top = Y(Math.max(a, b)), h = Math.max(8, Math.abs(Y(a) - Y(b))), at = 0.6 + i * step, grown = c.go(at, 0.9), left = x0 + i * (w + gap), falls = b < a, end = i === n - 1;
        return (
          <div key={i}>
            {i ? <div style={{ position: 'absolute', left: left - gap, width: gap, top: Y(end ? b : a) - 1, height: 3, background: c.zero, opacity: c.go(at) }} /> : null}
            <div style={{ position: 'absolute', left, width: w, top: falls || (i && !end) ? top : top + h * (1 - grown), height: h * grown, borderRadius: 8, background: end ? c.gold : falls ? c.red : i ? c.gold : c.past, opacity: i && !end && !falls ? 0.72 : 1 }} />
            <div style={{ ...NUM, position: 'absolute', left, width: w, top: top - size - 18, textAlign: 'center', fontSize: size, opacity: c.go(at + 0.3) }}>{x.shown}</div>
            <div style={{ position: 'absolute', left: left - 26, width: w + 52, top: 978, textAlign: 'center', whiteSpace: 'nowrap', fontWeight: 600, fontSize: c.fit(x.label, 40, w + 50, 600, 0), color: end ? c.ink : c.dim, opacity: c.go(at) }}>{x.label}</div>
          </div>
        );
      })}
    </Full>
  );
};

export const CleanPortfolio: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const rows = (Array.isArray(p.slices) ? p.slices : []).filter((x: any) => x && str(x.label)).slice(0, 5).map((x: any) => ({ label: str(x.label), v: Math.max(0, Number(x.weight) || 0), note: str(x.note) }));
  const title = str(p.title) || calmCase(p.kicker, p), most = Math.max(1, ...rows.map((r: any) => r.v)), room = Math.min(230, 680 / Math.max(1, rows.length));
  return (
    <Full c={c} title={title} size={titleSize(c, title)} sub={calmCase(p.actionBadge, p)}>
      {rows.map((r: any, i: number) => {
        const at = 0.6 + i * Math.min(1.2, (c.d - 2.5) / rows.length), w = Math.max(r.v ? 12 : 0, (900 * r.v) / most) * c.go(at + 0.2, 0.9);
        return (
          <div key={i} style={{ position: 'absolute', left: 120, top: 330 + i * room, width: 1680, height: room }}>
            <In p={c.go(at)} style={{ position: 'absolute', left: 0, top: 0, width: 570 }}>
              <div style={{ fontSize: c.fit(r.label, 50, 560 - logoRoom(p, r.label, 56), 700, -0.03), fontWeight: 700, letterSpacing: '-0.025em', whiteSpace: 'nowrap' }}><Logo p={p} of={r.label} size={56} />{r.label}</div>
              {r.note ? <div style={{ fontSize: 36, color: c.dim, marginTop: 6, ...clamp(1) }}>{r.note}</div> : null}
            </In>
            <div style={{ position: 'absolute', left: 600, top: 2, height: Math.min(110, room - 50), width: w, borderRadius: 10, background: i ? c.past : c.gold }} />
            <div style={{ ...NUM, position: 'absolute', left: 600 + w + (r.v ? 26 : 0), top: 2 + (Math.min(110, room - 50) - 88) / 2, fontSize: 88, opacity: c.go(at + 0.5) }}>{Math.round(r.v * 10) / 10}%</div>
          </div>
        );
      })}
    </Full>
  );
};

export const CleanEarnings: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const rows = (Array.isArray(p.metrics) ? p.metrics : []).filter((x: any) => x && str(x.actual)).slice(0, 4).map((x: any) => {
    const actual = minus(calmCase(x.actual, p)), est = str(x.estimate), a = readAmount(actual), b = readAmount(est), delta = minus(str(x.delta)), bad = str(x.status) === 'miss';
    const versus = b && sameUnit(a, b) ? `${est} expected` : '';
    return { label: str(x.label), actual, versus, delta: /\d/.test(delta) && delta.replace(/\s/g, '') !== actual.replace(/\s/g, '') ? delta : '', bad };
  });
  const when = [str(p.ticker).replace(/^\$/, ''), str(p.quarter)].filter(Boolean).join(' '), title = str(p.headlineNote) || when, n = Math.max(1, rows.length), w = (1680 - 70 * (n - 1)) / n;
  const size = Math.min(210, ...rows.map((r: any) => c.fit(r.actual, 210, w - 45)));
  return (
    <Full c={c} title={title === when ? <><Logo p={p} of={p.ticker} size={96} />{title}</> : title} size={titleSize(c, title, title === when ? logoRoom(p, p.ticker, 96) : 0)}
      sub={title === when ? '' : <><Logo p={p} of={p.ticker} size={48} />{when}</>}>
      {rows.map((r: any, i: number) => {
        const at = 0.5 + i * Math.min(1.4, (c.d - 2.5) / n);
        return (
          <div key={i} style={{ position: 'absolute', left: 120 + i * (w + 70), top: 420, width: w }}>
            {i ? <div style={{ position: 'absolute', left: -36, top: 0, width: 2, height: 440 * c.go(at, 0.8), background: c.zero }} /> : null}
            <In p={c.go(at)} style={{ fontSize: 46, fontWeight: 600, color: c.dim, ...clamp(1) }}>{r.label}</In>
            <In p={c.go(at + 0.2)}><div style={{ ...NUM, fontSize: size, height: 220, lineHeight: '220px', marginLeft: -size * 0.03, color: r.bad ? c.red : c.gold }}>{r.actual}</div></In>
            {r.delta ? <In p={c.go(at + 0.7)} style={{ fontSize: 54, fontWeight: 720, letterSpacing: '-0.03em' }}>{r.delta}</In> : null}
            {r.versus ? <In p={c.go(at + 0.9)} style={{ fontSize: 40, color: c.dim, marginTop: 10 }}>{r.versus}</In> : null}
          </div>
        );
      })}
    </Full>
  );
};

export const CleanScenarios: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const rows = (Array.isArray(p.scenarios) ? p.scenarios : []).filter((x: any) => x && str(x.target)).slice(0, 4), n = Math.max(1, rows.length), w = (1680 - 80 * (n - 1)) / n;
  const title = str(p.title) || calmCase(p.kicker, p), sub = [str(p.currentPrice) ? `${str(p.currentPrice)} now` : '', calmCase(p.horizon, p)].filter(Boolean).join('  ·  ');
  const size = Math.min(200, ...rows.map((r: any) => c.fit(str(r.target), 200, w - 10))), main = rows.some((r: any) => r.highlight) ? -1 : Math.floor((n - 1) / 2);
  return (
    <Full c={c} title={title} size={titleSize(c, title)} sub={sub}>
      {rows.map((r: any, i: number) => {
        const at = 0.5 + i * Math.min(1.4, (c.d - 2.5) / n), up = minus(str(r.upside)), key = r.highlight || i === main;
        return (
          <div key={i} style={{ position: 'absolute', left: 120 + i * (w + 80), top: 370, width: w }}>
            <div style={{ height: 12, borderRadius: 6, width: w * c.go(at, 0.8), background: key ? c.gold : c.past }} />
            <In p={c.go(at)} style={{ fontSize: 46, fontWeight: 650, marginTop: 34, color: key ? c.ink : c.dim, ...clamp(1) }}>{calmCase(r.tier, p)}</In>
            <In p={c.go(at + 0.2)}><div style={{ ...NUM, fontSize: size, height: 216, lineHeight: '216px', marginLeft: -size * 0.03, color: key ? c.gold : c.ink }}>{str(r.target)}</div></In>
            {up ? <In p={c.go(at + 0.6)} style={{ fontSize: 58, fontWeight: 750, letterSpacing: '-0.03em', color: loss(up) ? c.red : c.ink, ...clamp(1) }}>{up}</In> : null}
            {str(r.assumption) ? <In p={c.go(at + 0.8)} style={{ fontSize: 38, color: c.dim, lineHeight: 1.25, marginTop: 14, ...clamp(3) }}>{str(r.assumption)}</In> : null}
          </div>
        );
      })}
    </Full>
  );
};

export const CleanTable: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const cols = (Array.isArray(p.columns) ? p.columns : []).map(str).slice(0, 5), rows = (Array.isArray(p.rows) ? p.rows : []).filter((r: any) => r && (str(r.name) || str(r.ticker))).slice(0, 6);
  const title = str(p.title) || calmCase(p.kicker, p), first = 500, w = (1680 - first) / Math.max(1, cols.length), room = Math.min(150, 560 / Math.max(1, rows.length));
  const size = Math.min(58, ...rows.flatMap((r: any) => cols.map((_, k) => c.fit(str(r.values?.[k]), 58, w - 24, 750, -0.03))));
  return (
    <Full c={c} title={title} size={titleSize(c, title)} sub={str(p.footerNote)}>
      {cols.map((t, k) => <In key={k} p={c.go(0.3)} style={{ position: 'absolute', left: 120 + first + k * w, width: w, top: 330, textAlign: 'right', fontSize: c.fit(t, 40, w - 24, 600, 0), fontWeight: 600, color: c.dim, whiteSpace: 'nowrap' }}>{t}</In>)}
      {rows.map((r: any, i: number) => {
        const at = 0.6 + i * Math.min(0.9, (c.d - 2.5) / rows.length);
        return (
          <In key={i} p={c.go(at)} style={{ position: 'absolute', left: 120, top: 405 + i * room, width: 1680, height: room, borderTop: `2px solid ${c.zero}`, color: r.highlight ? c.gold : c.ink }}>
            <div style={{ position: 'absolute', left: 0, top: 0, width: first - 20, lineHeight: `${room}px`, fontSize: c.fit(str(r.name) || str(r.ticker), 54, first - 30 - logoRoom(p, str(r.name) || str(r.ticker), 74), 720, -0.03), fontWeight: 720, letterSpacing: '-0.025em', whiteSpace: 'nowrap' }}><Logo p={p} of={str(r.name) || str(r.ticker)} size={74} />{str(r.name) || str(r.ticker)}</div>
            {cols.map((_, k) => <div key={k} style={{ position: 'absolute', left: first + k * w, width: w, top: 0, lineHeight: `${room}px`, textAlign: 'right', fontSize: size, fontWeight: 750, letterSpacing: '-0.03em', fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>{minus(str(r.values?.[k]))}</div>)}
          </In>
        );
      })}
    </Full>
  );
};
