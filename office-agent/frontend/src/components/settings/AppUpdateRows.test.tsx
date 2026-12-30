// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { AppUpdateRows } from "./AppUpdateRows";

const result = { enabled: true, update: { version: "1.2.4", tag: "v1.2.4", notes: "Changes", url: "https://github.com/OICWS/Coscribe/releases/tag/v1.2.4" } };
const json = (value: unknown) => new Response(JSON.stringify(value), { status: 200 });

it("shows a safe release link and immediately saves off, then ignores a pending result", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let finish!: (response: Response) => void;
  const fetch = vi.fn((url: string, options?: RequestInit) => {
    if (url === "/api/config" && options?.method === "POST") return Promise.resolve(json({ rejected: {}, restart_required: false }));
    if (url === "/api/config") return Promise.resolve(json({ COSCRIBE_UPDATE_CHECK: null }));
    if (url === "/api/app-update") return new Promise<Response>(resolve => { finish = resolve; });
    throw Error("unexpected request");
  });
  vi.stubGlobal("fetch", fetch);
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<AppUpdateRows onStatus={vi.fn()} />));
    const toggle = container.querySelector<HTMLButtonElement>('[role="switch"]')!;
    expect(toggle.getAttribute("aria-checked")).toBe("true");
    await act(async () => toggle.click());
    expect(fetch).toHaveBeenCalledWith("/api/config", expect.objectContaining({
      method: "POST", body: JSON.stringify({ updates: { COSCRIBE_UPDATE_CHECK: "false" } }),
    }));
    await act(async () => finish(json(result)));
    expect(toggle.getAttribute("aria-checked")).toBe("false");
    expect(container.querySelector("a")).toBeNull();
  } finally {
    act(() => root.unmount());
    container.remove();
    vi.unstubAllGlobals();
  }
});

it("only exposes a valid project release link", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => url === "/api/config" ? json({ COSCRIBE_UPDATE_CHECK: "true" }) : json(result)));
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<AppUpdateRows onStatus={vi.fn()} />));
    expect(container.textContent).toContain("Update 1.2.4");
    expect(container.querySelector("a")?.getAttribute("href")).toBe(result.update.url);
  } finally {
    act(() => root.unmount());
    container.remove();
    vi.unstubAllGlobals();
  }
});


it("ignores a malformed reply and does not request metadata when saved off", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let metadataCalls = 0, off = true;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url === "/api/config") return json({ COSCRIBE_UPDATE_CHECK: off ? "false" : "true" });
    metadataCalls++;
    return json({ enabled: true, update: { ...result.update, notes: {} } });
  }));
  const container = document.createElement("div");
  document.body.append(container);
  let root = createRoot(container);
  try {
    await act(async () => root.render(<AppUpdateRows onStatus={vi.fn()} />));
    expect(metadataCalls).toBe(0);
    act(() => root.unmount());
    root = createRoot(container);
    off = false;
    await act(async () => root.render(<AppUpdateRows onStatus={vi.fn()} />));
    expect(metadataCalls).toBe(1);
    expect(container.querySelector("a")).toBeNull();
  } finally {
    act(() => root.unmount());
    container.remove();
    vi.unstubAllGlobals();
  }
});

it("keeps explicit empty/malformed flags off and honors the actual server's disabled status", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  for (const value of ["", "invalid", null]) {
    let metadataCalls = 0;
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url === "/api/config") return json({ COSCRIBE_UPDATE_CHECK: value });
      metadataCalls++;
      return json({ enabled: false, update: null });
    }));
    const container = document.createElement("div");
    document.body.append(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<AppUpdateRows onStatus={vi.fn()} />));
      expect(container.querySelector('[role="switch"]')?.getAttribute("aria-checked")).toBe("false");
      expect(metadataCalls).toBe(value === null ? 1 : 0);
      expect(container.querySelector("a")).toBeNull();
    } finally {
      act(() => root.unmount());
      container.remove();
    }
  }
  vi.unstubAllGlobals();
});

it("unknown or preview builds remain quiet without changing the enabled preference", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  for (const update of [null, { ...result.update, version: "1.2.4-beta.1", tag: "v1.2.4-beta.1", url: "https://github.com/OICWS/Coscribe/releases/tag/v1.2.4-beta.1" }]) {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => url === "/api/config" ? json({ COSCRIBE_UPDATE_CHECK: null }) : json({ enabled: true, update })));
    const container = document.body.appendChild(document.createElement("div"));
    const root = createRoot(container);
    try {
      await act(async () => root.render(<AppUpdateRows onStatus={vi.fn()} />));
      expect(container.querySelector('[role="switch"]')?.getAttribute("aria-checked")).toBe("true");
      expect(container.querySelector("a")).toBeNull();
    } finally {
      act(() => root.unmount());
      container.remove();
    }
  }
  vi.unstubAllGlobals();
});
