// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { setLocale } from "../../lib/i18n";
import { draftWorkflowFromThread } from "../../lib/rest";

vi.mock("../../lib/rest", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../lib/rest")>()),
  draftWorkflowFromThread: vi.fn(),
}));

it.each(["connection", "server"] as const)("renders a %s error across language changes without redrafting", async (kind) => {
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {} }));
  const { WorkflowDraftPage } = await import("./WorkflowDraftPage");
  const request = vi.mocked(draftWorkflowFromThread);
  request.mockReset();
  const diagnostic = "Server diagnostic: ORIGINAL";
  if (kind === "connection") request.mockRejectedValueOnce(new Error("offline"));
  else request.mockResolvedValueOnce({ error: diagnostic });
  const node = document.createElement("div");
  const root = createRoot(node);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const props = { threadId: "thread-1", threadTitle: "Example", nameHint: "Test", onBack: vi.fn(), onDiscard: vi.fn(), onSave: vi.fn() };
  const en = kind === "connection" ? "Couldn't reach coscribe. Check that it's still running." : diagnostic;
  const zh = kind === "connection" ? "无法连接到 Coscribe。请检查它是否仍在运行。" : diagnostic;
  const render = async (locale: "en" | "zh-CN") => {
    setLocale(locale);
    await act(async () => root.render(<WorkflowDraftPage {...props} />));
    return node.querySelector('[role="alert"]')?.textContent;
  };
  try {
    expect(await render("en")).toBe(en);
    expect(await render("zh-CN")).toBe(zh);
    expect(await render("en")).toBe(en);
    expect(request).toHaveBeenCalledExactlyOnceWith("thread-1", "Test");
  } finally {
    await act(async () => root.unmount());
    setLocale("en");
    vi.unstubAllGlobals();
  }
});
