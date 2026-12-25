// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setLocale } from "../../lib/i18n";
import { waitsOnTheModel } from "../../lib/simpleView";
import { groupTurns, type ToolRunGroup } from "../../lib/transcriptGrouping";
import { chatReducer, initialChatState, type LogItem } from "../../state/reducer";
import { WaitingForModel } from "./Elapsed";
import { ToolRunGroupView } from "./ToolRuns";

let root: Root;
let box: HTMLElement;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.useFakeTimers({ now: 1_000_000 });
  box = document.createElement("div");
  root = createRoot(box);
});
afterEach(() => {
  act(() => root.unmount());
  vi.useRealTimers();
  vi.unstubAllGlobals();
  setLocale("en");
});

const pass = (ms: number) => act(() => vi.advanceTimersByTime(ms));

describe("the line while the model hasn't answered", () => {
  it("shows after a moment with the time, and says what to do after a minute", () => {
    act(() => root.render(<WaitingForModel />));
    expect(box.textContent).toBe("");
    pass(12_000);
    expect(box.textContent).toBe("Waiting for the model’s reply… 12s");
    pass(48_000);
    expect(box.textContent).toContain("Still waiting. You can stop and try again.");
  });

  it("is there only when nothing else is going on", () => {
    const user: LogItem = { id: "u", kind: "user", text: "go", turnIndex: 0 };
    const call = (extra: object): LogItem => ({ id: "c", kind: "tool", toolName: "Read", arguments: {}, ...extra });
    const waits = (...items: LogItem[]) => waitsOnTheModel(groupTurns([user, ...items])[0]);
    expect(waits()).toBe(true);
    expect(waits(call({ result: "x" }))).toBe(true);
    expect(waits(call({}))).toBe(false);
    expect(waits({ id: "a", kind: "agent", text: "Hi", streaming: true })).toBe(false);
    expect(waits({ id: "p", kind: "approval", toolName: "Write", arguments: {}, status: "pending" })).toBe(false);
    const draft = { id: "d", kind: "task_draft", draft: {} } as LogItem & { kind: "task_draft" };
    expect(waits({ ...draft, status: "pending" })).toBe(false);
    expect(waits({ ...draft, status: "saved" })).toBe(true);
  });
});

describe("a running command", () => {
  const draw = (...items: LogItem[]) =>
    renderToStaticMarkup(
      <ToolRunGroupView group={{ kind: "tool_run", id: "g", items } as ToolRunGroup} live onApprove={() => {}} onPptxShapePicked={() => {}} />,
    ).replace(/<[^>]+>/g, "");
  const started = (tool_name: string) =>
    chatReducer(initialChatState, { type: "tool_started", tool_name, arguments: { description: "Add up March", path: "a.md" } }).items.at(-1)!;

  it("shows how long it has run, counted from when this page saw it start", () => {
    const item = started("RunPython");
    vi.setSystemTime(1_042_000);
    expect(draw(item)).toBe("Running a command: Add up March · 42s");
    expect(draw(started("Read"))).toBe("Reading a.md");
  });

  it("shows its time in the folded line of a run that began with other calls", () => {
    const read: LogItem = { id: "r", kind: "tool", toolName: "Read", arguments: { path: "a.md" }, result: "x" };
    const item = started("RunPython");
    vi.setSystemTime(1_042_000);
    expect(draw(read, item)).toMatch(/running a command: Add up March · 42s$/);
    expect(draw(item, { ...read, id: "r2", result: undefined })).not.toContain("42s");
  });

  it("shows no time for one read from the history", () => {
    expect(draw({ id: "h", kind: "tool", toolName: "RunPython", arguments: { description: "Add up March" } })).toBe("Running a command: Add up March");
  });

  it("counts an approved command from the approval", () => {
    const asked: LogItem = { id: "p", kind: "approval", toolName: "RunPython", arguments: { description: "Add up March" }, status: "pending" };
    const state = chatReducer({ ...initialChatState, items: [asked] }, { type: "local_approval_resolved", id: "p", approved: true });
    vi.setSystemTime(1_005_000);
    expect(draw(state.items[0])).toBe("Running a command: Add up March · 5s");
  });
});
