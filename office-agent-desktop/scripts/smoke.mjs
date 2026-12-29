// Smoke test of the built desktop shell: the sidecar server comes up, the window loads the UI and
// draws the page's title bar, and closing the window quits the app and takes the sidecar with it.
// No model and no sign-in. Run after `npm run build`, with a coscribe-web to use as the sidecar:
//
//   COSCRIBE_SERVER_BIN=<path to coscribe-web> node scripts/smoke.mjs
//
// It drives the app through Playwright's Electron support, which the frontend's e2e specs already
// install; it is resolved from there so this package needs no dependency of its own. Without a
// display (Linux) run it under xvfb-run.

import { checkBrowserOverlay } from "./browser-ui.mjs";
import { checkStartUpReport } from "./start-up-failure.mjs";
import assert from "node:assert/strict";
import { appendFileSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { createServer } from "node:net";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "..");
const frontend = resolve(root, "..", "office-agent", "frontend");
const { _electron: electron } = createRequire(join(frontend, "package.json"))("@playwright/test");

if (!process.env.COSCRIBE_SERVER_BIN) {
  console.error("COSCRIBE_SERVER_BIN must name a coscribe-web to run as the sidecar");
  process.exit(2);
}

const STARTUP_MS = 120_000;
const QUIT_MS = 30_000;

const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

async function until(what, ms, read) {
  const deadline = Date.now() + ms;
  for (;;) {
    const value = await read();
    if (value) return value;
    if (Date.now() > deadline) throw new Error(`timed out waiting for ${what}`);
    await sleep(250);
  }
}

const reachable = (url) =>
  fetch(url, { signal: AbortSignal.timeout(2000) }).then(
    (response) => response.ok,
    () => false,
  );

const dataDir = mkdtempSync(join(tmpdir(), "coscribe-smoke-"));
// A provider is configured (nothing listens at its address, no model is called): without one the
// page shows its welcome screen, which has no title bar. Closing the window hides it by default
// (the sidecar keeps scheduled tasks running); the last setting, read at every close, makes the
// close a real quit.
const forward = (path) => path.replaceAll("\\", "/");
writeFileSync(
  join(dataDir, "providers.json"),
  JSON.stringify({ providers: { stub: { base_url: "http://127.0.0.1:9/v1", api_key: "x" } } }),
);
writeFileSync(
  join(dataDir, ".env"),
  [
    `COSCRIBE_PROVIDERS_CONFIG_PATH=${forward(join(dataDir, "providers.json"))}`,
    "COSCRIBE_DEFAULT_MODEL=stub:fake",
    "COSCRIBE_BACKGROUND_ON_CLOSE=false",
    "",
  ].join("\n"),
);

const steps = [];
const step = async (name, run) => {
  try {
    await run();
    steps.push([name, null]);
    console.log(`ok    ${name}`);
  } catch (error) {
    steps.push([name, error]);
    console.log(`FAIL  ${name}  (${error.message})`);
    throw error;
  }
};

let app, window, exited, origin;

const launchShell = (env) =>
  electron.launch({
    executablePath: createRequire(join(root, "package.json"))("electron"),
    args: [root, ...(process.platform === "linux" ? ["--no-sandbox"] : [])],
    env: { ...process.env, ...env },
    timeout: STARTUP_MS,
  });

async function launch() {
  app = await launchShell({ COSCRIBE_APP_DATA_DIR: dataDir });
  exited = new Promise((done) => app.process().once("exit", done));
  window = await app.firstWindow();
  await window.waitForURL(/^http:\/\/127\.0\.0\.1:\d+\//, { timeout: STARTUP_MS });
  origin = new URL(window.url()).origin;
  await until("the server to answer", STARTUP_MS, () => reachable(`${origin}/`));
}

async function quit(closeNativeWindow = false) {
  if (closeNativeWindow) {
    // Exercise BrowserWindow's close handler before relaunching with this profile.
    const host = await app.browserWindow(window);
    await host.evaluate(win => { setImmediate(() => win.close()); });
  } else {
    await window.close();
  }
  await Promise.race([
    exited,
    sleep(QUIT_MS).then(() => {
      throw new Error(`the app is still running ${QUIT_MS / 1000}s after the window closed`);
    }),
  ]);
  await until("the sidecar to stop", QUIT_MS, async () => !(await reachable(`${origin}/`)));
  app = undefined;
}

async function checkCreatedPlugins(firstLaunch) {
  if (firstLaunch) {
    const local = join(dataDir, "skills", "smoke-local");
    mkdirSync(local, { recursive: true });
    writeFileSync(join(local, "SKILL.md"), "---\nname: smoke-local\ndescription: Local skill\n---\nSummarize notes.");
  } else {
    // Match the workspace fixture from checkBrowserOverlay on the new window.
    await window.route("**/api/workspace/first", route => route.fulfill({ json: { needed: false, suggested: "" } }));
    await window.reload();
  }
  const button = name => window.getByRole("button", { name, exact: true });
  await window.getByTitle("Settings", { exact: true }).first().click();
  await button("Plugins").click();
  if (firstLaunch) {
    await button("Find and add more plugins").click();
    await button("Add").click();
    await window.getByRole("menuitem", { name: "Upload a plugin or skill" }).click();
    await window.locator('input[accept*=".skill"]').setInputFiles({
      name: "SKILL.md", mimeType: "text/markdown",
      buffer: Buffer.from("---\nname: smoke-upload\ndescription: Test the desktop preference\n---\nSummarize the notes."),
    });
    await button("Save").click();
    await button("Options for smoke-upload").click();
    await window.getByRole("menuitem", { name: "Mark as mine" }).click();
  }
  await button("Filter plugins").click();
  await window.getByRole("menuitemcheckbox", { name: "Created by you" }).click();
  await button("Clear filter: Created by you").waitFor();
  await button("Open smoke-upload").waitFor({ timeout: 5000 });
  await button("Open smoke-local").waitFor({ timeout: 5000 });
  await button("Close settings").click();
}

async function checkPlacement(host, expected, maximized) {
  // Windows rounds to physical pixels and back on fractional DPI scales.
  const matches = bounds => ["x", "y", "width", "height"].every(key => Math.abs(bounds[key] - expected[key]) <= 1);
  let actual;
  try {
    await until("the requested native window placement", 5000, async () => {
      actual = await host.evaluate(win => ({
        normal: win.getNormalBounds(), bounds: win.getBounds(), maximized: win.isMaximized(), visible: win.isVisible(),
      }));
      return actual.visible && actual.maximized === maximized && matches(actual.normal) && (maximized || matches(actual.bounds));
    });
  } finally {
    console.log("Windows placement", { expected, maximized, actual });
  }
}

async function resize(host, fraction) {
  const area = await app.evaluate(({ screen }) => screen.getPrimaryDisplay().workArea);
  const [minWidth, minHeight] = await host.evaluate(win => win.getMinimumSize());
  const width = Math.max(minWidth, Math.round(area.width * fraction));
  const height = Math.max(minHeight, Math.round(area.height * fraction));
  const x = area.x + Math.floor((area.width - width) / 4);
  const y = area.y + Math.floor((area.height - height) / 4);
  const target = { x, y, width, height };
  await host.evaluate((win, bounds) => win.setBounds(bounds), target);
  await checkPlacement(host, target, false);
  return target;
}

try {
  await step("the sidecar server comes up", launch);

  await step("Electron keeps its own data in the app-data folder", async () => {
    const userData = await app.evaluate(({ app: electronApp }) => electronApp.getPath("userData"));
    if (resolve(userData) !== resolve(dataDir, "electron")) throw new Error(`userData is ${userData}`);
  });

  await step("the window loads the UI and draws the title bar", async () => {
    // The page draws its own title bar only inside the desktop shell, from the preload's platform.
    await window.getByTitle("Menu", { exact: true }).first().waitFor({ timeout: STARTUP_MS });
    await window.getByTitle("Settings", { exact: true }).first().waitFor({ timeout: 5000 });
    const platform = await window.evaluate(() => window.coscribeDesktop?.platform);
    if (platform !== process.platform) throw new Error(`the preload says ${platform}`);
  });

  await step("the preload switches native menu labels in both directions", async () => {
    const menuLabel = () => app.evaluate(({ Menu }) => Menu.getApplicationMenu().items[0].label);
    if (await menuLabel() !== "File") throw new Error("Expected English by default");
    for (const [language, label] of [["zh-CN", "文件"], ["en", "File"]]) {
      await window.evaluate(value => window.coscribeDesktop.setUiLanguage(value), language);
      await until(`native menu to show ${label}`, 5000, async () => (await menuLabel()) === label);
    }
  });

  // The browser check below resizes the host to the entire primary work area.
  if (process.platform === "win32") {
    await step("first launch fits the active Windows work area", async () => {
      const display = await app.evaluate(({ screen }) => {
        const { workArea, scaleFactor } = screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
        return { workArea, scaleFactor, displays: screen.getAllDisplays().length, electron: process.versions.electron };
      });
      console.log("Windows display", display, process.env.GITHUB_SHA ?? "local");
      const area = display.workArea;
      const width = Math.round(area.width * 0.8);
      const height = Math.round(area.height * 0.85);
      await checkPlacement(await app.browserWindow(window), {
        x: area.x + Math.floor((area.width - width) / 2), y: area.y + Math.floor((area.height - height) / 2),
        width, height,
      }, false);
    });
  }

  await step("Context usage preserves the browser and Settings stays in front", () => checkBrowserOverlay(app, window, until));

  let first, second;
  if (process.platform === "win32") {
    await step("find a local skill and a marked upload in Created by you", () => checkCreatedPlugins(true));
    await step("choose list layout for artifacts", async () => {
      await window.goto(origin + "/?view=artifacts");
      await window.getByRole("button", { name: "List view", exact: true }).click();
      await window.getByRole("button", { name: "Grid view", exact: true }).waitFor();
    });
    await step("resize and maximize the main window before quitting", async () => {
      const host = await app.browserWindow(window);
      first = await resize(host, 0.75);
      await host.evaluate(win => win.maximize());
      await checkPlacement(host, first, true);
    });
  }

  await step("closing the window quits the app and the sidecar", () => quit(process.platform === "win32"));

  if (process.platform === "win32") {
    await step("edit both skills while the app is closed", async () => {
      for (const skill of ["smoke-local", "smoke-upload"]) {
        appendFileSync(join(dataDir, "skills", skill, "SKILL.md"), "\nInclude an overview.");
      }
    });
    await step("reopen maximized, restore and choose a different normal size", async () => {
      // Reserve the old port so this genuinely exercises a different origin.
      const previous = origin;
      const occupied = createServer();
      await new Promise((resolve, reject) => {
        occupied.once("error", reject);
        occupied.listen(Number(new URL(previous).port), "127.0.0.1", resolve);
      });
      try { await launch(); } finally { occupied.close(); }
      assert.notEqual(origin, previous);
      const host = await app.browserWindow(window);
      await checkPlacement(host, first, true);
      await host.evaluate(win => win.unmaximize());
      await checkPlacement(host, first, false);
      second = await resize(host, 0.92);
      assert.notDeepEqual(second, first);
    });
    await step("Created by you still lists both edited skills on a different port", () => checkCreatedPlugins(false));
    await step("artifact layout survived the changed port", async () => {
      await window.goto(origin + "/?view=artifacts");
      await window.getByRole("button", { name: "Grid view", exact: true }).waitFor({ timeout: 5000 });
    });
    await step("closing the restored window quits the app and the sidecar", () => quit(true));
    await step("the next launch remembers the new normal bounds without maximizing", async () => {
      await launch();
      await checkPlacement(await app.browserWindow(window), second, false);
    });
    await step("closing the reopened window quits the app and the sidecar", quit);
  }

  await step("a start that fails offers a report, shown exactly as saved", () => checkStartUpReport(launchShell));
} catch (error) {
  // A step reports its own failure; anything else (the app did not launch) is reported here.
  if (!steps.some(([, failure]) => failure)) console.log(`FAIL  launching the app  (${error.message})`);
} finally {
  // A failed step can leave the app running.
  if (app) await app.close().catch(() => undefined);
  rmSync(dataDir, { recursive: true, force: true });
}

const failed = steps.filter(([, error]) => error).length;
const expectedSteps = process.platform === "win32" ? 18 : 7;
if (steps.length !== expectedSteps && !failed) console.log(`FAIL  ran ${steps.length} steps, expected ${expectedSteps}`);
process.exit(failed || steps.length !== expectedSteps ? 1 : 0);
