// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as workspace from "../../lib/workspaceFiles";
import { FilesPanel } from "./FilesPanel";

vi.mock("../dock", async () => ({ ...await import("../dock/TabContextMenu"), PinIcon: () => null, useDockPanel: () => ({ tabbed: true, hidden: false }) }));
const scrollIntoView = HTMLElement.prototype.scrollIntoView;
let host: HTMLDivElement;
let root: Root;

beforeEach(async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  HTMLElement.prototype.scrollIntoView = vi.fn();
  vi.spyOn(workspace, "getRoots").mockResolvedValue([{ name: "Workspace", path: "/work" }]);
  const names = ["a.png", "b.png", "c.png"];
  vi.spyOn(workspace, "listFolder").mockResolvedValue({
    entries: names.map((name) => ({ name, dir: false, size: 64 })),
    truncated: false,
  });
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  await act(async () => {
    root.render(<FilesPanel threadId="thread" refreshKey="1" onView={() => false} />);
  });
  act(() => {
    for (const name of names) {
      const file = host.querySelector<HTMLButtonElement>(`button[title="${name}"]`)!;
      if (name === "c.png") file.click();
      else file.dispatchEvent(new MouseEvent("dblclick", { bubbles: true }));
    }
  });
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  HTMLElement.prototype.scrollIntoView = scrollIntoView;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const tab = (name: string) => host.querySelector<HTMLElement>(`[role="tab"][title="${name}"]`)!;
const selected = () => host.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]')?.title;
const order = () => [...host.querySelectorAll<HTMLElement>('[role="tab"]')].map((node) => node.title);
const previews = () => [...host.querySelectorAll("img")].map((img) => img.alt);

function rightClick(name: string) {
  const event = new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2 });
  act(() => { tab(name).dispatchEvent(event); });
  expect(event.defaultPrevented).toBe(true);
  expect(tab(name).dataset.menuOpen).toBe("true");
}

function action(name: string) {
  const items = document.querySelectorAll<HTMLButtonElement>('[role="menuitem"]');
  const item = [...items].find((button) => button.textContent?.trim() === name);
  if (!item) throw new Error(`Missing action: ${name}`);
  act(() => item.click());
}

it("targets an inactive file without selecting it and closes to the right in the new order", () => {
  act(() => host.querySelector<HTMLButtonElement>('[aria-label="Compare files"]')!.click());
  rightClick("a.png");
  expect(selected()).toBe("c.png");
  action("Reorder");
  action("Move right");
  expect(order()).toEqual(["b.png", "a.png", "c.png"]);
  expect(previews()).toEqual(["b.png", "c.png"]);
  expect(selected()).toBe("c.png");
  rightClick("a.png");
  action("Close tabs to the right");
  expect(order()).toEqual(["b.png", "a.png"]);
  expect(previews()).toEqual(["b.png"]);
  expect(selected()).toBe("b.png");
  act(() => { tab("b.png").dispatchEvent(new KeyboardEvent("keydown", { key: "F10", shiftKey: true, bubbles: true })); });
  action("Close all tabs");
  expect(order()).toEqual([]);
  expect(host.querySelector('[aria-label="Filter files"]')).not.toBeNull();
});

it("ignores delayed scroll events from revealing a file tab, then dismisses if the tab moves", () => {
  const anchor = tab("a.png");
  const row = anchor.parentElement!;
  rightClick("a.png");
  act(() => { row.dispatchEvent(new Event("scroll")); });
  expect(anchor.dataset.menuOpen).toBe("true");
  vi.spyOn(anchor, "getBoundingClientRect").mockReturnValue(new DOMRect(-40, 0, 0, 0));
  act(() => { row.dispatchEvent(new Event("scroll")); });
  expect(anchor.dataset.menuOpen).toBeUndefined();
});

it("keeps the targeted pinned file when closing other previews", () => {
  rightClick("b.png");
  action("Close other tabs");
  expect(order()).toEqual(["b.png"]);
  expect(previews()).toEqual(["b.png"]);
  expect(tab("b.png").querySelector('[aria-pressed="true"]')).not.toBeNull();
  rightClick("b.png");
  action("Close tab");
  expect(order()).toEqual([]);
});
