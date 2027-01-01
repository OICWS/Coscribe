// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BrowserPanel } from "./BrowserPanel";
import type { BrowserPanelRect, BrowserPermissionRequest } from "../lib/electron";
import { setLocale } from "../lib/i18n";

vi.mock("./EnvironmentDialog", () => ({ EnvironmentDialog: () => null }));
vi.mock("./settings", () => ({ SaveLoginOffer: () => null }));
vi.mock("./dock", async () => ({ ...await import("./dock/TabContextMenu"), useDockPanel: () => dock }));

let dock: { hidden: boolean; boundsKey: string };
let container: HTMLElement;
let root: ReturnType<typeof createRoot>;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    disconnect() {}
  });
  container = document.createElement("section");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  setLocale("en");
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function render(inactive: boolean, boundsKey = inactive ? "" : "visible") {
  dock = { hidden: inactive, boundsKey };
  container.hidden = inactive;
  act(() => root.render(<BrowserPanel threadId="chat" onSendToChat={vi.fn()} onStopAgent={vi.fn()} />));
}

function desktop() {
  const host = {
    browserPanelOpen: vi.fn<(rect: BrowserPanelRect) => void>(),
    browserPanelReposition: vi.fn(),
    browserPanelSetViewHidden: vi.fn(),
    browserPanelSetPickMode: vi.fn(),
    browserPanelShowMenu: vi.fn(),
    browserPanelOpenExternal: vi.fn(),
    browserPanelTabAction: vi.fn(),
    browserPanelDefaultBrowserName: vi.fn(async () => "Microsoft Edge"),
    browserPanelSelectTab: vi.fn(),
    browserPanelTakeOver: vi.fn(),
    browserPanelClose: vi.fn(),
    onBrowserPanelPicked: () => vi.fn(),
    onBrowserPermission: vi.fn((_callback: (request: BrowserPermissionRequest) => void) => vi.fn()),
    answerBrowserPermission: vi.fn(),
    browserPanelCapture: vi.fn(async () => ({ dataUrl: "data:image/png;base64,AQ==" })),
    onBrowserPanelTabs: vi.fn((_callback: (tabs: unknown) => void) => vi.fn()),
  };
  vi.stubGlobal("coscribeDesktop", host);
  return host;
}

it("keeps an inactive native browser open, surfaces site requests and moves the page before revealing it", () => {
  const host = desktop();
  const bounds = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect());
  render(true);
  const [first] = host.browserPanelOpen.mock.calls[0];
  expect(first.width).toBeGreaterThan(0);
  expect(first.height).toBeGreaterThan(0);
  expect(first.x + first.width).toBeLessThanOrEqual(0);
  expect(host.browserPanelSetViewHidden).toHaveBeenLastCalledWith(true);

  const [ask] = host.onBrowserPermission.mock.calls[0];
  act(() => ask({ requestId: 23, host: "example.org", threadId: "chat" }));
  const prompt = document.querySelector<HTMLElement>('[role="alertdialog"]')!;
  expect(prompt.textContent).toContain("example.org");
  expect(prompt.closest("[hidden]")).toBeNull();
  act(() => prompt.querySelector("button")!.click());
  expect(host.answerBrowserPermission).toHaveBeenCalledWith(23, "deny");
  expect(document.querySelector('[role="alertdialog"]')).toBeNull();

  bounds.mockReturnValue(new DOMRect(700, 180, 430, 510));
  render(false);
  expect(host.browserPanelReposition).toHaveBeenCalledExactlyOnceWith({ x: 700, y: 180, width: 430, height: 510 });
  expect(host.browserPanelReposition.mock.invocationCallOrder[0]).toBeLessThan(host.browserPanelSetViewHidden.mock.invocationCallOrder[1]);
  expect(host.browserPanelSetViewHidden).toHaveBeenLastCalledWith(false);

  bounds.mockReturnValue(new DOMRect());
  render(true);
  window.dispatchEvent(new Event("resize"));
  expect(host.browserPanelReposition).toHaveBeenCalledTimes(1);
  expect(host.browserPanelSetViewHidden).toHaveBeenLastCalledWith(true);
  expect(host.browserPanelOpen).toHaveBeenCalledTimes(1);
  expect(host.browserPanelClose).not.toHaveBeenCalled();
  act(() => root.render(null));
  expect(host.browserPanelClose).toHaveBeenCalledTimes(1);
});

it("scrolls the tab strip only for a plain wheel gesture", () => {
  desktop();
  render(false);
  const strip = container.querySelector<HTMLElement>('[role="tablist"][aria-label="Tabs"]')!;
  strip.dispatchEvent(new WheelEvent("wheel", { deltaY: 80, bubbles: true }));
  expect(strip.scrollLeft).toBe(80);
  strip.dispatchEvent(new WheelEvent("wheel", { deltaY: 80, ctrlKey: true, bubbles: true }));
  expect(strip.scrollLeft).toBe(80);
});

it("keeps annotations without intercepting shortcuts while another panel is selected", async () => {
  const host = desktop();
  const scrollIntoView = HTMLElement.prototype.scrollIntoView;
  HTMLElement.prototype.scrollIntoView = vi.fn();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  try {
    render(false);
    const [tabs] = host.onBrowserPanelTabs.mock.calls[0];
    act(() => tabs({ activeId: 1, tabs: [{ id: 1, url: "https://example.org" }] }));
    await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Annotate"]')!.click());
    const drawing = container.querySelector('[aria-label="Drawing area"]');
    expect(drawing).not.toBeNull();
    render(true);
    const undo = new KeyboardEvent("keydown", { ctrlKey: true, key: "z", cancelable: true });
    window.dispatchEvent(undo);
    expect(undo.defaultPrevented).toBe(false);
    act(() => { window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })); });
    render(false);
    expect(container.querySelector('[aria-label="Drawing area"]')).toBe(drawing);
  } finally {
    HTMLElement.prototype.scrollIntoView = scrollIntoView;
  }
});

it("keeps the web session and paints only the newest frame on return", () => {
  const events = new EventTarget();
  const close = vi.fn();
  vi.stubGlobal("WebSocket", class {
    addEventListener = events.addEventListener.bind(events);
    close = close;
  });
  const decode = vi.spyOn(HTMLImageElement.prototype, "src", "set").mockImplementation(() => {});
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(() => ({} as CanvasRenderingContext2D));
  render(false);
  render(true);
  expect(container.querySelector<HTMLInputElement>('[data-testid="browser-ime-bridge"]')!.disabled).toBe(true);
  for (const data of ["first", "second"]) {
    events.dispatchEvent(new MessageEvent("message", { data: JSON.stringify({ type: "frame", data }) }));
  }
  expect(decode).not.toHaveBeenCalled();
  render(false);
  expect(decode).toHaveBeenCalledExactlyOnceWith("data:image/jpeg;base64,second");
  expect(close).not.toHaveBeenCalled();
});

const more = () => container.querySelector<HTMLButtonElement>('[aria-label="More page actions"]')!;
const popup = () => document.querySelector<HTMLDivElement>('[role="menu"][aria-label="Page actions"]');
const key = (target: Element, key: string) => act(() => {
  target.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
});

describe.each(["web", "desktop"])("%s browser toolbar", (host) => {
  beforeEach(() => {
    if (host === "desktop") desktop();
    else vi.stubGlobal("WebSocket", class extends EventTarget { close = vi.fn(); });
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(320);
    render(false);
    act(() => more().click());
    expect(popup()).not.toBeNull();
  });

  it("dismisses the open menu when the visible panel moves", () => {
    render(false);
    expect(popup()).not.toBeNull();
    render(false, "moved");
    expect(popup()).toBeNull();
    expect(more().getAttribute("aria-expanded")).toBe("false");
    act(() => more().click());
    expect(popup()).not.toBeNull();
  });

  it("updates the toolbar and open menu when the language changes", () => {
    const trigger = more();
    const menu = popup()!;
    const labels = () => Array.from(menu.querySelectorAll("button"), (button) => button.textContent);
    const english = labels();
    expect(english).toContain("Reload");

    setLocale("zh-CN");
    render(false);
    expect(container.querySelector('[aria-label="更多网页操作"]')).toBe(trigger);
    expect(document.querySelector('[role="menu"][aria-label="网页操作"]')).toBe(menu);
    expect(labels()).toEqual(host === "desktop"
      ? ["前进", "刷新", "用默认浏览器打开", "标注", "选择网页内容"]
      : ["前进", "刷新", "选择网页内容"]);

    setLocale("en");
    render(false);
    expect(more()).toBe(trigger);
    expect(popup()).toBe(menu);
    expect(labels()).toEqual(english);
  });
});

it("keeps web navigation and the typed address intact as secondary actions collapse", () => {
  const send = vi.fn();
  vi.stubGlobal("WebSocket", class extends EventTarget {
    static OPEN = 1;
    readyState = 1;
    send = send;
    close = vi.fn();
  });
  const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(280);
  let measure!: () => void;
  vi.stubGlobal("ResizeObserver", class {
    callback: () => void;
    constructor(callback: () => void) { this.callback = callback; }
    observe(el: HTMLElement) { if (el.getAttribute("aria-label") === "Browser navigation") measure = this.callback; }
    disconnect() {}
  });
  render(false);
  const address = container.querySelector<HTMLInputElement>('[aria-label="Address"]')!;
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(address, "https://example.org");
    address.dispatchEvent(new Event("input", { bubbles: true }));
  });
  key(address, "Enter");
  expect(send).toHaveBeenCalledWith(JSON.stringify({ type: "navigate", url: "https://example.org" }));
  expect(container.querySelector('[aria-label="Back"]')).not.toBeNull();
  expect(container.querySelector('[aria-label="Forward"]')).toBeNull();
  key(more(), "ArrowDown");
  expect(document.activeElement?.textContent).toBe("Forward");
  key(document.activeElement!, "ArrowDown");
  expect(document.activeElement?.textContent).toBe("Reload");
  act(() => (document.activeElement as HTMLButtonElement).click());
  expect(send).toHaveBeenLastCalledWith(JSON.stringify({ type: "reload" }));
  expect(document.activeElement).toBe(more());
  act(() => more().click());
  key(document.activeElement!, "Escape");
  expect(popup()).toBeNull();
  expect(document.activeElement).toBe(more());
  act(() => more().click());
  act(() => { address.dispatchEvent(new MouseEvent("mousedown", { bubbles: true })); });
  expect(popup()).toBeNull();
  address.focus();
  width.mockReturnValue(440);
  act(() => measure());
  expect(more()).toBeNull();
  expect(container.querySelector('[aria-label="Forward"]')).not.toBeNull();
  expect(document.activeElement).toBe(address);
  expect(address.value).toBe("https://example.org");
});

it("opens the clicked web tab externally and reorders by id without selecting it", async () => {
  const host = desktop();
  const scrollIntoView = HTMLElement.prototype.scrollIntoView;
  HTMLElement.prototype.scrollIntoView = vi.fn();
  try {
    render(false);
    const [receive] = host.onBrowserPanelTabs.mock.calls[0];
    const tabs = [{ id: 3, url: "https://example.org", title: "Guide" }, { id: 6, url: "", title: "New tab" }];
    act(() => receive({ activeId: 6, tabs }));
    const open = async (id: number) => {
      const node = container.querySelectorAll('[role="tab"]')[id];
      await act(async () => { node.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, button: 2 })); });
    };
    const menu = () => document.querySelector<HTMLElement>('[aria-label="Tab actions"]');
    const click = (title: string) => act(() => {
      [...document.querySelectorAll<HTMLButtonElement>('[role="menuitem"]')].find((el) => el.textContent?.trim() === title)!.click();
    });
    await open(0);
    expect(menu()?.hasAttribute("data-native-overlay")).toBe(true);
    expect(host.browserPanelDefaultBrowserName).toHaveBeenCalledWith(3);
    click("Open in Microsoft Edge");
    expect(host.browserPanelTabAction).toHaveBeenLastCalledWith(3, "openExternal");
    expect(host.browserPanelOpenExternal).not.toHaveBeenCalled();
    await open(1);
    expect(menu()!.textContent).not.toContain("Open in");
    expect(menu()!.textContent).not.toContain("Close tabs to the right");
    click("Reorder");
    expect(document.querySelector('[aria-label="Reorder"]')?.hasAttribute("data-native-overlay")).toBe(true);
    click("Move left");
    expect(host.browserPanelTabAction).toHaveBeenLastCalledWith(6, "moveLeft");
    await open(0);
    act(() => receive({ activeId: 6, tabs: [tabs[1]] }));
    expect(menu()).toBeNull();
    expect(host.browserPanelSelectTab).not.toHaveBeenCalled();
  } finally {
    HTMLElement.prototype.scrollIntoView = scrollIntoView;
  }
});

it("keeps native takeover, the browser menu and the page actions accessible at 320px", () => {
  const host = desktop();
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(320);
  const scrollIntoView = HTMLElement.prototype.scrollIntoView;
  HTMLElement.prototype.scrollIntoView = vi.fn();
  try {
    render(false);
    const [tabs] = host.onBrowserPanelTabs.mock.calls[0];
    act(() => tabs({ activeId: 2, tabs: [{ id: 2, url: "https://example.org", activity: "working" }] }));
    act(() => container.querySelector<HTMLButtonElement>('[aria-label="More browser actions"]')!.click());
    expect(host.browserPanelShowMenu).toHaveBeenCalledTimes(1);
    const takeover = [...container.querySelectorAll("button")].find((button) => button.textContent?.trim() === "Take over");
    act(() => takeover!.click());
    expect(host.browserPanelTakeOver).toHaveBeenCalledWith(2, true);
    act(() => more().click());
    expect(popup()?.hasAttribute("data-native-overlay")).toBe(true);
    expect(document.activeElement?.textContent).toBe("Reload");
    const options = Array.from(popup()!.querySelectorAll("button"));
    expect(options.map((button) => button.textContent)).toEqual(["Forward", "Reload", "Open in your browser", "Annotate", "Select element"]);
    expect(options[0].disabled).toBe(true);
    act(() => options[2].click());
    expect(host.browserPanelOpenExternal).toHaveBeenCalledTimes(1);
    act(() => more().click());
    key(document.activeElement!, "End");
    act(() => (document.activeElement as HTMLButtonElement).click());
    expect(host.browserPanelSetPickMode).toHaveBeenLastCalledWith(true);
    act(() => more().click());
    expect(popup()?.querySelector('[aria-checked="true"]')?.textContent).toBe("Select element");
    render(true);
    expect(popup()).toBeNull();
  } finally {
    HTMLElement.prototype.scrollIntoView = scrollIntoView;
  }
});
