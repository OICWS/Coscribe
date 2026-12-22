import { useEffect, useState } from "react";
import { pickGreeting } from "../lib/greetings";
import { getConfig } from "../lib/rest";

/** An investigation starts in the background; it is a handoff, not a new chat greeting. */
export function InvestigationHandoff({ error }: { error: string | null }) {
  return (
    <div role="status" aria-live="polite" className="flex min-h-0 flex-1 flex-col items-center justify-center gap-3 px-4 text-center">
      {error ? (
        <>
          <p className="text-sm font-medium text-[var(--fg)]">Couldn't hand off to AI</p>
          <p className="max-w-lg text-sm text-[var(--muted)]">{error}</p>
        </>
      ) : (
        <>
          <span aria-hidden="true" className="h-5 w-5 animate-spin rounded-full border-2 border-[var(--border)] border-t-[var(--fg)] motion-reduce:animate-none" />
          <p className="text-sm font-medium text-[var(--fg)]">Handing off to AI…</p>
          <p className="text-xs text-[var(--muted)]">Preparing to investigate the failed run</p>
        </>
      )}
    </div>
  );
}

// Module-level so it outlives the heading, which remounts each time home opens.
let lastShown = "";
// The last name read, so a later New session greets at once instead of popping in late.
let knownName: string | null = null;

function freshGreeting(name: string): string {
  lastShown = pickGreeting(new Date(), name, Math.random, lastShown);
  return lastShown;
}

/** The new-conversation heading above the centered message box. */
export function HomeGreeting() {
  // Picked once per mount, after the name is known, so the line doesn't change once shown.
  // The name this heading was greeted with: null while it still waits for one.
  const [greeted] = useState(() => knownName);
  const [greeting, setGreeting] = useState(() => (greeted === null ? "" : freshGreeting(greeted)));
  useEffect(() => {
    getConfig()
      .then((config) => config.COSCRIBE_USER_NAME ?? "")
      .catch(() => knownName ?? "")
      .then((name) => {
        knownName = name;
        // Compared with this heading's own name, not the cache: another heading may have filled the
        // cache meanwhile. Re-picked only when the name changed in Settings, which is rare.
        if (name !== greeted) setGreeting(freshGreeting(name));
      });
  }, [greeted]);
  return (
    // The minimum height is one line, held while the name loads, so the message box below stays put.
    <h1
      className="mb-7 min-h-[1.25em] px-4 text-center text-[40px] font-normal leading-tight text-[var(--fg)]"
      style={{ fontFamily: "Georgia, 'Times New Roman', serif" }}
    >
      {greeting}
    </h1>
  );
}
