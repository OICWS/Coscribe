import { copy } from "./copy";
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type ReactNode, type RefObject } from "react";
import type { SlideInfo } from "../../lib/slides";
import { BookOpenIcon, ChevronRightIcon, CloseIcon, ExpandIcon, ShrinkIcon } from "../icons";
import { ChevronLeftIcon } from "./slideIcons";
import { SlideThumb } from "./SlideStrip";

const NEXT_KEYS = ["ArrowRight", "ArrowDown", "PageDown", " ", "Enter"];
/** The keys that press a focused button. */
const PRESS_KEYS = [" ", "Enter"];
const PREVIOUS_KEYS = ["ArrowLeft", "ArrowUp", "PageUp", "Backspace"];
/** In full screen the bar floats over the slide; the pointer this close to the bottom brings it up. */
const BAR_REVEAL_PX = 96;

/** CSS animations for PowerPoint's transitions; Magic move has no browser equivalent here, so it
 * fades like PowerPoint does where it finds nothing to move. */
const ENTRANCE: Record<string, string> = {
  fade: "slide-enter-fade",
  morph: "slide-enter-fade",
  push: "slide-enter-push",
};

/** Keeps the focus, and with it the keys, on the slides. Returns what a press of the mouse does. */
function useKeptFocus(rootRef: RefObject<HTMLDivElement | null>, fullScreen: boolean, index: number) {
  // The bar is drawn anew when full screen starts or ends, and its arrows switch off at either end
  // of the deck; the button that had the focus is gone then.
  useLayoutEffect(() => {
    const root = rootRef.current;
    const active = document.activeElement;
    if (!active || active === document.body || (root?.contains(active) && active.matches(":disabled"))) root?.focus();
  }, [rootRef, fullScreen, index]);
  // A button pressed with the mouse doesn't take the focus, so the next Space goes on to the next
  // slide instead of pressing that button again.
  return (e: MouseEvent<HTMLDivElement>) => {
    if (!(e.target as Element).closest("button")) return;
    e.preventDefault();
    rootRef.current?.focus();
  };
}

/** The deck played over the panel, black around the slide; full screen on F. Leaves on Escape
 * or the close button. */
export function SlidePresenter({
  slides,
  start,
  withNotes,
  srcOf,
  onExit,
}: {
  slides: SlideInfo[];
  start: number;
  withNotes: boolean;
  srcOf: (index: number) => string;
  onExit: (last: number) => void;
}) {
  const [index, setIndex] = useState(start);
  const [notesShown, setNotesShown] = useState(withNotes);
  const [fullScreen, setFullScreen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const slide = slides[index];

  useEffect(() => {
    rootRef.current?.focus();
    const onChange = () => setFullScreen(document.fullscreenElement === rootRef.current);
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  const keepFocus = useKeptFocus(rootRef, fullScreen, index);

  const go = (delta: number) => setIndex((i) => Math.max(0, Math.min(slides.length - 1, i + delta)));
  const toggleFullScreen = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void rootRef.current?.requestFullscreen();
  };
  const exit = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    onExit(index);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    // The panel behind has keys of its own; while presenting, only these count.
    e.stopPropagation();
    if (PRESS_KEYS.includes(e.key) && e.target instanceof HTMLButtonElement) return;
    if (NEXT_KEYS.includes(e.key)) go(1);
    else if (PREVIOUS_KEYS.includes(e.key)) go(-1);
    else if (e.key === "Home") setIndex(0);
    else if (e.key === "End") setIndex(slides.length - 1);
    else if (e.key === "f" || e.key === "F") toggleFullScreen();
    else if (e.key === "Escape" && !document.fullscreenElement) exit();
    else return;
    e.preventDefault();
  };

  const bar = (
    <PresenterBar
      index={index}
      count={slides.length}
      notesShown={notesShown}
      fullScreen={fullScreen}
      onGo={go}
      onToggleNotes={() => setNotesShown((shown) => !shown)}
      onToggleFullScreen={toggleFullScreen}
      onExit={exit}
    />
  );

  return (
    <div
      ref={rootRef}
      tabIndex={-1}
      role="dialog"
      aria-label={copy("presenting")}
      className="absolute inset-0 z-30 flex flex-col bg-black outline-none"
      onKeyDown={onKeyDown}
      onMouseDown={keepFocus}
    >
      <PresenterStage fullScreen={fullScreen} bar={bar} onNext={() => go(1)}>
        {slide && (
          <div key={index} className={`absolute inset-0 ${ENTRANCE[slide.transition ?? ""] ?? ""}`}>
            <SlideThumb src={srcOf(index)} />
          </div>
        )}
      </PresenterStage>
      {notesShown && slide && (
        <div
          aria-label={copy("speakerNotes")}
          className="max-h-[30%] min-h-[72px] shrink-0 overflow-auto whitespace-pre-wrap bg-[#1c1b1a] px-6 py-3 text-[15px] text-white/85"
        >
          {slide.notes || <span className="text-white/45">{copy("noSpeakerNotesOnThisSlide")}</span>}
        </div>
      )}
      {!fullScreen && bar}
    </div>
  );
}

/** The slide, a click on it the next one. In full screen the bar floats over its bottom edge,
 * hidden until the pointer comes near or a bar button has the keyboard focus, so it takes no room
 * from the slide. */
function PresenterStage({
  fullScreen,
  bar,
  onNext,
  children,
}: {
  fullScreen: boolean;
  bar: ReactNode;
  onNext: () => void;
  children: ReactNode;
}) {
  const [pointerNearBottom, setPointerNearBottom] = useState(false);
  const onMouseMove = (e: MouseEvent<HTMLDivElement>) => {
    const bottom = e.currentTarget.getBoundingClientRect().bottom;
    setPointerNearBottom(e.clientY >= bottom - BAR_REVEAL_PX);
  };
  return (
    <div
      className="relative min-h-0 flex-1"
      onMouseMove={fullScreen ? onMouseMove : undefined}
      onMouseLeave={() => setPointerNearBottom(false)}
    >
      <div className="absolute inset-0" onClick={onNext}>
        {children}
      </div>
      {fullScreen && (
        <div
          data-presenter-bar
          className={`absolute inset-x-0 bottom-0 transition-opacity duration-200 has-[:focus-visible]:pointer-events-auto has-[:focus-visible]:opacity-100 ${
            pointerNearBottom ? "opacity-100" : "pointer-events-none opacity-0"
          }`}
        >
          {bar}
        </div>
      )}
    </div>
  );
}

const barButton =
  "flex h-8 w-8 items-center justify-center rounded-lg text-white/85 hover:bg-white/10 hover:text-white disabled:opacity-35 disabled:hover:bg-transparent";

/** Previous, the page, next, notes, full screen and stop, under the slide (over it in full screen). */
function PresenterBar({
  index,
  count,
  notesShown,
  fullScreen,
  onGo,
  onToggleNotes,
  onToggleFullScreen,
  onExit,
}: {
  index: number;
  count: number;
  notesShown: boolean;
  fullScreen: boolean;
  onGo: (delta: number) => void;
  onToggleNotes: () => void;
  onToggleFullScreen: () => void;
  onExit: () => void;
}) {
  return (
    <div className="flex shrink-0 justify-center py-3">
      <div className="flex items-center gap-0.5 rounded-full bg-[#262524] px-2 py-1 text-white shadow-lg">
        <button
          type="button"
          className={barButton}
          title={copy("previousSlide")}
          aria-label={copy("previousSlide")}
          disabled={index === 0}
          onClick={() => onGo(-1)}
        >
          <ChevronLeftIcon className="h-4 w-4" />
        </button>
        <span className="px-2 text-sm tabular-nums">
          {index + 1} <span className="text-white/50">/ {count}</span>
        </span>
        <button
          type="button"
          className={barButton}
          title={copy("nextSlide")}
          aria-label={copy("nextSlide")}
          disabled={index >= count - 1}
          onClick={() => onGo(1)}
        >
          <ChevronRightIcon className="h-4 w-4" />
        </button>
        <span className="mx-1 h-4 border-l border-white/20" />
        <button
          type="button"
          className={`${barButton} ${notesShown ? "bg-white/15 text-white" : ""}`}
          title={notesShown ? copy("hideSpeakerNotes") : copy("showSpeakerNotes")}
          aria-label={copy("speakerNotes")}
          aria-pressed={notesShown}
          onClick={onToggleNotes}
        >
          <BookOpenIcon className="h-4 w-4" />
        </button>
        <button
          type="button"
          className={barButton}
          title={fullScreen ? copy("leaveFullScreenF") : copy("fullScreenF")}
          aria-label={fullScreen ? copy("leaveFullScreen") : copy("fullScreen")}
          onClick={onToggleFullScreen}
        >
          {fullScreen ? <ShrinkIcon className="h-4 w-4" /> : <ExpandIcon className="h-4 w-4" />}
        </button>
        <button type="button" className={barButton} title={copy("stopPresentingEsc")} aria-label={copy("stopPresenting")} onClick={onExit}>
          <CloseIcon className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
