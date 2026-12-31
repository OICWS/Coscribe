// @vitest-environment jsdom
import { act, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as rest from "../lib/rest";
import type { ConfigResponse, Environment, ModelRow } from "../types/settings";
import { itemClass, menuClass } from "./menuStyle";
import { CloseIcon } from "./icons";
import type { SidePanel } from "./dock/conversationPanels";
import type { DockActions } from "./dock/DockControls";
import type { Toolbar } from "../lib/toolbarItems";

window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
const { SidePanelTabs } = await import("./dock/SidePanelTabs");
const { ToolbarMenu } = await import("./dock/ToolbarMenu");
const { SelectMenu } = await import("./SelectMenu");
const { ArtifactChip } = await import("./ArtifactChip");
const { ModePill } = await import("./ModePill");
const { ModelPicker } = await import("./ModelPicker");
const { EnvironmentPicker } = await import("./EnvironmentPicker");

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const scrollIntoView = Element.prototype.scrollIntoView;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  Element.prototype.scrollIntoView = vi.fn();
  localStorage.clear();
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  Element.prototype.scrollIntoView = scrollIntoView;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const render = (node: ReactNode) => act(async () => root.render(node));
const click = (element: HTMLElement) => act(async () => element.click());
const styled = (element: Element, classes: string) => expect([...element.classList]).toEqual(expect.arrayContaining(classes.split(" ")));
const menu = (selector = '[role="menu"]') => document.querySelector<HTMLElement>(selector)!;
const rows = (popup: HTMLElement) => [...popup.querySelectorAll<HTMLButtonElement>('button[role^="menuitem"]')];
function shared(popup: HTMLElement, itemRoot = popup) {
  styled(popup, menuClass);
  expect(rows(itemRoot).length).toBeGreaterThan(0);
  for (const row of rows(itemRoot)) styled(row, itemClass);
}
function toolbar(): Toolbar {
  return { pinned: [], editing: false, setEditing: vi.fn(), onPinnedChange: vi.fn(), showShortcuts: vi.fn() };
}

it("shares popup and row appearance in the Tabbed panel picker and keeps tool selection", async () => {
  const tabs: SidePanel = { showShortcuts: vi.fn(), threadId: "test", ids: ["task"], active: "task", expanded: true, toggle: vi.fn(), select: vi.fn(), move: vi.fn(), running: 0, waiting: 0, sideUnread: false };
  const actions: DockActions = { filled: null, panelCount: 1, edgeOf: () => null, move: vi.fn(), fill: vi.fn(), arrange: vi.fn(), close: vi.fn(), setMenuOpen: vi.fn() };
  await render(<SidePanelTabs tabs={tabs} actions={actions} />);
  const trigger = host.querySelector<HTMLButtonElement>('[aria-label="Open panel"]')!;
  await click(trigger);
  const popup = menu('[role="menu"][aria-label="Panels"]');
  shared(popup.closest<HTMLElement>('[data-native-overlay]')!, popup);
  expect(popup.textContent).not.toMatch(/Edit toolbar|Artifacts/);
  expect(popup.textContent).toContain("Keyboard shortcuts");
  await click(rows(popup).find((row) => row.textContent === "Browser")!);
  expect(tabs.select).toHaveBeenCalledWith("browser");
  expect(trigger.getAttribute("aria-expanded")).toBe("false");
});

it("shares the Flexible toolbar menu appearance and keeps its action", async () => {
  const onSelect = vi.fn();
  await render(<ToolbarMenu toolbar={toolbar()} entries={[{ id: "files", label: "Files", Icon: CloseIcon, active: false, onSelect }]} />);
  await click(host.querySelector<HTMLButtonElement>('[aria-label="More"]')!);
  const popup = menu();
  shared(popup);
  await click(rows(popup)[0]);
  expect(onSelect).toHaveBeenCalledOnce();
  expect(menu()).toBeNull();
});

it("shares the SelectMenu popup and row styles, while preserving disabled entries and keyboard choice", async () => {
  const onChange = vi.fn();
  await render(<SelectMenu value="a" ariaLabel="Choice" options={[{ value: "a", label: "A" }, { value: "b", label: "B", disabled: true }, { value: "c", label: "C" }]} onChange={onChange} />);
  await click(host.querySelector("button")!);
  const popup = menu();
  shared(popup);
  expect(rows(popup)[1].disabled).toBe(true);
  act(() => document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true, cancelable: true })));
  expect(document.activeElement).toBe(rows(popup)[2]);
  await click(document.activeElement as HTMLElement);
  expect(onChange).toHaveBeenCalledWith("c");
});

it("shares artifact pill menus without changing Remove", async () => {
  const onRemove = vi.fn();
  await render(<ArtifactChip kind="docs" designSystem={null} onDesignSystem={vi.fn()} onManageDesignSystems={vi.fn()} onRemove={onRemove} />);
  await click(host.querySelector<HTMLButtonElement>('[aria-haspopup="menu"]')!);
  const popup = menu();
  shared(popup);
  await click(rows(popup)[0]);
  expect(onRemove).toHaveBeenCalledOnce();
});

it("shares permission picker styles and leaves the chosen mode action unchanged", async () => {
  vi.spyOn(rest, "getConfig").mockResolvedValue({ COSCRIBE_ALLOW_BYPASS_MODE: "false", COSCRIBE_DEFAULT_PERMISSION_MODE: "auto" } as ConfigResponse);
  const sendRaw = vi.fn();
  await render(<ModePill planMode={false} acceptEdits={false} autoMode={false} bypassMode={false} bypassAllowed={false} onOpenBypassSettings={vi.fn()} sendRaw={sendRaw} />);
  await click(host.querySelector<HTMLButtonElement>('[aria-haspopup="menu"]')!);
  const popup = menu();
  shared(popup);
  expect(rows(popup).filter((row) => row.getAttribute("role") === "menuitemradio")).toHaveLength(4);
  await click(rows(popup)[2]);
  expect(sendRaw).toHaveBeenCalledWith("/accept-edits");
});

it("shares model picker and wide submenu styles and keeps selection in the narrow list", async () => {
  const models: ModelRow[] = [1, 2, 3, 4, 5].map((id) => ({ id: `m${id}`, name: `Model ${id}`, inputs: [], outputs: [], effort_levels: [], context: null, tools: false, kind: "chat", known: true, web_search: false }));
  vi.spyOn(rest, "getProviders").mockResolvedValue({ local: { title: "Test", base_url: null, default_model: "m1", masked_key: null, builtin: false, models } });
  const onSwitch = vi.fn();
  await render(<ModelPicker currentModel="local:m1" onSwitch={onSwitch} />);
  await click(host.querySelector<HTMLButtonElement>('[data-testid="model-pill"]')!);
  const popup = menu();
  shared(popup);
  const more = popup.querySelector<HTMLButtonElement>('button[aria-expanded]')!;
  styled(more, itemClass);
  const last = rows(popup).find((row) => row.textContent === "Model 5")!;
  styled(last.parentElement!, menuClass);
  await click(last);
  expect(onSwitch).toHaveBeenCalledWith("local:m5");
});

it("shares workspace picker styles without disturbing its distinct edit action", async () => {
  const environment: Environment = { id: "demo", name: "Demo", folders: [], network: { mode: "limited", domains: [] }, secrets: [], variables: {}, scripts: true, commands: true, unisolated: false, used_by: 0, tasks: 0 };
  vi.spyOn(rest, "getEnvironments").mockResolvedValue({ environments: [environment] });
  const onPick = vi.fn();
  await render(<EnvironmentPicker current="default" disabled={false} onPick={onPick} />);
  await click(host.querySelector("button")!);
  const popup = menu('[data-native-overlay]');
  shared(popup);
  styled([...popup.querySelectorAll("button")].find((b) => b.textContent === "New workspace")!, itemClass);
  expect(popup.querySelector('[aria-label="Edit Demo"]')).not.toBeNull();
  await click(rows(popup)[0]);
  expect(onPick).toHaveBeenCalledWith("demo");
});
