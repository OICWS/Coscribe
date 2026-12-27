// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { GlobalInstructionsSection } from "./GlobalInstructionsSection";

const before = "Keep the original invoice.";
let host: HTMLDivElement, root: ReturnType<typeof createRoot>;
let posts: string[];
const onStatus = vi.fn();
const ok = () => Response.json({ status: "ok" });
function pending() {
  let resolve!: (response: Response) => void;
  const promise = new Promise<Response>((done) => { resolve = done; });
  return { promise, resolve };
}
function memory(read: () => Response | Promise<Response>, write: () => Response | Promise<Response> = ok) {
  vi.stubGlobal("fetch", (path: string, init?: RequestInit) => {
    expect(path).toBe("/api/memory");
    if (init?.method !== "POST") return Promise.resolve(read());
    posts.push(JSON.parse(String(init.body)).content);
    return Promise.resolve(write());
  });
}
const show = () => act(async () => root.render(<GlobalInstructionsSection active onStatus={onStatus} />));
const button = () => host.querySelector("button")!;
const click = () => act(async () => button().click());
const field = () => host.querySelector("textarea");
const pause = () => act(async () => { await vi.advanceTimersByTimeAsync(701); });
const type = (text: string) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(field(), text);
  field()!.dispatchEvent(new Event("input", { bubbles: true }));
});
beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  posts = [];
  onStatus.mockClear();
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("does not write the empty placeholder when the read arrives after Edit", async () => {
  const read = pending();
  memory(() => read.promise);
  await show();
  await click();
  await act(async () => read.resolve(Response.json({ content: before })));
  await pause();
  expect(posts).toEqual([]);
  await click();
  expect(field()?.value).toBe(before);
  await click();
  await pause();
  expect(posts).toEqual([]);
});

it("requires a successful read after a load error and allows clearing the loaded value once", async () => {
  const retry = pending();
  let reads = 0;
  memory(() => ++reads === 1 ? new Response(null, { status: 503 }) : retry.promise);
  await show();
  expect(host.textContent).toContain("Couldn't load");
  await click();
  expect(field()).toBeNull();
  await click();
  await pause();
  expect([reads, posts]).toEqual([2, []]);
  await act(async () => retry.resolve(Response.json({ content: before })));
  await click();
  expect(field()?.value).toBe(before);
  await type("");
  await click();
  await pause();
  expect(posts).toEqual([""]);
  await click();
  expect(field()?.value).toBe("");
});

it("a slow autosave followed by Done keeps the newer edit on reopening", async () => {
  const first = pending();
  memory(() => Response.json({ content: before }), () => posts.length === 1 ? first.promise : ok());
  await show();
  await click();
  await type("Round A");
  await pause();
  expect(posts).toEqual(["Round A"]);
  await type("Round B");
  await click();
  await act(async () => first.resolve(ok()));
  await click();
  expect(field()?.value).toBe("Round B");
  expect(posts).toEqual(["Round A", "Round B"]);
});

it("Done during autosave does not send the same changed value twice", async () => {
  const first = pending();
  memory(() => Response.json({ content: before }), () => first.promise);
  await show();
  await click();
  await type("Round A");
  await pause();
  await click();
  await act(async () => first.resolve(ok()));
  await pause();
  expect(posts).toEqual(["Round A"]);
});

it("restoring the original text while its replacement is saving persists the original again", async () => {
  const first = pending();
  memory(() => Response.json({ content: before }), () => posts.length === 1 ? first.promise : ok());
  await show();
  await click();
  await type("Round A");
  await pause();
  await type(before);
  await click();
  await act(async () => first.resolve(ok()));
  expect(posts).toEqual(["Round A", before]);
});

it("does not truncate existing over-limit text; a new over-limit edit cannot be committed", async () => {
  const long = "X".repeat(2001);
  memory(() => Response.json({ content: long }));
  await show();
  await click();
  expect(field()?.value).toBe(long);
  expect(button().disabled).toBe(false);
  await click();
  await click();
  await type(long + "Y");
  await pause();
  expect(button().disabled).toBe(true);
  expect(posts).toEqual([]);
  await type("Shorter instructions");
  await click();
  expect(posts).toEqual(["Shorter instructions"]);
});

it("keeps the draft after a failed write and retries it on Done", async () => {
  memory(() => Response.json({ content: before }), () => posts.length === 1 ? new Response(null, { status: 503 }) : ok());
  await show();
  await click();
  await type("Keep all formulas");
  await pause();
  expect(onStatus).toHaveBeenLastCalledWith({ text: "instructionsRetry", error: true });
  expect(field()?.value).toBe("Keep all formulas");
  await click();
  expect(posts).toEqual(["Keep all formulas", "Keep all formulas"]);
  expect(onStatus).toHaveBeenLastCalledWith({ text: "saved", error: false });
});

it.each([true, false])("reopening cannot lose a confirmed edit (edit again: %s)", async (editAgain) => {
  const first = pending();
  let stored = before;
  memory(() => Response.json({ content: stored }), () => {
    stored = posts.at(-1)!; // The server has saved it. Only the first response is delayed.
    return posts.length === 1 ? first.promise : ok();
  });
  const reopen = async () => {
    await act(async () => root.render(null));
    await show();
  };
  await show();
  await click();
  await type("Round A");
  await pause();
  await type("Round B");
  await click();
  await reopen();
  // Exercise even a version that reopens on stale A: if editing is allowed, submit C now.
  const earlyEdit = editAgain && !button().disabled;
  if (earlyEdit) {
    await click();
    await type("Round C");
    await click();
  }
  await act(async () => first.resolve(ok()));
  if (editAgain && !earlyEdit) {
    await click();
    expect(field()?.value).toBe("Round B");
    await type("Round C");
    await click();
  }
  expect(posts).toEqual(editAgain ? ["Round A", "Round B", "Round C"] : ["Round A", "Round B"]);
  await click();
  expect(field()?.value).toBe(editAgain ? "Round C" : "Round B");
  await reopen();
  await click();
  expect(field()?.value).toBe(stored);
});
