import { describe, expect, it } from "vitest";
import { wakeUpLine } from "./wakeUpNote";

describe("the line a conversation shows when it wakes itself up", () => {
  it.each([
    ["timer", "Resumed at the time you set"],
    ["task", "A background task finished, carrying on"],
    ["subagent", "A helper task finished, carrying on"],
    ["event", "The event it waited for happened, carrying on"],
  ])("says why for a %s wake-up and keeps the model's note", (kind, because) => {
    expect(wakeUpLine(`[Scheduled wake-up reached (${kind}) -- write the print area again]`)).toEqual({
      because,
      reason: "write the print area again",
    });
  });

  it("keeps a note that holds brackets or runs over lines", () => {
    expect(wakeUpLine("[Scheduled wake-up reached (timer) -- retry [A1:M46]\nthen tell the user]").reason).toBe(
      "retry [A1:M46]\nthen tell the user",
    );
  });

  it("falls back to a plain line for a kind it doesn't know", () => {
    expect(wakeUpLine("[Scheduled wake-up reached (later) -- check]").because).toBe("Carrying on");
  });
});
