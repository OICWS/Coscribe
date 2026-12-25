import { useEffect, useState } from "react";
import { chat } from "../../lib/chatCopy";
import { formatElapsed } from "../../lib/format";

const LONG_WAIT_MS = 60_000;
// A tool's result and the model's next step are often this close; a line between them would flicker.
const WAIT_SHOWS_AFTER_MS = 2_000;

function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const interval = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(interval);
  }, []);
  return now;
}

/** " · 42s" after the title of a command that is still running. */
export function RunningTime({ since }: { since: number }) {
  return <span className="tabular-nums text-[var(--muted)]"> · {formatElapsed(useNow() - since)}</span>;
}

/** The line under a running turn while only the model can move it on. It says that the work isn't
 * stuck on a tool, and after a minute what the person can do; it never ends the wait itself. */
export function WaitingForModel() {
  const [since] = useState(() => Date.now());
  const waited = useNow() - since;
  if (waited < WAIT_SHOWS_AFTER_MS) return null;
  return (
    <p role="status" className="text-sm text-[var(--muted)]">
      {chat("waitingReply")} <span aria-hidden="true" className="tabular-nums">{formatElapsed(waited)}</span>
      {waited >= LONG_WAIT_MS && ` · ${chat("waitingLong")}`}
    </p>
  );
}
