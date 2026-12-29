// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { AppVersionRow } from "./AppVersionRow";

it.each(["1.2.3", "1.2.4-beta.1"])("shows the running build version %s", async version => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const fetch = vi.fn(async () => new Response(JSON.stringify({ version })));
  vi.stubGlobal("fetch", fetch);
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<AppVersionRow />));
    expect(fetch).toHaveBeenCalledWith("/api/app-version", expect.objectContaining({ signal: expect.any(AbortSignal) }));
    expect(container.textContent).toContain(version);
  } finally {
    act(() => root.unmount());
    container.remove();
    vi.unstubAllGlobals();
  }
});
