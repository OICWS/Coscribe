import { expect, test } from "@playwright/test";

test("Discover lists providers with their logos, and a provider's page offers its key link and form", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Settings" }).click();
  await page.getByText("Providers", { exact: true }).first().click();

  await page.getByRole("button", { name: "Discover", exact: true }).first().click();
  for (const name of ["Anthropic", "OpenAI", "Google Gemini", "DeepSeek", "Qwen", "OpenRouter", "Ollama"]) {
    const card = page.getByRole("button", { name: `Open ${name}` });
    await expect(card).toBeVisible();
    // The provider's own logo, not a letter.
    await expect(card.locator("img")).toHaveCount(1);
  }

  await page.getByRole("textbox", { name: "Search providers" }).fill("qwen");
  await expect(page.getByRole("button", { name: "Open DeepSeek" })).toHaveCount(0);
  await page.getByRole("button", { name: "Open Qwen" }).click();

  await expect(page.getByText("Qwen", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Get an API key" })).toHaveAttribute("href", /aliyun/);
  await expect(page.getByRole("textbox", { name: "Base URL" })).toHaveValue(/dashscope\.aliyuncs\.com/);
  await expect(page.getByRole("button", { name: "Add provider" })).toBeVisible();
});

test("Paid web search discloses prices and saves the server-confirmed switch", async ({ page }) => {
  const key = "COSCRIBE_PAID_WEB_SEARCH_ENABLED";
  const stored = () => page.evaluate(async (k) => (await (await fetch("/api/config")).json())[k], key);
  await page.goto("/");
  await page.getByRole("button", { name: "Settings" }).click();
  await page.locator("nav").getByRole("button", { name: "Providers", exact: true }).click();
  const toggle = page.getByRole("switch", { name: "Use paid search from my chat model provider" });
  await expect(toggle).toBeEnabled();
  await expect(page.getByText(/On by default.*model selected in this chat/)).toBeVisible();
  await expect(page.getByText("DeepSeek charges US$0.75 per 1,000 successful searches. Empty results and failures are free.")).toBeVisible();
  await expect(page.getByText("Z.AI (international) charges US$0.01 per search.")).toBeVisible();
  await expect(page.getByText(/WebFetch may still use the existing separately billed DeepSeek fallback/)).toBeVisible();
  const original = await stored();
  expect(["true", "false"]).toContain(original);
  const next = original === "true" ? "false" : "true";
  try {
    await expect(toggle).toHaveAttribute("aria-checked", original);
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-checked", next);
    await expect(toggle).toBeEnabled();
    expect(await stored()).toBe(next);
    await page.getByRole("button", { name: "Close settings" }).click();
    await page.getByRole("button", { name: "Settings" }).click();
    await page.locator("nav").getByRole("button", { name: "Providers", exact: true }).click();
    await expect(toggle).toHaveAttribute("aria-checked", next);
    await page.route("**/api/config", async (route) => {
      if (route.request().method() === "POST") await route.fulfill({ status: 503, body: "Unavailable" });
      else await route.continue();
    });
    await toggle.click();
    await expect(page.getByRole("alert").filter({ hasText: "Could not confirm whether paid search is on or off." })).toBeVisible();
    await expect(toggle).toHaveCount(0);
    await page.unroute("**/api/config");
    await page.getByRole("button", { name: "Check again" }).click();
    await expect(toggle).toHaveAttribute("aria-checked", next);
    expect(await stored()).toBe(next);
  } finally {
    await page.unroute("**/api/config");
    await page.evaluate(async ({ key, original }) => {
      await fetch("/api/config", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ updates: { [key]: original } }) });
    }, { key, original });
  }
});
