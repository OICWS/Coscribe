import "./doc-word";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

const FIXTURES = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "tests", "fixtures");
const MEMO = path.join(FIXTURES, "memo-doc.md");
const FULL_PAGE = path.join(FIXTURES, "full-page-doc.md");

test.skip(!process.env.COSCRIBE_E2E_WORKSPACE, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");
test.use({ viewport: { width: 1600, height: 1000 } });

// A document long enough to scroll inside the panel, with a list near the end to select in.
const FILLER = Array.from({ length: 16 }, (_, i) => `Paragraph ${i} of filler text that makes the document long enough to scroll in the panel.`).join("\\n\\n");
const BODY = `---\\ncoscribe: doc\\n---\\n\\n# Guide\\n\\n${FILLER}\\n\\n## Before\\n\\n- **Distance**: keep it to five to nine km\\n- **Time**: leave at three in the afternoon, golden light at four\\n- **Weather**: no wind is best\\n`;

// The card at the end of the answer, not the notice above the message box, which has the same title
// once the conversation's outputs are fetched again.
async function openCard(page: import("@playwright/test").Page, name: string) {
  await page.getByTitle(`Open ${name}.md`).filter({ hasText: "Document · .md" }).click();
}

async function openDoc(page: import("@playwright/test").Page, name: string) {
  await page.goto(freshThreadPath(name));
  await waitForConnected(page);
  await page.locator("textarea").fill(`write it [[stub-tool write_file {"path":"${name}.md","content":"${BODY}"}]] [[stub-say I wrote ${name}.md for you.]]`);
  await page.keyboard.press("Enter");
  await openCard(page, name);
  await expect(page.locator('.doc-editor[contenteditable="true"] li').nth(1)).toBeAttached();
}

test("the bar over selected words follows the page when it scrolls", async ({ page }) => {
  await openDoc(page, "doc-scroll");
  const item = page.locator(".doc-editor li").nth(1);
  await page.mouse.move(1200, 600);
  await page.mouse.wheel(0, 100000);
  await expect.poll(async () => (await item.boundingBox())?.y ?? 0).toBeGreaterThan(300);
  const at = (await item.boundingBox())!;
  await page.mouse.move(at.x + 120, at.y + at.height / 2);
  await page.mouse.down();
  await page.mouse.move(at.x + 230, at.y + at.height / 2, { steps: 6 });
  await page.mouse.up();
  const ask = page.getByRole("button", { name: "Ask coscribe" });
  await expect(ask).toBeVisible();

  const gap = async () => (await item.boundingBox())!.y - (await ask.boundingBox())!.y;
  const before = await gap();
  await page.mouse.move(1200, 300);
  await page.mouse.wheel(0, -250);
  await expect.poll(async () => Math.abs((await gap()) - before)).toBeLessThan(4);
});

test("the Doc's header has the same comment control as a deck's", async ({ page }) => {
  await openDoc(page, "doc-comment-button");
  await expect(page.getByRole("button", { name: "Comment", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Comment options" }).click();
  await expect(page.getByRole("menuitemradio", { name: "Show all comments" })).toBeVisible();
});

test("a table's number columns line up on the right and its total row is bold, as in Word", async ({ page }) => {
  const name = "doc-table";
  await page.goto(freshThreadPath(name));
  await waitForConnected(page);
  const body = "---\\ncoscribe: doc\\n---\\n\\n# Orders\\n\\n| 渠道 | 订单 |\\n| --- | --- |\\n| 自然搜索 | 1,240 |\\n| 信息流 | 860 |\\n| 合计 | 2,100 |\\n";
  await page.locator("textarea").fill(`write it [[stub-tool write_file {"path":"${name}.md","content":"${body}"}]] [[stub-say done]]`);
  await page.keyboard.press("Enter");
  await openCard(page, name);
  const number = page.locator(".doc-editor td", { hasText: "1,240" });
  await expect(number).toHaveCSS("text-align", "right");
  await expect(page.locator(".doc-editor td", { hasText: "合计" })).toHaveCSS("font-weight", "600");
  await expect(page.locator(".doc-editor td", { hasText: "自然搜索" })).not.toHaveCSS("text-align", "right");
});

test("a chart shows as a chart, and its numbers only once it is clicked", async ({ page }) => {
  const name = "doc-chart";
  const chart = "```chart\\nline Weekly orders\\n| Week | Orders |\\n| --- | --- |\\n| W1 | 2480 |\\n| W2 | 2710 |\\n```";
  await page.goto(freshThreadPath(name));
  await waitForConnected(page);
  const body = `---\\ncoscribe: doc\\n---\\n\\n# Orders\\n\\n${chart}\\n\\n- one\\n- two\\n`;
  await page.locator("textarea").fill(`write it [[stub-tool write_file {"path":"${name}.md","content":"${body}"}]] [[stub-say I wrote ${name}.md for you.]]`);
  await page.keyboard.press("Enter");
  await openCard(page, name);
  const drawn = page.locator(".doc-editor .doc-chart svg");
  await expect(drawn).toBeVisible();
  await expect(page.locator(".doc-editor pre.doc-raw")).toBeHidden();
  await expect(drawn).toContainText("2,400");

  await drawn.click();
  await expect(page.locator(".doc-editor pre.doc-raw")).toBeVisible();
});

test("the ask box keeps its three suggestions on one line", async ({ page }) => {
  await openDoc(page, "doc-ask-box");
  const item = page.locator(".doc-editor li").nth(1);
  await item.scrollIntoViewIfNeeded();
  const at = (await item.boundingBox())!;
  await page.mouse.move(at.x + 120, at.y + at.height / 2);
  await page.mouse.down();
  await page.mouse.move(at.x + 230, at.y + at.height / 2, { steps: 6 });
  await page.mouse.up();
  await page.getByRole("button", { name: "Ask coscribe" }).click();
  const tops = await Promise.all(["Make it shorter", "Fix spelling and grammar"].map(async (label) => (await page.getByRole("button", { name: label }).boundingBox())!.y));
  expect(Math.abs(tops[0] - tops[1])).toBeLessThan(2);
  await expect(page.getByText("@Coscribe")).toBeVisible();
});

test("a conflicting Doc draft survives loading the other session's revision", async ({ page }) => {
  const name = `doc-conflict-${Date.now()}`;
  await openDoc(page, name);
  const otherThread = new URLSearchParams(freshThreadPath("doc-writer").split("?")[1]).get("thread");
  const url = `/api/threads/${otherThread}/doc/blocks`;
  const base = await page.request.get(url, { params: { path: `${name}.md` } });
  expect(base.ok()).toBeTruthy();
  const { version } = await base.json();
  const updated = await page.request.put(url, { data: {
    path: `${name}.md`, version,
    edits: [{ op: "replace", index: 0, expected: "# Guide", text: "# Saved by the other session" }],
  } });
  expect(updated.ok()).toBeTruthy();

  const heading = page.locator(".doc-editor h1");
  await heading.click();
  await page.keyboard.press("End");
  await page.keyboard.insertText(" with my draft");
  await page.keyboard.press("Enter");
  await page.keyboard.insertText("A paragraph of my own");
  await expect(page.getByText("This document changed in the workspace.", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Load latest version" }).click();
  await expect(heading).toHaveText("Saved by the other session");
  await page.getByText("Your unsaved changes (2)", { exact: true }).click();
  const changes = page.getByRole("list", { name: "Your unsaved changes" }).getByRole("listitem");
  // Only what the person changed, not the whole old page; an added block says where it went.
  await expect(changes).toHaveCount(2);
  await expect(changes.nth(0)).toContainText("Changed");
  await expect(changes.nth(0)).toContainText("# Guide with my draft");
  await expect(changes.nth(1)).toContainText("Added after “# Guide”");
  await expect(changes.nth(1)).toContainText("A paragraph of my own");
});

/** Export a Doc through its PDF menu, as the desktop shell prints it, and count the pages. */
async function exportedPages(page: Page, prefix: string, file: string, shownText: string): Promise<number> {
  // The desktop shell prints the window itself (docPdf.ts: A4, 0.7in margins); page.pdf is the
  // same Chromium print, standing in for the shell here.
  const name = `${prefix}-${Date.now()}`;
  const doc = await readFile(file, "utf8");
  await page.goto(freshThreadPath(name));
  await waitForConnected(page);
  await page.locator("textarea").fill(`write it [[stub-tool write_file ${JSON.stringify({ path: `${name}.md`, content: doc })}]] [[stub-say I wrote ${name}.md for you.]]`);
  await page.keyboard.press("Enter");
  await openCard(page, name);
  await expect(page.locator(".doc-editor", { hasText: shownText })).toBeAttached();

  await page.exposeFunction("printDocForTest", async () =>
    Array.from(await page.pdf({ format: "A4", printBackground: true, margin: { top: "0.7in", bottom: "0.7in", left: "0.7in", right: "0.7in" } })));
  await page.evaluate(() => {
    const print = (window as unknown as { printDocForTest: () => Promise<number[]> }).printDocForTest;
    Object.assign(window, { coscribeDesktop: { printToPdf: async () => new Uint8Array(await print()) } });
  });
  try {
    await page.locator(`button[aria-haspopup="menu"][title$="${name}.md"]`).click();
    const saved = page.waitForEvent("download");
    await page.getByRole("menuitem", { name: /^Export as PDF/ }).click();
    const pdf = await readFile(await (await saved).path());
    expect(pdf.subarray(0, 5).toString()).toBe("%PDF-");
    return pdf.toString("latin1").match(/\/Type\s*\/Page(?![a-zA-Z])/g)?.length ?? 0;
  } finally {
    await page.evaluate(() => { delete (window as unknown as { coscribeDesktop?: unknown }).coscribeDesktop; });
  }
}

test("a memo that fits one page stays one page in the desktop app's PDF", async ({ page }) => {
  // The memo of issue #1326.
  expect(await exportedPages(page, "doc-memo", MEMO, "Action requested")).toBe(1);
});

test("a Doc that fills its Word page prints on one page", async ({ page }) => {
  // CheckDocument counts a Doc's pages on its Word export (test_check_document.py has this Doc
  // fill exactly one), so no kind of block may take more height in the PDF than in Word.
  expect(await exportedPages(page, "doc-full", FULL_PAGE, "Step 14")).toBe(1);
});

test("a delayed Doc picture paste stays at its original block while typing continues elsewhere", async ({ page }) => {
  await openDoc(page, `doc-paste-${Date.now()}`);
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/doc/asset", async (route) => {
    const response = await route.fetch();
    await held;
    await route.fulfill({ response });
  });

  const first = page.locator(".doc-editor > p").first();
  await first.click();
  await page.keyboard.press("End");
  const uploading = page.waitForRequest("**/doc/asset");
  await first.evaluate(async (node) => {
    const canvas = document.createElement("canvas");
    const png = await new Promise<Blob>((resolve) => canvas.toBlob((blob) => resolve(blob!)));
    const data = new DataTransfer();
    data.items.add(new File([png], "clip.png", { type: "image/png" }));
    node.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
  });
  await uploading;
  const heading = page.locator(".doc-editor h1");
  await heading.click();
  await page.keyboard.press("End");
  await page.keyboard.insertText(" revised");
  release();
  await expect(page.locator('.doc-editor > p:has-text("Paragraph 0") + p img[alt="clip"]')).toBeVisible();
  await page.keyboard.insertText(" again");
  await expect(heading).toHaveText("Guide revised again");
});

test("a picture dropped on a paragraph goes there and leaves the selected words alone", async ({ page }) => {
  await openDoc(page, `doc-drop-${Date.now()}`);
  const kept = page.locator(".doc-editor > p").nth(1);
  await kept.click({ clickCount: 3 });
  const under = page.locator(".doc-editor > p").nth(3);
  await under.evaluate(async (node) => {
    const canvas = document.createElement("canvas");
    const png = await new Promise<Blob>((resolve) => canvas.toBlob((blob) => resolve(blob!)));
    const data = new DataTransfer();
    data.items.add(new File([png], "bin.png", { type: "image/png" }));
    const box = node.getBoundingClientRect();
    node.dispatchEvent(new DragEvent("drop", { dataTransfer: data, clientX: box.right - 2, clientY: box.bottom - 6, bubbles: true, cancelable: true }));
  });
  await expect(page.locator('.doc-editor > p:has-text("Paragraph 3 ") + p img[alt="bin"]')).toBeVisible();
  await expect(kept).toHaveText(/^Paragraph 1 of filler text/);
});

async function typeInTitle(page: Page, text: string) {
  await page.locator(".doc-editor h1").click();
  await page.keyboard.press("End");
  await page.keyboard.insertText(text);
}

async function reopenDoc(page: Page, name: string) {
  await page.getByRole("button", { name: "Close Viewer", exact: true }).click();
  await expect(page.locator(".doc-editor")).toHaveCount(0);
  await openCard(page, name);
  await page.getByText("Review draft", { exact: true }).click();
}

test("closing before autosave offers the private draft without changing the Doc", async ({ page }) => {
  const name = `doc-close-${Date.now()}`;
  await openDoc(page, name);
  await typeInTitle(page, " revised");
  await reopenDoc(page, name);
  await expect(page.locator(".doc-editor h1")).toHaveText("Guide");
  await expect(page.getByRole("list", { name: "Your unsaved changes" })).toContainText("# Guide revised");
  await page.getByRole("button", { name: "Apply draft" }).click();
  await expect(page.locator(".doc-editor h1")).toHaveText("Guide revised");
  await expect(page.getByText("Review draft")).toHaveCount(0);
});

test("a lost Doc save acknowledgement retains an offer without reapplying a committed edit", async ({ page }) => {
  const name = `doc-lost-${Date.now()}`;
  await openDoc(page, name);
  await page.route("**/doc/blocks", async (route) => {
    const written = await route.fetch();
    expect(written.ok()).toBeTruthy();
    await route.abort("failed");
  }, { times: 1 });
  await typeInTitle(page, " saved once");
  await expect(page.locator("#doc-save-state")).toHaveText("");
  await reopenDoc(page, name);
  await expect(page.locator(".doc-editor h1")).toHaveText("Guide saved once");
  await expect(page.getByText("The saved version has changed.", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: "Apply draft" })).toHaveCount(0);
  await page.getByRole("button", { name: "Discard", exact: true }).click();
  await expect(page.getByText("Review draft")).toHaveCount(0);
});

test("out-of-order Doc replies keep the newest edit across editor instances", async ({ page }) => {
  const name = `doc-order-${Date.now()}`;
  await openDoc(page, name);
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  let committed!: () => void;
  const saved = new Promise<void>((resolve) => { committed = resolve; });
  await page.route("**/doc/blocks", async (route) => {
    const response = await route.fetch();
    committed();
    await held;
    await route.fulfill({ response });
  }, { times: 1 });
  await typeInTitle(page, " first");
  await saved;
  await typeInTitle(page, " newest");
  await reopenDoc(page, name);
  const oldReply = page.waitForResponse("**/doc/blocks");
  release();
  await oldReply;
  await expect(page.getByRole("list", { name: "Your unsaved changes" })).toContainText("# Guide first newest");
  await expect(page.locator(".doc-editor h1")).toHaveText("Guide first");
  await expect(page.getByRole("button", { name: "Apply draft" })).toHaveCount(0);
});

const KEPT = String.raw`---\ncoscribe: doc\n---\n\n#### Approval terms\n\nRead [the policy][p] and the [guide](guide.md).\n\n[p]: https://example.com/policy_(2025)\n\n[![Logo](logo.png)](https://example.com)\n`;

test("an edit keeps the heading's level, a defined link and an untouched file link", async ({ page }) => {
  await page.goto(freshThreadPath("doc-kept"));
  await waitForConnected(page);
  await page.locator("textarea").fill(`write it [[stub-tool write_file {"path":"doc-kept.md","content":"${KEPT}"}]] [[stub-say I wrote doc-kept.md for you.]]`);
  await page.keyboard.press("Enter");
  await openCard(page, "doc-kept");
  const editor = page.locator('.doc-editor[contenteditable="true"]');
  await editor.locator("h4").click();
  await page.keyboard.press("End");
  await page.keyboard.type(" 2026");

  // The link's own address, applied as it stands.
  await editor.getByText("guide", { exact: true }).dblclick();
  await page.getByRole("button", { name: "Link", exact: true }).last().click();
  await expect(page.getByRole("textbox", { name: "Address" })).toHaveValue("guide.md");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await editor.getByText("Read").click();
  await page.keyboard.press("End");
  await page.keyboard.type(" Then sign.");

  const file = path.join(process.env.COSCRIBE_E2E_WORKSPACE!, "doc-kept.md");
  await expect.poll(async () => readFile(file, "utf8")).toBe(
    [
      "---\ncoscribe: doc\n---",
      "#### Approval terms 2026",
      "Read [the policy](https://example.com/policy_(2025)) and the [guide](guide.md). Then sign.",
      "[p]: https://example.com/policy_(2025)",
      "[![Logo](logo.png)](https://example.com)\n",
    ].join("\n\n"),
  );
});
