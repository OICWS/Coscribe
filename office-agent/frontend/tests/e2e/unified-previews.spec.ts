import { randomUUID } from "node:crypto";
import { closeSync, ftruncateSync, openSync, readFileSync, unlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

const workspace = process.env.COSCRIBE_E2E_WORKSPACE;
test.skip(!workspace, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");

test("Files renders a Doc chart and waits for an explicit request before opening a large workbook", async ({ page }) => {
  const suffix = crypto.randomUUID();
  const doc = `report-${suffix}.md`;
  const large = `budget-${suffix}.xlsx`;
  writeFileSync(join(workspace!, doc), [
    "---", "coscribe: doc", "---", "", "# Quote summary", "", "```chart", "bar Prices",
    "| Vendor | Total |", "| --- | --- |", "| Elm | 100 |", "| Oak | 220 |", "```", "",
  ].join("\n"));
  const descriptor = openSync(join(workspace!, large), "w");
  try {
    ftruncateSync(descriptor, 3 * 1024 * 1024);
  } finally {
    closeSync(descriptor);
  }

  await page.goto(freshThreadPath("unified-preview"));
  await waitForConnected(page);
  await page.locator("textarea").fill("Reply with OK.");
  await page.keyboard.press("Enter");
  await page.getByTitle("Files", { exact: true }).click();
  const files = page.getByRole("region", { name: "Files" });
  const filter = files.getByLabel("Filter files");

  await filter.fill(doc);
  await files.getByRole("button", { name: doc, exact: true }).click();
  await expect(files.getByRole("heading", { name: "Quote summary" })).toBeVisible();
  await expect(files.locator(".doc-chart svg")).toBeVisible();
  await expect(files.locator("[contenteditable=true]")).toHaveCount(0);
  await files.getByTitle("View source").click();
  await expect(files.getByText("coscribe: doc", { exact: true })).toBeVisible();

  let requests = 0;
  page.on("request", (request) => {
    if (request.url().includes("/api/attachment/xlsx")) requests += 1;
  });
  await filter.fill(large);
  await files.getByRole("button", { name: large, exact: true }).click();
  await expect(files.getByText("This file may take a while to preview.")).toBeVisible();
  await expect(files.getByRole("button", { name: "Open in its app" })).toBeVisible();
  expect(requests).toBe(0);
  const explicit = page.waitForResponse((response) => response.url().includes("/api/attachment/xlsx"));
  await files.getByRole("button", { name: "Open in Viewer" }).click();
  await explicit;
  expect(requests).toBeGreaterThan(0);
});

test("changing word wrap in a source preview preserves highlighting and the reading position", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const name = `report-${randomUUID().slice(0, 8)}.py`;
  const other = name.replace(".py", ".js");
  const second = 'const 标题 = "季度报告";\n';
  const source = Array.from({ length: 300 }, (_, i) => `def review_${i}():\n    return ${i}\n`).join("");
  writeFileSync(join(workspace!, name), source);
  writeFileSync(join(workspace!, other), second);
  try {
    await page.goto(freshThreadPath("wrap-source"));
    await waitForConnected(page);
    await page.locator("textarea").fill("Reply with just the word ok.");
    await page.keyboard.press("Enter");
    await page.getByTitle("Files", { exact: true }).click();
    const panel = page.getByRole("region", { name: "Files", exact: true });
    await panel.getByLabel("Filter files").fill(name);
    await panel.getByRole("button", { name, exact: true }).click();
    const editor = panel.getByTestId("code-view");
    const content = editor.locator(".cm-content");
    const coloured = editor.locator(".cm-line span").filter({ hasText: /^def$/ }).first();
    await expect(coloured).toBeVisible();
    const color = await coloured.evaluate((node) => getComputedStyle(node).color);
    const scroller = editor.locator(".cm-scroller");
    await scroller.hover();
    await page.mouse.wheel(0, 2400);
    await expect.poll(() => scroller.evaluate((node) => node.scrollTop)).toBeGreaterThan(1800);
    const box = await scroller.boundingBox();
    if (!box) throw new Error("Missing preview viewport");
    await page.mouse.click(box.x + 150, box.y + box.height / 2);
    await page.keyboard.press("Home");
    await page.keyboard.press("Shift+End");
    const selection = () => page.evaluate(() => getSelection()?.toString());
    const selected = await selection();
    expect(selected?.trim()).toBeTruthy();
    const position = await scroller.evaluate((node) => node.scrollTop);
    const wrapped = await content.evaluate((node) => getComputedStyle(node).whiteSpace);
    expect(wrapped).not.toBe("pre");
    for (const style of ["pre", wrapped]) {
      await panel.getByTitle("More").click();
      await panel.getByRole("menuitem", { name: "Word wrap" }).click();
      await expect(content).toHaveCSS("white-space", style);
      await expect(coloured).toHaveCSS("color", color);
      // These short lines don't wrap at either setting, so the viewport should not jump.
      await expect.poll(() => scroller.evaluate((node) => node.scrollTop)).toBeCloseTo(position, -1);
      await content.focus();
      await expect.poll(selection).toBe(selected);
    }
    await panel.getByLabel("Filter files").fill(other);
    await panel.getByRole("button", { name: other, exact: true }).click();
    await expect(content).toContainText("季度报告");
    await expect(editor.locator(".cm-line span").filter({ hasText: /^const$/ })).toBeVisible();
    await expect(content).not.toContainText("def review_");
    expect(readFileSync(join(workspace!, name), "utf8")).toBe(source);
    expect(readFileSync(join(workspace!, other), "utf8")).toBe(second);
  } finally {
    unlinkSync(join(workspace!, name));
    unlinkSync(join(workspace!, other));
  }
});
