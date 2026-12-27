import { describe, expect, it } from "vitest";
import type { LogItem } from "../state/reducer";
import { bindSavedMessage, editableMessageId, fullTime, messagesLeavingChanges } from "./messageActions";

const user = (turnIndex: number): LogItem => ({ id: `u${turnIndex}`, kind: "user", text: "q", turnIndex });
const call = (toolName: string, args: Record<string, unknown> = {}, extra: Partial<{ isError: boolean; result: unknown }> = { result: "ok" }): LogItem => ({
  id: toolName,
  kind: "tool",
  toolName,
  arguments: args,
  ...extra,
});

describe("which messages a rewind would leave changes after", () => {
  it("marks every message before a call that wrote a file, and none after it", () => {
    const items = [user(0), call("Read"), user(1), call("WriteDocument"), user(2), call("Grep")];
    expect([...messagesLeavingChanges(items)].sort()).toEqual([0, 1]);
  });

  it("counts commands, connector actions and calls through use_tool", () => {
    expect(messagesLeavingChanges([user(0), call("RunPython")]).has(0)).toBe(true);
    for (const tool of ["BuildPresentation", "FillTemplate", "CropImage", "AcceptTrackedChanges", "ConvertFile"]) {
      expect(messagesLeavingChanges([user(0), call(tool)]).has(0), tool).toBe(true);
    }
    expect(messagesLeavingChanges([user(0), call("notion_create_page")]).has(0)).toBe(true);
    expect(messagesLeavingChanges([user(0), call("UseTool", { name: "Edit" })]).has(0)).toBe(true);
  });

  it("ignores reads, the task list, failed calls and calls still waiting", () => {
    const items = [user(0), call("ReadSpreadsheet"), call("TaskCreate"), call("Write", {}, { isError: true, result: "x" }), call("Edit", {}, {})];
    expect(messagesLeavingChanges(items).size).toBe(0);
  });
});

describe("the full time under a relative one", () => {
  it("is empty for a time it can't read", () => {
    expect(fullTime("not a time")).toBe("");
  });
});

describe("persisted user identity", () => {
  it("binds identical live sends by request on their original connection in either reply order", () => {
    const rows = [{ turnIndex: 0, requestId: "first" }, { turnIndex: 1, requestId: "second" }];
    const one = bindSavedMessage(rows, "tab", "tab", "second", "B");
    expect(one).toEqual([rows[0], { turnIndex: 1, messageId: "B" }]);
    const two = bindSavedMessage(one!, "tab", "tab", "first", "A");
    expect(two!.map(row => editableMessageId(two!, row))).toEqual(["A", "B"]);
    expect(bindSavedMessage(two!, "tab", "tab", "first", "B")).toBeNull();
    expect(rows[0]).toEqual({ turnIndex: 0, requestId: "first" });
  });

  it("refuses stale sockets, ambiguous receipts and IDs already in use", () => {
    const pending = { turnIndex: 0, requestId: "r" };
    const saved = { turnIndex: 1, messageId: "used" };
    expect(bindSavedMessage([pending], "now", "old", "r", "A")).toBeNull();
    expect(bindSavedMessage([pending, pending], "now", "now", "r", "A")).toBeNull();
    expect(bindSavedMessage([pending, saved], "now", "now", "r", "used")).toBeNull();
    expect(bindSavedMessage([pending], "now", "now", "r", " ")).toBeNull();
    expect(bindSavedMessage([pending], "now", "now", "unknown", "A")).toBeNull();
  });

  it("never falls back to an ordinal or a React row key", () => {
    for (const row of [
      { turnIndex: -1, messageId: "archived" }, { turnIndex: 3, id: "react" },
      { turnIndex: 0, requestId: "pending" }, { turnIndex: 1, messageId: "" },
    ]) expect(editableMessageId([row], row)).toBeNull();
    const saved = { turnIndex: 13, messageId: "q26" };
    expect(editableMessageId([saved, { ...saved }], saved)).toBeNull();
    expect(editableMessageId([saved], { ...saved })).toBeNull();
    expect(editableMessageId([saved], saved)).toBe("q26");
  });
});
