import { randomUUID } from "node:crypto";
import { readFileSync, unlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

const workspace = process.env.COSCRIBE_E2E_WORKSPACE ?? "";
test.skip(!workspace, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");
test.use({ viewport: { width: 1440, height: 900 } });

test("changing word wrap in a source preview preserves highlighting and the reading position", async ({ page }) => {
  const name = `report-${randomUUID().slice(0, 8)}.py`;
  const other = name.replace(".py", ".js");
  const second = 'const 标题 = "季度报告";\n';
  const source = Array.from({ length: 300 }, (_, i) => `def review_${i}():\n    return ${i}\n`).join("");
  writeFileSync(join(workspace, name), source);
  writeFileSync(join(workspace, other), second);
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
    expect(readFileSync(join(workspace, name), "utf8")).toBe(source);
    expect(readFileSync(join(workspace, other), "utf8")).toBe(second);
  } finally {
    unlinkSync(join(workspace, name));
    unlinkSync(join(workspace, other));
  }
});
