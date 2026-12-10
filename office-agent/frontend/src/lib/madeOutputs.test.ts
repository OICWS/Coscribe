import { describe, expect, it } from "vitest";
import type { ActivityFile } from "../types/session";
import { changedWhen, closeKey, externalType, folderOf, madeOutputs, sentPaths, titleOf } from "./madeOutputs";

const file = (path: string, extra: Partial<ActivityFile> = {}): ActivityFile => ({
  path,
  name: path.split(/[\\/]/).pop() ?? path,
  exists: true,
  openable: true,
  modified_at: "2026-11-11T06:00:00Z",
  action: "created",
  ...extra,
});

describe("madeOutputs", () => {
  it("sorts the conversation's files into what opens in a panel, pictures and files of other programs", () => {
    const made = madeOutputs([file("deck.pptx"), file("chart.png"), file("sales.xlsx"), file("plan.md"), file("run.py")], new Set(["plan.md"]));
    expect(made.map((m) => m.kind)).toEqual(["artifact", "images", "external", "artifact"]);
    expect(made[0]).toMatchObject({ kind: "artifact", artifact: "slides" });
    expect(made[2]).toMatchObject({ kind: "external", type: "Excel" });
    expect(made[3]).toMatchObject({ kind: "artifact", artifact: "docs" });
  });

  it("leaves out a Markdown file the server didn't read as a Doc", () => {
    expect(madeOutputs([file("notes.md")], new Set())).toEqual([]);
  });

  it("puts every picture in one notice, where the newest one was", () => {
    const made = madeOutputs([file("a.pptx"), file("one.png"), file("b.pdf"), file("two.jpg")], new Set());
    expect(made.map((m) => m.kind)).toEqual(["artifact", "images", "external"]);
    expect(made[1]).toMatchObject({ files: [{ path: "one.png" }, { path: "two.jpg" }] });
  });

  it("keeps standalone SVG notices but omits the SVGs used to build a presentation", () => {
    const made = madeOutputs([file("slides/01.svg", { presentation_source: true }), file("slides/logo.svg")], new Set());
    expect(made).toMatchObject([{ kind: "images", files: [{ path: "slides/logo.svg" }] }]);
  });

  it("counts a design's pages as the one design", () => {
    const made = madeOutputs([file("site.design/home.html"), file("site.design/about.html")], new Set());
    expect(made).toHaveLength(1);
    expect(made[0]).toMatchObject({ kind: "artifact", artifact: "design", file: { path: "site.design.json", name: "site.design.json" } });
  });

  it("leaves out a gone file and one the computer can't open", () => {
    expect(madeOutputs([file("gone.pdf", { exists: false }), file("odd.csv", { openable: false })], new Set())).toEqual([]);
  });

  it("offers connector downloads even when they can only be downloaded or revealed", () => {
    const archive = file("downloads/archive.zip", { connector_download: true, openable: false });
    const gone = file("downloads/gone.zip", { connector_download: true, exists: false });
    expect(madeOutputs([archive, gone], new Set())).toEqual([{ kind: "external", type: "File", file: archive }]);
  });
});

describe("notice words", () => {
  it("names a file's program, folder and title", () => {
    expect(externalType("Q3.XLSX")).toBe("Excel");
    expect(externalType("notes.txt")).toBeNull();
    expect(folderOf("reports\\2026\\q3.pdf")).toBe("reports\\2026");
    expect(folderOf("q3.pdf")).toBe("");
    expect(titleOf("site.design.json")).toBe("site");
    expect(titleOf("Board update.pptx")).toBe("Board update");
  });

  it("says when a file changed", () => {
    const now = new Date("2026-11-11T06:05:00Z");
    expect(changedWhen("2026-11-11T06:00:00Z", now)).toBe("5m ago");
    expect(changedWhen(null, now)).toBe("");
  });

  it("brings a closed notice back once its file changes", () => {
    expect(closeKey("t", file("a.pdf"))).not.toBe(closeKey("t", file("a.pdf", { modified_at: "2026-11-11T07:00:00Z" })));
  });
});

describe("the files sent as results", () => {
  const tool = (result: unknown, extra: Record<string, unknown> = {}) => ({ kind: "tool", toolName: "SendUserFile", result, ...extra });

  it("reads them from SendUserFile's results, the latest call's first", () => {
    const items = [
      tool({ sent: [{ path: "draft.docx" }, { path: "data.csv" }] }),
      { kind: "agent" },
      tool(JSON.stringify({ sent: [{ path: "final.docx" }, { path: "data.csv" }], missing: [] })),
      tool({ sent: [{ path: "failed.pdf" }] }, { isError: true }),
      { kind: "tool", toolName: "Write", result: { sent: [{ path: "x.md" }] } },
      tool("not json"),
    ];
    expect(sentPaths(items)).toEqual(["final.docx", "data.csv", "draft.docx"]);
  });

  it("puts them first, in that order, marked as results, whatever their type", () => {
    const outputs = [file("draft.pptx"), file("chart.png"), file("notes.md", { openable: false }), file("final.pptx"), file("q3.png")];
    const made = madeOutputs(outputs, new Set(), ["final.pptx", "notes.md", "q3.png"]);
    expect(made).toEqual([
      { kind: "artifact", artifact: "slides", file: outputs[3], sent: true },
      { kind: "external", type: "File", file: outputs[2], sent: true },
      { kind: "images", files: [outputs[4]], sent: true },
      { kind: "artifact", artifact: "slides", file: outputs[0] },
      { kind: "images", files: [outputs[1]] },
    ]);
  });

  it("knows a sent file of another folder by its absolute path", () => {
    const report = file("q3.pdf", { absolute_path: "C:/Reports/q3.pdf" });
    const other = file("Reports/q3.pdf", { absolute_path: "D:/Other/Reports/q3.pdf" });
    expect(madeOutputs([other, report], new Set(), ["C:/Reports/q3.pdf"])[0]).toMatchObject({ file: report, sent: true });
  });

  it("finds a file sent untouched among what the conversation read, and only a sent one", () => {
    const signed = file("signed.pdf", { action: "read" });
    const source = file("notes.docx", { action: "read" });
    const made = file("summary.docx");
    expect(madeOutputs([made], new Set(), ["signed.pdf"], [source, signed])).toEqual([
      { kind: "external", type: "PDF", file: signed, sent: true },
      { kind: "external", type: "Word", file: made },
    ]);
    expect(madeOutputs([made], new Set(), ["summary.docx"], [file("summary.docx", { action: "read" })])).toHaveLength(1);
  });
});
