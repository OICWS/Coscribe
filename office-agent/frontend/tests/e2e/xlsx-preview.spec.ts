import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { copyFileSync, readFileSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

const workbook = fileURLToPath(new URL("./fixtures/supplier-quotes.xlsx", import.meta.url));

test.use({ viewport: { width: 1360, height: 880 } });

test.afterEach(async ({ page }) => {
  // A final activity refresh can still be reading its response when the page fixture closes.
  await page.unrouteAll({ behavior: "wait" });
});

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

test("#1609 chat chart axes fit daily revenue without losing spreadsheet values", async ({ page }) => {
  const workspace = process.env.COSCRIBE_E2E_WORKSPACE;
  test.skip(!workspace, "The backend needs a workspace for the workbook.");
  const name = `trend-${crypto.randomUUID()}/trend-input.xlsx`;
  const path = join(workspace!, name);
  execFileSync("python", ["-c", `
import sys
from pathlib import Path
from openpyxl import Workbook

path = Path(sys.argv[1])
path.parent.mkdir()
book = Workbook()
sheet = book.active
sheet.title = "Data"
sheet.append(["Date", "Revenue"])
for day in range(1, 19):
    sheet.append([f"2026-11-{day:02}", [250000, 1150000, 2050000, 2750000][day % 4]])
book.save(path)
`, path]);
  const original = readFileSync(path);
  const dates = Array.from({ length: 18 }, (_, i) => `2026-11-${String(i + 1).padStart(2, "0")}`);
  const values = dates.map((_, i) => ["1150000", "2050000", "2750000", "250000"][i % 4]);
  await page.goto(freshThreadPath("chart-axes"));
  await waitForConnected(page);
  const args = { path: name, sheet: "Data", kind: "line", title: "Revenue by date",
    label_range: "A2:A19", series_ranges: ["B1:B19"], unit: "CNY" };
  await page.locator("textarea").first().fill(`plot [[stub-tool ShowSpreadsheetChart ${JSON.stringify(args)}]] [[stub-say Done.]]`);
  await page.keyboard.press("Enter");
  const card = page.locator("figure.chat-chart").filter({ hasText: "Revenue by date" });
  const plot = card.locator("svg.chat-chart-plot");
  const points = plot.locator("circle");
  await expect(points).toHaveCount(18);
  for (const width of [1600, 1120, 760, 1600]) {
    await page.mouse.move(600, 12);
    await page.setViewportSize({ width, height: 980 });
    await page.evaluate(async () => {
      await document.fonts.ready;
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    });
    const bounds = await plot.evaluate(svg => {
      const box = svg.getBoundingClientRect();
      const ticks = Array.from(svg.querySelectorAll("text"), tick => {
        const rect = tick.getBoundingClientRect();
        return { label: tick.lastChild?.textContent, full: tick.querySelector("title")?.textContent,
          left: rect.left - box.left, right: rect.right - box.left };
      });
      return { width: box.width, dates: ticks.filter(t => t.full), y: ticks.filter(t => !t.full) };
    });
    expect.soft(bounds.y.some(t => t.label?.replace(/\D/g, "") === "1000000")).toBe(true);
    expect.soft(bounds.dates[0]?.label).toBe(dates[0]);
    expect.soft(bounds.dates.at(-1)?.label).toBe(dates.at(-1));
    expect.soft(bounds.y.length).toBeGreaterThan(1);
    expect.soft(Math.min(...bounds.y.map(t => t.left))).toBeGreaterThanOrEqual(0);
    expect.soft(bounds.dates.length).toBeGreaterThan(1);
    expect.soft(new Set(bounds.dates.map(t => t.label)).size).toBe(bounds.dates.length);
    expect.soft(bounds.dates.every((t, i) => t.label === t.full && dates.includes(t.full!) &&
      t.left >= 0 && t.right <= bounds.width && (!i || t.left > bounds.dates[i - 1].right))).toBe(true);
    await expect(points).toHaveCount(18);
    await points.nth(1).hover();
    await expect(card.locator(".chat-chart-tooltip-label")).toHaveText(dates[1]);
    await expect(card.locator(".chat-chart-tooltip strong")).toHaveText(values[1]);
  }
  for (let i = 0; i < 18; i++) {
    await expect(points.nth(i)).toHaveAttribute("aria-label", `${dates[i]} · Revenue · ${values[i]}`);
  }
  await card.getByRole("button", { name: "Table", exact: true }).click();
  await expect(card.locator("tbody th")).toHaveText(dates);
  await expect(card.locator("tbody td")).toHaveText(values);
  expect(readFileSync(path).equals(original)).toBe(true);
});

test("chat chart axes keep percentage and interactive category labels", async ({ page }) => {
  const workspace = process.env.COSCRIBE_E2E_WORKSPACE;
  test.skip(!workspace, "The backend needs a workspace for the workbook.");
  const name = `rates-${crypto.randomUUID()}.xlsx`;
  execFileSync("python", ["-c", `
import sys
from openpyxl import Workbook

book = Workbook()
sheet = book.active
sheet.append(["Region", "Rate"])
for region, rate in [("East", -0.125), ("West", 0.25)]:
    sheet.append([region, rate])
    sheet["B" + str(sheet.max_row)].number_format = "0.0%"
book.save(sys.argv[1])
`, join(workspace!, name)]);
  await page.setViewportSize({ width: 760, height: 920 });
  const cases = [
    { tool: "ShowSpreadsheetChart", args: { path: name, sheet: "Sheet", kind: "bar",
      title: "Rates", label_range: "A2:A3", series_ranges: ["B1:B3"] } },
    { tool: "ShowInteractiveVisual", args: { kind: "chart", title: "Net change",
      settings: { style: "bar", labels: ["East", "West"], series: [{ name: "Net", values: [-2500000, 1500000] }] } } },
  ];
  for (const { tool, args } of cases) {
    await page.goto(freshThreadPath("chart-control"));
    await waitForConnected(page);
    await page.locator("textarea").first().fill(`plot [[stub-tool ${tool} ${JSON.stringify(args)}]] [[stub-say Done.]]`);
    await page.keyboard.press("Enter");
    const plot = page.locator("svg.chat-chart-plot");
    await expect(plot.locator("rect")).toHaveCount(2);
    const labels = await plot.locator('text[text-anchor="middle"]').evaluateAll(ticks =>
      ticks.map(tick => tick.lastChild?.textContent));
    expect(labels).toEqual(["East", "West"]);
    const ticks = plot.locator('text[text-anchor="end"]');
    expect((await ticks.allTextContents()).some(t => t.startsWith("-"))).toBe(true);
    if (tool === "ShowSpreadsheetChart") {
      expect((await ticks.allTextContents()).every(t => t.endsWith("%"))).toBe(true);
    }
    await expect.poll(() => plot.evaluate(svg => Math.min(...Array.from(
      svg.querySelectorAll('text[text-anchor="end"]'), t => t.getBoundingClientRect().left - svg.getBoundingClientRect().left,
    )))).toBeGreaterThanOrEqual(0);
  }
});

for (const locale of ["en-US", "zh-CN"]) {
  test.describe(locale, () => {
    test.use({ locale });

    test("#1609 date locales and elapsed hours in an unsent workbook attachment", async ({ page }, testInfo) => {
      const name = "regional-format-controls.xlsx";
      const path = testInfo.outputPath(name);
      execFileSync("python", ["-c", `
import sys
from openpyxl import Workbook

book = Workbook()
sheet = book.active
sheet.title = "Sales review"
sheet.column_dimensions["B"].width = 45
duration = 1.128472222222222
for row, (value, fmt) in enumerate([
    (46210, "[$-040C]dddd d mmmm yyyy"), (46210, '[$-0804]dddd yyyy"年"m"月"d"日"'),
    (46210, "yyyy-mm-dd"), (46210, "General"), (46210, 'yyyy";literal dddd;"mm-dd'),
    (0.125, "0.0%"), (1234.5, '"¥"#,##0.00'), (duration, "[h]:mm"),
    (duration, "h:mm"), (duration, "General"), (46024, "yyyy-mm-dd"),
], 4):
    sheet.cell(row, 2, value).number_format = fmt
book.save(sys.argv[1])
`, path]);
      const original = readFileSync(path);
      await page.goto(freshThreadPath("elapsed"));
      await waitForConnected(page);
      expect(await page.evaluate(() => navigator.language)).toBe(locale);
      const chooser = page.waitForEvent("filechooser");
      await page.getByTitle("Attach a file or photo").click();
      await (await chooser).setFiles(path);
      await page.getByRole("button", { name: `Open ${name}`, exact: true }).click();
      const dialog = page.getByRole("dialog", { name });
      const grid = dialog.getByRole("grid", { name: "Sales review" });
      const cell = (name: string) => grid.getByRole("gridcell", { name, exact: true });
      await cell("B11").click();
      await expect(dialog.getByLabel("Selected cell")).toHaveText("B11");
      await expect(cell("B6")).toHaveText("2026-07-07");
      await expect(cell("B7")).toHaveText("46210");
      await expect(cell("B8")).toHaveText("2026;literal dddd;07-07");
      await expect(cell("B9")).toHaveText("12.5%");
      await expect(cell("B10")).toHaveText("¥1,234.50");
      await expect(cell("B12")).toHaveText("3:05");
      await expect(cell("B13")).toHaveText("1.128472222");
      await expect(cell("B14")).toHaveText("2026-01-02");
      expect([await cell("B11").innerText(), await dialog.getByLabel("Cell formula or value").inputValue()])
        .toEqual(["27:05", "27:05"]);
      expect([await cell("B4").innerText(), await cell("B5").innerText()])
        .toEqual(["mardi 7 juillet 2026", "星期二 2026年7月7日"]);
      expect(readFileSync(path).equals(original)).toBe(true);
    });
  });
}

const exportChart = {
  version: 1, kind: "bar", title: "Quarterly totals", unit: "CAD", percent: false,
  path: "quarters.xlsx", sheet: "Quarter", label_range: "A2:A3", labels: ["April", "May"],
  series: [{ name: "Actual", range: "B2:B3", values: [5, 9], display: ["5", "9"] },
    { name: "Plan", range: "C2:C3", values: [7, 8], display: ["7", "8"] }],
};

async function downloadChartFile(page: Page, label: string) {
  const started = page.waitForEvent("download");
  await page.getByRole("button", { name: label, exact: true }).click();
  return readFile((await (await started).path())!);
}

async function chartCorner(page: Page, file: Buffer, format: string) {
  return page.evaluate(async (url) => {
    const image = new Image(); image.src = url; await image.decode();
    const context = document.createElement("canvas").getContext("2d")!;
    context.drawImage(image, 0, 0);
    return [...context.getImageData(0, 0, 1, 1).data];
  }, `data:image/${format};base64,${file.toString("base64")}`);
}

for (const theme of ["dark", "light"] as const) {
  test(`downloaded chart keeps its ${theme} surface and legend`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme });
    await page.addInitScript(() => localStorage.setItem("coscribe-tour-done", "1"));
    await page.route("**/api/config", route => route.fulfill({ json: { COSCRIBE_THEME: theme, COSCRIBE_UI_LANGUAGE: "en" } }));
    await page.routeWebSocket(/\/ws\//, socket => socket.send(JSON.stringify({
      type: "history", has_older: false, entries: [{ kind: "user", text: "Show our quarterly figures." },
        { kind: "tool", tool_name: "ShowSpreadsheetChart", arguments: {}, result: exportChart, is_error: false },
        { kind: "agent", text: "Here are the quarterly figures." }],
    })));
    await page.goto(freshThreadPath("chart-export-surface"));
    const card = page.locator("figure.chat-chart");
    await expect(card).toContainText("Quarterly totals");
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    const surface = await card.evaluate(el => {
      const ctx = document.createElement("canvas").getContext("2d")!;
      ctx.fillStyle = getComputedStyle(el).backgroundColor; ctx.fillRect(0, 0, 1, 1);
      return [...ctx.getImageData(0, 0, 1, 1).data];
    });
    expect(surface[3]).toBe(255);
    await card.locator(".visual-export summary").click();
    const svg = await downloadChartFile(page, "Download SVG");
    expect(await chartCorner(page, svg, "svg+xml")).toEqual(surface);
    expect(await chartCorner(page, await downloadChartFile(page, "Download PNG"), "png")).toEqual(surface);
    const html = await downloadChartFile(page, "Download HTML snapshot");
    const standalone = await page.context().newPage();
    await standalone.setContent(html.toString("utf8"));
    await expect(standalone.locator("svg text").filter({ hasText: /^Actual$/ })).toHaveCount(1);
    await expect(standalone.locator("svg text").filter({ hasText: /^Plan$/ })).toHaveCount(1);
    const embedded = await standalone.locator("figure > svg").evaluate(el => new XMLSerializer().serializeToString(el));
    expect(await chartCorner(standalone, Buffer.from(embedded), "svg+xml")).toEqual(surface);
    // If the source surface really is transparent, don't invent an opaque one.
    await card.evaluate(el => { (el as HTMLElement).style.backgroundColor = "transparent"; });
    expect((await chartCorner(page, await downloadChartFile(page, "Download PNG"), "png"))[3]).toBe(0);
  });
}
