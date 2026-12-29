import { controlsText } from "../../lib/controlsCopy";
import { useEffect, useState } from "react";
import { askedBecauseLabel } from "../../lib/askedBecause";
import { getThreadActivity } from "../../lib/rest";
import type { ApprovalSummary } from "../../types/session";
import type { ScheduledRun } from "../../types/settings";
import { ApprovalCounts } from "../contextParts";
import { toolLabel } from "../../lib/toolLabels";
import { formatValue } from "../../lib/workflowLabels";
import { tokenLine } from "./RunReportCard";
import type { WorkflowAgentActivity, WorkflowAgentCall } from "../../types/wire.gen";
import type { WorkflowStep } from "../../types/workflow";

/** The same thread-scoped evidence as Task details. Each scheduled run has its own thread. */
export function RunApprovals({ run }: { run: ScheduledRun }) {
  const [approvals, setApprovals] = useState<ApprovalSummary>();
  const { thread_id: threadId, status } = run;
  useEffect(() => {
    let current = true;
    getThreadActivity(threadId)
      .then(({ approvals }) => {
        if (current) setApprovals(approvals);
      })
      .catch(() => {
        // Keep the last snapshot for this run. A status change retries the read.
      });
    return () => { current = false; };
  }, [threadId, status]);
  return approvals?.asked ? <ApprovalCounts approvals={approvals} /> : null;
}

/** The tools a finished agent step called, under its output -- declined
 * calls included. */
export function AgentToolsUsed({ activity }: { activity: WorkflowAgentActivity | null | undefined }) {
  const used = activity?.tools_used ?? [];
  if (used.length === 0) return null;
  return (
    <p className="text-xs text-[var(--muted)]">
      {controlsText("called")} {used.map(toolLabel).join(", ")}
      {activity?.tokens ? ` · ${tokenLine(activity.tokens, activity.cached_tokens)}` : ""}
    </p>
  );
}

// What the run records when a workspace rule asks (conversation/step_rules.py; the exact sentence is
// checked in tests/web/test_workflow_rules.py). A rule can hold brackets of its own.
const RULE_ASKS_RE = /^The workspace's settings ask for this \(([\s\S]+)\)\.$/;

/** That sentence in the interface's language, with the rule as the person wrote it. */
function whyAsked(said: string): string {
  const rule = RULE_ASKS_RE.exec(said)?.[1];
  return rule === undefined ? said : controlsText("aWorkspaceRuleAsks", { v1: rule });
}

/** The one call a waiting step asks about: answering applies to it alone. An agent goes on
 * either way; a tool or script step a workspace rule holds stops on a no. `why` is the run's own
 * sentence, shown when the call carries no reason of its own: it names the rule. */
export function AgentCallRequest({ call, step, why }: { call: WorkflowAgentCall; step: WorkflowStep; why?: string }) {
  const agent = step.kind === "agent";
  const args =
    call.args !== null && typeof call.args === "object" && !Array.isArray(call.args)
      ? Object.entries(call.args as Record<string, unknown>)
      : [];
  return (
    <div className="flex flex-col gap-1.5" data-testid="agent-call-request">
      <p className="text-sm font-medium">{controlsText(agent ? "theAgentWantsToUse" : "thisStepWantsToUse")} {toolLabel(call.tool)}</p>
      {(call.asked_because || why) && (
        <p className="text-[13px] text-[var(--muted)]">
          {call.asked_because ? askedBecauseLabel(call.asked_because) : whyAsked(why ?? "")}
        </p>
      )}
      {args.length > 0 && (
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-[13px]">
          {args.map(([key, value]) => (
            <div key={key} className="contents">
              <dt className="text-[var(--muted)]">{key}</dt>
              <dd className="truncate font-mono text-[12px]">{formatValue(value)}</dd>
            </div>
          ))}
        </dl>
      )}
      <p className="text-[13px] text-[var(--muted)]">
        {controlsText(agent ? "yourAnswerCoversThisCallOnly" : "yourAnswerStopsTheStep")}
      </p>
    </div>
  );
}
