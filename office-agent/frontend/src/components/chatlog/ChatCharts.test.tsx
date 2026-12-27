import { setLocale } from "../../lib/i18n";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import { ChatCharts } from "./ChatCharts";

vi.mock("./FileChip", () => ({ FileChip: ({ path }: { path: string }) => path }));

const chart = {
  version: 1,
  kind: "bar",
  title: "July sales",
  unit: "CAD",
  percent: false,
  path: "sales.xlsx",
  sheet: "Quarter",
  label_range: "A2:A2",
  labels: ["July"],
  series: [{ name: "Actual", range: "B1:B2", values: [-5], display: ["-5"] }],
};

function render(result: unknown, isError = false) {
  return renderToStaticMarkup(<ChatCharts items={[
    { id: "chart", kind: "tool", toolName: "ShowSpreadsheetChart", arguments: {}, result, isError },
  ]} />);
}

it("renders a saved spreadsheet chart with its data view and displayed values", () => {
  const html = render(chart);
  expect(html).toContain("July sales");
  expect(html).toContain("<rect");
  expect(html).toContain("Spreadsheet chart view");
  expect(html).toContain("Actual · -5");
});

it("leaves the reply readable if a chart fails or a saved result cannot be drawn", () => {
  expect(render(chart, true)).toBe("");
  expect(render({ ...chart, version: 2 })).toBe("");
  expect(render({ ...chart, labels: ["July", "August"] })).toBe("");
  expect(render({ ...chart, series: [{ ...chart.series[0], values: [Number.NaN] }] })).toBe("");
});

it("draws a pie and names the categories added up into the last one", () => {
  const html = render({ ...chart, kind: "pie", labels: ["East", "West", "Other"], label_range: "A2:A9", grouped: 5,
    series: [{ ...chart.series[0], values: [5, 3, 2], display: ["5", "3", "2"] }] });
  expect(html).toContain("Pie chart");
  expect(html).toContain("50%");
  expect(html).toContain("5 smaller categories added up as “Other”");
  expect(render({ ...chart, kind: "pie", series: [{ ...chart.series[0], values: [-1] }] })).toBe("");
});

it("translates the chart controls and accessible graphic name without changing the workbook", () => {
  try {
    setLocale("zh-CN");
    const html = render(chart);
    expect(html).toContain("电子表格图表视图");
    expect(html).toContain("柱状图");
    expect(html).toContain("导出图示");
    expect(html).toContain("July sales");
    expect(html).toContain("sales.xlsx");
  } finally {
    setLocale("en");
  }
});

it("draws distinct y-axis labels for a narrow revenue range without changing the displayed source values", () => {
  const values = [12000000, 12000500, 12001000];
  const html = render({ ...chart, kind: "line", labels: ["Mar", "Apr", "May"], label_range: "A2:A4",
    series: [{ name: "Revenue", range: "B1:B4", values, display: values.map(String) }] });
  const labels = Array.from(html.matchAll(/<text\b[^>]*text-anchor="end"[^>]*>([^<]+)<\/text>/g), (match) => match[1]);
  expect(labels.length).toBeGreaterThan(2);
  expect(new Set(labels).size).toBe(labels.length);
  for (const [i, label] of ["Mar", "Apr", "May"].entries()) {
    expect(html).toContain(`${label} · Revenue · ${values[i]}`);
  }
  expect(html).toContain("CAD");
});
