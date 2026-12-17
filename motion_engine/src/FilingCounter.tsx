import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const FilingCounter = ({props: p}: {props: Data}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

  const input=p.toValue ?? p.statNumber;
  const goal=Number(input), initial=Number(p.fromValue ?? 0);
  const precision=Number.isInteger(p.decimals)? Math.min(8,Math.max(0,p.decimals)) :
    Math.min(8,(String(goal).split('.')[1]||'').length);
  const count=ease(.09,.49);
  const current=count>=1?goal:(Number.isFinite(initial)?initial:0)*(1-count)+goal*count;
  const format=(n:number)=>String(p.prefix??'')+n.toLocaleString('en-US',{minimumFractionDigits:precision,maximumFractionDigits:precision})+String(p.suffix??'');
  const shown=input!=null && String(input).trim() && Number.isFinite(goal) ? format(current) : '—';
  const tone=accent(p.sentiment);

  const filing=Boolean(p.docTitle && p.showDocument!==false), mid=filing?1258:960;
  const spread=ease(.015,.245);
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',opacity:exitOp}}>
    {backdrop}
    {filing&&<g {...rise(0,.16,100)}>
      {[3,2,1,0].map(i=><g key={i} transform={'rotate('+((i*5-5)*spread)+' 396 814)'}>
        <rect x={162+i*8} y="230" width="457" height="614" rx="6" fill={['#f8f5ec','#ced2db','#959eaf','#56657e'][i]} stroke="#596273" strokeWidth="2"/>
      </g>)}
      <g transform={'rotate('+(-5*spread)+' 396 814)'}>
        {txt(p.docHeader,202,300,26,378,'#252e48',600,'start',b.fontSerif)}
        {rule(202,332,372,'#243348',.6)}
        {block(p.docTitle,202,509,55,371,3,'#172134',700,'start',b.fontSerif)}
        {rule(202,675,80,'#bc8537',1,8)}
        {txt(p.docSub,202,748,28,374,'#323e50',500)}
      </g>
    </g>}
    <g {...rise(.02)}>
      {tag(p.pill,mid,filing?345:314,1020,gold,38,'middle')}
      {txt(shown,mid,622,filing?226:286,filing?1065:1660,tone,770,'middle')}
      {rule(mid-135*count,689,270*count,tone,.95,7)}
    </g>
    <g {...rise(.21)}>{block(p.statUnit,mid,793,60,filing?1091:1570,2,ink,620,'middle')}</g>
  </svg>;
};
