import React from 'react';
import { continueRender, delayRender, Easing, interpolate, useCurrentFrame, useVideoConfig } from 'remotion';
import { useMotionTheme } from './theme';

// Greedy measured lines, with a shared font size and an exact source span.
// An unmatched highlight never fabricates a quotation.
function typeset(copy:string, font:string, weight:number, max:number, count:number, width:number) {
  const ctx=typeof document==='undefined'?null:document.createElement('canvas').getContext('2d');
  const words=copy.split(' ');
  let size=max;
  while (true) {
    if(ctx)ctx.font=`${weight} ${size}px ${font}`;
    const measure=(text:string)=>ctx?ctx.measureText(text).width:size*.62*text.length;
    const lines:string[]=[];
    let text='';
    for(const word of words){
      const next=text?text+' '+word:word;
      if(text && measure(next)>width){lines.push(text);text=word;}else text=next;
    }
    lines.push(text);
    if((lines.length<=count && lines.every(l=>measure(l)<=width)) || size<=16) return {lines,size,measure};
    size-=2;
  }
}
export const MarkedEdition:React.FC<{props:Record<string,any>}>=({props:p})=>{
  const frame=useCurrentFrame(),{fps,durationInFrames}=useVideoConfig(), b=useMotionTheme();
  const [fontsReady, setFontsReady] = React.useState(() => typeof document === 'undefined' || !('fonts' in document) || document.fonts.status === 'loaded');
  React.useEffect(() => {
    if (fontsReady || typeof document === 'undefined' || !('fonts' in document)) return;
    const handle = delayRender('MarkedEdition-fonts');
    document.fonts.ready.then(() => { setFontsReady(true); continueRender(handle); }).catch(() => { setFontsReady(true); continueRender(handle); });
  }, [fontsReady]);
  const exitOp = interpolate(frame, [Math.max(12, durationInFrames - 12), durationInFrames], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const time=frame/Math.min(6*fps,durationInFrames);
  const f=(x:number,y:number)=>interpolate(time,[x,y],[0,1],{extrapolateLeft:'clamp',extrapolateRight:'clamp',easing:Easing.inOut(Easing.cubic)});
  const tidy=(x:unknown)=>String(x??'').replace(/\s+/g,' ').trim();
  const headline=tidy(p.headline)||'Headline unavailable', excerpt=tidy(p.snippet);
  const source=tidy(p.sourcePill)||'Source unspecified', section=tidy(p.sectionLabel);
  const phrase=tidy(p.highlight), start=phrase?headline.toLowerCase().indexOf(phrase.toLowerCase()):-1;
  const end=start<0?-1:start+phrase.length;
  const title=React.useMemo(()=>typeset(headline,b.fontSerif,700,115,3,1560),[headline,b.fontSerif,fontsReady]);
  const copy=React.useMemo(()=>typeset(excerpt,b.fontSans,400,46,3,1545),[excerpt,b.fontSans,fontsReady]);
  const accent=p.sentiment==='bullish'?'#15825f':p.sentiment==='bearish'?'#bd4135':'#a06014';
  const marker=p.sentiment==='bullish'?'#8fe5c2':p.sentiment==='bearish'?'#ffb9a7':'#ffd783';
  const stamp=f(0,.125), rule=f(.01,.18), fly=f(.09,.23), sweep=f(.235,.47), foot=f(.39,.54);
  const ink='#121e2c', light='#425161', paper='#fbf7ed';
  const height=title.size*1.14;
  const titleTop=230+(415-title.lines.length*height)/2;
  let offset=0;
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',fontFamily:b.fontSans,opacity:exitOp}}>
    <rect width="1920" height="1080" fill={b.isPaper?'#243038':b.bgDeep}/>
    <g transform={`translate(0 ${(1-stamp)*68})`} opacity={stamp}>
      <rect x="72" y="54" width="1776" height="972" fill={paper} rx="4"/>
      <g transform="translate(166 0)">
        <g fill={accent} transform="translate(0 113)">
          <path d="M0 0H37V44H0ZM45 0H61V44H45Z"/>
          <path d="M7 9H30M7 18H30M7 27H23" fill="none" stroke={paper} strokeWidth="3"/>
        </g>
        <text x="82" y="151" fill={ink} fontWeight="750" fontSize={Math.min(43,1230/Math.max(1,source.length))}>{source}</text>
        <text x="1588" y="148" fill={accent} fontFamily={b.fontMono} fontWeight="700" fontSize={Math.min(32,930/Math.max(1,section.length))} textAnchor="end" letterSpacing="2">{section}</text>
        <path d={`M0 191H${1588*rule}`} stroke={ink} strokeWidth="6"/>
        <path d={`M0 203H${1588*rule}`} stroke={ink} strokeWidth="2"/>
        {title.lines.map((line,i)=>{
          const lineStart=offset;offset+=line.length+1;
          const a=Math.max(0,start-lineStart),z=Math.min(line.length,end-lineStart);
          const open=f(.04+i*.033,.172+i*.033);
          const first=title.measure(line.slice(0,a)),last=title.measure(line.slice(0,z));
          const frac=Math.max(0,Math.min(1,(sweep*phrase.length+start-lineStart-a)/Math.max(1,z-a)));
          const w=Math.max(0,(last-first)*frac);
          return <g key={i} transform={`translate(0 ${titleTop+(i+.8)*height+(1-open)*37})`} opacity={open}>
            {z>a && w>0 && <g transform={`translate(${first} 0) scale(${w/100} ${title.size/100})`}>
              <path d="M0 -60 L99 -64 100 -58 99 7 53 9 0 6Z" fill={marker}/>
              <path d="M0 12Q50 7 100 10" stroke={accent} strokeWidth="3" fill="none"/>
            </g>}
            <text fill={ink} fontSize={title.size} fontWeight="700" fontFamily={b.fontSerif} xmlSpace="preserve">{line}</text>
          </g>;
        })}
        <path d={`M0 680H${1588*fly}`} stroke="#b5ad9d" strokeWidth="2"/>
        <g opacity={foot} transform={`translate(0 ${(1-foot)*19})`}>
          <rect y="738" width="10" height={excerpt?copy.lines.length*copy.size*1.28:0} fill={accent}/>
          {copy.lines.map((line,i)=><text key={i} x="42" y={735+(i+.8)*copy.size*1.28} fontSize={copy.size} fill={light}>{line}</text>)}
        </g>
        <path d="M0 940H1588" stroke={ink} strokeWidth="2"/>
        <text y="988" fontFamily={b.fontMono} letterSpacing="3" fontSize="25" fontWeight="650" fill={light}>FUNDAMENTALS OF INVESTING</text>
        <text x="1588" textAnchor="end" y="988" fontFamily={b.fontMono} letterSpacing="2" fontSize="25" fill={accent}>{tidy(p.asOf)||'NEWS BRIEF'}</text>
      </g>
    </g>
  </svg>;
};
