// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "../../lib/i18n";
import { SlideEditor } from "./SlideEditor";
import { getSlideDeck } from "../../lib/slides";
import { SlideRecovery } from "./SlideRecovery";
import { useSlideDraft } from "./useSlideDraft";
import { useEditedSlide } from "./useEditedSlide";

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

/** The draft the server keeps for the slide: the newest one it was sent, unless that one was cleared. */
const stored = () => {
  const newest = Math.max(...drafts.map((draft) => draft.sequence));
  const last = drafts.filter((draft) => draft.sequence === newest);
  return last.some((draft) => !draft.edits.length) ? null : last[0].edits[0].text;
};
async function draftHook() {
  let draft!: ReturnType<typeof useSlideDraft>;
  const report = () => {};
  function Probe() {
    draft = useSlideDraft("t", "deck.pptx", 0, report);
    return null;
  }
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  await act(async () => root.render(<Probe />));
  return draft;
}

it("an earlier save of the same words does not clear a later change's draft", async () => {
  const draft = await draftHook();
  const first = draft.changed("v1", "A");
  const second = draft.changed("v1", "B");
  const third = draft.changed("v1", "A");
  first();
  second();
  // The file holds B now, and the last change is still on its way.
  expect(stored()).toBe("A");
  third();
  expect(stored()).toBeNull();
});

it("a change saved while later typing was taken back is not brought back as a draft", async () => {
  const draft = await draftHook();
  const saved = draft.changed("v1", "A");
  draft.typed("v1", "A and more");
  draft.unchanged();
  expect(stored()).toBe("A");
  saved();
  expect(stored()).toBeNull();
  draft.typed("v2", "A and other words");
  draft.unchanged();
  expect(stored()).toBeNull();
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

it.each(["other", "same", "picture", "unknown", "grant", "race", "legacy", "unproved", "late-picture"])(
  "rechecks the draft's page and applies only the observed revision (%s)", async (change) => {
    const fingerprint = "a".repeat(64);
    const version = ["picture", "legacy", "unproved"].includes(change) ? "v1" : "v2";
    const draft = { id: "d", sequence: 2, version: "v1", fingerprint: change === "legacy" ? undefined : change === "unproved" ? "unknown" : fingerprint,
      edits: [{ index: 0, text: SOURCE }] };
    const page = { name: "01.html", version, kind: "section" as const, notes: "", transition: null, background: null, elements: [],
      draftFingerprint: change === "unknown" ? undefined : ["same", "picture"].includes(change) ? "b".repeat(64) : fingerprint };
    const deck = { title: "deck", folder: "pages", changed: false, slides: [page], draftReadOnly: change === "grant" };
    const writes: string[] = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (url.includes("/drafts?")) return Response.json([draft]);
      if (url.includes("/parts?")) return Response.json({ version, source: SOURCE, draftFingerprint: change === "late-picture" ? "b".repeat(64) : fingerprint });
      const body = JSON.parse(String(init?.body));
      if (url.endsWith("/source")) {
        writes.push(body.version);
        return change === "race" ? Response.json({ error: "Changed" }, { status: 409 }) : Response.json({});
      }
      writes.push("clear " + body.sequence);
      return Response.json({ accepted: true });
    });
    host = document.body.appendChild(document.createElement("div"));
    root = createRoot(host);
    const refresh = vi.fn();
    await act(async () => root.render(<SlideRecovery thread="t" path="deck.pptx" deck={deck} clearNotice={() => {}} refresh={refresh} />));
    const apply = Array.from(host.querySelectorAll("button")).find(button => button.textContent === "Apply draft");
    expect(!!apply).toBe(["other", "race", "legacy", "late-picture"].includes(change));
    if (apply) await act(async () => apply.click());
    expect(writes).toEqual(!apply || change === "late-picture" ? [] : change === "race" ? [version] : [version, "clear 2"]);
    expect(!!host.querySelector("section")).toBe(!apply || change === "race" || change === "late-picture");
  },
);

it.each(["b".repeat(64), undefined])("keeps the parts proof even if preview A returns at the same version (%s)", async (proof) => {
  const writes: { fingerprint: string }[] = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (init?.body) {
      writes.push(JSON.parse(String(init.body)));
      return Response.json({ accepted: true });
    }
    if (url.includes("/parts?")) return Response.json({
      version: "v1", kind: "section", source: SOURCE, draftFingerprint: proof,
      parts: [{ kind: "text", box: null, picture: null }, { kind: "drawing", box: null, picture: null }],
    });
    return Response.json({ slides: [{ version: "v1", draftFingerprint: "a".repeat(64) }] });
  });
  const first = await getSlideDeck("t", "deck.pptx");
  await open();
  await getSlideDeck("t", "deck.pptx");
  await doubleClick(300, 200);
  await type("p", "Draft text");
  expect(writes[0].fingerprint).toBe(proof ?? "unknown");
  expect(writes[0].fingerprint).not.toBe(first.slides[0].draftFingerprint);
});

it.each(["same", "changed"])("binds drafts after a position save to the new revision with %s pictures", async (pictures) => {
  const first = "a".repeat(64);
  const next = "b".repeat(64);
  let reads = 0;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url.includes("/parts?")) {
      reads++;
      return Response.json({ source: SOURCE, kind: "section", version: "v1", parts: [],
        draftFingerprint: first, draftPictures: "same" });
    }
    const body = JSON.parse(String(init?.body));
    if (url.endsWith("/drafts")) {
      drafts.push(body);
      return Response.json({ accepted: true });
    }
    saves.push(body);
    return saves.length === 1
      ? Response.json({ version: "v2", draftFingerprint: next, draftPictures: pictures, problems: [] })
      : Response.json({ error: "Disk full" }, { status: 503 });
  });
  let editor!: ReturnType<typeof useEditedSlide>;
  const nothing = () => {};
  const counts = { current: { made: 0, saved: 0 } };
  function Panel() {
    editor = useEditedSlide("t", "deck.pptx", 0, "1", "v1", null, nothing, nothing, counts);
    return null;
  }
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  await act(async () => root.render(<Panel />));
  await act(async () => editor.change(([word]) => { word.setAttribute("style", word.getAttribute("style")!.replace("160px", "161px")); }, false));
  expect(counts.current.saved).toBe(1);
  expect(saves[0].source).toContain("161px");
  const expected = { version: "v2", fingerprint: pictures === "same" ? next : "unknown" };
  await act(async () => editor.record("typing"));
  expect(drafts.at(-1)).toMatchObject(expected);
  await act(async () => editor.change(([word]) => { word.textContent = "pending"; }, false));
  expect(drafts.at(-1)).toMatchObject(expected);
  expect(reads).toBe(1);
  expect(saves[1].version).toBe("v2");
});
