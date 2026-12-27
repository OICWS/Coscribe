import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { readFileSync, unlinkSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import type { HistoryEntry, WsServerEvent } from "../../src/types/wire";
import { freshThreadPath, waitForConnected } from "./helpers";

test("long tool summaries wrap without making the conversation scroll sideways", async ({ page }) => {
  const name = `${"quarterly_export_".repeat(25)}.txt`;
  const path = `pptx-test/${name}`;
  await page.routeWebSocket("**/ws/**", (socket) => {
    const server = socket.connectToServer();
    socket.onMessage((message) => server.send(message));
    server.onMessage((message) => {
      const event = JSON.parse(String(message));
      if (event.type === "history") event.entries = [
        { kind: "user", text: "Read the exported report.", message_id: "tool-width-user-1" },
        { kind: "tool", tool_name: "read_file", arguments: { path }, result: "Report contents", is_error: false },
      ];
      socket.send(JSON.stringify(event));
    });
  });
  await page.goto(freshThreadPath("tool-width"));
  await waitForConnected(page);
  const log = page.getByTestId("chat-log");
  const summary = log.getByRole("button", { name: /^Read / });
  const fits = async () => {
    await expect.poll(() => log.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
    const lines = await summary.getByText(name, { exact: true }).evaluate((el) => {
      const range = document.createRange();
      range.selectNodeContents(el);
      const bounds = el.closest("button")!.getBoundingClientRect();
      const rects = [...range.getClientRects()];
      return { count: rects.length, inside: rects.every((r) => r.left >= bounds.left - 1 && r.right <= bounds.right + 1) };
    });
    expect(lines.count).toBeGreaterThan(1);
    expect(lines.inside).toBe(true);
  };
  for (const width of [1280, 800]) {
    await page.setViewportSize({ width, height: 860 });
    await fits();
    await page.getByTitle("Plan", { exact: true }).click();
    await fits();
    await log.getByRole("button", { name: "Rewind to here", exact: true }).hover();
    const tip = log.getByRole("tooltip").filter({ hasText: "Takes this message" });
    await expect(tip).toHaveCSS("opacity", "1");
    await fits();
    await summary.click();
    await expect(log.getByText("Report contents", { exact: true })).toBeVisible();
    await fits();
    await summary.click();
    await page.getByTitle("Plan", { exact: true }).click();
  }
});

// A card holds a list, words or pictures for a person to read, never a field name or JSON.
test("a tool card opens to a list, words or pictures, and to nothing when its title says it all", async ({ page }) => {
  const deck = { path: "pptx-test/deck.pptx" };
  const call = (tool_name: string, args: Record<string, unknown>, result: unknown, is_error = false): HistoryEntry =>
    ({ kind: "tool", tool_name, arguments: args, result, is_error });
  await page.route("**/api/previews/*", route => route.fulfill({
    contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"/>',
  }));
  await page.routeWebSocket("**/ws/**", (socket) => {
    const server = socket.connectToServer();
    socket.onMessage((message) => server.send(message));
    server.onMessage((message) => {
      const event = JSON.parse(String(message));
      if (event.type === "history") event.entries = [
        { kind: "user", text: "Check the deck." },
        call("Glob", { pattern: "*.pptx" }, { files: [deck.path], truncated: false, total_count: 1 }),
        { kind: "agent", text: "Found it." },
        call("PreviewSlides", deck, { preview_paths: ["0123456789abcdef0123456789abcdef.png"], contact_sheets: [] }),
        { kind: "agent", text: "Looked at it." },
        call("EditSlideText", { ...deck, slide: 2 }, { ...deck, replaced: { shape_index: 4 }, written: true }),
        { kind: "agent", text: "Changed it." },
        call("EditSlideText", { ...deck, slide: 9 }, "There is no slide 9.", true),
        call("RunPython", { script: "check()", description: "Compare the totals" }, { exit_code: 1, stdout: "", stderr: "KeyError: 'Region'", timed_out: false }),
        { kind: "agent", text: "Done." },
      ];
      socket.send(JSON.stringify(event));
    });
  });
  await page.goto(freshThreadPath("tool-cards"));
  await waitForConnected(page);
  const log = page.getByTestId("chat-log");

  await log.getByRole("button", { name: "Found files matching *.pptx" }).click();
  await expect(log.getByRole("button", { name: "deck.pptx", exact: true })).toBeVisible();

  await log.getByRole("button", { name: "Previewed deck.pptx" }).click();
  await expect(log.getByRole("img", { name: "Slide 1" })).toBeVisible();

  await expect(log.getByText("Changed text in deck.pptx")).toBeVisible();
  await expect(log.getByRole("button", { name: "Changed text in deck.pptx" })).toHaveCount(0);

  await log.getByRole("button", { name: /^Failed to change text in deck.pptx, / }).click();
  await log.getByRole("button", { name: "Failed to change text in deck.pptx", exact: true }).click();
  await expect(log.getByText("There is no slide 9.", { exact: true })).toBeVisible();
  await log.getByRole("button", { name: "Command ended with an error: Compare the totals", exact: true }).click();
  await expect(log.getByText("KeyError: 'Region'", { exact: true })).toBeVisible();
  await expect(log.getByText("check()")).toHaveCount(0);
  for (const hidden of ["preview_paths", "shape_index", "exit_code", "Raw"]) await expect(log.getByText(hidden)).toHaveCount(0);
});

test("equipment search opens the requested PDF page again and preserves slide links", async ({ page }) => {
  const { execFileSync } = await import("node:child_process");
  const { mkdtempSync } = await import("node:fs");
  const { tmpdir } = await import("node:os");
  const { join } = await import("node:path");
  const dir = mkdtempSync(join(tmpdir(), "equipment-"));
  execFileSync("python", ["-c", `
from reportlab.pdfgen.canvas import Canvas
from pptx import Presentation
from pptx.util import Inches
pdf = Canvas("equipment-check.pdf", pagesize=(600, 900))
deck = Presentation()
for text in ("Equipment check — cover", "Sign-off draft — not final", "Final sign-off — checked by maintenance"):
    pdf.drawString(40, 800, text)
    pdf.showPage()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(1)).text = text
pdf.save()
deck.save("equipment-check.pptx")
`], { cwd: dir });
  await page.goto(freshThreadPath("equipment"));
  await waitForConnected(page);
  for (const ext of ["pdf", "pptx"]) await page.locator("input[type=file]").first().setInputFiles(join(dir, "equipment-check." + ext));
  const pdf = page.getByRole("button", { name: /^Open equipment-check.*\.pdf$/ });
  await expect(pdf).toBeVisible();
  const deck = page.getByRole("button", { name: /^Open equipment-check.*\.pptx$/ });
  await expect(deck).toBeVisible();
  const matches = async (card: typeof pdf) => {
    const name = await card.getAttribute("title");
    return page.getByRole("button", { name: name!, exact: true }).locator("../..");
  };
  const pdfHits = await matches(pdf);
  const slideHits = await matches(deck);
  await page.locator("textarea").fill('search [[stub-tool Grep {"query":"sign-off","ignore_case":true,"pattern":"equipment-check*"}]] [[stub-say Done.]]');
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: /Searched/ }).click();
  const result = pdfHits.getByRole("button", { name: "Page 3", exact: true });
  await expect(pdfHits.getByRole("button", { name: "Page 2", exact: true })).toBeVisible();
  const dialog = page.getByRole("dialog");
  const first = dialog.getByRole("img", { name: "Page 1" });
  const third = dialog.getByRole("img", { name: "Page 3" });
  await pdf.click();
  await expect(first).toBeInViewport();
  await expect.poll(() => third.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
  await third.scrollIntoViewIfNeeded();
  await expect(third).toBeInViewport();
  await page.keyboard.press("Escape");
  for (let i = 0; i < 2; i++) {
    await result.click();
    await expect(third).toBeInViewport({ ratio: 0.7, timeout: 5000 });
    await expect.poll(() => third.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
    await first.scrollIntoViewIfNeeded();
    await expect(first).toBeInViewport();
    await page.keyboard.press("Escape");
  }
  await page.route("**/attachment/pdf/page?*", route => new URL(route.request().url()).searchParams.get("page") === "3" ? route.abort() : route.continue());
  await result.click();
  await expect(dialog.getByRole("alert")).toContainText("Page 3");
  await page.keyboard.press("Escape");
  await page.route("**/attachment/pdf?*", route => route.fulfill({ status: 422, json: { error: "Cannot read file" } }));
  await result.click();
  await expect(dialog.getByRole("alert")).toContainText("Page 3");
  await page.keyboard.press("Escape");
  // CI has no Office converter for imported decks. Keep the real PPTX search
  // and navigation, supplying just the preview that the converter would enable.
  if (!process.env.COSCRIBE_E2E_NATIVE) {
    await page.route(/\/slides\?path=/, route => route.fulfill({
      json: {
        title: "Equipment check", folder: "", changed: false, readOnly: true,
        slides: [1, 2, 3].map(n => ({ name: `slide ${n}`, kind: "page", notes: "", transition: null, background: null, elements: [] })),
      },
    }));
    await page.route(/\/slides\/\d+\/svg/, route => route.fulfill({
      contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 720"/>',
    }));
  }
  await slideHits.getByRole("button", { name: "Slide 3", exact: true }).click();
  await expect(page.locator('button[aria-label="Slide 3"][aria-current="true"]')).toBeVisible();
});

const ok = { path: "sent/proof.png", failed: false };
const denied = { path: "draft/proof.png", failed: true };
const reason = "Permission denied (synthetic example)";
for (const { name, attempts, headline } of [
  { name: "success", attempts: [ok], headline: "Viewed proof.png" },
  { name: "failure", attempts: [denied], headline: "Couldn’t view proof.png" },
  { name: "different names", attempts: [{ ...ok, path: "proof-ok.png" }, denied], headline: "Viewed proof-ok.png, couldn’t view proof.png" },
  { name: "same basename", attempts: [ok, denied], headline: "Viewed proof.png, couldn’t view proof.png" },
  { name: "retry", attempts: [denied, { ...denied, failed: false }], headline: "Couldn’t view proof.png, viewed proof.png" },
]) {
  test(`ViewImage shows each outcome live and on reload: ${name}`, async ({ page }) => {
    await page.route(/\/files\/download\?path=/, route => route.fulfill({
      contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"/>',
    }));
    const text = "Check the image proof.";
    const history: HistoryEntry[] = [];
    let send!: (event: WsServerEvent) => void;
    await page.routeWebSocket("**/ws/**", socket => {
      const server = socket.connectToServer();
      send = event => socket.send(JSON.stringify(event));
      server.onMessage(message => {
        const event = JSON.parse(String(message));
        if (event.type === "history") event.entries = history;
        socket.send(JSON.stringify(event));
      });
    });
    await page.goto(freshThreadPath("image-results"));
    await waitForConnected(page);
    const chat = page.getByTestId("chat-log");
    const header = chat.locator("button[aria-expanded]").filter({ hasText: /proof(-ok)?\.png/ }).first();
    send({ type: "turn_started", text });
    history.push({ kind: "user", text });
    for (const [index, { path, failed }] of attempts.entries()) {
      const call = { tool_name: "ViewImage", arguments: { path } };
      send({ type: "tool_started", ...call });
      // A call that is still running has nothing to open.
      if (index === 0) await expect(chat.getByText(`Viewing ${path.split("/").pop()}`, { exact: true })).toBeVisible();
      const result = { ...call, result: failed ? reason : { path, size: "320x180", shown: "320x180", pictures: 1 }, is_error: failed };
      send({ type: "tool_result", ...result });
      history.push({ kind: "tool", ...result });
    }
    send({ type: "agent_message", text: "Finished." });
    history.push({ kind: "agent", text: "Finished." });
    await expect(chat.getByText("Finished.", { exact: true })).toBeVisible();
    for (const replay of [false, true]) {
      if (replay) {
        await page.reload();
        await waitForConnected(page);
      }
      await expect(header).toHaveText(headline);
      await header.focus();
      await page.keyboard.press("Enter");
      const failedIndex = attempts.findIndex(a => a.failed);
      if (attempts.length > 1) {
        const rows = header.locator("..").locator("button[aria-expanded]");
        const labels = attempts.map(a => `${a.failed ? "Couldn’t view" : "Viewed"} ${a.path.split("/").pop()}`);
        await expect(rows).toHaveText([headline, ...labels]);
        for (let i = 0; i <= failedIndex; i++) await page.keyboard.press("Tab");
        await expect(rows.nth(failedIndex + 1)).toBeFocused();
        await page.keyboard.press("Space");
      }
      const attempt = attempts[Math.max(0, failedIndex)];
      if (attempt.failed) await expect(chat.getByText(reason, { exact: true })).toBeVisible();
      else await expect(chat.getByRole("img", { name: attempt.path.split("/").pop(), exact: true })).toBeVisible();
    }
  });
}

test("opening a Word search hit prefers its complete text over another page's shared prefix", async ({ page }) => {
  const workspace = process.env.COSCRIBE_E2E_WORKSPACE ?? "";
  test.skip(!workspace, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");
  const name = `similar-clauses-${randomUUID().slice(0, 8)}.docx`;
  const path = join(workspace, name);
  const pdf = path.replace(/\.docx$/, ".pdf");
  execFileSync("python", ["-c", `
from docx import Document
from reportlab.pdfgen.canvas import Canvas
import sys
doc = Document()
rendered = Canvas(sys.argv[2])
for i, disposition in enumerate(("Pending", "Approved")):
    p = doc.add_paragraph()
    if i: p.paragraph_format.page_break_before = True
    lead = "Approval checkpoint for the financial planning committee specifies disposition: "
    p.add_run(lead + disposition)
    doc.add_paragraph("Approval checkpoint receipt.")
    if i: doc.add_paragraph("Approval checkpoint unique note.")
    rendered.drawString(40, 750, lead)
    rendered.drawString(40, 730, disposition)
    rendered.drawString(40, 700, "Approval checkpoint receipt.")
    if i: rendered.drawString(40, 675, "Approval checkpoint unique note.")
    rendered.showPage()
doc.save(sys.argv[1])
rendered.save()
`, path, pdf]);
  try {
    await page.goto(freshThreadPath("word-hits"));
    await waitForConnected(page);
    if (!process.env.COSCRIBE_E2E_NATIVE) {
      // The portable runner has no Office converter. Serve the fixed rendering and its
      // matching version together, just as a successful server conversion would.
      await page.route(/\/api\/attachment\/docx\/versions\?/, route => route.fulfill({
        contentType: "text/event-stream", body: 'data: "fixture-v1"\n\n',
      }));
      await page.route(/\/api\/attachment\/docx\?/, route => route.fulfill({
        contentType: "application/pdf", headers: { ETag: "fixture-v1" }, body: readFileSync(pdf),
      }));
    }
    await page.locator("textarea").fill(`search [[stub-tool Grep {"query":"Approval checkpoint","pattern":"${name}"}]] [[stub-say Ready.]]`);
    await page.keyboard.press("Enter");
    await page.getByRole("button", { name: /Searched/ }).click();
    const second = page.getByRole("button", { name: "Paragraph 3", exact: true });
    const first = page.getByRole("button", { name: "Paragraph 1", exact: true });
    await expect(second.locator("..")).toContainText("Approved");
    await expect(first.locator("..")).toContainText("Pending");
    await second.click();
    const secondPage = page.locator('[data-word-page="2"]');
    await expect(secondPage).toBeInViewport({ ratio: 0.45 });
    await first.click();
    await expect(page.locator('[data-word-page="1"]')).toBeInViewport({ ratio: 0.45 });
    const duplicate = page.getByRole("button", { name: "Paragraph 4", exact: true });
    const unique = page.getByRole("button", { name: "Paragraph 5", exact: true });
    await expect(duplicate.locator("..")).toContainText("Approval checkpoint receipt.");
    await unique.click();
    await expect(secondPage).toBeInViewport({ ratio: 0.45 });
    // Identical snippets do not identify their occurrence: retain the first-match behavior.
    await duplicate.click();
    await expect(page.locator('[data-word-page="1"]')).toBeInViewport({ ratio: 0.45 });
    await second.click();
    await expect(secondPage).toBeInViewport({ ratio: 0.45 });
  } finally {
    unlinkSync(path);
    unlinkSync(pdf);
  }
});
