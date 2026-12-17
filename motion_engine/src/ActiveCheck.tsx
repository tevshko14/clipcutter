import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const ActiveCheck = ({props: p}: {props: Data}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

  const list:Data[]=(Array.isArray(p.items)?p.items:[]).slice(0,5).map((v:any)=>typeof v==='string'?{text:v}:v);
  const slots=Math.min(p.captionsPresent?2:4,list.length);
  const at=(item:Data,i:number)=>Number.isFinite(item.delaySec)?item.delaySec*fps/durationInFrames:.04+i*.61/list.length;
  const active=list.reduce((a,item,i)=>t>=at(item,i)?i:a,-1);
  const top=Math.max(0,active-slots+1);
  const x=p.overlaySide==='left'?83:1157;
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',opacity:exitOp}}>
    <g transform={'translate('+x+' 184)'}>
      <g {...rise(0)}>
        {panel(0,0,681,136+slots*111,gold,.62)}
        {tag(p.pill,40,72,466)}
        {tag(Math.max(0,active+1)+' / '+list.length,636,72,123,dim,27,'end')}
      </g>
      {list.slice(top,top+slots).map((item,j)=>{
        const i=top+j, tone=item.positive===false?down:up;
        const e=ease(at(item,i),at(item,i)+.06);
        return <g key={i} transform={'translate(34 '+(107+j*111)+')'} opacity={i===active?e:i<active ? .57:.21}>
          <rect width="613" height="98" rx="13" fill={tone} opacity={i===active ? .19:.06}/>
          <circle cx="48" cy="49" r="24" stroke={tone} fill="none" strokeWidth="4"/>
          <path d={item.positive===false?'M48 35V52M48 62v1':'M36 48l9 10 17-20'} fill="none" stroke={tone} strokeWidth="6" strokeLinecap="round" pathLength="1" strokeDasharray={e+' 2'}/>
          {block(item.text,94,49,36,498,2,ink,620)}
        </g>;
      })}
    </g>
  </svg>;
};
