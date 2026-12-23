import { runText } from "../../lib/runCopy";
import { canvasText } from "../../lib/canvasCopy";
import { useContext, useEffect, useRef, useState } from "react";
import type { WorkflowDraftEntry, WorkflowTestResult } from "../../lib/transcriptGrouping";
import { DraftCardsContext, draftStatus, type Status } from "./draftCards";
import { memoryPreview } from "./memoryWords";
import { runArms } from "./runArms";
import { runMap } from "./workflowRunMap";
import { placeSteps } from "../../lib/workflowTree";
import { primaryButton, secondaryButton } from "../../lib/formStyles";
import {
  AlertCircleIcon,
  CheckCircleIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  FileTextIcon,
  WorkflowIcon,
  XCircleIcon,
} from "../icons";
import { StepKindTile } from "./parts";
import { Screenshot } from "./Screenshot";

function failedTitle(result: WorkflowTestResult): string {
  return result.steps.find((s) => s.id === result.failed_step)?.title ?? result.failed_step ?? canvasText("aStep");
}

function StatusLine({ status }: { status: Status }) {
  const base = "flex min-w-0 items-center gap-1.5 text-[13px]";
  switch (status.kind) {
    case "saved":
      return (
        <span className={`${base} text-[var(--success)]`}>
          <CheckCircleIcon className="h-3.5 w-3.5 shrink-0" />
          <span className="truncate">{canvasText("savedTo")}{status.name}”</span>
        </span>
      );
    case "testing":
      return (
        <span className={`${base} text-[var(--fg)]`} data-testid="draft-testing">
          <span className="h-3 w-3 shrink-0 animate-spin rounded-full border-2 border-[color-mix(in_srgb,var(--fg)_15%,transparent)] border-t-[var(--accent)] motion-reduce:animate-none" />
          {canvasText("testing")} {status.done}/{status.total}
          <span className="ml-1 h-1 w-24 overflow-hidden rounded-full bg-[var(--card-bg)]">
            <span
              className="block h-full rounded-full bg-[var(--accent)] transition-[width]"
              style={{ width: `${status.total ? (100 * status.done) / status.total : 0}%` }}
            />
          </span>
        </span>
      );
    case "passed":
      return (
        <span className={`${base} text-[var(--success)]`}>
          <CheckCircleIcon className="h-3.5 w-3.5 shrink-0" />
          {canvasText("testedEveryStepPassedIn")} {status.result.seconds}{canvasText("s")}
        </span>
      );
    case "approval":
      return (
        <span className={`${base} text-[var(--warning)]`}>
          <AlertCircleIcon className="h-3.5 w-3.5 shrink-0" />
          {canvasText("testedUpToAnApprovalStep")}
        </span>
      );
    case "irreversible":
      return (
        <span className={`${base} text-[var(--warning)]`}>
          <AlertCircleIcon className="h-3.5 w-3.5 shrink-0" />
          <span className="truncate">
            {canvasText("testedUpTo")}{status.result.stopped_before?.title ?? canvasText("aStepThatCanTBe")}{canvasText("whichATestDoesnTSend")}
          </span>
        </span>
      );
    case "failed":
      return (
        <span className={`${base} text-[var(--danger)]`}>
          <XCircleIcon className="h-3.5 w-3.5 shrink-0" />
          <span className="truncate">{canvasText("testFailedAt")}{failedTitle(status.result)}”</span>
        </span>
      );
    default:
      return <span className={`${base} text-[var(--muted)]`}>{canvasText("notTestedYet")}</span>;
  }
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** What a task that remembers would carry to its next run (decision 0034). */
function MemoryEvidence({ result }: { result: WorkflowTestResult }) {
  const kept = Object.entries(result.would_remember ?? {});
  if (!result.ended && kept.length === 0) return null;
  return (
    <div className="rounded-lg border border-[var(--border)] px-3 py-2 text-[13px]" data-testid="draft-test-memory">
      {result.ended && <div>{canvasText("nothingToDoThisTimeA")}</div>}
      {kept.length > 0 && <div className="text-[var(--muted)]">{canvasText("aRealRunWouldKeepFor")}</div>}
      {kept.map(([name, value]) => (
        <div key={name} className="min-w-0 truncate">
          {name}: <span className="text-[var(--muted)]">{memoryPreview(value)}</span>
        </div>
      ))}
    </div>
  );
}

function Evidence({ result }: { result: WorkflowTestResult }) {
  const failed = result.status === "failed";
  const remembers = Boolean(result.ended || result.would_remember);
  if (!failed && result.files.length === 0 && !result.screenshot && !remembers) return null;
  return (
    <div className="mt-3 flex flex-col gap-2.5">
      <MemoryEvidence result={result} />
      {failed && (
        <div className="rounded-lg border border-[color-mix(in_srgb,var(--danger)_35%,transparent)] bg-[color-mix(in_srgb,var(--danger)_6%,transparent)] px-3 py-2 text-[13px]">
          <div className="font-medium">{failedTitle(result)}</div>
          {result.error && (
            <div className="mt-0.5 line-clamp-3 break-words text-[var(--muted)]">{result.error}</div>
          )}
        </div>
      )}
      <div className="flex flex-wrap items-start gap-3">
        {result.files.length > 0 && (
          <ul className="flex min-w-0 flex-1 flex-col gap-1.5" data-testid="draft-test-files">
            {result.files.map((file) => (
              <li key={file.path} className="flex min-w-0 items-center gap-2 text-[13px]">
                <FileTextIcon className="h-3.5 w-3.5 shrink-0 text-[var(--muted)]" />
                <span className="min-w-0 truncate" title={file.path}>
                  {file.path}
                </span>
                <span className="shrink-0 tabular-nums text-[var(--muted)]">
                  {file.rows !== undefined && file.columns !== undefined
                    ? canvasText("rowsColumns", { v1: file.rows, v2: file.columns })
                    : ""}
                  {formatSize(file.size)}
                </span>
              </li>
            ))}
          </ul>
        )}
        {result.screenshot && <Screenshot name={result.screenshot} alt={canvasText("thePageTheTestEndedOn")} />}
      </div>
    </div>
  );
}

function stepMark(status: string | undefined) {
  if (status === "running") return <span aria-label={canvasText("running")} className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-blue-200 border-t-blue-500 motion-reduce:animate-none" />;
  if (status === "not_taken" || status === "skipped") return (
    <svg aria-label={status === "not_taken" ? canvasText("notSelected") : canvasText("skipped")} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" className="h-3.5 w-3.5 shrink-0 text-[var(--muted)]">
      <circle cx="12" cy="12" r="9" /><path d="M8 12h8" />
    </svg>
  );
  if (status === "done") return <CheckCircleIcon className="h-3.5 w-3.5 shrink-0 text-[var(--success)]" />;
  if (status === "failed") return <XCircleIcon className="h-3.5 w-3.5 shrink-0 text-[var(--danger)]" />;
  if (status === "waiting") return <AlertCircleIcon className="h-3.5 w-3.5 shrink-0 text-[var(--warning)]" />;
  return null;
}

function Steps({ entry, result }: { entry: WorkflowDraftEntry; result: WorkflowTestResult | null }) {
  const [open, setOpen] = useState(false);
  const placed = placeSteps(entry.workflow.steps);
  const cards = useContext(DraftCardsContext);
  const test = entry.draftId ? cards.tests.get(entry.draftId) : undefined;
  const progress = test?.running && (!test.toolCallId || test.toolCallId === cards.testProgress?.toolCallId) ? cards.testProgress : null;
  const records = progress?.records ?? result?.records ?? [];
  const states = runMap(entry.workflow, { steps: records, status: test?.running ? "running" : result?.status === "failed" ? "failed" : "completed" });
  const list = useRef<HTMLOListElement>(null);
  const userScrolled = useRef(false);
  useEffect(() => { userScrolled.current = false; }, [progress?.toolCallId]);
  const active = [...states].filter(([, value]) => value.status === "running" || value.status === "waiting").map(([id]) => id).join(",");
  useEffect(() => {
    const container = list.current;
    const item = container?.querySelector('[data-step-state="running"], [data-step-state="waiting"]');
    if (!open || userScrolled.current || !container || !item) return;
    const row = item.getBoundingClientRect(), viewport = container.getBoundingClientRect();
    if (row.top < viewport.top) container.scrollTop += row.top - viewport.top;
    else if (row.bottom > viewport.bottom) container.scrollTop += row.bottom - viewport.bottom;
  }, [open, active]);
  const inputs = entry.workflow.inputs.length;
  const byId = new Map((result?.steps ?? []).map((s) => [s.id, s]));
  const stepById = new Map(placed.map(({ step }) => [step.id, step]));
  const summary = [
    runText("stepCount", { count: placed.length }),
    inputs > 0 ? canvasText("inputs", { count: inputs }) : canvasText("noInputs"),
  ].join(" · ");
  return (
    <div className="mt-3">
      <button
        type="button"
        aria-expanded={open}
        className="-ml-1 flex items-center gap-1 rounded-md px-1 py-0.5 text-[13px] text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
        onClick={() => setOpen((v) => !v)}
      >
        {open ? <ChevronDownIcon className="h-3.5 w-3.5" /> : <ChevronRightIcon className="h-3.5 w-3.5" />}
        {summary}
      </button>
      {open && (
        <ol ref={list} onPointerDown={() => { userScrolled.current = true; }} onWheel={() => { userScrolled.current = true; }} onTouchMove={() => { userScrolled.current = true; }} className="mt-2 flex max-h-[60vh] flex-col gap-1.5 overflow-y-auto">
          {placed.map(({ step, depth, list: branch, loops }) => {
            const tested = byId.get(step.id);
            const current = states.get(step.id);
            const observed = records.length ? current?.status : tested?.status;
            const status = observed === "done" && loops.some(id => states.get(id)?.status === "running") ? "pending" : observed;
            const running = status === "running";
            const parent = branch.parent ? stepById.get(branch.parent) : undefined;
            const path = parent && branch.arm ? runArms(parent, undefined)?.arms.find(arm => arm.arm === branch.arm)?.label : undefined;
            const selected = branch.arm && branch.parent && states.get(branch.parent)?.arms?.includes(branch.arm);
            return (
              <li
                key={step.id}
                data-step-state={status}
                className={`flex min-w-0 min-h-6 items-center gap-2 rounded-md text-[13px] ${running ? "bg-blue-500/5" : ""}`}
                style={{ marginLeft: depth * 16 }}
              >
                <span aria-label={status} className="flex h-5 w-5 shrink-0 items-center justify-center">{stepMark(status) ?? <StepKindTile step={step} size="sm" />}</span>
                <span className={`min-w-0 flex-1 break-words ${running ? "draft-step-sheen" : ""}`}>{step.title}</span>
                {path && <span className="max-w-[35%] text-right text-[10px] text-[var(--muted)]">{path}{status === "not_taken" ? canvasText("notSelected589") : selected ? canvasText("selected") : ""}</span>}
                {status === "waiting" && <span className="text-xs text-[var(--warning)]">{step.kind === "approval" || step.kind === "ask" ? canvasText("waitingForYou") : canvasText("waiting")}</span>}
                {current?.passes && <span className="shrink-0 text-xs tabular-nums text-[var(--muted)]">{current.passes.done}/{current.passes.total ?? "…"}</span>}
                {tested?.seconds != null && (
                  <span className="ml-auto shrink-0 tabular-nums text-xs text-[var(--muted)]">{tested.seconds}{canvasText("s")}</span>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

/** A fixed workflow the model drafted or revised in this conversation,
 * results first: whether its test passed and what it produced. Nothing
 * is saved until the user reviews it and saves. */
function StillWorking() {
  return (
    <span className="flex items-center gap-1.5 text-[13px] text-[var(--muted)]" data-testid="draft-in-the-works">
      <span className="h-3 w-3 shrink-0 animate-spin rounded-full border-2 border-[var(--border)] border-t-[var(--accent)] motion-reduce:animate-none" />
      {canvasText("aiIsStillTestingAndFixing")}
    </span>
  );
}

function ContinueButton({ onContinue }: { onContinue?: () => void }) {
  return (
    <button
      type="button"
      className="rounded-md px-2 py-1.5 text-[13px] text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
      disabled={!onContinue}
      onClick={() => onContinue?.()}
    >
      {canvasText("continueInChat")}
    </button>
  );
}

export function WorkflowDraftCard({ entry }: { entry: WorkflowDraftEntry }) {
  const cards = useContext(DraftCardsContext);
  const superseded = !cards.currentDraftIds.has(entry.id);
  const status = draftStatus(entry, cards);
  const revision = entry.triggerId !== null;
  if (superseded) {
    return (
      <div className="flex min-w-0 items-center gap-2 text-[13px] text-[var(--muted)]">
        <WorkflowIcon className="h-3.5 w-3.5 shrink-0" />
        <span className="min-w-0 truncate">
          {canvasText("earlierDraft")} <span className="text-[var(--fg)]">{entry.name}</span> {canvasText("aNewerOneFollows")}
        </span>
        <button
          type="button"
          disabled={!cards.onReview}
          className="shrink-0 rounded-md px-1.5 py-0.5 hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
          onClick={() => cards.onReview?.(entry)}
        >
          {canvasText("review")}
        </button>
      </div>
    );
  }
  const test = entry.draftId ? cards.tests.get(entry.draftId) : undefined;
  const result = test && !test.running ? test.result : null;
  const busy = status.kind === "testing";
  // Reviewing a version the model is still testing and fixing would save one it may replace.
  const working = cards.inTheWorks.has(entry.id);
  const tested = status.kind === "passed" || status.kind === "approval" || status.kind === "irreversible";

  return (
    <div
      className="rounded-xl border border-[var(--border)] bg-[var(--bg)] p-4"
      data-testid="workflow-draft-card"
      data-draft-card={entry.id}
    >
      <div className="mb-2 flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-[var(--muted)]">
        <WorkflowIcon className="h-3.5 w-3.5" />
        {revision ? canvasText("workflowChanges") : canvasText("fixedWorkflowDraft")}
      </div>
      <div className="font-medium">{entry.name}</div>
      <div className="mt-1">
        <StatusLine status={status} />
      </div>

      {result && <Evidence result={result} />}

      {entry.changes.length > 0 && !revision && (
        <div className="mt-3 text-xs font-medium uppercase tracking-wide text-[var(--muted)]">
          {canvasText("changedSinceTheLastDraft")}
        </div>
      )}
      {entry.changes.length > 0 && (
        <ul className={`${revision ? "mt-3" : "mt-1.5"} flex list-disc flex-col gap-1 pl-5 text-[13px] leading-relaxed marker:text-[var(--muted)]`}>
          {entry.changes.map((change, index) => (
            <li key={index}>{change}</li>
          ))}
        </ul>
      )}

      <Steps entry={entry} result={result} />

      <div className="mt-3.5 flex flex-wrap items-center gap-2">
        {status.kind === "saved" ? (
          <button
            type="button"
            className={secondaryButton}
            disabled={!cards.onOpenTask}
            onClick={() => cards.onOpenTask?.(status.triggerId)}
          >
            {canvasText("openTask")}
          </button>
        ) : working ? (
          <StillWorking />
        ) : (
          <>
            <button
              type="button"
              className={tested || status.kind === "untested" ? primaryButton : secondaryButton}
              disabled={!cards.onReview}
              onClick={() => cards.onReview?.(entry)}
            >
              {revision ? canvasText("reviewChanges") : canvasText("reviewAndSave")}
            </button>
            {entry.draftId && (
              <button
                type="button"
                className={secondaryButton}
                disabled={!cards.onTestAgain || busy}
                onClick={() => cards.onTestAgain?.(entry)}
              >
                {canvasText("testAgain")}
              </button>
            )}
            <ContinueButton onContinue={cards.onContinue} />
          </>
        )}
        {entry.notes.length > 0 && status.kind !== "saved" && !working && (
          <span className="ml-auto flex items-center gap-1.5 text-[13px] text-[var(--muted)]">
            <AlertCircleIcon className="h-3.5 w-3.5 text-[var(--warning)]" />
            {canvasText("notes", { count: entry.notes.length })}
          </span>
        )}
      </div>
    </div>
  );
}
