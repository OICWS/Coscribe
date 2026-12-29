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
let tabbed = false;
vi.mock("./dock", () => ({ useDockPanel: () => ({ hidden, tabbed }) }));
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
    expect(container.querySelector('[aria-label="Task status"]')).toBeNull();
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

function agent(id: string, status: SubAgentTask["status"], minute: number): SubAgentTask {
  return {
    task_id: id, thread_id: "thread", description: `Task ${id}`, instructions: "", prompt: `Prompt ${id}`, tool_names: "",
    status, started_at: new Date(Date.UTC(2026, 11, 7, 8, minute)).toISOString(), finished_at: null,
    result: null, error: null, model: "test", tokens: 0, tool_uses: 0, last_tool: null, background: true,
    pending_approval: status === "needs_approval" ? {
      id: `approval-${id}`, tool_name: "Write", arguments: { path: "report.txt" }, before_preview: null, after_preview: null,
    } : null,
  };
}

it("prioritizes approvals in the tabbed summary and reveals a card only on a new request", async () => {
  const agents = [agent("new", "needs_approval", 1), agent("first", "needs_approval", 0), agent("live", "running", 2)];
  const script: BackgroundScriptTask = {
    task_id: "success", thread_id: "thread", language: "shell", description: "Finished task", status: "succeeded",
    started_at: agents[0].started_at, finished_at: agents[2].started_at, exit_code: 0, pid: null, note: null,
  };
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.spyOn(rest, "getSubAgentTasks").mockResolvedValue(agents);
  vi.spyOn(rest, "getBackgroundScripts").mockResolvedValue([
    script, { ...script, task_id: "timeout", status: "timed_out" }, { ...script, task_id: "killed", status: "killed" },
  ]);
  vi.spyOn(rest, "getSubAgentTranscript").mockImplementation(async (id) => ({
    task: agents.find((task) => task.task_id === id)!, entries: [],
  }));
  const original = HTMLElement.prototype.scrollIntoView;
  const scrolled: string[] = [];
  HTMLElement.prototype.scrollIntoView = function () { scrolled.push(this.dataset.waiting ?? "other"); };
  tabbed = true;
  const container = document.createElement("div");
  const root = createRoot(container);
  const onApprove = vi.fn();
  const render = (focusTaskId: string | null, focusRequest: number, refreshKey = 0) => act(async () => {
    root.render(<BackgroundTasksPanel threadId="thread" refreshKey={refreshKey} focusTaskId={focusTaskId} focusRequest={focusRequest} onApprove={onApprove} />);
  });
  try {
    await render(null, 0);
    const summary = container.querySelector('[aria-label="Task status"]');
    for (const text of ["2 waiting for approval", "1 running", "1 completed", "1 failed", "1 stopped"]) {
      expect(summary?.textContent).toContain(text);
    }
    expect(container.textContent).toMatch(/Task first.*Task new.*Task live/);
    await act(async () => summary!.querySelector("button")!.click());
    expect(scrolled).toEqual(["approval-first"]);
    expect(container.querySelector('[data-waiting="approval-first"]')?.textContent).toContain("Approve");

    await render("first", 1);
    await render("first", 1, 1);
    expect(scrolled).toEqual(["approval-first", "approval-first"]);
    act(() => container.querySelector<HTMLButtonElement>('[aria-label="All background tasks"]')!.click());
    await act(async () => [...container.querySelectorAll("button")].find((b) => b.textContent === "View transcript")!.click());
    await render("first", 1, 2);
    expect(container.textContent).toContain("Prompt live");

    hidden = true;
    await render("first", 2, 2);
    expect(scrolled).toHaveLength(2);
    hidden = false;
    await render("first", 2, 2);
    expect(scrolled).toEqual(["approval-first", "approval-first", "approval-first"]);
    expect(onApprove).not.toHaveBeenCalled();
  } finally {
    act(() => root.unmount());
    hidden = tabbed = false;
    HTMLElement.prototype.scrollIntoView = original;
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  }
});
