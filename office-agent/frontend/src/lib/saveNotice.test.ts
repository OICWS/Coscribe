import { afterEach, describe, expect, it } from "vitest";
import { documentNotice } from "./saveNotice";
import { setLocale } from "./i18n";

const call = (result: unknown, isError = false) =>
  ({ kind: "tool", id: "w", toolName: "WriteCells", arguments: { path: "book.xlsx" }, result, isError });

describe("save notices", () => {
  afterEach(() => setLocale("en"));

  const copy = "book (coscribe).xlsx";
  const receipt = {
    requested: ["cell Sheet!A1", "note Sheet!A1"], collateral: ["extension Sheet!{CCE6A557-97BC-4B89-ADB6-D9C93CAAB3DF}"],
    new_errors: ["Sheet!B1 #DIV/0!"], output_sha256: "a".repeat(64), source_sha256: "b".repeat(64),
  };
  const published = { path: copy, saved_as_copy: true, lost_if_saved_over_original: ["Data Validation extension"], receipt };

  it("keeps copy losses and new formula errors on the published workbook alone", () => {
    const edit = call(JSON.stringify(published));
    expect(documentNotice([edit], "book.xlsx")).toBeNull();
    expect(documentNotice([edit], copy)).toMatchObject({
      summary: "Saved a copy · cell Sheet!A1, note Sheet!A1",
      warnings: ["New formula error · Sheet!B1 #DIV/0!", "Missing from copy · Data Validation extension"],
    });
    setLocale("zh-CN");
    expect(documentNotice([edit], copy)).toMatchObject({
      summary: "已另存副本 · cell Sheet!A1, note Sheet!A1",
      warnings: ["新的公式错误 · Sheet!B1 #DIV/0!", "副本未保留 · Data Validation extension"],
    });
  });

  it("shows the lost feature of a copy published by a structural edit", () => {
    const result = { ...published, lost_if_saved_over_original: ["Sparkline Group extension"],
      receipt: { ...receipt, requested: ["sheet Budget", "sheet Data"], new_errors: [] } };
    const edit = { ...call(result), toolName: "EditSpreadsheet" };
    expect(documentNotice([edit], copy)).toMatchObject({
      summary: "Saved a copy · sheet Budget, sheet Data", warnings: ["Missing from copy · Sparkline Group extension"],
    });
  });

  it("reports collateral as a fallback and never reports a retained sparkline as lost", () => {
    const edit = { ...published, lost_if_saved_over_original: undefined };
    expect(documentNotice([call(edit)], copy)?.warnings).toContain(`Missing from copy · ${receipt.collateral[0]}`);
    const restored = { ...published, lost_if_saved_over_original: ["Sparkline Group extension"], lost_in_copy: [],
      receipt: { ...receipt, collateral: [], new_errors: [] } };
    expect(documentNotice([call(restored)], copy)).toMatchObject({ summary: expect.stringMatching(/^Saved a copy/), warnings: [] });
  });

  it("never upgrades a refusal, pending save or unconfirmed copy into a published copy", () => {
    const result = (outcome: string) => call({ ...published, receipt: { ...receipt, outcome } });
    for (const edit of [call(published, true), call({ ...published, error: "Conflict" }), result("refused"), result("error"),
      call({ ...published, saved_as_copy: false })]) {
      expect(documentNotice([call(published), edit], copy)?.summary).toBe("Save refused");
    }
    expect(documentNotice([result("pending")], copy)?.summary).toBe("Save unconfirmed");
    for (const output_sha256 of [undefined, "", "invalid", [receipt.output_sha256], { toString: 0 }]) {
      const incomplete = call({ ...published, receipt: { ...receipt, output_sha256 } });
      expect(documentNotice([incomplete], copy)?.summary).toBe("Save unconfirmed");
    }
    expect(documentNotice([call({ ...published, path: "book.xlsx" })], "book.xlsx")?.summary).toBe("Save unconfirmed");
  });

  it("decodes replayed tool results only at the outer boundary", () => {
    const nested = call(JSON.stringify({ ...published, receipt: JSON.stringify(receipt) }));
    expect(documentNotice([call(published), nested], copy)?.summary).toBe("Save unconfirmed");
    const failed = call("Writer refused this change", true);
    expect(documentNotice([failed], "book.xlsx")?.summary).toBe("Save refused");
  });

  it("requires a distinct input and respects unconfirmed outcomes even on an apparent copy", () => {
    const missing = { ...call(published), arguments: {} };
    expect(documentNotice([missing], copy)?.summary).toBe("Save unconfirmed");
    const unverified = call({ ...published, receipt: { ...receipt, outcome: "unverified" } });
    expect(documentNotice([unverified], copy)?.summary).toBe("Save unconfirmed");
    const noDescription = call({ ...published, lost_if_saved_over_original: [] });
    expect(documentNotice([noDescription], copy)?.warnings).toContain(`Missing from copy · ${receipt.collateral[0]}`);
  });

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

it("projects only the selected file's display data, including when the caller has loaded older history", async () => {
  const { saveReceipt } = await import("./saveNotice");
  const request = { ...call(null), arguments: { path: "book.xlsx", blocks: ["private input"] } };
  const receipt = { requested: ["cell B1"], unverified: ["Layout"], allowed_consequences: ["Note"], new_errors: ["B1 #NAME?"], output_sha256: "a".repeat(64), debug: "private" };
  const copy = { ...request, result: { path: "copy.xlsx", saved_as_copy: true, lost_in_copy: ["Sparkline"], receipt, saved_layout: "private" } };
  const entries = [copy, { kind: "user", text: "private" }, call({ path: "other.xlsx", receipt })];
  expect(saveReceipt(entries, "copy.xlsx")).toEqual({
    copy: true, requested: ["cell B1"], unverified: ["Layout"], related: ["Note"], errors: ["B1 #NAME?"], lost: ["Sparkline"],
  });
  expect(saveReceipt(entries, "book.xlsx")).toBeNull();
  expect(saveReceipt([...entries, { ...copy, isError: true }], "copy.xlsx")).toBe("saveRefused");
  expect(saveReceipt([...entries, { ...copy, result: { path: "copy.xlsx", receipt: { outcome: "pending" } } }], "copy.xlsx")).toBe("saveUnconfirmed");
});
