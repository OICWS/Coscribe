import { describe, expect, it } from "vitest";
import type { HistoryEntry } from "../types/wire";
import { chatReducer, initialChatState, type ChatAction, type ChatState, type LogItem } from "./reducer";

const run = (state: ChatState, ...actions: ChatAction[]) => actions.reduce(chatReducer, state);
const build = { path: "deck.pptx" };
const started: ChatAction = { type: "tool_started", tool_name: "BuildPresentation", arguments: build };
const finished: ChatAction = { type: "tool_result", tool_name: "BuildPresentation", arguments: build, result: "built", is_error: false };
const asked: HistoryEntry = { kind: "user", text: "Make a deck" };
const saved: HistoryEntry = { kind: "tool", tool_name: "BuildPresentation", arguments: build, result: "built", is_error: false };
const history = (...entries: HistoryEntry[]): ChatAction => ({ type: "history", entries, has_older: false });
const waits = (tool_name: string, args: Record<string, unknown>): ChatAction => ({
  type: "approval_required", id: "a1", tool_name, arguments: args, before_preview: null, after_preview: null, reviewer_note: null, asked_because: "approval_mode", allow_similar: null,
});
/** Conversation A opened while its turn runs, before its history came. */
const opened = (): ChatState => run({ ...initialChatState, turnInFlight: true }, { type: "local_connection_reset" });
const rows = (state: ChatState) => state.items.map((item) => (item.kind === "tool" ? `${item.toolName}:${item.result ?? "running"}` : item.kind === "agent" || item.kind === "user" ? item.text : item.kind));
const tool = (state: ChatState) => state.items.find((item): item is Extract<LogItem, { kind: "tool" }> => item.kind === "tool")!;

// Bug 61: a history read before a call started arrived after the call's row and removed it.
describe("a history that arrives after the running turn's events", () => {
  it("keeps the running call's row, and that row gets the call's result", () => {
    const before = run(opened(), started);
    const loaded = run(before, history(asked));
    expect(rows(loaded)).toEqual(["Make a deck", "BuildPresentation:running"]);
    expect(tool(loaded).id).toBe(tool(before).id);
    const done = run(loaded, finished);
    expect(rows(done)).toEqual(["Make a deck", "BuildPresentation:built"]);
    expect(tool(done).id).toBe(tool(before).id);
  });

  it("keeps a call that finished after the history was read, and shows one the history holds once", () => {
    const live = run(opened(), started, finished);
    expect(rows(run(live, history(asked)))).toEqual(["Make a deck", "BuildPresentation:built"]);
    expect(rows(run(live, history(asked, saved)))).toEqual(["Make a deck", "BuildPresentation:built"]);
    // The same call in an earlier turn is not this one.
    expect(rows(run(live, history(asked, saved, { kind: "user", text: "Again" })))).toEqual(["Make a deck", "BuildPresentation:built", "Again", "BuildPresentation:built"]);
  });

  it("keeps the reply being written, and shows a saved one once", () => {
    const writing = run(opened(), { type: "agent_delta", text: "Here is" });
    expect(rows(run(writing, history(asked), { type: "agent_delta", text: " the deck" }))).toEqual(["Make a deck", "Here is the deck"]);
    const replied = run(writing, { type: "agent_message", text: "Here is the deck" });
    expect(rows(run(replied, history(asked)))).toEqual(["Make a deck", "Here is the deck"]);
    expect(rows(run(replied, history(asked, { kind: "agent", text: "Here is the deck" })))).toEqual(["Make a deck", "Here is the deck"]);
  });

  it("shows a reply once when it was saved before the event that ends it", () => {
    const writing = run(opened(), { type: "agent_delta", text: "is the deck" });
    const loaded = run(writing, history(asked, { kind: "agent", text: "Here is the deck" }));
    expect(rows(loaded)).toEqual(["Make a deck", "Here is the deck"]);
    const ended = run(loaded, { type: "agent_message", text: "Here is the deck" });
    expect(rows(ended)).toEqual(["Make a deck", "Here is the deck"]);
    expect(ended.items[1]).toMatchObject({ streaming: false });
  });

  it("keeps an earlier call's result when the same call runs again", () => {
    const loaded = run(opened(), started, history(asked, saved));
    expect(rows(loaded)).toEqual(["Make a deck", "BuildPresentation:built", "BuildPresentation:running"]);
    expect(rows(run(loaded, { ...finished, result: "built again" } as ChatAction))).toEqual(["Make a deck", "BuildPresentation:built", "BuildPresentation:built again"]);
    const both = run(opened(), started, { ...finished, result: "built again" } as ChatAction, history(asked, saved));
    expect(rows(both)).toEqual(["Make a deck", "BuildPresentation:built", "BuildPresentation:built again"]);
  });

  it("shows a call once when it was saved before its result event", () => {
    const loaded = run(opened(), started, history(asked, saved));
    expect(rows(run(loaded, finished))).toEqual(["Make a deck", "BuildPresentation:built"]);
  });

  it("shows a plan answered in another tab as its card only", () => {
    const plan = { tool_name: "ExitPlanMode", arguments: { plan: "1. Draft" }, result: "Approved", is_error: false };
    const loaded = run(opened(), { type: "tool_result", ...plan }, history(asked, { kind: "tool", ...plan }));
    expect(loaded.items.map((item) => item.kind)).toEqual(["user", "plan"]);
  });

  it("drops what the connection before it showed, and an approval the server sends again", () => {
    const old = run(opened(), history(asked), started);
    const back = run(old, { type: "local_connection_reset" }, waits("Write", {}), history(asked, saved));
    expect(rows(back)).toEqual(["Make a deck", "BuildPresentation:built"]);
  });

  it("keeps an approved call that is still running", () => {
    const approved = run(opened(), waits("BuildPresentation", build), { type: "local_approval_resolved", id: "a1", approved: true });
    const done = run(approved, history(asked), finished);
    expect(done.items.map((item) => item.kind)).toEqual(["user", "approval"]);
    expect(done.items[1]).toMatchObject({ status: "approved", result: "built" });
  });

  it("keeps no running row once the turn is over, and nothing of another conversation", () => {
    const stopped = { ...run(opened(), started), turnInFlight: false };
    expect(rows(run(stopped, history(asked)))).toEqual(["Make a deck"]);
    const other = run(opened(), started, { type: "local_switch_thread" }, history({ kind: "user", text: "B" }));
    expect(rows(other)).toEqual(["B"]);
  });

  it("replaces everything when the server replays a conversation that is already loaded", () => {
    const loaded = run(opened(), history(asked), started);
    expect(rows(run(loaded, history(asked, saved)))).toEqual(["Make a deck", "BuildPresentation:built"]);
  });
});

describe("persisted identity on this connection", () => {
  const replay: ChatAction = {
    type: "history", view_id: "current", has_older: true,
    entries: [{ kind: "user", text: "repeat", message_id: "first" }, { kind: "agent", text: "ok" }],
    older_entries: [{ kind: "user", text: "repeat" }],
  };
  const pending = run(initialChatState, replay, { type: "local_user_message", text: "repeat", instant: false, requestId: "send" });
  const ack = { type: "message_saved", request_id: "send", view_id: "current", message_id: "second" } as const;

  it("rejects stale, ambiguous, replayed or unmatched receipts and preserves render keys", () => {
    for (const invalid of [{ ...ack, message_id: "first" }, { ...ack, view_id: "expired" }, { ...ack, request_id: "other" }]) {
      expect(run(pending, invalid)).toBe(pending);
    }
    const saved = run(pending, ack);
    expect(saved.items.at(-1)).toMatchObject({ messageId: "second", id: pending.items.at(-1)?.id });
    expect(run(saved, ack)).toBe(saved);
    const stale = run(pending, { type: "local_connection_reset" });
    expect(run(stale, ack)).toBe(stale);
    expect(run(stale, { ...replay, view_id: "new" }, ack).items).toHaveLength(2);
  });

  it("uses the current identity even when local ordinal hints are stale", () => {
    const saved = run(pending, ack);
    const edit = { type: "local_edit_message", messageId: "second", viewId: "current", turnIndex: 0, requestId: "edit", text: "changed" } as const;
    const edited = run(saved, edit);
    expect(edited.items.slice(0, 2)).toEqual(saved.items.slice(0, 2));
    expect(edited.items[2]).toMatchObject({ text: "changed", turnIndex: 1, requestId: "edit" });
    expect(edited.olderItems).toBe(saved.olderItems);
    expect(run(saved, { ...edit, viewId: "old" })).toBe(saved);
    expect(run(saved, { ...edit, messageId: "missing" })).toBe(saved);
    expect(run(saved, { type: "local_rewind_message", turnIndex: 0 })).toBe(saved);
    const fresh = run(edited, { ...ack, request_id: "edit", message_id: "replacement" });
    const undo = { type: "local_rewind_message", messageId: "replacement", viewId: "current", turnIndex: 0 } as const;
    expect(run(fresh, undo).items).toEqual(saved.items.slice(0, 2));
    expect(run(fresh, { ...undo, messageId: "second" })).toBe(fresh);
  });
});

it("prepends active rows once, retaining their saved IDs and the displayed row", () => {
  const page = run(initialChatState, { type: "history", view_id: "view", has_older: true, page_cursor: "a",
    entries: [{ kind: "user", text: "same", message_id: "last" }] });
  const batch: ChatAction = { type: "older_messages", page_cursor: "a", next_cursor: "b", has_more: true,
    entries: [{ kind: "user", text: "same", message_id: "first" }] };
  const loaded = run(page, { type: "local_request_older_messages" }, batch);
  expect(loaded.items).toMatchObject([{ turnIndex: 0, messageId: "first" }, { turnIndex: 1, messageId: "last", id: page.items[0].id }]);
  expect(loaded.olderItems).toEqual([]);
  expect(run(loaded, batch)).toBe(loaded);
  expect(loaded.pageCursor).toBe("b");
  const fresh = run(loaded, { type: "local_connection_reset" });
  expect(fresh.pageCursor).toBeUndefined();
  expect(run(fresh, { ...batch, page_cursor: "b" })).toBe(fresh);
  const done = run(loaded, { type: "older_messages", page_cursor: "b", has_more: false,
    entries: [{ kind: "user", message_id: "start", text: "before" }] });
  expect(done.pageCursor).toBeUndefined();
  expect(done.olderStatus).toBe("no_more");
  expect(run(done, { type: "local_rewind_message", messageId: "first", viewId: "view", turnIndex: 1 }).items)
    .toMatchObject([{ messageId: "start", turnIndex: 0 }]);
});
