import { valuesText } from "./valuesCopy";
import { quickText } from "./quickCopy";
import { editText } from "./editorCopy";
import type { ToolInfo } from "../types/settings";
import type { AgentStep, Condition, Operand, StepKind, Workflow, WorkflowStep } from "../types/workflow";
import { originalToolId, toolLabel } from "./toolLabels";
import { stepOutput } from "./workflowLabels";
import { allSteps, everyStep, listAt, mapWorkflow, placeSteps, withList, type ListRef } from "./workflowTree";

// Mirrors workflow_spec/spec.py's IDENTIFIER.
export const IDENTIFIER = /^[a-z][a-z0-9_]{0,39}$/;

// A workflow asks through an approval step instead (engine.py's
// UNAVAILABLE_TOOLS).
export const UNAVAILABLE_TOOLS = new Set(["AskUserQuestion", "CreateScheduledTask"]);

export function toIdentifier(text: string, fallback: string): string {
  const slug = text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .replace(/^[^a-z]+/, "")
    .slice(0, 32);
  return slug || fallback;
}

// Every name anywhere, scoped or not -- a new name clashing with none of
// them is always accepted.
function takenNames(workflow: Workflow): Set<string> {
  const names = new Set(workflow.inputs.map((input) => input.name));
  for (const step of allSteps(workflow)) {
    const output = stepOutput(step);
    if (output) names.add(output);
    if (step.kind === "loop") names.add(step.item);
  }
  return names;
}

function unique(base: string, taken: Set<string>): string {
  if (!taken.has(base)) return base;
  for (let n = 2; ; n++) {
    const candidate = `${base.slice(0, 36)}_${n}`;
    if (!taken.has(candidate)) return candidate;
  }
}

export function uniqueStepId(workflow: Workflow, base: string): string {
  return unique(toIdentifier(base, "step"), new Set(allSteps(workflow).map((step) => step.id)));
}

export function uniqueValueName(workflow: Workflow, base: string): string {
  return unique(toIdentifier(base, "result"), takenNames(workflow));
}

const NEW_TITLE: Record<StepKind, string> = {
  get tool() { return quickText("newToolStep"); },
  get script() { return quickText("newScript"); },
  get llm() { return quickText("askTheModel"); },
  get agent() { return quickText("letAnAgentDoIt"); },
  get check() { return quickText("checkTheValues"); },
  get approval() { return quickText("reviewBeforeContinuing"); },
  get ask() { return editText("askYou"); },
  get wait() { return valuesText("wait"); },
  get remember() { return quickText("rememberForTheNextRun"); },
  get run_task() { return quickText("runAnotherTask"); },
  get branch() { return quickText("decideWhichWayToGo"); },
  get choice() { return quickText("pickAPathByAValue"); },
  get parallel() { return quickText("doTheseAtTheSameTime"); },
  get loop() { return quickText("repeatForEachItem"); },
};

const SCRIPT_TEMPLATE = `import json

# Values listed under "Reads" arrive in the inputs dict.
result = {}

print(json.dumps(result))`;

/** What a new bounded agent step may call to begin with: reading in its workspace is what it
 * does first, and without these a run stops to ask before it looks at a file. */
export const READ_TOOLS = ["Glob", "FileInfo", "Read"];

function newAgentStep(id: string, title: string, saveAs: string): AgentStep {
  const limits = { tools: [...READ_TOOLS], folders: [], sites: [], fields: [], max_steps: 20, model: null };
  return {
    kind: "agent",
    id,
    title,
    autonomy: "bounded",
    goal: "",
    ...limits,
    save_as: saveAs,
    trusted_input: false,
    irreversible: false,
  };
}

/** `available`: the names readable where the step goes, to start its
 * condition or list on something real. */
export function newStep(kind: StepKind, workflow: Workflow, available: string[], tool?: ToolInfo): WorkflowStep {
  const title = tool ? toolLabel(tool.name) : NEW_TITLE[kind];
  const id = uniqueStepId(workflow, tool ? tool.name : kind);
  const saveAs = uniqueValueName(workflow, tool ? `${tool.name}_result` : "result");
  const plain = available.filter((name) => !name.includes("."));
  const firstValue = plain[plain.length - 1];
  switch (kind) {
    case "tool": {
      const args: Record<string, unknown> = {};
      for (const param of tool?.params ?? []) {
        if (param.required) args[param.name] = param.type === "boolean" ? false : "";
      }
      // Only a read's result is usually worth keeping; a write's is a receipt.
      const keepsResult = tool?.risk_category === "READ";
      // A browser click may only open a menu; a send through a connector can't be recalled.
      const irreversible = tool?.risk_category === "EXTERNAL" && !originalToolId(tool.name).startsWith("browser_");
      return { kind, id, title, tool: tool?.name ?? "", args, save_as: keepsResult ? saveAs : null, irreversible };
    }
    case "script":
      return { kind, id, title, code: SCRIPT_TEMPLATE, inputs: {}, save_as: saveAs };
    case "llm":
      return {
        kind,
        id,
        title,
        prompt: "",
        fields: [{ name: "answer", type: "text", description: "" }],
        model: null,
        save_as: saveAs,
      };
    case "agent":
      return newAgentStep(id, title, saveAs);
    case "check":
      return {
        kind,
        id,
        title,
        conditions: [{ left: firstValue ? { ref: firstValue } : { value: "" }, op: "not_empty", right: null }],
      };
    case "approval":
      return { kind, id, title, message: quickText("checkTheResultsSoFarBefore"), when: [] };
    case "ask":
      return {
        kind,
        id,
        title,
        message: "",
        fields: [{ name: "answer", label: quickText("answer"), type: "text" }],
        save_as: uniqueValueName(workflow, "answers"),
        timeout_hours: null,
      };
    case "wait":
      return { kind, id, title, until: "duration", minutes: 10 };
    case "remember":
      return { kind, id, title, name: workflow.memory?.[0]?.name ?? "", value: firstValue ? `{{${firstValue}}}` : "" };
    case "run_task":
      return { kind, id, title, task: "", inputs: {}, save_as: uniqueValueName(workflow, "task_result") };
    case "branch":
      return {
        kind,
        id,
        title,
        conditions: [{ left: firstValue ? { ref: firstValue } : { value: "" }, op: "not_empty", right: null }],
        match: "all",
        then: [],
        otherwise: [],
      };
    case "choice":
      return { kind, id, title, value: firstValue ?? "", cases: [{ is: "", steps: [] }], otherwise: [] };
    case "parallel":
      return { kind, id, title, lanes: [1, 2].map((n) => ({ label: valuesText("lane231", { v1: n }), steps: [] })) };
    case "loop":
      return {
        kind,
        id,
        title,
        over: firstValue ?? "",
        item: uniqueValueName(workflow, "item"),
        steps: [],
        collect: null,
        save_as: null,
        max_items: 50,
        until: [],
        match: "all",
      };
  }
}

/** Version 1 can't hold an agent step; the server refuses one there. */
export function versionFor(step: WorkflowStep, workflow: Workflow): Workflow {
  return step.kind === "agent" && workflow.version < 2 ? { ...workflow, version: 2 } : workflow;
}

/** Swaps a step with its neighbour in the same list. */
export function moveStep(workflow: Workflow, list: ListRef, index: number, delta: -1 | 1): Workflow {
  const steps = [...listAt(workflow, list)];
  const target = index + delta;
  if (target < 0 || target >= steps.length) return workflow;
  [steps[index], steps[target]] = [steps[target], steps[index]];
  return withList(workflow, list, steps);
}

// -- Renaming a value everywhere it's read ----------------------------------

function renameRoot(reference: string, from: string, to: string): string {
  if (reference === from) return to;
  return reference.startsWith(`${from}.`) ? `${to}${reference.slice(from.length)}` : reference;
}

function renameInText(text: string, from: string, to: string): string {
  return text.replace(/\{\{\s*([a-z][a-z0-9_]*(?:\.[A-Za-z0-9_]+)*)\s*\}\}/g, (whole, reference: string) =>
    renameRoot(reference, from, to) === reference ? whole : `{{${renameRoot(reference, from, to)}}}`,
  );
}

function renameInValue(value: unknown, from: string, to: string): unknown {
  if (typeof value === "string") return renameInText(value, from, to);
  if (Array.isArray(value)) return value.map((item) => renameInValue(item, from, to));
  if (value !== null && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, renameInValue(v, from, to)]));
  }
  return value;
}

function renameOperand(operand: Operand, from: string, to: string): Operand {
  if ("ref" in operand) return { ref: renameRoot(operand.ref, from, to) };
  if ("count" in operand) return { count: renameRoot(operand.count, from, to) };
  return operand;
}

function renameCondition(condition: Condition, from: string, to: string): Condition {
  return {
    ...condition,
    left: renameOperand(condition.left, from, to),
    right: condition.right ? renameOperand(condition.right, from, to) : condition.right,
  };
}

function renameInStep(step: WorkflowStep, from: string, to: string): WorkflowStep {
  switch (step.kind) {
    case "tool":
      return { ...step, args: renameInValue(step.args, from, to) as Record<string, unknown> };
    case "script":
      return { ...step, inputs: renameInValue(step.inputs, from, to) as Record<string, unknown> };
    case "run_task":
      return { ...step, inputs: renameInValue(step.inputs, from, to) as Record<string, string> };
    case "llm":
      return { ...step, prompt: renameInText(step.prompt, from, to) };
    case "agent":
      return { ...step, goal: renameInText(step.goal, from, to) };
    case "check":
      return { ...step, conditions: step.conditions.map((c) => renameCondition(c, from, to)) };
    case "approval":
      return {
        ...step,
        message: renameInText(step.message, from, to),
        when: step.when.map((c) => renameCondition(c, from, to)),
      };
    case "ask":
      return {
        ...step,
        message: renameInText(step.message, from, to),
        fields: step.fields.map((f) => (f.items ? { ...f, items: renameRoot(f.items, from, to) } : f)),
      };
    case "wait":
      return {
        ...step,
        path: step.path ? renameInText(step.path, from, to) : step.path,
        on: step.on ? renameInText(step.on, from, to) : step.on,
      };
    case "remember": {
      // A memory value renamed: its remember steps keep it under the new name.
      const name = from === `memory.${step.name}` ? to.slice("memory.".length) : step.name;
      return { ...step, name, value: renameInText(step.value, from, to) };
    }
    case "branch":
      return { ...step, conditions: step.conditions.map((c) => renameCondition(c, from, to)) };
    case "choice":
      return { ...step, value: renameRoot(step.value, from, to) };
    case "parallel":
      return step;
    case "loop":
      return {
        ...step,
        over: renameRoot(step.over, from, to),
        collect: step.collect ? renameRoot(step.collect, from, to) : null,
        until: (step.until ?? []).map((c) => renameCondition(c, from, to)),
      };
  }
}

/** Every read of `from` in the steps after `afterStepId` (in document
 * order, nested steps included; null for all of them) now reads `to`, so
 * renaming a result, an input or a loop's item doesn't break the steps
 * that use it. */
export function renameValue(workflow: Workflow, from: string, to: string, afterStepId: string | null): Workflow {
  if (from === to) return workflow;
  const placed = placeSteps(everyStep(workflow));
  const after = placed.find((p) => p.step.id === afterStepId)?.number ?? 0;
  const later = new Set(placed.filter((p) => p.number > after).map((p) => p.step.id));
  return mapWorkflow(workflow, (step) => (later.has(step.id) ? renameInStep(step, from, to) : step));
}

export const EMPTY_WORKFLOW: Workflow = { version: 1, inputs: [], steps: [] };
