// @vitest-environment jsdom
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ViewFile } from "./contexts";
import type { ToolOrApprovalItem } from "./types";

// The cards' file menu reaches the panel modules, which read the window's media queries as they load.
window.matchMedia ??= (query) => ({
  matches: false,
  media: query,
  onchange: null,
  addListener() {},
  removeListener() {},
  addEventListener() {},
  removeEventListener() {},
  dispatchEvent: () => true,
});

const { FileCards } = await import("./FileCards");

const call = (toolName: string, args: Record<string, unknown>, result: unknown): ToolOrApprovalItem =>
  ({ kind: "tool", id: toolName, toolName, arguments: args, result, isError: false }) as ToolOrApprovalItem;

const render = (items: ToolOrApprovalItem[]) =>
  renderToStaticMarkup(
    <ViewFile.Provider value={() => false}>
      <FileCards items={items} />
    </ViewFile.Provider>,
  );

describe("the files at the end of a reply", () => {
  it("shows the files handed over as the result, in their order, in place of the ones it touched", () => {
    const html = render([
      call("Write", { path: "draft.html" }, "ok"),
      call("SendUserFile", { paths: ["out/report.pdf", "data.csv"] }, JSON.stringify({
        sent: [{ path: "out/report.pdf", name: "report.pdf", size: 9 }, { path: "data.csv", name: "data.csv", size: 4 }],
        missing: [],
      })),
    ]);
    expect(html).toContain(">Result</p>");
    expect(html).not.toContain("draft");
    expect(html.indexOf("Open report.pdf")).toBeLessThan(html.indexOf("Open data.csv"));
    expect(html).toContain("PDF · .pdf");
    expect(html).not.toContain("File options for");
  });

  it("gives a sent file no menu of its own: its panel or the notice above the message box has it", () => {
    const html = render([
      call("SendUserFile", { paths: ["memo.docx", "quotes.xlsx"] }, {
        sent: [{ path: "memo.docx", name: "memo.docx", size: 3 }, { path: "quotes.xlsx", name: "quotes.xlsx", size: 3 }],
        missing: [],
      }),
    ]);
    expect(html).toContain("Open memo.docx");
    expect(html).toContain("Open quotes.xlsx");
    expect(html).not.toContain("File options for");
  });

  it("keeps a sent file the app has no preview of, such as Markdown that is no Doc", () => {
    const html = render([
      call("SendUserFile", { paths: ["notes.md"] }, { sent: [{ path: "notes.md", name: "notes.md", size: 3 }], missing: [] }),
    ]);
    expect(html).toContain("Open notes.md");
    expect(html).toContain("Markdown · .md");
    expect(html).not.toContain("Document");
    expect(html).not.toContain("File options for");
  });

  it("keeps the files a turn made when it handed none over, or the handing over failed", () => {
    const failed = { ...call("SendUserFile", { paths: ["gone.pdf"] }, "No such file: gone.pdf"), isError: true } as ToolOrApprovalItem;
    const html = render([call("Write", { path: "page.html" }, "ok"), failed]);
    expect(html).toContain("Open page.html");
    expect(html).not.toContain("Result");
    expect(html).not.toContain("File options");
  });
});
