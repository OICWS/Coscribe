import { expect, test } from "@playwright/test";
import { WORKSPACE, clickSlide, dragOnSlide, partsOf, settled, freshDeckName, openSectionDeck, pageSource, showProperties, slideAt } from "./slides-helpers";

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

  // A click leaves the focus on the slides; a button reached with the keyboard keeps the bar up.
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

test("while presenting, Space presses the button in focus and the keys survive full screen", async ({ page }) => {
  await openSectionDeck(page, freshDeckName());
  await page.getByRole("button", { name: "Present", exact: true }).click();
  await page.getByRole("menuitem", { name: "Present", exact: true }).click();
  const presenter = page.getByRole("dialog", { name: "Presenting" });
  await expect(presenter).toBeFocused();
  const notes = presenter.getByRole("button", { name: "Speaker notes" });
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await expect(notes).toBeFocused();
  await page.keyboard.press("Space");
  await expect(notes).toHaveAttribute("aria-pressed", "true");
  await expect(presenter).toContainText("1 /");

  await presenter.getByRole("button", { name: "Full screen" }).click();
  await expect(presenter.locator("[data-presenter-bar]")).toBeAttached();
  await page.keyboard.press("ArrowRight");
  await expect(presenter).toContainText("2 /");
  await page.keyboard.press("f");
  await expect(presenter.locator("[data-presenter-bar]")).toHaveCount(0);
  await page.keyboard.press("ArrowLeft");
  await expect(presenter).toContainText("1 /");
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

test("marquee moves two objects in one save and one undo", async ({ page }) => {
  const name = freshDeckName();
  await openSectionDeck(page, name);
  const writes: string[] = [];
  page.on("request", r => {
    if (r.method() === "PUT" && r.url().includes("/slides/0/source")) writes.push(r.postData()!);
  });
  const group = page.locator("[data-group-frame]");
  const members = page.locator("[data-member]");
  const positions = async () => (await partsOf(page, name, 0))?.parts.map(p => p.box?.slice(0, 2));
  const before = await positions();
  let release!: () => void;
  const ready = new Promise<void>(resolve => { release = resolve; });
  await page.route(/\/slides\/0\/parts\?/, async route => {
    await ready;
    await route.continue();
  });
  await dragOnSlide(page, [80, 80], [1480, 270]);
  release();
  await expect(group).toBeVisible();
  await expect(members).toHaveCount(2);
  await page.keyboard.press("Enter");
  await expect(page.locator('[contenteditable="true"]')).toHaveCount(0);
  await page.keyboard.down("Shift");
  await clickSlide(page, 240, 460);
  await page.keyboard.up("Shift");
  await expect(members).toHaveCount(3);
  await page.keyboard.down("Control");
  await clickSlide(page, 240, 460);
  await page.keyboard.up("Control");
  await expect(members).toHaveCount(2);
  const saved = page.waitForResponse(r => r.url().includes("/slides/0/source") && r.request().method() === "PUT");
  await dragOnSlide(page, [1350, 185], [1450, 235]);
  const response = await saved;
  expect(await response.json()).toMatchObject({ receipt: { requested: expect.arrayContaining([
    expect.stringContaining("note"), expect.stringContaining("card"),
  ]) } });
  await settled(page);
  expect(writes).toHaveLength(1);
  const after = await positions();
  expect(after?.[1]).toEqual(before?.[1]);
  for (const axis of [0, 1]) {
    const delta = after![0]![axis] - before![0]![axis];
    expect(delta).toBeCloseTo(axis ? 50 : 100, -1);
    expect(after![2]![axis] - before![2]![axis]).toBeCloseTo(delta, 0);
  }
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect.poll(positions).toEqual(before);
  await settled(page);
  await clickSlide(page, 80, 80);
  await settled(page);
  await dragOnSlide(page, [80, 80], [1480, 270]);
  await page.keyboard.press("Shift+ArrowRight");
  await settled(page);
  expect(writes).toHaveLength(2);
  await page.keyboard.press("Delete");
  await expect.poll(positions).toEqual([before![1]]);
  expect(writes).toHaveLength(3);
});

test("the properties show the legend a chart has, and number every line of a bold text", async ({ page }) => {
  const name = freshDeckName();
  const spec = { type: "column", categories: ["Q1"], series: [{ name: "Revenue", values: [80] }], style: { show_legend: true } };
  await openSectionDeck(page, name, `<section>
    <x-chart id="c" style="left:80px;top:150px;width:860px;height:600px">${JSON.stringify(spec)}</x-chart>
    <p id="s" style="left:1020px;top:180px;width:760px;height:200px;font-size:44px"><b>Open the valve<br/>Check the pressure</b></p>
  </section>`);
  await clickSlide(page, 500, 450);
  const panel = await showProperties(page);
  await expect(panel.getByRole("group", { name: "Legend" }).getByRole("button", { pressed: true })).toHaveText("On");

  await clickSlide(page, 1300, 230);
  await panel.getByRole("group", { name: "List", exact: true }).getByRole("button", { name: /Numbered/ }).click();
  await expect.poll(() => pageSource(name, "01.html")).toMatch(/<ol [^>]*><li><b>Open the valve<\/b><\/li><li><b>Check the pressure<\/b><\/li><\/ol>/);
});

test("#1382 deleting objects of a slide's first page leaves the others where they are", async ({ page }) => {
  const name = freshDeckName();
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"><rect width="1280" height="720" fill="#FFFFFF"/>
<text id="title" x="80" y="100" font-size="44" font-weight="bold" fill="#14375E">Quarterly review</text>
<rect id="red" x="80" y="160" width="260" height="160" fill="#C2410C"/>
<rect id="brown" x="400" y="160" width="260" height="160" fill="#8B5E3C"/>
<g id="group"><rect x="760" y="160" width="420" height="260" rx="16" fill="#E8EEF6"/><text x="790" y="220" font-size="26" fill="#14375E">Orders <tspan font-weight="bold">18.4%</tspan></text></g>
<text id="foot" x="80" y="670" font-size="18" fill="#64748B">Source: internal numbers, 2026</text></svg>`;
  await openSectionDeck(page, name, svg);
  await clickSlide(page, 300, 360);
  await expect(page.locator("[data-selection]")).toBeVisible();
  await settled(page);
  // Canvas px around what stays: the title, the group and the footer.
  const areas: [number, number, number, number][] = [[90, 60, 1000, 130], [1120, 220, 670, 430], [90, 950, 800, 90]];
  const shots = async () => {
    // The middle of the title bar is clear of both the slide and the sidebar's hover target.
    await page.mouse.move(page.viewportSize()!.width / 2, 5);
    await expect(page.locator("[data-slide-hover]")).toHaveCount(0);
    const from = await slideAt(page, 0, 0);
    const zoom = ((await slideAt(page, 1920, 0)).x - from.x) / 1920;
    const taken: Buffer[] = [];
    for (const [x, y, width, height] of areas) {
      const clip = { x: from.x + x * zoom, y: from.y + y * zoom, width: width * zoom, height: height * zoom };
      // A sidebar covering the left edge can give two identical pictures of a truncated title or footer.
      const clear = await page.locator("[data-slide]").evaluate((slide, { x, y, width, height }) => {
        const columns = [x, x + width - 1];
        const rows = [y, y + height - 1];
        return columns.every((px) => rows.every((py) => slide.contains(document.elementFromPoint(px, py))));
      }, clip);
      expect(clear, `slide visible at all corners of area ${taken.length}`).toBe(true);
      taken.push(await page.screenshot({ clip }));
    }
    return taken;
  };
  const moved = (a: Buffer, b: Buffer) => page.evaluate(async ([first, second]) => {
    const read = async (data: string) => {
      const image = new Image();
      image.src = `data:image/png;base64,${data}`;
      await image.decode();
      const canvas = new OffscreenCanvas(image.width, image.height);
      const context = canvas.getContext("2d")!;
      context.drawImage(image, 0, 0);
      return context.getImageData(0, 0, image.width, image.height).data;
    };
    const [one, two] = [await read(first), await read(second)];
    let changed = 0;
    for (let i = 0; i < one.length; i += 4) if (Math.abs(one[i] - two[i]) + Math.abs(one[i + 1] - two[i + 1]) + Math.abs(one[i + 2] - two[i + 2]) > 96) changed += 1;
    return changed / (one.length / 4);
  }, [a.toString("base64"), b.toString("base64")]);

  const before = await shots();
  let save = () => {};
  const held = new Promise<void>((resolve) => { save = resolve; });
  await page.route("**/slides/0/source", async (route) => { await held; await route.continue(); }, { times: 1 });
  await page.keyboard.press("Delete");
  await expect(page.locator("[data-slide-edit-drawing]")).toHaveCSS("opacity", "1");
  // Until the save lands the rest of the slide is the very same picture.
  for (const [i, shot] of (await shots()).entries()) expect(shot.equals(before[i])).toBe(true);
  save();
  await expect(page.locator("[data-slide-edit-drawing]")).toHaveCSS("opacity", "0");
  await expect.poll(() => pageSource(name, "01.svg")).not.toContain('id="red"');
  expect(pageSource(name, "01.svg")).toContain('<g id="group">');
  for (const [i, shot] of (await shots()).entries()) expect(await moved(before[i], shot), `area ${i}`).toBeLessThan(0.01);

  await clickSlide(page, 800, 360);
  await expect(page.locator("[data-selection]")).toBeVisible();
  await page.keyboard.press("Delete");
  await expect.poll(() => pageSource(name, "01.svg")).not.toContain('id="brown"');
  expect(pageSource(name, "01.svg")).toContain('<g id="group">');
  await settled(page);
  await expect(page.locator("[data-slide-edit-drawing]")).toHaveCSS("opacity", "0");
  for (const [i, shot] of (await shots()).entries()) expect(await moved(before[i], shot), `area ${i}`).toBeLessThan(0.01);
});

const buildings = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
    <g id="card">
      <rect id="panel" x="30" y="30" width="500" height="250" fill="#121832"/>
      <use id="left" data-icon="building" x="64" y="120" width="40" height="40" stroke="#C2410C"/>
      <use id="right" data-icon="building" x="164" y="120" width="40" height="40" stroke="#C2410C"/>
      <text id="heading" x="50" y="85" font-size="24" fill="#ffffff">城市级案例</text>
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
  const deleted = page.waitForResponse(r => r.url().endsWith("/slides/0/icon") && r.request().method() === "PUT");
  await page.getByRole("button", { name: "Confirm delete" }).click();
  const deleteResponse = await deleted;
  expect(deleteResponse.ok()).toBe(true);
  expect(deleteResponse.request().postDataJSON()).toMatchObject({ action: "delete", key: "svg:right", revision: expect.any(String) });
  expect((await deleteResponse.json()).receipt).toMatchObject({ requested: ["delete slide 1 icon svg:right"], collateral: [] });
  await expect(page.getByRole("status", { name: "Slide save" })).toContainText("edited icon on slide 1");
  await settled(page);
  const source = () => pageSource(name, "01.svg");
  expect(source()).not.toContain('id="right"');
  expect(source()).toContain('id="left"');
  expect(source()).toContain("深圳西涌");
  expect(source()).toContain("城市级案例");
  expect(source()).toContain('id="panel"');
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
  const tinted = page.waitForResponse(r => r.url().endsWith("/slides/0/icon") && r.request().method() === "PUT");
  await page.getByRole("button", { name: "#FFFFFF" }).click();
  const tintResponse = await tinted;
  expect(tintResponse.ok()).toBe(true);
  const firstBinding = tintResponse.request().postDataJSON();
  expect(firstBinding).toMatchObject({ action: "tint", key: "svg:right", color: "#FFFFFF", revision: expect.any(String) });
  expect((await tintResponse.json()).receipt).toMatchObject({ requested: ["tint slide 1 icon svg:right"], collateral: [] });
  await expect(notice).toContainText("edited icon on slide 1");
  await settled(page);
  await selectRight();
  const start = await slideAt(page, 276, 210);
  const end = await slideAt(page, 336, 210);
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  await page.mouse.move(end.x, end.y, { steps: 5 });
  const moved = page.waitForResponse(r => r.url().endsWith("/slides/0/icon") && r.request().method() === "PUT");
  await page.mouse.up();
  const moveResponse = await moved;
  expect(moveResponse.ok()).toBe(true);
  const secondBinding = moveResponse.request().postDataJSON();
  expect(secondBinding).toMatchObject({ action: "move", key: "svg:right", revision: expect.any(String) });
  expect(secondBinding.revision).not.toBe(firstBinding.revision);
  expect(secondBinding.version).not.toBe(firstBinding.version);
  expect((await moveResponse.json()).receipt).toMatchObject({ requested: ["move slide 1 icon svg:right"], collateral: [] });
  await expect(notice).toContainText("edited icon on slide 1");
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

test("Escape from the outermost group returns zoom and exit keys to the slide editor", async ({ page }) => {
  await openSectionDeck(page, freshDeckName(), buildings);
  const group = page.getByRole("group", { name: "Group · card" });
  const editor = page.getByLabel("Slide editor", { exact: true });
  await clickSlide(page, 276, 210);
  await expect(group).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("group", { name: "Icon · right" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(group).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(group).toHaveCount(0);
  await expect(editor).toBeFocused();
  const width = (await editor.boundingBox())!.width;
  await page.keyboard.press("Control+-");
  await expect.poll(async () => (await editor.boundingBox())!.width).toBeLessThan(width);
  await page.keyboard.press("Escape");
  await expect(page.getByLabel("Edit the slide")).toBeVisible();
});
