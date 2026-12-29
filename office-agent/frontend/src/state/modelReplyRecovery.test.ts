import { setLocale } from "../lib/i18n";
import { chat } from "../lib/chatCopy";
import { describe, expect, it } from "vitest";
import { chatReducer, initialChatState, type ChatAction, type ChatState, type LogItem } from "./reducer";

type Of<K extends LogItem["kind"]> = Extract<LogItem, { kind: K }>;
const stateWith = (patch: Partial<ChatState> = {}): ChatState => ({ ...initialChatState, ...patch });
const run = (state: ChatState, ...actions: ChatAction[]): ChatState => actions.reduce(chatReducer, state);
const user = (id: string, text: string, turnIndex: number): Of<"user"> => ({ id, kind: "user", text, turnIndex });
const agentItem = (id: string, text: string, streaming: boolean): Of<"agent"> => ({ id, kind: "agent", text, streaming });
const toolItem = (id: string, toolName: string, rest: Partial<Of<"tool">> = {}): Of<"tool"> => ({
  id, kind: "tool", toolName, arguments: {}, ...rest,
});

describe("model invocation retry", () => {
  it("discards only the failed suffix of two narrations in one bubble", () => {
    const prefix = "已完成 🧪";
    const q = user("u", "q", 0);
    const before = stateWith({ items: [q], turnInFlight: true });
    const partial = run(before,
      { type: "agent_delta", text: prefix, attempt_id: "first" },
      { type: "agent_delta", text: "\n\n", attempt_id: "failed" },
      { type: "agent_delta", text: "不要保留", attempt_id: "failed" });
    const reset = { type: "agent_delta", text: "", attempt_id: "failed", reset: true } as const;
    const restored = run(partial, reset, reset);
    expect(restored.items[0]).toBe(q);
    expect(restored.items[1]).toMatchObject({ kind: "agent", text: prefix, streaming: true });
    const retry = run(restored, { type: "agent_delta", text: "\n\nnew", attempt_id: "retry" }, reset);
    expect(retry.items[1]).toMatchObject({ kind: "agent", text: prefix + "\n\nnew", streaming: true });
    const final = run(retry, { type: "agent_message", text: prefix + "\n\nnew" });
    expect(final.items[1]).toMatchObject({ kind: "agent", text: prefix + "\n\nnew", streaming: false });
  });
  it("cannot clear a committed result or a fresh/rejoined history bubble", () => {
    const prior = agentItem("a", "completed prior", false);
    const tool = toolItem("t", "Read", { result: "one result", isError: false });
    const s = stateWith({ items: [prior, tool], turnInFlight: true });
    const reset = { type: "agent_delta", text: "", attempt_id: "failed", reset: true } as const;
    expect(run(s, reset).items).toEqual([prior, tool]);
    const partial = run(s, { type: "agent_delta", text: "partial", attempt_id: "failed" });
    expect(run(partial, reset, reset).items).toEqual([prior, tool]);
    const rejoined = run(stateWith({ items: [prior, tool] }), reset,
      { type: "agent_delta", text: "whole final", attempt_id: "new" });
    expect(rejoined.items[2]).toMatchObject({ kind: "agent", text: "whole final" });
    const later = run(partial, { type: "agent_delta", text: " uncorrelated later" }, reset);
    expect(later.items[2]).toMatchObject({ kind: "agent", text: "partial uncorrelated later" });
  });
});

it("localizes a known model failure and keeps a future server's fallback", () => {
  try {
    setLocale("zh-CN");
    const failed = run(stateWith(), { type: "error", message: "old client fallback", reply_failure: "interrupted" });
    expect(failed.error).toBe(chat("replyFailure_interrupted"));
    setLocale("en");
    expect(run(stateWith(), { type: "error", message: "future reason", reply_failure: "future" }).error).toBe("future reason");
  } finally { setLocale("en"); }
});

it("warns about an uncertain effect in both languages", () => {
  try {
    for (const [locale, expected] of [
      ["en", "The action may already have happened, but its result could not be saved. Verify the outcome before retrying."],
      ["zh-CN", "这项操作可能已经完成，但结果未能保存。请先核对实际结果再重试。"],
    ] as const) {
      setLocale(locale);
      expect(run(stateWith(), { type: "error", message: "fallback", reply_failure: "effect_uncertain" }).error).toBe(expected);
    }
  } finally { setLocale("en"); }
});

it("localizes an invalid tool call before dispatch in both languages", () => {
  try {
    for (const [locale, expected] of [
      ["en", "The provider reported an invalid tool call. The reply stopped before that call was run."],
      ["zh-CN", "服务商返回了无效的工具调用，回复已停止，未执行该调用。"],
    ] as const) {
      setLocale(locale);
      expect(run(stateWith(), { type: "error", message: "fallback", reply_failure: "invalid_tool_call" }).error).toBe(expected);
    }
  } finally { setLocale("en"); }
});
