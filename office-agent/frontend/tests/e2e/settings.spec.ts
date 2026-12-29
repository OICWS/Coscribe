import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { defaultWorkspaceName, freshThreadPath, waitForConnected } from "./helpers";

test("General tab: a change saves itself", async ({ page }) => {
  await page.goto(freshThreadPath("settings"));
  await waitForConnected(page);
  const configLoaded = page.waitForResponse((r) => r.url().includes("/api/config") && r.status() === 200);
  await page.getByRole("button", { name: "Settings" }).click();
  // SettingsModal fills its rows from GET /api/config; a click before it lands is overwritten.
  await configLoaded;

  await expect(page.getByRole("button", { name: "Save changes" })).toHaveCount(0);

  const stored = () => page.evaluate(() => fetch("/api/config").then((r) => r.json())).then((c) => c.COSCRIBE_PROMPT_SUGGESTIONS);
  const suggestions = page.getByRole("switch", { name: "Prompt suggestions" });
  const wasOn = (await suggestions.getAttribute("aria-checked")) === "true";

  await suggestions.click();
  await expect(page.getByRole("status")).toHaveText(/^Saved/);
  expect(await stored()).toBe(wasOn ? "false" : "true");

  // Put it back, so the dev .env isn't left changed across runs.
  const restored = page.waitForResponse((r) => r.url().includes("/api/config") && r.request().method() === "POST");
  await suggestions.click();
  await restored;
});

test("Settings shows only what a person sets: no Tools or Sessions page, no step or log rows", async ({ page }) => {
  await page.goto(freshThreadPath("settings-simple"));
  await waitForConnected(page);
  await page.getByRole("button", { name: "Settings" }).click();

  const nav = page.locator("nav");
  await expect(nav.getByRole("button", { name: "Workspaces", exact: true })).toBeVisible();
  for (const gone of ["Tools", "Sessions", "Workspace"]) await expect(nav.getByRole("button", { name: gone, exact: true })).toHaveCount(0);
  for (const gone of ["Max steps per reply", "Log level", "Model for side jobs", "Port for task events"]) await expect(page.getByText(gone, { exact: true })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Conversations" })).toBeVisible();
});

test("Workspaces page lists the workspaces, with Edit in each row's menu and New", async ({ page, request }) => {
  await page.goto(freshThreadPath("settings-environments"));
  await waitForConnected(page);
  await page.getByRole("button", { name: "Settings" }).click();
  const loaded = page.waitForResponse((r) => r.url().includes("/api/environments") && r.status() === 200);
  await page.locator("nav").getByRole("button", { name: "Workspaces", exact: true }).click();
  await loaded;

  await expect(page.getByRole("heading", { name: /^Workspaces \(\d+\)$/ })).toBeVisible();
  await page.getByRole("button", { name: `${await defaultWorkspaceName(request)} actions` }).click();
  await expect(page.getByRole("menuitem", { name: "Edit" })).toBeVisible();
  await expect(page.getByRole("menuitem", { name: "Delete" })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("menuitem", { name: "Edit" })).toHaveCount(0);
  await page.getByRole("button", { name: "New", exact: true }).click();
  await expect(page.getByRole("dialog").last()).toBeVisible();
});

test("General tab: Notifications saves", async ({ page }) => {
  await page.goto(freshThreadPath("settings"));
  await waitForConnected(page);
  const configLoaded = page.waitForResponse((r) => r.url().includes("/api/config") && r.status() === 200);
  await page.getByRole("button", { name: "Settings" }).click();
  await configLoaded;
  const stored = () => page.evaluate(() => fetch("/api/config").then((r) => r.json())).then((c) => c.COSCRIBE_NOTIFICATIONS);
  const original = (await stored()) ?? "all";
  const labels: Record<string, string> = { all: "All", problems: "Problems only", off: "Off" };
  const target = original === "problems" ? "off" : "problems";

  await page.getByRole("button", { name: labels[target], exact: true }).click();
  await expect(page.getByRole("status")).toHaveText(/^Saved/);
  expect(await stored()).toBe(target);

  // Reopened, the row shows what was saved, not the default.
  await page.getByRole("button", { name: "Close settings" }).click();
  await page.getByRole("button", { name: "Settings" }).click();
  await expect(page.getByRole("button", { name: labels[target], exact: true })).toHaveAttribute("aria-pressed", "true");

  await page.getByRole("button", { name: labels[original], exact: true }).click();
  await expect(page.getByRole("status")).toHaveText(/^Saved/);
});

test("General tab: Default Mode saves", async ({ page }) => {
  await page.goto(freshThreadPath("settings-mode"));
  await waitForConnected(page);
  const configLoaded = page.waitForResponse((r) => r.url().includes("/api/config") && r.status() === 200);
  await page.getByRole("button", { name: "Settings" }).click();
  await configLoaded;

  await page.getByRole("button", { name: "Plan", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText(/^Saved/);

  const config = await page.evaluate(() => fetch("/api/config").then((r) => r.json()));
  expect(config.COSCRIBE_DEFAULT_PERMISSION_MODE).toBe("plan");

  // Put the original mode back and wait for that save to land: the status
  // line still says "Saved" from the click above, so it proves nothing, and
  // a test that ends first leaves every later run in Plan mode.
  const restored = page.waitForResponse(
    (r) => r.url().includes("/api/config") && r.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Auto", exact: true }).click();
  await restored;
  const after = await page.evaluate(() => fetch("/api/config").then((r) => r.json()));
  expect(after.COSCRIBE_DEFAULT_PERMISSION_MODE).toBe("auto");
});

test("Allowed folders: a folder can be set to read, write and delete, and removed", async ({ page }) => {
  const folder = mkdtempSync(join(tmpdir(), "coscribe-e2e-allowed-"));
  try {
    await page.goto(freshThreadPath("settings-folders"));
    await waitForConnected(page);
    // The web folder browser walks from the home folder, so the folder starts in the settings instead.
    await page.evaluate(
      (path) => fetch("/api/config", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ updates: { COSCRIBE_EXTRA_READABLE_DIRS: path } }) }),
      folder,
    );
    const configLoaded = page.waitForResponse((r) => r.url().includes("/api/config") && r.status() === 200);
    await page.getByRole("button", { name: "Settings" }).click();
    await configLoaded;
    await page.locator("nav").getByRole("button", { name: "Workspaces", exact: true }).click();
    await page.getByRole("button", { name: "Manage" }).click();
    const dialog = page.getByRole("dialog", { name: "Allowed folders" });

    await dialog.getByRole("button", { name: `Access to ${folder}` }).click();
    await expect(page.getByRole("menuitemradio")).toHaveText(["Read only", "Read and write", "Read, write and delete"]);
    await page.getByRole("menuitemradio", { name: "Read, write and delete" }).click();
    const deletable = () =>
      page.evaluate(() => fetch("/api/config").then((r) => r.json())).then((c) => c.COSCRIBE_EXTRA_DELETABLE_DIRS);
    await expect.poll(deletable).toBe(folder);

    await dialog.getByRole("button", { name: `Remove ${folder}` }).click();
    await expect.poll(deletable).toBeNull();
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});

test("Plugins tab: a skill switched off from its menu shows Off, and back on", async ({ page }) => {
  await page.goto(freshThreadPath("settings-skills"));
  await waitForConnected(page);
  await page.getByRole("button", { name: "Settings" }).click();
  await page.getByRole("button", { name: "Plugins", exact: true }).click();

  const row = page.getByRole("button", { name: "Open Word Documents" });
  const options = page.getByRole("button", { name: "Options for Word Documents", exact: true });
  await options.click();
  await page.getByRole("menuitem", { name: "Turn off" }).click();
  await expect(row.getByText("Off", { exact: true })).toBeVisible();
  // Built-in skills can only be switched off, never removed.
  await options.click();
  await expect(page.getByRole("menuitem", { name: "Remove" })).toHaveCount(0);
  await page.getByRole("menuitem", { name: "Turn on" }).click();
  await expect(row.getByText("Off", { exact: true })).toHaveCount(0);
});

test("General tab: the interface font defaults to Inter and remembers the chosen family", async ({ page }) => {
  // The shared server's .env can have no font entry. Keep this page's font choices local
  // so the test can cover that state without replacing it with an explicit preference.
  let stored: string | null = null;
  await page.route("**/api/config", async (route) => {
    const request = route.request();
    if (request.method() === "GET") {
      const response = await route.fetch();
      return route.fulfill({ response, json: { ...await response.json(), COSCRIBE_INTERFACE_FONT: stored } });
    }
    if (request.method() === "POST") {
      const { updates } = request.postDataJSON();
      if (Object.keys(updates).length === 1 && "COSCRIBE_INTERFACE_FONT" in updates) {
        stored = updates.COSCRIBE_INTERFACE_FONT;
        return route.fulfill({ json: { restart_required: false, rejected: {} } });
      }
    }
    return route.fallback();
  });
  const choose = async (label: string, value: string) => {
    await page.getByRole("button", { name: "Interface font" }).click();
    await page.getByRole("menuitemradio", { name: label, exact: true }).click();
    await expect.poll(() => stored).toBe(value);
  };
  const checkFont = async (font: string) => {
    for (const selector of ["body", "textarea"]) {
      await expect(page.locator(selector).first()).toHaveCSS("font-family", new RegExp(`^["']?${font}`));
    }
  };
  await page.goto(freshThreadPath("interface-font"));
  await waitForConnected(page);
  await expect(page.locator("html")).toHaveAttribute("data-interface-font", "inter");
  await checkFont("Inter");
  // A correct CSS stack can still render fallback glyphs if a font asset is missing.
  expect(await page.evaluate(async () => {
    const faces = await document.fonts.load('400 14px "Inter Variable"', "New tab");
    return faces.some((face) => face.status === "loaded");
  })).toBe(true);
  expect(stored).toBeNull();
  await page.getByRole("button", { name: "Settings" }).click();
  await choose("OpenDyslexic", "dyslexic");
  await checkFont("OpenDyslexic");
  await choose("Figtree", "default");
  await page.evaluate(() => localStorage.removeItem("coscribe-appearance"));
  await page.reload();
  await waitForConnected(page);
  await checkFont("Figtree");
  await page.getByRole("button", { name: "Settings" }).click();
  await choose("Figtree + Simplified Chinese", "simplified-chinese");
  await expect(page.locator("html")).toHaveAttribute("data-interface-font", "simplified-chinese");
  await choose("System", "system");
  await checkFont("system-ui");
  await choose("Inter", "inter");
  await checkFont("Inter");
});

test("General tab: a manual proxy saves when focus leaves it, without sending its password back, and System restores", async ({ page }) => {
  await page.goto(freshThreadPath("settings-proxy"));
  await waitForConnected(page);
  const proxyLoaded = page.waitForResponse((r) => r.url().includes("/api/settings/proxy") && r.status() === 200);
  await page.getByRole("button", { name: "Settings" }).click();
  await proxyLoaded;

  await expect(page.getByRole("button", { name: "Test connection" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Save proxy" })).toHaveCount(0);

  // Manual with no address yet has nothing to save.
  await page.getByRole("button", { name: "Manual proxy" }).click();
  await page.getByLabel("Proxy address").fill("127.0.0.1:9");
  await page.getByLabel("Do not use the proxy for").fill(".corp.local");
  await page.getByLabel("Proxy user name").fill("alice");
  await page.getByLabel("Proxy password").fill("hunter2");
  await page.getByRole("heading", { name: "Proxy" }).click();
  // The stub model is on this computer, which never goes through the proxy whatever the list says.
  await expect(page.getByText(/Saved\. Reached 127\.0\.0\.1 directly\./)).toBeVisible({ timeout: 20_000 });

  const saved = await page.evaluate(() => fetch("/api/settings/proxy").then((r) => r.text()));
  expect(saved).not.toContain("hunter2");
  expect(JSON.parse(saved)).toMatchObject({ mode: "manual", address: "http://127.0.0.1:9", username: "alice", password_set: true });
  await expect(page.getByLabel("Proxy password")).toHaveAttribute("placeholder", "Saved");
  // The saved password stays with the address it was saved for.
  await page.getByLabel("Proxy address").fill("127.0.0.1:10");
  await expect(page.getByLabel("Proxy password")).toHaveAttribute("placeholder", "Enter it again for this proxy");

  const restoredSave = page.waitForResponse((r) => r.url().includes("/api/settings/proxy") && r.request().method() !== "GET");
  await page.getByRole("button", { name: "System proxy" }).click();
  await restoredSave;
  const restored = await page.evaluate(() => fetch("/api/settings/proxy").then((r) => r.json()));
  expect(restored).toMatchObject({ mode: "system", password_set: false });
});

test("the permission menu offers Bypass only after it is allowed in Settings", async ({ page }) => {
  const key = "COSCRIBE_ALLOW_BYPASS_MODE";
  const config = async () => (await (await page.request.get("/api/config")).json())[key];
  const set = async (value: string) => {
    const response = await page.request.post("/api/config", { data: { updates: { [key]: value } } });
    expect(response.ok()).toBe(true);
    expect((await response.json()).rejected).toEqual({});
  };
  const earlier = await config();
  await set("false");
  try {
    await page.goto(freshThreadPath("bypass-menu"));
    await waitForConnected(page);
    await page.getByRole("textbox", { name: "Type / for commands" }).fill("Hello");
    await page.keyboard.press("Enter");
    await expect(page.getByText("OK", { exact: true })).toBeVisible();
    const pill = page.locator('button[aria-haspopup="menu"]').filter({ hasText: /^(Auto|Manual|Accept edits|Plan|Bypass permissions)$/ });
    await pill.click();
    const menu = page.getByRole("menu", { name: "Permission mode" });
    await expect(menu.getByRole("menuitemradio")).toHaveCount(4);
    await expect(menu.getByRole("menuitemradio").first()).toHaveAccessibleName(/^Auto/);
    await page.keyboard.press("2");
    await expect(pill).toHaveText("Manual");

    await pill.click();
    await page.keyboard.press("5");
    await expect(menu.getByRole("menuitem")).toHaveCount(1);
    await expect(menu.getByRole("menuitemradio", { name: /^Bypass permissions/ })).toHaveCount(0);
    await expect(pill).toHaveText("Manual");
    expect(await config()).toBe("false");

    await menu.getByRole("menuitem", { name: "Allow bypass permissions in Settings" }).click();
    const setting = page.getByRole("switch", { name: "Allow bypass permissions mode" });
    await expect(setting).toBeInViewport();
    await expect(setting).toHaveAttribute("aria-checked", "false");
    await setting.click();
    await expect.poll(config).toBe("true");
    await page.getByRole("button", { name: "Close settings" }).click();
    await expect(pill).toHaveText("Manual");

    await pill.click();
    const bypass = menu.getByRole("menuitemradio", { name: /^Bypass permissions/ });
    await expect(bypass).toBeVisible();
    await bypass.click();
    await expect(pill).toHaveText("Bypass permissions");
    await pill.click();
    await expect(bypass).toHaveAttribute("aria-checked", "true");
    await expect(menu.getByRole("menuitem")).toHaveCount(0);
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Settings" }).click();
    await expect(setting).toHaveAttribute("aria-checked", "true");
    await setting.click();
    await expect.poll(config).toBe("false");
    await page.getByRole("button", { name: "Close settings" }).click();
    await pill.click();
    await expect(menu.getByRole("menuitem", { name: "Allow bypass permissions in Settings" })).toBeVisible();
    await expect(bypass).toHaveCount(0);
  } finally {
    await set(earlier ?? "false");
  }
});
