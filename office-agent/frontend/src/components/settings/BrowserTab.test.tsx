// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { clearBrowsingData } from "../../lib/electron";
import { setLocale } from "../../lib/i18n";
import { BrowserTab } from "./BrowserTab";

vi.mock(import("../../lib/electron"), async (importOriginal) => ({
  ...await importOriginal(),
  canClearBrowsingData: () => true,
  clearBrowsingData: vi.fn(),
}));

it("translates the clear confirmation when the mounted browser settings change language", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const clear = vi.mocked(clearBrowsingData);
  clear.mockResolvedValueOnce(true).mockResolvedValueOnce(false);
  const container = document.createElement("div");
  const root = createRoot(container);
  const render = () => root.render(<BrowserTab active={false} onOpenWorkspaces={() => {}} />);
  const button = (label: string) => [...container.querySelectorAll("button")].find((el) => el.textContent === label)!;
  try {
    setLocale("en");
    await act(async () => render());
    await act(async () => button("Clear browsing data").click());
    expect(container.textContent).toContain("Cleared.");
    setLocale("zh-CN");
    await act(async () => render());
    expect(button("清除浏览数据")).toBeDefined();
    expect(container.textContent).toContain("已清除。");
    expect(container.textContent).not.toContain("Cleared.");
    setLocale("en");
    await act(async () => render());
    expect(container.textContent).toContain("Cleared.");
    expect(container.textContent).not.toContain("已清除。");
    expect(clear).toHaveBeenCalledTimes(1);
    await act(async () => button("Clear browsing data").click());
    expect(clear).toHaveBeenCalledTimes(2);
    expect(container.textContent).not.toContain("Cleared.");
  } finally {
    act(() => root.unmount());
    setLocale("en");
    clear.mockReset();
    vi.unstubAllGlobals();
  }
});
