import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const ExactCounter = ({props:p,transparent}: {props:Data; transparent:boolean}) => {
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

  const target=typeof p.goal==='number'&&Number.isFinite(p.goal)&&p.goal>0&&goal>=0&&Number.isFinite(goal)?p.goal:null;
  // Roll only the changing digits. At the final beat use the exact supplied value.
  const interval=4, stop=Math.floor((durationInFrames-1)*.49);
  const slice=Math.floor(frame/interval)*interval;
  const reading=(f:number)=>format(initial+(goal-initial)*ease(.09,.49,f/Math.max(1,durationInFrames-1)));
  const rolling=frame<stop && Number.isFinite(goal) && Number.isFinite(initial) && shown!=='—';
  const before=rolling?reading(slice):shown, after=rolling?reading(slice+interval):shown;
  const position=ease(slice,Math.min(stop,slice+interval),frame);
  const digits=Array.from((before.length===after.length?after:shown));
  const widths=digits.map(char=>measure(/\d/.test(char)?'0':char,100,790));
  const total=widths.reduce((sum,w)=>sum+w,0), size=Math.min(248,86500/Math.max(1,total));
  const landing=1+.045*Math.sin(Math.PI*ease(.48,.62));
  return content(<>
    {label(p.kicker)}
    <g {...rise(.06)}>
      {tag(p.sublabel||p.context,540,304,877,dim,43,'middle')}
      <g transform={'translate(540 494) scale('+landing+')'}>
        <defs><clipPath id={id+'drum'}><rect x="-466" y="-169" width="932" height="298"/></clipPath></defs>
        <g clipPath={'url(#'+id+'drum)'}>
          {digits.map((char,i)=>{
            const x=(widths.slice(0,i).reduce((sum,w)=>sum+w,0)+widths[i]/2-total/2)*size/100;
            const moving=before.length===after.length && before[i]!==char && /\d/.test(char);
            return <g key={i} transform={'translate('+x+' '+(moving?-298*position:0)+')'}>
              {txt(moving?before[i]:char,0,84,size,300,tone,790,'middle')}
              {moving&&txt(char,0,382,size,300,tone,790,'middle')}
            </g>;
          })}
        </g>
      </g>
      {block(p.label||p.title,540,709,71,884,2,ink,650,'middle')}
    </g>
    {target!==null&&<g {...rise(.185)}>
      {rule(98,862,856,dim,.4,14)}
      {rule(98,862,856*Math.max(0,Math.min(1,current/target)),tone,1,14)}
      <path d="M955 834v56" stroke={ink} strokeWidth="5"/>
      {tag('Goal   '+format(target),956,950,835,ink,36,'end')}
    </g>}
  </>);
};
