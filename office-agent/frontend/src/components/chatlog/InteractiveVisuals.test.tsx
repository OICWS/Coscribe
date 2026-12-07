import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { LogItem } from "../../state/reducer";
import { InteractiveVisuals, showsVisualCard } from "./InteractiveVisuals";

const call = (result: unknown, isError = false): LogItem =>
  ({ id: "v", kind: "tool", toolName: "ShowInteractiveVisual", arguments: {}, result, isError }) as LogItem;
const visual = (kind: string, settings: unknown, title = "Q3 review") => call({ version: 1, kind, title, settings });
const render = (item: LogItem) => renderToStaticMarkup(<InteractiveVisuals items={[item]} />);

describe("InteractiveVisuals", () => {
  it("draws key figures with their change marked better or worse", () => {
    const html = render(visual("metrics", { items: [
      { label: "Revenue", value: 1250000, unit: "CAD", change: 8.5 },
      { label: "Returns", value: "3.1%", change: 1.2, better: "down" },
    ] }));
    expect(html).toContain("Revenue");
    expect(html).toContain("1,250,000");
    expect(html).toContain("+8.5%");
    expect(html).toContain('data-tone="good"');
    expect(html).toContain('data-tone="bad"');
  });

  it("draws a comparison with the recommended option and each row's best", () => {
    const html = render(visual("comparison", {
      options: ["Plan A", "Plan B"], recommended: 1,
      rows: [{ label: "Cost", values: ["$10k", "$8k"], best: 1 }],
    }));
    expect(html).toContain("Recommended");
    expect(html).toContain("data-best");
    expect(html).toContain("$8k");
  });

  it("draws findings by severity with their location", () => {
    const html = render(visual("findings", { summary: "Two problems.", items: [
      { severity: "high", title: "Total does not add up", location: "Sheet1!C12" },
      { severity: "low", title: "Inconsistent date format", location: "B2:B40" },
    ] }));
    expect(html).toContain('data-severity="high"');
    expect(html).toContain("Sheet1!C12");
    expect(html).toContain("All 2");
  });

  it("says where a generated chart's numbers come from", () => {
    const pie = visual("chart", { style: "pie", labels: ["A", "B"], series: [{ name: "Share", values: [3, 1] }] });
    expect(render(pie)).toContain("Numbers given by the assistant");
    expect(render(pie)).toContain("75%");
    const sourced = visual("chart", { labels: ["Jan", "Feb"], series: [{ name: "Sales", values: [1, 2] }], source: "Q3 report" });
    expect(render(sourced)).toContain("Source: Q3 report");
  });

  it("keeps the content readable when a visual cannot be drawn", () => {
    const old = visual("receptive_field", { kernel: 3, layers: 2 }, "Receptive field");
    expect(showsVisualCard(old)).toBe(true);
    const html = render(old);
    expect(html).toContain("can&#x27;t be drawn");
    expect(html).toContain("kernel: 3");
    expect(render(visual("metrics", { items: [] }))).toContain("can&#x27;t be drawn");
  });

  it("leaves failed and unfinished calls to their tool row", () => {
    expect(showsVisualCard(call({ version: 1, kind: "metrics" }, true))).toBe(false);
    expect(showsVisualCard(call(undefined))).toBe(false);
  });
});
