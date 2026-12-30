import { expect, it } from "vitest";
import { setLocale, t } from "../../../lib/i18n";
import { sk } from "../../../lib/skillsCopy";
import { shortDate } from "./helpers";

it("distinguishes skills and connectors under Plugins in both languages", () => {
  expect(sk("title")).toBe("Plugins");
  expect(sk("title")).toBe(t("pluginsTab"));
  expect(sk("count", { count: 1 })).toBe("1 skill");
  expect(sk("count", { count: 3 })).toBe("3 skills");
  setLocale("zh-CN");
  try {
    expect(sk("title")).toBe(t("pluginsTab"));
    expect(sk("skills")).toBe(t("skillsTab"));
    expect(sk("install")).toBe("安装技能包");
    expect(sk("count", { count: 2 })).toBe("2 个技能");
    expect(sk("origin_local")).toBe("本地开发");
    expect(shortDate("2024-01-12T12:00:00Z")).toMatch(/1月/);
  } finally {
    setLocale("en");
  }
});
