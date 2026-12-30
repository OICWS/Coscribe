// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, onTestFinished, vi } from "vitest";
import { SelectMenu } from "./SelectMenu";

it.each([false, true])("Tab out of the open menu goes on from the trigger (Shift: %s)", (shiftKey) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  Element.prototype.scrollIntoView = () => {};
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  onTestFinished(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  });
  act(() => root.render(<SelectMenu value="n" ariaLabel="Region" options={[{ value: "n", label: "North" }, { value: "s", label: "South" }]} onChange={() => {}} />));
  const trigger = host.querySelector("button")!;
  act(() => trigger.click());
  expect(document.activeElement?.textContent).toBe("North");
  const tab = new KeyboardEvent("keydown", { key: "Tab", shiftKey, bubbles: true, cancelable: true });
  // The browser moves on from what has the focus once the key's handlers have run.
  let next: Element | null = null;
  act(() => {
    document.activeElement!.dispatchEvent(tab);
    next = document.activeElement;
  });
  expect([next, tab.defaultPrevented]).toEqual([trigger, false]);
  expect(document.querySelector("[role=menu]")).toBeNull();
});
