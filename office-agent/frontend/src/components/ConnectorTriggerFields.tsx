import { triggersText } from "../lib/triggersCopy";
import { useEffect, useRef, useState } from "react";
import { checkConnectorTool, getTools } from "../lib/rest";
import { connectorLabel } from "../lib/runLabels";
import { matchingField } from "../lib/itemFields";
import type { ScheduleForm } from "../lib/scheduleForm";
import { connectorToolLabel } from "../lib/toolLabels";
import type { ConnectorCheckResult, ToolInfo } from "../types/settings";
import type { Workflow } from "../types/workflow";
import { InputsFromItem, PerHour } from "./ItemInputs";
import { SelectMenu } from "./SelectMenu";
import { ArgControl } from "./workflow";
import { ToggleRow } from "./ToggleSwitch";

// A task that starts when something new shows up in a connector (decision 0039): which tool to
// ask, with what, and which of the workflow's inputs each new item fills in.

function ConnectorPicker({
  tools,
  form,
  onChange,
}: {
  tools: ToolInfo[];
  form: ScheduleForm;
  onChange: (form: ScheduleForm) => void;
}) {
  const servers = [...new Set(tools.map((tool) => tool.category.slice(4)))].sort();
  const current = tools.find((tool) => tool.name === form.tool);
  const server = current ? current.category.slice(4) : (servers[0] ?? "");
  const own = tools
    .filter((tool) => tool.category === `mcp:${server}`)
    .sort((a, b) => Number(!a.read_only) - Number(!b.read_only) || a.name.localeCompare(b.name));
  const pick = (tool: string) => onChange({ ...form, tool, args: {}, inputsFrom: {}, trustUnmarked: false });
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="text-[var(--muted)]">{triggersText("ask")}</span>
      <SelectMenu
        ariaLabel={triggersText("connector")}
        variant="field"
        className="w-40"
        value={server}
        options={servers.map((name) => ({ value: name, label: connectorLabel(name) }))}
        onChange={(name) => pick(tools.find((tool) => tool.category === `mcp:${name}` && tool.read_only)?.name ?? "")}
      />
      <SelectMenu
        ariaLabel={triggersText("toolToAsk")}
        variant="field"
        className="w-64"
        value={form.tool}
        placeholder={triggersText("pickWhatToAsk")}
        options={own.map((tool) => ({
          value: tool.name,
          label: `${connectorToolLabel(tool.name)}${tool.read_only ? "" : " (may change things)"}`,
        }))}
        onChange={pick}
      />
    </div>
  );
}

function UnmarkedNotice({ form, onChange }: { form: ScheduleForm; onChange: (form: ScheduleForm) => void }) {
  return (
    <ToggleRow
      className="items-start rounded-md border border-[var(--border)] p-2.5 text-[13px]"
      label={triggersText("itOnlyReadsAskItEvery")}
      hint={triggersText("itsConnectorDoesnTSayThis")}
      on={form.trustUnmarked}
      onChange={(trustUnmarked) => onChange({ ...form, trustUnmarked })}
    />
  );
}

function ToolArgs({
  tool,
  form,
  onChange,
}: {
  tool: ToolInfo;
  form: ScheduleForm;
  onChange: (form: ScheduleForm) => void;
}) {
  if (tool.params.length === 0) return null;
  const setArg = (name: string, value: unknown) => {
    const args = { ...form.args };
    if (value === undefined) delete args[name];
    else args[name] = value;
    onChange({ ...form, args });
  };
  return (
    <div className="grid grid-cols-[minmax(0,140px)_minmax(0,1fr)] items-start gap-x-3 gap-y-2">
      {tool.params.map((param) => (
        <div key={param.name} className="contents">
          <label htmlFor={`trigger-arg-${param.name}`} className="pt-1.5 font-mono text-[12.5px] text-[var(--muted)]">
            {param.name}
            {param.required && <span className="text-[var(--danger)]"> *</span>}
          </label>
          <div>
            <ArgControl
              id={`trigger-arg-${param.name}`}
              param={param}
              value={form.args[param.name]}
              onChange={(value) => setArg(param.name, value)}
            />
            {param.description && <p className="mt-1 text-xs text-[var(--muted)]">{param.description}</p>}
          </div>
        </div>
      ))}
    </div>
  );
}

function CheckResult({ result }: { result: ConnectorCheckResult }) {
  if ("error" in result && result.error) {
    return <p className="text-xs text-[var(--danger)]">{triggersText("itCouldnTBeAsked")} {result.error}</p>;
  }
  if (!("items" in result) || result.items === null) return null;
  if (result.items.length === 0) return <p className="text-xs text-[var(--muted)]">{triggersText("itHasNothingRightNow")}</p>;
  return (
    <div className="text-xs text-[var(--muted)]">
      <p>
        {triggersText("itemCount", { count: result.count ?? result.items.length })}
        {(result.count ?? 0) > result.items.length ? triggersText("theFirst", { v1: result.items.length }) : ":"}
      </p>
      <ul className="mt-1 list-disc pl-5">
        {result.items.map((entry, index) => (
          <li key={index} className="truncate">
            {entry.title}
          </li>
        ))}
      </ul>
    </div>
  );
}

const questionOf = (form: ScheduleForm) => JSON.stringify([form.kind, form.tool, form.args]);

/** The controls a "connector" schedule needs, under the Frequency row. */
export function ConnectorTriggerFields({
  form,
  onChange,
  workflow,
}: {
  form: ScheduleForm;
  onChange: (form: ScheduleForm) => void;
  workflow: Workflow | null;
}) {
  const [tools, setTools] = useState<ToolInfo[] | null>(null);
  const [result, setResult] = useState<ConnectorCheckResult | null>(null);
  const [checking, setChecking] = useState(false);
  useEffect(() => {
    getTools()
      .then((listed) => setTools(listed.tools.filter((tool) => tool.category.startsWith("mcp:"))))
      .catch(() => setTools([]));
  }, []);
  const tool = tools?.find((entry) => entry.name === form.tool);
  const inputs = workflow?.inputs ?? [];
  const fields = result && "fields" in result ? (result.fields ?? {}) : {};
  // The answer can come after another frequency, tool or argument was picked: it is about the
  // question that was asked, and the form as it is then keeps everything else.
  const latest = useRef<ScheduleForm | null>(form);
  useEffect(() => {
    latest.current = form;
    return () => void (latest.current = null);
  }, [form]);
  const check = async () => {
    setChecking(true);
    const asked = questionOf(form);
    const found = await checkConnectorTool(form.tool, form.args, form.trustUnmarked);
    setChecking(false);
    const now = latest.current;
    if (!now || questionOf(now) !== asked) return;
    setResult(found);
    // What it found names the fields: an input not picked yet takes the one named like it, saved.
    if ("fields" in found && found.fields) {
      const paths = Object.keys(found.fields);
      const picked = Object.fromEntries(inputs.map((input) => [input.name, matchingField(input, paths)]));
      onChange({ ...now, inputsFrom: { ...picked, ...now.inputsFrom } });
    }
  };
  if (tools === null) return null;
  return (
    <div className="flex w-full flex-col gap-2.5 pl-[6.5rem]">
      {tools.length === 0 ? (
        <p className="text-sm text-[var(--muted)]">
          {triggersText("noConnectorIsConnectedAddOne")}
        </p>
      ) : (
        <ConnectorPicker tools={tools} form={form} onChange={onChange} />
      )}
      {tool?.description && <p className="-mt-1 text-xs text-[var(--muted)]">{tool.description}</p>}
      {form.tool && tools.length > 0 && !tool && (
        <p className="text-xs text-[var(--danger)]">
          {form.tool} {triggersText("isnTAvailableNowItsConnector")}
        </p>
      )}
      {tool && !tool.read_only && <UnmarkedNotice form={form} onChange={onChange} />}
      {tool && <ToolArgs tool={tool} form={form} onChange={onChange} />}
      {tool && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <button
            type="button"
            className="rounded-md border border-[var(--border)] px-3 py-1 hover:bg-[var(--card-bg)] disabled:opacity-50"
            disabled={checking || (!tool.read_only && !form.trustUnmarked)}
            onClick={() => void check()}
          >
            {checking ? triggersText("checking") : triggersText("checkNow")}
          </button>
          <PerHour form={form} onChange={onChange} />
        </div>
      )}
      {result && <CheckResult result={result} />}
      {tool && inputs.length > 0 && <InputsFromItem inputs={inputs} fields={fields} form={form} onChange={onChange} />}
      <p className="text-xs text-[var(--muted)]">
        {triggersText("eachNewItemStartsOneRun")}
      </p>
    </div>
  );
}
