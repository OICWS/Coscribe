import { useId, useLayoutEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { DIALOG_INSET_CLASS } from "../../lib/titleBar";
import { ModalDialog } from "../ModalDialog";
import { CloseIcon, RedoIcon } from "../icons";
import { copy } from "./copy";
import { RestoreEditsIcon } from "./slideIcons";

/** Taking back a run of personal edits is reversible. Keep keyboard focus on
 * Cancel, and tell the user where the deck will go before they commit. */
export function UndoSlideEditsDialog({ onCancel, onConfirm }: { onCancel: () => void; onConfirm: () => void }) {
  const titleId = useId();
  const detailId = useId();
  const cancel = useRef<HTMLButtonElement>(null);
  useLayoutEffect(() => { cancel.current?.focus(); }, []);
  return createPortal(
    <ModalDialog
      className={`fixed inset-0 z-50 flex items-center justify-center bg-black/30 backdrop-blur-[2px] ${DIALOG_INSET_CLASS}`}
      aria-labelledby={titleId}
      aria-describedby={detailId}
      onClick={(event) => { if (event.target === event.currentTarget) onCancel(); }}
      onCancel={onCancel}
    >
      <div className="w-full max-w-[428px] max-h-full overflow-y-auto rounded-[20px] border border-[var(--panel-edge)] bg-[var(--panel-bg)] p-6 shadow-[0_18px_64px_rgba(0,0,0,0.18)]">
        <div className="flex items-center gap-3">
          <span className="grid size-9 shrink-0 place-items-center rounded-full bg-[var(--accent-soft)] text-[var(--accent-ink)]">
            <RestoreEditsIcon className="size-5" />
          </span>
          <h2 id={titleId} className="min-w-0 flex-1 text-[19px] font-semibold leading-6 tracking-[-0.02em]">
            {copy("undoMyEditsTitle")}
          </h2>
          <button
            type="button"
            aria-label={copy("close")}
            className="-mr-1 grid size-8 shrink-0 place-items-center rounded-lg text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
            onClick={onCancel}
          >
            <CloseIcon className="size-4" />
          </button>
        </div>
        <div id={detailId} className="mt-4">
          <p className="text-pretty text-[15px] leading-6">{copy("undoMyEditsDescription")}</p>
          <p className="mt-2 flex items-start gap-2 text-sm leading-5 text-[color-mix(in_srgb,var(--fg)_72%,transparent)]">
            <RedoIcon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            {copy("redoMyEditsHint")}
          </p>
        </div>
        <div className="mt-6 flex flex-wrap justify-end gap-2.5">
          <button
            type="button"
            ref={cancel}
            className="min-h-9 rounded-[10px] border border-[var(--border)] px-4 py-2 text-sm font-medium hover:bg-[var(--card-bg)]"
            onClick={onCancel}
          >
            {copy("cancelUndoMyEdits")}
          </button>
          <button
            type="button"
            className="min-h-9 rounded-[10px] bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-fg)] hover:bg-[var(--primary-hover)]"
            onClick={onConfirm}
          >
            {copy("discardMyEdits")}
          </button>
        </div>
      </div>
    </ModalDialog>,
    document.body,
  );
}
