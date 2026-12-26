import { formatNumber } from "../lib/i18n";
import { chat } from "../lib/chatCopy";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ContextBreakdownPanel } from "./sessions";

interface ContextRingProps {
  threadId: string;
  onMemoryFile?: (file: string, revision?: string) => void;
  totalTokens: number;
  contextWindow: number;
  /** The total was worked out after a compaction, not reported by the provider. */
  estimated?: boolean;
  /** null when the provider hasn't reported prompt-cache stats yet this
   * session -- see reducer.ts's own comment on why that stays distinct
   * from "reported, zero tokens cached." */
  cacheStats: { cacheReadTokens: number; inputTokens: number; hitRate: number } | null;
}

const RADIUS = 9;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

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
export function ContextRing({ threadId, totalTokens, contextWindow, cacheStats, estimated = false, onMemoryFile }: ContextRingProps) {
  const [open, setOpen] = useState(false);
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
  const { used, offset } = ringUsage(totalTokens, contextWindow);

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
        aria-label={chat("hint", { percent: estimated ? "≈ " + used : used })}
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
            strokeLinecap={totalTokens ? "round" : "butt"}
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
