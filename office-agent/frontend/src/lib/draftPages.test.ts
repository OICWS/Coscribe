import { describe, expect, it } from "vitest";
import { draftPages, liveDeck, previewPaths } from "./draftPages";

const write = (path: string, extra: Record<string, unknown> = {}) => ({ toolName: "Write", arguments: { path }, result: "ok", ...extra });
const build = { toolName: "BuildPresentation", arguments: { path: "deck.pptx", pages_dir: "pages" } };

describe("draftPages", () => {
  it("shows the active deck's pages in order, even if another folder was written later", () => {
    const calls = [write("pages/10-end.svg"), write("pages/01-cover.svg"), write("icons/star.svg"), build];
    expect(draftPages(calls, "deck.pptx").map((p) => p.path)).toEqual(["pages/01-cover.svg", "pages/10-end.svg"]);
    expect(draftPages(calls, "old.pptx")).toEqual([]);
    const byOldId = { ...build, toolName: "build_pptx_from_pages" };
    expect(draftPages([write("pages/01.svg"), byOldId], "deck.pptx").map((p) => p.path)).toEqual(["pages/01.svg"]);
  });

  it("ends the preview once that build has finished or been denied", () => {
    const page = write("pages/01.svg");
    expect(draftPages([page], "deck.pptx")).toEqual([]);
    expect(draftPages([page, build, { ...build, result: "ok" }], "deck.pptx")).toEqual([]);
    expect(draftPages([page, { ...build, status: "denied" }], "deck.pptx")).toEqual([]);
  });

  it("counts completed writes of the same page", () => {
    const read = { toolName: "Read", arguments: { path: "pages/01.svg" }, result: "<svg/>" };
    const calls = [write("pages/01.svg"), write("pages/01.svg"), read, write("pages/02.svg", { isError: true }), build];
    expect(draftPages(calls, "deck.pptx")).toEqual([{ path: "pages/01.svg", version: 2 }]);
  });
});

it("separates preview lifetime from file-specific editing and ends it at the turn boundary", () => {
  const deck = "deck.pptx";
  const first = { ...build, result: "built" };
  const edit = { toolName: "EditSlideText", arguments: { path: "./DECK.pptx" } };
  const reads = ["PreviewSlides", "CheckDocument", "ListShapes"].map(toolName => ({ toolName, arguments: { path: deck } }));
  expect(liveDeck([edit], deck)).toBeUndefined();
  expect(liveDeck([first, ...reads, { ...edit, status: "pending" }], deck)?.writing).toBe(false);
  expect(liveDeck([first, edit, ...reads], deck)?.writing).toBe(true);
  expect(previewPaths([first, ...reads, { ...first, isError: true }])).toEqual([deck]);
  expect(previewPaths([first, { kind: "user" }, edit])).toEqual([]);
  expect(previewPaths([{ ...first, isError: true }])).toEqual([]);
  expect(previewPaths([{ ...first, arguments: { ...first.arguments, template: "theme.pptx" } }])).toEqual([]);
});
