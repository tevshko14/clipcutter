import React from 'react';
import { Composition } from 'remotion';
import { DynamicMotionClip, MotionClipInputProps } from './DynamicMotionClip';
import { ReelTitle } from './CleanChannel';
import { SubscribePage } from './CleanSubscribe';
import { MotionThemeProvider } from './theme';
import { DynamicShortClip, ShortClipInputProps } from './DynamicShortClip';

const TitleClip: React.FC<Record<string, unknown>> = (props) => <MotionThemeProvider><ReelTitle props={props} /></MotionThemeProvider>;
const SubscribeClip: React.FC<Record<string, unknown>> = (props) => <MotionThemeProvider><SubscribePage props={props} /></MotionThemeProvider>;

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="DynamicMotionClip"
        component={DynamicMotionClip as unknown as React.FC<Record<string, unknown>>}
        durationInFrames={150}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          template: 'stat_hero',
          durationSec: 5.0,
          transparent: false,
          props: {
            pill: 'Key Figure',
            docHeader: 'Fundamentals of Investing',
            docTitle: 'ANALYSIS',
            docSub: 'Q4 Report',
            statNumber: 167,
            statUnit: 'Pages',
          },
        }}
        calculateMetadata={({ props }) => {
          const p = props as unknown as MotionClipInputProps;
          const dur = Math.max(2.0, Math.min(80.0, Number(p.durationSec || 5.0))) + Math.max(0, Number(p.tailSec || 0));
          return {
            durationInFrames: Math.round(dur * 30),
            fps: 30,
            width: 1920,
            height: 1080,
          };
        }}
      />
      <Composition
        id="ReelTitle"
        component={TitleClip}
        durationInFrames={222}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{}}
        calculateMetadata={({ props }) => ({ durationInFrames: Math.round(Number(props.durationSec || 7.4) * 30) })}
      />
      <Composition
        id="SubscribePage"
        component={SubscribeClip}
        durationInFrames={262}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{}}
        calculateMetadata={({ props }) => ({ durationInFrames: Math.round(Number(props.durationSec || 8.7) * 30) })}
      />
      <Composition
        id="DynamicShortClip"
        component={DynamicShortClip as unknown as React.FC<Record<string, unknown>>}
        durationInFrames={150}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{
          template: 'short_stat_punch',
          durationSec: 5.0,
          transparent: false,
          canvasWidth: 1080,
          canvasHeight: 1920,
          props: {
            ticker: 'SOFI',
            kicker: 'KEY METRIC',
            headline: 'Record Member Growth',
            prefix: '+',
            statNumber: 35,
            suffix: '%',
            statUnit: 'Year-over-Year',
            sentiment: 'bullish',
          },
        }}
        calculateMetadata={({ props }) => {
          const p = props as unknown as ShortClipInputProps;
          const dur = Math.max(1.0, Math.min(210.0, Number(p.durationSec || 5.0)));
          const w = Math.max(360, Math.min(2160, Math.round(Number(p.canvasWidth || 1080))));
          const h = Math.max(360, Math.min(2160, Math.round(Number(p.canvasHeight || 1920))));
          return {
            durationInFrames: Math.max(1, Math.round(dur * 30)),
            fps: 30,
            width: w,
            height: h,
          };
        }}
      />
    </>
  );
};
