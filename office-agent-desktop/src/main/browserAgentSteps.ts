import { AsyncLocalStorage } from "node:async_hooks";
import type { SiteRules } from "./browserSiteGate";

/** A step under way, and whether its conversation was stopped. Conversations
 * run steps side by side, so each step finds its own through its async context. */
export interface Step {
  threadId: string;
  requestId: string;
  tabId?: number;
  action: string;
  stop: boolean;
  /** The sites its pages may go to; browserSiteGate.ts checks each before it is asked for. */
  sites?: SiteRules;
  /** Why the page was kept from going somewhere. The step ends there. */
  blocked?: Error;
  /** It has sent or done something that running it again would repeat. */
  acted?: boolean;
  /** Tells the server that the person is being asked, so that it waits longer for the step. */
  onAsk?: () => void;
  /** Open while the person is asked about a site; the step's own waits don't run out meanwhile. */
  asking?: Promise<void>;
}
export const stepContext = new AsyncLocalStorage<Step>();
export const runningSteps = new Map<string, Step>();
export const running = {
  get stop(): boolean {
    return stepContext.getStore()?.stop ?? false;
  },
};

const queues = new Map<string, Promise<void>>();

export function tabHasWork(threadId: string, tabId: number): boolean {
  return queues.has(`${threadId}:${tabId}`);
}

/** Serializes operations on one tab while independent tabs run concurrently. */
export function enqueue(threadId: string, work: () => Promise<void>): void {
  const next = (queues.get(threadId) ?? Promise.resolve()).catch(() => undefined).then(work);
  queues.set(threadId, next);
  void next.catch((error) => console.error("Browser step failed:", error)).finally(() => {
    if (queues.get(threadId) === next) queues.delete(threadId);
  });
}

const frameOffTimers = new Map<string, ReturnType<typeof setTimeout>>();

/** Runs `off` in `delayMs` unless the thread takes another step first. */
export function scheduleFrameOff(threadId: string, delayMs: number, off: () => void): void {
  cancelFrameOff(threadId);
  frameOffTimers.set(threadId, setTimeout(off, delayMs));
}

export function cancelFrameOff(threadId: string): void {
  clearTimeout(frameOffTimers.get(threadId));
}

/** Whether a wait of `timeoutMs` in this step is over. Ask at each look: the time the person takes
 * to answer about a site the page has come to isn't counted. */
export function waitLimit(timeoutMs: number): () => boolean {
  const step = stepContext.getStore();
  let last = Date.now();
  let until = last + timeoutMs;
  return () => {
    const now = Date.now();
    if (step?.asking) until += now - last;
    last = now;
    return now >= until;
  };
}

/** A renderer can stop answering without emitting a navigation or dialog event.
 * Bound each protocol operation so it cannot hold the conversation's queue forever. */
export async function browserOperation<T>(work: Promise<T>, timeoutMs = 20_000): Promise<T> {
  const step = stepContext.getStore();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let poll: ReturnType<typeof setInterval> | undefined;
  let done = false;
  try {
    return await Promise.race([work, new Promise<never>((_resolve, reject) => {
      const check = () => { if (step?.stop) reject(new Error("Stopped by the user or a timed-out browser request.")); };
      check();
      poll = setInterval(check, 50);
      const expire = () => {
        if (step?.asking) void step.asking.then(() => { if (!done) timer = setTimeout(expire, timeoutMs); });
        else reject(new Error("The browser stopped responding; list the tabs and retry the step."));
      };
      timer = setTimeout(expire, timeoutMs);
    })]);
  } finally {
    done = true;
    clearTimeout(timer);
    clearInterval(poll);
  }
}

/** Control messages bypass the queue so a waiting step can actually be cancelled. */
export function handleBrowserControl(
  command: { action: string; thread_id: string; args: Record<string, unknown> },
  stoppedAt: Map<string, number>,
  cancelledRequests: Set<string>,
  activity: (thread: string, active: boolean) => void,
  releaseViewport: (thread: string) => void,
): boolean {
  const steps = [...runningSteps.values()].filter(step => step.threadId === command.thread_id);
  if (command.action === "activity") activity(command.thread_id, Boolean(command.args.active));
  else if (command.action === "release_viewport") releaseViewport(command.thread_id);
  else if (command.action === "cancel_request") {
    const id = String(command.args.request_id);
    const step = steps.find(step => step.requestId === id);
    if (step) step.stop = true;
    else {
      cancelledRequests.add(id);
      // Late cancellation replies must not accumulate for the life of the app.
      if (cancelledRequests.size > 1000) cancelledRequests.delete(cancelledRequests.values().next().value!);
    }
  } else if (command.action === "cancel") {
    stoppedAt.set(command.thread_id, Date.now());
    for (const step of steps) step.stop = true;
  } else return false;
  return true;
}
