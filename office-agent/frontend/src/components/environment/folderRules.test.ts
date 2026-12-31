import { afterEach, describe, expect, it } from "vitest";
import { setLocale } from "../../lib/i18n";
import { ruleSentence } from "./folderRules";

describe("ruleSentence", () => {
  afterEach(() => setLocale("en"));

  it("says a rule in words", () => {
    expect(ruleSentence("write_file(docs/*)")).toBe("Write in docs/");
    expect(ruleSentence("run_background_command(git status*)")).toBe("Run commands starting “git status”");
    expect(ruleSentence("run_background_command(npm test)")).toBe("Run “npm test”");
    expect(ruleSentence("github_delete_*")).toBe("Any Github delete action");
    expect(ruleSentence("fetch_*")).toBe("Any fetch action");
    expect(ruleSentence("Read")).toBe("Read");
  });

  it("says a rule in Chinese around the tool's own name", () => {
    setLocale("zh-CN");
    expect(ruleSentence("Edit(reports/*)")).toBe("在 reports/ 中使用 Edit");
    expect(ruleSentence("Edit(reports/**)")).toBe("Edit：reports/**");
    expect(ruleSentence("run_background_command(git status*)")).toBe("运行以“git status”开头的命令");
    expect(ruleSentence("run_background_command(npm test)")).toBe("运行“npm test”");
    expect(ruleSentence("github_delete_*")).toBe("所有 Github delete 操作");
    expect(ruleSentence("Read")).toBe("Read");
  });

  it("leaves what it can't say better as written", () => {
    expect(ruleSentence("weird rule!")).toBeNull();
    expect(ruleSentence("*")).toBeNull();
  });
});
