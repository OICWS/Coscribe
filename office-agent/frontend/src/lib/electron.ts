import type { UiLanguage } from "./i18n";
/** True when running inside the Electron desktop shell's window, checked
 * via the `coscribeDesktop` object exposed by that shell's own preload
 * script (`office-agent-desktop/src/preload/index.ts`) through
 * `contextBridge` -- present only there, never in a plain browser tab or
 * inside the (parallel, being phased out) Tauri shell. */
export function isElectron(): boolean {
  return typeof window !== "undefined" && "coscribeDesktop" in window;
}

/** True where the shell can print a page to PDF itself, with no print dialog. */
export function canPrintToPdf(): boolean {
  return isElectron() && typeof window.coscribeDesktop.printToPdf === "function";
}

/** The page as it is now, printed to an A4 PDF. */
export async function printToPdf(): Promise<Uint8Array> {
  const print = window.coscribeDesktop.printToPdf;
  if (!print) throw new Error("This app cannot save a PDF itself");
  return print();
}

export function linkPreference() {
  return isElectron() ? window.coscribeDesktop.openLinksInBuiltIn : undefined;
}

/** True where the shell can clear its browser's cookies and site data. */
export function canClearBrowsingData(): boolean {
  return isElectron() && typeof window.coscribeDesktop.clearBrowsingData === "function";
}

/** Asks the person in the shell's own dialog; true once the data is cleared. */
export async function clearBrowsingData(): Promise<boolean> {
  return (await window.coscribeDesktop.clearBrowsingData?.()) ?? false;
}

/** A sign-in the person typed in the Browser panel, offered for saving (decision 0064). */
export type BrowserLoginOffer = { threadId: string; host: string; username: string; password: string };
export const onBrowserLoginOffer = (callback: (offer: BrowserLoginOffer) => void): (() => void) =>
  (isElectron() && window.coscribeDesktop.onBrowserLoginOffer?.(callback)) || (() => undefined);

/** Native OS folder picker (Electron only). Returns the chosen absolute
 * path, or null if the user cancelled. See tauri.ts's pickFolderNative
 * for the equivalent Tauri call -- desktop.ts dispatches between the two
 * so callers don't need to branch themselves. */
export async function pickFolderNative(): Promise<string | null> {
  return window.coscribeDesktop.pickFolder();
}

export interface PickFileOptions {
  title?: string;
  filters?: { name: string; extensions: string[] }[];
}

/** The native file picker, or null where the shell is older than it. */
export function nativeFilePicker(): ((options?: PickFileOptions) => Promise<string | null>) | null {
  const pick = isElectron() ? window.coscribeDesktop.pickFile : undefined;
  return pick ? (options) => pick(options) : null;
}

/** Physical/CSS-pixel rect for the Browser panel's native
 * `WebContentsView` (Electron migration Phase 2). Unlike tauri.ts's own
 * `PanelRect` (a top-level OS window's screen position, always physical
 * pixels), `WebContentsView.setBounds()` takes coordinates relative to
 * the *parent window's own content area*, in the same CSS-pixel space
 * `getBoundingClientRect()` already returns -- no devicePixelRatio/
 * innerPosition() math needed at all, see BrowserPanel.tsx's electron
 * branch for the resulting much simpler rect computation. */
export interface BrowserPanelRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export async function browserPanelOpen(rect: BrowserPanelRect): Promise<void> {
  await window.coscribeDesktop.browserPanelOpen(rect);
}

export async function browserPanelReposition(rect: BrowserPanelRect): Promise<void> {
  await window.coscribeDesktop.browserPanelReposition(rect);
}

export async function browserPanelClose(): Promise<void> {
  await window.coscribeDesktop.browserPanelClose();
}

export async function browserPanelNavigate(url: string): Promise<void> {
  await window.coscribeDesktop.browserPanelNavigate(url);
}

export async function browserPanelBack(): Promise<void> {
  await window.coscribeDesktop.browserPanelBack();
}

export async function browserPanelForward(): Promise<void> {
  await window.coscribeDesktop.browserPanelForward();
}

export async function browserPanelReload(): Promise<void> {
  await window.coscribeDesktop.browserPanelReload();
}

export interface BrowserTab {
  activity?: "working" | "waiting";
  userControlled?: boolean;
  id: number;
  title: string;
  url: string;
  favicon: string | null;
  loading: boolean;
  canGoBack: boolean;
  canGoForward: boolean;
  loadError: string | null;
}

export interface BrowserTabsPayload {
  tabs: BrowserTab[];
  activeId: number | null;
}

/** From the desktop app while coscribe's AI uses the browser: `open`
 * asks for the panel to be shown, `busy` brackets each step. */
export interface BrowserAgentPayload {
  open?: boolean;
  busy?: boolean;
  threadId?: string;
  action?: string;
  tabId?: number;
}

export async function browserPanelNewTab(): Promise<void> {
  await window.coscribeDesktop.browserPanelNewTab();
}

export async function browserPanelSelectTab(id: number): Promise<void> {
  await window.coscribeDesktop.browserPanelSelectTab(id);
}

export async function browserPanelCloseTab(id: number): Promise<void> {
  await window.coscribeDesktop.browserPanelCloseTab(id);
}

export type BrowserTabAction = "close" | "closeOthers" | "closeRight" | "closeAll" | "moveLeft" | "moveRight" | "openExternal";

export async function browserPanelTabAction(id: number, action: BrowserTabAction): Promise<void> {
  await window.coscribeDesktop.browserPanelTabAction(id, action);
}

export async function browserPanelDefaultBrowserName(id: number): Promise<string> {
  return (await window.coscribeDesktop.browserPanelDefaultBrowserName?.(id)) ?? "";
}

export interface BrowserPageCapture {
  dataUrl: string;
  title: string;
  url: string;
}

/** A screenshot of the active tab, or null for an empty tab. */
export async function browserPanelCapture(): Promise<BrowserPageCapture | null> {
  return (await window.coscribeDesktop.browserPanelCapture?.()) as BrowserPageCapture | null;
}

/** Shows `group`'s tabs (a conversation's) in the panel. */
export async function browserPanelViewGroup(group: string): Promise<void> {
  await window.coscribeDesktop.browserPanelViewGroup?.(group);
}

/** Hides the live page so the panel can show its own drawing layer there. */
export async function browserPanelSetViewHidden(hidden: boolean): Promise<void> {
  await window.coscribeDesktop.browserPanelSetViewHidden?.(hidden);
}

export type ChatSite = { threadId: string; host: string };
export type BrowserPermissionRequest = ChatSite & { requestId: number };

export type BrowserPermissionAnswer = "once" | "always" | "deny";

export function onBrowserPermission(callback: (request: BrowserPermissionRequest) => void): () => void {
  if (!window.coscribeDesktop?.onBrowserPermission) return () => {};
  const stop = window.coscribeDesktop.onBrowserPermission(callback as (payload: unknown) => void);
  // One may already be waiting from before this subscribed.
  void window.coscribeDesktop.requestPendingBrowserPermission?.();
  return stop;
}

export async function answerBrowserPermission(requestId: number, answer: BrowserPermissionAnswer | "workspace"): Promise<void> {
  await window.coscribeDesktop.answerBrowserPermission?.(requestId, answer);
}

export async function getAllowedSites(): Promise<string[]> {
  return (await window.coscribeDesktop.getAllowedSites?.()) ?? [];
}

export async function setAllowedSites(sites: string[]): Promise<string[]> {
  return (await window.coscribeDesktop.setAllowedSites?.(sites)) ?? [];
}

export function onShowAllowedSites(callback: () => void): () => void {
  return window.coscribeDesktop?.onShowAllowedSites?.(callback) ?? (() => {});
}

export function browserPanelShowMenu(x: number, y: number): void {
  window.coscribeDesktop.browserPanelShowMenu?.(x, y);
}

export async function browserPanelOpenExternal(): Promise<void> {
  await window.coscribeDesktop.browserPanelOpenExternal();
}

export function onBrowserPanelTabs(callback: (payload: BrowserTabsPayload) => void): () => void {
  return window.coscribeDesktop.onBrowserPanelTabs(callback as (payload: unknown) => void);
}

/** A no-op outside the desktop app, where there's no built-in browser. */
export function onBrowserAgent(callback: (payload: BrowserAgentPayload) => void): () => void {
  if (!isElectron() || !window.coscribeDesktop.onBrowserAgent) return () => {};
  return window.coscribeDesktop.onBrowserAgent(callback as (payload: unknown) => void);
}

/** Element-picking, Electron migration Phase 3. Unlike the non-desktop
 * canvas path's own hoverElement (React state driving a React-rendered
 * overlay), there is no hover-rect data to read back here at all -- the
 * highlight is drawn directly inside the live page's own DOM by
 * browserPanelContent.ts (this window's React can't paint on top of a
 * natively-composited child view either way), so this side only ever
 * needs to turn pick mode on/off and receive the final committed pick. */
export interface BrowserPanelPickedPayload {
  screenshot: string;
  text: string;
  tag: string;
}

export async function browserPanelSetPickMode(enabled: boolean): Promise<void> {
  await window.coscribeDesktop.browserPanelSetPickMode(enabled);
}

export function onBrowserPanelPicked(callback: (payload: BrowserPanelPickedPayload) => void): () => void {
  return window.coscribeDesktop.onBrowserPanelPicked(callback);
}

/** The OS the desktop shell runs on when it draws its own title bar, or
 * null in a browser tab or a shell from before the title bar moved into
 * the page. */
export function titleBarPlatform(): string | null {
  return isElectron() ? (window.coscribeDesktop.platform ?? null) : null;
}

export function showAppMenu(x: number, y: number): void {
  window.coscribeDesktop?.showAppMenu?.(x, y);
}

export function setUiLanguage(lang: UiLanguage): void {
  window.coscribeDesktop?.setUiLanguage?.(lang);
}

export function setThemeSource(theme: "system" | "light" | "dark"): void {
  window.coscribeDesktop?.setThemeSource?.(theme);
}

export function setTitleBarColors(color: string, symbolColor: string): void {
  window.coscribeDesktop?.setTitleBarColors?.(color, symbolColor);
}

export function setSessionBusy(busy: boolean): void {
  window.coscribeDesktop?.setSessionBusy?.(busy);
}

export function requestAttention(): void {
  window.coscribeDesktop?.requestAttention?.();
}

export function onShowShortcuts(callback: () => void): void {
  window.coscribeDesktop?.onShowShortcuts?.(callback);
}

declare global {
  interface Window {
    coscribeDesktop: {
      platform?: string;
      changeInterfaceZoom?(request: "sync" | "in" | "out" | number): void;
      onInterfaceZoom?(callback: (state: { percent: number; notify: boolean }) => void): () => void;
      readUiPreference?: (key: string) => string | null | undefined;
      writeUiPreference?: (key: string, value: string) => boolean;
      setUiArtifactPin?: (id: string, pinned: boolean) => string | undefined;
      showAppMenu?(x: number, y: number): void;
      setTitleBarColors?(color: string, symbolColor: string): void;
      setUiLanguage?(lang: UiLanguage): void;
      setThemeSource?(theme: string): void;
      setSessionBusy?(busy: boolean): void;
      requestAttention?(): void;
      setTitleBarHeight?(height: number): void;
      openPanelWindow?(request: unknown): Promise<void>;
      focusPanelWindow?(panel: string): Promise<void>;
      listPanelWindows?(): Promise<string[]>;
      sendPanelWindowState?(panel: string, state: unknown): void;
      onPanelWindowAction?(callback: (payload: unknown) => void): () => void;
      onPanelWindowClosed?(callback: (payload: unknown) => void): () => void;
      onPanelWindowState?(callback: (payload: unknown) => void): () => void;
      sendPanelWindowAction?(action: unknown): void;
      dockPanelWindow?(): void;
      setPanelWindowPinned?(pinned: boolean): Promise<boolean>;
      onShowShortcuts?(callback: () => void): void;
      pickFolder(): Promise<string | null>;
      pickFile?(options?: PickFileOptions): Promise<string | null>;
      printToPdf?(): Promise<Uint8Array>;
      openLinksInBuiltIn?(enabled?: boolean): Promise<boolean>;
      clearBrowsingData?(): Promise<boolean>;
      onBrowserLoginOffer?(callback: (offer: BrowserLoginOffer) => void): () => void;
      browserPanelOpen(rect: BrowserPanelRect): Promise<void>;
      browserPanelReposition(rect: BrowserPanelRect): Promise<void>;
      browserPanelClose(): Promise<void>;
      browserPanelNavigate(url: string): Promise<void>;
      browserPanelBack(): Promise<void>;
      browserPanelForward(): Promise<void>;
      browserPanelReload(): Promise<void>;
      browserPanelNewTab(): Promise<void>;
      browserPanelSelectTab(id: number): Promise<void>;
      browserPanelCloseTab(id: number): Promise<void>;
      browserPanelTabAction(id: number, action: BrowserTabAction): Promise<void>;
      browserPanelDefaultBrowserName?(id: number): Promise<string>;
      browserPanelOpenExternal(): Promise<void>;
      browserPanelShowMenu?(x: number, y: number): void;
      browserPanelCapture?(): Promise<unknown>;
      onBrowserPermission?(callback: (payload: unknown) => void): () => void;
      answerBrowserPermission?(requestId: number, answer: string): Promise<void>;
      requestPendingBrowserPermission?(): Promise<void>;
      getChatSiteGrants?(): Promise<ChatSite[]>;
      revokeChatSiteGrant(threadId: string, host: string): Promise<void>;
      getAllowedSites?(): Promise<string[]>;
      setAllowedSites?(sites: string[]): Promise<string[]>;
      onShowAllowedSites?(callback: () => void): () => void;
      browserPanelSetViewHidden?(hidden: boolean): Promise<void>;
      browserPanelViewGroup?(group: string): Promise<void>;
      onBrowserPanelTabs(callback: (payload: unknown) => void): () => void;
      browserPanelTakeOver(id: number, enabled: boolean): Promise<void>;
      onBrowserAgent?(callback: (payload: unknown) => void): () => void;
      browserPanelSetPickMode(enabled: boolean): Promise<void>;
      onBrowserPanelPicked(callback: (payload: BrowserPanelPickedPayload) => void): () => void;
    };
  }
}

export async function browserPanelTakeOver(id: number, enabled: boolean): Promise<void> {
  await window.coscribeDesktop.browserPanelTakeOver(id, enabled);
}
