// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "../../lib/i18n";
import type { ThreadSummary } from "../../types/session";

window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
const { ThreadList } = await import("../ThreadList");
const { ChatSearchResults, SessionsPage } = await import("./index");

const thread = (thread_id: string, over: Partial<ThreadSummary> = {}): ThreadSummary => ({
  thread_id, preview: `Title ${thread_id}`, updated_at: "2026-12-05T08:00:00+00:00", message_count: 2, workspace_root: "",
  environment: "default", group: null, archived: false, status: "idle", ...over,
});
const match = (thread_id: string) => ({ thread_id, before: "…按", match: "预算", after: " 做" });

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
let asked: { query: string; thread_ids: string[] }[];
let answer: () => Response | Promise<Response>;

const found = (results: object[], over = {}) => () => Response.json({ results, unreadable: 0, more: false, ...over });
const wait = (ms = 300) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
const rows = () => [...host.querySelectorAll<HTMLElement>("[data-testid=chat-match]")];
const type = (text: string) => act(async () => {
  const box = host.querySelector<HTMLInputElement>('input[aria-label="Search sessions"]')!;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(box, text);
  box.dispatchEvent(new Event("input", { bubbles: true }));
});
const show = (query: string, threads: ThreadSummary[], named = false) =>
  act(async () => root.render(<ChatSearchResults query={query} threads={threads} named={named} />));

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  asked = [];
  answer = found([]);
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url !== "/api/threads/search") return Response.json({ groups: [], statuses: {}, environments: [] });
    asked.push(JSON.parse(String(init!.body)) as (typeof asked)[number]);
    return answer();
  });
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  setLocale("en");
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("shows the title, the date and the words found, and opens that chat", async () => {
  answer = found([match("old"), match("gone")]);
  await show("预算", [thread("new"), thread("old", { archived: true })]);
  await wait();
  expect(rows().map((r) => r.textContent)).toEqual(["Title oldArchivedDec 5, 2026…按预算 做"]);
  expect(host.querySelector("mark")!.textContent).toBe("预算");
  act(() => rows()[0]!.click());
  expect(location.href).toContain("old");
});

it("asks once for a word typed key by key, and drops an answer that comes late", async () => {
  let late = (_: Response) => {};
  answer = () => new Promise<Response>((resolve) => (late = resolve));
  await show("预", [thread("a")]);
  await wait(200);
  await show("预算", [thread("a")]);
  await wait();
  expect(asked).toEqual([{ query: "预算", thread_ids: ["a"] }]);
  const first = late;
  answer = found([match("a")]);
  await show("预算表", [thread("a")]);
  await wait();
  await act(async () => first(Response.json({ results: [], unreadable: 0, more: false })));
  expect(rows()).toHaveLength(1);
});

it("keeps matches while the next word is looked for, but not 'nothing found'", async () => {
  await show("x", [thread("a")]);
  await wait();
  expect(host.textContent).toContain("Nothing found in titles, messages or file names.");
  await show("预算", [thread("a")]);
  expect(host.textContent).not.toContain("Nothing found");
  answer = found([match("a")]);
  await wait();
  await show("预算表", [thread("a")]);
  expect(rows()).toHaveLength(1);
});

it("looks again when a chat got a new reply", async () => {
  await show("预算", [thread("a")]);
  await wait();
  await show("预算", [thread("a", { updated_at: "2026-12-06T08:00:00+00:00" })]);
  await wait();
  expect(asked).toHaveLength(2);
});

it.each([
  ["en", "1 session was skipped", "Showing the 1 most recent"],
  ["zh-CN", "有 1 个对话的保存文件已损坏", "只显示最近的 1 个对话"],
] as const)("says which chats it left out (%s)", async (lang, skipped, newest) => {
  setLocale(lang);
  answer = found([match("a")], { unreadable: 1, more: true });
  await show("预算", [thread("a")]);
  await wait();
  expect(host.textContent).toContain(skipped);
  expect(host.textContent).toContain(newest);
  answer = () => new Response("", { status: 500 });
  await show("预算表", [thread("a")]);
  await wait();
  expect(host.querySelector("[role=status]")!.textContent).toMatch(/couldn’t be searched|没能搜索/);
});

it("searches the chats that the sidebar's filter lets through, archived ones with All", async () => {
  const threads = [thread("a"), thread("busy", { status: "working" }), thread("kept", { archived: true })];
  await act(async () => root.render(<ThreadList threads={threads} currentId="" onChanged={() => {}} onRenamed={() => {}} onDeleteRequest={() => {}} onEditEnvironment={() => {}} />));
  await act(async () => host.querySelector<HTMLElement>('[title="Search sessions"]')!.click());
  await type("预算");
  await wait();
  const pick = async (name: string) => {
    await act(async () => host.querySelector<HTMLElement>('[title="Filter sessions"]')!.click());
    await act(async () => [...host.querySelectorAll<HTMLElement>("[role=menuitemradio]")].find((i) => i.textContent === name)!.click());
    await wait();
  };
  await pick("Working");
  await pick("Archived");
  expect(asked.map((a) => a.thread_ids)).toEqual([["a", "busy", "kept"], ["busy"], ["kept"]]);
});

it("searches the Sessions page's workspace, whichever tab is open", async () => {
  const threads = [thread("a"), thread("kept", { archived: true }), thread("far", { environment: "e2" })];
  await act(async () => root.render(<SessionsPage threads={threads} workspaceId="default" />));
  await act(async () => host.querySelector<HTMLElement>('[aria-label="Search"]')!.click());
  await type("预算");
  await wait();
  await act(async () => [...host.querySelectorAll("button")].find((b) => b.textContent === "All workspaces")!.click());
  await wait();
  expect(asked.map((a) => a.thread_ids)).toEqual([["a", "kept"], ["a", "far", "kept"]]);
  expect(host.textContent).toContain("Nothing found in titles, messages or file names.");
});
