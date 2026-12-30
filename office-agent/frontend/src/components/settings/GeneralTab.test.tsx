// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, onTestFinished, vi } from "vitest";
import "../../lib/modalDialog.test.setup";

window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
const { GeneralTab } = await import("./GeneralTab");
const { findSettings } = await import("./searchIndex");

it("opens a problem report that looks at the computer first, and search finds its row", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const asked: unknown[] = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    // The other sections of the page wait for their own answers.
    if (url !== "/api/problem-report") return new Promise(() => {});
    asked.push(JSON.parse(String(init?.body)));
    return new Response("{}\n");
  });
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  onTestFinished(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  });
  await act(async () => root.render(<GeneralTab values={{}} onChange={vi.fn()} onStatus={vi.fn()} />));
  const row = host.querySelector('[data-setting-label="Problem report"]')!;
  await act(async () => row.querySelector("button")!.click());
  await vi.waitFor(() => expect(asked).toEqual([{ words: "", check: true }]));
  expect(document.querySelector("dialog h2")?.textContent).toBe("Problem report");
  expect(findSettings("crash")).toEqual([{ category: "general", label: "Problem report" }]);
});

it("desktop General shows version and update preference, preserves Help, and web omits desktop-only rows", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const requests: Array<{ url: string, method: string }> = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    requests.push({ url, method: init?.method ?? "GET" });
    if (url === "/api/app-version") return new Response(JSON.stringify({ version: "1.2.3", update_channel: "unknown" }));
    if (url === "/api/app-update") return new Response(JSON.stringify({ enabled: true, update: null }));
    if (url === "/api/config" && init?.method === "POST") return new Response(JSON.stringify({ rejected: {}, restart_required: false }));
    if (url === "/api/config") return new Response(JSON.stringify({ COSCRIBE_UPDATE_CHECK: null }));
    return new Promise(() => {});
  });
  const host = document.body.appendChild(document.createElement("div"));
  let root = createRoot(host);
  onTestFinished(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  });
  await act(async () => root.render(<GeneralTab values={{}} onChange={vi.fn()} onStatus={vi.fn()} />));
  expect(host.querySelector('[data-setting-label="Version"]')).toBeNull();
  expect(host.querySelector('[data-setting-label="Check for updates"]')).toBeNull();
  expect(requests.some(r => r.url === "/api/app-update" || r.url === "/api/app-version")).toBe(false);
  expect(host.querySelector('[data-setting-label="Problem report"]')).not.toBeNull();
  act(() => root.unmount());
  root = createRoot(host);
  vi.stubGlobal("coscribeDesktop", {});
  await act(async () => root.render(<GeneralTab values={{}} onChange={vi.fn()} onStatus={vi.fn()} />));
  expect(host.querySelector('[data-setting-label="Version"]')?.textContent).toContain("1.2.3");
  const toggle = host.querySelector('[data-setting-label="Check for updates"] [role="switch"]')!;
  expect(toggle.getAttribute("aria-checked")).toBe("true");
  expect(host.querySelector('[data-setting-label="Problem report"]')).not.toBeNull();
  expect(findSettings("version")).toContainEqual({ category: "general", label: "Version" });
  await act(async () => (toggle as HTMLButtonElement).click());
  expect(toggle.getAttribute("aria-checked")).toBe("false");
  expect(requests.some(r => r.url === "/api/config" && r.method === "POST")).toBe(true);
});
