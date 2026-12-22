// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { setLocale } from "../../lib/i18n";
import type { Axis } from "../../lib/slideChart";
import { ChartProperties } from "./SlideChartProperties";

it.each([
  ["line", "category", "value"],
  ["column", "category", "value"],
  ["area", "category", "value"],
  ["bar", "value", "category"],
] as const)("labels the %s chart's axes by direction and writes the matching title", async (type, horizontal, vertical) => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div");
  const chart = document.createElement("x-chart");
  const original = { type, title: "Original chart", categories: ["Jan", "Feb"], series: [{ name: "Sales", values: [1, 2] }] };
  chart.textContent = JSON.stringify(original);
  let root = createRoot(host);
  const edit = vi.fn((change: (element: Element) => void) => change(chart));
  const render = () => act(async () => root.render(<ChartProperties design={null} selection={{ kind: "chart", element: chart, edit, arrange: [] }} />));
  const field = (label: string) => host.querySelector<HTMLInputElement>(`input[aria-label="${label}"]`);
  const typeTitle = async (axis: Axis, label: string, value: string) => {
    const input = field(label);
    expect(input?.outerHTML).toBeDefined();
    await act(async () => {
      input!.value = value;
      input!.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
    });
    expect(JSON.parse(chart.textContent ?? "{}").axis_titles[axis]).toBe(value);
  };
  try {
    setLocale("en");
    await render();
    expect(field("Horizontal axis title")?.value).toBe("");
    expect(field("Vertical axis title")?.value).toBe("");
    setLocale("zh-CN");
    await render();
    expect(host.textContent).toContain("横轴标题");
    expect(host.textContent).toContain("纵轴标题");
    for (const label of ["横轴标题", "纵轴标题"]) {
      expect(field(label)?.value).toBe("");
      expect(field(label)?.hasAttribute("placeholder")).toBe(false);
    }
    expect(edit).not.toHaveBeenCalled();

    await typeTitle(horizontal, "横轴标题", "Horizontal title");
    expect(JSON.parse(chart.textContent ?? "{}").axis_titles).toEqual({ [horizontal]: "Horizontal title" });
    await typeTitle(vertical, "纵轴标题", "Vertical title");
    expect(edit).toHaveBeenCalledTimes(2);
    expect(JSON.parse(chart.textContent ?? "{}")).toEqual({
      ...original,
      axis_titles: { [horizontal]: "Horizontal title", [vertical]: "Vertical title" },
    });

    await act(async () => root.unmount());
    root = createRoot(host);
    await render();
    expect(field("横轴标题")?.value).toBe("Horizontal title");
    expect(field("纵轴标题")?.value).toBe("Vertical title");
    expect(edit).toHaveBeenCalledTimes(2);
  } finally {
    await act(async () => root.unmount());
    setLocale("en");
    vi.unstubAllGlobals();
  }
});
