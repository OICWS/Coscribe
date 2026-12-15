import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { foldTaskCard } from "../../lib/taskCard";
import { groupToolRuns, groupTurns } from "../../lib/transcriptGrouping";
import type { LogItem } from "../../state/reducer";
import type { ProgressItem, ProgressStatus } from "../../lib/workflowProgress";
import { stepsInView, TaskCard } from "./TaskCard";

const list = (...statuses: ProgressStatus[]): ProgressItem[] => statuses.map((status, i) => ({ id: String(i + 1), content: `Step ${i + 1}`, status }));
const render = (tasks: ProgressItem[]) =>
  renderToStaticMarkup(<TaskCard entry={{ kind: "task_card", id: "c", tasks, done: false, bound: {} }} live />);

describe("the steps on the card", () => {
  it("strikes a finished step through, lifting the line while the pointer rests on it", () => {
    const html = render(list("completed", "in_progress"));
    expect(html).toMatch(/<span class="line-through group-hover\/step:no-underline">Step 1<\/span>/);
    expect(html).toMatch(/<span class="">Step 2<\/span>/);
  });

  it("shows a short list whole", () => {
    const html = render(list("completed", "in_progress", "pending"));
    expect(html).not.toContain("more</button>");
  });

  it("shows five steps of a long one and opens to the rest", () => {
    const html = render(list("completed", "completed", "completed", "completed", "in_progress", "pending", "pending", "pending"));
    expect(html.match(/Step \d/g)).toEqual(["Step 2", "Step 3", "Step 4", "Step 5", "Step 6"]);
    expect(html).toContain("Show 3 more</button>");
  });
});

describe("stepsInView", () => {
  const ids = (tasks: ProgressItem[]) => stepsInView(tasks).map((t) => t.id);

  it("keeps three finished steps above the first open one", () => {
    expect(ids(list("completed", "completed", "completed", "completed", "in_progress", "pending", "pending"))).toEqual(["2", "3", "4", "5", "6"]);
  });

  it("starts at the top while the first steps run", () => {
    expect(ids(list("in_progress", "pending", "pending", "pending", "pending", "pending"))).toEqual(["1", "2", "3", "4", "5"]);
  });

  it("ends at the bottom once only the last steps are open", () => {
    expect(ids(list("completed", "completed", "completed", "completed", "completed", "in_progress"))).toEqual(["2", "3", "4", "5", "6"]);
  });
});

it("keeps a snapshot on reopen and shows live progress only for a reconfirmed step", () => {
  const tasks = list("completed", "in_progress", "pending");
  const read = (id: string): LogItem => ({ id, kind: "tool", toolName: "TaskList", arguments: {}, result: tasks });
  const first: LogItem[] = [{ id: "a", kind: "user", text: "Prepare the report", turnIndex: 0 }, read("t1")];
  const cards = (items: LogItem[], running: boolean) => {
    const turns = groupTurns(items);
    return turns.flatMap((turn, i) => foldTaskCard(groupToolRuns(turn.items), turn.taskPlaces)
      .flatMap((entry) => entry.kind === "task_card"
        ? [renderToStaticMarkup(<TaskCard entry={entry} live={running && i === turns.length - 1} />)] : []));
  };
  const stopped = cards(first, false)[0];
  expect(stopped).toContain("Snapshot");
  expect(stopped).not.toContain('aria-label="Running"');
  expect(stopped).not.toContain("animate-spin");
  const next: LogItem = { id: "b", kind: "user", text: "请继续", turnIndex: 1 };
  const stream: LogItem = { id: "c", kind: "agent", text: "Working", streaming: true };
  const [snapshot, live] = cards([...first, next, read("t2"), read("t3"), stream], true);
  expect(snapshot).toBe(stopped);
  expect(live).toContain("1 of 3 done");
  expect(live).toContain('aria-label="Running"');
  expect(live).toContain("motion-safe:animate-spin");
  const other: LogItem = { id: "d", kind: "tool", toolName: "Read", arguments: {} };
  expect(cards([...first, { ...next, text: "What is in my notes?" }, other, stream], true)).toEqual([stopped]);
});
