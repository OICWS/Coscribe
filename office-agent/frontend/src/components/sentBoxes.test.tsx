// @vitest-environment jsdom
import { act, type ReactElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;

import type { DocComment } from "../lib/docComments";
import type { SlideComment } from "../lib/slideComments";
const { CommentsPopover, useDocComments } = await import("./doc/DocComments");
const { Composer: DocCommentBox } = await import("./doc/DocBubbleBoxes");
const { SlideComments, useSlideComments } = await import("./slides/SlideComments");
const { SideChatPanel } = await import("./SideChatPanel");

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const show = (element: ReactElement) => act(async () => root.render(element));

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

const typeIn = (box: HTMLInputElement | HTMLTextAreaElement, text: string) =>
  act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(box), "value")!.set!.call(box, text);
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });

type Box = HTMLInputElement | HTMLTextAreaElement;
const box = (label: string) => host.querySelector<Box>(`[aria-label="${label}"]`) ?? document.querySelector<Box>(`[aria-label="${label}"]`);
const enter = (label: string) => act(async () => void box(label)!.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })));
const press = (label: string) =>
  act(async () => [...document.querySelectorAll("button")].find((b) => b.textContent === label || b.getAttribute("aria-label")?.includes(label))!.click());

const docComment = { id: "c1", block: 0, text: "First", quote: "", author: "A", resolved: false, sent: false, replies: [], created_at: "2026-12-01T10:00:00Z" } as unknown as DocComment;
const slideComment = { id: "c1", slide: "1", x: 0.2, y: 0.2, element: "", text: "First", author: "A", resolved: false, sent: false, replies: [] } as unknown as SlideComment;
const slide = { name: "1.svg", kind: "page" as const, notes: "", transition: null, background: null, elements: [] };

function DocCards({ write }: { write: () => Promise<void> }) {
  const store = useDocComments("t", "a.md", "1");
  const send = () => store.act(write());
  return <CommentsPopover comments={[docComment]} focus={null} hintFor={() => ""} onResolve={() => {}} onReply={send} onEdit={send} onDelete={() => {}} onClose={() => {}} />;
}

function SlidePins({ startAt }: { startAt?: { x: number; y: number; element: string; box: [number, number, number, number] } }) {
  const store = useSlideComments("t", "a.pptx", "1", () => {});
  return <div><SlideComments threadId="t" path="a.pptx" deckName="a" slide={slide} slideNumber={1} store={store} commenting={false} showResolved={false} startAt={startAt} /></div>;
}
const START = { x: 0.1, y: 0.1, element: "", box: [0, 0, 1, 1] as [number, number, number, number] };

// Every box whose text is sent once. A new one goes in this list.
const BOXES: { name: string; label: string; open: (write: () => Promise<void>) => Promise<void>; send: () => Promise<void> }[] = [
  {
    name: "a new Doc comment",
    label: "Comment",
    open: (write) => show(<DocCommentBox canSend={false} onClose={() => void act(() => root.render(null))} onComment={() => write().then(() => true, () => false)} />),
    send: () => enter("Comment"),
  },
  {
    name: "a reply to a Doc comment",
    label: "Reply",
    open: (write) => show(<DocCards write={write} />),
    send: () => act(async () => box("Reply")!.closest("form")!.requestSubmit()),
  },
  {
    name: "a new slide comment",
    label: "Comment",
    open: async () => {
      await show(<SlidePins />);
      await show(<SlidePins startAt={START} />);
    },
    send: () => enter("Comment"),
  },
  {
    name: "a reply to a slide comment",
    label: "Reply",
    open: async () => {
      await show(<SlidePins />);
      await act(async () => host.querySelector("button")!.click());
    },
    send: () => enter("Reply"),
  },
  { name: "a side question", label: "Side question", open: () => show(<SideChatPanel threadId="t" />), send: () => enter("Side question") },
];

let answers: ((ok: boolean) => Promise<void>)[];

beforeEach(() => {
  Element.prototype.scrollTo ??= () => {};
  answers = [];
  vi.stubGlobal("fetch", (_url: string, init?: RequestInit) => {
    if (!init?.method || init.method === "GET") return Promise.resolve(Response.json([slideComment]));
    return new Promise<Response>((resolve) =>
      answers.push((ok) => act(async () => resolve(ok ? Response.json({ id: "n", text: "Answer" }) : Response.json({ error: "Storage is busy" }, { status: 503 })))));
  });
});

const write = () => fetch("/write", { method: "POST" }).then((r) => {
  if (!r.ok) throw new Error("Storage is busy");
});

it.each(BOXES)("$name stays in its box until it is stored", async ({ label, open, send }) => {
  await open(write);
  await typeIn(box(label)!, "Check the 30 days");
  await send();
  await answers[0](false);
  expect(box(label)!.value).toBe("Check the 30 days");
  await send();
  await answers[1](true);
  expect(box(label)?.value ?? "").toBe("");
});

it.each(BOXES)("$name keeps what was typed while a send that failed was on its way", async ({ label, open, send }) => {
  await open(write);
  await typeIn(box(label)!, "First");
  await send();
  await typeIn(box(label)!, "Second");
  await answers[0](false);
  expect(box(label)!.value).toContain("Second");
});

it.each(BOXES)("$name keeps what was typed while a send that worked was on its way", async ({ label, open, send }) => {
  await open(write);
  await typeIn(box(label)!, "First");
  await send();
  await typeIn(box(label)!, "Second");
  await answers[0](true);
  expect(box(label)?.value).toBe("Second");
});

it("a stored Doc comment closes only its own box", async () => {
  const closed = vi.fn();
  await show(<DocCommentBox key="1" canSend={false} onClose={closed} onComment={() => write().then(() => true)} />);
  await typeIn(box("Comment")!, "First");
  await enter("Comment");
  await show(<DocCommentBox key="2" canSend={false} onClose={closed} onComment={() => write().then(() => true)} />);
  await answers[0](true);
  expect(closed).not.toHaveBeenCalled();
});

it("a changed Doc comment stays open with its text when the save fails", async () => {
  await show(<DocCards write={write} />);
  await press("Comment options");
  await act(async () => document.querySelector<HTMLElement>('[role^="menuitem"]')!.click());
  const field = [...document.querySelectorAll("textarea")].at(-1)!;
  await typeIn(field, "Changed words");
  await act(async () => field.closest("form")!.requestSubmit());
  await answers[0](false);
  expect([...document.querySelectorAll("textarea")].at(-1)?.value).toBe("Changed words");
});

it("a refused side question does not go out again with the next one", async () => {
  const sent: string[] = [];
  const reply = globalThis.fetch;
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    sent.push(String(init?.body));
    return reply(url, init);
  });
  await show(<SideChatPanel threadId="t" />);
  await typeIn(box("Side question")!, "too long");
  await enter("Side question");
  await answers[0](false);
  expect(document.querySelector('[role="alert"]')?.textContent).toContain("Storage is busy");
  await typeIn(box("Side question")!, "short");
  await enter("Side question");
  expect(JSON.parse(sent[1]).messages).toEqual([{ role: "user", text: "short" }]);
});
