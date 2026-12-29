/**
 * The main window draws its own top bar: the OS title bar and menu bar
 * are hidden, Windows keeps drawing minimize/maximize/close, and the
 * page's top row is the drag area. The application menu still exists --
 * its shortcuts keep working -- and the page opens it from its "☰"
 * button.
 */

import { BrowserWindow, Menu, ipcMain, nativeTheme, shell, type BrowserWindowConstructorOptions } from "electron";
import { changeInterfaceZoom, registerInterfaceZoom } from "./interfaceZoom";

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
      label: "File",
      submenu: [
        { label: "New Session", accelerator: "Ctrl+N", click: pageCommand("new-session") },
        { type: "separator" },
        { label: "Open File…", click: pageCommand("open-file") },
        { label: "Choose Environment…", accelerator: "Ctrl+Shift+O", click: pageCommand("open-folder") },
        { type: "separator" },
        { label: "Settings…", accelerator: "Ctrl+,", click: pageCommand("settings") },
        { type: "separator" },
        { label: "Close Session", accelerator: "Ctrl+W", click: pageCommand("close-session") },
        { role: "quit", label: "Exit" },
      ],
    },
    {
      label: "Edit",
      submenu: [
        { role: "undo" },
        { role: "redo" },
        { type: "separator" },
        { role: "cut" },
        { role: "copy" },
        { role: "paste" },
        { role: "delete" },
        { role: "selectAll" },
        { type: "separator" },
        { label: "Find…", accelerator: "Ctrl+F", click: pageCommand("find") },
        { label: "Find Next", accelerator: "F3", click: pageCommand("find-next") },
        { label: "Find Previous", accelerator: "Shift+F3", click: pageCommand("find-previous") },
      ],
    },
    {
      label: "View",
      submenu: [
        { role: "reload" },
        { role: "forceReload" },
        { role: "toggleDevTools" },
        { type: "separator" },
        { label: "Actual Size", accelerator: "Ctrl+0", click: zoomCommand(100) },
        { label: "Zoom In", accelerator: "Ctrl+Plus", click: zoomCommand("in") },
        { label: "Zoom Out", accelerator: "Ctrl+-", click: zoomCommand("out") },
        { type: "separator" },
        { role: "togglefullscreen" },
      ],
    },
    {
      label: "Go",
      submenu: [
        {
          label: "Back",
          accelerator: "Alt+Left",
          click: (_item, win) => goBy(win as BrowserWindow | undefined, -1),
        },
        {
          label: "Forward",
          accelerator: "Alt+Right",
          click: (_item, win) => goBy(win as BrowserWindow | undefined, 1),
        },
      ],
    },
    {
      role: "help",
      submenu: [
        {
          label: "Keyboard Shortcuts",
          accelerator: "Ctrl+/",
          click: (_item, win) => (win as BrowserWindow | undefined)?.webContents.send(SHOW_SHORTCUTS_CHANNEL),
        },
        { type: "separator" },
        {
          label: "Coscribe on GitHub",
          click: () => void shell.openExternal("https://github.com/OICWS/coscribe"),
        },
      ],
    },
  ]);
}

function isColor(value: unknown): value is string {
  return typeof value === "string" && /^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$/.test(value);
}

export function registerWindowChromeHandlers(): void {
  registerInterfaceZoom(applyOverlay);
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
