// @vitest-environment jsdom
import { act, type ReactElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;

import type { ScheduledTask } from "../types/settings";
const { ConversationConnection } = await import("./ConversationConnection");
const { FileTree } = await import("./files/FileTree");
const { default: SpreadsheetPreview } = await import("./SpreadsheetPreview");
const { ScheduledTaskDetail } = await import("./ScheduledTaskDetail");

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const show = (element: ReactElement) => act(async () => root.render(element));

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const buttons = (label: string | RegExp) =>
  [...host.querySelectorAll("button")].filter((button) => (typeof label === "string" ? button.textContent === label : label.test(button.textContent ?? "")));

it("an Excel tab whose read failed is read again when it is pressed again", async () => {
  const asked: (string | null)[] = [];
  let busy = true;
  const book = (name: string) => ({ sheets: ["Sales", "Summary"], sheet: { name, rowCount: 1, columnCount: 1, rowsClipped: false, freeze: [0, 0], rowHeight: 20, columnWidth: 64, rows: [], columns: [], merges: [], cells: [], styles: {}, drawings: [] }, fileRevision: "r" });
  vi.stubGlobal("fetch", (url: string) => {
    if (!url.startsWith("/api/attachment/xlsx")) return Promise.resolve(Response.json({}));
    const sheet = new URL(url, "http://x").searchParams.get("sheet");
    asked.push(sheet);
    return Promise.resolve(sheet === "Summary" && busy ? Response.json({ error: "busy" }, { status: 503 }) : Response.json(book(sheet ?? "Sales")));
  });
  await show(<SpreadsheetPreview threadId="t" path="a.xlsx" />);
  await act(async () => buttons("Summary")[0].click());
  expect(asked).toEqual([null, "Summary"]);
  busy = false;
  await act(async () => buttons("Summary")[0].click());
  expect(asked).toEqual([null, "Summary", "Summary"]);
  expect(buttons("Summary")[0].getAttribute("aria-pressed")).toBe("true");
});

const roots = [{ name: "Main", path: "/a" }, { name: "Archive", path: "/b" }] as Parameters<typeof FileTree>[0]["roots"];
const tree = <FileTree threadId="t" roots={roots} refreshKey="" filter="april" expanded={new Set()} onExpanded={() => {}} selected={null} onOpen={() => {}} />;
const searched = async () => {
  await act(async () => vi.advanceTimersByTimeAsync(250));
};

it("a file search that failed says where, keeps what the other folders found, and can be retried", async () => {
  vi.useFakeTimers();
  let busy = true;
  vi.stubGlobal("fetch", (url: string) =>
    Promise.resolve(busy && url.includes("/1/search") ? Response.json({ error: "busy" }, { status: 503 }) : Response.json({ entries: url.includes("/1/search") ? [{ name: "april-old.pdf", dir: false, size: 1 }] : [{ name: "april.pdf", dir: false, size: 1 }] })));
  await show(tree);
  await searched();
  expect(host.querySelector('[role="alert"]')?.textContent).toContain("Archive");
  expect(host.querySelector('[role="alert"]')?.textContent).not.toContain("Main");
  expect(host.textContent).toContain("april.pdf");
  busy = false;
  await act(async () => host.querySelector<HTMLButtonElement>('[role="alert"] button')!.click());
  await searched();
  expect(host.querySelector('[role="alert"]')).toBeNull();
  expect(host.textContent).toContain("april-old.pdf");
});

it("a search that failed everywhere never says there are no such files", async () => {
  vi.useFakeTimers();
  vi.stubGlobal("fetch", () => Promise.resolve(Response.json({ error: "busy" }, { status: 503 })));
  await show(tree);
  await searched();
  expect(host.querySelector('[role="alert"]')?.textContent).toMatch(/Main.*Archive/);
  expect(host.textContent).not.toMatch(/no (files|names)/i);
});

it("an open connection still reading the history is loading, not failed; a dropped one offers a retry", async () => {
  vi.useFakeTimers();
  const connection = (status: "open" | "connecting" | "reconnecting") => <ConversationConnection ready={false} status={status} attempt={1} onRetry={() => {}} />;
  const says = () => host.querySelector('[role="status"]:not(.sr-only)')?.textContent;
  for (const waiting of ["connecting", "open"] as const) {
    await show(connection(waiting));
    await act(async () => vi.advanceTimersByTime(6_000));
    expect(says()).toBe("Still loading this conversation. It appears here by itself.");
    expect(host.querySelector("button")).toBeNull();
  }
  await show(connection("reconnecting"));
  expect(host.querySelector("button")?.textContent).toBe("Retry conversation");
  // Back up, it reads the history again: that wait starts over, and only a very long one offers a retry.
  await show(connection("open"));
  await act(async () => vi.advanceTimersByTime(59_000));
  expect(host.querySelector("button")).toBeNull();
  await act(async () => vi.advanceTimersByTime(1_000));
  expect(host.querySelector("button")).not.toBeNull();
});

it("Run now says why it failed and can be pressed again", async () => {
  vi.stubGlobal("fetch", () => new Promise<Response>(() => {}));
  const task = {
    trigger_id: "t1", name: "Daily", prompt: "Do", enabled: true, approval_mode: "manual", runs: [], notes_enabled: false, workflow: null,
    schedule: { kind: "manual", at: "", weekday: null, day_of_month: null, start_date: null },
  } as unknown as ScheduledTask;
  await show(<ScheduledTaskDetail task={task} onEdit={() => {}} onRunNow={async () => "Storage is busy"} onDeleted={() => {}} onChanged={() => {}} />);
  await act(async () => buttons(/Run now/)[0].click());
  expect(host.querySelector('[role="alert"]')?.textContent).toContain("Storage is busy");
  expect(buttons(/Run now/)[0].disabled).toBe(false);
});
