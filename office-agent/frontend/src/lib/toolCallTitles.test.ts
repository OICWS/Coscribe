import { afterEach, describe, expect, it } from "vitest";
import type { LogItem } from "../state/reducer";
import { setLocale } from "./i18n";
import CURRENT_NAMES from "./toolTitles.gen.json";
import { baseForm, presentTense } from "./toolVerbs";
import { summarizeItem, summarizeItemParts } from "./transcriptGrouping";

type Call = Extract<LogItem, { kind: "tool" }>;

const call = (toolName: string, args: Record<string, unknown> = {}, extra: Partial<Call> = {}): Call => ({
  id: toolName, kind: "tool", toolName, arguments: args, result: "ok", ...extra,
});
const both = (item: Call) => {
  setLocale("en");
  const english = summarizeItem(item);
  setLocale("zh-CN");
  return [english, summarizeItem(item)];
};

afterEach(() => setLocale("en"));

// The code module's two tools aren't in the generated list.
const BUILT_IN = [...new Set(Object.values(CURRENT_NAMES)), "run_code_command", "apply_code_change"];

describe("every built-in tool", () => {
  it.each(BUILT_IN)("%s has a title in both languages, never its own name", (name) => {
    const [english, chinese] = both(call(name));
    expect(english).toMatch(/^[A-Z][a-z]+( |:|$)/);
    expect(chinese).toMatch(/^已\p{Script=Han}/u);
    if (name !== "UseTool") expect(english, "add a row to TITLES in toolCallTitles.ts").not.toMatch(/^Used /);
    // A word with no other form would read "Failed to clicked".
    setLocale("en");
    const { verb } = summarizeItemParts(call(name));
    expect(presentTense(verb)).toMatch(/^[A-Z][a-z]+ing\b/);
    if (!/^(Read|Set)\b/.test(verb)) expect(baseForm(verb)).not.toBe(verb);
  });
});

describe("what a title names", () => {
  it.each<[string, Record<string, unknown>, string, string]>([
    ["EditSlideText", { path: "decks/Q4.pptx", slide: 2 }, "Changed text in Q4.pptx", "已修改文字：Q4.pptx"],
    ["PreviewSlides", { path: "Q4.pptx" }, "Previewed Q4.pptx", "已预览 Q4.pptx"],
    ["CopyFile", { source: "a/plan.md", destination: "b/plan.md" }, "Copied plan.md", "已复制 plan.md"],
    ["EmbedDocumentFile", { path: "report.docx", file_path: "data\\costs.xlsx" }, "Embedded costs.xlsx", "已嵌入文件：costs.xlsx"],
    ["ExtractTemplate", { source_path: "a.pptx", name: "Board pack" }, "Saved a template: Board pack", "已保存模板：Board pack"],
    ["CompareDocuments", { before: "v1/a.docx", after: "v2/b.docx" }, "Compared a.docx with b.docx", "已比较 a.docx 和 b.docx"],
    ["OpenPage", { url: "https://example.com/a" }, "Opened https://example.com/a", "已打开 https://example.com/a"],
    ["PressKey", { key: "Enter" }, "Pressed a key: Enter", "已按下按键：Enter"],
    ["RunPython", { script: "print(1)", description: "Add up March" }, "Ran a command: Add up March", "已运行命令：Add up March"],
    ["SendUserFile", { paths: ["a.docx", "b.docx", "c.docx", "d.docx"] }, "Sent a.docx, b.docx, c.docx, +1 more", "已发送 a.docx，b.docx，c.docx等，另有 1 项"],
    ["Agent", { description: "Check totals", run_in_background: true }, "Started a sub-agent: Check totals", "已启动后台助手：Check totals"],
    ["render_pptx_preview", { path: "old.pptx" }, "Previewed old.pptx", "已预览 old.pptx"],
  ])("%s", (name, args, english, chinese) => {
    expect(both(call(name, args))).toEqual([english, chinese]);
  });

  it("is a kind of thing, or nothing, when the call names none", () => {
    expect(both(call("WebFetch"))).toEqual(["Read a web page", "已读取 网页"]);
    expect(both(call("WebSearch"))).toEqual(["Searched the web", "已搜索网页"]);
  });
});

describe("a tool with no row", () => {
  it("is named by its connector and its own words", () => {
    expect(both(call("notion_search", { query: "budget" }))).toEqual(["Used Notion: Search", "已使用 Notion：Search"]);
    expect(both(call("jira_get_issue", {}, { isError: true })))
      .toEqual(["Failed to use Jira: Get issue", "使用 Jira 失败：Get issue"]);
  });

  it("never shows the name of a tool that is gone", () => {
    expect(both(call("ShuffleSlides"))).toEqual(["Used a tool", "已使用工具"]);
  });
});

describe("a call that has not finished", () => {
  it("says so in words", () => {
    const args = { path: "Q4.pptx" };
    expect(both(call("EditSlideText", args, { isError: true }))).toEqual(["Failed to change text in Q4.pptx", "修改文字失败：Q4.pptx"]);
    setLocale("en");
    expect(summarizeItemParts(call("EditSlideText", args), true).verb).toBe("Changing text in");
    const approval = { ...call("EditSlideText", args), kind: "approval" as const };
    expect(summarizeItem({ ...approval, status: "pending" })).toBe("Change text in Q4.pptx");
    expect(summarizeItem({ ...approval, status: "denied" })).toBe("Not allowed to change text in Q4.pptx");
  });
});
