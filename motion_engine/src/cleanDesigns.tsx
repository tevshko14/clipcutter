import React from 'react';
import {
  CleanAgenda, CleanAlert, CleanBehindHead, CleanBullets, CleanCases, CleanChapter, CleanExhibit, CleanLoop, CleanMove, CleanNews,
  CleanPassage, CleanQuote, CleanRewind, CleanTicker, CleanTimeline, CleanVerdict, CleanVersus,
} from './CleanCards';
import {
  CleanBridge, CleanCatalysts, CleanChartBeside, CleanDrawdown, CleanEarnings, CleanGap, CleanPortfolio, CleanPrice, CleanScenarios, CleanTable,
} from './CleanCharts';
import { CleanMap } from './CleanMap';
import { CleanBar, CleanReceipt, CleanSlice } from './CleanMore';
import { CleanMoneyFlow, CleanPriceMath } from './CleanNext';
import { CleanBars, CleanCompare, CleanLowerThird, CleanPoints, CleanSidePanel, CleanStat } from './CleanLook';

/** The clean version of each design. Keep in step with CLEAN_TEMPLATES in cc_motion.py. */
export const CLEAN_DESIGNS: Record<string, React.FC<{ props: Record<string, any> }>> = {
  stat_hero: CleanStat,
  metric_compare: CleanCompare,
  revenue_bars: CleanBars,
  stock_price_trace: CleanPrice,
  pip_stat_frame: CleanSidePanel,
  checklist_overlay: CleanPoints,
  lower_third_stat: CleanLowerThird,
  media_showcase: CleanExhibit,
  news_callout: CleanNews,
  timeline_milestones: CleanTimeline,
  quote_highlight: CleanPassage,
  exec_quote_card: CleanQuote,
  risk_alert_overlay: CleanAlert,
  drawdown_overlay: CleanMove,
  ticker_bug_overlay: CleanTicker,
  pip_bullets_frame: CleanBullets,
  pip_versus_frame: CleanVersus,
  pip_chart_frame: CleanChartBeside,
  verdict_gauge: CleanVerdict,
  ecosystem_flywheel: CleanLoop,
  price_vs_fundamentals: CleanGap,
  agenda_roadmap: CleanAgenda,
  stock_drawdown_chart: CleanDrawdown,
  portfolio_allocation: CleanPortfolio,
  earnings_scorecard: CleanEarnings,
  waterfall_bridge: CleanBridge,
  chapter_bumper: CleanChapter,
  bull_bear_matrix: CleanCases,
  scenario_projector: CleanScenarios,
  text_behind_head_hook: CleanBehindHead,
  catalyst_chart: CleanCatalysts,
  time_rewind: CleanRewind,
  geo_map_story: CleanMap,
  valuation_ladder: CleanTable,
  money_flow: CleanMoneyFlow,
  price_math: CleanPriceMath,
  beat_bar: CleanBar,
  company_slice: CleanSlice,
  call_receipt: CleanReceipt,
};

/** These have no classic version, so they look the same whichever look is chosen. */
export const CLEAN_ONLY = new Set(['money_flow', 'price_math', 'beat_bar', 'company_slice', 'call_receipt']);
