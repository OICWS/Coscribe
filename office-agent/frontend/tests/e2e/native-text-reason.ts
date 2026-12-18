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
slide = deck.slides.add_slide(deck.slide_layouts[6])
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
  const original = digest();
  await page.goto(freshThreadPath("native-text"));
  await waitForConnected(page);
  await page.locator("textarea").fill(`open it [[stub-tool read_pptx {"path":"${name}/native-chart-text.pptx"}]]`);
  await page.keyboard.press("Enter");
  await page.getByTitle("Show task details").click();
  await page.getByRole("button", { name: /native-chart-text.pptx Read/ }).click();
  await page.getByRole("button", { name: "Expand Viewer" }).click();
  const field = page.getByLabel("Object text");
  const single = page.getByRole("button", { name: /Select .*Single control/ });
  await single.dblclick();
  await expect(field).toBeFocused();
  await expect(field).toHaveValue("Single control: 67");
  expect(digest()).toBe(original);
  for (const label of ["Two runs", "Mixed emphasis"]) {
    const box = page.getByRole("button", { name: new RegExp("Select .*" + label) });
    if (label === "Two runs") await box.dblclick();
    else await box.click();
    await expect(box).toHaveAttribute("aria-pressed", "true");
    await expect(field).toHaveCount(0);
    await expect(page.getByText("Apply text")).toHaveCount(0);
    await expect(page.getByText("Apply fill")).toBeEnabled();
    await expect(page.getByText("Delete object")).toBeEnabled();
    await expect.soft(page.getByText(/multiple text runs.*edit.*PowerPoint/i)).toBeVisible({ timeout: 2000 });
    expect(digest()).toBe(original);
  }
  await single.dblclick();
  await expect(field).toBeEditable();
  await field.fill("Single control: 68");
  const saved = page.waitForResponse("**/slides/native");
  await page.getByText("Apply text").click();
  expect((await saved).ok()).toBeTruthy();
  execFileSync("python", ["-c", `
from pptx import Presentation
import sys
shapes = Presentation(sys.argv[1]).slides[0].shapes
assert [box.text for box in shapes] == ["Single control: 68", "Two runs: 67", "Mixed emphasis: 67"]
`, file]);
});
