// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { type BackgroundEntry, backgroundRuns, changesBackgroundTasks } from "../../lib/backgroundTasks";
import { setLocale } from "../../lib/i18n";
import * as rest from "../../lib/rest";
import type { ToolRunGroup } from "../../lib/transcriptGrouping";
import type { LogItem } from "../../state/reducer";
import type { BackgroundScriptTask } from "../../types/session";
import type { WsServerEvent } from "../../types/wire";
import { BackgroundTasks } from "./contexts";
import { ToolRunGroupView } from "./ToolRuns";

const task = (task_id: string, status: BackgroundScriptTask["status"], reported = false): BackgroundScriptTask => ({
  task_id, status, reported, thread_id: "t", language: "python", description: "", started_at: "", finished_at: null, exit_code: null, pid: null, note: null,
});
const moved = (id: string, description: string): LogItem => ({
  id, kind: "tool", toolName: "RunPython", arguments: { description, script: "x" },
  result: { status: "running_in_background", task_id: id, output_so_far: "half", note: "It moved" },
});

let root: Root;
let box: HTMLElement;
beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  box = document.createElement("div");
  root = createRoot(box);
});
afterEach(() => {
  act(() => root.unmount());
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  setLocale("en");
});

/** The headline of these calls with these tasks in the list, while a turn runs or after it. */
function draw(items: LogItem[], tasks: BackgroundScriptTask[], turnInFlight = true): string {
  const runs = backgroundRuns(tasks.map((one): BackgroundEntry => ({ kind: "script", task: one })), turnInFlight);
  act(() => root.render(
    <BackgroundTasks.Provider value={{ statuses: {}, runs, open: () => {} }}>
      <ToolRunGroupView group={{ kind: "tool_run", id: "g", items } as ToolRunGroup} live={false} onApprove={() => {}} onPptxShapePicked={() => {}} />
    </BackgroundTasks.Provider>,
  ));
  return box.textContent ?? "";
}

describe("the line of a command that went to the background", () => {
  it("says how the task is doing, on that line", () => {
    const line = (status: BackgroundScriptTask["status"], reported = true) => draw([moved("a", "Add up March")], [task("a", status, reported)]);
    expect(line("running", false)).toBe("Running in background: Add up March");
    expect(line("succeeded")).toBe("Finished in background: Add up March");
    expect(line("killed")).toBe("Stopped in background: Add up March");
    expect(box.querySelector(".text-\\[var\\(--danger\\)\\]")).toBeNull();
    expect(line("failed")).toBe("Ended with an error in background: Add up March");
    expect(box.querySelector(".text-\\[var\\(--danger\\)\\]")).not.toBeNull();
    expect(line("timed_out")).toBe("Stopped at its time limit in background: Add up March");
  });

  it("says that the model still has to read the end, only while a turn keeps it from doing so", () => {
    const line = (one: BackgroundScriptTask, turnInFlight = true) => draw([moved("a", "Add up March")], [one], turnInFlight);
    expect(line(task("a", "succeeded"))).toBe("Finished in background, waiting for AI to process: Add up March");
    expect(line(task("a", "failed"))).toBe("Ended with an error in background, waiting for AI to process: Add up March");
    expect(line(task("a", "succeeded", true))).toBe("Finished in background: Add up March");
    expect(line(task("a", "succeeded"), false)).toBe("Finished in background: Add up March");
    // No report follows a task that Coscribe's own closing cut off.
    expect(line(task("a", "interrupted"))).toBe("Cut off in background when Coscribe closed: Add up March");
    setLocale("zh-CN");
    expect(line(task("a", "succeeded"))).toBe("后台任务已完成，等待 AI 处理：Add up March");
  });

  it("covers a command started in the background, and claims nothing once its record is cleared", () => {
    const start: LogItem = { id: "s", kind: "tool", toolName: "RunCommandInBackground", arguments: { description: "Build", command: "make" }, result: { task_id: "s", status: "running" } };
    expect(draw([start], [task("s", "succeeded", true)])).toBe("Finished in background: Build");
    expect(draw([start], [])).toBe("Started a background command: Build");
    expect(draw([moved("a", "Add up March")], [])).toBe("Moved to background: Add up March");
  });

  it("keeps two tasks apart when the later one ends first", () => {
    const items = [moved("a", "Add up March"), moved("b", "Add up April")];
    expect(draw(items, [task("a", "running"), task("b", "succeeded")])).toBe("2 background tasks (1 still running)");
    act(() => box.querySelector("button")!.click());
    expect([...box.querySelectorAll("button")].slice(1).map((row) => row.textContent)).toEqual([
      "Running in background: Add up March",
      "Finished in background, waiting for AI to process: Add up April",
    ]);
    expect(draw(items, [task("a", "failed"), task("b", "succeeded", true)])).toMatch(/^2 background tasks ended, waiting for AI to process\(1 failed\)/);
  });

  it("is not counted with the commands that ran", () => {
    const ran = (id: string): LogItem => ({ id, kind: "tool", toolName: "RunPython", arguments: { description: id }, result: { exit_code: 0 } });
    expect(draw([ran("x"), ran("y"), moved("a", "Add up March")], [task("a", "running")]))
      .toBe("Ran 2 commands, running in background: Add up March");
  });
});

describe("the opened line", () => {
  it("shows what the task printed after it was moved, and follows it while it runs", async () => {
    vi.useFakeTimers();
    const log = vi.spyOn(rest, "getBackgroundScriptLog").mockResolvedValue({ task: task("a", "running"), output: "half\n" });
    draw([moved("a", "Add up March")], [task("a", "running")]);
    await act(async () => box.querySelector("button")!.click());
    expect(box.textContent).toMatch(/half$/);
    log.mockResolvedValue({ task: task("a", "succeeded"), output: "half\nTotal 801\n" });
    await act(async () => vi.advanceTimersByTimeAsync(2_000));
    expect(box.textContent).toMatch(/half\nTotal 801$/);
    log.mockClear();
    await act(async () => vi.advanceTimersByTimeAsync(60_000));
    // The end is read once more, and then the log can't change.
    expect(log.mock.calls.length).toBeLessThanOrEqual(1);
  });

  it("keeps its place without words while the output is on its way", async () => {
    vi.spyOn(rest, "getBackgroundScriptLog").mockReturnValue(new Promise(() => {}));
    draw([moved("a", "Add up March")], [task("a", "running")]);
    await act(async () => box.querySelector("button")!.click());
    expect(box.querySelector('[role="status"]')?.getAttribute("aria-busy")).toBe("true");
    expect(box.textContent).toBe("Running in background: Add up March");
  });

  it("says so when nothing was printed", async () => {
    vi.spyOn(rest, "getBackgroundScriptLog").mockResolvedValue({ task: task("a", "succeeded"), output: "" });
    draw([moved("a", "Add up March")], [task("a", "succeeded")]);
    await act(async () => box.querySelector("button")!.click());
    expect(box.textContent).toMatch(/No output\.$/);
  });
});

it("reads the task list again when a task changes, and when the model hears or reads how one ended", () => {
  const changes = (event: object) => changesBackgroundTasks(event as WsServerEvent);
  expect(changes({ type: "background_tasks_changed", task_id: "a", status: "succeeded" })).toBe(true);
  expect(changes({ type: "turn_started", text: "[Background task finished]" })).toBe(true);
  expect(changes({ type: "tool_result", tool_name: "CheckBackgroundTask" })).toBe(true);
  expect(changes({ type: "tool_result", tool_name: "Read" })).toBe(false);
  expect(changes({ type: "approval_required", subagent_id: "s" })).toBe(true);
  expect(changes({ type: "approval_required" })).toBe(false);
});
