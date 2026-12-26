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
