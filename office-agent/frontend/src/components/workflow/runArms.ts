import { historyText } from "../../lib/historyCopy";
import type { StepRecord, WorkflowStep } from "../../types/workflow";
import { KIND_COLOR } from "../../lib/workflowLabels";
import { canRecover } from "../../lib/workflowTree";

interface RunArm {
  arm: string;
  label: string;
  steps: WorkflowStep[];
  color: string;
}

/** The lists a step holds in a run's view, and which of them ran. */
interface RunArms {
  arms: RunArm[];
  taken: string[];
  /** What a list that didn't run says. */
  idle: string;
}

function fallbackArm(step: WorkflowStep, record: StepRecord | undefined): RunArms | null {
  if (!canRecover(step) || step.on_failure?.then !== "steps") return null;
  const ran = record?.recovered === "fallback";
  return {
    arms: [{ arm: "fallback", label: historyText("ifItFails"), steps: step.on_failure.steps, color: "var(--warning)" }],
    taken: ran ? ["fallback"] : [],
    idle: record?.status === "done" ? historyText("notNeeded") : historyText("onlyIfItFails"),
  };
}

/** The lists under a branch, a choice, a parallel step or a step with steps in its place, by the
 * record's arm. Every lane of a parallel step runs once it has started (decision 0036). */
export function runArms(step: WorkflowStep, record: StepRecord | undefined): RunArms | null {
  const arm = (record?.output as { arm?: string } | null | undefined)?.arm ?? null;
  const decided = record?.status === "done" && arm ? [arm] : [];
  const idle = decided.length > 0 ? historyText("notTaken") : historyText("notDecidedYet");
  if (step.kind === "branch") {
    const color = KIND_COLOR.branch;
    const arms = [
      { arm: "then", label: historyText("then"), steps: step.then, color },
      { arm: "otherwise", label: historyText("otherwise"), steps: step.otherwise, color },
    ];
    return { arms, taken: decided, idle };
  }
  if (step.kind === "choice") {
    const color = KIND_COLOR.choice;
    const arms = [
      ...step.cases.map((c, index) => ({ arm: `case:${index}`, label: historyText("is", { v1: c.is }), steps: c.steps, color })),
      { arm: "otherwise", label: historyText("anythingElse"), steps: step.otherwise, color },
    ];
    return { arms, taken: decided, idle };
  }
  const fallback = fallbackArm(step, record);
  if (step.kind !== "parallel") return fallback;
  const color = KIND_COLOR.parallel;
  const lanes = step.lanes.map((lane, index) => ({
    arm: `lane:${index}`,
    label: lane.label,
    steps: lane.steps,
    color,
  }));
  const started = record !== undefined && record.status !== "skipped";
  return {
    arms: [...lanes, ...(fallback?.arms ?? [])],
    taken: [...(started ? lanes.map((lane) => lane.arm) : []), ...(fallback?.taken ?? [])],
    idle: started ? (fallback?.idle ?? "") : historyText("notStarted"),
  };
}
