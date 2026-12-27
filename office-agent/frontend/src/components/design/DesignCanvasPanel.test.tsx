// @vitest-environment jsdom
import { act, type ReactElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;

import type { Canvas } from "../../lib/designCanvas";
const { DesignCanvasPanel } = await import("./DesignCanvasPanel");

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

const note = { id: "n1", text: "Monday", x: 10, y: 10, width: 220, color: "yellow" };
const saves: Canvas["notes"][] = [];

beforeEach(async () => {
  saves.length = 0;
  Element.prototype.setPointerCapture ??= () => {};
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} unobserve() {} });
  const canvas = { revision: "1", boards: [], variables: [], notes: [note] };
  vi.stubGlobal("fetch", (_url: string, init?: RequestInit) => {
    if (init?.method !== "PUT") return Promise.resolve(Response.json(canvas));
    const { notes } = JSON.parse(String(init.body));
    saves.push(notes);
    return Promise.resolve(Response.json({ ...canvas, revision: "2", notes }));
  });
  await show(<DesignCanvasPanel threadId="t" path="a.design.json" refreshKey="1" />);
  await act(async () => void card().dispatchEvent(new MouseEvent("dblclick", { bubbles: true })));
  const box = host.querySelector("textarea")!;
  box.focus();
  box.value = "Tuesday";
});

const card = () => host.querySelector('[data-testid="note-n1"]')!;
/** The blank canvas, which is what a press beside the note lands on. */
const blank = () => card().parentElement!.parentElement!;
const press = () =>
  act(async () => {
    blank().dispatchEvent(new MouseEvent("pointerdown", { bubbles: true, cancelable: true, button: 0 }));
    await Promise.resolve();
  });

it("a note's text is kept and saved when the blank canvas is pressed", async () => {
  await press();
  expect(card().textContent).toBe("Tuesday");
  expect(host.querySelector("textarea")).toBeNull();
  expect(saves.at(-1)?.map((one) => one.text)).toEqual(["Tuesday"]);
});

it("a new note put down while another is being written keeps both", async () => {
  await act(async () => host.querySelector<HTMLButtonElement>('button[aria-label*="note" i]')!.click());
  const box = host.querySelector("textarea");
  box?.focus();
  await press();
  expect(saves.at(-1)?.map((one) => one.text)).toEqual(["Tuesday", "Note"]);
});
