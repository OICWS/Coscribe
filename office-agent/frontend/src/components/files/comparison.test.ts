import { describe, expect, it } from "vitest";
import { NO_TABS, openTab } from "../../lib/workspaceFiles";
import { closeFile, openFile, toggleComparison } from "./comparison";

const a = { root: 0, path: "summary.md" };
const b = { root: 1, path: "summary.md" };
const c = { root: 0, path: "data.csv" };
const single = openTab(NO_TABS, a);
const both = openFile(toggleComparison(single), b);

describe("Files comparison", () => {
  it("waits for a different file, including one with the same name under another root", () => {
    const waiting = toggleComparison(single);
    expect(openFile(waiting, { ...a })).toEqual(waiting);
    expect(toggleComparison(waiting)).toEqual(single);
    expect(both.pair).toEqual([a, b]);
    expect(both.open).toEqual([{ ref: a, kept: true }, { ref: b, kept: false }]);
    expect(both.active).toEqual(b);
  });

  it("changes focus without moving the two previews or opening duplicate tabs", () => {
    const selected = openFile(both, a);
    expect(selected.pair).toEqual([a, b]);
    expect(selected.active).toEqual(a);
    expect(selected.open).toEqual(both.open);
    const updated = openFile(selected, c);
    expect(updated.pair).toEqual([c, b]);
    expect(updated.open.map((t) => t.ref)).toEqual([a, b, c]);
    expect(openFile(both, c).open.map((t) => t.ref)).toEqual([a, c]);
  });

  it("applies a new preview size to the pane, its toolbar and its tab", () => {
    const sheet = { root: 0, path: "budget.xlsx", size: 1200 };
    const large = { ...sheet, size: 40 * 1024 * 1024 };
    const refreshed = openFile(openFile(toggleComparison(single), sheet), large);
    expect(refreshed.active).toEqual(large);
    expect(refreshed.pair).toEqual([a, large]);
    expect(refreshed.open[1].ref).toEqual(large);
    expect(openFile(refreshed, { ...sheet, size: null }).active).toEqual(large);
  });

  it("pairs an existing tab with its neighbour and keeps every tab on exit", () => {
    const three = openTab(openTab(openTab(NO_TABS, a, true), b, true), c);
    expect(toggleComparison(three).pair).toEqual([b, c]);
    const first = toggleComparison(openFile(three, a));
    expect(first.pair).toEqual([a, b]);
    expect(toggleComparison(first)).toEqual({ ...three, active: a });
    expect(closeFile(first, c).pair).toEqual([a, b]);
  });

  it("returns to the surviving pane when either visible tab closes", () => {
    const three = openFile(openFile(both, a), c, true);
    expect(closeFile(three, c)).toEqual({ open: both.open, active: b });
    expect(closeFile(three, b).active).toEqual(c);
    expect(closeFile(three, b).pair).toBeUndefined();
    expect(closeFile(toggleComparison(single), a)).toEqual(NO_TABS);
  });
});
