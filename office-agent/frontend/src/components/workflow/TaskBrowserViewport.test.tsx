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
const picker = '[aria-haspopup="menu"]';
function choices() {
  click(picker);
  return Array.from(document.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"]'));
}
function pick(size: string) {
  const option = choices().find(button => button.textContent?.includes(size));
  act(() => option!.click());
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  Element.prototype.scrollIntoView = () => {};
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

it.each([workflow, null])("accepts a proposed size and gives the user's edit precedence", steps => {
  act(() => root.render(<Form steps={steps} proposed={suggestion} />));
  expect(result()).toEqual({ changes: { browser_viewport: suggestion }, invalid: false });
  expect(host.querySelector("input")).toBeNull();
  const options = choices();
  expect(options.map(o => o.textContent?.match(/\d+ × \d+/)?.[0])).toEqual([
    "1280 × 720", "1280 × 768", "1366 × 768", "1440 × 900", "1920 × 1080",
  ]);
  expect(options[3].getAttribute("aria-checked")).toBe("true");
  act(() => options[0].click());
  expect(result().changes).toEqual({ browser_viewport: { width: 1280, height: 720 } });
  click('[role="switch"]');
  expect(result()).toEqual({ changes: { browser_viewport: null }, invalid: false });
});

it("preserves a saved size and a different suggestion outside the presets", () => {
  const saved = { width: 1536, height: 960 };
  const task = { ...legacy, browser_viewport: saved };
  const proposed = { width: 1600, height: 1000 };
  act(() => root.render(<Form task={task} proposed={proposed} />));
  expect(result().changes).toEqual({ browser_viewport: proposed });
  pick("1536 × 960");
  expect(result().changes).toEqual({});
  pick("1366 × 768");
  expect(result().changes).toEqual({ browser_viewport: { width: 1366, height: 768 } });
  pick("1600 × 1000");
  expect(result().changes).toEqual({ browser_viewport: proposed });
});

it("never silently rounds a saved layout to a preset", () => {
  const saved = { width: 1366, height: 770 };
  act(() => root.render(<Form task={{ ...legacy, browser_viewport: saved }} />));
  click("[aria-expanded]");
  expect(host.querySelector(picker)?.textContent).toContain("1366 × 770");
  expect(result().changes).toEqual({});
  pick("1366 × 768");
  expect(result().changes).toEqual({ browser_viewport: { width: 1366, height: 768 } });
});

it("requires a valid selection for a malformed draft", () => {
  act(() => root.render(<Form proposed={{ width: 1440, height: 239 }} />));
  expect(result().invalid).toBe(true);
  pick("1920 × 1080");
  expect(result()).toEqual({ changes: { browser_viewport: { width: 1920, height: 1080 } }, invalid: false });
});

it("leaves a legacy workflow alone until it opts into a fixed layout", () => {
  act(() => root.render(<Form task={legacy} />));
  click("[aria-expanded]");
  expect(host.querySelector(picker)).toBeNull();
  expect(result().changes).toEqual({});
  click('[role="switch"]');
  expect(result().changes).toEqual({ browser_viewport: { width: 1280, height: 768 } });
});

it("doesn't overwrite concurrent edits and can explicitly return to the old layout", () => {
  act(() => root.render(<Form task={{ ...legacy, browser_viewport: suggestion }} />));
  expect(result().changes).toEqual({});
  const updated = { ...legacy, browser_viewport: { width: 1366, height: 768 } };
  act(() => root.render(<Form task={updated} />));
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
