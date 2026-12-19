// @vitest-environment jsdom

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { ToolRunGroup } from "../../lib/transcriptGrouping";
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
  const html = renderToStaticMarkup(
    <ToolRunGroupView group={group} live={live} onApprove={() => {}} onPptxShapePicked={() => {}} />,
  );
  const doc = new DOMParser().parseFromString(html, "text/html");
  return doc.querySelector('button[aria-expanded="false"]')?.textContent;
}

describe("collapsed tool titles", () => {
  const calls = ["RunPageScript", "PressKey", "WaitForPage"];

  it("keeps raw identifiers in either order", () => {
    expect.soft(collapsedTitle(calls)).toBe("RunPageScript, PressKey, WaitForPage");
    expect.soft(collapsedTitle([...calls].reverse())).toBe("WaitForPage, PressKey, RunPageScript");
  });

  it("keeps the identifier of the running call after completed actions", () => {
    expect(collapsedTitle(calls, true)).toBe("RunPageScript, PressKey, WaitForPage");
  });

  it("still lowercases Read when it starts an action phrase", () => {
    expect(collapsedTitle(["RunPython", "Read"])).toBe("Ran a command, read a file");
  });
});
