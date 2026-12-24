import type { Workflow, WorkflowStep } from "../types/workflow";
import { AFTER_FAILURE, listKey, placeSteps, type ListRef, type PlacedStep } from "./workflowTree";

/** How a step differs between two versions of a task's workflow (decision 0035), by its id. */
interface StepChange {
  id: string;
  title: string;
  /** "moved": it runs at another point, or on another path. */
  change: "added" | "removed" | "changed" | "moved";
}

export interface VersionDiff {
  steps: StepChange[];
  /** Labels of the inputs added, removed or changed. */
  inputs: string[];
  /** Whether what the task remembers, its steps after a failure or its autonomy changed. */
  otherwise: string[];
}

// A block's own settings, not the steps it holds: those are compared one by one.
const HELD = new Set(["then", "otherwise", "steps"]);

function ownPart(step: WorkflowStep): string {
  return JSON.stringify(step, (key, value: unknown) => (HELD.has(key) && Array.isArray(value) ? undefined : value));
}

/** The longest run of `items` in rising order: the fewest others were moved. */
function inOrder<T>(items: T[], position: (item: T) => number): Set<T> {
  const best: T[][] = [];
  for (const item of items) {
    const before = best.filter((run) => position(run[run.length - 1]) < position(item));
    const longest = before.reduce<T[]>((most, run) => (run.length > most.length ? run : most), []);
    best.push([...longest, item]);
  }
  return new Set(best.reduce<T[]>((most, run) => (run.length > most.length ? run : most), []));
}

/** Every step with its place, the steps after a failure in a list of their own. */
function placed(workflow: Workflow): PlacedStep[] {
  const after = placeSteps(workflow.after_failure ?? []);
  return [
    ...placeSteps(workflow.steps),
    ...after.map((step) => (step.list.parent === null ? { ...step, list: AFTER_FAILURE } : step)),
  ];
}

interface Path {
  label: string;
  steps: string[];
}

function pathsOf(block: WorkflowStep | undefined): Path[] {
  const ids = (steps: WorkflowStep[]) => steps.map((step) => step.id);
  if (block?.kind === "choice") return block.cases.map((path) => ({ label: path.is, steps: ids(path.steps) }));
  if (block?.kind === "parallel") return block.lanes.map((path) => ({ label: path.label, steps: ids(path.steps) }));
  return [];
}

/** For each numbered path of a block, the number it had before. Labels and numbers can both change
 * in one save, so beyond a path that kept both, the paths that share the most steps are the same. */
function pathsBefore(older: Path[], newer: Path[]): Map<number, number> {
  const same = new Map<number, number>();
  newer.forEach((path, now) => {
    if (older[now]?.label === path.label) same.set(now, now);
  });
  const pairs = newer.flatMap((path, now) =>
    older.map((old, was) => ({
      now,
      was,
      shared: path.steps.filter((id) => old.steps.includes(id)).length,
      likeness: (old.label === path.label ? 2 : 0) + (now === was ? 1 : 0),
    })),
  );
  pairs.sort((a, b) => b.shared - a.shared || b.likeness - a.likeness);
  const taken = new Set(same.values());
  for (const { now, was, shared } of pairs) {
    if (shared === 0 || same.has(now) || taken.has(was)) continue;
    same.set(now, was);
    taken.add(was);
  }
  return same;
}

/** The key `list` had before: only a numbered path's can differ. */
function keyBefore(list: ListRef, older?: WorkflowStep, newer?: WorkflowStep): string {
  const [kind, number] = (list.arm ?? "").split(":");
  if (number === undefined) return listKey(list);
  return `${list.parent}:${kind}:${pathsBefore(pathsOf(older), pathsOf(newer)).get(Number(number)) ?? "new"}`;
}

/** The steps both versions have that are on another path now, or in another order on theirs. */
function movedSteps(before: Map<string, PlacedStep>, after: PlacedStep[]): Set<string> {
  const moved = new Set<string>();
  const lists = new Map<string, PlacedStep[]>();
  const blocks = new Map(after.map(({ step }) => [step.id, step]));
  for (const entry of after) {
    const was = before.get(entry.step.id);
    if (!was) continue;
    const block = entry.list.parent ?? "";
    const list = keyBefore(entry.list, before.get(block)?.step, blocks.get(block));
    if (listKey(was.list) !== list) moved.add(entry.step.id);
    else lists.set(list, [...(lists.get(list) ?? []), entry]);
  }
  for (const steps of lists.values()) {
    const kept = inOrder(steps, (entry) => before.get(entry.step.id)!.index);
    for (const entry of steps) if (!kept.has(entry)) moved.add(entry.step.id);
  }
  return moved;
}

/** What changed from `older` to `newer`, in `newer`'s order, then what `older` had that is gone. */
export function compareVersions(older: Workflow, newer: Workflow): VersionDiff {
  const before = new Map(placed(older).map((entry) => [entry.step.id, entry]));
  const after = placed(newer);
  const moved = movedSteps(before, after);
  const steps: StepChange[] = [];
  for (const { step } of after) {
    const was = before.get(step.id);
    if (!was) steps.push({ id: step.id, title: step.title, change: "added" });
    else if (ownPart(was.step) !== ownPart(step)) steps.push({ id: step.id, title: step.title, change: "changed" });
    if (moved.has(step.id)) steps.push({ id: step.id, title: step.title, change: "moved" });
  }
  const kept = new Set(after.map(({ step }) => step.id));
  for (const [id, { step }] of before) if (!kept.has(id)) steps.push({ id, title: step.title, change: "removed" });
  const inputsBefore = new Map(older.inputs.map((input) => [input.name, JSON.stringify(input)]));
  const inputsAfter = new Map(newer.inputs.map((input) => [input.name, JSON.stringify(input)]));
  const inputs = [...new Set([...inputsBefore.keys(), ...inputsAfter.keys()])]
    .filter((name) => inputsBefore.get(name) !== inputsAfter.get(name))
    .map((name) => [...older.inputs, ...newer.inputs].find((input) => input.name === name)?.label || name);
  const otherwise = [
    JSON.stringify(older.memory ?? []) !== JSON.stringify(newer.memory ?? []) ? "what it remembers" : "",
    (older.autonomy ?? null) !== (newer.autonomy ?? null) ? "its autonomy" : "",
  ].filter(Boolean);
  return { steps, inputs, otherwise };
}
