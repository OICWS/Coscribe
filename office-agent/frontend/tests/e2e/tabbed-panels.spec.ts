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

async function firstPanel(page: Page, name: string) {
  await button(page, "Show side panel").click();
  await page.getByRole("menuitem", { name, exact: true }).click();
}

async function addPanel(page: Page, name: string) {
  await button(page, "Open panel").click();
  await page.getByRole("menuitem", { name, exact: true }).click();
}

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

test("the tabbed header keeps tools in the panel picker and preserves keyboard shortcuts", async ({ page }) => {
  await setLayout(page, "tabbed");
  await page.goto(freshThreadPath("panel-toolbar"));
  await waitForConnected(page);
  await expect(button(page, "Show side panel")).toBeVisible();
  await expect(button(page, "More")).toHaveCount(0);
  await sendMessage(page);
  await expect(page.getByTitle("Keyboard shortcuts (?)")).toHaveCount(0);
  await expect(button(page, "More")).toHaveCount(0);
  await button(page, "Show side panel").click();
  const menu = page.getByRole("menu", { name: "Panels" });
  const choose = (name: string) => menu.getByRole("menuitem", { name, exact: true }).click();
  for (const name of ["Edit toolbar", "Artifacts"]) await expect(menu.getByRole("menuitem", { name })).toHaveCount(0);
  for (const name of ["Files", "Browser", "Plan", "Side chat", "Background tasks", "Task details"]) {
    await expect(button(page, name)).toHaveCount(0);
  }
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

  await tabs(page).getByRole("tab", { name: "Side chat" }).click();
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
  await addPanel(page, "Side chat");
  await first.click();
  await expect(first).toHaveAccessibleName("Task details");
  await expect(first).toHaveAttribute("aria-selected", "true");
  await button(page, "Close Task details").click();
  await expect(first).toHaveAccessibleName("Side chat");
  expect(await page.evaluate(() => localStorage.getItem("coscribe.taskDetailsOpen"))).toBe("true");
});

test("mixed Chinese and English messages keep one line between list items in narrow chats", async ({ page }) => {
  await setLayout(page, "tabbed");
  const text = "检查 Review.md\n\n- 核对 Map\n- 检查 2 张图\n\n1. 准备\n\n2. 发布\n   - 存档\n\n```txt\n  a = 1\n```";
  await page.route("**/api/threads/*/side-chat", (route) => route.fulfill({ json: { text } }));
  await page.goto(freshThreadPath("panel-typography"));
  await sendMessage(page);
  await firstPanel(page, "Side chat");
  await resizePanel(page, -520);
  const question = page.getByLabel("Side question");
  await question.fill("还有哪些步骤？");
  await question.press("Enter");
  const message = panel(page, "side").locator(".md-prose");
  await expect(message.getByText("检查 Review.md")).toBeVisible();
  for (const node of [question, message, page.getByTestId("composer").locator("textarea"), page.getByTestId("chat-log").locator(".md-prose").first()]) {
    await expect(node).toHaveCSS("font-size", "15px");
    await expect(node).toHaveCSS("line-height", "25px");
  }
  await page.evaluate(() => document.fonts.ready);
  const positions = await message.locator("li").evaluateAll((items) => items.map((li) => li.getBoundingClientRect().top));
  expect(positions.map((top, i) => top - (positions[i - 1] ?? top))).toEqual([0, 25, 38, 25, 25]);
  await expect(message.locator("pre code")).toHaveCSS("font-family", /mono/i);
  await expect(message.locator("pre code")).toContainText("a = 1");
});

test("an unread side reply is marked until opened, even with the toolbar shortcut unpinned", async ({ page }) => {
  await setLayout(page, "tabbed");
  await page.addInitScript(() => localStorage.setItem("coscribe.toolbar.pinned", '["files"]'));
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/api/threads/*/side-chat", async (route) => {
    await gate;
    await route.fulfill({ json: { text: "Check the map." } });
  });
  await page.goto(freshThreadPath("panel-reply"));
  await sendMessage(page);
  await firstPanel(page, "Files");
  await expect(button(page, "Files")).toHaveCount(0);
  await addPanel(page, "Side chat");
  const question = page.getByLabel("Side question");
  await question.fill("What next?");
  await question.press("Enter");
  await question.fill("Keep this draft");
  const side = tabs(page).getByRole("tab", { name: "Side chat" });
  const files = tabs(page).getByRole("tab", { name: "Files" });
  await files.click();
  release();
  await expect(side).toHaveAccessibleDescription("Unread reply");
  await expect(files).toHaveAttribute("aria-selected", "true");
  await button(page, "Hide side panel").click();
  await expect(button(page, "Show side panel")).toHaveAccessibleDescription("Unread reply");
  await button(page, "Show side panel").click();
  await side.click();
  await expect(panel(page, "side")).toContainText("Check the map.");
  await expect(question).toHaveValue("Keep this draft");
  await files.click();
  await expect(side).not.toHaveAttribute("aria-description", "Unread reply");
  await button(page, "Hide side panel").click();
  await expect(button(page, "Side chat")).toHaveCount(0);
  await expect(button(page, "Files")).toHaveCount(0);
});

test("an approval leaves the active tab alone until the user jumps to the oldest request", async ({ page }) => {
  await setLayout(page, "tabbed");
  let notify!: () => void;
  await page.routeWebSocket("**/ws/**", (socket) => {
    socket.connectToServer();
    notify = () => socket.send(JSON.stringify({ type: "approval_required", subagent_id: "new" }));
  });
  const task = (id: string, status: string, minute: number) => ({
    task_id: id, thread_id: "test", description: `Task ${id}`, instructions: "", prompt: `Prompt ${id}`, tool_names: "",
    status, started_at: new Date(Date.UTC(2026, 11, 7, 8, minute)).toISOString(), finished_at: null,
    result: null, error: null, model: "test", tokens: 0, tool_uses: 0, last_tool: null, background: true,
    pending_approval: status === "needs_approval" ? {
      id: `approval-${id}`, tool_name: "Write", arguments: { path: "report.txt" }, before_preview: null, after_preview: null,
    } : null,
  });
  const tasks = [task("live", "running", 0)];
  await page.route("**/api/threads/*/subagents", (route) => route.fulfill({ json: tasks }));
  await page.route("**/api/subagents/first/transcript", (route) => route.fulfill({ json: { task: tasks[2], entries: [] } }));
  await page.goto(freshThreadPath("panel-approval"));
  await sendMessage(page);
  const alert = page.getByRole("button", { name: /^(Show|Hide) side panel$/ });
  await expect(alert).toHaveAccessibleDescription("1 running");
  await firstPanel(page, "Side chat");
  await expect(button(page, "Background tasks")).toHaveCount(0);
  tasks.push(task("new", "needs_approval", 2), task("first", "needs_approval", 1));
  notify();
  await expect(alert).toHaveAccessibleDescription("2 waiting for approval");
  await expect(alert).toHaveText("2");
  await expect(panel(page, "side")).toBeVisible();
  await addPanel(page, "Background tasks");
  const card = page.locator('[data-waiting="approval-first"]');
  await expect(card).toBeInViewport();
  await expect(button(page, "Background tasks")).toHaveCount(0);
  await button(page, "All background tasks").click();
  const status = page.getByLabel("Task status");
  await expect(status).toContainText("2 waiting for approval");
  await expect(status).toContainText("1 running");
  await tabs(page).getByRole("tab", { name: "Side chat" }).click();
  await tabs(page).getByRole("tab", { name: "Background tasks" }).click();
  await expect(status).toBeVisible();
  await button(page, "Review oldest request").click();
  await expect(card).toBeInViewport();
});

test("the web browser reflows in Tabbed and maps picks to the page through layout changes", async ({ page }) => {
  await setLayout(page, "tabbed");
  const sizes: { width: number; height: number }[] = [];
  const picks: { x: number; y: number }[] = [];
  await page.routeWebSocket("**/ws/browser", (socket) => {
    socket.onMessage((message) => {
      const event = JSON.parse(String(message));
      if (event.type === "resize") sizes.push({ width: event.width, height: event.height });
      if (event.type === "pick_element") picks.push({ x: event.x, y: event.y });
    });
  });
  await page.goto(freshThreadPath("panel-browser"));
  await sendMessage(page);
  await firstPanel(page, "Browser");
  const canvas = panel(page, "browser").locator("canvas");
  // The last pointer move can precede ResizeObserver by one frame. Compare
  // all three live sizes instead of freezing an intermediate canvas width.
  const expectViewport = () => expect(async () => {
    const { display, available } = await canvas.evaluate((el) => ({
      display: { width: el.clientWidth, height: el.clientHeight },
      available: { width: el.parentElement!.clientWidth, height: el.parentElement!.clientHeight },
    }));
    expect(display).toEqual(available);
    expect(sizes.at(-1)).toEqual(display);
  }).toPass({ timeout: 15_000 });
  await expect(canvas).toBeVisible();
  await resizePanel(page, -200);
  await expect(button(page, "More page actions")).toBeVisible();
  await expectViewport();
  const address = page.getByRole("textbox", { name: "Address" });
  await address.fill("https://example.org");
  await button(page, "More page actions").click();
  await page.getByRole("menuitemcheckbox", { name: "Select element" }).click();
  await canvas.click({ position: { x: 92, y: 140 } });
  await expect.poll(() => picks.at(-1)).toEqual({ x: 92, y: 140 });
  await resizePanel(page, 270);
  await expect(button(page, "More page actions")).toBeHidden();
  await expect(address).toHaveValue("https://example.org");
  await expectViewport();
  await button(page, "Select element").click();
  await changeLayout(page, "Tabbed", "Flexible");
  const screen = await page.evaluate(() => ({ width: window.screen.width, height: window.screen.height }));
  await expect.poll(() => sizes.at(-1)).toEqual(screen);
  await expect(address).toHaveValue("https://example.org");
});

test("a narrow tab strip keeps icons and controls visible, then restores whole labels", async ({ page }) => {
  await setLayout(page, "tabbed");
  await page.goto(freshThreadPath("panel-labels"));
  await sendMessage(page);
  await firstPanel(page, "Side chat");
  await addPanel(page, "Background tasks");
  await addPanel(page, "Task details");
  const strip = tabs(page);
  const labels = ["Side chat", "Background tasks", "Task details"];
  const fits = () => strip.evaluate((node) => node.scrollWidth === node.clientWidth);
  await resizePanel(page, -580);
  await expect(strip.getByText("Side chat", { exact: true })).toBeHidden();
  await expect.poll(fits).toBe(true);
  for (const name of labels) {
    await expect(strip.getByRole("tab", { name, exact: true }).locator("svg")).toBeInViewport({ ratio: 1 });
  }
  await strip.getByRole("tab", { name: "Task details" }).press("ArrowLeft");
  await expect(button(page, "Close Background tasks")).toBeInViewport({ ratio: 1 });
  await resizePanel(page, 700);
  for (const name of labels) await expect(strip.getByText(name, { exact: true })).toBeVisible();
  await expect.poll(fits).toBe(true);
});

test("the tab menu targets the clicked tool, preserves drafts and respects the visible order", async ({ page }) => {
  await setLayout(page, "tabbed");
  await page.goto(freshThreadPath("panel-tab-menu"));
  await sendMessage(page);
  await firstPanel(page, "Side chat");
  const draft = page.getByLabel("Side question");
  await draft.fill("Remember this draft");
  await addPanel(page, "Plan");
  await addPanel(page, "Files");
  const tab = (name: string) => tabs(page).getByRole("tab", { name, exact: true });
  const item = (name: string) => page.getByRole("menuitem", { name, exact: true });
  const menu = page.getByRole("menu", { name: "Tab actions" });
  const order = () => tabs(page).getByRole("tab").evaluateAll((buttons) => buttons.map((tab) => tab.ariaLabel));
  await tab("Side chat").click({ button: "right" });
  await expect(tab("Files")).toHaveAttribute("aria-selected", "true");
  await item("Reorder").hover();
  await expect(item("Move left")).toBeDisabled();
  await item("Move right").click();
  await expect.poll(order).toEqual(["Plan", "Side chat", "Files"]);
  await expect(tab("Files")).toHaveAttribute("aria-selected", "true");
  await tab("Files").press("Shift+F10");
  await expect(item("Close tabs to the right")).toHaveCount(0);
  await page.keyboard.press("End");
  await page.keyboard.press("ArrowRight");
  await expect(item("Move right")).toBeDisabled();
  await expect(item("Move left")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(item("Reorder")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(tab("Files")).toBeFocused();
  await tab("Side chat").click({ button: "right" });
  await item("Close tabs to the right").click();
  await expect.poll(order).toEqual(["Plan", "Side chat"]);
  await expect(tab("Plan")).toHaveAttribute("aria-selected", "true");
  await tab("Side chat").click({ button: "right" });
  await item("Close other tabs").click();
  await expect(draft).toHaveValue("Remember this draft");
  await addPanel(page, "Task details");
  await tab("Side chat").click({ button: "right" });
  await item("Close all tabs").click();
  await expect(tabs(page)).toBeHidden();
  await button(page, "Show side panel").click();
  await expect(page.getByRole("menu", { name: "Panels" })).toBeVisible();
});

test("the resized side panel keeps its tabs and collapsed state per conversation", async ({ page }) => {
  await setLayout(page, "tabbed");
  await page.goto(freshThreadPath("panel-threads"));
  await sendMessage(page);
  await page.getByTitle("Pin navigation open").click();
  await firstPanel(page, "Side chat");
  await addPanel(page, "Background tasks");
  const width = () => panel(page, "background").evaluate((node) => node.clientWidth);
  const before = await width();
  await resizePanel(page, 60);
  await expect.poll(width).toBeGreaterThan(before);
  const resized = await width();
  await button(page, "Hide side panel").click();
  await expect(tabs(page)).toBeHidden();

  await button(page, "New session").click();
  await sendMessage(page);
  await firstPanel(page, "Files");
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
  await expect(button(page, "Collapse side panel")).toHaveCount(0);
  await button(page, "Hide side panel").click();
  await expect(page.getByRole("menu", { name: "Panels" })).toBeHidden();
  await button(page, "Show side panel").click();
  await page.getByRole("menuitem", { name: "Files", exact: true }).click();
  await expect(panel(page, "files")).toBeVisible();
  await expect(button(page, "Collapse side panel")).toHaveCount(0);
  await button(page, "Hide side panel").click();
  await expect(panel(page, "files")).toBeHidden();
});

test("dragging the panel to its limit reflows the draft and keeps composer controls accessible", async ({ page }) => {
  await setLayout(page, "tabbed");
  await page.goto(freshThreadPath("panel-composer"));
  await sendMessage(page);
  await firstPanel(page, "Files");
  const composer = page.getByTestId("composer");
  const input = composer.locator("textarea");
  const tools = composer.getByTestId("composer-tools");
  const folder = tools.getByTitle("Choose this conversation's workspace");
  const mode = tools.getByTitle(/^Permission mode · /);
  await folder.click();
  const workspaceMenu = tools.locator("[data-native-overlay]");
  await expect(workspaceMenu).toBeVisible();
  expect((await workspaceMenu.boundingBox())!.width).toBeGreaterThanOrEqual(260);
  await page.keyboard.press("Escape");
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
    await firstPanel(page, "Files");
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
    await firstPanel(page, "Files");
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
    await addPanel(page, "Side chat");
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
    await fileTab("Alpha").click({ button: "right" });
    const menu = page.getByRole("menu", { name: "Tab actions" });
    await expect(menu).toBeInViewport({ ratio: 1 });
    await expect(menu.getByText(/^Open in/)).toHaveCount(0);
    await expect(heading("Beta")).toBeVisible();
    await menu.getByRole("menuitem", { name: "Close other tabs" }).click();
    await expect(files.getByRole("tab")).toHaveCount(1);
    await expect(heading("Alpha")).toBeVisible();
    await fileTab("Alpha").click({ button: "right" });
    await menu.getByRole("menuitem", { name: "Close tab", exact: true }).click();
    await expect(files.getByRole("tab")).toHaveCount(0);
    await expect(files).toBeVisible();
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});

test("the picker follows plus and the whole tab group moves, resizes and restores", async ({ page }) => {
  await setLayout(page, "tabbed");
  await page.goto(freshThreadPath("placement"));
  await waitForConnected(page);
  await firstPanel(page, "Files");
  const plus = button(page, "Open panel");
  await plus.click();
  const picker = page.getByRole("menu", { name: "Panels" });
  await expect(picker).toBeVisible();
  const trigger = (await plus.boundingBox())!;
  const menu = (await picker.boundingBox())!;
  expect(Math.abs(trigger.x - menu.x)).toBeLessThan(2);
  expect(menu.y).toBeGreaterThanOrEqual(trigger.y + trigger.height);
  await picker.getByRole("menuitem", { name: "Side chat" }).click();
  const draft = page.getByLabel("Side question");
  await draft.fill("Keep this draft");
  const expand = button(page, "Expand Side chat");
  const divider = page.getByRole("separator", { name: /Resize/ });
  for (const edge of ["bottom", "left", "top", "right"]) {
    await expand.hover();
    await page.getByRole("menuitem", { name: "Move to the " + edge }).click();
    const stacked = edge === "top" || edge === "bottom";
    await expect(divider).toHaveAttribute("aria-orientation", stacked ? "horizontal" : "vertical");
    const before = edge === "top" || edge === "left";
    const axis = stacked ? "y" : "x";
    const pos = (await divider.boundingBox())![axis];
    expect((await panel(page, "side").boundingBox())![axis] < pos).toBe(before);
    await divider.press(stacked ? "ArrowDown" : "ArrowRight");
    await expect.poll(async () => (await divider.boundingBox())![axis]).toBe(pos + 24);
    await expect(draft).toHaveValue("Keep this draft");
    await expect(tabs(page).getByRole("tab")).toHaveCount(2);
    if (edge === "bottom") {
      await expand.hover();
      await page.getByRole("menuitem", { name: "Expand", exact: true }).click();
      await expect(divider).toBeHidden();
      await button(page, "Restore Side chat").click();
      await expect(divider).toHaveAttribute("aria-orientation", "horizontal");
      expect((await divider.boundingBox())!.y).toBe(pos + 24);
    }
  }
});
