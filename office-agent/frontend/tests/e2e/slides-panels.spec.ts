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
    const header = panel.getByRole("checkbox", { name: "Header row" });
    const headers = async () => (await describeSource(page, pageSource(name, PANELS))).table.headers;
    await expect(header).toBeChecked();
    expect(await headers()).toBe(3);
    // Not `uncheck()`: the box is controlled, and shows the new state once the editor publishes it.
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
for (const scenario of ["panel closes", "save reply is lost"]) {
  test(`private slide draft survives when the ${scenario}`, async ({ page }) => {
    const name = freshDeckName();
    await openSectionDeck(page, name);
    const lost = scenario === "save reply is lost";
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
    if (lost) {
      await page.keyboard.press("Escape");
      await settled(page);
    }
    await page.getByRole("button", { name: "Close Viewer", exact: true }).click();
    await page.getByRole("button", { name: `${name}.pptx Read` }).click();
    const offer = page.getByRole("region", { name: "Slide recovery" });
    await expect(offer).toContainText("Unsaved draft · Slide 1");
    if (lost) {
      await expect(offer.getByText("Apply draft")).toHaveCount(0);
      await expect(offer.getByText("Download copy")).toBeVisible();
      await offer.getByText("Discard draft").click();
    } else {
      expect(pageSource(name, PANELS)).toContain("Panel text");
      await offer.getByText("Apply draft").click();
    }
    await expect(offer).toHaveCount(0);
    expect(pageSource(name, PANELS)).toContain("Sales forecast");
  });
}
