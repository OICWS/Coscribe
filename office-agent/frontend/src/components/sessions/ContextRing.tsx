import { formatNumber } from "../../lib/i18n";
import { chat } from "../../lib/chatCopy";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ContextBreakdownPanel } from "./ContextBreakdownPanel";

interface ContextRingProps {
  threadId: string;
  onMemoryFile?: (file: string, revision?: string) => void;
  totalTokens: number;
  contextWindow: number;
  /** Only the live conversation marks the ring as busy; standalone rings stay current. */
  turnInFlight?: boolean;
  /** The total was worked out after a compaction, not reported by the provider. */
  estimated?: boolean;
  /** null when the provider hasn't reported prompt-cache stats yet this
   * session -- see reducer.ts's own comment on why that stays distinct
   * from "reported, zero tokens cached." */
  cacheStats: { cacheReadTokens: number; inputTokens: number; hitRate: number } | null;
}

const RADIUS = 9;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;
// Consecutive tool responses can report usage a few times in one glance.
const ACTIVE_SAMPLE_MS = 400;

type RingSample = { threadId: string; totalTokens: number; contextWindow: number; estimated: boolean };

function sameSample(a: RingSample, b: RingSample) {
  return a.threadId === b.threadId && a.totalTokens === b.totalTokens &&
    a.contextWindow === b.contextWindow && a.estimated === b.estimated;
}

/** Keep the ring legible during a burst without asking the server for any new samples.
 * The detail panel still receives the real props, not the ring's presentation sample. */
function useRingSample(
  threadId: string, totalTokens: number, contextWindow: number, estimated: boolean, turnInFlight: boolean, open: boolean,
) {
  const current = { threadId, totalTokens, contextWindow, estimated };
  const [shown, setShown] = useState(current);
  const last = useRef({ sample: current, at: -Infinity });
  const wasOpen = useRef(open);

  useLayoutEffect(() => {
    const next = { threadId, totalTokens, contextWindow, estimated };
    const previous = last.current.sample;
    const opening = open && !wasOpen.current;
    wasOpen.current = open;
    const publish = () => {
      if (sameSample(last.current.sample, next)) return;
      last.current = { sample: next, at: performance.now() };
      setShown(next);
    };

    if (!turnInFlight) {
      publish();
      // The first usage of the next turn should be visible immediately.
      last.current.at = -Infinity;
      return;
    }
    if (opening || estimated || estimated !== previous.estimated ||
        threadId !== previous.threadId || contextWindow !== previous.contextWindow) {
      publish();
      return;
    }
    if (sameSample(previous, next)) return;
    const delay = Math.max(0, ACTIVE_SAMPLE_MS - (performance.now() - last.current.at));
    if (!delay) {
      publish();
      return;
    }
    // Replace only the pending value, not its deadline. The cleanup also prevents a
    // queued sample from appearing after a turn ends, a conversation changes, or unmount.
    const timer = setTimeout(publish, delay);
    return () => clearTimeout(timer);
  }, [threadId, totalTokens, contextWindow, estimated, turnInFlight, open]);

  // Never show an old conversation, estimate or idle value, even before layout effects run.
  return !turnInFlight || estimated || estimated !== shown.estimated ||
    threadId !== shown.threadId || contextWindow !== shown.contextWindow ? current : shown;
}

function ringUsage(totalTokens: number, contextWindow: number) {
  const fraction = Math.min(1, totalTokens / contextWindow);
  return {
    used: formatNumber(fraction, { style: "percent" }),
    offset: CIRCUMFERENCE * (1 - fraction),
  };
}

function panelPosition(anchor: DOMRect, panel: DOMRect) {
  return {
    left: Math.max(8, Math.min(anchor.right - panel.width, window.innerWidth - panel.width - 8)),
    top: Math.max(8, Math.min(anchor.top - panel.height - 6, window.innerHeight - panel.height - 8)),
  };
}

/** Viewport-bound usage details, independent of the conversation panel's clipping. */
export function ContextRing({ threadId, totalTokens, contextWindow, turnInFlight = false, cacheStats, estimated = false, onMemoryFile }: ContextRingProps) {
  const [open, setOpen] = useState(false);
  const sample = useRingSample(threadId, totalTokens, contextWindow, estimated, turnInFlight, open);
  const button = useRef<HTMLButtonElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState({ left: 8, top: 8 });
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node) && !panelRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        button.current?.focus({ preventScroll: true });
      }
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", key); };
  }, [open]);
  useLayoutEffect(() => {
    if (!open || !panelRef.current) return;
    // Tab should reach the compact setting in the portal, not the next chat control.
    panelRef.current.focus({ preventScroll: true });
    const update = () => {
      const anchor = rootRef.current?.getBoundingClientRect();
      const panel = panelRef.current?.getBoundingClientRect();
      if (!anchor || !panel) return;
      const next = panelPosition(anchor, panel);
      setPosition(previous => previous.left === next.left && previous.top === next.top ? previous : next);
    };
    const observer = new ResizeObserver(update);
    observer.observe(panelRef.current);
    if (rootRef.current) observer.observe(rootRef.current);
    window.addEventListener("resize", update);
    window.addEventListener("scroll", update, true);
    update();
    return () => { observer.disconnect(); window.removeEventListener("resize", update); window.removeEventListener("scroll", update, true); };
  }, [open]);

  if (!contextWindow) return null;
  const { used, offset } = ringUsage(sample.totalTokens, sample.contextWindow);

  return (
    // mr-2.5 puts the ring's centre under the Send button's, which sits inside
    // the input box above.
    <div className="relative mr-2.5 shrink-0" ref={rootRef}>
      <button
        type="button"
        title={chat("capacity")}
        ref={button}
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-label={chat("hint", { percent: sample.estimated ? "≈ " + used : used })}
        className="flex h-8 w-8 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
        onClick={() => setOpen(!open)}
      >
        <svg viewBox="0 0 24 24" className="h-5 w-5 -rotate-90">
          <circle cx="12" cy="12" r={RADIUS} fill="none" stroke="var(--border)" strokeWidth="3" />
          <circle
            cx="12"
            cy="12"
            r={RADIUS}
            fill="none"
            stroke="var(--accent)"
            strokeWidth="3"
            strokeLinecap={sample.totalTokens ? "round" : "butt"}
            strokeDasharray={CIRCUMFERENCE}
            strokeDashoffset={offset}
          />
        </svg>
      </button>
      {open && createPortal(
        <div
          ref={panelRef}
          data-native-overlay
          role="dialog"
          tabIndex={-1}
          aria-label={chat("usage")}
          style={position}
          className="fixed z-[60] max-h-[calc(100dvh-16px)] w-[360px] max-w-[calc(100vw-16px)] overflow-y-auto overscroll-contain rounded-[14px] border border-[var(--border)] bg-[var(--panel-bg)] px-[15px] pt-2 pb-3 text-[13.25px] leading-5 tracking-[0.012em] [--muted:#686665] dark:[--muted:#bfbdbc] tabular-nums shadow-[var(--shadow)]"
          onMouseDown={event => {
            // The threshold menu is a React child rendered in a separate portal.
            if (!event.currentTarget.contains(event.target as Node)) event.stopPropagation();
          }}
        >
          <ContextBreakdownPanel
            key={`${threadId}:${contextWindow}:${estimated ? totalTokens : "reported"}`}
            threadId={threadId}
            cacheStats={cacheStats}
            onMemoryFile={onMemoryFile}
            onClose={() => setOpen(false)}
          />
        </div>, document.body
      )}
    </div>
  );
}
