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

it.each(["RunNode", "RunPython"])("refreshes only the decks reported by %s", toolName => {
  const built = { ...build, id: "first", result: "built" };
  const script = { toolName, id: "fix", arguments: {}, result: JSON.stringify({ files_written: ["./DECK.pptx", "other.pptx"] }) };
  expect(liveDeck([built, script], "deck.pptx")?.revision).toBe("fix");
  expect(previewPaths([built, script])).toEqual(["deck.pptx"]);
  expect(liveDeck([built, { ...script, result: { files_written: ["other.pptx"] } }], "deck.pptx")?.revision).toBe("first");
});

it("tracks successful moves and drops deleted decks without losing failed or pending operations", () => {
  const built = { ...build, result: "built" };
  const move = { toolName: "MoveFile", arguments: { source: "deck.pptx", destination: "slides/new.pptx" }, result: "ok" };
  const remove = { toolName: "DeleteFile", arguments: { path: "slides/new.pptx" }, result: "ok" };
  expect(previewPaths([built, { ...move, isError: true }])).toEqual(["deck.pptx"]);
  expect(previewPaths([built, move])).toEqual(["slides/new.pptx"]);
  expect(previewPaths([built, move, { ...remove, result: undefined }])).toEqual(["slides/new.pptx"]);
  expect(previewPaths([built, move, remove])).toEqual([]);
  expect(previewPaths([built, { ...remove, arguments: { path: "deck.pptx" } }])).toEqual([]);
});

it.each(["MoveFile", "CopyFile"])("refreshes a generated destination overwritten by %s", toolName => {
  const built = { ...build, id: "first", result: "built" };
  const replace = { toolName, id: "replace", arguments: { source: "other.pptx", destination: "./DECK.pptx", overwrite: true } };
  expect(liveDeck([built, replace], "deck.pptx")?.writing).toBe(true);
  expect(liveDeck([built, { ...replace, result: "ok" }], "deck.pptx")?.revision).toBe("replace");
  expect(liveDeck([built, { ...replace, isError: true, result: "failed" }], "deck.pptx")?.revision).toBe("first");
});
