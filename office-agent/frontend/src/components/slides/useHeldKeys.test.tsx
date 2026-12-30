// @vitest-environment jsdom
import { act, type ReactElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { useHeldKeys } from "./useHeldKeys";

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const show = (element: ReactElement) => act(async () => root.render(element));

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

const typed = vi.fn();
let keys: ReturnType<typeof useHeldKeys>;
function Slide({ typing }: { typing: boolean }) {
  keys = useHeldKeys(typing);
  return <input />;
}
const press = (key: string, target: EventTarget = document.body, init: KeyboardEventInit = {}) => {
  const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...init });
  target.dispatchEvent(event);
  return event.defaultPrevented;
};

beforeEach(async () => {
  typed.mockClear();
  document.execCommand = (_command, _ui, text) => typed(text) as unknown as boolean;
  await show(<Slide typing={false} />);
});

it("keys typed before the cell can take them are typed once it can", async () => {
  keys.hold();
  expect(["G", "r", "o", "w", "x"].map((key) => press(key))).toEqual([true, true, true, true, true]);
  press("Backspace");
  await show(<Slide typing />);
  expect(typed.mock.calls).toEqual([["Grow"]]);
  expect(press("n")).toBe(false);
});

it("keys are only held after a double-click, and not from another field or a shortcut", async () => {
  expect(press("a")).toBe(false);
  keys.hold();
  expect(press("b", host.querySelector("input")!)).toBe(false);
  expect(press("s", document.body, { ctrlKey: true })).toBe(false);
  await show(<Slide typing />);
  expect(typed).not.toHaveBeenCalled();
});

it.each([["Escape", () => press("Escape")], ["a press elsewhere", () => window.dispatchEvent(new Event("pointerdown"))]])("%s forgets what was held", async (_name, leave) => {
  keys.hold();
  press("a");
  leave();
  expect(press("b")).toBe(false);
  await show(<Slide typing />);
  expect(typed).not.toHaveBeenCalled();
});
