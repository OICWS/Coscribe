import { useLayoutEffect, useState, type RefObject } from "react";
import type { SlidePart } from "../../lib/slideEditing";
import type { Box } from "../../lib/slideSource";
import { textNode } from "./sectionDom";

export interface TextFrame {
  box: Box;
  neighbours: Box[];
  typing: boolean;
}

/** Only the vertical span comes from the live lines. The full column stays
 * selectable, and drag, save and comment anchors keep the authored box. */
export function useTextFrame(
  nodes: RefObject<(HTMLElement | null)[]>,
  at: number | null,
  host: RefObject<HTMLDivElement | null>,
  zoom: number,
  typing: boolean,
  redraw: number,
  parts: SlidePart[],
  drag: Box | undefined,
): TextFrame | null {
  const [frame, setFrame] = useState<TextFrame | null>(null);
  useLayoutEffect(() => {
    const canvas = host.current;
    const node = at === null ? null : nodes.current[at];
    const text = textNode(node);
    if (!canvas || !node || !text) return;
    const measure = () => {
      const origin = canvas.getBoundingClientRect();
      const column = node.getBoundingClientRect();
      const lines = text.getBoundingClientRect();
      const neighbours: Box[] = [];
      if (!drag) {
        for (const other of nodes.current) {
          if (!other || other === node || !other.classList.contains("box")) continue;
          const r = textNode(other)?.getBoundingClientRect();
          if (r) neighbours.push([r.left - origin.left, r.top - origin.top, r.width, r.height]);
        }
      }
      setFrame({
        box: [(column.left - origin.left) / zoom, (lines.top - origin.top) / zoom, column.width / zoom, lines.height / zoom],
        neighbours,
        typing,
      });
    };
    measure();
    if (drag) return;
    const observer = new ResizeObserver(measure);
    observer.observe(text);
    return () => observer.disconnect();
  }, [nodes, at, host, zoom, typing, redraw, parts, drag]);
  return at === null ? null : frame;
}

/** The scrolled viewport relative to the slide, clear of both toolbar rows. */
export function visibleSlide(stage: HTMLElement, slide: HTMLElement): Box {
  const origin = slide.getBoundingClientRect();
  const viewport = stage.getBoundingClientRect();
  const left = Math.max(0, viewport.left - origin.left);
  const top = viewport.top + Number(stage.dataset.toolbarRoom) - origin.top;
  const right = Math.min(origin.width, viewport.left + stage.clientWidth - origin.left);
  const end = Math.min(origin.height, viewport.top + stage.clientHeight - origin.top);
  return [left, top, right - left, end - top];
}

/** Spread the 20 px corner targets apart on tiny objects. The floating bar
 * clears the same extra space without changing the saved box. */
export function cornerSpread(span: number) {
  return Math.max(0, (20 - span) / 2);
}

/** The saved hit area of SVG text includes extra height around the glyphs.
 * Keep the next click clear without enlarging the visible selection. */
export function textBarBox(target: Box, lines: Box | undefined, noWrap: boolean): Box {
  if (!lines || !noWrap) return lines ?? target;
  const [x, y, w, h] = lines;
  const top = Math.min(y, target[1]);
  return [x, top, w, Math.max(y + h, target[1] + target[3]) - top];
}

/** Coordinates relative to the slide, in screen pixels. */
export function textBarPosition(
  selection: Box, neighbours: Box[], visible: Box, width: number, height: number, locked?: boolean,
) {
  const [x, y, w, h] = selection;
  const [left, top, vw, vh] = visible;
  const gap = 11;
  const start = Math.max(left + 4, Math.min(x + (w - width) / 2, left + vw - width - 4));
  const upper = y - gap - height;
  const lower = y + h + gap;
  const overlap = (ty: number) => neighbours.reduce((area, [nx, ny, nw, nh]) => {
    const dx = Math.min(start + width, nx + nw) - Math.max(start, nx);
    const dy = Math.min(ty + height, ny + nh) - Math.max(ty, ny);
    return area + Math.max(0, dx) * Math.max(0, dy);
  }, 0);
  // Keep the top-of-page convention unless it would cover another line.
  // In that case the stage margin above the page can also hold the bar.
  const aboveFits = upper >= Math.max(0, top) || (upper >= top && overlap(lower) > 0);
  const belowFits = lower + height <= top + vh;
  const above = locked ?? (aboveFits && belowFits ? overlap(upper) <= overlap(lower)
    : aboveFits || (!belowFits && upper - top > top + vh - lower - height));
  return { left: start, top: above ? upper : lower, above };
}
