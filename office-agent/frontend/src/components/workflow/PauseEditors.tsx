import { quickText } from "../../lib/quickCopy";
import { valuesText } from "../../lib/valuesCopy";
import { controlClass, inputClass } from "../../lib/formStyles";
import { fieldTypeLabels, hasEveryDefault, TIMEOUTS } from "./pauseWords";
import { duration } from "./plainSteps";
import { IDENTIFIER } from "../../lib/workflowEdit";
import type { AskField, AskStep, WaitStep } from "../../types/workflow";
import type { EditorProps } from "./editorParts";
import { ValuesHint } from "./editorParts";
import { AddRowButton, AutoTextarea, FieldLabel, RemoveButton } from "./fields";
import { InputValueControl } from "./InputValueControl";
import { SelectMenu } from "../SelectMenu";
import { ToggleSwitch } from "../ToggleSwitch";

// The full editor for the steps that pause a run (decision 0033).

const GRID = "grid grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)_150px_minmax(0,1.2fr)_64px_28px] gap-2";

/** Where a pick's items come from, and which field of each it shows. */
function PickFrom({
  field,
  index,
  lists,
  onChange,
}: {
  field: AskField;
  index: number;
  lists: string[];
  onChange: (field: AskField) => void;
}) {
  return (
    <div className="col-span-full flex flex-wrap items-center gap-2 pl-1 text-sm">
      <span className="text-[var(--muted)]">{valuesText("fromTheList")}</span>
      <SelectMenu
        ariaLabel={valuesText("valueList", { v1: index + 1 })}
        variant="field"
        className="min-w-[10rem]"
        value={field.items ?? ""}
        options={[...(field.items && !lists.includes(field.items) ? [field.items] : []), ...lists].map((name) => ({ value: name, label: name }))}
        onChange={(items) => onChange({ ...field, items })}
      />
      <span className="text-[var(--muted)]">{valuesText("showingEachItemS")}</span>
      <input
        aria-label={valuesText("valueShownField", { v1: index + 1 })}
        spellCheck={false}
        placeholder={valuesText("wholeItem")}
        className={`${controlClass} w-32 font-mono text-[12.5px]`}
        value={field.show ?? ""}
        onChange={(e) => onChange({ ...field, show: e.target.value.trim() })}
      />
    </div>
  );
}

function FieldRow({
  field,
  index,
  lists,
  onChange,
  onRemove,
}: {
  field: AskField;
  index: number;
  lists: string[];
  onChange: (field: AskField) => void;
  onRemove: () => void;
}) {
  const setType = (type: AskField["type"]) =>
    onChange({
      ...field,
      type,
      default: null,
      options: type === "choice" ? (field.options ?? []) : undefined,
      items: type === "pick" ? (field.items ?? lists[0] ?? "") : undefined,
    });
  return (
    <div className={`${GRID} items-center`}>
      <input
        aria-label={valuesText("valueName", { v1: index + 1 })}
        aria-invalid={!IDENTIFIER.test(field.name)}
        spellCheck={false}
        className={`${controlClass} min-w-0 font-mono text-[12.5px]`}
        value={field.name}
        onChange={(e) => onChange({ ...field, name: e.target.value.trim() })}
      />
      <input
        aria-label={valuesText("valueLabel", { v1: index + 1 })}
        className={`${controlClass} min-w-0`}
        placeholder={valuesText("eGSendItTo")}
        value={field.label}
        onChange={(e) => onChange({ ...field, label: e.target.value })}
      />
      <SelectMenu
        ariaLabel={valuesText("valueType", { v1: index + 1 })}
        variant="field"
        value={field.type}
        options={Object.entries(fieldTypeLabels()).map(([type, label]) => ({ value: type as AskField["type"], label }))}
        onChange={setType}
      />
      {field.type === "pick" ? (
        <span className="text-xs text-[var(--muted)]">{valuesText("nonePickedToBeginWith")}</span>
      ) : (
        <InputValueControl
          input={{ ...field, type: field.type, default: field.default ?? null }}
          label={valuesText("valueDefault", { v1: index + 1 })}
          value={field.default ?? null}
          blank={valuesText("noDefault")}
          onChange={(value) => onChange({ ...field, default: value })}
        />
      )}
      <div className="flex justify-center">
        <ToggleSwitch
          label={valuesText("mayBeLeftBlank", { v1: field.name || quickText("valueName", { index: index + 1 }) })}
          on={field.required === false}
          onClick={() => onChange({ ...field, required: field.required === false })}
        />
      </div>
      <RemoveButton label={valuesText("removeValue", { v1: field.name || index + 1 })} onClick={onRemove} />
      {field.type === "choice" && (
        <div className="col-span-full pl-1">
          <AutoTextarea
            label={valuesText("valueOptions", { v1: index + 1 })}
            placeholder={valuesText("theOptionsOnePerLine")}
            value={(field.options ?? []).join("\n")}
            onChange={(text) => onChange({ ...field, options: text.split("\n") })}
          />
        </div>
      )}
      {field.type === "pick" && <PickFrom field={field} index={index} lists={lists} onChange={onChange} />}
    </div>
  );
}

function TimeoutFields({ step, onChange }: Omit<EditorProps<AskStep>, "context">) {
  const hours = step.timeout_hours ?? 0;
  const defaults = hasEveryDefault(step);
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div>
        <FieldLabel htmlFor={`${step.id}-timeout`}>{valuesText("ifNoOneAnswersWait")}</FieldLabel>
        <SelectMenu
          id={`${step.id}-timeout`}
          variant="field"
          value={hours}
          options={[
            ...TIMEOUTS,
            ...(TIMEOUTS.some((t) => t.value === hours) ? [] : [{ value: hours, label: duration(hours * 60) }]),
          ]}
          onChange={(next) =>
            onChange(next > 0 ? { ...step, timeout_hours: next } : { ...step, timeout_hours: null, on_timeout: "fail" })
          }
        />
      </div>
      {hours > 0 && (
        <div>
          <FieldLabel htmlFor={`${step.id}-on-timeout`}>{valuesText("afterTimeout")}</FieldLabel>
          <SelectMenu
            id={`${step.id}-on-timeout`}
            variant="field"
            value={step.on_timeout ?? "fail"}
            options={[
              { value: "fail", label: valuesText("stopTheRun") },
              { value: "defaults", label: valuesText("goOnWithTheDefaults"), disabled: !defaults },
            ]}
            onChange={(on_timeout) => onChange({ ...step, on_timeout })}
          />
        </div>
      )}
      <p className="basis-full text-xs text-[var(--muted)]">
        {hours > 0 && !defaults
          ? valuesText("goingOnNeedsADefaultFor")
          : valuesText("whileItWaitsTheRunHolds")}
      </p>
    </div>
  );
}

export function AskEditor({ step, onChange, context }: EditorProps<AskStep>) {
  const lists = context.suggestions;
  const setField = (index: number, field: AskField) =>
    onChange({ ...step, fields: step.fields.map((f, i) => (i === index ? field : f)) });
  const invalid = step.fields.some((f) => !IDENTIFIER.test(f.name)) || !IDENTIFIER.test(step.save_as);
  return (
    <>
      <div>
        <FieldLabel htmlFor={`${step.id}-message`}>{valuesText("whatToAskYou")}</FieldLabel>
        <AutoTextarea
          id={`${step.id}-message`}
          placeholder={valuesText("eGWhoShouldThisMonth")}
          value={step.message}
          onChange={(message) => onChange({ ...step, message })}
        />
        <ValuesHint context={context} />
      </div>
      <div className="flex flex-col gap-2 rounded-xl border border-[var(--border)] p-3">
        <div className={`${GRID} px-1 text-xs text-[var(--muted)]`}>
          <span>{valuesText("name")}</span>
          <span>{valuesText("shownAs")}</span>
          <span>{valuesText("kind")}</span>
          <span>{valuesText("default")}</span>
          <span>{valuesText("optional281")}</span>
          <span />
        </div>
        {step.fields.map((field, index) => (
          <FieldRow
            key={index}
            field={field}
            index={index}
            lists={lists}
            onChange={(next) => setField(index, next)}
            onRemove={() => onChange({ ...step, fields: step.fields.filter((_, i) => i !== index) })}
          />
        ))}
        {step.fields.length < 12 && (
          <AddRowButton
            onClick={() =>
              onChange({
                ...step,
                fields: [...step.fields, { name: `value${step.fields.length + 1}`, label: "", type: "text" }],
              })
            }
          >
            {valuesText("addAValue")}
          </AddRowButton>
        )}
      </div>
      <div className="max-w-xs">
        <FieldLabel htmlFor={`${step.id}-save-as`}>{valuesText("saveTheAnswersAs")}</FieldLabel>
        <input
          id={`${step.id}-save-as`}
          spellCheck={false}
          className={`${inputClass} font-mono text-[12.5px]`}
          value={step.save_as}
          aria-invalid={!IDENTIFIER.test(step.save_as)}
          onChange={(e) => onChange({ ...step, save_as: e.target.value.trim() })}
        />
        <p className="mt-1 text-xs text-[var(--muted)]">
          {valuesText("laterStepsReadEachOneAs")} <span className="font-mono">{`{{${step.save_as || "answers"}.name}}`}</span>.
        </p>
      </div>
      {invalid && (
        <p className="-mt-2 text-xs text-[var(--danger)]">
          {valuesText("namesUseLowercaseLettersDigitsAnd")}
        </p>
      )}
      <TimeoutFields step={step} onChange={onChange} />
    </>
  );
}

const UNTIL_LABEL: Record<WaitStep["until"], string> = {
  get duration() { return valuesText("forAWhile"); },
  get time() { return valuesText("untilATime"); },
  get file() { return valuesText("untilAFileAppears"); },
};

function WaitUntilFile({ step, onChange, context }: EditorProps<WaitStep>) {
  const max = step.max_minutes ?? 1440;
  return (
    <>
      <div>
        <FieldLabel htmlFor={`${step.id}-path`}>{valuesText("file")}</FieldLabel>
        <input
          id={`${step.id}-path`}
          spellCheck={false}
          className={`${inputClass} font-mono text-[12.5px]`}
          placeholder={valuesText("eGSharedApprovedMonthXlsx")}
          value={step.path ?? ""}
          onChange={(e) => onChange({ ...step, path: e.target.value })}
        />
        <ValuesHint context={context} />
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <FieldLabel htmlFor={`${step.id}-max`}>{valuesText("waitAtMostHours")}</FieldLabel>
          <input
            id={`${step.id}-max`}
            type="number"
            min={0.5}
            max={168}
            step={0.5}
            className={`${inputClass} w-32`}
            value={max / 60}
            onChange={(e) => onChange({ ...step, max_minutes: minutesOf(e.target.value) })}
          />
        </div>
        <div>
          <FieldLabel htmlFor={`${step.id}-missing`}>{valuesText("ifItDoesnTCome")}</FieldLabel>
          <SelectMenu
            id={`${step.id}-missing`}
            variant="field"
            value={step.if_missing ?? "fail"}
            options={[
              { value: "fail", label: valuesText("stopTheRun") },
              { value: "continue", label: valuesText("goOnWithoutIt") },
            ]}
            onChange={(if_missing) => onChange({ ...step, if_missing })}
          />
        </div>
        <div>
          <FieldLabel htmlFor={`${step.id}-save-as`}>{valuesText("saveAs")}</FieldLabel>
          <input
            id={`${step.id}-save-as`}
            spellCheck={false}
            placeholder={valuesText("notSaved")}
            className={`${inputClass} w-40 font-mono text-[12.5px]`}
            value={step.save_as ?? ""}
            onChange={(e) => onChange({ ...step, save_as: e.target.value.trim() || null })}
          />
        </div>
      </div>
      <p className="-mt-2 text-xs text-[var(--muted)]">
        {duration(max)} {valuesText("atMostItGoesOnOnce")}
        {step.save_as && (
          <>
            {" "}
            {valuesText("laterStepsRead")} <span className="font-mono">{`{{${step.save_as}.found}}`}</span> {valuesText("and")}{" "}
            <span className="font-mono">{`{{${step.save_as}.path}}`}</span>.
          </>
        )}
      </p>
    </>
  );
}

/** Hours typed as minutes, within a week. */
function minutesOf(hours: string): number {
  return Math.max(1, Math.min(10080, Math.round((Number(hours) || 0) * 60)));
}

const SWITCH: Record<WaitStep["until"], Partial<WaitStep>> = {
  duration: { minutes: 10, at: null, on: null, path: null, save_as: null },
  time: { at: "17:00", minutes: null, path: null, save_as: null },
  file: { path: "", minutes: null, at: null, on: null, max_minutes: 1440 },
};

export function WaitEditor({ step, onChange, context }: EditorProps<WaitStep>) {
  return (
    <>
      <div role="radiogroup" aria-label={valuesText("wait")} className="flex flex-wrap gap-1.5">
        {(Object.keys(UNTIL_LABEL) as WaitStep["until"][]).map((until) => (
          <button
            key={until}
            type="button"
            role="radio"
            aria-checked={step.until === until}
            className={`rounded-full border px-3 py-1 text-sm ${
              step.until === until
                ? "border-[var(--accent)] bg-[color-mix(in_srgb,var(--accent)_12%,transparent)] text-[var(--fg)]"
                : "border-[var(--border)] text-[var(--muted)] hover:text-[var(--fg)]"
            }`}
            onClick={() => step.until !== until && onChange({ ...step, ...SWITCH[until], until })}
          >
            {UNTIL_LABEL[until]}
          </button>
        ))}
      </div>
      {step.until === "duration" && (
        <div>
          <FieldLabel htmlFor={`${step.id}-minutes`}>{valuesText("minutes")}</FieldLabel>
          <input
            id={`${step.id}-minutes`}
            type="number"
            min={1}
            max={10080}
            className={`${inputClass} w-32`}
            value={step.minutes ?? 10}
            onChange={(e) => onChange({ ...step, minutes: Math.max(1, Math.min(10080, Number(e.target.value) || 1)) })}
          />
          <p className="mt-1 text-xs text-[var(--muted)]">{duration(step.minutes ?? 10)}{valuesText("atMostAWeek")}</p>
        </div>
      )}
      {step.until === "time" && (
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <FieldLabel htmlFor={`${step.id}-at`}>{valuesText("time")}</FieldLabel>
            <input
              id={`${step.id}-at`}
              type="time"
              className={`${inputClass} w-32`}
              value={step.at ?? ""}
              onChange={(e) => onChange({ ...step, at: e.target.value })}
            />
          </div>
          <div>
            <FieldLabel htmlFor={`${step.id}-on`}>{valuesText("on")}</FieldLabel>
            <input
              id={`${step.id}-on`}
              spellCheck={false}
              list={context.listId}
              placeholder={valuesText("theNextTimeItComes")}
              className={`${inputClass} w-56 font-mono text-[12.5px]`}
              value={step.on ?? ""}
              onChange={(e) => onChange({ ...step, on: e.target.value.trim() || null })}
            />
          </div>
          <p className="basis-full text-xs text-[var(--muted)]">
            {valuesText("blankWaitsForTheNextTime")}
          </p>
        </div>
      )}
      {step.until === "file" && <WaitUntilFile step={step} onChange={onChange} context={context} />}
      <p className="text-xs text-[var(--muted)]">
        {valuesText("whileItWaitsTheRunHolds317")}
      </p>
    </>
  );
}
