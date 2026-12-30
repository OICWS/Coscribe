import { chat } from "./chatCopy";
/** The rule that sent a call to the person (conversation/approvals.py's AskReason), in words. */

const SENTENCES: Partial<Record<string, Parameters<typeof chat>[0]>> = {
  command_unsandboxed:
    "reason_command_unsandboxed",
  command_online:
    "reason_command_online",
  workspace_rule: "reason_workspace_rule",
  auto_review_blocked: "reason_auto_review_blocked",
  auto_review_no_answer: "reason_auto_review_no_answer",
  approval_mode: "reason_approval_mode",
};

const LABELS: Partial<Record<string, Parameters<typeof chat>[0]>> = {
  command_unsandboxed: "why_command_unsandboxed",
  command_online: "why_command_online",
  workspace_rule: "why_workspace_rule",
  auto_review_blocked: "why_auto_review_blocked",
  auto_review_no_answer: "why_auto_review_no_answer",
  approval_mode: "why_approval_mode",
  workflow_tool: "why_workflow_tool",
  workflow_scope: "why_workflow_scope",
  workflow_confirm: "why_workflow_confirm",
};

/** The card's line; null when the reviewer's own note already says why, or the reason is unknown. */
export function askedBecauseText(reason: string | undefined, reviewerNote: string | null | undefined): string | null {
  if (!reason || reviewerNote) return null;
  const key = SENTENCES[reason];
  return key ? chat(key) : null;
}

export function askedBecauseLabel(reason: string): string {
  const key = LABELS[reason];
  return key ? chat(key) : reason.replace(/_/g, " ");
}
