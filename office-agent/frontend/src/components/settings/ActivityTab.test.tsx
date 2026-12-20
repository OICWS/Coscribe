// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { ActivityTab } from "./ActivityTab";

it("shows the latest decisions, links only existing chats and starts a fresh page on filter", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  HTMLElement.prototype.scrollIntoView = vi.fn();
  const recent = {
    timestamp: "2026-12-15T07:02:00Z", tool_name: "Write", decision: "approve",
    thread_id: "a", reason: "human", reason_text: "A person made this choice.", arguments: { path: "plan.md" },
  };
  const old = { ...recent, tool_name: "Edit", thread_id: "removed", decision: "reject", timestamp: "2026-12-15T07:00:00Z" };
  const requests: URL[] = [];
  vi.stubGlobal("fetch", async (path: string) => {
    const url = new URL(path, "http://localhost");
    if (url.pathname === "/api/threads") return Response.json([{ thread_id: "a", preview: "Planning" }]);
    if (url.pathname === "/api/scheduled-tasks") return Response.json([]);
    requests.push(url);
    const entries = url.searchParams.has("thread_id") ? [recent] : [recent, old];
    return Response.json({ entries, next_before: null, has_file: true });
  });
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<ActivityTab onNavigate={vi.fn()} />));
    const tools = () => [...container.querySelectorAll("h3")].map((node) => node.textContent);
    expect(tools()).toEqual(["Write", "Edit"]);
    expect(container.querySelector("li a")?.getAttribute("href")).toBe("?thread=a");
    expect(container.querySelector("li:last-child a")).toBeNull();
    expect(container.textContent).toContain("Rejected");
    expect(container.textContent).toContain("human");
    expect(container.textContent).toContain(recent.reason_text);
    const details = container.querySelector("details")!;
    expect(details.open).toBe(false);
    await act(async () => {
      details.open = true;
      details.dispatchEvent(new Event("toggle"));
    });
    expect(details.textContent).toContain("plan.md");
    await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Filter by chat"]')!.click());
    const option = [...document.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"]')].find((item) => item.textContent === "Planning");
    await act(async () => option!.click());
    expect(requests.at(-1)?.search).toBe("?thread_id=a");
    expect(tools()).toEqual(["Write"]);
  } finally {
    act(() => root.unmount());
    container.remove();
    vi.unstubAllGlobals();
    Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
  }
});

it("uses conversational labels for chat activity in Chinese", async () => {
  const { pv } = await import("../../lib/privacyCopy");
  expect(pv("emptyChat", {}, "zh-CN")).toBe("此对话暂无活动记录。");
  expect(pv("offer", { name: "demo.test" }, "zh-CN")).toBe("要为 demo.test 保存登录信息吗？");
});
