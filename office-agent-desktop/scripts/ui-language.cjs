const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const { mkdtempSync, rmSync, writeFileSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { test } = require("node:test");

test("the saved app language and live changes reach native UI through the preload", async (ctx) => {
  const root = mkdtempSync(join(tmpdir(), "coscribe-language-"));
  ctx.after(() => rmSync(root, { recursive: true, force: true }));
  process.env.COSCRIBE_APP_DATA_DIR = root;
  const app = Object.assign(new EventEmitter(), { getPath: () => root, getAppPath: () => root });
  const ipcMain = new EventEmitter();
  const handlers = new Map();
  ipcMain.handle = (channel, handler) => handlers.set(channel, handler);
  let bridge, appMenu, trayMenu, popup, confirmation, error;
  class BrowserWindow extends EventEmitter {
    static fromWebContents = () => win;
    webContents = Object.assign(new EventEmitter(), { mainFrame: {}, getZoomFactor: () => 1, setWindowOpenHandler() {} });
    loadFile() { return Promise.reject(new Error("missing splash")); }
    isDestroyed() { return false; }
  }
  const win = new BrowserWindow();
  const event = { sender: win.webContents, senderFrame: win.webContents.mainFrame };
  require.cache[require.resolve("electron")] = { exports: {
    app, ipcMain, BrowserWindow, nativeTheme: { shouldUseDarkColors: false },
    screen: {
      getCursorScreenPoint: () => ({ x: 0, y: 0 }),
      getDisplayNearestPoint: () => ({ workArea: { x: 0, y: 0, width: 1920, height: 1040 } }),
    },
    contextBridge: { exposeInMainWorld(name, api) { if (name === "coscribeDesktop") bridge = api; } },
    ipcRenderer: { send(channel, value) { ipcMain.emit(channel, event, value); } },
    Menu: {
      buildFromTemplate(items) { return { items, popup() { popup = items; } }; },
      setApplicationMenu(menu) { appMenu = menu.items; },
    },
    nativeImage: { createFromPath: () => ({ isEmpty: () => false }) },
    Tray: class extends EventEmitter {
      setToolTip() {}
      setContextMenu(menu) { trayMenu = menu.items; }
    },
    dialog: {
      showMessageBox(_win, options) { confirmation = options; return { response: 1 }; },
      showErrorBox(...args) { error = args; },
    },
  } };
  require("../dist/preload");
  const { savedUiLanguage } = require("../dist/main/sidecar");
  const { registerUiLanguageHandler, registerWindowChromeHandlers } = require("../dist/main/windowChrome");
  const { createTray } = require("../dist/main/tray");
  const { createMainWindow } = require("../dist/main/mainWindow");
  const { registerBrowserPanelHandlers } = require("../dist/main/browserPanel");

  assert.equal(savedUiLanguage(), "en");
  const save = value => writeFileSync(join(root, ".env"), `COSCRIBE_UI_LANGUAGE='${value}'\n`);
  save("fr");
  assert.equal(savedUiLanguage(), "en");
  save("zh-CN");
  registerWindowChromeHandlers();
  let clicks = 0;
  const refreshTray = createTray(root, () => clicks++, () => {});
  registerUiLanguageHandler(win, refreshTray);
  registerBrowserPanelHandlers(win);
  assert.deepEqual(appMenu.map(item => item.label), ["文件", "编辑", "视图", "前往", "帮助"]);
  const fileLabel = key => appMenu[0].submenu.find(item => item.accelerator === key)?.label;
  assert.equal(appMenu[0].submenu[0].accelerator, "Ctrl+N");
  assert.equal(appMenu[0].submenu[0].label, "新建对话");
  assert.equal(fileLabel("Ctrl+Shift+O"), "选择工作区…");
  assert.equal(fileLabel("Ctrl+W"), "关闭对话");
  assert.equal(appMenu[1].submenu[0].label, "撤销");
  assert.equal(appMenu[2].submenu[0].label, "重新加载");
  assert.equal(appMenu[2].submenu[0].role, "reload");
  assert.equal(trayMenu[0].label, "打开 Coscribe");
  createMainWindow(0, "");
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(error, ["Coscribe 无法启动", "请退出 Coscribe 后重新打开。"]);

  const original = appMenu;
  bridge.setUiLanguage("zh-CN");
  bridge.setUiLanguage("fr");
  bridge.setUiLanguage(null);
  ipcMain.emit("window:set-ui-language", { ...event, sender: {} }, "en");
  ipcMain.emit("window:set-ui-language", { ...event, senderFrame: {} }, "en");
  assert.equal(appMenu, original);
  assert.equal(trayMenu[1].label, "退出");
  bridge.browserPanelShowMenu(20, 40);
  assert.equal(popup[0].label, "保存截图…");
  assert.equal(popup[1].label, "让 AI 用电脑版布局浏览此网站");
  assert.equal(popup.at(-1).label, "清除浏览数据…");
  const clear = () => handlers.get("browser-panel:clear-data")(event);
  assert.equal(await clear(), false);
  assert.deepEqual(confirmation.buttons, ["清除", "取消"]);
  assert.equal(confirmation.defaultId, 1);
  assert.equal(confirmation.cancelId, 1);
  assert.match(confirmation.detail, /内置浏览器.*重新登录/);
  assert.match(confirmation.detail, /你自己的浏览器不受影响/);

  bridge.setUiLanguage("en");
  assert.equal(appMenu[0].label, "File");
  assert.equal(appMenu[0].submenu[0].label, "New Session");
  assert.equal(fileLabel("Ctrl+Shift+O"), "Choose Environment…");
  assert.equal(trayMenu[0].label, "Open Coscribe");
  trayMenu[0].click();
  assert.equal(clicks, 1);
  bridge.browserPanelShowMenu(20, 40);
  assert.equal(popup[0].label, "Save screenshot…");
  assert.equal(await clear(), false);
  assert.deepEqual(confirmation.buttons, ["Clear", "Cancel"]);
  bridge.setUiLanguage("zh-CN");
  assert.equal(appMenu[0].label, "文件");
  assert.equal(trayMenu[1].label, "退出");
});
