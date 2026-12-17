import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const ChapterIndex = ({props: p}: {props: Data}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

  const heading=(kicker:unknown,title:unknown,aux:unknown='')=><g {...rise(0,.12)}>
    <rect x="100" y="75" width="16" height="30" fill={gold}/>
    {tag(kicker,138,101,885)}
    {tag(aux,1820,101,740,dim,27,'end')}
    {txt(title,96,208,76,1725,ink,740)}
    {rule(100,252,1720)}
  </g>;

  const items: Data[]=Array.isArray(p.items)?p.items.slice(0,4):[];
  const w=1720/Math.max(items.length,1);
  const active=Math.min(items.length-1,Math.max(0,Math.floor((t-.02)*items.length/.76)));
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',opacity:exitOp}}>
    {backdrop}{heading('Agenda',p.heading,'Chapter   '+String(active+1).padStart(2,'0'))}
    {items.map((item,i)=>{
      const x=110+w*i, number=String(i+1).padStart(2,'0');
      const from=Number.isFinite(item.delaySec)?Math.min(.47,item.delaySec*fps/durationInFrames):i*.075;
      const k=ease(.76*i/items.length,.76*i/items.length+.085)*(1-ease(.76*(i+1)/items.length,.76*(i+1)/items.length+.08));
      return <g key={i} {...rise(from,.145,55)}>
        {panel(x,360-16*k,w-20,493,gold,active===i?1:.32)}
        {txt(number,x+43,520,139,w-102,active===i?gold:dim,730)}
        {rule(x+43,577,w-109)}
        {rule(x+43,577,(w-109)*ease(.76*i/items.length,.76*(i+1)/items.length),gold,1,6)}
        {txt(item.title,x+43,681,49,w-108,ink,700)}
        {txt(item.subtitle,x+43,758,34,w-108,dim,500)}
      </g>;
    })}
  </svg>;
};
