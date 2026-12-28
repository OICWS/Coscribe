import { useId, useState } from "react";
import { createPortal } from "react-dom";
import { inputClass, primaryButton, secondaryButton } from "../../lib/formStyles";
import { copy } from "../../lib/onboardingCopy";
import { type WindowCrash, useProblemReport } from "./useProblemReport";
import { saveBlob } from "../../lib/slides";
import { DIALOG_BACKDROP_CLASS } from "../../lib/titleBar";
import { ModalDialog } from "../ModalDialog";

function Preview({ text, failed, onRetry }: { text?: string; failed: boolean; onRetry: () => void }) {
  return (
    <>
      <div className="flex min-h-0 flex-col gap-1 text-xs text-[var(--muted)]">
        {copy("reportWhole")}
        {text !== undefined ? (
          <pre
            tabIndex={0}
            aria-label={copy("reportWhole")}
            data-testid="problem-report-preview"
            className="h-64 overflow-auto whitespace-pre-wrap rounded-md bg-[var(--card-bg)] p-2 text-[var(--fg)] [overflow-wrap:anywhere]"
          >
            {text}
          </pre>
        ) : (
          !failed && <p role="status">{copy("reportMaking")}</p>
        )}
      </div>
      {failed && (
        <p role="alert" className="text-sm text-[var(--danger)]">
          {copy("reportFailed")}{" "}
          <button type="button" className="underline" onClick={onRetry}>
            {copy("reportRetry")}
          </button>
        </p>
      )}
    </>
  );
}

/** The person reads the whole report on the app itself and saves it (decision 0102). Save writes the
 * very bytes on screen, so it waits while the file for the latest words is still being made. */
export function ProblemReportDialog({
  check,
  crash,
  onClose,
}: {
  /** Look at this computer again instead of repeating what `/doctor` last found. */
  check: boolean;
  crash?: WindowCrash;
  onClose: () => void;
}) {
  const titleId = useId();
  const [words, setWords] = useState("");
  const { made, failed, retry } = useProblemReport(words, check, crash);

  const save = () => {
    if (!made) return;
    saveBlob(made.file, `coscribe-problem-report-${new Date().toISOString().slice(0, 16).replace(/\D/g, "")}.json`);
    onClose();
  };

  return createPortal(
    <ModalDialog
      className={DIALOG_BACKDROP_CLASS}
      aria-labelledby={titleId}
      onCancel={onClose}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || event.nativeEvent.isComposing) return;
        // The card behind closes on Escape too.
        event.preventDefault();
        event.stopPropagation();
        onClose();
      }}
    >
      <div className="flex max-h-full w-[min(600px,100%)] flex-col gap-3 overflow-y-auto rounded-[14px] border border-[var(--border)] bg-[var(--panel-bg)] p-4 text-left shadow-[var(--shadow)]">
        <h2 id={titleId} className="text-sm font-medium">
          {copy("reportTitle")}
        </h2>
        <p className="text-sm text-[var(--muted)]">{copy("reportInfo")}</p>
        <label className="flex flex-col gap-1 text-xs text-[var(--muted)]">
          {copy("reportWords")}
          <textarea
            rows={2}
            maxLength={2000}
            placeholder={copy("reportWordsHint")}
            className={`${inputClass} resize-none text-[var(--fg)]`}
            value={words}
            onChange={(event) => setWords(event.target.value)}
          />
        </label>
        <Preview text={made?.text} failed={failed} onRetry={retry} />
        <div className="flex justify-end gap-2">
          <button type="button" className={secondaryButton} onClick={onClose}>
            {copy("cancel")}
          </button>
          <button type="button" className={primaryButton} disabled={made?.words !== words} onClick={save}>
            {copy("reportSave")}
          </button>
        </div>
      </div>
    </ModalDialog>,
    document.body,
  );
}
