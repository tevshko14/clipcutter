import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const PeriodBug = ({props: p}: {props: Data}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

  const change=String(p.change||'');
  const tone=/^[−-]/.test(change)?down:/^\+/.test(change)?up:accent(p.sentiment);
  const x=p.overlaySide==='right'?1240:72;
  const second=[p.period,p.asOf].filter(Boolean).join('  ·  ')||p.sublabel;
  const slide=ease(.27,.38);
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',opacity:exitOp}}>
    <g transform={'translate('+x+' 70)'}>
      <g {...rise(0,.126,-26)}>
        {panel(0,0,607,second?168:104,tone,.75,18)}
        <rect x="20" y="24" width="7" height="55" rx="3" fill={tone}/>
        {txt(p.ticker,47,69,51,160)}
        {txt(p.price,230,69,41,171,ink,550)}
        {txt(change,569,69,46,145,tone,730,'end')}
        {second&&<g transform={'translate(0 '+(30*(1-slide))+')'} opacity={slide}>
          {rule(40,95,525)}
          {tag(second,42,143,520,dim,32)}
        </g>}
      </g>
    </g>
  </svg>;
};
