import { expect, it } from "vitest";
import type { LogItem } from "../state/reducer";
import type { ActivityFile } from "../types/session";
import { taskReferences, deliverables, deliveryEvidence, EMPTY_OUTPUTS } from "./taskDeliverables";

const file = (path: string, presentation_source = false): ActivityFile =>
  ({ path, name: path.split("/").pop()!, exists: true, openable: true, modified_at: null, presentation_source });
const user = (text: string): LogItem => ({ id: "u", kind: "user", text, turnIndex: 0 });
const handoff = (...paths: string[]): LogItem => ({
  id: "s", kind: "tool", toolName: "SendUserFile", arguments: { paths }, result: { sent: paths.map((path) => ({ path })) },
});
const sources = [...Array.from({ length: 30 }, (_, i) => file(`pages/${i}.svg`, true)), file("design.md"), file("build.py"), file("preview.png"), file("page.html", true)];
const names = (outputs: ActivityFile[], items: LogItem[], references: ActivityFile[] = []) =>
  deliverables({ outputs, references }, deliveryEvidence(items)).map((file) => file.path);

it("keeps all working files in Workspace while showing the deck once", () => {
  const request = user("Build a deck");
  expect(names(sources, [request])).toEqual([]);
  const outputs = [...sources, file("deck.pptx"), file("deck.pptx")];
  expect(names(outputs, [request, handoff("deck.pptx")])).toEqual(["deck.pptx"]);
  expect(outputs).toHaveLength(36);
});

it("shows the two delivered files, including an unchanged reference, even after reopening", () => {
  const pdf = { ...file("report.pdf"), absolute_path: "C:\\Work\\report.pdf" };
  const sent = handoff("deck.pptx", "c:/work/report.pdf");
  const files = [file("deck.pptx"), file("intermediate.xlsx")];
  expect(names(files, [sent], [pdf])).toEqual(["deck.pptx", "report.pdf"]);
  const reopened = { ...sent, result: JSON.stringify(sent.kind === "tool" && sent.result) };
  expect(names(files, [reopened], [pdf])).toEqual(["deck.pptx", "report.pdf"]);
});

it("includes specifically requested SVGs and Markdown without matching other working files", () => {
  const files = [file("icons/add.svg"), file("icons/help.svg"), file("Release notes.md"), file("notes.md"), ...sources];
  expect(names(files, [user('Export icons/add.svg, help.svg and "Release notes.md".')]))
    .toEqual(["icons/add.svg", "icons/help.svg", "Release notes.md"]);
  expect(names(files, [handoff("pages/0.svg"), user("Please include notes.md")])).toEqual(["notes.md", "pages/0.svg"]);
});

it("falls back to existing finished formats only without a successful handoff", () => {
  const finished = ["a.docx", "b.PPTX", "c.xlsx", "d.pdf", "e.html"];
  const files = [...sources, ...finished.map((name) => file(name)), { ...file("gone.pdf"), exists: false }];
  expect(names(files, [{ ...handoff("design.md"), isError: true } as LogItem])).toEqual(finished);
});

it("explains the empty state and where to find working files", () => {
  expect(names([], [])).toEqual([]);
  expect(EMPTY_OUTPUTS).toContain("Finished files");
  expect(EMPTY_OUTPUTS).toContain("Workspace");
});

it("preserves completed workflow step outputs when there is no chat history", () => {
  const outputs = [file("out.md"), file("table.csv"), file("chart.png")];
  const activity = { outputs, references: [file("input.md")] };
  for (const run_files of [null, []]) {
    expect(deliverables({ ...activity, run_files }, deliveryEvidence([]))).toEqual(outputs);
  }
  expect(deliverables(activity, deliveryEvidence([]))).toEqual([]);
});

it("matches an unquoted absolute Windows request only on the named drive", () => {
  const outputs = ["C", "D"].map((drive) => ({
    ...file("summary.md"), absolute_path: drive + ":\\Work\\summary.md",
  }));
  const items = [user("Create C:\\Work\\summary.md")];
  expect(deliverables({ outputs, references: [] }, deliveryEvidence(items))).toEqual([outputs[0]]);
});

it("hides only deck working reads, keeping inputs, requested and sent sources and the full history", () => {
  const tool = (toolName: string, path: string): LogItem => ({ id: path, kind: "tool", toolName, arguments: { path }, result: "ok" });
  const references = ["pages/1.svg", "design.md", "input.svg", "prior.md", "notes.md", "icons/1.svg", "draft.bin"].map(p => file(p));
  const items = [
    user("Please include notes.md"), tool("Read", "prior.md"),
    ...references.map(f => tool("Write", f.path)), tool("Read", "design.md"),
    tool("BuildPresentation", "deck.pptx"), handoff("icons/1.svg"),
  ];
  const activity = { references, attachments: [file("input.svg")], tasks: [], tools: [], connectors: [], skills: [], outputs: [] };
  expect(taskReferences(activity, deliveryEvidence(items)).map(f => f.path))
    .toEqual(["input.svg", "prior.md", "notes.md", "icons/1.svg"]);
  expect(activity.references).toHaveLength(7);
  expect(taskReferences(activity, deliveryEvidence([...items.slice(0, -2), user("new turn"), tool("BuildPresentation", "deck.pptx")]))).toEqual(references);
});

it.each([
  ["C:\\Work\\input.svg", "input.svg"], ["input.svg", "C:\\Work\\input.svg"],
])("keeps an input read as %s and rewritten as %s, and hides a page written then read the same way", (read, write) => {
  const tool = (toolName: string, path: string): LogItem => ({ id: toolName + path, kind: "tool", toolName, arguments: { path }, result: "ok" });
  const references = ["input.svg", "page.svg"].map((path) => ({ ...file(path), absolute_path: `C:\\Work\\${path}` }));
  const page = (path: string) => path.replace("input", "page");
  const items = [user("Make a deck"), tool("Read", read), tool("Write", write), tool("Write", page(write)), tool("Read", page(read)), tool("BuildPresentation", "deck.pptx")];
  const activity = { references, attachments: [], tasks: [], tools: [], connectors: [], skills: [], outputs: [] };
  expect(taskReferences(activity, deliveryEvidence(items)).map((f) => f.path)).toEqual(["input.svg"]);
});

it.each(["source_path", "template_path", "image_path", "audio_path"])("keeps an input a tool read as %s before a script rewrote it", (arg) => {
  const tool = (toolName: string, args: Record<string, unknown>, result: unknown = "ok"): LogItem => ({ id: toolName + JSON.stringify(args), kind: "tool", toolName, arguments: args, result });
  const items = [
    user("Make a deck"), tool("Inspect", { [arg]: "logo.png" }), tool("RunPython", {}, { files_written: ["logo.png", "chart.png"] }),
    tool("Inspect", { [arg]: "chart.png" }), tool("BuildPresentation", { path: "deck.pptx" }),
  ];
  const activity = { references: ["logo.png", "chart.png"].map((path) => file(path)), attachments: [], tasks: [], tools: [], connectors: [], skills: [], outputs: [] };
  expect(taskReferences(activity, deliveryEvidence(items)).map((f) => f.path)).toEqual(["logo.png"]);
});

const build = (path: string, result: unknown = { ok: true }): LogItem =>
  ({ id: path, kind: "tool", toolName: "BuildPresentation", arguments: { path, pages_dir: "pages" }, result });
const decks = ["one.pptx", "two.pptx", "three.pptx"];
const three = [file("pages/01.svg", true), ...decks.map((name) => file(name))];
const earlier = [user("Write a report"), build("old.docx"), handoff("old.docx")];

it.each([[true], [false]])("shows new decks after an earlier turn handed over another file (still there: %s)", (exists) => {
  const old = { ...file("old.docx"), exists };
  const items = [...earlier, user("Make three presentations"), ...decks.map((name) => build(name))];
  expect(names([...three, old], items)).toEqual(exists ? [...decks, "old.docx"] : decks);
});

it("keeps a turn's own choice of results after later turns", () => {
  const chosen = [user("Make decks"), ...decks.map((name) => build(name)), handoff("one.pptx")];
  expect(names(three, chosen)).toEqual(["one.pptx"]);
  expect(names([...three, file("new.pdf")], [...chosen, user("And a PDF"), build("new.pdf")])).toEqual(["one.pptx", "new.pdf"]);
});

it("does not carry a handoff over to a file written again", () => {
  const again = (...rest: LogItem[]) => [...earlier, user("Once more"), build("old.docx", { ok: false }), ...rest];
  expect(names([file("old.docx")], again())).toEqual(["old.docx"]);
  expect(names([file("old.docx"), file("sum.pdf")], again(build("sum.pdf"), handoff("sum.pdf")))).toEqual(["sum.pdf"]);
  const failed = { ...build("old.docx"), isError: true } as LogItem;
  expect(names([file("old.docx")], [...earlier, user("Once more"), failed])).toEqual(["old.docx"]);
});

it("hides a file no loaded turn wrote once something was handed over", () => {
  expect(names([file("unknown.pptx"), file("old.docx")], earlier)).toEqual(["old.docx"]);
});

it.each([
  ["ConvertFile", { to_format: "pdf" }, { path: "draft.pdf" }],
  ["ConvertFile", { to_format: "pdf", output_path: "out.pdf" }, JSON.stringify({ path: "out.pdf" })],
  ["EditDocumentStructure", { output_path: "copy.docx" }, { ok: true }],
])("keeps a draft hidden when %s only reads it later (%j)", (toolName, args, result) => {
  const later: LogItem = { id: "c", kind: "tool", toolName, arguments: { path: "draft.docx", ...args }, result };
  const items = [user("Report"), build("draft.docx"), build("final.pdf"), handoff("final.pdf"), user("Convert the draft"), later];
  expect(names([file("draft.docx"), file("final.pdf")], items)).toEqual(["final.pdf"]);
});

const at = (path: string, absolute_path: string): ActivityFile => ({ ...file(path), absolute_path });
const delivered = (outputs: ActivityFile[], items: LogItem[], root: string, references: ActivityFile[] = []) =>
  deliverables({ outputs, references }, deliveryEvidence(items, root)).map((f) => f.path);

it("keeps the exact Unix handoff and its original action path, in either activity order", () => {
  const draft = at("Stack/Bill.csv", "/north/Stack/Bill.csv");
  const final = at("stack/Bill.csv", "/north/stack/Bill.csv");
  for (const pair of [[draft, final], [final, draft]]) {
    expect(delivered(pair, [handoff(final.path)], "/north")).toEqual([final.path]);
    expect(delivered(pair, [handoff(draft.path, final.path)], "/north")).toEqual(pair.map((f) => f.path));
  }
  expect(delivered([draft, final, final], [user('Deliver "Bill.csv"')], "/north")).toEqual([]);
  expect(delivered([draft, final, final], [handoff(final.path)], "/north")).toEqual([final.path]);
});

it("distinguishes a requested name and an earlier handoff from a case-only sibling", () => {
  const upper = file("Memo.csv"), lower = file("memo.csv");
  expect(delivered([upper, lower], [user('Deliver "memo.csv"')], "/home/qa")).toEqual([lower.path]);
  const history = [user("Build"), handoff(upper.path), user("Next"), build(lower.path), handoff("other.pdf")];
  expect(delivered([upper, lower], history, "/home/qa")).toEqual([upper.path]);
});

it.each([["E:\\Work", "e:/WORK/Stack/BILL.CSV"], ["\\\\Desk\\Share", "//desk/share/Stack/BILL.CSV"]])(
  "accepts Windows aliases in %s but returns the real file path only once", (root, alias) => {
    const file = at("Stack/Bill.csv", root + "\\Stack\\Bill.csv");
    const same = at("stack/bill.CSV", root + "\\stack\\bill.CSV");
    expect(delivered([file, same], [handoff("sTaCk\\Bill.CsV", alias)], root)).toEqual([file.path]);
    expect(delivered([file], [user('Please deliver "bill.CSV".')], root)).toEqual([file.path]);
  },
);

it("uses the sent folder even when the activity gives both roots the same display path", () => {
  const local = at("stack/Bill.csv", "/north/stack/Bill.csv"), shared = at(local.path, "/south/stack/Bill.csv");
  expect(delivered([shared, local], [handoff(local.path)], "/north")).toEqual([local.path]);
  expect(delivered([local], [handoff(shared.absolute_path!)], "/north", [shared])).toEqual([shared.absolute_path]);
  expect(delivered([local, shared], [handoff(local.path, shared.absolute_path!)], "/north")).toEqual([local.path, shared.absolute_path]);
});
