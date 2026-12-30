import { describe, expect, it } from "vitest";
import type { ProviderCatalogEntry } from "../../../types/settings";
import { formProblem, isOpenCodeGo, providerConnection } from "./catalog";
import type { ProviderForm } from "./ProviderPage";

const catalog = [{ name: "gemini", builtin: true }] as ProviderCatalogEntry[];
const form = (over: Partial<ProviderForm>): ProviderForm => ({
  name: "deepseek",
  baseUrl: "https://api.deepseek.com/v1",
  apiKey: "",
  models: ["deepseek-chat"],
  defaultModel: "deepseek-chat",
  ...over,
});

describe("formProblem", () => {
  it("asks for a key only when no key is saved", () => {
    expect(formProblem(form({}), catalog, false)).toBe("API key cannot be blank.");
    expect(formProblem(form({}), catalog, true)).toBeNull();
    expect(formProblem(form({ name: "gemini", baseUrl: "" }), catalog, true)).toBeNull();
  });

  it("needs a model turned on, or the model picker has nothing to offer", () => {
    expect(formProblem(form({ models: [], defaultModel: "" }), catalog, true)).toBe("Turn on at least one model.");
  });

  it("still needs a base URL for a custom provider with a saved key", () => {
    expect(formProblem(form({ baseUrl: " " }), catalog, true)).toBe("Base URL cannot be blank.");
  });
});

describe("extra request headers", () => {
  it("drops rows left blank and asks for a name where a value was typed", () => {
    const blank = form({ extraHeaders: [{ name: " ", value: "" }] });
    expect(formProblem(blank, catalog, true)).toBeNull();
    expect(providerConnection(blank).extra_headers).toEqual([]);
    expect(formProblem(form({ extraHeaders: [{ name: "", value: "x" }] }), catalog, true)).toBe(
      "Enter a name for each extra request header.",
    );
    expect(providerConnection(form({ extraHeaders: [{ name: " X-Team ", value: " a " }] })).extra_headers).toEqual([
      { name: "X-Team", value: "a" },
    ]);
  });

  it("leaves the saved headers alone for a form that has none", () => {
    expect(providerConnection(form({})).extra_headers).toBeUndefined();
  });

  it("recognises OpenCode Go's base URL", () => {
    expect(isOpenCodeGo("https://opencode.ai/inference/go")).toBe(true);
    expect(isOpenCodeGo("https://opencode.ai/inference/go/openai/v1/")).toBe(true);
    expect(isOpenCodeGo("https://opencode.ai/inference/gopher")).toBe(false);
    expect(isOpenCodeGo("https://example.com/inference/go")).toBe(false);
    expect(isOpenCodeGo("opencode.ai/inference/go")).toBe(false);
  });
});

it("asks for the missing key in Chinese without changing model identifiers", async () => {
  const { setLocale } = await import("../../../lib/i18n");
  try {
    setLocale("zh-CN");
    const value = form({});
    expect(formProblem(value, catalog, false)).toBe("请填写密钥。");
    expect(value.defaultModel).toBe("deepseek-chat");
  } finally {
    setLocale("en");
  }
});
