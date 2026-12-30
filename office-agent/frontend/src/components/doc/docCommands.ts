import { copy } from "./copy";
import type { Editor } from "@tiptap/core";
import { CALLOUT_TYPES } from "./docModel";
import type { MenuEntry } from "../slides";

type Chain = ReturnType<Editor["chain"]>;
const run = (editor: Editor, command: (chain: Chain) => { run: () => boolean }) => () => void command(editor.chain().focus()).run();

/** What the "+" menu inserts (and the list menu offers): the blocks Markdown can hold. */
export function insertEntries(editor: Editor): MenuEntry[] {
  const at = (command: (chain: Chain) => { run: () => boolean }) => run(editor, command);
  return [
    { label: copy("bulletedList"), onSelect: at((c) => c.toggleBulletList()) },
    { label: copy("numberedList"), onSelect: at((c) => c.toggleOrderedList()) },
    { label: copy("checklist"), onSelect: at((c) => c.toggleTaskList()) },
    "divider",
    { label: copy("heading1"), onSelect: at((c) => c.setHeading({ level: 1 })) },
    { label: copy("heading2"), onSelect: at((c) => c.setHeading({ level: 2 })) },
    { label: copy("heading3"), onSelect: at((c) => c.setHeading({ level: 3 })) },
    "divider",
    { label: copy("quote"), onSelect: at((c) => c.toggleBlockquote()) },
    { label: copy("codeBlock"), onSelect: at((c) => c.toggleCodeBlock()) },
    { label: copy("divider"), onSelect: at((c) => c.setHorizontalRule()) },
    { label: copy("table"), onSelect: at((c) => c.insertTable({ rows: 3, cols: 3, withHeaderRow: true })) },
    "divider",
    { label: copy("callout"), submenu: CALLOUT_TYPES.map((type) => ({ label: titled(type), onSelect: at((c) => c.insertContent({ type: "callout", attrs: { type }, content: [{ type: "paragraph" }] })) })) },
    {
      label: copy("chart"),
      submenu: CHART_KINDS.map((kind) => ({
        label: titled(kind),
        onSelect: at((c) => c.insertContent({ type: "rawBlock", attrs: { kind: "chart" }, content: [{ type: "text", text: chartSource(kind) }] })),
      })),
    },
  ];
}

const titled = (word: typeof CALLOUT_TYPES[number] | typeof CHART_KINDS[number]) => copy(word);
const CHART_KINDS = ["bar", "line", "pie"] as const;
const chartSource = (kind: string) => `\`\`\`chart\n${kind} Title\n| Category | Value |\n| --- | --- |\n| A | 3 |\n| B | 5 |\n\`\`\``;

/** What changes a callout's kind, offered while the caret is in one. */
export function calloutEntries(editor: Editor): MenuEntry[] {
  const current = editor.getAttributes("callout").type as string;
  return CALLOUT_TYPES.map((type) => ({ label: titled(type), checked: current === type, onSelect: () => void editor.chain().focus().updateAttributes("callout", { type }).run() }));
}

export function listEntries(editor: Editor): MenuEntry[] {
  return [
    { label: copy("bulletedList"), checked: editor.isActive("bulletList"), onSelect: run(editor, (c) => c.toggleBulletList()) },
    { label: copy("numberedList"), checked: editor.isActive("orderedList"), onSelect: run(editor, (c) => c.toggleOrderedList()) },
    { label: copy("checklist"), checked: editor.isActive("taskList"), onSelect: run(editor, (c) => c.toggleTaskList()) },
  ];
}

export type TextStyle = "Text" | `H${1 | 2 | 3 | 4 | 5 | 6}`;

export const currentStyle = (editor: Editor): TextStyle => {
  for (const level of [1, 2, 3, 4, 5, 6] as const) if (editor.isActive("heading", { level })) return `H${level}`;
  return "Text";
};

export function styleEntries(editor: Editor): MenuEntry[] {
  const current = currentStyle(editor);
  const entry = (label: TextStyle, command: (chain: Chain) => { run: () => boolean }): MenuEntry => ({ label: label === "Text" ? copy("text") : label, checked: current === label, onSelect: run(editor, command) });
  return [entry("Text", (c) => c.setParagraph()), entry("H1", (c) => c.setHeading({ level: 1 })), entry("H2", (c) => c.setHeading({ level: 2 })), entry("H3", (c) => c.setHeading({ level: 3 }))];
}

/** What the "…" of a table offers: rows and columns added or taken out, and the table itself. */
export function tableEntries(editor: Editor): MenuEntry[] {
  const at = (command: (chain: Chain) => { run: () => boolean }) => run(editor, command);
  return [
    { label: copy("addRowAbove"), onSelect: at((c) => c.addRowBefore()) },
    { label: copy("addRowBelow"), onSelect: at((c) => c.addRowAfter()) },
    { label: copy("addColumnLeft"), onSelect: at((c) => c.addColumnBefore()) },
    { label: copy("addColumnRight"), onSelect: at((c) => c.addColumnAfter()) },
    "divider",
    { label: copy("deleteRow"), onSelect: at((c) => c.deleteRow()) },
    { label: copy("deleteColumn"), onSelect: at((c) => c.deleteColumn()) },
    { label: copy("deleteTable"), danger: true, onSelect: at((c) => c.deleteTable()) },
  ];
}
