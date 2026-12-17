import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const ConvictionBands = ({props: p}: {props: Data}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

  const heading=(kicker:unknown,title:unknown,aux:unknown='')=><g {...rise(0,.12)}>
    <rect x="100" y="75" width="16" height="30" fill={gold}/>
    {tag(kicker,138,101,885)}
    {tag(aux,1820,101,740,dim,27,'end')}
    {txt(title,96,208,76,1725,ink,740)}
    {rule(100,252,1720)}
  </g>;

  const reasons:string[]=Array.isArray(p.reasons)?p.reasons.slice(0,4):[];
  const score=Number(p.score), scored=p.score!=null&&String(p.score).trim()&&Number.isFinite(score)&&score>=0&&score<=100;
  const precise=scored && String(p.rubric||'').trim();
  const band=scored?(score<=34?0:score>=68?2:1):-1;
  const target=precise?score/100:(band+.5)/3;
  const angle=Math.PI*(1+target*ease(.07,.405));
  const polar=(a:number,r:number)=>[515+r*Math.cos(a),720+r*Math.sin(a)];
  const to=(a:number)=>polar(Math.PI*(1+a),340).join(' ');
  const [x,y]=polar(angle,298);
  const tones=[down,gold,up];
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',opacity:exitOp}}>
    {backdrop}{heading(p.pill,p.title,p.ticker)}
    <g {...rise(.025)}>
      {[p.leftLabel||'Bearish',p.midLabel||'Neutral',p.rightLabel||'Bullish'].map((label,i)=>{
        const lx=[236,515,794][i],ly=724;
        return <g key={i}>
          <path d={'M'+to(i/3+.008)+' A340 340 0 0 1 '+to((i+1)/3-.008)} fill="none"
            stroke={tones[i]} strokeWidth="58" opacity={i===band?1:.44}/>
          {tag(label,lx,ly+58,228,tones[i],31,'middle')}
        </g>;
      })}
      {scored&&<g><path d={'M515 720L'+x+' '+y} stroke={ink} strokeWidth="9" strokeLinecap="round"/>
        <circle cx="515" cy="720" r="20" fill={ink}/></g>}
      {txt(p.verdict,515,887,65,765,tones[band]||gold,760,'middle')}
      {precise&&txt(score+' / 100   ·   '+p.rubric,515,959,31,783,dim,550,'middle')}
    </g>
    {reasons.map((v,i)=>{
      const at=.105+i*.46/Math.max(1,reasons.length-1), step=608/reasons.length;
      const hot=ease(at,at+.09)*(i===reasons.length-1?1:1-ease(at+.46/(reasons.length-1),at+.46/(reasons.length-1)+.1));
      return <g key={i} {...rise(at,.1)}>
        {panel(963,329+i*step,848,step-19,gold,.24+hot*.76)}
        {tag('0'+(i+1),997,328+(i+.5)*step,80,gold,32)}
        {block(v,1086,319+(i+.5)*step,42,682,2,ink,600)}
      </g>;
    })}
  </svg>;
};
