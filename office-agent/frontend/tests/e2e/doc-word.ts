import { execFileSync } from "node:child_process";
import { expect, test, type Page } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

const name = "pickup-handoff.md";
const content = `---
coscribe: doc
---

# Pickup handoff

Confirmed collection: 10:00.

Do not release the second crate.

| Stock | Count |
| --- | --- |
| Crates | 2 |
`;

async function exportWord(page: Page) {
  await page.locator(`button[aria-haspopup="menu"][title$="${name}"]`).click();
  await page.getByRole("menuitem", { name: /^Export as Word/ }).click();
}

async function checkDownload(page: Page, release?: () => void) {
  const download = page.waitForEvent("download");
  // Release a held write only after the menu action has run.
  await exportWord(page);
  release?.();
  const file = await (await download).path();
  const read = execFileSync("python", ["-c", `
import json, sys
from docx import Document
doc = Document(sys.argv[1])
print(json.dumps([[p.text for p in doc.paragraphs], [[c.text for c in r.cells] for r in doc.tables[0].rows]]))
`, file], { encoding: "utf8" });
  const [lines, rows] = JSON.parse(read);
  expect(lines).toContain("Confirmed collection: 14:30.");
  expect(lines.join(" ")).not.toContain("10:00");
  expect(lines).toContain("Do not release the second crate.");
  expect(rows).toEqual([["Stock", "Count"], ["Crates", "2"]]);
}

test.describe("Word handoff", () => {
  test.skip(!process.env.COSCRIBE_E2E_WORKSPACE);
  test.use({ viewport: { width: 1600, height: 1000 } });

  test.beforeEach(async ({ page }) => {
    await page.goto(freshThreadPath("pickup"));
    await waitForConnected(page);
    await page.locator("textarea").fill(`write it [[stub-tool write_file ${JSON.stringify({ path: `pickup-${Date.now()}/${name}`, content })}]] [[stub-say done]]`);
    await page.keyboard.press("Enter");
    await page.getByRole("button", { name: "pickup-handoff Document · .md" }).click();
    await page.locator(".doc-editor p", { hasText: "10:00" }).click();
    await page.keyboard.press("End");
    await page.keyboard.press("ArrowLeft");
    for (let i = 0; i < 5; i++) await page.keyboard.press("Shift+ArrowLeft");
    await page.keyboard.insertText("14:30");
    await expect(page.locator("#doc-save-state")).toHaveText("Unsaved changes");
  });

  for (const prior of [false, true]) {
    test(`pending and saved exports contain the correction (prior save: ${prior})`, async ({ page }) => {
      let release!: () => void;
      const gate = new Promise<void>((resolve) => { release = resolve; });
      await page.route("**/doc/blocks", async (route) => {
        await gate;
        await route.continue();
      });
      const saving = page.waitForRequest("**/doc/blocks");
      if (prior) {
        await page.keyboard.press("Backspace");
        await page.keyboard.insertText("1");
        await saving;
        await page.keyboard.press("Backspace");
        await page.keyboard.insertText("0");
      }
      await Promise.all([checkDownload(page, release), saving]);
      await checkDownload(page);
    });
  }

  for (const status of [500, 409]) {
    test(`save ${status} stops the download`, async ({ page }) => {
      const downloads: string[] = [];
      page.on("download", (d) => downloads.push(d.suggestedFilename()));
      await page.route("**/doc/blocks", (route) => route.fulfill({ status, json: { error: "Save refused" } }));
      await exportWord(page);
      await expect(page.getByRole("alert").filter({ hasText: "Word export stopped" })).toBeVisible({ timeout: 4000 });
      expect(downloads).toEqual([]);
    });
  }
});
