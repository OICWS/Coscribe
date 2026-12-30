/**
 * contextBridge surface exposed to the main window's page (both the
 * splash page and, once it navigates there, the sidecar's own real
 * origin -- this preload re-executes on every navigation of the same
 * window, including that one, so there is no Tauri-style "remote
 * capability grant for a `WebviewUrl::External` origin" problem to
 * solve here at all; see office-agent-desktop/README.md's
 * "Compared to the Tauri shell" section).
 *
 * `contextIsolation: true` (set in mainWindow.ts) means this is the
 * *only* way the page can reach anything in this file -- no direct
 * `require`/Node global leaks into page JS.
 *
 * Real, user-reported bug fixed here: this file must not `import`/
 * `require` any other local project file. mainWindow.ts also sets
 * `sandbox: true` on the window (deliberately, the safer default) --
 * and Electron's own docs are explicit that a *sandboxed* preload's
 * `require` is a polyfill covering only `electron`/`events`/`timers`/
 * `url`, nothing else, not even a one-line local constants file. This
 * used to `import { PICK_FOLDER_CHANNEL } from "../main/dialog"`,
 * which crashed the preload's own module load entirely on startup
 * ("module not found: ../main/dialog", confirmed live via DevTools) --
 * silently breaking not just the folder picker but every single thing
 * in this file, including onSidecarStatus, since
 * contextBridge.exposeInMainWorld below never even ran.
 * PICK_FOLDER_CHANNEL's value is duplicated below instead of shared --
 * see dialog.ts's own copy for the "why one string, twice" note.
 */

import { contextBridge, ipcRenderer } from "electron";

// Keep these in sync with dialog.ts's own channel constants -- cannot be
// a shared import, see this file's own header comment above.
const PICK_FOLDER_CHANNEL = "dialog:pick-folder";
const PICK_FILE_CHANNEL = "dialog:pick-file";
// Keep in sync with docPdf.ts.
const DOC_PDF_CHANNEL = "doc:print-to-pdf";

interface StartFailureWords {
  title: string;
  detail: string;
  log: string;
  report: string;
}

// Keep these in sync with browserPanel.ts's own exported channel/event
// constants -- same "cannot be a shared import" constraint.
const BROWSER_PANEL_OPEN_CHANNEL = "browser-panel:open";
const BROWSER_PANEL_REPOSITION_CHANNEL = "browser-panel:reposition";
const BROWSER_PANEL_CLOSE_CHANNEL = "browser-panel:close";
const BROWSER_PANEL_NAVIGATE_CHANNEL = "browser-panel:navigate";
const BROWSER_PANEL_BACK_CHANNEL = "browser-panel:back";
const BROWSER_PANEL_FORWARD_CHANNEL = "browser-panel:forward";
const BROWSER_PANEL_RELOAD_CHANNEL = "browser-panel:reload";
const BROWSER_PANEL_SET_PICK_MODE_CHANNEL = "browser-panel:set-pick-mode";
const BROWSER_PANEL_NEW_TAB_CHANNEL = "browser-panel:new-tab";
const BROWSER_PANEL_SELECT_TAB_CHANNEL = "browser-panel:select-tab";
const BROWSER_PANEL_CLOSE_TAB_CHANNEL = "browser-panel:close-tab";
const BROWSER_PANEL_TAB_ACTION_CHANNEL = "browser-panel:tab-action";
const BROWSER_PANEL_DEFAULT_BROWSER_CHANNEL = "browser-panel:default-browser";
const BROWSER_PANEL_OPEN_EXTERNAL_CHANNEL = "browser-panel:open-external";
const BROWSER_PANEL_TABS_EVENT = "browser-panel:tabs";
const BROWSER_PANEL_SHOW_MENU_CHANNEL = "browser-panel:show-menu";
const BROWSER_PANEL_CAPTURE_CHANNEL = "browser-panel:capture";
const BROWSER_PANEL_SET_VIEW_HIDDEN_CHANNEL = "browser-panel:set-view-hidden";
const BROWSER_PANEL_VIEW_GROUP_CHANNEL = "browser-panel:view-group";
const BROWSER_PANEL_PICKED_EVENT = "browser-panel:picked";
// browserLoginOffer.ts's event.
const LOGIN_OFFER_EVENT = "browser-panel:offer-login";
const BROWSER_PANEL_AGENT_EVENT = "browser-panel:agent";
const BROWSER_PANEL_SHOW_ALLOWED_SITES_EVENT = "browser-panel:show-allowed-sites";
// browserPermissions.ts's channels.
const BROWSER_PERMISSION_EVENT = "browser-panel:permission";
const PERMISSION_ANSWER_CHANNEL = "browser-panel:permission-answer";
const PENDING_PERMISSION_CHANNEL = "browser-panel:pending-permission";
const GET_ALLOWED_SITES_CHANNEL = "browser-panel:get-allowed-sites";
const SET_ALLOWED_SITES_CHANNEL = "browser-panel:set-allowed-sites";

/** Subscribes, and returns the unsubscribe a React effect's cleanup
 * needs; without it every remount would add another listener. */
function subscribe<T>(channel: string, callback: (payload: T) => void): () => void {
  const listener = (_event: unknown, payload: T) => callback(payload);
  ipcRenderer.on(channel, listener);
  return () => {
    ipcRenderer.removeListener(channel, listener);
  };
}

interface BrowserPanelRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

interface BrowserPanelPickedPayload {
  screenshot: string;
  text: string;
  tag: string;
}

const SHOW_APP_MENU_CHANNEL = "window:show-app-menu";
const SET_TITLE_BAR_COLORS_CHANNEL = "window:set-title-bar-colors";
const SHOW_SHORTCUTS_CHANNEL = "app:show-shortcuts";
const SET_THEME_SOURCE_CHANNEL = "window:set-theme-source";
const SET_TITLE_BAR_HEIGHT_CHANNEL = "window:set-title-bar-height";

// panelWindows.ts's channels.
const PANEL_WINDOW_OPEN_CHANNEL = "panel-window:open";
const PANEL_WINDOW_FOCUS_CHANNEL = "panel-window:focus";
const PANEL_WINDOW_LIST_CHANNEL = "panel-window:list";
const PANEL_WINDOW_STATE_CHANNEL = "panel-window:state";
const PANEL_WINDOW_READY_CHANNEL = "panel-window:ready";
const PANEL_WINDOW_ACTION_CHANNEL = "panel-window:action";
const PANEL_WINDOW_DOCK_CHANNEL = "panel-window:dock";
const PANEL_WINDOW_PIN_CHANNEL = "panel-window:pin";
const PANEL_WINDOW_CLOSED_EVENT = "panel-window:closed";
// sessionActivity.ts's channels.
const SESSION_SET_BUSY_CHANNEL = "session:set-busy";
const SESSION_ATTENTION_CHANNEL = "session:attention";

contextBridge.exposeInMainWorld("coscribeDesktop", {
  /** The page draws the window's top bar (see main/windowChrome.ts). */
  platform: process.platform,
  readUiPreference: (key: string): string | null | undefined => ipcRenderer.sendSync("ui-preference:read", key),
  writeUiPreference: (key: string, value: string): boolean => ipcRenderer.sendSync("ui-preference:write", key, value),
  setUiArtifactPin: (id: string, pinned: boolean): string | undefined => ipcRenderer.sendSync("ui-preference:pin", id, pinned),

  changeInterfaceZoom(request: "sync" | "in" | "out" | number): void {
    ipcRenderer.send("window:interface-zoom", request);
  },
  onInterfaceZoom(callback: (state: { percent: number; notify: boolean }) => void): () => void {
    return subscribe("window:interface-zoom-changed", callback);
  },

  /** Opens the application menu at a point in the window, in CSS pixels. */
  showAppMenu(x: number, y: number): void {
    ipcRenderer.send(SHOW_APP_MENU_CHANNEL, { x, y });
  },

  /** Whether a turn is running, so the computer can be kept awake for it. */
  setSessionBusy(busy: boolean): void {
    ipcRenderer.send(SESSION_SET_BUSY_CHANNEL, busy);
  },

  /** coscribe needs the person: flashes the taskbar button if the window is not in front. */
  requestAttention(): void {
    ipcRenderer.send(SESSION_ATTENTION_CHANNEL);
  },

  setUiLanguage(language: "en" | "zh-CN"): void {
    ipcRenderer.send("window:set-ui-language", language);
  },

  setThemeSource(theme: string): void {
    ipcRenderer.send(SET_THEME_SOURCE_CHANNEL, theme);
  },

  /** Recolors the OS window buttons to match the page's theme, as #rrggbb. */
  setTitleBarColors(color: string, symbolColor: string): void {
    ipcRenderer.send(SET_TITLE_BAR_COLORS_CHANNEL, { color, symbolColor });
  },

  /** Centres the OS window buttons on a top row of this height, in CSS pixels. */
  setTitleBarHeight(height: number): void {
    ipcRenderer.send(SET_TITLE_BAR_HEIGHT_CHANNEL, height);
  },

  /** A panel in a window of its own -- see panelWindows.ts. The main
   * window's page opens one and sends it the panel's data; the panel's
   * page sends back what the user does. */
  openPanelWindow(request: unknown): Promise<void> {
    return ipcRenderer.invoke(PANEL_WINDOW_OPEN_CHANNEL, request);
  },
  focusPanelWindow(panel: string): Promise<void> {
    return ipcRenderer.invoke(PANEL_WINDOW_FOCUS_CHANNEL, panel);
  },
  listPanelWindows(): Promise<string[]> {
    return ipcRenderer.invoke(PANEL_WINDOW_LIST_CHANNEL);
  },
  sendPanelWindowState(panel: string, state: unknown): void {
    ipcRenderer.send(PANEL_WINDOW_STATE_CHANNEL, panel, state);
  },
  onPanelWindowAction(callback: (payload: unknown) => void): () => void {
    return subscribe(PANEL_WINDOW_ACTION_CHANNEL, callback);
  },
  onPanelWindowClosed(callback: (payload: unknown) => void): () => void {
    return subscribe(PANEL_WINDOW_CLOSED_EVENT, callback);
  },
  onPanelWindowState(callback: (payload: unknown) => void): () => void {
    const stop = subscribe(PANEL_WINDOW_STATE_CHANNEL, callback);
    ipcRenderer.send(PANEL_WINDOW_READY_CHANNEL);
    return stop;
  },
  sendPanelWindowAction(action: unknown): void {
    ipcRenderer.send(PANEL_WINDOW_ACTION_CHANNEL, action);
  },
  dockPanelWindow(): void {
    ipcRenderer.send(PANEL_WINDOW_DOCK_CHANNEL);
  },
  setPanelWindowPinned(pinned: boolean): Promise<boolean> {
    return ipcRenderer.invoke(PANEL_WINDOW_PIN_CHANNEL, pinned);
  },

  /** Help > Keyboard Shortcuts in the application menu. */
  onShowShortcuts(callback: () => void): void {
    ipcRenderer.on(SHOW_SHORTCUTS_CHANNEL, () => callback());
  },

  /** Fires once, only on a real startup failure (sidecar process
   * exited, or a 180s timeout), with the words the splash page shows. */
  onSidecarStatus(callback: (words: StartFailureWords) => void): void {
    ipcRenderer.on("sidecar-status", (_event, words: StartFailureWords) => callback(words));
  },

  /** The report of a start that failed (startUpReportWindow.ts). The splash and recovery pages open
   * it; only the window it opens in can read or save it. */
  startUpReport: {
    /** The button's words, for the recovery page, which the server writes. */
    label(): Promise<string | null> {
      return ipcRenderer.invoke("start-up-report:label");
    },
    open(): void {
      ipcRenderer.send("start-up-report:open");
    },
    read(): Promise<Record<string, string> | null> {
      return ipcRenderer.invoke("start-up-report:read");
    },
    save(): Promise<"saved" | "cancelled" | "failed"> {
      return ipcRenderer.invoke("start-up-report:save");
    },
  },

  /** Native OS folder picker -- mirrors `pickFolderNative()` in the
   * frontend's tauri.ts. Returns the chosen absolute path, or null if
   * the user cancelled. */
  pickFolder(): Promise<string | null> {
    return ipcRenderer.invoke(PICK_FOLDER_CHANNEL);
  },

  /** Native OS file picker for one file. Returns its absolute path, or null if the user
   * cancelled. */
  pickFile(options?: { title?: string; filters?: { name: string; extensions: string[] }[] }): Promise<string | null> {
    return ipcRenderer.invoke(PICK_FILE_CHANNEL, options);
  },

  /** The page as it is now, printed to an A4 PDF: its bytes. */
  printToPdf(): Promise<Uint8Array> {
    return ipcRenderer.invoke(DOC_PDF_CHANNEL);
  },

  /** Clears the built-in browser's cookies and site data after the person confirms; true once done. */
  openLinksInBuiltIn(enabled?: boolean): Promise<boolean> {
    return ipcRenderer.invoke("browser-panel:open-links", enabled);
  },
  clearBrowsingData(): Promise<boolean> {
    return ipcRenderer.invoke("browser-panel:clear-data");
  },

  /** The Browser panel's tabs -- see browserPanel.ts. */
  browserPanelOpen(rect: BrowserPanelRect): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_OPEN_CHANNEL, rect);
  },
  browserPanelReposition(rect: BrowserPanelRect): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_REPOSITION_CHANNEL, rect);
  },
  browserPanelClose(): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_CLOSE_CHANNEL);
  },
  browserPanelNavigate(url: string): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_NAVIGATE_CHANNEL, url);
  },
  browserPanelBack(): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_BACK_CHANNEL);
  },
  browserPanelForward(): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_FORWARD_CHANNEL);
  },
  browserPanelReload(): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_RELOAD_CHANNEL);
  },
  browserPanelNewTab(): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_NEW_TAB_CHANNEL);
  },
  browserPanelSelectTab(id: number): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_SELECT_TAB_CHANNEL, id);
  },
  browserPanelCloseTab(id: number): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_CLOSE_TAB_CHANNEL, id);
  },
  browserPanelTabAction(id: number, action: string): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_TAB_ACTION_CHANNEL, id, action);
  },
  browserPanelDefaultBrowserName(id: number): Promise<string> {
    return ipcRenderer.invoke(BROWSER_PANEL_DEFAULT_BROWSER_CHANNEL, id);
  },
  browserPanelOpenExternal(): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_OPEN_EXTERNAL_CHANNEL);
  },
  onBrowserPanelTabs(callback: (payload: unknown) => void): () => void {
    return subscribe(BROWSER_PANEL_TABS_EVENT, callback);
  },
  browserPanelCapture(): Promise<unknown> {
    return ipcRenderer.invoke(BROWSER_PANEL_CAPTURE_CHANNEL);
  },
  /** Which conversation's tabs the panel shows; the others keep their own. */
  browserPanelViewGroup(group: string): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_VIEW_GROUP_CHANNEL, group);
  },
  browserPanelSetViewHidden(hidden: boolean): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_SET_VIEW_HIDDEN_CHANNEL, hidden);
  },
  onBrowserPermission(callback: (payload: unknown) => void): () => void {
    return subscribe(BROWSER_PERMISSION_EVENT, callback);
  },
  answerBrowserPermission(requestId: number, answer: string): Promise<void> {
    return ipcRenderer.invoke(PERMISSION_ANSWER_CHANNEL, requestId, answer);
  },
  requestPendingBrowserPermission(): Promise<void> {
    return ipcRenderer.invoke(PENDING_PERMISSION_CHANNEL);
  },
  getChatSiteGrants(): Promise<{ threadId: string; host: string }[]> {
    return ipcRenderer.invoke("browser-panel:chat-site-grants");
  },
  revokeChatSiteGrant(threadId: string, host: string): Promise<void> {
    return ipcRenderer.invoke("browser-panel:revoke-chat-site-grant", threadId, host);
  },
  getAllowedSites(): Promise<string[]> {
    return ipcRenderer.invoke(GET_ALLOWED_SITES_CHANNEL);
  },
  setAllowedSites(sites: string[]): Promise<string[]> {
    return ipcRenderer.invoke(SET_ALLOWED_SITES_CHANNEL, sites);
  },
  onShowAllowedSites(callback: () => void): () => void {
    return subscribe(BROWSER_PANEL_SHOW_ALLOWED_SITES_EVENT, () => callback());
  },
  browserPanelShowMenu(x: number, y: number): void {
    ipcRenderer.send(BROWSER_PANEL_SHOW_MENU_CHANNEL, { x, y });
  },
  browserPanelTakeOver(id: number, enabled: boolean): Promise<void> {
    return ipcRenderer.invoke("browser-panel:take-over", id, enabled);
  },
  onBrowserAgent(callback: (payload: unknown) => void): () => void {
    return subscribe(BROWSER_PANEL_AGENT_EVENT, callback);
  },

  /** Element-picking, Electron migration Phase 3. Toggling this forwards
   * down to the panel's own content script (browserPanel.ts's own
   * set-pick-mode handler), which draws the hover highlight directly in
   * the live page's own DOM -- there is no highlight-rect state to read
   * back here the way the old canvas path's hoverElement was, since this
   * window's React can't draw on top of a natively-composited child view
   * either way. onPicked fires once per commit (a click while picking),
   * already carrying the cropped screenshot -- same shape
   * BrowserCapture/onSendToChat already expect. */
  browserPanelSetPickMode(enabled: boolean): Promise<void> {
    return ipcRenderer.invoke(BROWSER_PANEL_SET_PICK_MODE_CHANNEL, enabled);
  },
  onBrowserPanelPicked(callback: (payload: BrowserPanelPickedPayload) => void): () => void {
    return subscribe(BROWSER_PANEL_PICKED_EVENT, callback);
  },
  onBrowserLoginOffer(callback: (offer: { threadId: string; host: string; username: string; password: string }) => void): () => void {
    return subscribe(LOGIN_OFFER_EVENT, callback);
  },
});
