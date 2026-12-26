import { expect, test, type Page } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

test.use({ viewport: { width: 1440, height: 900 } });

const box = async (page: Page, name: string) => {
  const found = await page.getByRole("region", { name, exact: true }).boundingBox();
  if (!found) throw new Error(`no ${name} panel`);
  return found;
};

test("Task Details stays closed when the conversation gets a task list", async ({ page }) => {
  await page.goto(freshThreadPath("task-details-default"));
  await waitForConnected(page);
  await page.locator("textarea").fill('plan [[stub-tool TaskCreate {"content":"Draft the memo"}]]');
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("chat-log").getByText("Draft the memo", { exact: true })).toBeVisible();

  const details = page.getByRole("region", { name: "Task details", exact: true });
  await expect(details).toBeHidden();
  await page.getByTitle("Show task details").click();
  await expect(details).toBeVisible();
  await expect(details.getByText("Open plan", { exact: true })).toBeVisible();
  await page.reload();
  await waitForConnected(page);
  await expect(details).toBeVisible();
  await page.getByTitle("Hide task details").click();
  await expect(details).toBeHidden();
  await page.reload();
  await waitForConnected(page);
  await expect(details).toBeHidden();
});

test("panels open together, move by dragging and from the menu, and fill the window", async ({ page }) => {
  await page.goto(freshThreadPath("panels"));
  await page.evaluate(() => localStorage.removeItem("coscribe.panelLayout"));
  await page.reload();
  await waitForConnected(page);
  await page.locator("textarea").fill("Reply with just the word ok.");
  await page.keyboard.press("Enter");

  await page.getByTitle("Show task details").click();
  await page.getByTitle("Background tasks", { exact: true }).click();
  const task = await box(page, "Task details");
  const background = await box(page, "Background tasks");
  expect(background.x).toBeGreaterThan(task.x + task.width - 1);

  // Dragged by its header onto the lower part of Task details: below it.
  await page.mouse.move(background.x + 60, background.y + 22);
  await page.mouse.down();
  await page.mouse.move(background.x + 90, background.y + 60, { steps: 4 });
  await page.mouse.move(task.x + task.width / 2, task.y + task.height - 30, { steps: 10 });
  await page.mouse.up();
  await expect(async () => {
    const [t, b] = [await box(page, "Task details"), await box(page, "Background tasks")];
    expect(Math.abs(b.x - t.x)).toBeLessThan(2);
    expect(b.y).toBeGreaterThan(t.y + t.height - 1);
  }).toPass();

  // From the expand button's menu: along the left of everything.
  await page.getByRole("button", { name: "Expand Background tasks" }).hover();
  await page.getByRole("menuitem", { name: "Move to the left" }).click();
  await expect(async () => {
    const [t, b] = [await box(page, "Task details"), await box(page, "Background tasks")];
    expect(b.x + b.width).toBeLessThan(t.x);
  }).toPass();

  // Clicked, the expand button fills the window; Escape gives the conversation back.
  await page.getByRole("button", { name: "Expand Task details" }).click();
  await expect(page.getByRole("region", { name: "Background tasks", exact: true })).toBeHidden();
  expect((await box(page, "Task details")).width).toBeGreaterThan(1300);
  await page.mouse.move(700, 450);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("region", { name: "Background tasks", exact: true })).toBeVisible();

  // The arrangement and the last Task Details preference are kept on this computer.
  await page.reload();
  await waitForConnected(page);
  await expect(page.getByRole("region", { name: "Task details", exact: true })).toBeVisible();
  await page.getByTitle("Background tasks", { exact: true }).click();
  await expect(async () => {
    const [t, b] = [await box(page, "Task details"), await box(page, "Background tasks")];
    expect(b.x + b.width).toBeLessThan(t.x);
  }).toPass();
});

test("a panel dropped on the conversation's left half sits left of it, and the conversation moves over", async ({ page }) => {
  await page.goto(freshThreadPath("panels-left"));
  await page.evaluate(() => localStorage.removeItem("coscribe.panelLayout"));
  await page.reload();
  await waitForConnected(page);
  await page.locator("textarea").fill("Reply with just the word ok.");
  await page.keyboard.press("Enter");
  await page.getByTitle("Background tasks", { exact: true }).click();
  const background = await box(page, "Background tasks");
  const before = await page.getByTestId("chat-log").boundingBox();

  await page.mouse.move(background.x + 60, background.y + 22);
  await page.mouse.down();
  await page.mouse.move(background.x + 20, background.y + 80, { steps: 4 });
  await page.mouse.move(200, 450, { steps: 12 });
  // Before the button is let go, the conversation already shows where it will be.
  await expect(async () => {
    expect((await page.getByTestId("chat-log").boundingBox())!.x).toBeGreaterThan(before!.x + 100);
  }).toPass();
  await page.mouse.up();

  await expect(async () => {
    const [b, chat] = [await box(page, "Background tasks"), await page.getByTestId("chat-log").boundingBox()];
    expect(b.x + b.width).toBeLessThan(chat!.x + 1);
  }).toPass();
});

for (const lateFailure of [false, true]) {
test(`the pending Excel preview respects the latest worksheet tab click (late failure: ${lateFailure})`, async ({ page }) => {
  const { fileURLToPath } = await import("node:url");
  const { readFileSync } = await import("node:fs");
  const name = `quotes-${crypto.randomUUID().slice(0, 8)}.xlsx`;
  const bytes = readFileSync(fileURLToPath(new URL("./fixtures/supplier-quotes.xlsx", import.meta.url)));
  await page.goto(freshThreadPath("latest-sheet"));
  await waitForConnected(page);
  await page.locator('input[type="file"]').first().setInputFiles({ name, mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buffer: bytes });
  await page.getByRole("button", { name: `Open ${name}`, exact: true }).click();
  const dialog = page.getByRole("dialog", { name });
  const preview = dialog.getByRole("region", { name: "Excel preview" });
  const detail = preview.getByRole("button", { name: "报价明细", exact: true });
  const summary = preview.getByRole("button", { name: "供应商汇总", exact: true });
  await expect(preview.getByRole("grid", { name: "报价明细" })).toBeVisible();
  let signal!: () => void, release!: () => void, delivered!: () => void;
  const gotSheet = new Promise<void>(resolve => { signal = resolve; });
  const gate = new Promise<void>(resolve => { release = resolve; });
  const settled = new Promise<void>(resolve => { delivered = resolve; });
  await page.route(url => url.pathname === "/api/attachment/xlsx" && url.searchParams.get("sheet") === "供应商汇总", async route => {
    const response = await route.fetch();
    signal();
    await gate;
    try {
      await route.fulfill(lateFailure ? { status: 503, json: { error: "Sheet temporarily unavailable" } } : { response });
    } finally { delivered(); }
  }, { times: 1 });
  try {
    await summary.click();
    await gotSheet;
    await expect(summary).toHaveAttribute("aria-busy", "true");
    await detail.click();
    release();
    await settled;
    await expect(preview).toHaveAttribute("aria-busy", "false");
    await expect(preview.getByRole("grid", { name: "报价明细" })).toBeVisible();
    await expect(detail).toHaveAttribute("aria-pressed", "true");
    await summary.click();
    await expect(preview.getByRole("grid", { name: "供应商汇总" })).toBeVisible();
    await expect(preview.getByRole("figure", { name: "供应商含税报价" })).toBeVisible();
  } finally {
    release();
    await page.unrouteAll({ behavior: "wait" });
  }
});
}
