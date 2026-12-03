import { useCallback, useEffect, useRef, useState } from "react";
import { currentConversationModel, onGettingStartedRefresh, requestFromApp, type GettingStartedRequest } from "./requests";
import { doneSteps, type DoneSteps, type StepId } from "./steps";
import { startTour } from "./Tour";
import { THREAD_CHANGE_EVENT } from "../../lib/nav";
import { useClickOutside } from "../../lib/useClickOutside";
import { CheckIcon, ChevronDownIcon, SparkIcon, EyeIcon, MoreIcon } from "../icons";
import { itemClass, menuClass } from "../menuStyle";

interface Step {
  id: StepId;
  label: string;
  hint: string;
  optional?: boolean;
  request: GettingStartedRequest;
}

// Needs no file of the person's: the first result shows what Coscribe makes, not what it reads.
const FIRST_TASK =
  "Make a 5-slide PowerPoint deck that introduces Coscribe to my team: what it does, three example tasks it can take off our hands, and how to get started.";

const STEPS: Step[] = [
  { id: "model", label: "Add a model", hint: "Pick a provider and paste its API key.", request: { kind: "settings", category: "providers" } },
  { id: "folder", label: "Choose a work folder", hint: "Where Coscribe saves what it makes.", request: { kind: "settings", category: "workspace" } },
  { id: "task", label: "Try your first task", hint: "Start from a ready-made request for a short deck.", request: { kind: "draft", text: FIRST_TASK } },
  { id: "app", label: "Connect an app", hint: "Let Coscribe read your mail, calendar or files.", optional: true, request: { kind: "settings", category: "connectors" } },
];

const HIDDEN_KEY = "coscribe-getting-started-hidden";
// Long enough to stay quiet, short enough that a step done elsewhere shows within a moment.
const RECHECK_MS = 10_000;

function readHidden(): boolean {
  try {
    return localStorage.getItem(HIDDEN_KEY) === "1";
  } catch {
    return false;
  }
}

/** A ring that fills with the share of steps done. */
function ProgressRing({ done, total }: { done: number; total: number }) {
  const r = 8;
  const length = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 20 20" className="h-5 w-5 shrink-0 -rotate-90" aria-hidden="true">
      <circle cx="10" cy="10" r={r} fill="none" stroke="var(--border)" strokeWidth="2.5" />
      <circle
        cx="10"
        cy="10"
        r={r}
        fill="none"
        stroke="var(--fg)"
        strokeWidth="2.5"
        strokeLinecap="round"
        strokeDasharray={`${(done / total) * length} ${length}`}
      />
    </svg>
  );
}

/** The "..." button and its menu: the tour again, and Hide. */
function MoreMenu({ onHide }: { onHide: () => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useClickOutside(ref, () => setOpen(false), open);
  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        aria-label="More"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="rounded-md p-1 text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
      >
        <MoreIcon className="h-4 w-4" />
      </button>
      {open && (
        <div role="menu" aria-label="Getting started" className={`${menuClass} absolute right-0 top-full z-30 mt-1 w-40`}>
          <button
            type="button"
            role="menuitem"
            className={`${itemClass} text-[var(--fg)]`}
            onClick={() => {
              setOpen(false);
              startTour();
            }}
          >
            <SparkIcon className="h-4 w-4 text-[var(--muted)]" />
            Take the tour
          </button>
          <button type="button" role="menuitem" className={`${itemClass} text-[var(--fg)]`} onClick={onHide}>
            <EyeIcon className="h-4 w-4 text-[var(--muted)]" />
            Hide
          </button>
        </div>
      )}
    </div>
  );
}

/** The expanded checklist: progress, then each step, done ones struck through. */
function Checklist({
  done,
  count,
  onCollapse,
  onHide,
  onRun,
}: {
  done: DoneSteps;
  count: number;
  onCollapse: () => void;
  onHide: () => void;
  onRun: (step: Step) => void;
}) {
  return (
    <section aria-label="Getting started" className="rounded-2xl border border-[var(--border)] bg-[var(--bg)] p-3 shadow-sm">
      <header className="flex items-center gap-1">
        <h2 className="mr-auto pl-1.5 text-sm font-semibold">Getting started</h2>
        <MoreMenu onHide={onHide} />
        <button
          type="button"
          aria-label="Collapse Getting started"
          onClick={onCollapse}
          className="rounded-md p-1 text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
        >
          <ChevronDownIcon className="h-4 w-4" />
        </button>
      </header>
      <div className="mx-1.5 mt-2 h-1.5 overflow-hidden rounded-full bg-[var(--card-bg)]">
        <div className="h-full rounded-full bg-[var(--fg)] transition-[width]" style={{ width: `${(count / STEPS.length) * 100}%` }} />
      </div>
      <ul className="mt-1.5 flex flex-col">
        {STEPS.map((step) => {
          const isDone = Boolean(done[step.id]);
          return (
            <li key={step.id}>
              <button
                type="button"
                onClick={() => onRun(step)}
                className="flex w-full items-start gap-2.5 rounded-lg px-1.5 py-1.5 text-left hover:bg-[var(--card-bg)]"
              >
                <span
                  className={`mt-0.5 flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-full border ${
                    isDone ? "border-[var(--fg)] bg-[var(--fg)] text-[var(--bg)]" : "border-[var(--border-hover)]"
                  }`}
                >
                  {isDone && <CheckIcon className="h-3 w-3" />}
                </span>
                <span className="min-w-0">
                  <span className={`block text-sm ${isDone ? "text-[var(--muted)] line-through" : ""}`}>
                    {step.label}
                    {step.optional && !isDone && <span className="ml-1.5 text-xs text-[var(--muted)]">Optional</span>}
                  </span>
                  {!isDone && <span className="block text-xs text-[var(--muted)]">{step.hint}</span>}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      {count === STEPS.length && <p className="mt-1 px-1.5 text-xs text-[var(--muted)]">You're all set. Hide this from the ... menu.</p>}
    </section>
  );
}

/** The first steps with Coscribe, at the foot of the sidebar's conversation list: a row that
 * expands into a checklist. Each step opens where it is done; it ticks itself once the server
 * shows it done. */
export function GettingStarted() {
  const [hidden, setHidden] = useState(readHidden);
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState<DoneSteps>({});
  const known = useRef<DoneSteps>({});
  known.current = done;
  const check = useCallback(() => {
    void doneSteps(known.current, Boolean(currentConversationModel())).then((next) => setDone((prev) => ({ ...prev, ...next })));
  }, []);
  const count = STEPS.filter((step) => done[step.id]).length;
  // The optional step may never be done; it still ticks on focus and on a refresh.
  const requiredDone = STEPS.every((step) => step.optional || done[step.id]);

  useEffect(() => {
    if (hidden) return;
    check();
    const stop = onGettingStartedRefresh(check);
    window.addEventListener(THREAD_CHANGE_EVENT, check);
    window.addEventListener("focus", check);
    const timer = requiredDone ? undefined : setInterval(check, RECHECK_MS);
    return () => {
      stop();
      window.removeEventListener(THREAD_CHANGE_EVENT, check);
      window.removeEventListener("focus", check);
      clearInterval(timer);
    };
  }, [hidden, requiredDone, check]);

  if (hidden) return null;
  const hide = () => {
    try {
      localStorage.setItem(HIDDEN_KEY, "1");
    } catch {
      // Private mode: it hides for this visit only.
    }
    setHidden(true);
  };

  return (
    <div className="mt-1 shrink-0">
      {open ? (
        <Checklist done={done} count={count} onCollapse={() => setOpen(false)} onHide={hide} onRun={(step) => requestFromApp(step.request)} />
      ) : (
        <button
          type="button"
          aria-expanded={false}
          onClick={() => setOpen(true)}
          className="flex w-full items-center gap-2.5 rounded-2xl border border-[var(--border)] bg-[var(--bg)] px-3 py-2.5 text-left shadow-sm hover:bg-[var(--card-bg)]"
        >
          <ProgressRing done={count} total={STEPS.length} />
          <span className="text-sm font-medium">Getting started</span>
          <span className="ml-auto text-sm text-[var(--muted)]">
            {count}/{STEPS.length}
          </span>
        </button>
      )}
    </div>
  );
}
