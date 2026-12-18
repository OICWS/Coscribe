import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { copyFileSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

const workbook = fileURLToPath(new URL("./fixtures/supplier-quotes.xlsx", import.meta.url));

test.use({ viewport: { width: 1360, height: 880 } });

test("reads a workbook attachment and a generated workbook in the side panel", async ({ page }) => {
  const workspace = process.env.COSCRIBE_E2E_WORKSPACE;
  test.skip(!workspace, "The backend needs a workspace for the workbook.");
  const name = `supplier-${crypto.randomUUID()}.xlsx`;
  const path = join(workspace!, name);
  copyFileSync(workbook, path);
  const hash = () => createHash("sha256").update(readFileSync(path)).digest("hex");
  const before = hash();

  // The stub model does not write workbooks. Supply the output it would have recorded for this turn.
  await page.route(/\/api\/threads\/[^/]+\/activity$/, async (route) => {
    const response = await route.fetch();
    const activity = await response.json();
    activity.outputs = [{
      path: name, name, exists: true, openable: true, action: "created", modified_at: new Date(0).toISOString(),
    }];
    await route.fulfill({ response, json: activity });
  });
  await page.goto(freshThreadPath("xlsx-preview"));
  await waitForConnected(page);
  await page.locator('input[type="file"]').first().setInputFiles(path);
  await page.getByRole("button", { name: `Open ${name}`, exact: true }).click();

  const dialog = page.getByRole("dialog", { name });
  const grid = dialog.getByRole("grid", { name: "报价明细" });
  const total = grid.getByRole("gridcell", { name: "F3", exact: true });
  await total.dblclick();
  await expect(total).toHaveText("¥9,158.40");
  await expect(dialog.getByLabel("Selected cell")).toHaveText("F3");
  const formula = dialog.getByLabel("Cell formula or value");
  await expect(formula).toHaveValue("=ROUND(C3*D3*(1+E3),2)");
  await expect(formula).toHaveAttribute("readonly", "");
  await expect(grid.locator("[contenteditable]")).toHaveCount(0);
  await grid.press("ArrowDown");
  await expect(formula).toHaveValue("=ROUND(C4*D4*(1+E4),2)");
  // The row numbers and column letters are in place on the same frame as the scroll, not one
  // render later: measured synchronously after the scroll, before React can respond to it.
  const offsets = await grid.evaluate((node) => {
    node.scrollLeft = 160;
    node.scrollTop = 120;
    const box = node.getBoundingClientRect();
    const row = node.querySelector('[role="rowheader"]')!.getBoundingClientRect();
    const column = node.querySelector('[role="columnheader"]')!.getBoundingClientRect();
    return [row.left - box.left, column.top - box.top];
  });
  expect(offsets).toEqual([0, 0]);
  await dialog.getByRole("button", { name: "供应商汇总" }).click();
  await expect(dialog.getByRole("figure", { name: "供应商含税报价" })).toBeVisible();
  await dialog.getByRole("button", { name: "Close", exact: true }).click();

  await page.locator("textarea").fill("The workbook is attached.");
  await page.keyboard.press("Enter");
  await page.getByTitle(`Preview ${name}`).click();
  const preview = page.getByRole("region", { name: "Excel preview" });
  await expect(preview.getByRole("grid")).toBeVisible();
  await expect(preview.getByText("Read-only")).toHaveCount(0);
  expect(hash()).toBe(before);
});

test("#1609 implicit rows fit large titles without overriding fixed heights", async ({ page }) => {
  const workspace = process.env.COSCRIBE_E2E_WORKSPACE;
  test.skip(!workspace, "The backend needs a workspace for the workbook.");
  const name = `height-${crypto.randomUUID()}.xlsx`;
  const path = join(workspace!, name);
  execFileSync("python", ["-c", `
import sys
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

w = Workbook()
s = w.active
s.title = "Row height"
s.column_dimensions["A"].width = 42
s.column_dimensions["B"].width = 28
labels = ("默认行高｜大字号标题", "手动加高｜大字号标题", "合并区域｜大字号标题",
          "普通字号控制", "固定过矮｜大字号标题")
for i, title in enumerate(labels, 1):
    cell = s.cell(i, 1, title)
    cell.font = Font(name="Arial", size=11 if i == 4 else 26, bold=True, color="123958")
    cell.alignment = Alignment(vertical="center")
    if i != 3:
        s.cell(i, 2, f"row {i}")
s.row_dimensions[2].height = 40
s.row_dimensions[5].height = 12
s.merge_cells("A3:B3")
w.save(sys.argv[1])
`, path]);
  const original = readFileSync(path);
  await page.goto(freshThreadPath("height"));
  await waitForConnected(page);
  await page.locator('input[type="file"]').first().setInputFiles(path);
  await page.getByRole("button", { name: `Open ${name}`, exact: true }).click();
  const dialog = page.getByRole("dialog", { name });
  const grid = dialog.getByRole("grid", { name: "Row height" });
  const cell = (name: string) => grid.getByRole("gridcell", { name, exact: true });
  await cell("A1").click();
  await expect(dialog.getByLabel("Cell formula or value")).toHaveValue("默认行高｜大字号标题");
  const sizes = await Promise.all([1, 2, 3, 4, 5].map(i => cell("A" + i).evaluate(el => {
    const range = document.createRange();
    range.selectNodeContents(el.querySelector("span")!);
    const { height, width } = el.getBoundingClientRect();
    return { height, width, text: range.getBoundingClientRect().height };
  })));
  expect([sizes[1].height, sizes[3].height, sizes[4].height]).toEqual([53, 20, 16]);
  await expect(cell("A3")).toHaveAttribute("aria-colspan", "2");
  await expect(grid.locator("[contenteditable]")).toHaveCount(0);
  expect(sizes[2].width).toBeGreaterThan(sizes[0].width);
  for (const i of [0, 1, 2, 3]) expect.soft(sizes[i].height).toBeGreaterThanOrEqual(sizes[i].text);
  expect(readFileSync(path)).toEqual(original);
});
