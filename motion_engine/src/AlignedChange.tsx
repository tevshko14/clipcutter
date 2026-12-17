import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const AlignedChange = ({props: p}: {props: Data}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

  const heading=(kicker:unknown,title:unknown,aux:unknown='')=><g {...rise(0,.12)}>
    <rect x="100" y="75" width="16" height="30" fill={gold}/>
    {tag(kicker,138,101,885)}
    {tag(aux,1820,101,740,dim,27,'end')}
    {txt(title,96,208,76,1725,ink,740)}
    {rule(100,252,1720)}
  </g>;

  const sides=[p.leftValue,p.rightValue].map(x=>String(x??''));
  // Calculate only for matching units and scale. Percentages use percentage points.
  const parse=(v:string)=>v.trim().match(/^([$€£¥]?)([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)([KMBT%x]?)$/);
  const [a,z]=sides.map(parse);
  const matched=a&&z&&a[1]===z[1]&&a[3]===z[3]&&Number.isFinite(Number(a[2].replace(/,/g,'')))&&Number.isFinite(Number(z[2].replace(/,/g,'')));
  const delta=matched?Number(z[2].replace(/,/g,''))-Number(a[2].replace(/,/g,'')):0;
  const unit=matched?a[1]+a[3]:'';
  const change=(delta>0?'+':delta<0?'−':'')+Math.abs(delta).toLocaleString('en-US',{maximumFractionDigits:8})+(unit==='%'?' pp':'');
  const list: string[][]=[p.leftBullets,p.rightBullets].map(x=>Array.isArray(x)?x.slice(0,4):[]);
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',opacity:exitOp}}>
    {backdrop}{heading(p.pill,p.title||[p.leftTitle,p.rightTitle].filter(Boolean).join('   →   '),unit?'Both periods in '+unit:'')}
    {sides.map((v,i)=>{
      const x=100+994*i, tone=i?up:gold;
      return <g key={i} {...rise(.02+i*.085)}>
        {panel(x,301,726,262,tone,.69)}
        {tag(i?p.rightTitle:p.leftTitle,x+363,378,606,tone,36,'middle')}
        {txt(matched?(i?z[2]:a[2]):v,x+363,514,133,638,ink,750,'middle')}
        {list[i].map((row,n)=><g key={n} {...rise(.19+n*.103)}>
          {rule(x,612+n*96,726)}
          <circle cx={x+19} cy={663+n*96} r="9" fill={tone}/>
          {txt(row,x+48,676+n*96,39,667,ink,540)}
        </g>)}
      </g>;
    })}
    <g {...rise(.28)}>
      {tag(matched?'Change':'',960,392,222,dim,27,'middle')}
      {txt(matched?change:'→',960,479,61,235,gold,750,'middle')}
    </g>
  </svg>;
};
