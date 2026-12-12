// Mirrors runtime_lg/selfwake.py's poll_due_wakes: "[Scheduled wake-up reached (<kind>) -- <reason>]".
export const WAKE_UP_PREFIX = "[Scheduled wake-up reached (";

const WAKE_UP_RE = /^\[Scheduled wake-up reached \((\w+)\) -- ([\s\S]*)\]$/;

const RESUMED_BECAUSE: Record<string, string> = {
  timer: "Resumed at the time you set",
  task: "A background task finished, carrying on",
  subagent: "A helper task finished, carrying on",
  event: "The event it waited for happened, carrying on",
};

/** Why the conversation carried on by itself, and the model's own note on what for. */
export function wakeUpLine(text: string): { because: string; reason: string } {
  const match = WAKE_UP_RE.exec(text.trim());
  if (!match) return { because: "Carrying on", reason: text.slice(1, -1) };
  return { because: RESUMED_BECAUSE[match[1]] ?? "Carrying on", reason: match[2].trim() };
}
