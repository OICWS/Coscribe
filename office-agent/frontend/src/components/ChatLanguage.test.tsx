// @vitest-environment jsdom
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import type { ReactNode } from "react";
import { afterEach, expect, it } from "vitest";
import { setLocale } from "../lib/i18n";
window.matchMedia ??= (query) => ({
  matches: false,
  media: query,
  onchange: null,
  addListener() {},
  removeListener() {},
  addEventListener() {},
  removeEventListener() {},
  dispatchEvent: () => true,
});
const { PlanCard } = await import("./PlanCard");
const { EffortPicker } = await import("./EffortPicker");
const { ContextRing } = await import("./ContextRing");

function render(content: ReactNode) {
  const container = document.createElement("div");
  const root = createRoot(container);
  flushSync(() => root.render(content));
  const html = container.innerHTML;
  root.unmount();
  return html;
}

afterEach(() => setLocale("en"));

it("updates the effort choice, plan attribution and capacity hint without changing a model or plan", () => {
  const effort = <EffortPicker effort="medium" levels={null} runsAs="medium" onChange={() => {}} />;
  const plan = <PlanCard item={{ kind: "plan", id: "p", status: "pending", plan: "Write a report" }} />;
  const usage = <ContextRing threadId="test" totalTokens={25} contextWindow={100}
    cacheStats={{ cacheReadTokens: 10, inputTokens: 20, hitRate: 0.5 }} />;
  expect(render(effort)).toContain("Medium");
  setLocale("zh-CN");
  expect(render(effort)).toContain("中等");
  expect(render(plan)).toContain("Coscribe 提出了方案");
  expect(render(plan)).toContain("Write a report");
  expect(render(usage)).toContain("对话容量，已用 25%");
  expect(render(usage)).not.toContain("缓存命中");
  setLocale("en");
  expect(render(usage)).toContain("Context window");
});
