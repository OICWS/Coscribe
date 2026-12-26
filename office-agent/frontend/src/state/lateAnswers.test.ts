import { expect, it } from "vitest";
import { chatReducer, historyToItems, initialChatState, TASK_DRAFT_SAVED_PREFIX, type ChatAction, type ChatState } from "./reducer";

const stateWith = (over: Partial<ChatState> = {}): ChatState => ({ ...initialChatState, ...over });
const run = (state: ChatState, ...actions: ChatAction[]) => actions.reduce(chatReducer, state);

it("shows a saved draft under the name it was saved with", () => {
  const [item] = historyToItems([{
    kind: "tool",
    tool_name: "CreateScheduledTask",
    arguments: { name: "Daily" },
    result: `${TASK_DRAFT_SAVED_PREFIX} as scheduled task "Budget \"Q2\" (north)" (Every day at 09:00). They may have edited it before saving.`,
    is_error: false,
  }]);
  expect(item).toMatchObject({ status: "saved", savedName: 'Budget "Q2" (north)' });
});

it("keeps the pictures of a message whose words are edited", () => {
  const sent = stateWith({ items: [{ id: "1", kind: "user", text: "Look", turnIndex: 0, images: ["data:a"] }] });
  expect(run(sent, { type: "local_edit_message", turnIndex: 0, text: "Look here" }).items).toMatchObject([{ text: "Look here", images: ["data:a"] }]);
});

it("an action of the page that failed does not end the reply being written", () => {
  const working = stateWith({ turnInFlight: true });
  expect(run(working, { type: "local_error", message: "Not archived" })).toMatchObject({ turnInFlight: true, error: "Not archived" });
  expect(run(working, { type: "error", message: "Stopped" })).toMatchObject({ turnInFlight: false });
});

it("marks usage worked out after a compaction until the provider reports its own", () => {
  const compacted = run(stateWith(), { type: "usage", total_tokens: 900, total_is_estimated: true });
  expect(compacted).toMatchObject({ usageEstimated: true, cacheStats: null });
  expect(run(compacted, { type: "usage", total_tokens: 1200 })).toMatchObject({ usageEstimated: false });
});
