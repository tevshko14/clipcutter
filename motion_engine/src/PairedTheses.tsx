import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const PairedTheses = ({props: p}: {props: Data}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

  const heading=(kicker:unknown,title:unknown,aux:unknown='')=><g {...rise(0,.12)}>
    <rect x="100" y="75" width="16" height="30" fill={gold}/>
    {tag(kicker,138,101,885)}
    {tag(aux,1820,101,740,dim,27,'end')}
    {txt(title,96,208,76,1725,ink,740)}
    {rule(100,252,1720)}
  </g>;

  const rows: string[][]=[p.bullPoints,p.bearPoints].map(s=>Array.isArray(s)?s.slice(0,4):[]);
  const n=Math.max(1,...rows.map(a=>a.length)), h=488/n;
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',opacity:exitOp}}>
    {backdrop}{heading(p.kicker,p.title,p.ticker)}
    {[up,down].map((color,i)=>{
      const x=103+884*i;
      return <g key={i} {...rise(.01)}>
        {tag(i?'Bear case':'Bull case',x,340,822,color,42)}
        {rows[i].map((v,j)=>{
          const at=.085+j*.46/n, y=385+j*h;
          const focus=ease(at,at+.08)*(1-ease(at+.46/n,at+.46/n+.065));
          return <g key={j} {...rise(at,.094)}>
            {panel(x,y,832,h-16,color,.2+.8*focus)}
            <rect x={x+20} y={y+22} width="6" height={h-60} fill={color}/>
            {block(v,x+57,y+h/2-8,Math.min(42,h*.29),735,2,ink,580)}
          </g>;
        })}
      </g>;
    })}
    <g {...rise(.56,.115)}>
      {rule(100,889,1720,gold,.75,3)}
      {tag('Bottom line',104,972,265)}
      {txt(p.verdictNote,389,975,43,1420)}
    </g>
  </svg>;
};
