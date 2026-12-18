import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { freshDeckName, WORKSPACE } from "./slides-helpers";
import { freshThreadPath, waitForConnected } from "./helpers";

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
from pptx.util import Inches
path = Path(sys.argv[1])
path.parent.mkdir()
deck = Presentation()
deck.slide_width, deck.slide_height = Inches(40 / 3), Inches(7.5)
slide = deck.slides.add_slide(deck.slide_layouts[5])
slide.shapes.title.text = "Quarterly results"
for top, parts in [(2.1, ["Single control: 67"]), (3.2, ["Two runs: ", "67"]), (5.75, ["Mixed emphasis: ", "67"])]:
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(8.25), Inches(top), Inches(4.5), Inches(.75))
    for part in parts:
        run = box.text_frame.paragraphs[0].add_run()
        run.text = part
    if top == 5.75:
        box.name = "TextBox 27"
        run.font.bold = True
        run.font.color.rgb = RGBColor.from_string("FF8000")
deck.save(str(path))
`, file]);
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
with patch.object(view_foreign, "_pdf"):
    print(json.dumps(view_foreign.foreign_deck(path, path.parent)))
`, file]);
      return route.fulfill({ contentType: "application/json", body });
    });
    await page.route(/\/slides\/0\/svg/, (route) => route.fulfill({
      contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"/>',
    }));
  }
  const digest = () => createHash("sha256").update(readFileSync(file)).digest("hex");
  const original = readFileSync(file);
  const before = digest();
  await page.goto(freshThreadPath("native-text"));
  await waitForConnected(page);
  await page.locator("textarea").fill(`open it [[stub-tool read_pptx {"path":"${name}/native-chart-text.pptx"}]]`);
  await page.keyboard.press("Enter");
  await page.getByTitle("Show task details").click();
  await page.getByRole("button", { name: /native-chart-text.pptx Read/ }).click();
  await page.getByRole("button", { name: "Expand Viewer" }).click();
  const field = page.getByLabel("Object text");
  const title = page.getByRole("button", { name: /Select Title .*Quarterly results/ });
  const bar = page.locator("[data-format-bar]");
  await page.getByRole("button", { name: /^Zoom / }).click();
  await page.getByRole("menuitemradio", { name: "25%", exact: true }).click();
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
  const single = page.getByRole("button", { name: /Select .*Single control/ });
  await single.dblclick();
  await expect(field).toBeFocused();
  await expect(field).toHaveValue("Single control: 67");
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
  await title.dblclick();
  await expect(field).toBeFocused();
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
