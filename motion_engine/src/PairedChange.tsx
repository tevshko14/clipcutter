import React from 'react';
import { Easing, interpolate, useCurrentFrame, useVideoConfig } from 'remotion';
import { useMotionTheme } from './theme';

type Reading={period:string;a:number;b:number};
function compare(rows:unknown) {
  if (!Array.isArray(rows)||rows.length<2||!rows.every(r=>r&&typeof r.period==='string'&&r.period.trim()&&
      [r.a,r.b].every(v=>Number.isFinite(v)&&v>0)))return null;
  if(new Set(rows.map(r=>r.period.trim())).size!==rows.length)return null;
  const start:Reading=rows[0],end:Reading=rows[rows.length-1];
  const changes=[100*(end.a/start.a-1),100*(end.b/start.b-1)];
  return changes.every(Number.isFinite)?{start,end,changes}:null;
}
const format=(n:number)=>{
  const abs=Math.abs(n);
  if(abs>0&&abs<.05)return (n<0?'−':'+')+abs.toPrecision(2)+'%';
  return (n>0?'+':n<0?'−':'')+abs.toLocaleString('en-US',{maximumFractionDigits:1})+'%';
};

// Only the first and last paired periods enter the calculation. No path between
// points is inferred. Without pairs this is a quotation of the supplied thesis.
export const PairedChange:React.FC<{props:Record<string,any>}>=({props:p})=>{
  const b=useMotionTheme(),frame=useCurrentFrame(),{fps,durationInFrames}=useVideoConfig();
  const t=frame/Math.min(7*fps,durationInFrames);
  const f=(a:number,z:number)=>interpolate(t,[a,z],[0,1],{easing:Easing.inOut(Easing.cubic),extrapolateLeft:'clamp',extrapolateRight:'clamp'});
  const paired=compare(p.observations), ink=b.text, gold=b.isPaper?b.goldMid:b.goldBright;
  const title=String(p.title||'Price vs. fundamentals'), caption=String(p.subtitle||'');
  const note=String(p.gapSub||p.gapTitle||caption||'');
  const match=note.match(/^([+\-−]?\d+(?:[.,]\d+)?(?:[x×%]))\s+(.+)$/i);
  const body=(match?match[2]:note).split(/,\s*(?=.)/);
  const remarks=body.length>1?[body[0]+',',body.slice(1).join(', ')]:body;
  const labels=[String(p.topSeries||'Fundamentals'),String(p.bottomSeries||'Share price')];
  const extent=Math.max(1,...(paired?.changes||[]).map(Math.abs));
  const hasNegative=paired?.changes.some(n=>n<0), hasPositive=paired?.changes.some(n=>n>0);
  const origin=hasNegative?(hasPositive?875:1405):345;
  const length=hasNegative&&hasPositive?530:1060;
  const head=f(0,.13), reveal=f(.115,.34);
  const exitOp = interpolate(frame, [Math.max(12, durationInFrames - 12), durationInFrames], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const hasAttemptedObs = Array.isArray(p.observations) ? p.observations.length > 0 : p.observations != null;
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',fontFamily:b.fontSans,opacity:exitOp}}>
    <rect width="1920" height="1080" fill={b.bgNavy}/>
    <path d="M0 0H1920V14H0Z" fill={gold}/>
    <g transform={`translate(0 ${(1-head)*40})`} opacity={head}>
      <rect x="108" y="82" width="56" height="10" fill={b.bullish}/>
      <rect x="108" y="103" width="38" height="10" fill={gold}/>
      <text x="190" y="111" fontFamily={b.fontMono} fill={gold} letterSpacing="4" fontWeight="650" fontSize="32">{p.pill || 'RELATIVE CHANGE'}</text>
      <text x="1810" y="111" fontFamily={b.fontMono} textAnchor="end" fontSize="31" fill={b.textMuted}>
        {paired?paired.start.period+'   →   '+paired.end.period:'INVESTMENT THESIS'}
      </text>
      <text x="104" y="237" fill={ink} fontWeight="770" fontSize={Math.min(84,2900/title.length)} letterSpacing="-2">{title}</text>
      <text x="110" y="315" fill={b.textMuted} fontSize={Math.min(42,2960/Math.max(caption.length,1))}>{caption}</text>
      <path d="M110 373H1810" stroke={b.textMuted} opacity=".42" strokeWidth="2"/>
    </g>
    {paired ? <g>
      <line x1={origin} x2={origin} y1="430" y2="855" stroke={b.textMuted} strokeDasharray="6 8" strokeWidth="2"/>
      <text x={origin} y="892" textAnchor="middle" fontSize="30" fill={b.textMuted}>0%</text>
      {paired.changes.map((value,i)=>{
        const y=550+i*244, progress=f(.09+i*.145,.33+i*.145), color=i?gold:b.bullish;
        const w=length*(value/extent)*progress;
        return <g key={i} opacity={f(.065+i*.145,.16+i*.145)}>
          <text x="110" y={y-65} fill={ink} fontSize={Math.min(48,1850/labels[i].length)} fontWeight="580">{labels[i]}</text>
          <line x1="110" x2="1405" y1={y} y2={y} stroke={b.textMuted} opacity=".16" strokeWidth="22"/>
          <line x1={origin} x2={origin+w} y1={y} y2={y} stroke={color} strokeWidth="23"/>
          <circle cx={origin+w} cy={y} r="23" fill={color} stroke={b.bgNavy} strokeWidth="6"/>
          <text x="1810" y={y+14} opacity={f(.23+i*.145,.33+i*.145)} textAnchor="end"
            fontSize={Math.min(104,610/format(value).length)} fill={color} fontWeight="750" letterSpacing="-3">{format(value)}</text>
        </g>;
      })}
    </g>:<g>
      {match&&<g transform={`translate(0 ${(1-reveal)*48})`} opacity={reveal}>
        <text x="371" y="755" fontSize={Math.min(370,927/match[1].length)} textAnchor="middle" fill={b.bullish} fontWeight="800" letterSpacing="-19">{match[1]}</text>
        <path d={`M685 ${650-158*reveal}V${650+158*reveal}`} stroke={gold} strokeWidth="5"/>
      </g>}
      {remarks.map((text,i)=>{
        const show=f(.17+i*.105,.33+i*.105);
        return <text key={i} x={match?761:108} y={remarks.length>1?615+144*i:693} opacity={show}
          transform={`translate(${(1-show)*54} 0)`} fontSize={Math.min(132,(match?1910:2960)/Math.max(1,text.length))}
          fill={i===0?ink:gold} fontFamily={b.fontSerif} fontStyle={i?'italic':'normal'}>{text}</text>;
      })}
    </g>}
    <path d="M110 924H1810" stroke={b.textMuted} opacity=".42" strokeWidth="2"/>
    <g opacity={f(.36,.52)} fontFamily={b.fontMono} fontSize="29" fontWeight="500">
      <text x="110" y="993" fill={b.textMuted}>{paired?String(p.priceSource||'Supplied observations'):(hasAttemptedObs?'Paired values unavailable':String(p.gapTitle||'THESIS'))}</text>
      <text x="1810" y="993" textAnchor="end" fill={gold}>{paired?'PERIOD CHANGE':labels.join('   /   ')}</text>
    </g>
  </svg>;
};
