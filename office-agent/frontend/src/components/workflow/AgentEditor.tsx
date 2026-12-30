import { controlsText } from "../../lib/controlsCopy";
import { inputClass } from "../../lib/formStyles";
import { toolLabel } from "../../lib/toolLabels";
import { READ_TOOLS, UNAVAILABLE_TOOLS } from "../../lib/workflowEdit";
import { AUTONOMY_DESCRIPTION, AUTONOMY_LABEL } from "../../lib/workflowLabels";
import type { AgentStep, Autonomy } from "../../types/workflow";
import { ToggleSwitch } from "../ToggleSwitch";
import { type EditorProps, IrreversibleToggle, OutputFieldsTable, SaveAsField, ValuesHint } from "./editorParts";
import { AddRowButton, AutoTextarea, FieldLabel, RemoveButton } from "./fields";
import { SelectMenu } from "../SelectMenu";

// Mirrors workflow_spec/spec.py's MAX_AGENT_STEPS.
const MAX_AGENT_STEPS = 60;

const AUTONOMIES: Autonomy[] = ["bounded", "high", "full"];

function TextList({
  id,
  label,
  values,
  placeholder,
  onChange,
}: {
  id: string;
  label: string;
  values: string[];
  placeholder: string;
  onChange: (values: string[]) => void;
}) {
  return (
    <div>
      <FieldLabel>{label}</FieldLabel>
      <div className="flex flex-col gap-1.5">
        {values.map((value, index) => (
          <div key={index} className="flex items-center gap-1.5">
            <input
              id={`${id}-${index}`}
              aria-label={`${label} ${index + 1}`}
              spellCheck={false}
              className={`${inputClass} font-mono text-[12.5px]`}
              value={value}
              placeholder={placeholder}
              onChange={(e) => onChange(values.map((v, i) => (i === index ? e.target.value : v)))}
            />
            <RemoveButton
              label={controlsText("remove", { v1: value || `${label} ${index + 1}` })}
              onClick={() => onChange(values.filter((_, i) => i !== index))}
            />
          </div>
        ))}
        <AddRowButton onClick={() => onChange([...values, ""])}>{controlsText("add")}</AddRowButton>
      </div>
    </div>
  );
}

function ToolPicker({ step, onChange, context }: EditorProps<AgentStep>) {
  const offered = [...context.tools.values()]
    .filter((tool) => !UNAVAILABLE_TOOLS.has(tool.name) && !step.tools.includes(tool.name))
    .sort((a, b) => toolLabel(a.name).localeCompare(toolLabel(b.name)));
  return (
    <div>
      <FieldLabel htmlFor={`${step.id}-add-tool`} hint={controlsText("theOnlyToolsItCanCall")}>
        {controlsText("tools")}
      </FieldLabel>
      <div className="flex flex-wrap items-center gap-1.5">
        {step.tools.map((name) => (
          <span
            key={name}
            className="inline-flex items-center gap-0.5 rounded-md border border-[var(--border)] bg-[var(--card-bg)] py-0.5 pl-2 text-[13px]"
          >
            {toolLabel(name)}
            <RemoveButton
              label={controlsText("remove", { v1: toolLabel(name) })}
              onClick={() => onChange({ ...step, tools: step.tools.filter((tool) => tool !== name) })}
            />
          </span>
        ))}
        <SelectMenu
          id={`${step.id}-add-tool`}
          variant="field"
          className="w-56"
          value=""
          placeholder={controlsText("addATool")}
          options={offered.map((tool) => ({ value: tool.name, label: toolLabel(tool.name) }))}
          onChange={(name) => onChange({ ...step, tools: [...step.tools, name] })}
        />
      </div>
      {step.tools.length === 0 && <p className="mt-1 text-xs text-[var(--danger)]">{controlsText("listAtLeastOneTool")}</p>}
    </div>
  );
}

function AutonomyChoice({ step, onChange }: Omit<EditorProps<AgentStep>, "context">) {
  const setAutonomy = (autonomy: Autonomy) =>
    onChange({
      ...step,
      autonomy,
      // The server refuses a tool list on a broad agent and fields on a whole-task one.
      tools: autonomy !== "bounded" ? [] : step.tools.length > 0 ? step.tools : [...READ_TOOLS],
      fields: autonomy === "full" ? [] : step.fields,
    });
  return (
    <fieldset>
      <legend className="mb-1.5 text-xs font-medium text-[var(--muted)]">{controlsText("howFarItGoesOnIts")}</legend>
      <div className="flex flex-col gap-1.5">
        {AUTONOMIES.map((autonomy) => (
          <label key={autonomy} className="flex cursor-pointer items-start gap-2.5 text-sm">
            <input
              type="radio"
              className="mt-1"
              name={`${step.id}-autonomy`}
              checked={step.autonomy === autonomy}
              onChange={() => setAutonomy(autonomy)}
            />
            <span>
              <span className="font-medium">{AUTONOMY_LABEL[autonomy]}</span>
              <span className="block text-[13px] text-[var(--muted)]">{AUTONOMY_DESCRIPTION[autonomy]}</span>
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function TrustToggle({ step, onChange }: Omit<EditorProps<AgentStep>, "context">) {
  return (
    <label className="flex items-start gap-2.5 text-sm">
      <ToggleSwitch
        on={step.trusted_input}
        label={controlsText("actOnWhatItReadsFrom")}
        onClick={() => onChange({ ...step, trusted_input: !step.trusted_input })}
      />
      <span>
        {controlsText("actOnWhatItReadsFrom")}
        <span className="block text-[13px] text-[var(--muted)]">
          {controlsText("offWhenAValueItS")}
        </span>
      </span>
    </label>
  );
}

/** An agent step (decision 0028): a goal, how far it may go on its own, and
 * the limits that saving consents to. */
export function AgentEditor({ step, onChange, context }: EditorProps<AgentStep>) {
  return (
    <>
      <div>
        <FieldLabel htmlFor={`${step.id}-goal`}>{controlsText("goal")}</FieldLabel>
        <AutoTextarea
          id={`${step.id}-goal`}
          value={step.goal}
          placeholder={controlsText("whatTheAgentShouldGetDone")}
          onChange={(goal) => onChange({ ...step, goal })}
        />
        <ValuesHint context={context} />
      </div>
      <AutonomyChoice step={step} onChange={onChange} />
      {step.autonomy === "bounded" && <ToolPicker step={step} onChange={onChange} context={context} />}
      <div className="grid gap-4 sm:grid-cols-2">
        <TextList
          id={`${step.id}-folder`}
          label={controlsText("foldersItMayChange")}
          values={step.folders}
          placeholder="C:\Users\you\Reports"
          onChange={(folders) => onChange({ ...step, folders })}
        />
        <TextList
          id={`${step.id}-site`}
          label={controlsText("sitesItMayOpen")}
          values={step.sites}
          placeholder="example.com"
          onChange={(sites) => onChange({ ...step, sites })}
        />
      </div>
      {step.autonomy !== "full" && (
        <OutputFieldsTable
          fields={step.fields}
          minimum={0}
          hint={controlsText("noneItsResultIsItsReport")}
          onChange={(fields) => onChange({ ...step, fields })}
        >
          {controlsText("returns")}
        </OutputFieldsTable>
      )}
      <TrustToggle step={step} onChange={onChange} />
      <IrreversibleToggle step={step} onChange={onChange} />
      <div className="flex flex-wrap gap-4">
        <div className="w-32">
          <FieldLabel htmlFor={`${step.id}-max-steps`}>{controlsText("mostModelCalls")}</FieldLabel>
          <input
            id={`${step.id}-max-steps`}
            type="number"
            min={1}
            max={MAX_AGENT_STEPS}
            className={inputClass}
            value={step.max_steps}
            onChange={(e) =>
              onChange({
                ...step,
                max_steps: Math.min(MAX_AGENT_STEPS, Math.max(1, Math.round(Number(e.target.value) || 1))),
              })
            }
          />
        </div>
        <div className="w-72">
          <FieldLabel htmlFor={`${step.id}-model`}>{controlsText("model")}</FieldLabel>
          <input
            id={`${step.id}-model`}
            className={inputClass}
            value={step.model ?? ""}
            placeholder={controlsText("theTaskSModel")}
            onChange={(e) => onChange({ ...step, model: e.target.value.trim() || null })}
          />
        </div>
        <SaveAsField step={step} onChange={onChange} />
      </div>
    </>
  );
}
