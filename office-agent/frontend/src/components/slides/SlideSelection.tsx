import { copy } from "./copy";
import { useLayoutEffect, useRef, useState, type PointerEvent } from "react";
import { HANDLES, type Box } from "../../lib/slideSource";
import { lineEnds, type Point } from "../../lib/slideLine";
import { cornerSpread, visibleSlide } from "./useTextFrame";

export function Selection({
  box,
  zoom,
  handles,
  corners = false,
  line,
  onHandle,
  onEnd,
}: {
  box: Box;
  zoom: number;
  handles: boolean;
  corners?: boolean;
  /** A line is selected by its two ends, not by a frame with eight handles. */
  line: { rises: boolean } | null;
  onHandle?: (e: PointerEvent, handle: [number, number]) => void;
  onEnd?: (e: PointerEvent, fixed: Point) => void;
}) {
  const [x, y, w, h] = box.map((v) => v * zoom);
  const ends = line ? lineEnds(box, line.rises) : null;
  return (
    <div
      data-selection
      className={`pointer-events-none absolute ${line ? "" : "border-2 border-[var(--accent)]"}`}
      style={{ left: x - 1, top: y - 1, width: w + 2, height: h + 2 }}
    >
      {line &&
        handles &&
        ends?.map(([ex, ey], k) => (
          <span
            key={k}
            aria-hidden
            data-line-end={k}
            className="pointer-events-auto absolute h-3 w-3 -translate-x-1/2 -translate-y-1/2 cursor-move rounded-full border-2 border-[var(--accent)] bg-white"
            style={{ left: (ex - box[0]) * zoom + 1, top: (ey - box[1]) * zoom + 1 }}
            onPointerDown={(e) => {
              e.stopPropagation();
              onEnd?.(e, ends[1 - k]);
            }}
          />
        ))}
      {(handles && !line ? HANDLES : []).map(([hx, hy]) => (
        <span
          key={`${hx}${hy}`}
          aria-hidden
          data-corner={corners && hx && hy ? "" : undefined}
          className={`pointer-events-auto absolute -translate-x-1/2 -translate-y-1/2 ${corners
            ? hx && hy ? "z-10 grid size-5 place-items-center" : hx ? "z-20 w-2" : "z-20 h-2"
            : "size-2.5 border-2 border-[var(--accent)] bg-white"}`}
          style={{
            left: `${(hx + 1) * 50}%`,
            top: `${(hy + 1) * 50}%`,
            // Keep a reachable strip at each edge even on a small icon at low zoom.
            marginLeft: corners ? hx * (hy ? 2 + cornerSpread(w) : 4) : 0,
            marginTop: corners ? hy * (hx ? 2 + cornerSpread(h) : 4) : 0,
            width: corners && !hx ? Math.max(6, w - 18) : undefined,
            height: corners && !hy ? Math.max(6, h - 18) : undefined,
            cursor: hx === 0 ? "ns-resize" : hy === 0 ? "ew-resize" : hx === hy ? "nwse-resize" : "nesw-resize",
          }}
          onPointerDown={(e) => {
            e.stopPropagation();
            onHandle?.(e, [hx, hy]);
          }}
        >
          {corners && hx !== 0 && hy !== 0 && <span className="pointer-events-none size-3 rounded-[3px] border-2 border-[var(--accent)] bg-white" />}
        </span>
      ))}
    </div>
  );
}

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
      {copy("dimensions", { width: Math.round(w), height: Math.round(h) })}
    </span>
  );
}
