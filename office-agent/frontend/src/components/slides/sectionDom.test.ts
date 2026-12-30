// @vitest-environment jsdom
// jsdom for this file only: these functions read and build DOM nodes, which the config's `node`
// environment (kept for the rest, where it is faster) does not have.
/// <reference types="node" />
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NORMAL_LINE_HEIGHT, drawSection, textNode, withReadLayouts, writeTextBack } from "./sectionDom";
import { windowPath } from "./useTypingWindow";
import { slideLayouts, type SlideLook } from "../../lib/slideLayouts";
import { boxOf, elementsOf, nameNewObjects, newElement, parseSection, removedObjects, saveObjects, retag, setNotes, writeSection, type Insert } from "../../lib/slideSource";

const LOOK: SlideLook = { background: "#FFFFFF", text: "#1F2937", muted: "#4B5563", accent: "#C2410C", font: "Calibri" };
const INSERTS: Insert[] = [
  { kind: "text" },
  { kind: "table" },
  ...(["rect", "round-rect", "ellipse", "triangle", "arrow", "line"] as const).map((shape) => ({ kind: "shape" as const, shape })),
  { kind: "picture", src: "assets/picture.png", width: 400, height: 300 },
  { kind: "container", layout: "row" },
  { kind: "container", layout: "column" },
];

/** Every source these functions produce, by a name that says how; `tests/test_slide_sources.py`
 * has the server's own parser and compiler judge them. */
const produced: Record<string, string> = {};
const keep = (name: string, doc: Document) => {
  produced[name] = writeSection(doc);
  return produced[name];
};

const edited = (html: string) => {
  const holder = document.createElement("div");
  holder.innerHTML = html;
  return holder;
};

describe("the ten layouts", () => {
  const layouts = slideLayouts(LOOK);

  it.each([
    ["960x720", 1440, 1080],
    ["1600x900", 2400, 1350],
    ["1920x1080", 2880, 1620],
  ] as const)("fits every new layout on %s", (pageSize, width, height) => {
    const look = { ...LOOK, pageSize };
    for (const { source, name } of slideLayouts(look)) {
      const doc = parseSection(source);
      for (const el of elementsOf(doc)) {
        const [x, y, w, h] = boxOf(el)!;
        expect(x + w, name).toBeLessThanOrEqual(width);
        expect(y + h, name).toBeLessThanOrEqual(height);
        if (el.localName === "table") expect(x * 2 + w).toBe(width);
      }
    }
  });

  it("are ten, each a section the editor can read", () => {
    expect(layouts.map((l) => l.name)).toHaveLength(10);
    for (const layout of layouts) {
      const doc = parseSection(layout.source);
      expect(doc.documentElement.localName).toBe("section");
      keep(`layout ${layout.name}`, doc);
    }
  });

  it("draw one node per element that has a box", () => {
    for (const layout of layouts) {
      const doc = parseSection(layout.source);
      const root = document.createElement("div").attachShadow({ mode: "open" });
      const parts = elementsOf(doc).map(() => ({ kind: "text" as const, box: null, picture: null }));
      const nodes = drawSection(root, doc, parts);
      expect(nodes).toHaveLength(elementsOf(doc).length);
      expect(root.querySelectorAll(".slide")).toHaveLength(1);
    }
  });

  it("draws a table being edited with its header cells centred, as the server draws them", () => {
    const doc = parseSection(
      '<section><table style="left:100px;top:100px;width:800px;height:300px"><tr><th>Month</th><th>Orders</th></tr><tr><td>2026-07</td><td style="text-align:right">50</td></tr></table></section>',
    );
    const root = document.createElement("div").attachShadow({ mode: "open" });
    drawSection(root, doc, [{ kind: "drawing", box: null, picture: null }], 0);
    const align = (selector: string) => (root.querySelector(selector) as HTMLElement).style.textAlign;
    expect(align("th")).toBe("center");
    expect(align("tr:nth-child(2) td:first-child")).toBe("left");
    expect(align("tr:nth-child(2) td:last-child")).toBe("right");
  });

  it("draws a flat line in an svg the browser will paint, which has no zero side", () => {
    const doc = parseSection('<section><x-shape data-shape="line" style="left:120px;top:954px;width:1680px;height:0px;border:1.5px solid #1E2C42"/></section>');
    const root = document.createElement("div").attachShadow({ mode: "open" });
    drawSection(root, doc, [{ kind: "drawing", box: null, picture: null }]);
    const svg = root.querySelector("[data-line] svg");
    expect(svg?.getAttribute("width")).toBe("1680");
    expect(svg?.getAttribute("height")).toBe("1");
    expect(root.querySelector("line")?.getAttribute("y2")).toBe("0");
  });
});

describe("inserts", () => {
  it("add an element with a box to the slide, and the section stays readable", () => {
    for (const insert of INSERTS) {
      const doc = parseSection(slideLayouts(LOOK)[0].source);
      doc.documentElement.append(newElement(doc, insert, "#C2410C"));
      const [added] = elementsOf(doc);
      expect(added.getAttribute("style")).toMatch(/left:\d+px;top:\d+px;width:\d+px;height:\d+px/);
      const name = insert.kind === "shape" ? `shape ${insert.shape}` : insert.kind;
      expect(parseSection(keep(`insert ${name}`, doc))).toBeTruthy();
    }
  });
});

describe("a second insert", () => {
  it("does not start where the first one did", () => {
    const doc = parseSection(slideLayouts(LOOK)[0].source);
    const starts = new Set<string>();
    for (let i = 0; i < 3; i++) {
      const el = newElement(doc, { kind: "text" }, "#C2410C");
      doc.documentElement.append(el);
      starts.add(boxOf(el)!.slice(0, 2).join(","));
    }
    expect(starts.size).toBe(3);
  });
});

describe("writing typed text back", () => {
  const section = (inner: string) => parseSection(`<section style="background:#FFFFFF">${inner}</section>`);
  const box = "left:160px;top:200px;width:800px;height:100px";

  it("turns what the browser adds while typing into the section language's tags", () => {
    const doc = section(`<p style="${box}">old</p>`);
    const [p] = elementsOf(doc);
    writeTextBack(edited('one <b>two</b><div>three</div><font color="#C2410C">four</font><div><br></div>'), p);
    expect(p.innerHTML).toBe('one <b>two</b><br/>three<span style="color:#C2410C">four</span>');
    keep("text back paragraph", doc);
  });

  it("keeps one li per line of a list", () => {
    const doc = section(`<ul style="${box}"><li>a</li></ul>`);
    const [ul] = elementsOf(doc);
    writeTextBack(edited("<li>first</li><li>second <i>x</i></li><li> </li>"), ul);
    expect(Array.from(ul.children).map((li) => li.textContent)).toEqual(["first", "second x"]);
    keep("text back list", doc);
  });

  it("round-trips the text of a drawn element", () => {
    const doc = parseSection(slideLayouts(LOOK)[3].source);
    const root = document.createElement("div").attachShadow({ mode: "open" });
    const nodes = drawSection(root, doc, elementsOf(doc).map(() => ({ kind: "text" as const, box: null, picture: null })));
    const [heading] = elementsOf(doc);
    const before = heading.textContent;
    writeTextBack(textNode(nodes[0])!, heading);
    expect(heading.textContent).toBe(before);
    keep("text back drawn", doc);
  });
});

describe("changing an element's tag and a slide's notes", () => {
  it("moves a paragraph to a list and back without losing its lines", () => {
    const doc = parseSection(`<section><p style="left:0px;top:0px;width:900px;height:200px">one<br/>two<br/>three</p></section>`);
    const list = retag(elementsOf(doc)[0], "ul");
    expect(Array.from(list.children).map((li) => li.textContent)).toEqual(["one", "two", "three"]);
    keep("retag list", doc);
    const back = retag(list, "h2");
    expect(back.localName).toBe("h2");
    expect(back.textContent).toBe("onetwothree");
    keep("retag heading", doc);
  });

  it("adds, changes and removes the speaker notes", () => {
    const doc = parseSection(slideLayouts(LOOK)[3].source);
    setNotes(doc, "Say this first.");
    expect(doc.documentElement.querySelector("aside")?.textContent).toBe("Say this first.");
    expect(elementsOf(doc).some((el) => el.localName === "aside")).toBe(false);
    keep("notes", doc);
    setNotes(doc, "  ");
    expect(doc.documentElement.querySelector("aside")).toBeNull();
  });
});

/** jsdom lays nothing out: each node reports the rect `place` gives it, the slide at half size. */
function laidOut(place: (node: HTMLElement) => Partial<DOMRect>) {
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(1080);
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(1920);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    return { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0, ...place(this) } as DOMRect;
  });
}

describe("text drawn where the slide's picture has it", () => {
  afterEach(() => vi.restoreAllMocks());
  const source = '<section><p style="left:100px;top:200px;width:800px;height:100px;font-size:40px;line-height:normal">Revenue</p></section>';

  it("takes line-height normal as the compiler does", () => {
    const nodes = drawSection(document.createElement("div").attachShadow({ mode: "open" }), parseSection(source), [{ kind: "text", box: null, picture: null }]);
    expect(textNode(nodes[0])!.style.lineHeight).toBe(String(NORMAL_LINE_HEIGHT));
  });

  it("moves the text to the picture's first baseline, and leaves a far one alone", () => {
    // The browser puts the baseline at 240 canvas px; the picture at 243, then at 300.
    laidOut((node) => (node.className === "slide" ? { height: 540 } : node.style.display === "inline-block" ? { bottom: 120 } : {}));
    const draw = (baseline: number, box: [number, number, number, number] = [100, 200, 800, 100], now = source) =>
      textNode(drawSection(document.createElement("div").attachShadow({ mode: "open" }), parseSection(now), withReadLayouts([{ kind: "text", box, picture: null, baseline }], parseSection(source)))[0])!;
    const near = draw(243);
    expect(near.style.top).toBe("3px");
    expect(near.querySelector("span")).toBeNull();
    expect(draw(300).style.top).toBe("");
    // The box moved 20 px down since the picture: its baseline moves with it.
    expect(draw(223, [100, 180, 800, 100]).style.top).toBe("3px");
    // The box was resized since: the picture's baseline no longer applies.
    expect(draw(243, [100, 200, 800, 80]).style.top).toBe("");
    // A move alone keeps it; padding added since (same box) lays the text out anew.
    expect(draw(223, [100, 200, 800, 100], source.replace("top:200px", "top:220px")).style.top).toBe("3px");
    expect(draw(243, undefined, source.replace("font-size", "padding:12px;font-size")).style.top).toBe("");
  });

  it("clips the live drawing to the typed box, its text and a margin", () => {
    const host = document.createElement("div");
    const nodes = drawSection(host.attachShadow({ mode: "open" }), parseSection(source), [{ kind: "text", box: null, picture: null }]);
    // At half size: the box at (100, 200) 800 by 100, its text 40 px past the bottom; margin 0.3 × 40.
    laidOut((node) => (node === host ? { width: 960 } : node === nodes[0] ? { left: 50, top: 100, right: 450, bottom: 150 } : node === textNode(nodes[0]) ? { left: 50, top: 100, right: 300, bottom: 170 } : {}));
    expect(windowPath(host, nodes, new Set([0]))).toBe('path("M88 188H912V352H88Z")');
    // A line that does not wrap runs 100 px past the box's right side.
    // jsdom's Range has no rect of its own. A window that has been wider stays as wide.
    const kept = new Map<number, [number, number, number, number]>();
    Object.defineProperty(Range.prototype, "getBoundingClientRect", { configurable: true, value: () => ({ left: 50, top: 100, right: 500, bottom: 120, width: 450, height: 20 }) });
    try {
      expect(windowPath(host, nodes, new Set([0]), kept)).toBe('path("M88 188H1012V352H88Z")');
    } finally {
      delete (Range.prototype as Partial<Range>).getBoundingClientRect;
    }
    expect(windowPath(host, nodes, new Set([0]), kept)).toBe('path("M88 188H1012V352H88Z")');
    expect(windowPath(host, nodes, new Set())).toBe('path("M0 0Z")');
  });
});

it("writes the sources it produced for the server to judge", () => {
  const out = process.env.SLIDE_SOURCES_OUT;
  if (!out) return;
  expect(Object.keys(produced).length).toBeGreaterThan(20);
  mkdirSync(dirname(out), { recursive: true });
  writeFileSync(out, JSON.stringify(produced));
});

it("draws the template behind the editable objects without saving it as an object", () => {
  const root = document.createElement("div").attachShadow({ mode: "open" });
  const doc = parseSection('<section data-template-slide="1"><p>Own text</p></section>');
  const layer = "data:image/svg+xml;base64,PHN2Zy8+";
  const nodes = drawSection(root, doc, [], null, layer);
  expect(root.querySelector<HTMLElement>(".slide")!.style.backgroundImage).toContain(layer);
  expect(nodes).toHaveLength(1);
  expect(writeSection(doc)).toContain('data-template-slide="1"');
  expect(writeSection(doc)).not.toContain(layer);
});

it("duplicates a whole stack with independent IDs and names the deleted originals", () => {
  const doc = parseSection('<section><x-stack id="group"><p id="title">One</p></x-stack></section>');
  const original = elementsOf(doc)[0];
  const copy = original.cloneNode(true) as Element;
  nameNewObjects(copy);
  original.after(copy);
  const ids = elementsOf(doc).map((el) => el.id);
  expect(new Set(ids).size).toBe(4);
  expect(ids.slice(2)).toEqual([expect.stringMatching(/^new-[a-f0-9]{32}$/), expect.stringMatching(/^new-[a-f0-9]{32}$/)]);
  original.remove();
  expect(removedObjects(ids, doc)).toEqual(["group", "title"]);
});

it("resends a failed deletion on the next edit until a save acknowledges it", async () => {
  const acknowledged = { current: ["title", "subtitle"] };
  const send = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValue("ok");
  await expect(saveObjects(acknowledged, ["title"], send)).rejects.toThrow("offline");
  await saveObjects(acknowledged, ["title"], send);
  await saveObjects(acknowledged, ["title"], send);
  expect(send.mock.calls).toEqual([[["subtitle"]], [["subtitle"]], [[]]]);
});

it("starts a converted page's text where its picture does", () => {
  laidOut((node) => (node.className === "slide" ? { height: 540 } : {}));
  try {
    const root = document.createElement("div").attachShadow({ mode: "open" });
    const doc = parseSection('<section><p style="left:117px;top:80px;width:600px;height:90px;white-space:nowrap">Title</p><p style="left:117px;top:300px;width:600px;height:90px">Own</p></section>');
    const [page, own] = drawSection(root, doc, [{ kind: "text", box: null, picture: null, nudge: 3 }, { kind: "text", box: null, picture: null }]);
    expect([textNode(page)!.style.position, textNode(page)!.style.left]).toEqual(["relative", "3px"]);
    expect(textNode(own)!.style.left).toBe("");
  } finally {
    vi.restoreAllMocks();
  }
});
