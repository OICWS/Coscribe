import { valuesText } from "../../lib/valuesCopy";
import { quickText } from "../../lib/quickCopy";
import { controlsText } from "../../lib/controlsCopy";
import { editText } from "../../lib/editorCopy";
import { useState } from "react";
import { controlClass, inputClass } from "../../lib/formStyles";
import { toolLabel } from "../../lib/toolLabels";
import { IDENTIFIER } from "../../lib/workflowEdit";
import { canRecover } from "../../lib/workflowTree";
import type { ToolParam } from "../../types/settings";
import type { LLMStep, LoopStep, ScriptStep, ToolStep, WorkflowStep } from "../../types/workflow";
import { AgentEditor } from "./AgentEditor";
import { ApprovalEditor, BranchEditor, CheckEditor, ChoiceEditor, LoopUntilEditor } from "./ConditionEditors";
import { FailureEditor, ItemFailureEditor } from "./FailureEditor";
import {
  type EditorContext,
  type EditorProps,
  IrreversibleToggle,
  OutputFieldsTable,
  SaveAsField,
  ValuesHint,
} from "./editorParts";
import { AddRowButton, AutoTextarea, FieldLabel, RemoveButton } from "./fields";
import { RememberEditor } from "./MemoryEditor";
import { AskEditor, WaitEditor } from "./PauseEditors";
import { ParallelEditor } from "./ParallelEditor";
import { RunTaskEditor } from "./RunTaskEditor";
import { SelectMenu } from "../SelectMenu";

export type { EditorContext };

// Arguments whose values are usually paragraphs, not a word or a path.
const LONG_ARGS = new Set(["content", "script", "data", "text", "prompt", "body", "notes", "message", "code"]);

// -- Tool ------------------------------------------------------------------------

function parseNumberish(raw: string): unknown {
  return /^-?\d+(\.\d+)?$/.test(raw.trim()) ? Number(raw) : raw;
}

function JsonArg({ id, value, onChange }: { id: string; value: unknown; onChange: (value: unknown) => void }) {
  const [text, setText] = useState(() => (value === undefined ? "" : JSON.stringify(value, null, 2)));
  const [invalid, setInvalid] = useState(false);
  return (
    <div>
      <AutoTextarea
        id={id}
        mono
        value={text}
        placeholder={quickText("jsonEG12")}
        onChange={(next) => {
          setText(next);
          if (next.trim() === "") {
            setInvalid(false);
            onChange(undefined);
            return;
          }
          try {
            onChange(JSON.parse(next));
            setInvalid(false);
          } catch {
            setInvalid(true);
          }
        }}
      />
      {invalid && (
        <p className="mt-1 text-xs text-[var(--danger)]">{quickText("notValidJsonYetTheLast")}</p>
      )}
    </div>
  );
}

/** One argument of a tool, by its type; a task's connector check uses it too. */
export function ArgControl({
  id,
  param,
  value,
  onChange,
}: {
  id: string;
  param: ToolParam;
  value: unknown;
  onChange: (value: unknown) => void;
}) {
  if (param.type === "boolean" && typeof value !== "string") {
    let current = "default";
    if (value !== undefined) current = value ? "yes" : "no";
    return (
      <SelectMenu
        id={id}
        variant="field"
        value={current}
        options={[
          ...(param.required ? [] : [{ value: "default", label: quickText("default", { v1: param.default ? controlsText("literalYes") : controlsText("literalNo") }) }]),
          { value: "yes", label: valuesText("yes") },
          { value: "no", label: controlsText("no") },
        ]}
        onChange={(picked) => onChange(picked === "default" ? undefined : picked === "yes")}
      />
    );
  }
  if (param.type === "other" && typeof value !== "string") {
    return <JsonArg id={id} value={value} onChange={onChange} />;
  }
  const text = value === undefined ? "" : String(value);
  const placeholder = param.default !== null && param.default !== "" ? quickText("default43", { v1: String(param.default) }) : undefined;
  const commit = (raw: string) => {
    if (raw === "" && !param.required) onChange(undefined);
    else onChange(param.type === "number" ? parseNumberish(raw) : raw);
  };
  if (LONG_ARGS.has(param.name) || text.includes("\n")) {
    return <AutoTextarea id={id} value={text} placeholder={placeholder} onChange={commit} />;
  }
  return (
    <input
      id={id}
      className={inputClass}
      value={text}
      placeholder={placeholder}
      inputMode={param.type === "number" ? "decimal" : undefined}
      onChange={(e) => commit(e.target.value)}
    />
  );
}

function ToolEditor({ step, onChange, context }: EditorProps<ToolStep>) {
  const info = context.tools.get(step.tool);
  const known = new Set(info?.params.map((p) => p.name) ?? []);
  const params: ToolParam[] = [
    ...(info?.params ?? []),
    ...Object.keys(step.args)
      .filter((name) => !known.has(name))
      .map((name) => ({ name, type: "text" as const, required: false, default: null, description: "" })),
  ];
  const setArg = (name: string, value: unknown) => {
    const args = { ...step.args };
    if (value === undefined) delete args[name];
    else args[name] = value;
    onChange({ ...step, args });
  };
  return (
    <>
      <div>
        <FieldLabel>
          {toolLabel(step.tool)}
          {info?.description && <span className="font-normal"> · {info.description}</span>}
        </FieldLabel>
        {!info && (
          <p className="mb-2 text-xs text-[var(--danger)]">
            {quickText("thereSNoToolCalled")} {step.tool} {quickText("hereTheRunWillRefuseThis")}
          </p>
        )}
        <div className="grid grid-cols-[minmax(0,150px)_minmax(0,1fr)] items-start gap-x-3 gap-y-2.5">
          {params.map((param) => (
            <div key={param.name} className="contents">
              <label
                htmlFor={`${step.id}-arg-${param.name}`}
                className="pt-1.5 font-mono text-[12.5px] text-[var(--muted)]"
              >
                {param.name}
                {param.required && <span className="text-[var(--danger)]"> *</span>}
              </label>
              <div>
                <ArgControl
                  id={`${step.id}-arg-${param.name}`}
                  param={param}
                  value={step.args[param.name]}
                  onChange={(value) => setArg(param.name, value)}
                />
                {param.description && <p className="mt-1 text-xs text-[var(--muted)]">{param.description}</p>}
              </div>
            </div>
          ))}
        </div>
        <ValuesHint context={context} />
      </div>
      <IrreversibleToggle step={step} onChange={onChange} />
      <SaveAsField step={step} onChange={onChange} />
    </>
  );
}

// -- Script ---------------------------------------------------------------------

function ScriptEditor({ step, onChange, context }: EditorProps<ScriptStep>) {
  const entries = Object.entries(step.inputs);
  const setEntries = (next: [string, unknown][]) => onChange({ ...step, inputs: Object.fromEntries(next) });
  return (
    <>
      <div>
        <FieldLabel htmlFor={`${step.id}-code`} hint={quickText("printsItsResultAsJsonOn")}>
          Python
        </FieldLabel>
        <AutoTextarea id={`${step.id}-code`} value={step.code} mono onChange={(code) => onChange({ ...step, code })} />
      </div>
      <div className="flex flex-col gap-2">
        <FieldLabel hint={quickText("theScriptReadsEachAsInputs")}>{quickText("reads")}</FieldLabel>
        {entries.map(([key, value], index) => (
          <div key={index} className="flex items-center gap-2">
            <input
              aria-label={editText("inputName", { v1: index + 1 })}
              spellCheck={false}
              className={`${controlClass} w-36 font-mono text-[12.5px]`}
              value={key}
              onChange={(e) =>
                setEntries(entries.map((entry, i) => (i === index ? [e.target.value.trim(), entry[1]] : entry)))
              }
            />
            <span className="text-[var(--muted)]">=</span>
            <input
              aria-label={quickText("inputValue", { v1: index + 1 })}
              className={`${controlClass} min-w-0 flex-1`}
              value={typeof value === "string" ? value : JSON.stringify(value)}
              placeholder={quickText("nameOrText")}
              onChange={(e) =>
                setEntries(entries.map((entry, i) => (i === index ? [entry[0], e.target.value] : entry)))
              }
            />
            <RemoveButton
              label={editText("removeInput", { v1: key || index + 1 })}
              onClick={() => setEntries(entries.filter((_, i) => i !== index))}
            />
          </div>
        ))}
        <AddRowButton onClick={() => setEntries([...entries, [`value${entries.length + 1}`, ""]])}>
          {valuesText("addAValue")}
        </AddRowButton>
        <ValuesHint context={context} />
      </div>
      <SaveAsField step={step} onChange={onChange} />
    </>
  );
}

// -- Model -------------------------------------------------------------------------

function LLMEditor({ step, onChange, context }: EditorProps<LLMStep>) {
  return (
    <>
      <div>
        <FieldLabel htmlFor={`${step.id}-prompt`}>{quickText("instructions")}</FieldLabel>
        <AutoTextarea
          id={`${step.id}-prompt`}
          value={step.prompt}
          placeholder={quickText("whatTheModelShouldWorkOut")}
          onChange={(prompt) => onChange({ ...step, prompt })}
        />
        <ValuesHint context={context} />
      </div>
      <OutputFieldsTable
        fields={step.fields}
        minimum={1}
        hint={quickText("anythingElseIsSentBackOnce")}
        onChange={(fields) => onChange({ ...step, fields })}
      >
        {quickText("mustReturn")}
      </OutputFieldsTable>
      <div className="flex flex-wrap gap-4">
        <div className="w-72">
          <FieldLabel htmlFor={`${step.id}-model`}>{editText("model")}</FieldLabel>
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

// -- Loop ----------------------------------------------------------------------------

function LoopEditor({ step, onChange, context }: EditorProps<LoopStep>) {
  const collectable = context.collectable ?? [];
  const itemInvalid = !IDENTIFIER.test(step.item);
  const saveAsInvalid = step.save_as !== null && !IDENTIFIER.test(step.save_as);
  const setCollect = (collect: string) => {
    if (!collect) {
      onChange({ ...step, collect: null, save_as: null });
      return;
    }
    const root = collect.split(".")[0];
    onChange({ ...step, collect, save_as: step.save_as ?? `${root}_list` });
  };
  return (
    <>
      <div className="grid grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_110px] gap-3">
        <div>
          <FieldLabel htmlFor={`${step.id}-over`}>{quickText("goThrough")}</FieldLabel>
          <input
            id={`${step.id}-over`}
            list={context.listId}
            spellCheck={false}
            aria-invalid={!step.over}
            className={`${inputClass} font-mono text-[12.5px]`}
            placeholder={quickText("aListEGMatches")}
            value={step.over}
            onChange={(e) => onChange({ ...step, over: e.target.value.trim() })}
          />
        </div>
        <div>
          <FieldLabel htmlFor={`${step.id}-item`}>{quickText("callEachOne")}</FieldLabel>
          <input
            id={`${step.id}-item`}
            spellCheck={false}
            aria-invalid={itemInvalid}
            className={`${inputClass} font-mono text-[12.5px]`}
            value={step.item}
            onChange={(e) => onChange({ ...step, item: e.target.value.trim() })}
          />
        </div>
        <div>
          <FieldLabel htmlFor={`${step.id}-max`}>{quickText("atMost")}</FieldLabel>
          <input
            id={`${step.id}-max`}
            type="number"
            min={1}
            max={200}
            className={inputClass}
            value={step.max_items}
            onChange={(e) => onChange({ ...step, max_items: Math.max(1, Math.min(200, Number(e.target.value) || 1)) })}
          />
        </div>
      </div>
      <p className="-mt-2 text-xs text-[var(--muted)]">
        {quickText("theStepsInsideRunOncePer")}{" "}
        <span className="font-mono">{`{{${step.item || "item"}}}`}</span>{quickText("aLongerListStopsTheRun")}
      </p>
      <LoopUntilEditor step={step} onChange={onChange} context={context} />
      <div className="grid grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_110px] gap-3">
        <div>
          <FieldLabel htmlFor={`${step.id}-collect`}>{quickText("keepFromEachPass")}</FieldLabel>
          <SelectMenu
            id={`${step.id}-collect`}
            variant="field"
            value={step.collect ?? ""}
            options={[
              { value: "", label: quickText("detailNothing") },
              ...[...(step.collect && !collectable.includes(step.collect) ? [step.collect] : []), ...collectable].map((name) => ({
                value: name,
                label: name,
              })),
            ]}
            onChange={setCollect}
          />
        </div>
        {step.collect !== null && (
          <div>
            <FieldLabel htmlFor={`${step.id}-save-as`}>{quickText("saveTheListAs")}</FieldLabel>
            <input
              id={`${step.id}-save-as`}
              spellCheck={false}
              aria-invalid={saveAsInvalid}
              className={`${inputClass} font-mono text-[12.5px]`}
              value={step.save_as ?? ""}
              onChange={(e) => onChange({ ...step, save_as: e.target.value.trim() })}
            />
          </div>
        )}
      </div>
      {(itemInvalid || saveAsInvalid) && (
        <p className="-mt-2 text-xs text-[var(--danger)]">
          {editText("namesUseLowercaseLettersDigitsAnd")}
        </p>
      )}
    </>
  );
}

/** The kind-specific part of an open step. */
export function StepFields({ step, onChange, context }: EditorProps<WorkflowStep>) {
  const body = (() => {
    switch (step.kind) {
      case "tool":
        return <ToolEditor step={step} onChange={onChange} context={context} />;
      case "script":
        return <ScriptEditor step={step} onChange={onChange} context={context} />;
      case "llm":
        return <LLMEditor step={step} onChange={onChange} context={context} />;
      case "agent":
        return <AgentEditor step={step} onChange={onChange} context={context} />;
      case "check":
        return <CheckEditor step={step} onChange={onChange} context={context} />;
      case "approval":
        return <ApprovalEditor step={step} onChange={onChange} context={context} />;
      case "ask":
        return <AskEditor step={step} onChange={onChange} context={context} />;
      case "wait":
        return <WaitEditor step={step} onChange={onChange} context={context} />;
      case "remember":
        return <RememberEditor step={step} onChange={onChange} context={context} />;
      case "run_task":
        return <RunTaskEditor step={step} onChange={onChange} context={context} />;
      case "branch":
        return <BranchEditor step={step} onChange={onChange} context={context} />;
      case "choice":
        return <ChoiceEditor step={step} onChange={onChange} context={context} />;
      case "parallel":
        return <ParallelEditor step={step} onChange={onChange} context={context} />;
      case "loop":
        return <LoopEditor step={step} onChange={onChange} context={context} />;
    }
  })();
  return (
    <>
      <datalist id={context.listId}>
        {context.suggestions.map((name) => (
          <option key={name} value={name} />
        ))}
      </datalist>
      {body}
      {canRecover(step) && <FailureEditor step={step} onChange={onChange} />}
      {step.kind === "loop" && <ItemFailureEditor step={step} onChange={onChange} />}
    </>
  );
}
