// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { BrowserViewport, ScheduledTask } from "../../types/settings";
import type { Workflow } from "../../types/workflow";

window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
const { useTaskViewport } = await import("./TaskBrowserViewport");
const workflow: Workflow = {
  version: 1, inputs: [],
  steps: [{ kind: "tool", tool: "OpenPage", args: {}, id: "open", title: "Open", irreversible: false, save_as: null }],
};
const suggestion = { width: 1440, height: 900 };
const legacy = { trigger_id: "old" } as ScheduledTask;
let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;

function Form({ task = null, steps = workflow, proposed }: {
  task?: ScheduledTask | null; steps?: Workflow | null; proposed?: BrowserViewport;
}) {
  const { changes, invalid, fields } = useTaskViewport(task, steps, proposed);
  return <>{fields}<output>{JSON.stringify({ changes, invalid })}</output></>;
}
const result = () => JSON.parse(host.querySelector("output")!.textContent!);
const click = (selector: string) => act(() => host.querySelector<HTMLButtonElement>(selector)!.click());
const change = (index: number, value: string) => act(() => {
  const input = host.querySelectorAll("input")[index];
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
});

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});

it.each([workflow, null])("accepts a proposed size and gives the user's edit precedence", steps => {
  act(() => root.render(<Form steps={steps} proposed={suggestion} />));
  expect(result()).toEqual({ changes: { browser_viewport: suggestion }, invalid: false });
  expect(host.querySelectorAll("input")).toHaveLength(2);
  change(1, "800");
  expect(result().changes).toEqual({ browser_viewport: { width: 1440, height: 800 } });
  for (const invalid of ["", "239", "640.5", "2161"]) {
    change(1, invalid);
    expect(result().invalid).toBe(true);
  }
  click('[role="switch"]');
  expect(result()).toEqual({ changes: { browser_viewport: null }, invalid: false });
});

it("leaves a legacy workflow alone until it opts into a fixed layout", () => {
  act(() => root.render(<Form task={legacy} />));
  click("[aria-expanded]");
  expect(host.querySelector("input")).toBeNull();
  expect(result().changes).toEqual({});
  click('[role="switch"]');
  expect(result().changes).toEqual({ browser_viewport: { width: 1280, height: 768 } });
});

it("doesn't overwrite concurrent edits and can explicitly return to the old layout", () => {
  act(() => root.render(<Form task={{ ...legacy, browser_viewport: suggestion }} />));
  expect(result().changes).toEqual({});
  click("[aria-expanded]");
  click('[role="switch"]');
  expect(result().changes).toEqual({ browser_viewport: null });
});

it("keeps new scheduled prompts fixed by default but omits the controls for a file-only workflow", () => {
  act(() => root.render(<Form steps={null} />));
  expect(result().changes).toEqual({ browser_viewport: { width: 1280, height: 768 } });
  act(() => root.render(<Form steps={{ ...workflow, steps: [] }} />));
  expect(host.querySelector("button")).toBeNull();
  expect(result().changes).toEqual({});
});
