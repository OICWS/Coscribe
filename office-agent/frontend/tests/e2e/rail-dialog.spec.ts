import { mkdirSync, rmdirSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { defaultWorkspaceName, editEnvironment, environmentNamed, freshThreadPath, newEnvironment, waitForConnected } from "./helpers";

test("a dialog opened from a hover-opened sidebar is not closed with the sidebar", async ({ page }) => {
  await page.goto(freshThreadPath("rail-dialog"));
  await waitForConnected(page);
  await page.locator("textarea").fill("Reply with just OK.");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible({ timeout: 30_000 });

  // Not pinned: the pointer over the top-left corner opens it.
  await page.mouse.move(20, 20);
  const row = page.getByTestId("thread-row").first();
  await expect(row).toBeVisible();
  await row.click({ button: "right" });
  await page.getByRole("menuitem", { name: "Edit workspace" }).click();
  const dialog = page.getByRole("dialog", { name: "Edit workspace" });
  await expect(dialog).toBeVisible();

  // Into the dialog, well clear of the sidebar, and longer than its delay.
  await page.mouse.move(700, 400);
  await page.waitForTimeout(1500);
  await expect(dialog).toBeVisible();

  // The window losing focus (the Windows screenshot tool, an alt-tab) collapses a
  // hover-opened sidebar too.
  await page.evaluate(() => window.dispatchEvent(new Event("blur")));
  await page.waitForTimeout(500);
  await expect(dialog).toBeVisible();

  // Closed, and the pointer still out of the sidebar: it goes with the next move.
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await page.mouse.move(720, 420);
  await expect(page.getByTestId("thread-row")).toHaveCount(0, { timeout: 3000 });
});

test("a click beside the Edit workspace dialog keeps what was typed", async ({ page }) => {
  await page.goto(freshThreadPath("env-dirty"));
  await waitForConnected(page);
  await page.locator("textarea").fill("Reply with just OK.");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible({ timeout: 30_000 });
  await page.getByTitle("Pin navigation open").click();
  await page.getByTestId("thread-row").first().click({ button: "right" });
  await page.getByRole("menuitem", { name: "Edit workspace" }).click();
  const dialog = page.getByRole("dialog", { name: "Edit workspace" });

  // Nothing typed: a click beside it closes it.
  await page.mouse.click(1270, 650);
  await expect(dialog).toHaveCount(0);

  await page.getByTestId("thread-row").first().click({ button: "right" });
  await page.getByRole("menuitem", { name: "Edit workspace" }).click();
  await dialog.getByRole("button", { name: /Environment variables/ }).click();
  await dialog.getByLabel("Environment variables", { exact: true }).fill("MODE=fast");
  await page.mouse.click(1270, 650);
  await expect(dialog).toBeVisible();
  await expect(dialog.getByLabel("Environment variables", { exact: true })).toHaveValue("MODE=fast");
});

test("the workspace picker makes, chooses, edits and deletes a workspace", async ({ page, request }) => {
  const path = freshThreadPath("env-picker");
  const threadId = path.split("=")[1];
  const name = `E2E env ${Math.random().toString(36).slice(2, 7)}`;
  await page.goto(path);
  await waitForConnected(page);
  const picker = page.getByTitle("Choose this conversation's workspace");
  const defaultName = await defaultWorkspaceName(request);
  await expect(picker).toHaveText(defaultName);
  await newEnvironment(page, name);

  await editEnvironment(page, name);
  const dialog = page.getByRole("dialog", { name: "Edit workspace" });
  await expect(dialog.getByText("Used by 1 conversation")).toBeVisible();
  await expect(dialog.getByRole("button", { name: /^Folder/ })).toBeVisible();
  // Every page keeps the main page's size, so the dialog does not jump while moving between them.
  const mainHeight = (await dialog.boundingBox())?.height;
  for (const page_ of ["Allowed folders", "Sites", "Secrets", "Scripts and commands", "Environment variables"]) {
    await dialog.getByRole("button", { name: new RegExp(page_) }).click();
    expect((await dialog.boundingBox())?.height).toBe(mainHeight);
    await dialog.getByRole("button", { name: "Back" }).click();
  }
  // Commands are off in Settings › Capabilities, so a workspace can't turn them on.
  await dialog.getByRole("button", { name: /Scripts and commands/ }).click();
  await expect(dialog.getByRole("switch", { name: "Commands" })).toBeDisabled();
  await dialog.getByRole("button", { name: "Back" }).click();

  const remove = dialog.getByRole("button", { name: "Delete workspace" });
  const confirm = page.getByRole("dialog", { name: `Delete ${name}?` });
  const cancel = confirm.getByRole("button", { name: "Cancel" });
  const accept = confirm.getByRole("button", { name: "Delete", exact: true });
  await remove.press("Enter");
  await expect(cancel).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(accept).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(cancel).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(accept).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(cancel).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(confirm).toHaveCount(0);
  await expect(remove).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(cancel).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(remove).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(cancel).toBeFocused();
  await page.mouse.click(6, 6);
  await expect(remove).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(cancel).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(accept).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(dialog).toHaveCount(0);
  await expect(picker).toHaveText(defaultName);
  await expect(picker).toBeFocused();
  expect(await environmentNamed(request, name)).toBeUndefined();
  await request.delete(`/api/threads/${threadId}`);
});

test("a workspace's Sites limit its conversations to the sites listed", async ({ page, request }) => {
  const path = freshThreadPath("env-network");
  const threadId = path.split("=")[1];
  const name = `E2E net ${Math.random().toString(36).slice(2, 7)}`;
  await page.goto(path);
  await waitForConnected(page);
  await newEnvironment(page, name);
  try {
    await editEnvironment(page, name);
    const dialog = page.getByRole("dialog", { name: "Edit workspace" });
    await dialog.getByRole("button", { name: /^Sites/ }).click();
    await expect(dialog.getByRole("button", { name: "Any site", pressed: true })).toBeVisible();
    await dialog.getByRole("button", { name: "Listed sites" }).click();

    const site = dialog.getByLabel("Add a site");
    await site.fill("not a domain");
    await site.press("Enter");
    await expect(dialog.getByText("isn't a site")).toBeVisible();
    await site.fill("https://www.example.com/page");
    await site.press("Enter");
    await site.fill("docs.python.org");
    await dialog.getByRole("button", { name: "Add site" }).click();
    await expect(dialog.getByRole("cell", { name: "example.com", exact: true })).toBeVisible();
    await dialog.getByRole("button", { name: "example.com in the browser" }).click();
    await page.getByRole("menuitemradio", { name: "Use without asking" }).click();
    await site.fill("mail.example.com");
    await site.press("Enter");
    const mail = dialog.getByRole("button", { name: "mail.example.com in the browser" });
    await expect(mail).toHaveText("Use without asking");
    await mail.click();
    await page.getByRole("menuitemradio", { name: "Ask each time" }).click();
    await site.fill("docs.example.com");
    await site.press("Enter");
    await dialog.getByRole("button", { name: "Update workspace" }).click();
    await expect(dialog).toHaveCount(0);
    expect((await environmentNamed(request, name))?.network).toEqual({
      mode: "limited",
      domains: ["example.com", "docs.python.org", "mail.example.com", "docs.example.com"],
      browser: { "example.com": "allow", "docs.python.org": "ask", "mail.example.com": "ask" },
    });

    // The Browser panel's prompt keeps a level the same way, in the conversation's workspace.
    const kept = await request.post(`/api/threads/${threadId}/browser-site`, { data: { site: "docs.python.org", level: "off" } });
    expect(kept.ok()).toBe(true);
    await editEnvironment(page, name);
    await dialog.getByRole("button", { name: /^Sites/ }).click();
    await expect(dialog.getByRole("button", { name: "Listed sites", pressed: true })).toBeVisible();
    await expect(mail).toHaveText("Ask each time");
    await expect(dialog.getByRole("button", { name: "docs.example.com in the browser" })).toHaveText("Use without asking");
    await expect(dialog.getByRole("button", { name: "docs.python.org in the browser" })).toHaveText("Not in the browser");
    await dialog.getByRole("button", { name: "Remove docs.python.org" }).click();
    await dialog.getByRole("button", { name: "None", exact: true }).click();
    await expect(dialog.getByLabel("Add a site")).toHaveCount(0);
    await dialog.getByRole("button", { name: "Update workspace" }).click();
    await expect(dialog).toHaveCount(0);
    expect((await environmentNamed(request, name))?.network).toEqual({ mode: "none", domains: [] });
  } finally {
    const env = await environmentNamed(request, name);
    if (env) await request.delete(`/api/environments/${env.id}`);
    await request.delete(`/api/threads/${threadId}`);
  }
});

test("a workspace being made stays with its conversation when a new one is started", async ({ page, request }) => {
  const name = `E2E late ${Math.random().toString(36).slice(2, 7)}`;
  await page.goto(freshThreadPath("env-moved"));
  await waitForConnected(page);
  const defaultName = await defaultWorkspaceName(request);
  let release = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/api/environments", async (route) => {
    if (route.request().method() === "POST") await held;
    await route.continue();
  });
  await page.getByTitle("Choose this conversation's workspace").click();
  await page.getByRole("button", { name: "New workspace" }).click();
  const dialog = page.getByRole("dialog", { name: "New workspace" });
  await dialog.getByLabel("Workspace name").fill(name);
  try {
    const saved = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/environments"));
    await dialog.getByRole("button", { name: "Create" }).click();
    // What the desktop app's File menu sends.
    await page.evaluate(() => window.dispatchEvent(new CustomEvent("coscribe:menu-command", { detail: "new-session" })));
    await expect(dialog).toHaveCount(0);
    release();
    await saved;
    await waitForConnected(page);
    await expect(page.getByTitle("Choose this conversation's workspace")).toHaveText(defaultName);
  } finally {
    release();
    const env = await environmentNamed(request, name);
    if (env) await request.delete(`/api/environments/${env.id}`);
  }
});

test("updating the workspace and applying to this chat are separate, retryable actions", async ({ page, request }) => {
  const root = process.env.COSCRIBE_E2E_WORKSPACE;
  test.skip(!root, "needs a local test workspace");
  const path = freshThreadPath("env-apply");
  const name = "Review " + Math.random().toString(36).slice(2, 8);
  const target = join(root!, name);
  await page.goto(path);
  await waitForConnected(page);
  await newEnvironment(page, name);
  const env = await environmentNamed(request, name);
  const url = "/api/environments/" + env!.id;
  try {
    await editEnvironment(page, name);
    const dialog = page.getByRole("dialog", { name: "Edit workspace" });
    await dialog.getByLabel("Workspace name").fill(name + " team");
    const put = page.waitForRequest(r => r.method() === "PUT" && r.url().endsWith(url));
    await dialog.getByRole("button", { name: "Update workspace" }).click();
    expect((await put).postDataJSON()).not.toHaveProperty("folders");
    await expect(dialog).toHaveCount(0);

    mkdirSync(target);
    expect((await request.put(url, { data: { folders: [target] } })).ok()).toBe(true);
    await page.getByRole("button", { name: "Update available" }).click();
    const preview = page.getByRole("region", { name: "Workspace update" });
    await expect(preview.getByText(root!, { exact: true })).toBeVisible();
    await expect(preview.getByText(target, { exact: true })).toBeVisible();
    const apply = preview.getByRole("button", { name: "Apply to current chat" });
    rmdirSync(target);
    await apply.click();
    await expect(page.getByText(/isn't an existing folder/).first()).toBeVisible();
    await expect(preview.getByText(/Saved, not applied/)).toBeVisible();
    await expect(preview.getByText(root!, { exact: true })).toBeVisible();
    mkdirSync(target);
    await apply.click();
    await expect(preview).toHaveCount(0);
    await expect(page.getByText("Working folder changed to " + target)).toBeVisible();
  } finally {
    await request.delete(url);
    await request.delete("/api/threads/" + path.split("=")[1]);
  }
});

for (const theme of ["light", "dark"] as const) {
  test(`#1609 workspace settings keep the ${theme} backdrop during load, error and reopen`, async ({ page, request }) => {
    await page.emulateMedia({ colorScheme: theme });
    await page.goto(freshThreadPath("workspace-backdrop"));
    await waitForConnected(page);
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    const name = await defaultWorkspaceName(request);
    const dialog = page.getByRole("dialog", { name: "Edit workspace" });
    // Sample the composited background, outside both the editor and global Settings.
    const corners = async () => {
      const png = await page.screenshot();
      return page.evaluate(async data => {
        const image = new Image();
        image.src = "data:image/png;base64," + data;
        await image.decode();
        const { width, height } = image;
        const ctx = new OffscreenCanvas(width, height).getContext("2d")!;
        ctx.drawImage(image, 0, 0);
        return [6, width - 7].flatMap(x => [6, height - 7].map(y =>
          Array.from(ctx.getImageData(x, y, 1, 1).data.slice(0, 3)),
        ));
      }, png.toString("base64"));
    };
    const baseline = await corners();
    let release!: () => void;
    const delayed = new Promise<void>(resolve => { release = resolve; });
    let refuse = false;
    await page.route("**/api/secrets", async route => {
      if (refuse) return route.fulfill({ status: 503, json: {} });
      await delayed;
      await route.continue();
    });
    await editEnvironment(page, name);
    await expect(page.getByText("Loading...", { exact: true })).toBeVisible();
    const loading = await corners();
    release();
    await expect(dialog).toBeVisible();
    const ready = await corners();
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await expect(dialog).toHaveCount(0);

    refuse = true;
    await editEnvironment(page, name);
    const error = page.getByText("Couldn't load the workspace.");
    await expect(error).toBeVisible();
    const failed = await corners();
    await page.mouse.click(6, 6);
    await expect(error).toHaveCount(0);
    refuse = false;
    await editEnvironment(page, name);
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await page.getByTitle("Settings", { exact: true }).click();
    await expect(page.getByRole("button", { name: "Close settings" })).toBeVisible();
    const settings = await corners();
    expect.soft(loading).toEqual(baseline);
    expect.soft(ready).toEqual(baseline);
    expect.soft(failed).toEqual(baseline);
    settings.forEach(([red], i) => expect(red).toBeLessThan(baseline[i][0]));
  });
}

test("#1609 workspace keyboard focus stays in the dialog and returns to the picker", async ({ page, request }) => {
  await page.goto(freshThreadPath("workspace-focus"));
  await waitForConnected(page);
  const name = await defaultWorkspaceName(request);
  const picker = page.getByTitle("Choose this conversation's workspace");
  const pin = page.getByTitle("Pin navigation open", { exact: true });
  await expect(pin).toHaveCount(1);
  // Keep the rail collapsed so its pin button is the last background tab stop.
  await page.mouse.move(700, 400);
  await expect(page.locator('[data-tour="create-mode"]')).toHaveCount(0);
  let release!: () => void;
  const delayed = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/secrets", async route => {
    await delayed;
    await route.continue();
  });
  await editEnvironment(page, name);
  const loading = page.getByText("Loading...", { exact: true });
  try {
    await expect(loading).toBeVisible();
    const loadingFocused = () => loading.evaluate(el => el === document.activeElement);
    expect.soft(await loadingFocused(), "loading entry").toBe(true);
    for (const key of ["Tab", "Shift+Tab"]) {
      await page.keyboard.press(key);
      expect.soft(await loadingFocused(), "loading " + key).toBe(true);
    }
  } finally {
    release();
  }
  const dialog = page.getByRole("dialog", { name: "Edit workspace" });
  const input = dialog.getByLabel("Workspace name");
  const inside = () => dialog.evaluate(el => el.contains(document.activeElement));
  await expect(input).toBeVisible();
  expect.soft(await inside(), "editor entry").toBe(true);
  await input.click();
  await page.keyboard.press("Shift+Tab");
  await expect(dialog.getByRole("button", { name: "Close", exact: true })).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  expect.soft(await inside(), "second Shift+Tab").toBe(true);
  await page.keyboard.press("Enter");
  await expect(dialog).toBeVisible();
  expect.soft(await pin.count(), "Enter must not pin navigation").toBe(1);
  await page.locator('[data-tour="sidebar"]').evaluate(el => el.focus());
  expect.soft(await inside(), "background is inert").toBe(true);
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  expect.soft(await picker.evaluate(el => el === document.activeElement), "restore picker").toBe(true);
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("Search workspaces")).toBeFocused({ timeout: 3000 });

  await page.getByRole("button", { name: "Edit " + name }).click();
  await input.fill(name + " unsaved");
  await page.mouse.click(6, 6);
  await expect(input).toHaveValue(name + " unsaved");
  await expect(input).toBeFocused();
  await dialog.getByRole("button", { name: "Update workspace" }).focus();
  await page.keyboard.press("Tab");
  expect(await inside()).toBe(true);
  await page.keyboard.press("Shift+Tab");
  await expect(dialog.getByRole("button", { name: "Update workspace" })).toBeFocused();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(picker).toBeFocused();
  expect(await defaultWorkspaceName(request)).toBe(name);
  await editEnvironment(page, name);
  await expect(input).toHaveValue(name);
  await dialog.getByRole("button", { name: /Environment variables/ }).click();
  expect(await inside()).toBe(true);
  await page.keyboard.press("Escape");
  await expect(picker).toBeFocused();
});
