import { expect, it } from "vitest";
import type { StateEvent } from "../types/wire";
import { chatReducer, initialChatState } from "./reducer";

const fallback: StateEvent = {
  type: "state", model: "m", context_window: 1000, enabled_skills: [],
  connector_tools: [],
  effort: "medium", effort_runs_as: null, effort_levels: null,
  plan_mode: false, accept_edits: false, auto_mode: false,
  bypass_mode: false, allow_bypass_mode: false,
  workspace_root: "/default", workspace_explicit: false, folders: [], environment: "default",
};
const chosen = { ...fallback, workspace_root: "/project", workspace_explicit: true, folders: ["/project"] };
const connected = chatReducer(initialChatState, fallback);
const empty = chatReducer(connected, { type: "history", entries: [], has_older: false });

it.each(["default", "env_1"])("keeps the welcome screen on first selection in %s", (environment) => {
  const selected = chatReducer(empty, { ...chosen, environment });
  expect(selected).toMatchObject({
    workspaceRoot: "/project", workspaceExplicit: true, folders: ["/project"], environment, items: [],
  });
});

it("announces switching away from a chosen folder even before the first message", () => {
  const selected = chatReducer(empty, chosen);
  expect(chatReducer(selected, fallback).items).toMatchObject([
    { kind: "system", text: "Working folder changed to /default" },
  ]);
});

it("announces a change after a turn on the default folder but stays quiet on reconnect", () => {
  const chat = chatReducer(connected, {
    type: "history", has_older: false,
    entries: [{ kind: "user", text: "question" }, { kind: "agent", text: "answer" }],
  });
  expect(chatReducer(chat, chosen).items).toEqual([
    ...chat.items, expect.objectContaining({ kind: "system", text: "Working folder changed to /project" }),
  ]);
  const reconnecting = chatReducer(chat, { type: "local_connection_reset" });
  expect(chatReducer(reconnecting, chosen).items).toEqual(chat.items);
});

it.each(["/project", "/project/"])("announces applying %s to the same empty workspace", (folder) => {
  const pending = chatReducer(empty, {
    ...fallback, environment: "env_1",
    workspace_update: { saved: "v2", applied: "v1", folder, changes: "name, folders" },
  });
  const applied = chatReducer(pending, { ...chosen, environment: "env_1", workspace_update: null });
  expect(applied.items).toEqual([
    expect.objectContaining({ kind: "system", text: "Working folder changed to /project" }),
  ]);
  expect(applied.workspaceUpdate).toBeNull();
  const stillPending = chatReducer(pending, {
    ...chosen, environment: "env_1", workspace_update: pending.workspaceUpdate,
  });
  expect(stillPending.items).toEqual([]);
  const other = chatReducer(pending, { ...chosen, environment: "env_2" });
  expect(other.items).toEqual([]);
});
