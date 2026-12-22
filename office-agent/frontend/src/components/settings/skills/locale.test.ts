import { expect, it } from "vitest";
import { setLocale, t } from "../../../lib/i18n";
import { sk } from "../../../lib/skillsCopy";
import { SECTIONS, shortDate } from "./helpers";

it("distinguishes installable packages from service connections at render time", () => {
  expect(sk("title")).toBe("Plugins");
  expect(sk("count", { count: 1 })).toBe("1 skill");
  expect(sk("count", { count: 3 })).toBe("3 skills");
  setLocale("zh-CN");
  try {
    expect(sk("title")).toBe(t("skillsTab"));
    expect(sk("title")).not.toBe(t("pluginsTab"));
    expect(sk("install")).toBe("安装技能包");
    expect(sk("count", { count: 2 })).toBe("2 个技能");
    expect(sk(SECTIONS[0].title)).toBe("我创建的");
    expect(shortDate("2024-01-12T12:00:00Z")).toMatch(/1月/);
  } finally {
    setLocale("en");
  }
});
