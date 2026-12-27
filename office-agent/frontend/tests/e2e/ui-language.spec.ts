import { expect, test, type APIRequestContext } from "@playwright/test";
import { freshThreadPath } from "./helpers";

async function setLanguage(request: APIRequestContext, language: "en" | "zh-CN") {
  const result = await request.post("/api/config", { data: { updates: { COSCRIBE_UI_LANGUAGE: language } } });
  expect(await result.json()).toMatchObject({ rejected: {}, restart_required: false });
  expect((await (await request.get("/api/config")).json()).COSCRIBE_UI_LANGUAGE).toBe(language);
}

// All specs in this shard share the backend. Cleanup must work even if the page is gone.
test.afterEach(async ({ request }) => {
  await setLanguage(request, "en");
});

test("the main window opens in Chinese and keeps navigation in Chinese", async ({ page, request }) => {
  await setLanguage(request, "zh-CN");
  await page.goto(freshThreadPath("chinese-main"));
  await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await expect(button("设置")).toBeVisible();
  await button("固定侧栏").click();
  await expect(button("新建对话")).toBeVisible();
  await expect(button("资料空间")).toBeVisible();
  await button("搜索对话").click();
  await expect(page.getByPlaceholder("搜索对话")).toBeVisible();
  await button("筛选对话").click();
  await page.getByRole("menuitemradio", { name: "已归档", exact: true }).click();
  await button("定时任务").click();
  // The task page also has a New task dropdown. Check the standalone sidebar action.
  await expect(button("新建任务").and(page.locator("button:not([aria-expanded])"))).toBeVisible();
  await button("对话").click();
  await expect(button("新建对话")).toBeVisible();
});
