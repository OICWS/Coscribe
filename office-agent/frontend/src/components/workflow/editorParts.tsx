import { taskFieldsText } from "../../lib/taskFieldsCopy";
import type { ReactNode } from "react";
import { withFailure } from "./failureWords";
import { inputClass } from "../../lib/formStyles";
import { IDENTIFIER } from "../../lib/workflowEdit";
import type { ToolInfo } from "../../types/settings";
import type {
  AgentStep,
  LLMStep,
  MemoryEntry,
  OutputField,
  OutputFieldType,
  ScriptStep,
  ToolStep,
  WorkflowStep,
} from "../../types/workflow";
import { ToggleSwitch } from "../ToggleSwitch";
import { AddRowButton, FieldLabel, RemoveButton } from "./fields";
import { SelectMenu } from "../SelectMenu";
import { VarToken } from "./parts";

const FIELD_TYPE_LABEL: Record<OutputFieldType, string> = {
  get text() { return taskFieldsText("text"); },
  get number() { return taskFieldsText("number"); },
  get boolean() { return taskFieldsText("yesNo"); },
  get list() { return taskFieldsText("list"); },
};

export interface EditorContext {
  /** Names this step may read, including model steps' fields. */
  suggestions: string[];
  inputNames: Set<string>;
  tools: Map<string, ToolInfo>;
  listId: string;
  /** For a loop: what its body makes, which it can keep from each pass. */
  collectable?: string[];
  /** What the task remembers between runs (decision 0034), for a remember step to keep. */
  memory?: MemoryEntry[];
  /** The step is outside every loop and branch, where a check may end the run quietly. */
  topLevel?: boolean;
}

export interface EditorProps<T extends WorkflowStep> {
  step: T;
  onChange: (step: T) => void;
  context: EditorContext;
}

export function ValuesHint({ context }: { context: EditorContext }) {
  // What the task remembers is read by its full name (decision 0034).
  const roots = context.suggestions.filter((name) => !name.includes(".") || /^(memory|run)\./.test(name));
  if (roots.length === 0) return null;
  return (
    <div className="mt-1.5 flex flex-wrap items-baseline gap-1.5 text-xs text-[var(--muted)]">
      <span>{taskFieldsText("available")}</span>
      {roots.map((name) => (
        <VarToken key={name} name={name} isInput={context.inputNames.has(name)} />
      ))}
      <span>
        {taskFieldsText("write")} <span className="font-mono">{"{{name}}"}</span> {taskFieldsText("toUseOne")}
      </span>
    </div>
  );
}

export function SaveAsField<T extends ToolStep | ScriptStep | LLMStep | AgentStep>({
  step,
  onChange,
}: Omit<EditorProps<T>, "context">) {
  const value = step.save_as ?? "";
  const invalid = value !== "" && !IDENTIFIER.test(value);
  return (
    <div className="max-w-xs">
      <FieldLabel htmlFor={`${step.id}-save-as`}>{taskFieldsText("saveResultAs")}</FieldLabel>
      <input
        id={`${step.id}-save-as`}
        spellCheck={false}
        className={`${inputClass} font-mono text-[12.5px]`}
        value={value}
        aria-invalid={invalid}
        placeholder={step.kind === "llm" ? taskFieldsText("required") : taskFieldsText("notSaved")}
        onChange={(e) => onChange({ ...step, save_as: e.target.value.trim() || (step.kind === "llm" ? "" : null) })}
      />
      <p className={`mt-1 text-xs ${invalid ? "text-[var(--danger)]" : "text-[var(--muted)]"}`}>
        {invalid
          ? taskFieldsText("lowercaseLettersDigitsAndStartingWith")
          : taskFieldsText("renamingItUpdatesTheLaterSteps")}
      </p>
    </div>
  );
}

/** The named fields a model or agent step must return. */
export function OutputFieldsTable({
  fields,
  minimum,
  hint,
  onChange,
  children,
}: {
  fields: OutputField[];
  minimum: number;
  hint: ReactNode;
  onChange: (fields: OutputField[]) => void;
  children: ReactNode;
}) {
  const setField = (index: number, changes: Partial<OutputField>) =>
    onChange(fields.map((f, i) => (i === index ? { ...f, ...changes } : f)));
  return (
    <div>
      <FieldLabel hint={hint}>{children}</FieldLabel>
      {fields.length > 0 && (
        <div className="overflow-hidden rounded-lg border border-[var(--border)]">
          <div className="grid grid-cols-[minmax(0,160px)_120px_minmax(0,1fr)_32px] bg-[var(--card-bg)] text-xs text-[var(--muted)]">
            <div className="px-3 py-2">{taskFieldsText("field")}</div>
            <div className="px-3 py-2">{taskFieldsText("type")}</div>
            <div className="px-3 py-2">{taskFieldsText("meaning")}</div>
            <div />
          </div>
          {fields.map((field, index) => {
            const invalid = !IDENTIFIER.test(field.name);
            return (
              <div
                key={index}
                className="grid grid-cols-[minmax(0,160px)_120px_minmax(0,1fr)_32px] items-center border-t border-[var(--border)]"
              >
                <div className="px-1.5 py-1">
                  <input
                    aria-label={taskFieldsText("fieldName", { v1: index + 1 })}
                    aria-invalid={invalid}
                    spellCheck={false}
                    className={`${inputClass} border-transparent py-1 font-mono text-[12.5px] ${invalid ? "text-[var(--danger)]" : ""}`}
                    value={field.name}
                    onChange={(e) => setField(index, { name: e.target.value.trim() })}
                  />
                </div>
                <div className="px-1.5 py-1">
                  <SelectMenu
                    ariaLabel={taskFieldsText("typeOfField", { v1: index + 1 })}
                    variant="field"
                    triggerClassName="border-transparent py-1"
                    value={field.type}
                    options={Object.entries(FIELD_TYPE_LABEL).map(([value, label]) => ({ value: value as OutputFieldType, label }))}
                    onChange={(type) => setField(index, { type })}
                  />
                </div>
                <div className="px-1.5 py-1">
                  <input
                    aria-label={taskFieldsText("meaningOfField", { v1: index + 1 })}
                    className={`${inputClass} border-transparent py-1`}
                    value={field.description}
                    placeholder={taskFieldsText("whatItShouldContain")}
                    onChange={(e) => setField(index, { description: e.target.value })}
                  />
                </div>
                <div>
                  {fields.length > minimum && (
                    <RemoveButton
                      label={taskFieldsText("removeField", { v1: field.name || index + 1 })}
                      onClick={() => onChange(fields.filter((_, i) => i !== index))}
                    />
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
      <div className="mt-1.5">
        <AddRowButton
          onClick={() => onChange([...fields, { name: `field${fields.length + 1}`, type: "text", description: "" }])}
        >
          {taskFieldsText("addAField")}
        </AddRowButton>
      </div>
    </div>
  );
}

export function IrreversibleToggle<T extends ToolStep | AgentStep>({
  step,
  onChange,
}: {
  step: T;
  onChange: (step: T) => void;
}) {
  return (
    <label className="flex items-start gap-2.5 text-sm">
      <ToggleSwitch
        on={step.irreversible}
        label={taskFieldsText("canTBeUndone689")}
        // A step that can't be undone is never tried again on its own (decision 0032).
        onClick={() =>
          onChange(
            step.irreversible
              ? { ...step, irreversible: false }
              : withFailure({ ...step, irreversible: true }, { retries: 0 }),
          )
        }
      />
      <span>
        {taskFieldsText("canTBeUndone")}
        <span className="block text-[13px] text-[var(--muted)]">
          {taskFieldsText("itSubmitsSendsPaysOrDeletes")}
        </span>
      </span>
    </label>
  );
}
