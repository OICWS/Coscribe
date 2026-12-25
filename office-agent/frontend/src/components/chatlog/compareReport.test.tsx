import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { changeLabel, changePlace, compareList, readCompareReport } from "./compareReport";
import { ToolCardBody } from "./ToolCardBody";
import { ViewFile } from "./contexts";

const deck = readCompareReport(
  JSON.stringify({
    before: "v1.pptx",
    after: "v2.pptx",
    added: 1,
    removed: 1,
    changed: 1,
    changes: [
      { change: "changed", where: { slide: 2 }, before: "Revenue 10", after: "Revenue 12" },
      { change: "added", where: { slide: 3 }, after: "New slide" },
      { change: "removed", where: { slide: 5 }, before: "Old slide" },
      { change: "moved", where: { slide: 1 } },
    ],
    changes_not_listed: 4,
  }),
)!;

describe("CompareDocuments' changes in the chat", () => {
  it("reads the counts and the changes, and drops an entry of an unknown kind", () => {
    expect(deck.changes.map((item) => item.change)).toEqual(["changed", "added", "removed"]);
    expect(deck.notListed).toBe(4);
    expect(readCompareReport("No such file: a.docx")).toBeNull();
    expect(readCompareReport({ path: "a.docx", findings: [] })).toBeNull();
  });

  it("opens a removed item in the earlier file and every other in the later one", () => {
    expect(changePlace(deck, deck.changes[0])).toEqual({ path: "v2.pptx", place: { slide: 2 } });
    expect(changePlace(deck, deck.changes[2])).toEqual({ path: "v1.pptx", place: { slide: 5 } });
    const book = readCompareReport({ before: "a.xlsx", after: "b.xlsx", changes: [{ change: "changed", where: { sheet: "Data", cell: "B4" } }] })!;
    expect(changePlace(book, book.changes[0])).toEqual({ path: "b.xlsx", place: { sheet: "Data", cell: "B4" } });
  });

  it("names a Word place in words but opens none", () => {
    expect(changeLabel({ paragraph: 4 })).toBe("Paragraph 4");
    expect(changeLabel({ table: 1, row: 3 })).toBe("Table 1, row 3");
    expect(changeLabel({ sheet: "Q2" })).toBe("Sheet Q2");
    expect(changeLabel({ sheet: "Q2", cell: "C7" })).toBe("Q2!C7");
    const doc = readCompareReport({ before: "a.docx", after: "b.docx", changes: [{ change: "added", where: { paragraph: 4 }, after: "x" }] })!;
    expect(changePlace(doc, doc.changes[0])).toBeNull();
  });

  it("makes a slide a button, strikes the old text of a change, and counts the rest", () => {
    const html = renderToStaticMarkup(
      <ViewFile.Provider value={() => true}>
        <ToolCardBody block={{ kind: "list", ...compareList(deck) }} />
      </ViewFile.Provider>,
    );
    expect(html).toContain("1 changed, 1 added, 1 removed");
    expect(html).toMatch(/<button[^>]*>Slide 2<\/button>/);
    expect(html).toMatch(/line-through">Revenue 10<\/p>/);
    expect(html).not.toMatch(/line-through">Old slide/);
    expect(html).toContain("4 more not listed.");
  });

  it("says when the two files hold the same", () => {
    const same = readCompareReport({ before: "a.docx", after: "b.docx", added: 0, removed: 0, changed: 0, changes: [] })!;
    expect(renderToStaticMarkup(<ToolCardBody block={{ kind: "list", ...compareList(same) }} />)).toContain("No differences");
  });
});
