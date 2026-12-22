import { chat } from "./chatCopy";
import type { BackgroundScriptTask, SubAgentTask } from "../types/session";
import { getBackgroundScripts, getSubAgentTasks } from "./rest";

/** One row of the Background tasks panel: a delegated sub-agent or a script
 * started with run_background_script. */
export type BackgroundEntry =
  | { kind: "agent"; task: SubAgentTask }
  | { kind: "script"; task: BackgroundScriptTask };

export const entryId = (entry: BackgroundEntry) => entry.task.task_id;

export const isEntryActive = (entry: BackgroundEntry) =>
  entry.task.status === "running" || entry.task.status === "needs_approval";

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
