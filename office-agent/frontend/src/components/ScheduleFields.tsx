import { taskText } from "../lib/scheduleCopy";
import { useState } from "react";
import { everyWords } from "../lib/scheduleLabels";
import { fileInputs, startsLater, type ScheduleForm } from "../lib/scheduleForm";
import type { ScheduleKind } from "../types/settings";
import type { Workflow } from "../types/workflow";
import { ConnectorTriggerFields } from "./ConnectorTriggerFields";
import { SelectMenu } from "./SelectMenu";
import { DirBrowserModal } from "./settings";
import { WebhookTriggerFields } from "./WebhookTriggerFields";

// When a task runs: the Frequency row of the create/edit form. Besides the clock, a workflow task
// can run every few minutes or when a file arrives in a folder (decision 0034), when something
// new shows up in a connector (decision 0039), or when a program sends it an event (decision 0040).

const FREQUENCY_OPTIONS: { value: ScheduleKind; label: string }[] = [
  { value: "manual", get label() { return taskText("manual"); } },
  { value: "hourly", get label() { return taskText("hourly"); } },
  { value: "daily", get label() { return taskText("daily"); } },
  { value: "weekdays", get label() { return taskText("weekdays"); } },
  { value: "weekly", get label() { return taskText("weekly"); } },
  { value: "monthly", get label() { return taskText("monthly"); } },
];

// Not offered for a new task: a task saved as one keeps it.
const ONCE_OPTION = { value: "once" as const, get label() { return taskText("once"); } };

const WORKFLOW_OPTIONS: { value: ScheduleKind; label: string }[] = [
  { value: "every", get label() { return taskText("everyFewMinutes"); } },
  { value: "folder", get label() { return taskText("whenAFileArrivesInA"); } },
  { value: "connector", get label() { return taskText("whenSomethingNewShowsUpIn"); } },
  { value: "webhook", get label() { return taskText("whenAProgramSendsItAn"); } },
];

const EVERY_MINUTES = [5, 10, 15, 30, 60, 120, 240, 480, 720, 1440];

// Display order is Sunday first (JS Date.getDay() order); `value` is ScheduleRule.weekday's own
// convention (0=Monday..6=Sunday), so this table bridges the two.
const WEEKDAY_OPTIONS: { label: string; value: number }[] = [
  { get label() { return taskText("sunday"); }, value: 6 },
  { get label() { return taskText("monday"); }, value: 0 },
  { get label() { return taskText("tuesday"); }, value: 1 },
  { get label() { return taskText("wednesday"); }, value: 2 },
  { get label() { return taskText("thursday"); }, value: 3 },
  { get label() { return taskText("friday"); }, value: 4 },
  { get label() { return taskText("saturday"); }, value: 5 },
];

const control = "rounded-md border border-[var(--border)] bg-transparent px-2 py-1.5 text-sm outline-none";

function FolderFields({
  form,
  onChange,
  inputs,
}: {
  form: ScheduleForm;
  onChange: (f: ScheduleForm) => void;
  inputs: string[];
}) {
  const [browsing, setBrowsing] = useState(false);
  return (
    <div className="flex w-full flex-col gap-2 pl-[6.5rem]">
      <div className="flex gap-2">
        <input
          aria-label={taskText("folderToWatch")}
          className={`${control} min-w-0 flex-1`}
          placeholder="C:\Users\you\Downloads\Invoices"
          value={form.folder}
          onChange={(e) => onChange({ ...form, folder: e.target.value })}
        />
        <button
          type="button"
          className="rounded-md border border-[var(--border)] px-3 text-sm hover:bg-[var(--card-bg)]"
          onClick={() => setBrowsing(true)}
        >
          {taskText("choose")}
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-[var(--muted)]">{taskText("onlyFilesNamedLike")}</span>
        <input
          aria-label={taskText("fileNamePattern")}
          className={`${control} w-28 font-mono text-[12.5px]`}
          placeholder="*.pdf"
          value={form.pattern}
          onChange={(e) => onChange({ ...form, pattern: e.target.value })}
        />
        {inputs.length > 1 && (
          <>
            <span className="text-[var(--muted)]">{taskText("givenTo")}</span>
            <SelectMenu
              ariaLabel={taskText("inputTheFileGoesTo")}
              variant="field"
              className="w-40"
              value={form.input || inputs[0]}
              options={inputs.map((name) => ({ value: name, label: name }))}
              onChange={(input) => onChange({ ...form, input })}
            />
          </>
        )}
      </div>
      <p className="text-xs text-[var(--muted)]">
        {taskText("eachNewFileStartsOneRun")}
      </p>
      {browsing && (
        <DirBrowserModal
          onSelect={(folder) => {
            onChange({ ...form, folder });
            setBrowsing(false);
          }}
          onClose={() => setBrowsing(false)}
        />
      )}
    </div>
  );
}

/** A one-time task's moment and an hourly task's minute. */
function ClockDetail({ form, set }: { form: ScheduleForm; set: (changes: Partial<ScheduleForm>) => void }) {
  return (
    <>
      {form.kind === "once" && (
        <input type="datetime-local" aria-label={taskText("runsOn")} className={control} value={form.once} onChange={(e) => set({ once: e.target.value })} />
      )}
      {form.kind === "hourly" && (
        <>
          <label htmlFor="task-minute" className="text-sm text-[var(--muted)]">{taskText("atMinute")}</label>
          <input
            id="task-minute"
            type="number"
            min={0}
            max={59}
            className={`${control} w-20`}
            value={form.minute}
            onChange={(e) => set({ minute: String(Math.min(59, Math.max(0, Math.round(Number(e.target.value) || 0)))) })}
          />
        </>
      )}
    </>
  );
}

/** Frequency and the controls that kind of schedule needs. */
export function FrequencyRow({
  form,
  onChange,
  workflow,
  taskId,
}: {
  form: ScheduleForm;
  onChange: (form: ScheduleForm) => void;
  workflow: Workflow | null;
  /** The task being edited, for what only a saved task has (a webhook's address). */
  taskId?: string;
}) {
  const inputs = fileInputs(workflow);
  const [once] = useState(form.kind === "once");
  const [later] = useState(form.startDate !== "");
  const options = [...(once ? [ONCE_OPTION] : []), ...FREQUENCY_OPTIONS, ...(workflow ? WORKFLOW_OPTIONS : [])];
  const set = (changes: Partial<ScheduleForm>) => onChange({ ...form, ...changes });
  const timeInput = (
    <input type="time" className={control} value={form.time} onChange={(e) => set({ time: e.target.value })} />
  );
  return (
    <div className="flex flex-wrap items-center gap-2">
      {/* w-24 keeps the Frequency and Permissions controls' left edges aligned. */}
      <label className="w-24 shrink-0 text-sm font-medium">{taskText("frequency")}</label>
      <SelectMenu
        ariaLabel={taskText("frequency")}
        variant="field"
        className="w-72"
        value={form.kind}
        options={options.map((opt) => {
          const needsInput = opt.value === "folder" && inputs.length === 0;
          return { ...opt, disabled: needsInput, label: needsInput ? taskText("needsAFileInput", { v1: opt.label }) : opt.label };
        })}
        onChange={(kind) => set({ kind })}
      />
      <ClockDetail form={form} set={set} />
      {(form.kind === "daily" || form.kind === "weekdays" || form.kind === "weekly") && timeInput}
      {form.kind === "weekly" && (
        <SelectMenu
          ariaLabel={taskText("weekday")}
          variant="field"
          className="w-36"
          value={form.weekday}
          options={WEEKDAY_OPTIONS}
          onChange={(weekday) => set({ weekday })}
        />
      )}
      {later && startsLater(form.kind) && (
        <div className="flex w-full items-center gap-2 pl-[6.5rem]">
          <label htmlFor="task-start-date" className="text-sm text-[var(--muted)]">{taskText("startsOn")}</label>
          <input id="task-start-date" type="date" className={control} value={form.startDate} onChange={(e) => set({ startDate: e.target.value })} />
        </div>
      )}
      {form.kind === "monthly" && (
        <>
          <span className="text-sm text-[var(--muted)]">{taskText("startsOn")}</span>
          <input type="date" className={control} value={form.date} onChange={(e) => set({ date: e.target.value })} />
          {timeInput}
        </>
      )}
      {(form.kind === "every" || form.kind === "connector") && (
        <SelectMenu
          ariaLabel={taskText("howOften")}
          variant="field"
          className="w-36"
          value={form.minutes}
          options={[...new Set([...EVERY_MINUTES, form.minutes])]
            .sort((a, b) => a - b)
            .map((minutes) => ({ value: minutes, label: minutes === 60 ? taskText("oneHour") : everyWords(minutes) }))}
          onChange={(minutes) => set({ minutes })}
        />
      )}
      {form.kind === "every" && (
        <p className="w-full pl-[6.5rem] text-xs text-[var(--muted)]">
          {taskText("forATaskThatChecksFor")}
        </p>
      )}
      {form.kind === "folder" && <FolderFields form={form} onChange={onChange} inputs={inputs} />}
      {form.kind === "connector" && <ConnectorTriggerFields form={form} onChange={onChange} workflow={workflow} />}
      {form.kind === "webhook" && (
        <WebhookTriggerFields form={form} onChange={onChange} workflow={workflow} taskId={taskId} />
      )}
    </div>
  );
}
