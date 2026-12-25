// @vitest-environment jsdom
import { act, StrictMode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

// The app reads the colour scheme as its modules load, before a test can stub it.
vi.hoisted(() => {
  window.matchMedia = () => ({ matches: false, addEventListener() {} }) as unknown as MediaQueryList;
});
const { SlidesPanel } = await import("./SlidesPanel");

const shape = (id: string, left: number, top: number) =>
  `<x-shape id="${id}" data-shape="rect" style="left:${left}px;top:${top}px;width:240px;height:200px;background:#D7A657"/>`;
const BEFORE = `<section>${shape("red", 120, 200)}${shape("blue", 1000, 400)}</section>`;
// The rebuilt slide has another object where the red one was, and one where nothing was.
const AFTER = `<section>${shape("green", 120, 200)}${shape("blue", 1000, 400)}${shape("yellow", 600, 800)}</section>`;
const RED = [200, 300], BLUE = [1100, 500], EMPTY = [700, 900];
// The smallest zoom: jsdom gives the stage no size.
const ZOOM = 0.05;

let root: Root;
let host: HTMLElement;
let version: string;
let partsHeld: Promise<void> | null;

beforeEach(() => {
  version = "v1";
  partsHeld = null;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  Object.assign(HTMLElement.prototype, { setPointerCapture() {}, scrollIntoView() {} });
  vi.stubGlobal("fetch", async (url: string) => {
    if (url.includes("/parts?")) {
      const [source, read] = [version === "v1" ? BEFORE : AFTER, version];
      await partsHeld;
      const parts = Array.from(source.matchAll(/<x-shape/g), () => ({ kind: "drawing", box: null, picture: null }));
      return Response.json({ name: "01.html", kind: "section", version: read, source, parts });
    }
    if (/\/slides\?path=/.test(url)) {
      const slide = { name: "01.html", version, kind: "section", notes: "", transition: null, background: null, elements: [] };
      return Response.json({ title: "deck", folder: "deck-pages", changed: false, version, slides: [slide] });
    }
    return Response.json([]);
  });
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

const show = (refreshKey: string, writing?: boolean) => act(async () => root.render(
  <StrictMode><SlidesPanel threadId="t" path="deck.pptx" refreshKey={refreshKey} writing={writing} /></StrictMode>,
));
const press = ([x, y]: number[]) => act(async () => {
  const layer = host.querySelector('[aria-label="Slide editor"], [aria-label="Edit the slide"]')!;
  const at = { bubbles: true, clientX: x * ZOOM, clientY: y * ZOOM, buttons: 1 };
  layer.dispatchEvent(new MouseEvent("pointerdown", at));
  host.querySelector('[aria-label="Slide editor"]')?.dispatchEvent(new MouseEvent("pointerup", at));
});
const selected = () => host.querySelectorAll("[data-selection]").length;
/** coscribe writes the deck and builds it again, as the chat reports it to the panel. */
async function rebuild() {
  await show("0", true);
  version = "v2";
  await show("1", false);
  await act(async () => {});
}

it("the click that starts editing still selects what it hit", async () => {
  await show("0");
  await press(RED);
  expect(selected()).toBe(1);
});

it.each([
  ["an object is selected and let go", [RED, EMPTY]],
  ["the first click was on an empty place", [EMPTY]],
  ["another object was selected since", [RED, BLUE]],
  ["the slide was never clicked", []],
])("a rebuild selects nothing after %s", async (_what, clicks) => {
  await show("0");
  for (const click of clicks) await press(click);
  await rebuild();
  expect(host.querySelector('[aria-label="Slide editor"], [aria-label="Edit the slide"]')).not.toBeNull();
  expect(selected()).toBe(0);
});

it("a click still waiting for its slide is not used on the rebuilt one", async () => {
  await show("0");
  let release = () => {};
  partsHeld = new Promise((resolve) => (release = resolve));
  await press(RED);
  await rebuild();
  await act(async () => release());
  await act(async () => {});
  expect(selected()).toBe(0);
});

it("a pause that leaves the deck as it was does not bring a selection back", async () => {
  await show("0");
  await press(RED);
  await press(EMPTY);
  await show("0", true);
  await show("0", false);
  expect(selected()).toBe(0);
});
