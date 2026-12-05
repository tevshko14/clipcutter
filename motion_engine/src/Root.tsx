import React from 'react';
import { Composition } from 'remotion';
import { DynamicMotionClip, MotionClipInputProps } from './DynamicMotionClip';

export const RemotionRoot: React.FC = () => {
  return (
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
        const dur = Math.max(2.0, Math.min(18.0, Number(p.durationSec || 5.0)));
        return {
          durationInFrames: Math.round(dur * 30),
          fps: 30,
          width: 1920,
          height: 1080,
        };
      }}
    />
  );
};
