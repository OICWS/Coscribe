import { expect, test } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

test("approval-gated tool call: approve card appears, approving runs the tool and finishes the turn", async ({
  page,
}) => {
  // New conversations start in Auto, where a reviewer model decides
  // instead of asking; the mode pill only appears once a conversation
  // has started, so this sets the default instead.
  const setDefaultMode = (mode: string) =>
    page.request.post("/api/config", { data: { updates: { COSCRIBE_DEFAULT_PERMISSION_MODE: mode } } });
  await setDefaultMode("manual");
  await page.goto(freshThreadPath("approval"));
  await waitForConnected(page);
  const textarea = page.locator("textarea");
  await textarea.click();
  await textarea.fill(
    "Please create a file named e2e-approval-test.txt in the workspace with the text 'hi' using your file tools.",
  );
  await page.keyboard.press("Enter");

  await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeVisible({ timeout: 30_000 });
  // The card's title is the action alone; its buttons say it waits for approval.
  await expect(page.locator("[data-waiting]").getByText("Write e2e-approval-test.txt")).toBeVisible();
  await page.getByRole("button", { name: "Approve", exact: true }).click();

  // Once approved and run, the card folds into the tool row it became.
  await expect(page.getByTestId("chat-log").getByText("Wrote e2e-approval-test.txt")).toBeVisible({ timeout: 20_000 });
  // reducer.ts's tool_result case merges an approved call's result onto
  // the *same* approval item rather than pushing a second "tool" one, so
  // the row never names the same edit twice.
  await expect(page.getByText("Wrote e2e-approval-test.txt, Wrote e2e-approval-test.txt")).not.toBeVisible();
  // The tool result still needs a second real model turn (the follow-up
  // summary) before turnInFlight clears -- two chained LLM calls, longer
  // timeout than a single-turn reply.
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("button", { name: "Manual", exact: true })).toBeVisible();
  await setDefaultMode("auto");
});

test("a script's approval card says whether the script will run isolated", async ({ page }) => {
  await page.request.post("/api/config", { data: { updates: { COSCRIBE_DEFAULT_PERMISSION_MODE: "manual" } } });
  try {
    await page.goto(freshThreadPath("approval-isolation"));
    await waitForConnected(page);
    await page.locator("textarea").fill('[[stub-tool run_python_script {"script":"print(1)","description":"Print one"}]]');
    await page.keyboard.press("Enter");
    await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeVisible({ timeout: 30_000 });
    // The runner is Linux, where there is no container: the card must not promise one.
    await expect(page.getByText("Not isolated", { exact: true })).toBeVisible();
    // The why waits for the pointer, so the card stays short.
    const why = page.getByRole("tooltip").filter({ hasText: "Isolation needs Windows" });
    await expect(why).toHaveCSS("opacity", "0");
    await page.getByText("Not isolated", { exact: true }).hover();
    await expect(why).toHaveCSS("opacity", "1");
    await page.getByRole("button", { name: "Deny", exact: true }).click();
    // One row for the one refused script, and nothing that says it ran or failed.
    const log = page.getByTestId("chat-log");
    await expect(log.getByText("Not allowed to run a command: Print one", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Send" })).toBeVisible({ timeout: 30_000 });
    await expect(log.getByText(/Failed to run a command|Ran a command/)).toHaveCount(0);
  } finally {
    await page.request.post("/api/config", { data: { updates: { COSCRIBE_DEFAULT_PERMISSION_MODE: "auto" } } });
  }
});
