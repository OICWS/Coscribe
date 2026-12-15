import { useCallback, useEffect, useRef, useState } from "react";
import { getThreads } from "./rest";
import type { ThreadSummary } from "../types/session";

// The server answers the list only after it has finished opening a conversation, which on a
// slow machine outlasts getThreads' timeout. Waiting and asking again usually succeeds.
export const THREAD_LIST_RETRY_DELAYS_MS = [1000, 2000, 4000, 8000];

/** The sidebar's conversations. `unavailable` holds only while no list has ever loaded and every
 * retry failed: a failed refresh keeps the list already shown, so it raises no error. */
export function useThreadList() {
  const [threads, setThreads] = useState<ThreadSummary[] | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const request = useRef(0);
  const loaded = useRef(false);
  const retryTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  const load = useCallback((attempt: number) => {
    const current = ++request.current;
    clearTimeout(retryTimer.current);
    getThreads()
      .then((list) => {
        if (request.current !== current) return;
        loaded.current = true;
        setThreads(list);
        setUnavailable(false);
      })
      .catch(() => {
        if (request.current !== current) return;
        const delay = THREAD_LIST_RETRY_DELAYS_MS[attempt];
        if (delay !== undefined) retryTimer.current = setTimeout(() => load(attempt + 1), delay);
        else if (!loaded.current) setUnavailable(true);
      });
  }, []);

  const refresh = useCallback(() => load(0), [load]);

  useEffect(() => () => {
    request.current += 1;
    clearTimeout(retryTimer.current);
  }, []);

  return { threads, setThreads, unavailable, refresh };
}
