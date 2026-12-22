import { expect, test, type Page } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

/** Records, from the first paint on, whether anything visible said the conversation was loading:
 * the old bar's text outside the screen-reader-only status, or the conversation's drawn skeleton. */
async function watchForLoading(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const seen = { bar: false, skeleton: false };
    (window as unknown as { __loading: typeof seen }).__loading = seen;
    const check = () => {
      for (const el of document.querySelectorAll("body *")) {
        if (el.closest(".sr-only") || !(el instanceof HTMLElement) || el.offsetParent === null) continue;
        if (el.childElementCount === 0 && el.textContent?.includes("Loading conversation")) seen.bar = true;
        if (el.dataset.testid === "conversation-skeleton" && el.childElementCount > 0) seen.skeleton = true;
      }
    };
    new MutationObserver(check).observe(document, { childList: true, subtree: true, characterData: true });
  });
}

const sawLoading = (page: Page) => page.evaluate(() => (window as unknown as { __loading: { bar: boolean; skeleton: boolean } }).__loading);

test("New session opens its empty page with no loading bar or skeleton", async ({ page }) => {
  await watchForLoading(page);
  await page.goto(freshThreadPath("loading-new"));
  await waitForConnected(page);
  await page.getByTitle("Pin navigation open").click();
  await page.evaluate(() => Object.assign((window as unknown as { __loading: object }).__loading, { bar: false, skeleton: false }));
  await page.getByRole("button", { name: "New session", exact: true }).click();
  await expect(page.locator("h1")).not.toHaveText("");
  await expect(page.locator("textarea")).toBeVisible();
  expect(await sawLoading(page)).toEqual({ bar: false, skeleton: false });
});

test("an existing conversation shows its skeleton until its history arrives", async ({ page }) => {
  const path = freshThreadPath("loading-old");
  await page.goto(path);
  await waitForConnected(page);
  await page.locator("textarea").fill("Reply with just OK.");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible({ timeout: 30_000 });

  // Hold back what the server sends so the wait lasts long enough to see.
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.routeWebSocket(/\/ws\//, (ws) => {
    const server = ws.connectToServer();
    server.onMessage((message) => void held.then(() => ws.send(message)));
    ws.onMessage((message) => server.send(message));
  });
  await page.reload();
  const skeleton = page.getByTestId("conversation-skeleton");
  await expect(skeleton.locator("span").first()).toBeVisible();
  await expect(page.getByText("Retry conversation")).toHaveCount(0);
  release();
  await expect(skeleton).toHaveCount(0);
  await expect(page.getByText("Reply with just OK.")).toBeVisible();
});
