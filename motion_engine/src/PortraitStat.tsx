import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const PortraitStat = ({props:p,transparent}: {props:Data; transparent:boolean}) => {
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

  const tiles:Data[]=Array.isArray(p.tiles)?p.tiles.slice(0,3):[];
  const pop=1+.033*Math.sin(Math.PI*ease(.46,.59));
  return content(<>
    <defs><radialGradient id={id+'light'}>
      <stop stopColor={tone} stopOpacity=".18"/><stop offset="1" stopColor={tone} stopOpacity="0"/>
    </radialGradient></defs>
    <ellipse cx="530" cy="524" rx="588" ry="514" fill={'url(#'+id+'light)'}/>
    {label(p.kicker)}
    <g {...rise(.045)}>
      {block(p.headline,530,274,77,890,2,ink,680,'middle')}
      <g transform={'translate(530 524) scale('+pop+')'}>
        {txt(shown,0,87,275,907,tone,790,'middle')}
      </g>
    </g>
    <g {...rise(.22)}>
      {block(p.statUnit,530,725,57,883,2,ink,600,'middle')}
      {rule(291,828,478,tone,.95,7)}
      {txt(p.sourceTag,530,914,39,892,dim,570,'middle')}
    </g>
    {!safe&&!compact&&tiles.map((a,i)=><g key={i} {...rise(.34+i*.08)}>
      {txt(a.label,85,1042+i*83,38,523,dim)}
      {txt(a.value,964,1042+i*83,42,317,accent(a.tone),670,'end')}
    </g>)}
  </>);
};
