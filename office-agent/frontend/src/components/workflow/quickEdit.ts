import { valuesText } from "../../lib/valuesCopy";
import { taskFieldsText } from "../../lib/taskFieldsCopy";
import { quickText } from "../../lib/quickCopy";
import { plainText } from "../../lib/plainCopy";
import { controlsText } from "../../lib/controlsCopy";
import type {
  CheckStep,
  Condition,
  Match,
  OnFailure,
  ParallelStep,
  RecoveringStep,
  Workflow,
  WorkflowInput,
  WorkflowStep,
} from "../../types/workflow";
import { failureFields, withFailure } from "./failureWords";
import { applyAskQuick, applyWaitQuick, askQuickFields, waitQuickFields } from "./pauseWords";
import { OP_WORDS, operandWords, plainElement, plainReference } from "./plainSteps";
import { splitTemplate, wholeReference } from "../../lib/workflowLabels";
import { mapWorkflow } from "../../lib/workflowTree";

// The simple view's quick edit: every fixed value a step holds, in plain words, and nothing that
// changes the workflow's shape (which steps there are, what feeds what, code, a model's fields).
// A value that comes from an earlier step or an input is shown, not edited: changing where it comes
// from is a change of shape.

type QuickFieldKind = "text" | "longtext" | "number" | "list" | "lock" | "shown" | "pick";

export interface QuickField {
  key: string;
  label: string;
  kind: QuickFieldKind;
  /** text, longtext and shown: a string; number: a number; list: strings; lock: a boolean;
   * pick: one of `options`' values. */
  value: string | number | string[] | boolean;
  hint?: string;
  options?: { value: string | number; label: string }[];
  /** A heading the field starts, for a group of fields. */
  section?: string;
}

const ARG_LABEL: Record<string, string> = {
  get url() { return quickText("webAddress"); },
  get path() { return quickText("fileLocation"); },
  get text() { return quickText("textItTypes"); },
  get values() { return quickText("optionItPicks"); },
  get query() { return quickText("whatItLooksFor"); },
  get content() { return quickText("whatItWrites"); },
  get to() { return quickText("sendTo"); },
  get subject() { return quickText("subject"); },
  get body() { return quickText("message"); },
  get filename() { return quickText("fileName"); },
  get sheet() { return quickText("sheet"); },
  get ref() { return quickText("onThePage"); },
};

// Arguments a person can't sensibly change without the page or the code in front of them.
const SHOWN_ARGS = new Set(["ref", "element", "script", "code", "description"]);

function words(name: string): string {
  const spaced = name.replace(/_/g, " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

/** A template as words: references named, the rest kept. */
function plainTemplate(text: string, inputs: WorkflowInput[]): string {
  return splitTemplate(text)
    .map((part) => ("ref" in part ? `[${plainReference(part.ref, inputs).replace(/[“”]/g, "")}]` : part.text))
    .join("");
}

function isFixed(value: unknown): boolean {
  if (typeof value === "number" || typeof value === "boolean") return true;
  if (Array.isArray(value)) return value.every((item) => typeof item === "string" && !item.includes("{{"));
  return typeof value === "string" && !value.includes("{{");
}

function argField(name: string, value: unknown, inputs: WorkflowInput[]): QuickField {
  const label = ARG_LABEL[name] ?? words(name);
  const key = `arg:${name}`;
  if (name === "ref") return { key, label, kind: "shown", value: plainElement(value, inputs) };
  if (SHOWN_ARGS.has(name) || !isFixed(value)) {
    const ref = wholeReference(value);
    const shown =
      ref !== null
        ? quickText("comesFrom", { v1: plainReference(ref, inputs) })
        : typeof value === "string"
          ? plainTemplate(value, inputs)
          : JSON.stringify(value);
    return { key, label, kind: "shown", value: shown };
  }
  if (typeof value === "number") return { key, label, kind: "number", value };
  if (Array.isArray(value)) return { key, label, kind: "list", value: value as string[] };
  if (typeof value === "boolean") return { key, label, kind: "shown", value: value ? valuesText("yes") : controlsText("no") };
  const text = String(value);
  return { key, label, kind: text.length > 80 || text.includes("\n") ? "longtext" : "text", value: text };
}

/** One field per condition whose right side is a fixed value; the rest of the sentence is its label. */
function conditionFields(
  prefix: string,
  conditions: Condition[],
  match: Match | undefined,
  inputs: WorkflowInput[],
): QuickField[] {
  return conditions.map((condition, index) => {
    const lead = index === 0 ? plainText("if890") : match === "any" ? quickText("orIf") : quickText("andIf");
    const sentence = `${lead} ${operandWords(condition.left, inputs)} ${OP_WORDS[condition.op]}`;
    const key = `${prefix}:${index}`;
    const right = condition.right;
    if (!right || !("value" in right)) {
      const rest = right ? ` ${operandWords(right, inputs)}` : "";
      return { key, label: controlsText("condition"), kind: "shown", value: sentence + rest };
    }
    if (typeof right.value === "number") return { key, label: sentence, kind: "number", value: right.value };
    return { key, label: sentence, kind: "text", value: String(right.value) };
  });
}

function lockField(irreversible: boolean): QuickField {
  return {
    key: "irreversible",
    label: taskFieldsText("canTBeUndone"),
    kind: "lock",
    value: irreversible,
    hint: irreversible
      ? quickText("aTestRunStopsBeforeThis")
      : quickText("markItIfItSendsSubmits"),
  };
}

/** A check's other way out (decision 0034): a run with nothing to do ends as done, quietly. */
function otherwiseField(step: CheckStep): QuickField {
  return {
    key: "otherwise",
    label: quickText("ifItDoesnTHold"),
    kind: "pick",
    value: step.otherwise ?? "fail",
    options: [
      { value: "fail", label: controlsText("stopTheRunItFailed") },
      { value: "end", label: controlsText("endTheRunQuietlyNothingTo") },
    ],
    hint: quickText("endingQuietlyWorksOutsideLoopsAnd"),
  };
}

/** A parallel step's lane names (decision 0036). */
function laneFields(step: ParallelStep): QuickField[] {
  return step.lanes.map((lane, index) => ({
    key: `lane:${index}`,
    label: valuesText("lane231", { v1: index + 1 }),
    kind: "text",
    value: lane.label,
  }));
}

/** What the quick edit shows for a step, title first. */
export function quickFields(step: WorkflowStep, inputs: WorkflowInput[]): QuickField[] {
  const fields: QuickField[] = [{ key: "title", label: valuesText("name"), kind: "text", value: step.title }];
  switch (step.kind) {
    case "tool":
      return [
        ...fields,
        ...Object.entries(step.args).map(([name, value]) => argField(name, value, inputs)),
        lockField(step.irreversible),
        ...failureFields(step),
      ];
    case "script":
      return [
        ...fields,
        ...Object.entries(step.inputs).map(([name, value]) => argField(name, value, inputs)),
        { key: "code", label: plainText("program"), kind: "shown", value: quickText("changedInTheFullEditor") },
        ...failureFields(step),
      ];
    case "llm":
      return [
        ...fields,
        { key: "prompt", label: quickText("whatItAsksTheAi"), kind: "longtext", value: step.prompt },
        ...failureFields(step),
      ];
    case "agent":
      return [
        ...fields,
        { key: "goal", label: quickText("whatItShouldDo"), kind: "longtext", value: step.goal },
        { key: "max_steps", label: quickText("mostTries"), kind: "number", value: step.max_steps, hint: quickText("aiCalls1To60") },
        { key: "sites", label: quickText("websitesItMayOpen"), kind: "list", value: step.sites },
        { key: "folders", label: controlsText("foldersItMayChange"), kind: "list", value: step.folders },
        lockField(step.irreversible),
        ...failureFields(step),
      ];
    case "check":
      return [...fields, ...conditionFields("cond", step.conditions, step.match, inputs), otherwiseField(step)];
    case "approval":
      return [
        ...fields,
        { key: "message", label: quickText("whatItAsksYou"), kind: "longtext", value: step.message },
        ...conditionFields("cond", step.when, step.match, inputs),
      ];
    case "ask":
      return [...fields, ...askQuickFields(step, inputs)];
    case "wait":
      return [...fields, ...waitQuickFields(step, inputs)];
    case "remember":
      return [...fields, { key: "value", label: quickText("whatItKeeps"), kind: "text", value: step.value }];
    case "run_task":
      return [
        ...fields,
        ...Object.entries(step.inputs).map(([name, value]) => argField(name, value, inputs)),
        ...failureFields(step),
      ];
    case "branch":
      return [...fields, ...conditionFields("cond", step.conditions, step.match, inputs)];
    case "choice":
      return [
        ...fields,
        ...step.cases.map(
          (c, index): QuickField => ({
            key: `case:${index}`,
            label: quickText("pathWhenIs", { v1: index + 1, v2: plainReference(step.value, inputs) }),
            kind: "text",
            value: c.is,
          }),
        ),
      ];
    case "parallel":
      return [...fields, ...laneFields(step), ...failureFields(step)];
    case "loop":
      return [
        ...fields,
        {
          key: "max_items",
          label: quickText("mostItems"),
          kind: "number",
          value: step.max_items,
          hint: quickText("1To200ALongerList"),
        },
        {
          key: "on_item_failure",
          label: controlsText("ifOneItemFails"),
          kind: "pick",
          value: step.on_item_failure ?? "stop",
          options: [
            { value: "stop", label: controlsText("stopTheRun") },
            { value: "skip", label: controlsText("skipThatItemAndGoOn") },
          ],
          hint: quickText("skippedItemsAreListedInThe"),
        },
        ...conditionFields("cond", step.until ?? [], step.match, inputs).map((field) => ({
          ...field,
          label: field.label.replace(/^(If|And if|Or if)/, (lead) => quickText("stopEarly", { v1: lead.toLowerCase() })),
        })),
      ];
  }
}

function setRight(conditions: Condition[], at: string, value: unknown): Condition[] {
  return conditions.map((c, i) => (i === Number(at) ? { ...c, right: { value } } : c));
}

/** `step` with one quick field changed. */
export function applyQuick(step: WorkflowStep, key: string, value: QuickField["value"]): WorkflowStep {
  const [head, rest] = key.split(/:(.*)/s);
  if (head === "title") return { ...step, title: String(value) };
  if (head === "irreversible" && (step.kind === "tool" || step.kind === "agent")) {
    // On only: unmarking a step that can't be undone is the full editor's, on purpose. Once
    // marked it is never tried again on its own.
    const marked = { ...step, irreversible: step.irreversible || value === true };
    return marked.irreversible ? withFailure(marked, { retries: 0 }) : marked;
  }
  if (head === "failure") return withFailure(step as RecoveringStep, { [rest]: value } as Partial<OnFailure>);
  switch (step.kind) {
    case "tool":
      return head === "arg" ? { ...step, args: { ...step.args, [rest]: value } } : step;
    case "script":
      return head === "arg" ? { ...step, inputs: { ...step.inputs, [rest]: value } } : step;
    case "llm":
      return head === "prompt" ? { ...step, prompt: String(value) } : step;
    case "agent":
      if (head === "goal") return { ...step, goal: String(value) };
      if (head === "max_steps") return { ...step, max_steps: Number(value) };
      if (head === "sites" || head === "folders") return { ...step, [head]: value as string[] };
      return step;
    case "check":
      if (head === "otherwise") return { ...step, otherwise: value === "end" ? "end" : "fail" };
      return head === "cond" ? { ...step, conditions: setRight(step.conditions, rest, value) } : step;
    case "branch":
      return head === "cond" ? { ...step, conditions: setRight(step.conditions, rest, value) } : step;
    case "approval":
      if (head === "message") return { ...step, message: String(value) };
      return head === "cond" ? { ...step, when: setRight(step.when, rest, value) } : step;
    case "ask":
      return applyAskQuick(step, key, value);
    case "wait":
      return applyWaitQuick(step, key, value);
    case "remember":
      return head === "value" ? { ...step, value: String(value) } : step;
    case "run_task":
      return head === "arg" ? { ...step, inputs: { ...step.inputs, [rest]: String(value) } } : step;
    case "choice":
      if (head !== "case") return step;
      return { ...step, cases: step.cases.map((c, i) => (i === Number(rest) ? { ...c, is: String(value) } : c)) };
    case "parallel":
      if (head !== "lane") return step;
      return { ...step, lanes: step.lanes.map((l, i) => (i === Number(rest) ? { ...l, label: String(value) } : l)) };
    case "loop":
      if (head === "cond") return { ...step, until: setRight(step.until ?? [], rest, value) };
      if (head === "on_item_failure") return { ...step, on_item_failure: value === "skip" ? "skip" : "stop" };
      return head === "max_items" ? { ...step, max_items: Number(value) } : step;
  }
}

/** The workflow with step `id` replaced. */
export function replaceStep(workflow: Workflow, id: string, next: WorkflowStep): Workflow {
  return mapWorkflow(workflow, (step) => (step.id === id ? next : step));
}
