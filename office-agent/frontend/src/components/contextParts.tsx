import { chat } from "../lib/chatCopy";
import type { ReactNode } from "react";
import { toolLabel } from "../lib/toolLabels";
import { askedBecauseLabel } from "../lib/askedBecause";
import type { ApprovalSummary, ThreadActivity } from "../types/session";

export function Chip({ label, count }: { label: string; count?: number }) {
  return (
    <span className="inline-flex max-w-full items-center gap-1 rounded-full border border-[var(--border)] px-2 py-0.5 text-xs">
      <span className="truncate">{label}</span>
      {count !== undefined && count > 1 && <span className="tabular-nums text-[var(--muted)]">×{count}</span>}
    </span>
  );
}

export function ContextGroup({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <div className="mb-1.5 text-[11px] font-medium uppercase tracking-wider text-[var(--muted)]">{label}</div>
      {children}
    </div>
  );
}

export function hasApprovals(activity: ThreadActivity): boolean {
  const approvals = activity.approvals;
  return approvals !== undefined && approvals.asked + approvals.approved_without_asking > 0;
}

const OUTCOMES = { approve: "approved", reject: "declined", unattended: "unattended" } as const;

/** How often the conversation's gated calls asked the person, and which rules made them ask. */
export function ApprovalCounts({ approvals }: { approvals: ApprovalSummary }) {
  return (
    <ContextGroup label={chat("confirmations")}>
      <p className="mb-1.5 text-[13px] text-[var(--muted)]">
        {chat("approvalCounts", { asked: approvals.asked, auto: approvals.approved_without_asking })}
      </p>
      {approvals.trail?.length ? (
        <ol className="max-h-60 divide-y divide-[var(--border)] overflow-y-auto" aria-label={chat("approvalHistory")}>
          {approvals.trail.map(({ tool, reason, outcome }, index) => (
            <li key={index} className="py-2 text-[13px]">
              <div className="flex items-baseline justify-between gap-2">
                <span className="min-w-0 break-words font-medium">{toolLabel(tool)}</span>
                <span className="shrink-0 text-xs text-[var(--muted)]">{chat(OUTCOMES[outcome])}</span>
              </div>
              <div className="text-[var(--muted)]">{askedBecauseLabel(reason)}</div>
            </li>
          ))}
        </ol>
      ) : approvals.asked_because.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {[...approvals.asked_because]
            .sort((a, b) => b.count - a.count)
            .map((entry) => (
              <Chip key={entry.reason} label={askedBecauseLabel(entry.reason)} count={entry.count} />
            ))}
        </div>
      )}
    </ContextGroup>
  );
}
