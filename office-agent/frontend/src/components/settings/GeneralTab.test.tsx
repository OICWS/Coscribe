// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { listenForInterfaceZoom } from "../../lib/interfaceZoom";
import { ShortcutsDialog } from "../ShortcutsDialog";
import { GeneralTab } from "./GeneralTab";

vi.mock("../../lib/appearance", () => ({ useAppearance: () => ({ interfaceFont: "inter" }) }));
vi.mock("../../lib/useConfiguredModels", () => ({ useConfiguredModels: () => [] }));
vi.mock("./GlobalInstructionsSection", () => ({ GlobalInstructionsSection: () => null }));
vi.mock("./ProxySection", () => ({ ProxySection: () => null }));

const scrollIntoView = HTMLElement.prototype.scrollIntoView;
const onChange = vi.fn();
let host: HTMLDivElement;
let root: Root;
let stop: (() => void) | undefined;

function desktop() {
  let report: (state: { percent: number; notify: boolean }) => void;
  const changeInterfaceZoom = vi.fn((value: number | "sync") => {
    report({ percent: value === "sync" ? 83 : value, notify: false });
  });
  vi.stubGlobal("coscribeDesktop", {
    changeInterfaceZoom,
    onInterfaceZoom: (callback: typeof report) => { report = callback; },
  });
  stop = listenForInterfaceZoom(vi.fn());
  return changeInterfaceZoom;
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  HTMLElement.prototype.scrollIntoView = vi.fn();
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  stop?.();
  stop = undefined;
  host.remove();
  HTMLElement.prototype.scrollIntoView = scrollIntoView;
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

const settings = () => act(() => {
  root.render(<GeneralTab values={{}} onChange={onChange} onStatus={vi.fn()} />);
});
const trigger = () => host.querySelector<HTMLButtonElement>('button[aria-label="Zoom"]');
const options = () => [...document.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"]')];

it("offers desktop zoom immediately after the interface font, including a current keyboard step", () => {
  const changeZoom = desktop();
  settings();
  expect(host.querySelector('[data-setting-label="Interface font"]')?.nextElementSibling?.getAttribute("data-setting-label")).toBe("Zoom");
  expect(trigger()?.textContent).toBe("83%");
  act(() => trigger()!.click());
  expect(options().map((option) => option.textContent)).toEqual([
    "50%", "67%", "75%", "80%", "83%", "90%", "100%", "110%", "125%", "150%", "175%", "200%",
  ]);
  expect(document.activeElement?.textContent).toBe("83%");
  act(() => options().find((option) => option.textContent === "100%")!.click());
  expect(changeZoom).toHaveBeenCalledWith(100);
  expect(onChange).not.toHaveBeenCalled();
  expect(trigger()?.textContent).toBe("100%");
  act(() => trigger()!.click());
  expect(options()).toHaveLength(11);
});

it("hides the control when the desktop bridge is unavailable", () => {
  settings();
  expect(trigger()).toBeNull();
});

it.each([true, false])("matches zoom shortcut visibility to desktop support (%s)", (supported) => {
  if (supported) desktop();
  act(() => root.render(<ShortcutsDialog onClose={vi.fn()} />));
  expect(document.body.textContent?.includes("Reset zoom to 100%")).toBe(supported);
});
