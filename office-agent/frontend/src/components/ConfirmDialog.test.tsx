// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, onTestFinished, vi } from "vitest";
import { ConfirmDialog } from "./ConfirmDialog";

function render() {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  onTestFinished(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  });
  const props = {
    title: "Return to the saved slides?",
    description: "Applies to every slide.",
    cancelLabel: "Cancel",
    confirmLabel: "Undo",
    onCancel: vi.fn(),
    onConfirm: vi.fn(),
  };
  return { root, props };
}

it("the optional explanation stays in the shared modal and puts focus on Cancel", () => {
  const { root, props } = render();
  Object.assign(HTMLDialogElement.prototype, {
    showModal(this: HTMLDialogElement) { this.open = true; },
    close(this: HTMLDialogElement) { this.open = false; },
  });
  const details = { icon: <svg />, closeLabel: "Close", hint: "Redo is available." };
  act(() => root.render(<ConfirmDialog {...props} modal tone="neutral" details={details} />));
  const dialog = document.querySelector("dialog")!;
  expect(document.activeElement?.textContent).toBe("Cancel");
  const description = document.getElementById(dialog.getAttribute("aria-describedby")!);
  expect(description?.textContent).toContain(props.description);
  expect(description?.textContent).toContain(details.hint);
  act(() => dialog.querySelector<HTMLButtonElement>('[aria-label="Close"]')!.click());
  expect(props.onCancel).toHaveBeenCalledTimes(1);
  expect(props.onConfirm).not.toHaveBeenCalled();
});

it("an existing confirmation still has just Cancel and the specified action", () => {
  const { root, props } = render();
  act(() => root.render(<ConfirmDialog {...props} confirmLabel="Delete" />));
  const buttons = document.querySelectorAll<HTMLButtonElement>('[role="dialog"] button');
  expect([...buttons].map(button => button.textContent)).toEqual(["Cancel", "Delete"]);
  act(() => buttons[1].click());
  expect(props.onConfirm).toHaveBeenCalledTimes(1);
  expect(props.onCancel).not.toHaveBeenCalled();
});
