import { copy, type CopyKey } from "../../lib/onboardingCopy";
import { formatNumber, t } from "../../lib/i18n";
import { useCallback, useEffect, useLayoutEffect, useState } from "react";
import { createPortal } from "react-dom";
import { currentConversationModel, onGettingStartedRefresh, requestFromApp } from "./requests";
import { getFirstWorkspace, getProviders } from "../../lib/rest";
import { primaryButtonClass, secondaryButtonClass } from "../settings";

type SettingsPage = "workspace" | "connectors" | "providers";

interface Stop {
  /** The `data-tour` value of what it points at; none for the welcome, which sits in the middle. */
  target?: string;
  title: CopyKey;
  body: CopyKey;
  /** Opens the sidebar for this stop (its Chat and Scheduled buttons show only then). */
  sidebar?: boolean;
  /** Opens Settings on this page for this stop. */
  settings?: SettingsPage;
}

const STOPS: Stop[] = [
  {
    title: "welcome",
    body: "welcomeHint",
  },
  {
    target: "sidebar",
    title: "sidebar",
    body: "sidebarHint",
  },
  {
    target: "create-mode",
    sidebar: true,
    title: "chat",
    body: "chatHint",
  },
  {
    target: "run-mode",
    sidebar: true,
    title: "scheduled",
    body: "scheduledHint",
  },
  {
    target: "composer",
    title: "ask",
    body: "askHint",
  },
  { target: "model", title: "pickModel", body: "pickModelHint" },
  { target: "settings", title: "settings", body: "settingsHint" },
  {
    target: "settings-workspace",
    settings: "workspace",
    title: "workspaces",
    body: "workspaceHint",
  },
  {
    target: "settings-connectors",
    settings: "connectors",
    title: "plugins",
    body: "pluginsHint",
  },
  {
    target: "settings-providers",
    settings: "providers",
    title: "providers",
    body: "providersHint",
  },
];

const DONE_KEY = "coscribe-tour-done";
const START_EVENT = "coscribe:tour-start";
const CARD_WIDTH = 320;
const GAP = 12;
const PAD = 6;

/** Runs the tour again, from the Getting started menu. */
export function startTour(): void {
  window.dispatchEvent(new Event(START_EVENT));
}

function readDone(): boolean {
  try {
    return localStorage.getItem(DONE_KEY) === "1";
  } catch {
    return false;
  }
}

function markDone(): void {
  try {
    localStorage.setItem(DONE_KEY, "1");
  } catch {
    // Private mode: it shows again on the next start.
  }
}

function targetRect(target: string | undefined): DOMRect | null {
  if (!target) return null;
  for (const element of document.querySelectorAll(`[data-tour="${target}"]`)) {
    const rect = element.getBoundingClientRect();
    if (rect.width > 0 && rect.height > 0) return rect;
  }
  return null;
}

function visible(target: string): boolean {
  return targetRect(target) !== null;
}

function click(selector: string): void {
  document.querySelector<HTMLElement>(selector)?.click();
}

/** What the tour itself opened, so it closes only that again. */
const opened = { sidebar: false, settings: false };

/** Opens or closes the sidebar and Settings to what a stop needs. */
function arrange(stop: Stop | null): void {
  const sidebarOpen = visible("create-mode");
  if (stop?.sidebar && !sidebarOpen) {
    click('[data-tour="sidebar"]');
    opened.sidebar = true;
  } else if (!stop?.sidebar && opened.sidebar) {
    if (sidebarOpen) click('[data-tour="sidebar"]');
    opened.sidebar = false;
  }
  const closeSettings = document.querySelector<HTMLElement>(`[aria-label="${t("closeSettings")}"]`);
  if (stop?.settings) {
    if (closeSettings) click(`[data-tour="settings-${stop.settings}"]`);
    else {
      requestFromApp({ kind: "settings", category: stop.settings });
      opened.settings = true;
    }
  } else if (opened.settings) {
    closeSettings?.click();
    opened.settings = false;
  }
}

/** Where the card goes: beside a Settings page, else below what it points at when it fits there,
 * else above, kept on screen. */
function cardPosition(rect: DOMRect, beside: boolean): { left: number; top?: number; bottom?: number } {
  // A Settings page in its list: the card sits beside it, over the page it opened.
  if (beside && rect.right + PAD + GAP + CARD_WIDTH < window.innerWidth - GAP)
    return { left: rect.right + PAD + GAP, top: Math.max(GAP, Math.min(rect.top - 24, window.innerHeight - 280)) };
  const left = Math.min(Math.max(GAP, rect.left + rect.width / 2 - CARD_WIDTH / 2), window.innerWidth - CARD_WIDTH - GAP);
  if (rect.bottom + PAD + 220 < window.innerHeight) return { left, top: rect.bottom + PAD + GAP };
  return { left, bottom: window.innerHeight - rect.top + PAD + GAP };
}

/** Whether this is a first start the tour should greet: the server has said the conversation has
 * no model, no provider is added, and the first-start folder question is answered. */
async function firstStart(): Promise<boolean> {
  if (currentConversationModel() !== "") return false;
  const [providers, first] = await Promise.all([getProviders(), getFirstWorkspace()]);
  // The person may have opened a conversation with a model, or finished the tour, meanwhile.
  return Object.keys(providers).length === 0 && !first.needed && currentConversationModel() === "" && !readDone();
}

/** A first start's walk around the app: a welcome, then stops that dim the window and point at one
 * control each, through the sidebar and into Settings, ending on Providers where a model is
 * added. Shown once; the
 * Getting started menu runs it again. */
export function Tour() {
  const [index, setIndex] = useState<number | null>(null);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const stop = index === null ? null : STOPS[index];

  const maybeStart = useCallback(() => {
    if (readDone()) return;
    void firstStart()
      .then((yes) => yes && setIndex((current) => current ?? 0))
      .catch(() => undefined);
  }, []);
  useEffect(() => {
    maybeStart();
    const off = onGettingStartedRefresh(maybeStart);
    const restart = () => setIndex(0);
    window.addEventListener(START_EVENT, restart);
    return () => {
      off();
      window.removeEventListener(START_EVENT, restart);
    };
  }, [maybeStart]);

  useLayoutEffect(() => {
    if (!stop) return;
    arrange(stop);
    const place = () => setRect(targetRect(stop.target));
    place();
    // What arrange opened draws a moment later.
    const later = setTimeout(place, 250);
    window.addEventListener("resize", place);
    return () => {
      clearTimeout(later);
      window.removeEventListener("resize", place);
    };
  }, [stop]);

  // The last stop leaves Settings open on Providers; leaving earlier puts everything back.
  const finish = useCallback((atEnd: boolean) => {
    markDone();
    setIndex(null);
    if (atEnd) opened.settings = opened.sidebar = false;
    else arrange(null);
  }, []);
  useEffect(() => {
    if (index === null) return;
    // Captured first and stopped, so Escape leaves the tour without closing a Settings it did not open.
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      finish(false);
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [index, finish]);

  if (index === null || !stop) return null;
  return createPortal(
    <TourCard
      index={index}
      // A stop whose control is not on screen (a narrow window, another page) sits in the middle.
      spot={stop.target ? rect : null}
      onBack={() => setIndex(index - 1)}
      onNext={() => setIndex(index + 1)}
      onFinish={finish}
    />,
    document.body,
  );
}

/** One stop: the dimmed window with a hole round its control, and the card beside it. */
function TourCard({
  index,
  spot,
  onBack,
  onNext,
  onFinish,
}: {
  index: number;
  spot: DOMRect | null;
  onBack: () => void;
  onNext: () => void;
  onFinish: (atEnd: boolean) => void;
}) {
  const stop = STOPS[index];
  const last = index === STOPS.length - 1;
  const needsModel = !currentConversationModel();
  const position = spot ? cardPosition(spot, Boolean(stop.settings)) : null;
  return (
    <div className="fixed inset-0 z-[70]" role="dialog" aria-modal="true" aria-labelledby="tour-title">
      {spot ? (
        <div
          className="pointer-events-none fixed rounded-xl ring-2 ring-[var(--bg)] transition-all duration-200"
          style={{
            left: spot.left - PAD,
            top: spot.top - PAD,
            width: spot.width + PAD * 2,
            height: spot.height + PAD * 2,
            boxShadow: "0 0 0 9999px rgba(0, 0, 0, 0.45)",
          }}
        />
      ) : (
        <div className="fixed inset-0 bg-black/45" />
      )}
      <div
        className={`fixed rounded-2xl border border-[var(--border)] bg-[var(--panel-bg)] p-5 shadow-[var(--shadow)] ${
          position ? "" : "left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2"
        }`}
        style={{ width: index === 0 ? 400 : CARD_WIDTH, maxWidth: "calc(100vw - 24px)", ...position }}
      >
        {index > 0 && (
          <p className="text-xs text-[var(--muted)]">
            {copy("progress", { index: formatNumber(index), total: formatNumber(STOPS.length - 1) })}
          </p>
        )}
        <h2 id="tour-title" className={`${index === 0 ? "text-lg" : "mt-1 text-[15px]"} font-semibold`}>
          {copy(stop.title)}
        </h2>
        <p className="mt-1.5 text-sm leading-relaxed text-[var(--muted)]">{copy(stop.body)}</p>
        <div className="mt-4 flex items-center gap-2">
          <span className="mr-auto">
            {!last && (
              <button type="button" onClick={() => onFinish(false)} className="text-sm text-[var(--muted)] hover:text-[var(--fg)]">
                {copy("skip")}
              </button>
            )}
          </span>
          {index > 0 && (
            <button type="button" className={secondaryButtonClass} onClick={onBack}>
              {copy("back")}
            </button>
          )}
          <button
            type="button"
            autoFocus
            className={primaryButtonClass}
            onClick={() => (last ? onFinish(true) : onNext())}
          >
            {index === 0 ? copy("show") : last ? (needsModel ? copy("first") : copy("done")) : copy("next")}
          </button>
        </div>
      </div>
    </div>
  );
}
