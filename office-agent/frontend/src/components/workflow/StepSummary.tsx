import { quickText } from "../../lib/quickCopy";
import { plainText } from "../../lib/plainCopy";
import { editText } from "../../lib/editorCopy";
import type { ReactNode } from "react";
import { toolLabel } from "../../lib/toolLabels";
import { formatValue, shortPlace, stepOutput, wholeReference } from "../../lib/workflowLabels";
import { askTimeoutWords } from "./pauseWords";
import { duration } from "./plainSteps";
import { useTaskNames } from "../../lib/taskCalls";
import type {
  AgentStep,
  AskStep,
  Condition,
  Match,
  RememberStep,
  RunTaskStep,
  ScriptStep,
  WaitStep,
  WorkflowStep,
} from "../../types/workflow";
import { ConditionText, VarToken } from "./parts";

function Conditions({
  conditions,
  match,
  inputNames,
}: {
  conditions: Condition[];
  match: Match | undefined;
  inputNames: Set<string>;
}) {
  return (
    <>
      {conditions.map((condition, index) => (
        <span key={index} className="inline-flex items-baseline gap-1.5">
          {index > 0 && <span>{match === "any" ? quickText("or") : quickText("and")}</span>}
          <ConditionText condition={condition} inputNames={inputNames} />
        </span>
      ))}
    </>
  );
}

function Irreversible({ on }: { on: boolean }) {
  return on ? <span className="text-[var(--warning)]">{quickText("canTBeUndone")}</span> : null;
}

function Arrow({ output, inputNames }: { output: string | null; inputNames: Set<string> }) {
  if (!output) return null;
  return (
    <>
      <span aria-label={quickText("savedAs")}>→</span>
      <VarToken name={output} isInput={inputNames.has(output)} />
    </>
  );
}

/** `text` with a line break allowed after each slash, so a wrapped path or address breaks
 * between its parts rather than inside a name. */
function breakable(text: string): ReactNode[] {
  return text.split(/(?<=[\\/])/).flatMap((part, index) => (index > 0 ? [<wbr key={index} />, part] : [part]));
}

export function ArgPreview({ value, inputNames }: { value: unknown; inputNames: Set<string> }) {
  const ref = wholeReference(value);
  if (ref) return <VarToken name={ref} isInput={inputNames.has(ref.split(".")[0])} />;
  const text = formatValue(value).replace(/\s+/g, " ");
  // Cut where the card ends, not at a count of characters: the same value fits a wide row and
  // is cut short on a narrow card, and a long address no longer pushes past the card's edge.
  return (
    <span data-arg title={text} className="min-w-0 max-w-full truncate font-mono text-[12px] text-[var(--fg)]">
      {breakable(shortPlace(text))}
    </span>
  );
}

const SCOPE = { get high() { return quickText("anyTool"); }, get full() { return quickText("theWholeTask"); } };

function AgentSummary({
  step,
  output,
  inputNames,
}: {
  step: AgentStep;
  output: string | null;
  inputNames: Set<string>;
}) {
  const scope =
    step.autonomy === "bounded"
      ? quickText("toolCount", { count: step.tools.length })
      : SCOPE[step.autonomy];
  return (
    <>
      <span>{scope}</span>
      {step.fields.length > 0 && (
        <>
          <span>{quickText("returns")}</span>
          <span className="font-mono text-[12px] text-[var(--fg)]">{step.fields.map((f) => f.name).join(", ")}</span>
        </>
      )}
      <Irreversible on={step.irreversible} />
      <Arrow output={output} inputNames={inputNames} />
    </>
  );
}

function Chosen({ name, missing, inputNames }: { name: string; missing: string; inputNames: Set<string> }) {
  if (!name) return <span className="text-[var(--danger)]">{missing} {quickText("notChosenYet")}</span>;
  return <VarToken name={name} isInput={inputNames.has(name.split(".")[0])} />;
}

function AskSummary({ step, output, inputNames }: { step: AskStep; output: string | null; inputNames: Set<string> }) {
  return (
    <>
      <span>{quickText("detailAsksfor")}</span>
      <span className="font-mono text-[12px] text-[var(--fg)]">{step.fields.map((f) => f.name).join(", ")}</span>
      <span>· {askTimeoutWords(step)}</span>
      <Arrow output={output} inputNames={inputNames} />
    </>
  );
}

function WaitSummary({ step, output, inputNames }: { step: WaitStep; output: string | null; inputNames: Set<string> }) {
  if (step.until === "duration") return <span>{quickText("for")} {duration(step.minutes ?? 0)}</span>;
  if (step.until === "time") {
    return (
      <>
        <span>{quickText("until")} {step.at}</span>
        {step.on && (
          <span className="inline-flex items-baseline gap-1">
            {quickText("on")} <ArgPreview value={step.on} inputNames={inputNames} />
          </span>
        )}
      </>
    );
  }
  return (
    <>
      <span>{quickText("until")}</span>
      <ArgPreview value={step.path} inputNames={inputNames} />
      <span>
        {quickText("appearsUpTo")} {duration(step.max_minutes ?? 1440)}{quickText("then")} {step.if_missing === "continue" ? quickText("goOn") : quickText("stop")}
      </span>
      <Arrow output={output} inputNames={inputNames} />
    </>
  );
}

function RememberSummary({ step, inputNames }: { step: RememberStep; inputNames: Set<string> }) {
  return (
    <>
      <span>{quickText("keeps")}</span>
      <ArgPreview value={step.value} inputNames={inputNames} />
      <span>{quickText("as")}</span>
      <VarToken name={`memory.${step.name || "?"}`} isInput={false} />
      <span>{quickText("forTheNextRun")}</span>
    </>
  );
}

function ScriptSummary({
  step,
  output,
  inputNames,
}: {
  step: ScriptStep;
  output: string | null;
  inputNames: Set<string>;
}) {
  const lines = step.code.split("\n").length;
  return (
    <>
      <span>
        Python · {quickText("lineCount", { count: lines })}
      </span>
      {Object.values(step.inputs).map((value, index) => (
        <ArgPreview key={index} value={value} inputNames={inputNames} />
      ))}
      <Arrow output={output} inputNames={inputNames} />
    </>
  );
}

function RunTaskSummary({ step, inputNames }: { step: RunTaskStep; inputNames: Set<string> }) {
  const name = useTaskNames().get(step.task);
  const given = Object.values(step.inputs).slice(0, 2);
  return (
    <>
      <span>{quickText("runs")}</span>
      <span className="font-medium text-[var(--fg)]">{name ? `“${name}”` : quickText("anotherTask")}</span>
      {given.length > 0 && <span>{quickText("with")}</span>}
      {given.map((value, index) => (
        <ArgPreview key={index} value={value} inputNames={inputNames} />
      ))}
      <Arrow output={step.save_as} inputNames={inputNames} />
    </>
  );
}

export function StepSummary({ step, inputNames }: { step: WorkflowStep; inputNames: Set<string> }) {
  const output = stepOutput(step);
  if (step.kind === "tool") {
    const shown = Object.entries(step.args)
      .filter(([, value]) => typeof value === "string")
      .slice(0, 2);
    return (
      <>
        <span>{toolLabel(step.tool)}</span>
        {shown.map(([key, value]) => (
          <span key={key} className="inline-flex min-w-0 max-w-full items-baseline gap-1">
            <span className="text-[var(--muted)]">{key}</span>
            <ArgPreview value={value} inputNames={inputNames} />
          </span>
        ))}
        <Irreversible on={step.irreversible} />
        <Arrow output={output} inputNames={inputNames} />
      </>
    );
  }
  if (step.kind === "script") return <ScriptSummary step={step} output={output} inputNames={inputNames} />;
  if (step.kind === "llm") {
    return (
      <>
        <span>{quickText("returns24")}</span>
        <span className="font-mono text-[12px] text-[var(--fg)]">{step.fields.map((f) => f.name).join(", ")}</span>
        <Arrow output={output} inputNames={inputNames} />
      </>
    );
  }
  if (step.kind === "agent") return <AgentSummary step={step} output={output} inputNames={inputNames} />;
  if (step.kind === "ask") return <AskSummary step={step} output={output} inputNames={inputNames} />;
  if (step.kind === "wait") return <WaitSummary step={step} output={output} inputNames={inputNames} />;
  if (step.kind === "remember") return <RememberSummary step={step} inputNames={inputNames} />;
  if (step.kind === "run_task") return <RunTaskSummary step={step} inputNames={inputNames} />;
  if (step.kind === "parallel") return <span>{quickText("atTheSameTime", { v1: step.lanes.map((l) => l.label).join(", ") })}</span>;
  if (step.kind === "check") {
    return (
      <>
        <Conditions conditions={step.conditions} match={step.match} inputNames={inputNames} />
        <span>{step.otherwise === "end" ? quickText("otherwiseEndQuietly") : quickText("otherwiseStop")}</span>
      </>
    );
  }
  if (step.kind === "branch") {
    return (
      <>
        <span>{plainText("if890")}</span>
        <Conditions conditions={step.conditions} match={step.match} inputNames={inputNames} />
      </>
    );
  }
  if (step.kind === "choice") {
    return (
      <>
        <span>{quickText("goesBy")}</span>
        <Chosen name={step.value} missing={plainText("aValue")} inputNames={inputNames} />
        <span>· {step.cases.map((c) => `“${c.is}”`).join(", ")}{quickText("orAnythingElse")}</span>
      </>
    );
  }
  if (step.kind === "loop") {
    return (
      <>
        <span>{editText("forEach")}</span>
        <VarToken name={step.item} isInput={false} />
        <span>{quickText("in")}</span>
        <Chosen name={step.over} missing={quickText("aList")} inputNames={inputNames} />
        {step.collect && (
          <>
            <span>{quickText("keeps35")}</span>
            <VarToken name={step.collect} isInput={false} />
          </>
        )}
        <Arrow output={output} inputNames={inputNames} />
      </>
    );
  }
  return (
    <>
      <span>{quickText("pausesForYourApproval")}</span>
      {step.when.length > 0 && (
        <span className="inline-flex items-baseline gap-1.5">
          {quickText("onlyWhen")} <Conditions conditions={step.when} match={step.match} inputNames={inputNames} />
        </span>
      )}
    </>
  );
}
