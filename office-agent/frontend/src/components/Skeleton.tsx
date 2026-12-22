import { useEffect, useState, type ReactNode } from "react";

/** A local server usually answers within a frame or two; a skeleton that appears and vanishes
 * that fast is the flash it is meant to prevent, so it waits this long before it shows. */
const SKELETON_DELAY_MS = 200;

export function SkeletonBar({ className = "" }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={`block animate-pulse rounded-md bg-[color-mix(in_srgb,var(--fg)_8%,transparent)] ${className}`}
    />
  );
}

/** Keeps its place empty for the first SKELETON_DELAY_MS, then draws `children`. Screen readers
 * hear `label` from the start; without one the wait is announced elsewhere (ConversationConnection). */
export function Skeleton({ label, className = "", testId = "skeleton", children }: {
  label?: string;
  className?: string;
  testId?: string;
  children: ReactNode;
}) {
  // Mounted only while something loads, so the timer starts with the wait and ends with it.
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setShown(true), SKELETON_DELAY_MS);
    return () => clearTimeout(timer);
  }, []);
  const a11y = label ? { role: "status", "aria-label": label, "aria-busy": true } : { "aria-hidden": true };
  return (
    <div {...a11y} data-testid={testId} className={className}>
      {shown && children}
    </div>
  );
}

/** Rows of a list: a short line under a longer one, widths varied so it reads as text. */
export function ListSkeleton({ label, rows = 6, className = "", withIcon = false }: {
  label: string;
  rows?: number;
  className?: string;
  withIcon?: boolean;
}) {
  return (
    <Skeleton label={label} className={`flex flex-col gap-1 ${className}`}>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center gap-2.5 px-2 py-1.5">
          {withIcon && <SkeletonBar className="h-4 w-4 shrink-0" />}
          <SkeletonBar className={`h-3.5 ${ROW_WIDTHS[i % ROW_WIDTHS.length]}`} />
        </div>
      ))}
    </Skeleton>
  );
}

const ROW_WIDTHS = ["w-4/5", "w-3/5", "w-11/12", "w-2/3", "w-3/4", "w-1/2"];

/** A page of text: a heading and paragraphs, for document and file previews. */
export function DocumentSkeleton({ label = "Loading preview", className = "" }: { label?: string; className?: string }) {
  return (
    <Skeleton label={label} className={`flex flex-col gap-2.5 px-5 py-5 ${className}`}>
      <SkeletonBar className="mb-2 h-5 w-2/5" />
      {PARAGRAPHS.map((widths, p) => (
        <div key={p} className="mb-3 flex flex-col gap-2">
          {widths.map((width, i) => <SkeletonBar key={i} className={`h-3 ${width}`} />)}
        </div>
      ))}
    </Skeleton>
  );
}

const PARAGRAPHS = [["w-full", "w-11/12", "w-full", "w-3/5"], ["w-full", "w-5/6", "w-2/3"], ["w-11/12", "w-full", "w-1/2"]];

/** A conversation: the user's bubbles on the right, replies as lines of text, as ChatLog lays them out. */
export function ConversationSkeleton() {
  return (
    <Skeleton testId="conversation-skeleton" className="flex-1 overflow-hidden">
      <div className="mx-auto flex w-full max-w-[880px] flex-col gap-6 px-4 py-4">
        {TURNS.map((turn, t) => (
          <div key={t} className="flex flex-col gap-3">
            <SkeletonBar className={`h-9 self-end rounded-2xl ${turn.ask}`} />
            <div className="flex flex-col gap-2">
              {turn.reply.map((width, i) => <SkeletonBar key={i} className={`h-3.5 ${width}`} />)}
            </div>
          </div>
        ))}
      </div>
    </Skeleton>
  );
}

const TURNS = [
  { ask: "w-2/5", reply: ["w-full", "w-11/12", "w-3/5"] },
  { ask: "w-1/4", reply: ["w-5/6", "w-full", "w-full", "w-2/5"] },
];
