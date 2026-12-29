// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";

const config = vi.hoisted(() => ({ getConfig: vi.fn(), updateConfig: vi.fn() }));
vi.mock("./rest", () => config);
vi.mock("./electron", () => ({ setThemeSource: vi.fn() }));

afterEach(() => {
  localStorage.removeItem("coscribe-appearance");
  vi.clearAllMocks();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.resetModules();
});

it.each<[string, string | null, string]>([
  ["zh-CN", null, "inter"],
  ["zh-CN", "inter", "inter"],
  ["zh-CN", "default", "simplified-chinese"],
  ["en-US", "default", "default"],
  ["en-US", "simplified-chinese", "simplified-chinese"],
])("resolves %s and saved font %s to %s without changing the preference", async (locale, saved, expected) => {
  vi.spyOn(navigator, "language", "get").mockReturnValue(locale);
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {} }));
  localStorage.setItem("coscribe-appearance", JSON.stringify({ interfaceFont: "default" }));
  const read = Promise.resolve({ COSCRIBE_INTERFACE_FONT: saved });
  config.getConfig.mockReturnValue(read);
  const { startAppearance } = await import("./appearance");
  startAppearance();
  await read;
  expect(document.documentElement.dataset.interfaceFont).toBe(expected);
  expect(JSON.parse(localStorage.getItem("coscribe-appearance")!).interfaceFont).toBe(saved ?? "inter");
  expect(config.updateConfig).not.toHaveBeenCalled();
});
