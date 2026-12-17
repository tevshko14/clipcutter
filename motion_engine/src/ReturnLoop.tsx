import React from 'react';
import { Easing, interpolate, useCurrentFrame, useVideoConfig } from 'remotion';
import { useMotionTheme } from './theme';

type Node = {step?:string;title?:string;subtitle?:string;metric?:string};
const point=(angle:number,r:number) => [r*Math.cos(angle*Math.PI/180),r*Math.sin(angle*Math.PI/180)];
const xy=(a:number,r:number)=>point(a,r).join(' ');

// Each arrow hands off to the next. The last one visibly returns to step one.
const segment=(start:number,sweep:number)=>{
  const end=start+sweep, neck=Math.max(start,end-11);
  return `M${xy(start,316)} A316 316 0 0 1 ${xy(neck,316)} L${xy(neck,339)} L${xy(end,267)}
    L${xy(neck,193)} L${xy(neck,216)} A216 216 0 0 0 ${xy(start,216)} L${xy(start+7,266)}Z`;
};
export const ReturnLoop:React.FC<{props:Record<string,any>}>=({props:p})=>{
  const b=useMotionTheme(), frame=useCurrentFrame(),{durationInFrames,fps}=useVideoConfig();
  const t=frame/Math.min(7*fps,durationInFrames);
  const f=(a:number,z:number)=>interpolate(t,[a,z],[0,1],{easing:Easing.inOut(Easing.cubic),extrapolateLeft:'clamp',extrapolateRight:'clamp'});
  const group:Node[]=Array.isArray(p.nodes)?p.nodes.filter((v:unknown)=>v&&typeof v==='object').slice(0,4):[];
  const n=group.length, sweep=360/Math.max(2,n);
  const colors=b.isPaper?['#975920','#007363','#254b9c','#904965']:[b.goldBright,b.bullish,b.goldMid,b.bearish];
  const exitOp = interpolate(frame, [Math.max(12, durationInFrames - 12), durationInFrames], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const ink=b.text, dim=b.textMuted;
  const title=String(p.title||'How the cycle works'), note=String(p.cycleNote||'');
  const kicker=String(p.kicker||'BUSINESS CYCLE').toUpperCase().trim().split(/\s+/);
  const split=Math.ceil(kicker.length/2);
  const central=[kicker.slice(0,split).join(' '),kicker.slice(split).join(' ')].filter(Boolean);
  const id=React.useId().replace(/\W/g,'');
  const step=604/Math.max(n,1);
  return <svg width="1920" height="1080" viewBox="0 0 1920 1080" style={{display:'block',fontFamily:b.fontSans,opacity:exitOp}}>
    <defs>
      <radialGradient id={id+'sky'} cx=".26" cy=".5" r=".58"><stop stopColor={b.bgNavy}/><stop offset="1" stopColor={b.bgDeep}/></radialGradient>
      <radialGradient id={id+'glow'}><stop stopColor={colors[2]} stopOpacity=".15"/><stop offset="1" stopColor={colors[2]} stopOpacity="0"/></radialGradient>
    </defs>
    <rect width="1920" height="1080" fill={`url(#${id}sky)`}/>
    <circle cx="494" cy="536" r="495" fill={`url(#${id}glow)`}/>
    <g opacity={f(0,.122)}>
      <text x="105" y="149" fill={ink} fontSize={Math.min(76,2910/title.length)} fontWeight="730" letterSpacing="-1.6">{title}</text>
      <path d="M106 201H1814" stroke={dim} strokeWidth="1.5" opacity=".48"/>
    </g>
    {n<2?<text x="110" y="560" fill={ink} fontSize="52">Add at least two stages</text>:<>
      <g transform="translate(493 551)">
        <g opacity={f(0,.12)}>
          <circle r="266" stroke={dim} strokeWidth="100" opacity=".087" fill="none"/>
          <circle r="348" stroke={dim} strokeDasharray="2 12" strokeWidth="4" opacity=".42" fill="none"/>
          <circle r="188" stroke={dim} strokeWidth="1.5" opacity=".4" fill="none"/>
        </g>
        {group.map((node,i)=>{
          const start=-90+i*sweep, a=.04+i*.37/n, enter=f(a,a+.58/n);
          const mid=start+sweep*.47,[x,y]=point(mid,266);
          return <g key={i}>
            {enter*sweep>2&&<path fill={colors[i]} opacity={Math.min(1,enter*3)} d={segment(start,sweep*enter-1.5)}/>}
            <text x={x} y={y+15} fontSize="42" fontFamily={b.fontMono} fontWeight="750" textAnchor="middle"
              fill={b.isPaper?'white':'#0b162a'} opacity={f(a+.27/n,a+.45/n)}>{String(node.step||i+1).padStart(2,'0').slice(0,3)}</text>
          </g>;
        })}
        <g opacity={f(.38,.56)} textAnchor="middle">
          <path d="M-48 -66C-48 -102 -18 -95 0 -69S48 -38 48 -68S18 -102 0 -69S-48 -38 -48 -66"
            stroke={colors[0]} strokeWidth="9" fill="none" strokeLinecap="round" strokeLinejoin="round"/>
          {central.map((text,i)=><text key={i} y={central.length===1?48:17+51*i} fill={ink} fontSize={Math.min(46,456/Math.max(text.length,1))} fontWeight="750" letterSpacing="1">{text}</text>)}
        </g>
      </g>
      {group.map((node,i)=>{
        const a=.04+.37*i/n, enter=f(a,a+.128), color=colors[i];
        const name=String(node.title||''), sub=String(node.subtitle||''), metric=String(node.metric||'');
        const y=246+(i+.5)*step;
        const metricFont = Math.min(42, 533 / Math.max(metric.length, 1));
        const metricReserve = metric ? Math.min(340, metric.length * metricFont * 0.62 + 32) : 0;
        const nameBudget = Math.max(260, 790 - metricReserve);
        return <g key={i} transform={`translate(${914+50*(1-enter)} ${y})`} opacity={enter}>
          <rect x="0" y="-50" width="8" height="98" rx="4" fill={color}/>
          <text x="32" y="-8" fontSize="31" fontWeight="700" fontFamily={b.fontMono} fill={color}>{String(node.step||i+1).padStart(2,'0').slice(0,3)}</text>
          <text x="96" y="-8" fontSize={Math.min(49, (nameBudget * 1.45) / Math.max(name.length, 1))} fill={ink} fontWeight="690">{name}</text>
          <text x="900" y="-8" textAnchor="end" fill={color} fontSize={metricFont} fontWeight="700">{metric}</text>
          <text x="96" y="48" fontSize={Math.min(35,1250/Math.max(1,sub.length))} fill={dim}>{sub}</text>
          {i<n-1&&<path d={`M0 ${step/2}H900`} stroke={dim} strokeWidth="1.7" opacity=".29"/>}
        </g>;
      })}
    </>}
    {note&&<g opacity={f(.45,.58)}>
      <path d="M106 913H1814" stroke={dim} strokeWidth="1.5" opacity=".5"/>
      <path d="M153 975H121A17 17 0 1 0 121 1009H175 M136 961L152 975 136 989" stroke={colors[0]} strokeWidth="5" strokeLinecap="round" fill="none"/>
      <text x="209" y="1002" fontSize={Math.min(41,2690/note.length)} fill={ink} fontWeight="490">{note}</text>
    </g>}
  </svg>;
};
