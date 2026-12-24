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
  getConfig.mockResolvedValue({ COSCRIBE_UI_LANGUAGE: null });
  startAppearance();
  expect(root.lang).toBe("zh-CN");
  expect(root.dataset.interfaceFont).toBe("simplified-chinese");
  expect(root.hasAttribute("data-default-font")).toBe(true);
  await Promise.resolve();
  expect(root.lang).toBe("en");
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
  expect(root.hasAttribute("data-default-font")).toBe(false);
  expect(root.lang).toBe("zh-CN");

  await setAppearance("interfaceFont", "segoe-ui");
  expect(updateConfig).toHaveBeenLastCalledWith({ COSCRIBE_INTERFACE_FONT: "segoe-ui" });
  expect(root.dataset.interfaceFont).toBe("segoe-ui");
  expect(root.hasAttribute("data-default-font")).toBe(false);
  expect(JSON.parse(localStorage.getItem("coscribe-appearance")!).interfaceFont).toBe("segoe-ui");
  localStorage.setItem("coscribe-appearance", JSON.stringify({ uiLanguage: "en" }));
  window.dispatchEvent(new StorageEvent("storage", { key: "coscribe-appearance" }));
  expect(root.lang).toBe("en");
  vi.unstubAllGlobals();
});
