import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const SpeakerFirst = ({props: p}: {props: Data}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

  // Preserve the supplied words. Match the emphasis to the same span even on a line break.
  function excerpt(copy: string, x:number, cy:number, max:number, w:number, lines:number) {
    const s=copy.trim().replace(/\s+/g,' '), phrase=String(p.highlightPhrase||'').trim().replace(/\s+/g,' ');
    const a=phrase?s.toLowerCase().indexOf(phrase.toLowerCase()):-1;
    const font=b.fontSerif;
    const {rows,size}=wrap(s,max,w,lines,600,font);
    const cue=Number.isFinite(p.highlightSec)?p.highlightSec*fps/Math.max(1,durationInFrames):.27;
    const to=a<0?-1:a+phrase.length*ease(cue,cue+.19);
    let offset=0;
    return rows.map((row,i)=>{
      const y=cy+size*((i-(rows.length-1)/2)*1.22+.32);
      const low=Math.max(0,a-offset), high=Math.min(row.length,to-offset);
      const span=(n:number)=>measure(row.slice(0,Math.max(0,n)),size,600,font);
      const left=span(low), right=span(Math.floor(high))+(span(Math.ceil(high))-span(Math.floor(high)))*(high-Math.floor(high));
      offset+=row.length+1;
      return <g key={i}>
        {high>low&&<g><rect x={x+left} y={y-.8*size} width={Math.max(0,right-left)} height={size} fill={gold} opacity=".22"/>
          {rule(x+left,y+size*.19,Math.max(0,right-left),gold,.92,5)}</g>}
        {txt(row,x,y,size,w,ink,600,'start',font)}
      </g>;
    });
  }

  const speaker=String(p.speaker??'');
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',opacity:exitOp}}>
    {backdrop}
    <g {...rise(0)}>
      {tag(p.kicker,124,155,1040)}
      {tag(p.ticker,1789,155,510,dim,31,'end')}
      {rule(125,200,1667)}
      <circle cx="203" cy="326" r="70" fill={gold}/>
      {txt(speaker.split(/\s+/).map(s=>s[0]).slice(0,2).join(''),203,344,51,108,b.isPaper?'white':'#101830',700,'middle')}
      {txt(speaker,317,316,59,701)}
      {txt(p.role,317,378,34,734,dim,530)}
      {tag('Source',1786,310,653,gold,26,'end')}
      {txt(p.source,1786,370,38,681,ink,570,'end')}
    </g>
    <g {...rise(.07,.145,49)}>
      {txt('“',119,658,184,140,gold,600,'start',b.fontSerif)}
      {excerpt(String(p.quote||''),252,655,86,1511,2)}
      {rule(126,898,1662)}
    </g>
  </svg>;
};
