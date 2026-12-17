import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const ResultSplit = ({props:p,transparent}: {props:Data; transparent:boolean}) => {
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

  const labels=[p.leftLabel||p.beforeLabel||'Expected',p.rightLabel||p.afterLabel||'Actual'];
  const values=[p.leftValue??p.beforeValue,p.rightValue??p.afterValue];
  const split=ease(.12,.386), x=968-438*split;
  const tone=accent(p.sentiment);
  return content(<>
    {label(p.kicker||p.metric)}
    {p.metric&&p.kicker&&block(p.metric,530,212,56,859,2,ink,710,'middle')}
    {panel(81,310,898,425)}
    <defs><clipPath id={id+'actual'}><rect x={x} y="312" width={980-x} height="421"/></clipPath></defs>
    <g clipPath={'url(#'+id+'actual)'}><rect x="530" y="313" width="447" height="418" fill={tone} opacity=".136"/></g>
    {[0,1].map(i=>{
      const center=i?754:305;
      return <g key={i} {...rise(i ? .269 : .025,.119)}>
        {tag(labels[i],center,421,373,i?tone:dim,36,'middle')}
        {txt(values[i],center,575,112,386,i?tone:ink,770,'middle')}
        {txt(i?p.rightSub||p.afterSub:p.leftSub||p.beforeSub,center,663,31,380,dim,510,'middle')}
      </g>;
    })}
    <path d={'M'+x+' 296v452'} stroke={gold} strokeWidth="6" opacity={ease(.083,.15)}/>
    <circle cx={x} cy="521" r="15" fill={gold} opacity={ease(.083,.15)}/>
    <g {...rise(.413)}>{block(p.verdict||p.takeaway,530,867,58,854,2,ink,640,'middle')}</g>
  </>);
};
