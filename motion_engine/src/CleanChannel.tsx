import React from 'react';
import { AbsoluteFill, Img, staticFile } from 'remotion';
import { Clean, Data, str, useClean } from './cleanKit';

// The opening every video shares.
export const pull = (v: number) => { const x = Math.min(1, Math.max(0, v)); return x < 0.5 ? 4 * x ** 3 : 1 - (-2 * x + 2) ** 3 / 2; };
const WIDE: React.CSSProperties = { fontStretch: '150%', fontVariationSettings: '"wdth" 150' };

export const Bell: React.FC<{ size: number; color: string }> = ({ size, color }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill={color}><path d="M12 2.2c.8 0 1.4.6 1.4 1.4v.6c2.9.6 5 3.1 5 6.2v4.2l1.9 2.6c.4.6 0 1.4-.7 1.4H4.4c-.7 0-1.1-.8-.7-1.4l1.9-2.6v-4.2c0-3.1 2.1-5.6 5-6.2v-.6c0-.8.6-1.4 1.4-1.4zM9.5 19.8h5a2.5 2.5 0 0 1-5 0z" /></svg>
);
export const Play: React.FC<{ h: number }> = ({ h }) => (
  <svg height={h} viewBox="0 0 34 24"><rect width="34" height="24" rx="6.5" fill="#FF0033" /><path d="M13.5 6.6v10.8l9.3-5.4z" fill="#fff" /></svg>
);
const XMark: React.FC<{ h: number; color: string }> = ({ h, color }) => (
  <svg height={h} viewBox="0 0 24 24" fill={color}><path d="M18.2 2.3h3.3l-7.2 8.2 8.5 11.2h-6.7l-5.2-6.8-6 6.8H1.7l7.7-8.8L1.3 2.3h6.8l4.7 6.2zm-1.2 17.5h1.8L7.1 4.1H5.1z" /></svg>
);

// The film reel, in full-size pixels: one frame fills the screen until the camera pulls back.
const FW = 1920, FH = 1080, ROW = FH + 84, RAIL = 172, STRIP = FW + 2 * RAIL, COL = STRIP + 118, FAR = 0.272;

/** One strip of film. Each clip is a folder of numbered pictures at 30 a second: a dozen videos at once are too slow to read. Frames repeat above and below; `shift` rolls it, and `still` pins frame 0 to the middle of the screen. */
const Strip: React.FC<{ c: Clean; x: number; files: string[]; shift: number; lit?: number }> = ({ c, x, files, shift, lit = 0 }) => {
  const mid = Math.round(-shift / ROW), n = files.length, holes = 9;
  return (
    <div style={{ position: 'absolute', left: x - RAIL, top: 0, width: STRIP, height: FH }}>
      {[-2, -1, 0, 1, 2].map((d) => {
        const i = mid + d, file = files[((i % n) + n) % n], now = lit > 0 && i === 0;
        return (
          <div key={i} style={{ position: 'absolute', left: 0, top: i * ROW + shift - (ROW - FH) / 2, width: STRIP, height: ROW + 2, background: '#070B26' }}>
            {[0, 1].map((side) => (
              <div key={side} style={{ position: 'absolute', top: 0, bottom: 0, [side ? 'right' : 'left']: 40, width: 92, display: 'flex', flexDirection: 'column', justifyContent: 'space-around' }}>
                {Array.from({ length: holes }, (_, h) => <div key={h} style={{ height: 66, borderRadius: 16, background: c.mix(c.gold, 62, '#0B1030') }} />)}
              </div>
            ))}
            <div style={{ position: 'absolute', left: RAIL, top: (ROW - FH) / 2, width: FW, height: FH, overflow: 'hidden', borderRadius: 26 * (now ? lit : 1) }}>
              <Img src={staticFile(`${file}/${1 + Math.floor(c.s * 30 + 1e-6)}.jpg`)} style={{ width: FW, height: FH, objectFit: 'cover' }} />
              {now ? null : <div style={{ position: 'absolute', inset: 0, background: c.mix(c.bg, 15) }} />}
            </div>
            {now ? <div style={{ position: 'absolute', left: RAIL - 12, top: (ROW - FH) / 2 - 12, width: FW + 24, height: FH + 24, boxSizing: 'border-box', borderRadius: 36, border: `16px solid ${c.gold}`, opacity: lit }} /> : null}
          </div>
        );
      })}
    </div>
  );
};

/** The channel card, opening outward from his portrait. */
const Plate: React.FC<{ c: Clean; at: number; portrait: string }> = ({ c, at, portrait }) => {
  const pop = c.go(at, 0.45), open = c.go(at + 0.2, 0.6), text = c.go(at + 0.42, 0.6), W = 1706, H = 362, half = (W / 2) * open;
  const gold = 'linear-gradient(180deg, #F3CC7E, #E3AD5B 55%, #CD9D4F)', glint = (c.s - at - 1.1) / 0.8;
  const side = (right: boolean): React.CSSProperties => ({ position: 'absolute', top: 104, height: 154, width: 566, [right ? 'right' : 'left']: 116, borderTop: `3px solid ${c.gold}`, borderBottom: `3px solid ${c.gold}`, overflow: 'hidden', textAlign: right ? 'right' : 'left' });
  const word: React.CSSProperties = { ...WIDE, fontSize: 71, fontWeight: 900, lineHeight: 1, letterSpacing: '-0.01em', color: '#E3AD5B', marginTop: 17, whiteSpace: 'nowrap' };
  return (
    <div style={{ position: 'absolute', left: 960 - W / 2, top: 540 - H / 2, width: W, height: H }}>
      <div style={{ position: 'absolute', inset: -90, clipPath: `inset(0 ${W / 2 - half + (open < 1 ? 90 : 0)}px 0 ${W / 2 - half + (open < 1 ? 90 : 0)}px)` }}>
        <div style={{ position: 'absolute', inset: 90, background: gold, boxShadow: '0 34px 90px rgba(0,0,0,.6), 0 0 46px rgba(227,173,91,.35)' }} />
        <div style={{ position: 'absolute', inset: 99, background: '#040A2C', overflow: 'hidden' }}>
          <div style={side(false)}>
            <div style={{ transform: `translateX(${(1 - text) * 104}%)` }}>
              <div style={word}>TEVIS’</div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 13, marginTop: 13, fontSize: 28, fontWeight: 750, letterSpacing: '0.1em', color: '#E3AD5B' }}><XMark h={28} color="#fff" /><Play h={26} /><span>@FUNOFINVESTING</span></div>
            </div>
          </div>
          <div style={side(true)}>
            <div style={{ transform: `translateX(${(1 - text) * -104}%)` }}>
              <div style={word}>CHANNEL</div>
              <div style={{ marginTop: 17, fontSize: 20, fontWeight: 550, letterSpacing: '0.062em', color: '#E3AD5B', whiteSpace: 'nowrap' }}>TECH, STOCKS, INVESTING, FINANCIAL ANALYSIS</div>
            </div>
          </div>
          {glint > 0 && glint < 1 ? <div style={{ position: 'absolute', top: -60, bottom: -60, left: -300 + glint * (W + 500), width: 150, transform: 'skewX(-24deg)', background: 'linear-gradient(90deg, transparent, rgba(255,236,196,.26), transparent)' }} /> : null}
        </div>
      </div>
      <div style={{ position: 'absolute', left: W / 2 - 192, top: H / 2 - 192, width: 384, height: 384, borderRadius: '50%', background: gold, opacity: Math.min(1, pop * 2.5), transform: `scale(${1.5 - 0.5 * pop})`, boxShadow: '0 0 60px rgba(227,173,91,.5), 0 20px 60px rgba(0,0,0,.5)' }}>
        <Img src={staticFile(portrait)} style={{ position: 'absolute', left: 10, top: 10, width: 364, height: 364, borderRadius: '50%' }} />
      </div>
    </div>
  );
};

/** Drops out from under the card, gets clicked, turns red and rings its bell. */
const SubscribeButton: React.FC<{ c: Clean; at: number }> = ({ c, at }) => {
  const t = c.s - at, W = 560, H = 122, click = 0.95, k = t - click;
  if (t <= 0) return null;
  const drop = 1 - Math.exp(-6.2 * t) * Math.cos(8.5 * t), red = c.go(at + click + 0.04, 0.42), hand = pull((t - 0.3) / 0.6), gone = c.go(at + click + 0.75, 0.35);
  const squeeze = k > -0.1 && k < 0.32 ? 1 - 0.09 * Math.sin((Math.PI * (k + 0.1)) / 0.42) : 1, kick = k > 0.2 ? 0.05 * Math.exp(-7 * (k - 0.2)) * Math.sin(16 * (k - 0.2)) : 0;
  const ring = k - 0.35, swing = ring > 0 ? 26 * Math.exp(-ring * 2) * Math.sin(ring * 20) : 0, wave = Math.min(1, Math.max(0, k / 0.7)), far = 1 - (1 - wave) ** 3;
  const label: React.CSSProperties = { position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 22, fontSize: 48, fontWeight: 800, letterSpacing: '0.04em' };
  return (
    <div style={{ position: 'absolute', left: 960 - W / 2, top: 776, width: W, height: H, opacity: Math.min(1, t * 9), transform: `translateY(${(1 - drop) * -170}px)` }}>
      {wave > 0 && wave < 1 ? (
        <svg width={W} height={H} style={{ position: 'absolute', inset: 0, overflow: 'visible' }}>
          <rect x={-far * 46} y={-far * 46} width={W + far * 92} height={H + far * 92} rx={24 + far * 40} fill="none" stroke="#FF4A63" strokeWidth={9 * (1 - wave)} opacity={1 - wave} />
          {Array.from({ length: 14 }, (_, i) => {
            const a = (i / 14) * 2 * Math.PI + 0.2, x = Math.cos(a), y = Math.sin(a), px = W / 2 + x * (W / 2 + 20 + far * 96), py = H / 2 + y * (H / 2 + 20 + far * 96), l = 34 * (1 - wave);
            return <line key={i} x1={px} y1={py} x2={px + x * l} y2={py + y * l} stroke={i % 2 ? c.gold : '#FF4A63'} strokeWidth={7} strokeLinecap="round" opacity={1 - wave * wave} />;
          })}
        </svg>
      ) : null}
      <div style={{ position: 'absolute', inset: 0, borderRadius: 24, overflow: 'hidden', transform: `scale(${squeeze + kick})`, background: '#0A1140', boxShadow: `0 20px 50px rgba(0,0,0,.5), 0 0 ${44 * red}px rgba(232,28,58,${0.6 * red})` }}>
        <div style={{ position: 'absolute', inset: 0, background: 'linear-gradient(180deg, #F2273F, #C9102C)', clipPath: `circle(${red * 105}% at 68% 62%)` }} />
        <div style={{ ...label, color: c.gold, opacity: 1 - red, transform: `translateY(${-red * 70}px)` }}><Play h={42} />SUBSCRIBE</div>
        <div style={{ ...label, color: '#fff', opacity: red, transform: `translateY(${(1 - red) * 70}px)` }}>
          <div style={{ height: 54, transform: `rotate(${swing}deg)`, transformOrigin: '50% 10%' }}><Bell size={54} color="#fff" /></div>SUBSCRIBED
        </div>
        <div style={{ position: 'absolute', inset: 0, borderRadius: 24, boxSizing: 'border-box', border: `4px solid ${c.mix('#FF7B8C', 100 * red, c.gold)}` }} />
      </div>
      <svg width={70} height={70} viewBox="0 0 24 24" style={{ position: 'absolute', left: W * 0.68 + (1 - hand) * 460, top: H * 0.56 + (1 - hand) * 250 + gone * 30, opacity: Math.min(1, hand * 4) * (1 - gone), transform: `scale(${k > -0.1 && k < 0.14 ? 0.86 : 1})`, transformOrigin: '20% 10%', filter: 'drop-shadow(0 5px 9px rgba(0,0,0,.55))' }}>
        <path d="M5 2.5 19.5 14.2l-6.7.7 3.7 7-2.9 1.5-3.6-7.1L5 20.8z" fill="#fff" stroke="#0A1140" strokeWidth={1.3} strokeLinejoin="round" />
      </svg>
    </div>
  );
};

/** The opening of every video: the picture pulls back into a reel of earlier videos, then the channel card lands on it and the subscribe button drops out from under the card. */
export const ReelTitle: React.FC<{ props: Data }> = ({ props: p }) => {
  const c = useClean(), files = (v: unknown) => (Array.isArray(v) ? v.map(str).filter(Boolean) : []);
  const back = pull((c.s - 0.1) / 2.5), zoom = Math.exp(Math.log(FAR) * back) * (1 - 0.05 * Math.max(0, c.s - 2.3) / 5), at = Number(p.cardAt ?? 4.1);
  const roll = 2100 * (1 - pull((c.s - 0.1) / 3)) - c.s * 230, dim = c.go(at - 0.1, 0.7), end = Math.max(0, (c.s - (c.d - 0.22)) / 0.22);
  return (
    <AbsoluteFill style={{ overflow: 'hidden', background: '#02040F', color: c.ink, fontFamily: c.font }}>
      <div style={{ position: 'absolute', left: 0, top: 0, width: FW, height: FH, transformOrigin: '50% 50%', transform: `scale(${zoom})` }}>
        <Strip c={c} x={-COL} files={files(p.left)} shift={roll + ROW / 2} />
        <Strip c={c} x={COL} files={files(p.right)} shift={-roll + ROW / 2} />
        <Strip c={c} x={0} files={[str(p.now), ...files(p.middle)]} shift={0} lit={Math.max(0.001, Math.min(1, back * 2.2))} />
      </div>
      <AbsoluteFill style={{ opacity: back, background: 'radial-gradient(1300px 800px at 50% 50%, transparent 45%, rgba(2,4,15,.5) 100%)' }} />
      <AbsoluteFill style={{ background: c.bg, opacity: 0.36 * dim }} />
      <SubscribeButton c={c} at={at + 1.05} />
      <Plate c={c} at={at} portrait={str(p.face)} />
      <AbsoluteFill style={{ background: '#02040F', opacity: Math.min(1, end) }} />
    </AbsoluteFill>
  );
};
