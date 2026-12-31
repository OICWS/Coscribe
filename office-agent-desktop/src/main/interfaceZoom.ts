import { app, BrowserWindow, ipcMain } from "electron";
import { readFileSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { refreshBrowserPanelBounds } from "./browserPanel";

// One value for the main window and its detached panels. A Browser tab
// has its own WebContents, storage partition and zoom controls.
const hosts = new Set<BrowserWindow>();
let factor = 1;
let pending: NodeJS.Timeout | undefined;
const path = () => join(app.getPath("userData"), "interface-zoom.json");

/** Start a new window at the saved size before its first React render. */
export function interfaceZoomFactor(): number {
  return factor;
}

function restore(): number {
  try {
    const saved: unknown = JSON.parse(readFileSync(path(), "utf8"));
    if (typeof saved === "number" && saved >= 0.5 && saved <= 2) return saved;
  } catch {
    // New profile or an unreadable preference.
  }
  return 1;
}

function save(): void {
  if (!pending) return;
  clearTimeout(pending);
  pending = undefined;
  try {
    const file = path();
    writeFileSync(file + ".tmp", JSON.stringify(factor));
    renameSync(file + ".tmp", file);
  } catch {
    // A read-only profile can still zoom for this session.
  }
}

/** Match Electron's half-level increments (100%, 91%, 83%, 76%).
 * Keep the unrounded factor so reversing a step returns to the same size. */
function nextFactor(request: unknown): number | undefined {
  if (typeof request === "number" && Number.isFinite(request) && request >= 50 && request <= 200) {
    return request / 100;
  }
  if (request !== "in" && request !== "out") return;
  const next = factor * Math.pow(1.2, request === "in" ? 0.5 : -0.5);
  if ((factor < 1 && next >= 0.995) || (factor > 1 && next <= 1.005)) return 1;
  return Math.min(2, Math.max(0.5, next));
}

export function registerInterfaceZoom(onResize: (win: BrowserWindow) => void): void {
  factor = restore();
  app.on("before-quit", save);
  ipcMain.on("window:interface-zoom", (event, request: unknown) => {
    const win = BrowserWindow.fromWebContents(event.sender);
    if (!win || event.sender !== win.webContents || event.senderFrame !== event.sender.mainFrame) return;
    if (request === "sync") {
      if (!hosts.has(win)) {
        hosts.add(win);
        win.once("closed", () => hosts.delete(win));
      }
      apply(win, false, onResize);
      refreshBrowserPanelBounds();
    } else if (hosts.has(win)) {
      changeInterfaceZoom(win, request, onResize);
    }
  });
}

function apply(win: BrowserWindow, notify: boolean, onResize: (win: BrowserWindow) => void): void {
  win.webContents.setZoomFactor(factor);
  onResize(win);
  win.webContents.send("window:interface-zoom-changed", { percent: Math.round(factor * 100), notify });
}

export function changeInterfaceZoom(source: BrowserWindow, request: unknown, onResize: (win: BrowserWindow) => void): void {
  if (!hosts.has(source)) return;
  const next = nextFactor(request);
  if (next === undefined) return;
  if (next !== factor) {
    factor = next;
    clearTimeout(pending);
    pending = setTimeout(save, 300);
  }
  for (const win of hosts) {
    if (!win.isDestroyed()) apply(win, win === source, onResize);
  }
  refreshBrowserPanelBounds();
}
