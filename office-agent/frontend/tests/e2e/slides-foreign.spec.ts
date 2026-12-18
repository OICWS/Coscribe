import "./native-text-reason";
import { execFileSync } from "node:child_process";
import { expect, test, type Page } from "@playwright/test";
import { freshDeckName, WORKSPACE } from "./slides-helpers";
import { freshThreadPath, waitForConnected } from "./helpers";

// Without native capabilities an imported file stays read-only. The controls that change it are
// left out, and a slide the server cannot draw says so instead of showing a broken picture.
test.skip(!WORKSPACE, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");
test.use({ viewport: { width: 1600, height: 1000 } });

const SLIDE = { kind: "page", notes: "", transition: null, background: null, elements: [] };
const SVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080"><rect width="1920" height="1080" fill="#e8eefc"/></svg>`;

/** What the server answers for a deck coscribe did not build; the e2e runner has no office program to draw one. */
async function answerAsForeign(page: Page, drawable: boolean) {
  await page.route(/\/slides\?path=/, (route) =>
    route.fulfill({
      json: { title: "Foreign", folder: "", changed: false, readOnly: true, slides: [{ ...SLIDE, name: "slide 1" }, { ...SLIDE, name: "slide 2" }] },
    }),
  );
  await page.route(/\/slides\/\d+\/svg/, (route) =>
    drawable ? route.fulfill({ body: SVG, contentType: "image/svg+xml" }) : route.fulfill({ status: 500, json: { error: "no office program" } }),
  );
}

async function openForeignDeck(page: Page, name: string, drawable = true, native = false) {
  execFileSync("python", [
    "-c",
    `from pptx import Presentation
p = Presentation()
for title in ("First", "Second"):
    slide = p.slides.add_slide(p.slide_layouts[5])
    slide.shapes.title.text = title
if ${native ? "True" : "False"}:
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches
    from pptx.dml.color import RGBColor
    p.slides[0].shapes.title.text_frame.paragraphs[0].runs[0].text = "First\\nLine"
    box = p.slides[0].shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(2), Inches(3), Inches(6), Inches(1))
    box.fill.solid()
    box.fill.fore_color.rgb = RGBColor(22,90,144)
    box.text = "Quarterly results"
p.save(r"${WORKSPACE}/${name}.pptx")`,
  ]);
  if (!native) await answerAsForeign(page, drawable);
  await page.goto(freshThreadPath("foreign"));
  await waitForConnected(page);
  await page.locator("textarea").fill(`open it [[stub-tool read_pptx {"path":"${name}.pptx"}]]`);
  await page.keyboard.press("Enter");
  await page.getByTitle("Show task details").click();
  await page.getByRole("button", { name: `${name}.pptx Read` }).click();
  await page.getByRole("button", { name: "Expand Viewer" }).click();
  await expect(page.getByRole("button", { name: "Slide 1" }).first()).toBeVisible();
}

test("a deck coscribe did not build has no controls that change it", async ({ page }) => {
  await openForeignDeck(page, freshDeckName());

  await expect(page.getByText(/Read-only: the source pages for this presentation are unavailable/i)).toBeVisible();
  for (const name of ["New slide", "Comment", "Comment options", "Properties panel"]) {
    await expect(page.getByRole("button", { name, exact: true })).toHaveCount(0);
  }
  await expect(page.getByRole("button", { name: "Edit the slide" })).toHaveCount(0);

  // A right-click on a thumbnail offers no slide menu.
  await page.getByRole("button", { name: "Slide 2" }).click({ button: "right" });
  await expect(page.getByRole("menu", { name: "Slide" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Slide 2" })).toHaveAttribute("draggable", "false");
});

test("a slide that cannot be drawn says so instead of showing a broken picture", async ({ page }) => {
  await openForeignDeck(page, freshDeckName(), false);

  await expect(page.getByText("This slide can't be shown here").first()).toBeVisible();
});

async function openNativeDeck(page: Page) {
  const name = freshDeckName();
  const native = {
    version: "base-revision", ratio: 4/3, undo: false, redo: false,
    slides: [
      { id: 701, objects: [
        { id: 91, name: "Heading", text: "First", actions: ["text"] },
        { id: 92, name: "Caption", text: "First\nLine", actions: ["text", "fill"] },
      ] },
      { id: 702, objects: [] },
    ],
  };
  await page.route(/\/slides\?path=/, (route) => route.fulfill({
    json: { title: "Imported", folder: "", changed: false, readOnly: true, native, slides: [{ ...SLIDE, name: "slide 1" }, { ...SLIDE, name: "slide 2" }] },
  }));
  await page.route(/\/slides\/\d+\/svg/, (route) => route.fulfill({ body: SVG, contentType: "image/svg+xml" }));
  await page.route("**/slides/native", (route) => route.fulfill({ status: 409, json: { error: "Presentation changed." } }));
  await openForeignDeck(page, name, true, true);
  return name;
}

test("a line break in a native text run stays intact and does not create a draft", async ({ page }) => {
  await openNativeDeck(page);
  const choose = page.getByLabel("Choose a PowerPoint object");
  await choose.selectOption("92");
  const text = page.getByLabel("Object text");
  await expect(text).toHaveValue("First\nLine");
  await expect(text).not.toBeEditable();
  await expect(page.getByText("Apply text")).toHaveCount(0);
  await expect(page.getByText("Apply fill")).toBeEnabled();
  await choose.selectOption("91");
  await expect(text).toHaveValue("First");
  await expect(text).toBeEditable();
  await text.fill("Pasted\nlines");
  await page.getByText("Apply text").click();
  await expect(text).toHaveValue("Pasted\nlines");
  await expect(text).toHaveJSProperty("validationMessage", "Remove the line breaks before applying text.");
});

test("a native text draft survives thumbnail, keyboard and Canvas navigation until discarded", async ({ page }) => {
  await openNativeDeck(page);
  await page.getByLabel("Choose a PowerPoint object").selectOption("91");
  const text = page.getByLabel("Object text");
  const second = page.getByRole("button", { name: "Slide 2", exact: true });
  await text.fill("Edited title");
  await second.click();
  await expect(second).toHaveAttribute("aria-current", "false");
  await expect(text).toBeFocused();
  await second.press("PageDown");
  await expect(text).toHaveValue("Edited title");
  const canvas = page.getByRole("radio", { name: "Canvas" });
  await canvas.click();
  await expect(canvas).not.toBeChecked();
  await expect(text).toHaveValue("Edited title");
  await page.getByLabel("PowerPoint objects").getByRole("button", { name: "Close" }).click();
  await second.click();
  await expect(second).toHaveAttribute("aria-current", "true");
  await canvas.click();
  await expect(canvas).toBeChecked();
});

test("native operations are bound to the original revision and stale edits surface an error", async ({ page }) => {
  const name = await openNativeDeck(page);
  await page.getByLabel("Choose a PowerPoint object").selectOption("91");
  await expect(page.getByText("Delete object")).toHaveCount(0);
  await page.getByLabel("Object text").fill("New title");
  const request = page.waitForRequest("**/slides/native");
  await page.getByLabel("Object text").press("Enter");
  const sent = (await request).postDataBuffer()!.toString();
  for (const value of [name, "base-revision", "701", "91", "New title"]) expect(sent).toContain(value);
  await expect(page.getByRole("alert").filter({ hasText: "Presentation changed." })).toBeVisible();
  await page.getByRole("button", { name: "Slide 2", exact: true }).click();
  await expect(page.getByLabel("Object text")).toHaveValue("New title");
  await page.getByLabel("Choose a PowerPoint object").selectOption("");
  await expect(page.getByRole("alert").filter({ hasText: "keep a private draft" })).toBeVisible();
  await expect(page.getByLabel("Choose a PowerPoint object")).toHaveValue("91");
  await expect(page.getByLabel("Object text")).toHaveValue("New title");
  await page.getByLabel("Object text").fill("First");
  const paste = page.waitForRequest("**/slides/native");
  await page.getByLabel("Object text").evaluate((input) => {
    const data = new DataTransfer();
    data.setData("text/plain", "ignore");
    data.items.add(new File(["image"], "paste.png", { type: "image/png" }));
    input.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
  });
  const image = (await paste).postDataBuffer()!.toString();
  for (const value of ["base-revision", "701", "picture", "paste.png"]) expect(image).toContain(value);
});

test("discard waits for the deck to reload before accepting another draft", async ({ page }) => {
  await openNativeDeck(page);
  const choose = page.getByLabel("Choose a PowerPoint object");
  const text = page.getByLabel("Object text");
  await choose.selectOption("91");
  await text.fill("First draft");
  await text.press("Enter");
  await expect(page.getByRole("alert").filter({ hasText: "Presentation changed." })).toBeVisible();

  let resume!: () => void;
  const hold = new Promise<void>((resolve) => { resume = resolve; });
  const deck = /\/slides\?path=/;
  await page.route(deck, async (route) => {
    await hold;
    await route.fallback();
  });
  const requested = page.waitForRequest(deck);
  await page.getByRole("button", { name: "Discard and refresh" }).click();
  await requested;
  try {
    await expect(choose).toBeDisabled();
    await expect(text).toHaveCount(0);
    await page.getByRole("button", { name: "Slide 2", exact: true }).click();
    await expect(page.getByRole("button", { name: "Slide 1", exact: true })).toHaveAttribute("aria-current", "true");
  } finally {
    resume();
  }
  // Even a refresh that returns the same file version must unlock the controls.
  await expect(choose).toBeEnabled();
  await choose.selectOption("91");
  await text.fill("Second draft");
  await expect(text).toHaveValue("Second draft");
});

test("native text, fill, image, delete and undo survive a real Office render", async ({ page }) => {
  test.skip(!process.env.COSCRIBE_E2E_NATIVE, "Requires a server with a working Office converter");
  test.setTimeout(100_000);
  const name = freshDeckName();
  await openForeignDeck(page, name, true, true);
  const choose = page.getByLabel("Choose a PowerPoint object");
  const select = () => choose.selectOption("3");
  const state = () => JSON.parse(execFileSync("python", ["-c", `
from pptx import Presentation
import json
p = Presentation(r"${WORKSPACE}/${name}.pptx")
s = p.slides[0].shapes
assert s.title.text == "First\\nLine"
print(json.dumps([len(s), s[1].text if len(s)>1 and s[1].has_text_frame else "", p.slides[1].shapes.title.text]))
`], { encoding: "utf8" }));
  const done = async () => {
    await expect(choose).toBeEnabled();
    await expect(page.getByText("Saving…")).toHaveCount(0);
  };
  const text = page.getByLabel("Object text");
  await choose.selectOption("2");
  await expect(text).toHaveValue("First\nLine");
  await expect(text).not.toBeEditable();
  await page.getByRole("button", { name: /Select .*Quarterly results/ }).dblclick();
  await expect(text).toBeFocused();
  await expect(text).toHaveValue("Quarterly results");
  await text.fill("Annual results");
  await page.getByText("Apply text").click();
  await done();
  expect(state()).toEqual([2, "Annual results", "Second"]);
  await select();
  await page.getByText("Apply fill").click();
  await done();
  const picker = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Insert picture" }).click();
  const buffer = await page.screenshot({ clip: { x: 0, y: 0, width: 50, height: 50 } });
  await (await picker).setFiles({ name: "picture.png", buffer, mimeType: "image/png" });
  await expect(choose.locator("option")).toHaveCount(4);
  expect(state()).toEqual([3, "Annual results", "Second"]);
  await select();
  await page.getByText("Delete object").click();
  await page.getByText("Confirm delete").click();
  await done();
  expect(state()).toEqual([2, "", "Second"]);
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await done();
  expect(state()).toEqual([3, "Annual results", "Second"]);
  await page.getByRole("button", { name: "Redo", exact: true }).click();
  await done();
  expect(state()).toEqual([2, "", "Second"]);
});
