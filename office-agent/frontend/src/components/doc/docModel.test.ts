// @vitest-environment jsdom
import { getSchema } from "@tiptap/core";
import { Node as PMNode } from "@tiptap/pm/model";
import { describe, expect, it } from "vitest";
import type { DocBlock } from "../../lib/docFile";
import { docContent, docEdits, docExtensions, loadedOf, nodeMarkdown, type Loaded } from "./docModel";

const schema = getSchema(docExtensions);
const blocks = (texts: string[], kinds: string[] = []): DocBlock[] => texts.map((text, index) => ({ index, kind: kinds[index] ?? "paragraph", text }));

function open(texts: string[], kinds: string[] = []) {
  const read = blocks(texts, kinds);
  const doc = PMNode.fromJSON(schema, docContent(read));
  return { doc, loaded: loadedOf(doc, read) };
}

type Json = { content: Json[]; [key: string]: unknown };

const edit = (doc: PMNode, change: (json: Json) => void, loaded: Map<number, Loaded>) => {
  const json = doc.toJSON() as Json;
  change(json);
  return docEdits(PMNode.fromJSON(schema, json), loaded);
};
const para = (text: string, blockIndex?: number) =>
  ({ type: "paragraph", attrs: { blockIndex: blockIndex ?? null }, content: [{ type: "text", text }] }) as unknown as Json;

describe("callouts", () => {
  it("shows a GitHub alert as a callout node and writes it back unchanged until it is edited", () => {
    const { doc, loaded } = open(["> [!WARNING]\n> Mind the gap.\n>\n> And the step."], ["callout"]);
    expect(doc.child(0).type.name).toBe("callout");
    expect(doc.child(0).attrs.type).toBe("WARNING");
    expect(doc.child(0).childCount).toBe(2);
    expect(docEdits(doc, loaded).edits).toEqual([]);
    expect(nodeMarkdown(doc.child(0))).toBe("> [!WARNING]\n> Mind the gap.\n>\n> And the step.");
  });

  it("writes a changed kind, and keeps a callout with more than paragraphs as its source", () => {
    const { doc, loaded } = open(["> [!NOTE]\n> Careful", "> [!TIP]\n> - one\n> - two"], ["callout", "callout"]);
    expect(doc.child(1).type.name).toBe("rawBlock");
    const { edits } = edit(doc, (json) => ((json.content[0].attrs as { type: string }).type = "CAUTION"), loaded);
    expect(edits).toEqual([{ op: "replace", index: 0, expected: "> [!NOTE]\n> Careful", text: "> [!CAUTION]\n> Careful" }]);
  });
});

describe("docEdits", () => {
  it("names nothing for a document nobody changed, whatever the markdown's own spelling", () => {
    const { doc, loaded } = open(["# Title", "Some **bold** words", "* star item\n* second", "| a | b |\n|-|-|\n| 1 | 2 |", "- [ ] todo\n- [x] done", "![a picture](assets/a.png)"], ["heading", "paragraph", "list", "table", "list", "paragraph"]);
    expect(docEdits(doc, loaded).edits).toEqual([]);
  });

  it("keeps the text of a block it cannot show", () => {
    const { doc, loaded } = open(["<div class=\"x\">\nraw\n</div>", "```chart\nbar\n| a | b |\n| --- | --- |\n| x | 1 |\n```"], ["html", "chart"]);
    expect(doc.child(0).type.name).toBe("rawBlock");
    expect(nodeMarkdown(doc.child(1))).toContain("| x | 1 |");
    expect(docEdits(doc, loaded).edits).toEqual([]);
  });

  it("replaces only the block whose text changed", () => {
    const { doc, loaded } = open(["First", "Second", "Third"]);
    const { edits } = edit(doc, (json) => (json.content[1] = para("Second, changed", 1)), loaded);
    expect(edits).toEqual([{ op: "replace", index: 1, expected: "Second", text: "Second, changed" }]);
  });

  it("inserts new blocks after the one before them, made together as one insert", () => {
    const { doc, loaded } = open(["First", "Second"]);
    const { edits, slots } = edit(
      doc,
      (json) => json.content.splice(1, 0, para("New one"), { type: "heading", attrs: { level: 2 }, content: [{ type: "text", text: "New two" }] } as unknown as Json),
      loaded,
    );
    expect(edits).toEqual([{ op: "insert", after: 0, text: "New one\n\n## New two" }]);
    expect(slots).toHaveLength(4);
  });

  it("inserts before the first block after -1", () => {
    const { doc, loaded } = open(["First"]);
    const { edits } = edit(doc, (json) => json.content.unshift(para("Zero")), loaded);
    expect(edits).toEqual([{ op: "insert", after: -1, text: "Zero" }]);
  });

  it("deletes a block that is gone or emptied, and never inserts after it", () => {
    const { doc, loaded } = open(["First", "Second", "Third"]);
    const { edits } = edit(
      doc,
      (json) => {
        json.content[1] = { type: "paragraph" } as unknown as Json;
        json.content.splice(2, 0, para("Added"));
        json.content.splice(0, 1);
      },
      loaded,
    );
    expect(edits).toContainEqual({ op: "delete", index: 0, expected: "First" });
    expect(edits).toContainEqual({ op: "delete", index: 1, expected: "Second" });
    expect(edits).toContainEqual({ op: "insert", after: -1, text: "Added" });
  });

  it("takes a block that moved as a new block and deletes its old place", () => {
    const { doc, loaded } = open(["A", "B", "C"]);
    const { edits } = edit(doc, (json) => json.content.push(json.content.shift() as Json), loaded);
    expect(edits).toEqual([
      { op: "insert", after: 2, text: "A" },
      { op: "delete", index: 0, expected: "A" },
    ]);
  });

  it("writes a block pasted twice once as itself and once as a new block", () => {
    const { doc, loaded } = open(["A", "B"]);
    const { edits } = edit(doc, (json) => json.content.splice(1, 0, structuredClone(json.content[0])), loaded);
    expect(edits).toEqual([{ op: "insert", after: 0, text: "A" }]);
  });

  it("writes what the person typed as markdown", () => {
    const { doc, loaded } = open(["Plain"]);
    const typed = {
      type: "paragraph",
      attrs: { blockIndex: 0 },
      content: [
        { type: "text", text: "Plain " },
        { type: "text", text: "bold", marks: [{ type: "bold" }] },
        { type: "text", text: " " },
        { type: "text", text: "site", marks: [{ type: "link", attrs: { href: "https://a.b" } }] },
      ],
    } as unknown as Json;
    const { edits } = edit(doc, (json) => (json.content[0] = typed), loaded);
    expect(edits).toEqual([{ op: "replace", index: 0, expected: "Plain", text: "Plain **bold** [site](https://a.b)" }]);
  });
});

/** The markdown of block `index` once a word is added to the end of its first text. */
function touched(texts: string[], kinds: string[] = [], index = 0): string {
  const { doc, loaded } = open(texts, kinds);
  expect(docEdits(doc, loaded).edits).toEqual([]);
  const add = (node: Json): boolean => {
    if (typeof node.text === "string") {
      node.text += "Z";
      return true;
    }
    return (node.content ?? []).some(add);
  };
  const { edits } = edit(doc, (json) => add(json.content[index]), loaded);
  expect(edits).toHaveLength(1);
  return (edits[0] as { text: string }).text;
}

describe("an edited block", () => {
  it.each([1, 2, 3, 4, 5, 6])("keeps its heading level (%i)", (level) => {
    const marks = "#".repeat(level);
    expect(touched([`${marks} Scope`], ["heading"])).toBe(`${marks} ScopeZ`);
  });

  it("keeps the address of a link the Doc defines in another block", () => {
    const text = touched(["Read [the policy][p] and [p].", '[p]: https://e.test/a_(b) "Policy"'], ["paragraph", "other"]);
    expect(text).toBe('ReadZ [the policy](https://e.test/a_(b) "Policy") and [p](https://e.test/a_(b) "Policy").'.replace("ReadZ ", "Read Z"));
  });

  it.each(["A) b", "(a", "a b.doc/assets/x.png", "a_(b_(c))", "100% R&D", "a%20b"])("keeps a link and a picture to %s", (url) => {
    const text = `See [it](<${url}>) and ![pic](<${url}>).`;
    const { doc } = open([touched([text])]);
    const found: string[] = [];
    doc.descendants((node) => {
      if (node.type.name === "image") found.push(node.attrs.src as string);
      node.marks.forEach((mark) => mark.type.name === "link" && found.push(mark.attrs.href as string));
    });
    expect(found).toEqual([url, url]);
  });

  it("shows character references as what they stand for, and code as it is written", () => {
    const { doc } = open(["&copy; R&#38;D &mdash; `&amp;`"]);
    expect(doc.child(0).textContent).toBe("\u00a9 R&D \u2014 &amp;");
  });

  it.each([
    ["a picture that is a link", "[![logo](a.png)](https://e.test)", "paragraph"],
    ["a fence inside a longer fence", "````md\n```\nx\n```\n````", "code"],
    ["cells beyond the header", "| a | b |\n| --- | --- |\n| 1 | 2 | note |", "table"],
    ["a tag the editor does not know", "Press <kbd>Ctrl</kbd> now", "paragraph"],
  ])("is edited as its source where the editor would lose %s", (_name, text, kind) => {
    const { doc } = open([text], [kind]);
    expect(doc.child(0).type.name).toBe("rawBlock");
    expect(touched([text], [kind])).toBe(`${text}Z`);
  });

  it.each(["1. not a list", "# not a heading", "- not a list", "---", "+ plus"])("keeps typed words as words: %s", (typed) => {
    const { doc, loaded } = open(["First"]);
    const { edits } = edit(doc, (json) => (json.content[0] = para(typed, 0)), loaded);
    const again = open([(edits[0] as { text: string }).text]).doc.child(0);
    expect([again.type.name, again.textContent]).toEqual(["paragraph", typed]);
  });
});
