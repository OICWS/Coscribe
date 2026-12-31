import type { Session, WebContents } from "electron";
import { readFileSync, renameSync, unlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { Tab } from "./browserPanel";

export const TASK_ZOOM_CHANNEL = "browser-panel-content:task-zoom";
const MIN_ZOOM_FACTOR = 0.25;
const MAX_ZOOM_FACTOR = 5;

// Electron's webFrame zoom stays private to the current document until a
// navigation, even after restoring its original value. A later Ctrl+/- in
// that document needs a regular document on the same host to save the
// person's choice in Chromium. Never load a page on their behalf.
const temporary = new WeakMap<WebContents, number>();
const pending = new Map<string, number>();
let file: string | undefined;
let dirty = false;

// Keep only uncommitted user choices across a normal exit, inside the
// browser's own profile. A run on its own never creates a preference.
export function loadPendingZoom(session: Session): void {
  pending.clear();
  dirty = false;
  file = session.storagePath ? join(session.storagePath, "pending-page-zoom.json") : undefined;
  if (!file) return;
  try {
    for (const [host, value] of Object.entries(JSON.parse(readFileSync(file, "utf8")))) {
      if (typeof value === "number" && value >= MIN_ZOOM_FACTOR && value <= MAX_ZOOM_FACTOR) pending.set(host, value);
    }
  } catch { /* New or unreadable profile. */ }
}

export function savePendingZoom(): void {
  if (!file || !dirty) return;
  try {
    if (pending.size === 0) unlinkSync(file);
    else {
      writeFileSync(file + ".tmp", JSON.stringify(Object.fromEntries(pending)));
      renameSync(file + ".tmp", file);
    }
    dirty = false;
  } catch { /* A missing file or read-only profile must not prevent exit. */ }
}

function zoomHost(wc: WebContents): string {
  const url = URL.parse(wc.getURL());
  return url && /^https?:$/.test(url.protocol) ? url.hostname : "";
}

export function onPageNavigation(wc: WebContents): void {
  temporary.delete(wc);
  if (!pending.size) return;
  const host = zoomHost(wc);
  const value = pending.get(host);
  if (value === undefined) return;
  wc.setZoomFactor(value);
  pending.delete(host);
  dirty = true;
}

export function rememberPageZoom(wc: WebContents): void {
  if (!temporary.has(wc)) temporary.set(wc, wc.getZoomFactor());
}

export function restorePageZoom(wc: WebContents): void {
  const zoom = temporary.get(wc);
  if (zoom !== undefined) wc.send(TASK_ZOOM_CHANNEL, zoom);
}

export function setUserZoom(wc: WebContents, factor: number, tabs: Tab[]): void {
  if (!Number.isFinite(factor)) return;
  const value = Math.min(MAX_ZOOM_FACTOR, Math.max(MIN_ZOOM_FACTOR, factor));
  wc.setZoomFactor(value);
  const host = zoomHost(wc);
  if (!host) return;
  let saved = !temporary.has(wc);
  for (const tab of tabs) {
    const other = tab.view.webContents;
    if (!other || other.isDestroyed() || other.session !== wc.session || zoomHost(other) !== host) continue;
    if (temporary.has(other)) {
      temporary.set(other, value);
      if (other !== wc && !tab.crop) other.setZoomFactor(value);
    } else if (!saved && !tab.crop) {
      other.setZoomFactor(value);
      saved = true;
    }
  }
  if (saved && !pending.has(host)) return;
  if (saved) pending.delete(host);
  else pending.set(host, value);
  dirty = true;
}
