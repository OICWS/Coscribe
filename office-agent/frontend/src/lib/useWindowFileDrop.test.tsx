// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useWindowFileDrop } from "./useWindowFileDrop";

let root: ReturnType<typeof createRoot>;
let dragging: boolean;
const taken: string[] = [];

function Page() {
  dragging = useWindowFileDrop((files) => taken.push(...files.map((file) => file.name)), true);
  return null;
}

function drag(type: string, target: Element) {
  const event = new Event(type, { bubbles: true, cancelable: true });
  Object.assign(event, { dataTransfer: { types: ["Files"], files: [new File(["x"], "list.txt")] } });
  act(() => void target.dispatchEvent(event));
  return event;
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  taken.length = 0;
  root = createRoot(document.createElement("div"));
  act(() => root.render(<Page />));
});
afterEach(() => {
  act(() => root.unmount());
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

it.each([
  ["a PDF's own modal dialog", "<dialog open><img></dialog>"],
  ["a dialog named by its role", '<div role="dialog"><img></div>'],
])("a file dropped on %s stays out of the message behind it", (_name, html) => {
  document.body.innerHTML = html;
  const target = document.querySelector("img")!;
  drag("dragenter", target);
  expect(dragging).toBe(false);
  // Still taken from the browser, which would open the file in place of the page.
  expect(drag("drop", target).defaultPrevented).toBe(true);
  expect(taken).toEqual([]);
});

it("a file dropped on the page is attached, a closed dialog or not", () => {
  document.body.innerHTML = "<dialog></dialog><main></main>";
  const target = document.querySelector("main")!;
  drag("dragenter", target);
  expect(dragging).toBe(true);
  drag("drop", target);
  expect([taken, dragging]).toEqual([["list.txt"], false]);
});
