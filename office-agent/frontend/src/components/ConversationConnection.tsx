import { useEffect, useState } from "react";
import type { ConnectionStatus } from "../lib/ws";

export function ConversationConnection({ ready, status, attempt, onRetry }: {
  ready: boolean;
  status: ConnectionStatus;
  attempt: number;
  onRetry: () => void;
}) {
  const [slowAttempt, setSlowAttempt] = useState<number | null>(null);
  useEffect(() => {
    if (ready) return;
    const timeout = setTimeout(() => setSlowAttempt(attempt), 5000);
    return () => clearTimeout(timeout);
  }, [ready, attempt]);

  if (ready) return null;
  const needsRetry = status === "reconnecting" || slowAttempt === attempt;
  return (
    <div role="status" className="flex items-center justify-center gap-3 bg-[var(--panel-bg)] px-4 py-2 text-sm text-[var(--muted)]">
      {needsRetry ? "The conversation hasn’t loaded. Settings and other pages are available." : "Loading conversation…"}
      {needsRetry && (
        <button type="button" className="underline underline-offset-2" onClick={onRetry}>
          Retry conversation
        </button>
      )}
    </div>
  );
}
