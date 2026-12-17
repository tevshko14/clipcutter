import React from 'react';
import { Easing, interpolate, useCurrentFrame, useVideoConfig } from 'remotion';
import { useMotionTheme } from './theme';

export const MoveBadge:React.FC<{props:Record<string,any>}>=({props:p})=>{
  const b=useMotionTheme(),frame=useCurrentFrame(),{fps,durationInFrames}=useVideoConfig();
  const t=frame/Math.min(durationInFrames,5.5*fps);
  const f=(a:number,z:number)=>interpolate(t,[a,z],[0,1],{easing:Easing.out(Easing.cubic),extrapolateLeft:'clamp',extrapolateRight:'clamp'});
  const raw=String(p.badgeText??'').trim();
  // Never synthesize prices, a percentage or a price path from sentiment.
  const match=raw.match(/^([+\-−]?\s*\d+(?:[.,]\d+)?\s*%)\s*(.*)$/);
  const num=match?match[1].replace(/^-/,'−'):raw;
  const flat=!!match && !/[1-9]/.test(num);
  const up=match&&/^[−+-]/.test(num)?num[0]==='+':p.bullish===true;
  const accent=flat?b.textMuted:b.isPaper?(up?'#007456':'#ab283f'):(up?b.bullish:'#ff797d');
  const side=String(p.overlaySide||'right').toLowerCase()==='left'?-1:1;
  const open=f(.005,.16), reveal=f(.09,.245), settle=f(.185,.34);
  const exitProgress = interpolate(frame, [Math.max(12, durationInFrames - 11), durationInFrames], [0, 1], {
    easing: Easing.in(Easing.cubic), extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  const vis = open * (1 - exitProgress);
  const pad = Math.max(0, Math.min(72, Number(b.safeAreaPadding || 0)));
  const kicker=String(p.pill || 'PRICE MOVE').toUpperCase();
  const title=String(p.leftLabel||'');
  const windowLabel=String(p.period||'');
  const x=side===1?(1268 - pad):(84 + pad), y=211 + Math.round(pad * 0.4);
  const id=React.useId().replace(/\W/g,'');
  const height=windowLabel?426:360;
  return <svg width="1920" height="1080" viewBox="0 0 1920 1080" style={{position:'absolute',inset:0,fontFamily:b.fontSans}}>
    <defs>
      <linearGradient id={id+'glass'} x2="1" y2="1">
        <stop stopColor={b.isPaper?'#fffef7':b.bgCardElevated}/><stop offset="1" stopColor={b.isPaper?'#f5f3ea':b.bgDeep}/>
      </linearGradient>
      <clipPath id={id+'reveal'}><rect x="0" y="95" width="564" height="155"/></clipPath>
    </defs>
    <g opacity={vis} transform={`translate(${x+side*(1-open)*78 + side*exitProgress*56} ${y})`}>
      <rect x="5" y="14" width="562" height={height} fill="#000" opacity=".19" rx="26"/>
      <rect width="568" height={height} rx="26" fill={`url(#${id}glass)`} fillOpacity=".975" stroke={b.textMuted} strokeOpacity=".48" strokeWidth="2"/>
      <path d="M43 96H525" stroke={b.textMuted} opacity=".3" strokeWidth="2"/>
      <circle cx="54" cy="56" r="9" fill={accent}/>
      <text x="80" y="66" fontFamily={b.fontMono} fontWeight="700" letterSpacing="1.3" fontSize={Math.min(28,643/kicker.length)} fill={b.text}>{kicker}</text>
      <g clipPath={`url(#${id}reveal)`}>
        <text x="35" y={224+(1-reveal)*120} fontSize={Math.min(139,(match?678:778)/Math.max(num.length,1))}
          letterSpacing={match?'-6':'-1'} fontWeight="790" fill={accent}>{num||'—'}</text>
      </g>
      {match&&!flat&&<g transform={`translate(482 179) scale(1 ${up?-1:1})`} opacity={reveal}>
        <circle r="43" fill={accent} opacity=".16"/>
        <path d={`M0 -22V${22*reveal}M-19 ${22*reveal-19}L0 ${22*reveal}L19 ${22*reveal-19}`}
          fill="none" stroke={accent} strokeWidth="7" strokeLinecap="round" strokeLinejoin="round"/>
      </g>}
      <g opacity={settle} transform={`translate(0 ${(1-settle)*14})`}>
        <text x="43" y="285" fill={b.text} fontSize={Math.min(36,831/Math.max(title.length,1))} fontWeight="580">{title}</text>
        <text x="43" y="330" fill={accent} fontSize={Math.min(27,770/Math.max(1,match?.[2].length||0))} fontWeight="650">{match?.[2]}</text>
        {windowLabel&&<g>
          <path d="M43 356H525" stroke={b.textMuted} opacity=".38" strokeWidth="2"/>
          <text x="43" y="400" fill={b.textMuted} fontFamily={b.fontMono} fontSize={Math.min(27,770/windowLabel.length)}>{windowLabel}</text>
        </g>}
      </g>
    </g>
  </svg>;
};
