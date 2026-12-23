import { greet } from "../lib/greetings";
import { useEffect, useState } from "react";
import type { ConnectionStatus } from "../lib/ws";

// How long an open connection may take over the history before a retry is offered after all.
const STUCK_MS = 60_000;

export function ConversationConnection({ ready, status, attempt, onRetry }: {
  ready: boolean;
  status: ConnectionStatus;
  attempt: number;
  onRetry: () => void;
}) {
  const [slowAttempt, setSlowAttempt] = useState<number | null>(null);
  const [stuckAttempt, setStuckAttempt] = useState<number | null>(null);
  useEffect(() => {
    if (ready) return;
    const slow = setTimeout(() => setSlowAttempt(attempt), 5000);
    const stuck = setTimeout(() => setStuckAttempt(attempt), STUCK_MS);
    return () => {
      clearTimeout(slow);
      clearTimeout(stuck);
    };
  }, [ready, attempt]);

  if (ready) return null;
  // An ordinary wait shows in the page itself (the new-conversation page, or ChatLog's skeleton);
  // a visible bar for it would appear and vanish on every switch, so only screen readers hear it.
  if (status !== "reconnecting" && slowAttempt !== attempt) {
    return <span role="status" className="sr-only">{greet("connecting")}</span>;
  }
  // The connection is up and the server is reading the history: nothing failed, and a retry would
  // only start the same read again.
  if (status === "open" && stuckAttempt !== attempt) {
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
