import { useEffect, useState } from "react";
import { getTaskVersions } from "../../lib/rest";
import { EMPTY_WORKFLOW } from "../../lib/workflowEdit";
import type { ScheduledRun, ScheduledTask } from "../../types/settings";
import type { Workflow } from "../../types/workflow";

const RETRY_MS = 5000;

/** The workflow a run ran, which is not the task's own once the task was edited (decision 0035).
 * It has no steps while an older version is on its way: the current ones would tell of steps the
 * run never had. The current one stands in only for a version that is no longer kept. */
export function useRunWorkflow(task: ScheduledTask | null, run: ScheduledRun | null): Workflow | null {
  const [read, setRead] = useState<{ key: string; workflow: Workflow | null } | null>(null);
  const ran = run?.versions?.[run.versions.length - 1];
  const older = task?.workflow && ran !== undefined && ran !== task.version ? ran : null;
  const taskId = task?.trigger_id;
  const key = `${taskId}:${older}`;
  const known = read?.key === key;

  useEffect(() => {
    if (taskId === undefined || older === null || known) return;
    let gone = false;
    let again: ReturnType<typeof setTimeout> | undefined;
    const load = () =>
      getTaskVersions(taskId)
        .then(({ versions }) => {
          const workflow = versions.find((version) => version.number === older)?.workflow ?? null;
          if (!gone) setRead({ key, workflow });
        })
        .catch(() => {
          if (!gone) again = setTimeout(load, RETRY_MS);
        });
    void load();
    return () => {
      gone = true;
      clearTimeout(again);
    };
  }, [taskId, older, key, known]);

  if (!run || !task?.workflow) return null;
  if (older === null) return task.workflow;
  if (!known) return EMPTY_WORKFLOW;
  return read.workflow ?? task.workflow;
}
