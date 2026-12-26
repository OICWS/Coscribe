import { afterEach, describe, expect, it } from "vitest";
import { documentNotice } from "./saveNotice";
import { setLocale } from "./i18n";

const call = (result: unknown, isError = false) =>
  ({ kind: "tool", id: "w", toolName: "WriteCells", arguments: { path: "book.xlsx" }, result, isError });

describe("save notices", () => {
  afterEach(() => setLocale("en"));

  it("are worded in the language active when they are shown", () => {
    const saved = call({ path: "book.xlsx", receipt: { requested: [], allowed_consequences: [], unverified: ["Layout"], new_errors: ["Sheet!B1 #NAME?"] } });
    const refused = call("Formula value unverified at Sheet!B1.", true);
    expect(documentNotice([saved], "book.xlsx")).toMatchObject({ summary: "Saved · No changes reported" });
    expect(documentNotice([refused], "book.xlsx")?.summary).toBe("Save refused");

    setLocale("zh-CN");
    const notice = documentNotice([saved], "book.xlsx");
    expect(notice?.summary).toBe("已保存 · 没有报告改动");
    expect(notice?.warnings).toEqual(["新的公式错误 · Sheet!B1 #NAME?", "未验证 · Layout"]);
    expect(notice?.detail).toContain("新的公式错误 · Sheet!B1 #NAME? · 未验证 · Layout");
    expect(documentNotice([refused], "book.xlsx")?.summary).toBe("保存被拒绝");
  });
});
