// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import type { LogItem } from "../state/reducer";
import { planTitleOf, usePlanState } from "./planState";

afterEach(() => vi.unstubAllGlobals());

it("the same plan proposed in another conversation has comments of its own", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let east!: ReturnType<typeof usePlanState>;
  let west!: ReturnType<typeof usePlanState>;
  const sent: unknown[] = [];
  const plan = (id: string): LogItem[] => [{ id, kind: "plan", plan: "1. Read the notes", status: "pending" }];
  const [eastItems, westItems] = [plan("east"), plan("west")];
  function Both() {
    east = usePlanState(eastItems, (message) => sent.push(message), () => {}, () => {});
    west = usePlanState(westItems, (message) => sent.push(message), () => {}, () => {});
    return null;
  }
  const root = createRoot(document.createElement("div"));
  act(() => root.render(<Both />));
  act(() => east.onPanelAction({ type: "planComments", planId: "east", comments: [{ id: "1", quote: "notes", text: "Which notes?" }] }));
  expect(east.panelProps.comments).toHaveLength(1);
  expect(west.panelProps.comments).toEqual([]);
  act(() => root.unmount());
});

it.each([
  ["# Update year_end_report.xlsx", "Update year_end_report.xlsx"],
  ["## **Update** `year_end_report.xlsx` and _then_ *check*", "Update year_end_report.xlsx and then check"],
  ["**Fix `a_b.py`**", "Fix a_b.py"],
  ["__Plan__ for _draft_.docx and src/_old_/x.md", "Plan for _draft_.docx and src/_old_/x.md"],
  ["整理**重点**数据", "整理重点数据"],
  ["Copy a*.csv and b*.csv, then 2 * 3", "Copy a*.csv and b*.csv, then 2 * 3"],
])("a plan's title keeps the marks that belong to a name: %s", (plan, title) => {
  expect(planTitleOf(plan)).toBe(title);
});
