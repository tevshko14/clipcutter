import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';
import { PipCutoutShell } from './templates';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const DatedPip = ({props: p}: {props: Data}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

  // A position is an observation index. Never interpolate a new close or assume a currency.
  const points: number[] = Array.isArray(p.pricePoints) ? p.pricePoints : [];
  const valid = points.length>=2 && points.every(v=>typeof v==='number' && Number.isFinite(v) && v>0);
  const dates: string[] = Array.isArray(p.priceDates) && p.priceDates.length===points.length ? p.priceDates.map(String) : [];
  const labels: string[] = Array.isArray(p.dateLabels) ? p.dateLabels.map(String) : [];
  const start = dates[0] || p.startDate || labels[0] || 'Start';
  const end = dates.at(-1) || p.asOf || p.endDate || labels.at(-1) || 'End';
  const credit = String(p.priceSource || p.source || 'Supplied series');
  const first=points[0], last=points.at(-1) ?? 0;
  const price=(v:number)=> formatMoney(v, p.currency);
  const signed=(v:number)=> (v>0?'+':v<0?'−':'')+Math.abs(v).toFixed(1)+'%';
  const dir=(v:number)=>v>first?up:v<first?down:dim;
  const progress=ease(.075,.53);
  const pos=progress*Math.max(0,points.length-1);
  const quote=points[Math.floor(pos)];
  function plot(x:number,y:number,w:number,h:number,events:number[]=[]){
    if(!valid) return txt('Price series unavailable',x+w/2,y+h/2,40,w,dim,600,'middle');
    const lo=Math.min(...points), hi=Math.max(...points);
    const X=(n:number)=>x+w*n/(points.length-1);
    const Y=(v:number)=>y+h*(hi===lo ? .5:.92-.84*(v-lo)/(hi-lo));
    const line=points.map((v,i)=>(i?'L':'M')+X(i)+' '+Y(v)).join(' ');
    const idx=Math.floor(pos);
    const tip=Y(points[idx])+((pos-idx)*(Y(points[Math.min(points.length-1,idx+1)])-Y(points[idx])));
    const tone=dir(last);
    return <g>
      <defs>
        <clipPath id={id+'sweep'}><rect x={x-4} width={w*progress+4} y={y-6} height={h+12}/></clipPath>
        <linearGradient id={id+'wash'} x2="0" y2="1">
          <stop stopColor={tone} stopOpacity=".32"/><stop offset="1" stopColor={tone} stopOpacity=".015"/>
        </linearGradient>
      </defs>
      {[0,.25,.5,.75,1].map(v=><g key={v}>{rule(x,y+h*v,w,dim,.18)}</g>)}
      <path d={'M'+x+' '+Y(first)+'h'+w} stroke={dim} strokeDasharray="6 9" strokeWidth="2"/>
      <g clipPath={'url(#'+id+'sweep)'}>
        <path d={line+'V'+(y+h)+'H'+x+'Z'} fill={'url(#'+id+'wash)'}/>
        <path d={line} stroke={tone} strokeWidth="7" strokeLinejoin="round" fill="none"/>
      </g>
      <circle cx={X(pos)} cy={tip} r="24" fill={tone} opacity=".23"/>
      <circle cx={X(pos)} cy={tip} r="12" fill={tone} stroke={ink} strokeWidth="3"/>
      {events.map((n,i)=>n<0||n>pos?null:<g key={i}>
        <circle cx={X(n)} cy={Y(points[n])} r="24" fill={gold} stroke={b.bgNavy} strokeWidth="4"/>
        {txt(i+1,X(n),Y(points[n])+10,29,35,b.isPaper?'white':'#10162a',800,'middle')}
      </g>)}
    </g>;
  }

  return <PipCutoutShell maskId={id+'slot'} ticker={p.ticker} kicker={[p.timeframe,'Price history'].filter(Boolean).join('  ·  ')}
    footerNote={p.companyName||'Price history'} accentColor={valid?dir(last):gold}>
    <svg viewBox="0 0 692 736" width="692" height="736" style={{flexShrink:0,opacity:exitOp}}>
      <g {...rise(.02)}>
        {block(p.headline,19,64,54,653,2)}
        {valid&&txt(price(quote),16,225,81,400,ink,730)}
        {valid&&txt(signed(100*(quote/first-1)),669,216,54,226,dir(quote),700,'end')}
      </g>
      {plot(30,276,627,223)}
      {tag(start,23,552,298,dim,28)}
      {tag(end,666,552,298,dim,28,'end')}
      <g {...rise(.32)}>
        {rule(21,581,647)}
        {block(p.brief||p.callout,22,639,31,645,2,ink,550)}
        {txt(credit,22,716,27,640,dim,530)}
      </g>
    </svg>
  </PipCutoutShell>;
};
