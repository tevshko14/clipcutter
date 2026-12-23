import React from 'react';
import { calmCase } from './chartScale';
import { clamp, Data, Full, In, NUM, Slide, str, titleSize, useClean } from './cleanKit';
import { COUNTRIES, STATES } from './mapOutlines';

type Point = [number, number];
type Shape = { name: string; state: boolean; rings: Point[][]; box: [number, number, number, number]; mid: Point; mainBox: [number, number, number, number] };
type Outline = { arcs: number[][]; shapes: [string, number[][]][] };

const boxOf = (pts: Point[]): [number, number, number, number] => pts.reduce((b, [x, y]) => [Math.min(b[0], x), Math.min(b[1], y), Math.max(b[2], x), Math.max(b[3], y)], [999, 999, -999, -999] as [number, number, number, number]);

function decode(o: Outline, state: boolean): Shape[] {
  const arcs = o.arcs.map((a) => { const out: Point[] = []; for (let i = 0, x = 0, y = 0; i < a.length; i += 2) { x += a[i]; y += a[i + 1]; out.push([x / 100, y / 100]); } return out; });
  return o.shapes.map(([name, rings]) => {
    const drawn = rings.map((r) => r.flatMap((i, k) => { const a = i < 0 ? [...arcs[~i]].reverse() : arcs[i]; return k ? a.slice(1) : a; }));
    // The middle of the largest piece, for its name.
    let main = drawn[0], most = -1, mid: Point = [0, 0];
    drawn.forEach((r) => {
      let area = 0, x = 0, y = 0;
      r.forEach(([x1, y1], i) => { const [x2, y2] = r[(i + 1) % r.length], k = x1 * y2 - x2 * y1; area += k; x += (x1 + x2) * k; y += (y1 + y2) * k; });
      if (Math.abs(area) > most) { most = Math.abs(area); main = r; mid = [x / (3 * area || 1), y / (3 * area || 1)]; }
    });
    return { name, state, rings: drawn, box: boxOf(drawn.flat()), mid, mainBox: boxOf(main) };
  });
}
let shapes: Shape[] | null = null;
const world = () => (shapes ||= [...decode(COUNTRIES, false), ...decode(STATES, true)]);

const holds = (s: Shape, [x, y]: Point) => {
  if (x < s.box[0] || x > s.box[2] || y < s.box[1] || y > s.box[3]) return false;
  let inside = false;
  s.rings.forEach((r) => r.forEach(([x1, y1], i) => { const [x2, y2] = r[i ? i - 1 : r.length - 1]; if (y1 > y !== y2 > y && x < ((x2 - x1) * (y - y1)) / (y2 - y1) + x1) inside = !inside; }));
  return inside;
};

/** Equal-area view centred on one place, so nothing nearby is stretched. */
function lens([lon0, lat0]: Point) {
  const r = Math.PI / 180, s0 = Math.sin(lat0 * r), c0 = Math.cos(lat0 * r);
  return ([lon, lat]: Point): [number, number, number] => {
    const s = Math.sin(lat * r), c = Math.cos(lat * r), d = (lon - lon0) * r, cos = s0 * s + c0 * c * Math.cos(d), k = Math.sqrt(2 / Math.max(0.02, 1 + cos));
    return [k * c * Math.sin(d), -k * (c0 * s - s0 * c * Math.cos(d)), cos];
  };
}

// The land fades out behind the title and the list of places.
const FADE = 'linear-gradient(180deg, transparent 17%, #000 34%), linear-gradient(270deg, transparent 38%, rgba(0,0,0,0.2) 43%, #000 56%)';
export const CleanMap: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const all = world(), title = str(p.title) || calmCase(p.kicker, p);
  const stops = (Array.isArray(p.stops) ? p.stops : []).filter((s: any) => s && str(s.name) && Number.isFinite(Number(s.lat)) && Number.isFinite(Number(s.lon))).slice(0, 4);
  const at: Point[] = stops.map((s: any) => [Number(s.lon), Number(s.lat)]);

  const plan = React.useMemo(() => {
    if (!at.length) return null;
    // A place on the coast can fall just outside the simplified outline, so look a little around it too.
    const near = (q: Point) => { for (const d of [0, 0.15, 0.4, 0.8]) for (let a = 0; a < (d ? 8 : 1); a++) { const s = all.find((x) => holds(x, [q[0] + d * Math.cos((a * Math.PI) / 4), q[1] + d * Math.sin((a * Math.PI) / 4)])); if (s) return s; } return undefined; };
    const lit = [...new Set(at.map(near).filter(Boolean))] as Shape[];
    const pins = boxOf(at), pinSpan = Math.max(pins[2] - pins[0], pins[3] - pins[1]);
    // Frame the places, plus the state or country around them unless that is vast.
    const frame = lit.reduce((b, s) => (Math.max(s.mainBox[2] - s.mainBox[0], s.mainBox[3] - s.mainBox[1]) < 26 && pinSpan < 40 ? boxOf([[b[0], b[1]], [b[2], b[3]], [s.mainBox[0], s.mainBox[1]], [s.mainBox[2], s.mainBox[3]]]) : b), pins);
    // Places far apart are centred on the globe, so Idaho and Taiwan meet across the Pacific.
    const far = pinSpan >= 40, rad = Math.PI / 180, sum = at.reduce((v, [lon, lat]) => [v[0] + Math.cos(lat * rad) * Math.cos(lon * rad), v[1] + Math.cos(lat * rad) * Math.sin(lon * rad), v[2] + Math.sin(lat * rad)], [0, 0, 0]);
    const middle: Point = far ? [Math.atan2(sum[1], sum[0]) / rad, Math.atan2(sum[2], Math.hypot(sum[0], sum[1])) / rad] : [(frame[0] + frame[2]) / 2, (frame[1] + frame[3]) / 2], see = lens(middle);
    const edge: Point[] = Array.from({ length: 9 }, (_, i) => [frame[0] + ((i % 3) * (frame[2] - frame[0])) / 2, frame[1] + (Math.floor(i / 3) * (frame[3] - frame[1])) / 2]);
    const spots = boxOf((far ? at : edge).map((q) => see(q).slice(0, 2) as Point)), w = spots[2] - spots[0], h = spots[3] - spots[1], off: Point = [(spots[0] + spots[2]) / 2, (spots[1] + spots[3]) / 2];
    const zoom = Math.min((far ? 640 : 760) / Math.max(w, 0.11), 520 / Math.max(h, 0.08));
    const flat = all.map((s) => ({ s, on: lit.includes(s), mid: see(s.mid), rings: s.rings.map((r) => r.map(see)) }));
    return { see, zoom, flat, off };
  }, [JSON.stringify(at)]);
  if (!plan) return <Full c={c} title={title} size={titleSize(c, title)} sub={str(p.subtitle)}>{null}</Full>;

  // Starts wide, then flies in and keeps creeping closer.
  const fly = Math.min(1, Math.max(0, (c.s - 0.3) / 2)), ease = fly * fly * (3 - 2 * fly), wide = Math.min(1, 760 / plan.zoom + 0.12);
  const zoom = plan.zoom * Math.exp(Math.log(wide) * (1 - ease)) * (1 + (0.03 * c.s) / c.d), X = (x: number) => 590 + (x - plan.off[0]) * zoom, Y = (y: number) => 660 + (y - plan.off[1]) * zoom;
  const land = c.mix(c.past, 34, c.bg), line = c.mix(c.past, 70, c.bg), path = (rings: number[][][]) => rings.map((r) => `M${r.map((q) => `${X(q[0]).toFixed(1)} ${Y(q[1]).toFixed(1)}`).join('L')}Z`).join('');
  const seen = plan.flat.filter(({ rings }) => rings.some((r) => { let l = 1e9, t = 1e9, rt = -1e9, b = -1e9; for (const q of r) { if (q[2] < -0.2) return false; const x = X(q[0]), y = Y(q[1]); l = Math.min(l, x); rt = Math.max(rt, x); t = Math.min(t, y); b = Math.max(b, y); } return rt > -40 && l < 1960 && b > -40 && t < 1120; }))
    .map((f) => ({ ...f, rings: f.rings.filter((r) => r.every((q) => q[2] > -0.2)) }));
  const step = Math.min(1.7, Math.max(0.6, (c.d - 3.4) / stops.length)), when = (i: number) => 1.9 + i * step, glow = c.go(1.7, 0.8);
  const spot = at.map((q) => { const v = plan.see(q); return [X(v[0]), Y(v[1])]; });
  const routes = (Array.isArray(p.routes) ? p.routes : []).filter((r: any) => at[Number(r?.from)] && at[Number(r?.to)] && Number(r.from) !== Number(r.to));
  // Names of the places in view, where there is room for them and no pin on top.
  const taken: number[][] = [];
  const names = [...seen].sort((q, r) => Number(r.on) - Number(q.on)).filter(({ s, mid }) => {
    const x = X(mid[0]), y = Y(mid[1]), wide = ((s.mainBox[2] - s.mainBox[0]) * Math.PI * Math.cos((s.mid[1] * Math.PI) / 180) * plan.zoom) / 180, long = s.name.length * 17;
    const free = x - long / 2 > 60 && x + long / 2 < 1090 && y > 350 && y < 1030 && wide > long * 1.05 && !spot.some(([q, r]) => Math.abs(q - x) < 50 + long / 2 && Math.abs(r - y) < 62) && !taken.some(([q, r, l]) => Math.abs(q - x) < (l + long) / 2 + 24 && Math.abs(r - y) < 44);
    if (free) taken.push([x, y, long]);
    return free;
  });
  const room = Math.min(235, 680 / stops.length);
  return (
    <Slide c={c}>
      <svg width="1920" height="1080" style={{ position: 'absolute', inset: 0, opacity: c.go(0, 0.5), maskImage: FADE, WebkitMaskImage: FADE, maskComposite: 'intersect', WebkitMaskComposite: 'source-in' }} fontFamily={c.font}>
        <g strokeLinejoin="round">
          {seen.filter((f) => !f.on).map(({ s, rings }) => <path key={`${s.state}${s.name}`} d={path(rings)} fill={land} stroke={line} strokeWidth="2" />)}
          {seen.filter((f) => f.on).map(({ s, rings }) => <path key={`${s.state}${s.name}`} d={path(rings)} fill={c.mix(c.mix(c.gold, 46, c.bg), 100 * glow, land)} stroke={c.mix(c.gold, 100 * glow, line)} strokeWidth={2 + 3 * glow} />)}
        </g>
        {names.map(({ s, mid, on }) => <text key={s.name} x={X(mid[0])} y={Y(mid[1]) + 11} textAnchor="middle" fontSize={on ? 40 : 36} letterSpacing={on ? 0 : '-0.035em'} fontWeight={on ? 700 : 550} fill={on ? c.ink : c.dim} opacity={(on ? 1 : 0.8) * c.go(1.9, 0.6)}>{s.name}</text>)}
        {routes.map((r: any, i: number) => {
          const [x1, y1] = spot[Number(r.from)], [x2, y2] = spot[Number(r.to)], q = c.go(when(Math.max(Number(r.from), Number(r.to))) - 0.3, 0.9), far = Math.hypot(x2 - x1, y2 - y1);
          return <path key={i} d={`M${x1} ${y1}Q${(x1 + x2) / 2 - (y2 - y1) * 0.24} ${(y1 + y2) / 2 + (x2 - x1) * 0.24 - (Math.abs(x2 - x1) > Math.abs(y2 - y1) ? far * 0.3 : 0)} ${x2} ${y2}`} fill="none" stroke={c.gold} strokeWidth="7" strokeLinecap="round" pathLength={1} strokeDasharray="1" strokeDashoffset={1 - q} opacity={q > 0.01 ? 1 : 0} />;
        })}
        {spot.map(([x, y], i) => {
          const on = c.go(when(i), 0.45), beat = ((c.s - when(i)) % 1.8) / 1.8, alone = stops.length === 1;
          return (
            <g key={i} opacity={on} transform={`translate(${x} ${y - 60 * (1 - on)})`}>
              {c.s > when(i) ? <circle r={24 + 62 * beat} fill="none" stroke={c.gold} strokeWidth="5" opacity={0.75 * (1 - beat)} /> : null}
              <circle r={alone ? 21 : 29} fill={c.gold} stroke={c.bg} strokeWidth="7" />
              {alone ? null : <text y="13" fontSize="37" fontWeight="800" textAnchor="middle" fill={c.bg}>{i + 1}</text>}
            </g>
          );
        })}
      </svg>
      <In p={c.go(0)} style={{ position: 'absolute', left: 120, top: 96, width: 1680 }}>
        <div style={{ fontSize: titleSize(c, title), fontWeight: 750, letterSpacing: '-0.035em', wordSpacing: '0.05em', lineHeight: 1.04 }}>{title}</div>
        {str(p.subtitle) ? <div style={{ fontSize: 38, color: c.dim, marginTop: 18, letterSpacing: '-0.01em', ...clamp(1) }}>{str(p.subtitle)}</div> : null}
      </In>
      {stops.map((s: any, i: number) => {
        const metric = str(s.metric), number = /\d/.test(metric), alone = stops.length === 1;
        return (
          <In key={i} p={c.go(when(i) + 0.1)} style={{ position: 'absolute', left: 1200, top: (alone ? 480 : 660 - (stops.length * room) / 2) + i * room, width: 620 }}>
            <div style={{ display: 'flex', gap: 24 }}>
              {alone ? null : <div style={{ ...NUM, fontSize: 56, color: c.gold }}>{i + 1}</div>}
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: 52, fontWeight: 750, letterSpacing: '-0.03em', wordSpacing: '0.05em', lineHeight: 1.1, ...clamp(2) }}>{str(s.name)}</div>
                {metric ? <div style={number && stops.length < 3 ? { ...NUM, fontSize: c.fit(metric, alone ? 168 : 100, alone ? 610 : 520), color: c.gold, marginTop: 16 } : { fontSize: 42, fontWeight: 700, color: c.gold, marginTop: 6 }}>{number ? metric : calmCase(metric, p)}</div> : null}
                {str(s.detail) && stops.length < 4 ? <div style={{ fontSize: 38, color: c.dim, lineHeight: 1.22, marginTop: 12, ...clamp(2) }}>{str(s.detail)}</div> : null}
              </div>
            </div>
          </In>
        );
      })}
    </Slide>
  );
};
