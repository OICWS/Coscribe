import { expect, test } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

// Only a real browser moves the focus with Tab and keeps the page behind a modal out of reach.
test("the memory dialog keeps the keyboard inside and Escape never drops what was typed", async ({ page }) => {
  await page.route("**/api/threads/*/memory", (route) =>
    route.fulfill({ json: { workspace: "e2e", revision: "r1", goal: "", writable: true, auto: false, files: [] } }),
  );
  await page.goto(freshThreadPath("workspace-memory"));
  await waitForConnected(page);
  const picker = page.getByTitle("Choose this conversation's workspace");
  await picker.click();
  await page.getByRole("button", { name: "Memory", exact: true }).click();

  const dialog = page.locator("dialog", { has: page.getByRole("button", { name: "Close workspace" }) });
  const close = dialog.getByRole("button", { name: "Close workspace" });
  const goal = dialog.getByRole("textbox", { name: "Initial goal" });
  await expect(close).toBeFocused();
  await expect(goal).toBeEditable();
  await page.keyboard.press("Shift+Tab");
  await expect(dialog.getByRole("textbox", { name: "Tell Coscribe what to change or remove" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(close).toBeFocused();
  for (let stop = 0; stop < 12; stop += 1) {
    await page.keyboard.press("Tab");
    expect(await dialog.evaluate((element) => element.contains(document.activeElement))).toBe(true);
  }

  await goal.fill("Finish the report");
  const question = page.getByRole("dialog", { name: "Discard unsaved changes?" });
  // Several in a row: the browser lets a page keep its own dialog open only once per real input.
  for (let time = 0; time < 3; time += 1) {
    await page.keyboard.press("Escape");
    await expect(question.getByRole("button", { name: "Cancel" })).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(question).toHaveCount(0);
    await expect(goal).toHaveValue("Finish the report");
    await expect(goal).toBeFocused();
  }
  await page.keyboard.press("Escape");
  await question.getByRole("button", { name: "Discard changes" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(picker).toBeFocused();
});

test("a rule's choices and its question open over the rule editor", async ({ page }) => {
  await page.route("**/api/threads/*/rules", (route) =>
    route.fulfill({ json: { workspace: "e2e", revision: "r1", editable: true, windows: false, rules: [] } }),
  );
  await page.goto(freshThreadPath("workspace-rules"));
  await waitForConnected(page);
  await page.getByTitle("Choose this conversation's workspace").click();
  await page.getByRole("button", { name: "Rules", exact: true }).click();
  await page.getByRole("button", { name: "Add a rule" }).click();

  const editor = page.getByRole("dialog", { name: "Add a rule" });
  await expect(editor.getByRole("textbox", { name: "Description" })).toBeFocused();
  await editor.getByRole("button", { name: "Action", exact: true }).click();
  await page.getByRole("menuitemradio", { name: "Write a file" }).click();
  await expect(editor.getByRole("button", { name: "Action", exact: true })).toHaveText("Write a file");
  await editor.getByRole("textbox", { name: "Description" }).fill("Reports");

  const question = page.getByRole("dialog", { name: "Discard unsaved changes?" });
  for (let time = 0; time < 3; time += 1) {
    await page.keyboard.press("Escape");
    await expect(question.getByRole("button", { name: "Cancel" })).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(question).toHaveCount(0);
    await expect(editor.getByRole("textbox", { name: "Description" })).toHaveValue("Reports");
  }
  await page.keyboard.press("Escape");
  await question.getByRole("button", { name: "Discard changes" }).click();
  await expect(editor).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Add a rule" })).toBeVisible();
});
