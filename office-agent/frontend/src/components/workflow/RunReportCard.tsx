import { formatNumber } from "../../lib/i18n";
import { resultsText } from "../../lib/resultsCopy";
import { useEffect, useState } from "react";
import type { ScheduledRun } from "../../types/settings";
import type { RunReport } from "../../types/workflow";
import { memoryPreview } from "./memoryWords";
import { AUTONOMY_LABEL } from "./AutonomySetting";
import { HealFixesSection } from "./HealFixesSection";
import { AddedStepsSection } from "./AddedStepsSection";

function where(iteration: number[]): string {
  return iteration.length
    ? resultsText("item", { v1: iteration.map((i) => i + 1).join(".") })
    : "";
}

/** Cached input is billed far below new tokens, so a total alone overstates the cost. */
export function tokenLine(tokens: number, cached?: number): string {
  if (!cached) return resultsText("tokens", { v1: formatNumber(tokens) });
  return resultsText("newTokensCached", { v1: formatNumber(tokens - cached), v2: formatNumber(cached) });
}

/** The steps an agent healed while running, and how to keep their fixes (decision 0030). */
function HealedSection({
  report,
  triggerId,
  run,
  onSaved,
  onInvestigate,
}: {
  report: RunReport;
  triggerId: string;
  run: ScheduledRun;
  onSaved: () => void;
  onInvestigate?: (model: string | null) => Promise<string | null>;
}) {
  return (
    <div>
      <div className="font-medium">{resultsText("healedWhileRunning")}</div>
      {report.healed.map((item, index) => (
        <div key={index} className="text-[13px]">
          {item.title}
          {where(item.iteration)}: {item.did}
          <span className="text-[var(--muted)]">
            {item.carried ? resultsText("theSameFixAsAnEarlier") : resultsText("itHadFailed", { v1: item.error })}
          </span>
        </div>
      ))}
      <HealFixesSection
        triggerId={triggerId}
        fixes={report.fixes}
        onSaved={onSaved}
        revising={Boolean(run.investigation)}
        onRevise={onInvestigate && (() => onInvestigate(null))}
      />
    </div>
  );
}

const HOW: Record<NonNullable<RunReport["recovered"]>[number]["how"], string> = {
  get skipped() { return resultsText("skipped426"); },
  get fallback() { return resultsText("ranTheStepsInItsPlace"); },
  get item_skipped() { return resultsText("skippedTheItem"); },
  get added() { return resultsText("theRunAddedStepsForIt"); },
};

/** What went wrong without stopping the run, and what ran because it stopped (decision 0032). */
function FailuresSection({ report }: { report: RunReport }) {
  const recovered = report.recovered ?? [];
  const retried = report.retried ?? [];
  const after = report.after_failure ?? [];
  const tries = new Map(retried.map((item) => [`${item.step_id}:${item.iteration.join(".")}`, item.attempts]));
  const triesOf = (item: { step_id: string; iteration: number[] }) => {
    const count = tries.get(`${item.step_id}:${item.iteration.join(".")}`);
    return count ? resultsText("afterTries", { v1: count }) : "";
  };
  const worked = retried.filter((item) => item.worked);
  return (
    <>
      {recovered.length > 0 && (
        <div data-testid="report-recovered">
          <div className="font-medium">{resultsText("failedWithoutStoppingTheRun")}</div>
          {recovered.map((item, index) => (
            <div key={index} className="text-[13px]">
              {item.title}
              {where(item.iteration)}: {HOW[item.how]}
              {triesOf(item)}
              {item.error && <span className="text-[var(--muted)]"> -- {item.error}</span>}
            </div>
          ))}
        </div>
      )}
      {worked.length > 0 && (
        <div>
          <div className="font-medium">{resultsText("workedWhenTriedAgain")}</div>
          {worked.map((item, index) => (
            <div key={index} className="text-[13px]">
              {item.title}
              {where(item.iteration)}{resultsText("onTry")} {item.attempts}
            </div>
          ))}
        </div>
      )}
      {after.length > 0 && (
        <div>
          <div className="font-medium">{resultsText("ranBecauseTheRunFailed")}</div>
          {after.map((item, index) => (
            <div key={index} className="text-[13px]">
              {item.title}
              {item.status === "failed" ? (
                <span className="text-[var(--danger)]"> {resultsText("itFailedToo")} {item.error}</span>
              ) : (
                <span className="text-[var(--muted)]"> {resultsText("done")}</span>
              )}
            </div>
          ))}
        </div>
      )}
    </>
  );
}

/** The values no person gave: what an agent assumed, and the asks that went on with their
 * defaults because no one answered (decision 0033). */
function DecidedSection({ report }: { report: RunReport }) {
  return (
    <>
      {report.assumed.length > 0 && (
        <div>
          <div className="font-medium">{resultsText("decidedByTheAgent")}</div>
          {report.assumed.map((item, index) => (
            <div key={index} className="text-[13px]">
              {item.title}
              {where(item.iteration)}: {item.values.join("; ")}
            </div>
          ))}
        </div>
      )}
      {report.unanswered.length > 0 && (
        <div>
          <div className="font-medium">{resultsText("noOneAnsweredWentOnWith")}</div>
          {report.unanswered.map((item, index) => (
            <div key={index} className="text-[13px]">
              {item.title}
              {where(item.iteration)}
            </div>
          ))}
        </div>
      )}
    </>
  );
}

const TASK_ENDED: Record<string, string> = { get done() { return resultsText("done370"); }, get failed() { return resultsText("stopped"); }, get running() { return resultsText("notFinished"); } };

/** The tasks its steps ran, and the version of each it ran (decision 0035). */
function TasksSection({ report }: { report: RunReport }) {
  const tasks = report.tasks ?? [];
  if (tasks.length === 0) return null;
  return (
    <div data-testid="report-tasks">
      <div className="font-medium">{resultsText("tasksItRan")}</div>
      {tasks.map((item) => (
        <div key={item.step_id} className="text-[13px]">
          “{item.name}”{item.version ? resultsText("version", { v1: item.version }) : ""}
          <span className="text-[var(--muted)]"> -- {TASK_ENDED[item.status ?? ""] ?? resultsText("notReached")}</span>
        </div>
      ))}
    </div>
  );
}

/** What the run keeps for the next one (decision 0034): only a run that finished keeps it. */
function RememberedSection({ report, kept }: { report: RunReport; kept: boolean }) {
  const remembered = report.remembered ?? [];
  if (remembered.length === 0) return null;
  return (
    <div>
      <div className="font-medium">{kept ? resultsText("keptForTheNextRun") : resultsText("notKeptTheRunDidnT")}</div>
      {remembered.map((item) => (
        <div key={item.step_id} className="min-w-0 truncate text-[13px]">
          {item.label || item.name}: <span className="text-[var(--muted)]">{memoryPreview(item.value)}</span>
        </div>
      ))}
    </div>
  );
}

/** What a finished run did (decision 0030), so a run is trusted by its result. */
export function RunReportCard({
  triggerId,
  run,
  onInvestigate,
}: {
  triggerId: string;
  run: ScheduledRun;
  onInvestigate?: (model: string | null) => Promise<string | null>;
}) {
  const [report, setReport] = useState<RunReport | null>(null);
  const [loads, setLoads] = useState(0);
  useEffect(() => {
    if (run.status === "running") return;
    let live = true;
    fetch(`/api/scheduled-tasks/${triggerId}/runs/${run.run_id}/report`)
      .then((response) => (response.ok ? response.json() : null))
      .then((data: RunReport | null) => live && setReport(data))
      .catch(() => live && setReport(null));
    return () => {
      live = false;
    };
  }, [triggerId, run.run_id, run.status, loads]);
  if (!report) return null;
  const versions = report.versions ?? [];
  const usage = [
    versions.length ? resultsText("version366", { v1: versions.join(", ") }) : null,
    report.tool_calls ? resultsText("agentToolCalls", { v1: report.tool_calls }) : null,
    report.tokens ? tokenLine(report.tokens, report.cached_tokens) : null,
  ].filter(Boolean);
  return (
    <section
      className="flex flex-col gap-2 rounded-xl border border-[var(--border)] px-4 py-3 text-sm"
      data-testid="run-report"
    >
      <div className="text-[13px] text-[var(--muted)]">
        {resultsText("report")} {AUTONOMY_LABEL[report.autonomy]}
        {usage.length > 0 && ` · ${usage.join(" · ")}`}
      </div>
      {report.loops.map((loop) => (
        <div key={loop.step_id}>
          {loop.title}: {loop.done} {resultsText("of")} {loop.total} {resultsText("done370")}
          {loop.skipped ? resultsText("skipped", { v1: loop.skipped }) : ""}
        </div>
      ))}
      {report.ended ? (
        <div>{resultsText("endedAt")}{report.ended.title}{resultsText("nothingToDoThisTime")}</div>
      ) : (
        report.not_done.length === 0 && (report.recovered ?? []).length === 0 && <div>{resultsText("everyStepWasDone")}</div>
      )}
      {report.not_done.length > 0 && (
        <div>
          <div className="font-medium">{resultsText("notDone")}</div>
          {report.not_done.map((item, index) => (
            <div key={index} className="text-[13px]">
              {item.title}
              {where(item.iteration)}
              {item.error && (
                <span className="text-[var(--muted)]"> -- {item.error}</span>
              )}
            </div>
          ))}
        </div>
      )}
      <TasksSection report={report} />
      <FailuresSection report={report} />
      <AddedStepsSection triggerId={triggerId} report={report} onSaved={() => setLoads((n) => n + 1)} />
      <DecidedSection report={report} />
      <RememberedSection report={report} kept={run.status === "completed"} />
      {report.healed.length > 0 && (
        <HealedSection
          report={report}
          triggerId={triggerId}
          run={run}
          onSaved={() => setLoads((n) => n + 1)}
          onInvestigate={onInvestigate}
        />
      )}
      {report.irreversible.length > 0 && (
        <div>
          <div className="font-medium">{resultsText("doneCanTBeUndone")}</div>
          {report.irreversible.map((item, index) => (
            <div key={index} className="text-[13px]">
              {item.title}
              {where(item.iteration)}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
