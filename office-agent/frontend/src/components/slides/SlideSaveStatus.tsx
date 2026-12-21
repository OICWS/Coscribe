import { useId, useRef } from "react";
import { CheckIcon } from "../icons";
import type { useSlideSaveNotice } from "./useSlideSaveNotice";

type Notice = ReturnType<typeof useSlideSaveNotice>["notice"];

// Keep frequent autosaves out of the live region. Only the user's request opens
// the receipt. Native popovers dismiss on Escape and outside clicks.
export function SlideSaveStatus({ notice }: { notice: Notice }) {
  const id = useId();
  const details = useRef<HTMLDivElement>(null);
  if (!notice) return null;
  const chinese = document.documentElement.lang.startsWith("zh");
  const label = chinese ? "保存详情" : "Save details";
  return (
    <div role="status" aria-live="off" aria-label={chinese ? "幻灯片保存" : "Slide save"}
      className="shrink-0" onPointerDown={(event) => event.stopPropagation()}
      onKeyDown={(event) => event.stopPropagation()}>
      <button type="button" aria-label={label} title={label} popoverTarget={id}
        className="flex h-7 min-w-7 items-center justify-center gap-1 rounded-md px-1 text-xs text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
        onClick={(event) => {
          const box = event.currentTarget.getBoundingClientRect();
          if (details.current) {
            details.current.style.left = Math.max(12, Math.min(box.left, window.innerWidth - 344)) + "px";
            details.current.style.top = box.bottom + 6 + "px";
          }
        }}>
        <CheckIcon className="h-4 w-4" />
        <span className="hidden @[480px]:inline">{notice.label}</span>
      </button>
      <div id={id} key={notice.detail} ref={details} popover="auto" role="region" aria-label={label}
        className="fixed inset-auto m-0 max-h-[45vh] w-80 max-w-[calc(100vw-24px)] overflow-auto rounded-xl border border-[var(--border)] bg-[var(--bg)] p-3 text-xs leading-5 text-[var(--fg)] shadow-lg [overflow-wrap:anywhere]">
        <p>{notice.summary}</p>
        {notice.related.map((text, i) => <p key={i} className="text-[var(--muted)]">{text}</p>)}
        {notice.warning && <p className="mt-2 border-t border-[var(--border)] pt-2 text-[var(--muted)]">{notice.warning}</p>}
      </div>
    </div>
  );
}

export function DeckNotices({ changed, readOnly, error }: {
  changed: boolean; readOnly: boolean; error: string | null;
}) {
  return (
    <>
      {readOnly && (
        <div className="shrink-0 border-t border-[var(--border)] px-4 py-1.5 text-xs text-[var(--muted)]">
          Read-only: The source pages for this presentation are unavailable. Ask Coscribe to change it, or open it in PowerPoint.
        </div>
      )}
      {changed && (
        <div className="shrink-0 border-t border-[var(--border)] px-4 py-1.5 text-xs text-[var(--warning)]">
          The file has changed since Coscribe built it. Review the changes before editing.
        </div>
      )}
      {error && (
        <div role="alert" className="max-h-24 shrink-0 overflow-auto border-t border-[var(--border)] px-4 py-1.5 text-xs leading-5 text-[var(--danger)] [overflow-wrap:anywhere]">
          {error}
        </div>
      )}
    </>
  );
}
