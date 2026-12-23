import React from 'react';
import { AbsoluteFill, Img, staticFile } from 'remotion';
import { clamp, Data, str, useClean } from './cleanKit';
import { Bell, Play, pull } from './CleanChannel';

// The video he is in shrinks into its own YouTube page. The mouse subscribes and hits the bell on the words, likes the video, then the page closes back into the video.
type View = { x: number; y: number; w: number };
const PLAYER: View = { x: 48, y: 88, w: 1280 }, PAGE: View = { x: 0, y: 0, w: 1920 }, ROW: View = { x: 16, y: 232, w: 1490 };
const between = (a: View, b: View, p: number): View => {
  const w = a.w * (b.w / a.w) ** p, k = b.w === a.w ? p : (w - a.w) / (b.w - a.w);
  return { w, x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k };
};
const BOX = '#272727', INK = '#F1F1F1', DIM = '#AAAAAA', RED = '#FF0033';
const SUB = { x: 338, y: 842, w: 208, h: 66 }, BELL = { x: 574, y: 842, r: 33 }, LIKE_AT = { x: 756, y: 842, w: 160, h: 66 };

const Icon: React.FC<{ d: string; size?: number; fill?: boolean; solid?: boolean; color?: string }> = ({ d, size = 32, fill, solid, color = INK }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill={fill || solid ? color : 'none'} stroke={fill ? 'none' : color} strokeWidth={1.7} strokeLinecap="round" strokeLinejoin="round" style={{ flex: 'none' }}><path d={d} /></svg>
);
const LIKE = 'M7 10.5v9.5H3.8v-9.5zM7 10.5l4.6-7.3c1.700.2 2.300 1.300 2 2.800l-.7 3.500h5.600c1.300 0 2.200 1.200 1.900 2.400l-1.500 6.300c-.2.900-1 1.500-1.900 1.500H7', SHARE = 'M14 5l7 6.500-7 6.500v-4c-5 0-8.500 1.500-11 5 .8-5.500 4-9 11-9.500z', SAVE = 'M6 3.500h12v17l-6-4.500-6 4.500z';
const BELL_LINE = 'M12 3.500c3.300 0 5.500 2.400 5.500 5.600v4.600l1.800 3H4.700l1.800-3V9.100c0-3.200 2.200-5.600 5.500-5.600zM9.800 19.500c.4.900 1.200 1.400 2.200 1.400s1.800-.5 2.200-1.400';
const MIC = 'M12 3.500a2.700 2.700 0 0 1 2.700 2.700v5.300a2.700 2.700 0 0 1-5.400 0V6.200A2.700 2.700 0 0 1 12 3.500zM6.200 11.500a5.800 5.800 0 0 0 11.600 0M12 17.300v3.200';
const at = (x: number, y: number, w?: number, h?: number): React.CSSProperties => ({ position: 'absolute', left: x, top: y, width: w, height: h });
const row: React.CSSProperties = { display: 'flex', alignItems: 'center', justifyContent: 'center' };

/** A ring and sparks bursting out of something that was clicked `t` seconds ago. */
const Burst: React.FC<{ t: number; w: number; h: number; colors: string[] }> = ({ t, w, h, colors }) => {
  const p = t / 0.7, far = 1 - (1 - Math.min(1, Math.max(0, p))) ** 3;
  if (p <= 0 || p >= 1) return null;
  return (
    <svg width={w} height={h} style={{ position: 'absolute', left: 0, top: 0, overflow: 'visible' }}>
      <rect x={-far * 24} y={-far * 24} width={w + far * 48} height={h + far * 48} rx={h / 2 + far * 24} fill="none" stroke={colors[0]} strokeWidth={6 * (1 - p)} opacity={1 - p} />
      {Array.from({ length: 12 }, (_, i) => {
        const a = (i / 12) * 2 * Math.PI + 0.26, x = Math.cos(a), y = Math.sin(a), px = w / 2 + x * (w / 2 + 10 + far * 46), py = h / 2 + y * (h / 2 + 10 + far * 46), l = 18 * (1 - p);
        return <line key={i} x1={px} y1={py} x2={px + x * l} y2={py + y * l} stroke={colors[i % colors.length]} strokeWidth={4.5} strokeLinecap="round" opacity={1 - p * p} />;
      })}
    </svg>
  );
};

export const SubscribePage: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean(), subAt = Number(p.subAt ?? 4.4), bellAt = Number(p.bellAt ?? subAt + 1.3), likeAt = Number(p.likeAt ?? bellAt + 1), backAt = c.d - 1.15;
  const out = pull((c.s - 0.1) / 2.2), near = pull((c.s - (subAt - 1.45)) / 1.15), home = pull((c.s - backAt) / 1.05);
  const v = between(between(between(PLAYER, PAGE, out), ROW, near), PLAYER, home), zoom = 1920 / v.w, page = out * (1 - home);
  const videos: Data[] = Array.isArray(p.videos) ? p.videos : [];

  // The mouse: in from the lower right, then left to right along the row: Subscribe, the bell, Like, and out of the way
  const move = (from: number, to: number) => pull((c.s - from) / Math.max(0.25, to - from));
  const toSub = move(subAt - 1.25, subAt - 0.2), toBell = move(Math.min(subAt + 0.28, bellAt - 0.42), bellAt - 0.14), toLike = move(bellAt + 0.38, likeAt - 0.14), aside = move(likeAt + 0.4, likeAt + 1.1);
  const S = { x: SUB.x + SUB.w * 0.62, y: SUB.y + SUB.h * 0.58 }, B = { x: BELL.x + BELL.r * 1.05, y: BELL.y + BELL.r * 1.15 }, L = { x: LIKE_AT.x + 42, y: LIKE_AT.y + LIKE_AT.h * 0.6 };
  const mx = S.x + (1 - toSub) * 560 + (B.x - S.x) * toBell + (L.x - B.x) * toLike + aside * 60, my = S.y + (1 - toSub) ** 1.4 * 190 + (B.y - S.y) * toBell + (L.y - B.y) * toLike - (Math.sin(Math.PI * toBell) + Math.sin(Math.PI * toLike)) * 16 + aside * 84;
  const press = (t: number) => (t > -0.1 && t < 0.22 ? Math.sin((Math.PI * (t + 0.1)) / 0.32) : 0), k = c.s - subAt, b = c.s - bellAt, l = c.s - likeAt;
  const done = c.go(subAt + 0.03, 0.4), pop = k > 0.12 ? 1 - Math.exp(-7 * (k - 0.12)) * Math.cos(10 * (k - 0.12)) : 0, on = c.go(bellAt + 0.02, 0.25), ring = b - 0.05;
  const swing = ring > 0 ? 30 * Math.exp(-ring * 1.7) * Math.sin(ring * 21) : 0, note = c.go(bellAt + 0.25, 0.35) * (1 - c.go(backAt - 0.15, 0.3)), liked = c.go(likeAt + 0.02, 0.25), hop = l > 0 ? Math.exp(-l * 4.5) * Math.sin(l * 15) : 0, flash = k > 0 ? Math.max(0, 1 - k / 0.8) : 0;
  const pill: React.CSSProperties = { ...row, height: 60, borderRadius: 30, background: BOX, gap: 12, padding: '0 24px', fontSize: 25, fontWeight: 600 };

  return (
    <AbsoluteFill style={{ overflow: 'hidden', background: '#0F0F0F', color: INK, fontFamily: c.font }}>
      <div style={{ ...at(0, 0, 1920, 1300), transformOrigin: '0 0', transform: `scale(${zoom}) translate(${-v.x}px, ${-v.y}px)` }}>
        {/* Top bar */}
        <div style={{ ...at(44, 0, 300, 80), ...row, justifyContent: 'flex-start', gap: 34 }}>
          <Icon d="M3 6h18M3 12h18M3 18h18" size={36} />
          <div style={{ ...row, gap: 7 }}><Play h={34} /><span style={{ fontSize: 35, fontWeight: 700, letterSpacing: '-0.06em', fontStretch: '80%', fontVariationSettings: '"wdth" 80' }}>YouTube</span></div>
        </div>
        <div style={{ ...at(590, 12, 660, 56), boxSizing: 'border-box', border: '1.5px solid #303030', borderRadius: 28, overflow: 'hidden', background: '#121212' }}>
          <div style={{ ...at(26, 0, 300, 53), ...row, justifyContent: 'flex-start', fontSize: 24, color: '#888' }}>Search</div>
          <div style={{ ...at(570, 0, 90, 53), ...row, background: '#222' }}><Icon d="M10.500 4a6.500 6.500 0 1 0 0 13 6.500 6.500 0 0 0 0-13zM15.300 15.300L20.500 20.500" size={30} /></div>
        </div>
        <div style={{ ...at(1268, 12, 56, 56), ...row, borderRadius: 28, background: BOX }}><Icon d={MIC} size={30} /></div>
        <div style={{ ...at(1530, 12, 160, 56), ...row, borderRadius: 28, background: BOX, gap: 10, fontSize: 24, fontWeight: 600 }}><Icon d="M12 4v16M4 12h16" size={30} />Create</div>
        <div style={at(1722, 23)}><Icon d={BELL_LINE} size={34} /></div>
        <Img src={staticFile(str(p.face))} style={{ ...at(1810, 14, 52, 52), borderRadius: '50%' }} />

        {/* The video itself keeps playing */}
        <div style={{ ...at(PLAYER.x, PLAYER.y, 1280, 720), borderRadius: 16 * page, overflow: 'hidden', background: '#000' }}>
          <Img src={staticFile(`${str(p.now)}/${1 + Math.floor(c.s * 30 + 1e-6)}.jpg`)} style={{ width: 1280, height: 720, display: 'block' }} />
          <div style={{ ...at(0, 713, 1280, 7), background: 'rgba(255,255,255,.28)', opacity: page }}><div style={{ width: 190 + c.s * 2, height: 7, background: RED }} /></div>
        </div>

        {/* The channel sits right under the video: he names a video after it's edited, so there's no title to show */}
        <Img src={staticFile(str(p.face))} style={{ ...at(48, 838, 74, 74), borderRadius: '50%' }} />
        <div style={{ ...at(138, 841), whiteSpace: 'nowrap' }}>
          <div style={{ fontSize: 28, fontWeight: 700, lineHeight: 1.2 }}>{str(p.channel)}</div>
          <div style={{ fontSize: 21, color: DIM, lineHeight: 1.45 }}>{str(p.subscribers)}</div>
        </div>
        <div style={{ ...at(0, 845, 1328), display: 'flex', justifyContent: 'flex-end', gap: 14 }}>
          <div style={pill}><Icon d={SHARE} />Share</div>
          <div style={pill}><Icon d={SAVE} />Save</div>
          <div style={{ ...pill, width: 60, padding: 0 }}><Icon d="M5 12a1.700 1.700 0 1 0 .01 0zM12 12a1.700 1.700 0 1 0 .01 0zM19 12a1.700 1.700 0 1 0 .01 0z" fill /></div>
        </div>
        <div style={{ ...at(48, 934, 1280, 320), borderRadius: 18, background: BOX, boxSizing: 'border-box', padding: '20px 24px', fontSize: 24, lineHeight: 1.5 }}><div style={{ whiteSpace: 'pre-line' }}><b style={{ fontWeight: 700 }}>{str(p.headline)}</b>{'\n'}{str(p.description)}</div></div>

        {/* His other videos */}
        <div style={{ ...at(1368, 88), display: 'flex', gap: 12 }}>
          {['All', 'Related', 'For you'].map((t, i) => <div key={t} style={{ ...row, height: 46, padding: '0 18px', borderRadius: 11, fontSize: 22, fontWeight: 600, background: i ? BOX : INK, color: i ? INK : '#0F0F0F' }}>{t}</div>)}
        </div>
        {videos.map((o, i) => (
          <div key={i} style={{ ...at(1368, 154 + i * 160, 520, 146), display: 'flex', gap: 16, opacity: c.go(0.75 + i * 0.09, 0.5), transform: `translateX(${(1 - c.go(0.75 + i * 0.09, 0.7)) * 90}px)` }}>
            <Img src={staticFile(str(o.image))} style={{ width: 260, height: 146, borderRadius: 12, objectFit: 'cover', flex: 'none' }} />
            <div style={{ paddingTop: 2 }}>
              <div style={{ fontSize: 23, fontWeight: 650, lineHeight: 1.26, letterSpacing: '-0.01em', ...clamp(3) }}>{str(o.title)}</div>
              <div style={{ fontSize: 19, color: DIM, marginTop: 7, lineHeight: 1.35 }}>{str(p.channel)} · {str(o.views)}</div>
            </div>
          </div>
        ))}

        {/* Subscribe */}
        <div style={{ ...at(SUB.x, SUB.y, SUB.w, SUB.h), transform: `scale(${1 - 0.09 * press(k)})` }}>
          <div style={{ position: 'absolute', inset: 0, borderRadius: 33, overflow: 'hidden', background: done < 1 ? INK : BOX, boxShadow: `0 0 ${46 * flash}px rgba(255,0,72,${0.9 * flash})` }}>
            <div style={{ position: 'absolute', inset: 0, background: `color-mix(in srgb, ${RED} ${100 * flash}%, ${BOX})`, clipPath: `circle(${done * 112}% at 62% 58%)` }} />
            <div style={{ position: 'absolute', inset: 0, ...row, fontSize: 28, fontWeight: 700, color: '#0F0F0F', opacity: 1 - done, transform: `translateY(${-done * 34}px)` }}>Subscribe</div>
            <div style={{ position: 'absolute', inset: 0, ...row, gap: 9, fontSize: 27, fontWeight: 700, opacity: done, transform: `translateY(${(1 - done) * 34}px)` }}><Icon d="M5 12.500l4.500 4.500L19 7.500" size={28} />Subscribed</div>
          </div>
          <Burst t={k} w={SUB.w} h={SUB.h} colors={[RED, '#FF6FA0', '#FFFFFF']} />
        </div>

        {/* Bell */}
        {pop > 0 ? (
          <div style={{ ...at(BELL.x, BELL.y, 66, 66), transform: `scale(${pop * (1 - 0.12 * press(b))})` }}>
            <div style={{ position: 'absolute', inset: 0, ...row, borderRadius: 33, background: `color-mix(in srgb, ${c.gold} ${100 * on}%, ${BOX})`, boxShadow: `0 0 ${38 * on}px ${c.mix(c.gold, 55 * on)}` }}>
              <div style={{ height: 38, transform: `rotate(${swing}deg) scale(${1 + 0.14 * on})`, transformOrigin: '50% 12%' }}>{on > 0.3 ? <Bell size={38} color="#0F0F0F" /> : <Icon d={BELL_LINE} size={38} />}</div>
            </div>
            <Burst t={b} w={66} h={66} colors={[c.gold, '#FFFFFF']} />
          </div>
        ) : null}
        {/* Like */}
        <div style={at(LIKE_AT.x, LIKE_AT.y, LIKE_AT.w, LIKE_AT.h)}>
          <div style={{ position: 'absolute', inset: 0, borderRadius: 33, background: BOX }} />
          <div style={{ ...at(0, 0, 82, 66), ...row, transform: `translateY(${-14 * hop}px) rotate(${-24 * hop}deg) scale(${(1 + 0.3 * liked * Math.max(0, 1 - l / 0.8)) * (1 - 0.14 * press(l))})` }}><div style={{ position: 'relative', height: 36 }}><Icon d={LIKE} size={36} />{liked > 0 ? <div style={{ ...at(0, 0), opacity: liked }}><Icon d={LIKE} size={36} solid /></div> : null}</div></div>
          <div style={{ ...at(82, 16, 2, 34), background: '#4A4A4A' }} />
          <div style={{ ...at(84, 0, 76, 66), ...row }}><div style={{ transform: 'rotate(180deg)', height: 36 }}><Icon d={LIKE} size={36} /></div></div>
          <div style={at(8, 0, 66, 66)}><Burst t={l} w={66} h={66} colors={['#FFFFFF', '#FF6FA0', c.gold]} /></div>
        </div>
        {note > 0 ? <div style={{ ...at(BELL.x + 33 - 150, BELL.y - 72 + (1 - note) * 14, 300, 54), ...row, borderRadius: 12, background: INK, color: '#0F0F0F', fontSize: 23, fontWeight: 650, opacity: note, boxShadow: '0 10px 30px rgba(0,0,0,.5)' }}>Notifications are on<div style={{ position: 'absolute', left: 141, bottom: -8, width: 18, height: 18, background: INK, transform: 'rotate(45deg)' }} /></div> : null}

        <svg width={58} height={58} viewBox="0 0 24 24" style={{ position: 'absolute', left: mx - 12, top: my - 6, opacity: Math.min(1, toSub * 8) * (1 - home), transform: `scale(${1 - 0.16 * Math.max(press(k), press(b), press(l))})`, transformOrigin: '20% 10%', filter: 'drop-shadow(0 4px 7px rgba(0,0,0,.6))' }}>
          <path d="M5 2.500 19.500 14.200l-6.700.700 3.700 7-2.900 1.500-3.600-7.100L5 20.800z" fill="#fff" stroke="#0F0F0F" strokeWidth={1.3} strokeLinejoin="round" />
        </svg>
      </div>
    </AbsoluteFill>
  );
};
