/**
 * App entry/lifecycle -- ported from office-agent-desktop's (Tauri)
 * src-tauri/src/lib.rs's `run()`. See that file's own module docs for
 * the full design rationale this mirrors; comments here focus on what's
 * different in the Electron port, not restating identical reasoning.
 */

import { randomBytes } from "node:crypto";
import { app, BrowserWindow, ipcMain, type IpcMainEvent } from "electron";
import { join } from "node:path";
import { UiPreferences } from "./uiPreferences";
import { checkForDesktopUpdate, stableBundleVersion } from "./updates";
import { freePort, keepElectronDataWithAppData } from "./paths";
import { startSidecar, killSidecar } from "./sidecar";
import { watchBackgroundEvents } from "./backgroundEvents";
import { createMainWindow, getMainWindow, showMainWindow, preloadPath, iconsDirFromApp, markQuitting } from "./mainWindow";
import { createTray } from "./tray";
import { registerDialogHandlers } from "./dialog";
import { registerDocPdfHandlers } from "./docPdf";
import { registerUiLanguageHandler, registerWindowChromeHandlers } from "./windowChrome";
import { registerBrowserPanelHandlers, destroyBrowserPanel } from "./browserPanel";
import { startBrowserAgent } from "./browserAgent";
import { registerBrowserPermissionHandlers } from "./browserPermissions";
import { registerPanelWindowHandlers } from "./panelWindows";
import { registerSessionActivityHandlers } from "./sessionActivity";
import { registerStartUpReportHandlers } from "./startUpReportWindow";

// MUST run before anything else touches the window: a second launch
// fires the 'second-instance' handler below in the ALREADY-running
// instance instead, and this process exits before it can spawn a
// duplicate sidecar -- same ordering requirement Tauri's own
// single-instance plugin docs call out.
keepElectronDataWithAppData();
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    showMainWindow();
  });

  const packagedUpdates = app.isPackaged && process.platform === "win32";
  const stableVersion = packagedUpdates ? stableBundleVersion() : undefined;

  // The server takes seconds to answer and needs nothing from Electron, so it starts now and
  // runs alongside Electron's own initialization instead of after it.
  const sidecarStarted = (async () => {
    const port = await freePort();
    const browserHostToken = randomBytes(32).toString("hex");
    startSidecar(port, browserHostToken, packagedUpdates, stableVersion);
    return { port, browserHostToken };
  })();

  app.whenReady().then(async () => {
    const { port, browserHostToken } = await sidecarStarted;
    void watchBackgroundEvents(port, (threadId) => {
      showMainWindow();
      void getMainWindow()
        ?.loadURL(`http://127.0.0.1:${port}/?thread=${encodeURIComponent(threadId)}`)
        .catch(() => undefined);
    });

    const prefs = new UiPreferences(join(app.getPath("userData"), "ui-preferences.json"));
    const allowed = (event: IpcMainEvent) =>
      event.senderFrame === event.sender.mainFrame &&
      event.senderFrame?.url.startsWith(`http://127.0.0.1:${port}/`) &&
      BrowserWindow.fromWebContents(event.sender) !== null;
    ipcMain.on("ui-preference:read", (event, key: unknown) => {
      event.returnValue = allowed(event) ? prefs.read(key) : undefined;
    });
    ipcMain.on("ui-preference:write", (event, key: unknown, value: unknown) => {
      event.returnValue = allowed(event) ? prefs.write(key, value) : false;
    });
    ipcMain.on("ui-preference:pin", (event, id: unknown, pinned: unknown) => {
      event.returnValue = allowed(event) ? prefs.setPin(id, pinned) : undefined;
    });
    registerWindowChromeHandlers();
    registerSessionActivityHandlers();
    const win = createMainWindow(port, preloadPath());
    registerStartUpReportHandlers(win, preloadPath());
    if (stableVersion) {
      const check = () => {
        if (win.isDestroyed() || !win.webContents.getURL().startsWith(`http://127.0.0.1:${port}/`)) return;
        win.webContents.off("did-finish-load", check);
        void checkForDesktopUpdate(port, prefs);
      };
      win.webContents.on("did-finish-load", check);
      check();
    }
    registerDialogHandlers(win);
    registerDocPdfHandlers();
    registerBrowserPanelHandlers(win);
    registerBrowserPermissionHandlers(win);
    registerPanelWindowHandlers(win, preloadPath());
    startBrowserAgent(port, browserHostToken, () => (win.isDestroyed() ? BrowserWindow.getAllWindows()[0] : win));
    const refreshTray = createTray(iconsDirFromApp(), showMainWindow, () => {
      markQuitting();
      app.quit();
    });
    registerUiLanguageHandler(win, refreshTray);
  });

  app.on("before-quit", () => {
    killSidecar();
    // Explicit teardown, not assumed to happen automatically as part of
    // the window closing -- see destroyBrowserPanel's own comment for
    // why this migration exists to specifically not trust that.
    destroyBrowserPanel();
  });

  // macOS-only by convention (Cmd+Q / dock quit) -- left in place rather
  // than stripped out, same "documentation, not an active target" stance
  // office-agent-desktop's own README takes on its existing macOS code
  // paths; this project's actual target is Windows only.
  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") app.quit();
  });
}
