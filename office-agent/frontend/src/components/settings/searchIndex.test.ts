import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { t, setLocale, type MessageKey } from "../../lib/i18n";
import { findSettings } from "./searchIndex";

// Settings tabs mount only while open, so search lists its rows by hand; this reads every
// SettingRow in the tabs' source and fails on one the list does not find.
const sources = import.meta.glob("./*.tsx", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

// A row shown only in some state (a manual proxy) is found through the row that is always there.
const PROXY_FIELDS: MessageKey[] = ["address", "bypassHosts", "userName", "password"];

function rowLabels() {
  const translated: MessageKey[] = [];
  const unread: string[] = [];
  for (const [path, source] of Object.entries(sources)) {
    for (const match of source.matchAll(/<SettingRow\b([\s\S]*?)\/?>/g)) {
      const props = match[1];
      const expression = props.match(/\slabel=\{t\("([^"]+)"\)\}/);
      if (expression) translated.push(expression[1] as MessageKey);
      else unread.push(path);
    }
  }
  return { translated, unread };
}

const finds = (query: string, label: string) => findSettings(query, 1000).some((entry) => entry.label === label);

describe("settings search index", () => {
  beforeEach(() => vi.stubGlobal("window", { coscribeDesktop: {} }));
  afterEach(() => vi.unstubAllGlobals());
  const { translated, unread } = rowLabels();

  it("reads the label of every row of the settings tabs", () => {
    expect(translated.length).toBeGreaterThan(20);
    expect(unread, "give each SettingRow a translated label first").toEqual([]);
  });

  it("finds every row by its label", () => {
    const missing = translated.filter((key) => !finds(t(key), t(PROXY_FIELDS.includes(key) ? "proxy" : key)));
    expect(missing, "add these rows to searchIndex.ts").toEqual([]);
  });

  it("only finds desktop version and update rows in a desktop shell", () => {
    expect(finds("version", "Version")).toBe(true);
    expect(finds("update", "Check for updates")).toBe(true);
    vi.stubGlobal("window", {});
    expect(finds("version", "Version")).toBe(false);
    expect(finds("update", "Check for updates")).toBe(false);
  });

  it("finds translated rows by both labels and English aliases in Chinese", () => {
    setLocale("zh-CN");
    try {
      for (const key of translated) {
        const target = t(PROXY_FIELDS.includes(key) ? "proxy" : key);
        expect(finds(t(key), target), key).toBe(true);
        expect(finds(t(key, {}, "en"), target), key).toBe(true);
      }
      expect(finds("dark", "主题")).toBe(true);
      expect(finds("深色", "主题")).toBe(true);
      expect(finds("减弱动态效果", "动态效果")).toBe(true);
      expect(finds("自动接受编辑", "默认权限模式")).toBe(true);
      expect(finds("计划模式", "默认权限模式")).toBe(true);
      expect(finds("Artifact", "资料空间")).toBe(true);
      expect(finds("作品", "资料空间")).toBe(true);
      expect(finds("智能体", "后台助手")).toBe(true);
      expect(finds("全局指令", "长期说明")).toBe(true);
      expect(finds("推荐提问", "输入建议")).toBe(true);
      expect(finds("Proxy", "网络代理")).toBe(true);
      expect(finds("提问", "输入建议")).toBe(true);
    } finally {
      setLocale("en");
    }
  });
});
