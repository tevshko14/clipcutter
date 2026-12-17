import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const EqualCases = ({props: p}: {props: Data}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

  const heading=(kicker:unknown,title:unknown,aux:unknown='')=><g {...rise(0,.12)}>
    <rect x="100" y="75" width="16" height="30" fill={gold}/>
    {tag(kicker,138,101,885)}
    {tag(aux,1820,101,740,dim,27,'end')}
    {txt(title,96,208,76,1725,ink,740)}
    {rule(100,252,1720)}
  </g>;

  const cases: Data[]=(Array.isArray(p.scenarios)?p.scenarios:[]).slice(0,4);
  const w=1720/Math.max(1,cases.length);
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',opacity:exitOp}}>
    {backdrop}{heading(p.kicker,p.title,[p.ticker,p.currentPrice].filter(Boolean).join('   /   '))}
    {cases.map((c,i)=>{
      const x=111+i*w, mid=x+w/2-11;
      const tone=/bear|down/i.test(c.tier)?down:/bull|up/i.test(c.tier)?up:gold;
      const range=Array.isArray(c.targetRange)&&c.targetRange.length===2?c.targetRange.join(' – '):'';
      return <g key={i} {...rise(.025+i*.046)}>
        {panel(x,332,w-22,621,dim,.45)}
        {rule(x+39,370,w-100,tone,1,6)}
        {tag(c.tier,mid,452,w-120,tone,33,'middle')}
        <g {...rise(.126)}>
          {txt(range||c.target,mid,589,108,w-103,ink,720,'middle')}
          {txt(p.horizon,mid,653,33,w-99,dim,570,'middle')}
          {txt(range?c.returnRange:c.upside,mid,728,43,w-103,tone,650,'middle')}
        </g>
        <g {...rise(.29+i*.091)}>
          {rule(x+44,770,w-113)}
          {tag('Assumption',mid,824,w-118,dim,26,'middle')}
          {block(c.assumption,mid,885,34,w-100,2,ink,570,'middle')}
        </g>
      </g>;
    })}
  </svg>;
};
