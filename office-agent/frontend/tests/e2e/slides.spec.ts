import { execFileSync } from "node:child_process";
import { readFileSync, readdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { clickSlide, settled, trackSlideRequests } from "./slides-helpers";
import { freshThreadPath, waitForConnected } from "./helpers";

// The Slides panel against the real server: every step checks the files on disk or the slides
// API, not only what the screen shows. The deck is built into the server's workspace by
// fixtures/build_deck.py, and the stub model "reads" it so it appears among the thread's files.
const WORKSPACE = process.env.COSCRIBE_E2E_WORKSPACE;
const AGENT = resolve(dirname(fileURLToPath(import.meta.url)), "../../..");

test.skip(!WORKSPACE, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");
test.use({ viewport: { width: 1600, height: 1200 } });

interface Slide {
  name: string;
  elements: { id: string; label: string; box: number[] }[];
}

const pages = (name: string) => join(WORKSPACE ?? "", `${name}-pages`);
const sources = (name: string) => readdirSync(pages(name)).filter((f) => /\.(svg|html)$/.test(f)).sort();
const threadOf = (page: Page) => new URL(page.url()).searchParams.get("thread") ?? "";

async function openDeck(page: Page, name: string, ...options: string[]) {
  execFileSync("python", [join("frontend", "tests", "e2e", "fixtures", "build_deck.py"), WORKSPACE ?? "", name, ...options], {
    cwd: AGENT,
    env: { ...process.env, PYTHONPATH: AGENT },
  });
  await showDeck(page, name);
}

async function showDeck(page: Page, name: string) {
  await page.goto(freshThreadPath("slides"));
  await waitForConnected(page);
  await page.locator("textarea").fill(`open it [[stub-tool ReadPresentation {"path":"${name}.pptx"}]]`);
  await page.keyboard.press("Enter");
  await page.getByTitle("Show task details").click();
  await page.getByRole("button", { name: `${name}.pptx Read` }).click();
  await page.getByRole("button", { name: "Expand Viewer" }).click();
  await expect(page.getByRole("button", { name: "Slide 1" }).first()).toBeVisible();
}

const api = async (page: Page, path: string) => {
  const response = await page.request.get(`/api/threads/${threadOf(page)}${path}`);
  expect(response.ok(), path).toBe(true);
  return response.json();
};
// A read that lands while the server is rewriting the deck can fail for a moment; polling retries.
const tryApi = async (page: Page, path: string) => {
  const response = await page.request.get(`/api/threads/${threadOf(page)}${path}`);
  return response.ok() ? response.json() : null;
};
const deckOf = (page: Page, name: string): Promise<{ slides: Slide[]; changed: boolean }> =>
  api(page, `/slides?path=${name}.pptx`);

test("editing the last SVG keeps a 4:3 canvas and the text under the pointer", async ({ page }) => {
  const name = `survey-${Math.random().toString(36).slice(2, 8)}`;
  await openDeck(page, name, "4:3");
  const stage = page.locator("[data-slide]");
  const canvas = (await stage.boundingBox())!;
  expect(canvas.width / canvas.height).toBeCloseTo(4 / 3, 2);
  const { parts } = await api(page, `/slides/0/parts?path=${name}.pptx`);
  const [x, y, w, h] = parts.filter((part: { kind: string }) => part.kind === "text")[1].box;
  const zoom = canvas.width / 1440;
  const point = { x: canvas.x + (x + w / 2) * zoom, y: canvas.y + (y + h / 2) * zoom };
  await page.mouse.click(point.x, point.y);
  await expect(page.locator("[data-selection]")).toBeVisible();
  await page.mouse.dblclick(point.x, point.y);
  const editor = page.locator('[contenteditable="true"]');
  await expect(editor).toHaveText("Coastal survey");
  await editor.fill("Marine survey");
  await page.keyboard.press("Escape");
  // The new words have one format where the old ones had two, so the page is converted.
  await expect.poll(() => sources(name)).toEqual(["01-cover.html"]);
  expect(readFileSync(join(pages(name), "01-cover.html"), "utf8")).toContain("Marine survey");
  await expect.poll(async () => (await deckOf(page, name)).changed).toBe(false);
  const notice = page.getByRole("status", { name: "Slide save" });
  const toggle = notice.getByRole("button", { name: "Save details" });
  const details = notice.getByRole("region", { name: "Save details" });
  await expect(toggle).toBeVisible();
  await expect(details).toBeHidden();
  await toggle.press("Enter");
  await expect(details).toBeVisible();
  await expect(details).toContainText("text on slide 1");
  await expect(details).not.toContainText("obj-");
  await expect(details).toContainText("Not verified · Visual fidelity of slide 1, converted because the edited text mixes formats");
  await page.keyboard.press("Escape");
  await expect(details).toBeHidden();
  await expect(toggle).toBeFocused();
  const saved = (await stage.boundingBox())!;
  expect(saved.width / saved.height).toBeCloseTo(4 / 3, 2);

  await page.setViewportSize({ width: 390, height: 800 });
  await expect(toggle).toBeInViewport();
  await toggle.click();
  await expect(details).toBeVisible();
  const narrow = (await details.boundingBox())!;
  expect(narrow.x).toBeGreaterThanOrEqual(0);
  expect(narrow.x + narrow.width).toBeLessThanOrEqual(390);
  await page.keyboard.press("Escape");
  await page.setViewportSize({ width: 1600, height: 1200 });
  await expect.poll(async () => (await stage.boundingBox())!.width).toBeCloseTo(saved.width, 0);

  // Submit the next text edit against an obsolete revision to the real save endpoint.
  const file = () => readFileSync(join(WORKSPACE!, name + ".pptx"));
  const firstSave = file();
  await page.route("**/slides/0/source", (route) => route.continue({
    postData: JSON.stringify({ ...route.request().postDataJSON(), version: "stale" }),
  }), { times: 1 });
  await page.mouse.dblclick(point.x, point.y);
  await expect(editor).toHaveText("Marine survey");
  await editor.fill("Rejected title");
  const refused = page.waitForResponse("**/slides/0/source");
  await page.keyboard.press("Escape");
  expect((await refused).status()).toBe(409);
  await expect(page.getByRole("alert")).toContainText("This slide changed");
  await expect(notice).toHaveCount(0);
  expect(file()).toEqual(firstSave);
  const alert = (await page.getByRole("alert").boundingBox())!;
  const insert = page.getByRole("button", { name: "Insert a picture" });
  await expect(insert).toBeVisible();
  expect((await insert.boundingBox())!.y).toBeGreaterThanOrEqual(alert.y + alert.height);
});

test("the format bar leaves text near the top of a slide clickable", async ({ page }) => {
  const name = `deck-${Math.random().toString(36).slice(2, 8)}`;
  await openDeck(page, name);
  await page.getByRole("button", { name: "Slide 2", exact: true }).first().click();
  const { parts } = await api(page, `/slides/1/parts?path=${name}.pptx`);
  const [x, y, width, height] = parts.find((part: { kind: string }) => part.kind === "text").box;
  const layer = page.getByLabel("Edit the slide");
  await expect(layer).toBeVisible();
  const canvas = (await layer.boundingBox())!;
  const zoom = canvas.width / 1920;
  const point = { x: canvas.x + (x + width * 0.6) * zoom, y: canvas.y + (y + height * 0.75) * zoom };
  await page.mouse.click(point.x, point.y);

  const bar = page.locator("[data-format-bar]");
  await expect(bar.getByRole("button", { name: "Text style" })).toBeVisible();
  const selection = (await page.locator("[data-selection]").boundingBox())!;
  expect((await bar.boundingBox())!.y).toBeGreaterThan(selection.y + selection.height);
  // The saved title can be taller than the live glyphs. Its bottom edge
  // must remain available for the double-click that starts editing.
  expect((await bar.boundingBox())!.y).toBeGreaterThan(canvas.y + (y + height) * zoom);
  await page.mouse.dblclick(point.x, point.y);
  const editor = page.locator('[contenteditable="true"]');
  await expect(editor).toBeFocused();
  await expect(editor).toHaveText("区域表现");
});

test("slight pointer movement while selecting text keeps the slide preview still", async ({ page }) => {
  const name = `steady-${Math.random().toString(36).slice(2, 8)}`;
  await openDeck(page, name);
  const stage = page.locator("[data-slide]");
  const slide = (await stage.boundingBox())!;
  const zoom = slide.width / 1920;
  const x = slide.x + 462 * zoom;
  const y = slide.y + 525 * zoom;
  await page.mouse.click(x, y);
  await expect(page.getByLabel("Text style")).toBeVisible();

  const drawing = page.locator("[data-slide-edit-drawing]");
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 2, y + 1);
  await expect(drawing).toHaveCSS("opacity", "0");
  await page.mouse.up();
  await expect(page.getByLabel("Text style")).toBeVisible();
  expect(await stage.boundingBox()).toEqual(slide);
  expect(sources(name)).toEqual(["01-cover.svg", "02-cards.svg"]);
});

test("the Slides panel: view, comment, edit, arrange and undo, each checked on the server", async ({ page }) => {
  const name = `deck-${Math.random().toString(36).slice(2, 8)}`;
  await openDeck(page, name);

  await test.step("the slides and their thumbnails show", async () => {
    const deck = await deckOf(page, name);
    expect(deck.slides.map((s) => s.name)).toEqual(["01-cover.svg", "02-cards.svg"]);
    expect(sources(name)).toEqual(["01-cover.svg", "02-cards.svg"]);
    for (const n of [1, 2]) {
      const thumb = page.getByRole("button", { name: `Slide ${n}`, exact: true }).first().locator("img");
      await expect(thumb).toBeVisible();
      await expect.poll(() => thumb.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
    }
  });

  trackSlideRequests(page);
  await test.step("a comment is added and kept in the deck's comments", async () => {
    await page.getByRole("button", { name: "Comment", exact: true }).click();
    await page.getByLabel("Click to comment").click({ position: { x: 300, y: 200 } });
    await page.getByRole("textbox", { name: "Comment" }).fill("Check the title");
    const assistant = page.waitForResponse("**/comments/*/replies");
    await page.getByRole("button", { name: "Post comment" }).click();
    expect((await assistant).ok()).toBe(true);
    await expect.poll(async () => (await api(page, `/slides/comments?path=${name}.pptx`)).length).toBe(1);
    const [comment] = await api(page, `/slides/comments?path=${name}.pptx`);
    expect(comment).toMatchObject({ text: "Check the title", slide: "01-cover", resolved: false });
    expect(JSON.parse(readFileSync(join(pages(name), "comments.json"), "utf-8")).comments).toHaveLength(1);
    // The disk write precedes the refreshed deck revision.
    await expect(page.getByLabel(/^Comment by .*Check the title/)).toBeVisible();
    await settled(page);
    await page.getByRole("button", { name: "Comment", exact: true }).click();
  });

  const slideAt = async (x: number, y: number) => {
    const layer = await page.getByLabel(/^(Edit the slide|Slide editor)$/).boundingBox();
    if (!layer) throw new Error("the slide is not on screen");
    const zoom = layer.width / 1920;
    return { x: layer.x + x * zoom, y: layer.y + y * zoom };
  };
  const source = (file: string) => readFileSync(join(pages(name), file), "utf-8");

  await test.step("a click starts editing", async () => {
    const title = await slideAt(162 + 300, 455 + 70);
    await page.mouse.click(title.x, title.y);
    await expect(page.getByLabel("Slide editor")).toBeVisible();
    // The editor loads the page before it can select what was clicked.
    await expect(page.getByLabel("Text style")).toBeVisible();
    const drawing = page.locator("[data-slide-edit-drawing]");
    await expect(drawing).toHaveCSS("opacity", "0");
    expect(sources(name)).toEqual(["01-cover.svg", "02-cards.svg"]);

    await page.getByRole("button", { name: "Slide 2", exact: true }).first().click();
    await expect(page.getByLabel("Edit the slide")).toBeVisible();
    await expect(drawing).toHaveCount(0);
    await page.getByRole("button", { name: "Slide 1", exact: true }).first().click();
    await page.mouse.click(title.x, title.y);
    await expect(page.getByLabel("Text style")).toBeVisible();
  });

  await test.step("dragging an element moves it in the page's own source", async () => {
    const [x, y] = [162 + 300, 455 + 70];
    const from = await slideAt(x, y);
    const to = await slideAt(x + 160, y + 100);
    await page.mouse.move(from.x, from.y);
    await page.mouse.down();
    await page.mouse.move((from.x + to.x) / 2, (from.y + to.y) / 2, { steps: 4 });
    await page.mouse.move(to.x, to.y, { steps: 4 });
    await page.mouse.up();
    // 160 px of the 1920 px stage on a page drawn 1280 wide, from x="110".
    const left = () => Number(/<text id="title" x="([\d.]+)"/.exec(source("01-cover.svg"))?.[1]);
    await expect.poll(left).toBeGreaterThan(110 + 70);
    expect(sources(name)).toEqual(["01-cover.svg", "02-cards.svg"]);
    await expect.poll(async () => (await deckOf(page, name)).changed).toBe(false);
  });

  await test.step("a text box is inserted and typed into, which saves the page as HTML", async () => {
    await page.getByRole("button", { name: "Add a text box" }).click();
    // Typing before the new box takes focus would go nowhere.
    await expect(page.locator('[contenteditable="true"]')).toBeFocused();
    await page.keyboard.type("Hello from the e2e");
    const empty = await slideAt(1700, 1000);
    await page.mouse.click(empty.x, empty.y);
    await expect.poll(() => sources(name)).toEqual(["01-cover.html", "02-cards.svg"]);
    await expect.poll(() => source("01-cover.html")).toContain("Hello from the e2e");
    const [, moved] = /id="title" style="left:([\d.]+)px/.exec(source("01-cover.html")) ?? [];
    expect(Number(moved)).toBeGreaterThan(162.12 + 100);
    await expect
      .poll(async () => (await tryApi(page, `/slides/0/parts?path=${name}.pptx`))?.parts.length)
      .toBe(4);
  });

  const slideNames = async () => {
    const response = await page.request.get(`/api/threads/${threadOf(page)}/slides?path=${name}.pptx`);
    return response.ok() ? ((await response.json()).slides as Slide[]).map((slide) => slide.name) : [];
  };
  const stems = (names: string[]) => names.map((n) => n.replace(/^\d+-/, "").replace(/\.(svg|html)$/, ""));
  const thumbnail = (n: number) => page.getByRole("button", { name: `Slide ${n}`, exact: true }).last();
  const menuItem = (label: string) => page.getByRole("menuitem", { name: new RegExp(`^${label}`) });

  await test.step("a new slide from the New slide dialog", async () => {
    await page.getByRole("button", { name: "New slide", exact: true }).click();
    await page.getByRole("dialog", { name: "New slide" }).getByText("Title", { exact: true }).click();
    await expect.poll(async () => (await slideNames()).length).toBe(3);
    const names = await slideNames();
    expect(sources(name)).toEqual(names);
    expect(names.every((n, i) => n.startsWith(`${String(i + 1).padStart(2, "0")}-`))).toBe(true);
    expect(names).toEqual(["01-cover.html", "02-slide.svg", "03-cards.svg"]);
  });

  await test.step("a slide is duplicated, moved and deleted from the thumbnails", async () => {
    await thumbnail(1).click({ button: "right", position: { x: 20, y: 5 } });
    await menuItem("Duplicate").click();
    await expect.poll(async () => (await slideNames()).length).toBe(4);
    const copied = stems(await slideNames());
    expect(copied).toEqual(["cover", "cover-copy", "slide", "cards"]);
    expect(sources(name)).toEqual(await slideNames());

    await thumbnail(1).dragTo(thumbnail(4));
    await expect.poll(async () => stems(await slideNames())).toEqual(["cover-copy", "slide", "cards", "cover"]);
    expect(sources(name)).toEqual(await slideNames());

    const notice = page.getByRole("status", { name: "Slide save" });
    await expect(notice).toContainText("move slide 1 to 4");
    await expect(notice).not.toContainText("Not verified");
    await thumbnail(2).click({ button: "right", position: { x: 20, y: 5 } });
    await menuItem("Delete").click();
    await expect.poll(async () => stems(await slideNames())).toEqual(["cover-copy", "cards", "cover"]);
    expect(sources(name)).toEqual(await slideNames());
  });

  await test.step("Undo and Redo from the visible history controls", async () => {
    const deleted = await slideNames();
    // The disk can change before the panel installs the new revision.
    await expect(thumbnail(4)).toHaveCount(0);
    await page.getByRole("button", { name: /^Undo/ }).click();
    await expect(thumbnail(4)).toBeVisible();
    await expect(page.getByRole("status", { name: "Slide save" })).toContainText("Undo saved");
    await expect.poll(async () => (await slideNames()).length).toBe(4);
    expect(sources(name)).toEqual(await slideNames());
    await page.getByRole("button", { name: /^Redo/ }).click();
    await expect.poll(slideNames).toEqual(deleted);
    await expect(page.getByRole("status", { name: "Slide save" })).toContainText("Redo saved");
    await expect(thumbnail(4)).toHaveCount(0);
    expect(sources(name)).toEqual(deleted);
  });
});
test("a delayed thumbnail delete cannot follow a different slide to index zero", async ({ page }) => {
  const name = `deck-${Math.random().toString(36).slice(2, 8)}`;
  await openDeck(page, name);
  const old = await api(page, `/slides?path=${name}.pptx`);
  const url = `/api/threads/${threadOf(page)}/slides/arrange`;
  await page.route("**/slides/arrange", async (route) => {
    expect(route.request().postDataJSON()).toEqual({ path: `${name}.pptx`, action: "delete", index: 0, version: old.version });
    // The second reader commits while the card's original request is in flight.
    const move = await page.request.post(url, {
      data: { path: `${name}.pptx`, action: "move", index: 1, to: 0, version: old.version },
    });
    expect(move.status()).toBe(200);
    await route.continue();
  });
  const reply = page.waitForResponse((response) => response.url().endsWith(url));
  await page.getByRole("button", { name: "Slide 1", exact: true }).last().click({ button: "right" });
  await page.getByRole("menuitem", { name: /^Delete/ }).click();
  expect((await reply).status()).toBe(409);
  await expect(page.getByRole("alert").filter({ hasText: "Reopen the presentation" })).toBeVisible();
  expect(sources(name)).toEqual(["01-cards.svg", "02-cover.svg"]);
});

test("#1609 Chinese text keeps its preview wrap until typing", async ({ page }) => {
  const name = `wrap-${crypto.randomUUID()}`;
  const source = `<section>
  <p style="left:160px;top:140px;width:810px;height:110px;font-size:42px;font-family:SimSun,serif;color:#14375E">研究进度逐步加快：74% 出自 2026 年</p>
  <p style="left:160px;top:330px;width:810px;height:110px;font-size:42px;color:#14375E">Quarterly progress: 74% in 2026</p>
  <p style="left:160px;top:562px;width:630px;height:118px;font-size:30px;font-family:SimSun,serif;color:#14375E">研究笔记：行数不能反映质量，能读懂的代码今天就可以交付，明天也能快速修订。</p>
</section>`;
  execFileSync("python", ["-c", `
from pathlib import Path
import sys
from coscribe.tools.office.pptx.engine import build_deck
root, name, source = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
folder = root / f"{name}-pages"
folder.mkdir()
(folder / "01.html").write_text(source, encoding="utf-8")
report = build_deck(folder, root / f"{name}.pptx", resource_root=root)
assert report.ok, report
`, WORKSPACE!, name, source]);

  const html = () => readFileSync(join(pages(name), "01.html"), "utf8");
  const deck = () => readFileSync(join(WORKSPACE!, name + ".pptx"));
  const originalHtml = html();
  const original = deck();
  await showDeck(page, name);
  trackSlideRequests(page);
  const editor = page.locator('[contenteditable="true"]');
  await clickSlide(page, 400, 580);
  await settled(page);
  await page.locator("[data-slide] img").first().evaluate(img => (img as HTMLImageElement).decode());
  await clickSlide(page, 400, 580, { dbl: true });
  await expect(editor).toBeFocused();
  await page.keyboard.press("ArrowRight");
  const [last, first, next] = await editor.evaluate(el => {
    const text = el.firstChild!;
    const start = text.textContent!.indexOf("今天");
    return [start - 1, start, start + 1].map(i => {
      const range = document.createRange();
      range.setStart(text, i);
      range.setEnd(text, i + 1);
      return range.getBoundingClientRect().top;
    });
  });
  expect(first).toBeGreaterThan(last);
  expect(next).toBe(first);
  await page.keyboard.press("Escape");
  await settled(page);
  expect(html()).toBe(originalHtml);
  expect(deck()).toEqual(original);
  await clickSlide(page, 400, 350, { dbl: true });
  await expect(editor).toHaveText("Quarterly progress: 74% in 2026");
  expect(await editor.evaluate(el => {
    const range = document.createRange();
    range.selectNodeContents(el);
    return range.getClientRects().length;
  })).toBe(1);
  await page.keyboard.press("Escape");
  await clickSlide(page, 400, 580, { dbl: true });
  await page.keyboard.press("Control+End");
  await page.keyboard.insertText("追加");
  await clickSlide(page, 1500, 900);
  await expect.poll(html).toContain("研究笔记：行数不能反映质量，能读懂的代码今天就可以交付，明天也能快速修订。追加");
  expect(html()).not.toContain("max-width");
  expect(html()).not.toContain("<br");
});
