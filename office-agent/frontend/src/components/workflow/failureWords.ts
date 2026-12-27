import { plainText } from "../../lib/plainCopy";
import type { OnFailure, RecoveringStep, WorkflowStep } from "../../types/workflow";
import type { QuickField } from "./quickEdit";
import { canRecover } from "../../lib/workflowTree";

// What a step does when it fails (decision 0032), in plain words and as quick-edit fields.

/** A step without its own setting: stop the run at once (workflow_spec's OnFailure defaults). */
export const NO_FAILURE: OnFailure = { retries: 0, wait_seconds: 30, then: "stop", steps: [] };

/** `step` with its failure setting changed; one that only stops is stored as no setting. */
export function withFailure<T extends RecoveringStep>(step: T, change: Partial<OnFailure>): T {
  const next = { ...NO_FAILURE, ...step.on_failure, ...change };
  const plain = next.retries === 0 && next.then === "stop" && next.steps.length === 0;
  return { ...step, on_failure: plain ? null : next };
}

export function waitWords(seconds: number): string {
  if (seconds % 60 === 0 && seconds > 0) return plainText("minute", { count: seconds / 60 });
  return plainText("second", { count: seconds });
}

function tries(retries: number): string {
  return plainText("tries", { count: retries });
}

function steps(count: number): string {
  return plainText("otherSteps", { count });
}

/** One line for a step's card, or null when a failure simply stops the run. */
export function failureLine(step: WorkflowStep): string | null {
  if (!canRecover(step) || !step.on_failure) return null;
  const { retries, then, steps: inPlace } = step.on_failure;
  const after =
    then === "skip" ? plainText("skipIt") : then === "steps" ? plainText("run", { v1: steps(inPlace.length) }) : retries > 0 ? "stop" : null;
  if (retries === 0) return after ? plainText("ifItFails701", { v1: after }) : null;
  return plainText("ifItFails702", { v1: tries(retries), v2: after && after !== "stop" ? plainText("nextAction", { action: after }) : "" });
}

const retryOptions = () => [0, 1, 2, 3, 4, 5].map((n) => ({
  value: n,
  label: n === 0 ? plainText("no") : n === 1 ? plainText("once") : plainText("upToTimes", { v1: n }),
}));

function waitOptions(current: number) {
  const usual = [5, 10, 30, 60, 120, 300];
  const all = usual.includes(current) ? usual : [...usual, current].sort((a, b) => a - b);
  return all.map((seconds) => ({ value: seconds, label: waitWords(seconds) }));
}

/** The quick edit's fields for what a step does when it fails. Running other steps in its place
 * changes the workflow's shape, so it is shown here and set in the full editor. */
export function failureFields(step: RecoveringStep): QuickField[] {
  const failure = { ...NO_FAILURE, ...step.on_failure };
  const section = plainText("ifItFails");
  const fields: QuickField[] = [];
  if ("irreversible" in step && step.irreversible) {
    fields.push({
      key: "failure:retries",
      label: plainText("tryAgain"),
      kind: "shown",
      value: plainText("neverItCanTBeUndone"),
      section,
    });
  } else {
    fields.push({
      key: "failure:retries",
      label: plainText("tryAgain"),
      kind: "pick",
      value: failure.retries,
      options: retryOptions(),
      hint: plainText("forASiteOrServiceThat"),
      section,
    });
  }
  if (failure.retries > 0) {
    fields.push({
      key: "failure:wait_seconds",
      label: plainText("waitBetweenTries"),
      kind: "pick",
      value: failure.wait_seconds,
      options: waitOptions(failure.wait_seconds),
    });
  }
  const label = failure.retries > 0 ? plainText("ifItStillFails") : plainText("then");
  if (failure.then === "steps") {
    const count = failure.steps.length;
    fields.push({
      key: "failure:then",
      label,
      kind: "shown",
      value: plainText("runInItsPlaceChange", { v1: steps(count) }),
    });
  } else {
    fields.push({
      key: "failure:then",
      label,
      kind: "pick",
      value: failure.then,
      options: [
        { value: "stop", label: plainText("stopTheRun") },
        { value: "skip", label: plainText("skipItAndGoOn") },
      ],
      hint: failure.then === "skip" ? plainText("theReportListsItAsSkipped") : undefined,
    });
  }
  return fields;
}
