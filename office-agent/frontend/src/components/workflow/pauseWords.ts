import { valuesText } from "../../lib/valuesCopy";
import { taskFieldsText } from "../../lib/taskFieldsCopy";
import { quickText } from "../../lib/quickCopy";
import { controlsText } from "../../lib/controlsCopy";
import { formatDate } from "../../lib/i18n";
import type { AskField, AskStep, WaitStep, WorkflowInput } from "../../types/workflow";
import { INPUT_TYPE_LABEL } from "./inputKinds";
import { duration, plainReference } from "./plainSteps";
import type { QuickField } from "./quickEdit";
import { splitTemplate, wholeReference } from "../../lib/workflowLabels";

// Words and quick-edit fields for the steps that pause a run (decision 0033): one that asks you
// for values, and one that waits for a time or a file.

/** How long an ask step waits for you, and what then: "waits until you answer". */
export function askTimeoutWords(step: AskStep): string {
  if (step.timeout_hours == null) return quickText("waitsUntilYouAnswer");
  const after = quickText("after", { v1: duration(Math.round(step.timeout_hours * 60)) });
  return quickText(step.on_timeout === "defaults" ? "defaultsAfter" : "stopAfter", { after });
}

/** Whether every value it needs has a default, so it can go on without you. */
export function hasEveryDefault(step: AskStep): boolean {
  return step.fields.every((f) => f.required === false || (f.default != null && f.default !== ""));
}

export const TIMEOUTS = [
  { value: 0, get label() { return quickText("untilYouAnswer"); } },
  { value: 1, get label() { return quickText("1Hour"); } },
  { value: 4, get label() { return quickText("4Hours"); } },
  { value: 24, get label() { return quickText("1Day"); } },
  { value: 72, get label() { return quickText("3Days"); } },
  { value: 168, get label() { return quickText("1Week"); } },
];

export function fieldTypeLabels(): Record<AskField["type"], string> {
  return { ...INPUT_TYPE_LABEL, pick: quickText("pickFromAList") };
}

function askFieldQuick(field: AskField, index: number, inputs: WorkflowInput[]): QuickField[] {
  const section = quickText("asksFor", { v1: field.label || field.name });
  const label: QuickField = { key: `field:${index}:label`, label: quickText("whatItSCalled"), kind: "text", value: field.label, section };
  if (field.type === "choice") {
    return [label, { key: `field:${index}:options`, label: quickText("options"), kind: "list", value: field.options ?? [] }];
  }
  if (field.type === "pick") {
    const from = field.items ? plainReference(field.items, inputs) : quickText("aList");
    return [label, { key: `field:${index}:items`, label: quickText("pickedFrom"), kind: "shown", value: quickText("itemsOf", { v1: from }) }];
  }
  return [label, { key: `field:${index}:type`, label: valuesText("kind"), kind: "shown", value: fieldTypeLabels()[field.type] }];
}

export function askQuickFields(step: AskStep, inputs: WorkflowInput[]): QuickField[] {
  const hours = step.timeout_hours ?? 0;
  const options = TIMEOUTS.some((t) => t.value === hours) ? TIMEOUTS : [...TIMEOUTS, { value: hours, label: quickText("hours", { v1: hours }) }];
  const timeout: QuickField[] = [
    { key: "timeout_hours", label: quickText("howLongItWaitsForYou"), kind: "pick", value: hours, options, section: quickText("ifNoOneAnswers") },
  ];
  if (hours > 0) {
    const defaults = hasEveryDefault(step);
    timeout.push({
      key: "on_timeout",
      label: controlsText("then"),
      kind: "pick",
      value: step.on_timeout ?? "fail",
      options: [
        { value: "fail", label: controlsText("stopTheRun") },
        ...(defaults ? [{ value: "defaults", label: valuesText("goOnWithTheDefaults") }] : []),
      ],
      hint: defaults ? undefined : quickText("goingOnNeedsADefaultFor"),
    });
  }
  return [
    { key: "message", label: quickText("whatItAsksYou"), kind: "longtext", value: step.message },
    ...step.fields.flatMap((field, index) => askFieldQuick(field, index, inputs)),
    ...timeout,
  ];
}

export function applyAskQuick(step: AskStep, key: string, value: QuickField["value"]): AskStep {
  const [head, rest] = key.split(/:(.*)/s);
  if (head === "message") return { ...step, message: String(value) };
  if (head === "timeout_hours") {
    const hours = Number(value);
    return hours > 0 ? { ...step, timeout_hours: hours } : { ...step, timeout_hours: null, on_timeout: "fail" };
  }
  if (head === "on_timeout") return { ...step, on_timeout: value === "defaults" ? "defaults" : "fail" };
  if (head !== "field") return step;
  const [at, part] = rest.split(":");
  const fields = step.fields.map((f, i) => {
    if (i !== Number(at)) return f;
    if (part === "label") return { ...f, label: String(value) };
    return part === "options" ? { ...f, options: value as string[] } : f;
  });
  return { ...step, fields };
}

const DAYS = [
  { value: "", get label() { return quickText("theNextTimeItComes"); } },
  { value: "today", get label() { return taskFieldsText("today"); } },
  { value: "week_start", get label() { return taskFieldsText("week_start"); } },
  { value: "month_start", get label() { return quickText("the1StOfThisMonth"); } },
];

/** A template as words: "bank/[Month].csv". */
function templateWords(text: string, inputs: WorkflowInput[]): string {
  return splitTemplate(text)
    .map((part) => ("ref" in part ? `[${plainReference(part.ref, inputs).replace(/[“”]/g, "")}]` : part.text))
    .join("");
}

export function waitQuickFields(step: WaitStep, inputs: WorkflowInput[]): QuickField[] {
  if (step.until === "duration") {
    return [{ key: "minutes", label: quickText("howLongInMinutes"), kind: "number", value: step.minutes ?? 10, hint: quickText("atMostAWeek", { v1: duration(step.minutes ?? 10) }) }];
  }
  if (step.until === "time") {
    const on = step.on ?? "";
    const fixed = DAYS.some((d) => d.value === on);
    return [
      { key: "at", label: valuesText("time"), kind: "text", value: step.at ?? "", hint: quickText("like1700") },
      fixed
        ? { key: "on", label: valuesText("on"), kind: "pick", value: on, options: DAYS }
        : { key: "on", label: valuesText("on"), kind: "shown", value: wholeReference(on) ? plainReference(wholeReference(on) ?? "", inputs) : on },
    ];
  }
  const path = step.path ?? "";
  return [
    path.includes("{{")
      ? { key: "path", label: valuesText("file"), kind: "shown", value: templateWords(path, inputs) }
      : { key: "path", label: valuesText("file"), kind: "text", value: path },
    { key: "max_hours", label: quickText("longestWaitInHours"), kind: "number", value: (step.max_minutes ?? 1440) / 60, hint: quickText("atMostAWeek761") },
    {
      key: "if_missing",
      label: valuesText("ifItDoesnTCome"),
      kind: "pick",
      value: step.if_missing ?? "fail",
      options: [
        { value: "fail", label: controlsText("stopTheRun") },
        { value: "continue", label: valuesText("goOnWithoutIt") },
      ],
    },
  ];
}

export function applyWaitQuick(step: WaitStep, key: string, value: QuickField["value"]): WaitStep {
  switch (key) {
    case "minutes":
      return { ...step, minutes: Math.max(1, Math.min(10080, Math.round(Number(value)))) };
    case "max_hours":
      return { ...step, max_minutes: Math.max(1, Math.min(10080, Math.round(Number(value) * 60))) };
    case "at":
    case "path":
      return { ...step, [key]: String(value) };
    case "on":
      return { ...step, on: value ? String(value) : null };
    case "if_missing":
      return { ...step, if_missing: value === "continue" ? "continue" : "fail" };
    default:
      return step;
  }
}

/** When a pause ends, as a person says it: "today at 17:00", "tomorrow at 09:00", "Tue 4 Nov at 09:00". */
export function untilWords(iso: string, now: Date = new Date()): string {
  const when = new Date(iso);
  if (Number.isNaN(when.getTime())) return iso;
  const time = formatDate(when, { hourCycle: "h23", hour: "2-digit", minute: "2-digit" });
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((day(when) - day(now)) / 86_400_000);
  if (days === 0) return quickText("todayAt", { v1: time });
  if (days === 1) return quickText("tomorrowAt", { v1: time });
  const date = formatDate(when, { weekday: "short", day: "numeric", month: "short" });
  return quickText("at", { v1: date, v2: time });
}

function answerWords(value: unknown): string {
  if (Array.isArray(value)) return quickText("picked", { v1: value.length });
  if (value === true) return controlsText("literalYes");
  if (value === false) return controlsText("literalNo");
  return value === null || value === undefined || value === "" ? quickText("blank") : String(value);
}

/** A finished ask step's row: what was answered, the first two values. */
export function answeredWords(step: AskStep, output: unknown, note: string | null | undefined): string {
  const values = typeof output === "object" && output !== null ? (output as Record<string, unknown>) : {};
  const shown = step.fields.slice(0, 2).map((f) => quickText("text768", { v1: f.label || f.name, v2: answerWords(values[f.name]) }));
  return [note || quickText("answered"), ...shown].join(" · ");
}

/** A finished wait step's row. */
export function waitedWords(step: WaitStep, output: unknown): string {
  if (step.until === "duration") return quickText("waited", { v1: duration(step.minutes ?? 0) });
  if (step.until === "time") return quickText("waitedUntil", { v1: step.at ?? quickText("untilTime") });
  const found = typeof output === "object" && output !== null && (output as { found?: unknown }).found === true;
  return found ? quickText("theFileCame") : quickText("theFileDidnTComeWent");
}
