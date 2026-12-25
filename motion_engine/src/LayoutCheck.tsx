import React from 'react';
import { continueRender, delayRender, useCurrentFrame, useVideoConfig } from 'remotion';

/** Reported through the browser's console, so the picture itself never changes. Read in batch_render.mjs. */
export const LAYOUT_PREFIX = '__CC_LAYOUT__:';

type Box = { l: number; t: number; r: number; b: number };
/** How solid a color is, 0 to 1. Computed colors read rgb(1, 2, 3), rgba(1, 2, 3, 0.5) or color(srgb 1 1 1 / 0.5). */
const solid = (color: string) => {
  if (color === 'transparent' || color === 'none') return 0;
  const m = color.match(/^rgba\([^,]+,[^,]+,[^,]+,\s*([\d.]+)\)$/) || color.match(/\/\s*([\d.]+)\s*\)$/);
  return m ? parseFloat(m[1]) : 1;
};
/** A watermark is mostly see-through by its color, not by its opacity. Letters filled with a gradient have no color of their own. */
const ink = (s: CSSStyleDeclaration, svg: boolean) =>
  svg ? solid(s.fill) * (parseFloat(s.fillOpacity) || 0) : s.webkitBackgroundClip === 'text' || s.backgroundClip === 'text' ? 1 : solid(s.webkitTextFillColor || s.color);

/** Where every readable piece of text is: [words, left, top, right, bottom, how visible, letter size, cut off]. */
function measure(root: HTMLElement): any[] {
  const frame = root.getBoundingClientRect(), k = 1920 / frame.width, seen = new Map<Element, number>(), out: any[] = [];
  const visible = (el: Element | null): number => {
    if (!el || el === root.parentElement) return 1;
    let v = seen.get(el);
    if (v === undefined) {
      const s = getComputedStyle(el);
      v = s.visibility === 'hidden' || s.display === 'none' ? 0 : (parseFloat(s.opacity) || 0) * visible(el.parentElement);
      seen.set(el, v);
    }
    return v;
  };
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walk.nextNode(); node; node = walk.nextNode()) {
    const words = (node.textContent || '').replace(/\s+/g, ' ').trim(), el = node.parentElement;
    if (!words || !el || el.closest('style,script,defs')) continue;
    const style = getComputedStyle(el), svg = el instanceof SVGElement, shown = visible(el) * ink(style, svg);
    if (shown < 0.3) continue;
    const range = document.createRange(), lines: Box[] = [];
    range.selectNodeContents(node);
    for (const q of Array.from(range.getClientRects())) {
      const last = lines[lines.length - 1];
      if (last && Math.abs(last.t - q.top) < q.height * 0.4) { last.l = Math.min(last.l, q.left); last.r = Math.max(last.r, q.right); } else if (q.width > 0.5) lines.push({ l: q.left, t: q.top, r: q.right, b: q.bottom });
    }
    const m = svg ? (el as unknown as SVGGraphicsElement).getScreenCTM?.() : null, wide = svg ? 0 : el.offsetWidth;
    const scale = m ? Math.hypot(m.a, m.b) : wide ? el.getBoundingClientRect().width / wide : 1;
    const size = parseFloat(style.fontSize) * scale;
    // The box around a line has air above and below the letters.
    const boxes = lines.map((q) => { const mid = (q.t + q.b) / 2, tilted = q.b - q.t > size * 2.4; return tilted ? { ...q } : { ...q, t: mid - size * 0.38, b: mid + size * 0.36 }; });
    let cut = false;
    let left = boxes;
    for (let up: Element | null = el; up && up !== root; up = up.parentElement) {
      const s = getComputedStyle(up);
      if (s.overflowX === 'visible' && s.overflowY === 'visible') continue;
      const e = up as HTMLElement, w = up.getBoundingClientRect();
      if (up instanceof HTMLElement && ((s.textOverflow === 'ellipsis' && e.scrollWidth > e.clientWidth + 1) || (s.webkitLineClamp !== 'none' && e.scrollHeight > e.clientHeight + parseFloat(s.fontSize) * 0.5))) cut = true;
      // A line that is wholly outside isn't there for a viewer. One that is partly outside is cut.
      left = left.filter((q) => {
        const inX = Math.min(q.r, w.right) - Math.max(q.l, w.left), inY = Math.min(q.b, w.bottom) - Math.max(q.t, w.top);
        if (inX <= 1 || inY <= (q.b - q.t) * 0.2) return false;
        if (inX < q.r - q.l - size * 0.25 || inY < (q.b - q.t) * 0.72) cut = true;
        q.l = Math.max(q.l, w.left); q.r = Math.min(q.r, w.right); q.t = Math.max(q.t, w.top); q.b = Math.min(q.b, w.bottom);
        return true;
      });
    }
    for (const q of left) {
      // Under something solid, such as the card in front of it: nobody sees it.
      const stack = document.elementsFromPoint((q.l + q.r) / 2, (q.t + q.b) / 2), at = stack.findIndex((e) => e === el || el.contains(e));
      if (at > 0 && stack.slice(0, at).some((e) => !e.contains(el) && visible(e) > 0.9 && (e.tagName === 'IMG' || e.tagName === 'VIDEO' || solid(getComputedStyle(e).backgroundColor) > 0.85))) continue;
      out.push([words.slice(0, 90), ...[q.l - frame.left, q.t - frame.top, q.r - frame.left, q.b - frame.top].map((v) => Math.round(v * k)), Math.round(shown * 100) / 100, Math.round(size * k), cut ? 1 : 0]);
    }
  }
  return out;
}

/** Twice a second, notes where the text is. Draws nothing. */
export const LayoutCheck: React.FC<{ root: React.RefObject<HTMLDivElement | null> }> = ({ root }) => {
  const frame = useCurrentFrame(), { fps } = useVideoConfig();
  React.useLayoutEffect(() => {
    if (frame % Math.round(fps / 2)) return;
    // A page that is still loading its picture is parked out of sight, so there is nothing to measure yet.
    const ready = () => { const b = root.current?.getBoundingClientRect(); return Boolean(b && b.width > 0 && Math.abs(b.top) < 2000 && document.fonts.status === 'loaded'); };
    const look = () => {
      try {
        if (root.current) console.log(LAYOUT_PREFIX + JSON.stringify({ s: frame / fps, t: measure(root.current) }));
      } catch {
        // A check must never stop a render.
      }
    };
    if (ready()) {
      look();
      return;
    }
    const hold = delayRender('Looking over the text');
    let tries = 0, timer = 0;
    const wait = () => {
      if (ready()) look();
      else if (++tries < 10) {
        timer = window.setTimeout(wait, 16);
        return;
      }
      continueRender(hold);
    };
    timer = window.setTimeout(wait, 0);
    return () => { window.clearTimeout(timer); continueRender(hold); };
  }, [frame, fps, root]);
  return null;
};
