import React from 'react';
import { formatMoney, useSvgKit } from './svgPrimitives';

type Data = Record<string, any>;
type Align = 'start' | 'middle' | 'end';

// Keep this option local to the template so it can ship independently.
export const MapKey = ({props:p,land}: {props:Data;land:Array<{id:string;coords:Array<[number,number]>}>}) => {
  const { b, frame, fps, durationInFrames, width, height, t, exitOp, id, ink, dim, gold, up, down, accent, ease, rise, measure, txt, tag, wrap, block, rule, panel, backdrop } = useSvgKit();

  const heading=(kicker:unknown,title:unknown,aux:unknown='')=><g {...rise(0,.12)}>
    <rect x="100" y="75" width="16" height="30" fill={gold}/>
    {tag(kicker,138,101,885)}
    {tag(aux,1820,101,740,dim,27,'end')}
    {txt(title,96,208,76,1725,ink,740)}
    {rule(100,252,1720)}
  </g>;

  // The template supplies its existing schematic coastlines. Move dense captions into
  // a separate rail. Fit the camera to nearby stops first, then reveal the full route.
  const nodes:Data[]=Array.isArray(p.stops)?p.stops.slice(0,5):[];
  const mapped=nodes.every(s=>s&&Number.isFinite(s.lat)&&Number.isFinite(s.lon))&&nodes.length>0;
  const pts=mapped?nodes.map(s=>[s.lon, -1.48*s.lat]):[];
  const routes:Data[]=Array.isArray(p.routes)&&p.routes.length?p.routes:pts.slice(1).map((_,i)=>({from:i,to:i+1}));
  const fit=(pairs:number[][],cap:number)=>{
    const xs=pairs.map(q=>q[0]),ys=pairs.map(q=>q[1]);
    if(!xs.length)return [0,0,1];
    const left=Math.min(...xs),top=Math.min(...ys),w=Math.max(...xs)-left,h=Math.max(...ys)-top;
    return [left+w/2,top+h/2,Math.min(cap,815/Math.max(1,w),458/Math.max(1,h))];
  };
  const wide=fit(pts,28);
  let closest=Infinity,pair=pts;
  pts.forEach((a,i)=>pts.slice(i+1).forEach(z=>{
    const d=Math.hypot(a[0]-z[0],a[1]-z[1]);
    if(d<closest){closest=d;pair=[a,z];}
  }));
  const tight=fit(pair,49), motion=ease(.215,.49);
  const [cx,cy,zoom]=wide.map((v,i)=>tight[i]*(1-motion)+v*motion);
  const coords=pts.map(([lon,lat])=>[638+(lon-cx)*zoom,615+(lat-cy)*zoom]);
  const used:number[][]=[];
  const pins=coords.map(([x,y])=>{
    let nx=x,ny=y;
    for(let attempt=0;attempt<120;attempt++){
      if(nx>=149&&nx<1128&&ny>336&&ny<896&&used.every(q=>Math.hypot(nx-q[0],ny-q[1])>68))break;
      const angle=attempt*2.4,r=54+Math.sqrt(attempt)*14;
      nx=x+Math.cos(angle)*r;ny=y+Math.sin(angle)*r;
    }
    used.push([nx,ny]);return [nx,ny];
  });
  const step=632/Math.max(1,pts.length);
  return <svg viewBox="0 0 1920 1080" width="1920" height="1080" style={{display:'block',opacity:exitOp}}>
    {backdrop}{heading([p.kicker,p.ticker].filter(Boolean).join('   /   '),p.title,'Schematic   ·   Not to scale')}
    {panel(100,303,1072,624)}
    <defs><clipPath id={id+'map'}><rect x="100" y="303" width="1072" height="624" rx="20"/></clipPath></defs>
    <g clipPath={'url(#'+id+'map)'}>
      {Array.from({length:14},(_,i)=><path key={i} d={'M'+(106+i*82)+' 304v620 M102 '+(311+i*80)+'h1070'} stroke={dim} strokeWidth="1.7" opacity=".18"/>)}
      <g transform={'translate('+(638-cx*zoom)+' '+(615-cy*zoom)+') scale('+zoom+')'}>
        {land.map(l=><polygon key={l.id} points={l.coords.map(([lon,lat])=>lon+','+(-1.48*lat)).join(' ')}
          fill={dim} fillOpacity=".17" stroke={dim} strokeOpacity=".6" strokeWidth={1.7/zoom}/>)}
      </g>
      {routes.map((r,i)=>{
        if(!coords[r.from]||!coords[r.to])return null;
        const [x,y]=coords[r.from],[u,v]=coords[r.to], k=.05+i*.43/routes.length;
        return <path key={i} d={'M'+x+' '+y+' Q'+(x+u)/2+' '+(Math.min(y,v)-94)+' '+u+' '+v}
          fill="none" stroke={gold} strokeWidth="5" pathLength="1" strokeDasharray={ease(k,k+.21)+' 2'}/>;
      })}
      {pins.map(([x,y],i)=>{
        const [u,v]=coords[i], color=accent(nodes[i].sentiment);
        return <g key={i}><path d={'M'+u+' '+v+'L'+x+' '+y} stroke={color} strokeWidth="3"/>
          <circle cx={u} cy={v} r="7" fill={color}/>
          <circle cx={x} cy={y} r="30" fill={b.bgNavy} stroke={color} strokeWidth="5"/>
          {txt(i+1,x,y+11,33,48,ink,700,'middle')}</g>;
      })}
    </g>
    {!mapped&&txt('Map coordinates unavailable',630,625,46,900,dim,600,'middle')}
    {pts.map((_,i)=>{
      const n=nodes[i],c=accent(n.sentiment);
      return <g key={i} transform={'translate(1229 '+(299+step*i)+')'}>
        <g {...rise(.031+.463*i/pts.length)}>
          {rule(0,0,590)}
          {tag('0'+(i+1)+'   /   '+(n.tag||''),0,step*.224,568,c,Math.min(30,step*.186))}
          {txt(n.name,0,step*.49,Math.min(46,step*.24),582)}
          {txt(n.metric,0,step*.718,Math.min(37,step*.19),580,c)}
          {txt(n.detail,0,step*.917,Math.min(28,step*.17),580,dim,540)}
        </g>
      </g>;
    })}
    {txt(p.subtitle||p.footerNote,104,1010,35,1701,dim,520)}
  </svg>;
};
