import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const SpokenQuote = ({props:p,transparent}: {props:Data; transparent:boolean}) => {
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
  // Layout remains in the 1080-unit design space for both 9:16 and square cuts.
  const compact=height/width<1.28;
  const safe=!compact && Boolean(p.presenterSafe);
  const y0=compact?76:safe?188:265;
  const scale=compact?.83:safe?.79:1;
  const content=(children:React.ReactNode) =>
    <svg width={width} height={height} viewBox={'0 0 1080 '+1080*height/width} style={{position:'absolute',inset:0,opacity:exitOp}}>
      {!transparent&&backdrop}
      <g transform={'translate('+(540*(1-scale))+' '+y0+') scale('+scale+')'}>{children}</g>
    </svg>;
  const label=(caption:unknown)=> <g {...rise(0)}>
    {tag(p.ticker,79,78,238,gold,44)}
    {tag(caption,980,78,652,ink,37,'end')}
    {rule(79,118,900)}
  </g>;

  const quote=String(p.quote||'').trim();
  const sentences=typeof Intl.Segmenter==='function'?Array.from(new Intl.Segmenter('en',{granularity:'sentence'}).segment(quote),s=>s.segment.trim()):[quote];
  const line=sentences.find(s=>s.toLowerCase().includes(String(p.highlightPhrase||'').toLowerCase()))||sentences[0]||'';
  return content(<>
    {label(p.kicker||'Excerpt')}
    <g {...rise(.025)}>
      {txt('“',82,283,139,196,gold,710,'start',b.fontSerif)}
      {excerpt(line,95,498,79,844,4)}
    </g>
    <g {...rise(.244)}>
      {rule(94,734,852)}
      {txt(p.speaker,92,831,58,845,ink,705)}
      {txt(p.role,94,899,38,834,gold,650)}
      {txt(p.source,94,973,41,840,dim,520)}
    </g>
  </>);
};
