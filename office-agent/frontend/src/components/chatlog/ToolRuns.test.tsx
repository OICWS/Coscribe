// @vitest-environment jsdom

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { setLocale } from "../../lib/i18n";
import { groupToolRuns, type ToolRunGroup } from "../../lib/transcriptGrouping";
import { chatReducer, initialChatState, type ChatState } from "../../state/reducer";
import { ToolRunGroupView } from "./ToolRuns";

function collapsedTitle(names: string[], live = false) {
  const group: ToolRunGroup = {
    kind: "tool_run",
    id: "group",
    items: names.map((toolName, index) => ({
      kind: "tool",
      id: String(index),
      toolName,
      arguments: {},
      result: live && index === names.length - 1 ? undefined : "ok",
    })),
  };
  return renderGroup(group, live).querySelector('button[aria-expanded="false"]')?.textContent;
}

function renderGroup(group: ToolRunGroup, live: boolean) {
  const html = renderToStaticMarkup(
    <ToolRunGroupView group={group} live={live} onApprove={() => {}} onPptxShapePicked={() => {}} />,
  );
  return new DOMParser().parseFromString(html, "text/html").body;
}

describe("collapsed tool titles", () => {
  const calls = ["RunPageScript", "PressKey", "WaitForPage"];

  it("says what each call did, in either order", () => {
    expect.soft(collapsedTitle(calls)).toBe("Ran a script on the page, pressed a key, waited for the page");
    expect.soft(collapsedTitle([...calls].reverse())).toBe("Waited for the page, pressed a key, ran a script on the page");
  });

  it("says what the running call does after the finished ones", () => {
    expect(collapsedTitle(calls, true)).toBe("Ran a script on the page, pressed a key, waiting for the page");
  });

  it("says the same action once and counts the rest", () => {
    expect(collapsedTitle(["Click", "Click", "Click", "Scroll"])).toBe("Clicked on the page, scrolled the page, and 2 more actions");
  });

  it("still lowercases Read when it starts an action phrase", () => {
    expect(collapsedTitle(["RunPython", "Read"])).toBe("Ran a command, read a file");
  });
});

// A stopped call receives no tool_result. The history supplies the runtime's placeholder as a non-error.
const noResult = "Stopped before this tool finished -- it produced no result.";
const search = { tool_name: "Glob", arguments: { pattern: "*.pptx" } };

function titleOf(state: ChatState) {
  const group = groupToolRuns(state.items).find((entry) => entry.kind === "tool_run")!;
  return renderGroup(group, state.turnInFlight).textContent;
}

it.each([
  ["en", "Finding files matching *.pptx", "Outcome unknown · Find files matching *.pptx", "Found files matching *.pptx"],
  ["zh-CN", "正在查找匹配的文件：*.pptx", "结果未知 · 查找匹配的文件：*.pptx", "已查找匹配的文件：*.pptx"],
] as const)("never claims a stopped search finished, including on reopen (%s)", (locale, live, unknown, finished) => {
  const user = { kind: "user", text: "Find my presentations" } as const;
  const sent = chatReducer(initialChatState, { type: "local_user_message", text: user.text, instant: false });
  const started = chatReducer(sent, { type: "tool_started", ...search });
  const stopped = chatReducer(started, { type: "agent_message", text: "[stopped]" });
  const reopen = (result: string) => chatReducer(initialChatState, {
    type: "history", has_older: false, entries: [user, { kind: "tool", ...search, result, is_error: false }],
  });
  try {
    setLocale(locale);
    expect(titleOf(started)).toBe(live);
    expect.soft(titleOf(stopped)).toBe(unknown);
    expect.soft(titleOf(reopen(noResult))).toBe(unknown);
    expect(titleOf(reopen('{"files":["Q4.pptx"]}'))).toBe(finished);
  } finally {
    setLocale("en");
  }
});

it("keeps unknown outcomes out of completed counts and preserves failures", () => {
  const write = { kind: "tool", toolName: "Write", arguments: { path: "report.md" } } as const;
  const group: ToolRunGroup = { kind: "tool_run", id: "g", items: [
    { ...write, id: "1", arguments: { path: "done.md" }, result: "ok" },
    { ...write, id: "2", startedAt: 1 },
    { ...write, id: "3", result: noResult, isError: false },
  ] };
  expect(renderGroup(group, false).textContent).toBe("Wrote done.md, outcome unknown for 2 actions");
  const failed = { ...write, id: "4", result: noResult, isError: true };
  expect(renderGroup({ ...group, items: [failed] }, false).textContent).toBe("Failed to write report.md");
});

it("keeps approval decisions and real output separate from a missing result", () => {
  const edit = { kind: "approval", id: "edit", toolName: "EditSlideText", arguments: { path: "Q4.pptx" } } as const;
  const title = (item: ToolRunGroup["items"][number], live = false) =>
    renderGroup({ kind: "tool_run", id: "g", items: [item] }, live).textContent;
  expect(title({ ...edit, status: "approved" }, true)).toBe("Changing text in Q4.pptx");
  expect(title({ ...edit, status: "approved" })).toBe("Outcome unknown · Change text in Q4.pptx");
  expect(title({ ...edit, status: "denied" })).toBe("Not allowed to change text in Q4.pptx");
  const read = { kind: "tool", id: "read", toolName: "Read", arguments: { path: "note.txt" }, isError: false } as const;
  expect(title({ ...read, result: noResult, startedAt: 1 })).toBe("Read note.txt");
  expect(title({ ...read, result: "Example: " + noResult })).toBe("Read note.txt");
});
