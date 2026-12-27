// @vitest-environment jsdom
import { Editor } from "@tiptap/core";
import { act, useRef } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, onTestFinished, vi } from "vitest";
import type { DocBlock } from "../../lib/docFile";
import { DocPictureDrop } from "../../lib/docPictures";
import { docContent, docEdits, docExtensions, loadedOf } from "./docModel";
import { useAddPicture } from "./useAddPicture";

// The report's document: words selected above, the picture dropped on a paragraph further down.
const blocks: DocBlock[] = [
  { index: 0, kind: "heading", text: "# Inspection" },
  { index: 1, kind: "paragraph", text: "Preserve these instructions." },
  { index: 2, kind: "paragraph", text: "Place the photo here." },
];

function open() {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  let answer!: () => void;
  vi.stubGlobal("fetch", () => new Promise<Response>((resolve) => { answer = () => resolve(Response.json({ src: "a.doc/assets/bin.png" })); }));
  const add: { current: (file: File, at?: number) => void } = { current: () => undefined };
  const editor = new Editor({
    element: document.body.appendChild(document.createElement("div")),
    extensions: [...docExtensions, DocPictureDrop.configure({ onFile: (file, at) => add.current(file, at) })],
    content: docContent(blocks),
  });
  const loaded = loadedOf(editor.state.doc, blocks);
  const problem = vi.fn();
  function Host() {
    const ref = useRef<(file: File, at?: number) => void>(() => undefined);
    useAddPicture(ref, editor, "t", "a.md", problem);
    add.current = (file, at) => ref.current(file, at);
    return null;
  }
  const root = createRoot(document.createElement("div"));
  act(() => root.render(<Host />));
  onTestFinished(() => {
    act(() => root.unmount());
    editor.destroy();
    document.body.replaceChildren();
    vi.unstubAllGlobals();
  });
  const startOf = (index: number) => blocks.slice(0, index).reduce((at, _, i) => at + editor.state.doc.child(i).nodeSize, 1);
  const drop = (at: number) => {
    // jsdom lays nothing out, so the test says what is under the pointer.
    editor.view.posAtCoords = () => ({ pos: at, inside: -1, affinity: 1 });
    const event = new Event("drop", { bubbles: true, cancelable: true });
    Object.assign(event, { clientX: 1, clientY: 1, dataTransfer: { files: [new File(["x"], "bin.png", { type: "image/png" })], getData: () => "", types: ["Files"] } });
    act(() => void editor.view.dom.dispatchEvent(event));
    return event;
  };
  const uploaded = () => act(async () => { answer(); await new Promise((resolve) => setTimeout(resolve)); });
  return { editor, loaded, startOf, drop, uploaded, problem };
}

const select = (editor: Editor, from: number, to: number) => editor.commands.setTextSelection({ from, to });
const texts = (editor: Editor) => editor.state.doc.content.content.map((node) => node.textContent || node.firstChild?.type.name);

it("a dropped picture goes where it was dropped and leaves the selected words alone", async () => {
  const { editor, loaded, startOf, drop, uploaded } = open();
  select(editor, startOf(1), startOf(1) + blocks[1].text.length);
  expect(drop(startOf(2) + blocks[2].text.length).defaultPrevented).toBe(true);
  await uploaded();
  expect(texts(editor)).toEqual(["Inspection", "Preserve these instructions.", "Place the photo here.", "image"]);
  expect(docEdits(editor.state.doc, loaded).edits).toEqual([{ op: "insert", after: 2, text: "![bin](a.doc/assets/bin.png)" }]);
});

it("keeps the drop point while the person types above it", async () => {
  const { editor, startOf, drop, uploaded } = open();
  drop(startOf(2) + blocks[2].text.length);
  editor.commands.insertContentAt(startOf(0), "Bin ");
  await uploaded();
  expect(texts(editor)).toEqual(["Bin Inspection", "Preserve these instructions.", "Place the photo here.", "image"]);
});

it("does not add a picture where the drop point was deleted meanwhile", async () => {
  const { editor, startOf, drop, uploaded, problem } = open();
  drop(startOf(2) + 5);
  editor.commands.deleteRange({ from: startOf(2) - 1, to: editor.state.doc.content.size });
  await uploaded();
  expect(texts(editor)).toEqual(["Inspection", "Preserve these instructions."]);
  expect(problem).toHaveBeenCalledOnce();
});
