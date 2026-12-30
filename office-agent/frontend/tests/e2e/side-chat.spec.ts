import { expect, test } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

test.use({ viewport: { width: 1440, height: 900 } });

test("a side chat answers beside the conversation, adds nothing to it and starts empty again", async ({ page }) => {
  await page.goto(freshThreadPath("side-chat"));
  await waitForConnected(page);
  await page.locator("textarea").first().fill("Reply with just the word ok.");
  await page.keyboard.press("Enter");
  // The session title can also be "OK", before or after the reply.
  const mainReply = page.getByTestId("chat-log").getByText("OK", { exact: true });
  await expect(mainReply).toHaveCount(1);

  await page.getByTitle("Side chat", { exact: true }).click();
  const panel = page.getByRole("region", { name: "Side chat", exact: true });
  await expect(panel.getByText("Coscribe sees this session. Nothing here is added to it.")).toBeVisible();
  const question = panel.getByLabel("Side question");
  await question.click();
  await expect(question).toBeFocused();
  await expect(question).toHaveValue("");
  const empty = await question.evaluate((el) => ({
    height: el.clientHeight,
    scrollHeight: el.scrollHeight,
  }));
  expect(empty.height).toBeGreaterThanOrEqual(32);
  expect(empty.scrollHeight).toBe(empty.height);
  await question.fill("First line\nSecond line");
  expect(await question.evaluate((el) => el.clientHeight)).toBeGreaterThan(empty.height);
  await question.fill("What did I ask?");
  await page.keyboard.press("Enter");
  await expect(panel.getByText("OK", { exact: true })).toBeVisible();
  await expect(page.getByText("What did I ask?")).toHaveCount(1);
  await expect(mainReply).toHaveCount(1);

  await page.reload();
  await waitForConnected(page);
  await expect(page.getByText("What did I ask?")).toHaveCount(0);
  await expect(mainReply).toHaveCount(1);
  await page.getByTitle("Side chat", { exact: true }).click();
  await expect(page.getByRole("region", { name: "Side chat", exact: true }).getByText("Ask about this conversation")).toBeVisible();
});
