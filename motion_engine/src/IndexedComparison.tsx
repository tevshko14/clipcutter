import React from 'react';
import { Easing, interpolate, useCurrentFrame, useVideoConfig } from 'remotion';

type Observation = {period:string; a:number; b:number};

// Inputs are matched, evenly spaced observations. Each series starts at 100.
export const IndexedComparison: React.FC<{props:Record<string,any>}> = ({props:p}) => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const exitOp = interpolate(frame, [Math.max(12, durationInFrames - 10), durationInFrames], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const rows:Observation[] = Array.isArray(p.observations)?p.observations:[];
  const valid = rows.length>=2 && rows.length<=24 && rows.every(r=>r && r.period && Number.isFinite(r.a)
    && Number.isFinite(r.b) && r.a>0 && r.b>0) && new Set(rows.map(r=>r.period)).size===rows.length;
  if (!valid) return <div style={{padding:110,font:'600 52px system-ui',color:'#fff',background:'#0c1932'}}>
    Provide 2–24 positive paired observations with distinct period labels.
  </div>;
  const a=rows.map(r=>100*r.a/rows[0].a), b=rows.map(r=>100*r.b/rows[0].b);
  const low=Math.min(...a,...b), high=Math.max(...a,...b);
  const step = Math.max(1,Math.ceil((high-low)/20)*5);
  const min = 100 - step*Math.max(1,Math.ceil((100-low)/step));
  const max = 100 + step*Math.max(1,Math.ceil((high-100)/step));
  const ticks = Array.from({length:1+(max-min)/step},(_,j)=>min+j*step);
  const x=(i:number)=>194+1506*i/(rows.length-1), y=(v:number)=>804-436*(v-min)/(max-min);
  const progress=interpolate(frame/durationInFrames,[.08,.63],[0,1],
    {extrapolateLeft:'clamp',extrapolateRight:'clamp',easing:Easing.inOut(Easing.cubic)});
  const u=progress*(rows.length-1), k=Math.floor(u);
  const mint='#62e1c2', gold='#ffcc7b', dim='#adbdce', white='#f3f4ee';
  const delta=(s:number[])=>{const v=s[s.length-1]-100;return (v>0?'+':'')+v.toFixed(1)+'%'};
  const series=[{name:p.topSeries||'Series A',s:a,c:mint},{name:p.bottomSeries||'Series B',s:b,c:gold}];
  return <svg viewBox="0 0 1920 1080" width={1920} height={1080} style={{display:'block',background:'#0b1930',fontFamily:'Helvetica Neue, Arial, sans-serif',fontVariantNumeric:'tabular-nums',opacity:exitOp}}>
    <text x="99" y="103" fontSize={32} fill={dim} letterSpacing={4}>RELATIVE PERFORMANCE    /    START = 100</text>
    <text x="96" y="210" fontSize={73} letterSpacing={-2} fontWeight="700" fill={white}>{p.title || 'Relative growth'}</text>
    {ticks.map(v=><g key={v}>
      <line x1="194" x2="1750" y1={y(v)} y2={y(v)} stroke={v===100?"#718499":"#314055"} strokeWidth="2"/>
      <text x="161" y={y(v)+10} fill={dim} fontSize="28" textAnchor="end">{v}</text>
    </g>)}
    <line x1="194" x2="1750" y1={y(100)} y2={y(100)} stroke="#a9b7ca" strokeDasharray="5 10" strokeWidth="3"/>
    {series.map(({name,s,c},i)=>{
      const head=s[k]+((s[k+1]??s[k])-s[k])*(u-k);
      const points=s.slice(0,k+1).map((v,j)=>x(j)+','+y(v)).concat(x(u)+','+y(head)).join(' ');
      return <g key={i}>
        <g transform={'translate('+(106+860*i)+' 293)'}>
          <line x1="0" x2="95" y1="-12" y2="-12" stroke={c} strokeDasharray={i?'17 9':undefined} strokeWidth="8"/>
          <text x="118" y="0" fill={white} fontSize="38">{name}</text>
          <text x="748" y="1" fill={c} fontSize="51" fontWeight="700" textAnchor="end">{delta(s)}</text>
        </g>
        <polyline points={points} strokeWidth={9} stroke={c} strokeDasharray={i?'24 14':undefined} fill="none" strokeLinejoin="round"/>
        <circle cx={x(u)} cy={y(head)} r={13} fill={c} stroke="#0b1930" strokeWidth="5"/>
      </g>;
    })}
    {rows.map((r,i)=>(i===0||i===rows.length-1||rows.length<=7||i===Math.floor(rows.length/2))
       ?<text x={x(i)} y="878" key={i} fontSize={30} fill={dim} textAnchor="middle">{r.period}</text>:null)}
    <path d="M100 926H1820" stroke="#5a6a7e" strokeWidth="2"/>
    <text x="100" y="998" fontSize="34" fill={dim}>{p.priceSource || 'Supplied observations'}</text>
    <text x="1820" y="998" textAnchor="end" fontSize="33" fill={white}>{rows.length} matched periods</text>
  </svg>;
};
