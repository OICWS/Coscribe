import { plainText } from "../../lib/plainCopy";
import type {
  AskStep,
  CheckOp,
  Condition,
  Match,
  MemoryEntry,
  Operand,
  WaitStep,
  WorkflowInput,
  WorkflowStep,
} from "../../types/workflow";
import { originalToolId, toolLabel } from "../../lib/toolLabels";
import { shortPlace, splitTemplate, wholeReference } from "../../lib/workflowLabels";

// The simple view says what a step does in words a person would use: no tool names, no variable
// names, no code. Where a value comes from an earlier step it reads "the claim's name"; where it
// comes from an input, the input's label.

const FIELD_CHARS = 32;

function words(name: string): string {
  return name.replace(/_/g, " ");
}

/** What a task remembers and when its run started (decision 0034), in words. */
function memoryWords(head: string, rest: string[]): string | null {
  if (head === "memory" && rest.length === 1) return plainText("theRemembered", { v1: words(rest[0]) });
  if (head === "run" && rest[0] === "started_at") return plainText("whenThisRunStarted");
  if (head === "run" && rest[0] === "date") return plainText("thisRunSDay");
  return null;
}

/** "claim.employee_id" -> "the claim's employee id"; an input -> its label. */
export function plainReference(ref: string, inputs: WorkflowInput[]): string {
  const [head, ...rest] = ref.split(".");
  const input = inputs.find((i) => i.name === head);
  const own = input ? null : memoryWords(head, rest);
  if (own) return own;
  const base = input ? input.label || words(head) : plainText("the", { v1: words(head) });
  if (rest.length === 0) return input ? `“${base}”` : base;
  return plainText(base.endsWith("s") ? "possessiveS" : "possessive", { base, field: rest.map(words).join(" ") });
}

/** A value as words: a reference is named, plain text is quoted. */
function plainValue(value: unknown, inputs: WorkflowInput[]): string {
  if (typeof value !== "string") return plainText("aValue");
  const ref = wholeReference(value);
  if (ref) return plainReference(ref, inputs);
  // Inside quoted text a reference is a placeholder, so it takes brackets rather than more quotes.
  const text = splitTemplate(value)
    .map((part) => ("ref" in part ? `[${plainReference(part.ref, inputs).replace(/[“”]/g, "")}]` : part.text))
    .join("")
    .trim();
  const shown = shortPlace(text);
  return shown.length > FIELD_CHARS ? `“${shown.slice(0, FIELD_CHARS)}…”` : `“${shown}”`;
}

export const OP_WORDS: Record<CheckOp, string> = {
  get eq() { return plainText("eq"); },
  get ne() { return plainText("isnT"); },
  get gt() { return plainText("isMoreThan"); },
  get ge() { return plainText("isAtLeast"); },
  get lt() { return plainText("isLessThan"); },
  get le() { return plainText("isAtMost"); },
  get contains() { return plainText("contains"); },
  get not_contains() { return plainText("doesnTContain"); },
  get starts_with() { return plainText("startsWith"); },
  get ends_with() { return plainText("endsWith"); },
  get not_empty() { return plainText("isnTEmpty"); },
  get empty() { return plainText("isEmpty"); },
  get before() { return plainText("isBefore"); },
  get after() { return plainText("isAfter"); },
};

export function operandWords(operand: Operand, inputs: WorkflowInput[]): string {
  if ("ref" in operand) return plainReference(operand.ref, inputs);
  if ("count" in operand) return plainText("theNumberOf", { v1: plainReference(operand.count, inputs) });
  return JSON.stringify(operand.value);
}

/** "the order’s total is more than 100 and …", or null when there is nothing to say. */
export function plainConditions(
  conditions: Condition[],
  match: Match | undefined,
  inputs: WorkflowInput[],
): string | null {
  const said = conditions.map((condition) => {
    const right = condition.right ? ` ${operandWords(condition.right, inputs)}` : "";
    return `${operandWords(condition.left, inputs)} ${OP_WORDS[condition.op]}${right}`;
  });
  if (said.length === 0) return null;
  return said.join(match === "any" ? plainText("or") : plainText("and"));
}

const ROLE_WORD: Record<string, string> = {
  get textbox() { return plainText("textbox"); },
  get button() { return plainText("button"); },
  get combobox() { return plainText("combobox"); },
  get listbox() { return plainText("listbox"); },
  get checkbox() { return plainText("checkbox"); },
  get radio() { return plainText("radio"); },
  get link() { return plainText("link"); },
};

/** `button "Submit claim"` -> The “Submit claim” button: what a step acts on, as a person names it. */
export function plainElement(ref: unknown, inputs: WorkflowInput[]): string {
  const role = typeof ref === "string" ? (/^(\w+)/.exec(ref)?.[1] ?? "") : "";
  const name = fieldName(ref, inputs);
  return ROLE_WORD[role] ? plainText("the805", { v1: name, v2: ROLE_WORD[role] }) : name;
}

/** `textbox "Full name"` -> “Full name”: the name a person sees on the page. */
function fieldName(ref: unknown, inputs: WorkflowInput[]): string {
  if (typeof ref !== "string") return plainText("aField");
  let quoted = /"(.*)"/.exec(ref)?.[1];
  if (!quoted) return plainText("aField");
  // A dropdown's name on the page runs its label into its options: keep the label.
  if (/^(combobox|listbox)\b/.test(ref)) quoted = quoted.split(/(?:Choose|Select)\W/)[0].trim() || quoted;
  return plainValue(quoted, inputs);
}

function site(url: unknown): string {
  if (typeof url !== "string") return plainText("aWebPage");
  try {
    // A value filled in per run says nothing about where it goes; the site and the page do.
    const parsed = new URL(url.replace(/\{\{[^}]*\}\}/g, "per-run-value"));
    if (url.includes("{{") && parsed.pathname.includes("per-run-value")) return parsed.host;
    return shortPlace(`${parsed.origin}${parsed.pathname}`);
  } catch {
    return plainText("aWebPage");
  }
}

function count(n: number, noun: "page" | "field" | "thing"): string {
  return plainText(noun, { count: n });
}

function pages(n: number): string {
  return count(n, "page");
}

function tabsSentence(args: Record<string, unknown>): string | null {
  if (args.action === "new") return plainText("opensInANewTab", { v1: args.url ? site(args.url) : plainText("blankPage") });
  if (args.action === "close") return Array.isArray(args.tab_ids) ? plainText("closes", { v1: pages(args.tab_ids.length) }) : plainText("closesAPage");
  if (args.action !== "close_all") return null;
  const keep = Array.isArray(args.keep) ? args.keep : [];
  if (!keep.length) return plainText("closesItsBrowserPages");
  return keep.length === 1 && keep[0] === "current"
    ? plainText("closesItsBrowserPagesExceptThe")
    : plainText("closesItsBrowserPagesExcept", { v1: pages(keep.length) });
}

function toolSentence(tool: string, args: Record<string, unknown>, inputs: WorkflowInput[]): string {
  const value = (key: string) => plainValue(args[key], inputs);
  switch (tool) {
    case "OpenPage":
      return plainText("opens", { v1: site(args.url) });
    case "Type":
      return plainText("typesInto", { v1: value("text"), v2: fieldName(args.ref, inputs) });
    case "Click":
      return plainText("clicks", { v1: fieldName(args.ref, inputs) });
    case "SelectOption": {
      const picked = Array.isArray(args.values) ? args.values[0] : args.values;
      return plainText("picksIn", { v1: plainValue(picked, inputs), v2: fieldName(args.ref, inputs) });
    }
    case "WaitForPage":
      if (Array.isArray(args.any_of)) return plainText("waitsForThePageToShow", { v1: args.any_of.map((t) => plainValue(t, inputs)).join(plainText("or")) });
      return plainText("waitsForThePageToShow", { v1: value("text") });
    case "FillForm":
      return Array.isArray(args.fields) ? plainText("fillsIn", { v1: count(args.fields.length, "field") }) : toolLabel(tool);
    case "Drag":
      return args.target ? plainText("dragsOnto", { v1: fieldName(args.ref, inputs), v2: fieldName(args.target, inputs) }) : plainText("drags", { v1: fieldName(args.ref, inputs) });
    case "Copy":
      return args.ref ? plainText("copies", { v1: fieldName(args.ref, inputs) }) : plainText("copiesTheSelectedText");
    case "Paste":
      return plainText("pastesInto", { v1: fieldName(args.ref, inputs) });
    case "PageSteps":
      return Array.isArray(args.steps) ? plainText("doesOnThePage", { v1: count(args.steps.length, "thing") }) : toolLabel(tool);
    case "SaveTable": {
      const across = args.next_page || args.scroll ? plainText("acrossItsPages") : "";
      return args.path ? plainText("savesTheTableTo", { v1: across, v2: value("path") }) : plainText("readsTheTable", { v1: across });
    }
    case "ReadPageText":
      return args.near ? plainText("readsOnThePage", { v1: value("near") }) : plainText("readsThePageSText");
    case "ClickAt":
      return plainText("clicksAPointOnThePage");
    case "Screenshot":
      return plainText("looksAtThePage");
    case "SavePageAsPdf":
      return plainText("savesThePageAs", { v1: value("path") });
    case "RunPageScript":
      return plainText("worksWithThePageDirectly");
    case "Tabs":
      return tabsSentence(args) ?? toolLabel(tool);
    case "ReadPage":
      return Array.isArray(args.tab_ids) ? plainText("readsAtOnce", { v1: pages(args.tab_ids.length) }) : toolLabel(tool);
    case "Read":
      return plainText("reads", { v1: value("path") });
    case "Write":
      return plainText("saves", { v1: value("path") });
    case "Glob":
      return plainText("listsTheFilesIn", { v1: value("path") });
    default:
      return toolLabel(tool);
  }
}

export function listWords(items: string[]): string {
  if (items.length <= 1) return items.join("");
  return plainText("and862", { v1: items.slice(0, -1).join(", "), v2: items[items.length - 1] });
}

function askSentence(step: AskStep): string {
  const named = step.fields.map((f) => `“${f.label || words(f.name)}”`);
  const shown = named.length > 3 ? [...named.slice(0, 2), plainText("more", { v1: named.length - 2 })] : named;
  const then = step.on_timeout === "defaults" ? plainText("goesOnWithTheDefaults") : plainText("theRunStops");
  const timeout = step.timeout_hours ? plainText("ifNoOneAnswersIn", { v1: duration(Math.round(step.timeout_hours * 60)), v2: then }) : "";
  return plainText("asksYouFor", { v1: listWords(shown), v2: timeout });
}

/** "Waits 10 minutes", "Waits until 17:00", "Waits for “done.xlsx” to appear". */
function waitSentence(step: WaitStep, inputs: WorkflowInput[]): string {
  if (step.until === "duration") return plainText("waits", { v1: duration(step.minutes ?? 0) });
  if (step.until === "time") {
    const day = step.on ? plainText("on", { v1: plainDay(step.on, inputs) }) : "";
    return plainText("waitsUntil", { v1: step.at ?? plainText("timeOfDay"), v2: day });
  }
  return plainText("waitsUpToFor", { v1: duration(step.max_minutes ?? 1440), v2: plainValue(step.path ?? "", inputs) });
}

const DAY_WORDS: Record<string, string> = {
  get today() { return plainText("today"); },
  get yesterday() { return plainText("yesterday"); },
  get week_start() { return plainText("mondayThisWeek"); },
  get month_start() { return plainText("the1StOfThisMonth"); },
};

function plainDay(on: string, inputs: WorkflowInput[]): string {
  return DAY_WORDS[on] ?? plainValue(on.includes("{{") || /^\d/.test(on) ? on : `{{${on}}}`, inputs);
}

/** 90 -> "1 hour 30 minutes", 2880 -> "2 days". */
export function duration(minutes: number): string {
  const plural = (count: number, unit: "day" | "hour" | "minute") => plainText(unit, { count });
  if (minutes >= 1440 && minutes % 1440 === 0) return plural(minutes / 1440, "day");
  if (minutes >= 60) {
    const rest = minutes % 60;
    return rest ? `${plural(Math.floor(minutes / 60), "hour")} ${plural(rest, "minute")}` : plural(minutes / 60, "hour");
  }
  return plural(minutes, "minute");
}

/** One sentence on what a step does, or null when its title already says all there is.
 * `taskNames`: the saved tasks by id, for a step that runs one (decision 0035). */
export function plainDetail(
  step: WorkflowStep,
  inputs: WorkflowInput[],
  memory: MemoryEntry[] = [],
  taskNames: Map<string, string> = new Map(),
): string | null {
  switch (step.kind) {
    case "tool":
      return toolSentence(step.tool, step.args, inputs);
    case "script":
      return plainText("runsASmallProgramOnThis");
    case "llm":
      return plainText("aiReadsWhatCameBeforeAnd");
    case "agent":
      return step.autonomy === "bounded"
        ? plainText("aiWorksItOutWithThe")
        : plainText("aiWorksItOutItsOwn");
    case "check":
      return step.otherwise === "end" ? plainText("endsTheRunQuietlyIfThis") : plainText("stopsTheRunIfThisIsn");
    case "approval":
      return plainText("waitsForYourOkBeforeGoing");
    case "ask":
      return askSentence(step);
    case "wait":
      return waitSentence(step, inputs);
    case "remember": {
      const label = memory.find((entry) => entry.name === step.name)?.label;
      return plainText("keepsForTheNextRun", { v1: label || words(step.name) });
    }
    case "run_task": {
      const name = taskNames.get(step.task);
      return name ? plainText("runsYourTaskAndWaits", { v1: name }) : plainText("runsAnotherOfYourTasks");
    }
    case "branch":
    case "loop":
      return null;
    case "choice":
      return plainText("goesOneWayBy", { v1: plainReference(step.value, inputs) });
    case "parallel":
      return plainText("doesThingsAtTheSame", { v1: step.lanes.length });
  }
}

/** What kind of thing a step is, in a word or two. */
export function plainKind(step: WorkflowStep): string {
  switch (step.kind) {
    case "tool":
      if (originalToolId(step.tool).startsWith("browser_")) return plainText("website");
      if (/(file|xlsx|docx|pptx|pdf)/.test(originalToolId(step.tool))) return plainText("file");
      return plainText("action");
    case "script":
      return plainText("program");
    case "llm":
    case "agent":
      return plainText("ai");
    case "check":
      return plainText("check");
    case "approval":
      return plainText("yourOk");
    case "ask":
      return plainText("yourAnswer");
    case "wait":
      return plainText("wait");
    case "remember":
      return plainText("memory");
    case "run_task":
      return plainText("task");
    case "branch":
      return plainText("if890");
    case "choice":
      return plainText("paths");
    case "parallel":
      return plainText("atOnce");
    case "loop":
      return plainText("repeat");
  }
}
