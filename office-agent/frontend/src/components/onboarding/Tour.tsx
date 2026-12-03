import { useCallback, useEffect, useLayoutEffect, useState } from "react";
import { createPortal } from "react-dom";
import { currentConversationModel, onGettingStartedRefresh, requestFromApp } from "./requests";
import { getFirstWorkspace, getProviders } from "../../lib/rest";
import { primaryButtonClass, secondaryButtonClass } from "../settings";

interface Stop {
  /** The `data-tour` value of what it points at; none for the welcome, which sits in the middle. */
  target?: string;
  title: string;
  body: string;
}

const STOPS: Stop[] = [
  {
    title: "Welcome to Coscribe",
    body: "Your assistant for Word, Excel, PowerPoint, PDF and the web. Take a quick look around, then add a model to start.",
  },
  {
    target: "sidebar",
    title: "Your conversations",
    body: "Open the sidebar for your conversations, scheduled tasks and the Getting started list.",
  },
  {
    target: "composer",
    title: "Ask for anything",
    body: "Describe what you need: a deck, a report, a spreadsheet. Attach files with +, or type / for commands.",
  },
  { target: "model", title: "Choose a model", body: "Each conversation can use a different model." },
  {
    target: "settings",
    title: "Settings",
    body: "Models, your work folder, connected apps and permissions live here. Start by adding a model: pick a provider and paste its API key.",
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

/** Where the card goes: below what it points at when it fits there, else above, kept on screen. */
function cardPosition(rect: DOMRect): { left: number; top?: number; bottom?: number } {
  const left = Math.min(Math.max(GAP, rect.left + rect.width / 2 - CARD_WIDTH / 2), window.innerWidth - CARD_WIDTH - GAP);
  if (rect.bottom + PAD + 220 < window.innerHeight) return { left, top: rect.bottom + PAD + GAP };
  return { left, bottom: window.innerHeight - rect.top + PAD + GAP };
}

/** Whether this is a first start the tour should greet: the server has said the conversation has
 * no model, no provider is added, and the first-start folder question is answered. */
async function firstStart(): Promise<boolean> {
  if (currentConversationModel() !== "") return false;
  const [providers, first] = await Promise.all([getProviders(), getFirstWorkspace()]);
  return Object.keys(providers).length === 0 && !first.needed;
}

/** A first start's walk around the app: a welcome, then a few stops that dim the window and point
 * at one control each, ending at Settings with the button that adds a model. Shown once; the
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
    const place = () => setRect(targetRect(stop.target));
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [stop]);

  const finish = useCallback((openProviders: boolean) => {
    markDone();
    setIndex(null);
    if (openProviders) requestFromApp({ kind: "settings", category: "providers" });
  }, []);
  useEffect(() => {
    if (index === null) return;
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && finish(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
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
  onFinish: (openProviders: boolean) => void;
}) {
  const stop = STOPS[index];
  const last = index === STOPS.length - 1;
  const needsModel = !currentConversationModel();
  const position = spot ? cardPosition(spot) : null;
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
            {index} of {STOPS.length - 1}
          </p>
        )}
        <h2 id="tour-title" className={`${index === 0 ? "text-lg" : "mt-1 text-[15px]"} font-semibold`}>
          {stop.title}
        </h2>
        <p className="mt-1.5 text-sm leading-relaxed text-[var(--muted)]">{stop.body}</p>
        <div className="mt-4 flex items-center gap-2">
          <button type="button" onClick={() => onFinish(false)} className="mr-auto text-sm text-[var(--muted)] hover:text-[var(--fg)]">
            {last ? "Close" : "Skip tour"}
          </button>
          {index > 0 && (
            <button type="button" className={secondaryButtonClass} onClick={onBack}>
              Back
            </button>
          )}
          <button
            type="button"
            autoFocus
            className={primaryButtonClass}
            onClick={() => (last ? onFinish(needsModel) : onNext())}
          >
            {index === 0 ? "Show me around" : last ? (needsModel ? "Add a model" : "Done") : "Next"}
          </button>
        </div>
      </div>
    </div>
  );
}
