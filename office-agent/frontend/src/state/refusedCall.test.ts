import { describe, expect, it } from "vitest";
import { chatReducer, initialChatState, type LogItem } from "./reducer";

describe("a refused call's answer", () => {
  const ask = (id: string, path: string, status: "approved" | "denied"): LogItem => ({ id, kind: "approval", toolName: "EditSlideText", arguments: { path }, status });
  const answer = (path: string, is_error: boolean) => ({ type: "tool_result" as const, tool_name: "EditSlideText", arguments: { path }, result: is_error ? "Not executed." : "ok", is_error });

  it("stays on the refused row, and off an approved one that is still running", () => {
    const start = { ...initialChatState, items: [ask("no", "a.pptx", "denied"), ask("yes", "b.pptx", "approved")] };
    const refused = chatReducer(start, answer("a.pptx", true));
    expect(refused.items).toMatchObject([{ id: "no", status: "denied", isError: true }, { id: "yes", status: "approved" }]);
    expect(refused.items[1]).not.toHaveProperty("result");
    expect(chatReducer(refused, answer("b.pptx", false)).items).toMatchObject([{ id: "no" }, { id: "yes", result: "ok" }]);
  });

  it("doesn't take the answer of the same call made again", () => {
    const start = { ...initialChatState, items: [ask("no", "a.pptx", "denied")] };
    const after = chatReducer(chatReducer(start, answer("a.pptx", true)), answer("a.pptx", false));
    expect(after.items).toMatchObject([{ id: "no", status: "denied" }, { kind: "tool", result: "ok" }]);
  });
});
