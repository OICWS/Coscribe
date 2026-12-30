import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { freshDeckName, WORKSPACE } from "./slides-helpers";
import { freshThreadPath, waitForConnected } from "./helpers";

/** Compare the visible letters, since a textarea can cover the right box and type far from the title. */
async function titleInk(target: Locator) {
  const png = await target.screenshot({ caret: "hide", animations: "disabled" });
  return target.evaluate(async (_, data) => {
    const image = new Image();
    image.src = "data:image/png;base64," + data;
    await image.decode();
    const ctx = new OffscreenCanvas(image.width, image.height).getContext("2d")!;
    ctx.drawImage(image, 0, 0);
    const pixels = ctx.getImageData(0, 0, image.width, image.height).data;
    const dark = pixels[(3 * image.width + 3) * 4] < 110;
    const rows = new Map<number, { left: number; right: number }>();
    let left = image.width, right = -1, top = image.height, bottom = -1, baseline = -1;
    for (let i = 0; i < pixels.length; i += 4) {
      const low = Math.min(pixels[i], pixels[i + 1], pixels[i + 2]);
      const high = Math.max(pixels[i], pixels[i + 1], pixels[i + 2]);
      if (high - low > 45 || (dark ? low < 120 : high > 150)) continue;
      const x = (i / 4) % image.width;
      const y = Math.floor(i / 4 / image.width);
      if (x < 2 || x >= image.width - 2 || y < 2 || y >= image.height - 2) continue;
      // “results” has no descenders. The y in “Quarterly” extends below the baseline.
      if (x > image.width * 0.6) baseline = Math.max(baseline, y);
      const row = rows.get(y);
      if (row) row.right = x;
      else rows.set(y, { left: x, right: x });
      left = Math.min(left, x);
      right = Math.max(right, x);
      top = Math.min(top, y);
      bottom = Math.max(bottom, y);
    }
    // A detached stroke or a faint antialiased row can split one line of
    // ink. Group by the gap between rows, then compare each line's span.
    const bands: { left: number; right: number; bottom: number }[] = [];
    for (const [y, row] of rows) {
      const last = bands[bands.length - 1];
      if (!last || y - last.bottom > 3) {
        bands.push({ ...row, bottom: y });
      } else {
        last.left = Math.min(last.left, row.left);
        last.right = Math.max(last.right, row.right);
        last.bottom = y;
      }
    }
    // A lone mark cannot be a row of letters in this 16px fixture.
    const widths = bands.map((band) => band.right - band.left + 1).filter((width) => width >= 5);
    return { x: (left + right) / 2, y: (top + bottom) / 2, height: bottom - top + 1, baseline, lines: widths.length, widths };
  }, png.toString("base64"));
}

async function openNative(page: Page, name: string, file: string, preview: string) {
  // The stub CI runner has no Office converter. Use the real imported-deck
  // reader and save endpoint, substituting only the painted background.
  if (!process.env.COSCRIBE_E2E_NATIVE) {
    await page.route(/\/slides\?path=/, (route) => {
      const body = execFileSync("python", ["-c", `
import json, sys
from pathlib import Path
from unittest.mock import patch
from coscribe.tools.office.pptx.engine import view_foreign
path = Path(sys.argv[1])
from reportlab.pdfgen.canvas import Canvas
from xml.etree import ElementTree
svg = ElementTree.fromstring(sys.argv[2])
pdf = path.with_suffix(".pdf")
canvas = Canvas(str(pdf), pagesize=(720, 540))
for node in svg.iter("{http://www.w3.org/2000/svg}text"):
    canvas.setFont("Helvetica", float(node.get("font-size", "32")))
    canvas.drawCentredString(float(node.get("x")), 540 - float(node.get("y")), node.text)
canvas.save()
with patch.object(view_foreign, "_pdf", return_value=pdf):
    print(json.dumps(view_foreign.foreign_deck(path, path.parent)))
`, file, preview]);
      return route.fulfill({ contentType: "application/json", body });
    });
    await page.route(/\/slides\/0\/svg/, (route) => route.fulfill({
      contentType: "image/svg+xml",
      body: preview,
    }));
  }
  await page.goto(freshThreadPath("native-text"));
  await waitForConnected(page);
  await page.locator("textarea").fill(`open it [[stub-tool read_pptx {"path":"${name}/native-chart-text.pptx"}]]`);
  await page.keyboard.press("Enter");
  await page.getByTitle("Show task details").click();
  await page.getByRole("button", { name: /native-chart-text.pptx Read/ }).click();
  await page.getByRole("button", { name: "Expand Viewer" }).click();
  await page.getByRole("button", { name: /^Zoom / }).click();
  await page.getByRole("menuitemradio", { name: "25%", exact: true }).click();
  await page.locator("[data-slide] img").first().evaluate((img) => (img as HTMLImageElement).decode());
}

test("imported text explains both multi-run refusals and saves a single run", async ({ page }) => {
  test.skip(!WORKSPACE);
  const name = freshDeckName();
  const file = join(WORKSPACE!, name, "native-chart-text.pptx");
  execFileSync("python", ["-c", `
from pathlib import Path
import sys
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt
path = Path(sys.argv[1])
path.parent.mkdir()
deck = Presentation()
deck.slide_width, deck.slide_height = Inches(40 / 3), Inches(7.5)
slide = deck.slides.add_slide(deck.slide_layouts[5])
slide.shapes.title.text = "Quarterly results"
slide.shapes.title.text_frame.margin_left = Pt(27.2)
slide.shapes.title.text_frame.margin_top = Pt(19.6)
for top, parts in [(2.1, ["Single control: 67"]), (3.2, ["Two runs: ", "67"]), (5.75, ["Mixed emphasis: ", "67"])]:
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(8.25), Inches(top), Inches(4.5), Inches(.75))
    for part in parts:
        run = box.text_frame.paragraphs[0].add_run()
        run.text = part
    if top == 2.1:
        box.text_frame.word_wrap = False
        run.font.size = Pt(20)
        box.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT
    if top == 5.75:
        box.name = "TextBox 27"
        run.font.bold = True
        run.font.color.rgb = RGBColor.from_string("FF8000")
deck.save(str(path))
`, file]);
  const digest = () => createHash("sha256").update(readFileSync(file)).digest("hex");
  const original = readFileSync(file);
  const before = digest();
  await openNative(page, name, file,
    // The 960 × 540 pt fixture inherits the 44 pt centred master title. Its
    // asymmetric insets shift the centre from (360, 66.625) to (370, 74.625).
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 540">
      <text x="370" y="74.625" dominant-baseline="central" text-anchor="middle"
        font-family="Calibri, sans-serif" font-size="44">Quarterly results</text>
    </svg>`);
  const field = page.getByLabel("Object text");
  const title = page.getByRole("button", { name: /Select Title .*Quarterly results/ });
  const bar = page.locator("[data-format-bar]");
  await title.click();
  await expect(field).toHaveCount(0);
  await expect(bar.getByLabel("Edit text")).toBeVisible();
  await expect(bar.getByLabel("Delete object")).toHaveCount(0);
  const frame = (await page.locator("[data-selection]").boundingBox())!;
  expect((await bar.boundingBox())!.y).toBeGreaterThan(frame.y + frame.height);
  await page.keyboard.press("Enter");
  await expect(field).toBeFocused();
  expect(await field.boundingBox()).toEqual(await title.boundingBox());
  await page.keyboard.press("Escape");
  await expect(field).toHaveCount(0);
  await expect(title).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(bar).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Expand Viewer" })).toHaveCount(0);
  const single = page.getByRole("button", { name: /Select .*Single control/ });
  await single.dblclick();
  await expect(field).toBeFocused();
  await expect(field).toHaveValue("Single control: 67");
  await expect(field).toHaveAttribute("wrap", "off");
  await expect(field).toHaveCSS("font-size", "10px");
  await expect(field).toHaveCSS("text-align", "right");
  expect(digest()).toBe(before);
  for (const label of ["Two runs", "Mixed emphasis"]) {
    const box = page.getByRole("button", { name: new RegExp("Select .*" + label) });
    if (label === "Two runs") await box.dblclick();
    else await box.click();
    await expect(box).toHaveAttribute("aria-pressed", "true");
    await expect(field).toHaveCount(0);
    await expect(page.getByText("Apply text")).toHaveCount(0);
    await expect(bar.getByLabel("Apply fill")).toBeEnabled();
    await expect(bar.getByLabel("Delete object")).toBeEnabled();
    await expect(bar.getByText(/multiple text runs.*edit.*PowerPoint/i)).toBeVisible();
    expect(digest()).toBe(before);
    await page.keyboard.press("Escape");
  }
  const rendered = await titleInk(title);
  await title.dblclick();
  await expect(field).toBeFocused();
  await expect(field).toHaveCSS("font-size", "22px");
  await expect(field).toHaveCSS("text-align", "center");
  await field.press("ArrowRight");
  const editing = await titleInk(field);
  expect(rendered.height).toBeGreaterThan(12);
  expect(Math.abs(editing.height - rendered.height)).toBeLessThanOrEqual(3);
  expect(Math.abs(editing.x - rendered.x)).toBeLessThanOrEqual(2);
  expect(Math.abs(editing.y - rendered.y)).toBeLessThanOrEqual(3);
  await field.fill("Annual results");
  const saved = page.waitForResponse("**/slides/native");
  await field.press("Escape");
  expect((await saved).ok()).toBeTruthy();
  const updated = page.getByRole("button", { name: /Select Title .*Annual results/ });
  await expect(updated).toBeVisible();
  await page.getByRole("button", { name: "Close Viewer", exact: true }).click();
  await page.getByRole("button", { name: /native-chart-text.pptx Read/ }).click();
  await updated.dblclick();
  await expect(field).toHaveValue("Annual results");
  execFileSync("python", ["-c", `
from zipfile import ZipFile
from io import BytesIO
import sys
with ZipFile(BytesIO(sys.stdin.buffer.read())) as old, ZipFile(sys.argv[1]) as new:
    assert sorted(old.namelist()) == sorted(new.namelist())
    for part in old.namelist():
        expected = old.read(part)
        if part == "ppt/slides/slide1.xml":
            assert expected.count(b"Quarterly results") == 1
            expected = expected.replace(b"Quarterly results", b"Annual results")
        assert new.read(part) == expected, part
`, file], { input: original });
});

for (const first of process.env.COSCRIBE_E2E_NATIVE ? ["Office"] : ["and", "annual"]) {
test(`native typing keeps the centred title baseline and wraps a single run at 25% (${first})`, async ({ page }) => {
  test.skip(!WORKSPACE);
  const name = freshDeckName();
  const file = join(WORKSPACE!, name, "native-chart-text.pptx");
  execFileSync("python", ["-c", `
from pathlib import Path
import sys
from pptx import Presentation
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt
path = Path(sys.argv[1])
path.parent.mkdir()
deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[5])
slide.shapes.title.text = "Quarterly results"
box = slide.shapes.add_textbox(Inches(2), Inches(3), Inches(6), Inches(2))
box.text = "Quarterly results and annual forecasts"
frame = box.text_frame
frame.word_wrap = True
frame.auto_size = None
frame.vertical_anchor = MSO_ANCHOR.MIDDLE
frame.paragraphs[0].alignment = PP_ALIGN.CENTER
frame.paragraphs[0].runs[0].font.size = Pt(32)
deck.save(str(path))
`, file]);
  const original = readFileSync(file);
  // Office may put “annual” on either line depending on the installed font.
  const long = first === "annual";
  await openNative(page, name, file, `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 540">
    <g font-family="Calibri, Carlito, Noto Sans, sans-serif" text-anchor="middle">
      <text x="360" y="84.22" font-size="44">Quarterly results</text>
      <text x="360" y="281.57" font-size="32">${long ? "Quarterly results and annual" : "Quarterly results and"}</text>
      <text x="360" y="319.98" font-size="32">${long ? "forecasts" : "annual forecasts"}</text>
    </g>
  </svg>`);
  const title = page.getByRole("button", { name: /Select Title .*Quarterly/ });
  const wrap = page.getByRole("button", { name: /Select Text .*Quarterly/ });
  const field = page.getByLabel("Object text");
  for (const theme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: theme });
    await page.waitForFunction((value) => document.documentElement.dataset.theme === value, theme);
    const rendered = await titleInk(title);
    await title.dblclick();
    await field.press("ArrowRight");
    const editing = await titleInk(field);
    expect(rendered.baseline).toBeGreaterThan(0);
    expect(editing.baseline, theme).toBe(rendered.baseline);
    expect(rendered.widths).toHaveLength(1);
    expect(editing.widths).toHaveLength(1);
    expect(Math.abs(editing.widths[0] - rendered.widths[0]), theme).toBeLessThanOrEqual(8);
    await field.press("Escape");
    await page.getByLabel("PowerPoint objects").click({ position: { x: 4, y: 4 } });
    const before = await titleInk(wrap);
    await wrap.dblclick();
    await field.press("ArrowRight");
    const after = await titleInk(field);
    expect(before.widths, theme).toHaveLength(2);
    expect(after.widths, theme).toHaveLength(before.lines);
    for (const [i, width] of before.widths.entries()) {
      expect(Math.abs(after.widths[i] - width), theme).toBeLessThanOrEqual(8);
    }
    // Check the actual word boundary too. Two lines alone missed “annual”
    // moving to the first line on machines with a narrower Calibri substitute.
    // The two alternatives have very different proportions, independent
    // of the font. Use the actual raster as the oracle on Office runs.
    const annualFirst = before.widths[0] > 2 * before.widths[1];
    if (first !== "Office") expect(annualFirst).toBe(long);
    await field.press("Control+Home");
    await field.press("End");
    expect(await field.evaluate((el: HTMLTextAreaElement) =>
      el.value.slice(0, el.selectionStart).trimEnd())).toBe(
      annualFirst ? "Quarterly results and annual" : "Quarterly results and",
    );
    await expect(field).toHaveValue("Quarterly results and annual forecasts");
    expect(await field.evaluate((el: HTMLTextAreaElement) =>
      el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight)).toBe(true);
    await field.fill("Forecasts");
    expect((await titleInk(field)).lines).toBe(1);
    await field.fill("Quarterly results and annual forecasts");
    expect((await titleInk(field)).lines).toBe(2);
    await field.press("Escape");
    await page.getByLabel("PowerPoint objects").click({ position: { x: 4, y: 4 } });
  }
  expect(readFileSync(file)).toEqual(original);
});
}

test("PowerPoint controls stay reachable when only part of the selected box is on screen", async ({ page }) => {
  test.skip(!WORKSPACE);
  const name = freshDeckName();
  const file = join(WORKSPACE!, name, "native-chart-text.pptx");
  execFileSync("python", ["-c", `
from pathlib import Path
from pptx import Presentation
from pptx.util import Inches
import sys
path = Path(sys.argv[1])
path.parent.mkdir()
deck = Presentation()
deck.slide_width, deck.slide_height = Inches(40 / 3), Inches(7.5)
title = deck.slides.add_slide(deck.slide_layouts[5]).shapes.title
title.left, title.width, title.top = Inches(1), Inches(10), Inches(2)
title.height = Inches(1)
title.text = "Quarterly results"
deck.save(path)
`, file]);
  await openNative(page, name, file, '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 540"><text x="432" y="196">Quarterly results</text></svg>');
  await page.getByRole("button", { name: /^Zoom / }).click();
  await page.getByRole("menuitemradio", { name: "100%", exact: true }).click();
  const title = page.getByRole("button", { name: /Select Title .*Quarterly results/ });
  await title.click();
  const stage = page.locator("[data-slide-stage]");
  const bar = page.locator("[data-format-bar]");
  const check = async (left: number) => {
    await stage.evaluate((el, x) => { el.scrollLeft = x; }, left);
    await expect.poll(() => bar.evaluate((el) => {
      const stage = el.closest<HTMLElement>("[data-slide-stage]")!;
      const edge = stage.getBoundingClientRect().left;
      const { left, right } = el.getBoundingClientRect();
      return Math.min(left - edge, edge + stage.clientWidth - right);
    })).toBeGreaterThanOrEqual(0);
  };
  await check(500);
  await check(0);
  await bar.getByLabel("Edit text").click();
  await expect(page.getByLabel("Object text")).toHaveValue("Quarterly results");
});
