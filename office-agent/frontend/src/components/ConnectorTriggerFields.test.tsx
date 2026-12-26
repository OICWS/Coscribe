// @vitest-environment jsdom
import { act, type ReactElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;

import type { ScheduleForm } from "../lib/scheduleForm";
import { initialSchedule } from "../lib/scheduleForm";
import type { Workflow } from "../types/workflow";
const { ConnectorTriggerFields } = await import("./ConnectorTriggerFields");

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const show = (element: ReactElement) => act(async () => root.render(element));

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

const tools = ["mail__list", "mail__search"].map((name) => ({ name, category: "mcp:mail", read_only: true, params: [], description: "" }));
const workflow = { inputs: [{ name: "subject", type: "text" }], steps: [] } as unknown as Workflow;
const asked: ScheduleForm = { ...initialSchedule(null, undefined), kind: "connector", tool: "mail__list" };

// What the person can change while a check is on its way, and what must be left of it.
it.each<[string, Partial<ScheduleForm>]>([
  ["a longer interval", { minutes: 240 }],
  ["a lower hourly limit", { perHour: 3 }],
  ["their own choice of field", { inputsFrom: { subject: "from" } }],
  ["Manual", { kind: "manual" }],
  ["another tool", { tool: "mail__search" }],
])("a late check answer keeps %s", async (_what, change) => {
  let answer!: (response: Response) => void;
  vi.stubGlobal("fetch", (url: string) => (url.includes("check") ? new Promise<Response>((resolve) => (answer = resolve)) : Promise.resolve(Response.json({ tools }))));
  let form = asked;
  const draw = () => show(<ConnectorTriggerFields form={form} workflow={workflow} onChange={(next) => (form = next)} />);
  await draw();
  await act(async () => [...host.querySelectorAll("button")].find((button) => button.textContent === "Check now")!.click());
  form = { ...form, ...change };
  await draw();
  await act(async () => answer(Response.json({ count: 1, items: [{ title: "Order" }], fields: { subject: "Order", from: "Lin" } })));
  expect(form).toMatchObject(change);
});

it("a check answer after the fields are gone changes nothing", async () => {
  let answer!: (response: Response) => void;
  vi.stubGlobal("fetch", (url: string) => (url.includes("check") ? new Promise<Response>((resolve) => (answer = resolve)) : Promise.resolve(Response.json({ tools }))));
  const onChange = vi.fn();
  await show(<ConnectorTriggerFields form={asked} workflow={workflow} onChange={onChange} />);
  await act(async () => [...host.querySelectorAll("button")].find((button) => button.textContent === "Check now")!.click());
  await show(<p />);
  await act(async () => answer(Response.json({ count: 1, items: [], fields: { subject: "Order" } })));
  expect(onChange).not.toHaveBeenCalled();
});
