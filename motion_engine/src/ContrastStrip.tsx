import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const ContrastStrip = ({props:p,transparent}: {props:Data; transparent:boolean}) => {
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

  const y=Number(p.topY??(compact?78:181));
  const h=p.caption?278:121;
  return <svg width={width} height={height} viewBox={'0 0 1080 '+1080*height/width} style={{position:'absolute',inset:0,opacity:exitOp}}>
    <g transform={'translate(62 '+y+')'}>
      <g {...rise(.01,.122,-40)}>
        <rect width="897" height={h} fill="#0a1225" fillOpacity=".94" rx="20" stroke="#bfccdc" strokeWidth="2"/>
        <rect x="0" y="24" width="10" height={h-48} rx="5" fill="#f5c36d"/>
        {tag(p.sourceLabel||'Clip',48,77,593,'#ffda99',38)}
        {tag(p.ticker,843,77,190,'#f6f9ff',42,'end')}
        {p.caption&&<g {...rise(.088)}>
          {rule(49,111,793,'#bcd3ee',.52)}
          {block(p.caption,47,191,56,799,2,'#ffffff',680)}
        </g>}
      </g>
    </g>
  </svg>;
};
