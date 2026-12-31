/**
 * The DevTools protocol, spoken in-process through `webContents.debugger`
 * to the tabs coscribe's AI works in. It is what reads pages and frames
 * (an isolated world in each), and what catches the things plain page
 * scripts can't: alert/confirm dialogs, file choosers, and iframes from
 * other sites, which run in processes of their own. No port is opened --
 * the same reason browserAgent.ts gives for the command channel.
 *
 * Attached on a tab's first AI step, not before: a tab the user only
 * browses keeps behaving exactly as a plain one.
 */

import type { WebContents } from "electron";
import { browserOperation, running } from "./browserAgentSteps";
import { pageAgent } from "./browserAgentPage";
import { pageText, pictureWidth } from "./browserAgentLook";
import { t } from "./uiLanguage";

const WORLD_NAME = "coscribe-agent";
const EVAL_TIMEOUT_MS = 20_000;
// A step is done once the requests it set off have finished and none has
// started for this long -- pages like SAP's WebGUI swap in their content
// by script, with no page load to wait for.
const IDLE_QUIET_MS = 500;
const IDLE_MAX_MS = 8000;
// Streams that stay open by design never finish.
const LONG_LIVED = new Set(["EventSource", "WebSocket", "Ping"]);
// The width a laptop's browser window gives a page: a desktop layout, and
// wide enough for the toolbars of SAP's WebGUI and sites like it.
const DESKTOP_LAYOUT_WIDTH = 1280;
// Past this a page that still clips is beyond any screen it was made for.
const MAX_LAYOUT_WIDTH = 2560;

export type BrowserViewport = Readonly<{ width: number; height: number }>;

export interface PageDialog {
  type: string;
  message: string;
  sessionId?: string;
}

/** A frame the AI can act in: the tab's main frame or an iframe reached
 * from a snapshot. `session` is the CDP session of the process it runs in
 * (undefined for the tab's own). */
export interface AgentFrame {
  key: string;
  frameId: string;
  session?: string;
  parent?: AgentFrame;
  /** Which iframe of the parent's latest snapshot holds it. */
  index: number;
}

interface FileChooser {
  backendNodeId: number;
  session?: string;
  multiple: boolean;
}

type EvalResult = { result?: { value?: unknown; objectId?: string; description?: string }; exceptionDetails?: ExceptionDetails };
interface ExceptionDetails {
  text?: string;
  exception?: { description?: string; value?: unknown };
}

function exceptionMessage(details: ExceptionDetails): string {
  const raw = details.exception?.description ?? String(details.exception?.value ?? details.text ?? "Script error");
  // Just the sentence the model can act on, not the stack.
  return raw.split("\n")[0].replace(/^(Uncaught )?Error:\s*/, "");
}

/** A file the page downloaded during the AI's steps, saved without asking. */
export interface Download {
  tabIds?: number[];
  path: string;
  /** The name the site gave it, before any " (1)" to avoid a clash. */
  name: string;
  state: "progressing" | "completed" | "cancelled" | "interrupted";
  /** Told to the model as started / as finished. */
  announced: boolean;
  reported: boolean;
  /** Taken by a WaitForPage(download): the step that started a quick
   * download reports it, and a wait right after must still find it. */
  claimed: boolean;
  finishedAt: number;
}

export class TabCdp {
  dialog: PageDialog | null = null;
  chooser: FileChooser | null = null;
  /** What a page started dragging while drags were intercepted (browserAgentDrag.ts). */
  dragData: unknown = null;
  /** Page pixels per pixel of the last picture the model saw (browserAgentLook.ts). */
  lookScale = 1;
  /** Where the conversation driving this tab wants its downloads. */
  downloadDir = "";
  /** The conversation (or workflow run) whose steps last drove this tab. */
  threadId = "";
  /** When the AI's current (or latest) step began, and ended. */
  stepStarted = 0;
  stepEnded = 0;
  /** Requests in flight on the tab's own frame, by id, with when they began. */
  private requests = new Map<string, number>();
  readonly main: AgentFrame = { key: "", frameId: "", index: -1 };
  /** Frames by key ("f1"), and keys by frame id, so a frame keeps its key
   * (and its refs stay "f1e3") across snapshots. */
  private frames = new Map<string, AgentFrame>();
  private keys = new Map<string, string>();
  private nextKey = 1;
  /** Session of each cross-process iframe, by its frame (target) id. */
  private sessions = new Map<string, string>();
  private contexts = new Map<string, number>();

  constructor(private readonly wc: WebContents) {
    wc.debugger.on("message", (_event, method: string, params: Record<string, unknown>, sessionId?: string) =>
      this.onEvent(method, params, sessionId || undefined),
    );
    wc.debugger.on("detach", () => this.reset());
  }

  private reset(): void {
    this.layoutKey = "";
    this.dialog = null;
    this.chooser = null;
    this.sessions.clear();
    this.contexts.clear();
    this.requests.clear();
  }

  /** Whether an AI turn or run is using the tab, until it ends
   * (browserPanel's releaseTabs). */
  driving = false;
  private turn = 0;

  /** A stop can arrive while the debugger is still attaching. That pending
   * drive must not lock the page after its turn has ended. */
  release(panel: BrowserViewport): void {
    this.turn++;
    if (!this.driving) return;
    this.driving = false;
    // Background pages remain attached off-window. A second override at the
    // panel size would leave Chromium's old native size behind on reveal.
    void this.fit(false, panel).catch(() => undefined);
  }
  /** Whether a saved workflow's run is using the tab (drive). */
  private run = false;
  /** Whether this step's page gets the desktop layout: a run's always does. */
  private desktop = false;
  /** How wide widenTo made the page for this turn or run. */
  private widened = 0;
  private viewport?: BrowserViewport;
  get lockedViewport(): BrowserViewport | undefined {
    return this.driving ? this.viewport : undefined;
  }

  /** A fractional display scale can round a requested size to a different
   * CSS pixel. Never guess a target in another layout. */
  async verifyViewport(): Promise<void> {
    const expected = this.lockedViewport;
    if (!expected || this.dialog) return;
    const actual = await this.agent<BrowserViewport>(this.main, "viewport", {}, pageText);
    if (actual.width !== expected.width || actual.height !== expected.height) {
      const size = (v: BrowserViewport) => `${v.width} × ${v.height}`;
      throw new Error(t("viewportMismatch").replace("{expected}", size(expected)).replace("{actual}", size(actual)));
    }
  }

  private layoutKey = "";
  private lastFit: { hidden: boolean; panel: { width: number; height: number } } | null = null;

  /** A run keeps its CSS viewport even if the panel happens to match it.
   * During takeover Chromium scales both the picture and pointer input so
   * the person can reach controls outside the panel without reflowing it. */
  async fit(hidden: boolean, panel: BrowserViewport, takeover = false): Promise<void> {
    if (!this.driving) {
      this.widened = 0;
      if (this.viewport) this.lookScale = 1;
      this.viewport = undefined;
    }
    const fixed = this.lockedViewport;
    if (!this.wc.debugger.isAttached() || (!fixed && (panel.width <= 0 || panel.height <= 0))) return;
    this.lastFit = { hidden, panel };
    const { width, height } = fixed ?? { width: Math.max(panel.width, this.floor()), height: panel.height };
    const natural = !fixed && !hidden && width === panel.width;
    const scale = fixed && takeover ? Math.min(1, panel.width / width, panel.height / height) : 1;
    const key = natural ? "natural" : `${width}x${height}@${scale}`;
    if (key === this.layoutKey) return;
    this.layoutKey = key;
    try {
      if (natural) {
        await this.send("Emulation.clearDeviceMetricsOverride");
      } else {
        await this.send("Emulation.setDeviceMetricsOverride", { width, height, scale, deviceScaleFactor: 0, mobile: false });
      }
    } catch (error) {
      if (this.layoutKey === key) this.layoutKey = "";
      throw error;
    }
  }

  /** The least width the AI's work needs now; 0 when nobody drives the tab. */
  private floor(): number {
    if (!this.driving) return 0;
    return Math.max(this.widened, this.desktop ? DESKTOP_LAYOUT_WIDTH : 0);
  }

  /** Lays the page out wide enough to show what ends `right` px from its
   * left edge, up to MAX_LAYOUT_WIDTH; false if it can't grow. */
  async widenTo(right: number): Promise<boolean> {
    const width = Math.min(Math.ceil(right) + 40, MAX_LAYOUT_WIDTH);
    if (this.lockedViewport || !this.driving || !this.lastFit || width <= Math.max(this.floor(), this.lastFit.panel.width)) return false;
    this.widened = width;
    await this.fit(this.lastFit.hidden, this.lastFit.panel);
    return true;
  }

  /** The person switched the page's site to or from the desktop layout,
   * maybe while the AI uses it. */
  async setSiteDesktop(on: boolean): Promise<void> {
    this.desktop = this.run || on;
    if (this.lastFit && !this.lockedViewport) await this.fit(this.lastFit.hidden, this.lastFit.panel);
  }

  /** An AI step of conversation or run `threadId` is about to act on the
   * tab: `run` when it is a saved workflow's, `siteDesktop` when the page's
   * site is switched to the desktop layout (fit). */
  async drive(threadId: string, downloadDir: unknown, hidden: boolean, panel: BrowserViewport, run = false, siteDesktop = false, viewport?: BrowserViewport): Promise<void> {
    if (viewport && (!Number.isInteger(viewport.width) || !Number.isInteger(viewport.height)
      || viewport.width < 320 || viewport.width > 3840 || viewport.height < 240 || viewport.height > 2160)) {
      throw new Error("Invalid browser viewport for this run.");
    }
    this.stepStarted = Date.now();
    this.threadId = threadId;
    if (typeof downloadDir === "string") this.downloadDir = downloadDir;
    // With the window in the tray the page would count as hidden, and a
    // hidden page takes no clicks: a scheduled run would fail at its first.
    this.wc.setBackgroundThrottling(false);
    const turn = this.turn;
    await this.ensure();
    if (turn !== this.turn || running.stop) throw new Error("Stopped by the user.");
    if (viewport && !this.lockedViewport) {
      this.viewport = { ...viewport };
      // A replay can click before taking a new picture. Never use the previous run's scale.
      this.lookScale = viewport.width / pictureWidth(viewport.width);
    }
    this.driving = true;
    this.run = run;
    this.desktop = run || siteDesktop;
    await this.fit(hidden, panel);
    if (turn !== this.turn || running.stop) throw new Error("Stopped by the user.");
  }

  send<T = Record<string, unknown>>(method: string, params: Record<string, unknown> = {}, session?: string): Promise<T> {
    if (running.stop) return Promise.reject(new Error("Stopped by the user."));
    return browserOperation(this.wc.debugger.sendCommand(method, params, session) as Promise<T>);
  }

  async ensure(): Promise<void> {
    const dbg = this.wc.debugger;
    if (!dbg.isAttached()) {
      // Opening DevTools on the tab detaches us; the next step re-attaches.
      dbg.attach("1.3");
      this.reset();
      await this.enable();
      // The tab's own frame keeps its id across navigations; asked once, as
      // the renderer can't answer while a dialog holds the page.
      const tree = await this.send<{ frameTree: { frame: { id: string } } }>("Page.getFrameTree");
      this.main.frameId = tree.frameTree.frame.id;
    }
  }

  private async enable(session?: string): Promise<void> {
    await this.send("Page.enable", {}, session);
    if (!session) await this.send("Network.enable", { maxTotalBufferSize: 1_000_000, maxResourceBufferSize: 100_000 });
    await this.send("Target.setAutoAttach", { autoAttach: true, waitForDebuggerOnStart: false, flatten: true }, session);
  }

  private onEvent(method: string, params: Record<string, unknown>, session?: string): void {
    if (method === "Page.javascriptDialogOpening") {
      this.dialog = {
        type: String(params.type),
        message: String(params.message ?? ""),
        sessionId: session,
      };
    } else if (method === "Page.javascriptDialogClosed") {
      this.dialog = null;
    } else if (method === "Page.fileChooserOpened") {
      this.chooser = {
        backendNodeId: Number(params.backendNodeId),
        session,
        multiple: params.mode === "selectMultiple",
      };
    } else if (method === "Input.dragIntercepted") {
      this.dragData = params.data;
    } else if (method === "Network.requestWillBeSent" && !session) {
      if (!LONG_LIVED.has(String(params.type))) this.requests.set(String(params.requestId), Date.now());
    } else if ((method === "Network.loadingFinished" || method === "Network.loadingFailed") && !session) {
      this.requests.delete(String(params.requestId));
    } else if (method === "Target.attachedToTarget") {
      const info = params.targetInfo as { targetId: string; type: string };
      const child = String(params.sessionId);
      if (info.type === "iframe") {
        this.sessions.set(info.targetId, child);
        void this.enable(child).catch(() => undefined);
      }
    } else if (method === "Target.detachedFromTarget") {
      for (const [frameId, s] of this.sessions) if (s === params.sessionId) this.sessions.delete(frameId);
    } else if (method === "Page.frameNavigated" || method === "Page.frameDetached") {
      const frame = (params.frame as { id?: string } | undefined)?.id ?? String(params.frameId ?? "");
      for (const key of this.contexts.keys()) if (key.endsWith(`/${frame}`)) this.contexts.delete(key);
      if (frame === this.main.frameId) {
        this.frames.clear();
        this.keys.clear();
      }
    }
  }

  private contextKey(frame: AgentFrame): string {
    return `${frame.session ?? ""}/${frame.frameId}`;
  }

  private async context(frame: AgentFrame): Promise<number> {
    const key = this.contextKey(frame);
    const known = this.contexts.get(key);
    if (known !== undefined) return known;
    const { executionContextId } = await this.send<{ executionContextId: number }>(
      "Page.createIsolatedWorld",
      { frameId: frame.frameId, worldName: WORLD_NAME },
      frame.session,
    );
    this.contexts.set(key, executionContextId);
    return executionContextId;
  }

  /** Runs `expression` in the frame's isolated world; by value unless
   * `asObject`, which returns a remote object id instead. */
  async evaluate(frame: AgentFrame, expression: string, asObject = false): Promise<EvalResult["result"]> {
    for (let attempt = 0; ; attempt++) {
      const contextId = await this.context(frame);
      try {
        const reply = await this.send<EvalResult>(
          "Runtime.evaluate",
          { expression, contextId, returnByValue: !asObject, awaitPromise: true, timeout: EVAL_TIMEOUT_MS },
          frame.session,
        );
        if (reply.exceptionDetails) throw new Error(exceptionMessage(reply.exceptionDetails));
        return reply.result;
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        // The world goes with the document it was made in.
        if (attempt === 0 && /context/i.test(message) && /(find|destroyed|not found)/i.test(message)) {
          this.contexts.delete(this.contextKey(frame));
          continue;
        }
        throw err instanceof Error ? err : new Error(message);
      }
    }
  }

  async agent<T>(frame: AgentFrame, action: string, args: Record<string, unknown> = {}, fn: typeof pageAgent = pageAgent): Promise<T> {
    const code = `(${fn.toString()})(${JSON.stringify(action)}, ${JSON.stringify(args)})`;
    return (await this.evaluate(frame, code))?.value as T;
  }

  /** The frame shown by iframe number `index` of `parent`'s latest snapshot. */
  async childFrame(parent: AgentFrame, index: number): Promise<AgentFrame | null> {
    const handle = await this.evaluate(parent, `window.__coscribeAgent?.frames?.[${index}] ?? null`, true);
    if (!handle?.objectId) return null;
    const { node } = await this.send<{ node: { frameId?: string } }>(
      "DOM.describeNode",
      { objectId: handle.objectId },
      parent.session,
    );
    const frameId = node.frameId;
    if (!frameId) return null;
    let key = this.keys.get(frameId);
    if (!key) {
      key = `f${this.nextKey++}`;
      this.keys.set(frameId, key);
    }
    const frame: AgentFrame = { key, frameId, session: this.sessions.get(frameId) ?? parent.session, parent, index };
    this.frames.set(key, frame);
    return frame;
  }

  frame(key: string): AgentFrame {
    if (!key) return this.main;
    const frame = this.frames.get(key);
    if (!frame) throw new Error(`No frame ${key} on this page any more -- call ReadPage again.`);
    return frame;
  }

  /** The remote object for element `ref` in `frame`, for DOM commands. */
  async element(frame: AgentFrame, ref: string): Promise<string> {
    const handle = await this.evaluate(
      frame,
      `(() => { const el = window.__coscribeAgent?.refs.get(${JSON.stringify(ref)})?.deref();
        if (!el || !el.isConnected) throw new Error("No element with that ref on this page any more -- call ReadPage again.");
        return el; })()`,
      true,
    );
    if (!handle?.objectId) throw new Error(`No element with ref ${ref}.`);
    return handle.objectId;
  }

  /** Waits until the requests started since the current step began have
   * finished and none has started for a moment, or a dialog opens, or
   * IDLE_MAX_MS passes (a page may poll forever). */
  async idle(): Promise<void> {
    const deadline = Date.now() + IDLE_MAX_MS;
    let quietSince = Date.now();
    // A long poll never reports back; don't keep it forever.
    for (const [id, began] of this.requests) if (began < deadline - 10 * 60_000) this.requests.delete(id);
    while (Date.now() < deadline && !this.dialog) {
      let busy = false;
      for (const began of this.requests.values()) if (began >= this.stepStarted) busy = true;
      if (busy) quietSince = Date.now();
      else if (Date.now() - quietSince >= IDLE_QUIET_MS) return;
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
  }

  /** Waits for `command`, or until the page puts up a dialog: a dialog
   * holds the page -- and any command waiting on it -- until someone
   * answers it. Undefined in that case. */
  private async unlessDialog<T>(command: Promise<T>): Promise<T | undefined> {
    let done = false;
    let value: T | undefined;
    let error: unknown;
    void command.then(
      (v) => {
        done = true;
        value = v;
      },
      (err: unknown) => {
        done = true;
        error = err;
      },
    );
    while (!done && !this.dialog) await new Promise((resolve) => setTimeout(resolve, 20));
    if (error) throw error instanceof Error ? error : new Error(String(error));
    return value;
  }

  async input(method: string, params: Record<string, unknown>): Promise<void> {
    await this.unlessDialog(this.send(method, params));
  }

  async handleDialog(accept: boolean): Promise<PageDialog> {
    const dialog = this.dialog;
    if (!dialog) throw new Error("No dialog is open on this page.");
    await this.send("Page.handleJavaScriptDialog", { accept }, dialog.sessionId);
    // Electron shows its own message box for the dialog too, and closes it
    // only on this internal event (lib/browser/api/web-contents.ts); an
    // answer through the protocol would otherwise leave it on screen.
    this.wc.emit("-cancel-dialogs");
    this.dialog = null;
    return dialog;
  }

  async interceptFileChooser(enabled: boolean): Promise<void> {
    const sessions = [undefined, ...this.sessions.values()];
    await Promise.all(
      sessions.map((s) => this.send("Page.setInterceptFileChooserDialog", { enabled }, s).catch(() => undefined)),
    );
  }

  /** Runs `expression` in the page's own main world, as a page script
   * would. `opened` when the script put up a dialog before finishing. */
  async evaluateInPage(expression: string): Promise<{ value?: unknown; opened?: boolean }> {
    const reply = await this.unlessDialog(
      this.send<EvalResult>("Runtime.evaluate", {
        expression,
        returnByValue: true,
        awaitPromise: true,
        userGesture: true,
        timeout: EVAL_TIMEOUT_MS,
      }),
    );
    if (!reply) return { opened: true };
    if (reply.exceptionDetails) throw new Error(exceptionMessage(reply.exceptionDetails));
    const result = reply.result ?? {};
    return { value: "value" in result ? result.value : result.description };
  }
}

const cdps = new WeakMap<WebContents, TabCdp>();

/** The tab's protocol connection if the AI has used the tab, without
 * making one. */
export function existingCdp(wc: WebContents): TabCdp | undefined {
  return cdps.get(wc);
}

export function cdpFor(wc: WebContents): TabCdp {
  let cdp = cdps.get(wc);
  if (!cdp) {
    cdp = new TabCdp(wc);
    cdps.set(wc, cdp);
  }
  return cdp;
}

