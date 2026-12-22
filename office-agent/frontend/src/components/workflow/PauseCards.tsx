import { valuesText } from "../../lib/valuesCopy";
import { useState } from "react";
import { primaryButton, secondaryButton } from "../../lib/formStyles";
import { untilWords } from "./pauseWords";
import type { WorkflowAskField, WorkflowPause } from "../../types/wire.gen";
import type { StepRecord } from "../../types/workflow";
import { InputValueControl } from "./InputValueControl";
import { Checkbox } from "../Checkbox";

// What a run shows at a step that paused it (decision 0033): the values an ask step waits for, or
// what a wait step waits for, with a way to go on early.

export type AnswerValues = Record<string, unknown>;

/** What the person sent for each value: a pick's items by their place in the list. */
function startingValues(fields: WorkflowAskField[]): AnswerValues {
  return Object.fromEntries(fields.map((f) => [f.name, f.type === "pick" ? [] : (f.default ?? null)]));
}

function missing(fields: WorkflowAskField[], values: AnswerValues): string[] {
  return fields
    .filter((f) => f.required)
    .filter((f) => {
      const value = values[f.name];
      return value === null || value === "" || (Array.isArray(value) && value.length === 0);
    })
    .map((f) => f.label || f.name);
}

function PickList({
  field,
  value,
  onChange,
}: {
  field: WorkflowAskField;
  value: number[];
  onChange: (value: number[]) => void;
}) {
  const items = field.items ?? [];
  const all = items.length > 0 && value.length === items.length;
  return (
    <div className="flex flex-col gap-1">
      <div className="max-h-56 overflow-y-auto rounded-md border border-[var(--border)] bg-[var(--bg)]">
        {items.map((item) => (
          <label
            key={item.index}
            className="flex items-center gap-2.5 border-b border-[var(--border)] px-2.5 py-1.5 text-sm last:border-b-0"
          >
            <Checkbox
              checked={value.includes(item.index)}
              onChange={(on) => onChange(on ? [...value, item.index] : value.filter((i) => i !== item.index))}
            />
            <span className="min-w-0 truncate">{item.label}</span>
          </label>
        ))}
        {items.length === 0 && <p className="px-2.5 py-2 text-sm text-[var(--muted)]">{valuesText("theListIsEmpty")}</p>}
      </div>
      {items.length > 1 && (
        <button
          type="button"
          className="self-start text-xs text-[var(--muted)] hover:text-[var(--fg)]"
          onClick={() => onChange(all ? [] : items.map((i) => i.index))}
        >
          {all ? valuesText("clear") : valuesText("pickAll", { v1: items.length })} · {value.length} {valuesText("picked")}
        </button>
      )}
    </div>
  );
}

export function AskCard({
  record,
  pause,
  onAnswer,
}: {
  record: StepRecord | undefined;
  pause: WorkflowPause;
  onAnswer: (approved: boolean, note: string, values?: AnswerValues) => Promise<string | null>;
}) {
  const fields = pause.fields ?? [];
  const [values, setValues] = useState<AnswerValues>(() => startingValues(fields));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const gaps = missing(fields, values);
  const send = async (approved: boolean) => {
    setBusy(true);
    setError(await onAnswer(approved, "", approved ? values : undefined));
    setBusy(false);
  };
  return (
    <div className="flex flex-col gap-3" data-testid="ask-card">
      {typeof record?.output === "string" && <p className="whitespace-pre-wrap text-sm leading-relaxed">{record.output}</p>}
      <div className="flex flex-col gap-3">
        {fields.map((field) => (
          <label key={field.name} className="flex flex-col gap-1.5">
            <span className="text-[13px] font-medium">
              {field.label || field.name}
              {!field.required && <span className="font-normal text-[var(--muted)]"> {valuesText("optional")}</span>}
            </span>
            {field.type === "pick" ? (
              <PickList
                field={field}
                value={(values[field.name] as number[]) ?? []}
                onChange={(next) => setValues({ ...values, [field.name]: next })}
              />
            ) : (
              <InputValueControl
                input={{ ...field, type: field.type, default: null }}
                label={field.label || field.name}
                value={(values[field.name] ?? null) as string | number | boolean | null}
                forRun
                onChange={(value) => setValues({ ...values, [field.name]: value })}
              />
            )}
          </label>
        ))}
      </div>
      {pause.until && (
        <p className="text-[13px] text-[var(--muted)]">
          {valuesText("ifNoOneAnswersBy")} {untilWords(pause.until)}{valuesText("theRun")}{" "}
          {pause.on_timeout === "defaults" ? valuesText("goesOnWithTheDefaults") : "stops"}.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" disabled={busy || gaps.length > 0} className={`${primaryButton} whitespace-nowrap`} onClick={() => send(true)}>
          {valuesText("continue")}
        </button>
        <button type="button" disabled={busy} className={`${secondaryButton} whitespace-nowrap`} onClick={() => send(false)}>
          {valuesText("stopTheRun")}
        </button>
        {gaps.length > 0 && <span className="text-xs text-[var(--muted)]">{valuesText("stillNeeded")} {gaps.join(", ")}</span>}
      </div>
      {error && (
        <p role="alert" className="text-[13px] text-[var(--danger)]">
          {error}
        </p>
      )}
    </div>
  );
}

export function WaitCard({
  pause,
  onAnswer,
}: {
  pause: WorkflowPause;
  onAnswer: (approved: boolean, note: string) => Promise<string | null>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const goOn = async () => {
    setBusy(true);
    setError(await onAnswer(true, ""));
    setBusy(false);
  };
  return (
    <div className="flex flex-col gap-3" data-testid="wait-card">
      {pause.path ? (
        <p className="text-sm">
          {valuesText("waitingFor")} <span className="break-all font-mono text-[12.5px]">{pause.path}</span> {valuesText("toAppear")}
          {pause.until ? valuesText("until", { v1: untilWords(pause.until) }) : ""}.
        </p>
      ) : (
        <p className="text-sm">{valuesText("waitingUntil")} {pause.until ? untilWords(pause.until) : valuesText("itSTime")}.</p>
      )}
      <p className="text-[13px] text-[var(--muted)]">
        {valuesText("theRunHoldsNothingWhileIt")}
      </p>
      <div className="flex flex-wrap gap-2">
        <button type="button" disabled={busy} className={`${secondaryButton} whitespace-nowrap`} onClick={goOn}>
          {pause.path ? valuesText("checkNow") : valuesText("goOnNow")}
        </button>
      </div>
      {error && (
        <p role="alert" className="text-[13px] text-[var(--danger)]">
          {error}
        </p>
      )}
    </div>
  );
}
