import { Activity, useEffect, useEffectEvent, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { createPortal } from "react-dom";
import {
  CloseIcon,
  CursorClickIcon,
  ExternalLinkIcon,
  GlobeIcon,
  MoreIcon,
  PlusIcon,
  ReloadIcon,
  ArrowLeftIcon,
  ArrowRightIcon,
  PencilIcon,
  StopIcon,
} from "./icons";
import { DEFAULT_ENVIRONMENT, EnvironmentDialog } from "./EnvironmentDialog";
import { BrowserAnnotator, type PageCapture } from "./BrowserAnnotator";
import {
  browserPanelBack,
  browserPanelTakeOver,
  browserPanelCapture,
  browserPanelClose,
  browserPanelCloseTab,
  browserPanelForward,
  browserPanelNavigate,
  browserPanelNewTab,
  browserPanelOpen,
  browserPanelOpenExternal,
  browserPanelReload,
  browserPanelReposition,
  browserPanelSelectTab,
  browserPanelSetPickMode,
  browserPanelSetViewHidden,
  browserPanelShowMenu,
  browserPanelViewGroup,
  onBrowserAgent,
  onBrowserPanelPicked,
  onBrowserPanelTabs,
  type BrowserPanelRect,
  type BrowserTab,
  answerBrowserPermission,
  onBrowserPermission,
  onShowAllowedSites,
  type BrowserPermissionAnswer,
  type BrowserPermissionRequest,
} from "../lib/electron";
import { getThreads, setThreadBrowserSite } from "../lib/rest";
import { useOverlayOverlap } from "../lib/useOverlayOverlap";
import { useBackdropOpen } from "../lib/titleBar";
import { PickedPreview, type BrowserCapture, type PickedElement } from "./PickedPreview";
import { useDockPanel } from "./dock";
import { SaveLoginOffer } from "./settings";

// Matches the desktop app's own limit (browserPanel.ts's MAX_TABS).
const MAX_TABS = 16;

const iconButton =
  "flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)] disabled:opacity-35 disabled:hover:bg-transparent";

/** What the address bar shows while not being edited: the page's host
 * and path, without the scheme, as in Chrome's compact omnibox. */
function displayUrl(url: string): string {
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return url;
    const path = parsed.pathname === "/" ? "" : parsed.pathname;
    return `${parsed.host}${path}${parsed.search}`;
  } catch {
    return url;
  }
}

function TabButton({
  tab,
  active,
  onSelect,
  onClose,
}: {
  tab: BrowserTab;
  active: boolean;
  onSelect: () => void;
  onClose: () => void;
}) {
  const [faviconFailed, setFaviconFailed] = useState(false);
  useEffect(() => setFaviconFailed(false), [tab.favicon]);
  const ref = useRef<HTMLDivElement>(null);
  const { hidden } = useDockPanel();
  useEffect(() => {
    if (active && !hidden) ref.current?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [active, hidden]);
  return (
    <div
      role="tab"
      aria-selected={active}
      title={tab.url || tab.title}
      ref={ref}
      className={`@container group flex h-7 max-w-[180px] flex-1 basis-[180px] cursor-default items-center gap-1.5 rounded-lg border px-1.5 text-[13px] ${
        active
          ? "min-w-[56px] border-[var(--border-hover)] bg-[var(--bg)] text-[var(--fg)]"
          : "min-w-[26px] border-transparent text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
      }`}
      onMouseDown={(e) => {
        // Middle-click closes, as in a browser.
        if (e.button === 1) {
          e.preventDefault();
          onClose();
        }
      }}
      onClick={onSelect}
    >
      {tab.loading ? (
        <span className="h-3 w-3 shrink-0 animate-spin rounded-full border-[1.5px] border-[var(--muted)] border-t-transparent" />
      ) : tab.favicon && !faviconFailed ? (
        <img src={tab.favicon} alt="" className="h-3.5 w-3.5 shrink-0" onError={() => setFaviconFailed(true)} />
      ) : (
        <GlobeIcon className="h-3.5 w-3.5 shrink-0" />
      )}
      <span className="min-w-0 flex-1 truncate">{tab.title || "New tab"}</span>
      <button
        type="button"
        aria-label={`Close ${tab.title || "tab"}`}
        className={`${active ? "flex" : "hidden group-hover:flex @max-[80px]:!hidden"} h-5 w-5 shrink-0 items-center justify-center rounded text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]`}
        onClick={(e) => {
          e.stopPropagation();
          onClose();
        }}
      >
        <CloseIcon className="h-3 w-3" />
      </button>
    </div>
  );
}

/** What the desktop app tells the panel: which conversation's tabs it shows
 * (the others keep working unseen), a site asking for permission, and the
 * menu entry that opens the sites of this conversation's workspace. */
function useHostEvents(
  threadId: string,
  setPermission: (r: BrowserPermissionRequest | null) => void,
  setWorkspace: (environmentId: string) => void,
) {
  useLayoutEffect(() => void browserPanelViewGroup(threadId), [threadId]);
  useEffect(() => onBrowserPermission(setPermission), [setPermission]);
  useEffect(
    () =>
      onShowAllowedSites(() => {
        void getThreads()
          .then((threads) => setWorkspace(threads.find((thread) => thread.thread_id === threadId)?.environment ?? DEFAULT_ENVIRONMENT))
          .catch(() => setWorkspace(DEFAULT_ENVIRONMENT));
      }),
    [threadId, setWorkspace],
  );
}

/** Always allow keeps the site in the asking conversation's workspace, which every later step
 * carries to the desktop app; this step goes ahead as allowed for the conversation. */
async function answerAlways(permission: BrowserPermissionRequest): Promise<void> {
  const saved = await setThreadBrowserSite(permission.threadId, permission.host, "allow").catch(() => ({ error: "" }));
  await answerBrowserPermission(permission.requestId, "error" in saved ? "always" : "once");
}

function pageBounds(container: HTMLElement | null): BrowserPanelRect | null {
  const box = container?.getBoundingClientRect();
  if (!box || Math.round(box.width) < 1 || Math.round(box.height) < 1) return null;
  return { x: Math.round(box.left), y: Math.round(box.top), width: Math.round(box.width), height: Math.round(box.height) };
}

function useNativePage(container: RefObject<HTMLDivElement | null>, boundsKey: string, covered: boolean) {
  const previous = useRef<{ key: string; hidden: boolean } | null>(null);
  const sync = useEffectEvent(() => {
    const last = previous.current;
    const rect = covered ? null : pageBounds(container.current);
    const hidden = rect === null;
    const key = rect ? JSON.stringify(rect) : last?.key ?? "";
    if (!last) {
      // Automation waits for Open even when the panel starts behind another tab.
      // Start off screen at the host's default size until there is a real box.
      void browserPanelOpen(rect ?? { x: -1025, y: 0, width: 1024, height: 768 });
    } else if (rect && key !== last.key) {
      void browserPanelReposition(rect);
    }
    // Reposition before revealing the native view, or it can cover another panel.
    if (last?.hidden !== hidden) void browserPanelSetViewHidden(hidden);
    previous.current = { key, hidden };
  });

  useLayoutEffect(() => {
    const observer = new ResizeObserver(sync);
    if (container.current) observer.observe(container.current);
    window.addEventListener("resize", sync);
    return () => {
      window.removeEventListener("resize", sync);
      observer.disconnect();
      previous.current = null;
      void browserPanelClose();
    };
  }, [container]);

  // A move to a box of the same size is no resize, so the observer misses it.
  useLayoutEffect(() => sync(), [boundsKey, covered]);
}

/** The desktop app's Browser panel: real tabs (native views the desktop
 * app lays over the content area below), shared with coscribe's AI,
 * which drives them through the browser tools while the user watches. */
export function DesktopBrowserPanel({
  threadId,
  onSendToChat,
}: {
  threadId: string;
  onSendToChat: (capture: BrowserCapture) => void;
  onStopAgent: () => void;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const addressRef = useRef<HTMLInputElement>(null);
  const [tabs, setTabs] = useState<BrowserTab[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [address, setAddress] = useState("");
  const [editingAddress, setEditingAddress] = useState(false);
  const [pickMode, setPickMode] = useState(false);
  const [picked, setPicked] = useState<PickedElement | null>(null);
  const [agent, setAgent] = useState<{ threadId: string; tabId?: number; busy: boolean } | null>(null);
  const [annotation, setAnnotation] = useState<PageCapture | null>(null);
  const [permission, setPermission] = useState<BrowserPermissionRequest | null>(null);
  const [workspace, setWorkspace] = useState<string | null>(null);
  const dock = useDockPanel();
  // While panels are dragged or a menu is open the live page, drawn by the
  // OS above the window, would cover them: a picture of it stands in.
  const [snapshot, setSnapshot] = useState<string | null>(null);

  const active = tabs.find((t) => t.id === activeId) ?? null;

  useEffect(() => {
    if (!editingAddress) setAddress(active?.url ?? "");
  }, [active?.url, editingAddress]);

  useLayoutEffect(() => {
    const stopTabs = onBrowserPanelTabs((payload) => {
      setTabs(payload.tabs);
      setActiveId(payload.activeId);
    });
    const stopPicked = onBrowserPanelPicked((payload) => {
      setPicked(payload);
      setPickMode(false);
    });
    return () => {
      stopTabs();
      stopPicked();
    };
  }, []);

  const popoverOverlaps = useOverlayOverlap(containerRef);
  const freezePage = !dock.hidden && (dock.frozen || popoverOverlaps);
  useEffect(() => {
    if (!freezePage) {
      setSnapshot(null);
      return;
    }
    let live = true;
    browserPanelCapture()
      .then((capture) => {
        if (live) setSnapshot(capture?.dataUrl ?? "");
      })
      // No picture: the page area just shows empty while it steps aside.
      .catch(() => {
        if (live) setSnapshot("");
      });
    return () => {
      live = false;
    };
  }, [freezePage]);

  useEffect(() => {
    void browserPanelSetPickMode(pickMode && !dock.hidden);
  }, [pickMode, dock.hidden]);

  useEffect(() => {
    return onBrowserAgent((payload) => {
      if (!payload.threadId) return;
      if (payload.busy) setAgent({ threadId: payload.threadId, tabId: payload.tabId, busy: true });
      else if (payload.busy === false) setAgent(null);
    });
  }, []);

  const startAnnotating = async () => {
    const capture = await browserPanelCapture();
    if (!capture) return;
    setPickMode(false);
    setAnnotation(capture);
  };
  const stopAnnotating = () => setAnnotation(null);

  // The live page is a native view drawn over the window; while the
  // drawing layer or any dialog needs that spot, the view steps aside.
  const backdropOpen = useBackdropOpen();
  const viewHidden = annotation !== null || backdropOpen || dock.hidden || snapshot !== null;
  useHostEvents(threadId, setPermission, setWorkspace);
  useNativePage(containerRef, dock.boundsKey, viewHidden);

  // The drawing is of one page at one moment: switching tabs or the AI
  // acting on the page ends it.
  useEffect(() => setAnnotation(null), [activeId]);
  useEffect(() => {
    if (agent?.busy && agent.tabId === activeId) setAnnotation(null);
  }, [agent, activeId]);

  const answerPermission = (answer: BrowserPermissionAnswer) => {
    if (!permission) return;
    void (answer === "always" ? answerAlways(permission) : answerBrowserPermission(permission.requestId, answer));
    setPermission(null);
  };

  const go = () => {
    const url = address.trim();
    if (!url) return;
    void browserPanelNavigate(url);
    setEditingAddress(false);
    addressRef.current?.blur();
  };

  const showEmptyState = !active || !active.url;

  return (
    <div className="relative flex h-full min-h-0 flex-col">
      <div className="flex h-11 shrink-0 items-center gap-1 px-2" {...dock.headerProps}>
        <div
          role="tablist"
          aria-label="Tabs"
          className="flex min-w-0 flex-1 items-center gap-0.5 overflow-x-auto [scrollbar-width:none]"
          onWheel={(e) => {
            // Only a narrow panel overflows, and a mouse wheel has no sideways axis.
            if (e.deltaY) e.currentTarget.scrollLeft += e.deltaY;
          }}
        >
          {tabs.map((tab) => (
            <TabButton
              key={tab.id}
              tab={tab}
              active={tab.id === activeId}
              onSelect={() => void browserPanelSelectTab(tab.id)}
              onClose={() => void browserPanelCloseTab(tab.id)}
            />
          ))}
        </div>
        <button
          type="button"
          title={tabs.length >= MAX_TABS ? `Up to ${MAX_TABS} tabs can be open` : "New tab"}
          aria-label="New tab"
          disabled={tabs.length >= MAX_TABS}
          className={iconButton}
          onClick={() => void browserPanelNewTab()}
        >
          <PlusIcon className="h-4 w-4" />
        </button>
        <button
          type="button"
          title="More"
          aria-label="More browser actions"
          aria-haspopup="menu"
          className={iconButton}
          onClick={(e) => {
            // A native menu: a DOM one would open underneath the page view.
            const box = e.currentTarget.getBoundingClientRect();
            browserPanelShowMenu(box.left, box.bottom + 4);
          }}
        >
          <MoreIcon className="h-4 w-4" />
        </button>
        {dock.controls}
      </div>

      <div className="flex h-10 items-center gap-0.5 px-2 pb-1.5">
        <button type="button" title="Back" aria-label="Back" disabled={!active?.canGoBack} className={iconButton} onClick={() => void browserPanelBack()}>
          <ArrowLeftIcon className="h-4 w-4" />
        </button>
        <button
          type="button"
          title="Forward"
          aria-label="Forward"
          disabled={!active?.canGoForward}
          className={iconButton}
          onClick={() => void browserPanelForward()}
        >
          <ArrowRightIcon className="h-4 w-4" />
        </button>
        <button type="button" title="Reload" aria-label="Reload" disabled={!active?.url} className={iconButton} onClick={() => void browserPanelReload()}>
          <ReloadIcon className="h-[15px] w-[15px]" />
        </button>
        <div className="mx-1 flex h-8 min-w-0 flex-1 items-center rounded-lg border border-[var(--border)] bg-[var(--bg)] focus-within:border-[var(--border-hover)]">
          <input
            ref={addressRef}
            aria-label="Address"
            className={`h-full min-w-0 flex-1 bg-transparent px-2.5 text-[13px] outline-none placeholder:text-[var(--muted)] ${editingAddress ? "text-left" : "text-center"}`}
            placeholder="Type a URL"
            spellCheck={false}
            value={editingAddress ? address : displayUrl(address)}
            onFocus={(e) => {
              setEditingAddress(true);
              requestAnimationFrame(() => {
                if (document.activeElement === e.target) e.target.select();
              });
            }}
            onBlur={() => setEditingAddress(false)}
            onChange={(e) => setAddress(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") go();
              if (e.key === "Escape") {
                setAddress(active?.url ?? "");
                addressRef.current?.blur();
              }
            }}
          />
          <button
            type="button"
            title="Open in your browser"
            aria-label="Open in your browser"
            disabled={!active?.url}
            className="mr-1 flex h-6 w-6 shrink-0 items-center justify-center rounded text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)] disabled:opacity-35"
            onClick={() => void browserPanelOpenExternal()}
          >
            <ExternalLinkIcon className="h-3.5 w-3.5" />
          </button>
        </div>
        <button
          type="button"
          title="Annotate this page and send it to the chat"
          aria-label="Annotate"
          aria-pressed={annotation !== null}
          disabled={!active?.url}
          className={`${iconButton} ${annotation ? "!bg-blue-500/15 !text-blue-600" : ""}`}
          onClick={() => (annotation ? stopAnnotating() : void startAnnotating())}
        >
          <PencilIcon className="h-[15px] w-[15px]" />
        </button>
        <button
          type="button"
          title="Select an element to send to the chat"
          aria-label="Select element"
          aria-pressed={pickMode}
          disabled={!active?.url}
          className={`${iconButton} ${pickMode ? "!bg-[var(--accent)]/15 !text-[var(--accent)]" : ""}`}
          onClick={() => {
            if (annotation) stopAnnotating();
            setPickMode((v) => !v);
          }}
        >
          <CursorClickIcon className="h-4 w-4" />
        </button>
      </div>

      <div className="h-8 shrink-0">
        {(active?.activity || active?.userControlled) && (
          <div className="mx-2 mb-1.5 flex items-center gap-2 rounded-lg bg-[var(--accent)]/10 px-2.5 py-1.5 text-xs text-[var(--fg)]">
            {!active.userControlled && <span className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-[var(--accent)] motion-reduce:animate-none" />}
            <span className="min-w-0 flex-1 truncate">
              {!active.userControlled && (active.activity === "waiting" ? "Waiting for the page…" : "Coscribe is using the browser")}
            </span>
            {active && (
              <button
                type="button"
                className="flex shrink-0 items-center gap-1 rounded-md px-1.5 py-0.5 font-medium hover:bg-[var(--accent)]/15"
                onClick={() => { if (activeId !== null) void browserPanelTakeOver(activeId, !active?.userControlled); }}
              >
                {!active.userControlled && <StopIcon className="h-3 w-3" />} {active.userControlled ? "Allow AI" : "Take over"}
              </button>
            )}
          </div>
        )}

      </div>
      {permission && (
        <SitePermission hidden={dock.hidden}>
          <div className="flex items-start gap-2.5">
            <GlobeIcon className="mt-0.5 h-4 w-4 shrink-0 text-[var(--muted)]" />
            <div className="min-w-0 text-sm">
              <p className="font-medium">
                Allow Coscribe to use <span className="break-all">{permission.host}</span>?
              </p>
              <p className="mt-0.5 text-[13px] text-[var(--muted)]">
                {permission.threadId === threadId
                  ? "It will read and act on this site in the Browser panel."
                  : "Asked from another conversation. It will read and act on this site in the Browser panel."}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap justify-end gap-1.5">
            <button
              type="button"
              className="h-7 rounded-lg border border-[var(--border)] px-2.5 text-[13px] hover:bg-[var(--card-bg)]"
              onClick={() => answerPermission("deny")}
            >
              Don't allow
            </button>
            <button
              type="button"
              className="h-7 rounded-lg border border-[var(--border)] px-2.5 text-[13px] hover:bg-[var(--card-bg)]"
              onClick={() => answerPermission("once")}
            >
              Allow for this chat
            </button>
            <button
              type="button"
              className="h-7 rounded-lg bg-[var(--primary)] px-2.5 text-[13px] font-medium text-[var(--primary-fg)] hover:bg-[var(--primary-hover)]"
              onClick={() => answerPermission("always")}
            >
              Always allow
            </button>
          </div>
        </SitePermission>
      )}
      <SaveLoginOffer key={threadId} threadId={threadId} />
      <div className="flex min-h-0 flex-1 flex-col px-1.5 pb-1.5">
        <div ref={containerRef} data-testid="browser-page-area" className="relative min-h-0 flex-1 overflow-hidden rounded-lg bg-[var(--bg)]">
          {snapshot && <img src={snapshot} alt="" className="absolute inset-0 h-full w-full object-cover" />}
          {annotation && (
            <Activity mode={dock.hidden ? "hidden" : "visible"}>
              <BrowserAnnotator capture={annotation} onClose={stopAnnotating} onSendToChat={onSendToChat} />
            </Activity>
          )}
          {showEmptyState && (
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-1.5 px-6 text-center">
              <GlobeIcon className="mb-1 h-5 w-5 text-[var(--muted)]" />
              <p className="text-[15px] text-[var(--fg)]">Browse with Coscribe</p>
              <p className="text-sm leading-snug text-[var(--muted)]">
                Type a URL or ask Coscribe to open a site.
                <br />
                Coscribe can read, click, and type.
              </p>
            </div>
          )}
        </div>
      </div>

      {workspace !== null && <EnvironmentDialog environmentId={workspace} onSaved={() => undefined} onClose={() => setWorkspace(null)} />}
      {picked && <PickedPreview picked={picked} onDiscard={() => setPicked(null)} onSendToChat={onSendToChat} />}
    </div>
  );
}

/** A site request expires even when a different tab fills the panel. */
function SitePermission({ hidden, children }: { hidden: boolean; children: React.ReactNode }) {
  const prompt = (
    <div
      role="alertdialog"
      aria-label="Site permission"
      className="mx-2 mb-1.5 flex flex-col gap-2.5 rounded-xl border border-[var(--border)] bg-[var(--bg)] p-3 shadow-[var(--shadow)]"
    >
      {children}
    </div>
  );
  return hidden ? createPortal(
    <div className="fixed right-2 top-14 z-40 max-h-[calc(100dvh-4rem)] w-[400px] max-w-[calc(100vw-1rem)] overflow-auto">
      {prompt}
    </div>,
    document.body,
  ) : prompt;
}
