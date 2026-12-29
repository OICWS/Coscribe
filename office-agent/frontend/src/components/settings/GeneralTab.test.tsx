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
