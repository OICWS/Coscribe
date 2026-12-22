import { copy } from "./copy";
import { forwardRef, useEffect, useRef, type ReactNode } from "react";
import { fitZoom, slideCanvas, type SlideDeck, type SlideInfo } from "../../lib/slides";
import { SlideThumb, type SlidesView } from "./SlideStrip";

/** Room the floating toolbar takes above the slide, and the margin around it. */
const TOOLBAR_ROOM = 76;
const MARGIN = 32;
const CANVAS_GAP = 24;

export type SlideEditorKind = "source" | "native" | "viewer";

export function stageLayout(deck: SlideDeck | null, view: SlidesView, stage: { width: number; height: number }, size?: string) {
  const editor: SlideEditorKind = deck?.native ? "native" : deck?.readOnly || deck?.changed ? "viewer" : "source";
  // Both tool groups need their own row in a narrow dock. Reserve the same
  // area for fitting and scrolling so neither toolbar covers the slide.
  const secondRow = view === "slide" && editor !== "viewer" && stage.width < 440;
  const toolbarRoom = TOOLBAR_ROOM + (secondRow ? 52 : 0);
  const columns = stage.width < 560 ? 2 : 3;
  const width = stage.width - 2 * MARGIN;
  const fit = view === "slide"
    ? fitZoom(width, stage.height - toolbarRoom - MARGIN, size)
    : fitZoom((width - (columns - 1) * CANVAS_GAP) / columns, Infinity, size);
  return { editor, secondRow, toolbarRoom, fit };
}

function scaledSize(slide: SlideInfo, zoom: number) {
  const { width, height } = slideCanvas(slide.pageSize);
  return { width: width * zoom, height: height * zoom };
}

/** The grey area the slide sits on: one slide fitted, or every slide in Canvas view. The
 * toolbar and the mini bar float over it and stay put while it scrolls. */
export const SlideStage = forwardRef<
  HTMLDivElement,
  {
    view: SlidesView;
    slides: SlideInfo[];
    current: number;
    toolbarRoom: number;
    zoom: number;
    srcOf: (index: number) => string;
    onSelect: (index: number) => void;
    onOpen: (index: number) => void;
    /** Ctrl and the wheel: a step in or out. */
    onWheelZoom: (direction: 1 | -1) => void;
    /** Drawn over the slide in Slide view, not clipped by it: the comments. */
    overlay?: ReactNode;
    children: ReactNode;
  }
>(function SlideStage({ view, slides, current, toolbarRoom, zoom, srcOf, onSelect, onOpen, onWheelZoom, overlay, children }, ref) {
  const slide = slides[current];
  const padding = `${toolbarRoom}px ${MARGIN}px ${MARGIN}px`;
  const scroller = useRef<HTMLDivElement>(null);
  const zoomBy = useRef(onWheelZoom);
  zoomBy.current = onWheelZoom;
  // A listener of its own: React's wheel handlers are passive, and the page must not zoom too.
  useEffect(() => {
    const node = scroller.current;
    if (!node) return;
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey || e.deltaY === 0) return;
      e.preventDefault();
      zoomBy.current(e.deltaY < 0 ? 1 : -1);
    };
    node.addEventListener("wheel", onWheel, { passive: false });
    return () => node.removeEventListener("wheel", onWheel);
  }, []);
  return (
    <div ref={ref} className="relative min-h-0 flex-1 bg-[var(--stage-bg)]">
      {/* Both scrollbars are always there, so one appearing for an element that reaches past the slide
          does not shrink the stage and move the slide; unused, a track draws nothing. */}
      <div ref={scroller} data-slide-stage data-toolbar-room={toolbarRoom} className="slide-stage absolute inset-0 overflow-scroll">
        {view === "slide" ? (
          <div className="flex min-h-full min-w-full" style={{ padding }}>
            {slide && (
              <div data-slide className="relative m-auto shrink-0" style={scaledSize(slide, zoom)}>
                <div
                  className="h-full w-full overflow-hidden shadow-[0_2px_14px_rgba(0,0,0,0.12)]"
                  style={{ background: slide.background ?? "#ffffff" }}
                >
                  <SlideThumb src={srcOf(current)} />
                </div>
                {overlay}
              </div>
            )}
          </div>
        ) : (
          <CanvasGrid slides={slides} current={current} zoom={zoom} padding={padding} srcOf={srcOf} onSelect={onSelect} onOpen={onOpen} />
        )}
      </div>
      {children}
    </div>
  );
});

/** Every slide at once; a click picks one, a double-click opens it in Slide view. */
function CanvasGrid({
  slides,
  current,
  zoom,
  padding,
  srcOf,
  onSelect,
  onOpen,
}: {
  slides: SlideInfo[];
  current: number;
  zoom: number;
  padding: string;
  srcOf: (index: number) => string;
  onSelect: (index: number) => void;
  onOpen: (index: number) => void;
}) {
  return (
    <div className="flex flex-wrap content-start" style={{ padding, gap: CANVAS_GAP }}>
      {slides.map((s, i) => (
        <button
          key={s.name}
          type="button"
          aria-label={copy("slideNumber", { number: i + 1 })}
          aria-current={i === current}
          className="text-left"
          onClick={() => onSelect(i)}
          onDoubleClick={() => onOpen(i)}
        >
          <span className={`block pb-1 text-sm ${i === current ? "text-[var(--accent)]" : "text-[var(--muted)]"}`}>{i + 1}</span>
          <span
            className={`block overflow-hidden rounded-md border-2 bg-white shadow-sm ${i === current ? "border-[var(--accent)]" : "border-transparent"}`}
            style={scaledSize(s, zoom)}
          >
            <SlideThumb src={srcOf(i)} />
          </span>
        </button>
      ))}
    </div>
  );
}
