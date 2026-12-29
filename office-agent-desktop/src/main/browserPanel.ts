/**
 * The user and the AI drive the same native tabs. React reports the
 * content area for the visible WebContentsView. Background views stay
 * attached off-window so they can still receive input.
 *
 * Tabs share one persistent session ("persist:coscribe-browser"), apart
 * from the app's own pages, so sign-ins survive restarts and stay out of
 * coscribe's UI.
 *
 * The React DOM can't paint over a native view, so the tab's preload
 * (browserPanelContent.ts) draws the element picker inside the page.
 */

import {
  Menu,
  app,
  WebContentsView,
  dialog,
  ipcMain,
  session,
  shell,
  BrowserWindow,
  type Rectangle,
  type DownloadItem,
  type MenuItemConstructorOptions,
  type Session,
  type WebContents,
  type WebContentsViewConstructorOptions,
  type WebPreferences,
} from "electron";
import { writeFile } from "node:fs/promises";
import { join } from "node:path";
import { browserOperation, runningSteps, tabHasWork } from "./browserAgentSteps";
import { existingCdp } from "./browserCdp";
import { CONTENT_SIGNED_IN_CHANNEL, LOGIN_OFFER_EVENT, loginOffer } from "./browserLoginOffer";
import { browserSettings, desktopLayoutFor, normalizeSite, setDesktopLayout, updateBrowserSettings } from "./browserPermissions";
import { openTabExternally, registerTabActions } from "./browserTabActions";

// preload/index.ts repeats these strings: a sandboxed preload can only
// require electron's own modules, never a project file.
export const BROWSER_PANEL_OPEN_CHANNEL = "browser-panel:open";
export const BROWSER_PANEL_REPOSITION_CHANNEL = "browser-panel:reposition";
export const BROWSER_PANEL_CLOSE_CHANNEL = "browser-panel:close";
export const BROWSER_PANEL_NAVIGATE_CHANNEL = "browser-panel:navigate";
export const BROWSER_PANEL_BACK_CHANNEL = "browser-panel:back";
export const BROWSER_PANEL_FORWARD_CHANNEL = "browser-panel:forward";
export const BROWSER_PANEL_RELOAD_CHANNEL = "browser-panel:reload";
export const BROWSER_PANEL_SET_PICK_MODE_CHANNEL = "browser-panel:set-pick-mode";
export const BROWSER_PANEL_NEW_TAB_CHANNEL = "browser-panel:new-tab";
export const BROWSER_PANEL_SELECT_TAB_CHANNEL = "browser-panel:select-tab";
export const BROWSER_PANEL_CLOSE_TAB_CHANNEL = "browser-panel:close-tab";
export const BROWSER_PANEL_OPEN_EXTERNAL_CHANNEL = "browser-panel:open-external";
export const BROWSER_PANEL_SHOW_MENU_CHANNEL = "browser-panel:show-menu";
export const BROWSER_PANEL_CAPTURE_CHANNEL = "browser-panel:capture";
export const BROWSER_PANEL_SET_VIEW_HIDDEN_CHANNEL = "browser-panel:set-view-hidden";
export const BROWSER_PANEL_VIEW_GROUP_CHANNEL = "browser-panel:view-group";
export const BROWSER_PANEL_TABS_EVENT = "browser-panel:tabs";
export const BROWSER_PANEL_PICKED_EVENT = "browser-panel:picked";
// Asks the panel to open (the AI started, or a link is opening in it) and
// brackets each of the AI's steps -- see browserAgent.ts.
export const BROWSER_AGENT_EVENT = "browser-panel:agent";
export const BROWSER_PANEL_SHOW_ALLOWED_SITES_EVENT = "browser-panel:show-allowed-sites";

// Between this file and browserPanelContent.ts, which repeats them.
const CONTENT_SET_PICK_MODE_CHANNEL = "browser-panel-content:set-pick-mode";
const CONTENT_PICKED_CHANNEL = "browser-panel-content:picked";
const CONTENT_WHEEL_ZOOM_CHANNEL = "browser-panel-content:wheel-zoom";

const PARTITION = "persist:coscribe-browser";
// As in Claude's browser: past this the tab strip can't show a usable tab.
export const MAX_TABS = 16;
const MIN_ZOOM_FACTOR = 0.25;
const MAX_ZOOM_FACTOR = 5;
const ZOOM_STEP_FACTOR = 1.1;

export type PanelRect = Rectangle;

interface PickedElementInfo {
  tag: string;
  text: string;
  rect: Rectangle;
}

export interface Tab {
  id: number;
  // The conversation or workflow run whose tabs these are. Groups share
  // the cookie partition but never each other's tabs.
  group: string;
  view: WebContentsView;
  // A tab that hasn't loaded anything shows the panel's own "new tab"
  // page, so its (blank white) view stays detached.
  blank: boolean;
  loadError: string | null;
  openerId?: number;
  popupBlocked?: boolean;
  activity?: "working" | "waiting";
  name?: string;
  userControlled?: boolean;
  userTouched?: boolean;
}

export interface TabInfo {
  id: number;
  title: string;
  url: string;
  favicon: string | null;
  loading: boolean;
  canGoBack: boolean;
  canGoForward: boolean;
  loadError: string | null;
  activity?: "working" | "waiting";
  userControlled?: boolean;
}

const tabs: Tab[] = [];
const favicons = new Map<number, string>();
// Each group has its own active tab; the panel shows `viewedGroup`'s
// while the others keep working off-screen.
const activeIds = new Map<string, number>();
let viewedGroup = "";
let nextId = 1;
let win: BrowserWindow | undefined;
let panelRect: PanelRect | null = null;
// The size the active tab keeps while the panel is closed: the panel's
// last, so the page looks the same when it's opened again.
let lastPanelSize = { width: 1024, height: 768 };
let pickModeActive = false;
// While the user annotates, the panel shows a still screenshot and its
// own drawing layer, which the live view would otherwise cover.
let viewHidden = false;
const openWaiters: Array<() => void> = [];
let browserSession: Session | undefined;

function clampZoomFactor(factor: number): number {
  return Math.min(MAX_ZOOM_FACTOR, Math.max(MIN_ZOOM_FACTOR, factor));
}

/** What the address bar (or the AI) typed, as a URL: a full URL or a
 * special scheme stays as is; "baidu.com" gets https://; a local address
 * like "localhost:3000" gets http://; anything that isn't an address is
 * searched for. */
export function normalizeUrl(input: string): string {
  const text = input.trim();
  if (/^[a-z][a-z0-9+.-]*:\/\//i.test(text) || /^(about|data|file|mailto|view-source):/i.test(text)) return text;
  const host = text.split(/[/?#]/)[0];
  if (/^(localhost|127(\.\d+){3}|\[::1\])(:\d+)?$/i.test(host)) return `http://${text}`;
  const looksLikeHost = /^[^\s:]+\.[^\s:]+(:\d+)?$/.test(host) || /^[^\s:]+:\d+$/.test(host);
  if (looksLikeHost && !/\s/.test(text)) return `https://${text}`;
  return `https://www.bing.com/search?q=${encodeURIComponent(text)}`;
}

/** The tab a tab was opened from. Sites start an export by opening a
 * window for the file, so the download begins in a tab the AI never used. */
const openers = new WeakMap<WebContents, WebContents>();

export function openerOf(wc: WebContents): WebContents | undefined {
  return openers.get(wc);
}

let downloadHandler: ((item: DownloadItem, wc: WebContents) => void) | undefined;

/** Called for every download a tab starts, before Electron asks where to
 * save it; setting a save path there skips the question. */
export function onTabDownload(handler: (item: DownloadItem, wc: WebContents) => void): void {
  downloadHandler = handler;
}

function tabSession(): Session {
  if (browserSession) return browserSession;
  browserSession = session.fromPartition(PARTITION);
  browserSession.on("will-download", (_event, item, wc) => downloadHandler?.(item, wc));
  // Electron grants every permission by default; a site shouldn't get the
  // camera, microphone or location just by asking.
  const allowed = new Set(["clipboard-sanitized-write", "fullscreen", "pointerLock"]);
  browserSession.setPermissionRequestHandler((_wc, permission, callback) => callback(allowed.has(permission)));
  browserSession.setPermissionCheckHandler((_wc, permission) => allowed.has(permission));
  return browserSession;
}

export function tabInfo(tab: Tab): TabInfo {
  const wc = tab.view.webContents;
  const url = tab.blank ? "" : wc.getURL();
  return {
    id: tab.id,
    title: tab.blank ? "New tab" : wc.getTitle() || url,
    url,
    favicon: favicons.get(tab.id) ?? null,
    loading: wc.isLoading(),
    canGoBack: wc.navigationHistory.canGoBack(),
    canGoForward: wc.navigationHistory.canGoForward(),
    loadError: tab.loadError,
    activity: tab.activity,
    userControlled: tab.userControlled,
  };
}

export function sendTabs(): void {
  if (!win || win.isDestroyed()) return;
  win.webContents.send(BROWSER_PANEL_TABS_EVENT, {
    tabs: groupTabs(viewedGroup).map(tabInfo),
    activeId: activeIds.get(viewedGroup) ?? null,
  });
}

function tabFor(sender: WebContents): Tab | undefined {
  return tabs.find((t) => t.view.webContents === sender);
}

export function groupTabs(group: string): Tab[] {
  return tabs.filter((t) => t.group === group);
}

/** `group`'s active tab; the panel's own group when none is named. */
export function activeTab(group: string = viewedGroup): Tab | undefined {
  const id = activeIds.get(group);
  return tabs.find((t) => t.id === id);
}

export function allTabs(group: string = viewedGroup): readonly Tab[] {
  return groupTabs(group);
}

/** The panel now shows `group`'s tabs. Pick mode belongs to the tab being
 * looked at, so it ends with the switch. */
export function viewGroup(group: string): void {
  if (group === viewedGroup) return;
  activeTab()?.view.webContents.send(CONTENT_SET_PICK_MODE_CHANNEL, false);
  viewedGroup = group;
  pickModeActive = false;
  if (panelRect) ensureActiveTab(group);
  layout();
  sendTabs();
}

export function isPanelOpen(): boolean {
  return panelRect !== null;
}

/** Resolves once the React panel has opened and reported its bounds, or
 * after `timeoutMs`. */
export function waitForPanelOpen(timeoutMs: number): Promise<boolean> {
  if (panelRect) return Promise.resolve(true);
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      const index = openWaiters.indexOf(done);
      if (index >= 0) openWaiters.splice(index, 1);
      resolve(false);
    }, timeoutMs);
    const done = () => {
      clearTimeout(timer);
      resolve(true);
    };
    openWaiters.push(done);
  });
}

const appliedBounds = new WeakMap<WebContentsView, PanelRect>();
function setBoundsReliably(view: WebContentsView, rect: PanelRect): void {
  const previous = appliedBounds.get(view);
  if (previous && previous.x === rect.x && previous.y === rect.y && previous.width === rect.width && previous.height === rect.height) return;
  appliedBounds.set(view, { ...rect });
  // electron/electron#39993: one setBounds can leave the view painting at
  // its old size, stretched and blurry; the second call forces the layout.
  view.setBounds(rect);
  view.setBounds(rect);
}

const activityIdleTimers = new Map<number, ReturnType<typeof setTimeout>>();
export function setTabActivity(id: number, activity?: "working" | "waiting"): void {
  clearTimeout(activityIdleTimers.get(id));
  activityIdleTimers.delete(id);
  const publish = () => {
    activityIdleTimers.delete(id);
    const tab = tabs.find(t => t.id === id);
    if (tab && tab.activity !== activity) { tab.activity = activity; sendTabs(); }
  };
  // Brief gaps between chained operations should not blink the status strip.
  if (activity) publish();
  else activityIdleTimers.set(id, setTimeout(publish, 200));
}
function userControl(id: number, enabled: boolean): void {
  const tab = tabs.find(t => t.id === id);
  if (!tab) return;
  tab.userControlled = enabled;
  if (enabled) for (const step of runningSteps.values()) if (step.tabId === id) step.stop = true;
  setTabActivity(id);
  sendTabs();
}

export function setViewHidden(hidden: boolean): void {
  if (viewHidden === hidden) return;
  viewHidden = hidden;
  layout();
}

// The host reports CSS pixels. Round the scaled edges independently so the
// native page ends on the same pixel as the rest of the UI at fractional zoom.
function nativeBounds(rect: PanelRect, zoom: number): Rectangle {
  const x = Math.round(rect.x * zoom);
  const y = Math.round(rect.y * zoom);
  const width = Math.max(1, Math.round((rect.x + rect.width) * zoom) - x);
  const height = Math.max(1, Math.round((rect.y + rect.height) * zoom) - y);
  return { x, y, width, height };
}

// A host zoom change can leave the CSS rectangle unchanged.
export function refreshBrowserPanelBounds(): void {
  if (panelRect && !viewHidden) layout();
}

function layout(): void {
  if (!win || win.isDestroyed()) return;
  const children = win.contentView.children;
  for (const tab of tabs) {
    const isActive = activeIds.get(tab.group) === tab.id;
    const show = panelRect !== null && tab.group === viewedGroup && isActive && !tab.blank && !viewHidden;
    const attached = children.includes(tab.view);
    if (show) {
      if (!attached) { appliedBounds.delete(tab.view); win.contentView.addChildView(tab.view); }
      const bounds = nativeBounds(panelRect!, win.webContents.getZoomFactor());
      setBoundsReliably(tab.view, bounds);
      lastPanelSize = { width: bounds.width, height: bounds.height };
      void existingCdp(tab.view.webContents)
        ?.fit(false, lastPanelSize)
        .catch(() => undefined);
    } else if (!tab.blank) {
      // The AI may be working in it with the panel closed. Detached, the
      // page takes no clicks; off-window it takes them but gets no
      // viewport, which the agent then sets (tabShown, hiddenTabSize).
      if (!attached) { appliedBounds.delete(tab.view); win.contentView.addChildView(tab.view); }
      setBoundsReliably(tab.view, { x: -(lastPanelSize.width + 10_000), y: 0, ...lastPanelSize });
    } else if (attached) {
      win.contentView.removeChildView(tab.view);
    }
  }
}

/** Whether the tab's page is on screen in the panel. */
export function tabShown(tab: Tab): boolean {
  return panelRect !== null && tab.group === viewedGroup && activeIds.get(tab.group) === tab.id && !tab.blank && !viewHidden;
}

/** The group's turn or run is over: its tabs go back to the panel's
 * width, so the person sees all of each page again. */
export function releaseTabs(group: string): void {
  for (const tab of groupTabs(group)) {
    const cdp = existingCdp(tab.view.webContents);
    if (!cdp?.driving) continue;
    cdp.driving = false;
    void cdp.fit(!tabShown(tab), lastPanelSize).catch(() => undefined);
  }
}

export function hiddenTabSize(): { width: number; height: number } {
  return lastPanelSize;
}

export function tabLimitReached(group: string = viewedGroup): boolean {
  return groupTabs(group).length >= MAX_TABS;
}

// Chromium's default scrollbar is a wide, opaque bar with a track. This is the
// thin one the rest of the app uses: no track, a soft thumb that darkens
// under the pointer. Inserted as user-origin CSS so a page that styles its own
// scrollbar still wins; translucent grey reads on light and dark pages alike.
const SCROLLBAR_CSS = `
  ::-webkit-scrollbar { width: 10px; height: 10px; }
  ::-webkit-scrollbar-track { background: transparent; }
  ::-webkit-scrollbar-thumb {
    background-color: rgba(128, 128, 128, 0.4);
    background-clip: content-box;
    border: 2px solid transparent;
    border-radius: 6px;
  }
  ::-webkit-scrollbar-thumb:hover { background-color: rgba(128, 128, 128, 0.75); }
  ::-webkit-scrollbar-button { display: none; width: 0; height: 0; }
  ::-webkit-scrollbar-corner { background: transparent; }
`;

export function createTab(url?: string, group: string = viewedGroup, popup?: WebContentsViewConstructorOptions): Tab {
  const webPreferences: WebPreferences = {
    ...popup?.webPreferences,
    preload: join(__dirname, "..", "preload", "browserPanelContent.js"),
    contextIsolation: true,
    nodeIntegration: false,
    sandbox: true,
    session: tabSession(),
    // The AI keeps working while the window is in the tray or behind
    // another app; a throttled page would stall its steps.
    backgroundThrottling: false,
  };
  const view = new WebContentsView({ ...popup, webPreferences });
  // Matches the rounded page area the panel draws (rounded-lg).
  view.setBorderRadius(8);
  const tab: Tab = { id: nextId++, group, view, blank: popup === undefined, loadError: null };
  const wc = view.webContents;
  wc.setBackgroundThrottling(false);
  wc.on("did-start-navigation", (details) => {
    if (details.isMainFrame && !details.isSameDocument && tab.blank && details.url !== "about:blank") {
      tab.blank = false;
      layout();
    }
  });
  wc.on("did-navigate", () => {
    tab.loadError = null;
    if (pickModeActive && tab.group === viewedGroup && tab.id === activeIds.get(group)) wc.send(CONTENT_SET_PICK_MODE_CHANNEL, true);
    sendTabs();
  });
  // insertCSS lasts for one document, so every page gets it again.
  wc.on("dom-ready", () => {
    void wc.insertCSS(SCROLLBAR_CSS, { cssOrigin: "user" }).catch(() => undefined);
  });
  wc.on("did-navigate-in-page", () => sendTabs());
  wc.on("page-title-updated", () => sendTabs());
  wc.on("page-favicon-updated", (_event, urls) => {
    if (urls[0]) favicons.set(tab.id, urls[0]);
    sendTabs();
  });
  wc.on("did-start-loading", () => sendTabs());
  wc.on("did-stop-loading", () => sendTabs());
  wc.on("did-fail-load", (_event, errorCode, errorDescription, _url, isMainFrame) => {
    // Sub-frame failures (ads, trackers) are routine; -3 is ERR_ABORTED,
    // a navigation superseded by another.
    if (!isMainFrame || errorCode === -3) return;
    tab.loadError = errorDescription;
    sendTabs();
  });
  wc.once("destroyed", () => closeTab(tab.id));
  // target="_blank" and window.open open a tab in the panel rather than a
  // separate native window without any browser chrome.
  wc.setWindowOpenHandler(() => {
    if (tabLimitReached(group)) {
      tab.popupBlocked = true;
      return { action: "deny" };
    }
    // Adopting Electron's guest retains window.opener, POST data and the WindowProxy.
    return { action: "allow", overrideBrowserWindowOptions: { webPreferences }, createWindow: (options) => {
      const opened = createTab(undefined, group, options as WebContentsViewConstructorOptions);
      openers.set(opened.view.webContents, wc);
      opened.openerId = tab.id;
      // User popups remain theirs even after another tab becomes visible.
      opened.userTouched = !existingCdp(wc)?.driving || Boolean(tab.userControlled);
      if (opened.userTouched) selectTab(opened.id);
      return opened.view.webContents;
    } };
  });
  wc.on("before-input-event", (event, input) => {
    if (input.type !== "keyDown" || (!input.control && !input.meta)) return;
    if (input.key === "+" || input.key === "=") wc.setZoomFactor(clampZoomFactor(wc.getZoomFactor() * ZOOM_STEP_FACTOR));
    else if (input.key === "-") wc.setZoomFactor(clampZoomFactor(wc.getZoomFactor() / ZOOM_STEP_FACTOR));
    else if (input.key === "0") wc.setZoomFactor(1);
    else return;
    event.preventDefault(); // Keep the application menu from also zooming the host.
  });
  tabs.push(tab);
  if (!activeIds.has(group)) activeIds.set(group, tab.id);
  // about:blank rather than nothing: a webContents that has never loaded
  // a document doesn't answer DevTools, which stalls tools attaching to
  // the app (and the page reads as "" either way).
  if (!popup) void wc.loadURL(url ? normalizeUrl(url) : "about:blank").catch(() => undefined);
  sendTabs();
  return tab;
}

export function selectTab(id: number): Tab | undefined {
  const tab = tabs.find((t) => t.id === id);
  if (!tab) return undefined;
  const viewed = tab.group === viewedGroup;
  if (viewed && activeIds.get(tab.group) !== id) activeTab()?.view.webContents.send(CONTENT_SET_PICK_MODE_CHANNEL, false);
  activeIds.set(tab.group, id);
  if (viewed && pickModeActive) tab.view.webContents.send(CONTENT_SET_PICK_MODE_CHANNEL, true);
  layout();
  sendTabs();
  return tab;
}

export function closeTab(id: number): void {
  const tab = tabs.find((t) => t.id === id);
  if (tab) closeTabs([tab]);
}

function disposeTab(tab: Tab): void {
  if (win && !win.isDestroyed() && win.contentView.children.includes(tab.view)) {
    win.contentView.removeChildView(tab.view);
  }
  // A page that closed itself gets here from its "destroyed" event, by which
  // time Electron has already dropped the view's webContents.
  const contents = tab.view.webContents as WebContents | undefined;
  if (contents && !contents.isDestroyed()) contents.close();
  favicons.delete(tab.id);
  clearTimeout(activityIdleTimers.get(tab.id));
  activityIdleTimers.delete(tab.id);
}

/** Remove a group's closing tabs together before any destroyed callbacks run,
 * so no page about to close is ever selected or published as the new active tab. */
function closeTabs(closing: Tab[], preferred?: Tab): void {
  if (!closing.length) return;
  const group = closing[0].group;
  const active = activeTab(group);
  const position = active ? groupTabs(group).indexOf(active) : -1;
  for (const tab of closing) tabs.splice(tabs.indexOf(tab), 1);
  const rest = groupTabs(group);
  if (active && closing.includes(active)) {
    const next = preferred ?? rest.find((t) => t.id === active.openerId) ?? rest[Math.min(position, rest.length - 1)];
    if (next) activeIds.set(group, next.id);
    else activeIds.delete(group);
  }
  for (const tab of closing) disposeTab(tab);
  // The panel always has a tab to show, even after the last one closes.
  if (group === viewedGroup && !groupTabs(group).length) createTab();
  layout();
  sendTabs();
}

/** about:blank may hold a form written through window.open's returned handle. */
export function closeEmptyDownloadPopup(wc: WebContents): void {
  const popup = tabFor(wc);
  if (!popup?.openerId || popup.userTouched || popup.userControlled || activeTab(popup.group)?.id === popup.id || existingCdp(wc)?.driving || wc.getURL() !== "about:blank") return;
  void browserOperation(wc.executeJavaScript("!document.body || (!document.body.childElementCount && !document.body.textContent.trim())"))
    .then((empty) => {
      if (empty && !wc.isDestroyed() && wc.getURL() === "about:blank" && !existingCdp(wc)?.driving &&
          !popup.userTouched && !popup.userControlled && activeTab(popup.group)?.id !== popup.id && !tabHasWork(popup.group, popup.id)) closeTab(popup.id);
    }).catch(() => undefined);
}

/** The group's active tab, making one if there are none. */
export function ensureActiveTab(group: string = viewedGroup): Tab {
  return activeTab(group) ?? selectTab(createTab(undefined, group).id)!;
}

async function handlePicked(tab: Tab, info: PickedElementInfo): Promise<void> {
  if (!win || win.isDestroyed()) return;
  const rect: Rectangle = {
    x: Math.round(info.rect.x),
    y: Math.round(info.rect.y),
    width: Math.round(info.rect.width),
    height: Math.round(info.rect.height),
  };
  const image = await tab.view.webContents.capturePage(rect);
  win.webContents.send(BROWSER_PANEL_PICKED_EVENT, {
    screenshot: image.toJPEG(90).toString("base64"),
    text: info.text,
    tag: info.tag,
  });
}

/** The window showing the panel: the main window, or the panel's own
 * window once it is opened there. The tab views move with it. */
function setHost(window: BrowserWindow): void {
  if (win === window) return;
  if (win && !win.isDestroyed()) {
    for (const tab of tabs) {
      if (win.contentView.children.includes(tab.view)) win.contentView.removeChildView(tab.view);
    }
  }
  win = window;
}

function isHost(sender: WebContents): boolean {
  return BrowserWindow.fromWebContents(sender) === win;
}

/** A panel window closing hands the views back to the main window. */
export function releaseBrowserPanelHost(window: BrowserWindow, mainWindow: BrowserWindow): void {
  if (win !== window) return;
  panelRect = null;
  viewHidden = false;
  setHost(mainWindow);
  layout();
}

function openPanel(window: BrowserWindow, rect: PanelRect): void {
  setHost(window);
  panelRect = rect;
  // Before the panel names its conversation there are no tabs to show.
  if (viewedGroup) ensureActiveTab();
  layout();
  sendTabs();
  for (const done of openWaiters.splice(0)) done();
}

function closePanel(): void {
  panelRect = null;
  viewHidden = false;
  layout();
  // Reopening starts with Select off, matching the panel's fresh state.
  pickModeActive = false;
  for (const tab of tabs) tab.view.webContents.send(CONTENT_SET_PICK_MODE_CHANNEL, false);
}

/** App quit: closes every tab's renderer explicitly rather than trusting
 * the window's teardown to. */
export function destroyBrowserPanel(): void {
  for (const timer of activityIdleTimers.values()) clearTimeout(timer);
  activityIdleTimers.clear();
  closePanel();
  for (const tab of tabs.splice(0)) tab.view.webContents.close();
  activeIds.clear();
  win = undefined;
}

function takeOverActive(): Tab | undefined {
  const tab = activeTab();
  if (tab) tab.userTouched = true;
  if (tab?.activity) userControl(tab.id, true);
  return tab;
}

/** What a tab's own content script reports: a picked element, a ctrl+wheel and a sign-in. */
function registerContentMessages(): void {
  ipcMain.on(CONTENT_PICKED_CHANNEL, (event, info: PickedElementInfo) => {
    const tab = tabFor(event.sender);
    if (tab) void handlePicked(tab, info);
  });
  ipcMain.on(CONTENT_SIGNED_IN_CHANNEL, (event, signIn: unknown) => {
    const tab = tabFor(event.sender);
    const aiDriving = Boolean(tab?.activity || existingCdp(event.sender)?.driving) && !tab?.userControlled;
    const offer = tab && loginOffer({ group: tab.group, aiDriving }, event.sender.getURL(), signIn);
    if (offer && win && !win.isDestroyed()) win.webContents.send(LOGIN_OFFER_EVENT, offer);
  });
  // A page swallows its own ctrl+wheel, so the content script reports it.
  ipcMain.on(CONTENT_WHEEL_ZOOM_CHANNEL, (event, deltaY: number) => {
    const wc = tabFor(event.sender)?.view.webContents;
    if (wc) wc.setZoomFactor(clampZoomFactor(wc.getZoomFactor() * (1 - deltaY * 0.001)));
  });
}

export function registerBrowserPanelHandlers(window: BrowserWindow): void {
  win = window;
  // A reload of the app page starts it with the panel closed; the tab
  // view, a native layer, would otherwise stay painted over whatever the
  // page shows next.
  window.webContents.on("did-start-navigation", (details) => {
    if (details.isMainFrame && !details.isSameDocument && panelRect && win === window) closePanel();
  });
  registerContentMessages();
  registerTabActions({
    host: () => panelRect && win && !win.isDestroyed() ? win.webContents : undefined,
    current: () => groupTabs(viewedGroup), tabs, close: closeTabs, send: sendTabs,
  });
  ipcMain.handle("browser-panel:take-over", (_event, id: number, enabled: boolean) => userControl(id, enabled));
  ipcMain.handle(BROWSER_PANEL_OPEN_CHANNEL, (event, rect: PanelRect) => {
    const host = BrowserWindow.fromWebContents(event.sender);
    if (host) openPanel(host, rect);
  });
  // Moving the panel to its own window unmounts it in one window as it
  // mounts in the other, in either order: only the host moves or closes it.
  ipcMain.handle(BROWSER_PANEL_REPOSITION_CHANNEL, (event, rect: PanelRect) => {
    if (!panelRect || !isHost(event.sender)) return;
    panelRect = rect;
    layout();
  });
  ipcMain.handle(BROWSER_PANEL_CLOSE_CHANNEL, (event) => {
    if (isHost(event.sender)) closePanel();
  });
  ipcMain.handle(BROWSER_PANEL_NAVIGATE_CHANNEL, (_event, url: string) => {
    const tab = ensureActiveTab();
    tab.userTouched = true;
    if (tab.activity) userControl(tab.id, true);
    void tab.view.webContents.loadURL(normalizeUrl(url)).catch(() => undefined);
  });
  ipcMain.handle(BROWSER_PANEL_BACK_CHANNEL, () => {
    const history = takeOverActive()?.view.webContents.navigationHistory;
    if (history?.canGoBack()) history.goBack();
  });
  ipcMain.handle(BROWSER_PANEL_FORWARD_CHANNEL, () => {
    const history = takeOverActive()?.view.webContents.navigationHistory;
    if (history?.canGoForward()) history.goForward();
  });
  ipcMain.handle(BROWSER_PANEL_RELOAD_CHANNEL, () => takeOverActive()?.view.webContents.reload());
  ipcMain.handle(BROWSER_PANEL_SET_PICK_MODE_CHANNEL, (_event, enabled: boolean) => {
    pickModeActive = enabled;
    activeTab()?.view.webContents.send(CONTENT_SET_PICK_MODE_CHANNEL, enabled);
  });
  ipcMain.handle(BROWSER_PANEL_VIEW_GROUP_CHANNEL, (_event, group: string) => viewGroup(String(group ?? "")));
  ipcMain.handle(BROWSER_PANEL_NEW_TAB_CHANNEL, () => {
    if (!tabLimitReached()) selectTab(createTab().id);
  });
  ipcMain.handle(BROWSER_PANEL_SELECT_TAB_CHANNEL, (_event, id: number) => {
    const tab = selectTab(Number(id));
    if (tab) tab.userTouched = true;
  });
  ipcMain.handle(BROWSER_PANEL_CLOSE_TAB_CHANNEL, (_event, id: number) => closeTab(Number(id)));
  ipcMain.handle(BROWSER_PANEL_OPEN_EXTERNAL_CHANNEL, () => openTabExternally(activeTab()));
  ipcMain.handle("browser-panel:clear-data", (event) => clearBrowsingData(BrowserWindow.fromWebContents(event.sender) ?? window));
  ipcMain.handle(BROWSER_PANEL_CAPTURE_CHANNEL, async () => {
    const tab = activeTab();
    if (!tab || tab.blank) return null;
    const image = await tab.view.webContents.capturePage();
    const info = tabInfo(tab);
    return { dataUrl: image.toDataURL(), title: info.title, url: info.url };
  });
  ipcMain.handle(BROWSER_PANEL_SET_VIEW_HIDDEN_CHANNEL, (event, hidden: boolean) => {
    if (isHost(event.sender)) setViewHidden(Boolean(hidden));
  });
  ipcMain.on(BROWSER_PANEL_SHOW_MENU_CHANNEL, (event, position: { x: number; y: number }) => {
    const menuWindow = BrowserWindow.fromWebContents(event.sender) ?? window;
    const zoom = menuWindow.webContents.getZoomFactor();
    const tab = activeTab();
    Menu.buildFromTemplate([
      { label: "Save screenshot…", enabled: Boolean(tab && !tab.blank), click: () => void saveScreenshot(menuWindow) },
      desktopLayoutItem(tab),
      {
        label: "Close other tabs",
        enabled: groupTabs(viewedGroup).length > 1,
        click: () => {
          const group = groupTabs(viewedGroup);
          if (tab && group.includes(tab)) closeTabs(group.filter((other) => other !== tab), tab);
        },
      },
      { type: "separator" },
      {
        label: "Open links in built-in browser",
        type: "checkbox",
        checked: browserSettings().openLinksInBuiltIn,
        click: (item) => void updateBrowserSettings({ openLinksInBuiltIn: item.checked }),
      },
      {
        label: "Manage allowed sites…",
        click: () => menuWindow.webContents.send(BROWSER_PANEL_SHOW_ALLOWED_SITES_EVENT),
      },
      { type: "separator" },
      { label: "Clear browsing data…", click: () => void clearBrowsingData(menuWindow) },
    ]).popup({ window: menuWindow, x: Math.round((Number(position?.x) || 0) * zoom), y: Math.round((Number(position?.y) || 0) * zoom) });
  });
}

function desktopLayoutItem(tab: Tab | undefined): MenuItemConstructorOptions {
  const url = tab && !tab.blank ? tab.view.webContents.getURL() : "";
  const site = /^https?:/i.test(url) ? normalizeSite(url) : null;
  return {
    label: site ? `AI works on ${site} at desktop width` : "AI works on this site at desktop width",
    type: "checkbox",
    enabled: site !== null,
    checked: site !== null && desktopLayoutFor(url),
    click: (item) => void switchDesktopLayout(url, item.checked),
  };
}

/** The person's switch for a site: pages of it the AI is using now change at once. */
export async function switchDesktopLayout(url: string, on: boolean): Promise<void> {
  if (!(await setDesktopLayout(url, on))) return;
  for (const tab of tabs) {
    const cdp = existingCdp(tab.view.webContents);
    if (cdp && !tab.blank) await cdp.setSiteDesktop(desktopLayoutFor(tab.view.webContents.getURL())).catch(() => undefined);
  }
}

async function saveScreenshot(window: BrowserWindow): Promise<void> {
  const tab = activeTab();
  if (!tab || tab.blank) return;
  const image = await tab.view.webContents.capturePage();
  const name = (tab.view.webContents.getTitle() || "screenshot").replace(/[\\/:*?"<>|]+/g, " ").trim().slice(0, 80);
  const { canceled, filePath } = await dialog.showSaveDialog(window, {
    defaultPath: join(app.getPath("downloads"), `${name || "screenshot"}.png`),
    filters: [{ name: "PNG image", extensions: ["png"] }],
  });
  if (!canceled && filePath) await writeFile(filePath, image.toPNG());
}

/** A link clicked in the app's own pages (a chat message, say): into a
 * tab of the Browser panel, or the user's own browser if they've turned
 * that off. The app window itself never navigates away. */
/** The AI's use of the browser, to every window: the panel may be in one
 * of its own, and the main window still answers `open`. */
export function sendAgentEvent(payload: Record<string, unknown>): void {
  for (const window of BrowserWindow.getAllWindows()) {
    if (!window.isDestroyed()) window.webContents.send(BROWSER_AGENT_EVENT, payload);
  }
}

export function openLinkFromApp(url: string): void {
  if (!/^https?:\/\//i.test(url)) {
    if (/^mailto:/i.test(url)) void shell.openExternal(url);
    return;
  }
  if (!browserSettings().openLinksInBuiltIn || !win || win.isDestroyed()) {
    void shell.openExternal(url);
    return;
  }
  if (tabLimitReached()) void ensureActiveTab().view.webContents.loadURL(url).catch(() => undefined);
  else selectTab(createTab(url).id);
  win.webContents.send(BROWSER_AGENT_EVENT, { open: true });
}

async function clearBrowsingData(window: BrowserWindow): Promise<boolean> {
  const { response } = await dialog.showMessageBox(window, {
    type: "question",
    buttons: ["Clear", "Cancel"],
    defaultId: 1,
    cancelId: 1,
    message: "Clear Coscribe's browsing data?",
    detail: "This signs you out of every site in Coscribe's browser by clearing its cookies and site data. Your own browser isn't affected.",
  });
  if (response !== 0) return false;
  await tabSession().clearStorageData();
  for (const tab of tabs) if (!tab.blank) tab.view.webContents.reload();
  return true;
}
