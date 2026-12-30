import { controlsText } from "../../lib/controlsCopy";
import { NO_FAILURE, waitWords, withFailure } from "./failureWords";
import type { LoopStep, OnFailure, RecoveringStep } from "../../types/workflow";
import { FieldLabel } from "./fields";
import { SelectMenu } from "../SelectMenu";

// What a step does when it fails (decision 0032), in the full editor. The steps that run in its
// place are a list under the step's card, edited like a branch's.

const failureChoices = (): [OnFailure["then"], string][] => [
  ["stop", controlsText("stopTheRun")],
  ["skip", controlsText("skipAndContinue")],
  ["steps", controlsText("runOtherSteps")],
];

const THEN_HINT: Record<OnFailure["then"], string> = {
  get stop() { return controlsText("theRunStopsHereAndCounts"); },
  get skip() { return controlsText("theRunGoesOnWithoutIts"); },
  get steps() { return controlsText("addThemUnderIfItFails"); },
};

const WAITS = [5, 10, 30, 60, 120, 300];

function Choices<V extends string>({
  label,
  options,
  value,
  onPick,
}: {
  label: string;
  options: [V, string][];
  value: V;
  onPick: (value: V) => void;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-1 text-[13px]">
      {options.map(([option, text]) => (
        <button
          key={option}
          type="button"
          role="radio"
          aria-checked={value === option}
          className={`rounded-md px-2.5 py-1 ${
            value === option
              ? "bg-[var(--card-bg)] font-medium text-[var(--fg)]"
              : "text-[var(--muted)] hover:text-[var(--fg)]"
          }`}
          onClick={() => onPick(option)}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

export function FailureEditor<T extends RecoveringStep>({ step, onChange }: { step: T; onChange: (step: T) => void }) {
  const failure = { ...NO_FAILURE, ...step.on_failure };
  const final = "irreversible" in step && step.irreversible;
  const set = (change: Partial<OnFailure>) => onChange(withFailure(step, change));
  const waits = WAITS.includes(failure.wait_seconds) ? WAITS : [...WAITS, failure.wait_seconds].sort((a, b) => a - b);
  return (
    <fieldset className="flex flex-col gap-2 border-t border-[var(--border)] pt-3">
      <legend className="sr-only">{controlsText("ifItFails")}</legend>
      <span className="text-[13px] font-medium">{controlsText("ifItFails")}</span>
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <FieldLabel htmlFor={`${step.id}-retries`}>{controlsText("tryAgain")}</FieldLabel>
          <SelectMenu
            id={`${step.id}-retries`}
            variant="field"
            className="w-40"
            disabled={final}
            value={final ? 0 : failure.retries}
            options={[0, 1, 2, 3, 4, 5].map((n) => ({
              value: n,
              label: n === 0 ? (final ? controlsText("never") : controlsText("no")) : n === 1 ? controlsText("once") : controlsText("upToTimes", { v1: n }),
            }))}
            onChange={(retries) => set({ retries })}
          />
        </div>
        {failure.retries > 0 && (
          <div>
            <FieldLabel htmlFor={`${step.id}-wait`}>{controlsText("waitBetweenTries")}</FieldLabel>
            <SelectMenu
              id={`${step.id}-wait`}
              variant="field"
              className="w-36"
              value={failure.wait_seconds}
              options={waits.map((seconds) => ({ value: seconds, label: waitWords(seconds) }))}
              onChange={(wait_seconds) => set({ wait_seconds })}
            />
          </div>
        )}
      </div>
      {final && (
        <p className="text-xs text-[var(--muted)]">{controlsText("itCanTBeUndoneSo")}</p>
      )}
      <span className="mt-1 text-xs text-[var(--muted)]">{failure.retries > 0 ? controlsText("ifItStillFails") : controlsText("then")}</span>
      <Choices
        label={controlsText("ifItFails139", { v1: step.title })}
        options={failureChoices()}
        value={failure.then}
        onPick={(then) => set({ then, steps: then === "steps" ? failure.steps : [] })}
      />
      <p className="text-xs text-[var(--muted)]">{THEN_HINT[failure.then]}</p>
    </fieldset>
  );
}

export function ItemFailureEditor({ step, onChange }: { step: LoopStep; onChange: (step: LoopStep) => void }) {
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-[13px] font-medium">{controlsText("ifOneItemFails")}</span>
      <Choices
        label={controlsText("ifOneItemFails141", { v1: step.title })}
        options={[
          ["stop", controlsText("stopTheRun")],
          ["skip", controlsText("skipThatItemAndGoOn")],
        ]}
        value={step.on_item_failure ?? "stop"}
        onPick={(value) => onChange({ ...step, on_item_failure: value })}
      />
      {step.on_item_failure === "skip" && (
        <p className="text-xs text-[var(--muted)]">
          {controlsText("theReportListsEachSkippedItem")}
        </p>
      )}
    </div>
  );
}
