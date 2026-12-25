import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SpreadsheetDrawing } from "./SpreadsheetDrawing";
import type { Drawing } from "./spreadsheetModel";

type Chart = Extract<Drawing, { kind: "chart" }>;
const chart = (over: Partial<Chart>): Chart => ({
  kind: "chart", origin: [1, 1, 0, 0], size: [500, 230], plot: "line", title: "", min: 0, max: 100,
  reversed: false, categoriesReversed: false, connectGaps: false, labels: ["a", "b", "c"], series: [[10, 50, 90]], ...over,
});
const html = (over: Partial<Chart>) => renderToStaticMarkup(<SpreadsheetDrawing drawing={chart(over)} />);
const path = (over: Partial<Chart>) => /<path d="([^"]*)"/.exec(html(over))![1].trim();
const points = (over: Partial<Chart>) => [...path(over).matchAll(/[ML] (\S+) (\S+)/g)].map((m) => [Number(m[1]), Number(m[2])]);
const labels = (over: Partial<Chart>, axis: "x" | "y") =>
  [...html(over).matchAll(/<text x="([^"]+)" y="([^"]+)"[^>]*>([abc])</g)].sort((p, q) => Number(p[axis === "x" ? 1 : 2]) - Number(q[axis === "x" ? 1 : 2])).map((m) => m[3]).join("");

describe("a worksheet chart in the preview", () => {
  it("draws the largest value at the bottom of a reversed value axis", () => {
    const [first, , last] = points({});
    const [firstReversed, , lastReversed] = points({ reversed: true });
    expect(first[1]).toBeGreaterThan(last[1]);
    expect(firstReversed[1]).toBeLessThan(lastReversed[1]);
  });

  it("orders categories as Excel does, from the origin unless the axis is reversed", () => {
    expect(labels({}, "x")).toBe("abc");
    expect(labels({ categoriesReversed: true }, "x")).toBe("cba");
    expect(labels({ plot: "bar" }, "y")).toBe("cba");
    expect(labels({ plot: "bar", categoriesReversed: true }, "y")).toBe("abc");
  });

  it("leaves a gap at an empty cell, or connects across it when the chart says so", () => {
    const series = [[null, 40, null, null, 70]];
    expect(path({ series }).match(/[ML]/g)).toEqual(["M", "M"]);
    expect(path({ series, connectGaps: true }).match(/[ML]/g)).toEqual(["M", "L"]);
  });
});
