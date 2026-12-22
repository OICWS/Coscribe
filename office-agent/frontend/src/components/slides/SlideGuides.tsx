import { useEffect, useRef, useState } from "react";
import { elementIndexAt, inStack, elementsOf, type Box } from "../../lib/slideSource";
import type { Point } from "../../lib/slideLine";
import { slideCanvas, type SlideInfo } from "../../lib/slides";
import { dragGuides, type Guide } from "./dragGuides";

export interface Drag {
  marquee?: boolean;
  members?: number[];
  index: number;
  handle: [number, number];
  /** A line's end being dragged: the end that stays, and which way the line then runs. */
  fixed?: Point;
  rises?: boolean;
  start: Box;
  clientX: number;
  clientY: number;
  active: boolean;
  box: Box;
}

/** Preview hit areas come with the slide. A hover must not open the editor
 * or fetch the source, and preview indices never identify a saved object. */
export function PreviewHover({ slide, zoom }: { slide: SlideInfo; zoom: number }) {
  const { width, height } = slideCanvas(slide.pageSize);
  const boxes = slide.elements.map(({ box: [x, y, w, h] }): Box => [x * width, y * height, w * width, h * height]);
  return <SlideHover boxes={boxes} zoom={zoom} />;
}

/** Keep pointer tracking local to the outline. The host still owns clicks,
 * pointer capture and keyboard focus. */
export function SlideHover({ boxes, zoom, selected }: { boxes: (Box | null)[]; zoom: number; selected?: number | null }) {
  const overlay = useRef<HTMLDivElement>(null);
  const [at, setAt] = useState<number | null>(null);
  useEffect(() => {
    const layer = overlay.current?.parentElement;
    if (!layer) return;
    const clear = () => setAt(null);
    const move = (event: PointerEvent) => {
      if (event.buttons || event.pointerType === "touch" || event.target !== layer) return clear();
      const rect = layer.getBoundingClientRect();
      setAt(elementIndexAt(boxes, (event.clientX - rect.left) / zoom, (event.clientY - rect.top) / zoom));
    };
    layer.addEventListener("pointermove", move);
    layer.addEventListener("pointerleave", clear);
    layer.addEventListener("pointerdown", clear);
    return () => {
      layer.removeEventListener("pointermove", move);
      layer.removeEventListener("pointerleave", clear);
      layer.removeEventListener("pointerdown", clear);
    };
  }, [boxes, zoom]);
  const box = at === null || selected === at ? null : boxes[at];
  return (
    <div ref={overlay} aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden">
      {box && <div data-slide-hover className="absolute rounded-[2px] outline outline-1 outline-[var(--accent)]"
        style={{ left: box[0] * zoom, top: box[1] * zoom, width: box[2] * zoom, height: box[3] * zoom }} />}
    </div>
  );
}

/** Draw in screen pixels so the hairline and the end ticks stay legible
 * at any zoom. Gap markers sit over the longer alignment lines. */
function mark({ axis, at, from, to, kind }: Guide, zoom: number) {
  const x = Math.round(at * zoom) + 0.5;
  const start = Math.round(from * zoom) + 0.5;
  const end = Math.round(to * zoom) + 0.5;
  const ticks = kind === "gap" ? `M${x - 4} ${start}h8M${x - 4} ${end}h8` : "";
  return <path key={`${axis}-${kind}-${from}`} data-guide={kind}
    transform={axis === "y" ? "matrix(0 1 1 0 0 0)" : undefined}
    strokeDasharray={kind === "gap" ? undefined : "5 3"} d={`M${x} ${start}V${end}${ticks}`} />;
}

export function MoveGuides({ doc, boxes, moving, zoom }: {
  doc: Document; boxes: (Box | null)[]; moving: Drag; zoom: number;
}) {
  const elements = elementsOf(doc);
  const target = elements[moving.index];
  if (!target || inStack(target)) return null;
  const peers = boxes.filter((box, i): box is Box => !!box && i !== moving.index && !moving.members?.includes(i) && !inStack(elements[i]));
  const canvas = slideCanvas(doc.documentElement.getAttribute("data-page-size"));
  const guides = dragGuides(moving.box, peers, canvas, zoom);
  if (!guides.length) return null;
  return (
    <svg data-slide-guides aria-hidden className="pointer-events-none absolute inset-0 size-full"
      fill="none" stroke="#e44792" strokeWidth="1">
      {guides.map(guide => mark(guide, zoom))}
    </svg>
  );
}
