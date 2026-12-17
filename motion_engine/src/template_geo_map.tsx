import React from 'react';
import { Easing, interpolate, useCurrentFrame, useVideoConfig } from 'remotion';
import { GlassPill, StageBackdrop, useMotionTheme, withAlpha } from './theme';

const toF = (sec: number, fps: number) => Math.round(sec * fps);

/**
 * Equirectangular projection into a 1920x1080 map space (lon: -175..185, lat: 78..-58).
 * Every landmass polygon below uses exact [lon, lat] vertices so real-world pins
 * (Finland, Paris, US East/Midwest/West, Taiwan, Japan, NZ, etc.) land accurately.
 */
function projectLonLat(lon: number, lat: number): [number, number] {
  const clampedLon = Math.max(-175, Math.min(185, lon));
  const clampedLat = Math.max(-58, Math.min(78, lat));
  const x = ((clampedLon + 175) / 360) * 1920;
  const y = ((78 - clampedLat) / 136) * 1080;
  return [x, y];
}

function polyPath(coords: Array<[number, number]>): string {
  return (
    coords
      .map(([lon, lat], idx) => {
        const [x, y] = projectLonLat(lon, lat);
        return `${idx === 0 ? 'M' : 'L'} ${x.toFixed(1)} ${y.toFixed(1)}`;
      })
      .join(' ') + ' Z'
  );
}

// Clean stylized editorial vector landmass polygons ([lon, lat])
const LANDMASSES: Array<{ id: string; coords: Array<[number, number]> }> = [
  {
    id: 'north_america',
    coords: [
      [-166, 60], [-162, 68], [-141, 70], [-124, 69], [-110, 68], [-94, 63],
      [-80, 62], [-64, 59], [-55, 52], [-61, 46], [-67, 45], [-71, 41],
      [-76, 36], [-81, 31], [-80, 25], [-83, 29], [-90, 29], [-97, 26],
      [-96, 19], [-88, 16], [-83, 10], [-78, 8], [-85, 11], [-92, 15],
      [-105, 20], [-111, 24], [-117, 32], [-123, 38], [-125, 48], [-134, 56],
      [-150, 60],
    ],
  },
  {
    id: 'greenland',
    coords: [
      [-52, 60], [-42, 60], [-22, 70], [-18, 77], [-44, 78], [-64, 76], [-56, 68],
    ],
  },
  {
    id: 'south_america',
    coords: [
      [-78, 9], [-72, 11], [-62, 10], [-50, 2], [-35, -6], [-38, -14],
      [-41, -22], [-52, -33], [-58, -38], [-66, -46], [-69, -54], [-74, -50],
      [-72, -36], [-71, -18], [-81, -5], [-79, 2],
    ],
  },
  {
    id: 'uk_ireland',
    coords: [
      [-6, 50], [1.6, 51], [1.2, 53.5], [-2, 57.8], [-5.8, 58.2], [-6.2, 54], [-10, 52],
    ],
  },
  {
    id: 'iceland',
    coords: [[-24, 64], [-14, 64], [-14, 66.4], [-24, 66.2]],
  },
  {
    id: 'scandinavia',
    coords: [
      [5, 59], [11, 58], [16, 56], [20, 60], [22, 60], [28, 60.5],
      [31, 66], [29, 70.5], [19, 69.5], [11, 65], [6, 62],
    ],
  },
  {
    id: 'continental_europe',
    coords: [
      [-9, 37], [-9, 43], [-2, 43.5], [-4, 48], [2, 51], [8, 54],
      [14, 54], [21, 55], [27, 59], [36, 58], [40, 47], [30, 46],
      [27, 41], [23, 37], [19, 40], [14, 45], [16, 40], [12, 42],
      [7, 44], [3, 42], [-2, 37], [-6, 36],
    ],
  },
  {
    id: 'africa',
    coords: [
      [-17, 15], [-13, 28], [-6, 35], [10, 37], [15, 32], [25, 31],
      [33, 31], [39, 21], [43, 12], [51, 11], [41, -2], [40, -15],
      [33, -26], [26, -34], [18, -34], [14, -22], [11, -6], [9, 4],
      [-5, 5], [-15, 11],
    ],
  },
  {
    id: 'madagascar',
    coords: [[44, -25], [47, -25], [50, -13], [45, -15]],
  },
  {
    id: 'eurasia_asia',
    coords: [
      [27, 59], [40, 66], [68, 72], [104, 74], [142, 72], [174, 66],
      [162, 59], [142, 54], [136, 44], [129, 35], [124, 40], [122, 31],
      [118, 24], [109, 20], [108, 12], [103, 2], [99, 8], [94, 17],
      [88, 22], [80, 10], [77, 8], [72, 20], [67, 25], [56, 26],
      [51, 29], [59, 22], [52, 15], [44, 13], [36, 28], [35, 36],
      [27, 40], [40, 42], [41, 47], [36, 58],
    ],
  },
  {
    id: 'taiwan',
    coords: [[120.1, 22.0], [121.8, 22.7], [122.0, 25.2], [120.4, 24.8]],
  },
  {
    id: 'japan',
    coords: [
      [130.5, 31.5], [136, 34], [140.8, 35.5], [141.5, 41], [145, 43.5],
      [141, 45], [139, 38.5], [134, 35.5], [129.8, 33],
    ],
  },
  {
    id: 'philippines',
    coords: [[120, 18], [122.5, 18], [126, 7.5], [121.5, 7], [119.8, 14]],
  },
  {
    id: 'indonesia',
    coords: [
      [96, 5], [105, -6], [115, -8.5], [125, -8.5], [120, -5], [107, -3], [98, 2],
    ],
  },
  {
    id: 'australia',
    coords: [
      [114, -22], [123, -16], [131, -12], [136, -12], [142, -11], [149, -20],
      [153, -28], [150, -37], [141, -38], [134, -33], [124, -34], [115, -34],
      [113, -26],
    ],
  },
  {
    id: 'new_zealand',
    coords: [
      [167, -46], [171, -43], [174.5, -41], [178.4, -37.7], [174.2, -35.2],
      [172.5, -39.5], [168, -44],
    ],
  },
];

interface GeoStop {
  name: string;
  lat: number;
  lon: number;
  metric: string;
  tag: string;
  detail: string;
  sentiment: 'gold' | 'bullish' | 'bearish';
}

interface GeoRoute {
  from: number;
  to: number;
  label: string;
}

const REGION_FRAMING: Record<string, { lon: number; lat: number; zoom: number }> = {
  world: { lon: 12, lat: 24, zoom: 1.06 },
  us: { lon: -96, lat: 39, zoom: 3.15 },
  europe: { lon: 13, lat: 52, zoom: 3.55 },
  asia: { lon: 115, lat: 29, zoom: 2.95 },
  transatlantic: { lon: -24, lat: 47, zoom: 2.05 },
  pacific: { lon: 162, lat: 14, zoom: 1.55 },
};

const DEFAULT_STOPS: GeoStop[] = [
  {
    name: 'Mäntsälä, Finland',
    lat: 60.6,
    lon: 25.3,
    metric: '75 MW',
    tag: 'FLAGSHIP DC',
    detail: 'Heat-recovery hydro GPU campus',
    sentiment: 'bullish',
  },
  {
    name: 'Paris, France',
    lat: 48.85,
    lon: 2.35,
    metric: 'H200 Cluster',
    tag: 'EU AI HUB',
    detail: 'Sovereign enterprise inference',
    sentiment: 'gold',
  },
  {
    name: 'New Jersey, US',
    lat: 40.7,
    lon: -74.2,
    metric: '300 MW Pipeline',
    tag: 'US EXPANSION',
    detail: 'Next-gen Blackwell buildout',
    sentiment: 'bullish',
  },
];

import { MapKey } from './MapKey';

export const GeoMapStoryTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  return props?.variant === 'classic' ? <ClassicGeoMapStoryTemplate props={props} /> : <MapKey props={props} land={LANDMASSES} />;
};

const ClassicGeoMapStoryTemplate: React.FC<{ props: Record<string, any> }> = ({ props }) => {
  const BRAND = useMotionTheme();
  const spring = BRAND.spring;
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const kicker = String(props.kicker || 'GLOBAL FOOTPRINT').toUpperCase();
  const ticker = String(props.ticker || '').replace(/^\$/, '').trim().toUpperCase();
  const title = String(props.title || 'Global AI Infrastructure Footprint');
  const subtitle = String(props.subtitle || 'Pure-code vector camera pan across strategic nodes & routes');
  const regionKey = String(props.region || 'transatlantic').trim().toLowerCase();
  const footerNote = String(props.footerNote || 'Fundamentals of Investing · Geographic Breakdown');

  const stops: GeoStop[] =
    Array.isArray(props.stops) && props.stops.length > 0
      ? props.stops.slice(0, 4).map((s: any, idx: number) => ({
          name: String(s?.name || `Location ${idx + 1}`),
          lat: Number.isFinite(Number(s?.lat)) ? Number(s.lat) : 40,
          lon: Number.isFinite(Number(s?.lon)) ? Number(s.lon) : -74 + idx * 35,
          metric: String(s?.metric || ''),
          tag: String(s?.tag || `NODE 0${idx + 1}`).toUpperCase(),
          detail: String(s?.detail || ''),
          sentiment:
            s?.sentiment === 'bullish' || s?.sentiment === 'bearish' ? s.sentiment : 'gold',
        }))
      : DEFAULT_STOPS;

  const routes: GeoRoute[] =
    Array.isArray(props.routes) && props.routes.length > 0
      ? props.routes
          .map((r: any) => ({
            from: Math.max(0, Math.min(stops.length - 1, Number(r?.from ?? 0))),
            to: Math.max(0, Math.min(stops.length - 1, Number(r?.to ?? Math.min(1, stops.length - 1)))),
            label: String(r?.label || ''),
          }))
          .filter((r: GeoRoute) => r.from !== r.to)
      : stops.length >= 2
      ? stops.slice(0, -1).map((_, i) => ({ from: i, to: i + 1, label: '' }))
      : [];

  // Project stops into map pixel space
  const stopCoords = stops.map((s) => projectLonLat(s.lon, s.lat));

  // Compute bounding box of stops for smart overview framing
  const xs = stopCoords.map((c) => c[0]);
  const ys = stopCoords.map((c) => c[1]);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const midX = (minX + maxX) / 2;
  const midY = (minY + maxY) / 2;

  const regPreset = REGION_FRAMING[regionKey];
  let overviewX = midX;
  let overviewY = midY;
  let overviewZoom = 1.65;
  if (stops.length >= 2) {
    const spanX = Math.max(220, maxX - minX + 340);
    const spanY = Math.max(160, maxY - minY + 260);
    const fitZoom = Math.min(1680 / spanX, 700 / spanY);
    overviewZoom = Math.max(1.12, Math.min(2.75, fitZoom));
  } else if (regPreset) {
    const [rx, ry] = projectLonLat(regPreset.lon, regPreset.lat);
    overviewX = rx;
    overviewY = ry;
    overviewZoom = regPreset.zoom;
  }

  // Smooth multi-keyframe camera choreography:
  // 0..0.7s: Establish overview -> pan/zoom sequentially across stops -> settle back to overview so all callouts shine
  const introEnd = toF(0.65, fps);
  const activeSpan = Math.max(toF(2.8, fps), Math.min(durationInFrames - toF(1.2, fps), toF(5.2, fps)));
  const settleEnd = Math.min(durationInFrames - toF(0.4, fps), introEnd + activeSpan);

  // Build camera keyframes: [frame, cx, cy, zoom]
  const kfFrames: number[] = [0, introEnd];
  const kfX: number[] = [overviewX, overviewX];
  const kfY: number[] = [overviewY, overviewY];
  const kfZoom: number[] = [Math.max(1.02, overviewZoom * 0.88), overviewZoom];

  const stopRevealFrames: number[] = [];
  if (stops.length >= 2) {
    const perStop = (settleEnd - introEnd) / (stops.length + 0.65);
    const focusZoom = Math.min(3.35, Math.max(overviewZoom * 1.38, 1.95));
    stops.forEach((_, idx) => {
      const f = Math.round(introEnd + (idx + 0.45) * perStop);
      stopRevealFrames.push(Math.max(introEnd, f - Math.round(perStop * 0.25)));
      if (f > kfFrames[kfFrames.length - 1]) {
        kfFrames.push(f);
        kfX.push(stopCoords[idx][0]);
        kfY.push(stopCoords[idx][1]);
        kfZoom.push(focusZoom);
      }
    });
    const finalF = Math.max(kfFrames[kfFrames.length - 1] + 10, settleEnd);
    kfFrames.push(finalF);
    kfX.push(overviewX);
    kfY.push(overviewY);
    kfZoom.push(overviewZoom);
  } else {
    stopRevealFrames.push(introEnd);
    kfFrames.push(Math.max(introEnd + 15, settleEnd));
    kfX.push(stopCoords[0][0]);
    kfY.push(stopCoords[0][1]);
    kfZoom.push(Math.min(3.4, overviewZoom * 1.4));
  }

  const camX = interpolate(frame, kfFrames, kfX, {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.inOut(Easing.cubic),
  });
  const camY = interpolate(frame, kfFrames, kfY, {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.inOut(Easing.cubic),
  });
  const camZoom = interpolate(frame, kfFrames, kfZoom, {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.inOut(Easing.cubic),
  });

  // Viewport stage box: x: 72..1848 (w=1776), y: 204..920 (h=716) -> center = (960, 562)
  const stageCenterX = 960;
  const stageCenterY = 562;
  const mapTx = stageCenterX - camX * camZoom;
  const mapTy = stageCenterY - camY * camZoom;

  const enterP = spring({ frame, fps, config: { damping: 16, stiffness: 135 } });

  // Theme-adapted editorial map palette
  const oceanFill = BRAND.isPaper ? '#EAE2D2' : withAlpha(BRAND.bgDeep, 0.92);
  const landFill = BRAND.isPaper ? '#DCD0BA' : withAlpha(BRAND.bgCardElevated, 0.95);
  const landStroke = BRAND.isPaper ? withAlpha(BRAND.text, 0.34) : withAlpha(BRAND.gold, 0.38);
  const gridStroke = BRAND.isPaper ? withAlpha(BRAND.text, 0.1) : withAlpha(BRAND.gold, 0.1);

  const sentimentColor = (s: GeoStop['sentiment']) =>
    s === 'bullish' ? BRAND.bullish : s === 'bearish' ? BRAND.bearish : BRAND.goldBright;

  // Determine currently highlighted stop index
  let activeStopIdx = 0;
  for (let i = 0; i < stopRevealFrames.length; i++) {
    if (frame >= stopRevealFrames[i]) activeStopIdx = i;
  }

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, overflow: 'hidden' }}>
      <StageBackdrop glowX={50} glowY={96} glowIntensity={0.28} />

      {/* Top Editorial Header */}
      <div
        style={{
          position: 'absolute',
          top: 42,
          left: 72,
          right: 72,
          display: 'flex',
          alignItems: 'flex-start',
          justifyContent: 'space-between',
          gap: 24,
          zIndex: 10,
          opacity: interpolate(enterP, [0, 0.4, 1], [0, 0.92, 1]),
          transform: `translateY(${interpolate(enterP, [0, 1], [-18, 0])}px)`,
        }}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10, maxWidth: 1320 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
            <GlassPill label={kicker} icon="doc" style={{ fontSize: 20, padding: '7px 20px 7px 10px' }} />
            {ticker ? (
              <div
                style={{
                  padding: '8px 18px',
                  borderRadius: BRAND.isPaper ? 8 : 999,
                  background: BRAND.goldBright,
                  color: BRAND.inkOnBrightAccent,
                  fontFamily: BRAND.fontMono,
                  fontSize: 21,
                  fontWeight: 900,
                  letterSpacing: '0.06em',
                }}
              >
                ${ticker}
              </div>
            ) : null}
          </div>
          <div
            style={{
              fontFamily: BRAND.fontDisplay,
              fontSize: 52,
              fontWeight: BRAND.displayWeight,
              color: BRAND.text,
              letterSpacing: BRAND.displayTracking,
              lineHeight: 1.08,
            }}
          >
            {title}
          </div>
          {subtitle ? (
            <div style={{ fontFamily: BRAND.fontSans, fontSize: 23, color: BRAND.textMuted, fontWeight: 500 }}>
              {subtitle}
            </div>
          ) : null}
        </div>

        {/* Editorial Compass / Telemetry Stamp */}
        <div
          style={{
            padding: '12px 20px',
            borderRadius: BRAND.isPaper ? 10 : 16,
            background: BRAND.bgCardGlass,
            border: `${Math.max(1.2, BRAND.borderWeight * 0.75)}px solid ${BRAND.cardBorder}`,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'flex-end',
            gap: 4,
            boxShadow: BRAND.shadowCard,
          }}
        >
          <span
            style={{
              fontFamily: BRAND.fontMono,
              fontSize: 15,
              fontWeight: 800,
              color: BRAND.gold,
              letterSpacing: '0.12em',
            }}
          >
            VECTOR MAP · {regionKey.toUpperCase()}
          </span>
          <span style={{ fontFamily: BRAND.fontMono, fontSize: 17, color: BRAND.textMuted }}>
            {stops.length} NODES · {routes.length} ROUTES · {camZoom.toFixed(1)}×
          </span>
        </div>
      </div>

      {/* Framed Map Viewport */}
      <div
        style={{
          position: 'absolute',
          left: 72,
          top: 214,
          width: 1776,
          height: 696,
          borderRadius: BRAND.isPaper ? 14 : 24,
          overflow: 'hidden',
          background: oceanFill,
          border: `${BRAND.borderWeight}px solid ${BRAND.isPaper ? withAlpha(BRAND.text, 0.28) : withAlpha(BRAND.gold, 0.42)}`,
          boxShadow: BRAND.shadowCard,
        }}
      >
        {/* Pure-Code SVG Map Layer with Camera Transform */}
        <svg
          width="1776"
          height="696"
          viewBox="72 214 1776 696"
          style={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }}
        >
          <defs>
            <pattern id="geoHalftone" width="14" height="14" patternUnits="userSpaceOnUse">
              <circle cx="3" cy="3" r="1.2" fill={BRAND.isPaper ? withAlpha(BRAND.text, 0.14) : withAlpha(BRAND.gold, 0.14)} />
            </pattern>
            <filter id="geoPinGlow" x="-40%" y="-40%" width="180%" height="180%">
              <feGaussianBlur stdDeviation="4" result="blur" />
              <feMerge>
                <feMergeNode in="blur" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
          </defs>

          <g transform={`translate(${mapTx.toFixed(2)}, ${mapTy.toFixed(2)}) scale(${camZoom.toFixed(4)})`}>
            {/* Subtle Latitude / Longitude Graticule */}
            {[-150, -120, -90, -60, -30, 0, 30, 60, 90, 120, 150].map((lon) => {
              const [gx] = projectLonLat(lon, 0);
              return (
                <line
                  key={`lon_${lon}`}
                  x1={gx}
                  y1={0}
                  x2={gx}
                  y2={1080}
                  stroke={gridStroke}
                  strokeWidth={1 / camZoom}
                  strokeDasharray={`${4 / camZoom} ${6 / camZoom}`}
                />
              );
            })}
            {[-40, -20, 0, 20, 40, 60].map((lat) => {
              const [, gy] = projectLonLat(0, lat);
              return (
                <line
                  key={`lat_${lat}`}
                  x1={0}
                  y1={gy}
                  x2={1920}
                  y2={gy}
                  stroke={gridStroke}
                  strokeWidth={lat === 0 ? 1.5 / camZoom : 1 / camZoom}
                  strokeDasharray={lat === 0 ? undefined : `${4 / camZoom} ${6 / camZoom}`}
                />
              );
            })}

            {/* Vector Continents */}
            {LANDMASSES.map((lm) => {
              const d = polyPath(lm.coords);
              return (
                <g key={lm.id}>
                  <path
                    d={d}
                    fill={landFill}
                    stroke={landStroke}
                    strokeWidth={1.6 / camZoom}
                    strokeLinejoin="round"
                  />
                  {BRAND.isPaper && (
                    <path d={d} fill="url(#geoHalftone)" opacity={0.45} />
                  )}
                </g>
              );
            })}

            {/* Animated Supply-Chain / Tariff Route Arcs */}
            {routes.map((rt, rIdx) => {
              const [x1, y1] = stopCoords[rt.from];
              const [x2, y2] = stopCoords[rt.to];
              const dx = x2 - x1;
              const dy = y2 - y1;
              const dist = Math.hypot(dx, dy);
              const arcLift = Math.min(180, Math.max(36, dist * 0.24));
              const cx = (x1 + x2) / 2;
              const cy = (y1 + y2) / 2 - arcLift;
              const d = `M ${x1.toFixed(1)} ${y1.toFixed(1)} Q ${cx.toFixed(1)} ${cy.toFixed(1)} ${x2.toFixed(1)} ${y2.toFixed(1)}`;
              const startF = (stopRevealFrames[rt.from] || introEnd) + 6;
              const drawP = interpolate(frame, [startF, startF + toF(1.05, fps)], [0, 1], {
                extrapolateLeft: 'clamp',
                extrapolateRight: 'clamp',
                easing: Easing.inOut(Easing.cubic),
              });
              const pathLen = Math.max(10, dist * 1.25);
              // Traveling pulse point along quadratic bezier
              const t = drawP;
              const px = (1 - t) * (1 - t) * x1 + 2 * (1 - t) * t * cx + t * t * x2;
              const py = (1 - t) * (1 - t) * y1 + 2 * (1 - t) * t * cy + t * t * y2;
              const arcCol = BRAND.isPaper ? BRAND.gold : BRAND.goldBright;

              return (
                <g key={`route_${rIdx}`} opacity={drawP > 0.01 ? 1 : 0}>
                  {/* Soft shadow / halo track */}
                  <path
                    d={d}
                    fill="none"
                    stroke={withAlpha(arcCol, 0.28)}
                    strokeWidth={7 / camZoom}
                    strokeDasharray={pathLen}
                    strokeDashoffset={pathLen * (1 - drawP)}
                    strokeLinecap="round"
                  />
                  {/* Crisp editorial route arc */}
                  <path
                    d={d}
                    fill="none"
                    stroke={arcCol}
                    strokeWidth={3.2 / camZoom}
                    strokeDasharray={pathLen}
                    strokeDashoffset={pathLen * (1 - drawP)}
                    strokeLinecap="round"
                  />
                  {/* Traveling beacon head */}
                  {drawP > 0.05 && drawP < 0.99 && (
                    <circle
                      cx={px}
                      cy={py}
                      r={6.5 / camZoom}
                      fill={BRAND.isPaper ? BRAND.text : '#FFFFFF'}
                      stroke={arcCol}
                      strokeWidth={2.5 / camZoom}
                    />
                  )}
                </g>
              );
            })}

            {/* Location Pins (constant screen-space size via inverse camZoom) */}
            {stops.map((s, idx) => {
              const [sx, sy] = stopCoords[idx];
              const revF = stopRevealFrames[idx] ?? introEnd;
              const pop = spring({
                frame: frame - revF,
                fps,
                config: { damping: 14, stiffness: 170 },
              });
              const pulsePhase = ((frame - revF) % 45) / 45;
              const col = sentimentColor(s.sentiment);
              const inv = 1 / camZoom;
              if (pop <= 0.01) return null;

              return (
                <g key={`pin_${idx}`} transform={`translate(${sx.toFixed(1)}, ${sy.toFixed(1)})`}>
                  {/* Expanding sonar ring */}
                  <circle
                    cx={0}
                    cy={0}
                    r={(12 + pulsePhase * 28) * inv}
                    fill="none"
                    stroke={col}
                    strokeWidth={2 * inv}
                    opacity={Math.max(0, (1 - pulsePhase) * 0.72 * pop)}
                  />
                  {/* Pin outer halo */}
                  <circle
                    cx={0}
                    cy={0}
                    r={12 * inv * pop}
                    fill={withAlpha(col, 0.25)}
                    stroke={col}
                    strokeWidth={2.4 * inv}
                    filter="url(#geoPinGlow)"
                  />
                  {/* Pin core */}
                  <circle
                    cx={0}
                    cy={0}
                    r={5.5 * inv * pop}
                    fill={BRAND.isPaper ? BRAND.text : '#FFFFFF'}
                  />
                </g>
              );
            })}
          </g>
        </svg>

        {/* Screen-Space Editorial Cutout Callout Cards pinned accurately with collision avoidance */}
        {(() => {
          const cardW = 310;
          const cardH = 128;
          const placed: Array<{ left: number; top: number; sx: number; sy: number; idx: number }> = [];
          stops.forEach((_, idx) => {
            const [sx, sy] = stopCoords[idx];
            const screenX = sx * camZoom + mapTx - 72;
            const screenY = sy * camZoom + mapTy - 214;
            const placeLeft = screenX > 1220;
            const placeBelow = screenY < 170;
            let left = Math.max(20, Math.min(1776 - cardW - 20, placeLeft ? screenX - cardW - 26 : screenX + 26));
            let top = Math.max(18, Math.min(696 - cardH - 18, placeBelow ? screenY + 22 : screenY - cardH - 10));

            // Push away from any previously placed callout card so nearby pins (e.g. Finland & Paris) never overlap
            for (let pass = 0; pass < 3; pass++) {
              for (const other of placed) {
                const overlapX = left < other.left + cardW + 14 && left + cardW + 14 > other.left;
                const overlapY = top < other.top + cardH + 14 && top + cardH + 14 > other.top;
                if (overlapX && overlapY) {
                  if (screenY >= other.sy) {
                    top = Math.min(696 - cardH - 18, other.top + cardH + 18);
                  } else {
                    top = Math.max(18, other.top - cardH - 18);
                  }
                }
              }
            }
            placed.push({ left, top, sx: screenX, sy: screenY, idx });
          });

          return placed.map(({ left: clampedLeft, top: clampedTop, idx }) => {
            const s = stops[idx];
            const revF = (stopRevealFrames[idx] ?? introEnd) + 4;
            const pop = spring({
              frame: frame - revF,
              fps,
              config: { damping: 15, stiffness: 165 },
            });
            if (pop <= 0.02) return null;
            const col = sentimentColor(s.sentiment);
            const isCurrent = idx === activeStopIdx;

            return (
              <div
                key={`card_${idx}`}
                style={{
                  position: 'absolute',
                  left: clampedLeft,
                  top: clampedTop,
                  width: cardW,
                  padding: '14px 18px',
                  borderRadius: BRAND.isPaper ? 10 : 16,
                  background: BRAND.bgCardElevated,
                  border: `${isCurrent ? Math.max(2, BRAND.borderWeight) : 1.4}px solid ${isCurrent ? col : BRAND.cardBorder}`,
                  boxShadow: BRAND.isPaper
                    ? `4px 4px 0 ${withAlpha(BRAND.text, 0.22)}, 0 12px 26px ${withAlpha(BRAND.text, 0.14)}`
                    : `0 16px 38px rgba(0,0,0,0.68), 0 0 ${isCurrent ? 22 : 8}px ${withAlpha(col, isCurrent ? 0.32 : 0.12)}`,
                  opacity: interpolate(pop, [0, 0.35, 1], [0, 0.94, 1]),
                  transform: `translateY(${interpolate(pop, [0, 1], [14, 0])}px) scale(${interpolate(pop, [0, 1], [0.92, 1])})`,
                  pointerEvents: 'none',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                  <span
                    style={{
                      fontFamily: BRAND.fontMono,
                      fontSize: 13,
                      fontWeight: 800,
                      letterSpacing: '0.09em',
                      color: col,
                    }}
                  >
                    0{idx + 1} · {s.tag}
                  </span>
                  {s.metric ? (
                    <span
                      style={{
                        padding: '3px 9px',
                        borderRadius: BRAND.isPaper ? 5 : 999,
                        background: withAlpha(col, BRAND.isPaper ? 0.16 : 0.18),
                        color: BRAND.isPaper ? BRAND.text : col,
                        fontFamily: BRAND.fontMono,
                        fontSize: 14,
                        fontWeight: 900,
                      }}
                    >
                      {s.metric}
                    </span>
                  ) : null}
                </div>
                <div
                  style={{
                    fontFamily: BRAND.fontDisplay,
                    fontSize: 23,
                    fontWeight: 800,
                    color: BRAND.text,
                    marginTop: 5,
                    lineHeight: 1.15,
                  }}
                >
                  {s.name}
                </div>
                {s.detail ? (
                  <div
                    style={{
                      fontFamily: BRAND.fontSans,
                      fontSize: 16,
                      color: BRAND.textMuted,
                      marginTop: 4,
                      lineHeight: 1.3,
                    }}
                  >
                    {s.detail}
                  </div>
                ) : null}
              </div>
            );
          });
        })()}

        {/* Route Legend Pill inside bottom-left of map if routes have labels */}
        {routes.some((r) => r.label) ? (
          <div
            style={{
              position: 'absolute',
              left: 22,
              bottom: 18,
              display: 'flex',
              gap: 10,
              flexWrap: 'wrap',
            }}
          >
            {routes
              .filter((r) => r.label)
              .slice(0, 3)
              .map((r, i) => (
                <div
                  key={i}
                  style={{
                    padding: '6px 14px',
                    borderRadius: BRAND.isPaper ? 6 : 999,
                    background: BRAND.bgCardGlass,
                    border: `1px solid ${BRAND.cardBorder}`,
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 8,
                    fontFamily: BRAND.fontMono,
                    fontSize: 14,
                    fontWeight: 700,
                    color: BRAND.text,
                  }}
                >
                  <span style={{ width: 16, height: 3, borderRadius: 2, background: BRAND.goldBright }} />
                  <span>{r.label}</span>
                </div>
              ))}
          </div>
        ) : null}
      </div>

      {/* Bottom Editorial Node Progress Strip */}
      <div
        style={{
          position: 'absolute',
          left: 72,
          right: 72,
          bottom: 40,
          height: 82,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 20,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
          {stops.map((s, idx) => {
            const unlocked = frame >= (stopRevealFrames[idx] ?? introEnd);
            const active = idx === activeStopIdx;
            const col = sentimentColor(s.sentiment);
            return (
              <div
                key={`step_${idx}`}
                style={{
                  padding: '10px 18px',
                  borderRadius: BRAND.isPaper ? 8 : 14,
                  background: active ? withAlpha(col, BRAND.isPaper ? 0.16 : 0.16) : BRAND.bgCardGlass,
                  border: `1.5px solid ${active ? col : BRAND.subtleBorder}`,
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  opacity: unlocked ? 1 : 0.42,
                }}
              >
                <span
                  style={{
                    width: 10,
                    height: 10,
                    borderRadius: '50%',
                    background: unlocked ? col : BRAND.textMuted,
                  }}
                />
                <span style={{ fontFamily: BRAND.fontSans, fontSize: 18, fontWeight: 700, color: BRAND.text }}>
                  {s.name}
                </span>
                {s.metric ? (
                  <span style={{ fontFamily: BRAND.fontMono, fontSize: 16, fontWeight: 800, color: col }}>
                    {s.metric}
                  </span>
                ) : null}
              </div>
            );
          })}
        </div>

        <div
          style={{
            fontFamily: BRAND.fontMono,
            fontSize: 16,
            fontWeight: 700,
            color: BRAND.textMuted,
            letterSpacing: '0.06em',
            whiteSpace: 'nowrap',
          }}
        >
          {footerNote}
        </div>
      </div>
    </div>
  );
};
