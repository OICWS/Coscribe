import { describe, expect, it } from "vitest";
import { axis, previewRows, visible, type CellFormat } from "./spreadsheetModel";

describe("visible", () => {
  const rows = axis(100, 20, [], 2);

  it("keeps the frozen rows and draws the scrolled window", () => {
    expect(visible(rows, 200, 100)).toEqual([1, 2, 13, 14, 15, 16, 17]);
  });

  it("draws extra rows on both sides of the window, never past the sheet", () => {
    expect(visible(rows, 200, 100, 3)).toEqual([1, 2, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]);
    expect(visible(rows, 0, 100, 3).slice(0, 4)).toEqual([1, 2, 3, 4]);
    expect(visible(rows, rows.total, 100, 3).at(-1)).toBe(100);
  });
});

it("sizes frozen rows once, keeping explicit heights and hidden rows when scrolling", () => {
  const spans = previewRows({
    rowHeight: 20,
    styles: { 1: { fontSize: 35 } as CellFormat, 2: { fontSize: 20 } as CellFormat },
    cells: [
      [1, 1, "Title", "", 1, false],
      [1, 2, "Subtitle", "", 2, false],
      [2, 1, "Hidden", "", 1, false],
      [3, 1, "Fixed", "", 1, false],
    ],
    rows: [[2, 2, 0], [3, 3, 16]],
    merges: [],
  });
  const rows = axis(100, 20, spans, 1);
  expect([...rows.offsets.slice(1, 5)]).toEqual([0, 47, 47, 63]);
  expect(visible(rows, 0, 100).slice(0, 3)).toEqual([1, 3, 4]);
  expect(visible(rows, 56, 100).slice(0, 2)).toEqual([1, 6]);
});

it("gives a wrapped cell the height of the lines it breaks itself into", () => {
  const wrap = { fontSize: 15, wrap: true } as CellFormat;
  const text = "Pack flat\nInclude invoice\nShip before Friday";
  const spans = previewRows({
    rowHeight: 20,
    styles: { 1: wrap, 2: { fontSize: 15, wrap: false } as CellFormat },
    cells: [
      [1, 1, text, "", 1, false],
      [2, 1, text, "", 2, false],
      [3, 1, "One line", "", 1, false],
      [4, 1, text, "", 1, false],
      [5, 1, text, "", 1, false],
    ],
    rows: [[4, 4, 20]],
    merges: [[5, 1, 7, 1]],
  });
  expect([...axis(8, 20, spans, 0).sizes].slice(1)).toEqual([60, 20, 20, 20, 20, 20, 20, 20]);
});
