import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ViewFile } from "./contexts";
import { grepList, matchLabel, matchPlace, readGrepReport } from "./grepReport";
import { ToolCardBody } from "./ToolCardBody";

const report = readGrepReport(
  JSON.stringify({
    matches: [
      { path: "deals/terms.docx", paragraph: 4, text: "renewal after 12 months", before: ["x"] },
      { path: "deals/terms.docx", table: 1, row: 2, column: 3, text: "renewal fee" },
      { path: "q3.xlsx", sheet: "Data", cell: "B4", text: "Renewal" },
      { path: "pitch.pptx", slide: 3, text: "Renewals up" },
      { path: "report.pdf", page: 6, text: "renewal rate" },
      { path: "notes.md", line: 12, text: "- renewal" },
      { text: "no path" },
    ],
    truncated: true,
    files_searched: 9,
    not_searched: "old/ and the files after it",
    skipped: ["big.pdf", "locked.xlsx"],
  }),
)!;

describe("Grep's matches in the chat", () => {
  it("groups the matches by file and keeps what was left out", () => {
    expect(report.files.map((file) => [file.path, file.matches.length])).toEqual([
      ["deals/terms.docx", 2],
      ["q3.xlsx", 1],
      ["pitch.pptx", 1],
      ["report.pdf", 1],
      ["notes.md", 1],
    ]);
    expect(report.files[0].matches[0]).toEqual({ where: { paragraph: 4 }, text: "renewal after 12 months" });
    expect(report).toMatchObject({ truncated: true, notSearched: "old/ and the files after it", skipped: 2 });
  });

  it("reads the files and counts modes, and nothing else", () => {
    expect(readGrepReport({ files: ["a.docx", "b.pdf"], truncated: false })!.files).toEqual([
      { path: "a.docx", matches: [] },
      { path: "b.pdf", matches: [] },
    ]);
    expect(readGrepReport({ counts: [{ path: "a.docx", count: 3 }] })!.files).toEqual([{ path: "a.docx", matches: [], count: 3 }]);
    expect(readGrepReport("No file or folder at 'x'.")).toBeNull();
    expect(readGrepReport({ results: [] })).toBeNull();
  });

  it("names each place and opens the ones a viewer can go to", () => {
    const places = report.files.flatMap((file) => file.matches.map((match) => [matchLabel(match.where), matchPlace(match.where, match.text)]));
    expect(places).toEqual([
      ["Paragraph 4", { text: "renewal after 12 months" }],
      ["Table 1, row 2", { text: "renewal fee" }],
      ["Data!B4", { sheet: "Data", cell: "B4" }],
      ["Slide 3", { slide: 3 }],
      ["Page 6", { page: 6 }],
      ["Line 12", undefined],
    ]);
    expect(matchLabel({ table: 2 })).toBe("Table 2");
    expect(matchLabel({})).toBe("Match");
    expect(matchPlace({ paragraph: 2 }, "  ")).toBeUndefined();
  });

  it("makes each file and place a button, with the counts and what was left out", () => {
    const html = renderToStaticMarkup(
      <ViewFile.Provider value={() => true}>
        <ToolCardBody block={{ kind: "list", ...grepList(report) }} />
      </ViewFile.Provider>,
    );
    expect(html).toMatch(/<button[^>]*title="deals\/terms.docx"[^>]*>terms.docx<\/button><span[^>]*>2 matches<\/span>/);
    expect(html).toMatch(/<button[^>]*>Slide 3<\/button><span[^>]*>Renewals up<\/span>/);
    expect(html).toContain("1 match<");
    expect(html).toContain("More matches than shown.");
    expect(html).toContain("Not searched: old/ and the files after it");
    expect(html).toContain("2 files could not be read.");
  });

  it("names the files that were searched only in part, with and without a match", () => {
    const html = (matches: object[], partly: unknown) =>
      renderToStaticMarkup(<ToolCardBody block={{ kind: "list", ...grepList(readGrepReport({ matches, partly_searched: partly })!) }} />);
    const hit = { path: "q3.xlsx", sheet: "Data", cell: "B4", text: "Renewal" };
    expect(html([], ["in/big.xlsx", 3, "long.pdf"])).toContain("No matches in the part that was searched<");
    expect(html([], ["in/big.xlsx", 3, "long.pdf"])).toContain("Only partly searched: big.xlsx, long.pdf<");
    expect(html([hit], ["q3.xlsx"])).toMatch(/1 match<.*Only partly searched: q3.xlsx</);
    for (const none of [undefined, [], "x"]) {
      expect(html([], none)).toContain("No matches<");
      expect(html([hit], none)).not.toContain("partly searched");
    }
  });

  it("says when nothing matched", () => {
    expect(renderToStaticMarkup(<ToolCardBody block={{ kind: "list", ...grepList({ files: [], truncated: false, skipped: 0 }) }} />)).toContain("No matches");
  });
});
