import { formatNumber } from "./i18n";
import { navCopy } from "./navigationCopy";
import { useEffect, useMemo, useRef, useState } from "react";
import { type BackgroundEntry, backgroundRuns, isEntryActive, loadBackgroundEntries } from "./backgroundTasks";

// A backstop: the server says when the list changes.
const POLL_MS = 10000;

/** How many of this conversation's background tasks are working, and how many of
 * those wait on the user -- for the badge on the Background tasks button, which
 * must show it with the panel closed. Re-read when the server says the list
 * changed (`tick`), and every few seconds while any is running. */
export function useRunningBackgroundTasks(threadId: string, tick: number, enabled: boolean, turnInFlight: boolean) {
  // Keyed by thread, so another conversation's count is never shown under
  // this one while its own is on the way.
  const [read, setRead] = useState<{ threadId: string; tasks: BackgroundEntry[] }>({ threadId, tasks: [] });
  const tasks = read.threadId === threadId ? read.tasks : [];
  const tasksRef = useRef(tasks);
  tasksRef.current = tasks;
  const active = tasks.filter(isEntryActive);
  const anyActive = active.length > 0;

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    const refresh = () =>
      loadBackgroundEntries(threadId, tasksRef.current)
        .then((list) => {
          if (!cancelled) setRead({ threadId, tasks: list });
        })
        .catch(() => {});
    refresh();
    if (!anyActive) return () => void (cancelled = true);
    const timer = setInterval(refresh, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [threadId, tick, enabled, anyActive]);

  const statuses = useMemo(() => Object.fromEntries(tasks.map((entry) => [entry.task.task_id, entry.task.status])), [tasks]);
  const runs = useMemo(() => backgroundRuns(tasks, turnInFlight), [tasks, turnInFlight]);

  const pending = enabled ? active.filter((t) => t.task.status === "needs_approval") : [];
  const waiting = pending.length;
  const running = enabled ? active.length - waiting : 0;
  const activity = [waiting && `${waiting} waiting for approval`, running && `${formatNumber(running)} running`].filter(Boolean).join(", ");
  const title = activity ? `Background tasks (${activity})` : navCopy("background");
  return { statuses, runs, running, waiting, title, firstWaiting: pending[0]?.task.task_id };
}
