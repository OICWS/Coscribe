import { formatDate } from "./i18n";
import { triggersText } from "./triggersCopy";
import type { RunStatus, ScheduledRun, ScheduledTask } from "../types/settings";
import { formatElapsed } from "./format";
import { SCHEDULED_THREAD_PREFIX } from "./nav";

export const RUN_STATUS_LABEL: Record<RunStatus, string> = {
  get running() { return triggersText("running"); },
  get completed() { return triggersText("completed"); },
  get failed() { return triggersText("failed"); },
  get needs_approval() { return triggersText("needsApproval"); },
  get waiting() { return triggersText("waiting"); },
  get stopped() { return triggersText("stopped"); },
};

export function latestRun(task: ScheduledTask): ScheduledRun | null {
  return task.runs.length > 0 ? task.runs[task.runs.length - 1] : null;
}

/** The task a run conversation belongs to -- also matches a task from
 * before per-run conversations, whose single shared thread shows up as
 * one run. */
export function taskForThread(tasks: ScheduledTask[], threadId: string): ScheduledTask | null {
  if (!threadId.startsWith(SCHEDULED_THREAD_PREFIX)) return null;
  return tasks.find((t) => t.runs.some((r) => r.thread_id === threadId)) ?? null;
}

function isSameDay(a: Date, b: Date): boolean {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}

/** "today at 1:59 PM", "yesterday at 9:00 AM", "Sep 21 at 9:00 AM". */
export function formatRunTime(iso: string): string {
  const date = new Date(iso);
  const time = formatDate(date, { hour: "numeric", minute: "2-digit" });
  const now = new Date();
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (isSameDay(date, now)) return triggersText("today", { time });
  if (isSameDay(date, yesterday)) return triggersText("yesterdayAt", { v1: time });
  const day = formatDate(date, {
    month: "short",
    day: "numeric",
    ...(date.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}),
  });
  return triggersText("timeOnDay", { day, time });
}

export function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function runDuration(run: Pick<ScheduledRun, "started_at" | "finished_at">): string | null {
  if (!run.finished_at) return null;
  const elapsed = Date.parse(run.finished_at) - Date.parse(run.started_at);
  return Number.isFinite(elapsed) ? formatElapsed(elapsed) : null;
}

/** A connector's name as people say it: "gmail" -> "Gmail", "google-drive" -> "Google drive". */
export function connectorLabel(server: string): string {
  return capitalize(server.replace(/[-_]+/g, " ").trim());
}

export function runSourceLabel(run: ScheduledRun): string {
  if (run.source === "file") return triggersText("newFile");
  if (run.source === "connector")
    return run.event?.connector ? triggersText("newIn", { v1: connectorLabel(run.event.connector) }) : triggersText("newItem");
  if (run.source === "webhook") return triggersText("webhook");
  return run.source === "manual" ? triggersText("manual") : triggersText("scheduled");
}
