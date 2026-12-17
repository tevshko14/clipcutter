import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';
import { PipCutoutShell } from './templates';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const PairedPip = ({props: p}: {props: Data}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

  const rows:Data[]=(Array.isArray(p.rows)?p.rows:[]).slice(0,4);
  const h=512/Math.max(1,rows.length);
  return <PipCutoutShell maskId={id+'slot'} ticker={p.ticker} kicker={p.kicker} footerNote={p.footerNote} accentColor={gold}>
    <svg viewBox="0 0 692 736" width="692" height="736" style={{flexShrink:0,opacity:exitOp}}>
      <g {...rise(0)}>
        {block(p.title,19,60,52,648,2)}
        {tag(p.leftLabel||'Strength',19,173,310,up,35)}
        {tag(p.rightLabel||'Risk',668,173,310,down,35,'end')}
      </g>
      {rows.map((r,i)=><g key={i} transform={'translate(0 '+(206+i*h)+')'}>
        <g {...rise(.086+i*.425/Math.max(1,rows.length-1))}>
          {rule(20,0,650)}
          {tag(r.metric,20,39,641,dim,26)}
          <path d={'M345 52v'+(h-69)} stroke={dim} opacity=".45" strokeWidth="2"/>
          {block(r.leftShort||r.leftVal,20,h*.664,Math.min(44,h*.285),305,2,ink)}
          {block(r.rightShort||r.rightVal,670,h*.664,Math.min(44,h*.285),305,2,ink,630,'end')}
        </g>
      </g>)}
    </svg>
  </PipCutoutShell>;
};
