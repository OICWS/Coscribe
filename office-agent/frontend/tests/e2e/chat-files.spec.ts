import { randomUUID } from "node:crypto";
import { mkdirSync, readFileSync, rmdirSync, unlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

// A reply that names a file the conversation made shows a chip with a hover card, and the end of the
// turn a card that opens it (the stub model writes the Doc, then says its name).
test.skip(!process.env.COSCRIBE_E2E_WORKSPACE, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");
test.use({ viewport: { width: 1600, height: 1000 } });

// A name in Chinese is percent-encoded by the markdown pipeline on its way to the chip.
for (const prefix of ["made", "AI新闻月报"]) {
test(`a file named in a reply is a chip with a card on hover, and the turn ends with a card that opens it (${prefix})`, async ({ page }) => {
  const name = `${prefix}-${Math.random().toString(36).slice(2, 8)}`;
  await page.goto(freshThreadPath("chat-files"));
  await waitForConnected(page);
  await page.locator("textarea").fill(`write it [[stub-tool write_file {"path":"${name}.md","content":"---\\ncoscribe: doc\\n---\\n\\n# Title\\n\\nBody"}]] [[stub-say I wrote ${name}.md for you.]]`);
  await page.keyboard.press("Enter");

  const chip = page.locator("p").getByRole("button", { name });
  await expect(chip).toBeVisible();
  await chip.hover();
  const card = page.getByRole("tooltip").filter({ hasText: "Document" });
  await expect(card).toContainText("Document");
  await expect(card).toContainText(name);

  // The chip opens the file too, not a file named by its encoded address.
  await page.mouse.move(5, 500);
  await chip.click();
  await expect(page.getByRole("region", { name: "Viewer" })).toBeVisible();

  // The notice above the message box opens the same file under the same title; the end card is the one with its kind.
  const end = page.getByTitle(`Open ${name}.md`).filter({ hasText: "Document · .md" });
  await expect(end).toBeVisible();
  await expect(end).toContainText("Document · .md");
  await page.mouse.move(5, 500);
  await end.click();
  await expect(page.getByRole("region", { name: "Viewer" })).toBeVisible();
});
}

test("a Word file card opens the preview and the menu under its name opens the original in Word", async ({ page }) => {
  const name = `word-${Math.random().toString(36).slice(2, 8)}`;
  const opened: string[] = [];
  const pdf = readFileSync(new URL("./fixtures/sample.pdf", import.meta.url));
  await page.route("**/api/attachment/docx?*", (route) => route.fulfill({
    body: pdf, contentType: "application/pdf",
  }));
  await page.route("**/files/open", async (route) => {
    opened.push(route.request().postData() ?? "");
    await route.fulfill({ json: { ok: true } });
  });
  await page.goto(freshThreadPath("chat-files-word"));
  await waitForConnected(page);
  await page.locator("textarea").fill(`write it [[stub-tool WriteDocument {"path":"${name}.docx","content":"# Title\\n\\nBody"}]] [[stub-say I wrote ${name}.docx for you.]]`);
  await page.keyboard.press("Enter");

  const card = page.getByTitle(`Open ${name}.docx`);
  await expect(card).toBeVisible();
  const viewer = page.getByRole("region", { name: "Viewer" });
  await expect(viewer).toHaveCount(0);
  await card.click();
  await expect(viewer.getByText("Page 1 of 2", { exact: true })).toBeVisible();
  expect(opened).toHaveLength(0);
  // The card has no menu of its own: the file's actions are under its name in the panel.
  await expect(page.getByRole("button", { name: `File options for ${name}.docx` })).toHaveCount(0);
  await viewer.getByRole("button", { name, exact: true }).click();
  await page.getByRole("menuitem", { name: "Open in Word" }).click();
  await expect.poll(() => opened.length).toBe(1);
  expect(JSON.parse(opened[0])).toEqual({ path: `${name}.docx`, reveal: false, current: true });
});

test("a Markdown file that is not a Doc gets no card that leads nowhere", async ({ page }) => {
  const name = `notes-${Math.random().toString(36).slice(2, 8)}`;
  await page.goto(freshThreadPath("chat-files-notes"));
  await waitForConnected(page);
  await page.locator("textarea").fill(`write it [[stub-tool write_file {"path":"${name}.md","content":"# Notes\\n\\nJust notes."}]] [[stub-say I wrote ${name}.md for you.]]`);
  await page.keyboard.press("Enter");
  await expect(page.getByText(`I wrote ${name}.md for you.`, { exact: true })).toBeVisible();

  // The lookups have long answered by now; no chip, no card.
  await page.waitForTimeout(1500);
  await expect(page.getByTitle(`Open ${name}.md`)).toHaveCount(0);
  await expect(page.locator("p").getByRole("button", { name })).toHaveCount(0);
});

test("reopening a folder retries a failed listing without rereading successful folders", async ({ page }) => {
  const workspace = process.env.COSCRIBE_E2E_WORKSPACE!;
  const name = `quarterly-${randomUUID().slice(0, 8)}`;
  const folder = join(workspace, name);
  const siblingName = `archive-${name}`;
  const sibling = join(workspace, siblingName);
  mkdirSync(sibling);
  writeFileSync(join(sibling, "brief.md"), "# Archived brief\n");
  mkdirSync(folder);
  writeFileSync(join(folder, "brief.md"), "# Quarterly brief\n");
  try {
    await page.goto(freshThreadPath("folder-retry"));
    await waitForConnected(page);
    await page.locator("textarea").fill("Reply with just the word ok.");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("button", { name: "Send", exact: true })).toBeVisible();
    await page.getByTitle("Files", { exact: true }).click();
    const panel = page.getByRole("region", { name: "Files", exact: true });
    const opener = panel.getByRole("button", { name, exact: true });
    const archived = panel.getByRole("button", { name: siblingName, exact: true });
    const brief = opener.locator("..").getByRole("button", { name: "brief.md", exact: true });
    const savedBrief = archived.locator("..").getByRole("button", { name: "brief.md", exact: true });
    let requests = 0;
    let siblingRequests = 0;
    page.on("request", (request) => {
      const url = new URL(request.url());
      if (url.pathname.endsWith("/workspace/0/list") && url.searchParams.get("path") === siblingName) siblingRequests++;
    });
    await page.route(url => url.pathname.endsWith("/workspace/0/list") && url.searchParams.get("path") === name, route => {
      requests++;
      return requests === 1
        ? route.fulfill({ status: 503, json: { error: "Folder temporarily unavailable" } })
        : route.continue();
    });

    await opener.click();
    await expect(panel.getByText("Folder temporarily unavailable")).toBeVisible();
    await archived.click();
    await savedBrief.click();
    await expect(panel.getByRole("heading", { name: "Archived brief" })).toBeVisible();
    await expect(panel.getByText("Folder temporarily unavailable")).toBeVisible();
    expect(requests).toBe(1);
    await opener.click();
    await expect(panel.getByText("Folder temporarily unavailable")).toBeHidden();
    await opener.click();
    await expect(brief).toBeVisible();
    await expect(panel.getByText("Folder temporarily unavailable")).toBeHidden();
    await brief.click();
    await expect(panel.getByRole("heading", { name: "Quarterly brief" })).toBeVisible();
    await opener.click();
    await opener.click();
    await expect(brief).toBeVisible();
    await archived.click();
    await archived.click();
    await expect(savedBrief).toBeVisible();
    expect(requests).toBe(2);
    expect(siblingRequests).toBe(1);
  } finally {
    unlinkSync(join(folder, "brief.md"));
    rmdirSync(folder);
    unlinkSync(join(sibling, "brief.md"));
    rmdirSync(sibling);
  }
});
