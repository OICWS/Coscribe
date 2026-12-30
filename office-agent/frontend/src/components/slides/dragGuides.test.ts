import { expect, it } from "vitest";
import type { Box } from "../../lib/slideSource";
import { dragGuides } from "./dragGuides";

const canvas = { width: 1600, height: 900 };

it("prefers the full slide centre over an equally close object centre", () => {
  const moving: Box = [749, 132, 100, 50];
  expect(dragGuides(moving, [[728, 512, 140, 60]], canvas, 1)).toEqual([
    { axis: "x", at: 800, from: 0, to: 900, kind: "center" },
  ]);
  expect(moving).toEqual([749, 132, 100, 50]);
});

it("uses screen pixels at every zoom and never aligns a centre to an edge", () => {
  const moving: Box = [50, 412, 80, 60];
  const others: Box[] = [[90, 119, 160, 60]];
  expect(dragGuides(moving, others, canvas, 0.25)).toEqual([
    { axis: "y", at: 450, from: 0, to: 1600, kind: "center" },
  ]);
  expect(dragGuides(moving, others, canvas, 0.5)).toEqual([]);
});

it("shows only the nearest matching edge and spans both objects", () => {
  expect(dragGuides([100, 100, 80, 40], [[102, 350, 60, 60], [45, 230, 54, 50]], canvas, 1)).toEqual([
    { kind: "edge", axis: "x", at: 99, from: 100, to: 280 },
  ]);
});

it("measures only the two nearest gaps on the same row or column", () => {
  const moving: Box = [150, 150, 50, 50];
  const row: Box[] = [[40, 150, 90, 50], [220, 150, 70, 50], [5, 150, 10, 50], [210, 400, 70, 50]];
  const gaps = dragGuides(moving, row, canvas, 1).filter(g => g.kind === "gap");
  expect(gaps).toEqual([
    { axis: "y", at: 175, from: 130, to: 150, kind: "gap" },
    { axis: "y", at: 175, from: 200, to: 220, kind: "gap" },
  ]);
  const column = row.map(([x, y, w, h]): Box => [y, x, h, w]);
  expect(dragGuides(moving, column, canvas, 1).filter(g => g.kind === "gap"))
    .toEqual(gaps.map(g => ({ ...g, axis: "x" })));
});

it("omits unequal, obstructed or zero gaps and neighbours in different rows", () => {
  const row: Box[] = [[0, 150, 130, 50], [220, 150, 40, 50]];
  const blocked: Box[][] = [
    [row[0], [225, 150, 40, 50]],
    [...row, [140, 150, 30, 50]],
    [[0, 150, 150, 50], [200, 150, 40, 50]],
    [row[0], [220, 400, 40, 50]],
  ];
  for (const others of blocked) {
    const guides = dragGuides([150, 150, 50, 50], others, canvas, 1);
    expect(guides.some(g => g.kind === "gap")).toBe(false);
  }
});
