import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it } from "vitest";
import { setLocale } from "../../lib/i18n";
import type { ToolRunGroup } from "../../lib/transcriptGrouping";
import { chatReducer, initialChatState } from "../../state/reducer";
import { ViewFile } from "./contexts";
import { cardBlock } from "./toolCard";
import { ToolCardBody } from "./ToolCardBody";
import { ToolRunGroupView } from "./ToolRuns";
import type { ToolOrApprovalItem } from "./types";

type Call = Extract<ToolOrApprovalItem, { kind: "tool" }>;

const call = (toolName: string, result: unknown, args: Record<string, unknown> = {}, isError?: boolean): Call => ({
  id: toolName, kind: "tool", toolName, arguments: args, result, isError,
});
const block = (...args: Parameters<typeof call>) => cardBlock(call(...args), "t1");
const rows = (value: ReturnType<typeof block>) => (value?.kind === "list" ? value.rows : value);
const text = (value: string) => [{ type: "text", text: value }];
const card = (items: ToolOrApprovalItem[]) =>
  renderToStaticMarkup(
    <ToolRunGroupView group={{ kind: "tool_run", id: "g", items } as ToolRunGroup} live={false} onApprove={() => {}} onPptxShapePicked={() => {}} />,
  );

afterEach(() => setLocale("en"));

it("keeps a restricted request pending with only a refusal until access is restored", () => {
  const prompt = {
    type: "approval_required", id: "current", tool_name: "EditShape", arguments: {},
    before_preview: null, after_preview: null, reviewer_note: null, asked_because: "approval_mode", allow_similar: null,
  } as const;
  const state = chatReducer(initialChatState, { ...prompt, restricted: true });
  const item = state.items[0];
  if (item?.kind !== "approval") throw new Error("missing pending approval");
  const html = card([item]);
  expect(html).toContain('data-waiting="current"');
  expect(html).toContain("Check your access to this folder");
  expect(html).toContain("Deny");
  expect(html).not.toContain("Approve");
  expect(html.match(/<button/g)).toHaveLength(2); // disclosure and refusal
  const reply = { type: "local_approval_resolved", id: item.id } as const;
  expect(chatReducer(state, { ...reply, approved: true }).items[0]).toMatchObject({ status: "pending" });
  expect(chatReducer(state, { ...reply, approved: false }).items[0]).toMatchObject({ status: "denied" });
  const restored = chatReducer(initialChatState, prompt).items[0];
  if (restored?.kind !== "approval") throw new Error("missing ordinary approval");
  expect(card([restored])).toContain("Approve");
  setLocale("zh-CN");
  expect(card([item])).toContain("请检查文件夹访问权限");
});

describe("a built-in tool's card", () => {
  it("shows words: a file, a page, a sub-agent's answer", () => {
    expect(block("Read", "Payment is due in 30 days.\n")).toEqual({ kind: "text", text: "Payment is due in 30 days." });
    expect(block("Read", { compilerOptions: { strict: true } })).toBeNull();
    expect(block("WebFetch", { url: "https://a.example", title: "Page", content: "# Hello", total_chars: 7 })).toEqual({ kind: "text", text: "# Hello" });
    expect(block("CheckAgent", { task_id: "ab12", status: "succeeded", result: "All totals match." })).toEqual({ kind: "text", text: "All totals match." });
  });

  it("shows what a command printed, and nothing when it printed nothing", () => {
    expect(block("RunPython", { exit_code: 0, stdout: "North 7\n", stderr: "note\n", timed_out: false }))
      .toEqual({ kind: "text", text: "North 7\nnote", printed: true });
    expect(block("RunPython", { exit_code: 0, stdout: "", stderr: "", timed_out: false })).toBeNull();
    expect(block("RunScriptInBackground", { task_id: "69", status: "running", how_to_wait: "When it ends…" })).toBeNull();
  });

  it("lists names that open, with the words about them", () => {
    expect(rows(block("WebSearch", [{ title: "Freight 2027", url: "https://a.example/f", snippet: "Rates\n rise" }])))
      .toEqual([{ name: "Freight 2027", open: { url: "https://a.example/f" }, note: "Rates rise" }]);
    expect(rows(block("ListArtifacts", [
      { name: "Q3 deck", kind: "slides", path: "Q3.pptx", readable: true },
      { name: "budget", kind: "design", path: "/gone/budget.html", readable: false },
    ]))).toEqual([{ name: "Q3 deck", open: { path: "Q3.pptx" }, note: "" }, { name: "budget", open: undefined, note: "" }]);
    expect(rows(block("Glob", { files: ["notes/todo.txt"], truncated: false, total_count: 1 })))
      .toMatchObject([{ name: "todo.txt", open: { path: "notes/todo.txt" } }]);
    expect(rows(block("ReadConversation", { id: "b", title: "b", messages: [{ role: "user", text: "Hi" }, { role: "assistant", text: "Hello" }] })))
      .toMatchObject([{ name: "You", note: "Hi" }, { name: "Coscribe", note: "Hello" }]);
    expect(rows(block("ReadDocumentReview", { path: "r.docx", changes: [{ id: "5", kind: "insert", author: "Ana", text: "new" }], other_kinds: ["2 formatting"], comments: [{ id: "1", author: "Li", text: "Check" }] })))
      .toMatchObject([{ name: "Ana", note: "Added: new" }, { name: "Li", note: "Check" }]);
    expect(rows(block("ListSecrets", [{ name: "crm", hosts: ["api.example.com"] }]))).toMatchObject([{ name: "crm", note: "api.example.com" }]);
    expect(block("ReviewWork", "The deck reads well.")).toEqual({ kind: "text", text: "The deck reads well." });
  });

  it("shows pictures from the app's own addresses only", () => {
    const name = "9f2c4e7ab1d84c03a5e67f1029b3d8ce.png";
    expect(block("PreviewSlides", { preview_paths: [name], preview_paths_csv: name, contact_sheets: [] }))
      .toEqual({ kind: "picture", pictures: [{ src: `/api/previews/${name}`, name: "Slide 1" }] });
    expect(block("PreviewSlides", { preview_paths: [], preview_skipped_reason: "no office program" })).toBeNull();
    expect(block("ViewImage", text('{"path": "scans/a b.png", "size": "1x1"}'), { path: "scans/a b.png" }))
      .toEqual({ kind: "picture", pictures: [{ src: "/api/threads/t1/files/download?path=scans%2Fa%20b.png", name: "a b.png" }] });
    expect(block("ViewImage", text("{}"), { path: name })).toMatchObject({ pictures: [{ src: `/api/previews/${name}` }] });
  });

  it("is its title alone, whatever the result holds, unless the call failed", () => {
    expect(block("EditSlideText", { path: "a.pptx", replaced: { name: "Title 1" }, receipt: { before: "8d1f" } })).toBeNull();
    expect(block("Click", "Clicked. The page now shows ref=e12")).toBeNull();
    expect(block("EditSlideText", "There is no slide 9.", {}, true)).toEqual({ kind: "text", text: "There is no slide 9." });
    expect(block("EditSlideText", { error: "There is no slide 9." }, {}, true)).toEqual({ kind: "text", text: "There is no slide 9." });
  });
});

describe("a card for a tool the app doesn't know", () => {
  const J = JSON.stringify;
  it("lists records, wherever the connector put them", () => {
    const pages = { object: "list", results: [{ id: "1f", title: "Budget 2027", url: "https://n.example/1", description: "Edited by Dana" }, { id: "2f", title: "Travel" }] };
    const listed = [{ name: "Budget 2027", open: { url: "https://n.example/1" }, note: "Edited by Dana" }, { name: "Travel", open: undefined, note: "" }];
    expect(rows(block("notion_search", text(J(pages))))).toEqual(listed);
    expect(rows(block("notion_search", { content: text(J(pages)), connector: "notion", structured_content: pages, references: {} }))).toEqual(listed);
    expect(rows(block("jira_get_issue", text(J({ key: "OPS-1", title: "Late pallets", labels: [{ name: "ops" }] }))))).toMatchObject([{ name: "Late pallets" }]);
    expect(rows(block("drive_list", text(J([{ name: "a", path: "/shared/a" }]))))).toMatchObject([{ open: undefined }]);
  });

  it("shows words as words", () => {
    expect(block("calendar_create_event", text("Created “Budget review”."))).toEqual({ kind: "text", text: "Created “Budget review”." });
    expect(block("calendar_create_event", { content: "Created.", connector: "c", structured_content: null, references: {} })).toEqual({ kind: "text", text: "Created." });
    expect(block("calendar_create_event", text(J({ id: "e1", text: "Created the appointment." })))).toEqual({ kind: "text", text: "Created the appointment." });
    expect(block("calendar_create_event", { error: "Permission denied" })).toEqual({ kind: "text", text: "Permission denied" });
  });

  it("is the title alone for ids, codes, pictures and cut-off JSON", () => {
    expect(block("gmail_send_message", text(J({ id: "19c", threadId: "19c", labelIds: ["SENT"] })))).toBeNull();
    expect(block("notion_search", text('{"results":[{"id":"1f","title":"Bud'))).toBeNull();
    expect(block("maps_draw", { text: "Here is the route.", pictures: 1 })).toEqual({ kind: "text", text: "Here is the route." });
    expect(block("maps_draw", [{ type: "image", base64: "iVBO" }])).toBeNull();
    expect(block("gmail_send_message", { ok: true })).toBeNull();
    expect(block("gmail_send_message", null)).toBeNull();
  });

  it("never makes a link of anything but a web address", () => {
    expect(rows(block("x_list", [{ title: "a", url: "javascript:alert(1)" }]))).toMatchObject([{ open: undefined }]);
  });
});

describe("the card's line", () => {
  it("opens only when it holds something", () => {
    expect(card([call("EditSlideText", { written: true }, { path: "a.pptx" })])).not.toContain("<button");
    expect(card([call("Read", "Text", { path: "a.md" })])).toContain('aria-expanded="false"');
    expect(card([call("EditSlideText", "No slide 9.", { path: "a.pptx" }, true)])).toContain('aria-expanded="false"');
  });

  it("says a command that ended badly did, and counts it as failed in a group", () => {
    const failed = call("RunPython", { exit_code: 1, stdout: "", stderr: "KeyError" }, { description: "Compare" });
    expect(card([failed])).toMatch(/var\(--danger\).*Command ended with an error: .*Compare/);
    expect(card([failed, { ...call("RunNode", { exit_code: 0, stdout: "7" }), id: "b" }])).toContain("(1 failed)");
    expect(card([call("RunPython", { exit_code: null, stdout: "", timed_out: true })])).toContain("Command stopped at its time limit");
    setLocale("zh-CN");
    expect(card([failed])).toContain("命令出错：");
  });

  it("keeps the words a person refused an action with", () => {
    const denied: ToolOrApprovalItem = { id: "a", kind: "approval", toolName: "Write", arguments: { path: "a.md" }, status: "denied", reply: "Use b.md" };
    expect(cardBlock(denied, "t1")).toEqual({ kind: "text", text: "Denied, with your reply:\nUse b.md" });
    expect(cardBlock({ ...denied, reply: undefined }, "t1")).toBeNull();
  });
});

describe("what a card draws", () => {
  it("opens a file in its panel, and a web address in the browser", () => {
    const html = renderToStaticMarkup(
      <ViewFile.Provider value={() => true}>
        <ToolCardBody block={{ kind: "list", before: [], after: [], rows: [{ name: "a.docx", open: { path: "in/a.docx" } }, { name: "Page", open: { url: "https://a.example" } }] }} />
      </ViewFile.Provider>,
    );
    expect(html).toMatch(/<button[^>]*title="in\/a.docx"[^>]*>a.docx<\/button>/);
    expect(html).toMatch(/<a [^>]*href="https:\/\/a.example" target="_blank" rel="noopener noreferrer">Page<\/a>/);
  });

  it("draws twelve pictures and offers the rest", () => {
    const pictures = Array.from({ length: 14 }, (_, i) => ({ src: `/api/previews/${i}.png`, name: `Slide ${i + 1}` }));
    const html = renderToStaticMarkup(<ToolCardBody block={{ kind: "picture", pictures }} />);
    expect(html.match(/<img/g)).toHaveLength(12);
    expect(html).toContain("Show all 14");
    expect(html).toContain('alt="Slide 1"');
  });
});
