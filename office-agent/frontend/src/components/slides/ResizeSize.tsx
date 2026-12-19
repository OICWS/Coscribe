import { useLayoutEffect, useRef, useState } from "react";
import type { Box } from "../../lib/slideSource";
import { visibleSlide } from "./useTextFrame";

/** The badge follows the box in screen pixels but reports the dimensions
 * written to the section. Prefer the edge away from the moving corner. */
export function ResizeSize({ box, zoom, fromTop }: { box: Box; zoom: number; fromTop: boolean }) {
  const ref = useRef<HTMLSpanElement>(null);
  const [bounds, setBounds] = useState<Box | null>(null);
  useLayoutEffect(() => {
    const stage = ref.current?.closest<HTMLElement>("[data-slide-stage]");
    const slide = ref.current?.closest<HTMLElement>("[data-slide]");
    if (!stage || !slide) return;
    const update = () => setBounds(visibleSlide(stage, slide));
    update();
    const observer = new ResizeObserver(update);
    observer.observe(stage);
    observer.observe(slide);
    stage.addEventListener("scroll", update);
    return () => {
      observer.disconnect();
      stage.removeEventListener("scroll", update);
    };
  }, []);
  const [x, y, w, h] = box;
  const [left, top, width, height] = bounds ?? [0, 0, 0, 0];
  const above = y * zoom - 36, below = (y + h) * zoom + 12;
  const fitsBelow = below + 24 <= top + height;
  const desired = (fromTop && fitsBelow) || above < top ? below : above;
  return (
    <span ref={ref} data-resize-size aria-hidden
      className="pointer-events-none absolute z-20 flex h-6 w-28 -translate-x-1/2 items-center justify-center rounded-lg bg-[var(--fg)] text-xs font-medium tabular-nums text-[var(--bg)] shadow-sm"
      style={{
        left: Math.max(left + 56, Math.min((x + w / 2) * zoom, left + width - 56)),
        top: Math.max(top, Math.min(desired, top + height - 24)),
      }}>
      {Math.round(w)} × {Math.round(h)} px
    </span>
  );
}
