import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ChatPlot } from "./ChatPlot";

it.each([1, 4, 12])("keeps a width for every bar of %i series over 24 days", (count) => {
  const labels = Array.from({ length: 24 }, (_, i) => `2026-12-${String(i + 1).padStart(2, "0")}`);
  const series = Array.from({ length: count }, (_, i) => ({ name: `S${i}`, values: labels.map(() => 5), display: labels.map(() => "5") }));
  const html = renderToStaticMarkup(<ChatPlot chart={{ kind: "bar", labels, series, percent: false }} />);
  const widths = [...html.matchAll(/<rect[^>]* width="([^"]+)"/g)].map((m) => Number(m[1]));
  expect(widths).toHaveLength(24 * count);
  expect(Math.min(...widths)).toBeGreaterThan(0);
});
