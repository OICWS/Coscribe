import { describe, expect, it } from "vitest";
import type { Workflow } from "../types/workflow";
import { compareVersions } from "./versionDiff";

const note = (id: string, text: string) => ({
  kind: "tool" as const,
  id,
  title: id,
  tool: "note",
  args: { text },
  save_as: null,
  irreversible: false,
});

describe("compareVersions", () => {
  it("names the steps added, changed and removed, and the inputs that changed", () => {
    const older: Workflow = {
      version: 1,
      inputs: [{ name: "month", label: "Month", type: "text", default: null }],
      steps: [note("a", "x"), note("b", "y")],
    };
    const loop = { kind: "loop" as const, id: "each", title: "each", over: "month", item: "it", collect: null };
    const newer: Workflow = {
      version: 1,
      inputs: [{ name: "month", label: "Month", type: "date", default: null }],
      steps: [note("a", "changed"), { ...loop, save_as: null, max_items: 50, steps: [note("c", "z")] }],
    };
    const diff = compareVersions(older, newer);
    expect(diff.steps).toEqual([
      { id: "a", title: "a", change: "changed" },
      { id: "each", title: "each", change: "added" },
      { id: "c", title: "c", change: "added" },
      { id: "b", title: "b", change: "removed" },
    ]);
    expect(diff.inputs).toEqual(["Month"]);
    expect(diff.otherwise).toEqual([]);
  });

  it("doesn't count a block as changed when only a step inside it did", () => {
    const branch = (text: string) => ({
      kind: "branch" as const,
      id: "if",
      title: "if",
      conditions: [],
      then: [note("in", text)],
      otherwise: [],
    });
    const diff = compareVersions(
      { version: 1, inputs: [], steps: [branch("x")] },
      { version: 1, inputs: [], steps: [branch("y")] },
    );
    expect(diff.steps).toEqual([{ id: "in", title: "in", change: "changed" }]);
  });

  const of = (...ids: string[]): Workflow => ({ version: 1, inputs: [], steps: ids.map((id) => note(id, "x")) });
  const moved = (id: string) => ({ id, title: id, change: "moved" });

  it("names a step that runs at another point, and only that one", () => {
    expect(compareVersions(of("a", "b"), of("b", "a")).steps).toHaveLength(1);
    expect(compareVersions(of("a", "b", "c", "d"), of("d", "a", "b", "c")).steps).toEqual([moved("d")]);
    expect(compareVersions(of("a", "b", "c", "d"), of("b", "c", "d", "a")).steps).toEqual([moved("a")]);
  });

  it("doesn't call a step moved when others were only added or removed around it", () => {
    expect(compareVersions(of("a", "b", "c"), of("new", "b", "c")).steps).toEqual([
      { id: "new", title: "new", change: "added" },
      { id: "a", title: "a", change: "removed" },
    ]);
  });

  it("names a step moved onto another path, with its own change beside it", () => {
    const older = of("a", "b");
    const newer: Workflow = { ...of("a"), after_failure: [note("b", "x")] };
    expect(compareVersions(older, newer).steps).toEqual([moved("b")]);
    const edited: Workflow = { ...of("a"), after_failure: [note("b", "y")] };
    expect(compareVersions(older, edited).steps).toEqual([{ id: "b", title: "b", change: "changed" }, moved("b")]);
  });

  it("tells changed paths as the block changed, without guessing which steps moved between them", () => {
    const lanes = (...made: [string, ...string[]][]): Workflow => ({
      version: 1,
      inputs: [],
      steps: [{ kind: "parallel", id: "p", title: "p", lanes: made.map(([label, ...ids]) => ({ label, steps: ids.map((id) => note(id, "x")) })) }],
    });
    const changes = (older: Workflow, newer: Workflow) =>
      compareVersions(older, newer).steps.map((step) => `${step.change} ${step.id}`);
    const older = lanes(["A", "a"], ["B", "b"], ["C", "c"]);
    expect(changes(older, lanes(["B", "b"], ["C", "c"]))).toEqual(["changed p", "removed a"]);
    expect(changes(older, lanes(["A2", "a"], ["B", "b"], ["C", "c"]))).toEqual(["changed p"]);
    expect(changes(older, lanes(["B", "b", "a"], ["C", "c"]))).toEqual(["changed p"]);
    expect(changes(older, lanes(["B", "a"], ["A", "b"], ["C", "c"]))).toEqual(["changed p"]);
    expect(changes(older, lanes(["B", "a"], ["C", "b"], ["D", "c"]))).toEqual(["changed p"]);
    expect(changes(older, lanes(["X", "b"], ["C", "c"]))).toEqual(["changed p", "removed a"]);
    expect(changes(older, lanes(["A", "b"], ["B", "a"], ["C", "c"]))).toEqual(["moved b", "moved a"]);
    expect(changes(lanes(["A", "a", "b"]), lanes(["B", "b", "a"]))).toEqual(["changed p", "moved a"]);
    expect(changes(lanes(["A", "a", "b"]), { ...lanes(["B", "b"]), after_failure: [note("a", "x")] })).toEqual([
      "changed p",
      "moved a",
    ]);
  });
});
