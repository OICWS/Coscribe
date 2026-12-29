const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const { mkdtempSync, mkdirSync, rmSync, writeFileSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { test } = require("node:test");

const notices = [], opened = [];
class Notification extends EventEmitter {
  static isSupported() { return true; }
  constructor(options) { super(); this.options = options; notices.push(this); }
  show() { this.emit("show"); }
}
require.cache[require.resolve("electron")] = {
  exports: { app: {}, Notification, shell: { openExternal: async url => { opened.push(url); } } },
};
const { offerUpdate, checkForDesktopUpdate, stableBundleVersion } = require("../dist/main/updates.js");
const { UiPreferences } = require("../dist/main/uiPreferences.js");
const release = version => ({
  version, tag: `v${version}`, notes: "Release notes",
  url: `https://github.com/OICWS/Coscribe/releases/tag/v${version}`,
});
const response = version => ({ enabled: true, update: release(version) });

test("disabled and pending disable never produce notices; same version is shown once across restarts", async ctx => {
  const root = mkdtempSync(join(tmpdir(), "coscribe-update-notice-"));
  ctx.after(() => rmSync(root, { recursive: true, force: true }));
  const file = join(root, "prefs.json");
  let enabled = false, notifications = true, reads = 0, shown = [];
  const deps = {
    enabled: () => enabled,
    notificationsEnabled: () => notifications,
    readStatus: async () => { reads++; return response("1.2.4"); },
    show: (item, didShow) => { shown.push(item.version); didShow(); },
  };
  await offerUpdate(new UiPreferences(file), deps);
  assert.equal(reads, 0);

  enabled = true;
  let finish;
  const pending = offerUpdate(new UiPreferences(file), {
    ...deps, readStatus: () => new Promise(resolve => { finish = resolve; }),
  });
  enabled = false;
  finish(response("1.2.4"));
  await pending;
  assert.deepEqual(shown, []);

  enabled = true;
  notifications = false;
  await offerUpdate(new UiPreferences(file), deps);
  assert.deepEqual(shown, []);

  notifications = true;
  await offerUpdate(new UiPreferences(file), deps);
  await offerUpdate(new UiPreferences(file), deps);
  assert.deepEqual(shown, ["1.2.4"]);
  await offerUpdate(new UiPreferences(file), { ...deps, readStatus: async () => response("1.2.5") });
  assert.deepEqual(shown, ["1.2.4", "1.2.5"]);
  await offerUpdate(new UiPreferences(file), deps);
  assert.deepEqual(shown, ["1.2.4", "1.2.5"]);
});

test("invalid URLs, missing or rejected metadata do not show a notice", async ctx => {
  const root = mkdtempSync(join(tmpdir(), "coscribe-update-invalid-"));
  ctx.after(() => rmSync(root, { recursive: true, force: true }));
  const prefs = new UiPreferences(join(root, "prefs.json"));
  let shown = 0;
  const deps = {
    enabled: () => true, notificationsEnabled: () => true,
    show: () => { shown++; },
  };
  await offerUpdate(prefs, { ...deps, readStatus: async () => ({ enabled: true, update: {
    ...release("1.2.4"), url: "https://example.invalid/",
  } }) });
  await offerUpdate(prefs, { ...deps, readStatus: async () => response("1.2.4-beta.1") });
  await offerUpdate(prefs, { ...deps, readStatus: async () => null });
  await offerUpdate(prefs, { ...deps, readStatus: async () => { throw Error("synthetic offline"); } });
  assert.equal(shown, 0);
  assert.equal(prefs.read("coscribe.updateNotifiedVersions"), null);
});

test("the actual native adapter stays silent, opens only the release link on click and respects settings", async ctx => {
  const root = mkdtempSync(join(tmpdir(), "coscribe-update-native-"));
  const original = process.env.COSCRIBE_APP_DATA_DIR;
  const originalFetch = global.fetch;
  ctx.after(() => {
    if (original === undefined) delete process.env.COSCRIBE_APP_DATA_DIR;
    else process.env.COSCRIBE_APP_DATA_DIR = original;
    global.fetch = originalFetch;
    rmSync(root, { recursive: true, force: true });
  });
  process.env.COSCRIBE_APP_DATA_DIR = root;
  const requests = [];
  global.fetch = async (url, options) => {
    requests.push([url, options]);
    return { ok: true, json: async () => response("1.2.4") };
  };
  const prefs = new UiPreferences(join(root, "prefs.json"));
  const env = join(root, ".env");
  writeFileSync(env, "COSCRIBE_UPDATE_CHECK=false\n");
  await checkForDesktopUpdate(12345, prefs);
  assert.equal(requests.length, 0);
  writeFileSync(env, "COSCRIBE_UPDATE_CHECK=true\nCOSCRIBE_NOTIFICATIONS=off\n");
  await checkForDesktopUpdate(12345, prefs);
  assert.equal(notices.length, 0);
  writeFileSync(env, "COSCRIBE_UPDATE_CHECK=true\n");
  await checkForDesktopUpdate(12345, prefs);
  assert.equal(requests.length, 2);
  assert.equal(requests[1][0], "http://127.0.0.1:12345/api/app-update");
  assert.ok(requests[1][1].signal instanceof AbortSignal);
  assert.equal(notices.length, 1);
  assert.equal(notices[0].options.silent, true);
  assert.deepEqual(opened, []);
  notices[0].emit("click");
  assert.deepEqual(opened, [release("1.2.4").url]);
  await checkForDesktopUpdate(12345, new UiPreferences(join(root, "prefs.json")));
  assert.equal(notices.length, 1);
});

test("fresh and valid config permit checks; damaged or ambiguous config does not", async ctx => {
  const root = mkdtempSync(join(tmpdir(), "coscribe-update-config-"));
  const original = process.env.COSCRIBE_APP_DATA_DIR, originalFetch = global.fetch;
  const { updateCheckEnabled } = require("../dist/main/sidecar.js");
  ctx.after(() => {
    if (original === undefined) delete process.env.COSCRIBE_APP_DATA_DIR;
    else process.env.COSCRIBE_APP_DATA_DIR = original;
    global.fetch = originalFetch;
    rmSync(root, { recursive: true, force: true });
  });
  process.env.COSCRIBE_APP_DATA_DIR = root;
  const path = join(root, ".env");
  const cases = [
    [null, true], ["", true], ["# comment\nOTHER='synthetic\nvalue'\n", true],
    ["COSCRIBE_UPDATE_CHECK=true\n", true], ["COSCRIBE_UPDATE_CHECK='true'\n", true],
    ["COSCRIBE_UPDATE_CHECK=false\n", false], ["COSCRIBE_UPDATE_CHECK=\n", false],
    ["COSCRIBE_UPDATE_CHECK\n", false], ["COSCRIBE_UPDATE_CHECK='true\n", false],
    ["COSCRIBE_UPDATE_CHECK=maybe\n", false],
    ["COSCRIBE_UPDATE_CHECK=false\nCOSCRIBE_UPDATE_CHECK=true\n", false],
    ["not an env assignment\n", false], ["OTHER='unterminated\n", false],
    [Buffer.from([0xff]), false], ["directory", false],
  ];
  const observed = [];
  for (const [contents] of cases) {
    rmSync(path, { recursive: true, force: true });
    if (contents === "directory") mkdirSync(path);
    else if (contents !== null) writeFileSync(path, contents);
    let requests = 0;
    global.fetch = async () => { requests++; return { ok: true, json: async () => ({ enabled: true, update: null }) }; };
    const enabled = updateCheckEnabled();
    await checkForDesktopUpdate(12345, new UiPreferences(join(root, "prefs.json")));
    observed.push([enabled, requests]);
  }
  assert.deepEqual(observed, cases.map(([, enabled]) => [enabled, Number(enabled)]));
  rmSync(path, { recursive: true, force: true });
  writeFileSync(path, "COSCRIBE_UPDATE_CHECK=true\n");
  const fs = require("node:fs");
  const originalRead = fs.readFileSync;
  const denied = ctx.mock.method(fs, "readFileSync", (file, ...args) => {
    if (file === path) throw Object.assign(Error("synthetic permission denied"), { code: "EACCES" });
    return originalRead(file, ...args);
  });
  try {
    assert.equal(updateCheckEnabled(), false);
  } finally {
    denied.mock.restore();
  }
  let finish;
  global.fetch = () => new Promise(resolve => { finish = resolve; });
  const count = notices.length;
  const pending = checkForDesktopUpdate(12345, new UiPreferences(join(root, "other.json")));
  rmSync(path);
  mkdirSync(path);
  finish({ ok: true, json: async () => response("1.2.7") });
  await pending;
  assert.equal(notices.length, count);
});

test("actual packaged manifest must explicitly identify a stable matching version", ctx => {
  const root = mkdtempSync(join(tmpdir(), "coscribe-update-identity-"));
  const { app } = require("electron");
  let version = "0.1.0";
  app.getAppPath = () => root;
  app.getVersion = () => version;
  const manifest = join(root, "package.json");
  ctx.after(() => {
    delete app.getAppPath;
    delete app.getVersion;
    rmSync(root, { recursive: true, force: true });
  });
  assert.equal(stableBundleVersion(), undefined);
  writeFileSync(manifest, JSON.stringify({ version }));
  assert.equal(stableBundleVersion(), undefined);
  writeFileSync(manifest, JSON.stringify({ version, coscribeUpdateChannel: "unknown" }));
  assert.equal(stableBundleVersion(), undefined);
  version = "1.2.4-beta.1";
  writeFileSync(manifest, JSON.stringify({ version, coscribeUpdateChannel: "stable" }));
  assert.equal(stableBundleVersion(), undefined);
  version = "1.2.3";
  writeFileSync(manifest, JSON.stringify({ version: "1.2.2", coscribeUpdateChannel: "stable" }));
  assert.equal(stableBundleVersion(), undefined);
  writeFileSync(manifest, JSON.stringify({ version, coscribeUpdateChannel: "stable" }));
  assert.equal(stableBundleVersion(), version);
});
