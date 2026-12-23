import type { ScheduledTask } from "../types/settings";
import { goToThread, markPage } from "./nav";
import { runScheduledTaskNow } from "./rest";

/** Starts a task by hand and opens its run, unless the person has gone to another page meanwhile.
 * Resolves to why the run did not start, for the page that asked to show, or null. */
export async function runTaskAndOpen(task: ScheduledTask, inputs: Record<string, unknown> | undefined, onStarted: () => void): Promise<string | null> {
  const stillHere = markPage();
  const result = await runScheduledTaskNow(task.trigger_id, inputs);
  if ("error" in result) return result.error;
  onStarted();
  if (stillHere()) goToThread(result.run.thread_id);
  return null;
}
