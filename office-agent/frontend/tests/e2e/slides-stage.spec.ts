import { expect, test } from "@playwright/test";
import { WORKSPACE, clickSlide, freshDeckName, openSectionDeck, pageSource, settled, slideAt } from "./slides-helpers";

// The Slides stage's scrollbars, and the deck presented full screen. Playwright's Chromium hides
// scrollbars by default, which would hide what the stage cases are about, so this file runs with them.
test.skip(!WORKSPACE, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");
test.use({
  viewport: { width: 1600, height: 1200 },
  launchOptions: {
    executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH ?? "/opt/pw-browsers/chromium",
    ignoreDefaultArgs: ["--hide-scrollbars"],
  },
});

test("an element sticking out of the slide makes the stage scrollable without moving the slide", async ({ page }) => {
  await openSectionDeck(page, freshDeckName());
  const stage = page.locator("[data-slide-stage]");
  const slide = stage.locator("[data-slide]");
  const before = await slide.boundingBox();

  // What a selected element larger than the slide does: its frame reaches past the slide's edges.
  await slide.evaluate((node) => {
    const frame = document.createElement("div");
    frame.style.cssText = "position:absolute;left:0;top:0;width:200%;height:200%;pointer-events:none";
    node.appendChild(frame);
  });
  await expect.poll(() => stage.evaluate((n) => n.scrollWidth > n.clientWidth && n.scrollHeight > n.clientHeight)).toBe(true);

  expect(await slide.boundingBox()).toEqual(before);
});

test("a press on the grey beside the slide clears the selection, a press on the scrollbar does not", async ({ page }) => {
  await openSectionDeck(page, freshDeckName());
  const selection = page.locator("[data-selection]");
  const stage = page.locator("[data-slide-stage]");

  await clickSlide(page, 300, 200);
  await expect(selection).toBeVisible();
  const box = (await stage.boundingBox())!;

  await test.step("the scrollbar is not a click away", async () => {
    await page.mouse.click(box.x + box.width - 4, box.y + box.height / 2);
    await expect(selection).toBeVisible();
  });

  await test.step("the grey beside the slide is", async () => {
    await page.mouse.click(box.x + 20, box.y + box.height - 60);
    await expect(selection).toHaveCount(0);
  });
});

test("presented full screen, the slide takes the whole height and the bar only shows near the bottom", async ({ page }) => {
  await openSectionDeck(page, freshDeckName());
  // A screen wider than the deck, so the slide's height is what the bar would take from.
  await page.setViewportSize({ width: 1600, height: 800 });
  await page.getByRole("button", { name: "Present", exact: true }).click();
  await page.getByRole("menuitem", { name: "Present", exact: true }).click();
  const presenter = page.getByRole("dialog", { name: "Presenting" });
  await expect(presenter).toBeFocused();
  await page.keyboard.press("f");
  await expect.poll(() => page.evaluate(() => document.fullscreenElement?.getAttribute("aria-label"))).toBe("Presenting");

  const bar = presenter.locator("[data-presenter-bar]");
  await page.mouse.move(800, 300);
  await expect(bar).toHaveCSS("opacity", "0");
  const slide = await presenter.locator("img").boundingBox();
  expect(slide?.height).toBe(800);

  await page.mouse.move(800, 780);
  await expect(bar).toHaveCSS("opacity", "1");
  await bar.getByRole("button", { name: "Next slide" }).click();
  await expect(bar).toContainText("2 /");
  expect((await presenter.locator("img").boundingBox())?.height).toBe(800);

  // The button just clicked keeps the focus, but only a keyboard focus keeps the bar up.
  await page.mouse.move(800, 300);
  await expect(bar).toHaveCSS("opacity", "0");
  await page.keyboard.press("Tab");
  await expect(bar).toHaveCSS("opacity", "1");

  // Out of full screen the bar sits under the slide again.
  await page.keyboard.press("f");
  await expect.poll(() => page.evaluate(() => document.fullscreenElement)).toBeNull();
  await expect(bar).toHaveCount(0);
  await expect(presenter.getByRole("button", { name: "Next slide" })).toBeVisible();
});

test("hover previews the target and drag guides leave the pointer in charge of the saved position", async ({ page }) => {
  const name = freshDeckName();
  const objects = [["left", 240, 440], ["right", 1440, 440], ["move", 600, 160]].map(([id, x, y]) =>
    `<x-shape id="${id}" data-shape="rect" style="left:${x}px;top:${y}px;width:240px;height:200px;background:#D7A657"/>`);
  await openSectionDeck(page, name, `<section>${objects.join("")}</section>`);
  const source = () => pageSource(name, "01.html");
  const before = source();
  const hover = page.locator("[data-slide-hover]");
  const move = async (x: number, y: number) => {
    const point = await slideAt(page, x, y);
    await page.mouse.move(point.x, point.y);
  };

  await page.getByRole("button", { name: /^Zoom / }).click();
  await page.getByRole("menuitemradio", { name: "50%", exact: true }).click();
  await move(720, 260);
  await expect(hover).toBeVisible();
  await expect(page.getByLabel("Slide editor")).toHaveCount(0);
  await expect(page.locator("[data-selection]")).toHaveCount(0);
  await move(80, 940);
  await expect(hover).toHaveCount(0);
  await move(720, 260);
  await page.mouse.down();
  await expect(page.locator("[data-selection]")).toBeVisible();
  await move(960, 540);
  const guides = page.locator("[data-slide-guides]");
  await expect(guides.locator('[data-guide="center"]')).toHaveCount(2);
  await expect(guides.locator('[data-guide="gap"]')).toHaveCount(2);
  await expect(page.locator("[data-format-bar]")).toHaveCount(0);
  await expect(hover).toHaveCount(0);
  expect(source()).toBe(before);
  // Two canvas pixels off centre still shows a hint. Dropping must keep that offset.
  await move(962, 540);
  await expect(guides.locator('[data-guide="center"]')).toHaveCount(2);
  await page.mouse.up();
  await expect(guides).toHaveCount(0);
  await expect(page.locator("[data-format-bar]")).toBeVisible();
  await expect.poll(source).toBe(before.replace("left:600px;top:160px", "left:842px;top:440px"));

  const saved = source();
  await move(360, 540);
  await expect(hover).toBeVisible();
  await page.mouse.down();
  await move(360, 540 + 200);
  await expect(guides.locator('[data-guide="edge"]')).toHaveCount(1);
  await page.keyboard.press("Escape");
  await page.mouse.up();
  await expect(guides).toHaveCount(0);
  expect(source()).toBe(saved);
});

test("Escape cancels a preview press before its first movement", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name, '<section><x-shape id="box" data-shape="rect" style="left:600px;top:160px;width:240px;height:200px"/></section>');
  const before = pageSource(name, "01.html");
  const press = await slideAt(page, 720, 260);
  await page.mouse.move(press.x, press.y);
  await page.mouse.down();
  const selection = page.locator("[data-selection]");
  await expect(selection).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(selection).toHaveCount(0);
  await page.mouse.move(press.x + 120, press.y);
  await page.mouse.up();
  await expect(selection).toHaveCount(0);
  expect(pageSource(name, "01.html")).toBe(before);
});

test("the first drag keeps movement made while the slide is loading", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name, '<section><x-shape id="box" data-shape="rect" style="left:600px;top:160px;width:240px;height:200px"/></section>');
  const before = pageSource(name, "01.html");
  await page.getByRole("button", { name: /^Zoom / }).click();
  await page.getByRole("menuitemradio", { name: "50%", exact: true }).click();
  let resume!: () => void;
  const hold = new Promise<void>((resolve) => { resume = resolve; });
  await page.route(/\/slides\/0\/parts\?/, async (route) => {
    await hold;
    await route.continue();
  });
  const press = await slideAt(page, 720, 260);
  await page.mouse.move(press.x, press.y);
  await page.mouse.down();
  await expect(page.getByLabel("Slide editor")).toBeVisible();
  await page.mouse.move(press.x + 120, press.y + 140, { steps: 3 });
  resume();
  await expect(page.locator("[data-selection]")).toBeVisible();
  await page.mouse.up();
  await expect.poll(() => pageSource(name, "01.html")).toBe(before.replace("left:600px;top:160px", "left:840px;top:440px"));
});

const buildings = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
    <g id="card">
      <rect id="panel" x="30" y="30" width="500" height="250" fill="#121832"/>
      <use id="left" data-icon="building" x="64" y="120" width="40" height="40" stroke="#C2410C"/>
      <use id="right" data-icon="building" x="164" y="120" width="40" height="40" stroke="#C2410C"/>
      <text id="title" x="50" y="220" font-size="26" fill="#ffffff">深圳西涌</text>
    </g>
  </svg>`;

test("a grouped building can be selected, deleted and restored without losing its neighbour", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name, buildings);
  const group = page.getByRole("group", { name: "Group · card" });
  const right = page.getByRole("group", { name: "Icon · right" });
  await clickSlide(page, 276, 210);
  await expect(group).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(right).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(page.getByRole("group", { name: "Icon · left" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(group).toBeFocused();
  await clickSlide(page, 276, 210);
  await expect(right).toBeFocused();
  await page.keyboard.press("Delete");
  await page.getByRole("button", { name: "Confirm delete" }).click();
  await expect(page.getByRole("status", { name: "Slide save" })).toContainText("delete slide 1 icon svg:right");
  await settled(page);
  const source = () => pageSource(name, "01.svg");
  expect(source()).not.toContain('id="right"');
  expect(source()).toContain('id="left"');
  expect(source()).toContain("深圳西涌");
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect.poll(source).toBe(buildings);
  await settled(page);
  await clickSlide(page, 276, 210);
  await expect(group).toBeFocused();

  await page.getByRole("button", { name: "Close Viewer", exact: true }).click();
  await page.getByRole("button", { name: `${name}.pptx Read` }).click();
  await expect(page.getByLabel("Edit the slide")).toBeVisible();
  await clickSlide(page, 276, 210);
  await expect(group).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(right).toBeFocused();
});

test("tint and drag a grouped icon using successive inspected revisions", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name, buildings);
  const notice = page.getByRole("status", { name: "Slide save" });
  const selectRight = async () => {
    await clickSlide(page, 276, 210);
    await expect(page.getByRole("group", { name: "Group · card" })).toBeFocused();
    await clickSlide(page, 276, 210);
    await expect(page.getByRole("group", { name: "Icon · right" })).toBeFocused();
  };
  await selectRight();
  await page.getByRole("button", { name: "Icon colour" }).click();
  await page.getByRole("button", { name: "#FFFFFF" }).click();
  await expect(notice).toContainText("tint slide 1 icon svg:right");
  await settled(page);
  await selectRight();
  const start = await slideAt(page, 276, 210);
  const end = await slideAt(page, 336, 210);
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  await page.mouse.move(end.x, end.y, { steps: 5 });
  await page.mouse.up();
  await expect(notice).toContainText("move slide 1 icon svg:right");
  const icons = await page.evaluate(source => {
    const doc = new DOMParser().parseFromString(source, "image/svg+xml");
    return Array.from(doc.querySelectorAll("use"), el => ({
      id: el.id, x: Number(el.getAttribute("x")), stroke: el.getAttribute("stroke"),
    }));
  }, pageSource(name, "01.svg"));
  expect(icons[0]).toEqual({ id: "left", x: 64, stroke: "#C2410C" });
  expect(icons[1]).toMatchObject({ id: "right", stroke: "#FFFFFF" });
  expect(Math.abs(icons[1].x - 204)).toBeLessThan(2);
});
