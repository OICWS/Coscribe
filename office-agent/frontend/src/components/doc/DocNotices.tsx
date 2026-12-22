import { copy } from "./copy";
import type { Step } from "./DocPanel";
import type { SaveState } from "./useDocSave";
import type { DraftEdit, useDocRecovery } from "./useDocRecovery";

const bar = "flex items-center gap-3 border-b border-[var(--border)] px-4 py-2 text-xs";
const small = "rounded-md border border-[var(--border)] px-2 py-1 text-[var(--fg)] hover:bg-[var(--card-bg)]";

/** What the person is told above the page: a comment that failed, a save that did not go through, and a
 * change made behind the editor's back with the offer to take it back. */
export function DocNotices({
  problem,
  onDismissProblem,
  state,
  onReload,
  recovery,
  version,
}: {
  problem: string | null;
  onDismissProblem: () => void;
  state: SaveState;
  onReload: () => void;
  recovery: ReturnType<typeof useDocRecovery>;
  version: string;
}) {
  return (
    <>
      {problem && (
        <div className={`${bar} text-[var(--danger)]`} role="alert">
          <span className="flex-1">{problem}</span>
          <button type="button" className={small} onClick={onDismissProblem}>
            {copy("dismiss")}
          </button>
        </div>
      )}
      {(state.kind === "conflict" || state.kind === "error") && (
        <div className={`${bar} text-[var(--danger)]`}>
          <span className="flex-1">{state.kind === "conflict" ? copy("thisDocumentChangedInTheWorkspaceLoad") : state.message}</span>
          {state.kind === "conflict" && (
            <button type="button" className={small} onClick={onReload}>
              {copy("loadLatestVersion")}
            </button>
          )}
        </div>
      )}
      {recovery.problem && <p className={`${bar} text-[var(--danger)]`} role="alert">{recovery.problem}</p>}
      {recovery.offers.map((draft) => (
        <details key={draft.id} className="shrink-0 border-b border-[var(--border)] bg-[var(--card-bg)] px-4 py-3 text-xs">
          <summary className="cursor-pointer font-medium">
            <span>{copy("draftChanges", { count: draft.edits.length })}</span>
            <span className="ml-3 font-normal text-[var(--muted)]">{copy("reviewDraft")}</span>
          </summary>
          <p className="mt-2 text-[var(--muted)]">{draft.version === version
            ? copy("thisPrivateDraftHasNotBeenApplied")
            : copy("theSavedVersionHasChangedCopyThe")}</p>
          <ul aria-label={copy("yourUnsavedChanges")} className="mt-2 max-h-60 space-y-2 overflow-y-auto">
            {draft.edits.map((edit, i) => <DraftEntry key={i} edit={edit} />)}
          </ul>
          <div className="mt-2 flex gap-2">
            {draft.version === version && state.kind === "saved" && <button type="button" disabled={recovery.busy}
              className="rounded-md bg-[var(--fg)] px-3 py-1 text-[var(--bg)]" onClick={() => void recovery.finish(draft, true)}>{copy("applyDraft")}</button>}
            <button type="button" disabled={recovery.busy} className={small} onClick={() => void recovery.finish(draft, false)}>{copy("discard")}</button>
          </div>
        </details>
      ))}
    </>
  );
}

const DRAFT_LABEL = { replace: "changed", insert: "added", delete: "removed" } as const;

function DraftEntry({ edit }: { edit: DraftEdit }) {
  const text = edit.op === "delete" ? edit.expected : edit.text;
  return (
    <li className="rounded border border-[var(--border)] p-2">
      <div className="mb-1 flex items-center gap-2 text-[var(--muted)]">
        <span className="min-w-0 flex-1 truncate">
          {copy(DRAFT_LABEL[edit.op])}
          {edit.op === "insert" && (edit.afterText ? copy("insertAfter", { text: firstLine(edit.afterText) }) : copy("atTheStart"))}
        </span>
        {edit.op !== "delete" && (
          <button type="button" className={small} onClick={() => void navigator.clipboard.writeText(text)}>{copy("copy")}</button>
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
  const label = step.kind === "undo" ? copy("undoTheLastDocumentChange") : copy("redoTheLastDocumentChange");
  return <div className="flex min-w-0 shrink items-center gap-1 text-xs" role="group" aria-label={copy("changeToThisDocument")}>
    {step.kind === "failed" ? <span className="truncate text-[var(--danger)]" title={step.message}>{step.message}</span> :
      <button type="button" title={label} className={small} onClick={() => onStep(step)}>{step.kind === "undo" ? copy("undo") : copy("redo")}</button>}
    <button type="button" aria-label={copy("dismissDocumentChange")} className="rounded px-1.5 py-1 text-[var(--muted)] hover:bg-[var(--card-bg)]" onClick={onDismiss}>×</button>
  </div>;
}
