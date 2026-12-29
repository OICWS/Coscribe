// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import * as rest from "../lib/rest";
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

let hidden = false;
vi.mock("./dock", () => ({ useDockPanel: () => ({ hidden }) }));
const { BackgroundTasksPanel } = await import("./BackgroundTasksPanel");

it("pauses a hidden detail and never shows the previous task's controls while the new one loads", async () => {
  const first: SubAgentTask = {
    task_id: "a", thread_id: "thread", instructions: "", prompt: "First prompt", tool_names: "",
    description: "First task", status: "running", started_at: new Date().toISOString(), finished_at: null,
    result: null, error: null, model: "test", tokens: 0, tool_uses: 0, last_tool: null, pending_approval: null, background: true,
  };
  const second = { ...first, task_id: "b", description: "Second task", prompt: "Second prompt" };
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.spyOn(rest, "getSubAgentTasks").mockResolvedValue([first, second]);
  vi.spyOn(rest, "getBackgroundScripts").mockResolvedValue([]);
  const transcript = vi.spyOn(rest, "getSubAgentTranscript")
    .mockResolvedValueOnce({ task: first, entries: [] })
    .mockImplementation(() => new Promise(() => {}));
  const container = document.createElement("div");
  const root = createRoot(container);
  const show = async (id: string, inactive: boolean) => {
    hidden = inactive;
    await act(async () => root.render(
      <BackgroundTasksPanel threadId="thread" refreshKey={0} focusTaskId={id} onApprove={() => {}} />,
    ));
  };
  try {
    await show("a", false);
    expect(container.textContent).toContain("First prompt");
    expect(container.querySelector('[aria-label="Stop"]')).not.toBeNull();
    await show("b", true);
    expect(transcript).toHaveBeenCalledTimes(1);
    await show("b", false);
    expect(transcript).toHaveBeenLastCalledWith("b");
    expect(container.textContent).toContain("Second task");
    expect(container.textContent).not.toContain("First prompt");
    expect(container.querySelector('[aria-label="Stop"]')).toBeNull();
  } finally {
    act(() => root.unmount());
    hidden = false;
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  }
});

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
