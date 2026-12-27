// @vitest-environment jsdom
import { act, type ReactElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { InspectedElement } from "../lib/boardInspector";

window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
const { BoardTextEditor } = await import("./design/BoardTextEditor");
const { AskBox, Composer } = await import("./doc/DocBubbleBoxes");
const { ThreadList } = await import("./ThreadList");

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
let sent: string[];
let closed: number;

const title = { content: "", box: { x: 0, y: 0, width: 200, height: 40 }, computed: {} } as unknown as InspectedElement;
const threads = [{ thread_id: "t1", preview: "Old name", status: "idle", archived: false, group: null }] as never;
const close = () => void (closed += 1);

// Every one-line box where Enter sends and Escape gives up. A new one goes in this list.
const BOXES: { name: string; box: ReactElement; open?: () => Promise<void> }[] = [
  { name: "a board's text", box: <BoardTextEditor element={title} onDone={(text) => (text === null ? close() : void sent.push(text))} /> },
  { name: "what coscribe is asked about a Doc's words", box: <AskBox onAsk={(text) => void sent.push(text)} onClose={close} /> },
  { name: "a comment on a Doc's words", box: <Composer canSend={false} onComment={async (text) => sent.push(text) > 0} onClose={close} /> },
  {
    name: "a conversation's name",
    box: <ThreadList threads={threads} currentId="" onChanged={() => {}} onRenamed={() => {}} onDeleteRequest={() => {}} onEditEnvironment={() => {}} />,
    open: () => renameFirst(),
  },
];

async function renameFirst() {
  await act(async () => void host.querySelector("[data-testid=thread-row]")!.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true })));
  await act(async () => [...document.querySelectorAll<HTMLElement>("[role=menuitem]")].find((item) => item.textContent?.trim() === "Rename")!.click());
}

const field = () => host.querySelector<HTMLInputElement | HTMLTextAreaElement>("textarea, input");
const typeIn = (text: string) =>
  act(async () => {
    const box = field()!;
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(box), "value")!.set!.call(box, text);
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });
const press = (key: string, isComposing = false) =>
  act(async () => void field()!.dispatchEvent(new KeyboardEvent("keydown", { key, isComposing, bubbles: true, cancelable: true })));

beforeEach(() => {
  sent = [];
  closed = 0;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", async (_url: string, init?: RequestInit) => {
    if (init?.method !== "POST") return Response.json({ groups: [], statuses: {} });
    const body = JSON.parse(String(init.body)) as { title: string };
    sent.push(body.title);
    return Response.json({ thread_id: "t1", title: body.title });
  });
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

describe.each(BOXES)("$name", ({ box, open }) => {
  beforeEach(async () => {
    await act(async () => root.render(box));
    await open?.();
  });

  it("keeps the Enter and the Escape that belong to an unfinished word", async () => {
    await typeIn("shang");
    await press("Enter", true);
    await press("Escape", true);
    expect(field()?.value).toBe("shang");
    expect([sent, closed]).toEqual([[], 0]);
    await typeIn("上海");
    await press("Enter");
    expect(sent).toEqual(["上海"]);
  });

  it("gives up on an ordinary Escape", async () => {
    await typeIn("not this");
    await press("Escape");
    expect(sent).toEqual([]);
  });
});
