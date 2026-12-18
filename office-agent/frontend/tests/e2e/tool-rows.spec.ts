import { expect, test } from "@playwright/test";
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
        { kind: "user", text: "Read the exported report." },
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

// An opened tool call reads as "name: value" lines; the JSON is only behind "Raw".
test("an opened tool call shows plain lines, and its JSON only behind Raw", async ({ page }) => {
  await page.goto(freshThreadPath("tool-rows"));
  await waitForConnected(page);
  await page.locator("textarea").fill('list them [[stub-tool Glob {"path":".","pattern":"*.md"}]]');
  await page.keyboard.press("Enter");

  const header = page.getByRole("button", { name: "Found files matching *.md" });
  await header.click();

  // The header names the pattern too, so the value is read from its own line.
  const pattern = page.getByText("pattern:", { exact: true });
  await expect(pattern).toBeVisible();
  await expect(pattern.locator("..")).toContainText("*.md");
  const raw = page.locator("details pre");
  await expect(raw).toBeHidden();

  await page.getByText("Raw", { exact: true }).click();
  await expect(raw).toContainText('"pattern": "*.md"');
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
