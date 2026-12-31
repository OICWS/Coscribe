// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "../lib/i18n";
import * as rest from "../lib/rest";
import type { ProgressItem } from "../lib/workflowProgress";
import type { ThreadActivity } from "../types/session";
import { TaskPanel } from "./TaskPanel";

const dock = { tabbed: true };
vi.mock("./dock/dockContext", () => ({ useDockPanel: () => dock }));
vi.mock("./dock", async () => ({ ...await import("./dock/TaskPanelSection"), useDockPanel: () => dock }));
vi.mock("./environment", () => import("./environment/FolderNotes"));
const empty: ThreadActivity = { tasks: [], outputs: [], references: [], tools: [], connectors: [], skills: [] };
const active: ThreadActivity = {
  ...empty,
  tasks: [
    { id: "a", content: "Read data", status: "completed" },
    { id: "b", content: "Check totals", status: "in_progress" },
  ],
  outputs: [{ name: "report.pdf", path: "report.pdf", exists: true, openable: true, modified_at: null }],
  tools: [{ name: "Read", count: 2 }],
};
const preference = "coscribe.taskPanel.collapsed";
let host: HTMLDivElement;
let root: Root;
const openPlan = vi.fn();

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  dock.tabbed = true;
  host = document.createElement("div");
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  setLocale("en");
  localStorage.removeItem(preference);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

function show(refreshSignal = "1", threadId = "thread", workflowSteps: ProgressItem[] | null = null) {
  act(() => root.render(
    <TaskPanel threadId={threadId} title="Weekly report" task={null} run={null} workflowSteps={workflowSteps}
      refreshSignal={refreshSignal} delivery={{ requested: [], sent: [], working: [], workspaceRoot: "", written: [], drafts: [] }} onOpenTask={vi.fn()} onOpenPlan={openPlan} />,
  ));
}

const settle = () => act(async () => { await vi.advanceTimersByTimeAsync(500); });
function button(text: string) {
  const found = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes(text));
  if (!found) throw new Error(`Missing ${text}`);
  return found;
}
const expanded = (name: string) => button(name).getAttribute("aria-expanded");

it("keeps empty sections compact and reveals new data without overriding manual choices", async () => {
  vi.spyOn(rest, "getThreadActivity").mockResolvedValueOnce(empty).mockResolvedValue(active);
  show();
  expect(host.querySelector('[role="status"]')).not.toBeNull();
  expect(button("Outputs").disabled).toBe(true);
  await settle();
  expect(["Progress", "Outputs", "Context"].map(expanded)).toEqual(["false", "false", "false"]);
  expect(button("Outputs").textContent).toContain("0 files");
  act(() => button("Context").click());
  expect(host.textContent).toContain("Track tools");
  act(() => button("Context").click());
  show("2");
  await settle();
  expect(["Progress", "Outputs", "Context"].map(expanded)).toEqual(["true", "true", "false"]);
  expect(button("Progress").textContent).toContain("1 of 2 done");
  expect(button("Open plan").textContent).toContain("Check totals");
  act(() => button("Open plan").click());
  expect(openPlan).toHaveBeenCalledOnce();
  expect(button("Outputs").textContent).toContain("1 file");
  expect(host.textContent).toContain("report.pdf");
  expect(button("Context").textContent).toContain("1 item");
  act(() => button("Outputs").click());
  show("3");
  await settle();
  expect(expanded("Outputs")).toBe("false");
  expect(localStorage.getItem(preference)).toBeNull();
  show("3", "another-thread");
  await settle();
  expect(expanded("Outputs")).toBe("true");
});

it("keeps the flexible disclosure choices separate from the tabbed ones", async () => {
  vi.spyOn(rest, "getThreadActivity").mockResolvedValue(empty);
  localStorage.setItem(preference, "context");
  dock.tabbed = false;
  show();
  await settle();
  expect(["Progress", "Outputs", "Context"].map(expanded)).toEqual(["true", "true", "false"]);
  act(() => button("Progress").click());
  expect(localStorage.getItem(preference)).toBe("context,progress");
  dock.tabbed = true;
  show();
  act(() => button("Progress").click());
  dock.tabbed = false;
  show();
  expect(["Progress", "Outputs", "Context"].map(expanded)).toEqual(["false", "true", "false"]);
  expect(localStorage.getItem(preference)).toBe("context,progress");
});

it("allows retries and keeps the last successful outputs when a refresh fails", async () => {
  vi.spyOn(rest, "getThreadActivity").mockRejectedValueOnce(new Error()).mockResolvedValueOnce(active).mockRejectedValue(new Error());
  show();
  await settle();
  expect(host.querySelector('[role="alert"]')?.textContent).toContain("load task details");
  act(() => button("Retry").click());
  await settle();
  expect(host.querySelector('[role="alert"]')).toBeNull();
  show("2");
  await settle();
  expect(host.querySelector('[role="alert"]')?.textContent).toContain("refresh task details");
  expect(host.textContent).toContain("report.pdf");
});

it("shows live workflow progress even before activity loads", () => {
  show("1", "run", active.tasks);
  expect(host.querySelector('[aria-current="step"]')?.textContent).toContain("Check totals");
  expect(button("Progress").textContent).toContain("1 of 2 done");
  expect(button("Outputs").disabled).toBe(true);
  expect(host.textContent).not.toContain("Open plan");
  show("2", "run", [{ ...active.tasks[0], status: "failed" }]);
  expect(host.textContent).toContain("stopped");
  expect(host.querySelector('[aria-current="step"]')).toBeNull();
});

it("keeps file errors visible when the user collapses Outputs", async () => {
  vi.spyOn(rest, "getThreadActivity").mockResolvedValue(active);
  vi.spyOn(rest, "openThreadFile").mockRejectedValue(new Error());
  show();
  await settle();
  await act(async () => {
    button("report.pdf").click();
    button("Outputs").click();
  });
  expect(expanded("Outputs")).toBe("false");
  expect(host.querySelector('[role="alert"]')?.textContent).toContain("report.pdf");
});

it("delays the task skeleton and removes it when activity arrives", async () => {
  vi.spyOn(rest, "getThreadActivity").mockResolvedValue(active);
  show();
  const skeleton = host.querySelector('[role="status"][aria-busy="true"]');
  expect(skeleton?.getAttribute("aria-label")).toBe("Loading task details…");
  expect(skeleton?.childElementCount).toBe(0);
  await act(async () => { await vi.advanceTimersByTimeAsync(200); });
  expect(skeleton?.childElementCount).toBeGreaterThan(0);
  await settle();
  expect(host.querySelector('[aria-busy="true"]')).toBeNull();
});

it("translates empty and populated section counts when the language changes", async () => {
  vi.spyOn(rest, "getThreadActivity").mockResolvedValueOnce(empty).mockResolvedValue(active);
  setLocale("zh-CN");
  show();
  await settle();
  expect(button("进度").textContent).toContain("0 个步骤");
  expect(button("生成的文件").textContent).toContain("0 个文件");
  show("2");
  await settle();
  expect(button("进度").textContent).toContain("已完成 1/2");
  expect(button("生成的文件").textContent).toContain("1 个文件");
  expect(button("参考内容").textContent).toContain("1 项");
  setLocale("en");
  show("2");
  expect(button("Progress").textContent).toContain("1 of 2 done");
  expect(button("Outputs").textContent).toContain("1 file");
});

it("explains empty outputs in the chosen language", async () => {
  vi.spyOn(rest, "getThreadActivity").mockResolvedValue(empty);
  setLocale("en");
  show();
  await settle();
  act(() => button("Outputs").click());
  expect(host.textContent).toContain("Finished files and files you requested appear here. Find working files in Workspace.");
  setLocale("zh-CN");
  show();
  expect(host.textContent).toContain("已完成的文件和你要求的文件会显示在这里。制作过程中的文件可以在工作区里查看。");
  expect(host.textContent).not.toContain("Finished files");
});

const changedRules = {
  notes: false, skills: [], skills_left_out: [], settings: true, connectors: [], variables: {}, trusted: false, revision: "r1",
  rules: { deny: [], ask: [], allow: [] }, rules_changed: true, rules_ending: { deny: ["Write"], ask: [] },
};
const withRules = { ...empty, folders: [{ path: "/sales", name: "sales", brief: "", written_at: null, writing: false, workspace: changedRules }] };

it("accepts a folder's settings from its card", async () => {
  vi.spyOn(rest, "getThreadActivity").mockResolvedValue(withRules);
  const accept = vi.spyOn(rest, "acceptWorkspaceNotes").mockResolvedValue({ workspace: null, changed: false });
  show();
  await settle();
  await act(async () => button("Confirm").click());
  expect(accept).toHaveBeenCalledWith("thread", "/sales", "r1");
  expect(host.textContent).not.toContain("Confirm");
});

it("shows what the folder holds now when its card was out of date", async () => {
  vi.spyOn(rest, "getThreadActivity").mockResolvedValue(withRules);
  const now = { ...changedRules, revision: "r2", rules_ending: { deny: ["Write"], ask: ["DeleteFile"] } };
  const request = vi.fn(async (_url: string, _init: RequestInit) => Response.json({ error: "changed", workspace: now }, { status: 409 }));
  vi.stubGlobal("fetch", request);
  show();
  await settle();
  expect(host.textContent).not.toContain("DeleteFile");
  await act(async () => button("Confirm").click());
  await settle();
  expect(JSON.parse(request.mock.calls[0][1].body as string)).toEqual({ path: "/sales", revision: "r1" });
  expect(host.textContent).toContain("DeleteFile");
  expect(host.querySelector("[role=alert]")!.textContent).toContain("nothing was accepted");
  await act(async () => button("Confirm").click());
  expect(JSON.parse(request.mock.calls[1][1].body as string)).toEqual({ path: "/sales", revision: "r2" });
});
