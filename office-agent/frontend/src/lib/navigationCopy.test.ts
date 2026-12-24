import { afterEach, expect, it } from "vitest";
import { setLocale } from "./i18n";
import { navCopy } from "./navigationCopy";
import { FILTERS, STATUS_LABEL } from "./threadStatus";

afterEach(() => setLocale("en"));

it("translates existing filters and status labels after switching language", () => {
  const archived = FILTERS.find(({ value }) => value === "archived")!.label;
  expect(navCopy(archived)).toBe("Archived");
  setLocale("zh-CN");
  expect(navCopy(archived)).toBe("已归档");
  expect(navCopy(STATUS_LABEL.ready)).toBe("待查看");
  expect(navCopy("options", { name: "A {name}" })).toBe("“A {name}”的更多选项");
  setLocale("en");
  expect(navCopy(STATUS_LABEL.ready)).toBe("Ready for review");
});

it("uses the selected language for file counts in deletion prompts", () => {
  expect(navCopy("showFiles", { count: 1 })).toBe("Show file");
  expect(navCopy("showFiles", { count: 2 })).toBe("Show files");
  setLocale("zh-CN");
  expect(navCopy("showFiles", { count: 1 })).toBe("查看文件");
});
