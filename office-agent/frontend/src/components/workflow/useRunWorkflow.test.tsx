// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ScheduledRun, ScheduledTask } from "../../types/settings";
import type { Workflow } from "../../types/workflow";
import { useRunWorkflow } from "./useRunWorkflow";

const getTaskVersions = vi.hoisted(() => vi.fn());
vi.mock("../../lib/rest", () => ({ getTaskVersions }));

const workflow = (title: string): Workflow => ({
  version: 1,
  inputs: [],
  steps: [{ kind: "tool", id: title, title, tool: "note", args: {}, save_as: null, irreversible: false }],
});
const task = { trigger_id: "t", version: 3, workflow: workflow("now") } as ScheduledTask;
const ranVersions = (...versions: number[]) => ({ run_id: "r", versions }) as ScheduledRun;

function Titles({ run }: { run: ScheduledRun }) {
  return <>{useRunWorkflow(task, run)?.steps.map((step) => step.title).join(",") || "none"}</>;
}

let container: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const show = (run: ScheduledRun) => act(async () => root.render(<Titles run={run} />));

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.useFakeTimers();
  container = document.createElement("div");
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  getTaskVersions.mockReset();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("gives an old run the version it ran last, and a current one the task's own unasked", async () => {
  getTaskVersions.mockResolvedValue({ current: 3, versions: [{ number: 2, workflow: workflow("second") }] });
  await show(ranVersions(3));
  expect(container.textContent).toBe("now");
  expect(getTaskVersions).not.toHaveBeenCalled();
  await show(ranVersions(1, 2));
  expect(container.textContent).toBe("second");
});

it("shows no steps until the version is read, trying again when it can't be", async () => {
  getTaskVersions.mockRejectedValueOnce(new Error("offline"));
  getTaskVersions.mockResolvedValue({ current: 3, versions: [{ number: 1, workflow: workflow("first") }] });
  await show(ranVersions(1));
  expect(container.textContent).toBe("none");
  await act(async () => vi.advanceTimersByTimeAsync(5000));
  expect(container.textContent).toBe("first");
});

it("falls back to the task's own when the version is no longer kept", async () => {
  getTaskVersions.mockResolvedValue({ current: 3, versions: [] });
  await show(ranVersions(1));
  expect(container.textContent).toBe("now");
});
