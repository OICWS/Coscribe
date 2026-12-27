// @vitest-environment jsdom
// jsdom for this file only: these functions change DOM nodes.
import { describe, expect, it } from "vitest";
import { axisTitle, chartTitle, chartType, isStacked, readSpec, seriesOf, setChartTitle, setChartType, setLabels, setLegend, setSeriesColour, setAxisTitle, setStacked, setValueAxisSetting, showsLabels, showsLegend, valueAxisSetting } from "./slideChart";
import { elementsOf, parseSection } from "./slideSource";

const SPEC = { type: "column", categories: ["A", "B"], series: [{ name: "Q2", values: [1, 2] }, { name: "Q3", values: [3, 4] }], font_size: 27 };

const chart = (spec: object = SPEC) =>
  elementsOf(parseSection(`<section><x-chart id="c" style="left:0px;top:0px;width:900px;height:600px">${JSON.stringify(spec)}</x-chart></section>`))[0];

describe("a section's chart", () => {
  it("reads and changes the type, and drops stacking where it does not apply", () => {
    const c = chart();
    expect(chartType(c)).toBe("column");
    setStacked(c, true);
    expect(isStacked(c)).toBe(true);
    setChartType(c, "line");
    expect(chartType(c)).toBe("line");
    expect(isStacked(c)).toBe(false);
  });

  it("offers no type for one the panel cannot swap safely", () => {
    expect(chartType(chart({ ...SPEC, type: "pie" }))).toBeNull();
  });

  // Bug 308. The same table as the engine's `payload.get("show_legend", style.get("show_legend"))`.
  it.each([
    [{}, false],
    [{ style: { show_legend: true } }, true],
    [{ show_legend: false, style: { show_legend: true } }, false],
    [{ show_legend: true, style: { show_legend: false } }, true],
    [{ show_legend: null, style: { show_legend: true } }, false],
    [{ style: { colors: ["#112233"] } }, false],
  ])("shows the legend the slide has for %j", (extra, shown) => {
    const c = chart({ ...SPEC, ...extra });
    expect(showsLegend(c)).toBe(shown);
    setLegend(c, !shown);
    expect(showsLegend(c)).toBe(!shown);
  });

  it("sets and clears the title, the legend and the data labels", () => {
    const c = chart();
    setChartTitle(c, "Revenue");
    expect(chartTitle(c)).toBe("Revenue");
    setChartTitle(c, "  ");
    expect(readSpec(c)).not.toHaveProperty("title");
    expect(showsLegend(c)).toBe(false);
    setLegend(c, true);
    expect(showsLegend(c)).toBe(true);
    setLabels(c, true);
    expect(showsLabels(c)).toBe(true);
    setLabels(c, false);
    expect(readSpec(c)).not.toHaveProperty("data_labels");
  });

  it("keeps a label setting the model wrote when labels are turned on again", () => {
    const c = chart({ ...SPEC, data_labels: { number_format: "#,##0" } });
    setLabels(c, true);
    expect(readSpec(c)?.data_labels).toEqual({ number_format: "#,##0" });
  });

  it("shows each series in its colour, PowerPoint's own until one is set", () => {
    const c = chart();
    expect(seriesOf(c)).toEqual([{ name: "Q2", colour: "#4472C4" }, { name: "Q3", colour: "#ED7D31" }]);
    setSeriesColour(c, 1, "#0e3a66");
    expect(seriesOf(c).map((s) => s.colour)).toEqual(["#4472C4", "#0E3A66"]);
    expect(readSpec(c)?.style).toEqual({ colors: ["#4472C4", "#0E3A66"] });
  });

  it("leaves a body that is not a JSON object alone", () => {
    const c = elementsOf(parseSection('<section><x-chart style="left:0px;top:0px;width:9px;height:9px">not json</x-chart></section>'))[0];
    setChartTitle(c, "x");
    expect(c.textContent).toBe("not json");
  });
});

describe("axes", () => {
  const chart = () => {
    const el = document.createElement("x-chart");
    el.textContent = JSON.stringify({ type: "column", categories: ["A"], series: [{ name: "S", values: [1] }] });
    return el;
  };

  it("keeps the axis titles in the chart's own JSON and drops an emptied one", () => {
    const el = chart();
    setAxisTitle(el, "category", "Region");
    setAxisTitle(el, "value", "Revenue");
    expect(readSpec(el)?.axis_titles).toEqual({ category: "Region", value: "Revenue" });
    setAxisTitle(el, "category", " ");
    setAxisTitle(el, "value", "");
    expect(readSpec(el)).not.toHaveProperty("axis_titles");
  });

  it("edits and clears the exported title without exposing a lower-priority alias", () => {
    const source = {
      ...SPEC,
      category_axis_title: "Month",
      value_axis_title: "Sales",
      axis_titles: { category: "Ignored title" },
    };
    const el = elementsOf(parseSection(`<section><x-chart id="c">${JSON.stringify(source)}</x-chart></section>`))[0];
    const before = el.textContent;
    expect(axisTitle(el, "category")).toBe("Month");
    expect(axisTitle(el, "value")).toBe("Sales");
    expect(el.textContent).toBe(before);
    setAxisTitle(el, "category", "Quarter");
    expect(readSpec(el)).toEqual({ ...source, category_axis_title: "Quarter" });
    setAxisTitle(el, "category", " ");
    expect(axisTitle(el, "category")).toBe("");
    expect(readSpec(el)).toEqual({ ...source, category_axis_title: "" });
  });

  it("preserves styled fallback titles and the other axis in the existing camel-case map", () => {
    const x = { value: "Old month", font_color: "#112233", font_size: 20 };
    const source = { ...SPEC, style: { axisTitles: { x, value: "Sales" }, colors: ["#123456"] } };
    const el = elementsOf(parseSection(`<section><x-chart id="c">${JSON.stringify(source)}</x-chart></section>`))[0];
    expect(axisTitle(el, "category")).toBe("Old month");
    setAxisTitle(el, "category", "New month");
    expect(readSpec(el)).toEqual({ ...source, style: { ...source.style, axisTitles: { ...source.style.axisTitles, x: { ...x, text: "New month" } } } });
    setAxisTitle(el, "category", "");
    expect(axisTitle(el, "category")).toBe("");
    expect(axisTitle(el, "value")).toBe("Sales");
    expect(readSpec(el)?.style).toEqual({ ...source.style, axisTitles: { ...source.style.axisTitles, x: { ...x, text: "" } } });
  });

  it("adds a missing title without shadowing a camel-case map that holds the other axis", () => {
    const source = { ...SPEC, axisTitles: { value: "Sales" } };
    const el = elementsOf(parseSection(`<section><x-chart id="c">${JSON.stringify(source)}</x-chart></section>`))[0];
    setAxisTitle(el, "category", "Month");
    expect(readSpec(el)).toEqual({ ...source, axisTitles: { value: "Sales", category: "Month" } });
    expect(axisTitle(el, "value")).toBe("Sales");
    setAxisTitle(el, "category", "");
    expect(axisTitle(el, "category")).toBe("");
    expect(axisTitle(el, "value")).toBe("Sales");
  });

  it("sets the value axis range and format, and clears them back to automatic", () => {
    const el = chart();
    setValueAxisSetting(el, "minimum", 0);
    setValueAxisSetting(el, "number_format", "0%");
    expect(readSpec(el)?.axes).toEqual({ value: { minimum: 0, number_format: "0%" } });
    expect(valueAxisSetting(el, "minimum")).toBe(0);
    setValueAxisSetting(el, "minimum", null);
    setValueAxisSetting(el, "number_format", null);
    expect(readSpec(el)).not.toHaveProperty("axes");
  });
});
