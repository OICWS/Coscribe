import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it } from "vitest";
import { setLocale } from "../../lib/i18n";
import { changeLabel, changePlace, compareList, readCompareReport } from "./compareReport";
import { ToolCardBody } from "./ToolCardBody";
import { ViewFile } from "./contexts";
import { cardBlock } from "./toolCard";

afterEach(() => setLocale("en"));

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

  it.each([
    ["en", "1 changed", "Slide 1", "The text not shown also contains differences."],
    ["zh-CN", "修改 1 项", "第 1 张幻灯片", "未显示的文字中还有差异。"],
  ] as const)("shows the omitted text difference in %s without adding a change", (lang, count, slide, notice) => {
    setLocale(lang);
    const long = (word: string) => (`START ${word} ${"same middle ".repeat(30)} ${word} END`).slice(0, 199) + "…";
    const render = (before: string, after: string, omitted: boolean) => {
      const result = {
        before: "v1.pptx", after: "v2.pptx", added: 0, removed: 0, changed: 1,
        changes: [{ change: "changed", where: { slide: 1 }, before, after, ...(omitted ? { not_shown: "the two differ further on too" } : {}) }],
      };
      const block = cardBlock({ id: "compare", kind: "tool", toolName: "CompareDocuments", arguments: {}, result }, "t1");
      expect(block?.kind).toBe("list");
      if (block?.kind !== "list") throw new Error("expected a comparison list");
      expect(block.before).toEqual([{ text: count, tone: "muted" }]);
      expect(block.rows).toHaveLength(1);
      expect(block.rows[0].open).toEqual({ path: "v2.pptx", place: { slide: 1 } });
      expect(block.after).toEqual([]);
      const html = renderToStaticMarkup(<ViewFile.Provider value={() => true}><ToolCardBody block={block} /></ViewFile.Provider>);
      expect(html).toContain(`>${slide}</button>`);
      expect(html).toContain(before);
      expect(html).toContain(after);
      return { html, lines: block.rows[0].lines };
    };
    const short = render("Budget 1,140", "Budget 2,000", false);
    expect(short.html).not.toContain(notice);
    expect(short.lines).toHaveLength(2);
    const omitted = render(long("OLD"), long("NEW"), true);
    expect(omitted.html).toContain(notice);
    expect(omitted.lines).toEqual([{ text: long("OLD"), tone: "struck" }, { text: long("NEW") }, { text: notice, tone: "muted" }]);
  });

  it("says when the two files hold the same", () => {
    const same = readCompareReport({ before: "a.docx", after: "b.docx", added: 0, removed: 0, changed: 0, changes: [] })!;
    expect(renderToStaticMarkup(<ToolCardBody block={{ kind: "list", ...compareList(same) }} />)).toContain("No differences");
  });
});
