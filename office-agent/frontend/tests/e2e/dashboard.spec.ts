import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

const workspace = process.env.COSCRIBE_E2E_WORKSPACE ?? "";
test.skip(!workspace, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");
test.use({ viewport: { width: 1600, height: 1000 } });

const PAGE =
  '<html><head><meta name=\\"coscribe\\" content=\\"dashboard\\"></head><body>' +
  '<h1>Sales</h1><div style=\\"padding:20px;font-size:28px\\" data-figure=\\"total\\">-</div>' +
  "<script>document.querySelector('[data-figure]').textContent = window.coscribe.figures.total.value;</script></body></html>";

test("a dashboard says when its data was made, refreshes, and shows where a figure came from", async ({ page }) => {
  const name = `dash-${Math.random().toString(36).slice(2, 8)}`;
  const folder = join(workspace, `${name}.dashboard`);
  mkdirSync(join(folder, "data"), { recursive: true });
  const datasets = {
    datasets: { q3: { title: "Q3 sales", source: "q3.csv", updated: "2026-10-28T08:10:00" } },
    figures: { total: { label: "Total sales", value: 1520, formula: "sum of q3 sales", from: ["q3"] } },
  };
  writeFileSync(join(folder, "datasets.json"), JSON.stringify(datasets));
  writeFileSync(join(folder, "data", "q3.json"), JSON.stringify([{ region: "East", sales: 1520 }]));

  await page.goto(freshThreadPath(name));
  await waitForConnected(page);
  await page.locator("textarea").fill(`make it [[stub-tool write_file {"path":"${name}.html","content":"${PAGE}"}]] [[stub-say I wrote ${name}.html.]]`);
  await page.keyboard.press("Enter");
  await page.getByTestId("chat-log").getByTitle(`Open ${name}.html`, { exact: true }).click();

  await expect(page.getByText(/^Data from /)).toBeVisible();
  const frame = page.frameLocator(`iframe[title="${name}.html"]`);
  const figure = frame.locator("[data-figure=total]");
  await expect(figure).toHaveText("1520");
  // hover() scrolls the figure into view first, and the page hides its "i" on a scroll, which can
  // arrive after the mouse is already over the figure: scroll first, then hover until it shows.
  await figure.scrollIntoViewIfNeeded();
  await expect(async () => {
    await figure.hover();
    await frame.getByRole("button", { name: "i" }).click({ timeout: 2000 });
  }).toPass({ timeout: 15000 });
  await expect(frame.getByRole("dialog")).toContainText("sum of q3 sales");
  await expect(frame.getByRole("dialog")).toContainText("q3.csv");

  await page.getByRole("button", { name: "Refresh" }).click();
  await expect(page.getByText(`Refresh the dashboard ${name}.html`)).toBeVisible();
});

for (const kind of ["design", "dashboard", "canvas"]) {
  test(`#1609 ${kind} retains frame state until a displayed input changes`, async ({ page }) => {
    const id = Math.random().toString(36).slice(2, 8);
    const name = `${kind}-${id}`;
    const canvas = kind === "canvas";
    const dashboard = kind === "dashboard";
    const path = name + (canvas ? ".design.json" : ".html");
    const html = canvas ? name + ".design/home.html" : path;
    const button = `<button id="pick" onclick="this.textContent='Selected'">Pick</button>`;
    const source = dashboard
      ? `<html><head><meta name="coscribe" content="dashboard"></head><body><h1>Sales</h1><div data-figure="total">1520</div>${button}</body></html>`
      : `<html><body><h1>Design sample</h1>\n${button}\n</body></html>`;
    const data = join(workspace, name + ".dashboard", "data", "q3.json");
    if (dashboard) {
      mkdirSync(join(workspace, name + ".dashboard", "data"), { recursive: true });
      writeFileSync(data, '[{"amount":1520}]');
      writeFileSync(join(workspace, name + ".dashboard", "datasets.json"), JSON.stringify({
        datasets: { q3: { title: "Q3 sales", source: "example.csv", updated: "2026-12-18T11:00:00" } },
        figures: { total: { label: "Total", value: 1520, formula: "sum", from: ["q3"] } },
      }));
    }
    if (canvas) {
      mkdirSync(join(workspace, name + ".design"));
      writeFileSync(join(workspace, html), source);
    }
    await page.goto(freshThreadPath(name));
    await waitForConnected(page);
    const send = async (tool: string, args: object, reply: string) => {
      await page.locator("textarea").first().fill(`do it [[stub-tool ${tool} ${JSON.stringify(args)}]] [[stub-say ${reply}]]`);
      await page.keyboard.press("Enter");
    };
    const turn = async (tool: string, args: object, reply: string) => {
      await send(tool, args, reply);
      await expect(page.getByText(reply, { exact: true }).last()).toBeVisible();
      await expect(page.getByRole("button", { name: "Send", exact: true })).toBeVisible();
    };
    const content = canvas ? '{"boards":[{"id":"home","title":"Home","file":"home.html"}]}' : source;
    await turn("write_file", { path, content }, "Created preview.");
    await page.getByTitle(`Open ${path}`).first().click();
    const iframe = page.locator(`iframe[title="${canvas ? "Home" : path}"]`);
    const frame = iframe.contentFrame();
    const pick = frame.locator("button#pick");
    await expect(pick).toHaveText("Pick");
    await expect(iframe).toHaveAttribute("sandbox", "allow-scripts");
    if (canvas) {
      await page.getByRole("button", { name: "Play", exact: true }).first().click();
      await page.getByRole("menuitem", { name: "Play on canvas" }).click();
      await expect(iframe).toHaveCSS("pointer-events", "auto");
    }
    await pick.dispatchEvent("click");
    await expect(pick).toHaveText("Selected");
    let navigations = 0;
    page.on("framenavigated", f => {
      if (new URL(f.url()).searchParams.get("path") === html) navigations++;
    });
    const glob = { path: ".", pattern: "*.html" };
    await turn("Glob", glob, "Listed pages.");
    await page.waitForLoadState("networkidle");
    expect.soft(navigations).toBe(0);
    expect.soft(await pick.textContent()).toBe("Selected");
    const other = dashboard ? "design-mockup-notes.md" : canvas ? "dashboard-build-final.json" : "dashboard-build-data.json";
    await turn("write_file", { path: id + "-" + other, content: "{}" }, "Saved notes.");
    await expect.poll(() => readFileSync(join(workspace, id + "-" + other), "utf8")).toContain("{}");
    await page.waitForLoadState("networkidle");
    expect.soft(navigations).toBe(0);
    expect.soft(await pick.textContent()).toBe("Selected");

    const part = '<coscribe-part name="banner"></coscribe-part>';
    const banner = join(workspace, name + ".design", "banner.part.html");
    if (canvas) writeFileSync(banner, "<p>First banner</p>");
    const amount = "<output></output><script>document.querySelector('output').textContent = window.coscribe.datasets.q3.rows[0].amount</script>";
    const updated = source.replace("</h1>", " updated</h1>" + (canvas ? part : dashboard ? amount : ""));
    writeFileSync(join(workspace, html), updated);
    if (!canvas) {
      // Only these two cases replace the bound file itself. A canvas binds the
      // manifest while this write updates one of its artboards.
      await send("Glob", glob, "Must not use stale HTML.");
      await expect(page.getByText("The open file is stale or unavailable. Reopen it to retry.", { exact: true })).toBeVisible();
      await expect(page.getByText("Must not use stale HTML.", { exact: true })).toHaveCount(0);
      await page.getByTitle(`Open ${path}`).first().click();
      await expect(frame.locator("h1")).toContainText("updated");
      await page.waitForLoadState("networkidle");
    }
    await turn("Glob", glob, "Checked pages.");
    await expect(frame.locator("h1")).toContainText("updated");
    if (canvas) {
      await expect(frame.getByText("First banner")).toBeVisible();
      writeFileSync(banner, "<p>New banner</p>");
      await turn("Glob", glob, "Checked parts.");
      await expect(frame.getByText("New banner")).toBeVisible();
    }
    if (dashboard) {
      await expect(frame.locator("output")).toHaveText("1520");
      writeFileSync(data, '[{"amount":2710}]');
      await turn("Glob", glob, "Checked data.");
      await expect(frame.locator("output")).toHaveText("2710");
      await pick.dispatchEvent("click");
      await expect(pick).toHaveText("Selected");
      await page.getByRole("button", { name: "Refresh", exact: true }).click();
      await expect(pick).toHaveText("Pick");
    }
  });
}
