import type { Step } from "./DocPanel";
import type { DraftEdit, SaveState } from "./useDocSave";

const bar = "flex items-center gap-3 border-b border-[var(--border)] px-4 py-2 text-xs";
const small = "rounded-md border border-[var(--border)] px-2 py-1 text-[var(--fg)] hover:bg-[var(--card-bg)]";

/** What the person is told above the page: a comment that failed, a save that did not go through, and a
 * change made behind the editor's back with the offer to take it back. */
export function DocNotices({
  problem,
  onDismissProblem,
  state,
  onReload,
  draft,
  onDismissDraft,
}: {
  problem: string | null;
  onDismissProblem: () => void;
  state: SaveState;
  onReload: () => void;
  draft: DraftEdit[] | undefined;
  onDismissDraft: () => void;
}) {
  return (
    <>
      {problem && (
        <div className={`${bar} text-[var(--danger)]`} role="alert">
          <span className="flex-1">{problem}</span>
          <button type="button" className={small} onClick={onDismissProblem}>
            Dismiss
          </button>
        </div>
      )}
      {(state.kind === "conflict" || state.kind === "error") && (
        <div className={`${bar} text-[var(--danger)]`}>
          <span className="flex-1">{state.kind === "conflict" ? "This document changed in the workspace. Your unsaved changes are listed below; load the latest version and apply them again." : state.message}</span>
          {state.kind === "conflict" && (
            <button type="button" className={small} onClick={onReload}>
              Load latest version
            </button>
          )}
        </div>
      )}
      {draft !== undefined && (
        <details className="shrink-0 border-b border-[var(--border)] px-4 py-2 text-xs">
          <summary className="cursor-pointer">Your unsaved changes ({draft.length})</summary>
          <ul aria-label="Your unsaved changes" className="mt-2 max-h-60 space-y-2 overflow-y-auto">
            {draft.map((edit, i) => <DraftEntry key={i} edit={edit} />)}
          </ul>
          <button type="button" className={`${small} mt-2`} onClick={onDismissDraft}>Discard</button>
        </details>
      )}
    </>
  );
}

const DRAFT_LABEL = { replace: "Changed", insert: "Added", delete: "Removed" } as const;

function DraftEntry({ edit }: { edit: DraftEdit }) {
  const text = edit.op === "delete" ? edit.expected : edit.text;
  return (
    <li className="rounded border border-[var(--border)] p-2">
      <div className="mb-1 flex items-center gap-2 text-[var(--muted)]">
        <span className="min-w-0 flex-1 truncate">
          {DRAFT_LABEL[edit.op]}
          {edit.op === "insert" && (edit.afterText ? ` after “${firstLine(edit.afterText)}”` : " at the start")}
        </span>
        {edit.op !== "delete" && (
          <button type="button" className={small} onClick={() => void navigator.clipboard.writeText(text)}>Copy</button>
        )}
      </div>
      <p className={`whitespace-pre-wrap ${edit.op === "delete" ? "line-through text-[var(--muted)]" : ""}`}>{text}</p>
      {edit.op === "replace" && <p className="mt-1 whitespace-pre-wrap text-[var(--muted)] line-through">{edit.expected}</p>}
    </li>
  );
}

function firstLine(text: string): string {
  const line = text.split("\n", 1)[0];
  return line.length > 60 ? `${line.slice(0, 60)}…` : line;
}

export function DocStepControl({ step, onStep, onDismiss }: {
  step: Step;
  onStep: (taken: Extract<Step, { to: string }>) => void;
  onDismiss: () => void;
}) {
  const label = step.kind === "undo" ? "Undo the last document change" : "Redo the last document change";
  return <div className="flex min-w-0 shrink items-center gap-1 text-xs" role="group" aria-label="Change to this document">
    {step.kind === "failed" ? <span className="truncate text-[var(--danger)]" title={step.message}>{step.message}</span> :
      <button type="button" title={label} className={small} onClick={() => onStep(step)}>{step.kind === "undo" ? "Undo" : "Redo"}</button>}
    <button type="button" aria-label="Dismiss document change" className="rounded px-1.5 py-1 text-[var(--muted)] hover:bg-[var(--card-bg)]" onClick={onDismiss}>×</button>
  </div>;
}
