// @vitest-environment jsdom
import { renderToStaticMarkup } from "react-dom/server";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";
import { groupTurns } from "../../lib/transcriptGrouping";
import type { LogItem } from "../../state/reducer";
import * as docFile from "../../lib/docFile";
import * as rest from "../../lib/rest";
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

vi.mock("../../lib/useFollowEnd", () => ({ useFollowEnd: () => undefined }));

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
  it.each([
    ["EditSpreadsheet", "table.xlsx", "Sales!A1 value"],
    ["EditDocumentReview", "report.docx", "revision ins 10"],
  ])("shows only the last save of the delivered %s file", (tool, path, field) => {
    const handoff = call("SendUserFile", { paths: [path] }, { sent: [{ path }] });
    const receipt = { requested: [field], allowed_consequences: [], collateral: [] };
    const clean = call(tool, { path }, JSON.stringify({ path, receipt }));
    const other = call(tool, { path: `copy/${path}` }, { receipt: { ...receipt, requested: ["wrong"] } });
    const html = render([clean, other, call("CheckDocument", { path }, "ok"), handoff]);
    expect(html).toContain(`Saved · ${field}`);
    expect(html).not.toContain("wrong");
    expect(html).not.toContain("Not verified");

    const partial = call(tool, { path }, { path, receipt: { ...receipt, unverified: ["Layout"] } });
    const warning = render([clean, partial, handoff]);
    expect(warning).toContain(`Saved · ${field}`);
    expect(warning).toContain("Not verified · Layout");

    const script = call("RunNode", {}, { receipt: { outcome: "unverified", unverified: [path] } });
    const unchecked = render([clean, script, handoff]);
    expect(unchecked).toContain("Not verified");
    expect(unchecked).not.toContain("Saved ·");

    const pending = call("RunPython", { path }, { error: "Publication unknown", receipt: { outcome: "pending" } });
    const unknown = render([clean, pending, handoff]);
    expect(unknown).toContain("Save unconfirmed");
    expect(unknown).not.toContain("Saved ·");
    expect(unknown).not.toContain("Save refused");

    const refused = call("RunPython", { path }, { receipt: { ...receipt, outcome: "refused" } });
    const failure = render([clean, refused, handoff]);
    expect(failure).toContain("Save refused");
    expect(failure).not.toContain("Saved ·");
    expect(failure).not.toContain(field);
  });

  it("warns about new formula errors on saved Excel copies without claiming they were refused", () => {
    const path = "office-summary.xlsx";
    const handoff = call("SendUserFile", { paths: [path] }, { sent: [{ path }] });
    const saved = (field: string, newErrors: string[], unverified: string[] = []) => render([
      call("WriteCells", { path }, { path, receipt: { requested: [field], new_errors: newErrors, unverified } }),
      handoff,
    ]);
    const title = "Sheet!C1 value";
    expect(saved(title, [])).not.toContain("New formula error");
    expect(saved(title, ["Sheet!B1 #NAME?"])).toContain("New formula error · Sheet!B1 #NAME?");
    const precedent = saved("Sheet!A1 value", ["Sheet!B1 #DIV/0!"]);
    expect(precedent).toContain("Saved · Sheet!A1 value");
    expect(precedent).toContain("New formula error · Sheet!B1 #DIV/0!");
    expect(precedent).not.toContain("Save refused");
    const partial = saved(title, ["Sheet!B1 #NAME?"], ["Calculation coverage"]);
    expect(partial).toContain("New formula error · Sheet!B1 #NAME?");
    expect(partial).toContain("Not verified · Calculation coverage");
    const card = document.createElement("div");
    card.innerHTML = partial;
    const lines = [...card.querySelectorAll('[role="status"] > span')].map((span) => span.textContent);
    expect(lines).toEqual([`Saved · ${title}`, "New formula error · Sheet!B1 #NAME?", "Not verified · Calculation coverage"]);
  });

  it.each(["Edit", "MultiEdit"])("uses the last %s Word write, including a refusal without a result path", (tool) => {
    const path = "out/report.docx";
    const handoff = call("SendUserFile", { paths: [path] }, { sent: [{ path }] });
    const prior = call("WriteDocument", { path }, { path, receipt: { requested: ["old"] } });
    const edit = { old_text: "a", new_text: "b" };
    const args = { path: "out\\report.docx", ...(tool === "Edit" ? edit : { edits: [edit] }) };
    const saved = call(tool, args, { path, receipt: { requested: ["body paragraph 2"] } });
    expect(render([prior, saved, handoff])).toContain("Saved · body paragraph 2");
    const refused = { ...call(tool, args, "Version changed"), isError: true };
    const html = render([saved, refused, handoff]);
    expect(html).toContain("Save refused");
    expect(html).not.toContain("Saved ·");
  });

  it("keeps copy losses, formula errors and unverified fields separate on the delivered copy", () => {
    const path = "Rates.xlsx";
    const copy = "Rates (coscribe 2).xlsx";
    const receipt = {
      requested: ["cell Data!A1"], collateral: ["extension Data!validation"], new_errors: ["Data!B1 #DIV/0!"],
      unverified: ["Layout"], source_sha256: "1".repeat(64), output_sha256: "2".repeat(64),
    };
    const edit = call("WriteCells", { path }, JSON.stringify({
      path: copy, saved_as_copy: true, receipt, lost_in_copy: ["Data validation"],
      lost_if_saved_over_original: ["Data validation", "Sparklines"], retained_in_copy: ["Sparklines"],
    }));
    const delivered = (name: string) => render([edit, call("SendUserFile", { paths: [name] }, { sent: [{ path: name }] })]);
    for (const name of [path, "Rates (coscribe).xlsx"]) expect(delivered(name)).not.toContain('role="status"');
    const fragment = document.createElement("div");
    fragment.innerHTML = delivered(copy);
    const lines = Array.from(fragment.querySelectorAll('[role="status"] > span'), (span) => span.textContent);
    expect(lines).toEqual([
      "Saved a copy · cell Data!A1", "New formula error · Data!B1 #DIV/0!",
      "Not verified · Layout", "Missing from copy · Data validation",
    ]);
    expect(fragment.textContent).not.toContain("Save refused");
    expect(fragment.textContent).not.toContain("Sparklines");
  });

  it("attaches a guarded copy's receipt only to the returned workbook", () => {
    const path = "book.xlsx";
    const copy = "out/book.xlsx";
    const result = { path: copy, receipt: { requested: ["A1"], collateral: [], allowed_consequences: [] } };
    const edit = call("WriteCells", { path }, result);
    const deliver = (path: string) => call("SendUserFile", { paths: [path] }, { sent: [{ path }] });
    expect(render([edit, deliver(path)])).not.toContain("Saved ·");
    expect(render([edit, deliver(copy)])).toContain("Saved · A1");
  });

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

it("holds a click on a Markdown file until the server says whether it is a Doc", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const external = vi.spyOn(rest, "openThreadFile").mockResolvedValue(null);
  const answers: ((doc: boolean) => void)[] = [];
  const read = vi.spyOn(docFile, "getDoc").mockImplementation(
    () => new Promise((resolve, reject) => answers.push((doc) => (doc ? resolve({} as never) : reject(new Error("not a Doc"))))),
  );
  const view = vi.fn(() => true);
  try {
    for (const doc of [true, false]) {
      const path = doc ? "Gate receipt.md" : "notes.md";
      const host = document.createElement("div");
      const card = createRoot(host);
      await act(async () => card.render(
        <ViewFile.Provider value={view}><FileCards items={[call("SendUserFile", { paths: [path] }, { sent: [{ path }] })]} /></ViewFile.Provider>,
      ));
      act(() => host.querySelector("button")!.click());
      expect([view.mock.calls.length, external.mock.calls.length]).toEqual([doc ? 0 : 1, 0]);
      await act(async () => answers.pop()!(doc));
      expect([view.mock.calls.length, external.mock.calls.length]).toEqual([1, doc ? 0 : 1]);
      act(() => card.unmount());
    }
  } finally {
    external.mockRestore();
    read.mockRestore();
    vi.unstubAllGlobals();
  }
});

it("waits through copying, editing and checking before offering just the finished deck", async () => {
  const { TurnView } = await import("./TurnView");
  const { useOutputNotices } = await import("../outputNotices");
  const path = "census-resident-review.pptx";
  const checks = ["_check_tmp/trial.pdf", "_check_tmp/a.png", "_check_tmp/b.png"];
  const items: LogItem[] = [
    { kind: "user", id: "u", text: "Correct TX on slide 2 in a copy", turnIndex: 0 },
    call("RunPython", {}, { files_written: [path] }),
  ];
  const view = () => false;
  function Reply({ live }: { live: boolean }) {
    const { notices } = useOutputNotices("t", String(items.length), live, items, { view });
    return <ViewFile.Provider value={view}>
      <TurnView turn={groupTurns(items)[0]} live={live} onApprove={() => {}} onPptxShapePicked={() => {}} />
      <aside>{notices.map((notice) => notice.title)}</aside>
    </ViewFile.Provider>;
  }
  vi.useFakeTimers();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true }));
  const activity = vi.spyOn(rest, "getThreadActivity");
  const host = document.createElement("div");
  const root = createRoot(host);
  const draw = async (live: boolean, files: string[]) => {
    const outputs = files.map((name) => ({ path: name, name: name.split("/").pop()!, exists: true, openable: true, modified_at: null }));
    activity.mockResolvedValue({ outputs, references: [], tasks: [], tools: [], connectors: [], skills: [] });
    await act(async () => root.render(<Reply live={live} />));
    await act(async () => vi.advanceTimersByTimeAsync(500));
    return host.querySelectorAll<HTMLButtonElement>('button[title^="Open "]');
  };
  try {
    expect(await draw(true, [path])).toHaveLength(0);
    expect(host.querySelector("aside")?.textContent).toBe("");
    items.push(call("SetSpeakerNotes", { path, slide: 2 }, "ok"),
      { ...call("RunPython", {}, { files_written: checks }), id: "verify" });
    expect(await draw(true, [path, ...checks])).toHaveLength(0);
    expect(host.querySelector("aside")?.textContent).toBe("");
    items.push(call("CheckDocument", { path }, "ok"), call("SendUserFile", { paths: [path] }, { sent: [{ path }] }));
    expect(await draw(true, [path])).toHaveLength(0);
    items.push({ kind: "agent", id: "done", text: "Updated.", streaming: false });
    const cards = await draw(false, [path, ...checks]);
    expect(cards).toHaveLength(1);
    expect(cards[0].title).toBe(`Open ${path}`);
    expect(host.querySelector("aside")?.textContent).toBe("census-resident-review");
  } finally {
    act(() => root.unmount());
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});

async function renderTurn(node: React.ReactNode) {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false }));
  const host = document.createElement("div");
  const root = createRoot(host);
  try {
    await act(async () => root.render(node));
    return host.innerHTML;
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
}

it.each(["tool-only history", "Stop", "error", "final reply"])("keeps a completed file after %s", async (end) => {
  const { TurnView } = await import("./TurnView");
  const items: LogItem[] = [
    { kind: "user", id: "u", text: "Build a page", turnIndex: 0 },
    call("Write", { path: "page.html" }, "ok"),
  ];
  if (end === "Stop" || end === "final reply") {
    items.push({ kind: "agent", id: "a", text: end === "Stop" ? "[stopped]" : "Done", streaming: false });
  }
  if (end === "error") items.push({ ...call("CheckDocument", { path: "page.html" }, "failed"), isError: true });
  const html = await renderTurn(
    <ViewFile.Provider value={() => false}>
      <TurnView turn={groupTurns(items)[0]} onApprove={() => {}} onPptxShapePicked={() => {}} />
    </ViewFile.Provider>,
  );
  expect(html).toContain("Open page.html");
});

it("shows only the active build as a preview, even before its target exists", async () => {
  const { ChatLog } = await import("../ChatLog");
  const items: LogItem[] = [
    { kind: "user", id: "u", text: "Prepare slides", turnIndex: 0 },
    call("Write", { path: "pages/01-cover.svg" }, "ok"),
    call("RunPython", {}, { files_written: ["copy.pptx", "trial.pdf", "render.png"] }),
    call("BuildPresentation", { path: "deck.pptx", pages_dir: "pages" }, undefined),
  ];
  const html = await renderTurn(
    <ViewFile.Provider value={() => false}>
      <ChatLog items={items} turnInFlight olderItems={[]} olderStatus="none" onLoadOlder={() => {}}
        onApprove={() => {}} onPptxShapePicked={() => {}} onReviewTaskDraft={() => {}} onDismissTaskDraft={() => {}} />
    </ViewFile.Provider>,
  );
  expect(html).toContain("Open deck.pptx");
  expect(html).toContain("AI is working");
  expect(html).not.toContain('aria-label="Result"');
  for (const path of ["copy.pptx", "trial.pdf", "render.png"]) expect(html).not.toContain(`Open ${path}`);
});

it("restores settled output notices when history arrives before the turn lock clears", async () => {
  const { useOutputNotices } = await import("../outputNotices");
  const items: LogItem[] = [
    { kind: "user", id: "u", text: "Update the budget", turnIndex: 0 },
    { kind: "agent", id: "a", text: "OK", streaming: false },
  ];
  const files = ["budget.xlsx", "review.pptx"].map((name) => ({
    path: name, name, exists: true, openable: true, modified_at: "2026-12-18T00:00:00Z",
  }));
  function Notices({ history }: { history: LogItem[] }) {
    const { notices } = useOutputNotices("reload", "0:0", true, history, { view: () => false });
    return <aside>{notices.map((notice) => notice.title)}</aside>;
  }
  vi.useFakeTimers();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.spyOn(rest, "getThreadActivity").mockResolvedValue({
    outputs: files, closed_outputs: { "review.pptx": files[1].modified_at },
    references: [], tasks: [], tools: [], connectors: [], skills: [],
  });
  const host = document.createElement("div");
  const root = createRoot(host);
  try {
    await act(async () => root.render(<Notices history={[]} />));
    await act(async () => vi.advanceTimersByTimeAsync(500));
    expect(host.textContent).toBe("");
    await act(async () => root.render(<Notices history={items} />));
    await act(async () => vi.advanceTimersByTimeAsync(500));
    expect(host.textContent).toBe("budget.xlsx");
  } finally {
    act(() => root.unmount());
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});
