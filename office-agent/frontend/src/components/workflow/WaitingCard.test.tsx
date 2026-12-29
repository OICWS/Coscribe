// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "../../lib/i18n";
import type { StepRecord, WorkflowStep } from "../../types/workflow";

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
const { WaitingCard } = await import("./WaitingCard");

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  setLocale("en");
  vi.unstubAllGlobals();
});

// The sentence the server records, and what the card says for it in English.
const RULE = "The workspace's settings ask for this (Write(kept/**)).";
const SHOWN = "The workspace’s settings ask for this (Write(kept/**)).";
const show = (step: Partial<WorkflowStep>, output: string, pending: Record<string, unknown>) =>
  act(() => root.render(
    <WaitingCard
      step={{ id: "s", title: "Save the report", ...step } as WorkflowStep}
      record={{ step_id: "s", status: "waiting", output, agent: { pending } } as unknown as StepRecord}
      onAnswer={async () => null}
    />,
  ));
const call = { tool: "Write", args: { path: "kept/a.txt" } };

it("a tool step that a workspace rule holds shows its call, the rule and what a no does", () => {
  show({ kind: "tool" }, RULE, call);
  expect(host.textContent).toContain("This step wants to use");
  expect(host.textContent).toContain(SHOWN);
  expect(host.textContent).toContain("kept/a.txt");
  expect(host.textContent).toContain("the step stops here");
  expect(host.textContent).not.toContain("agent");
});

it("an agent step names the rule that asks, or else its own limit", () => {
  show({ kind: "agent" }, RULE, call);
  expect(host.textContent).toContain("The agent wants to use");
  expect(host.textContent).toContain(SHOWN);
  show({ kind: "agent" }, "Save the report: the agent wants to use Write.", { ...call, asked_because: "workflow_scope" });
  expect(host.textContent).toContain("Folder or site outside the step’s scope");
  expect(host.textContent).not.toContain("Save the report: the agent");
});

it.each(["tool", "script", "agent"] as const)("in Chinese a %s step gives the reason in Chinese and the rule as written", (kind) => {
  setLocale("zh-CN");
  show({ kind }, RULE, call);
  expect(host.textContent).toContain("工作区的设置要求执行前先询问你（Write(kept/**)）。");
  expect(host.textContent).toContain(kind === "agent" ? "助手想要使用" : "此步骤想要使用");
  expect(host.textContent).not.toContain("The workspace");
  expect(host.textContent).not.toContain("ask for this");
});
