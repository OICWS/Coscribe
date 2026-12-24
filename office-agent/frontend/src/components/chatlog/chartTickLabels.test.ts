import { expect, it } from "vitest";
import { axisLabels } from "./chartTickLabels";

it.each([
  [12_000_000, 12_000_500, 12_001_000], [-12_001_000, -12_000_500, -12_000_000],
  [0.00012, 0.00012005, 0.0001201], [1.0000000000001, 1.0000000000002],
])("distinguishes nearby ticks beginning at %s", (...ticks) => {
  const labels = axisLabels(ticks, false);
  expect(new Set(labels).size).toBe(ticks.length);
  expect(labels.map(Number)).toEqual(ticks);
});

it("keeps ordinary, zero, signed percentage and compact exponential labels", () => {
  expect(axisLabels([-20, 0, 20], false)).toEqual(["-20", "0", "20"]);
  expect(axisLabels([-0.25, 0, 0.25], true)).toEqual(["-25%", "0%", "25%"]);
  expect(axisLabels([0, 1e7, 2e7], false)).toEqual(["0", "1.0e+7", "2.0e+7"]);
  const percentages = axisLabels([120000, 120005, 120010], true);
  expect(percentages.every((entry) => entry.endsWith("%"))).toBe(true);
  expect(new Set(percentages).size).toBe(3);
});
