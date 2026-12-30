import { app, ipcMain, shell, type IpcMainInvokeEvent, type WebContents } from "electron";
import type { Tab } from "./browserPanel";

interface Panel {
  host: () => WebContents | undefined;
  current: () => Tab[];
  tabs: Tab[];
  close: (closing: Tab[], preferred?: Tab) => void;
  send: () => void;
}

/** Only the host knows the current destination. A menu can outlive a navigation. */
function webUrl(tab: Tab | undefined): URL | undefined {
  const contents = tab?.view.webContents;
  if (!contents || contents.isDestroyed() || tab?.blank) return;
  const url = URL.parse(contents.getURL());
  if (url && (url.protocol === "https:" || url.protocol === "http:")) return url;
}

export function openTabExternally(tab: Tab | undefined): void {
  const url = webUrl(tab);
  if (url) void shell.openExternal(url.href).catch(() => undefined);
}

export function registerTabActions(panel: Panel): void {
  const current = (event: IpcMainInvokeEvent) => {
    const host = panel.host();
    if (!host || host !== event.sender || host.mainFrame !== event.senderFrame) return [];
    return panel.current();
  };

  ipcMain.handle("browser-panel:default-browser", (event, id: number) => {
    const url = webUrl(current(event).find((tab) => tab.id === id));
    if (!url) return "";
    try {
      return app.getApplicationNameForProtocol(url.origin).trim();
    } catch {
      return "";
    }
  });

  ipcMain.handle("browser-panel:tab-action", (event, id: number, action: unknown) => {
    const group = current(event);
    const index = group.findIndex((tab) => tab.id === id);
    const target = group[index];
    if (!target) return;
    switch (action) {
      case "close": return panel.close([target]);
      case "closeOthers": return panel.close(group.filter((tab) => tab !== target), target);
      case "closeRight": return panel.close(group.slice(index + 1), target);
      case "closeAll": return panel.close(group);
      case "openExternal": return openTabExternally(target);
      case "moveLeft":
      case "moveRight": {
        const neighbour = group[index + (action === "moveLeft" ? -1 : 1)];
        if (!neighbour) return;
        // Other conversations' tabs can sit in between these two.
        const a = panel.tabs.indexOf(target);
        const b = panel.tabs.indexOf(neighbour);
        [panel.tabs[a], panel.tabs[b]] = [neighbour, target];
        panel.send();
      }
    }
  });
}
