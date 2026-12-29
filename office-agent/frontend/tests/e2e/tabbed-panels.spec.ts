import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { basename, join } from "node:path";
import { expect, test as base, type Page } from "@playwright/test";
import { freshThreadPath, waitForConnected } from "./helpers";

async function layout(page: Page) {
  return (await (await page.request.get("/api/config")).json()).COSCRIBE_PANEL_LAYOUT;
}

async function setLayout(page: Page, value: string) {
  const saved = await page.request.post("/api/config", { data: { updates: { COSCRIBE_PANEL_LAYOUT: value } } });
  expect(saved).toBeOK();
  expect((await saved.json()).rejected).toEqual({});
}

// Appearance is shared by every browser on this server, even across fresh test contexts.
const test = base.extend({
  page: async ({ page }, runTest) => {
    const original = (await layout(page)) ?? "flexible";
    try {
      if (original !== "flexible") await setLayout(page, "flexible");
      await runTest(page);
    } finally {
      if ((await layout(page)) !== original) await setLayout(page, original);
    }
  },
});

test.use({ viewport: { width: 1366, height: 768 } });

const tabs = (page: Page) => page.getByRole("tablist", { name: "Side panel" });
const panel = (page: Page, id: string) => page.locator(`[data-panel="${id}"]`);
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });

async function sendMessage(page: Page) {
  await waitForConnected(page);
  await page.locator("textarea").fill("Reply with just OK.");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("chat-log").getByText("OK", { exact: true })).toBeVisible();
}

async function changeLayout(page: Page, from: string, to: string) {
  await button(page, "Settings").click();
  await expect(page.getByText("Panel layout", { exact: true })).toBeVisible();
  await expect(button(page, from)).toHaveAttribute("aria-pressed", "true");
  await button(page, to).click();
  await expect.poll(() => layout(page)).toBe(to.toLowerCase());
  await button(page, "Close settings").click();
}

async function resizePanel(page: Page, delta: number) {
  const rect = await page.getByRole("separator", { name: "Resize side panel" }).boundingBox();
  if (!rect) throw new Error("Missing side panel separator");
  const x = rect.x + rect.width / 2;
  await page.mouse.move(x, rect.y + 50);
  await page.mouse.down();
  await page.mouse.move(x - delta, rect.y + 50, { steps: 4 });
  await page.mouse.up();
}

test("the panel picker replaces the toolbar arrow and keeps toolbar settings and shortcuts reachable", async ({ page }) => {
  await setLayout(page, "tabbed");
  await page.goto(freshThreadPath("panel-toolbar"));
  await sendMessage(page);
  await expect(page.getByTitle("Keyboard shortcuts (?)")).toHaveCount(0);
  await expect(button(page, "More")).toHaveCount(0);
  await button(page, "Show side panel").click();
  const menu = page.getByRole("menu", { name: "Panels" });
  const choose = (name: string) => menu.getByRole("menuitem", { name, exact: true }).click();
  await choose("Edit toolbar");
  await page.getByRole("checkbox", { name: "Browser" }).click();
  await button(page, "Done").click();
  await expect(button(page, "Browser")).toHaveCount(0);
  await choose("Side chat");
  await expect(button(page, "More")).toHaveCount(0);
  await button(page, "Open panel").click();
  await choose("Browser");
  await expect(panel(page, "browser")).toBeVisible();
  await button(page, "Open panel").click();
  await choose("Keyboard shortcuts");
  const help = page.getByText("Keyboard shortcuts", { exact: true });
  await expect(help).toBeVisible();
  await expect(menu).toBeHidden();
  await page.keyboard.press("Escape");
  await expect(help).toBeHidden();
  await button(page, "Open panel").click();
  await choose("Artifacts");
  await expect(page.getByRole("heading", { name: "Artifacts" }).first()).toBeVisible();
});

test("the side panel switches tools in place, keeps a draft and restores the flexible layout", async ({ page }) => {
  await page.setViewportSize({ width: 2100, height: 900 });
  await page.goto(freshThreadPath("panel-layout"));
  await sendMessage(page);
  await page.getByTitle("Show task details").click();
  await button(page, "Side chat").click();
  const question = page.getByLabel("Side question");
  await question.fill("Keep this draft");
  await button(page, "Expand Task details").hover();
  await page.getByRole("menuitem", { name: "Move to the left" }).click();
  await expect.poll(() => panel(page, "task").evaluate((el) => el.getBoundingClientRect().left)).toBeLessThan(20);
  const initial = await panel(page, "task").boundingBox();
  await changeLayout(page, "Flexible", "Tabbed");
  await resizePanel(page, 100);
  await expect(tabs(page).getByRole("tab")).toHaveCount(2);
  await button(page, "Open panel").click();
  await page.getByRole("menuitem", { name: "Browser", exact: true }).click();
  const browser = panel(page, "browser");
  await expect(browser).toBeVisible();
  const box = await browser.boundingBox();
  await expect(panel(page, "task")).toBeHidden();
  await expect(panel(page, "side")).toBeHidden();

  await button(page, "Side chat").click();
  await expect(tabs(page).getByRole("tab", { selected: true })).toHaveAccessibleName("Side chat");
  await expect(question).toHaveValue("Keep this draft");
  await expect(browser).toBeAttached();
  await expect(browser).toBeHidden();
  expect(await panel(page, "side").boundingBox()).toEqual(box);
  await tabs(page).getByRole("tab", { name: "Browser", exact: true }).click();
  await expect(browser).toBeVisible();
  await button(page, "Close Browser").click();
  await expect(browser).toHaveCount(0);
  await changeLayout(page, "Tabbed", "Flexible");
  await expect(tabs(page)).toHaveCount(0);
  await expect(question).toBeVisible();
  await expect(question).toHaveValue("Keep this draft");
  await expect(panel(page, "task")).toBeVisible();
  expect(await panel(page, "task").boundingBox()).toEqual(initial);
});

test("selecting a remembered Task details tab keeps its place and leaves the flexible preference intact", async ({ page }) => {
  await page.goto(freshThreadPath("panel-preference"));
  await sendMessage(page);
  await page.getByTitle("Show task details").click();
  await changeLayout(page, "Flexible", "Tabbed");
  await page.reload();
  await waitForConnected(page);
  const first = tabs(page).getByRole("tab").first();
  await expect(first).toHaveAccessibleName("Task details");
  await button(page, "Side chat").click();
  await first.click();
  await expect(first).toHaveAccessibleName("Task details");
  await expect(first).toHaveAttribute("aria-selected", "true");
  await button(page, "Close Task details").click();
  await expect(first).toHaveAccessibleName("Side chat");
  expect(await page.evaluate(() => localStorage.getItem("coscribe.taskDetailsOpen"))).toBe("true");
});

test("the resized side panel keeps its tabs and collapsed state per conversation", async ({ page }) => {
  await setLayout(page, "tabbed");
  await page.goto(freshThreadPath("panel-threads"));
  await sendMessage(page);
  await page.getByTitle("Pin navigation open").click();
  await button(page, "Side chat").click();
  await button(page, "Background tasks").click();
  const width = () => panel(page, "background").evaluate((node) => node.clientWidth);
  const before = await width();
  await resizePanel(page, 60);
  await expect.poll(width).toBeGreaterThan(before);
  const resized = await width();
  await button(page, "Hide side panel").click();
  await expect(tabs(page)).toBeHidden();

  await button(page, "New session").click();
  await sendMessage(page);
  await button(page, "Files").click();
  await expect(tabs(page).getByRole("tab")).toHaveCount(1);
  await expect(panel(page, "files")).toBeVisible();
  await resizePanel(page, -40);
  await expect.poll(() => panel(page, "files").evaluate((node) => node.clientWidth)).not.toBe(resized);
  await page.goBack();
  await waitForConnected(page);
  await button(page, "Show side panel").click();
  await expect(tabs(page).getByRole("tab")).toHaveCount(2);
  await expect(tabs(page).getByRole("tab", { selected: true })).toHaveAccessibleName("Background tasks");
  await expect.poll(width).toBe(resized);
});

test("a narrow side panel can be expanded, emptied and reopened without trapping the conversation", async ({ page }) => {
  await setLayout(page, "tabbed");
  await page.goto(freshThreadPath("panel-narrow"));
  await sendMessage(page);
  await button(page, "Show side panel").click();
  await page.getByRole("menuitem", { name: "Side chat", exact: true }).click();
  await button(page, "Open panel").click();
  await page.getByRole("menuitem", { name: "Plan", exact: true }).click();
  await page.setViewportSize({ width: 590, height: 700 });
  await expect(page.getByRole("separator", { name: "Resize side panel" })).toBeHidden();
  await tabs(page).getByRole("tab", { name: "Plan" }).press("ArrowLeft");
  await expect(panel(page, "side")).toBeVisible();
  await button(page, "Expand Side chat").click();
  await expect(page.getByTestId("chat-log")).toBeHidden();
  await button(page, "Open panel").click();
  await page.keyboard.press("Escape");
  await expect(button(page, "Restore Side chat")).toBeVisible();
  await button(page, "Restore Side chat").click();
  await button(page, "Close Side chat").click();
  await expect(panel(page, "plan")).toBeVisible();
  await button(page, "Close Plan").click();
  await expect(tabs(page)).toHaveCount(0);
  await expect(page.getByTestId("chat-log")).toBeVisible();
  await button(page, "Show side panel").click();
  await page.getByRole("menuitem", { name: "Files", exact: true }).click();
  await expect(panel(page, "files")).toBeVisible();
  await button(page, "Collapse side panel").click();
  await expect(panel(page, "files")).toBeHidden();
});

test("dragging the panel to its limit reflows the draft and keeps composer controls accessible", async ({ page }) => {
  await setLayout(page, "tabbed");
  await page.goto(freshThreadPath("panel-composer"));
  await sendMessage(page);
  await button(page, "Files").click();
  const composer = page.getByTestId("composer");
  const input = composer.locator("textarea");
  const tools = composer.getByTestId("composer-tools");
  const folder = tools.getByTitle("Choose this conversation's workspace");
  const mode = tools.getByTitle(/^Permission mode · /);
  const draft = "Review the notes and the print deadline, then check the handoff date with the team.";
  await input.fill(draft);
  const height = () => input.evaluate((el) => el.clientHeight);
  const wideHeight = await height();
  await resizePanel(page, 820);
  await expect.poll(() => composer.evaluate((el) => el.clientWidth)).toBe(320);
  await expect.poll(height).toBeGreaterThan(wideHeight);
  const field = await input.boundingBox();
  const plus = await composer.getByTitle("Attach a file or photo").boundingBox();
  expect(plus!.y).toBeGreaterThan(field!.y + field!.height);
  for (const control of [folder, mode]) {
    await expect(control.locator("svg")).toBeVisible();
    expect((await control.boundingBox())!.width).toBeLessThanOrEqual(36);
  }

  const bounds = await composer.boundingBox();
  for (const trigger of [folder, mode, tools.getByTestId("model-pill"), tools.getByTestId("effort-pill")]) {
    await trigger.click();
    const popup = tools.locator("[data-native-overlay]");
    await expect(popup).toBeVisible();
    const box = await popup.boundingBox();
    expect(box!.x).toBeGreaterThanOrEqual(bounds!.x);
    expect(box!.x + box!.width).toBeLessThanOrEqual(bounds!.x + bounds!.width);
    await page.keyboard.press("Escape");
    await expect(popup).toBeHidden();
  }
  await resizePanel(page, -640);
  await expect.poll(height).toBe(wideHeight);
  await expect(input).toHaveValue(draft);
  for (const control of [folder, mode]) expect((await control.boundingBox())!.width).toBeGreaterThan(36);
});

test("clicking inside either HTML preview selects the file for toolbar actions", async ({ page }) => {
  const workspace = process.env.COSCRIBE_E2E_WORKSPACE ?? "";
  test.skip(!workspace, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");
  const folder = mkdtempSync(join(workspace, "frames-"));
  const files = panel(page, "files");
  const name = (label: string) => `${label}-${basename(folder)}.html`;
  try {
    await setLayout(page, "tabbed");
    await page.goto(freshThreadPath("panel-frames"));
    await sendMessage(page);
    await button(page, "Files").click();
    for (const label of ["First", "Second"]) {
      writeFileSync(join(folder, name(label)), `<h1>${label}</h1>`);
      await files.getByLabel("Filter files").fill(name(label));
      await files.getByRole("button", { name: name(label) }).click();
      if (label === "First") await button(page, "Compare files").click();
    }
    for (const label of ["First", "Second", "First"]) {
      const frame = files.frameLocator(`iframe[title$="${name(label)}"]`);
      await frame.getByRole("heading", { name: label }).click();
      await expect(files.getByRole("tab", { selected: true })).toHaveAccessibleName(name(label));
    }
    await button(page, "View source").click();
    await expect(files.getByTestId("code-view")).toContainText("<h1>First</h1>");
    await expect(files.frameLocator("iframe").getByText("Second")).toBeVisible();
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});

test("Files compares two previews, adapts to the panel width and keeps pinned tabs", async ({ page }) => {
  const workspace = process.env.COSCRIBE_E2E_WORKSPACE ?? "";
  test.skip(!workspace, "COSCRIBE_E2E_WORKSPACE names the server's workspace folder");
  const folder = mkdtempSync(join(workspace, "compare-"));
  const name = (label: string) => `${label}-${basename(folder)}.md`;
  const path = (label: string) => `${basename(folder)}/${name(label)}`;
  const files = panel(page, "files");
  const filter = files.getByLabel("Filter files");
  const fileTab = (label: string) => files.getByRole("tab", { name: name(label) });
  const preview = (label: string) => files.getByRole("region", { name: `Preview ${path(label)}`, exact: true });
  const heading = (label: string) => files.getByRole("heading", { name: label, exact: true });
  const open = async (label: string) => {
    await filter.fill(name(label));
    await files.getByRole("button", { name: name(label) }).click();
    await expect(heading(label)).toBeVisible();
  };
  const placement = () => files.getByRole("region", { name: /^Preview / }).evaluateAll((panes) => {
    const [a, b] = panes.map((pane) => pane.getBoundingClientRect());
    if (!a || !b) return "loading";
    if (a.bottom <= b.top || b.bottom <= a.top) return "stacked";
    if (a.right <= b.left || b.right <= a.left) return "side by side";
    return "overlapping";
  });

  try {
    for (const label of ["Alpha", "Beta", "Gamma"]) writeFileSync(join(folder, name(label)), `# ${label}\n`);
    await setLayout(page, "tabbed");
    await page.goto(freshThreadPath("panel-compare"));
    await sendMessage(page);
    await button(page, "Files").click();
    await open("Alpha");
    await fileTab("Alpha").getByTitle("Keep this tab open").click();
    await button(page, "Compare files").click();
    await expect(filter).toBeFocused();
    await expect(filter).toHaveValue("");
    await expect(files.getByText("Choose a second file")).toBeVisible();
    await expect(heading("Alpha")).toBeVisible();
    await open("Beta");
    await expect(filter).toBeHidden();
    await expect.poll(placement).toBe("stacked");
    await fileTab("Beta").press("ArrowLeft");
    await expect(fileTab("Alpha")).toBeFocused();
    await button(page, "View source").click();
    await expect(preview("Alpha").getByTestId("code-view")).toContainText("# Alpha");
    await expect(heading("Beta")).toBeVisible();
    await button(page, "Preview").click();
    await button(page, "Side chat").click();
    await expect(files).toBeHidden();
    await tabs(page).getByRole("tab", { name: "Files", exact: true }).click();
    await expect(preview("Alpha").getByRole("heading", { name: "Alpha" })).toBeVisible();
    await expect(preview("Beta").getByRole("heading", { name: "Beta" })).toBeVisible();
    await resizePanel(page, 360);
    await expect.poll(placement).toBe("side by side");

    await button(page, `Select ${path("Alpha")}`).click();
    await button(page, "Show file tree").click();
    await open("Gamma");
    await expect(preview("Alpha")).toHaveCount(0);
    await expect(preview("Beta")).toBeVisible();
    await expect(files.getByRole("tab")).toHaveCount(3);
    await fileTab("Alpha").click();
    await expect(preview("Alpha")).toBeVisible();
    await expect(preview("Beta")).toBeVisible();
    await button(page, "Exit split view").click();
    await expect(heading("Alpha")).toBeVisible();
    await expect(heading("Beta")).toBeHidden();
    await expect(files.getByRole("tab")).toHaveCount(3);
    await fileTab("Gamma").click();
    await expect(heading("Gamma")).toBeVisible();
    await button(page, "Compare files").click();
    await expect(preview("Beta")).toBeVisible();
    await fileTab("Gamma").getByTitle("Close", { exact: true }).click();
    await expect(button(page, "Compare files")).toHaveAttribute("aria-pressed", "false");
    await expect(heading("Beta")).toBeVisible();
    await expect(files.getByRole("tab")).toHaveCount(2);
    await resizePanel(page, -580);
    await expect(filter).toBeVisible();
    const tree = await filter.boundingBox();
    const text = await heading("Beta").boundingBox();
    expect(tree!.y).toBeGreaterThan(text!.y + text!.height);
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});
