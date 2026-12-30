import { chat } from "../../lib/chatCopy";
// Mirrors runtime_lg/selfwake.py's poll_due_wakes: "[Scheduled wake-up reached (<kind>) -- <reason>]".
export const WAKE_UP_PREFIX = "[Scheduled wake-up reached (";

const WAKE_UP_RE = /^\[Scheduled wake-up reached \((\w+)\) -- ([\s\S]*)\]$/;

const RESUMED_BECAUSE: Partial<Record<string, Parameters<typeof chat>[0]>> = {
  timer: "wakeTime",
  task: "wakeTask",
  subagent: "wakeHelper",
  event: "wakeEvent",
};

/** Why the conversation carried on by itself, and the model's own note on what for. */
export function wakeUpLine(text: string): { because: string; reason: string } {
  const match = WAKE_UP_RE.exec(text.trim());
  if (!match) return { because: chat("continuing"), reason: text.slice(1, -1) };
  return { because: chat(RESUMED_BECAUSE[match[1]] ?? "continuing"), reason: match[2].trim() };
}
