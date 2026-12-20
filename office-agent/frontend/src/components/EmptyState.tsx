import { useEffect, useState } from "react";
import { chooseGreeting, greet, type GreetingKey } from "../lib/greetings";
import { getConfig } from "../lib/rest";

/** An investigation starts in the background; it is a handoff, not a new chat greeting. */
export function InvestigationHandoff({ error }: { error: string | null }) {
  return (
    <div role="status" aria-live="polite" className="flex min-h-0 flex-1 flex-col items-center justify-center gap-3 px-4 text-center">
      {error ? (
        <>
          <p className="text-sm font-medium text-[var(--fg)]">{greet("handoffFailure")}</p>
          <p className="max-w-lg text-sm text-[var(--muted)]">{error}</p>
        </>
      ) : (
        <>
          <span aria-hidden="true" className="h-5 w-5 animate-spin rounded-full border-2 border-[var(--border)] border-t-[var(--fg)] motion-reduce:animate-none" />
          <p className="text-sm font-medium text-[var(--fg)]">{greet("handoff")}</p>
          <p className="text-xs text-[var(--muted)]">{greet("investigate")}</p>
        </>
      )}
    </div>
  );
}

// Module-level so it outlives the heading, which remounts each time home opens.
let lastShown = "";

/** The new-conversation heading above the centered message box. */
export function HomeGreeting() {
  // Picked once per mount, after the name is known, so the line doesn't change once shown.
  const [choice, setChoice] = useState<{ key: GreetingKey; name: string } | null>(null);
  useEffect(() => {
    getConfig()
      .then((config) => config.COSCRIBE_USER_NAME ?? "")
      .catch(() => "")
      .then((name) => {
        const key = chooseGreeting(new Date(), name, Math.random, lastShown);
        lastShown = key;
        setChoice({ key, name: name.trim() });
      });
  }, []);
  return (
    <h1
      className="mb-7 px-4 text-center text-[40px] font-normal leading-tight text-[var(--fg)]"
      style={{ fontFamily: "Georgia, 'Times New Roman', var(--font-sans)" }}
    >
      {choice && greet(choice.key, { name: choice.name })}
    </h1>
  );
}
