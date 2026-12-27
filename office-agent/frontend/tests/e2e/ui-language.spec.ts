import { expect, test, type APIRequestContext } from "@playwright/test";
import { freshThreadPath } from "./helpers";
import { WORKSPACE, dragOnSlide, freshDeckName, openSectionDeck, partsOf, settled } from "./slides-helpers";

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

for (const zh of [false, true]) {
  test(`undo my slide edits in ${zh ? "Chinese" : "English"}`, async ({ page, request }) => {
    test.skip(!WORKSPACE, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");
    const name = freshDeckName();
    await openSectionDeck(page, name);
    const read = async () => (await partsOf(page, name, 0))?.source;
    const before = await read();
    await dragOnSlide(page, [1350, 185], [1450, 235]);
    await settled(page);
    const edited = await read();
    expect(edited).toBeTruthy();
    expect(edited).not.toEqual(before);
    if (zh) {
      await setLanguage(request, "zh-CN");
      await page.reload();
      await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
      await page.getByRole("button", { name: `${name}.pptx 已读取` }).click();
      await page.getByRole("button", { name: "展开查看器" }).click();
    }
    const menu = page.locator('button[aria-haspopup="menu"]').filter({ hasText: name });
    const nav = page.locator('[data-tour="sidebar"]');
    await expect(nav).toBeVisible();
    await expect.poll(async () => {
      const [side, title] = await Promise.all([nav.boundingBox(), menu.boundingBox()]);
      return side && title && title.x >= side.x + side.width + 4;
    }).toBe(true);
    const label = zh ? "撤回我的修改" : "Undo my edits";
    const dialog = page.getByRole("dialog", { name: zh ? "撤回我的修改？" : "Undo my edits?" });
    const open = async () => {
      await expect(page.getByRole("button", { name: zh ? "撤销" : "Undo", exact: true })).toBeEnabled();
      await menu.click();
      await expect(page.getByRole("menu")).toBeVisible();
      const action = page.getByRole("menuitem", { name: label, exact: true });
      await expect(action).toBeEnabled();
      await expect(action.locator("svg")).toBeVisible();
      await action.click();
      await expect(dialog).toHaveAccessibleDescription(zh ? /Coscribe 上次保存.*重做/ : /Coscribe last saved.*Redo/);
      await expect(dialog.getByRole("button", { name: zh ? "取消" : "Cancel" })).toBeFocused();
    };
    await open();
    await page.keyboard.press("Escape");
    await expect(dialog).not.toBeVisible();
    expect(await read()).toEqual(edited);
    await open();
    await dialog.getByRole("button", { name: zh ? "取消" : "Cancel" }).click();
    expect(await read()).toEqual(edited);
    await open();
    await dialog.getByRole("button", { name: label }).click();
    await expect.poll(read).toEqual(before);
    const notice = page.getByRole("status", { name: zh ? "幻灯片保存状态" : "Slide save" });
    await expect(notice).toContainText(zh ? "已撤回你的修改" : "Your edits were undone");
    await page.getByRole("button", { name: zh ? "重做" : "Redo", exact: true }).click();
    await expect.poll(read).toEqual(edited);
  });
}
