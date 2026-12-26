// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { forkAndOpen } from "./forkThread";
import { goToThread } from "./nav";
import { runTaskAndOpen } from "./runTask";
import { useClearToNewChat } from "./useCommandMenu";
import type { ScheduledTask } from "../types/settings";

const here = () => new URL(window.location.href).searchParams.get("thread");
let answer: (response: Response) => Promise<void>;
const failures: (string | null)[] = [];
const report = (message: string | null) => void failures.push(message);

beforeEach(() => {
  failures.length = 0;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  goToThread("asked-here");
  vi.stubGlobal("fetch", () => new Promise<Response>((resolve) => {
    answer = async (response) => {
      await act(async () => resolve(response));
    };
  }));
});
afterEach(() => vi.unstubAllGlobals());

const refused = () => Response.json({ error: "Storage is busy" }, { status: 503 });

// Every request that ends by opening another page. A new one goes in this list.
const OPENERS: { name: string; start: () => void; done: () => Response }[] = [
  { name: "/fork", start: () => forkAndOpen("asked-here", "Budget", "", () => {}, report), done: () => Response.json({ thread_id: "made", title: "Budget (fork)" }) },
  {
    name: "Run now",
    start: () => void runTaskAndOpen({ trigger_id: "t1" } as ScheduledTask, undefined, () => {}).then(report),
    done: () => Response.json({ run: { thread_id: "made" } }),
  },
];

describe.each(OPENERS)("$name", ({ start, done }) => {
  it("opens what it made for a person who waited", async () => {
    start();
    await answer(done());
    expect(here()).toBe("made");
  });

  it("leaves a person who went elsewhere where they are", async () => {
    start();
    goToThread("elsewhere");
    await answer(done());
    expect(here()).toBe("elsewhere");
  });

  it("leaves a person who came back since where they are", async () => {
    start();
    goToThread("elsewhere");
    goToThread("asked-here");
    await answer(done());
    expect(here()).toBe("asked-here");
  });

  it("counts the browser's Back as leaving", async () => {
    goToThread("before");
    goToThread("asked-here");
    start();
    await act(async () => {
      const left = new Promise((resolve) => window.addEventListener("popstate", resolve, { once: true }));
      window.history.back();
      await left;
    });
    goToThread("asked-here");
    await answer(done());
    expect(here()).toBe("asked-here");
  });

  it("says why it failed", async () => {
    start();
    await answer(refused());
    expect(here()).toBe("asked-here");
    expect(failures.at(-1)).toContain("Storage is busy");
  });
});

it("/clear opens a new chat and says when the old one was not archived", async () => {
  let clear!: () => void;
  function Host() {
    clear = useClearToNewChat("asked-here", "", { current: null }, "Budget", report);
    return null;
  }
  const root = createRoot(document.createElement("div"));
  act(() => root.render(<Host />));
  act(() => clear());
  expect(here()).not.toBe("asked-here");
  await answer(refused());
  expect(failures).toEqual([expect.stringMatching(/Budget.*Storage is busy/)]);
  act(() => root.unmount());
});
