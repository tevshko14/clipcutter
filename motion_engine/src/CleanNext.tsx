import React from 'react';
import { Img, staticFile } from 'remotion';
import { Logo, logoRoom, Clean, Data, Full, In, NUM, Slide, clamp, str, titleSize, useClean } from './cleanKit';

// Designs that move with what he says. The app works the times out from the transcript (cc_speech_sync.py) and saves them in `props.speech`.
// Without them (a preview, or words that weren't found) each design spreads itself over the clip.
const n = (v: unknown) => Number(v) || 0;
const ease = (p: number) => (p < 0.5 ? 4 * p ** 3 : 1 - (2 - 2 * p) ** 3 / 2);
const ramp = (c: Clean, at: number, len: number) => ease(Math.min(1, Math.max(0, (c.s - at) / len)));

/** An exhibit that moves with him: the whole page, then the exact line or bar he is talking about.
 *  props.speech = { focus: [{ at, end?, kind: 'text' | 'number', boxes: [[x, y, w, h], ...] }], imageRatio, lightPage }, boxes as fractions of the image. */
export const ExhibitFocus: React.FC<{ props: Data; title?: string; sub?: string }> = ({ props: p, title, sub }) => {
  const c = useClean(), s = p.speech || {}, hole = `hole${React.useId().replace(/\W/g, '')}`;
  const W = 1920, H = 1080, head = title ? (sub ? 210 : 170) : 0, ratio = n(s.imageRatio) || 16 / 9, file = str(p.stageFile), src = file ? staticFile(file) : str(p.imageUrl);
  const w = Math.min(W - 80, (H - 60 - head) * ratio), h = w / ratio, x0 = (W - w) / 2, y0 = (H - h) / 2;
  const stops = ((Array.isArray(s.focus) ? s.focus : []) as any[]).filter((f: any) => f?.boxes?.length).map((f: any) => {
    const b = f.boxes as number[][], l = Math.min(...b.map((v) => v[0])), t = Math.min(...b.map((v) => v[1]));
    const fw = Math.max(...b.map((v) => v[0] + v[2])) - l, fh = Math.max(...b.map((v) => v[1] + v[3])) - t;
    // A chart keeps enough around the bar to compare it with its neighbours.
    const k = Math.min(f.kind === 'number' ? 1.75 : 1.7, (W * 0.94) / (fw * w), (H * 0.62) / (fh * h));
    return { at: Math.max(0.7, n(f.at) - 0.45), end: n(f.end) || n(f.at) + 1, chart: f.kind === 'number', b, k: Math.max(1, k), cx: x0 + (l + fw / 2) * w, cy: y0 + (t + fh / 2) * h };
  });
  const cam = stops.reduce((v, f) => { const q = ramp(c, f.at, 0.95); return { k: v.k + (f.k - v.k) * q, x: v.x + (f.cx - v.x) * q, y: v.y + (f.cy - v.y) * q }; }, { k: 1 + 0.012 * Math.min(c.s, 4), x: W / 2, y: H / 2 });
  // Never show past the edge of the page once the camera is close enough to fill the frame.
  const hold = (v: number, a: number, len: number, full: number) => (len * cam.k <= full ? a + len / 2 : Math.min(a + len - full / 2 / cam.k, Math.max(a + full / 2 / cam.k, v)));
  const x = hold(cam.x, x0, w, W), y = hold(cam.y, y0, h, H);
  const now = stops.filter((f) => c.s >= f.at).length - 1, dimmed = stops.length ? ramp(c, stops[0].at + 0.25, 0.7) : 0;
  const pad = (f: (typeof stops)[number]) => (f.chart ? [10, 12] : [9, 7]);
  // His headline sits over the whole page, and makes way when the camera moves in.
  const away = stops.length ? ramp(c, stops[0].at, 0.6) : 0, drop = (head / 2) * (1 - away);
  return (
    <Slide c={c} style={{ overflow: 'hidden' }}>
      <div style={{ position: 'absolute', inset: 0, transformOrigin: '0 0', transform: `translate(${W / 2 - x * cam.k}px, ${H / 2 + drop - y * cam.k}px) scale(${cam.k})`, opacity: c.go(0, 0.4) }}>
        {src ? <Img src={src} style={{ position: 'absolute', left: x0, top: y0, width: w, height: h, borderRadius: 10 }} /> : null}
        <svg width={W} height={H} style={{ position: 'absolute', inset: 0, overflow: 'visible' }}>
          <mask id={hole} maskUnits="userSpaceOnUse" x={-W} y={-H} width={3 * W} height={3 * H}>
            <rect x={-W} y={-H} width={3 * W} height={3 * H} fill="#fff" />
            {stops.map((f, i) => f.b.map((b, j) => <rect key={`${i}-${j}`} x={x0 + b[0] * w - pad(f)[0]} y={y0 + b[1] * h - pad(f)[1]} width={b[2] * w + 2 * pad(f)[0]} height={b[3] * h + 2 * pad(f)[1]} rx={7} fill="#000"
              opacity={i === now ? 1 : i < now ? 1 - 0.75 * ramp(c, stops[now].at, 0.6) : 0} />))}
          </mask>
          <rect x={-W} y={-H} width={3 * W} height={3 * H} fill={c.bg} opacity={0.6 * dimmed} mask={`url(#${hole})`} />
        </svg>
        {stops.map((f, i) => {
          const len = f.b.reduce((a, b) => a + b[2], 0), from = f.at + 0.45, dur = Math.min(9, Math.max(0.8, f.end - f.at - 0.3)), old = i < now ? 1 - 0.7 * ramp(c, stops[now].at, 0.6) : 1;
          let done = 0;
          return f.b.map((b, j) => {
            const q = Math.min(1, Math.max(0, ((c.s - from) / dur - done / len) / (b[2] / len))); done += b[2];
            const box: React.CSSProperties = { position: 'absolute', left: x0 + b[0] * w - pad(f)[0], top: y0 + b[1] * h - pad(f)[1], height: b[3] * h + 2 * pad(f)[1], borderRadius: 7, opacity: old };
            const full = b[2] * w + 2 * pad(f)[0];
            if (f.chart) return <div key={`${i}-${j}`} style={{ ...box, width: full, border: `3px solid ${c.gold}`, boxSizing: 'border-box', opacity: old * ramp(c, from, 0.4), transform: `scale(${1.12 - 0.12 * ramp(c, from, 0.4)})`, boxShadow: `0 0 34px ${c.mix(c.gold, 45)}` }} />;
            // Multiply turns white words gold on a dark page, and puts a gold marker behind black words on a light one.
            return <React.Fragment key={`${i}-${j}`}>
              <div style={{ ...box, width: full * q, background: c.gold, mixBlendMode: 'multiply' }} />
              {s.lightPage ? null : <div style={{ ...box, width: full * q, background: c.gold, opacity: 0.17 * old }} />}
            </React.Fragment>;
          });
        })}
      </div>
      {title && away < 1 ? (
        <div style={{ position: 'absolute', left: 120, top: 52, width: 1680, opacity: c.go(0) * (1 - Math.min(1, away * 1.6)) }}>
          <div style={{ fontSize: c.fit(title, 72, 1680, 750, -0.035), fontWeight: 750, letterSpacing: '-0.035em', lineHeight: 1.1, whiteSpace: 'nowrap' }}>{title}</div>
          {sub ? <div style={{ fontSize: 36, color: c.dim, marginTop: 8, ...clamp(1) }}>{sub}</div> : null}
        </div>
      ) : null}
    </Slide>
  );
};

/** Who funds whom, and how it comes back.
 *  { title, turn, hub, hubNote, parties: [{ name, sub, gives, note, planned, returns }], speech?: { at: [], turnAt } } (up to three)
 *  A planned deal is dashed both ways and carries no money, because none has moved. */
export const CleanMoneyFlow: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const said = p.speech || {}, rows = (Array.isArray(p.parties) ? p.parties : []).slice(0, 3), turnAt = said.turnAt == null ? c.d * 0.62 : n(said.turnAt), title = str(p.title);
  const all = rows.map((r: any, i: number) => ({ ...r, at: said.at?.[i] == null ? 0.6 + (i * c.d * 0.5) / rows.length : n(said.at[i]) }));
  const turn = all.some((r) => r.returns) ? str(p.turn) : '';
  const top = 268, H = 720, gap = 26, rh = (H - gap * (all.length - 1)) / Math.max(1, all.length), xa = 560, xb = 1330, turned = turn ? ramp(c, turnAt, 0.5) : 0;
  const box: React.CSSProperties = { position: 'absolute', borderRadius: 18, display: 'flex', flexDirection: 'column', justifyContent: 'center', boxSizing: 'border-box' };
  const lane = (key: string, y: number, from: number, to: number, at: number, color: string, planned: boolean, coin: boolean) => {
    const q = ramp(c, at, 0.8), dir = Math.sign(to - from), end = from + (to - from) * q, L = Math.abs(to - from), live = coin ? 5 : 3;
    return (
      <g key={key} opacity={q > 0 ? 1 : 0}>
        <line x1={from} y1={y} x2={end - dir * 14} y2={y} stroke={color} strokeWidth={6} strokeDasharray={planned ? '16 14' : undefined} strokeLinecap={planned ? 'butt' : 'round'} opacity={0.75} />
        <path d={`M${end - dir * 26},${y - 17} L${end},${y} L${end - dir * 26},${y + 17}`} fill="none" stroke={color} strokeWidth={6} strokeLinecap="round" strokeLinejoin="round" />
        {planned ? null : Array.from({ length: live }, (_, i) => {
          const u = ((((c.s - at - 0.5) * 0.24 - i / live) % 1) + 1) % 1, on = c.s - at - 0.5 > i / live / 0.24, f = Math.min(1, u * 9, (1 - u) * 9), cx = from + dir * (24 + u * (L - 66));
          if (!on || q < 1) return null;
          return coin
            ? <g key={i} opacity={f}><circle cx={cx} cy={y} r={19} fill={c.gold} /><text x={cx} y={y + 10} textAnchor="middle" fontSize={28} fontWeight={800} fill={c.bg} fontFamily={c.font}>$</text></g>
            : <circle key={i} cx={cx} cy={y} r={9} fill={c.ink} opacity={f} />;
        })}
      </g>
    );
  };
  return (
    <Full c={c} title={<span style={{ position: 'relative', display: 'block' }}><span style={{ opacity: 1 - turned }}>{title}</span>{turn ? <span style={{ position: 'absolute', left: 0, top: 0, fontSize: titleSize(c, turn), whiteSpace: 'nowrap', color: c.gold, opacity: turned }}>{turn}</span> : null}</span>} size={titleSize(c, title)}>
      <div style={{ ...box, left: 120, top, width: 430, height: H, padding: 36, alignItems: 'center', textAlign: 'center', opacity: c.go(0.1), background: c.mix(c.gold, 8 + 10 * turned, c.bg), border: `3px solid ${c.mix(c.gold, 45 + 55 * turned, c.bg)}`, boxShadow: `0 0 ${90 * turned}px ${c.mix(c.gold, 26)}` }}>
        {logoRoom(p, p.hub, 120) ? <div style={{ height: 120, marginBottom: 34 }}><Logo p={p} of={p.hub} size={120} gap={0} /></div> : null}
        <div style={{ fontSize: c.fit(str(p.hub), 78, 350), fontWeight: 800, letterSpacing: '-0.04em' }}>{str(p.hub)}</div>
        {p.hubNote ? <div style={{ fontSize: 38, color: c.dim, marginTop: 14, lineHeight: 1.2 }}>{str(p.hubNote)}</div> : null}
      </div>
      <svg width={1920} height={1080} style={{ position: 'absolute', inset: 0 }}>
        {all.map((r: any, i: number) => {
          const y = top + i * (rh + gap) + rh / 2, at = n(r.at);
          return <React.Fragment key={i}>
            {lane(`o${i}`, y - (r.returns ? 22 : 0), xa, xb, at + 0.25, r.planned ? c.dim : c.past, !!r.planned, false)}
            {r.returns ? lane(`b${i}`, y + 58, xb, xa, turnAt + i * 0.3, c.gold, !!r.planned, true) : null}
          </React.Fragment>;
        })}
      </svg>
      {all.map((r: any, i: number) => {
        const t = top + i * (rh + gap), y = t + rh / 2 - (r.returns ? 22 : 0), at = n(r.at), note = str(r.note), label = str(r.gives);
        const noteWidth = note ? 36000 / c.fit(note, 1e6, 1000, 400, 0) + 50 : 0, size = c.fit(label, 54, 690 - noteWidth, 750, -0.03);
        return <React.Fragment key={i}>
          <In p={c.go(at)} y={0} style={{ ...box, left: 1340, top: t, width: 460, height: rh, padding: '0 40px', background: c.mix(c.past, 26, c.bg), border: `3px solid ${c.mix(c.past, 60, c.bg)}` }}>
            <div style={{ fontSize: c.fit(str(r.name), 58, 370 - logoRoom(p, r.name, 74)), fontWeight: 780, letterSpacing: '-0.035em', whiteSpace: 'nowrap' }}><Logo p={p} of={r.name} size={74} />{str(r.name)}</div>
            {r.sub ? <div style={{ fontSize: 36, color: c.soft, marginTop: logoRoom(p, r.name, 74) ? 18 : 6, lineHeight: 1.2, ...clamp(2) }}>{str(r.sub)}</div> : null}
          </In>
          <In p={c.go(at + 0.55)} y={12} style={{ position: 'absolute', left: xa + 24, top: y - 84, width: 720, display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', whiteSpace: 'nowrap' }}>
            <span style={{ fontSize: size, fontWeight: 750, letterSpacing: '-0.03em' }}>{label}</span>
            {note ? <span style={{ fontSize: 36, color: c.dim, paddingRight: 14 }}>{note}</span> : null}
          </In>
        </React.Fragment>;
      })}
    </Full>
  );
};

const money = (v: number) => {
  const [d, u] = v >= 1e12 ? [1e12, 'T'] : v >= 1e9 ? [1e9, 'B'] : v >= 1e6 ? [1e6, 'M'] : [1, ''];
  return `$${(v / (d as number)).toLocaleString('en-US', { maximumFractionDigits: d === 1e6 ? 0 : 2 })}${u}`;
};
/** He rounds out loud ("about $229"). Show his figure when it is close to the sum; the fact lock stops a price more than 2% off. */
const spoken = (k: Case) => (k.said && Math.abs(k.said / k.price - 1) <= 0.02 ? k.said : k.price);
const share = (v: number, cents = false) => `$${v.toLocaleString('en-US', v < 10 || cents ? { minimumFractionDigits: 2, maximumFractionDigits: 2 } : { maximumFractionDigits: 0 })}`;

type Case = { name: string; at: Data; revenue: number; margin: number; multiple: number; profit: number; eps: number; price: number; said: number };
type Key = 'revenue' | 'margin' | 'profit' | 'eps' | 'multiple' | 'price';

/** "$4.8B" as 4.8e9, "15x" as 15. The same reading as amount() in cc_factlock.py. */
const amount = (v: unknown, percent = false): number => {
  if (typeof v === 'number') return percent && Math.abs(v) > 1 ? v / 100 : v;
  const m = str(v).match(/(\d[\d,]*(?:\.\d+)?|\.\d+)\s*(trillion|billion|million|thousand|bn|mm|[kmbt](?![a-z]))?/i);
  if (!m) return 0;
  const u = (m[2] || '').toLowerCase(), unit = u === 'thousand' ? 1e3 : ({ t: 1e12, b: 1e9, m: 1e6, k: 1e3 } as Record<string, number>)[u[0]] || 1;
  return (Number(m[1].replace(/,/g, '')) * unit) / (percent ? 100 : 1);
};

/** The sum behind each case, as price_cases() in cc_factlock.py works it out. */
const readCases = (p: Data, d: number): Case[] => {
  const rows = (Array.isArray(p.cases) ? p.cases : []).slice(0, 3), all = amount(p.shares), len = (d * 0.86) / Math.max(1, rows.length);
  const read = rows.map((k: any) => { const revenue = amount(k.revenue), margin = amount(k.margin, true), profit = revenue * margin, eps = amount(k.eps); return { k, revenue, margin, profit, eps, shares: all || (eps ? profit / eps : 0) }; });
  const known = read.find((r) => r.shares)?.shares || 0;
  return read.map((r, i) => {
    const eps = r.eps || (known ? r.profit / (r.shares || known) : 0), multiple = amount(r.k.multiple), s = i * len;
    const at = p.speech?.at?.[i] || { start: s, revenue: s + len * 0.05, margin: s + len * 0.2, profit: s + len * 0.34, multiple: s + len * 0.5, price: s + len * 0.66 };
    return { name: str(r.k.name), at, revenue: r.revenue, margin: r.margin, multiple, profit: r.profit, eps, price: eps * multiple, said: amount(r.k.price) };
  });
};

/** Revenue x margin x multiple, or earnings a share x multiple, worked out on screen. Profit and price are always calculated, never typed in.
 *  { title, today, shares, cases: [{ name, revenue, margin, eps, multiple, price }], speech?: { at: [{ start, revenue, margin, profit, multiple, price }], endAt } } */
export const CleanPriceMath: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const today = amount(p.today), endAt = p.speech?.endAt == null ? c.d * 0.9 : n(p.speech.endAt), cases = readCases(p, c.d);
  const i = Math.max(0, cases.filter((k) => c.s >= n(k.at.start)).length - 1), cur = cases[i];
  if (!cur) return null;
  const finish = ramp(c, endAt, 0.7);
  // 11.5x shown as 12x would make a sum that doesn't add up, so a decimal or cents he gave stay on screen.
  const tenths = (key: Key, by = 1) => (cases.some((k) => Math.abs(k[key] * by - Math.round(k[key] * by)) >= 0.05) ? 1 : 0), top = Math.max(today, ...cases.map((k) => k.price));
  const cents = top < 100 && [p.today, ...p.cases.map((k: any) => k.price)].some((v) => /\.\d/.test(str(v))), price = (k: Case) => share(spoken(k), cents);
  const margins = tenths('margin', 100), multiples = tenths('multiple');
  // The last case's numbers fade back until he says the new ones, so a half-changed sum is never on screen as fact.
  const term = (key: Key, fmt: (v: number) => string) => {
    const at = n(cur.at[key === 'eps' ? 'profit' : key]), q = c.go(at, 0.55), prev = i ? cases[i - 1][key] : cur[key] * 0.6;
    const fade = i ? 1 - 0.8 * ramp(c, n(cur.at.start), 0.35) : 0;
    return { text: fmt(q > 0 ? prev + (cur[key] - prev) * q : prev), on: Math.max(q, fade), lit: q };
  };
  const rev = term('revenue', (v) => money(cases.some((k) => k.revenue === v) ? v : Math.round(v / 1e8) * 1e8 || v)), mar = term('margin', (v) => `${(v * 100).toFixed(margins)}%`), pro = term('profit', money), eps = term('eps', (v) => share(v, v < 100)), mul = term('multiple', (v) => `${v.toFixed(multiples)}×`), res = term('price', (v) => { const k = cases.find((x) => x.price === v); return k ? price(k) : share(v, cents); });
  const tone = (k: Case) => (k.price < today * 0.99 ? c.red : c.gold), shown = c.s >= n(cur.at.price) || !i ? cur : cases[i - 1];
  const whole = cur.profit > 0; // otherwise he starts from earnings per share
  const cols = whole ? [{ t: rev, l: 'Revenue', x: 120, w: 345 }, { t: mar, l: 'Profit margin', x: 590, w: 330 }, { t: mul, l: 'Times earnings', x: 1020, w: 300 }]
    : [{ t: eps, l: 'Earnings a share', x: 300, w: 420 }, { t: mul, l: 'Times earnings', x: 890, w: 380 }];
  const max = Math.max(1, top) * 1.08, X = (v: number) => 120 + (v / max) * 1680, sy = 880;
  const sign = (t: string, x: number, on: number) => <div style={{ position: 'absolute', left: x - 50, top: 368, width: 100, textAlign: 'center', fontSize: 84, fontWeight: 500, color: c.dim, opacity: on, lineHeight: 1 }}>{t}</div>;
  // One label for each price: cases that come to the same price share it, and labels side by side never touch.
  const wide = (t: string, size: number, weight: number) => (size * 1000) / c.fit(t, 1e6, 1000, weight, 0);
  const spots = [...cases].sort((a, b) => a.price - b.price).reduce<Case[][]>((all, k) => { const g = all.find((o) => price(o[0]) === price(k)); if (g) g.push(k); else all.push([k]); return all; }, []).map((g) => {
    const said = [...g].sort((a, b) => n(a.at.price) - n(b.at.price)), pct = Math.round((g[0].price / today - 1) * 100);
    const change = !today ? '' : price(g[0]) === share(today, cents) ? 'same as today' : pct ? `${pct < 0 ? '−' : '+'}${Math.abs(pct)}%` : 'about the same';
    const names = said.map((k, j) => { const text = `${j ? (j === said.length - 1 ? ' and ' : ', ') : ''}${k.name}`; return { text, w: wide(text, 38, 500), on: c.go(n(k.at.price) + 1, 0.4) }; });
    const head = wide(price(g[0]), 58, 800) + (change ? 16 + wide(change, 38, 700) : 0), w = Math.min(1680, Math.max(head, names.reduce((sum, k) => sum + k.w, 0)) + 12);
    return { k: said[0], names, change, head, w, x: X(g[0].price), left: 0 };
  });
  let edge = 120;
  spots.forEach((g) => { g.left = Math.max(edge, g.x - g.w / 2); edge = g.left + g.w + 44; });
  edge = 1800;
  [...spots].reverse().forEach((g) => { g.left = Math.max(120, Math.min(g.left, edge - g.w)); edge = g.left - 44; });
  return (
    <Full c={c} title={str(p.title)} size={titleSize(c, str(p.title))}>
      <div style={{ position: 'absolute', left: 120, top: 226, display: 'flex', gap: 18 }}>
        {cases.map((k, j) => { const on = j === i ? 1 - finish : 0; return <div key={j} style={{ fontSize: 36, fontWeight: 700, padding: '9px 26px', borderRadius: 40, color: on > 0.5 ? c.bg : c.soft, background: c.mix(tone(k), 100 * on, c.mix(c.past, 22, c.bg)), opacity: c.go(0.1) }}>{k.name}</div>; })}
      </div>
      <div style={{ opacity: 1 - 0.55 * finish }}>
        {cols.map((k) => <div key={k.l} style={{ position: 'absolute', left: k.x, top: 344, width: k.w, textAlign: 'center' }}>
          <div style={{ ...NUM, fontSize: c.fit(k.t.text, 138, k.w), height: 138, display: 'flex', alignItems: 'center', justifyContent: 'center', opacity: k.t.on, transform: `scale(${1 + 0.2 * k.t.lit * (1 - k.t.lit)})` }}>{k.t.text}</div>
          <div style={{ fontSize: 36, color: c.dim, marginTop: 10, opacity: Math.max(0.35, k.t.on) }}>{k.l}</div>
        </div>)}
        {whole ? sign('×', 540, mar.on) : null}{sign('×', whole ? 970 : 805, mul.on)}{sign('=', 1370, res.on)}
        <div style={{ position: 'absolute', left: 1420, top: 326, width: 400, textAlign: 'center' }}>
          <div style={{ ...NUM, fontSize: c.fit(res.text, 190, 390), height: 174, display: 'flex', alignItems: 'center', justifyContent: 'center', color: tone(shown), opacity: res.on, transform: `scale(${1 + 0.2 * res.lit * (1 - res.lit)})` }}>{res.text}</div>
          <div style={{ fontSize: 36, color: c.dim, marginTop: -8, opacity: Math.max(0.35, res.on) }}>a share</div>
        </div>
        <div style={{ position: 'absolute', left: 150, top: 572, width: 740, opacity: whole ? pro.on : 0 }}>
          <div style={{ height: 22, border: `3px solid ${c.zero}`, borderTop: 'none', borderRadius: '0 0 12px 12px' }} />
          <div style={{ fontSize: 42, fontWeight: 700, textAlign: 'center', marginTop: 14, letterSpacing: '-0.02em' }}>{pro.text} profit<span style={{ color: c.dim, fontWeight: 500 }}> = {eps.text} a share</span></div>
        </div>
      </div>
      <div style={{ position: 'absolute', left: 120, top: sy, width: 1680, height: 6, borderRadius: 3, background: c.line, opacity: c.go(0.3) }} />
      {cases.map((k, j) => {
        const q = ramp(c, n(k.at.price) + 0.35, 0.8), a = X(today), b = X(k.price);
        if (q <= 0) return null;
        return <React.Fragment key={j}>
          <div style={{ position: 'absolute', opacity: today ? 1 : 0, left: Math.min(a, a + (b - a) * q), top: sy, width: Math.abs(b - a) * q, height: 6, background: tone(k) }} />
          <div style={{ position: 'absolute', left: b - 17, top: sy - 14, width: 34, height: 34, borderRadius: 17, background: tone(k), opacity: c.go(n(k.at.price) + 1, 0.3), boxShadow: `0 0 0 9px ${c.mix(tone(k), 22)}` }} />
        </React.Fragment>;
      })}
      {spots.map((g) => {
        const near = (w: number) => Math.min(g.left + g.w - w, Math.max(g.left, g.x - w / 2)), line = g.names.reduce((sum, k) => sum + k.w * k.on, 0);
        return <In key={g.k.name} p={g.names[0].on} y={-14} style={{ position: 'absolute', left: 0, top: sy + 34, whiteSpace: 'nowrap' }}>
          <div style={{ position: 'absolute', left: near(g.head), display: 'flex', alignItems: 'baseline', gap: 16 }}>
            <span style={{ ...NUM, fontSize: 58, color: tone(g.k), lineHeight: 1.05 }}>{price(g.k)}</span>{g.change ? <b style={{ fontSize: 38 }}>{g.change}</b> : null}
          </div>
          <div style={{ position: 'absolute', left: near(line), top: 66, fontSize: 38, color: c.soft, whiteSpace: 'pre' }}>{g.names.map((k) => <span key={k.text} style={{ opacity: k.on }}>{k.text}</span>)}</div>
        </In>;
      })}
      {today ? <In p={c.go(0.5)} y={-12} style={{ position: 'absolute', left: X(today) - 160, top: sy - 92, width: 320, textAlign: 'center' }}>
        <div style={{ fontSize: 38, fontWeight: 700 }}>{share(today, cents)} <span style={{ color: c.dim, fontWeight: 500 }}>today</span></div>
        <div style={{ width: 6, height: 52, borderRadius: 3, background: c.ink, margin: '6px auto 0' }} />
      </In> : null}
    </Full>
  );
};
