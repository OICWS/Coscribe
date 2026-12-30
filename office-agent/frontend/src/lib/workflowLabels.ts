import { editText } from "./editorCopy";
import type {
  Autonomy,
  CheckOp,
  Condition,
  Operand,
  StepKind,
  TaskAutonomy,
  Workflow,
  WorkflowStep,
} from "../types/workflow";
import type { WorkflowAgentActivity } from "../types/wire.gen";
import { allSteps } from "./workflowTree";

export const KIND_LABEL: Record<StepKind, string> = {
  get tool() { return editText("tool"); },
  get script() { return editText("script"); },
  get llm() { return editText("model"); },
  get agent() { return editText("agent"); },
  get check() { return editText("check"); },
  get approval() { return editText("approval"); },
  get ask() { return editText("ask"); },
  get wait() { return editText("wait"); },
  get remember() { return editText("remember"); },
  get run_task() { return editText("task"); },
  get branch() { return editText("branch"); },
  get choice() { return editText("choice"); },
  get parallel() { return editText("atOnce"); },
  get loop() { return editText("loop"); },
};

export const KIND_COLOR: Record<StepKind, string> = {
  tool: "var(--kind-tool)",
  script: "var(--kind-script)",
  llm: "var(--kind-llm)",
  agent: "var(--kind-agent)",
  check: "var(--kind-check)",
  approval: "var(--kind-approval)",
  ask: "var(--kind-approval)",
  wait: "var(--kind-wait)",
  remember: "var(--kind-memory)",
  run_task: "var(--kind-task)",
  branch: "var(--kind-branch)",
  choice: "var(--kind-branch)",
  parallel: "var(--kind-parallel)",
  loop: "var(--kind-loop)",
};

// Decision 0028's L2 to L4: how far an agent step may go on its own.
export const AUTONOMY_LABEL: Record<Autonomy, string> = { get bounded() { return editText("withinLimits"); }, get high() { return editText("broad"); }, get full() { return editText("wholeTask"); } };

export const AUTONOMY_DESCRIPTION: Record<Autonomy, string> = {
  get bounded() { return editText("usesOnlyTheToolsFoldersAnd"); },
  get high() { return editText("canUseAnyOfCoscribeS"); },
  get full() { return editText("doesTheWholeJobItsOwn"); },
};

export const OP_LABEL: Record<CheckOp, string> = {
  eq: "=",
  ne: "≠",
  gt: ">",
  ge: "≥",
  lt: "<",
  le: "≤",
  get contains() { return editText("contains"); },
  get not_contains() { return editText("doesnTContain"); },
  get starts_with() { return editText("startsWith"); },
  get ends_with() { return editText("endsWith"); },
  get not_empty() { return editText("isNotEmpty"); },
  get empty() { return editText("isEmpty"); },
  get before() { return editText("isBefore"); },
  get after() { return editText("isAfter"); },
};

/** Ops that compare a value with nothing. */
export const UNARY_OPS: ReadonlySet<CheckOp> = new Set(["not_empty", "empty"]);

const NEGATED_OP: Record<CheckOp, string> = {
  eq: "≠",
  ne: "=",
  gt: "≤",
  ge: "<",
  lt: "≥",
  le: ">",
  get contains() { return editText("doesnTContain"); },
  get not_contains() { return editText("contains"); },
  get starts_with() { return editText("doesnTStartWith"); },
  get ends_with() { return editText("doesnTEndWith"); },
  get not_empty() { return editText("isEmpty"); },
  get empty() { return editText("isNotEmpty"); },
  get before() { return editText("isNotBefore"); },
  get after() { return editText("isNotAfter"); },
};

/** What a check actually found, e.g. "6 ≠ 5" or "0 ≤ 0". */
export function describeCheckResult(op: CheckOp, held: boolean, left: unknown, right: unknown): string {
  const symbol = held ? OP_LABEL[op] : NEGATED_OP[op];
  if (op === "not_empty") return held ? editText("hasAValue") : editText("isEmpty");
  if (op === "empty") return held ? editText("isEmpty") : editText("hasAValue");
  return `${formatValue(left)} ${symbol} ${formatValue(right)}`;
}

export function stepConditions(step: WorkflowStep): Condition[] {
  if (step.kind === "check" || step.kind === "branch") return step.conditions;
  if (step.kind === "approval") return step.when;
  if (step.kind === "loop") return step.until ?? [];
  return [];
}

const TEMPLATE = /\{\{\s*([a-z][a-z0-9_]*(?:\.[A-Za-z0-9_]+)*)\s*\}\}/g;

export type TemplatePart = { text: string } | { ref: string };

/** "Search {{pdf_path}}" -> [{text: "Search "}, {ref: "pdf_path"}]. */
export function splitTemplate(text: string): TemplatePart[] {
  const parts: TemplatePart[] = [];
  let last = 0;
  for (const match of text.matchAll(TEMPLATE)) {
    const index = match.index ?? 0;
    if (index > last) parts.push({ text: text.slice(last, index) });
    parts.push({ ref: match[1] });
    last = index + match[0].length;
  }
  if (last < text.length) parts.push({ text: text.slice(last) });
  return parts;
}

/** The one reference an argument is, if it's exactly one. */
export function wholeReference(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const parts = splitTemplate(value.trim());
  return parts.length === 1 && "ref" in parts[0] ? parts[0].ref : null;
}

export function stepOutput(step: WorkflowStep): string | null {
  return "save_as" in step ? (step.save_as ?? null) : null;
}

export function operandReference(operand: Operand): string | null {
  if ("ref" in operand) return operand.ref;
  if ("count" in operand) return operand.count;
  return null;
}

/** The model and agent steps whose results a condition reads -- where a
 * failed check's bad data most likely came from. */
export function modelStepsRead(workflow: Workflow, conditions: Condition[]): WorkflowStep[] {
  const roots = new Set<string>();
  for (const condition of conditions) {
    for (const operand of [condition.left, condition.right]) {
      const ref = operand ? operandReference(operand) : null;
      if (ref) roots.add(ref.split(".")[0]);
    }
  }
  return allSteps(workflow).filter(
    (step) => (step.kind === "llm" || step.kind === "agent") && step.save_as !== null && roots.has(step.save_as),
  );
}

export function formatValue(value: unknown): string {
  if (typeof value === "string") return value;
  if (typeof value === "boolean") return editText(value ? "yes" : "no");
  if (value === null || value === undefined) return editText("nothing");
  if (Array.isArray(value)) return value.length <= 4 ? value.map(formatValue).join(", ") : editText("items", { v1: value.length });
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

/** A web address or a file path as a step's summary shows it: the site and the page, or the
 * file and its folder, which tell steps apart where the middle of a long one doesn't. The
 * whole value stays in the summary's tooltip. */
export function shortPlace(text: string): string {
  const url = /^https?:\/\/(?:www\.)?([^/?#]+)([^?#]*)/.exec(text);
  if (url) {
    const page = url[2].split("/").filter(Boolean);
    if (page.length === 0) return url[1];
    return page.length === 1 ? `${url[1]}/${page[0]}` : `${url[1]}/…/${page[page.length - 1]}`;
  }
  // A path starts at a drive, the home folder or a root, or ends in a file name; prose with a
  // slash in it ("and/or") is left whole.
  const path = /^([a-z]:[\\/]|~?[\\/]|\.{1,2}[\\/])/i.test(text) || /[\\/][^\\/]*\.\w{1,5}$/.test(text);
  if (!path) return text;
  const parts = text.split(/[\\/]/);
  const slash = text.includes("\\") ? "\\" : "/";
  return parts.length > 3 ? `…${slash}${parts.slice(-2).join(slash)}` : text;
}

export function stepDuration(startedAt: string | null, finishedAt: string | null): string | null {
  if (!startedAt || !finishedAt) return null;
  const seconds = (new Date(finishedAt).getTime() - new Date(startedAt).getTime()) / 1000;
  if (!Number.isFinite(seconds) || seconds < 0) return null;
  if (seconds < 10) return editText("s", { v1: seconds.toFixed(1) });
  if (seconds < 60) return editText("s", { v1: Math.round(seconds) });
  const whole = Math.round(seconds);
  return editText("mS", { v1: Math.floor(whole / 60), v2: whole % 60 });
}

export function countModelSteps(workflow: Workflow): number {
  return allSteps(workflow).filter((step) => step.kind === "llm" || step.kind === "agent").length;
}

function isPlainRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isScalarValue(value: unknown): boolean {
  return value === null || ["string", "number", "boolean"].includes(typeof value);
}

/** One line saying what a step produced. */
export function summarizeOutput(value: unknown): string {
  if (Array.isArray(value)) return editText("results", { count: value.length });
  if (isPlainRecord(value)) {
    if (typeof value.path === "string") return editText("saved", { v1: value.path });
    const scalars = Object.entries(value).filter(([, item]) => isScalarValue(item));
    if (scalars.length > 0 && scalars.length <= 2) {
      return scalars.map(([key, item]) => `${key} = ${formatValue(item)}`).join(" · ");
    }
    return editText("fields", { v1: Object.keys(value).length });
  }
  if (typeof value === "string") {
    const line = value.split("\n")[0];
    return line.length > 80 ? `${line.slice(0, 80)}…` : line;
  }
  return value === null || value === undefined ? "" : formatValue(value);
}

/** What an agent step's row says once it ends, before its result. */
export function agentUsage(activity: WorkflowAgentActivity | null | undefined): string | null {
  const calls = activity?.tool_calls;
  if (calls === undefined) return null;
  const used = calls === 0 ? editText("usedNoTools") : editText("toolCalls", { count: calls });
  // A sub-agent's calls are counted in the step's (decision 0051).
  const helpers = activity?.sub_agents ?? 0;
  return helpers ? editText("helpers", { used, count: helpers }) : used;
}

const TASK_LEVELS: TaskAutonomy[] = ["fixed", "self_healing", "proactive", "autonomous"];

// Mirrors workflow_spec/spec.py's step_autonomy.
function stepNeeds(step: WorkflowStep): TaskAutonomy {
  if (step.kind !== "agent") return "fixed";
  return step.autonomy === "full" ? "autonomous" : "proactive";
}

/** The lowest task autonomy that allows every step: what a workflow without the setting acts at
 * (workflow_spec/spec.py's needed_autonomy). */
export function neededAutonomy(workflow: Workflow): TaskAutonomy {
  const most = Math.max(0, ...allSteps(workflow).map((step) => TASK_LEVELS.indexOf(stepNeeds(step))));
  return TASK_LEVELS[most];
}
