// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { itemClass, menuClass } from "../menuStyle";
import { useTabContextMenu } from "./TabContextMenu";

let container: HTMLDivElement;
let root: ReturnType<typeof createRoot>;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  container = document.body.appendChild(document.createElement("div"));
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

function Tabs({ browser, onMove }: { browser: boolean; onMove: (id: number, direction: -1 | 1) => void }) {
  const ids = [1, 2];
  const menu = useTabContextMenu(browser ? {
    ids, onAction: vi.fn(), canOpenExternally: () => false, browserName: async () => "",
  } : { ids, onClose: vi.fn(), onMove });
  return (
    <div role="tablist">
      {ids.map((id) => <button key={id} role="tab" {...menu.trigger(id)}>{id}</button>)}
      {menu.popup}
    </div>
  );
}

function expectSharedStyles(popup: HTMLElement) {
  expect([...popup.classList]).toEqual(expect.arrayContaining(menuClass.split(" ")));
  for (const row of popup.querySelectorAll('[role="menuitem"]')) {
    expect([...row.classList]).toEqual(expect.arrayContaining(itemClass.split(" ")));
  }
  expect(popup.hasAttribute("data-native-overlay")).toBe(true);
}

it.each([false, true])("uses shared popup and row styles for tab actions and reorder (browser: %s)", (browser) => {
  const onMove = vi.fn();
  act(() => root.render(<Tabs browser={browser} onMove={onMove} />));
  const tab = container.querySelector<HTMLButtonElement>('[role="tab"]')!;
  act(() => { tab.focus(); tab.dispatchEvent(new KeyboardEvent("keydown", { key: "F10", shiftKey: true, bubbles: true, cancelable: true })); });
  const main = document.querySelector<HTMLElement>('[role="menu"][aria-label="Tab actions"]')!;
  expectSharedStyles(main);
  expect(document.activeElement).toBe(main.querySelector("button"));
  const reorder = main.querySelector<HTMLButtonElement>('[aria-haspopup="menu"]')!;
  act(() => { reorder.focus(); reorder.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true, cancelable: true })); });
  const sub = document.querySelector<HTMLElement>('[role="menu"][aria-label="Reorder"]')!;
  expectSharedStyles(sub);
  expect(sub.querySelector<HTMLButtonElement>("button")!.disabled).toBe(true);
  const moveRight = sub.querySelector<HTMLButtonElement>("button:enabled")!;
  expect(document.activeElement).toBe(moveRight);
  act(() => moveRight.click());
  if (!browser) expect(onMove).toHaveBeenCalledWith(1, 1);
  expect(document.activeElement).toBe(tab);
  expect(document.querySelector('[role="menu"]')).toBeNull();
});
