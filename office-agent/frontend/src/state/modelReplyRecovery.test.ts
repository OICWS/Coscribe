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
  it("removes the first partial reply even if a local steering note is now the last item", () => {
    const q = user("u", "q", 0);
    const partial = run(stateWith({ items: [q], turnInFlight: true }),
      { type: "agent_delta", text: "failed first fragment", attempt_id: "failed" },
      { type: "local_steer", id: "note", text: "please continue", files: ["synthetic.txt"] });
    const note = partial.items[2];
    const reset = { type: "agent_delta", text: "", attempt_id: "failed", reset: true } as const;
    const restored = run(partial, reset, reset);
    expect(restored.items).toEqual([q, note]);
    expect(restored.items[1]).toBe(note);
    expect(restored.turnInFlight).toBe(true);
    const final = run(restored,
      { type: "agent_delta", text: "replacement", attempt_id: "new" },
      reset, { type: "agent_message", text: "replacement" });
    expect(final.items).toHaveLength(3);
    expect(final.items[2]).toMatchObject({ kind: "agent", text: "replacement", streaming: false });
    expect(final.turnInFlight).toBe(false);
  });
  it("removes every failed fragment around steering notes but keeps earlier narration and a durable result", () => {
    const q = user("u", "q", 0);
    const tool = toolItem("t", "Read", { result: "exactly one result", isError: false });
    const prefix = "已完成 🧪";
    const partial = run(stateWith({ items: [q, tool], turnInFlight: true }),
      { type: "agent_delta", text: prefix, attempt_id: "complete" },
      { type: "agent_delta", text: "\n\nfailed one", attempt_id: "failed" },
      { type: "local_steer", id: "s1", text: "first note" },
      { type: "agent_delta", text: "failed two", attempt_id: "failed" },
      { type: "local_steer", id: "s2", text: "second note" },
      { type: "agent_delta", text: "failed three", attempt_id: "failed" });
    const reset = { type: "agent_delta", text: "", attempt_id: "failed", reset: true } as const;
    const restored = run(partial, reset, reset);
    expect(restored.items.map(row => row.kind)).toEqual(["user", "tool", "agent", "steer", "steer"]);
    expect(restored.items[1]).toBe(tool);
    expect(restored.items[2]).toMatchObject({ text: prefix, streaming: false });
    expect(restored.items[3]).toBe(partial.items[3]);
    expect(restored.items[4]).toBe(partial.items[5]);
    const final = run(restored,
      { type: "agent_delta", text: "\n\nnew", attempt_id: "retry" },
      reset,
      { type: "agent_message", text: prefix + "\n\nnew" });
    expect(final.items.filter((row): row is Of<"agent"> => row.kind === "agent").map(row => [row.text, row.streaming]))
      .toEqual([[prefix, false], ["\n\nnew", false]]);
    expect(final.items.filter(row => row.kind === "tool")).toEqual([tool]);
    const mismatch = run(restored,
      { type: "agent_delta", text: "different", attempt_id: "retry" },
      { type: "agent_message", text: "different canonical" });
    expect(mismatch.items[2]).toMatchObject({ text: prefix, streaming: false });
    expect(mismatch.items.at(-1)).toMatchObject({ text: "different canonical", streaming: false });

    const rejoined = run(final, { type: "local_connection_reset" },
      { type: "history", has_older: false, entries: [
        { kind: "user", text: "q" },
        { kind: "tool", tool_name: "Read", arguments: {}, result: "exactly one result", is_error: false },
        { kind: "agent", text: prefix },
        { kind: "steer", text: "first note" }, { kind: "steer", text: "second note" },
        { kind: "agent", text: "\n\nnew" },
      ] }, reset);
    expect(rejoined.items.filter(row => row.kind === "tool")).toHaveLength(1);
    expect(rejoined.items.filter((row): row is Of<"agent"> => row.kind === "agent").map(row => [row.text, row.streaming]))
      .toEqual([[prefix, false], ["\n\nnew", false]]);
  });
  it("keeps a closed tool-delimited bubble and uncorrelated legacy text even with an old reset", () => {
    const prior = { ...agentItem("old", "old narrative", false), attempt: { id: "failed", prefix: 0 } };
    const tool = toolItem("t", "Read", { result: "done", isError: false });
    const legacy = agentItem("legacy", "older server stream", true);
    const partial = run(stateWith({ items: [prior, tool, legacy], turnInFlight: true }),
      { type: "local_steer", id: "note", text: "continue" });
    const reset = { type: "agent_delta", text: "", attempt_id: "failed", reset: true } as const;
    expect(run(partial, reset)).toBe(partial);
    const earlierStreaming = stateWith({ ...partial, items: [{ ...prior, streaming: true }, ...partial.items.slice(1)] });
    expect(run(earlierStreaming, reset)).toBe(earlierStreaming); // A tool boundary is authoritative even if the old UI cursor was stale.
    expect(run(partial, { type: "agent_delta", text: "", reset: true })).toBe(partial);
    const final = run(partial, { type: "agent_delta", text: "new", attempt_id: "retry" },
      { type: "agent_message", text: "new" });
    expect(final.items.slice(0, 3)).toEqual([prior, tool, legacy]);
    expect(final.items.at(-1)).toMatchObject({ text: "new", streaming: false });
  });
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

it.each([
  ["fallback_window", "Message not sent. Choose a model with a larger context window.", "消息未发送。请选择上下文窗口更大的模型。"],
  ["switch_during_reply", "Wait for this reply to finish or stop it before switching.", "请等待当前回复完成，或停止回复后再切换模型。"],
] as const)("localizes the %s refusal in both languages", (code, english, chinese) => {
  try {
    const event = { type: "error", message: "raw fallback", reply_failure: code } as const;
    setLocale("zh-CN");
    expect(run(stateWith(), event).error).toBe(chinese);
    setLocale("en");
    expect(run(stateWith(), event).error).toBe(english);
  } finally { setLocale("en"); }
});
