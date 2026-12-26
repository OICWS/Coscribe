import "./native-text-reason";
import { readFileSync } from "node:fs";
import { join } from "node:path";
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
  // Deliberately stale against the actual file. Let the native save endpoint reject it.
  const native = {
    version: "base-revision", ratio: 4/3, undo: false, redo: false,
    slides: [
      { id: 701, objects: [
        { id: 91, name: "Heading", text: "First", actions: ["text", "fill"] },
        { id: 92, name: "Caption", text: "First\nLine", actions: ["text", "fill"] },
      ] },
      { id: 702, objects: [] },
    ],
  };
  const elements = [
    { id: "91", label: "Heading", box: [0.1, 0.1, 0.6, 0.12] },
    { id: "92", label: "Caption", box: [0.1, 0.6, 0.6, 0.15] },
  ];
  await page.route(/\/slides\?path=/, (route) => route.fulfill({
    json: { title: "Imported", folder: "", changed: false, readOnly: true, native, slides: [{ ...SLIDE, elements, name: "slide 1" }, { ...SLIDE, name: "slide 2" }] },
  }));
  await page.route(/\/slides\/\d+\/svg/, (route) => route.fulfill({ body: SVG, contentType: "image/svg+xml" }));
  await openForeignDeck(page, name, true, true);
  return name;
}

test("imported slides share the stage controls and identify unavailable edits", async ({ page }) => {
  await openNativeDeck(page);
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  for (const name of ["Add a text box", "Insert a table", "Insert a shape", "Properties panel", "New slide"]) {
    await expect(button(name)).toBeVisible();
    await expect(button(name)).toBeDisabled();
    await expect(button(name)).toHaveAttribute("title", /unavailable.*imported/i);
  }
  await expect(button("Insert a picture")).toBeEnabled();
  for (const name of ["Undo", "Redo"]) {
    await expect(button(name)).toBeVisible();
    await expect(button(name)).toBeDisabled();
  }
  await page.getByRole("button", { name: /^Zoom / }).click();
  await expect(page.getByRole("menuitem", { name: /^Zoom in/ })).toBeVisible();
  await expect(page.getByRole("menuitem", { name: /^(Undo|Redo)/ })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await page.getByLabel("Select Heading").click();
  const bar = page.locator("[data-format-bar]");
  await expect(bar.getByRole("button", { name: "Edit text" })).toBeEnabled();
  await expect(bar.getByRole("button", { name: "Properties" })).toBeDisabled();
  await button("Slide 2").click();
  await expect(button("Slide 2")).toHaveAttribute("aria-current", "true");
  await page.setViewportSize({ width: 390, height: 800 });
  const top = (name: string) => button(name).evaluate((el) => el.getBoundingClientRect().top);
  await expect.poll(async () => (await top("Properties panel")) - (await top("Insert a picture"))).toBeGreaterThan(32);
  await page.getByRole("radio", { name: "Canvas" }).click();
  await expect(button("Insert a picture")).toHaveCount(0);
  await expect(button("Slide 1")).toBeVisible();
});

test("the imported fill swatch stays with Apply and only commits on confirmation", async ({ page }) => {
  await openNativeDeck(page);
  await page.getByLabel("Select Heading").click();
  const bar = page.locator("[data-format-bar]");
  const edit = bar.getByLabel("Edit text");
  const colour = bar.getByLabel("Fill colour");
  const apply = bar.getByLabel("Apply fill");
  const [t, swatch, check] = await Promise.all([edit, colour, apply].map((control) =>
    control.evaluate((el) => {
      const { left, right, width, height } = el.getBoundingClientRect();
      return { left, right, width, height };
    })));
  expect(swatch.height).toBe(t.height);
  expect(swatch.width).toBe(check.width);
  expect(swatch.left - t.right).toBeGreaterThan(check.left - swatch.right);
  await edit.click();
  await expect(colour).toBeDisabled();
  await expect(apply).toBeDisabled();
  await page.getByLabel("Object text").press("Escape");

  const writes: string[] = [];
  page.on("request", (r) => { if (r.url().endsWith("/slides/native")) writes.push(r.postDataBuffer()!.toString()); });
  await edit.press("Tab");
  await expect(colour).toBeFocused();
  await colour.fill("#254769");
  await colour.press("Tab");
  await expect(apply).toBeFocused();
  expect(writes).toEqual([]);
  const sent = page.waitForRequest("**/slides/native");
  await apply.press("Enter");
  await sent;
  expect(writes).toHaveLength(1);
  expect(writes[0]).toContain("#254769");
});

for (const refusal of ["line break", "stale revision", "rejected draft"]) {
  test("an imported slide clears the previous save notice on " + refusal, async ({ page }) => {
    if (refusal === "rejected draft") {
      await page.route(/\/slides\/drafts\?path=/, (route) => route.fulfill({ json: [{
        id: "draft", sequence: 1, version: "base-revision", edits: [{ index: 0, target: 91, text: "Private title" }],
      }] }));
    }
    const name = await openNativeDeck(page);
    const file = () => readFileSync(join(WORKSPACE!, name + ".pptx"));
    const original = file();
    // This preview has no Office renderer. Supply one receipt with an unchecked field,
    // then let the real editor or server refuse the next edit.
    await page.route("**/slides/native", (route) => route.fulfill({ json: {
      version: "base-revision",
      receipt: { requested: ["fill slide 1 shape 91"], allowed_consequences: [], collateral: [], unverified: ["Layout"] },
    } }), { times: 1 });
    const title = page.getByLabel("Select Heading");
    await title.click();
    await page.getByLabel("Apply fill").click();
    const notice = page.getByRole("status", { name: "Slide save" });
    const details = notice.getByRole("region", { name: "Save details" });
    await expect(notice.getByRole("button", { name: "Save details" })).toBeVisible();
    await expect(details).toBeHidden();
    await notice.getByRole("button").click();
    await expect(details).toBeVisible();
    await expect(details).toContainText("Saved · fill on slide 1, shape 91");
    await expect(details).toContainText("Not verified · Layout");
    await page.keyboard.press("Escape");
    await expect(details).toBeHidden();
    const local = refusal === "line break";
    if (refusal === "rejected draft") {
      await page.getByRole("button", { name: "Apply draft" }).click();
    } else {
      await title.dblclick();
      const text = page.getByLabel("Object text");
      await text.fill(local ? "Two\nlines" : "New title");
      await text.press("Enter");
    }
    await expect(page.getByRole("alert")).toContainText(local ? "Remove the line breaks" : "Presentation changed.");
    await expect(notice).toHaveCount(0);
    expect(file()).toEqual(original);
  });
}

test("a line break in a native text run stays intact and does not create a draft", async ({ page }) => {
  await openNativeDeck(page);
  const text = page.getByLabel("Object text");
  const writes: string[] = [];
  page.on("request", (r) => { if (r.method() !== "GET" && r.url().includes("/slides/")) writes.push(r.url()); });
  await page.getByLabel("Select Caption").dblclick();
  await expect(text).toHaveCount(0);
  await expect(page.locator("[data-format-bar]")).toContainText("Edit multiline text in PowerPoint.");
  await expect(page.getByLabel("Apply fill")).toBeEnabled();
  const title = page.getByLabel("Select Heading");
  await title.dblclick();
  await expect(text).toHaveValue("First");
  const slide = (await page.locator("[data-slide]").boundingBox())!;
  const hit = (await text.boundingBox())!;
  expect(hit.x - slide.x).toBeCloseTo(slide.width * (0.125 + 0.75 * 0.1), 0);
  expect(hit.y - slide.y).toBeCloseTo(slide.height * 0.1, 0);
  expect(writes).toEqual([]);
  await text.fill("Pasted\nlines");
  await text.press("Escape");
  await expect(text).toHaveValue("Pasted\nlines");
  await expect(page.getByRole("alert")).toContainText("Remove the line breaks");
  expect(writes.some((url) => url.endsWith("/slides/native"))).toBe(false);
});

test("a native text draft survives thumbnail, keyboard and Canvas navigation until discarded", async ({ page }) => {
  await openNativeDeck(page);
  await page.getByLabel("Select Heading").dblclick();
  const text = page.getByLabel("Object text");
  const second = page.getByRole("button", { name: "Slide 2", exact: true });
  await text.fill("Edited title");
  await second.click();
  await expect(second).toHaveAttribute("aria-current", "false");
  await expect(page.getByRole("alert")).toContainText("Presentation changed.");
  await expect(text).toBeFocused();
  await second.press("PageDown");
  await expect(text).toHaveValue("Edited title");
  const canvas = page.getByRole("radio", { name: "Canvas" });
  await canvas.click();
  await expect(canvas).not.toBeChecked();
  await expect(text).toHaveValue("Edited title");
  await page.getByRole("button", { name: "Discard and refresh" }).click();
  await expect(page.getByLabel("Select Heading")).toBeEnabled();
  await second.click();
  await expect(second).toHaveAttribute("aria-current", "true");
  await canvas.click();
  await expect(canvas).toBeChecked();
});

test("native operations are bound to the original revision and stale edits surface an error", async ({ page }) => {
  const name = await openNativeDeck(page);
  await page.getByLabel("Select Heading").dblclick();
  await expect(page.getByLabel("Delete object")).toHaveCount(0);
  await page.getByLabel("Object text").fill("New title");
  const request = page.waitForRequest("**/slides/native");
  await page.getByLabel("Object text").press("Enter");
  const sent = (await request).postDataBuffer()!.toString();
  expect((await (await request).response())?.status()).toBe(409);
  for (const value of [name, "base-revision", "701", "91", "New title"]) expect(sent).toContain(value);
  await expect(page.getByRole("alert").filter({ hasText: "Presentation changed." })).toBeVisible();
  await page.getByRole("button", { name: "Slide 2", exact: true }).click();
  await expect(page.getByLabel("Object text")).toHaveValue("New title");
  await page.getByLabel("Select Caption").click();
  await expect(page.getByLabel("Select Heading")).toHaveAttribute("aria-pressed", "true");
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
  const name = await openNativeDeck(page);
  const bytes = () => readFileSync(join(WORKSPACE!, name + ".pptx"));
  const original = bytes();
  const choose = page.getByLabel("Select Heading");
  const text = page.getByLabel("Object text");
  await choose.dblclick();
  await text.fill("First draft");
  await text.press("Enter");
  await expect(page.getByRole("alert").filter({ hasText: "Presentation changed." })).toBeVisible();

  expect(bytes()).toEqual(original);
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
  await choose.dblclick();
  await text.fill("Second draft");
  await expect(text).toHaveValue("Second draft");
  await text.press("Escape");
  await expect(page.getByRole("alert")).toContainText("Presentation changed.");
  await page.getByRole("button", { name: "Close Viewer", exact: true }).click();
  await page.getByRole("button", { name: `${name}.pptx Read` }).click();
  const offer = page.getByRole("region", { name: "Slide recovery" });
  const download = page.waitForEvent("download");
  await offer.getByRole("button", { name: "Download draft content (.txt)" }).click();
  expect(readFileSync(await (await download).path(), "utf8")).toBe("Second draft");
  expect(bytes()).toEqual(original);
});

test("native text, fill, image, delete and undo survive a real Office render", async ({ page }) => {
  test.skip(!process.env.COSCRIBE_E2E_NATIVE, "Requires a server with a working Office converter");
  test.setTimeout(100_000);
  const name = freshDeckName();
  await openForeignDeck(page, name, true, true);
  const choose = page.getByRole("button", { name: /Select Title/ });
  const select = () => page.getByRole("button", { name: /Select .*Annual results/ }).press("Space");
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
  await choose.dblclick();
  await expect(text).toHaveCount(0);
  await expect(page.locator("[data-format-bar]")).toContainText("Edit multiline text in PowerPoint.");
  await page.getByRole("button", { name: /Select .*Quarterly results/ }).dblclick();
  await expect(text).toBeFocused();
  await expect(text).toHaveValue("Quarterly results");
  await text.fill("Annual results");
  await page.getByLabel("PowerPoint objects").click({ position: { x: 10, y: 10 } });
  await done();
  expect(state()).toEqual([2, "Annual results", "Second"]);
  const notice = page.getByRole("status", { name: "Slide save" });
  await expect(notice).toContainText("text on slide 1, shape");
  await expect(notice).not.toContainText("Not verified");
  await select();
  await page.getByLabel("Apply fill").click();
  await done();
  const picker = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Insert a picture" }).click();
  const buffer = await page.screenshot({ clip: { x: 0, y: 0, width: 50, height: 50 } });
  await (await picker).setFiles({ name: "picture.png", buffer, mimeType: "image/png" });
  await expect(page.getByLabel("Select Picture")).toBeVisible();
  expect(state()).toEqual([3, "Annual results", "Second"]);
  await select();
  await page.getByLabel("Delete object", { exact: true }).click();
  await page.getByText("Confirm delete").click();
  await done();
  expect(state()).toEqual([2, "", "Second"]);
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await done();
  expect(state()).toEqual([3, "Annual results", "Second"]);
  await expect(notice).toContainText("Undo saved");
  await page.getByRole("button", { name: "Redo", exact: true }).click();
  await done();
  expect(state()).toEqual([2, "", "Second"]);
  await expect(notice).toContainText("Redo saved");
});

test("a chat link to a slide goes there each time it is clicked, also in a deck that is open", async ({ page }) => {
  const name = await openNativeDeck(page);
  await page.goto(freshThreadPath("slide-link"));
  await waitForConnected(page);
  await page.locator("textarea").fill(`search [[stub-tool Grep {"query":"Second","pattern":"${name}.pptx"}]] [[stub-say Done.]]`);
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: /Searched/ }).click();
  const link = page.getByTestId("chat-log").getByRole("button", { name: "Slide 2", exact: true });
  const thumbnail = (number: number) => page.locator(`button[aria-label="Slide ${number}"][aria-current]`);
  for (let i = 0; i < 2; i++) {
    await link.click({ timeout: 5000 });
    await expect(thumbnail(2)).toHaveAttribute("aria-current", "true");
    await thumbnail(1).click();
    await expect(thumbnail(1)).toHaveAttribute("aria-current", "true");
  }
});
