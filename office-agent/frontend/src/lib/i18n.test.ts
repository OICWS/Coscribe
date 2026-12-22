import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { area, formatDate, formatNumber, formatRelative, setLocale, t, Trans } from "./i18n";

afterEach(() => {
  setLocale("en");
  vi.restoreAllMocks();
});

describe("UI language", () => {
  it("starts in English, substitutes literally and lets a translation place React elements", () => {
    expect(t("editedAt", { when: "$& {when}" })).toBe("Edited $& {when}");
    setLocale("zh-CN");
    const when = createElement("a", { href: "/" }, "<now>");
    expect(renderToStaticMarkup(createElement(Trans, { id: "editedAt", values: { when } })))
      .toBe('<a href="/">&lt;now&gt;</a>编辑');
  });

  it("uses the selected language's plural rules and formatters", () => {
    expect(t("archiveAfter", { count: 1 })).toBe("After 1 day");
    expect(t("archiveAfter", { count: 0 })).toBe("After 0 days");
    expect(t("archiveAfter", { count: 7 })).toBe("After 7 days");
    setLocale("zh-CN");
    expect(t("archiveAfter", { count: 1 })).toBe("1 天后");
    expect(t("archiveAfter", { count: 7 }, "en")).toBe("After 7 days");
    expect(formatNumber(1234)).toBe("1,234");
    expect(formatDate(new Date(""), { month: "long" })).toBe("");
    expect(formatDate(new Date(2026, 1, 2), { month: "long" })).toBe("二月");
    expect(formatRelative(-2, "hour")).toBe("2小时前");
  });

  it("falls back to English with English plurals and warns on an unknown key", async () => {
    setLocale("zh-CN");
    vi.resetModules();
    vi.doMock("../locales/zh-CN/common.json", () => ({ default: {} }));
    try {
      const partial = await import("./i18n");
      partial.setLocale("zh-CN");
      expect(partial.t("archiveAfter", { count: 1 })).toBe("After 1 day");
    } finally {
      vi.doUnmock("../locales/zh-CN/common.json");
      vi.resetModules();
    }
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    expect(t("unknown" as Parameters<typeof t>[0])).toBe("unknown");
    expect(warn).toHaveBeenCalledWith("Missing English translation: unknown");
  });
});

const files = import.meta.glob<Record<string, unknown>>("../locales/*/*.json", { eager: true, import: "default" });

function signature(value: unknown, path: string): unknown {
  if (typeof value === "string") {
    expect(value.trim(), path).not.toBe("");
    return value.match(/\{\w+\}/g)?.sort() ?? [];
  }
  expect(value, path).toBeTypeOf("object");
  const entries = Object.entries(value as object);
  expect(entries.length, path).toBeGreaterThan(0);
  return Object.fromEntries(entries.map(([key, item]) => [key, signature(item, path + "." + key)]));
}

it("pairs every catalog, key, plural form and placeholder with nonempty text", () => {
  const catalogs = (lang: string) => Object.fromEntries(Object.entries(files)
    .filter(([path]) => path.includes(`/${lang}/`))
    .map(([path, file]) => [path.split("/").pop(), signature(file, path)]));
  const english = catalogs("en");
  expect(Object.keys(english)).toContain("common.json");
  expect(catalogs("zh-CN")).toEqual(english);
});

it("keeps diagnostic jargon out of Chinese copy, including accessibility labels", () => {
  const jargon = /token|上下文长度|api\s*(key|密钥)|rate[ _-]?limit|timeout|\b401\b|提示词注入|钩子|\.env\b/i;
  for (const [path, file] of Object.entries(files)) {
    if (!path.includes("/zh-CN/")) continue;
    for (const [key, value] of Object.entries(file)) {
      if (!key.endsWith("Keywords")) expect(JSON.stringify(value), path + "." + key).not.toMatch(jargon);
    }
  }
});

it("keeps area keys separate and uses the current locale on every call", () => {
  const label = area({ name: "Assistant", line: "{count} left" }, { name: "助手" });
  expect(label("name")).toBe("Assistant");
  setLocale("zh-CN");
  expect(label("name")).toBe("助手");
  expect(label("line", { count: 2 })).toBe("2 left");
});
