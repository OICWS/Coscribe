/**
 * What the person can do when Coscribe doesn't open: read the start-up report in a small window of
 * its own, then save it. The window is separate because the button that opens it stands on two pages,
 * the splash page and the server's recovery page.
 */

import { writeFile } from "node:fs/promises";
import { join } from "node:path";
import { BrowserWindow, app, dialog, ipcMain, type IpcMainEvent, type IpcMainInvokeEvent } from "electron";
import { appDataSubpath, splashPagePath } from "./paths";
import { sidecarEnd } from "./sidecar";
import { serverNames, startUpReport, type StartUp } from "./startUpReport";
import { t } from "./uiLanguage";

// preload/index.ts repeats these names; it can't import a local file.
const LABEL_CHANNEL = "start-up-report:label";
const OPEN_CHANNEL = "start-up-report:open";
const READ_CHANNEL = "start-up-report:read";
const SAVE_CHANNEL = "start-up-report:save";

let failure: StartUp["result"] | undefined;
let shown: { win: BrowserWindow; file: Buffer } | undefined;

/** Undefined once the app itself is open: the server makes the report then. */
export function setStartUpFailure(result: StartUp["result"] | undefined): void {
  failure = result;
}

function isFrom(event: IpcMainEvent | IpcMainInvokeEvent, win: BrowserWindow | undefined): boolean {
  return win !== undefined && !win.isDestroyed() && event.sender === win.webContents &&
    event.senderFrame === win.webContents.mainFrame;
}

function open(main: BrowserWindow, preload: string): void {
  if (failure === undefined) return;
  if (shown && !shown.win.isDestroyed()) {
    shown.win.focus();
    return;
  }
  const file = startUpReport({ result: failure, ...sidecarEnd() }, app.getVersion(), appDataSubpath("logs"), serverNames());
  const win = new BrowserWindow({
    parent: main,
    modal: true,
    title: t("reportTitle"),
    width: 620,
    height: 640,
    minWidth: 420,
    minHeight: 420,
    minimizable: false,
    webPreferences: { preload, contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  win.removeMenu();
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  win.webContents.on("will-navigate", (event) => event.preventDefault());
  win.on("closed", () => {
    if (shown?.win === win) shown = undefined;
  });
  shown = { win, file };
  void win.loadFile(join(splashPagePath(), "..", "report.html"));
}

async function save(win: BrowserWindow, file: Buffer): Promise<"saved" | "cancelled" | "failed"> {
  const made = new Date().toISOString().slice(0, 16).replace(/\D/g, "");
  const { canceled, filePath } = await dialog.showSaveDialog(win, {
    title: t("saveAs"),
    defaultPath: join(app.getPath("downloads"), `coscribe-problem-report-${made}.json`),
    filters: [{ name: "JSON", extensions: ["json"] }],
  });
  if (canceled || !filePath) return "cancelled";
  try {
    await writeFile(filePath, file);
    return "saved";
  } catch {
    return "failed";
  }
}

export function registerStartUpReportHandlers(main: BrowserWindow, preload: string): void {
  ipcMain.handle(LABEL_CHANNEL, (event) => (isFrom(event, main) && failure !== undefined ? t("reportOpen") : null));
  ipcMain.on(OPEN_CHANNEL, (event) => {
    if (isFrom(event, main)) open(main, preload);
  });
  ipcMain.handle(READ_CHANNEL, (event) => {
    if (!shown || !isFrom(event, shown.win)) return null;
    return {
      file: shown.file.toString("utf8"),
      title: t("reportTitle"),
      info: t("reportInfo"),
      whole: t("reportWhole"),
      save: t("reportSave"),
      close: t("reportClose"),
      saved: t("reportSaved"),
      failed: t("reportNotSaved"),
    };
  });
  ipcMain.handle(SAVE_CHANNEL, (event) => {
    if (!shown || !isFrom(event, shown.win)) return "failed";
    return save(shown.win, shown.file);
  });
}
