import { runText } from "../../lib/runCopy";
import { useEffect, useState, type ReactNode } from "react";
import { capitalize, formatRunTime, runDuration, runSourceLabel } from "../../lib/runLabels";
import {
  describeCheckResult,
  agentUsage,
  KIND_COLOR,
  KIND_LABEL,
  stepDuration,
  summarizeOutput,
} from "../../lib/workflowLabels";
import type { CalledTask, ScheduledRun, ScheduledTask } from "../../types/settings";
import {
  loopProgress,
  passStatus,
  recordKey,
  recordMap,
  stoppedInside,
  type LoopProgress,
} from "../../lib/workflowProgress";
import { passShowing } from "./workflowRunMap";
import { runArms } from "./runArms";
import { calledWorkflow, runStepTitle, waitingInside } from "./calledRun";
import { everyStep, placeSteps } from "../../lib/workflowTree";
import type { LoopStep, StepRecord, Workflow, WorkflowStep } from "../../types/workflow";
import { CheckIcon, ChevronDownIcon, ClockIcon, SparkIcon } from "../icons";
import { Screenshot } from "./Screenshot";
import { InvestigationLink } from "./InvestigationLink";
import { StepOutput } from "./StepOutput";
import { AgentToolsUsed, RunApprovals } from "./AgentActivity";
import { primaryButton, secondaryButton } from "../../lib/formStyles";
import { WaitingCard } from "./WaitingCard";
import type { AnswerValues } from "./PauseCards";
import { answeredWords, untilWords, waitedWords } from "./pauseWords";
import { memoryPreview } from "./memoryWords";
import { FailedCard, type FailedContext } from "./FailedCard";
import { RunReportCard } from "./RunReportCard";
import { StatusDot } from "./StatusDot";

/** An answer to a waiting step: an ask step's values with it. */
export type WorkflowAnswer = [approved: boolean, note: string, values?: AnswerValues];
import { ViewToggle } from "./ViewToggle";
import { SelectMenu } from "../SelectMenu";
import { WorkflowCanvas } from "./WorkflowCanvas";
import { RunInputs, Sites } from "./RunInputs";
import { RunDetails, RunSummary } from "./RunSummary";
import { loadTaskView, saveTaskView, type TaskView } from "./taskView";
import { getProviders, providerModelIds } from "../../lib/rest";

type RowStatus = StepRecord["status"] | "not_reached" | "stopped" | "recovered";

const RUNNING_LABEL: Partial<Record<WorkflowStep["kind"], string>> = {
  get llm() { return runText("askingTheModel"); },
  get agent() { return runText("workingOnIt"); },
  get run_task() { return runText("runningItsTask"); },
  get parallel() { return runText("runningItsLanes"); },
};

interface RunContext extends FailedContext {
  run: ScheduledRun;
  records: Map<string, StepRecord>;
  onAnswer: (...answer: WorkflowAnswer) => Promise<string | null>;
  /** The step picked on the run's canvas: loops open on a pass it ran in. */
  focus: string | null;
}

function branchArm(record: StepRecord | undefined): "then" | "otherwise" | null {
  const arm = (record?.output as { arm?: string } | null | undefined)?.arm;
  return arm === "then" || arm === "otherwise" ? arm : null;
}

function triesWords(record: StepRecord | undefined): string {
  const attempts = record?.attempts ?? 1;
  return attempts > 1 ? runText("afterTries", { v1: attempts }) : "";
}

const RECOVERED_SUMMARY: Record<NonNullable<StepRecord["recovered"]>, string> = {
  get skipped() { return runText("failedSkipped"); },
  get fallback() { return runText("failedRanOtherStepsInIts"); },
  get item_skipped() { return runText("failedThisItemWasSkipped"); },
  get added() { return runText("failedTheRunAddedStepsFor"); },
};

function rowSummary(step: WorkflowStep, record: StepRecord | undefined, status: RowStatus, ran?: CalledTask): string {
  if (status === "recovered" && record?.recovered) return `${RECOVERED_SUMMARY[record.recovered]}${triesWords(record)}`;
  if (status === "not_reached") return runText("notReached");
  if (status === "pending") return runText("upNext");
  if (status === "stopped") return runText("stoppedHere");
  if (step.kind === "loop") {
    const progress = loopProgress(record);
    if (!progress) return status === "running" ? runText("starting") : "";
    const items = runText("items", { count: progress.total });
    const skipped = progress.skipped.length ? runText("skipped", { v1: progress.skipped.length }) : "";
    if (status === "done") return runText("wentThrough", { v1: items, v2: skipped });
    if (status === "failed") return runText("stoppedAtItemOf", { v1: progress.done + 1, v2: progress.total });
    if (status === "waiting") return runText("waitingAtItemOf", { v1: progress.done + 1, v2: progress.total });
    return runText("ofDone", { v1: progress.done, v2: items });
  }
  if (status === "running" && record?.error) return runText("tryingAgain", { v1: record.error });
  if (status === "running" && (record?.attempts ?? 1) > 1) return runText("try", { v1: record?.attempts ?? 1 });
  if (status === "running") return RUNNING_LABEL[step.kind] ?? runText("running");
  if (status === "failed") return runText("stoppedInside");
  if (status === "waiting") return runText("waitingInside");
  if (status === "skipped") return runText("skippedItsConditionDidnTHold");
  if (step.kind === "branch" && record?.checks?.length) {
    const first = record.checks[0];
    const arm = branchArm(record) === "then" ? runText("tookThen") : runText("tookOtherwise");
    return `${arm} · ${describeCheckResult(step.conditions[0].op, first.held, first.left, first.right)}`;
  }
  if (step.kind === "choice") {
    const arm = (record?.output as { arm?: string } | null | undefined)?.arm ?? "";
    const index = arm.startsWith("case:") ? Number(arm.slice(5)) : -1;
    return index >= 0 && step.cases[index] ? runText("tookPath", { v1: index + 1, v2: step.cases[index].is }) : runText("tookOtherwise");
  }
  if (step.kind === "check" && record?.checks?.length) {
    // A check that ended the run with nothing to do (decision 0034) is done, not passed.
    const missed = step.otherwise === "end" ? record.checks.findIndex((c) => !c.held) : -1;
    const at = Math.max(missed, 0);
    const shown = record.checks[at];
    const result = describeCheckResult(step.conditions[at]?.op ?? "eq", missed < 0, shown.left, shown.right);
    return missed >= 0 ? runText("nothingToDoEndedTheRun", { v1: result }) : runText("passed", { v1: result });
  }
  if (step.kind === "remember") {
    const kept = (record?.output as { value?: unknown } | null | undefined)?.value;
    return runText("keptForTheNextRun", { v1: memoryPreview(kept) });
  }
  if (step.kind === "approval") return record?.note ? runText("approved", { v1: record.note }) : runText("approvedWithoutNote");
  if (step.kind === "ask") return answeredWords(step, record?.output, record?.note);
  if (step.kind === "wait") return waitedWords(step, record?.output);
  if (step.kind === "parallel" && status === "done") return runText("allLanesEnded", { v1: step.lanes.length, v2: triesWords(record) });
  if (step.kind === "run_task" && ran) {
    const version = ran.version ? runText("version", { v1: ran.version }) : "";
    return runText("ran", { v1: ran.name, v2: version, v3: summarizeOutput(record?.output) });
  }
  const usage = step.kind === "agent" ? agentUsage(record?.agent) : null;
  const summary = usage ? `${usage} · ${summarizeOutput(record?.output)}` : summarizeOutput(record?.output);
  const attempts = record?.attempts ?? 1;
  return attempts > 1 ? runText("workedOnTry", { v1: attempts, v2: summary }) : summary;
}

function Nested({
  label,
  color,
  note,
  children,
}: {
  label: string;
  color: string;
  note?: string;
  children: ReactNode;
}) {
  return (
    <section
      aria-label={label}
      className="rounded-lg border-l-2 py-2 pl-3 pr-2"
      style={{
        borderLeftColor: `color-mix(in srgb, ${color} 55%, transparent)`,
        backgroundColor: `color-mix(in srgb, ${color} 4%, transparent)`,
      }}
    >
      <div className="mb-2 flex items-baseline gap-2 text-xs">
        <span className="font-semibold uppercase tracking-[0.08em]" style={{ color }}>
          {label}
        </span>
        {note && <span className="min-w-0 truncate text-[var(--muted)]">{note}</span>}
      </div>
      {children}
    </section>
  );
}

function stepCount(steps: WorkflowStep[]): string {
  const count = placeSteps(steps).length;
  return runText("stepCount", { count });
}

function RunArms({
  step,
  record,
  path,
  ctx,
}: {
  step: WorkflowStep;
  record: StepRecord | undefined;
  path: number[];
  ctx: RunContext;
}) {
  const shape = runArms(step, record);
  if (!shape) return null;
  return (
    <div className="flex flex-col gap-2">
      {shape.arms.map(({ arm, label, steps, color }) => {
        if (shape.taken.includes(arm)) {
          return (
            <Nested key={arm} label={label} color={color}>
              {steps.length > 0 ? (
                <RunList steps={steps} path={path} ctx={ctx} />
              ) : (
                <p className="text-[13px] text-[var(--muted)]">{runText("nothingToDoHere")}</p>
              )}
            </Nested>
          );
        }
        return (
          <p key={arm} className="flex items-baseline gap-2 pl-3.5 text-[13px] text-[var(--muted)]">
            <span className="text-xs font-semibold uppercase tracking-[0.08em]">{label}</span>
            <span>
              {stepCount(steps)} · {shape.idle}
            </span>
          </p>
        );
      })}
    </div>
  );
}

const PASS_TINT: Record<string, string> = {
  done: "var(--success)",
  failed: "var(--danger)",
  waiting: "var(--warning)",
  running: "var(--accent)",
  recovered: "var(--warning)",
};

function defaultPass(step: LoopStep, path: number[], progress: LoopProgress, ctx: RunContext): number {
  let latest = 0;
  for (let index = 0; index < progress.total; index++) {
    const status = passStatus(step, [...path, index], ctx.records);
    if (status === "failed" || status === "waiting") return index;
    if (status !== "not_reached") latest = index;
  }
  return latest;
}

function LoopPasses({
  step,
  record,
  path,
  ctx,
}: {
  step: LoopStep;
  record: StepRecord | undefined;
  path: number[];
  ctx: RunContext;
}) {
  const progress = loopProgress(record);
  const [chosen, setChosen] = useState<number | null>(null);
  if (!progress || progress.total === 0) {
    return (
      <p className="pl-3.5 text-[13px] text-[var(--muted)]">
        {progress ? runText("theListWasEmptySoNothing") : runText("forEach", { v1: stepCount(step.steps), v2: step.item })}
      </p>
    );
  }
  const focused = ctx.focus === null ? null : passShowing(ctx.run, ctx.focus, path);
  const selected = Math.min(chosen ?? focused ?? defaultPass(step, path, progress, ctx), progress.total - 1);
  const label = progress.items[selected];
  return (
    <Nested
      label={runText("itemOf", { v1: selected + 1, v2: progress.total })}
      color="var(--kind-loop)"
      note={label ? `${step.item} = ${label}` : undefined}
    >
      <div role="tablist" aria-label={runText("itemsOf", { v1: step.title })} className="mb-3 flex flex-wrap gap-1">
        {Array.from({ length: progress.total }, (_, index) => {
          const status = passStatus(step, [...path, index], ctx.records);
          const tint = PASS_TINT[status];
          const active = index === selected;
          const strength = active ? 18 : 10;
          const style = tint
            ? { color: tint, backgroundColor: `color-mix(in srgb, ${tint} ${strength}%, transparent)` }
            : { color: "var(--muted)" };
          return (
            <button
              key={index}
              type="button"
              role="tab"
              aria-selected={active}
              title={progress.items[index]}
              className={`h-6 min-w-6 rounded-md px-1.5 text-xs tabular-nums transition-colors ${
                active ? "font-semibold ring-1 ring-[var(--fg)]" : "hover:bg-[var(--card-bg)]"
              }`}
              style={style}
              onClick={() => setChosen(index)}
            >
              {index + 1}
            </button>
          );
        })}
      </div>
      <RunList steps={step.steps} path={[...path, selected]} ctx={ctx} />
    </Nested>
  );
}

/** The steps of the task a step ran, under it: open while they go on or stopped, a click away once done. */
function CalledSteps({ stepId, status, path, ctx }: { stepId: string; status: RowStatus; path: number[]; ctx: RunContext }) {
  const [open, setOpen] = useState(false);
  const called = ctx.run.called?.[stepId];
  const workflow = calledWorkflow(ctx.run, stepId);
  if (!called || !workflow) return null;
  const label = `“${called.name}”`;
  const note = called.version ? runText("versionLabel", { v1: label, v2: called.version }) : label;
  if (status === "done" && !open) {
    return (
      <button
        type="button"
        className="self-start pl-3.5 text-[13px] text-[var(--muted)] hover:text-[var(--fg)]"
        onClick={() => setOpen(true)}
      >
        {runText("showSteps", { steps: stepCount(workflow.steps), label })}
      </button>
    );
  }
  return (
    <Nested label={runText("itsTask")} color="var(--kind-task)" note={note}>
      <RunList steps={workflow.steps} path={path} ctx={ctx} />
    </Nested>
  );
}

function StepRow({
  step,
  path,
  last,
  upNext,
  ctx,
}: {
  step: WorkflowStep;
  path: number[];
  last: boolean;
  upNext: boolean;
  ctx: RunContext;
}) {
  const record = ctx.records.get(recordKey(step.id, path));
  const stopped = record?.status === "running" && ctx.run.status !== "running";
  const status: RowStatus = stopped
    ? (step.kind === "run_task" && waitingInside(step.id, ctx.run)) ||
      (step.kind === "parallel" && stoppedInside(step, ctx.run))
      ? "waiting"
      : "stopped"
    : record?.status === "failed" && record.recovered
      ? "recovered"
      : (record?.status ?? (upNext ? "pending" : "not_reached"));
  const [open, setOpen] = useState(step.kind === "llm" || step.kind === "agent");
  const duration = stepDuration(record?.started_at ?? null, record?.finished_at ?? null);
  const blockStopped = stoppedInside(step, ctx.run);
  const hasOutput =
    status === "done" &&
    record?.output !== null &&
    record?.output !== undefined &&
    step.kind !== "approval" &&
    step.kind !== "branch" &&
    step.kind !== "parallel" &&
    step.kind !== "loop";
  const muted = status === "not_reached" || status === "pending" || status === "skipped";
  const showCard = !blockStopped && (status === "failed" || status === "waiting");
  const summary = rowSummary(step, record, status, ctx.run.called?.[step.id]);

  return (
    <li className="flex gap-3.5" data-run-step={step.id}>
      <div className="flex w-[22px] shrink-0 flex-col items-center">
        <StatusDot status={status} />
        {!last && <span className="min-h-3.5 w-px flex-1 bg-[var(--border)]" />}
      </div>
      <div className={`flex min-w-0 flex-1 flex-col gap-2.5 ${last ? "pb-1" : "pb-4"}`}>
        {showCard && status === "failed" && <FailedCard step={step} record={record} ctx={ctx} />}
        {showCard && status === "waiting" && <WaitingCard step={step} record={record} onAnswer={ctx.onAnswer} />}
        {!showCard && (
          <>
            <div className="flex min-w-0 items-baseline gap-2.5">
              <span
                className={`min-w-0 max-w-[60%] shrink-0 truncate text-sm ${muted ? "text-[var(--muted)]" : "font-medium"}`}
                title={step.title}
              >
                {step.title}
              </span>
              {(step.kind === "llm" || step.kind === "agent") && status === "done" && (
                <span
                  className="shrink-0 rounded-full px-2 py-px text-xs"
                  style={{
                    color: KIND_COLOR[step.kind],
                    backgroundColor: `color-mix(in srgb, ${KIND_COLOR[step.kind]} 13%, transparent)`,
                  }}
                >
                  {KIND_LABEL[step.kind]}
                </span>
              )}
              <span className="min-w-0 flex-1 truncate text-[13px] text-[var(--muted)]" title={summary}>
                {summary}
              </span>
              {duration && <span className="shrink-0 text-xs tabular-nums text-[var(--muted)]">{duration}</span>}
              {hasOutput && (
                <button
                  type="button"
                  aria-expanded={open}
                  aria-label={open ? runText("hideOutputOf", { v1: step.title }) : runText("showOutputOf", { v1: step.title })}
                  className="flex h-6 w-6 shrink-0 items-center justify-center self-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
                  onClick={() => setOpen((v) => !v)}
                >
                  <ChevronDownIcon
                    className={`h-3.5 w-3.5 transition-transform motion-reduce:transition-none ${open ? "rotate-180" : ""}`}
                  />
                </button>
              )}
              {/* Keeps the times in one column whether or not a row has output to open. */}
              {!hasOutput && <span className="w-6 shrink-0" />}
            </div>
            {hasOutput && open && <StepOutput value={record?.output} />}
            {hasOutput && open && step.kind === "agent" && <AgentToolsUsed activity={record?.agent} />}
          </>
        )}
        <RunArms step={step} record={record} path={path} ctx={ctx} />
        {step.kind === "loop" && <LoopPasses key={ctx.focus ?? ""} step={step} record={record} path={path} ctx={ctx} />}
        {step.kind === "run_task" && <CalledSteps stepId={step.id} status={status} path={path} ctx={ctx} />}
      </div>
    </li>
  );
}

function RunList({ steps, path, ctx }: { steps: WorkflowStep[]; path: number[]; ctx: RunContext }) {
  const firstOpen =
    ctx.run.status === "running" ? steps.findIndex((step) => !ctx.records.has(recordKey(step.id, path))) : -1;
  const previousDone = firstOpen > 0 && ctx.records.get(recordKey(steps[firstOpen - 1].id, path))?.status !== "running";
  return (
    <ol className="flex flex-col">
      {steps.map((step, index) => (
        <StepRow
          key={step.id}
          step={step}
          path={path}
          last={index === steps.length - 1}
          upNext={index === firstOpen && (index === 0 ? path.length === 0 : previousDone)}
          ctx={ctx}
        />
      ))}
    </ol>
  );
}

type RunViewMode = "steps" | "canvas";

const RUN_VIEWS: { view: RunViewMode; label: string }[] = [
  { view: "steps", get label() { return runText("steps"); } },
  { view: "canvas", get label() { return runText("overview"); } },
];

const PAGE_VIEWS: { view: TaskView; label: string }[] = [
  { view: "simple", get label() { return runText("simple"); } },
  { view: "detailed", get label() { return runText("detailed"); } },
];

interface WorkflowRunViewProps {
  task: ScheduledTask;
  run: ScheduledRun;
  workflow: Workflow;
  onRetry: (stepId?: string) => Promise<string | null>;
  onAnswer: (...answer: WorkflowAnswer) => Promise<string | null>;
  onEditStep: (stepId: string) => void;
  onStop: () => Promise<string | null>;
  /** Opens a conversation looking into this failed run, with `model`
   * (null: the default); resolves to an error message, or null. */
  onInvestigate: (model: string | null) => Promise<string | null>;
}

function useModels(enabled: boolean): string[] {
  const [models, setModels] = useState<string[]>([]);
  useEffect(() => {
    if (!enabled) return;
    getProviders()
      .then((providers) => setModels(providerModelIds(providers)))
      .catch(() => setModels([]));
  }, [enabled]);
  return models;
}

/** How the run stands, and what can be done about it, above the steps. */
/** A run that is going, or waiting at a wait step to go on by itself: what it is at, and Stop. */
function GoingBanner({
  run,
  workflow,
  busy,
  error,
  onStop,
}: Pick<WorkflowRunViewProps, "run" | "workflow"> & { busy: boolean; error: string | null; onStop: () => void }) {
  const current = run.steps.findLast((r) => r.status === (run.status === "waiting" ? "waiting" : "running"));
  const until = current?.pause?.until;
  return (
    <div className="flex flex-col gap-2.5 rounded-xl border border-[var(--border)] px-4 py-3 text-sm" data-testid="run-banner">
      <div className="flex items-center gap-3">
        {run.status === "waiting" ? (
          <ClockIcon className="h-4 w-4 shrink-0 text-[var(--kind-wait)]" />
        ) : (
          <span className="h-3.5 w-3.5 shrink-0 animate-spin rounded-full border-2 border-[var(--border)] border-t-[var(--accent)] motion-reduce:animate-none" />
        )}
        {run.status === "waiting" ? (
          <span className="min-w-0 flex-1">
            <span className="font-medium">{runStepTitle(workflow, run, current?.step_id)}</span> {runText("isWaiting")}
            {current?.pause?.path ? runText("forAFile") : until ? runText("until", { v1: untilWords(until) }) : ""} {runText("theRunGoesOnByItself")}
          </span>
        ) : (
          <span className="min-w-0 flex-1 truncate">
            {run.queued ? runText("waitingForBrowser") : runText("runningWithStep", { v1: current ? ` · ${runStepTitle(workflow, run, current.step_id)}` : "" })}
          </span>
        )}
        <button type="button" aria-label={runText("stopRun")} title={runText("stopRun")} className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-[var(--fg)] hover:bg-[var(--card-bg)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--accent)] disabled:opacity-40" disabled={busy} onClick={onStop}>
          <span aria-hidden="true" className="h-3.5 w-3.5 rounded-[2px] bg-current" />
        </button>
      </div>
      {error && <p className="text-[13px] text-[var(--danger)]">{error}</p>}
    </div>
  );
}

/** A finished run: what it wrote, or that a check found nothing to do (decision 0034). */
function CompletedBanner({ run, workflow, box }: { run: ScheduledRun; workflow: Workflow; box: string }) {
  if (run.quiet) {
    const ended = run.steps.find((r) => r.note?.startsWith("Nothing to do"));
    const row = run.quiet > 1 ? runText("theLastRunsFoundNothing", { v1: run.quiet }) : "";
    return (
      <div className={`${box} border-[var(--border)] text-[var(--muted)]`} data-testid="run-banner">
        <span>
          <span className="font-medium text-[var(--fg)]">{runText("nothingNew")}</span> --{" "}
          {ended ? runText("found", { v1: runStepTitle(workflow, run, ended.step_id) }) : runText("aCheckFound")} {runText("nothingToDoSoTheRun")}{row}
        </span>
      </div>
    );
  }
  if (!run.files?.length) return null;
  return (
    <div
      className={`${box} border-[color-mix(in_srgb,var(--success)_40%,transparent)] bg-[color-mix(in_srgb,var(--success)_5%,transparent)]`}
      data-testid="run-banner"
    >
      <div className="flex items-center gap-2 font-medium">
        <CheckIcon className="h-4 w-4 text-[var(--success)]" strokeWidth={3} />
        {runText("completed")}
      </div>
      <ul className="flex flex-col gap-1">
        {run.files.map((file) => (
          <li key={file.path} className="flex min-w-0 gap-2 text-[13px]">
            <span className="min-w-0 truncate" title={file.path}>
              {file.path}
            </span>
            {file.rows !== undefined && file.columns !== undefined && (
              <span className="shrink-0 tabular-nums text-[var(--muted)]">
                {file.rows} {runText("rows")} {file.columns} {runText("columns")}
              </span>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function RunBanner({
  run,
  workflow,
  onStop,
  onInvestigate,
}: Pick<WorkflowRunViewProps, "run" | "workflow" | "onStop" | "onInvestigate">) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [model, setModel] = useState("");
  const failedRecord = run.steps.findLast((r) => r.status === "failed");
  const models = useModels(run.status === "failed" && failedRecord !== undefined);
  const act = async (action: () => Promise<string | null>) => {
    setBusy(true);
    setError(await action());
    setBusy(false);
  };
  const box = "flex flex-col gap-2.5 rounded-xl border px-4 py-3 text-sm";

  if (run.status === "running" || run.status === "waiting") {
    return <GoingBanner run={run} workflow={workflow} busy={busy} error={error} onStop={() => act(onStop)} />;
  }
  if (run.status === "needs_approval") {
    const waiting = run.steps.findLast((r) => r.status === "waiting");
    return (
      <div
        className={`${box} border-[color-mix(in_srgb,var(--warning)_45%,transparent)] bg-[color-mix(in_srgb,var(--warning)_8%,transparent)]`}
        data-testid="run-banner"
      >
        <div className="flex items-center gap-2.5">
          <ClockIcon className="h-4 w-4 shrink-0 text-[var(--warning)]" />
          <span>
            {waiting?.permission?.kind === "sign_in" ? runText("needsYouToSignIn") : waiting?.permission ? runText("needsYourOk") : waiting?.pause ? runText("waitingForYourAnswer") : runText("waitingForYou")} {runText("at")}{" "}
            <span className="font-medium">{runStepTitle(workflow, run, waiting?.step_id)}</span> {runText("answerItBelowToGoOn")}
          </span>
        </div>
      </div>
    );
  }
  if (run.status === "stopped") {
    const at = run.steps.findLast((r) => r.status === "running");
    return (
      <div className={`${box} border-[var(--border)] text-[var(--muted)]`} data-testid="run-banner">
        {runText("stopped")}{at ? runText("stoppedAtStep", { v1: runStepTitle(workflow, run, at.step_id) }) : ""}{runText("nothingAfterThatRan")}
      </div>
    );
  }
  if (run.status === "completed") return <CompletedBanner run={run} workflow={workflow} box={box} />;
  if (run.status === "failed" && failedRecord) {
    return (
      <div
        className={`${box} border-[color-mix(in_srgb,var(--danger)_40%,transparent)] bg-[color-mix(in_srgb,var(--danger)_5%,transparent)]`}
        data-testid="run-banner"
      >
        <div className="flex flex-wrap items-start gap-3">
          <div className="min-w-0 flex-1">
            <div className="font-medium">{runText("failedAt")} {runStepTitle(workflow, run, failedRecord.step_id)}</div>
            {failedRecord.error && (
              <div className="mt-0.5 line-clamp-4 break-words text-[13px] text-[var(--muted)]">
                {failedRecord.error}
              </div>
            )}
            <div className="mt-1 text-[13px] text-[var(--muted)]">
              {runText("theRunStoppedThereSoNothing")}
            </div>
          </div>
          {run.screenshot && <Screenshot name={run.screenshot} alt={runText("thePageWhenTheStepFailed")} />}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <InvestigationLink run={run} buttonClass={primaryButton} />
          <button
            type="button"
            className={run.investigation ? secondaryButton : primaryButton}
            disabled={busy}
            onClick={() => act(() => onInvestigate(model || null))}
          >
            <span className="flex items-center gap-1.5">
              <SparkIcon className="h-3.5 w-3.5" />
              {run.investigation ? runText("lookIntoItAgain") : runText("letAiLookIntoIt")}
            </span>
          </button>
          <SelectMenu
            ariaLabel={runText("modelToLookIntoIt")}
            variant="field"
            triggerClassName="h-8 py-0 text-[13px]"
            value={model}
            options={[{ value: "", label: runText("defaultModel") }, ...models.map((m) => ({ value: m, label: m.split(":", 2)[1] ?? m }))]}
            onChange={setModel}
          />
          <span className="text-[13px] text-[var(--muted)]">
            {runText("opensANewConversationThatReproduces")}
          </span>
        </div>
        {error && <p className="text-[13px] text-[var(--danger)]">{error}</p>}
      </div>
    );
  }
  return null;
}

/** A run that stopped without a failed step to retry: the way on is to continue it. */
function CrashedBox({ run, onRetry }: Pick<WorkflowRunViewProps, "run" | "onRetry">) {
  const [retrying, setRetrying] = useState(false);
  const [crashError, setCrashError] = useState<string | null>(null);
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-[var(--border)] px-4 py-3 text-sm">
      <span className="min-w-0 flex-1">{run.error ?? runText("thisRunStoppedBeforeItFinished")}</span>
      <button
        type="button"
        disabled={retrying}
        className={primaryButton}
        onClick={async () => {
          setRetrying(true);
          setCrashError(await onRetry());
          setRetrying(false);
        }}
      >
        {runText("continueTheRun")}
      </button>
      {crashError && <p className="w-full text-[13px] text-[var(--danger)]">{crashError}</p>}
    </div>
  );
}

/** One workflow run, step by step (the Run artboard of
 * https://claude.ai/artifact/4G5JyZ3r4tMPF6QcFG3Vj1): what each step did,
 * where it stopped and why, and the way on from there. A branch shows the
 * arm it took; a loop shows one item's pass at a time. */
export function WorkflowRunView({
  task,
  run,
  workflow,
  onRetry,
  onAnswer,
  onEditStep,
  onStop,
  onInvestigate,
}: WorkflowRunViewProps) {
  const duration = runDuration(run);
  const crashed = run.status === "failed" && !run.steps.some((record) => record.status === "failed");
  const [view, setView] = useState<RunViewMode>("steps");
  const [focus, setFocus] = useState<string | null>(null);
  // The task page's switch: whoever reads tasks in full reads runs in full too.
  const [page, setPage] = useState<TaskView>(loadTaskView);
  const ctx: RunContext = {
    workflow,
    run,
    records: recordMap(run),
    numbers: new Map(placeSteps(everyStep(workflow)).map((placed) => [placed.step.id, placed.number])),
    inputNames: new Set(workflow.inputs.map((input) => input.name)),
    onRetry,
    onAnswer,
    onEditStep,
    focus,
  };

  const choosePage = (next: TaskView) => {
    setPage(next);
    saveTaskView(next);
  };

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto flex w-full max-w-[760px] flex-col gap-6 px-4 pb-16 pt-5">
        <div className="flex flex-col gap-2">
          <div className="flex items-center gap-3">
            <div className="min-w-0 flex-1 text-[13px] text-[var(--muted)]">
              {runText("run")} {capitalize(formatRunTime(run.started_at))} · {runSourceLabel(run)}
              {duration && ` · ${duration}`}
              <span className="sr-only">{runText("taskOf", { name: task.name })}</span>
            </div>
            <ViewToggle label={runText("pageView")} views={PAGE_VIEWS} value={page} onChange={choosePage} />
          </div>
          {page === "detailed" && <RunInputs workflow={workflow} run={run} />}
        </div>
        {page === "simple" && <RunSummary ctx={{ ...ctx, onStop, onInvestigate }} />}
        {page === "simple" && crashed && <CrashedBox run={run} onRetry={onRetry} />}
        {page === "simple" ? (
          <RunDetails>
            <RunInputs workflow={workflow} run={run} />
            <Sites run={run} />
            <RunApprovals key={run.thread_id} run={run} />
            <button
              type="button"
              className="self-start text-[13px] text-[var(--muted)] hover:text-[var(--fg)] hover:underline"
              onClick={() => choosePage("detailed")}
            >
              {runText("whatEachStepGotAndDid")}
            </button>
          </RunDetails>
        ) : (
          <>
            <RunBanner run={run} workflow={workflow} onStop={onStop} onInvestigate={onInvestigate} />
            <InvestigationLink run={run} />
            <RunReportCard triggerId={task.trigger_id} run={run} onInvestigate={onInvestigate} />
            <Sites run={run} />
            <RunApprovals key={run.thread_id} run={run} />
            {crashed && <CrashedBox run={run} onRetry={onRetry} />}
            <ViewToggle label={runText("runView")} views={RUN_VIEWS} value={view} onChange={setView} />
            {view === "steps" ? (
              <RunList steps={workflow.steps} path={[]} ctx={ctx} />
            ) : (
              <WorkflowCanvas
                workflow={workflow}
                run={run}
                onOpenStep={(stepId) => {
                  setView("steps");
                  setFocus(stepId);
                  // The list is drawn by the time the next frame paints.
                  requestAnimationFrame(() =>
                    document.querySelector(`[data-run-step="${CSS.escape(stepId)}"]`)?.scrollIntoView({ block: "center" }),
                  );
                }}
              />
            )}
          </>
        )}
      </div>
    </div>
  );
}
