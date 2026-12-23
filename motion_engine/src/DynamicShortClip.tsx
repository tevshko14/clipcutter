import React from 'react';
import { MissingPrice, priceInputMissing } from './priceInput';
import { useVideoConfig } from 'remotion';
import { prettyDates } from './chartScale';
import { CLEAN_SHORTS } from './CleanShorts';
import { MotionStyleConfig, MotionThemeProvider, resolveMotionTheme, SceneTransition } from './theme';
import {
  ShortBarsCompareTemplate,
  ShortCaptionsLayerTemplate,
  ShortChecklistSaveTemplate,
  ShortDrawdownChartTemplate,
  ShortExhibitFrameTemplate,
  ShortHookBannerTemplate,
  ShortMetricCounterTemplate,
  ShortQuoteCardTemplate,
  ShortSliderRevealTemplate,
  ShortStatPunchTemplate,
  ShortStockTraceTemplate,
  ShortTextBehindHeadTemplate,
  ShortTransparentContext,
  ShortVerdictStampTemplate,
  ShortVideoFrameTemplate,
} from './short_templates';

export interface ShortClipInputProps {
  template: string;
  durationSec?: number;
  transparent?: boolean;
  look?: string;
  canvasWidth?: number;
  canvasHeight?: number;
  props: Record<string, any>;
  style?: Partial<MotionStyleConfig> | null;
}

export const DynamicShortClip: React.FC<ShortClipInputProps> = ({
  template,
  transparent = false,
  look,
  props: rawProps = {},
  style,
}) => {
  const props = React.useMemo(() => prettyDates(rawProps), [rawProps]);
  const { width, height } = useVideoConfig();
  const resolvedTheme = resolveMotionTheme(style);
  const isOverlay =
    transparent ||
    template === 'short_hook_banner' ||
    template === 'short_video_frame' ||
    template === 'short_captions_layer' ||
    template === 'short_text_behind_head';

  const Clean = look === 'clean' || template === 'short_beat_bar' || template === 'short_company_slice' ? CLEAN_SHORTS[template] : undefined;
  let body: React.ReactNode = null;
  if (priceInputMissing(template, props)) {
    body = <MissingPrice />;
  } else if (Clean) {
    body = <Clean props={props} over={isOverlay} />;
  } else switch (template) {
    case 'short_hook_banner':
      body = <ShortHookBannerTemplate props={props} />;
      break;
    case 'short_stock_trace':
      body = <ShortStockTraceTemplate props={props} />;
      break;
    case 'short_drawdown_chart':
      body = <ShortDrawdownChartTemplate props={props} />;
      break;
    case 'short_stat_punch':
      body = <ShortStatPunchTemplate props={props} />;
      break;
    case 'short_bars_compare':
      body = <ShortBarsCompareTemplate props={props} />;
      break;
    case 'short_exhibit_frame':
      body = <ShortExhibitFrameTemplate props={props} />;
      break;
    case 'short_quote_card':
      body = <ShortQuoteCardTemplate props={props} />;
      break;
    case 'short_video_frame':
      body = <ShortVideoFrameTemplate props={props} />;
      break;
    case 'short_captions_layer':
      body = <ShortCaptionsLayerTemplate props={props} />;
      break;
    case 'short_checklist_save':
      body = <ShortChecklistSaveTemplate props={props} />;
      break;
    case 'short_text_behind_head':
      body = <ShortTextBehindHeadTemplate props={props} />;
      break;
    case 'short_slider_reveal':
      body = <ShortSliderRevealTemplate props={props} />;
      break;
    case 'short_metric_counter':
      body = <ShortMetricCounterTemplate props={props} />;
      break;
    case 'short_verdict_stamp':
      body = <ShortVerdictStampTemplate props={props} />;
      break;
    default:
      body = <ShortStatPunchTemplate props={props} />;
  }

  return (
    <MotionThemeProvider style={style}>
      <ShortTransparentContext.Provider value={isOverlay}>
        <div
          style={{
            position: 'relative',
            width,
            height,
            background: isOverlay ? 'transparent' : resolvedTheme.bgNavy,
            overflow: 'hidden',
          }}
        >
          {isOverlay ? body : <SceneTransition transparent={false}>{body}</SceneTransition>}
        </div>
      </ShortTransparentContext.Provider>
    </MotionThemeProvider>
  );
};
