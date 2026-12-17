import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const EventPins = ({props: p}: {props: Data}) => {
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
  const heading=(kicker:unknown,title:unknown,aux:unknown='')=><g {...rise(0,.12)}>
    <rect x="100" y="75" width="16" height="30" fill={gold}/>
    {tag(kicker,138,101,885)}
    {tag(aux,1820,101,740,dim,27,'end')}
    {txt(title,96,208,76,1725,ink,740)}
    {rule(100,252,1720)}
  </g>;

  const events:Data[]=(Array.isArray(p.catalysts)?p.catalysts:[]).slice(0,4);
  const pins=events.map(c=>c.date && dates.filter(d=>d===c.date).length===1?dates.indexOf(c.date):-1);
  const step=582/Math.max(events.length,1);
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',opacity:exitOp}}>
    {backdrop}{heading([p.ticker,p.companyName].filter(Boolean).join('   /   '),p.headline,p.timeframe)}
    <g {...rise(.015)}>
      {panel(98,308,920,625)}
      {tag(['Closing price',end].filter(Boolean).join('   ·   '),152,383,782,dim)}
      {valid&&txt(price(last),148,494,98,750,dir(last),740)}
      {plot(166,553,781,235,pins)}
      {tag(start,154,866,380,dim)}
      {tag(end,958,866,371,dim,30,'end')}
    </g>
    {tag(pins.every(n=>n<0)?'Hypotheses':'Events & hypotheses',1095,361,720,gold,36)}
    {events.map((c,i)=>{
      const at=Number.isFinite(c.delaySec)?Math.min(.57,c.delaySec*fps/durationInFrames):.1+.12*i;
      return <g key={i} transform={'translate(1095 '+(402+i*step)+')'}>
        <g {...rise(at)}>
          {rule(0,0,728)}
          {tag('0'+(i+1)+'   /   '+(c.date||'Hypothesis')+(c.tag?'   ·   '+c.tag:''),0,step*.246,713,dim,26)}
          {txt(c.title,0,step*.556,Math.min(47,.28*step),718)}
          {txt(c.subtitle,0,step*.824,Math.min(32,.208*step),718,dim,480)}
        </g>
      </g>;
    })}
    {txt(credit,112,1014,30,1260,dim,500)}
  </svg>;
};
