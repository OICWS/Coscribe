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
