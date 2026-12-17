import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const MovingMilestone = ({props: p}: {props: Data}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

  const heading=(kicker:unknown,title:unknown,aux:unknown='')=><g {...rise(0,.12)}>
    <rect x="100" y="75" width="16" height="30" fill={gold}/>
    {tag(kicker,138,101,885)}
    {tag(aux,1820,101,740,dim,27,'end')}
    {txt(title,96,208,76,1725,ink,740)}
    {rule(100,252,1720)}
  </g>;

  const events: Data[]=(Array.isArray(p.events)?p.events:[]).slice(0,5);
  const w=1720/Math.max(events.length,1);
  const phase=ease(.08,.655)*Math.max(0,events.length-1);
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',opacity:exitOp}}>
    {backdrop}{heading(p.pill,p.title)}
    {rule(100+w/2,433,w*(events.length-1),dim,.35,6)}
    {rule(100+w/2,433,w*phase,gold,1,7)}
    {events.map((event,i)=>{
      const x=100+i*w, center=x+w/2, hot=Math.max(0,1-Math.abs(phase-i));
      const tone=accent(event.sentiment);
      return <g key={i} {...rise(.025+.038*i)}>
        {tag(event.date,center,365,w-34,tone,43,'middle')}
        <circle cx={center} cy="433" r={15+15*hot} fill={tone} stroke={b.bgNavy} strokeWidth="6"/>
        <g transform={'translate(0 '+(-23*hot)+')'}>
          {panel(x+11,529,w-22,350,tone,.22+.77*hot)}
          {tag('0'+(i+1),x+48,598,w-94,tone)}
          {block(event.title,x+48,691,51,w-96,2)}
          {block(event.subtitle,x+48,804,34,w-96,2,dim,480)}
        </g>
      </g>;
    })}
    <circle cx={100+w/2+w*phase} cy="433" r="40" fill="none" stroke={gold} strokeWidth="4"/>
  </svg>;
};
