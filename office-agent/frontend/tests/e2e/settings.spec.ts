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

  await page.getByRole("button", { name: "Skills", exact: true }).click();
  // Included skills may be folded when other plugins are installed.
  await page.getByRole("searchbox", { name: "Filter your plugins" }).fill("Word Documents");
  const row = page.getByRole("button", { name: "Open Word Documents" });
  const options = page.getByRole("button", { name: "Options for Word Documents", exact: true });
  await options.click();
  await page.getByRole("menuitem", { name: "Turn off" }).focus();
  await page.keyboard.press("Escape");
  await expect(options).toBeFocused();
  await expect(options).toHaveAttribute("aria-expanded", "false");
  await options.click();
  await page.getByRole("menuitem", { name: "Turn off" }).click();
  await expect(row.getByText("Off", { exact: true })).toBeVisible();
  // Built-in skills can only be switched off, never removed.
  await options.click();
  await expect(page.getByRole("menuitem", { name: "Remove" })).toHaveCount(0);
  await page.getByRole("menuitem", { name: "Turn on" }).click();
  await expect(row.getByText("Off", { exact: true })).toHaveCount(0);
});

test("General tab: Inter, Figtree and System survive reload", async ({ page, request }) => {
  const prior = (await (await request.get("/api/config")).json()).COSCRIBE_INTERFACE_FONT;
  const setFont = async (font: string) => {
    const response = await request.post("/api/config", { data: { updates: { COSCRIBE_INTERFACE_FONT: font } } });
    expect(await response.json()).toMatchObject({ rejected: {}, restart_required: false });
  };
  await setFont("inter");
  try {
    await page.goto(freshThreadPath("interface-font"));
    await waitForConnected(page);
    const fontOf = (selector: string) =>
      page.evaluate((s) => getComputedStyle(document.querySelector(s) as Element).fontFamily, selector);
    const fontMenu = page.getByRole("button", { name: "Interface font" });
    await page.getByRole("button", { name: "Settings" }).click();
    await expect(fontMenu).toHaveText("Inter");
    await fontMenu.click();
    await expect(page.getByRole("menuitemradio")).toHaveText(["Inter", "Figtree", "System"]);
    const saved = page.waitForResponse((r) => r.url().endsWith("/api/config") && r.request().method() === "POST");
    await page.getByRole("menuitemradio", { name: "System", exact: true }).click();
    expect(await (await saved).json()).toMatchObject({ rejected: {}, restart_required: false });
    await page.getByRole("button", { name: "Close settings" }).click();
    expect(await fontOf("textarea")).toMatch(/^system-ui/);
    expect(await fontOf("body")).toMatch(/^system-ui/);
    await page.evaluate(() => localStorage.removeItem("coscribe-appearance"));
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-interface-font", "system");
    await page.getByRole("button", { name: "Settings" }).click();
    await expect(fontMenu).toHaveText("System");
    await fontMenu.click();
    const resaved = page.waitForResponse((r) => r.url().endsWith("/api/config") && r.request().method() === "POST");
    await page.getByRole("menuitemradio", { name: "Figtree", exact: true }).click();
    expect(await (await resaved).json()).toMatchObject({ rejected: {}, restart_required: false });
    await page.getByRole("button", { name: "Close settings" }).click();
    expect(await fontOf("textarea")).toMatch(/^"?Figtree/);
    expect(await fontOf("body")).toMatch(/^"?Figtree/);
    expect((await (await request.get("/api/config")).json()).COSCRIBE_INTERFACE_FONT).toBe("default");
  } finally {
    await setFont(prior ?? "inter");
  }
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
    await expect(page.getByTestId("chat-log").getByText("OK", { exact: true })).toBeVisible();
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

test.describe("App language", () => {
  test.afterEach(async ({ request }) => {
    // All specs in this shard share one backend, even when a failed test has lost its page.
    const response = await request.post("/api/config", { data: { updates: { COSCRIBE_UI_LANGUAGE: "en" } } });
    expect(await response.json()).toMatchObject({ rejected: {}, restart_required: false });
    expect((await (await request.get("/api/config")).json()).COSCRIBE_UI_LANGUAGE).toBe("en");
  });

  test("General changes language in place and restores it from the server on reload", async ({ page }) => {
    await page.goto(freshThreadPath("app-language"));
    await waitForConnected(page);
    const root = page.locator("html");
    await expect(root).toHaveAttribute("lang", "en");
    const open = page.getByRole("button", { name: "Settings", exact: true });
    await open.click();
    await page.getByRole("button", { name: "App language" }).click();
    await expect(page.getByRole("menuitemradio")).toHaveText(["English", "简体中文"]);
    const saved = page.waitForResponse((r) => r.url().endsWith("/api/config") && r.request().method() === "POST");
    await page.getByRole("menuitemradio", { name: "简体中文" }).click();
    await expect(root).toHaveAttribute("lang", "zh-CN");
    await expect(root).toHaveAttribute("data-interface-font", "inter");
    await expect(page.locator("body")).toHaveCSS("font-family", /^"?Inter/);
    await expect(page.getByRole("button", { name: "应用语言" })).toHaveCSS("font-family", /^"?Inter/);
    await expect(page.getByRole("button", { name: "界面字体" })).toHaveText("Inter");
    await expect(page.getByRole("heading", { name: "外观" })).toBeVisible();
    await expect(page.getByRole("button", { name: "常规", exact: true })).toHaveAttribute("aria-current", "page");
    expect(await (await saved).json()).toMatchObject({ rejected: {}, restart_required: false });

    const search = page.getByRole("combobox", { name: "搜索设置" });
    await search.fill("App language");
    await page.getByRole("option", { name: /应用语言/ }).click();
    await expect(page.locator('[data-setting-label="应用语言"]')).toHaveClass(/setting-flash/);
    const nav = page.locator("nav");
    await expect(nav.getByRole("button", { name: "技能", exact: true })).toHaveCount(0);
    await expect(nav.getByRole("button", { name: "插件", exact: true })).toHaveText("插件");
    await expect(nav.getByRole("button", { name: "品牌样式" })).toBeVisible();
    for (const term of ["插件", "Plugins", "Skills", "Connectors", "Integrations", "MCP"]) {
      await search.fill(term);
      await expect(page.getByRole("option", { name: "插件", exact: true })).toBeVisible();
    }
    await search.fill("zzz-no-such-setting");
    await expect(page.getByRole("listbox")).toContainText("换个关键词");
    await search.fill("令牌");
    await expect(page.getByRole("option", { name: "密钥", exact: true })).toBeVisible();
    await search.fill("Providers");
    await expect(page.getByRole("option", { name: "AI 服务商", exact: true })).toBeVisible();

    await page.evaluate(() => localStorage.removeItem("coscribe-appearance"));
    await page.reload();
    await expect(root).toHaveAttribute("lang", "zh-CN");
    await page.locator('[data-tour="sidebar"]').hover();
    await expect(page.getByRole("button", { name: "新建对话", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "设置", exact: true }).click();
    await expect(page.getByRole("button", { name: "应用语言" })).toHaveText("简体中文");
    await expect(page.getByRole("heading", { name: "对话", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "默认权限模式" }).click();
    const modes = page.getByRole("menu", { name: "默认权限模式" }).getByRole("menuitemradio");
    await expect(modes).toHaveText([/^每次询问.*命令/, /^自动接受编辑.*删除工作区文件/, /^先出方案.*确认方案/, /^帮我判断.*放行还是拦截/]);
    await page.keyboard.press("Escape");
    await expect(page.getByRole("switch", { name: "允许使用完全访问权限" })).toBeVisible();
    await page.getByRole("button", { name: "应用语言" }).click();
    await page.getByRole("menuitemradio", { name: "English" }).click();
    await expect(root).toHaveAttribute("lang", "en");
    await expect(page.locator("body")).toHaveCSS("font-family", /^"?Inter/);
    await expect(page.getByRole("heading", { name: "Appearance" })).toBeVisible();
    const settings = page.getByRole("button", { name: "Close settings", exact: true }).locator("..");
    await expect(settings.getByRole("status")).toHaveText("Saved");
  });

  test("Chinese settings explain rejected changes and a failed connection without raw errors", async ({ page, request }) => {
    await request.post("/api/config", { data: { updates: { COSCRIBE_UI_LANGUAGE: "zh-CN" } } });
    await page.goto(freshThreadPath("plain-chinese"));
    await page.getByRole("button", { name: /固定侧栏/ }).waitFor();
    await expect(page.getByTestId("model-pill")).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
    const loaded = page.waitForResponse((r) => r.url().endsWith("/api/config") && r.request().method() === "GET");
    await page.getByRole("button", { name: "设置", exact: true }).click();
    await loaded;
    const raw = "401 API key token timeout";
    await page.route("**/api/config", (route) => route.request().method() === "POST"
      ? route.fulfill({ json: { rejected: { COSCRIBE_BACKGROUND_AGENTS: raw }, restart_required: false } })
      : route.continue());
    await page.getByRole("switch", { name: "后台助手", exact: true }).click();
    await expect(page.getByRole("status").filter({ hasText: "有些设置" })).toHaveText("有些设置没能保存。请检查刚改过的内容，再试一次。");
    await expect(page.getByRole("heading", { name: "网络代理" })).toBeHidden();
    await page.getByRole("combobox", { name: "搜索设置" }).fill("Proxy");
    await page.getByRole("option", { name: /网络代理/ }).click();
    await expect(page.getByRole("heading", { name: "网络代理" })).toBeVisible();
    await page.route("**/api/settings/proxy", (route) => route.fulfill({ status: 422, json: { error: raw } }));
    await page.getByRole("button", { name: "手动设置代理" }).click();
    await page.getByLabel("代理地址", { exact: true }).fill("wrong");
    await page.getByRole("heading", { name: "网络代理" }).click();
    await expect(page.getByText(/未能保存网络代理/)).toBeVisible();
    await page.route("**/api/settings/proxy", (route) => route.fulfill({
      json: { ...route.request().postDataJSON(), mode: "manual", password_set: false, keychain: true },
    }));
    await page.route("**/api/settings/proxy/test", (route) => route.fulfill({
      json: { ok: false, status: null, target: "example.com", proxy: "localhost:1234", error: "The proxy asks for a user name and password, or did not accept these." },
    }));
    await page.getByLabel("代理地址", { exact: true }).fill("localhost:1234");
    await page.getByRole("heading", { name: "网络代理" }).click();
    await expect(page.getByText(/已保存，但连接失败。请核对代理的用户名和密码/)).toBeVisible();
    await expect(page.locator("body")).not.toContainText(raw);
  });
});
