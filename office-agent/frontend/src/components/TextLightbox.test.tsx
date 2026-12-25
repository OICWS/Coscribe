// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, onTestFinished, vi } from "vitest";
import { TextLightbox } from "./TextLightbox";

it("is the browser's own modal: the page behind is out of reach, and Escape closes it", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  // jsdom draws a <dialog> without its modal half.
  const shown = vi.fn(function (this: HTMLDialogElement) { this.open = true; });
  const hidden = vi.fn(function (this: HTMLDialogElement) { this.open = false; });
  Object.assign(HTMLDialogElement.prototype, { showModal: shown, close: hidden });
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  onTestFinished(() => {
    host.remove();
    vi.unstubAllGlobals();
  });
  const onClose = vi.fn();
  act(() => root.render(<TextLightbox text="line one" onClose={onClose} />));
  const dialog = host.querySelector("dialog")!;
  expect([shown.mock.calls.length, dialog.getAttribute("aria-label")]).toEqual([1, "Preview pasted content"]);

  const text = dialog.querySelector<HTMLElement>("[tabindex='0']")!;
  text.focus();
  const tab = new KeyboardEvent("keydown", { key: "Tab", bubbles: true, cancelable: true });
  act(() => void text.dispatchEvent(tab));
  expect([tab.defaultPrevented, document.activeElement]).toEqual([true, text]);

  act(() => text.click());
  expect(onClose).not.toHaveBeenCalled();
  act(() => void dialog.dispatchEvent(new Event("cancel", { cancelable: true })));
  expect(onClose).toHaveBeenCalledTimes(1);
  act(() => dialog.click());
  expect(onClose).toHaveBeenCalledTimes(2);
  // Closed while still in the page, or the focus has nothing to go back to.
  act(() => root.unmount());
  expect(hidden).toHaveBeenCalledTimes(1);
});
