import { greet } from "../lib/greetings";
import { useEffect, useState } from "react";
import type { ConnectionStatus } from "../lib/ws";

// How long a wait that nothing says has failed may take before a retry is offered after all.
const STUCK_MS = 60_000;

export function ConversationConnection({ ready, status, attempt, onRetry }: {
  ready: boolean;
  status: ConnectionStatus;
  attempt: number;
  onRetry: () => void;
}) {
  const [slowAttempt, setSlowAttempt] = useState<number | null>(null);
  // A connection that dropped and came back reads the history again, so its wait starts over.
  const wait = `${attempt} ${status}`;
  const [stuckWait, setStuckWait] = useState<string | null>(null);
  useEffect(() => {
    if (ready) return;
    const slow = setTimeout(() => setSlowAttempt(attempt), 5000);
    return () => clearTimeout(slow);
  }, [ready, attempt]);
  useEffect(() => {
    if (ready) return;
    const stuck = setTimeout(() => setStuckWait(wait), STUCK_MS);
    return () => clearTimeout(stuck);
  }, [ready, wait]);

  if (ready) return null;
  // An ordinary wait shows in the page itself (the new-conversation page, or ChatLog's skeleton);
  // a visible bar for it would appear and vanish on every switch, so only screen readers hear it.
  if (status !== "reconnecting" && slowAttempt !== attempt) {
    return <span role="status" className="sr-only">{greet("connecting")}</span>;
  }
  // The connection is being made, or it is up and the server is reading the history: nothing
  // failed (a connection that fails becomes "reconnecting"), and a retry would only start over.
  if (status !== "reconnecting" && stuckWait !== wait) {
    return (
      <div role="status" className="flex items-center justify-center bg-[var(--panel-bg)] px-4 py-2 text-sm text-[var(--muted)]">
        {greet("stillLoading")}
      </div>
    );
  }
  return (
    <div role="status" className="flex items-center justify-center gap-3 bg-[var(--panel-bg)] px-4 py-2 text-sm text-[var(--muted)]">
      {greet("retryHelp")}
      <button type="button" className="underline underline-offset-2" onClick={onRetry}>
        {greet("retryChat")}
      </button>
    </div>
  );
}
