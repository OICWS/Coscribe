// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as rest from "./rest";
import type { ThreadSummary } from "../types/session";
import { THREAD_LIST_RETRY_DELAYS_MS, useThreadList } from "./useThreadList";

const listed = [{ thread_id: "t1", preview: "Quarterly report" }] as ThreadSummary[];

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function mount() {
  let hook!: ReturnType<typeof useThreadList>;
  function Probe() {
    hook = useThreadList();
    return null;
  }
  const container = document.createElement("div");
  const root = createRoot(container);
  act(() => root.render(<Probe />));
  return { hook: () => hook, unmount: () => act(() => root.unmount()) };
}

const settle = () => act(async () => {});
const wait = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

it("asks again after a failure and shows no error once a retry succeeds", async () => {
  const getThreads = vi.spyOn(rest, "getThreads")
    .mockRejectedValueOnce(new Error("timeout"))
    .mockResolvedValueOnce(listed);
  const view = mount();
  act(() => view.hook().refresh());
  await settle();
  expect(view.hook().unavailable).toBe(false);
  await wait(THREAD_LIST_RETRY_DELAYS_MS[0]);
  expect(getThreads).toHaveBeenCalledTimes(2);
  expect(view.hook().threads).toEqual(listed);
  expect(view.hook().unavailable).toBe(false);
  view.unmount();
});

it("reports the list unavailable only after every retry failed and none ever loaded", async () => {
  const getThreads = vi.spyOn(rest, "getThreads").mockRejectedValue(new Error("down"));
  const view = mount();
  act(() => view.hook().refresh());
  for (const delay of THREAD_LIST_RETRY_DELAYS_MS) {
    await settle();
    expect(view.hook().unavailable).toBe(false);
    await wait(delay);
  }
  await settle();
  expect(getThreads).toHaveBeenCalledTimes(THREAD_LIST_RETRY_DELAYS_MS.length + 1);
  expect(view.hook().unavailable).toBe(true);
  view.unmount();
});

it("keeps the list it showed, with no error, when a later refresh keeps failing", async () => {
  const getThreads = vi.spyOn(rest, "getThreads").mockResolvedValueOnce(listed).mockRejectedValue(new Error("down"));
  const view = mount();
  act(() => view.hook().refresh());
  await settle();
  act(() => view.hook().refresh());
  for (const delay of THREAD_LIST_RETRY_DELAYS_MS) await wait(delay);
  await settle();
  expect(getThreads).toHaveBeenCalledTimes(THREAD_LIST_RETRY_DELAYS_MS.length + 2);
  expect(view.hook().threads).toEqual(listed);
  expect(view.hook().unavailable).toBe(false);
  view.unmount();
});

it("stops retrying once unmounted", async () => {
  const getThreads = vi.spyOn(rest, "getThreads").mockRejectedValue(new Error("down"));
  const view = mount();
  act(() => view.hook().refresh());
  await settle();
  view.unmount();
  await vi.advanceTimersByTimeAsync(60_000);
  expect(getThreads).toHaveBeenCalledTimes(1);
});
