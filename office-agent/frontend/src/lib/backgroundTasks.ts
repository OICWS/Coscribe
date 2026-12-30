import { chat } from "./chatCopy";
import type { BackgroundScriptTask, SubAgentTask } from "../types/session";
import type { WsServerEvent } from "../types/wire";
import { getBackgroundScripts, getSubAgentTasks } from "./rest";

/** One row of the Background tasks panel: a delegated sub-agent or a script
 * started with run_background_script. */
export type BackgroundEntry =
  | { kind: "agent"; task: SubAgentTask }
  | { kind: "script"; task: BackgroundScriptTask };

export const entryId = (entry: BackgroundEntry) => entry.task.task_id;

export const isEntryActive = (entry: BackgroundEntry) =>
  entry.task.status === "running" || entry.task.status === "needs_approval";

/** How a script or command that a call started is doing now, for that call's line in the chat. */
export interface BackgroundRun {
  taskId: string;
  status: BackgroundScriptTask["status"];
  /** It ended while a turn runs, so the model hears of it only after that turn. */
  unread: boolean;
}

/** The runs by task id. A task that Coscribe's own closing cut off gets no report, so the model
 * never "still has to" read it. */
export function backgroundRuns(entries: BackgroundEntry[], turnInFlight: boolean): Record<string, BackgroundRun> {
  const runs: Record<string, BackgroundRun> = {};
  for (const { kind, task } of entries) {
    if (kind !== "script") continue;
    const reports = task.status !== "running" && task.status !== "interrupted";
    runs[task.task_id] = { taskId: task.task_id, status: task.status, unread: turnInFlight && reports && task.reported === false };
  }
  return runs;
}

/** Whether an event can change what the background tasks list says: one started or ended, a
 * sub-agent asks for approval, or the model was told how one ended (a turn of its own) or read it. */
export function changesBackgroundTasks(event: WsServerEvent): boolean {
  if (event.type === "approval_required") return Boolean(event.subagent_id);
  if (event.type === "tool_result") return event.tool_name === "CheckBackgroundTask";
  return event.type === "subagents_changed" || event.type === "background_tasks_changed" || event.type === "turn_started";
}

/** What an entry is, in a word: chat("agent"), "Python", "Node", chat("command"). */
export function entryLabel(entry: BackgroundEntry): string {
  if (entry.kind === "agent") return chat("agent");
  if (entry.task.language === "shell") return chat("command");
  return entry.task.language === "node" ? "Node" : "Python";
}

/** How a finished script ended, in a few words. */
export function scriptOutcome(task: BackgroundScriptTask): string {
  switch (task.status) {
    case "succeeded":
      return chat("finished");
    case "failed":
      return task.exit_code === null ? chat("failed") : chat("failedCode", { code: task.exit_code });
    case "timed_out":
      return chat("timedOut");
    case "killed":
      return chat("stopped");
    case "interrupted":
      return chat("interrupted");
    default:
      return chat("running");
  }
}

/** This conversation's sub-agents and background scripts, oldest first. The
 * two lists are read apart so that a failing one (an older server has no
 * script endpoint, or one request timed out while the server was busy starting
 * a task) leaves the other on screen and keeps `previous` entries of its own
 * kind: an empty answer from a failed read would close the task being viewed. */
export async function loadBackgroundEntries(
  threadId: string,
  previous: BackgroundEntry[] = [],
): Promise<BackgroundEntry[]> {
  const [agents, scripts] = await Promise.all([
    getSubAgentTasks(threadId).catch(() => null),
    getBackgroundScripts(threadId).catch(() => null),
  ]);
  const entries: BackgroundEntry[] = [
    ...(agents ? agents.map((task) => ({ kind: "agent" as const, task })) : previous.filter((e) => e.kind === "agent")),
    ...(scripts
      ? scripts.map((task) => ({ kind: "script" as const, task }))
      : previous.filter((e) => e.kind === "script")),
  ];
  return entries.sort((a, b) => a.task.started_at.localeCompare(b.task.started_at));
}
