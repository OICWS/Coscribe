// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "../../lib/i18n";
import type { ContextBreakdown } from "../../types/session";
import { ContextRing } from "./ContextRing";

// The sessions feature loads appearance preferences. jsdom has no media queries.
vi.hoisted(() => {
  window.matchMedia ??= (media) => ({
    media, matches: false, onchange: null, addListener() {}, removeListener() {},
    addEventListener() {}, removeEventListener() {}, dispatchEvent: () => true,
  });
});

const snapshot: ContextBreakdown = {
  context_window: 400_000,
  total_tokens: 96_400,
  total_is_estimated: false,
  has_usage: true,
  compact_auto: 320_000,
  compact_at: 320_000,
  compact_percent: null,
  categories: [
    { key: "messages", label: "Messages", tokens: 96_000 },
    { key: "skills", label: "Skills", tokens: 400 },
    { key: "free_space", label: "Free space", tokens: 303_600 },
  ],
  groups: [
    { key: "skills", deferred: false, items: [{ name: "Presentations", tokens: 400 }] },
    { key: "mcp_tools_deferred", deferred: true, items: [{ name: "Calendar", tokens: 12_000 }] },
  ],
};
const request = vi.fn<typeof fetch>();
let root: ReturnType<typeof createRoot>;
const scroll = Object.getOwnPropertyDescriptor(Element.prototype, "scrollIntoView");

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("fetch", request.mockReset());
  Element.prototype.scrollIntoView = vi.fn();
  root = createRoot(document.body.appendChild(document.createElement("div")));
});

afterEach(async () => {
  await act(async () => root.unmount());
  document.body.replaceChildren();
  if (scroll) Object.defineProperty(Element.prototype, "scrollIntoView", scroll);
  else Reflect.deleteProperty(Element.prototype, "scrollIntoView");
  vi.useRealTimers();
  vi.unstubAllGlobals();
  setLocale("en");
});

const render = (threadId = "a", totalTokens = 0, estimated = false, onMemoryFile?: (file: string, revision?: string) => void, turnInFlight = false) => act(async () => root.render(
  <ContextRing threadId={threadId} totalTokens={totalTokens} contextWindow={400_000} estimated={estimated} turnInFlight={turnInFlight}
    cacheStats={{ cacheReadTokens: 10, inputTokens: 20, hitRate: 0.5 }} onMemoryFile={onMemoryFile} />,
));
const dialog = () => document.querySelector('[role="dialog"]');
const click = (selector: string) => act(async () => {
  const button = document.querySelector<HTMLButtonElement>(selector)!;
  button.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
  button.click();
});
const ring = '[aria-haspopup="dialog"]';
const menu = '[aria-haspopup="menu"]';

it("opens an empty conversation on demand and keeps deferred costs outside used space", async () => {
  request.mockResolvedValueOnce(Response.json({ ...snapshot, total_is_estimated: true, has_usage: false }));
  await render();
  expect(request).not.toHaveBeenCalled();
  await click(ring);
  expect(dialog()?.textContent).toContain("24% used");
  expect(dialog()?.textContent).toContain("303.6K");
  expect(dialog()?.textContent).toContain("12K—");
  expect(dialog()?.textContent).toContain("Estimated usage");
  expect(dialog()?.textContent).not.toContain("Cache hit");
  await click('[role="dialog"] button:not([aria-haspopup])');
  expect(dialog()?.querySelector("details[open]")?.textContent).toContain("Presentations");
  await act(async () => { document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })); });
  expect(document.activeElement).toBe(document.querySelector(ring));
  expect(dialog()).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);
});

it.each([false, true])("separates free space only when memory files are loaded (%s)", async loaded => {
  const items = loaded ? [{ name: "MEMORY.md", tokens: 100 }] : [];
  const memory = { key: "memory_files", label: "Memory files", tokens: loaded ? 100 : 0 };
  request.mockResolvedValueOnce(Response.json({
    ...snapshot,
    categories: [...snapshot.categories.slice(0, -1), memory, snapshot.categories.at(-1)],
    groups: [...snapshot.groups, { key: "memory_files", deferred: false, items }],
  }));
  await render();
  await click(ring);
  const free = [...dialog()!.querySelectorAll("span")].find(el => el.textContent === "Free space")!.parentElement!;
  expect(free.previousElementSibling?.textContent).toContain("Memory files");
  if (loaded) expect(free.classList.contains("mt-2")).toBe(true);
  else expect(free.className).toBe(free.previousElementSibling?.className);
});

it("keeps the open breakdown and menu focus as usage changes, then reads fresh totals on reopen", async () => {
  let total = 20_000;
  request.mockImplementation(async () => Response.json({ ...snapshot, total_tokens: total }));
  await render("a", total);
  await click(ring);
  await click('[role="dialog"] button:not([aria-haspopup])');
  const group = dialog()!.querySelector("details[open]");
  expect(group?.textContent).toContain("Presentations");
  dialog()!.scrollTop = 120;

  for (const next of [20_000, 28_000, 36_000]) {
    total = next;
    await render("a", total);
    expect(dialog()!.querySelector("details[open]")).toBe(group);
    expect(dialog()!.scrollTop).toBe(120);
  }
  await click(menu);
  const option = document.activeElement;
  expect(option?.getAttribute("role")).toBe("menuitemradio");
  total = 44_000;
  await render("a", total);
  expect(document.activeElement).toBe(option);
  expect(document.querySelector(ring)?.getAttribute("aria-label")).toContain("11%");
  expect(dialog()?.textContent).toContain("20K / 400K");
  expect(request).toHaveBeenCalledTimes(1);

  await click(ring);
  expect(dialog()).toBeNull();
  await click(ring);
  expect(dialog()?.textContent).toContain("44K / 400K");
  expect(request).toHaveBeenCalledTimes(2);
});

it("keeps a load failure visible across usage changes and retries on reopen", async () => {
  request.mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockResolvedValueOnce(Response.json(snapshot));
  await render("a", 20_000);
  await click(ring);
  await render("a", 28_000);
  expect(request).toHaveBeenCalledTimes(1);
  expect(dialog()?.querySelector('[role="alert"]')?.textContent).toContain("Couldn't load breakdown");
  await click(ring);
  await click(ring);
  expect(dialog()?.textContent).toContain("96.4K / 400K");
  expect(request).toHaveBeenCalledTimes(2);
});

it("refreshes an open panel when compaction replaces a measurement and the next reply confirms it", async () => {
  request.mockResolvedValueOnce(Response.json({
    ...snapshot, cache_read_tokens: 800, input_tokens: 1000, cache_hit_rate: 0.8,
  })).mockResolvedValueOnce(Response.json({
    ...snapshot, total_tokens: 40_000, total_is_estimated: true, has_usage: false,
  })).mockResolvedValueOnce(Response.json({ ...snapshot, total_tokens: 40_000 }));

  await render("a", snapshot.total_tokens);
  await click(ring);
  expect(dialog()?.textContent).toContain("Cache hit");
  await render("a", 40_000, true);
  expect(document.querySelector(ring)?.getAttribute("aria-label")).toContain("≈ 10%");
  expect(dialog()?.textContent).toContain("≈ 40K / 400K");
  expect(dialog()?.textContent).not.toContain("Cache hit");
  await render("a", 40_000);
  expect(dialog()?.textContent).toContain("40K / 400K");
  expect(dialog()?.textContent).not.toContain("≈");
  expect(request).toHaveBeenCalledTimes(3);
});

it("changes the real per-chat trigger via the portaled dropdown and keeps the last confirmed limit when busy", async () => {
  request.mockResolvedValueOnce(Response.json(snapshot))
    .mockResolvedValueOnce(Response.json({ ...snapshot, compact_percent: 60, compact_at: 240_000 }))
    .mockResolvedValueOnce(new Response(null, { status: 409 }));
  await render("a/b");
  await click(ring);
  expect(document.querySelector(menu)?.textContent).toContain("Auto (320K)");
  await click(menu);
  expect([...document.querySelectorAll('[role="menuitemradio"]')].map(e => e.textContent))
    .toEqual(["Auto (320K)", "240K", "160K", "120K"]);
  await click('[role="menuitemradio"][aria-checked="false"]');
  expect(request).toHaveBeenLastCalledWith("/api/threads/a%2Fb/context-compact",
    expect.objectContaining({ method: "PUT", body: JSON.stringify({ percent: 60 }) }));
  expect(dialog()?.textContent).toContain("143.6K left");
  expect(dialog()?.textContent).toContain("303.6K");
  await click(menu);
  await click('[role="menuitemradio"]');
  expect(request).toHaveBeenLastCalledWith("/api/threads/a%2Fb/context-compact",
    expect.objectContaining({ body: JSON.stringify({ percent: null }) }));
  expect(document.querySelector(menu)?.textContent).toContain("240K");
  expect(dialog()?.querySelector('[role="alert"]')?.textContent).toContain("Wait for the reply");
});

it("uses one snapshot even when an older request resolves after a thread change", async () => {
  let finish!: (response: Response) => void;
  request.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }))
    .mockResolvedValueOnce(Response.json({ ...snapshot, context_window: 200_000, compact_at: 80_000, compact_auto: 80_000,
      cache_read_tokens: 0, input_tokens: 1000, cache_hit_rate: 0 }));
  await render();
  await click(ring);
  await render("b");
  await act(async () => finish(Response.json(snapshot)));
  expect(dialog()?.textContent).toContain("96.4K / 200K");
  expect(dialog()?.textContent).toContain("0 / 1K (0%)");
  await click(menu);
  expect(document.querySelectorAll('[role="menuitemradio"]')).toHaveLength(2);
});

it("lets keyboard users dismiss the threshold menu before the panel", async () => {
  request.mockResolvedValueOnce(Response.json(snapshot));
  await render();
  await click(ring);
  expect(document.activeElement).toBe(dialog());
  const trigger = document.querySelector<HTMLButtonElement>(menu)!;
  trigger.focus();
  const press = (key: string) => act(async () => {
    document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
  });
  await press("ArrowDown");
  expect(document.activeElement?.textContent).toContain("Auto (320K)");
  await press("ArrowDown");
  expect(document.activeElement?.textContent).toBe("240K");
  await press("Escape");
  expect(document.activeElement).toBe(trigger);
  expect(dialog()).not.toBeNull();
  await press("Escape");
  expect(document.activeElement).toBe(document.querySelector(ring));
  expect(request).toHaveBeenCalledTimes(1);
});

it("reports a read failure in the current language without stale totals", async () => {
  setLocale("zh-CN");
  request.mockResolvedValueOnce(new Response(null, { status: 503 }));
  await render();
  await click(ring);
  expect(dialog()?.textContent).toContain("暂时无法查看容量明细");
  expect(dialog()?.textContent).not.toContain("400K");
});

it("keeps a reference explicitly unavailable until its conversation scope is ready", async () => {
  const ref = { name: "Reference.md", file: "Reference.md", revision: "r1", tokens: 10 };
  request.mockResolvedValueOnce(Response.json({ ...snapshot, groups: [{ key: "memory_files", deferred: false, items: [ref] }] }));
  await render();
  await click(ring);
  await act(async () => { (dialog()!.querySelector("details") as HTMLDetailsElement).open = true; });
  const reference = () => [...dialog()!.querySelectorAll("button")].find(b => b.textContent === ref.name)!;
  expect(reference().disabled).toBe(true);
  expect(dialog()?.textContent).toContain("Wait for this workspace to reconnect");
  await act(async () => reference().click());
  expect(dialog()).not.toBeNull();
  const open = vi.fn();
  await render("a", 0, false, open);
  expect(reference().disabled).toBe(false);
  expect(open).not.toHaveBeenCalled();
  await act(async () => reference().click());
  expect(open).toHaveBeenCalledOnce();
  expect(open).toHaveBeenCalledWith(ref.file, ref.revision);
  expect(dialog()).toBeNull();
});

const label = () => document.querySelector(ring)?.getAttribute("aria-label");
const offset = () => document.querySelector(`${ring} circle:last-child`)?.getAttribute("stroke-dashoffset");
const advance = (ms: number) => act(async () => { vi.advanceTimersByTime(ms); });

it("coalesces active ring samples at a fixed cadence and never polls for usage", async () => {
  vi.useFakeTimers();
  await render("a", 20_000);
  await render("a", 40_000, false, undefined, true);
  expect(label()).toContain("10%");
  const leading = offset();
  await advance(100);
  await render("a", 80_000, false, undefined, true);
  expect(label()).toContain("10%");
  expect(offset()).toBe(leading);
  await advance(100);
  await render("a", 100_000, false, undefined, true);
  await advance(199);
  expect(label()).toContain("10%");
  await advance(1);
  expect(label()).toContain("25%");
  expect(offset()).not.toBe(leading);
  await render("a", 120_000, false, undefined, true);
  await advance(399);
  expect(label()).toContain("25%");
  await advance(1);
  expect(label()).toContain("30%");
  expect(request).not.toHaveBeenCalled();
});

it("flushes the final sample and never publishes pending usage from an old conversation", async () => {
  vi.useFakeTimers();
  await render("a", 40_000, false, undefined, true);
  await render("a", 80_000, false, undefined, true);
  // The initial active sample is already visible; a later one starts the coalescing window.
  await render("a", 100_000, false, undefined, true);
  expect(label()).toContain("20%");
  await render("a", 120_000);
  expect(label()).toContain("30%");
  await advance(1_000);
  expect(label()).toContain("30%");
  await render("a", 160_000, false, undefined, true);
  await render("a", 200_000, false, undefined, true);
  expect(label()).toContain("40%");
  await render("b", 80_000, false, undefined, true);
  expect(label()).toContain("20%");
  await advance(1_000);
  expect(label()).toContain("20%");
  await render("b", 100_000, false, undefined, true);
  await render("b", 120_000, false, undefined, true);
  await act(async () => root.render(null));
  expect(vi.getTimerCount()).toBe(0);
  expect(document.querySelector(ring)).toBeNull();
  expect(request).not.toHaveBeenCalled();
});

it("shows the newest real usage when opening the panel and keeps reading and menu focus during a burst", async () => {
  vi.useFakeTimers();
  let total = 40_000;
  request.mockImplementation(async () => Response.json({ ...snapshot, total_tokens: total }));
  await render("a", 20_000);
  await render("a", total, false, undefined, true);
  total = 80_000;
  await render("a", total, false, undefined, true);
  expect(label()).toContain("10%");
  await click(ring);
  expect(label()).toContain("20%");
  expect(dialog()?.textContent).toContain("80K / 400K");
  expect(request).toHaveBeenCalledTimes(1);
  await click('[role="dialog"] button:not([aria-haspopup])');
  const group = dialog()!.querySelector("details[open]");
  dialog()!.scrollTop = 120;
  await click(menu);
  const option = document.activeElement;
  total = 120_000;
  await render("a", total, false, undefined, true);
  await advance(400);
  expect(label()).toContain("30%");
  expect(dialog()!.querySelector("details[open]")).toBe(group);
  expect(dialog()!.scrollTop).toBe(120);
  expect(document.activeElement).toBe(option);
  total = 160_000;
  await render("a", total);
  expect(label()).toContain("40%");
  expect(dialog()?.textContent).toContain("80K / 400K");
  expect(request).toHaveBeenCalledTimes(1);
  await click(ring);
  await click(ring);
  expect(dialog()?.textContent).toContain("160K / 400K");
  expect(request).toHaveBeenCalledTimes(2);
});

it("shows active compaction estimates and a confirmed measurement without delay", async () => {
  vi.useFakeTimers();
  await render("a", 20_000);
  await render("a", 40_000, false, undefined, true);
  await render("a", 80_000, false, undefined, true);
  expect(label()).toContain("10%");
  await render("a", 20_000, true, undefined, true);
  expect(label()).toContain("≈ 5%");
  await render("a", 32_000, false, undefined, true);
  expect(label()).toContain("8%");
  expect(label()).not.toContain("≈");
  await advance(1_000);
  expect(label()).toContain("8%");
  expect(request).not.toHaveBeenCalled();
});
