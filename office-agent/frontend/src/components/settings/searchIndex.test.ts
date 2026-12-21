import { describe, expect, it } from "vitest";
import { t, setLocale, type MessageKey } from "../../lib/i18n";
import { findSettings } from "./searchIndex";

// Settings tabs mount only while open, so search lists its rows by hand; this reads every
// SettingRow in the tabs' source and fails on one the list does not find.
const sources = import.meta.glob("./*.tsx", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

// A row shown only in some state (a manual proxy) is found through the row that is always there.
const FOUND_THROUGH: Record<string, string> = {
  Address: "Proxy",
  "Do not use for": "Proxy",
  "User name": "Proxy",
  Password: "Proxy",
};

function rowLabels() {
  const literal: string[] = [];
  const translated: MessageKey[] = [];
  const unread: string[] = [];
  for (const [path, source] of Object.entries(sources)) {
    for (const match of source.matchAll(/<SettingRow\b([\s\S]*?)\/?>/g)) {
      const props = match[1];
      const text = props.match(/\slabel="([^"]+)"/);
      const expression = props.match(/\slabel=\{t\("([^"]+)"\)\}/);
      if (text) literal.push(text[1]);
      else if (expression) translated.push(expression[1] as MessageKey);
      else unread.push(path);
    }
  }
  return { literal, translated, unread };
}

const finds = (query: string, label: string) => findSettings(query, 1000).some((entry) => entry.label === label);

describe("settings search index", () => {
  const { literal, translated, unread } = rowLabels();

  it("reads the label of every row of the settings tabs", () => {
    expect(translated.length).toBeGreaterThan(20);
    expect(unread, "a SettingRow whose label this test can't read: put label first").toEqual([]);
  });

  it("finds every row by its label", () => {
    const missing = literal.filter((label) => !finds(label, FOUND_THROUGH[label] ?? label));
    expect(missing, "add these rows to searchIndex.ts").toEqual([]);
  });

  it("finds translated rows by both labels and English aliases in Chinese", () => {
    setLocale("zh-CN");
    try {
      for (const key of translated) {
        expect(finds(t(key), t(key)), key).toBe(true);
        expect(finds(t(key, {}, "en"), t(key)), key).toBe(true);
      }
      expect(finds("dark", "主题")).toBe(true);
      expect(finds("深色", "主题")).toBe(true);
      expect(finds("减弱动态效果", "动态效果")).toBe(true);
      expect(finds("自动接受编辑", "默认权限模式")).toBe(true);
      expect(finds("计划模式", "默认权限模式")).toBe(true);
      expect(finds("Artifact", "作品")).toBe(true);
      expect(finds("Proxy", "网络代理")).toBe(true);
      expect(finds("提问", "输入建议")).toBe(true);
    } finally {
      setLocale("en");
    }
  });
});
