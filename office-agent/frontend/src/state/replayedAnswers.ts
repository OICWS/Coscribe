/** What a replayed conversation says about a card's answer, read back from the tool's result. */

/** The answer the frontend sends for a saved draft starts with this --
 * also how a replayed create_scheduled_task call tells "saved" apart
 * from "dismissed". */
export const TASK_DRAFT_SAVED_PREFIX = "The user reviewed the draft and saved it";

/** How the user answered a plan, read back from the sentences of ExitPlanMode's result (conversation/approvals.py). */
export function planStatusOf(result: string): "auto" | "manual" | "revise" | "reject" {
  if (result.includes("rejected the plan")) return "reject";
  if (result.includes("switched to auto mode") || result.includes("kept auto mode on")) return "auto";
  if (result.includes("approved the plan")) return "manual";
  return "revise";
}

/** Whether a task draft was saved, and the name it was saved under: the call's arguments hold the
 * name as drafted, which the person may have changed. */
export function savedDraftOf(result: unknown): { status: "saved" | "dismissed"; savedName?: string } {
  if (typeof result !== "string" || !result.startsWith(TASK_DRAFT_SAVED_PREFIX)) return { status: "dismissed" };
  const savedName = /^ as scheduled task "(.*)" \(/s.exec(result.slice(TASK_DRAFT_SAVED_PREFIX.length))?.[1];
  return { status: "saved", ...(savedName ? { savedName } : {}) };
}
