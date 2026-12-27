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
  const conversion = page.waitForRequest("**/doc/export");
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
  expect(lines).toContain("Pickup handoff");
  expect(lines.join(" ")).not.toContain("10:00");
  expect(lines).toContain("Do not release the second crate.");
  expect(rows).toEqual([["Stock", "Count"], ["Crates", "2"]]);
  return (await conversion).postDataJSON().version;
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
  });

  test("#1609 keyboard selection survives pending focus reconciliation", async ({ page }) => {
    const editable = page.locator('.doc-editor[contenteditable="true"][aria-label="Document"]');
    const line = editable.locator("p", { hasText: "10:00" });
    await expect(line).toBeVisible();
    await expect(page.locator("#doc-save-state")).toHaveText("Saved");
    // Capture the real ProseMirror focus task. Release it between the browser's
    // ArrowLeft and the selectionchange that would tell the editor about it.
    const gate = await editable.evaluateHandle((root) => {
      const editor = (root as HTMLElement & { editor: import("@tiptap/core").Editor }).editor;
      const schedule = window.setTimeout;
      let reconcile: (() => void) | undefined;
      root.addEventListener("focus", () => {
        window.setTimeout = (fn, ms, ...args) => {
          if (ms === 20 && typeof fn === "function") {
            reconcile = () => fn(...args);
            return 0;
          }
          return schedule(fn, ms, ...args);
        };
      }, { capture: true, once: true });
      root.addEventListener("focusin", () => { window.setTimeout = schedule; }, { once: true });
      const hold = (event: Event) => event.stopImmediatePropagation();
      return {
        offsets: () => [getSelection()!.focusOffset, editor.state.selection.$head.parentOffset],
        hold: () => document.addEventListener("selectionchange", hold, true),
        release() {
          document.removeEventListener("selectionchange", hold, true);
          if (!reconcile) throw new Error("Missing focus reconciliation");
          reconcile();
          document.dispatchEvent(new Event("selectionchange"));
        },
      };
    });
    await line.click();
    await page.keyboard.press("End");
    const offsets = () => gate.evaluate((g) => g.offsets());
    await expect.poll(offsets).toEqual([28, 28]);
    await gate.evaluate((g) => g.hold());
    await page.keyboard.press("ArrowLeft");
    expect(await offsets()).toEqual([27, 28]);
    await gate.evaluate((g) => g.release());
    for (let i = 0; i < 5; i++) await page.keyboard.press("Shift+ArrowLeft");
    expect(await page.evaluate(() => getSelection()!.toString())).toBe("10:00");
    await page.keyboard.insertText("14:30");
    const corrected = "Confirmed collection: 14:30.";
    await expect(page.locator(".doc-editor")).toContainText(corrected);
    await expect(page.locator("#doc-save-state")).toHaveText("Saved");
    await page.getByRole("button", { name: "Close Viewer", exact: true }).click();
    await expect(page.locator(".doc-editor")).toHaveCount(0);
    await page.getByRole("button", { name: "pickup-handoff Document · .md" }).click();
    await expect(page.locator(".doc-editor")).toContainText(corrected);
  });

  async function selectTime(page: Page) {
    // The read-only preview that shows first has the same text and would swallow the keys.
    await page.locator('.doc-editor[contenteditable="true"] p', { hasText: "10:00" }).click();
    await page.keyboard.press("End");
    await page.keyboard.press("ArrowLeft");
    for (let i = 0; i < 5; i++) await page.keyboard.press("Shift+ArrowLeft");
  }

  for (const prior of [false, true]) {
    test(`pending and saved exports contain the correction (prior save: ${prior})`, async ({ page }) => {
      await selectTime(page);
      let release!: () => void;
      const gate = new Promise<void>((resolve) => { release = resolve; });
      const versions: string[] = [];
      await page.route("**/doc/blocks", async (route) => {
        await gate;
        const response = await route.fetch();
        versions.push((await response.json()).version);
        await route.fulfill({ response });
      });
      if (prior) {
        const saving = page.waitForRequest("**/doc/blocks");
        await page.keyboard.insertText("14:31");
        expect((await saving).postDataJSON().edits[0].text).toContain("14:31");
        await page.keyboard.press("Backspace");
        await page.keyboard.insertText("0");
      } else {
        await page.keyboard.insertText("14:30");
      }
      await expect(page.locator("#doc-save-state")).toHaveText("Unsaved changes");
      const exported = await checkDownload(page, release);
      expect(versions).toHaveLength(prior ? 2 : 1);
      expect(exported).toBeTruthy();
      expect(exported).toBe(versions.at(-1));
      await expect(page.locator("#doc-save-state")).toHaveText("Saved");
      expect(await checkDownload(page)).toBe(exported);
      expect(versions).toHaveLength(prior ? 2 : 1);
    });
  }

  for (const status of [500, 409]) {
    test(`save ${status} stops the download`, async ({ page }) => {
      await selectTime(page);
      const downloads: string[] = [];
      page.on("download", (d) => downloads.push(d.suggestedFilename()));
      const conversions: string[] = [];
      page.on("request", (req) => {
        if (req.url().endsWith("/doc/export")) conversions.push(req.url());
      });
      await page.route("**/doc/blocks", (route) => route.fulfill({ status, json: { error: "Save refused" } }), { times: 1 });
      await page.keyboard.insertText("14:30");
      await exportWord(page);
      await expect(page.getByRole("alert").filter({ hasText: "Word export stopped" })).toBeVisible({ timeout: 4000 });
      await page.getByRole("button", { name: "Close Viewer", exact: true }).click();
      await expect(page.locator(".doc-editor")).toHaveCount(0);
      await page.getByRole("button", { name: "pickup-handoff Document · .md" }).click();
      await expect(page.locator(".doc-editor")).toContainText("Confirmed collection: 10:00.");
      await page.getByText("Review draft", { exact: true }).click();
      await expect(page.getByRole("list", { name: "Your unsaved changes" })).toContainText("14:30");
      await page.getByRole("button", { name: "Apply draft" }).click();
      await expect(page.locator(".doc-editor")).toContainText("Confirmed collection: 14:30.");
      expect(conversions).toEqual([]);
      expect(downloads).toEqual([]);
    });
  }
});
