import { expect, test } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

// A picture put in the message box can be opened and drawn on; Save puts the marked copy beside the
// original, and the original stays.
test.use({ viewport: { width: 1400, height: 1000 } });

test("an attached picture is opened, drawn on and saved as a new attachment beside the original", async ({ page }) => {
  await page.goto(freshThreadPath("annotate"));
  await waitForConnected(page);
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 480;
    canvas.height = 320;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#dbe7f5";
    ctx.fillRect(0, 0, 480, 320);
    return canvas.toDataURL("image/png").split(",")[1];
  });
  await page.locator('input[type="file"]').first().setInputFiles({ name: "board.png", mimeType: "image/png", buffer: Buffer.from(png, "base64") });

  const composer = page.getByTestId("composer");
  await composer.getByRole("button", { name: "Open board.png" }).click();
  const dialog = page.getByRole("dialog", { name: "board.png" });
  await dialog.getByRole("button", { name: "Annotate image" }).click();

  const toolbar = page.getByRole("toolbar", { name: "Annotate" });
  await expect(toolbar).toBeVisible();
  // A clicked tool does not close the dialog under it.
  await toolbar.getByRole("button", { name: "Shape" }).click();
  await page.getByRole("menuitemradio", { name: "Step" }).click();
  await expect(dialog).toBeVisible();

  const area = page.getByLabel("Drawing area");
  const box = (await area.boundingBox())!;
  await page.mouse.click(box.x + 60, box.y + 60);
  await page.mouse.click(box.x + 160, box.y + 90);
  await toolbar.getByRole("button", { name: "Pen" }).click();
  await page.mouse.move(box.x + 100, box.y + 200);
  await page.mouse.down();
  await page.mouse.move(box.x + 260, box.y + 240, { steps: 6 });
  await page.mouse.up();
  await toolbar.getByRole("button", { name: "Undo" }).click();
  await expect(toolbar.getByRole("button", { name: "Redo" })).toBeEnabled();
  await toolbar.getByRole("button", { name: "Redo" }).click();

  await toolbar.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByTestId("image-annotator")).toHaveCount(0);
  await expect(dialog).toHaveCount(0);
  await expect(composer.getByRole("button", { name: "Open board.png" })).toHaveCount(1);
  await expect(composer.getByRole("button", { name: "Open board-annotated.jpg" })).toHaveCount(1);
});

test("numbered marks stay on their original image pixels after a window resize", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("coscribe-tour-done", "1"));
  await page.routeWebSocket("**/ws/**", socket => socket.send(JSON.stringify({ type: "history", entries: [], has_older: false })));
  await page.route("**/api/upload", route => route.fulfill({ json: { path: ".coscribe/uploads/images/bins.png" } }));
  await page.goto(freshThreadPath("annotation-resize"));
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas"); canvas.width = 1000; canvas.height = 600;
    const ctx = canvas.getContext("2d")!; ctx.fillStyle = "white"; ctx.fillRect(0, 0, 1000, 600);
    ctx.fillStyle = "#a5d6a7"; ctx.fillRect(195, 145, 110, 70); ctx.fillRect(645, 325, 110, 70);
    return canvas.toDataURL("image/png");
  });
  await page.locator('input[type="file"]').first().setInputFiles({
    name: "bins.png", mimeType: "image/png", buffer: Buffer.from(png.split(",")[1], "base64"),
  });
  const composer = page.getByTestId("composer"), original = composer.getByRole("button", { name: "Open bins.png" });
  await original.click();
  await page.getByRole("button", { name: "Annotate image" }).click();
  const toolbar = page.getByRole("toolbar", { name: "Annotate" }), area = page.getByLabel("Drawing area");
  await toolbar.getByRole("button", { name: "Shape" }).click();
  await page.getByRole("menuitemradio", { name: "Step" }).click();
  const mark = async (x: number, y: number) => {
    const box = (await area.boundingBox())!;
    await page.mouse.click(box.x + x * box.width, box.y + y * box.height);
  };
  await mark(0.25, 0.30);
  const oldWidth = (await area.boundingBox())!.width;
  await page.setViewportSize({ width: 700, height: 560 });
  await expect.poll(async () => (await area.boundingBox())!.width).toBeLessThan(oldWidth * 0.75);
  await mark(0.70, 0.60);
  await toolbar.getByRole("button", { name: "Undo" }).click();
  await toolbar.getByRole("button", { name: "Redo" }).click();
  await toolbar.getByRole("button", { name: "Save", exact: true }).click();
  const saved = composer.getByRole("button", { name: "Open bins-annotated.jpg" }).locator("img");
  await expect(saved).toBeVisible();
  const counts = await saved.evaluate(async (el: HTMLImageElement) => {
    await el.decode();
    const canvas = document.createElement("canvas"); canvas.width = el.naturalWidth; canvas.height = el.naturalHeight;
    const ctx = canvas.getContext("2d")!; ctx.drawImage(el, 0, 0);
    const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data, counts = [0, 0, 0];
    for (let i = 0; i < pixels.length; i += 4) {
      if (!(pixels[i] > 140 && pixels[i] > 2 * pixels[i + 1] && pixels[i] > 2 * pixels[i + 2])) continue;
      const x = (i / 4) % canvas.width, y = Math.floor(i / 4 / canvas.width);
      counts[Math.hypot(x - 250, y - 180) <= 23 ? 0 : Math.hypot(x - 700, y - 360) <= 23 ? 1 : 2]++;
    }
    return counts;
  });
  expect(counts[0]).toBeGreaterThan(100); expect(counts[1]).toBeGreaterThan(100); expect(counts[2]).toBe(0);
  await expect(original.locator("img")).toHaveAttribute("src", png);
});
