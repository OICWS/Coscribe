import { copy } from "./copy";
import { useEffect, useRef, useState } from "react";
import { useDockPanel } from "../dock";
import { designFileUrl } from "../../lib/artifacts";
import type { CanvasBoard } from "../../lib/designCanvas";
import { ChevronRightIcon, PlayIcon } from "../icons";
import type { Scheme } from "./useCanvasLook";
import type { PlayMode } from "./useBoardPlay";

/** Above a board: Play, which asks where (on the canvas or filling the panel), or Edit while the
 * board is played on the canvas. */
export function BoardPlayButton({ live, onPlay, onEdit }: { live: boolean; onPlay: (mode: PlayMode) => void; onEdit: () => void }) {
  const [open, setOpen] = useState(false);
  // Quiet until hovered: the board's own content is what the canvas is for.
  const pill = "flex h-[18px] items-center gap-1 rounded-full px-1.5 text-[11px] leading-none";
  if (live) {
    return (
      <button type="button" className={`${pill} bg-[var(--accent)] font-medium text-white hover:opacity-90`} onPointerDown={(e) => e.stopPropagation()} onClick={onEdit}>
        {copy("edit")}
      </button>
    );
  }
  return (
    <div className="relative" onPointerDown={(e) => e.stopPropagation()}>
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        className={`${pill} text-[var(--muted)] hover:bg-[var(--panel-bg)] hover:text-[var(--text)] aria-expanded:bg-[var(--panel-bg)] aria-expanded:text-[var(--text)]`}
        onClick={() => setOpen((o) => !o)}
      >
        <PlayIcon className="h-2.5 w-2.5" />
        {copy("play")}
      </button>
      {open && (
        <div role="menu" className="absolute right-0 top-full z-20 mt-1 w-36 rounded-lg border border-[var(--border)] bg-[var(--panel-bg)] p-1 normal-case shadow-[var(--shadow)]">
          {(
            [
              ["canvas", copy("playOnCanvas")],
              ["full", copy("playFullScreen")],
            ] as const
          ).map(([mode, label]) => (
            <button
              key={mode}
              type="button"
              role="menuitem"
              className="block w-full rounded-md px-2 py-1 text-left text-[12px] hover:bg-[var(--card-bg)]"
              onClick={() => {
                setOpen(false);
                onPlay(mode);
              }}
            >
              {label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** Left, right, Page Up and Page Down step through the boards while one fills the panel. A key
 * pressed inside the board's own page stays with the page: its frame keeps the event. */
function useStepKeys(onStep: (delta: number) => void) {
  const { hidden } = useDockPanel();
  const step = useRef(onStep);
  useEffect(() => {
    step.current = onStep;
  });
  useEffect(() => {
    if (hidden) return;
    const down = (e: KeyboardEvent) => {
      if (e.defaultPrevented) return;
      if (e.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
      if (e.key === "ArrowRight" || e.key === "PageDown") step.current(1);
      else if (e.key === "ArrowLeft" || e.key === "PageUp") step.current(-1);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", down);
    return () => window.removeEventListener("keydown", down);
  }, [hidden]);
}

const STEP = "flex h-7 w-7 items-center justify-center rounded-md border border-[var(--border)] bg-[var(--panel-bg)] hover:bg-[var(--card-bg)] disabled:opacity-40 disabled:hover:bg-[var(--panel-bg)]";

/** One board filling the panel, fitted and centred at no more than its real size, with the boards
 * before and after it a step away; Edit or Escape goes back to the canvas. */
export function FullScreenPlayer({
  board,
  at,
  threadId,
  version,
  scheme,
  onStep,
  onClose,
}: {
  board: CanvasBoard;
  at: { index: number; count: number };
  threadId: string;
  version: string;
  scheme: Scheme;
  onStep: (delta: number) => void;
  onClose: () => void;
}) {
  const area = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(1);
  useStepKeys(onStep);
  useEffect(() => {
    const el = area.current;
    if (!el) return;
    const measure = () => setScale(Math.min(1, (el.clientWidth - 32) / board.width, (el.clientHeight - 32) / board.height));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [board.width, board.height]);
  return (
    <div className="absolute inset-0 z-30 flex flex-col bg-[var(--card-bg)]" data-testid="board-full-screen">
      <div className="flex h-11 shrink-0 items-center gap-2 px-3">
        <span className="min-w-0 flex-1 truncate text-sm text-[var(--muted)]">{board.title}</span>
        {at.count > 1 && (
          <>
            <button type="button" aria-label={copy("previousBoard")} title={copy("previousBoardLeft")} className={STEP} disabled={at.index <= 0} onClick={() => onStep(-1)}>
              <ChevronRightIcon className="h-4 w-4 rotate-180" />
            </button>
            <span className="min-w-10 text-center text-xs tabular-nums text-[var(--muted)]" data-testid="board-position">
              {at.index + 1} / {at.count}
            </span>
            <button type="button" aria-label={copy("nextBoard")} title={copy("nextBoardRight")} className={STEP} disabled={at.index >= at.count - 1} onClick={() => onStep(1)}>
              <ChevronRightIcon className="h-4 w-4" />
            </button>
          </>
        )}
        <button type="button" className="h-7 rounded-md border border-[var(--border)] bg-[var(--panel-bg)] px-2.5 text-xs font-medium hover:bg-[var(--card-bg)]" onClick={onClose}>
          {copy("edit")}
        </button>
      </div>
      <div ref={area} className="relative min-h-0 flex-1 overflow-hidden">
        <iframe
          key={`${board.path}.${version}.${scheme}`}
          title={board.title}
          data-board={board.id}
          src={designFileUrl(threadId, board.path, version, scheme)}
          sandbox="allow-scripts"
          className="absolute left-1/2 top-1/2 border-0 bg-white shadow-sm"
          style={{ width: board.width, height: board.height, transform: `translate(-50%, -50%) scale(${scale})` }}
        />
      </div>
    </div>
  );
}
