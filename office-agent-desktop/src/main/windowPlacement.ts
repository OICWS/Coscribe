import { app, screen, type BrowserWindow, type Rectangle } from "electron";
import { readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";

type Placement = Rectangle & { maximized: boolean };

function placementPath(): string {
  return join(app.getPath("userData"), "main-window.json");
}

function validBounds({ x, y, width, height }: Rectangle): boolean {
  return [x, y, width, height].every(Number.isSafeInteger) && width > 0 && height > 0;
}

function readPlacement(): Placement | undefined {
  try {
    const saved: Placement = JSON.parse(readFileSync(placementPath(), "utf8"));
    if (typeof saved?.maximized === "boolean" && validBounds(saved)) return saved;
  } catch {
    // First launch, or an unreadable profile, still opens a usable window.
  }
}

function overlap(a: Rectangle, b: Rectangle): number {
  const w = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x);
  const h = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y);
  return Math.max(0, w) * Math.max(0, h);
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function windowsPlacement() {
  const saved = readPlacement();
  // The cursor, work areas and BrowserWindow's outer bounds are all in DIPs.
  let area = screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea;
  let largestOverlap = 0;
  if (saved) {
    for (const { workArea } of screen.getAllDisplays()) {
      const visible = overlap(saved, workArea);
      if (visible > largestOverlap) {
        largestOverlap = visible;
        area = workArea;
      }
    }
  }
  const initialWidth = Math.round(area.width * 0.8);
  const initialHeight = Math.round(area.height * 0.85);
  // A small work area must accommodate the initial size as well as the taskbar.
  const minWidth = Math.min(960, initialWidth);
  const minHeight = Math.min(620, initialHeight);
  const width = clamp(saved?.width ?? initialWidth, minWidth, area.width);
  const height = clamp(saved?.height ?? initialHeight, minHeight, area.height);
  // An unplugged monitor leaves a useful size but no usable origin.
  const position = largestOverlap > 0 ? saved : undefined;
  const x = position ? clamp(position.x, area.x, area.x + area.width - width) : area.x + Math.floor((area.width - width) / 2);
  const y = position ? clamp(position.y, area.y, area.y + area.height - height) : area.y + Math.floor((area.height - height) / 2);
  return { bounds: { x, y, width, height, minWidth, minHeight }, maximized: saved?.maximized ?? false };
}

export function rememberWindowsPlacement(win: BrowserWindow, maximized: boolean): void {
  // Minimizing a maximized window must not change how it will reopen.
  win.on("maximize", () => { maximized = true; });
  win.on("unmaximize", () => { if (!win.isMinimized()) maximized = false; });
  const save = () => {
    try {
      const { x, y, width, height } = win.getNormalBounds();
      const placement = { x, y, width, height, maximized };
      if (!validBounds(placement)) return;
      const path = placementPath();
      const temp = path + "." + process.pid + ".tmp";
      // Replace the tiny record synchronously before the window can be destroyed.
      writeFileSync(temp, JSON.stringify(placement), { encoding: "utf8", flag: "wx" });
      try {
        renameSync(temp, path);
      } catch {
        rmSync(temp, { force: true });
      }
    } catch {
      // A profile write failure must never block closing the window.
    }
  };
  win.on("close", save);
  win.on("session-end", save);
}
