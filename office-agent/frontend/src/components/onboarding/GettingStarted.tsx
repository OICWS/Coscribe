import { useCallback, useEffect, useRef, useState } from "react";
import { onGettingStartedRefresh, requestFromApp, type GettingStartedRequest } from "./requests";
import { SCHEDULED_THREAD_PREFIX, THREAD_CHANGE_EVENT } from "../../lib/nav";
import { getFirstWorkspace, getMcpServers, getProviders, getThreads } from "../../lib/rest";
import { useClickOutside } from "../../lib/useClickOutside";
import { CheckIcon, CloseIcon } from "../icons";

type StepId = "model" | "folder" | "task" | "app";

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

const CLOSED_KEY = "coscribe-getting-started-closed";
// Long enough to stay quiet, short enough that a step done elsewhere shows within a moment.
const RECHECK_MS = 10_000;

function readClosed(): boolean {
  try {
    return localStorage.getItem(CLOSED_KEY) === "1";
  } catch {
    return false;
  }
}

/** Which steps are done, asked of the server; a failed answer leaves a step as it was. */
async function doneSteps(): Promise<Partial<Record<StepId, boolean>>> {
  const [providers, folder, threads, servers] = await Promise.allSettled([
    getProviders(),
    getFirstWorkspace(),
    getThreads(),
    getMcpServers(),
  ]);
  const done: Partial<Record<StepId, boolean>> = {};
  if (providers.status === "fulfilled") done.model = Object.keys(providers.value).length > 0;
  if (folder.status === "fulfilled") done.folder = !folder.value.needed;
  if (threads.status === "fulfilled")
    done.task = threads.value.some((t) => !t.thread_id.startsWith(SCHEDULED_THREAD_PREFIX) && t.message_count > 0);
  if (servers.status === "fulfilled") done.app = Object.keys(servers.value).length > 0;
  return done;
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

/** The open checklist: progress, then each step, done ones struck through. */
function Checklist({
  done,
  count,
  onClose,
  onRun,
}: {
  done: Partial<Record<StepId, boolean>>;
  count: number;
  onClose: () => void;
  onRun: (step: Step) => void;
}) {
  return (
    <section
      aria-label="Getting started"
      className="absolute bottom-full left-0 mb-2 w-[300px] rounded-2xl border border-[var(--border)] bg-[var(--panel-bg)] p-4 shadow-[var(--shadow)]"
    >
      <header className="flex items-center gap-2">
        <h2 className="text-[15px] font-semibold">Getting started</h2>
        <span className="ml-auto text-sm text-[var(--muted)]">
          {count} of {STEPS.length}
        </span>
        <button
          type="button"
          aria-label="Close Getting started"
          title={count === STEPS.length ? "Close" : "Don't show again"}
          onClick={onClose}
          className="rounded-md p-1 text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"
        >
          <CloseIcon className="h-4 w-4" />
        </button>
      </header>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-[var(--card-bg)]">
        <div className="h-full rounded-full bg-[var(--fg)] transition-[width]" style={{ width: `${(count / STEPS.length) * 100}%` }} />
      </div>
      <ul className="mt-2 flex flex-col">
        {STEPS.map((step) => {
          const isDone = Boolean(done[step.id]);
          return (
            <li key={step.id}>
              <button
                type="button"
                onClick={() => onRun(step)}
                className="flex w-full items-start gap-3 rounded-lg px-1.5 py-2 text-left hover:bg-[var(--card-bg)]"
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
      {count === STEPS.length && <p className="mt-1 px-1.5 text-xs text-[var(--muted)]">You're all set. Close this when you like.</p>}
    </section>
  );
}

/** The first steps with Coscribe, as a pill at the bottom left that opens into a checklist.
 * Each step opens where it is done; it ticks itself once the server shows it done. */
export function GettingStarted() {
  const [closed, setClosed] = useState(readClosed);
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState<Partial<Record<StepId, boolean>>>({});
  const ref = useRef<HTMLDivElement>(null);
  useClickOutside(ref, () => setOpen(false), open);

  const check = useCallback(() => {
    void doneSteps().then((next) => setDone((prev) => ({ ...prev, ...next })));
  }, []);
  const count = STEPS.filter((step) => done[step.id]).length;
  const allDone = count === STEPS.length;

  useEffect(() => {
    if (closed) return;
    check();
    const stop = onGettingStartedRefresh(check);
    window.addEventListener(THREAD_CHANGE_EVENT, check);
    window.addEventListener("focus", check);
    const timer = allDone ? undefined : setInterval(check, RECHECK_MS);
    return () => {
      stop();
      window.removeEventListener(THREAD_CHANGE_EVENT, check);
      window.removeEventListener("focus", check);
      clearInterval(timer);
    };
  }, [closed, allDone, check]);

  if (closed) return null;
  const close = () => {
    try {
      localStorage.setItem(CLOSED_KEY, "1");
    } catch {
      // Private mode: it closes for this visit only.
    }
    setClosed(true);
  };
  const run = (step: Step) => {
    setOpen(false);
    requestFromApp(step.request);
  };

  return (
    <div ref={ref} className="fixed bottom-3 left-3 z-40 w-[248px] max-xl:w-auto">
      {open && <Checklist done={done} count={count} onClose={close} onRun={run} />}
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2.5 rounded-2xl border border-[var(--border)] bg-[var(--panel-bg)] px-3 py-2.5 text-left shadow-sm hover:bg-[var(--card-bg)]"
      >
        <ProgressRing done={count} total={STEPS.length} />
        <span className="text-sm font-medium max-xl:hidden">Getting started</span>
        <span className="ml-auto text-sm text-[var(--muted)] max-xl:ml-0">
          {count} of {STEPS.length}
        </span>
      </button>
    </div>
  );
}
