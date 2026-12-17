import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const ObservedTrace = ({props: p}: {props: Data}) => {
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

  const bottom=valid?Math.min(...points):0, top=valid?Math.max(...points):0;
  const ticks=top===bottom?[.5]:[0,.5,1];
  const axis=(v:number)=>v.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:v<1?6:2});
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',opacity:exitOp}}>
    {backdrop}
    <g {...rise(0)}>
      {tag([p.ticker,p.exchange].filter(Boolean).join('   /   '),100,102,950)}
      {txt(p.companyName,95,192,73,1250)}
      {tag([p.timeframe,end].filter(Boolean).join('   ·   '),1815,112,600,dim,34,'end')}
      {rule(100,244,1720)}
    </g>
    {valid&&<g {...rise(.055)}>
      {txt(price(quote),94,393,129,774,ink,780)}
      {txt(signed((quote/first-1)*100),1810,386,89,565,dir(quote),700,'end')}
      {tag('Change from start',1810,291,610,dim,27,'end')}
      {txt('Start   '+price(first),267,501,34,588,dim,540)}
      {tag('Net move',1040,291,316,dim,27,'middle')}
      {txt((quote>first?'+':quote<first?'−':'')+axis(Math.abs(quote-first)),1040,387,52,318,dir(quote),650,'middle')}
      {txt('End   '+price(last),1807,501,34,590,dir(last),580,'end')}
      {ticks.map(k=>{
        const y=544+310*(.08+.84*k);
        return <g key={k}>
          {txt(axis(top-(top-bottom)*k),219,y+11,32,137,dim,550,'end',b.fontMono)}
          {rule(239,y,18,dim,.65,3)}
        </g>;
      })}
    </g>}
    {plot(267,544,1535,310)}
    {tag(start,264,913,628,dim,31)}
    {tag(end,1812,913,628,dim,31,'end')}
    {rule(100,951,1720)}
    {txt(credit,108,1014,32,1250,dim,550)}
    {tag('Price history',1815,1014,426,gold,25,'end')}
  </svg>;
};
