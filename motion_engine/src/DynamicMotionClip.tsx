import React from 'react';
import { Audio, Sequence, staticFile, useVideoConfig } from 'remotion';
import {
  AgendaRoadmapTemplate,
  CatalystChartTemplate,
  ChecklistOverlayTemplate,
  DrawdownOverlayTemplate,
  LowerThirdStatTemplate,
  MediaShowcaseTemplate,
  MetricCompareTemplate,
  NewsCalloutTemplate,
  PriceVsFundamentalsTemplate,
  QuoteHighlightTemplate,
  RevenueBarsTemplate,
  StatHeroTemplate,
  StockPriceTraceTemplate,
  TimelineMilestonesTemplate,
  TimeRewindTemplate,
  VerdictGaugeTemplate,
} from './templates';
import { SceneTransition } from './theme';

export interface MotionClipInputProps {
  template: string;
  durationSec?: number;
  transparent?: boolean;
  props: Record<string, any>;
}

export const DynamicMotionClip: React.FC<MotionClipInputProps> = ({
  template,
  transparent = false,
  props = {},
}) => {
  const { fps } = useVideoConfig();
  const isOverlay =
    transparent ||
    template === 'checklist_overlay' ||
    template === 'drawdown_overlay' ||
    template === 'lower_third_stat';

  let body: React.ReactNode = null;
  switch (template) {
    case 'stat_hero':
      body = <StatHeroTemplate props={props} />;
      break;
    case 'checklist_overlay':
      body = <ChecklistOverlayTemplate props={props} />;
      break;
    case 'news_callout':
      body = <NewsCalloutTemplate props={props} />;
      break;
    case 'quote_highlight':
      body = <QuoteHighlightTemplate props={props} />;
      break;
    case 'catalyst_chart':
      body = <CatalystChartTemplate props={props} />;
      break;
    case 'time_rewind':
      body = <TimeRewindTemplate props={props} />;
      break;
    case 'drawdown_overlay':
      body = <DrawdownOverlayTemplate props={props} />;
      break;
    case 'price_vs_fundamentals':
      body = <PriceVsFundamentalsTemplate props={props} />;
      break;
    case 'agenda_roadmap':
      body = <AgendaRoadmapTemplate props={props} />;
      break;
    case 'metric_compare':
      body = <MetricCompareTemplate props={props} />;
      break;
    case 'media_showcase':
      body = <MediaShowcaseTemplate props={props} />;
      break;
    case 'stock_price_trace':
      body = <StockPriceTraceTemplate props={props} />;
      break;
    case 'lower_third_stat':
      body = <LowerThirdStatTemplate props={props} />;
      break;
    case 'revenue_bars':
      body = <RevenueBarsTemplate props={props} />;
      break;
    case 'timeline_milestones':
      body = <TimelineMilestonesTemplate props={props} />;
      break;
    case 'verdict_gauge':
      body = <VerdictGaugeTemplate props={props} />;
      break;
    default:
      body = <StatHeroTemplate props={props} />;
  }

  // Frame-locked Option 1 institutional SFX (warm tactile micro-tick entry + whisper glass accents, zero whoosh)
  const popTimings: { sec: number; file: string; vol: number }[] = [];
  if (template === 'stat_hero') {
    popTimings.push({ sec: 0.25, file: 'sfx/page_fan.wav', vol: 0.22 });
    popTimings.push({ sec: 0.72, file: 'sfx/whisper_pop.wav', vol: 0.22 });
  } else if (template === 'checklist_overlay' && Array.isArray(props.items)) {
    props.items.slice(0, 4).forEach((it: any, idx: number) => {
      popTimings.push({
        sec: Number(it.delaySec ?? 0.35 + idx * 1.1),
        file: it.positive === false ? 'sfx/pop_negative.wav' : 'sfx/whisper_pop.wav',
        vol: 0.22,
      });
    });
  } else if (template === 'news_callout') {
    popTimings.push({ sec: 0.55, file: 'sfx/whisper_pop.wav', vol: 0.22 });
    popTimings.push({ sec: 0.75, file: 'sfx/highlight_swipe.wav', vol: 0.22 });
  } else if (template === 'quote_highlight') {
    popTimings.push({ sec: 0.65, file: 'sfx/highlight_swipe.wav', vol: 0.24 });
  } else if (template === 'catalyst_chart' && Array.isArray(props.catalysts)) {
    props.catalysts.slice(0, 4).forEach((c: any, idx: number) => {
      popTimings.push({ sec: Number(c.delaySec ?? 0.9 + idx * 0.95), file: 'sfx/whisper_pop.wav', vol: 0.22 });
    });
  } else if (template === 'time_rewind') {
    popTimings.push({ sec: 1.0, file: 'sfx/whisper_pop.wav', vol: 0.22 });
  } else if (template === 'drawdown_overlay') {
    popTimings.push({ sec: 0.15, file: props.bullish ? 'sfx/whisper_pop.wav' : 'sfx/pop_negative.wav', vol: 0.22 });
  } else if (template === 'price_vs_fundamentals') {
    popTimings.push({ sec: 1.4, file: 'sfx/highlight_swipe.wav', vol: 0.22 });
    popTimings.push({ sec: 2.4, file: 'sfx/whisper_pop.wav', vol: 0.22 });
  } else if (template === 'agenda_roadmap') {
    [0, 1, 2].forEach((i) => popTimings.push({ sec: 0.2 + i * 1.1, file: 'sfx/whisper_pop.wav', vol: 0.22 }));
  } else if (template === 'metric_compare') {
    popTimings.push({ sec: 0.75, file: 'sfx/whisper_pop.wav', vol: 0.22 });
  } else if (template === 'media_showcase') {
    popTimings.push({ sec: 0.32, file: 'sfx/whisper_pop.wav', vol: 0.20 });
  } else if (template === 'stock_price_trace') {
    popTimings.push({ sec: 3.45, file: 'sfx/whisper_pop.wav', vol: 0.24 });
  } else if (template === 'lower_third_stat') {
    popTimings.push({ sec: 0.25, file: 'sfx/whisper_pop.wav', vol: 0.20 });
  } else if (template === 'revenue_bars') {
    [0, 1, 2, 3].forEach((i) => popTimings.push({ sec: 0.35 + i * 0.25, file: 'sfx/whisper_pop.wav', vol: 0.18 }));
  } else if (template === 'timeline_milestones') {
    [0, 1, 2, 3].forEach((i) => popTimings.push({ sec: 0.45 + i * 0.45, file: 'sfx/whisper_pop.wav', vol: 0.20 }));
  } else if (template === 'verdict_gauge') {
    popTimings.push({ sec: 0.95, file: 'sfx/whisper_pop.wav', vol: 0.24 });
  }

  return (
    <div style={{ position: 'relative', width: 1920, height: 1080, background: isOverlay ? 'transparent' : '#050B2F' }}>
      <SceneTransition transparent={isOverlay}>{body}</SceneTransition>
      <Audio src={staticFile('sfx/tactile_tick.wav')} volume={0.24} />
      {popTimings.map((ev, i) => (
        <Sequence key={i} from={Math.max(1, Math.round(ev.sec * fps))} durationInFrames={Math.round(1.0 * fps)}>
          <Audio src={staticFile(ev.file)} volume={ev.vol} />
        </Sequence>
      ))}
    </div>
  );
};
