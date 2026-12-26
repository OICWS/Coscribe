import { runText } from "../../lib/runCopy";
import { useState, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { startingValue } from "./inputKinds";
import type { WorkflowInput } from "../../types/workflow";
import { PlayIcon } from "../icons";
import { InputValueControl } from "./InputValueControl";
import { VarToken } from "./parts";
import { DIALOG_INSET_CLASS } from "../../lib/titleBar";

interface RunInputsDialogProps {
  taskName: string;
  inputs: WorkflowInput[];
  onCancel: () => void;
  onRun: (values: Record<string, unknown>) => void;
}

/** Run now for a workflow with inputs: the defaults, confirmed or changed
 * for this one run. */
export function RunInputsDialog({ taskName, inputs, onCancel, onRun }: RunInputsDialogProps) {
  const [values, setValues] = useState<Record<string, WorkflowInput["default"]>>(() =>
    Object.fromEntries(
      inputs.map((input) => {
        const start = startingValue(input);
        return [input.name, input.type === "yes_no" ? (start === "" ? null : start === "yes") : start];
      }),
    ),
  );
  const blank = (value: WorkflowInput["default"]) => value === null || String(value).trim() === "";
  const missing = inputs.filter((input) => input.required !== false && blank(values[input.name]));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (missing.length > 0) return;
    onRun(
      Object.fromEntries(
        inputs.map((input) => {
          const value = values[input.name];
          return [input.name, typeof value === "string" ? value.trim() : (value ?? "")];
        }),
      ),
    );
  };

  return createPortal(
    <div className={`fixed inset-0 z-50 flex items-center justify-center bg-black/60 ${DIALOG_INSET_CLASS}`} onClick={onCancel}>
      <form
        role="dialog"
        aria-modal="true"
        aria-label={`${runText("run212")} ${taskName}`}
        className="flex max-h-full w-[min(460px,100vw-2rem)] flex-col rounded-[16px] border border-[var(--border)] bg-[var(--panel-bg)] p-5 shadow-[var(--shadow)]"
        onClick={(e) => e.stopPropagation()}
        onSubmit={submit}
      >
        <h2 className="text-base font-semibold">{runText("run212")} {taskName}</h2>
        <p className="mt-0.5 text-sm text-[var(--muted)]">{runText("theseValuesAreUsedForThis")}</p>
        {/* The room at the sides is for the fields' focus rings, which the scrolling box would cut. */}
        <div className="-mx-1 mt-4 flex min-h-0 flex-col gap-3.5 overflow-y-auto px-1 pb-1">
          {inputs.map((input) => (
            <label key={input.name} className="flex shrink-0 flex-col gap-1.5">
              {/* A long label pushes the name onto its own line instead of truncating it. */}
              <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
                <span>{input.label || input.name}</span>
                <span className="shrink-0">
                  <VarToken name={input.name} isInput />
                </span>
                {input.required === false && <span className="text-xs text-[var(--muted)]">{runText("optional")}</span>}
              </span>
              <InputValueControl
                input={input}
                forRun
                label={input.label || input.name}
                value={values[input.name] ?? null}
                onChange={(value) => setValues((prev) => ({ ...prev, [input.name]: value }))}
              />
            </label>
          ))}
        </div>
        <div className="mt-4 flex shrink-0 justify-end gap-2">
          <button
            type="button"
            className="h-8 rounded-md border border-[var(--border)] px-3 text-sm hover:bg-[var(--card-bg)]"
            onClick={onCancel}
          >
            {runText("cancel")}
          </button>
          <button
            type="submit"
            disabled={missing.length > 0}
            className="flex h-8 items-center gap-1.5 rounded-md bg-[var(--primary)] px-3 text-sm font-medium text-[var(--primary-fg)] hover:bg-[var(--primary-hover)] disabled:opacity-50"
          >
            <PlayIcon className="h-3.5 w-3.5" /> {runText("run212")}
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}
