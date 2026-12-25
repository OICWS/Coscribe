// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "../../lib/i18n";
import { SlideEditor } from "./SlideEditor";
import { SlideRecovery } from "./SlideRecovery";

// What the reported deck held: the section spells the text in a way typing does not write back.
const TEXT = '<p id="word" style="left:160px;top:140px;width:900px;height:120px;font-size:32px">Source <strong>rich</strong> original<br/></p>';
const TABLE = '<table id="grid" style="left:160px;top:380px;width:900px;height:240px"><tr><th><strong>Name</strong></th></tr><tr><td>Alpha<br/></td></tr></table>';
const SOURCE = `<section>${TEXT}${TABLE}</section>`;

let root: Root;
let host: HTMLElement;
let drafts: { version: string; sequence: number; edits: { text: string }[] }[];
let saves: { source: string; version: string }[];
let refuse: boolean;

beforeEach(() => {
  drafts = [];
  saves = [];
  refuse = false;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  // jsdom has no editing commands; the format bar asks for their state while typing.
  document.queryCommandState = () => false;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : null;
    if (url.includes("/parts?")) {
      const parts = [{ kind: "text", box: null, picture: null }, { kind: "drawing", box: null, picture: null }];
      return Response.json({ name: "01.html", kind: "section", version: "v1", source: SOURCE, parts });
    }
    if (url.endsWith("/drafts")) {
      drafts.push(body);
      return Response.json({ accepted: true });
    }
    saves.push(body);
    return refuse
      ? Response.json({ error: "Disk full" }, { status: 503 })
      : Response.json({ name: "01.html", version: "v2", problems: [], receipt: {} });
  });
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

async function open() {
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  const nothing = () => {};
  await act(async () => root.render(
    <SlideEditor threadId="t" path="deck.pptx" index={0} zoom={1} refreshKey="1" pageVersion="v1" firstPoint={null} insert={null}
      onStarted={nothing} onSaved={nothing} onProblem={nothing} onComment={nothing} onSelection={nothing} onMore={nothing} onInserted={nothing} onExit={nothing} />,
  ));
}
const drawn = () => host.querySelector<HTMLElement>("[data-slide-edit-drawing] > div")!.shadowRoot!;
const field = (tag: string) => drawn().querySelector<HTMLElement>(tag)!;
const doubleClick = (x: number, y: number) => act(async () => {
  host.querySelector('[aria-label="Slide editor"]')!.dispatchEvent(new MouseEvent("dblclick", { bubbles: true, clientX: x, clientY: y }));
});
const type = (tag: string, html: string) => act(async () => {
  field(tag).innerHTML = html;
  field(tag).dispatchEvent(new Event("input", { bubbles: true, composed: true }));
});
const escape = (tag: string) => act(async () => {
  field(tag).dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, composed: true }));
});

it.each([["text", "p", 300, 200], ["a table", "td", 300, 550]])("a double-click into %s and Escape keeps no draft and saves nothing", async (_what, tag, x, y) => {
  await open();
  await doubleClick(x, y);
  expect(field(tag).contentEditable).toBe("true");
  await escape(tag);
  expect(drafts).toEqual([]);
  expect(saves).toEqual([]);
});

it("typing taken back before it ends leaves no draft behind", async () => {
  await open();
  await doubleClick(300, 200);
  const before = field("p").innerHTML;
  await type("p", "Something else");
  await type("p", before);
  await escape("p");
  expect(saves).toEqual([]);
  expect(drafts).toHaveLength(3);
  // The last request clears the same draft the typing had kept.
  expect(drafts[2]).toEqual({ ...drafts[1], edits: [] });
});

it("a change that could not be saved keeps its draft through typing that is taken back", async () => {
  await open();
  refuse = true;
  await doubleClick(300, 200);
  await type("p", "Kept words");
  await escape("p");
  expect(saves).toHaveLength(1);
  await doubleClick(300, 200);
  const before = field("p").innerHTML;
  await type("p", "Passing thought");
  await type("p", before);
  await escape("p");
  expect(saves).toHaveLength(1);
  const last = drafts[drafts.length - 1];
  expect(last).toMatchObject({ version: "v1", edits: [{ text: saves[0].source }] });
  expect(Math.max(...drafts.map((draft) => draft.sequence))).toBe(last.sequence);
});

it("typed words are still kept and saved, and the draft goes once they are", async () => {
  await open();
  await doubleClick(300, 200);
  await type("p", "New words");
  expect(drafts[0].edits[0].text).toContain("New words");
  await escape("p");
  expect(saves[0].source).toContain("New words");
  expect(drafts[drafts.length - 1].edits).toEqual([]);
});

it.each([
  ["en", "Slide 2 has an unsaved draft", "Download draft content (.txt)", "can't be applied"],
  ["zh-CN", "第 2 张幻灯片有未保存的草稿", "下载草稿内容 (.txt)", "无法应用这份草稿"],
] as const)("a draft the deck has moved past names its slide and what is downloaded (%s)", async (locale, title, download, why) => {
  const draft = { id: "d", sequence: 1, version: "v0", edits: [{ index: 1, text: "<section/>" }] };
  vi.stubGlobal("fetch", async () => Response.json([draft]));
  setLocale(locale);
  try {
    host = document.body.appendChild(document.createElement("div"));
    root = createRoot(host);
    const slide = { name: "s", version: "v1", kind: "section" as const, notes: "", transition: null, background: null, elements: [] };
    const deck = { title: "deck", folder: "deck-pages", changed: false, slides: [slide, slide] };
    await act(async () => root.render(<SlideRecovery thread="t" path="deck.pptx" deck={deck} clearNotice={() => {}} refresh={() => {}} />));
    expect(host.textContent).toContain(title);
    expect(host.textContent).toContain(why);
    expect(Array.from(host.querySelectorAll("button"), (button) => button.textContent)).toEqual([download, locale === "en" ? "Discard draft" : "放弃草稿"]);
  } finally {
    setLocale("en");
  }
});
