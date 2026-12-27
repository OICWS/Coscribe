// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import * as rest from "../lib/rest";
import { setLocale } from "../lib/i18n";
import type { BackgroundScriptTask, SubAgentTask } from "../types/session";
window.matchMedia ??= (query) => ({
  matches: false,
  media: query,
  onchange: null,
  addListener() {},
  removeListener() {},
  addEventListener() {},
  removeEventListener() {},
  dispatchEvent: () => true,
});

const { BackgroundTasksPanel } = await import("./BackgroundTasksPanel");

it("keeps the recorded duration fixed while another task keeps running", async () => {
  const started = Date.UTC(2026, 11, 7, 8);
  const completed: BackgroundScriptTask = {
    task_id: "completed",
    thread_id: "thread",
    language: "python",
    description: "Completed script",
    status: "succeeded",
    started_at: new Date(started).toISOString(),
    finished_at: new Date(started + 83_000).toISOString(),
    exit_code: 0,
    pid: null,
    note: null,
  };
  vi.useFakeTimers();
  vi.setSystemTime(started + 180_000);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.spyOn(rest, "getSubAgentTasks").mockResolvedValue([]);
  vi.spyOn(rest, "getBackgroundScripts").mockResolvedValue([
    completed,
    { ...completed, task_id: "running", description: "Running script", status: "running", finished_at: null },
    { ...completed, task_id: "older", description: "Older script", finished_at: null },
  ]);
  const container = document.createElement("div");
  const root = createRoot(container);
  try {
    await act(async () => root.render(
      <BackgroundTasksPanel threadId="thread" refreshKey={0} focusTaskId={null} onApprove={() => {}} />,
    ));
    const row = (label: string) =>
      [...container.querySelectorAll("button")].find((button) => button.textContent?.includes(label));
    act(() => row("Finished 2")?.click());
    expect(row("Completed script")?.textContent).toContain("1m 23s");
    expect(row("Older script")?.textContent).toBe("Older scriptPython · Finished");
    expect(container.textContent).toContain("3m 0s");
    await act(async () => vi.advanceTimersByTimeAsync(60_000));
    expect(container.textContent).toContain("4m 0s");
    expect(row("Completed script")?.textContent).toContain("1m 23s");
  } finally {
    act(() => root.unmount());
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});

// The server sends no event for it, and the chat's own lines show these tasks too.
it("says that the finished tasks were cleared", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const done: BackgroundScriptTask = {
    task_id: "done", thread_id: "thread", language: "python", description: "Done", status: "succeeded",
    started_at: "2026-12-07T08:00:00Z", finished_at: "2026-12-07T08:01:00Z", exit_code: 0, pid: null, note: null,
  };
  vi.spyOn(rest, "getSubAgentTasks").mockResolvedValue([]);
  const list = vi.spyOn(rest, "getBackgroundScripts").mockResolvedValue([done]);
  vi.spyOn(rest, "clearFinishedSubAgents").mockResolvedValue({ removed: 0 });
  vi.spyOn(rest, "clearFinishedBackgroundScripts").mockImplementation(async () => {
    list.mockResolvedValue([]);
    return { removed: 1 };
  });
  const cleared = vi.fn();
  const container = document.createElement("div");
  const root = createRoot(container);
  try {
    await act(async () => root.render(
      <BackgroundTasksPanel threadId="thread" refreshKey={0} focusTaskId={null} onApprove={() => {}} onCleared={cleared} />,
    ));
    expect(cleared).not.toHaveBeenCalled();
    await act(async () => container.querySelector<HTMLElement>('[aria-label="Clear finished"]')!.click());
    expect(cleared).toHaveBeenCalledOnce();
  } finally {
    act(() => root.unmount());
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  }
});

// Bug 384: the card said "Searching the web" until the whole task ended.
it("names a search only while the search has no result", async () => {
  const search = { tool_name: "WebSearch", arguments: { query: "Mount Everest" } };
  const task: SubAgentTask = {
    task_id: "agent",
    thread_id: "thread",
    instructions: "",
    prompt: "Look it up",
    tool_names: "",
    description: "Look it up",
    status: "running",
    started_at: new Date().toISOString(),
    finished_at: null,
    result: null,
    error: null,
    model: "fake:model",
    tokens: 0,
    tool_uses: 1,
    last_tool: search,
    current_tool: search,
    pending_approval: null,
    background: true,
  };
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.spyOn(rest, "getBackgroundScripts").mockResolvedValue([]);
  const tasks = vi.spyOn(rest, "getSubAgentTasks").mockResolvedValue([task]);
  const container = document.createElement("div");
  const root = createRoot(container);
  const draw = (refreshKey: number) => act(async () => root.render(
    <BackgroundTasksPanel threadId="thread" refreshKey={refreshKey} focusTaskId={null} onApprove={() => {}} />,
  ));
  const doing = () => container.querySelector(".shimmer-text")?.textContent;
  try {
    await draw(0);
    expect(doing()).toBe("Searching the web");
    tasks.mockResolvedValue([{ ...task, current_tool: null }]);
    await draw(1);
    expect(doing()).toBe("Thinking");
    setLocale("zh-CN");
    await draw(2);
    expect(doing()).toBe("思考中");
    tasks.mockResolvedValue([{ ...task, status: "succeeded", current_tool: null, finished_at: task.started_at }]);
    await draw(3);
    expect(doing()).toBeUndefined();
  } finally {
    setLocale("en");
    act(() => root.unmount());
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  }
});
