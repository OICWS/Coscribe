import { describe, expect, it } from "vitest";
import { placeOf, readCheckReport, whereLabel } from "./findingsReport";

const report = {
  path: "out/deck.pptx",
  checked: ["package", "slides"],
  not_checked: { layout: "no office program" },
  findings: [
    { severity: "error", where: { slide: 3 }, problem: "text runs off the slide", fix: "shorten it" },
    { severity: "warning", where: { part: "fonts" }, problem: "fonts another computer may not have", evidence: "Foo" },
    { where: { page: 2 } },
  ],
  findings_not_listed: 4,
};

describe("readCheckReport", () => {
  it("reads the tool's result, as JSON text or an object", () => {
    for (const result of [report, JSON.stringify(report)]) {
      const read = readCheckReport(result);
      expect(read?.path).toBe("out/deck.pptx");
      expect(read?.checked).toEqual(["package", "slides"]);
      expect(read?.notChecked).toEqual([["layout", "no office program"]]);
      expect(read?.notListed).toBe(4);
      expect(read?.summary).toBe("");
      // A finding without a problem is left out rather than shown empty.
      expect(read?.findings).toEqual([
        { severity: "error", where: { slide: 3 }, problem: "text runs off the slide", evidence: undefined, fix: "shorten it" },
        { severity: "warning", where: { part: "fonts" }, problem: "fonts another computer may not have", evidence: "Foo", fix: undefined },
      ]);
    }
  });

  it("reads a ReviewWork report's summary", () => {
    expect(readCheckReport({ path: "", checked: ["the summary"], findings: [], summary: "Correct." })?.summary).toBe("Correct.");
  });

  it("is null for an error's text or another tool's shape", () => {
    expect(readCheckReport("No such file: a.docx")).toBeNull();
    expect(readCheckReport({ path: "a.docx" })).toBeNull();
    expect(readCheckReport(undefined)).toBeNull();
  });
});

describe("placeOf and whereLabel", () => {
  it("opens a slide, a page or a cell, and nothing for a part of the file", () => {
    expect(placeOf({ slide: 3 })).toEqual({ slide: 3 });
    expect(placeOf({ page: 2 })).toEqual({ page: 2 });
    expect(placeOf({ sheet: "Summary", cell: "$b$4:D9" })).toEqual({ sheet: "Summary", cell: "B4" });
    expect(placeOf({ sheet: "Summary" })).toEqual({ sheet: "Summary" });
    expect(placeOf({ part: "fonts" })).toBeNull();
    expect(placeOf({ slide: 0 })).toBeNull();
  });

  it("names the place in words", () => {
    expect(whereLabel({ slide: 3 })).toBe("Slide 3");
    expect(whereLabel({ page: 2 })).toBe("Page 2");
    expect(whereLabel({ sheet: "Summary", cell: "B4" })).toBe("Summary!B4");
    expect(whereLabel({ sheet: "Summary" })).toBe("Summary");
    expect(whereLabel({ part: "tracked changes" })).toBe("Tracked changes");
    expect(whereLabel({})).toBe("File");
  });

  it("opens a range or an absolute reference at its first cell, and a sheet's name alone at the sheet", () => {
    expect(placeOf({ sheet: "S", cell: "A1:B2" })).toEqual({ sheet: "S", cell: "A1" });
    expect(placeOf({ sheet: "S", cell: "$C$12" })).toEqual({ sheet: "S", cell: "C12" });
    expect(placeOf({ sheet: "S", cell: "Sheet1" })).toEqual({ sheet: "S" });
    expect(placeOf({ sheet: "S", cell: "A0" })).toEqual({ sheet: "S" });
  });
});
