// @vitest-environment jsdom
import { expect, it, vi } from "vitest";

const { getConfig, updateConfig } = vi.hoisted(() => ({ getConfig: vi.fn(), updateConfig: vi.fn() }));
vi.mock("./rest", () => ({ getConfig, updateConfig }));

it("uses a validated hint until the server answers and rolls back an unsaved language", async () => {
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {} }));
  const setUiLanguage = vi.fn();
  vi.stubGlobal("coscribeDesktop", { setUiLanguage });
  localStorage.setItem("coscribe-appearance", JSON.stringify({ uiLanguage: "zh-CN" }));
  const { startAppearance, setAppearance } = await import("./appearance");
  const { t } = await import("./i18n");
  const root = document.documentElement;
  getConfig.mockResolvedValue({ COSCRIBE_UI_LANGUAGE: null, COSCRIBE_PANEL_LAYOUT: null });
  startAppearance();
  expect(root.lang).toBe("zh-CN");
  expect(root.dataset.interfaceFont).toBe("inter");
  expect(root.hasAttribute("data-simplified-chinese")).toBe(true);
  await Promise.resolve();
  expect(root.lang).toBe("en");
  expect(JSON.parse(localStorage.getItem("coscribe-appearance")!).panelLayout).toBe("flexible");
  expect(setUiLanguage).toHaveBeenCalledWith("en");
  updateConfig.mockRejectedValueOnce(new Error("offline"));
  const saving = setAppearance("uiLanguage", "zh-CN");
  expect(root.lang).toBe("zh-CN");
  expect(JSON.parse(localStorage.getItem("coscribe-appearance")!).uiLanguage).toBe("en");
  expect(t("justNow")).toBe("刚刚");
  expect(setUiLanguage).toHaveBeenLastCalledWith("zh-CN");
  await expect(saving).rejects.toThrow("offline");
  expect(root.lang).toBe("en");
  expect(setUiLanguage).toHaveBeenLastCalledWith("en");
  expect(JSON.parse(localStorage.getItem("coscribe-appearance")!).uiLanguage).toBe("en");

  updateConfig.mockResolvedValue({ rejected: {} });
  await setAppearance("interfaceFont", "system");
  await setAppearance("uiLanguage", "zh-CN");
  expect(updateConfig).toHaveBeenLastCalledWith({ COSCRIBE_UI_LANGUAGE: "zh-CN" });
  expect(root.dataset.interfaceFont).toBe("system");
  expect(root.lang).toBe("zh-CN");

  await setAppearance("interfaceFont", "default");
  expect(updateConfig).toHaveBeenLastCalledWith({ COSCRIBE_INTERFACE_FONT: "default" });
  expect(root.dataset.interfaceFont).toBe("default");
  expect(JSON.parse(localStorage.getItem("coscribe-appearance")!).interfaceFont).toBe("default");
  localStorage.setItem("coscribe-appearance", JSON.stringify({ uiLanguage: "en" }));
  window.dispatchEvent(new StorageEvent("storage", { key: "coscribe-appearance" }));
  expect(root.lang).toBe("en");
  expect(root.dataset.interfaceFont).toBe("default");
  vi.unstubAllGlobals();
});

it.each([
  ["simplified-chinese", "inter"],
  ["segoe-ui", "system"],
  ["dyslexic", "inter"],
  ["unrecognised", "inter"],
  ["default", "default"],
  ["system", "system"],
])("restores the %s hint and server value as %s without rewriting it", async (stored, expected) => {
  vi.resetModules();
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {} }));
  updateConfig.mockClear();
  localStorage.setItem("coscribe-appearance", JSON.stringify({ uiLanguage: "en", interfaceFont: stored }));
  getConfig.mockResolvedValue({ COSCRIBE_UI_LANGUAGE: "en", COSCRIBE_INTERFACE_FONT: stored });
  const { startAppearance } = await import("./appearance");
  const root = document.documentElement;
  startAppearance();
  expect(root.dataset.interfaceFont).toBe(expected);
  await Promise.resolve();
  expect(root.dataset.interfaceFont).toBe(expected);
  expect(JSON.parse(localStorage.getItem("coscribe-appearance")!).interfaceFont).toBe(expected);
  expect(updateConfig).not.toHaveBeenCalled();
  vi.unstubAllGlobals();
});

it.each([
  ["en-US", true],
  ["zh-CN", true],
  ["zh-TW", false],
  ["ja-JP", false],
  ["ko-KR", false],
])("uses a locale-aware fallback for %s without changing the saved font", async (locale, preferSimplified) => {
  vi.resetModules();
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {} }));
  const language = vi.spyOn(navigator, "language", "get").mockReturnValue(locale);
  localStorage.setItem("coscribe-appearance", JSON.stringify({ uiLanguage: "en", interfaceFont: "default" }));
  getConfig.mockResolvedValue({ COSCRIBE_UI_LANGUAGE: "en", COSCRIBE_INTERFACE_FONT: "default" });
  updateConfig.mockResolvedValue({ rejected: {} });
  const { startAppearance, setAppearance } = await import("./appearance");
  const root = document.documentElement;
  startAppearance();
  await Promise.resolve();
  expect(root.dataset.interfaceFont).toBe("default");
  expect(root.hasAttribute("data-simplified-chinese")).toBe(preferSimplified);
  await setAppearance("uiLanguage", "zh-CN");
  expect(root.dataset.interfaceFont).toBe("default");
  expect(root.hasAttribute("data-simplified-chinese")).toBe(true);
  await setAppearance("interfaceFont", "system");
  expect(root.dataset.interfaceFont).toBe("system");
  await setAppearance("uiLanguage", "en");
  expect(root.dataset.interfaceFont).toBe("system");
  expect(root.hasAttribute("data-simplified-chinese")).toBe(preferSimplified);
  language.mockRestore();
  vi.unstubAllGlobals();
});
