import { expect, test } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

test("Ctrl+F finds text in the conversation and steps through matches", async ({ page }) => {
  await page.goto(freshThreadPath("find"));
  await waitForConnected(page);
  const textarea = page.locator("textarea");
  await textarea.click();
  await textarea.fill("Reply with exactly: marmalade marmalade");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible({ timeout: 30_000 });

  await page.getByTestId("chat-log").click();
  await page.keyboard.press("Control+f");
  const find = page.getByLabel("Find in page");
  await expect(find).toBeFocused();
  await find.fill("marmalade");
  const search = page.getByRole("search");
  await expect(search).toContainText(/1\/[2-9]/);
  await page.keyboard.press("Enter");
  await expect(search).toContainText(/2\/[2-9]/);
  await page.keyboard.press("Shift+Enter");
  await expect(search).toContainText(/1\/[2-9]/);
  expect(await page.evaluate(() => CSS.highlights.has("coscribe-find"))).toBe(true);

  await page.keyboard.press("Escape");
  await expect(find).toHaveCount(0);
  expect(await page.evaluate(() => CSS.highlights.size)).toBe(0);
});

test("Ctrl+F highlights the original word after a length-changing lowercase letter", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("coscribe-tour-done", "1"));
  const sentence = "İstanbul office: Budget, then budget report";
  await page.routeWebSocket(/\/ws\//, (socket) => {
    socket.send(JSON.stringify({ type: "history", entries: [{ kind: "user", text: sentence }], has_older: false }));
  });
  await page.goto(freshThreadPath("find-unicode"));
  await page.getByText(sentence, { exact: true }).click();
  await page.keyboard.press("Control+f");
  const input = page.getByLabel("Find in page");
  const selected = () => page.evaluate(() =>
    Array.from(CSS.highlights.get("coscribe-find-current") ?? [], range => range.toString()));
  await input.fill("BUDGET");
  await expect.poll(selected).toEqual(["Budget"]);
  await input.press("Enter");
  await expect.poll(selected).toEqual(["budget"]);
  await input.fill("report");
  await expect.poll(selected).toEqual(["report"]);
  await input.press("Escape");
  expect(await page.evaluate(() => CSS.highlights.size)).toBe(0);
});
