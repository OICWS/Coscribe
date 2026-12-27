import { useEffect, useState } from "react";
import type { BackgroundScriptLog } from "../../types/session";
import { getBackgroundScriptLog } from "../../lib/rest";

// A running script's output is what its viewer is waiting for.
const RUNNING_POLL_MS = 2000;
const RETRY_MS = 5000;

/** A background script's or command's record and the end of its output, or null until they arrive.
 * Read again while it runs, after a failed read, and when `refreshKey` changes. */
export function useBackgroundLog(taskId: string, refreshKey: unknown): BackgroundScriptLog | null {
  const [log, setLog] = useState<BackgroundScriptLog | null>(null);
  const status = log?.task.status;

  useEffect(() => {
    let cancelled = false;
    const refresh = () =>
      getBackgroundScriptLog(taskId)
        .then((res) => {
          if (!cancelled && res.task) setLog(res);
        })
        .catch(() => {});
    refresh();
    if (status !== undefined && status !== "running") return () => void (cancelled = true);
    const timer = setInterval(refresh, status === "running" ? RUNNING_POLL_MS : RETRY_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [taskId, refreshKey, status]);

  return log;
}
