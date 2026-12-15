import React, { createContext, useContext, useMemo } from 'react';
import { Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';

/**
 * Fundamentals of Investing — Official Brand Kit (Default Fallback)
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
  fontDisplay: '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", "Helvetica Neue", sans-serif',
  fontSerif: 'Georgia, "Times New Roman", serif',
  fontMono: '"SF Mono", ui-monospace, Menlo, Monaco, monospace',
};

export interface MotionColorTokens {
  bgDeep: string;
  bgNavy: string;
  bgCard: string;
  bgCardElevated: string;
  bgCardGlass: string;
  gold: string;
  goldBright: string;
  goldMid: string;
  goldMuted: string;
  bullish: string;
  bearish: string;
  text: string;
  textMuted: string;
}

export interface MotionStyleConfig {
  preset_id?: string;
  font_pairing?: string;
  surface_mode?: 'institutional_glass' | 'editorial_paper' | string;
  spring_preset?: 'institutional' | 'snappy' | 'editorial' | string;
  glow_intensity?: number;
  ribbon_enabled?: boolean;
  texture_intensity?: number;
  border_weight?: number;
  safe_area_padding?: number;
  default_duration_sec?: number;
  colors?: Partial<MotionColorTokens>;
}

export interface FontPairingSpec {
  id: string;
  fontSans: string;
  fontDisplay: string;
  fontSerif: string;
  fontMono: string;
  displayWeight: number;
  displayTracking: string;
}

export const FONT_PAIRINGS: Record<string, FontPairingSpec> = {
  institutional_sans: {
    id: 'institutional_sans',
    fontSans: '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", "Helvetica Neue", sans-serif',
    fontDisplay: '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", "Helvetica Neue", sans-serif',
    fontSerif: 'Georgia, "Times New Roman", serif',
    fontMono: '"SF Mono", ui-monospace, Menlo, Monaco, monospace',
    displayWeight: 800,
    displayTracking: '-0.025em',
  },
  editorial_serif: {
    id: 'editorial_serif',
    fontSans: '"Avenir Next", -apple-system, BlinkMacSystemFont, "Helvetica Neue", sans-serif',
    fontDisplay: '"New York", "Iowan Old Style", Georgia, "Palatino Linotype", serif',
    fontSerif: '"New York", "Iowan Old Style", Georgia, serif',
    fontMono: '"SF Mono", ui-monospace, Menlo, monospace',
    displayWeight: 700,
    displayTracking: '-0.015em',
  },
  condensed_display: {
    id: 'condensed_display',
    fontSans: '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", sans-serif',
    fontDisplay: '"DIN Condensed", "Avenir Next Condensed", "Arial Narrow", "Helvetica Neue", sans-serif',
    fontSerif: 'Georgia, "Times New Roman", serif',
    fontMono: '"SF Mono", ui-monospace, Menlo, monospace',
    displayWeight: 800,
    displayTracking: '0.015em',
  },
  tabular_mono: {
    id: 'tabular_mono',
    fontSans: '-apple-system, BlinkMacSystemFont, "SF Pro Text", "Inter", sans-serif',
    fontDisplay: '"SF Mono", "JetBrains Mono", ui-monospace, Menlo, monospace',
    fontSerif: 'Georgia, "Times New Roman", serif',
    fontMono: '"SF Mono", "JetBrains Mono", ui-monospace, Menlo, monospace',
    displayWeight: 700,
    displayTracking: '-0.02em',
  },
};

export interface SpringPresetSpec {
  id: string;
  dampingScale: number;
  stiffnessScale: number;
  speedScale: number;
}

export const SPRING_PRESETS: Record<string, SpringPresetSpec> = {
  // Calibrated broadcast-grade settle: crisp deceleration, zero rubbery wobble
  institutional: { id: 'institutional', dampingScale: 1.14, stiffnessScale: 1.12, speedScale: 1.04 },
  snappy: { id: 'snappy', dampingScale: 0.96, stiffnessScale: 1.42, speedScale: 1.18 },
  editorial: { id: 'editorial', dampingScale: 1.28, stiffnessScale: 0.86, speedScale: 0.90 },
  broadcast_impact: { id: 'broadcast_impact', dampingScale: 0.86, stiffnessScale: 1.56, speedScale: 1.12 },
};

/**
 * Broadcast-grade easing curves & deterministic pacing helpers.
 * Keeps motion sharp, intentional, and free of generic linear or rubbery AI feel.
 */
export const MOTION_CURVES = {
  broadcastDecel: Easing.bezier(0.16, 1, 0.3, 1),
  easeOutExpo: Easing.bezier(0.19, 1, 0.22, 1),
  easeOutQuint: Easing.bezier(0.22, 1, 0.36, 1),
  easeInOutQuart: Easing.bezier(0.76, 0, 0.24, 1),
};

export function staggerDelayFrames(index: number, stepFrames = 4): number {
  return Math.max(0, Math.round(index * stepFrames));
}

export function smoothEnter(frame: number, startFrame = 0, durationFrames = 14): number {
  const dur = Math.max(1, durationFrames);
  return interpolate(frame, [startFrame, startFrame + dur], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: MOTION_CURVES.broadcastDecel,
  });
}

export const DEFAULT_MOTION_STYLE: Required<Omit<MotionStyleConfig, 'colors'>> & { colors: MotionColorTokens } = {
  preset_id: 'royal_navy_gold',
  font_pairing: 'institutional_sans',
  surface_mode: 'institutional_glass',
  spring_preset: 'institutional',
  glow_intensity: 0.34,
  ribbon_enabled: false,
  texture_intensity: 0.0,
  border_weight: 2.0,
  safe_area_padding: 0,
  default_duration_sec: 6.5,
  colors: {
    bgDeep: BRAND.bgDeep,
    bgNavy: BRAND.bgNavy,
    bgCard: BRAND.bgCard,
    bgCardElevated: BRAND.bgCardElevated,
    bgCardGlass: BRAND.bgCardGlass,
    gold: BRAND.gold,
    goldBright: BRAND.goldBright,
    goldMid: BRAND.goldMid,
    goldMuted: BRAND.goldMuted,
    bullish: BRAND.bullish,
    bearish: BRAND.bearish,
    text: BRAND.text,
    textMuted: BRAND.textMuted,
  },
};

export function hexToRgb(color: string, fallback: [number, number, number] = [227, 173, 91]): [number, number, number] {
  const s = (color || '').trim();
  const hexMatch = /^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/.exec(s);
  if (hexMatch) {
    let hex = hexMatch[1];
    if (hex.length === 3) {
      hex = hex[0] + hex[0] + hex[1] + hex[1] + hex[2] + hex[2];
    }
    return [
      parseInt(hex.slice(0, 2), 16),
      parseInt(hex.slice(2, 4), 16),
      parseInt(hex.slice(4, 6), 16),
    ];
  }
  const rgbMatch = /^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/.exec(s);
  if (rgbMatch) {
    return [Number(rgbMatch[1]), Number(rgbMatch[2]), Number(rgbMatch[3])];
  }
  return fallback;
}

export function withAlpha(color: string, alpha: number): string {
  const [r, g, b] = hexToRgb(color);
  const a = Math.max(0, Math.min(1, alpha));
  return `rgba(${r}, ${g}, ${b}, ${Number(a.toFixed(3))})`;
}

function relativeLuminance(color: string): number {
  const [r, g, b] = hexToRgb(color, [5, 11, 47]).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export interface ResolvedMotionTheme extends MotionColorTokens {
  presetId: string;
  surfaceMode: 'institutional_glass' | 'editorial_paper';
  isPaper: boolean;
  fontPairingId: string;
  fontSans: string;
  fontDisplay: string;
  fontSerif: string;
  fontMono: string;
  displayWeight: number;
  displayTracking: string;
  springPreset: SpringPresetSpec;
  glowIntensity: number;
  ribbonEnabled: boolean;
  textureIntensity: number;
  borderWeight: number;
  safeAreaPadding: number;
  defaultDurationSec: number;
  inkOnAccent: string;
  inkOnBrightAccent: string;
  cardBorder: string;
  subtleBorder: string;
  subtleFill: string;
  panelGradient: string;
  pillBg: string;
  pillText: string;
  shadowCard: string;
  slicePalette: string[];
  spring: (opts: {
    frame: number;
    fps: number;
    config?: { damping?: number; stiffness?: number; mass?: number; overshootClamping?: boolean };
  }) => number;
}

export function resolveMotionTheme(style?: Partial<MotionStyleConfig> | null): ResolvedMotionTheme {
  const src = style && typeof style === 'object' ? style : {};
  const colors: MotionColorTokens = {
    ...DEFAULT_MOTION_STYLE.colors,
    ...(src.colors && typeof src.colors === 'object' ? src.colors : {}),
  };

  const fontSpec = FONT_PAIRINGS[String(src.font_pairing || 'institutional_sans')] || FONT_PAIRINGS.institutional_sans;
  const springSpec = SPRING_PRESETS[String(src.spring_preset || 'institutional')] || SPRING_PRESETS.institutional;
  const surfaceMode = src.surface_mode === 'editorial_paper' ? 'editorial_paper' : 'institutional_glass';
  const isPaper = surfaceMode === 'editorial_paper' || relativeLuminance(colors.bgNavy) > 0.45;

  const glowIntensity =
    typeof src.glow_intensity === 'number' && Number.isFinite(src.glow_intensity)
      ? Math.max(0, Math.min(0.7, src.glow_intensity))
      : DEFAULT_MOTION_STYLE.glow_intensity;
  const ribbonEnabled = Boolean(src.ribbon_enabled ?? DEFAULT_MOTION_STYLE.ribbon_enabled);
  const textureIntensity =
    typeof src.texture_intensity === 'number' && Number.isFinite(src.texture_intensity)
      ? Math.max(0, Math.min(1, src.texture_intensity))
      : DEFAULT_MOTION_STYLE.texture_intensity;
  const borderWeight =
    typeof src.border_weight === 'number' && Number.isFinite(src.border_weight)
      ? Math.max(1, Math.min(3.5, src.border_weight))
      : DEFAULT_MOTION_STYLE.border_weight;
  const safeAreaPadding =
    typeof src.safe_area_padding === 'number' && Number.isFinite(src.safe_area_padding)
      ? Math.max(0, Math.min(48, Math.round(src.safe_area_padding)))
      : DEFAULT_MOTION_STYLE.safe_area_padding;
  const defaultDurationSec =
    typeof src.default_duration_sec === 'number' && Number.isFinite(src.default_duration_sec)
      ? Math.max(3.5, Math.min(12, src.default_duration_sec))
      : DEFAULT_MOTION_STYLE.default_duration_sec;

  const inkOnAccent = relativeLuminance(colors.gold) > 0.36 ? '#050B2F' : '#FFFFFF';
  const inkOnBrightAccent = relativeLuminance(colors.goldBright) > 0.36 ? '#050B2F' : '#FFFFFF';

  const cardBorder = isPaper ? withAlpha(colors.text, 0.22) : withAlpha(colors.gold, 0.38);
  const subtleBorder = isPaper ? withAlpha(colors.text, 0.14) : 'rgba(255, 255, 255, 0.11)';
  const subtleFill = isPaper ? withAlpha(colors.text, 0.055) : 'rgba(255, 255, 255, 0.05)';
  const panelGradient = isPaper
    ? `linear-gradient(180deg, ${colors.bgCardElevated} 0%, ${colors.bgCard} 100%)`
    : `linear-gradient(180deg, ${colors.bgCardElevated} 0%, ${colors.bgCard} 100%)`;
  const pillBg = isPaper
    ? colors.bgCardElevated
    : `linear-gradient(180deg, ${colors.bgCardElevated} 0%, ${colors.bgNavy} 100%)`;
  const pillText = isPaper ? colors.text : '#ffffff';
  const shadowCard = isPaper
    ? `0 12px 30px ${withAlpha(colors.text, 0.10)}, 4px 4px 0 ${withAlpha(colors.text, 0.12)}`
    : '0 24px 70px rgba(0, 0, 0, 0.62)';

  return {
    ...colors,
    presetId: String(src.preset_id || 'royal_navy_gold'),
    surfaceMode,
    isPaper,
    fontPairingId: fontSpec.id,
    fontSans: fontSpec.fontSans,
    fontDisplay: fontSpec.fontDisplay,
    fontSerif: fontSpec.fontSerif,
    fontMono: fontSpec.fontMono,
    displayWeight: fontSpec.displayWeight,
    displayTracking: fontSpec.displayTracking,
    springPreset: springSpec,
    glowIntensity,
    ribbonEnabled,
    textureIntensity,
    borderWeight,
    safeAreaPadding,
    defaultDurationSec,
    inkOnAccent,
    inkOnBrightAccent,
    cardBorder,
    subtleBorder,
    subtleFill,
    panelGradient,
    pillBg,
    pillText,
    shadowCard,
    slicePalette: [colors.gold, colors.bullish, '#60A5FA', '#A78BFA', '#F472B6', colors.textMuted],
    spring: ({ frame, fps, config = {} }) => {
      const scaledFrame = frame * springSpec.speedScale;
      return spring({
        frame: scaledFrame,
        fps,
        config: {
          damping: (config.damping ?? 16) * springSpec.dampingScale,
          stiffness: (config.stiffness ?? 135) * springSpec.stiffnessScale,
          mass: config.mass ?? 0.92,
          overshootClamping: config.overshootClamping,
        },
      });
    },
  };
}

const DEFAULT_RESOLVED_THEME = resolveMotionTheme(DEFAULT_MOTION_STYLE);

export const MotionThemeContext = createContext<ResolvedMotionTheme>(DEFAULT_RESOLVED_THEME);

export const MotionThemeProvider: React.FC<{
  style?: Partial<MotionStyleConfig> | null;
  children: React.ReactNode;
}> = ({ style, children }) => {
  const theme = useMemo(() => resolveMotionTheme(style), [style]);
  return <MotionThemeContext.Provider value={theme}>{children}</MotionThemeContext.Provider>;
};

export function useMotionTheme(): ResolvedMotionTheme {
  return useContext(MotionThemeContext);
}

/** Smooth 7-frame agency entrance wrapper (no forced exit fade so DaVinci Resolve clips drag cleanly longer or shorter) */
export const SceneTransition: React.FC<{
  transparent?: boolean;
  children: React.ReactNode;
}> = ({ transparent = false, children }) => {
  const frame = useCurrentFrame();
  const theme = useMotionTheme();
  const fadeIn = interpolate(frame, [0, 7], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });
  const scaleIn = transparent
    ? 1
    : interpolate(frame, [0, 9], [1.03, 1], {
        extrapolateLeft: 'clamp',
        extrapolateRight: 'clamp',
        easing: Easing.out(Easing.cubic),
      });
  const safeScale =
    !transparent && theme.safeAreaPadding > 0
      ? Math.max(0.88, 1 - (theme.safeAreaPadding * 2) / 1920)
      : 1;
  const totalScale = scaleIn * safeScale;

  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        opacity: fadeIn,
        transform: Math.abs(totalScale - 1) > 0.0005 ? `scale(${totalScale})` : undefined,
        transformOrigin: 'center center',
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
}> = ({ glowX = 52, glowY = 108, glowIntensity, ribbon = false }) => {
  const frame = useCurrentFrame();
  const theme = useMotionTheme();
  const driftX = Math.sin(frame / 32) * 4;
  const driftY = Math.cos(frame / 42) * 2.5;
  const effGlow = glowIntensity !== undefined
    ? glowIntensity * (theme.glowIntensity / Math.max(0.01, DEFAULT_MOTION_STYLE.glow_intensity))
    : theme.glowIntensity;
  const clampedGlow = Math.max(0, Math.min(0.75, effGlow));
  const showRibbon = ribbon || theme.ribbonEnabled;
  const textureOp = Math.max(0, Math.min(1, theme.textureIntensity));

  if (theme.isPaper) {
    // Vox-Style Editorial Paper & Ink surface
    return (
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background: `linear-gradient(155deg, ${theme.bgNavy} 0%, ${theme.bgDeep} 100%)`,
          overflow: 'hidden',
        }}
      >
        {/* Subtle editorial halftone dot grid */}
        <div
          style={{
            position: 'absolute',
            inset: 0,
            opacity: Math.max(0.18, textureOp * 0.55),
            backgroundImage: `radial-gradient(${withAlpha(theme.text, 0.22)} 1.25px, transparent 1.25px)`,
            backgroundSize: '28px 28px',
          }}
        />

        {/* Editorial warm accent wash */}
        {clampedGlow > 0.01 && (
          <div
            style={{
              position: 'absolute',
              inset: -40,
              background: `radial-gradient(ellipse 70% 52% at ${glowX + driftX}% ${glowY + driftY}%, ${withAlpha(theme.gold, clampedGlow * 0.42)} 0%, ${withAlpha(theme.goldBright, clampedGlow * 0.16)} 44%, transparent 76%)`,
            }}
          />
        )}

        {/* Archival paper grain SVG overlay */}
        {textureOp > 0.02 && (
          <svg
            viewBox="0 0 1920 1080"
            style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', opacity: textureOp * 0.18, pointerEvents: 'none' }}
          >
            <filter id="ccPaperNoise">
              <feTurbulence type="fractalNoise" baseFrequency="0.72" numOctaves="3" stitchTiles="stitch" />
              <feColorMatrix type="saturate" values="0" />
            </filter>
            <rect width="1920" height="1080" filter="url(#ccPaperNoise)" />
          </svg>
        )}

        {/* Crisp editorial ink border hairlines */}
        <svg
          viewBox="0 0 1920 1080"
          style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', opacity: 0.22, pointerEvents: 'none' }}
        >
          <line x1="56" y1="30" x2="1864" y2="30" stroke={theme.text} strokeWidth="1.5" />
          <line x1="56" y1="1050" x2="1864" y2="1050" stroke={theme.text} strokeWidth="1.5" />
          <rect x="56" y="30" width="90" height="5" fill={theme.gold} />
        </svg>

        {showRibbon && (
          <svg
            viewBox="0 0 1920 1080"
            style={{
              position: 'absolute',
              inset: 0,
              width: '100%',
              height: '100%',
              opacity: 0.2,
              filter: 'blur(42px)',
            }}
          >
            <path
              d={`M -120 ${740 + Math.sin(frame / 18) * 26} C 420 ${860 + Math.cos(frame / 22) * 35}, 1100 ${460 + Math.sin(frame / 16) * 30}, 2060 ${410 + Math.cos(frame / 20) * 24}`}
              fill="none"
              stroke={theme.gold}
              strokeWidth="66"
              strokeLinecap="round"
            />
          </svg>
        )}
      </div>
    );
  }

  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        background: `linear-gradient(155deg, ${theme.bgNavy} 0%, ${theme.bgNavy} 48%, ${theme.bgDeep} 100%)`,
        overflow: 'hidden',
      }}
    >
      {/* Subtle diagonal architectural accent hairlines echoing Tevis's title card */}
      <svg
        viewBox="0 0 1920 1080"
        style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', opacity: 0.16 }}
      >
        <line x1="-100" y1="860" x2="760" y2="-60" stroke={theme.gold} strokeWidth={Math.max(1, theme.borderWeight * 0.75)} />
        <line x1="-40" y1="920" x2="820" y2="0" stroke={theme.goldMuted} strokeWidth="1" />
        <line x1="1220" y1="1140" x2="2040" y2="260" stroke={theme.gold} strokeWidth={Math.max(1, theme.borderWeight * 0.75)} />
        <line x1="1280" y1="1180" x2="2100" y2="300" stroke={theme.goldMuted} strokeWidth="1" />
      </svg>

      {/* Primary accent bottom radial glow */}
      {clampedGlow > 0.005 && (
        <div
          style={{
            position: 'absolute',
            inset: -60,
            background: `radial-gradient(ellipse 76% 54% at ${glowX + driftX}% ${glowY + driftY}%, ${withAlpha(theme.gold, clampedGlow)} 0%, ${withAlpha(theme.goldMuted, clampedGlow * 0.38)} 42%, ${withAlpha(theme.bgNavy, 0)} 76%)`,
          }}
        />
      )}

      {/* Top-left depth lift */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background: `radial-gradient(ellipse 52% 42% at 18% 12%, ${withAlpha(theme.goldBright, 0.09)} 0%, ${withAlpha(theme.bgNavy, 0)} 72%)`,
        }}
      />

      {/* Optional subtle grain/halftone texture on dark glass */}
      {textureOp > 0.02 && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            opacity: textureOp * 0.22,
            backgroundImage: `radial-gradient(${withAlpha(theme.text, 0.28)} 1px, transparent 1px)`,
            backgroundSize: '26px 26px',
          }}
        />
      )}

      {showRibbon && (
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
            stroke={theme.gold}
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
            'radial-gradient(ellipse 95% 95% at 50% 50%, rgba(0,0,0,0) 54%, rgba(2,4,18,0.58) 100%)',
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
}> = ({ label, icon = 'doc', delaySec = 0, accentColor, style }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const theme = useMotionTheme();
  const effAccent = accentColor || theme.gold;
  const p = theme.spring({
    frame: frame - Math.round(delaySec * fps),
    fps,
    config: { damping: 16, stiffness: 180, mass: 0.8 },
  });

  const iconStrokeMain = theme.isPaper ? theme.text : '#ffffff';
  const iconStrokeAccent = theme.isPaper ? effAccent : theme.goldBright;

  return (
    <div
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 12,
        padding: '10px 26px 10px 12px',
        borderRadius: theme.isPaper ? 10 : 999,
        background: theme.pillBg,
        border: `${Math.max(1.4, theme.borderWeight * 0.9)}px solid ${effAccent}`,
        boxShadow: theme.isPaper
          ? `3px 3px 0 ${withAlpha(theme.text, 0.16)}`
          : `0 0 26px ${withAlpha(effAccent, 0.32)}, 0 10px 28px rgba(0, 0, 0, 0.68), inset 0 1px 0 rgba(255,255,255,0.22)`,
        color: theme.pillText,
        fontFamily: theme.fontSans,
        fontSize: 26,
        fontWeight: 700,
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
          borderRadius: theme.isPaper ? 7 : 999,
          border: `1.6px solid ${effAccent}`,
          background: withAlpha(effAccent, theme.isPaper ? 0.14 : 0.16),
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          flexShrink: 0,
        }}
      >
        {icon === 'check' ? (
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none">
            <path d="M5 12.5L9.5 17L19 7.5" stroke={iconStrokeAccent} strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        ) : icon === 'clock' ? (
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none">
            <circle cx="12" cy="12" r="8" stroke={iconStrokeMain} strokeWidth="2" />
            <path d="M12 8V12L14.8 13.8" stroke={iconStrokeAccent} strokeWidth="2" strokeLinecap="round" />
          </svg>
        ) : icon === 'alert' ? (
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none">
            <path d="M12 8V13M12 16.5V17" stroke={theme.bearish} strokeWidth="2.8" strokeLinecap="round" />
          </svg>
        ) : (
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none">
            <path d="M7 3.5H14.5L18.5 7.5V20.5H7V3.5Z" stroke={iconStrokeMain} strokeWidth="1.9" strokeLinejoin="round" />
            <path d="M10 11.5H15.5M10 15.5H14" stroke={iconStrokeAccent} strokeWidth="1.8" strokeLinecap="round" />
          </svg>
        )}
      </div>
      <span>{label}</span>
    </div>
  );
};
