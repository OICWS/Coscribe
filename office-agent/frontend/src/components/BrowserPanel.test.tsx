// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { BrowserPanel } from "./BrowserPanel";
import type { BrowserPanelRect, BrowserPermissionRequest } from "../lib/electron";

vi.mock("./EnvironmentDialog", () => ({ EnvironmentDialog: () => null }));
vi.mock("./settings", () => ({ SaveLoginOffer: () => null }));
vi.mock("./dock", () => ({ useDockPanel: () => ({ hidden, boundsKey: hidden ? "" : "visible" }) }));

let hidden: boolean;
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
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function render(inactive: boolean) {
  hidden = inactive;
  container.hidden = inactive;
  act(() => root.render(<BrowserPanel threadId="chat" onSendToChat={vi.fn()} onStopAgent={vi.fn()} />));
}

function desktop() {
  const host = {
    browserPanelOpen: vi.fn<(rect: BrowserPanelRect) => void>(),
    browserPanelReposition: vi.fn(),
    browserPanelSetViewHidden: vi.fn(),
    browserPanelSetPickMode: vi.fn(),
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
