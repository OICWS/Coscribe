// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { SlideInfo } from "../../lib/slides";
import { SlidePresenter } from "./SlidePresenter";

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
let full: Element | null;

const slides = ["one", "two"].map((notes) => ({ notes, transition: null }) as SlideInfo);
const presenter = () => host.querySelector<HTMLElement>("[role=dialog]")!;
const button = (name: string) => host.querySelector<HTMLButtonElement>(`button[aria-label="${name}"]`)!;
const page = () => presenter().querySelector(".tabular-nums")!.textContent;
/** A key as the browser gives it: to what has the focus, and a button's own press unless prevented. */
function press(key: string) {
  const target = document.activeElement as HTMLElement;
  const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
  act(() => void target.dispatchEvent(event));
  if (!event.defaultPrevented && target instanceof HTMLButtonElement && (key === " " || key === "Enter")) act(() => target.click());
}
/** A click as the browser gives it: the button takes the focus unless the press was prevented. */
function clickOn(target: HTMLButtonElement) {
  const down = new MouseEvent("mousedown", { bubbles: true, cancelable: true });
  act(() => void target.dispatchEvent(down));
  if (!down.defaultPrevented) target.focus();
  act(() => target.click());
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  full = null;
  Object.defineProperty(document, "fullscreenElement", { configurable: true, get: () => full });
  const change = (to: Element | null) => {
    full = to;
    document.dispatchEvent(new Event("fullscreenchange"));
    return Promise.resolve();
  };
  HTMLElement.prototype.requestFullscreen = function () { return change(this); };
  document.exitFullscreen = () => change(null);
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  act(() => root.render(<SlidePresenter slides={slides} start={0} withNotes={false} srcOf={() => "data:,"} onExit={() => {}} />));
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

it.each([" ", "Enter"])("%j presses the button that has the focus", (key) => {
  button("Speaker notes").focus();
  press(key);
  expect([button("Speaker notes").getAttribute("aria-pressed"), page()]).toEqual(["true", "1 / 2"]);
});

it("Space still goes on after a button was clicked with the mouse", () => {
  clickOn(button("Speaker notes"));
  press(" ");
  expect([button("Speaker notes").getAttribute("aria-pressed"), page()]).toEqual(["true", "2 / 2"]);
});

it.each([
  ["the mouse", () => clickOn(button("Full screen"))],
  ["the keyboard", () => { button("Full screen").focus(); press("Enter"); }],
])("the keys work on after full screen is entered with %s, and after it is left", (_how, enter) => {
  enter();
  expect(full).toBe(presenter());
  press("ArrowRight");
  expect(page()).toBe("2 / 2");
  press("f");
  expect(full).toBeNull();
  press("ArrowLeft");
  expect(page()).toBe("1 / 2");
});

it("the keys work on when the focused arrow switches off at the last slide", () => {
  button("Next slide").focus();
  press(" ");
  expect(page()).toBe("2 / 2");
  press("ArrowLeft");
  expect(page()).toBe("1 / 2");
});
