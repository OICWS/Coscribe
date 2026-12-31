import { nativeBounds, forgetBounds, setBoundsReliably } from "./browserBounds";
import { View, type BrowserWindow } from "electron";
import { type BrowserViewport, existingCdp } from "./browserCdp";
import type { PanelRect, Tab } from "./browserPanel";
import { restorePageZoom } from "./browserPageZoom";

export interface ViewportCrop {
  frame: View;
  size: BrowserViewport;
}

/** Moving or resizing the panel must not resize the run's native page. Its
 * surface also supplies the full picture used for a click by position, even
 * off-window where Chromium can otherwise capture only the panel's corner. */
export function cropPage(win: BrowserWindow | undefined, tab: Tab, size: BrowserViewport): boolean {
  const first = !tab.crop;
  if (first) {
    detachView(win, tab);
    const frame = new View();
    frame.setBorderRadius(8);
    frame.addChildView(tab.view);
    tab.crop = { frame, size };
    forgetBounds(tab.view);
  }
  setBoundsReliably(tab.view, { x: 0, y: 0, ...size });
  return first;
}

/** A popup can inherit a crop before the agent has driven it. Conversely a
 * step may be attaching when it is stopped, before it has a native crop. */
export function releasePage(win: BrowserWindow | undefined, tab: Tab, panel: BrowserViewport): boolean {
  const wc = tab.view.webContents;
  existingCdp(wc)?.release(panel);
  if (!tab.crop) return false;
  detachView(win, tab);
  tab.crop.frame.removeChildView(tab.view);
  tab.crop = undefined;
  restorePageZoom(wc);
  return true;
}

export function detachView(win: BrowserWindow | undefined, tab: Tab): void {
  const view = tab.crop?.frame ?? tab.view;
  if (win && !win.isDestroyed() && win.contentView.children.includes(view)) win.contentView.removeChildView(view);
}

/** Resize only the outer frame of a locked page. Ordinary tabs fill the panel. */
export function layoutPages(
  win: BrowserWindow, tabs: Tab[], panelRect: PanelRect | null,
  tabShown: (tab: Tab) => boolean, lastPanelSize: BrowserViewport,
): BrowserViewport {
  const children = win.contentView.children;
  for (const tab of tabs) {
    const view = tab.crop?.frame ?? tab.view;
    const attached = children.includes(view);
    if (tab.blank) {
      if (attached) win.contentView.removeChildView(view);
      continue;
    }
    // Detached views take no clicks. Keep background pages attached off-window.
    if (!attached) { forgetBounds(view); win.contentView.addChildView(view); }
    if (tabShown(tab) && panelRect) {
      const bounds = nativeBounds(panelRect, win.webContents.getZoomFactor());
      setBoundsReliably(view, bounds);
      lastPanelSize = { width: bounds.width, height: bounds.height };
      void existingCdp(tab.view.webContents)?.fit(false, lastPanelSize, tab.userControlled).catch(() => undefined);
    } else {
      setBoundsReliably(view, { x: -(lastPanelSize.width + 10_000), y: 0, ...lastPanelSize });
    }
  }
  return lastPanelSize;
}
