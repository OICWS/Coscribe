import { describe, expect, it } from "vitest";
import { attachedFilesNote, fileCards, splitAttachedFiles } from "./attachments";

describe("fileCards", () => {
  const files = ["report.pdf", ".coscribe/uploads/screenshots/screenshot-2026-11-18-142530.png", ".coscribe/uploads/images/photo.jpg", ".coscribe/uploads/documents/notes.txt"];

  it("leaves out the saved pictures of a message that shows its pictures", () => {
    expect(fileCards(files, ["data:image/png;base64,AA"])).toEqual(["report.pdf", ".coscribe/uploads/documents/notes.txt"]);
  });

  it("keeps every file of a message with no pictures", () => {
    expect(fileCards(files, [])).toEqual(files);
  });
});

describe("the note that names a message's files", () => {
  it("gives back the names it was given, commas and brackets included", () => {
    // The server writes and reads the same text (tests/test_runtime_lg_messages.py).
    expect(attachedFilesNote(["Budget, final.txt", "预算.txt"])).toBe('(Attached files, now in the workspace: ["Budget, final.txt","预算.txt"])');
    for (const files of [["Budget, final.txt"], ["[draft] a.txt", "b.txt"], ["a.txt", "b.txt"]]) {
      expect(splitAttachedFiles(`hi\n\n${attachedFilesNote(files)}`)).toEqual({ text: "hi", files });
    }
    const old = "(Attached files, now in the workspace: [draft] a.txt, b.txt)";
    expect(splitAttachedFiles(old).files).toEqual(["[draft] a.txt", "b.txt"]);
  });
});
