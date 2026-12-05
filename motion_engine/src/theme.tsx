import React from 'react';
import { Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';

/**
 * Fundamentals of Investing — Official Brand Kit
 * Sampled directly from Tevis's Channel Title Card:
 *   - Deep Royal Navy:  #050B2F / #03061C / #12173B
 *   - Brushed Gold:     #E3AD5B / #F3CC7E / #BC9550
 *   - Semantic Finance: #2DD4A8 (bullish) / #F45B69 (bearish)
 */
export const BRAND = {
  bgDeep: '#03061C',
  bgNavy: '#050B2F',
  bgCard: 'rgba(13, 18, 52, 0.92)',
  bgCardElevated: 'rgba(18, 23, 59, 0.94)',
  bgCardGlass: 'rgba(10, 15, 44, 0.84)',
  gold: '#E3AD5B',
  goldBright: '#F3CC7E',
  goldMid: '#CD9D4F',
  goldMuted: '#BC9550',
  bullish: '#2DD4A8',
  bearish: '#F45B69',
  text: '#F8FAFC',
  textMuted: '#9AA8C7',
  fontSans: '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", "Helvetica Neue", sans-serif',
  fontSerif: 'Georgia, "Times New Roman", serif',
};

/** Smooth 6-frame agency entrance & exit transition wrapper */
export const SceneTransition: React.FC<{
  transparent?: boolean;
  children: React.ReactNode;
}> = ({ transparent = false, children }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const fadeIn = interpolate(frame, [0, 7], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });
  const fadeOut = interpolate(frame, [Math.max(8, durationInFrames - 8), durationInFrames], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.in(Easing.cubic),
  });
  const scaleIn = transparent
    ? 1
    : interpolate(frame, [0, 9], [1.03, 1], {
        extrapolateLeft: 'clamp',
        extrapolateRight: 'clamp',
        easing: Easing.out(Easing.cubic),
      });

  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        opacity: fadeIn * fadeOut,
        transform: scaleIn !== 1 ? `scale(${scaleIn})` : undefined,
      }}
    >
      {children}
    </div>
  );
};

export const StageBackdrop: React.FC<{
  glowX?: number;
  glowY?: number;
  glowIntensity?: number;
  ribbon?: boolean;
}> = ({ glowX = 52, glowY = 108, glowIntensity = 0.34, ribbon = false }) => {
  const frame = useCurrentFrame();
  const driftX = Math.sin(frame / 32) * 4;
  const driftY = Math.cos(frame / 42) * 2.5;

  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        background: `linear-gradient(155deg, #060D38 0%, ${BRAND.bgNavy} 48%, ${BRAND.bgDeep} 100%)`,
        overflow: 'hidden',
      }}
    >
      {/* Subtle diagonal architectural gold hairlines echoing Tevis's title card */}
      <svg
        viewBox="0 0 1920 1080"
        style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', opacity: 0.16 }}
      >
        <line x1="-100" y1="860" x2="760" y2="-60" stroke={BRAND.gold} strokeWidth="1.5" />
        <line x1="-40" y1="920" x2="820" y2="0" stroke={BRAND.goldMuted} strokeWidth="1" />
        <line x1="1220" y1="1140" x2="2040" y2="260" stroke={BRAND.gold} strokeWidth="1.5" />
        <line x1="1280" y1="1180" x2="2100" y2="300" stroke={BRAND.goldMuted} strokeWidth="1" />
      </svg>

      {/* Primary brushed-gold bottom radial glow */}
      <div
        style={{
          position: 'absolute',
          inset: -60,
          background: `radial-gradient(ellipse 76% 54% at ${glowX + driftX}% ${glowY + driftY}%, rgba(227, 173, 91, ${glowIntensity}) 0%, rgba(188, 149, 80, ${glowIntensity * 0.38}) 42%, rgba(5, 11, 47, 0) 76%)`,
        }}
      />
      {/* Top-left royal-indigo depth lift */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background:
            'radial-gradient(ellipse 52% 42% at 18% 12%, rgba(44, 62, 160, 0.24) 0%, rgba(5, 11, 47, 0) 72%)',
        }}
      />
      {ribbon && (
        <svg
          viewBox="0 0 1920 1080"
          style={{
            position: 'absolute',
            inset: 0,
            width: '100%',
            height: '100%',
            opacity: 0.44,
            filter: 'blur(38px)',
          }}
        >
          <path
            d={`M -120 ${740 + Math.sin(frame / 18) * 26} C 420 ${860 + Math.cos(frame / 22) * 35}, 1100 ${460 + Math.sin(frame / 16) * 30}, 2060 ${410 + Math.cos(frame / 20) * 24}`}
            fill="none"
            stroke={BRAND.gold}
            strokeWidth="66"
            strokeLinecap="round"
          />
        </svg>
      )}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background:
            'radial-gradient(ellipse 95% 95% at 50% 50%, rgba(0,0,0,0) 54%, rgba(2,4,18,0.62) 100%)',
        }}
      />
    </div>
  );
};

export const GlassPill: React.FC<{
  label: string;
  icon?: 'doc' | 'check' | 'clock' | 'alert';
  delaySec?: number;
  accentColor?: string;
  style?: React.CSSProperties;
}> = ({ label, icon = 'doc', delaySec = 0, accentColor = BRAND.gold, style }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({
    frame: frame - Math.round(delaySec * fps),
    fps,
    config: { damping: 16, stiffness: 180, mass: 0.8 },
  });

  return (
    <div
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 12,
        padding: '10px 26px 10px 12px',
        borderRadius: 999,
        background: 'linear-gradient(180deg, rgba(18, 25, 68, 0.95) 0%, rgba(7, 12, 42, 0.98) 100%)',
        border: `1.8px solid ${accentColor}`,
        boxShadow: `0 0 26px ${accentColor}52, 0 10px 28px rgba(0, 0, 0, 0.68), inset 0 1px 0 rgba(255,255,255,0.22)`,
        color: '#ffffff',
        fontFamily: BRAND.fontSans,
        fontSize: 26,
        fontWeight: 600,
        letterSpacing: '-0.015em',
        transform: `translateY(${interpolate(p, [0, 1], [-14, 0])}px) scale(${interpolate(p, [0, 1], [0.9, 1])})`,
        opacity: interpolate(p, [0, 0.4, 1], [0, 0.9, 1]),
        ...style,
      }}
    >
      <div
        style={{
          width: 34,
          height: 34,
          borderRadius: 999,
          border: `1.6px solid ${accentColor}`,
          background: `${accentColor}22`,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          flexShrink: 0,
        }}
      >
        {icon === 'check' ? (
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none">
            <path d="M5 12.5L9.5 17L19 7.5" stroke={BRAND.goldBright} strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        ) : icon === 'clock' ? (
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none">
            <circle cx="12" cy="12" r="8" stroke="#fff" strokeWidth="2" />
            <path d="M12 8V12L14.8 13.8" stroke={BRAND.goldBright} strokeWidth="2" strokeLinecap="round" />
          </svg>
        ) : icon === 'alert' ? (
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none">
            <path d="M12 8V13M12 16.5V17" stroke={BRAND.bearish} strokeWidth="2.8" strokeLinecap="round" />
          </svg>
        ) : (
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none">
            <path d="M7 3.5H14.5L18.5 7.5V20.5H7V3.5Z" stroke="#fff" strokeWidth="1.9" strokeLinejoin="round" />
            <path d="M10 11.5H15.5M10 15.5H14" stroke={BRAND.goldBright} strokeWidth="1.8" strokeLinecap="round" />
          </svg>
        )}
      </div>
      <span>{label}</span>
    </div>
  );
};
