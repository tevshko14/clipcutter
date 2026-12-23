import React from 'react';
import { Img, staticFile } from 'remotion';
import { calmCase, leadingAmount } from './chartScale';
import { CleanLowerThird } from './CleanLook';
import { Logo, logoRoom, Beside, bulletsOf, clamp, Clean, Data, Full, In, loss, minus, NUM, sideOf, str, Slide as Page, titleSize, useClean } from './cleanKit';
import { ExhibitFocus } from './CleanNext';

const BIG: React.CSSProperties = { fontWeight: 780, letterSpacing: '-0.035em', wordSpacing: '0.06em', lineHeight: 1.08 };
/** Splits `text` around `part`, ignoring case. */
const around = (text: string, part: string): [string, string, string] | null => {
  const i = part ? text.toLowerCase().indexOf(part.toLowerCase()) : -1;
  return i < 0 ? null : [text.slice(0, i), text.slice(i, i + part.length), text.slice(i + part.length)];
};
/** Text size that fills a wide block without running past `room` lines. */
const blockSize = (c: Clean, text: string, max: number, min: number, width: number, height: number) => {
  for (let size = max; size > min; size -= 4) {
    const wide = (size / c.fit(text, 1e6, 1000, 780, -0.035)) * 1000;
    if (Math.ceil((wide * 1.09) / width) * size * 1.14 <= height) return size;
  }
  return min;
};

/** Tevis's own chart or screenshot, as large as it can be. */
export const CleanExhibit: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const raw = str(p.headline || p.caption), title = /^(key data|fiscal\.?ai (data|chart)|visual) exhibit$/i.test(raw) ? '' : raw;
  // Older plans saved a cut-off transcript line or an editing note here.
  const line = str(p.subline), sub = /…$/.test(line) || /^[a-z]/.test(line) || /^user-supplied/i.test(line) ? '' : line;
  const pill = str(p.sourcePill), source = /exhibit|fiscal\.?ai/i.test(pill) ? '' : calmCase(pill, p);
  if (p.speech?.focus?.length) return <ExhibitFocus props={p} title={title} sub={title ? sub || source : ''} />;
  const top = title ? (sub || source ? 236 : 196) : 50, file = str(p.stageFile), src = file ? staticFile(file) : str(p.imageUrl), show = c.go(0.05, 0.5);
  return (
    <Page c={c}>
      {title ? (
        <In p={c.go(0)} style={{ position: 'absolute', left: 120, top: 62, width: 1680 }}>
          <div style={{ fontSize: c.fit(title, 72, 1680, 750, -0.035), fontWeight: 750, letterSpacing: '-0.035em', wordSpacing: '0.05em', lineHeight: 1.1, whiteSpace: 'nowrap' }}>{title}</div>
          {sub || source ? <div style={{ fontSize: 36, color: c.dim, marginTop: 10, ...clamp(1) }}>{sub || source}</div> : null}
        </In>
      ) : null}
      <div style={{ position: 'absolute', left: title ? 120 : 60, right: title ? 120 : 60, top, bottom: title ? 56 : 50, overflow: 'hidden', opacity: show }}>
        {src ? <Img src={src} style={{ width: '100%', height: '100%', objectFit: 'contain', transform: `scale(${1 + (0.018 * c.s) / c.d})` }} /> : null}
      </div>
    </Page>
  );
};

export const CleanNews: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const head = str(p.headline), snip = str(p.snippet), key = str(p.highlight), tone = p.sentiment === 'bearish' ? c.red : c.gold;
  const inHead = around(head, key), inSnip = inHead ? null : around(snip, key), size = blockSize(c, head, 124, 76, 1680, 520);
  const mark = (parts: [string, string, string], at: number) => <>{parts[0]}<span style={{ color: c.mix(tone, 100 * c.go(at, 0.7), c.ink) }}>{parts[1]}</span>{parts[2]}</>;
  return (
    <Page c={c}>
      <div style={{ position: 'absolute', left: 120, top: 0, width: 1680, height: 1080, display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
        {str(p.sourcePill) ? <In p={c.go(0)} style={{ fontSize: 40, fontWeight: 600, color: c.dim, marginBottom: 34, ...clamp(1) }}>{str(p.sourcePill)}</In> : null}
        <In p={c.go(0.15)}><div style={{ ...BIG, fontSize: size, paddingBottom: '0.1em', ...clamp(5) }}>{inHead ? mark(inHead, 1.3) : head}</div></In>
        {snip ? <In p={c.go(2)} style={{ fontSize: 48, color: c.soft, lineHeight: 1.28, marginTop: 40, maxWidth: 1500, ...clamp(3) }}>{inSnip ? mark(inSnip, 3) : snip}</In> : null}
      </div>
    </Page>
  );
};

export const CleanTimeline: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const rows = (Array.isArray(p.events) ? p.events : []).filter((e: any) => e && (str(e.title) || str(e.date))).slice(0, 5), n = Math.max(1, rows.length);
  const title = str(p.title) || calmCase(p.pill, p), gap = 60, w = (1680 - gap * (n - 1)) / n, step = Math.min(1.7, Math.max(0.5, (c.d - 2) / n)), at = (i: number) => 0.6 + i * step;
  const date = Math.min(68, ...rows.map((e: any) => c.fit(str(e.date), 68, w - 6, 750, -0.03)));
  const reach = rows.reduce((x: number, _: any, i: number) => (i ? x + (w + gap) * c.go(at(i) - 0.35, 0.7) : 0), 0);
  return (
    <Full c={c} title={title} size={titleSize(c, title)} sub={str(p.title) ? calmCase(p.pill, p) : ''}>
      <div style={{ position: 'absolute', left: 120, top: 530, width: 1680 * c.go(0.2, 0.8), height: 6, borderRadius: 3, background: c.line }} />
      <div style={{ position: 'absolute', left: 120, top: 530, width: reach, height: 6, borderRadius: 3, background: c.gold }} />
      {rows.map((e: any, i: number) => {
        const on = c.go(at(i)), next = i + 1 < n ? c.go(at(i + 1), 0.5) : 0, bad = e.sentiment === 'bearish';
        return (
          <div key={i} style={{ position: 'absolute', left: 120 + i * (w + gap), top: 400, width: w, opacity: 1 - 0.25 * next }}>
            <In p={on} style={{ fontSize: date, fontWeight: 750, letterSpacing: '-0.03em', height: 90, color: bad ? c.red : c.gold, whiteSpace: 'nowrap' }}>{calmCase(e.date, p)}</In>
            <div style={{ width: 34, height: 34, borderRadius: 17, marginTop: 26, background: bad ? c.red : c.gold, boxShadow: `0 0 0 8px ${c.bg}`, transform: `scale(${on})` }} />
            <In p={c.go(at(i) + 0.15)} style={{ fontSize: n > 3 ? 48 : 64, fontWeight: 750, letterSpacing: '-0.03em', wordSpacing: '0.05em', lineHeight: 1.1, marginTop: 48, ...clamp(3) }}>{str(e.title)}</In>
            {str(e.subtitle) ? <In p={c.go(at(i) + 0.4)} style={{ fontSize: n > 3 ? 40 : 44, color: c.dim, lineHeight: 1.24, marginTop: 18, ...clamp(3) }}>{str(e.subtitle)}</In> : null}
          </div>
        );
      })}
    </Full>
  );
};

const Spoken: React.FC<{ c: Clean; parts: [string, string, string]; quoted: boolean; who: string; from: string }> = ({ c, parts, quoted, who, from }) => {
  const all = parts.filter(Boolean).join(' ').trim(), size = blockSize(c, all, 112, 62, 1620, 600), words = parts[1].split(/\s+/).filter(Boolean), at = parts[0] ? 1.1 : 0.4;
  return (
    <Page c={c}>
      <div style={{ position: 'absolute', left: 120, top: 0, width: 1640, height: 1080, display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
        <div style={{ ...BIG, fontWeight: 700, fontSize: size, lineHeight: 1.14 }}>
          {quoted ? <span style={{ color: c.dim, opacity: c.go(0.1) }}>“</span> : null}
          {parts[0] ? <span style={{ color: c.dim, opacity: c.go(0.1) }}>{parts[0].trim()} </span> : null}
          {words.map((w, i) => <span key={i} style={{ color: quoted && !parts[0] && !parts[2] ? c.ink : c.gold, opacity: c.go(at + (i * Math.min(2.2, c.d * 0.35)) / words.length, 0.4) }}>{w}{i < words.length - 1 ? ' ' : ''}</span>)}
          {parts[2] ? <span style={{ color: c.dim, opacity: c.go(at + Math.min(2.4, c.d * 0.4)) }}>{/^[.,;:!?]/.test(parts[2].trim()) ? '' : ' '}{parts[2].trim()}</span> : null}
          {quoted ? <span style={{ color: c.dim, opacity: c.go(at + Math.min(2.4, c.d * 0.4)) }}>”</span> : null}
        </div>
        <In p={c.go(0.6)} style={{ marginTop: 54 }}>
          <div style={{ fontSize: 50, fontWeight: 720, letterSpacing: '-0.025em', ...clamp(1) }}>{who}</div>
          {from ? <div style={{ fontSize: 40, color: c.dim, marginTop: 8, ...clamp(1) }}>{from}</div> : null}
        </In>
      </div>
    </Page>
  );
};
export const CleanPassage: React.FC<{ props: Data }> = ({ props: p }) => {
  const [who, ...from] = str(p.source).split(/\s+·\s+/);
  return <Spoken c={useClean()} parts={[str(p.beforeText), str(p.highlightText), str(p.afterText)]} quoted={false} who={who} from={from.join(', ')} />;
};
export const CleanQuote: React.FC<{ props: Data }> = ({ props: p }) => {
  const quote = str(p.quote).replace(/^["“]|["”]$/g, '');
  return <Spoken c={useClean()} parts={around(quote, str(p.highlightPhrase)) || ['', quote, '']} quoted={Boolean(quote)} who={str(p.speaker)} from={[str(p.role), str(p.source)].filter(Boolean).join('  ·  ')} />;
};

/** A warning or catalyst in the lower corner. */
export const CleanAlert: React.FC<{ props: Data }> = ({ props: p }) => (
  <CleanLowerThird props={{ headline: str(p.headline), subline: str(p.detail), overlaySide: p.overlaySide || 'left', mark: p.severity === 'bearish' ? 'loss' : 'point' }} />
);
/** A move or level in the lower corner. */
export const CleanMove: React.FC<{ props: Data }> = ({ props: p }) => (
  <CleanLowerThird props={{ headline: calmCase(p.badgeText, p), subline: str(p.leftLabel), overlaySide: p.overlaySide || 'right', sentiment: p.bullish ? 'gold' : 'bearish', mark: p.bullish ? 'point' : 'loss' }} />
);

export const CleanTicker: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const right = p.overlaySide === 'right', price = calmCase(p.price, p), change = minus(calmCase(p.change, p)), bad = p.sentiment === 'bearish' || loss(change);
  return (
    <div style={{ position: 'absolute', inset: 0, fontFamily: c.font, color: c.ink }}>
      <div style={{ position: 'absolute', inset: 0, opacity: c.go(0, 0.4), background: `radial-gradient(ellipse 900px 520px at ${right ? '100%' : '0%'} 0%, ${c.shade(95)} 0%, ${c.shade(82)} 46%, transparent 100%)` }} />
      <div style={{ position: 'absolute', top: 76, ...(right ? { left: 1330 } : { left: 110 }), width: 500 }}>
        <In p={c.go(0.1)} style={{ ...NUM, fontSize: c.fit(str(p.ticker), 100, 500 - logoRoom(p, p.ticker, 92)) }}><Logo p={p} of={p.ticker} size={92} />{str(p.ticker).replace(/^\$/, '')}</In>
        {price ? <In p={c.go(0.4)} style={{ fontSize: c.fit(price, 56, 500, 700, -0.03), fontWeight: 700, letterSpacing: '-0.03em', marginTop: 14, whiteSpace: 'nowrap' }}>{price}</In> : null}
        {change ? <In p={c.go(0.7)} style={{ fontSize: c.fit(change, 56, 500, 750, -0.03), fontWeight: 750, letterSpacing: '-0.03em', marginTop: 8, whiteSpace: 'nowrap', color: bad ? c.red : c.gold }}>{change}</In> : null}
        {str(p.sublabel) ? <In p={c.go(1.1)} style={{ fontSize: 36, color: c.soft, marginTop: 12, ...clamp(2) }}>{calmCase(p.sublabel, p)}</In> : null}
      </div>
    </div>
  );
};

export const CleanBullets: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const items = (Array.isArray(p.items) ? p.items : []).filter((x: any) => x && str(x.title)).slice(0, 4), many = items.length > 3, step = Math.min(1.6, Math.max(0.5, (c.d - 2.4) / Math.max(1, items.length)));
  const title = str(p.title) || calmCase(p.kicker, p), at = (i: number) => 0.6 + i * step;
  return (
    <Beside c={c} side={sideOf(p, 'left')} top={100}>
      <In p={c.go(0.1)} style={{ fontSize: 52, fontWeight: 750, letterSpacing: '-0.03em', wordSpacing: '0.05em', lineHeight: 1.1, ...clamp(2) }}>{title}</In>
      <div style={{ marginTop: many ? 30 : 42 }}>
        {items.map((x: any, i: number) => {
          const next = i + 1 < items.length ? c.go(at(i + 1), 0.5) : 0, sub = str(x.subtitle), lead = leadingAmount(`${str(x.tag)} x`)[0], amount = /[$€£%x]|[KMBT]$|bps/.test(lead) && !sub.includes(lead) && !str(x.title).includes(lead) ? minus(lead) : '';
          return (
            <div key={i} style={{ position: 'relative', paddingLeft: 38, marginBottom: many ? 22 : 34, opacity: c.go(at(i)) * (1 - 0.35 * next) }}>
              <div style={{ position: 'absolute', left: 0, top: 6, bottom: 4, width: 9, borderRadius: 5, transformOrigin: 'top', transform: `scaleY(${c.go(at(i), 0.7)})`, background: c.gold }} />
              <div style={{ fontSize: 46, fontWeight: 750, letterSpacing: '-0.03em', wordSpacing: '0.05em', lineHeight: 1.12, ...clamp(2) }}>{amount ? <span style={{ color: loss(amount) ? c.red : c.gold }}>{amount} </span> : null}{str(x.title)}</div>
              {sub ? <div style={{ fontSize: 36, color: c.soft, lineHeight: 1.2, marginTop: 6, ...clamp(many ? 1 : 2) }}>{sub}</div> : null}
            </div>
          );
        })}
      </div>
    </Beside>
  );
};

export const CleanVersus: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const rows = (Array.isArray(p.rows) ? p.rows : []).filter((r: any) => r && (str(r.leftVal) || str(r.rightVal))).slice(0, 4), many = rows.length > 3;
  const names = [calmCase(p.leftLabel, p), calmCase(p.rightLabel, p)], head = Math.min(40, ...names.map((t) => c.fit(t, 40, 290 - logoRoom(p, t, 58), 700, -0.01)));
  const title = str(p.title) || calmCase(p.kicker, p), cell = (t: unknown, main: boolean) => {
    const s = minus(str(t)), one = c.fit(s, 44, 292, 750, -0.03);
    return <div style={{ width: 296, fontSize: one >= 36 ? one : 36, fontWeight: 750, letterSpacing: '-0.03em', lineHeight: 1.1, color: main ? c.gold : c.ink, whiteSpace: one >= 36 ? 'nowrap' : 'normal', ...(one >= 36 ? {} : clamp(3)) }}>{s}</div>;
  };
  return (
    <Beside c={c} side={sideOf(p, 'left')} top={100}>
      <In p={c.go(0.1)} style={{ fontSize: 50, fontWeight: 750, letterSpacing: '-0.03em', wordSpacing: '0.05em', lineHeight: 1.1, ...clamp(2) }}>{title}</In>
      <In p={c.go(0.4)} style={{ display: 'flex', gap: 28, marginTop: 34, paddingBottom: 14, borderBottom: `3px solid ${c.zero}` }}>
        {names.map((t, i) => <div key={i} style={{ width: 296, fontSize: Math.max(36, head), fontWeight: 700, color: c.soft, lineHeight: 1.1, display: 'flex', alignItems: 'center' }}><Logo p={p} of={t} size={58} /><span style={clamp(2)}>{t}</span></div>)}
      </In>
      {rows.map((r: any, i: number) => (
        <In key={i} p={c.go(0.8 + i * Math.min(1.5, (c.d - 2.5) / rows.length))} style={{ marginTop: many ? 16 : 24 }}>
          <div style={{ fontSize: 36, color: c.dim, ...clamp(1) }}>{str(r.metric)}</div>
          <div style={{ display: 'flex', gap: 28, marginTop: 6 }}>{cell(r.leftVal, r.winner === 'left')}{cell(r.rightVal, r.winner === 'right')}</div>
        </In>
      ))}
    </Beside>
  );
};

export const CleanVerdict: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const score = Math.max(0, Math.min(100, Number(p.score) || 0)), bad = score < 42, tone = bad ? c.red : c.gold, x = 50 + (score - 50) * c.go(0.7, 1.4);
  const verdict = calmCase(p.verdict, p), title = str(p.title) || calmCase(p.pill, p), why = bulletsOf(p.reasons, 3), w = (1680 - 60 * (why.length - 1)) / Math.max(1, why.length);
  return (
    <Full c={c} title={title} size={Math.min(66, titleSize(c, title))}>
      <In p={c.go(0.4)} style={{ position: 'absolute', left: 120, top: 210 }}><div style={{ ...BIG, fontWeight: 800, fontSize: c.fit(verdict, 170, 1680), lineHeight: 1.15, whiteSpace: 'nowrap', marginLeft: -5, color: tone }}>{verdict}</div></In>
      <div style={{ position: 'absolute', left: 120, top: 520, width: 1680, height: 14, borderRadius: 7, background: c.line, opacity: c.go(0.3) }} />
      <div style={{ position: 'absolute', left: 120 + 16.8 * Math.min(50, x), top: 520, width: 16.8 * Math.abs(x - 50), height: 14, background: tone }} />
      <div style={{ position: 'absolute', left: 120 + 16.8 * x - 24, top: 503, width: 48, height: 48, borderRadius: 24, background: tone, boxShadow: `0 0 0 10px ${c.bg}`, opacity: c.go(0.5) }} />
      {[p.leftLabel, p.midLabel, p.rightLabel].map((t, i) => <div key={i} style={{ position: 'absolute', left: 120, width: 1680, top: 576, textAlign: (['left', 'center', 'right'] as const)[i], fontSize: 38, color: c.dim, opacity: c.go(0.4) }}>{calmCase(t, p)}</div>)}
      {why.map((t, i) => (
        <In key={i} p={c.go(2 + i * Math.min(1.3, (c.d - 3.5) / why.length))} style={{ position: 'absolute', left: 120 + i * (w + 60), top: 710, width: w, paddingTop: 26, borderTop: `3px solid ${c.zero}`, fontSize: 48, fontWeight: 650, letterSpacing: '-0.025em', wordSpacing: '0.04em', lineHeight: 1.18 }}><div style={clamp(4)}>{t}</div></In>
      ))}
    </Full>
  );
};

/** Steps that feed each other, with a line back to the start. */
export const CleanLoop: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const nodes = (Array.isArray(p.nodes) ? p.nodes : []).filter((x: any) => x && str(x.title)).slice(0, 4), n = Math.max(1, nodes.length), gap = 130, w = (1680 - gap * (n - 1)) / n;
  const title = str(p.title) || calmCase(p.kicker, p), step = Math.min(1.6, Math.max(0.5, (c.d - 3.2) / n)), at = (i: number) => 0.5 + i * step, back = c.go(at(n) + 0.1, 1), note = str(p.cycleNote);
  // Every step shows its own amount, or every step shows its number.
  const measured = nodes.every((x: any) => leadingAmount(`${str(x.metric)} x`)[0]);
  const L = 120 + w / 2, R = 1800 - w / 2;
  return (
    <Full c={c} title={title} size={titleSize(c, title)}>
      <svg width="1920" height="1080" style={{ position: 'absolute', inset: 0 }}>
        {nodes.slice(1).map((_: any, i: number) => { const x = 120 + (i + 1) * (w + gap) - gap + 18, o = c.go(at(i + 1) - 0.3, 0.5); return <g key={i} opacity={o} stroke={c.gold} strokeWidth="7" fill="none" strokeLinecap="round" strokeLinejoin="round"><path d={`M${x} 390H${x + 74 * o}`} /><path d={`M${x + 52} 368L${x + 74} 390L${x + 52} 412`} opacity={o} /></g>; })}
        <path d={`M${R} 770V${note ? 830 : 850}Q${R} 860 ${R - 30} 860H${L + 30}Q${L} 860 ${L} 830V770`} fill="none" stroke={c.past} strokeWidth="7" strokeLinecap="round" pathLength={1} strokeDasharray="1" strokeDashoffset={1 - back} />
        <path d={`M${L - 22} 792L${L} 770L${L + 22} 792`} fill="none" stroke={c.past} strokeWidth="7" strokeLinecap="round" strokeLinejoin="round" opacity={back > 0.96 ? 1 : 0} />
      </svg>
      {nodes.map((x: any, i: number) => {
        const metric = minus(str(x.metric)), big = measured ? metric : '', extra = !measured && /\d/.test(metric) ? metric : '';
        return (
          <In key={i} p={c.go(at(i))} style={{ position: 'absolute', left: 120 + i * (w + gap), top: 350, width: w }}>
            <div style={{ ...NUM, fontSize: c.fit(big || String(i + 1), 84, w), color: c.gold, height: 96 }}>{big || i + 1}</div>
            <div style={{ fontSize: n > 3 ? 46 : 56, fontWeight: 750, letterSpacing: '-0.03em', wordSpacing: '0.05em', lineHeight: 1.1, marginTop: 14, ...clamp(n > 3 ? 3 : 2) }}>{str(x.title)}</div>
            {extra ? <div style={{ fontSize: c.fit(extra, 42, w, 700, -0.02), fontWeight: 700, color: c.gold, marginTop: 10, whiteSpace: 'nowrap' }}>{extra}</div> : null}
            {str(x.subtitle) ? <div style={{ fontSize: 40, color: c.dim, lineHeight: 1.22, marginTop: 14, ...clamp(n > 3 ? 4 : extra ? 2 : 3) }}>{str(x.subtitle)}</div> : null}
          </In>
        );
      })}
      {note ? <In p={c.go(at(n) + 0.7)} style={{ position: 'absolute', left: 120, width: 1680, top: 900, textAlign: 'center', fontSize: c.fit(note, 46, 1660, 600, -0.01), fontWeight: 600, whiteSpace: 'nowrap' }}>{note}</In> : null}
    </Full>
  );
};

export const CleanAgenda: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const items = (Array.isArray(p.items) ? p.items : []).filter((x: any) => x && str(x.title)).slice(0, 5), n = Math.max(1, items.length), room = Math.min(250, 720 / n), title = str(p.heading) || 'In this video';
  return (
    <Full c={c} title={title} size={Math.min(64, titleSize(c, title))}>
      {items.map((x: any, i: number) => {
        const d = Number(x.delaySec), at = Number.isFinite(d) && d < c.d - 1 ? d + 0.2 : 0.4 + i;
        return (
          <In key={i} p={c.go(at)} style={{ position: 'absolute', left: 120, top: 270 + i * room, width: 1680, height: room, borderTop: `3px solid ${c.zero}`, paddingTop: room > 200 ? 34 : 20 }}>
            <div style={{ ...NUM, position: 'absolute', left: 0, fontSize: 92, color: c.gold }}>{i + 1}</div>
            <div style={{ marginLeft: 150 }}>
              <div style={{ ...BIG, fontSize: c.fit(str(x.title), room > 200 ? 84 : 66, 1520, 780, -0.035), whiteSpace: 'nowrap' }}>{str(x.title)}</div>
              {str(x.subtitle) ? <div style={{ fontSize: 42, color: c.dim, marginTop: 12, ...clamp(1) }}>{str(x.subtitle)}</div> : null}
            </div>
          </In>
        );
      })}
    </Full>
  );
};

export const CleanChapter: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const title = str(p.title), size = blockSize(c, title, 170, 96, 1680, 420);
  return (
    <Page c={c}>
      <div style={{ position: 'absolute', left: 120, top: 0, width: 1680, height: 1080, display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
        <In p={c.go(0)} style={{ fontSize: 50, fontWeight: 650, color: c.gold }}>{calmCase(p.partNumber, p).replace(/\b0(\d)\b/, '$1')}</In>
        <In p={c.go(0.12)}><div style={{ ...BIG, fontWeight: 800, fontSize: size, marginTop: 20, ...clamp(3), paddingBottom: '0.08em' }}>{title}</div></In>
        <div style={{ width: 1680 * c.go(0.5, 1.2), height: 6, borderRadius: 3, background: c.gold, marginTop: 34 }} />
        {str(p.subtitle) ? <In p={c.go(0.8)} style={{ fontSize: 48, color: c.soft, marginTop: 36, lineHeight: 1.25, ...clamp(2) }}>{str(p.subtitle)}</In> : null}
      </div>
    </Page>
  );
};

export const CleanCases: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const sides = [bulletsOf(p.bullPoints, 4), bulletsOf(p.bearPoints, 4)], title = str(p.title) || calmCase(p.kicker, p), all = Math.max(1, sides[0].length + sides[1].length), step = Math.min(1.1, (c.d - 2.2) / all);
  const size = Math.max(...sides.map((s) => s.length)) > 3 ? 42 : 50;
  return (
    <Full c={c} title={title} size={titleSize(c, title)} sub={str(p.verdictNote)}>
      {sides.map((rows, k) => (
        <div key={k} style={{ position: 'absolute', left: 120 + k * 880, top: 335, width: 800 }}>
          <div style={{ height: 12, borderRadius: 6, width: 800 * c.go(0.3 + k * 0.2, 0.8), background: k ? c.red : c.gold }} />
          <In p={c.go(0.4 + k * 0.2)} style={{ ...BIG, fontSize: 72, margin: '30px 0 34px', color: k ? c.red : c.gold }}>{k ? 'Bear case' : 'Bull case'}</In>
          {rows.map((t, i) => <In key={i} p={c.go(0.8 + (k * sides[0].length + i) * step)} style={{ fontSize: size, fontWeight: 620, letterSpacing: '-0.02em', wordSpacing: '0.04em', lineHeight: 1.18, padding: '20px 0', borderTop: i ? `2px solid ${c.zero}` : undefined }}><div style={clamp(2)}>{t}</div></In>)}
        </div>
      ))}
    </Full>
  );
};

/** Huge glowing words across the top. Long videos have no cut-out to put them behind Tevis, so they stop above his hair. */
export const CleanBehindHead: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const text = str(p.text || p.headline).toUpperCase(), sub = calmCase(str(p.subtext || p.kicker).toUpperCase(), p), size = c.fit(text, 268, 1740, 850, -0.04);
  const red = p.accent === 'red', main = red ? c.red : c.gold, pop = c.go(0, 0.45), glow = 0.8 + 0.2 * Math.sin(c.s * 2.4);
  const face: React.CSSProperties = { position: 'absolute', left: 0, right: 0, top: 0, textAlign: 'center', fontSize: size, fontWeight: 850, letterSpacing: '-0.04em', wordSpacing: '0.1em', lineHeight: 1, whiteSpace: 'nowrap', paddingBottom: '0.1em' };
  const cut = (background: string): React.CSSProperties => ({ ...face, backgroundImage: background, WebkitBackgroundClip: 'text', backgroundClip: 'text', WebkitTextFillColor: 'transparent' });
  const shine = -30 + 160 * c.go(0.5, 1.8);
  return (
    <div style={{ position: 'absolute', inset: 0, fontFamily: c.font }}>
      <div style={{ position: 'absolute', inset: 0, opacity: c.go(0, 0.3), background: `linear-gradient(180deg, ${c.shade(88)} 0%, ${c.shade(62)} 20%, transparent 42%)` }} />
      <div style={{ position: 'absolute', left: 260, right: 260, top: -120, height: 520, opacity: pop * glow, background: `radial-gradient(ellipse at center, ${c.mix(main, 34)} 0%, transparent 68%)` }} />
      {sub ? <In p={c.go(0.3, 0.4)} y={-16} style={{ position: 'absolute', left: 80, right: 80, top: 30, textAlign: 'center', fontSize: 42, fontWeight: 650, letterSpacing: '-0.01em', color: c.ink, ...clamp(1) }}>{sub}</In> : null}
      <div style={{ position: 'absolute', left: 0, right: 0, top: sub ? 84 : 50, height: size * 1.1, opacity: pop, transform: `translateY(${(1 - pop) * 54}px) scale(${0.86 + 0.14 * pop + (0.02 * c.s) / c.d})`, filter: `drop-shadow(0 12px 26px ${c.shade(80)}) drop-shadow(0 0 ${26 + 16 * glow}px ${c.mix(main, 75)})` }}>
        <div style={cut(`linear-gradient(180deg, ${c.mix('#fff', 55, main)} 14%, ${main} 46%, ${c.mix(main, 62, '#8a4a00')} 90%)`)}>{text}</div>
        <div style={cut(`linear-gradient(105deg, transparent ${shine - 12}%, rgba(255,255,255,.85) ${shine}%, transparent ${shine + 12}%)`)}>{text}</div>
      </div>
    </div>
  );
};

/** The clock runs back from today to the date, then the price lands in the middle. */
export const CleanRewind: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean();
  const id = React.useId().replace(/\W/g, '');
  const when = calmCase(p.targetDate, p).replace(/^([A-Z][a-z]{2,8}) (\d{1,2}),? (\d{4})$/, '$1 $2, $3'), price = str(p.priceText), ticker = str(p.ticker).replace(/^\$/, ''), company = str(p.companyName);
  const len = Math.min(2.4, Math.max(1.6, c.d * 0.36)), q = Math.min(1, Math.max(0, (c.s - 0.3) / len)), travel = q * q * (3 - 2 * q), land = c.go(0.3 + len * 0.86, 0.6), on = c.go(0, 0.5);
  const at = (deg: number, r: number) => [Math.cos((deg * Math.PI) / 180) * r, Math.sin((deg * Math.PI) / 180) * r];
  // The years tick past while the clock turns.
  const year = Number((when.match(/(?:19|20)\d\d/) || [])[0]), from = Math.max(new Date().getFullYear(), year || 0), passing = year && from - year > 1 ? String(Math.round(from - (from - year) * travel)) : 'Today';
  const date = c.fit(when, 150, 820), back = 1710 - 1500 * travel, blur = 26 * Math.sin(Math.PI * q);
  return (
    <Page c={c}>
      <svg width="1920" height="1080" style={{ position: 'absolute', inset: 0 }} fontFamily={c.font}>
        <defs><radialGradient id={id}><stop stopColor={c.gold} stopOpacity=".17" /><stop offset="1" stopColor={c.gold} stopOpacity="0" /></radialGradient></defs>
        <circle cx="1420" cy="440" r="620" fill={`url(#${id})`} opacity={0.5 + 0.5 * land} />
        <g transform="translate(1420 440)" opacity={on}>
          <circle r="282" fill="none" stroke={c.line} strokeWidth="2" />
          <g transform={`rotate(${(1 - travel) * 540})`}>
            {Array.from({ length: 120 }, (_, i) => { const big = i % 10 === 0, [x1, y1] = at(i * 3, big ? 296 : i % 5 ? 320 : 310), [x2, y2] = at(i * 3, 336); return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} stroke={big ? c.gold : c.zero} strokeWidth={big ? 6 : 3} strokeLinecap="round" />; })}
          </g>
          <circle r="372" fill="none" stroke={c.line} strokeWidth="10" />
          <circle r="372" pathLength="360" fill="none" stroke={c.gold} strokeWidth="10" strokeLinecap="round" strokeDasharray={`${360 * travel} 361`} transform="rotate(-90) scale(1 -1)" opacity={travel > 0.002 ? 1 : 0} />
          <g transform={`rotate(${-90 - 360 * travel})`}><circle cx="372" r="30" fill={c.gold} opacity=".25" /><circle cx="372" r="16" fill={c.gold} /></g>
          <g transform={`translate(${-8 - 10 * Math.sin(c.s * 9) * (1 - land)} 0)`} fill={c.gold} opacity={on * (1 - land)}><path d="M-14 -66V66L-104 0Z" strokeLinejoin="round" /><path d="M88 -66V66L-2 0Z" /></g>
        </g>
        <g opacity={on}>
          <line x1="120" x2="1800" y1="960" y2="960" stroke={c.line} strokeWidth="4" />
          {Array.from({ length: 106 }, (_, i) => <line key={i} x1={120 + i * 16} x2={120 + i * 16} y1="944" y2={i % 5 ? 930 : 914} stroke={c.zero} strokeWidth="2.5" opacity={120 + i * 16 >= back ? 1 : 0.45} />)}
          <line x1={back} x2="1710" y1="960" y2="960" stroke={c.gold} strokeWidth="8" strokeLinecap="round" />
          <circle cx={back} cy="960" r="17" fill={c.gold} />
          <text x="1800" y="1022" textAnchor="end" fill={c.dim} fontSize="38">Today</text>
          <text x="120" y="1022" fill={c.gold} fontSize="38" fontWeight="650" opacity={land}>{when}</text>
        </g>
      </svg>
      <div style={{ position: 'absolute', left: 120, top: 300, width: 900, height: 200, overflow: 'hidden' }}>
        <div style={{ ...NUM, position: 'absolute', fontSize: 170, lineHeight: '200px', color: c.dim, opacity: on * (1 - land), filter: blur > 1 ? `blur(${blur / 5}px)` : undefined }}>{passing}</div>
        <div style={{ ...NUM, position: 'absolute', fontSize: date, lineHeight: '200px', opacity: land, transform: `translateX(${(1 - land) * -90}px)` }}>{when}</div>
      </div>
      <In p={land} style={{ position: 'absolute', left: 120, top: 520, width: 860 }}>
        <div style={{ fontSize: c.fit(company || ticker, 58, 860, 650, -0.03), fontWeight: 650, letterSpacing: '-0.03em', color: c.soft, whiteSpace: 'nowrap' }}>{company || ticker}</div>
      </In>
      <div style={{ position: 'absolute', left: 1140, top: 290, width: 560, height: 310, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', opacity: land, transform: `scale(${0.8 + 0.2 * land})` }}>
        <div style={{ ...NUM, fontSize: c.fit(price, 210, 500), color: c.gold }}>{price}</div>
        {str(p.subLabel) ? <div style={{ fontSize: str(p.subLabel).length > 24 ? 36 : 38, fontWeight: 600, textAlign: 'center', lineHeight: 1.18, width: 440, marginTop: 14, flexShrink: 0, ...clamp(2) }}>{str(p.subLabel)}</div> : null}
      </div>
    </Page>
  );
};
