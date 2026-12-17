import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const ConciseHook = ({props:p,transparent}: {props:Data; transparent:boolean}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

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

  const y=Number(p.topY??(compact?79:177));
  const start=Number(p.enterSec??0)*fps/durationInFrames;
  const stop=p.exitSec==null?1.1:Number(p.exitSec)*fps/durationInFrames;
  const title=String(p.headline||'');
  const text=wrap(title,73,805,2,750);
  const secondary=p.subline && !p.crowded && text.rows.length<=1 && !p.captionsPresent;
  const h=247+(text.rows.length>1?78:0)+(secondary?62:0);
  const color=accent(p.sentiment);
  return <svg width={width} height={height} viewBox={'0 0 1080 '+1080*height/width} style={{position:'absolute',inset:0,opacity:exitOp}}>
    <g transform={'translate(67 '+y+')'} opacity={1-ease(stop-.075,stop)}>
      <g {...rise(start,.112,-56)}>
        {panel(0,0,909,h,color,.71,27)}
        <rect x="0" y="33" width="9" height={h-66} rx="4" fill={color}/>
        {tag(p.ticker,54,82,221,color,43)}
        {tag(p.kicker,851,82,565,dim,35,'end')}
        {rule(53,112,803)}
        {block(title,53,text.rows.length>1?214:178,73,805,2,ink,750)}
        {secondary&&txt(p.subline,55,263,39,785,dim,550)}
      </g>
    </g>
  </svg>;
};
