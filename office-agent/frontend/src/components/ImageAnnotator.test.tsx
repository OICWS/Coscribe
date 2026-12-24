// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ImageAnnotator } from "./ImageAnnotator";

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const onClose = vi.fn();
const behind = vi.fn();

const button = (name: string) => host.querySelector<HTMLButtonElement>(`button[aria-label="${name}"]`)!;
const words = () => host.querySelector<HTMLInputElement>('input[aria-label="Annotation text"]');
const press = (key: string, isComposing = false) =>
  act(() => void (words() ?? document.body).dispatchEvent(new KeyboardEvent("keydown", { key, isComposing, bubbles: true, cancelable: true })));
const pressPicture = () => act(() => void host.querySelector("canvas")!.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true, clientX: 40, clientY: 40 })));
const typeWords = (text: string) =>
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(words(), text);
    words()!.dispatchEvent(new Event("input", { bubbles: true }));
  });

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  HTMLCanvasElement.prototype.getContext = () => null;
  onClose.mockClear();
  behind.mockClear();
  // The preview the annotator is opened over closes on Escape too.
  window.addEventListener("keydown", behind);
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  act(() => root.render(<ImageAnnotator src="data:," onClose={onClose} onSave={() => {}} />));
  // A numbered mark, then the text tool.
  act(() => button("Shape").click());
  act(() => [...host.querySelectorAll<HTMLElement>("[role=menuitemradio]")].find((item) => item.textContent === "Step")!.click());
  pressPicture();
  act(() => button("Text").click());
  pressPicture();
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  window.removeEventListener("keydown", behind);
  vi.unstubAllGlobals();
});

it("Escape while typing gives up the words, not the marks or the dialogs", () => {
  typeWords("check this bin");
  press("Escape");
  expect(words()).toBeNull();
  expect([onClose.mock.calls.length, behind.mock.calls.length]).toEqual([0, 0]);
  expect(button("Undo").disabled).toBe(false);
  // With no words open, Escape closes the annotator and only it.
  press("Escape");
  expect([onClose.mock.calls.length, behind.mock.calls.length]).toEqual([1, 0]);
});

it("an unfinished word keeps its Enter and Escape", () => {
  typeWords("shang");
  press("Escape", true);
  press("Enter", true);
  expect(words()?.value).toBe("shang");
  expect(onClose).not.toHaveBeenCalled();
  press("Enter");
  expect(words()).toBeNull();
});
