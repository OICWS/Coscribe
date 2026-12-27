import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { checkList, readCheckReport } from "./findingsReport";
import { ToolCardBody } from "./ToolCardBody";
import { ViewFile } from "./contexts";

const report = readCheckReport({
  path: "book.xlsx",
  checked: ["package", "cells"],
  not_checked: { layout: "no office program is installed" },
  findings: [
    { severity: "error", where: { sheet: "Data", cell: "B4" }, problem: "the formula shows #DIV/0!", evidence: "=A4/0" },
    { severity: "warning", where: { part: "formulas" }, problem: "some formulas were not computed" },
  ],
})!;

describe("CheckDocument's findings in the chat", () => {
  it("makes a place a button that opens the file there, and a part plain text", () => {
    const html = renderToStaticMarkup(
      <ViewFile.Provider value={() => true}>
        <ToolCardBody block={{ kind: "list", ...checkList(report) }} />
      </ViewFile.Provider>,
    );
    expect(html).toMatch(/<button[^>]*>Data!B4<\/button>/);
    expect(html).toMatch(/<span class="mr-1\.5 font-medium">Formulas<\/span>/);
    // The names of the checks that ran are the checker's own, not words for a reader.
    expect(html).toContain(">2 findings, 1 to fix</p>");
  });

  it("lists a check that did not run, so it never reads as a pass", () => {
    const html = renderToStaticMarkup(<ToolCardBody block={{ kind: "list", ...checkList(report) }} />);
    expect(html).toContain("Not checked: layout, because no office program is installed");
    expect(html).not.toContain("<button");
  });

  it("shows a review's summary, and opens no place in a review that named no file", () => {
    const review = readCheckReport({
      path: "",
      checked: ["the summary"],
      findings: [{ severity: "error", where: { slide: 2 }, problem: "the title is cut off" }],
      summary: "One problem.",
    })!;
    const html = renderToStaticMarkup(
      <ViewFile.Provider value={() => true}>
        <ToolCardBody block={{ kind: "list", ...checkList(review) }} />
      </ViewFile.Provider>,
    );
    expect(html).toContain(">One problem.</p>");
    expect(html).toMatch(/<span class="mr-1\.5 font-medium">Slide 2<\/span>/);
  });
});
