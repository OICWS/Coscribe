import { Extension, Node, type AnyExtension, type JSONContent } from "@tiptap/core";
import { TaskItem, TaskList } from "@tiptap/extension-list";
import { MarkdownManager } from "@tiptap/markdown";
import { Table, TableCell, TableHeader, TableRow } from "@tiptap/extension-table";
import type { Node as PMNode } from "@tiptap/pm/model";
import StarterKit from "@tiptap/starter-kit";
import type { DocBlock, DocEdit } from "../../lib/docFile";
import { decoded, sameMeaning } from "./docMeaning";
import { DocImage } from "../../lib/docPictures";

/** Blocks the editor shows as their own markdown until a step gives them a view: the text stays
 * exactly as it is, and typing in it is typing the source. */
const RAW_KINDS = new Set(["html", "chart", "other"]);

export const CALLOUT_TYPES = ["NOTE", "TIP", "IMPORTANT", "WARNING", "CAUTION"] as const;
const CALLOUT_HEAD = /^>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$/i;

const BLOCK_NODES = ["paragraph", "heading", "bulletList", "orderedList", "taskList", "blockquote", "table", "codeBlock", "horizontalRule", "rawBlock", "callout"];

/** Which block of the file a node is: the index the server gave it when the file was last read.
 * A node made since (Enter, a paste) has none, and is written as a new block. */
const BlockIndex = Extension.create({
  name: "blockIndex",
  addGlobalAttributes() {
    return [{ types: BLOCK_NODES, attributes: { blockIndex: { default: null, rendered: false, keepOnSplit: false } } }];
  },
});

const RawBlock = Node.create({
  name: "rawBlock",
  group: "block",
  content: "text*",
  marks: "",
  code: true,
  defining: true,
  addAttributes() {
    return { kind: { default: "other", rendered: false } };
  },
  parseHTML: () => [{ tag: "pre[data-raw]", preserveWhitespace: "full" }],
  renderHTML: ({ node }) => ["pre", { "data-raw": node.attrs.kind, class: "doc-raw" }, ["code", 0]],
});

/** A GitHub alert quote (`> [!NOTE]`): a coloured box of paragraphs with a kind. */
const Callout = Node.create({
  name: "callout",
  group: "block",
  content: "paragraph+",
  defining: true,
  addAttributes() {
    return { type: { default: "NOTE", rendered: false, parseHTML: (element: HTMLElement) => element.getAttribute("data-callout") ?? "NOTE" } };
  },
  parseHTML: () => [{ tag: "div[data-callout]" }],
  renderHTML: ({ node }) => ["div", { "data-callout": node.attrs.type, class: "doc-callout" }, 0],
});

/** What a Doc holds, and no more: what Markdown can say (decision 0025). */
export const docExtensions: AnyExtension[] = [
  StarterKit.configure({
    heading: { levels: [1, 2, 3, 4, 5, 6] },
    // Markdown has no underline, and a link opens by a click only where the page is not being edited.
    underline: false,
    link: { openOnClick: false, autolink: false, protocols: ["http", "https", "mailto"] },
  }),
  TaskList,
  TaskItem.configure({ nested: true }),
  DocImage.configure({ inline: true }),
  Table.configure({ resizable: false }),
  TableRow,
  TableHeader,
  TableCell,
  BlockIndex,
  RawBlock,
  Callout,
];

/** The extensions for an editor over one Doc: the same as `docExtensions`, with its pictures shown from `resolve(src)`. */
export function editorExtensions(resolve: (src: string) => string): AnyExtension[] {
  return docExtensions.map((extension) => (extension.name === "image" ? DocImage.configure({ inline: true, resolve }) : extension));
}

let manager: MarkdownManager | null = null;
const markdown = () => (manager ??= new MarkdownManager({ extensions: docExtensions }));

/** What the editor read for a block, to tell later whether the person changed it. */
export interface Loaded {
  text: string;
  key: string;
}

/** A node without the index it carries: two nodes with the same key hold the same content. */
function nodeKey(node: PMNode | JSONContent): string {
  const json = "toJSON" in node ? (node.toJSON() as JSONContent) : node;
  return JSON.stringify(json, (key, value: unknown) => (key === "blockIndex" ? undefined : value));
}

/** The words with the character references the parser left in them (`&copy;`) read; code keeps its own. */
function withCharacters(node: JSONContent): JSONContent {
  if (node.type === "codeBlock" || node.marks?.some((mark) => mark.type === "code")) return node;
  return { ...node, ...(node.text && { text: decoded(node.text) }), ...(node.content && { content: node.content.map(withCharacters) }) };
}

/** The link definitions of the Doc, which its other blocks name (`[policy]: https://…`). */
const definitionsOf = (blocks: DocBlock[]) => blocks.filter((block) => block.kind === "other").map((block) => block.text).join("\n\n");

/** A callout block as a node, or null when its body is more than paragraphs. */
function calloutNode(text: string, index: number, parse: (text: string) => JSONContent[]): JSONContent | null {
  const [head, ...rest] = text.split(/\r\n?|\n/);
  const type = CALLOUT_HEAD.exec(head.trim())?.[1]?.toUpperCase();
  if (!type) return null;
  const body = rest.map((line) => line.replace(/^\s{0,3}>\s?/, "")).join("\n");
  const parsed = body.trim() ? parse(body) : [{ type: "paragraph" }];
  if (!parsed.length || parsed.some((node) => node.type !== "paragraph")) return null;
  return { type: "callout", attrs: { type, blockIndex: index }, content: parsed };
}

/** A row with more cells than its header, which the editor's table has no place for. */
function hasExtraCells(text: string): boolean {
  const [head, , ...rows] = text.split(/\r\n?|\n/).map((line) => line.trim().replace(/^\||(?<!\\)\|$/g, "").split(/(?<!\\)\|/));
  return rows.some((row) => row.slice(head.length).some((cell) => cell.trim()));
}

function blockNode(block: DocBlock, definitions: string): JSONContent {
  const raw = (): JSONContent => ({ type: "rawBlock", attrs: { kind: block.kind, blockIndex: block.index }, content: [{ type: "text", text: block.text }] });
  if (RAW_KINDS.has(block.kind) || (block.kind === "table" && hasExtraCells(block.text))) return raw();
  // Read alone, a block does not know the addresses its links name.
  const known = (text: string) => (definitions && text.includes("[") ? `${text}\n\n${definitions}` : text);
  const parse = (text: string) => (markdown().parse(known(text)).content ?? []).map(withCharacters);
  // An edit writes the whole block again, so one the editor would write with another meaning
  // (a picture that is a link, a fence inside a fence) is shown, and edited, as its source.
  const kept = (node: JSONContent) => (sameMeaning(markdown().instance, known(block.text), jsonMarkdown(node)) ? node : raw());
  try {
    if (block.kind === "callout") {
      const callout = calloutNode(block.text, block.index, parse);
      return callout ? kept(callout) : raw();
    }
    const parsed = parse(block.text);
    // Anything but one node is something the editor would not write back as it is.
    if (parsed.length !== 1) return raw();
    // A paragraph of one picture comes back as the picture alone.
    const node = parsed[0].type === "image" ? { type: "paragraph", content: [parsed[0]] } : parsed[0];
    return kept({ ...node, attrs: { ...node.attrs, blockIndex: block.index } });
  } catch {
    return raw();
  }
}

/** The editor's content for a Doc's blocks. */
export function docContent(blocks: DocBlock[]): JSONContent {
  const definitions = definitionsOf(blocks);
  const nodes = blocks.map((block) => blockNode(block, definitions));
  return { type: "doc", content: nodes.length ? nodes : [{ type: "paragraph" }] };
}

/** What each block held when it was read, taken from the editor's own nodes (the schema fills in
 * attributes the content did not name, so the key must come from the node, not the JSON it was made from). */
export function loadedOf(doc: PMNode, blocks: DocBlock[]): Map<number, Loaded> {
  return new Map(blocks.map((block, i) => [block.index, { text: block.text, key: nodeKey(doc.child(i)) }]));
}

/** An address as Markdown takes it: one with a space or an unmatched parenthesis goes in angle brackets. */
function address(url: string): string {
  let open = 0;
  const balanced = [...url].every((c) => (open += c === "(" ? 1 : c === ")" ? -1 : 0) >= 0) && open === 0;
  return balanced && !/[\s<>]/.test(url) ? url : `<${url.replace(/[<>\\]/g, "\\$&")}>`;
}

/** The node with its addresses, captions and titles spelled for Markdown, which the serializer puts in as they are. */
function spelled(node: JSONContent, listed = false): JSONContent {
  const title = (value: unknown) => (typeof value === "string" ? value.replace(/["\\]/g, "\\$&") : value);
  const attrs = node.type === "image" ? { ...node.attrs, src: address(String(node.attrs?.src ?? "")), alt: String(node.attrs?.alt ?? "").replace(/[[\]\\]/g, "\\$&"), title: title(node.attrs?.title) } : node.attrs;
  const marks = node.marks?.map((mark) => (mark.type === "link" ? { ...mark, attrs: { ...mark.attrs, href: address(String(mark.attrs?.href ?? "")), title: title(mark.attrs?.title) } } : mark));
  const inList = listed || node.type === "listItem" || node.type === "taskItem";
  // The serializer starts a wrapped line of an item at the margin, where it can read as the end of the list.
  const text = inList && node.type === "text" && node.text?.replace(/\s*\n\s*/g, " ");
  const inside = (child: JSONContent) => spelled(child, inList && node.type !== "codeBlock");
  return { ...node, ...(text && { text }), ...(attrs && { attrs }), ...(marks && { marks }), ...(node.content && { content: node.content.map(inside) }) };
}

/** Words that open a paragraph's line the way a list, a heading, a rule or a table row does stay words. */
const plainLines = (text: string) =>
  text
    .split("\n")
    .map((line) => line.replace(/^[ \t]+/, "").replace(/^(\d{1,9})(?=[.)](\s|$))/, "$1\\").replace(/^(?=(#{1,6}|[-+])(\s|$)|=+\s*$|[-:|][-:| ]*$)/, "\\"))
    .join("\n");

/** A node's markdown with no blank line around it. */
function jsonMarkdown(node: JSONContent): string {
  if (node.type === "rawBlock") return (node.content ?? []).map((part) => part.text ?? "").join("");
  if (node.type === "callout") {
    const body = (node.content ?? []).map(jsonMarkdown).filter(Boolean).join("\n\n");
    return [`> [!${node.attrs?.type as string}]`, ...(body ? body.split("\n").map((line) => (line ? `> ${line}` : ">")) : [])].join("\n");
  }
  const text = markdown().serialize({ type: "doc", content: [spelled(node)] }).replace(/^\n+/, "").trimEnd();
  return node.type === "paragraph" ? plainLines(text) : text;
}

export const nodeMarkdown = (node: PMNode): string => jsonMarkdown(node.toJSON() as JSONContent);

/** Where a block of the file will be in the editor after a save: a node's position and its content. */
export interface Slot {
  pos: number;
  key: string;
}

/** The edits that bring the file to what the editor holds, and where each block of the saved file is.
 * Only a block the person changed is named: the rest of the file stays as it is, byte for byte. A node
 * that is not in the file's order (moved, or pasted twice) is a new block, and its old place is deleted. */
export function docEdits(doc: PMNode, loaded: Map<number, Loaded>): { edits: DocEdit[]; slots: Slot[] } {
  const edits: DocEdit[] = [];
  const slots: Slot[] = [];
  const kept = new Set<number>();
  const claimed = new Set<number>();
  let last = -1;
  let after = -1;
  let fresh: { after: number; texts: string[] } | null = null;
  const flush = () => {
    if (fresh) edits.push({ op: "insert", after: fresh.after, text: fresh.texts.join("\n\n") });
    fresh = null;
  };
  doc.forEach((node, pos) => {
    const index = node.attrs.blockIndex as number | null;
    const old = index == null ? undefined : loaded.get(index);
    if (old && index != null && index > last && !claimed.has(index)) {
      last = index;
      claimed.add(index);
      const key = nodeKey(node);
      const text = key === old.key ? old.text : nodeMarkdown(node);
      if (!text.trim()) return;
      flush();
      kept.add(index);
      after = index;
      slots.push({ pos, key });
      if (text !== old.text) edits.push({ op: "replace", index, expected: old.text, text });
      return;
    }
    const text = nodeMarkdown(node);
    if (!text.trim()) return;
    slots.push({ pos, key: nodeKey(node) });
    if (fresh && fresh.after === after) fresh.texts.push(text);
    else {
      flush();
      fresh = { after, texts: [text] };
    }
  });
  flush();
  for (const [index, old] of loaded) if (!kept.has(index)) edits.push({ op: "delete", index, expected: old.text });
  return { edits, slots };
}
