import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import {
  WORKSPACE,
  clickSlide,
  describeSource,
  dragOnSlide,
  freshDeckName,
  goToSlide,
  openSectionDeck,
  pageSource,
  partsOf,
  pickColour,
  settled,
  until,
  setNumber,
  showProperties,
} from "./slides-helpers";

// The Slides editor's properties panels and containers against the real server: every case
// changes something in the panel or on the stage and checks the page the server saved (or the
// layout it read back), not only what the screen shows. Decks are built from section pages by
// fixtures/build_section_deck.py; slides.spec.ts covers select, move, resize and text.
test.skip(!WORKSPACE, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");
test.use({ viewport: { width: 1600, height: 1200 } });

const PANELS = "01-panels.html";
// The gap and padding of a container from Insert > Shapes (newElement in lib/slideSource.ts).
const INSERTED_GAP = 24;
const INSERTED_PADDING = 24;

test("text panel: a size change shows on the stage, and changing it by hand clears the text style", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name);
  await clickSlide(page, 160 + 450, 140 + 60);
  const panel = await showProperties(page);
  // The toolbar's toggle hides the panel; the panel carries no close button of its own.
  await expect(panel.getByRole("button", { name: /Hide the properties panel/ })).toHaveCount(0);
  // A text style retags the box (p to h1, ...), so the box is found by its words.
  const text = page.getByText("Panel text", { exact: true });

  await test.step("the size field changes the box on the stage", async () => {
    await expect(text).toHaveCSS("font-size", "32px");
    await setNumber(panel, "Size", 56);
    await expect(text).toHaveCSS("font-size", "56px");
    await expect.poll(() => pageSource(name, PANELS)).toContain("font-size:56px");
  });

  await test.step("a text style names the box in the saved page", async () => {
    await panel.getByRole("button", { name: "Text style" }).click();
    await page.getByRole("menu", { name: "Text style" }).getByRole("menuitemradio").first().click();
    await expect.poll(() => pageSource(name, PANELS)).toMatch(/data-text-style="[\w-]+"/);
  });

  await test.step("a size set by hand takes the box off its style", async () => {
    await setNumber(panel, "Size", 40);
    await expect(text).toHaveCSS("font-size", "40px");
    await expect.poll(() => pageSource(name, PANELS)).not.toContain("data-text-style");
    expect(pageSource(name, PANELS)).toContain("font-size:40px");
  });
});

test("table: a cell is typed into, and rows, columns and the header are set from the panel", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name);
  await clickSlide(page, 385, 500);
  const panel = await showProperties(page);
  const cells = async () => (await describeSource(page, pageSource(name, PANELS))).cells;

  await test.step("a double-click types into a cell and a click away saves it", async () => {
    await clickSlide(page, 385, 500, { dbl: true });
    // A visible table may still be its preview; type only once the intended cell is editing.
    await expect(page.locator('td[contenteditable="true"]').filter({ hasText: /^Alpha$/ })).toBeFocused();
    await page.keyboard.type("Gamma");
    await clickSlide(page, 1700, 1000);
    await expect.poll(cells).toEqual([["Name", "Value"], ["Gamma", "1"], ["Beta", "2"]]);
  });

  await test.step("rows and columns are added from the panel", async () => {
    await clickSlide(page, 385, 500);
    await setNumber(panel, "Rows", 4);
    await expect.poll(async () => (await describeSource(page, pageSource(name, PANELS))).table.rows).toBe(4);
    await setNumber(panel, "Columns", 3);
    await expect.poll(async () => (await describeSource(page, pageSource(name, PANELS))).table.cols).toBe(3);
    const grid = (await cells()).map((row) => row.length);
    expect(grid).toEqual([3, 3, 3, 3]);
    expect((await cells())[1].slice(0, 2)).toEqual(["Gamma", "1"]);
  });

  await test.step("the header toggle turns the header cells on and off", async () => {
    const header = panel.getByRole("switch", { name: "Header row" });
    const headers = async () => (await describeSource(page, pageSource(name, PANELS))).table.headers;
    await expect(header).toBeChecked();
    expect(await headers()).toBe(3);
    // The switch is controlled: it shows the new state once the editor publishes it.
    await header.click();
    await expect(header).not.toBeChecked();
    await expect.poll(headers).toBe(0);
    await settled(page);
    await header.click();
    await expect(header).toBeChecked();
    await expect.poll(headers).toBe(3);
  });
});

test("picture and shape: fill and corner radius set in the panel are saved", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name);
  await clickSlide(page, 1250 + 200, 140 + 120);
  const panel = await showProperties(page);
  await expect(panel.getByRole("button", { name: "Background", exact: true })).toContainText("#1A73E8");

  await pickColour(page, panel, "Background", "#E63946");
  await expect.poll(() => pageSource(name, PANELS)).toMatch(/id="card"[^>]*background:#E63946/i);
  await setNumber(panel, "Radius", 60);
  await expect.poll(() => pageSource(name, PANELS)).toMatch(/id="card"[^>]*border-radius:60px/);
  // The panel reads the values back from the saved page.
  await expect(panel.getByRole("button", { name: "Background", exact: true })).toContainText("#E63946");
  await expect(panel.getByRole("textbox", { name: "Radius" })).toHaveValue("60");
});

test("container: a row of two texts, a gap from the panel, and deleting one gives its room to the other", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name);
  await goToSlide(page, 2);
  await page.getByRole("button", { name: "Insert a shape" }).click();
  await page.getByRole("menuitem", { name: "Row container" }).click();
  const panel = await showProperties(page);
  const laid = async () => {
    const read = await partsOf(page, name, 1);
    // The container, then the two texts it holds, after the heading.
    return read && read.parts.length === 4 ? read.parts.slice(1).map((p) => p.box as number[]) : null;
  };
  const laidOut = async () => (await until(laid)) as number[][];

  await test.step("the stage shows the two texts side by side", async () => {
    const [row, one, two] = await laidOut();
    expect(one[1]).toBe(two[1]);
    expect(one[0] + one[2]).toBeLessThanOrEqual(two[0]);
    expect(one[2]).toBeCloseTo(two[2], 0);
    expect(one[0]).toBeGreaterThanOrEqual(row[0]);
    expect(two[0] + two[2]).toBeLessThanOrEqual(row[0] + row[2]);
    const texts = page.getByText("Text", { exact: true });
    await expect(texts).toHaveCount(2);
    const [a, b] = await Promise.all([texts.nth(0).boundingBox(), texts.nth(1).boundingBox()]);
    expect(a && b && a.x + a.width <= b.x + 1).toBe(true);
  });

  await test.step("a gap set in the panel moves them apart", async () => {
    const [, one, two] = await laidOut();
    const before = two[0] - (one[0] + one[2]);
    expect(before).toBe(INSERTED_GAP);
    await setNumber(panel, "Gap", 100);
    await expect.poll(async () => {
      const now = await laid();
      return now ? now[2][0] - (now[1][0] + now[1][2]) : null;
    }).toBe(100);
    expect(pageSource(name, "02-empty.html")).toContain("gap:100px");
  });

  await test.step("deleting one text gives the other the whole row", async () => {
    const [row, one] = await laidOut();
    await clickSlide(page, one[0] + one[2] / 2, one[1] + one[3] / 2);
    await page.keyboard.press("Delete");
    const read = await until(async () => {
      const found = await partsOf(page, name, 1);
      return found?.parts.length === 3 ? found : null;
    });
    const [container, rest] = read.parts.slice(1).map((p) => p.box as number[]);
    expect(container).toEqual(row);
    expect(rest[2]).toBeCloseTo(row[2] - 2 * INSERTED_PADDING, 0);
  });
});

test("drag: a text box dropped on a container becomes its child, and dragged out it leaves", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name);
  await goToSlide(page, 3);
  const file = "03-row.html";
  const stack = async () => (await describeSource(page, pageSource(name, file))).stack;
  const boxOf = async (index: number) => (await partsOf(page, name, 2))?.parts[index].box as number[];
  await expect.poll(async () => (await partsOf(page, name, 2))?.parts.length).toBe(4);

  await test.step("dropped to the right of the two texts it joins them as the third", async () => {
    // parts: the row, first, second, loose.
    await clickSlide(page, 400, 840);
    await expect(page.locator("[data-selection]")).toBeVisible();
    const row = await boxOf(0);
    await dragOnSlide(page, [400, 840], [row[0] + row[2] - 60, row[1] + row[3] / 2]);
    await expect.poll(stack).toEqual(["first", "second", "loose"]);
    expect((await describeSource(page, pageSource(name, file))).sectionChildren).toEqual(["row"]);
  });

  await test.step("dragged out of the container it is back on the slide with a place of its own", async () => {
    // The parts can be read before the row has laid out its new third child, when that box
    // still covers the second; wait until it sits after the second.
    await settled(page);
    await expect.poll(async () => {
      const [second, loose] = [await boxOf(2), await boxOf(3)];
      return loose[0] >= second[0] + second[2] - 1;
    }).toBe(true);
    const loose = await boxOf(3);
    await dragOnSlide(page, [loose[0] + loose[2] / 2, loose[1] + loose[3] / 2], [900, 800]);
    await expect.poll(stack).toEqual(["first", "second"]);
    const source = pageSource(name, file);
    const [style] = /<p id="loose" style="([^"]*)"/.exec(source)?.slice(1) ?? [];
    expect(style).toMatch(/(^|;)left:\d+px/);
    expect(style).toMatch(/(^|;)top:\d+px/);
    expect(style).not.toContain("flex-grow");
  });
});

test("bring forward on a child of a container swaps it with its sibling", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name);
  await goToSlide(page, 3);
  await expect.poll(async () => (await partsOf(page, name, 2))?.parts.length).toBe(4);
  const [, first, second] = (await partsOf(page, name, 2))?.parts.map((p) => p.box as number[]) ?? [];
  expect(first[0]).toBeLessThan(second[0]);
  await settled(page);

  await clickSlide(page, first[0] + first[2] / 2, first[1] + first[3] / 2);
  await page.getByRole("button", { name: "Properties", exact: true }).click();
  await page.getByRole("complementary", { name: "Slide properties" }).getByRole("button", { name: "Bring forward" }).click();

  await expect.poll(async () => (await describeSource(page, pageSource(name, "03-row.html"))).stack).toEqual(["second", "first"]);
  // The layout puts "First" where "Second" was, and "Second" where "First" was.
  await expect.poll(async () => (await partsOf(page, name, 2))?.parts[2].box?.[0]).toBe(second[0]);
  expect((await partsOf(page, name, 2))?.parts[1].box?.[0]).toBe(first[0]);
});

test("line: its ends are dragged to any direction, and the line turns when they cross", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name);
  await goToSlide(page, 4);
  const LINE = "04-line.html";
  await clickSlide(page, 700, 300);
  await expect(page.locator("[data-line-end]")).toHaveCount(2);

  await test.step("the right end is pulled down: the line slopes down to the right", async () => {
    await dragOnSlide(page, [1000, 300], [1000, 500]);
    await expect.poll(() => pageSource(name, LINE)).toMatch(/left:400px;top:300px;width:600px;height:200px/);
    expect(pageSource(name, LINE)).not.toContain("data-direction");
  });

  await test.step("the left end is pulled below the right one: the line rises to the right", async () => {
    await settled(page);
    await dragOnSlide(page, [400, 300], [400, 700]);
    await expect.poll(() => pageSource(name, LINE)).toContain('data-direction="up"');
    expect(pageSource(name, LINE)).toMatch(/left:400px;top:500px;width:600px;height:200px/);
  });
});

test("the comments card closes on a click outside and on Escape", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name);
  const comment = page.getByRole("textbox", { name: "Comment" });
  const startComment = async () => {
    // Escape also ends commenting, a click away does not.
    const toggle = page.getByRole("button", { name: "Comment", exact: true });
    if ((await toggle.getAttribute("aria-pressed")) !== "true") await toggle.click();
    await page.getByLabel("Click to comment").click({ position: { x: 300, y: 200 } });
    await expect(comment).toBeVisible();
  };

  await test.step("a new comment's card", async () => {
    await startComment();
    await page.mouse.click(5, 5);
    await expect(comment).toBeHidden();
    await startComment();
    await page.keyboard.press("Escape");
    await expect(comment).toBeHidden();
  });

  await test.step("an existing comment's card", async () => {
    await startComment();
    await comment.fill("Look at this");
    await page.getByRole("button", { name: "Post comment" }).click();
    const pin = page.getByLabel(/^Comment by .*Look at this/);
    const reply = page.getByRole("textbox", { name: "Reply" });
    await pin.click();
    await expect(reply).toBeVisible();
    await page.mouse.click(5, 5);
    await expect(reply).toBeHidden();
    await pin.click();
    await expect(reply).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(reply).toBeHidden();
  });
});

test("the first double-click types even when the editor is still reading the slide", async ({ page }) => {
  await openSectionDeck(page, freshDeckName());
  let resume!: () => void;
  const hold = new Promise<void>((resolve) => { resume = resolve; });
  await page.route(/\/slides\/0\/parts\?/, async (route) => {
    await hold;
    await route.continue();
  });
  await clickSlide(page, 260, 175, { dbl: true });
  resume();
  const editor = page.locator('[contenteditable="true"]');
  await expect(editor).toBeFocused();
  await expect(editor).toHaveText("Panel text");
});

test("pasting an image while typing preserves text, and a drop uses the same image path", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name);
  await clickSlide(page, 260, 175);
  await settled(page);
  await clickSlide(page, 260, 175, { dbl: true });
  const editor = page.locator('[contenteditable="true"]');
  await expect(editor).toBeFocused();
  await page.keyboard.press("Control+a");
  await page.keyboard.type("Keep this");
  const pasted = page.waitForResponse("**/slides/assets");
  await editor.evaluate(async (node) => {
    const canvas = document.createElement("canvas");
    const png = await new Promise<Blob>((resolve) => canvas.toBlob((blob) => resolve(blob!)));
    const data = new DataTransfer();
    data.items.add(new File([png], "clip.png", { type: "image/png" }));
    data.setData("text/plain", "do not paste this");
    node.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, composed: true, cancelable: true }));
  });
  await expect.poll(() => pageSource(name, PANELS)).toContain("assets/clip.png");
  expect(pageSource(name, PANELS)).toContain("Keep this");
  expect(pageSource(name, PANELS)).not.toContain("do not paste this");
  await settled(page);
  const dropped = page.waitForResponse("**/slides/assets");
  await page.getByLabel("Slide editor", { exact: true }).evaluate(async (node) => {
    const canvas = document.createElement("canvas");
    const png = await new Promise<Blob>((resolve) => canvas.toBlob((blob) => resolve(blob!)));
    const data = new DataTransfer();
    data.items.add(new File([png], "drop.png", { type: "image/png" }));
    node.dispatchEvent(new DragEvent("drop", { dataTransfer: data, bubbles: true, cancelable: true }));
  });
  await expect.poll(() => pageSource(name, PANELS)).toContain("assets/drop.png");
  expect(pageSource(name, PANELS).match(/<img/g)).toHaveLength(2);
  await settled(page);
  const chooser = page.waitForEvent("filechooser");
  const picked = page.waitForResponse("**/slides/assets");
  await page.getByRole("button", { name: "Insert a picture" }).click();
  const png = await page.evaluate(() => document.createElement("canvas").toDataURL().split(",")[1]);
  await (await chooser).setFiles({ buffer: Buffer.from(png, "base64"), name: "picked.png", mimeType: "image/png" });
  await expect.poll(() => pageSource(name, PANELS)).toContain("assets/picked.png");
  const first = await (await pasted).json();
  expect(first).toMatchObject({ format: "PNG", width: 300, height: 150, sha256: expect.stringMatching(/^[a-f0-9]{64}$/) });
  expect(await (await dropped).json()).toEqual({ ...first, src: "assets/drop.png" });
  expect(await (await picked).json()).toEqual({ ...first, src: "assets/picked.png" });
});

test("switching pages while a picture uploads cannot paste it onto either page", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name);
  let release!: () => void;
  const hold = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/slides/assets", async (route) => {
    await hold;
    await route.continue();
  });
  const request = page.waitForRequest("**/slides/assets");
  const picker = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Insert a picture" }).click();
  const buffer = await page.screenshot({ clip: { x: 0, y: 0, width: 40, height: 40 } });
  await (await picker).setFiles({ buffer, name: "late.png", mimeType: "image/png" });
  await request;
  await goToSlide(page, 2);
  release();
  await expect(page.getByText(/Picture not inserted/)).toBeVisible();
  await settled(page);
  await goToSlide(page, 1);
  await settled(page);
  for (const i of [0, 1]) expect((await partsOf(page, name, i))?.source).not.toContain("late.png");
});

test("replying from the active editor refreshes its revision before the next save", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name);
  const toggle = page.getByRole("button", { name: "Comment", exact: true });
  await toggle.click();
  await page.getByLabel("Click to comment").click({ position: { x: 300, y: 200 } });
  await page.getByRole("textbox", { name: "Comment" }).fill("Check this heading");
  // Hold the assistant's reply until the turn and the first refresh are over.
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  // The completed turn requests a new deck before the assistant's reply is stored.
  // Hold that refresh so a fast server cannot hide a stale editor mount.
  let showDeck!: () => void;
  const preview = new Promise<void>((resolve) => { showDeck = resolve; });
  const refresh = page.waitForRequest("**/slides?path=*");
  await page.route("**/slides?path=*", async route => {
    await preview;
    await route.continue();
  });
  const replyRequest = page.waitForRequest("**/comments/*/replies");
  await page.route("**/comments/*/replies", async route => {
    await gate;
    await route.continue();
  }, { times: 1 });
  await page.getByRole("button", { name: "Post comment" }).click();
  const pin = page.getByLabel(/^Comment by .*Check this heading/);
  await expect(pin).toBeVisible();
  await Promise.all([replyRequest, refresh]);
  await toggle.click();
  await expect(page.getByLabel("Click to comment")).toHaveCount(0);
  expect(await page.getByLabel("Edit the slide").count()).toBe(0);
  showDeck();
  await expect.poll(() => page.getByLabel("Edit the slide").count()).toBe(1);
  await clickSlide(page, 260, 175, { dbl: true });
  const typing = page.locator('[contenteditable="true"]');
  await expect(typing).toBeFocused();
  await page.keyboard.press("Control+a");
  await page.keyboard.type("Still typing");
  const updated = page.waitForResponse(r => r.url().includes("/slides?path=") && r.ok());
  release();
  await updated;
  await settled(page);
  await expect(typing).toBeFocused();
  await expect(typing).toHaveText("Still typing");
  await page.keyboard.type(" after reply");
  await clickSlide(page, 610, 200);
  await expect.poll(() => pageSource(name, PANELS)).toContain("Still typing after reply");
  await settled(page);
  const title = page.getByText("Still typing after reply", { exact: true });
  await expect(title).toBeVisible();
  await pin.click();
  const reply = page.getByRole("textbox", { name: "Reply" });
  await reply.fill("Updating the heading now");
  const refreshed = page.waitForResponse((response) =>
    response.url().includes("/slides?path=") && response.ok());
  await reply.press("Enter");
  await refreshed;
  await expect(title).toBeVisible();
  await page.keyboard.press("Escape");
  await clickSlide(page, 610, 200);
  const panel = await showProperties(page);
  const save = page.waitForResponse("**/slides/0/source");
  await setNumber(panel, "Size", 44);
  expect((await save).status()).toBe(200);
  await expect.poll(() => pageSource(name, PANELS)).toContain("font-size:44px");
});
test("the source title and mixed text keep their in-place controls at 25% zoom", async ({ page }) => {
  const name = freshDeckName();
  const source = `<section>
  <h1 id="title" style="left:120px;top:60px;width:1100px;height:120px;font-size:64px">Quarterly results</h1>
  <p id="body" style="left:120px;top:530px;width:900px;height:200px;font-size:40px">Mixed emphasis: <b>67</b><br/>Next line</p>
</section>`;
  await openSectionDeck(page, name, source);
  const file = () => readFileSync(join(WORKSPACE!, name + ".pptx"));
  // Both the fixture and the editor use Path.write_text, which writes CRLF on Windows.
  const section = () => readFileSync(join(WORKSPACE!, name + "-pages", "01.html"));
  const original = file();
  const seeded = section();
  await page.getByRole("button", { name: /^Zoom / }).click();
  await page.getByRole("menuitemradio", { name: "25%", exact: true }).click();
  const editor = page.locator('[contenteditable="true"]');
  await clickSlide(page, 400, 100);
  const bar = page.locator("[data-format-bar]");
  await expect(bar.getByLabel("Text style")).toBeVisible();
  const frame = (await page.locator("[data-selection]").boundingBox())!;
  expect((await bar.boundingBox())!.y).toBeGreaterThan(frame.y + frame.height);
  await page.keyboard.press("Enter");
  await expect(editor).toHaveText("Quarterly results");
  await page.keyboard.press("Escape");
  await clickSlide(page, 400, 570, { dbl: true });
  await expect(editor).toBeFocused();
  await expect(editor.locator("b")).toHaveText("67");
  await expect(bar.getByLabel("Bold")).toBeEnabled();
  await page.keyboard.press("Escape");
  await settled(page);
  expect(file()).toEqual(original);
  expect(section()).toEqual(seeded);
  await clickSlide(page, 400, 100, { dbl: true });
  await editor.fill("Annual results");
  await page.keyboard.press("Escape");
  await settled(page);
  const expected = seeded.toString("utf8").replace("Quarterly results", "Annual results");
  expect(section()).toEqual(Buffer.from(expected));
  await page.getByRole("button", { name: "Close Viewer", exact: true }).click();
  await page.getByRole("button", { name: `${name}.pptx Read` }).click();
  await expect(page.getByLabel("Edit the slide")).toBeVisible();
  await clickSlide(page, 400, 100, { dbl: true });
  await expect(editor).toHaveText("Annual results");
});

test("#1382 a double-click and Escape write nothing, however the section spells its text", async ({ page }) => {
  const name = freshDeckName();
  const text = `Source <strong>rich</strong> original<br/>`;
  await openSectionDeck(page, name, `<section>
  <p id="word" style="left:160px;top:140px;width:900px;height:120px;font-size:32px">${text}</p>
  <table id="grid" style="left:160px;top:380px;width:900px;height:240px;font-size:28px"><tr><th><strong>Name</strong></th></tr><tr><td>Alpha</td></tr></table>
</section>`);
  const files = () => [readFileSync(join(WORKSPACE!, name + ".pptx")), pageSource(name, "01.html")];
  const before = files();
  const writes: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "PUT" && request.url().includes("/slides/")) writes.push(request.url());
  });
  const editor = page.locator('[contenteditable="true"]');
  for (const [x, y] of [[300, 165], [300, 560]]) {
    await clickSlide(page, x, y);
    await settled(page);
    await clickSlide(page, x, y, { dbl: true });
    await expect(editor.first()).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(editor).toHaveCount(0);
  }
  // Typing that is taken back leaves the files and no draft either.
  await clickSlide(page, 300, 165, { dbl: true });
  await page.keyboard.press("Control+End");
  await page.keyboard.type("x");
  await page.keyboard.press("Backspace");
  await page.keyboard.press("Escape");
  await settled(page);
  expect(writes.every((url) => url.endsWith("/slides/drafts"))).toBe(true);
  expect(files()).toEqual(before);
  await page.getByRole("button", { name: "Close Viewer", exact: true }).click();
  const read = page.waitForResponse((response) => response.url().includes("/slides/drafts?"));
  await page.getByRole("button", { name: `${name}.pptx Read` }).click();
  expect(await (await read).json()).toEqual([]);
});

for (const scenario of ["panel closes", "save fails", "save reply is lost"]) {
  test(`private slide draft survives when the ${scenario}`, async ({ page }) => {
    const name = freshDeckName();
    await openSectionDeck(page, name);
    const lost = scenario === "save reply is lost";
    const file = () => readFileSync(join(WORKSPACE!, name + ".pptx"));
    const original = file();
    await page.route("**/slides/0/source", async (route) => {
      if (lost) expect((await route.fetch()).ok()).toBeTruthy();
      await route.abort("failed");
    }, { times: 1 });
    await clickSlide(page, 610, 200);
    await expect(page.getByLabel("Slide editor", { exact: true })).toBeVisible();
    await clickSlide(page, 610, 200, { dbl: true });
    const text = page.locator('[contenteditable="true"]');
    await expect(text).toBeFocused();
    const recorded = page.waitForResponse((response) =>
      response.url().endsWith("/slides/drafts") && response.request().method() === "PUT");
    await text.fill("Sales forecast");
    expect((await recorded).ok()).toBeTruthy();
    if (scenario !== "panel closes") {
      await page.keyboard.press("Escape");
      await settled(page);
    }
    await page.getByRole("button", { name: "Close Viewer", exact: true }).click();
    await page.getByRole("button", { name: `${name}.pptx Read` }).click();
    const offer = page.getByRole("region", { name: "Slide recovery" });
    await expect(offer).toContainText("Slide 1 has an unsaved draft");
    if (lost) {
      await expect(offer.getByText("Apply draft")).toHaveCount(0);
      await expect(offer.getByText("Download draft content (.txt)")).toBeVisible();
      await offer.getByText("Discard draft").click();
    } else {
      expect(file()).toEqual(original);
      expect(pageSource(name, PANELS)).toContain("Panel text");
      await offer.getByText("Apply draft").click();
    }
    await expect(offer).toHaveCount(0);
    expect(pageSource(name, PANELS)).toContain("Sales forecast");
  });
}

test("#1609 table entry keeps row boundaries and the nearby line fixed", async ({ page }) => {
  const name = freshDeckName();
  const rows = [
    ["方案", "测试要求"],
    ["Baseline", "检查原始结果"],
    ["Second row", "给每个地区的销售额加一条说明，另外把本月数据和去年同期逐项核对"],
    ["Cell to edit", "只改一个格子，其他内容不动"],
    ["Fourth row", "对照两套不同统计口径，补充部门之间的交叉影响和例外情况"],
    ["Fifth row", "验证格式、位置和相邻图形"],
    ["Sixth row", "输出最后版本"],
  ];
  const body = rows.map((row, i) => {
    const tag = i ? "td" : "th";
    const fill = !i ? "#14375E" : i % 2 ? "#FCFBFA" : "#F2F1EE";
    const style = `background:${fill};color:${i ? "#142335" : "#FFFFFF"}`;
    return "<tr>" + row.map(value => `<${tag} style="${style}">${value}</${tag}>`).join("") + "</tr>";
  }).join("");
  await openSectionDeck(page, name, `<section>
    <table style="left:160px;top:160px;width:1030px;height:620px;font-size:32px;border-color:#A7A7A7">${body}</table>
    <x-shape data-shape="line" style="left:160px;top:800px;width:1000px;height:0px;border:3px solid #000000"/>
    <x-shape data-shape="rect" style="left:200px;top:822px;width:250px;height:30px;background:#FFA500"/>
  </section>`);
  const source = () => pageSource(name, "01.html");
  const deck = () => readFileSync(join(WORKSPACE!, name + ".pptx"));
  const original = [source(), deck()];
  await clickSlide(page, 385, 480);
  const slide = page.locator("[data-slide]");
  const geometry = async () => {
    const png = await slide.screenshot();
    return page.evaluate(async data => {
      const image = new Image();
      image.src = "data:image/png;base64," + data;
      await image.decode();
      const canvas = new OffscreenCanvas(image.width, image.height);
      const ctx = canvas.getContext("2d")!;
      ctx.drawImage(image, 0, 0);
      const scale = image.width / 1920;
      function runs(x: number, lo: number, hi: number, matches: (red: number, blue: number) => boolean) {
        const { data } = ctx.getImageData(Math.round(x * scale), 0, 1, image.height);
        const starts: number[] = [];
        let inside = false;
        for (let y = Math.round(lo * scale); y < Math.round(hi * scale); y++) {
          const hit = matches(data[y * 4], data[y * 4 + 2]);
          if (hit && !inside) starts.push(y);
          inside = hit;
        }
        return starts;
      }
      return [runs(600, 180, 765, (r, b) => r > 246 && b > 244), runs(1000, 790, 840, r => r < 100)];
    }, png.toString("base64"));
  };
  await settled(page);
  await page.locator("[data-slide] img").first().evaluate(img => (img as HTMLImageElement).decode());
  const before = await geometry();
  await clickSlide(page, 385, 480, { dbl: true });
  const cell = page.locator("td:focus");
  await expect(cell).toHaveText("Cell to edit");
  const during = await geometry();
  // Sample the three light bands through empty space, away from the words.
  // Allow for the focused cell's outline, but no movement of the black line.
  expect(before[0]).toHaveLength(3);
  expect(before[1]).toHaveLength(1);
  expect(during[1]).toEqual(before[1]);
  expect(during[0]).toHaveLength(3);
  before[0].forEach((y, i) => expect(Math.abs(during[0][i] - y)).toBeLessThanOrEqual(2));
  await page.keyboard.press("Escape");
  await settled(page);
  expect(await geometry()).toEqual(before);
  expect([source(), deck()]).toEqual(original);
  await clickSlide(page, 385, 480, { dbl: true });
  await page.keyboard.press("Tab");
  await expect(cell).toHaveText(rows[3][1]);
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.type("Edited");
  await clickSlide(page, 1700, 1000);
  rows[3][0] = "Edited";
  await expect.poll(async () => (await describeSource(page, source())).cells).toEqual(rows);
});

test("source text frames follow the lines without resizing the saved box", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name, `<section>
  <h1 id="title" style="left:120px;top:180px;width:880px;height:200px;font-size:64px">专注的艺术</h1>
  <p id="body" style="left:120px;top:430px;width:540px;height:240px;font-size:32px">每一次提示音，都在把你从手头的事里拽出来，再花时间走回去。</p>
</section>`);
  const source = () => pageSource(name, "01.html");
  const before = source();
  const frame = page.locator("[data-selection]");
  const corners = frame.locator("[data-corner]");
  const bar = page.locator("[data-format-bar]");
  const editor = page.locator('[contenteditable="true"]');
  for (const percent of [25, 50, 100]) {
    const zoom = percent / 100;
    await page.getByRole("button", { name: /^Zoom / }).click();
    await page.getByRole("menuitemradio", { name: percent + "%", exact: true }).click();
    await clickSlide(page, 320, 210);
    await expect(corners).toHaveCount(4);
    const selected = (await frame.boundingBox())!;
    expect(selected.width).toBeCloseTo(880 * zoom + 2, 0);
    expect(selected.height).toBeCloseTo(64 * 1.15 * zoom + 2, 0);
    const tools = (await bar.boundingBox())!;
    expect(tools.y + tools.height <= selected.y || tools.y >= selected.y + selected.height).toBe(true);
    await clickSlide(page, 320, 210, { dbl: true });
    await expect(editor).toBeFocused();
    await expect(corners).toHaveCount(0);
    await expect(editor).toHaveCSS("outline-style", "none");
    expect(await frame.boundingBox()).toEqual(selected);
    await page.keyboard.press("Escape");
    await clickSlide(page, 330, 450, { dbl: true });
    await expect(editor).toBeFocused();
    expect((await frame.boundingBox())!.height).toBeCloseTo((await editor.boundingBox())!.height + 2, 0);
    await page.keyboard.press("Escape");
  }
  await settled(page);
  expect(source()).toBe(before);

  await clickSlide(page, 320, 210);
  const box = (await frame.boundingBox())!;
  const right = box.x + box.width - 1;
  const y = box.y + box.height * 0.35;
  await page.mouse.move(right, y);
  expect(await page.evaluate(([x, y]) => getComputedStyle(document.elementFromPoint(x, y)!).cursor, [right, y])).toBe("ew-resize");
  await page.mouse.down();
  await page.mouse.move(right - 80, y);
  await page.mouse.up();
  await expect.poll(source).toContain("width:800px;height:200px");
  expect(source()).toBe(before.replace("width:880px", "width:800px"));
  await page.setViewportSize({ width: 426, height: 840 });
  await bar.getByRole("button", { name: "More", exact: true }).click();
  await expect(page.getByRole("menu", { name: "More" }).getByText("Underline")).toBeVisible();
  const compact = (await bar.boundingBox())!;
  expect(compact.x + compact.width).toBeLessThanOrEqual(426);
});

test("three columns keep text in its card and the floating bar off the neighbouring heading", async ({ page }) => {
  const name = freshDeckName();
  const cards = ["随时响起的通知", "同时开着的窗口", "写不完的清单"].map((title, i) => `
    <x-stack id="card${i}" data-layout="column" style="flex-grow:1;gap:12px;padding:20px;background:#FFFFFF">
      <h3 id="title${i}" style="font-size:38px">${title}</h3>
      <p id="body${i}" style="font-size:28px">每一次提示音，都在把你从手头的事里拽出来。</p>
    </x-stack>`).join("");
  await openSectionDeck(page, name, `<section style="background:#F3F0E8">
    <x-stack id="row" data-layout="row" style="left:100px;top:200px;width:1700px;height:480px;gap:40px;padding:30px">${cards}</x-stack>
  </section>`);
  const frame = page.locator("[data-selection]");
  const bar = page.locator("[data-format-bar]");
  const editor = page.locator('[contenteditable="true"]');
  for (const percent of [25, 50, 100]) {
    await page.getByRole("button", { name: /^Zoom / }).click();
    await page.getByRole("menuitemradio", { name: percent + "%", exact: true }).click();
    await clickSlide(page, 300, 325);
    await expect(bar.getByLabel("Text style")).toBeVisible();
    await expect(frame.locator("span")).toHaveCount(0);
    const bounds = (await frame.boundingBox())!;
    expect(bounds.width).toBeCloseTo(480 * percent / 100 + 2, 0);
    const tools = (await bar.boundingBox())!;
    expect(tools.y).toBeGreaterThan(bounds.y + bounds.height);
    const stage = (await page.locator("[data-slide-stage]").boundingBox())!;
    expect(tools.x).toBeGreaterThanOrEqual(stage.x);
    expect(tools.x + tools.width).toBeLessThanOrEqual(stage.x + stage.width);
    await clickSlide(page, 300, 325, { dbl: true });
    await expect(editor).toBeFocused();
    expect(await frame.boundingBox()).toEqual(bounds);
    if (percent === 100) {
      await page.keyboard.press("End");
      await page.keyboard.press("Enter");
      await page.keyboard.insertText("下一行");
      await expect.poll(async () => (await frame.boundingBox())!.height).toBeGreaterThan(bounds.height);
      expect((await bar.boundingBox())!.y).toBeGreaterThan(bounds.y + bounds.height);
    }
    await page.keyboard.press("Escape");
  }
  await expect.poll(() => pageSource(name, "01.html")).toContain("下一行");
});

test("at 25% both sides of one short line resize only the width", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name, '<section><p id="line" style="left:320px;top:260px;width:640px;height:180px">Short</p></section>');
  await page.getByRole("button", { name: /^Zoom / }).click();
  await page.getByRole("menuitemradio", { name: "25%", exact: true }).click();
  await clickSlide(page, 410, 280);
  const frame = page.locator("[data-selection]");
  await expect(frame.locator("[data-corner]")).toHaveCount(4);
  const box = (await frame.boundingBox())!;
  const y = box.y + box.height / 2;
  const cursor = ([x, y]: number[]) => getComputedStyle(document.elementFromPoint(x, y)!).cursor;
  for (const x of [box.x + 1, box.x + box.width - 1]) {
    await page.mouse.move(x, y);
    expect(await page.evaluate(cursor, [x, y])).toBe("ew-resize");
  }
  await page.mouse.down();
  await page.mouse.move(box.x + box.width + 19, y + 4);
  await page.mouse.up();
  await expect.poll(() => pageSource(name, "01.html")).toContain("left:320px;top:260px;width:720px;height:180px");
});

test("the floating bar clears both toolbar rows in a short narrow stage", async ({ page }) => {
  await openSectionDeck(page, freshDeckName(), `<section>
    <h1 id="top" style="left:80px;top:20px;width:960px;height:100px">Title</h1>
    <p id="next" style="left:80px;top:160px;width:960px;height:90px">Next line</p>
  </section>`);
  const zoom = page.getByRole("button", { name: /^Zoom / });
  await zoom.click();
  await page.getByRole("menuitemradio", { name: "25%", exact: true }).click();
  await page.setViewportSize({ width: 426, height: 490 });
  // The second row shifts the canvas. Measure the click from the two-row layout.
  const insert = (await page.getByRole("button", { name: "Add a text box" }).boundingBox())!;
  await expect.poll(async () => (await zoom.boundingBox())!.y).toBeGreaterThan(insert.y + insert.height);
  await clickSlide(page, 220, 60);
  const bar = page.locator("[data-format-bar]");
  await expect(bar.getByLabel("Text style")).toBeVisible();
  const controls = (await zoom.boundingBox())!;
  expect((await bar.boundingBox())!.y).toBeGreaterThan(controls.y + controls.height);
});

test("shape corners and invisible edges resize by canvas pixels and keep the bar centred", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name);
  await page.getByRole("button", { name: /^Zoom / }).click();
  await page.getByRole("menuitemradio", { name: "50%", exact: true }).click();
  await clickSlide(page, 1450, 260);
  const frame = page.locator("[data-selection]");
  const bar = page.locator("[data-format-bar]");
  const size = page.locator("[data-resize-size]");
  const source = () => pageSource(name, PANELS);
  await expect(frame.locator("[data-corner]")).toHaveCount(4);
  await expect(bar.getByRole("button", { name: "Shape fill" })).toBeVisible();
  const before = source();
  const box = (await frame.boundingBox())!;
  const mid = box.y + box.height / 2;
  await page.mouse.move(box.x + box.width - 1, mid);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width + 39, mid + 7);
  await expect(size).toHaveText("480 × 240 px");
  await expect(bar).toHaveCount(0);
  // Sample the newly exposed area. A stretched outline over a centred,
  // aspect-preserving SVG leaves white here until the save finishes.
  const pixel = await page.screenshot({ clip: { x: Math.round(box.x + box.width + 28), y: Math.round(mid), width: 1, height: 1 } });
  const rgb = await page.evaluate(async data => {
    const image = new Image();
    image.src = "data:image/png;base64," + data;
    await image.decode();
    const ctx = document.createElement("canvas").getContext("2d")!;
    ctx.drawImage(image, 0, 0);
    return [...ctx.getImageData(0, 0, 1, 1).data].slice(0, 3);
  }, pixel.toString("base64"));
  expect(rgb).toEqual([26, 115, 232]);
  expect(source()).toBe(before);
  await page.mouse.up();
  await expect(size).toHaveCount(0);
  await expect(bar).toBeVisible();
  const tools = (await bar.boundingBox())!;
  expect(tools.x + tools.width / 2).toBeCloseTo(box.x + box.width / 2 + 20, 0);
  await expect.poll(source).toMatch(/id="card"[^>]*width:480px;height:240px/);
  await settled(page);
  await pickColour(page, bar, "Shape fill", "#D7A657");
  await expect.poll(source).toMatch(/id="card"[^>]*background:#D7A657/i);
  await bar.getByRole("button", { name: "Border style" }).click();
  await page.getByRole("menuitemradio", { name: "Dashed" }).click();
  await expect.poll(source).toMatch(/id="card"[^>]*border:2px dashed/);
  await settled(page);
  await bar.getByRole("button", { name: "Arrange" }).click();
  await page.getByRole("menuitem", { name: "Send backward" }).click();
  await expect.poll(source).toMatch(/id="card"[\s\S]*id="grid"/);
  await expect(bar.getByRole("button", { name: "Shape fill" })).toBeVisible();
});

test("small shapes keep four usable edges and a movable centre at 25%", async ({ page }) => {
  await openSectionDeck(page, freshDeckName(), '<section><x-shape id="dot" data-shape="ellipse" style="left:640px;top:240px;width:32px;height:32px;background:#D7A657"/></section>');
  await page.getByRole("button", { name: /^Zoom / }).click();
  await page.getByRole("menuitemradio", { name: "25%", exact: true }).click();
  await clickSlide(page, 656, 256);
  const frame = page.locator("[data-selection]");
  await expect(frame.locator("[data-corner]")).toHaveCount(4);
  const bar = (await page.locator("[data-format-bar]").boundingBox())!;
  const grips = await frame.locator("[data-corner]").evaluateAll(nodes => nodes.map(n => n.getBoundingClientRect()));
  for (const grip of grips) {
    expect(Math.max(grip.top - bar.y - bar.height, bar.y - grip.bottom)).toBeGreaterThanOrEqual(0);
  }
  const cursors = await frame.evaluate(node => {
    const { x, y, width, height } = node.getBoundingClientRect();
    const at = (dx: number, dy: number) => getComputedStyle(document.elementFromPoint(x + dx, y + dy)!).cursor;
    return [at(1, height / 2), at(width - 1, height / 2), at(width / 2, 1), at(width / 2, height - 1), at(width / 2, height / 2)];
  });
  expect(cursors.slice(0, 4)).toEqual(["ew-resize", "ew-resize", "ns-resize", "ns-resize"]);
  expect(cursors[4]).not.toContain("resize");
});

test("picture corner drag respects Shift and image fit uses the same picture", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name, "<section/>");
  await page.getByRole("button", { name: /^Zoom / }).click();
  await page.getByRole("menuitemradio", { name: "100%", exact: true }).click();
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Insert a picture" }).click();
  const png = await page.evaluate(() => document.createElement("canvas").toDataURL().split(",")[1]);
  await (await chooser).setFiles({ buffer: Buffer.from(png, "base64"), name: "tile.png", mimeType: "image/png" });
  const source = () => pageSource(name, "01.html");
  await expect.poll(source).toContain("assets/tile.png");
  await settled(page);
  const frame = page.locator("[data-selection]");
  const bar = page.locator("[data-format-bar]");
  await expect(frame.locator("[data-corner]")).toHaveCount(4);
  await expect(bar.getByRole("button", { name: "Shape fill" })).toHaveCount(0);
  const corner = (await frame.locator("[data-corner]").last().boundingBox())!;
  const x = corner.x + corner.width / 2, y = corner.y + corner.height / 2;
  await page.mouse.move(x, y);
  await page.keyboard.down("Shift");
  await page.mouse.down();
  await page.mouse.move(x + 60, y + 4);
  await expect(page.locator("[data-resize-size]")).toHaveText("360 × 180 px");
  await page.mouse.up();
  await page.keyboard.up("Shift");
  await expect.poll(source).toMatch(/width:360px;height:180px/);
  await settled(page);
  await bar.getByRole("button", { name: "Picture fit" }).click();
  await page.getByRole("menuitemradio", { name: "Cover" }).click();
  await expect.poll(source).toContain("object-fit:cover");
  expect(source()).toContain("assets/tile.png");
  expect(readFileSync(join(WORKSPACE!, name + "-pages", "assets", "tile.png"))).toEqual(Buffer.from(png, "base64"));
});

for (const [control, tag] of [["Bold", "b"], ["Italic", "i"], ["Underline", "u"], ["Text colour", "span"]]) {
  test(`only the highlighted words receive ${control} in the slide editor`, async ({ page }) => {
    const name = freshDeckName();
    const source = `<section>
  <p id="heading" style="left:120px;top:260px;width:900px;height:120px;font-size:54px">Check 2026</p>
  <p id="other" style="left:120px;top:560px;width:900px;height:120px;font-size:44px">Dec 28</p>
</section>`;
    await openSectionDeck(page, name, source);
    const saved = () => pageSource(name, "01.html");
    const before = saved();
    await clickSlide(page, 255, 300, { dbl: true });
    const editor = page.locator('[contenteditable="true"]');
    await expect(editor).toBeFocused();
    await editor.press("Home");
    for (let i = 0; i < 5; i++) await page.keyboard.press("Shift+ArrowRight");
    expect(await page.evaluate(() => window.getSelection()?.toString())).toBe("Check");
    const bar = page.locator("[data-format-bar]");
    if (tag === "span") await pickColour(page, bar, control, "#1744A7");
    else await bar.getByLabel(control, { exact: true }).click();
    await page.keyboard.press("Escape");
    await settled(page);
    const marked = tag === "span" ? '<span style="color:#1744A7">Check</span>' : `<${tag}>Check</${tag}>`;
    await expect.poll(saved).toBe(before.replace("Check 2026", `${marked} 2026`));
  });
}
