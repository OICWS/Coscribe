// @vitest-environment jsdom
import { act, useState, type ComponentProps } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Box } from "../../lib/slideSource";
import { SlideEditor } from "./SlideEditor";
import { SlideThumbnails } from "./SlideStrip";

const RED: Box = [120, 200, 240, 200], BLUE: Box = [1000, 400, 240, 200];
const shape = (id: string, [x, y, w, h]: Box) =>
  `<x-shape id="${id}" data-shape="rect" style="left:${x}px;top:${y}px;width:${w}px;height:${h}px"/>`;
const STACK = '<x-stack id="row" data-layout="row" style="left:100px;top:700px;width:800px;height:200px"><p id="in">In</p></x-stack>';

let root: Root;
let host: HTMLElement;
let source: string;
let version: number;
let hold: Promise<void> | null;

beforeEach(() => {
  source = `<section>${shape("red", RED)}${shape("blue", BLUE)}</section>`;
  version = 1;
  hold = null;
  vi.useFakeTimers();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  Object.assign(HTMLElement.prototype, { setPointerCapture() {}, scrollIntoView() {} });
  // jsdom lays nothing out and loads no pictures: a node is where its own style puts it.
  vi.spyOn(HTMLImageElement.prototype, "naturalWidth", "get").mockReturnValue(1920);
  vi.spyOn(HTMLImageElement.prototype, "complete", "get").mockReturnValue(true);
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(1920);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    const [x, y, w, h] = ["left", "top", "width", "height"].map((side) => parseFloat(this.style.getPropertyValue(side)) || 0);
    return { left: x, top: y, right: x + w, bottom: y + h, width: w, height: h } as DOMRect;
  });
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url.includes("/parts?")) {
      const parts = Array.from(source.matchAll(/<(x-shape|x-stack|p) id="(\w+)"/g), ([, tag, id]) => ({
        kind: tag === "p" ? "text" : tag === "x-stack" ? "stack" : "drawing", box: id === "in" ? [120, 720, 760, 160] : null,
        picture: tag === "x-shape" ? `data:image/svg+xml,${id}` : null,
      }));
      return Response.json({ name: "01.html", kind: "section", version: `v${version}`, source, parts });
    }
    if (url.endsWith("/drafts")) return Response.json({ accepted: true });
    await hold;
    source = JSON.parse(String(init!.body)).source;
    return Response.json({ name: "01.html", version: `v${++version}`, problems: [], receipt: {} });
  });
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/** The editor over the slide's picture, which gets a new address with each save, as in the panel. */
function Stage() {
  const [saved, setSaved] = useState(0);
  const nothing = () => {};
  const props: object = {
    threadId: "t", path: "deck.pptx", index: 0, zoom: 1, refreshKey: "1", pageVersion: "v1", firstPoint: null, insert: null,
    onStarted: nothing, onProblem: nothing, onComment: nothing, onSelection: nothing, onMore: nothing, onInserted: nothing, onExit: nothing,
  };
  return (
    <div data-slide>
      <img src={`/svg?v=${saved}`} />
      <SlideEditor {...(props as ComponentProps<typeof SlideEditor>)} onSaved={() => setSaved((n) => n + 1)} />
    </div>
  );
}
async function open() {
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  await act(async () => root.render(<Stage />));
}
const layer = () => host.querySelector<HTMLElement>('[aria-label="Slide editor"]')!;
const drawing = () => host.querySelector<HTMLElement>("[data-slide-edit-drawing]")!;
const live = () => drawing().firstElementChild as HTMLElement;
const pictures = () => Array.from(live().shadowRoot!.querySelectorAll("img"), (img) => img.src.split(",")[1]);
const press = async ([x, y]: Box) => {
  const at = { bubbles: true, clientX: x + 20, clientY: y + 20, buttons: 1 };
  await act(async () => void layer().dispatchEvent(new MouseEvent("pointerdown", at)));
  await act(async () => void layer().dispatchEvent(new MouseEvent("pointerup", at)));
};
const remove = () => act(async () => void layer().dispatchEvent(new KeyboardEvent("keydown", { key: "Delete", bubbles: true })));
const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
/** What the clip leaves of the live drawing: the element's box and the margin its picture has. */
const over = ([x, y, w, h]: Box, room = 24) => `M${x - room} ${y - room}H${x + w + room}V${y + h + room}H${x - room}Z`;

it("a deleted object leaves the rest of the slide on its picture until the new one is there", async () => {
  await open();
  let saved = () => {};
  hold = new Promise((resolve) => (saved = resolve));
  await press(RED);
  await remove();
  expect(drawing().className).not.toContain("opacity-0");
  expect(live().style.clipPath).toBe(`path("${over(RED)}")`);
  expect(pictures()).toEqual(["blue"]);
  await wait(3000);
  // Not saved yet: the picture still has the object, so the window over it stays.
  expect(live().style.clipPath).toBe(`path("${over(RED)}")`);

  await act(async () => saved());
  await wait(200);
  expect(drawing().className).toContain("opacity-0");
  expect(live().style.clipPath).toBe("");
});

it("a second deletion adds its own window, and both go with the last picture", async () => {
  await open();
  let saved = () => {};
  hold = new Promise((resolve) => (saved = resolve));
  await press(RED);
  await remove();
  await press(BLUE);
  await remove();
  expect(live().style.clipPath).toBe(`path("${over(RED)}${over(BLUE)}")`);
  await act(async () => saved());
  await wait(200);
  expect(source).not.toContain("x-shape");
  expect(drawing().className).toContain("opacity-0");
});

it("the other objects keep their own pictures where the slide has a container", async () => {
  source = `<section>${shape("red", RED)}${STACK}${shape("blue", BLUE)}</section>`;
  await open();
  hold = new Promise(() => {});
  await press(RED);
  await remove();
  expect(pictures()).toEqual(["blue"]);
});

it("the thumbnails keep their pictures through a save, and a drag from an older deck is dropped", async () => {
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  const move = vi.fn();
  const strip = (name: string, version: string) => act(async () => root.render(
    <SlideThumbnails version={version} current={0} srcOf={(i) => `/svg/${i}?v=${version}`} onSelect={() => {}} onMove={move}
      slides={[name, "02.svg"].map((file) => ({ name: file, kind: "page", notes: "", transition: null, background: null, elements: [] }))} />,
  ));
  await strip("01.svg", "a");
  const before = Array.from(host.querySelectorAll("img"));
  const drag = (at: number, type: string) => act(async () => {
    const event = Object.assign(new Event(type, { bubbles: true, cancelable: true }), { dataTransfer: {} });
    host.querySelectorAll("button")[at].dispatchEvent(event);
  });
  await drag(0, "dragstart");
  await strip("01.html", "b");
  expect(Array.from(host.querySelectorAll("img"))).toEqual(before);
  expect(before[0].src).toContain("v=b");
  await drag(1, "drop");
  expect(move).not.toHaveBeenCalled();
  await drag(0, "dragstart");
  await drag(1, "drop");
  expect(move).toHaveBeenCalledWith(0, 1);
});
