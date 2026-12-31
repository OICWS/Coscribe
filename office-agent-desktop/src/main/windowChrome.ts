/**
 * The main window draws its own top bar: the OS title bar and menu bar
 * are hidden, Windows keeps drawing minimize/maximize/close, and the
 * page's top row is the drag area. The application menu still exists --
 * its shortcuts keep working -- and the page opens it from its "☰"
 * button.
 */

import { BrowserWindow, Menu, ipcMain, nativeTheme, shell, type BrowserWindowConstructorOptions } from "electron";
import { changeInterfaceZoom, registerInterfaceZoom } from "./interfaceZoom";
import { savedUiLanguage } from "./sidecar";
import { setUiLanguage, t } from "./uiLanguage";

/** Matches the frontend's title bar (h-10) so the OS buttons sit centered in it. */
export const TITLE_BAR_HEIGHT = 40;

const SHOW_APP_MENU_CHANNEL = "window:show-app-menu";
const SET_TITLE_BAR_COLORS_CHANNEL = "window:set-title-bar-colors";
const SHOW_SHORTCUTS_CHANNEL = "app:show-shortcuts";
const SET_THEME_SOURCE_CHANNEL = "window:set-theme-source";
const SET_TITLE_BAR_HEIGHT_CHANNEL = "window:set-title-bar-height";

// What the page does for a menu item: the page owns conversations,
// Settings and the composer, so the menu only names the command. Sent as
// a page event with a user gesture rather than over IPC: Chromium opens a
// file chooser only in response to one, and Open File needs it to.
type MenuCommand =
  | "new-session"
  | "open-file"
  | "open-folder"
  | "settings"
  | "close-session"
  | "find"
  | "find-next"
  | "find-previous";

function pageCommand(command: MenuCommand) {
  return (_item: unknown, win: unknown) => {
    const detail = JSON.stringify(command);
    void (win as BrowserWindow | undefined)?.webContents.executeJavaScript(
      `window.dispatchEvent(new CustomEvent("coscribe:menu-command", { detail: ${detail} }))`,
      true,
    );
  };
}

interface TitleBarColors {
  color: string;
  symbolColor: string;
}

// The frontend's --bg and --fg tokens, used until the page reports the
// theme it actually rendered.
function defaultColors(): TitleBarColors {
  return nativeTheme.shouldUseDarkColors
    ? { color: "#232120", symbolColor: "#f7f5f3" }
    : { color: "#fcfcfb", symbolColor: "#201e1d" };
}

// A panel's own window has the panel's header as its top row, so its
// OS buttons are centred on that header instead of the main title bar.
const overlayHeights = new WeakMap<BrowserWindow, number>();
const overlayColors = new WeakMap<BrowserWindow, TitleBarColors>();

export function titleBarWindowOptions(height = TITLE_BAR_HEIGHT): BrowserWindowConstructorOptions {
  const colors = defaultColors();
  return {
    titleBarStyle: "hidden",
    backgroundColor: colors.color,
    autoHideMenuBar: true,
    titleBarOverlay: { ...colors, height },
  };
}

function applyOverlay(win: BrowserWindow): void {
  const colors = overlayColors.get(win) ?? defaultColors();
  const height = Math.round((overlayHeights.get(win) ?? TITLE_BAR_HEIGHT) * win.webContents.getZoomFactor());
  win.setTitleBarOverlay({ ...colors, height });
}

function zoomCommand(request: "in" | "out" | 100) {
  return (_item: unknown, win: unknown) => {
    if (win instanceof BrowserWindow) changeInterfaceZoom(win, request, applyOverlay);
  };
}

function goBy(win: BrowserWindow | undefined, offset: 1 | -1): void {
  const history = win?.webContents.navigationHistory;
  if (!history) return;
  if (offset < 0 && history.canGoBack()) history.goBack();
  if (offset > 0 && history.canGoForward()) history.goForward();
}

function buildAppMenu(): Menu {
  return Menu.buildFromTemplate([
    {
      label: t("file"),
      submenu: [
        { label: t("newSession"), accelerator: "Ctrl+N", click: pageCommand("new-session") },
        { type: "separator" },
        { label: t("openFile"), click: pageCommand("open-file") },
        { label: t("environment"), accelerator: "Ctrl+Shift+O", click: pageCommand("open-folder") },
        { type: "separator" },
        { label: t("settings"), accelerator: "Ctrl+,", click: pageCommand("settings") },
        { type: "separator" },
        { label: t("closeSession"), accelerator: "Ctrl+W", click: pageCommand("close-session") },
        { role: "quit", label: t("exit") },
      ],
    },
    {
      label: t("edit"),
      submenu: [
        { role: "undo", label: t("undo") },
        { role: "redo", label: t("redo") },
        { type: "separator" },
        { role: "cut", label: t("cut") },
        { role: "copy", label: t("copy") },
        { role: "paste", label: t("paste") },
        { role: "delete", label: t("delete") },
        { role: "selectAll", label: t("selectAll") },
        { type: "separator" },
        { label: t("find"), accelerator: "Ctrl+F", click: pageCommand("find") },
        { label: t("findNext"), accelerator: "F3", click: pageCommand("find-next") },
        { label: t("findPrevious"), accelerator: "Shift+F3", click: pageCommand("find-previous") },
      ],
    },
    // Electron's implicit View submenu follows its own locale, even after an app language switch.
    {
      role: "viewMenu",
      label: t("view"),
      submenu: [
        { role: "reload", label: t("reload") },
        { role: "forceReload", label: t("forceReload") },
        { role: "toggleDevTools", label: t("toggleDevTools") },
        { type: "separator" },
        { accelerator: "Ctrl+0", click: zoomCommand(100), label: t("resetZoom") },
        { accelerator: "Ctrl+Plus", click: zoomCommand("in"), label: t("zoomIn") },
        { accelerator: "Ctrl+-", click: zoomCommand("out"), label: t("zoomOut") },
        { type: "separator" },
        { role: "togglefullscreen", label: t("toggleFullScreen") },
      ],
    },
    {
      label: t("go"),
      submenu: [
        {
          label: t("back"),
          accelerator: "Alt+Left",
          click: (_item, win) => goBy(win as BrowserWindow | undefined, -1),
        },
        {
          label: t("forward"),
          accelerator: "Alt+Right",
          click: (_item, win) => goBy(win as BrowserWindow | undefined, 1),
        },
      ],
    },
    {
      role: "help",
      label: t("help"),
      submenu: [
        {
          label: t("shortcuts"),
          accelerator: "Ctrl+/",
          click: (_item, win) => (win as BrowserWindow | undefined)?.webContents.send(SHOW_SHORTCUTS_CHANNEL),
        },
        { type: "separator" },
        {
          label: t("github"),
          click: () => void shell.openExternal("https://github.com/OICWS/coscribe"),
        },
      ],
    },
  ]);
}

function isColor(value: unknown): value is string {
  return typeof value === "string" && /^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$/.test(value);
}

export function registerUiLanguageHandler(win: BrowserWindow, refreshTray: () => void): void {
  ipcMain.on("window:set-ui-language", (event, value: unknown) => {
    // Detached panels share the preload but only the main window owns Settings.
    if (win.isDestroyed() || event.sender !== win.webContents || event.senderFrame !== win.webContents.mainFrame) return;
    if (!setUiLanguage(value)) return;
    Menu.setApplicationMenu(buildAppMenu());
    refreshTray();
  });
}

export function registerWindowChromeHandlers(): void {
  registerInterfaceZoom(applyOverlay);
  setUiLanguage(savedUiLanguage());
  Menu.setApplicationMenu(buildAppMenu());

  ipcMain.on(SHOW_APP_MENU_CHANNEL, (event, position: { x: number; y: number }) => {
    const win = BrowserWindow.fromWebContents(event.sender);
    if (!win) return;
    const zoom = win.webContents.getZoomFactor();
    Menu.getApplicationMenu()?.popup({
      window: win,
      x: Math.round((Number(position?.x) || 0) * zoom),
      y: Math.round((Number(position?.y) || 0) * zoom),
    });
  });

  // The page's theme choice, so native menus and dialogs match it.
  ipcMain.on(SET_THEME_SOURCE_CHANNEL, (_event, theme: unknown) => {
    if (theme === "system" || theme === "light" || theme === "dark") nativeTheme.themeSource = theme;
  });

  ipcMain.on(SET_TITLE_BAR_COLORS_CHANNEL, (event, colors: TitleBarColors) => {
    const win = BrowserWindow.fromWebContents(event.sender);
    if (!win) return;
    if (!isColor(colors?.color) || !isColor(colors?.symbolColor)) return;
    win.setBackgroundColor(colors.color);
    overlayColors.set(win, { color: colors.color, symbolColor: colors.symbolColor });
    applyOverlay(win);
  });

  ipcMain.on(SET_TITLE_BAR_HEIGHT_CHANNEL, (event, height: unknown) => {
    const win = BrowserWindow.fromWebContents(event.sender);
    const value = Math.round(Number(height));
    if (!win || !Number.isFinite(value)) return;
    overlayHeights.set(win, Math.max(32, Math.min(72, value)));
    applyOverlay(win);
  });
}
