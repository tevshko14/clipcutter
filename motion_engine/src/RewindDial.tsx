import React from 'react';
import { Easing, interpolate, useCurrentFrame, useVideoConfig } from 'remotion';
import { useMotionTheme } from './theme';

// The dial is a scrub control. Its unnumbered marks never claim elapsed dates.
export const RewindDial: React.FC<{props: Record<string, any>}> = ({props:p}) => {
  const b = useMotionTheme(), frame = useCurrentFrame();
  const {fps, durationInFrames} = useVideoConfig();
  const t = frame / Math.min(fps * 5.5, durationInFrames);
  const span = (a:number,z:number) => interpolate(t,[a,z],[0,1],{
    extrapolateLeft:'clamp', extrapolateRight:'clamp', easing:Easing.inOut(Easing.cubic),
  });
  const travel = span(.035,.344), lock = span(.265,.405), value = span(.29,.475);
  const kicker = span(.005,.135), date = String(p.targetDate || 'Earlier').toUpperCase();
  const exitOp = interpolate(frame, [Math.max(12, durationInFrames - 12), durationInFrames], [1, 0], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  const pad = Math.max(0, Math.min(80, Number(b.safeAreaPadding || 0)));
  const ticker = String(p.ticker || '').replace(/^\$/,'').toUpperCase();
  const amount = String(p.priceText ?? '—'), company = String(p.companyName || ticker);
  const gold = b.isPaper ? b.goldMid : b.goldBright, ink = b.text, muted = b.textMuted;
  const id = React.useId().replace(/\W/g,'');
  const at = (deg:number,r:number) => [Math.cos(deg*Math.PI/180)*r,Math.sin(deg*Math.PI/180)*r];
  const angle = 46 - 272*travel;
  const dateSize = Math.min(184, 1340 / Math.max(date.length,1));
  const mark = 1710-travel*1470;
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',fontFamily:b.fontSans,opacity:exitOp}}>
    <defs>
      <radialGradient id={id+'bg'} cx="74%" cy="42%" r="72%">
        <stop stopColor={b.bgNavy}/><stop offset="1" stopColor={b.bgDeep}/>
      </radialGradient>
      <radialGradient id={id+'halo'}>
        <stop stopColor={gold} stopOpacity=".13"/><stop offset="1" stopColor={gold} stopOpacity="0"/>
      </radialGradient>
      <clipPath id={id+'date'}><rect x="116" y="309" width="935" height="209"/></clipPath>
      <clipPath id={id+'value'}><rect x="-264" y="-118" width="528" height="180"/></clipPath>
    </defs>
    <rect width="1920" height="1080" fill={`url(#${id}bg)`}/>
    <circle cx="1435" cy="466" r="586" fill={`url(#${id}halo)`}/>
    <g opacity={kicker} transform={`translate(${126-36*(1-kicker)} 0)`}>
      <g fill={gold}><path d="M40 145V193L4 169Z M80 145V193L44 169Z"/></g>
      <text x="105" y="182" fontSize="37" letterSpacing="6" fontWeight="700" fill={gold}>REWIND</text>
      <path d="M0 230H822" stroke={muted} strokeWidth="2" opacity=".55"/>
      <text x="0" y="296" fontFamily={b.fontMono} fontSize="29" letterSpacing="3" fill={muted}>HISTORICAL SNAPSHOT</text>
    </g>
    <g clipPath={`url(#${id}date)`} fill={ink} fontWeight="800" letterSpacing="-7">
      <text x="116" y={472-240*travel} fontSize="170" opacity={1-travel}>TODAY</text>
      <text x="116" y={472+236*(1-travel)} fontSize={dateSize}>{date}</text>
    </g>
    <g opacity={lock} transform={`translate(${128 + pad} ${606+(1-lock)*24})`}>
      {ticker && <>
        <rect y="-52" width={Math.max(144,ticker.length*33+46)} height="73" rx="8" fill={gold}/>
        <text x={Math.max(144,ticker.length*33+46)/2} textAnchor="middle" fontWeight="780" fontSize="43" fill={b.isPaper?'#fff':b.inkOnBrightAccent}>{ticker}</text>
      </>}
      <text x={ticker ? Math.max(144,ticker.length*33+46)+26 : 0} fontSize={Math.min(48,1020/Math.max(1,company.length))} fill={ink} fontWeight="500">{company}</text>
    </g>
    <g transform="translate(1435 466)">
      {[277,336,372].map(r=><circle key={r} r={r} fill="none" stroke={muted} strokeWidth="1.6" opacity=".24"/>)}
      <g transform={`rotate(${(1-travel)*100})`} opacity={kicker}>
        {Array.from({length:120},(_,i)=>{
          const [x1,y1]=at(i*3,i%10===0?288: i%5===0?301:312);
          const [x2,y2]=at(i*3,324);
          return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} stroke={i%10===0?gold:muted}
            strokeWidth={i%5===0?4:2} opacity={i%5===0?1:.58}/>;
        })}
      </g>
      <circle r="351" pathLength="360" stroke={gold} strokeWidth="8" strokeLinecap="round"
        strokeDasharray={`${272*travel} 361`} fill="none" transform="rotate(46) scale(1 -1)"/>
      <g transform={`rotate(${angle})`}><circle cx="351" r="23" fill={gold} opacity=".23"/><circle cx="351" r="12" fill={gold}/></g>
      <g textAnchor="middle">
        <path opacity={1-lock} d="M-10 -42V42L-72 0Z M65 -42V42L3 0Z" fill={gold}/>
        <g opacity={value} clipPath={`url(#${id}value)`}>
          <text y={43+118*(1-value)} fontSize={Math.min(151,746/Math.max(amount.length,1))}
            fill={gold} fontWeight="800" letterSpacing="-6">{amount}</text>
        </g>
        <text y="117" fill={ink} opacity={value} fontSize={Math.min(34,720/Math.max(1,String(p.subLabel||'').length))}>{p.subLabel}</text>
      </g>
    </g>
    <g opacity={kicker}>
      <path d="M128 920H1792" stroke={muted} opacity=".65" strokeWidth="2"/>
      {Array.from({length:105},(_,i)=><path key={i} d={`M${128+i*16} 920v-${i%5===0?28:13}`} stroke={muted} strokeWidth="2" opacity=".65"/>)}
      <line x1={mark} x2="1710" y1="920" y2="920" stroke={gold} strokeWidth="5"/>
      <path d={`M${mark} 927v-70m-13 -6h26l-13 17z`} fill={gold} stroke={gold} strokeWidth="5"/>
      <g fontFamily={b.fontMono} fontWeight="600" fontSize="29" letterSpacing="2">
        <text x="128" y="990" fill={gold} opacity={lock}>{date}</text>
        <text x="1792" y="990" textAnchor="end" fill={muted}>TODAY</text>
      </g>
    </g>
  </svg>;
};
