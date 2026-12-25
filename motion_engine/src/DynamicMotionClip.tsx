import React from 'react';
import { MissingPrice, priceInputMissing } from './priceInput';
import {
  AgendaRoadmapTemplate,
  CatalystChartTemplate,
  ChecklistOverlayTemplate,
  DrawdownOverlayTemplate,
  LowerThirdStatTemplate,
  MediaShowcaseTemplate,
  MetricCompareTemplate,
  NewsCalloutTemplate,
  PipBulletsFrameTemplate,
  PipChartFrameTemplate,
  PipStatFrameTemplate,
  PriceVsFundamentalsTemplate,
  QuoteHighlightTemplate,
  RevenueBarsTemplate,
  StatHeroTemplate,
  StockDrawdownChartTemplate,
  StockPriceTraceTemplate,
  TimelineMilestonesTemplate,
  TimeRewindTemplate,
  VerdictGaugeTemplate,
} from './templates';
import { IndexedComparison } from './IndexedComparison';
import {
  BullBearMatrixTemplate,
  ChapterBumperTemplate,
  EarningsScorecardTemplate,
  EcosystemFlywheelTemplate,
  ExecQuoteCardTemplate,
  PipVersusFrameTemplate,
  PortfolioAllocationTemplate,
  RiskAlertOverlayTemplate,
  ScenarioProjectorTemplate,
  TextBehindHeadHookTemplate,
  TickerBugOverlayTemplate,
  ValuationLadderTemplate,
  WaterfallBridgeTemplate,
} from './templates_pro';
import { prettyDates } from './chartScale';
import { BackdropContext, BackdropInput, TailContext } from './cleanKit';
import { CLEAN_DESIGNS, CLEAN_ONLY } from './cleanDesigns';
import { LayoutCheck } from './LayoutCheck';
import { GeoMapStoryTemplate } from './template_geo_map';
import { MotionStyleConfig, MotionThemeProvider, resolveMotionTheme, SceneTransition } from './theme';

export interface MotionClipInputProps {
  template: string;
  durationSec?: number;
  /** Extra seconds after durationSec, for designs that never stand still. */
  tailSec?: number;
  transparent?: boolean;
  /** 'clean' draws the newer version of a design where one exists. */
  look?: string;
  /** The moving background for full-screen slides. */
  backdrop?: BackdropInput | null;
  /** Report where the text is while rendering, for cc_layout.py. */
  check?: boolean;
  props: Record<string, any>;
  style?: Partial<MotionStyleConfig> | null;
}

export const DynamicMotionClip: React.FC<MotionClipInputProps> = ({
  template,
  transparent = false,
  tailSec = 0,
  look,
  backdrop,
  check = false,
  props: rawProps = {},
  style,
}) => {
  const props = React.useMemo(() => prettyDates(rawProps), [rawProps]);
  const resolvedTheme = resolveMotionTheme(style);
  const root = React.useRef<HTMLDivElement>(null);
  const isOverlay =
    transparent ||
    template === 'checklist_overlay' ||
    template === 'drawdown_overlay' ||
    template === 'lower_third_stat' ||
    template === 'pip_stat_frame' ||
    template === 'pip_chart_frame' ||
    template === 'pip_bullets_frame' ||
    template === 'pip_versus_frame' ||
    template === 'risk_alert_overlay' ||
    template === 'ticker_bug_overlay';

  const Clean = look === 'clean' || CLEAN_ONLY.has(template) ? CLEAN_DESIGNS[template] : undefined;
  let body: React.ReactNode = null;
  if (priceInputMissing(template, props)) {
    body = <MissingPrice />;
  } else if (Clean) {
    body = <TailContext.Provider value={tailSec}><BackdropContext.Provider value={isOverlay ? null : backdrop || null}><Clean props={props} /></BackdropContext.Provider></TailContext.Provider>;
  } else switch (template) {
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
      body = props?.variant === 'indexed'
        ? <IndexedComparison props={props} />
        : <PriceVsFundamentalsTemplate props={props} />;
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
    case 'stock_drawdown_chart':
      body = <StockDrawdownChartTemplate props={props} />;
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
    case 'pip_stat_frame':
      body = <PipStatFrameTemplate props={props} />;
      break;
    case 'pip_chart_frame':
      body = <PipChartFrameTemplate props={props} />;
      break;
    case 'pip_bullets_frame':
      body = <PipBulletsFrameTemplate props={props} />;
      break;
    case 'bull_bear_matrix':
      body = <BullBearMatrixTemplate props={props} />;
      break;
    case 'valuation_ladder':
      body = <ValuationLadderTemplate props={props} />;
      break;
    case 'waterfall_bridge':
      body = <WaterfallBridgeTemplate props={props} />;
      break;
    case 'scenario_projector':
      body = <ScenarioProjectorTemplate props={props} />;
      break;
    case 'ecosystem_flywheel':
      body = <EcosystemFlywheelTemplate props={props} />;
      break;
    case 'chapter_bumper':
      body = <ChapterBumperTemplate props={props} />;
      break;
    case 'earnings_scorecard':
      body = <EarningsScorecardTemplate props={props} />;
      break;
    case 'portfolio_allocation':
      body = <PortfolioAllocationTemplate props={props} />;
      break;
    case 'exec_quote_card':
      body = <ExecQuoteCardTemplate props={props} />;
      break;
    case 'pip_versus_frame':
      body = <PipVersusFrameTemplate props={props} />;
      break;
    case 'risk_alert_overlay':
      body = <RiskAlertOverlayTemplate props={props} />;
      break;
    case 'ticker_bug_overlay':
      body = <TickerBugOverlayTemplate props={props} />;
      break;
    case 'geo_map_story':
      body = <GeoMapStoryTemplate props={props} />;
      break;
    case 'text_behind_head_hook':
      body = <TextBehindHeadHookTemplate props={props} />;
      break;
    default:
      body = <StatHeroTemplate props={props} />;
  }

  // Option 4 (Silent): all motion graphics render without SFX so Tevis's spoken dialogue stays 100% clean.
  return (
    <MotionThemeProvider style={style}>
      <div
        ref={root}
        style={{
          position: 'relative',
          width: 1920,
          height: 1080,
          background: isOverlay ? 'transparent' : resolvedTheme.bgNavy,
        }}
      >
        <SceneTransition transparent={isOverlay}>{body}</SceneTransition>
      </div>
      {check ? <LayoutCheck root={root} /> : null}
    </MotionThemeProvider>
  );
};
