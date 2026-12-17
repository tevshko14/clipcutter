import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const ColumnFocus = ({props: p}: {props: Data}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

  const heading=(kicker:unknown,title:unknown,aux:unknown='')=><g {...rise(0,.12)}>
    <rect x="100" y="75" width="16" height="30" fill={gold}/>
    {tag(kicker,138,101,885)}
    {tag(aux,1820,101,740,dim,27,'end')}
    {txt(title,96,208,76,1725,ink,740)}
    {rule(100,252,1720)}
  </g>;

  const cols:string[]=(Array.isArray(p.columns)?p.columns:[]).slice(0,5);
  const rows:Data[]=(Array.isArray(p.rows)?p.rows:[]).slice(0,6);
  const w=1135/Math.max(1,cols.length), h=524/Math.max(1,rows.length);
  const label=[p.estimateYear,p.asOf?'As of '+p.asOf:''].filter(Boolean).join('   ·   ');
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',opacity:exitOp}}>
    {backdrop}{heading(p.kicker,p.title,label)}
    {tag('Company',108,348,530,dim)}
    {rows.map((r,i)=>{
      const y=390+i*h;
      return <g key={i} {...rise(.02+i*.032)}>
        {r.highlight&&panel(92,y,1734,h-8,gold,.93,10)}
        {!r.highlight&&rule(102,y+h-5,1716)}
        {tag(r.ticker,127,y+h*.59,128,r.highlight?gold:dim,33)}
        {txt(r.name,282,y+h*.59,40,356,ink,550)}
      </g>;
    })}
    {cols.map((col,i)=>{
      const x=680+w*i, step=.69/cols.length, at=.03+i*step;
      const focus=ease(at,at+.073)*(i===cols.length-1?1:1-ease(at+step,at+step+.073));
      return <g key={i} {...rise(.025)}>
        <rect x={x+6} y="279" width={w-12} height="649" rx="14" fill={gold} opacity={.13*focus}/>
        {rule(x+14,371,(w-28)*focus,gold,1,6)}
        {tag(col,x+w-26,348,w-50,ink,29,'end')}
        {rows.map((r,j)=><g key={j} {...rise(.02+j*.032)}>
          {txt(r.values?.[i]??'—',x+w-26,390+h*(j+.59),43,w-50,r.highlight?gold:ink,600,'end',b.fontMono)}
        </g>)}
      </g>;
    })}
    {txt(p.footerNote,108,1002,33,1612,dim,520)}
  </svg>;
};
