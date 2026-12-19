import { expect, it } from "vitest";
import { chatReducer, initialChatState } from "../state/reducer";
import { foldTaskCard, planPanelData, taskCardPlaces } from "./taskCard";
import { groupToolRuns } from "./transcriptGrouping";

const tasks = [1, 2, 3, 4].map(id => ({ id: String(id), content: `Step ${id}`, status: "pending" }));
const list = { kind: "tool", tool_name: "TaskList", arguments: {}, result: tasks, is_error: false } as const;
const update = { tool_name: "TaskUpdate", arguments: { task_id: "1", status: "completed" } };
const failure = { ...update, result: "Could not save Step 1: the task store is read-only.", is_error: true };
const initial = chatReducer(initialChatState, { type: "history", entries: [list], has_older: false });
const started = chatReducer(initial, { type: "tool_started", ...update });
const failed = chatReducer(started, { type: "tool_result", ...failure });

function expectStatus({ items }: typeof initial, status: string) {
  const expected = [{ ...tasks[0], status }, ...tasks.slice(1)];
  expect(planPanelData(items).tasks).toEqual(expected);
  const entries = foldTaskCard(groupToolRuns(items), taskCardPlaces(items));
  expect(entries.filter(entry => entry.kind === "task_card")).toMatchObject([{ tasks: expected }]);
  return entries;
}

it("rolls back a rejected optimistic update and preserves the error on replay", () => {
  expectStatus(started, "completed");
  const history = chatReducer(initialChatState, {
    type: "history", entries: [list, { kind: "tool", ...failure }], has_older: false,
  });
  for (const state of [failed, history]) {
    expect(expectStatus(state, "pending")).toMatchObject([
      { kind: "task_card" },
      { kind: "tool_run", items: [{ toolName: "TaskUpdate", isError: true, result: failure.result }] },
    ]);
  }
});

it("uses the saved status on retry and restores it after another failure", () => {
  const retry = chatReducer(failed, { type: "tool_started", ...update });
  const saved = chatReducer(retry, {
    type: "tool_result", ...update, is_error: false, result: { ...tasks[0], status: "in_progress" },
  });
  expectStatus(saved, "in_progress");
  const next = chatReducer(saved, { type: "tool_started", ...update });
  expectStatus(chatReducer(next, { type: "tool_result", ...failure }), "in_progress");
});

it("keeps a failed update out of surrounding tool summaries", () => {
  const read = { kind: "tool", tool_name: "Read", arguments: {}, result: "ok", is_error: false } as const;
  const state = chatReducer(initialChatState, {
    type: "history", entries: [list, read, { kind: "tool", ...failure }, read], has_older: false,
  });
  expect(expectStatus(state, "pending")).toMatchObject([
    { kind: "task_card" },
    { kind: "tool_run", items: [{ toolName: "Read" }] },
    { kind: "tool_run", items: [{ toolName: "TaskUpdate", result: failure.result }] },
    { kind: "tool_run", items: [{ toolName: "Read" }] },
  ]);
});
