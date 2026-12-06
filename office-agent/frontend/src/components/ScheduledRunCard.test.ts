import { describe, expect, it } from "vitest";
import { parseRunPrompt } from "./ScheduledRunCard";

function runPrompt(toolId: string): string {
  return (
    '[Scheduled run of "Weekly" · on schedule · 2026-12-05 09:00. This is a fresh conversation.]\n\n' +
    "Check the inbox.\n\n---\nNotes from earlier runs of this task:\nLeft off at item 4." +
    `\n\nBefore you finish, call ${toolId} with the complete updated notes.`
  );
}

describe("parseRunPrompt", () => {
  it.each(["UpdateTaskNotes", "update_task_notes"])("keeps the instructions out of the notes (%s)", (toolId) => {
    const parsed = parseRunPrompt(runPrompt(toolId));
    expect(parsed.notes).toBe("Left off at item 4.");
    expect(parsed.instructions).toBe("Check the inbox.");
  });
});
