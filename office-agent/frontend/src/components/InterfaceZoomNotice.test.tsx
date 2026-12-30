// @vitest-environment jsdom
import { act, StrictMode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { InterfaceZoomNotice } from "./InterfaceZoomNotice";

let host: HTMLElement;
let root: Root;
let report: (state: { percent: number; notify: boolean }) => void;
const change = vi.fn();
const stop = vi.fn();

function mount(desktop = true) {
  if (desktop) vi.stubGlobal("coscribeDesktop", {
    changeInterfaceZoom: change,
    onInterfaceZoom: (callback: typeof report) => {
      report = callback;
      return stop;
    },
  });
  act(() => root.render(<StrictMode><InterfaceZoomNotice /></StrictMode>));
  change.mockClear();
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  vi.useRealTimers();
});

const wheel = (deltaY: number, ctrlKey = true) =>
  host.dispatchEvent(new WheelEvent("wheel", { deltaY, ctrlKey, bubbles: true, cancelable: true }));
const key = (key: string) =>
  host.dispatchEvent(new KeyboardEvent("keydown", { key, ctrlKey: true, bubbles: true, cancelable: true }));

it("lets a browser tab keep its own zoom", () => {
  mount(false);
  expect(wheel(-120)).toBe(true);
  expect(key("+")).toBe(true);
});

it("steps once per wheel notch, accumulates small deltas and leaves ordinary scrolling alone", () => {
  mount();
  expect(wheel(100, false)).toBe(true);
  expect(wheel(0)).toBe(true);
  expect(wheel(-100)).toBe(false);
  expect(wheel(100)).toBe(false);
  for (let i = 0; i < 3; ++i) wheel(-10);
  expect(change.mock.calls).toEqual([["in"], ["out"], ["in"]]);
});

it("respects local zoom handlers and supports both plus key layouts", () => {
  mount();
  host.addEventListener("wheel", e => e.preventDefault(), { once: true });
  host.addEventListener("keydown", e => e.preventDefault(), { once: true });
  wheel(-100);
  key("0");
  expect(change).not.toHaveBeenCalled();
  for (const k of ["+", "=", "-", "0"]) expect(key(k)).toBe(false);
  expect(key("p")).toBe(true);
  expect(change.mock.calls).toEqual([["in"], ["in"], ["out"], [100]]);
});

it("shows only local changes, restarts the timer and lets Reset restore 100%", () => {
  mount();
  const update = (percent: number, notify = true) => act(() => report({ percent, notify }));
  const tick = (ms: number) => act(() => { vi.advanceTimersByTime(ms); });
  update(110, false);
  expect(host.textContent).toBe("");
  update(91);
  tick(2000);
  update(83);
  tick(1500);
  expect(host.querySelector('[role="status"]')?.textContent).toContain("83%");
  host.querySelector("button")!.click();
  expect(change).toHaveBeenCalledWith(100);
  update(100);
  tick(2600);
  expect(host.textContent).toBe("");
  act(() => root.render(null));
  expect(stop).toHaveBeenCalledTimes(2);
  expect(wheel(-100)).toBe(true);
});
