// Drive the compiled main-window entry point with synthetic Windows displays on every CI host.
const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const { mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { test } = require("node:test");

const primary = { x: 0, y: 0, width: 1920, height: 1032 };
const left = { x: -2560, y: -180, width: 2560, height: 1392 };
const custom = { x: -2300, y: -110, width: 1320, height: 744 };
let root, active, connected, scaleFactor, displayBounds;

class BrowserWindow extends EventEmitter {
  webContents = Object.assign(new EventEmitter(), { setWindowOpenHandler() {} });
  constructor(options) {
    super();
    this.options = options;
    const { x, y, width, height } = options;
    this.normal = { x, y, width, height };
    this.maximized = false;
  }
  loadFile() { return new Promise(() => {}); }
  getNormalBounds() { return this.normal; }
  getBounds() {
    if (this.minimized) return { x: -32000, y: -32000, width: 160, height: 28 };
    return this.maximized || this.fullscreen ? active : this.normal;
  }
  maximize() { this.maximized = true; this.emit("maximize"); }
  unmaximize() { this.maximized = false; this.emit("unmaximize"); }
  isMinimized() { return !!this.minimized; }
  restore() { this.minimized = false; }
  hide() { this.hidden = true; }
  show() { this.hidden = false; }
  focus() { this.focused = true; }
  close() { this.emit("close", { preventDefault: () => { this.prevented = true; } }); }
}

const cursor = () => ({ x: active.x + 10, y: active.y + 10 });
require.cache[require.resolve("electron")] = { exports: {
  app: { getPath(key) { assert.equal(key, "userData"); return root; }, getAppPath: () => root },
  BrowserWindow, nativeTheme: { shouldUseDarkColors: false },
  screen: {
    getCursorScreenPoint: cursor,
    getDisplayNearestPoint(point) {
      assert.deepEqual(point, cursor());
      return { workArea: active, scaleFactor, bounds: displayBounds ?? active };
    },
    getAllDisplays: () => connected.map(workArea => ({ workArea })),
  },
} };
const { createMainWindow, getMainWindow, markQuitting, showMainWindow } = require("../dist/main/mainWindow");

function profile(ctx) {
  scaleFactor = 1.5;
  displayBounds = undefined;
  root = mkdtempSync(join(tmpdir(), "coscribe-placement-"));
  process.env.COSCRIBE_APP_DATA_DIR = root;
  ctx.after(() => rmSync(root, { recursive: true, force: true }));
  return join(root, "main-window.json");
}

function open(area = left, displays = [primary, left], platform = "win32") {
  active = area;
  connected = displays;
  const original = Object.getOwnPropertyDescriptor(process, "platform");
  try {
    Object.defineProperty(process, "platform", { value: platform });
    return createMainWindow(0, "");
  } finally {
    Object.defineProperty(process, "platform", original);
  }
}

test("first launch centers on the cursor display in DIPs, including negative origins", ctx => {
  profile(ctx);
  const win = open();
  assert.deepEqual(win.normal, { x: -2304, y: -76, width: 2048, height: 1183 });
  assert.equal(win.maximized, false);
  assert.equal(win.options.minWidth, 960);
  assert.equal(win.options.minHeight, 620);
  const topTaskbar = { x: 48, y: 40, width: 3840, height: 2112 };
  assert.deepEqual(open(topTaskbar).normal, { x: 432, y: 198, width: 3072, height: 1795 });
});

test("the usable work area excludes bottom and left taskbars regardless of scale factor", ctx => {
  profile(ctx);
  const bottom = { x: 0, y: 0, width: 1920, height: 1040 };
  displayBounds = { ...bottom, height: 1080 };
  assert.deepEqual(open(bottom).normal, { x: 192, y: 78, width: 1536, height: 884 });
  const side = { x: 40, y: 0, width: 1600, height: 800 };
  displayBounds = { x: 0, y: 0, width: 1640, height: 800 };
  for (scaleFactor of [1, 1.5, 2]) {
    assert.deepEqual(open(side).normal, { x: 200, y: 60, width: 1280, height: 680 });
  }
});

test("minimums fit even on small work areas and never cover the taskbar", ctx => {
  profile(ctx);
  const tiny = { x: 0, y: 30, width: 800, height: 560 };
  const win = open(tiny);
  assert.deepEqual(win.normal, { x: 80, y: 72, width: 640, height: 476 });
  assert.equal(win.options.minWidth, 640);
  assert.equal(win.options.minHeight, 476);
  win.normal = custom;
  win.close();
  assert.deepEqual(open(tiny, [tiny]).normal, tiny);
  const laptop = { x: 0, y: 0, width: 1366, height: 720 };
  assert.deepEqual(open(laptop, [laptop]).normal,
    { x: 23, y: 0, width: 1320, height: 720 });
});

test("restore a valid placement on a monitor to the left or above the primary", ctx => {
  const file = profile(ctx);
  const side = { x: -1600, y: 40, width: 1600, height: 900 };
  const bounds = { x: -1530, y: 90, width: 1100, height: 680 };
  for (const maximized of [false, true]) {
    writeFileSync(file, JSON.stringify({ ...bounds, maximized }));
    const win = open(primary, [primary, side]);
    assert.deepEqual(win.normal, bounds);
    assert.equal(win.maximized, maximized);
  }
  const remaining = { x: 0, y: 0, width: 1280, height: 720 };
  const recovered = open(remaining, [remaining]);
  assert.equal(recovered.maximized, true);
  assert.deepEqual(recovered.normal, { x: 90, y: 20, width: 1100, height: 680 });
  const above = { x: 0, y: -1040, width: 1920, height: 1000 };
  const upper = { x: 120, y: -1000, width: 1400, height: 780 };
  writeFileSync(file, JSON.stringify({ ...upper, maximized: false }));
  assert.deepEqual(open(primary, [primary, above]).normal, upper);
});

test("the last normal bounds and maximize state survive exit, even when minimized", ctx => {
  const file = profile(ctx);
  const win = open();
  win.normal = { ...custom, unrelated: "do not save" };
  win.maximize();
  win.minimized = true;
  win.emit("unmaximize");
  win.close();
  assert.deepEqual(JSON.parse(readFileSync(file, "utf8")), { ...custom, maximized: true });
  const reopened = open(primary);
  assert.equal(reopened.maximized, true);
  assert.deepEqual(reopened.normal, custom);
  reopened.unmaximize();
  for (let x = 0; x < 15; x++) {
    reopened.normal = { x, y: 30, width: 1100 + x, height: 700 };
    reopened.emit("resize");
    reopened.emit("move");
  }
  reopened.normal = { x: 23, y: 48, width: 1122, height: 702 };
  reopened.fullscreen = true;
  reopened.emit("session-end");
  const normal = open(left);
  assert.deepEqual(normal.normal, reopened.normal);
  assert.equal(normal.maximized, false);
});

test("a transient invalid rectangle cannot replace the last usable placement", ctx => {
  const file = profile(ctx);
  const win = open();
  win.normal = custom;
  win.close();
  win.normal = { ...custom, height: 0 };
  win.close();
  assert.deepEqual(JSON.parse(readFileSync(file, "utf8")), { ...custom, maximized: false });
});

test("restore on the display with most overlap, or center on the active one after unplug", ctx => {
  const file = profile(ctx);
  const save = bounds => writeFileSync(file, JSON.stringify({ ...bounds, maximized: false }));
  save({ x: -255, y: -30, width: 1250, height: 740 });
  assert.deepEqual(open().normal, { x: 0, y: 0, width: 1250, height: 740 });
  save(custom);
  assert.deepEqual(open(primary, [primary]).normal, { x: 300, y: 144, width: 1320, height: 744 });
  save({ x: 1670, y: 680, width: 700, height: 500 });
  assert.deepEqual(open().normal, { x: 960, y: 412, width: 960, height: 620 });
  save({ x: 44, y: 55, width: 3000, height: 1600 });
  assert.deepEqual(open().normal, primary);
  const small = { x: 40, y: 20, width: 1200, height: 760 };
  save({ x: 1000, y: -50, width: 1500, height: 900 });
  assert.deepEqual(open(small, [small]).normal, small);
});

test("invalid data and failed writes cannot block opening or closing", ctx => {
  const file = profile(ctx);
  const valid = { ...custom, maximized: true };
  for (const contents of ["{", "null", "[]", "{}", JSON.stringify(valid).replace("1320", "1e999"), ...[
    { x: "12" }, { y: null }, { width: 0 }, { height: -1 }, { x: 1.5 },
    { width: Number.MAX_VALUE }, { maximized: "true" },
  ].map(patch => JSON.stringify({ ...valid, ...patch }))]) {
    writeFileSync(file, contents);
    const win = open();
    assert.equal(win.normal.width, 2048);
    assert.equal(win.maximized, false);
  }
  rmSync(file);
  mkdirSync(file);
  const sentinel = join(root, "neighbor.txt");
  writeFileSync(sentinel, "unchanged");
  const win = open();
  win.close();
  assert.equal(win.hidden, true);
  assert.equal(readFileSync(sentinel, "utf8"), "unchanged");
  assert.deepEqual(readdirSync(root).sort(), ["main-window.json", "neighbor.txt"]);
});

test("tray and second instance show the live window without applying startup bounds", ctx => {
  profile(ctx);
  const win = open();
  win.normal = custom;
  win.close();
  assert.equal(win.hidden, true);
  assert.equal(win.prevented, true);
  win.minimized = true;
  showMainWindow();
  assert.equal(getMainWindow(), win);
  assert.equal(win.minimized, false);
  assert.equal(win.hidden, false);
  assert.equal(win.focused, true);
  win.normal = { x: 50, y: 50, width: 1000, height: 640 };
  showMainWindow();
  assert.deepEqual(win.normal, { x: 50, y: 50, width: 1000, height: 640 });
});

test("other platforms keep their existing sizing without saving Windows state", ctx => {
  const file = profile(ctx);
  for (const platform of ["linux", "darwin"]) {
    const win = open(left, [], platform);
    assert.deepEqual(win.normal, { x: undefined, y: undefined, width: 1280, height: 860 });
    win.close();
  }
  assert.throws(() => readFileSync(file), { code: "ENOENT" });
});

test("tray Quit saves placement and allows a real close", ctx => {
  const file = profile(ctx);
  const win = open();
  markQuitting();
  win.close();
  assert.ok(!win.prevented && !win.hidden);
  assert.deepEqual(JSON.parse(readFileSync(file, "utf8")), { ...win.normal, maximized: false });
});
