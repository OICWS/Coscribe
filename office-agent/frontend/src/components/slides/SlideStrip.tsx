import { copy } from "./copy";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { slidePictureKey, type SlideInfo } from "../../lib/slides";
import { BookOpenIcon, ChevronDownIcon, ChevronRightIcon, PlusIcon } from "../icons";
import { CanvasViewIcon, ChevronLeftIcon, SlideViewIcon, ThumbnailsIcon } from "./slideIcons";

export type SlidesView = "slide" | "canvas";

const barButton =
  "flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[var(--fg)] hover:bg-[var(--card-bg)] disabled:opacity-40 disabled:hover:bg-transparent";
const barButtonOn =
  "flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[var(--accent-soft)] text-[var(--accent-ink)] ring-1 ring-[var(--accent)]";
const segment = (on: boolean) =>
  `flex h-7 w-8 items-center justify-center rounded-md ${on ? "bg-[var(--bg)] text-[var(--fg)] shadow-sm" : "text-[var(--muted)] hover:text-[var(--fg)]"}`;

/** A slide drawn small: its picture, or for an edited slide its background until the editor draws it. */
export function SlideThumb({ src }: { src: string }) {
  const [failed, setFailed] = useState<string | null>(null);
  const [loaded, setLoaded] = useState<string | null>(null);
  const picture = slidePictureKey(src);
  // Keep an already decoded picture only in this mounted thumbnail. Failed/in-flight
  // reads use the new attempt URL, and HTTP permission checks/no-store stay unchanged.
  const shown = picture && loaded && slidePictureKey(loaded) === picture ? loaded : src;
  // A slide the server cannot draw (a foreign deck's) would show the browser's broken-image mark.
  if (failed === shown) {
    return (
      <span className="flex h-full w-full items-center justify-center bg-[var(--card-bg)] px-2 text-center text-xs text-[var(--muted)]">
        {copy("thisSlideCantBeShownHere")}
      </span>
    );
  }
  return <img src={shown} alt="" draggable={false} className="block h-full w-full object-contain"
    onLoad={(event) => {
      const image = event.currentTarget;
      if (picture && image.complete && image.naturalWidth && image.currentSrc === image.src) setLoaded(shown);
    }}
    onError={() => { setFailed(shown); setLoaded(null); }} />;
}

/** Notes, the Slide and Canvas views, and hiding the strip, above the thumbnails (`children`). */
export function SlideFooter({
  view,
  notesShown,
  onView,
  onToggleNotes,
  onHideStrip,
  paused,
  onNewSlide,
  children,
}: {
  view: SlidesView;
  notesShown: boolean;
  onView: (view: SlidesView) => void;
  onToggleNotes: () => void;
  onHideStrip: () => void;
  /** null keeps the disabled slot for imports. Omit it for a plain viewer. */
  paused?: boolean;
  onNewSlide?: (() => void) | null;
  children: ReactNode;
}) {
  return (
    <div className="shrink-0 border-t border-[var(--border)] bg-[var(--bg)]">
      <div className="flex h-11 shrink-0 items-center gap-1 px-3">
        {onNewSlide !== undefined && (
          <button type="button" title={paused ? copy("aiWorking") : onNewSlide ? copy("newSlide") : copy("newSlideUnavailableForImportedSlides")}
            aria-label={copy("newSlide")} className={`${barButton} disabled:opacity-40`} disabled={!onNewSlide} onClick={onNewSlide ?? undefined}>
            <PlusIcon className="h-[18px] w-[18px]" />
          </button>
        )}
        <button
          type="button"
          title={notesShown ? copy("hideSpeakerNotes") : copy("speakerNotes")}
          aria-label={copy("speakerNotes")}
          aria-pressed={notesShown}
          className={notesShown ? barButtonOn : barButton}
          onClick={onToggleNotes}
        >
          <BookOpenIcon className="h-[17px] w-[17px]" />
        </button>
        <div className="flex-1" />
        <div role="radiogroup" aria-label={copy("view")} className="flex rounded-lg bg-[var(--card-bg)] p-0.5">
          <button
            type="button"
            role="radio"
            aria-checked={view === "slide"}
            title={copy("slide")}
            aria-label={copy("slide")}
            className={segment(view === "slide")}
            onClick={() => onView("slide")}
          >
            <SlideViewIcon className="h-4 w-4" />
          </button>
          <button
            type="button"
            role="radio"
            aria-checked={view === "canvas"}
            title={copy("canvas")}
            aria-label={copy("canvas")}
            className={segment(view === "canvas")}
            onClick={() => onView("canvas")}
          >
            <CanvasViewIcon className="h-4 w-4" />
          </button>
        </div>
        <button
          type="button"
          className={barButton}
          disabled={view === "canvas"}
          title={view === "canvas" ? copy("canvasViewIsShowingSoThereIs") : copy("hideSlideThumbnails")}
          aria-label={copy("hideSlideThumbnails")}
          onClick={onHideStrip}
        >
          <ChevronDownIcon className="h-4 w-4" />
        </button>
      </div>
      {children}
    </div>
  );
}

/** The slides in a row; the current one outlined, and kept in sight as it changes. */
export function SlideThumbnails({
  version,
  slides,
  current,
  srcOf,
  onSelect,
  onMenu,
  onMove,
}: {
  /** The deck the slides were read from: a thumbnail picked up in another one is not dropped here. */
  version: string | null;
  slides: SlideInfo[];
  current: number;
  srcOf: (index: number) => string;
  onSelect: (index: number) => void;
  /** Right-click on a thumbnail: its menu. Absent where slides cannot be changed. */
  onMenu?: (index: number, anchor: DOMRect) => void;
  /** A thumbnail dragged to another place in the row. Absent where slides cannot be changed. */
  onMove?: (index: number, to: number) => void;
}) {
  const rowRef = useRef<HTMLDivElement>(null);
  const [picked, setPicked] = useState<{ index: number; version: string | null } | null>(null);
  const dragged = picked?.version === version ? picked.index : null;
  useEffect(() => {
    rowRef.current?.children[current]?.scrollIntoView({
      block: "nearest",
      inline: "nearest",
    });
  }, [current]);
  return (
    <div ref={rowRef} className="flex shrink-0 gap-2.5 overflow-x-auto px-3 pb-3 pt-0.5">
      {slides.map((slide, i) => (
        <button
          // Its first edit turns 01.svg into 01.html; the thumbnail keeps its picture until the new one loads.
          key={slide.name.replace(/\.(svg|html)$/, "")}
          type="button"
          aria-label={copy("slideNumber", { number: i + 1 })}
          aria-current={i === current}
          className={`relative aspect-video w-[156px] shrink-0 overflow-hidden rounded-lg border-2 bg-white ${i === current ? "border-[var(--accent)]" : "border-transparent hover:border-[var(--border-hover)]"}`}
          onClick={() => onSelect(i)}
          onContextMenu={(e) => {
            if (!onMenu) return;
            e.preventDefault();
            onSelect(i);
            onMenu(i, new DOMRect(e.clientX, e.clientY, 0, 0));
          }}
          draggable={onMove !== undefined}
          onDragStart={(e) => {
            setPicked({ index: i, version });
            e.dataTransfer.effectAllowed = "move";
          }}
          onDragOver={(e) => dragged !== null && e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            if (dragged !== null) onMove?.(dragged, i);
            setPicked(null);
          }}
          onDragEnd={() => setPicked(null)}
        >
          <SlideThumb src={srcOf(i)} />
          <span className="absolute bottom-1.5 left-1.5 flex h-5 min-w-5 items-center justify-center rounded-md border border-[var(--border)] bg-[var(--bg)] px-1 text-[11px] text-[var(--fg)]">
            {i + 1}
          </span>
        </button>
      ))}
    </div>
  );
}

/** With the strip hidden: previous, the page, next, notes, and the strip back. */
export function SlideMiniBar({
  current,
  count,
  notesShown,
  onGo,
  onToggleNotes,
  onShowStrip,
}: {
  current: number;
  count: number;
  notesShown: boolean;
  onGo: (delta: number) => void;
  onToggleNotes: () => void;
  onShowStrip: () => void;
}) {
  const small =
    "flex h-7 w-7 items-center justify-center rounded-md hover:bg-[var(--card-bg)] disabled:opacity-40 disabled:hover:bg-transparent";
  return (
    <div className="absolute bottom-4 left-1/2 z-10 flex -translate-x-1/2 items-center gap-0.5 rounded-full border border-[var(--border)] bg-[var(--bg)] px-2 py-1 text-[var(--fg)] shadow-[var(--panel-shadow)]">
      <button
        type="button"
        className={small}
        title={copy("previousSlide")}
        aria-label={copy("previousSlide")}
        disabled={current === 0}
        onClick={() => onGo(-1)}
      >
        <ChevronLeftIcon className="h-4 w-4" />
      </button>
      <span className="px-1.5 text-sm tabular-nums">
        {current + 1} <span className="text-[var(--muted)]">/ {count}</span>
      </span>
      <button
        type="button"
        className={small}
        title={copy("nextSlide")}
        aria-label={copy("nextSlide")}
        disabled={current >= count - 1}
        onClick={() => onGo(1)}
      >
        <ChevronRightIcon className="h-4 w-4" />
      </button>
      <span className="mx-1 h-4 border-l border-[var(--border)]" />
      <button
        type="button"
        className={`${small} ${notesShown ? "bg-[var(--accent-soft)] text-[var(--accent-ink)]" : ""}`}
        title={copy("speakerNotes")}
        aria-label={copy("speakerNotes")}
        aria-pressed={notesShown}
        onClick={onToggleNotes}
      >
        <BookOpenIcon className="h-4 w-4" />
      </button>
      <button type="button" className={small} title={copy("showSlideThumbnails")} aria-label={copy("showSlideThumbnails")} onClick={onShowStrip}>
        <ThumbnailsIcon className="h-4 w-4" />
      </button>
    </div>
  );
}
