import { expect, test as base, type Page } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

async function layout(page: Page) {
  return (await (await page.request.get("/api/config")).json()).COSCRIBE_PANEL_LAYOUT;
}

async function setLayout(page: Page, value: string) {
  const saved = await page.request.post("/api/config", { data: { updates: { COSCRIBE_PANEL_LAYOUT: value } } });
  expect(saved).toBeOK();
  expect((await saved.json()).rejected).toEqual({});
}

// Appearance is shared by every browser on this server, even across fresh test contexts.
const test = base.extend({
  page: async ({ page }, runTest) => {
    const original = (await layout(page)) ?? "flexible";
    try {
      if (original !== "flexible") await setLayout(page, "flexible");
      await runTest(page);
    } finally {
      if ((await layout(page)) !== original) await setLayout(page, original);
    }
  },
});

test.use({ viewport: { width: 1366, height: 768 } });

const tabs = (page: Page) => page.getByRole("tablist", { name: "Side panel" });
const panel = (page: Page, id: string) => page.locator(`[data-panel="${id}"]`);
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });

async function sendMessage(page: Page) {
  await waitForConnected(page);
  await page.locator("textarea").fill("Reply with just OK.");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("chat-log").getByText("OK", { exact: true })).toBeVisible();
}

async function changeLayout(page: Page, from: string, to: string) {
  await button(page, "Settings").click();
  await expect(page.getByText("Panel layout", { exact: true })).toBeVisible();
  await expect(button(page, from)).toHaveAttribute("aria-pressed", "true");
  await button(page, to).click();
  await expect.poll(() => layout(page)).toBe(to.toLowerCase());
  await button(page, "Close settings").click();
}

async function resizePanel(page: Page, delta: number) {
  const rect = await page.getByRole("separator", { name: "Resize side panel" }).boundingBox();
  if (!rect) throw new Error("Missing side panel separator");
  const x = rect.x + rect.width / 2;
  await page.mouse.move(x, rect.y + 50);
  await page.mouse.down();
  await page.mouse.move(x - delta, rect.y + 50, { steps: 4 });
  await page.mouse.up();
}

test("the side panel switches tools in place, keeps a draft and restores the flexible layout", async ({ page }) => {
  await page.setViewportSize({ width: 2100, height: 900 });
  await page.goto(freshThreadPath("panel-layout"));
  await sendMessage(page);
  await page.getByTitle("Show task details").click();
  await button(page, "Side chat").click();
  const question = page.getByLabel("Side question");
  await question.fill("Keep this draft");
  await button(page, "Expand Task details").hover();
  await page.getByRole("menuitem", { name: "Move to the left" }).click();
  await expect.poll(() => panel(page, "task").evaluate((el) => el.getBoundingClientRect().left)).toBeLessThan(20);
  const initial = await panel(page, "task").boundingBox();
  await changeLayout(page, "Flexible", "Tabbed");
  await resizePanel(page, 100);
  await expect(tabs(page).getByRole("tab")).toHaveCount(2);
  await button(page, "Open panel").click();
  await page.getByRole("menuitem", { name: "Browser", exact: true }).click();
  const browser = panel(page, "browser");
  await expect(browser).toBeVisible();
  const box = await browser.boundingBox();
  await expect(panel(page, "task")).toBeHidden();
  await expect(panel(page, "side")).toBeHidden();

  await button(page, "Side chat").click();
  await expect(tabs(page).getByRole("tab", { selected: true })).toHaveAccessibleName("Side chat");
  await expect(question).toHaveValue("Keep this draft");
  await expect(browser).toBeAttached();
  await expect(browser).toBeHidden();
  expect(await panel(page, "side").boundingBox()).toEqual(box);
  await tabs(page).getByRole("tab", { name: "Browser", exact: true }).click();
  await expect(browser).toBeVisible();
  await button(page, "Close Browser").click();
  await expect(browser).toHaveCount(0);
  await changeLayout(page, "Tabbed", "Flexible");
  await expect(tabs(page)).toHaveCount(0);
  await expect(question).toBeVisible();
  await expect(question).toHaveValue("Keep this draft");
  await expect(panel(page, "task")).toBeVisible();
  expect(await panel(page, "task").boundingBox()).toEqual(initial);
});

test("selecting a remembered Task details tab keeps its place and leaves the flexible preference intact", async ({ page }) => {
  await page.goto(freshThreadPath("panel-preference"));
  await sendMessage(page);
  await page.getByTitle("Show task details").click();
  await changeLayout(page, "Flexible", "Tabbed");
  await page.reload();
  await waitForConnected(page);
  const first = tabs(page).getByRole("tab").first();
  await expect(first).toHaveAccessibleName("Task details");
  await button(page, "Side chat").click();
  await first.click();
  await expect(first).toHaveAccessibleName("Task details");
  await expect(first).toHaveAttribute("aria-selected", "true");
  await button(page, "Close Task details").click();
  await expect(first).toHaveAccessibleName("Side chat");
  expect(await page.evaluate(() => localStorage.getItem("coscribe.taskDetailsOpen"))).toBe("true");
});

test("the resized side panel keeps its tabs and collapsed state per conversation", async ({ page }) => {
  await setLayout(page, "tabbed");
  await page.goto(freshThreadPath("panel-threads"));
  await sendMessage(page);
  await page.getByTitle("Pin navigation open").click();
  await button(page, "Side chat").click();
  await button(page, "Background tasks").click();
  const width = () => panel(page, "background").evaluate((node) => node.clientWidth);
  const before = await width();
  await resizePanel(page, 60);
  await expect.poll(width).toBeGreaterThan(before);
  const resized = await width();
  await button(page, "Hide side panel").click();
  await expect(tabs(page)).toBeHidden();

  await button(page, "New session").click();
  await sendMessage(page);
  await button(page, "Files").click();
  await expect(tabs(page).getByRole("tab")).toHaveCount(1);
  await expect(panel(page, "files")).toBeVisible();
  await resizePanel(page, -40);
  await expect.poll(() => panel(page, "files").evaluate((node) => node.clientWidth)).not.toBe(resized);
  await page.goBack();
  await waitForConnected(page);
  await button(page, "Show side panel").click();
  await expect(tabs(page).getByRole("tab")).toHaveCount(2);
  await expect(tabs(page).getByRole("tab", { selected: true })).toHaveAccessibleName("Background tasks");
  await expect.poll(width).toBe(resized);
});

test("a narrow side panel can be expanded, emptied and reopened without trapping the conversation", async ({ page }) => {
  await setLayout(page, "tabbed");
  await page.goto(freshThreadPath("panel-narrow"));
  await sendMessage(page);
  await button(page, "Show side panel").click();
  await page.getByRole("menuitem", { name: "Side chat", exact: true }).click();
  await button(page, "Open panel").click();
  await page.getByRole("menuitem", { name: "Plan", exact: true }).click();
  await page.setViewportSize({ width: 590, height: 700 });
  await expect(page.getByRole("separator", { name: "Resize side panel" })).toBeHidden();
  await tabs(page).getByRole("tab", { name: "Plan" }).press("ArrowLeft");
  await expect(panel(page, "side")).toBeVisible();
  await button(page, "Expand Side chat").click();
  await expect(page.getByTestId("chat-log")).toBeHidden();
  await button(page, "Open panel").click();
  await page.keyboard.press("Escape");
  await expect(button(page, "Restore Side chat")).toBeVisible();
  await button(page, "Restore Side chat").click();
  await button(page, "Close Side chat").click();
  await expect(panel(page, "plan")).toBeVisible();
  await button(page, "Close Plan").click();
  await expect(tabs(page)).toHaveCount(0);
  await expect(page.getByTestId("chat-log")).toBeVisible();
  await button(page, "Show side panel").click();
  await page.getByRole("menuitem", { name: "Files", exact: true }).click();
  await expect(panel(page, "files")).toBeVisible();
  await button(page, "Collapse side panel").click();
  await expect(panel(page, "files")).toBeHidden();
});
