import { copy } from "./copy";
import type { Editor } from "@tiptap/core";
import { Mapping } from "@tiptap/pm/transform";
import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { ViewerAdopted } from "../../lib/useOpenFile";
import { DocChangedError, saveDoc, type DocRead } from "../../lib/docFile";
import { docEdits, type Loaded } from "../../lib/docModel";

import { useDocRecovery } from "./useDocRecovery";

export type SaveState = { kind: "saved" } | { kind: "unsaved" } | { kind: "saving" } | { kind: "conflict" } | { kind: "error"; message: string };

const IDLE_MS = 1200;
/** The meta on a transaction that only gives the file's new indexes to the blocks: not an edit. */
const INDEXES_META = "docIndexes";

/** The editor saves itself a moment after the person stops typing. Closing retains the private draft. A save
 * names only the blocks that changed; the answer carries the indexes the blocks now have, which are put on
 * their nodes through whatever the person typed meanwhile. A save over a file that changed meanwhile
 * (coscribe's turn) is not forced: the person is offered the file as it is. */
export function useDocSave(editor: Editor | null, threadId: string, path: string, version: { current: string }, initial: Map<number, Loaded>, onLost: () => void) {
  const adopt = useContext(ViewerAdopted);
  // A reload or undo remounts the editor. Reopening the same path keeps its latest
  // acknowledged version even when the original DocRead predates an autosave.
  useEffect(() => {
    adopt?.(threadId, path, version.current);
  }, [adopt, threadId, path, version]);
  const [state, setState] = useState<SaveState>({ kind: "saved" });
  const recovery = useDocRecovery(threadId, path, editor, onLost);
  const { record, show, mounted } = recovery;
  const timer = useRef<number | undefined>(undefined);
  const flight = useRef<Mapping | null>(null);
  const pending = useRef<Promise<void> | null>(null);
  const acknowledged = useRef(true);
  const generation = useRef(0);
  const dirty = useRef(false);
  const loaded = useRef(initial);
  // A refused save stops this editor's saving for good: its retry, after a Reload has taken the
  // file's new version, would be accepted and write the old text over the file.
  const stopped = useRef(false);

  const save = useCallback(function save(): Promise<void> {
    window.clearTimeout(timer.current);
    timer.current = undefined;
    if (pending.current) return pending.current;
    const result = write();
    if (flight.current) pending.current = result;
    return result;

    async function write() {
      if (!editor || editor.isDestroyed || flight.current || !dirty.current || stopped.current) return;
      const { edits, slots } = docEdits(editor.state.doc, loaded.current);
      dirty.current = false;
      if (!edits.length) {
        acknowledged.current = true;
        return setState({ kind: "saved" });
      }
      acknowledged.current = false;
      const mapping = new Mapping();
      flight.current = mapping;
      setState({ kind: "saving" });
      try {
        const saved = await saveDoc(threadId, path, version.current, edits);
        if (!mounted.current || editor.isDestroyed) {
          if (!dirty.current && saved.blocks.length === slots.length) record(saved.version, [], loaded.current);
          return;
        }
        if (saved.blocks.length !== slots.length) return onLost();
        version.current = saved.version;
        adopt?.(threadId, path, saved.version);
        giveIndexes(editor, slots, saved, mapping);
        loaded.current = new Map(saved.blocks.map((block, i) => [block.index, { text: block.text, key: slots[i].key }]));
        // Typing continued while the save was in flight. Rebase that input on
        // the acknowledged block indexes instead of clearing it with the older save.
        acknowledged.current = true;
        record(saved.version, dirty.current ? docEdits(editor.state.doc, loaded.current).edits : [], loaded.current);
        setState(dirty.current ? { kind: "unsaved" } : { kind: "saved" });
      } catch (error) {
        if (!mounted.current || editor.isDestroyed) return;
        if (error instanceof DocChangedError) {
          stopped.current = true;
          // Only the person's own changes against the revision they edited: the rest of the page is
          // the old revision, which the newer file has replaced.
          show();
          if (!editor.isDestroyed) editor.setEditable(false);
          setState({ kind: "conflict" });
        } else setState({ kind: "error", message: error instanceof Error ? error.message : String(error) });
      } finally {
        flight.current = null;
        pending.current = null;
        if (mounted.current && dirty.current && !stopped.current && timer.current === undefined) timer.current = window.setTimeout(() => void save(), IDLE_MS);
      }
    }
  }, [editor, threadId, path, version, onLost, record, show, mounted, adopt]);

  useEffect(() => {
    if (!editor) return;
    const onTransaction = ({ transaction }: { transaction: { docChanged: boolean; getMeta: (key: string) => unknown; mapping: Mapping } }) => {
      if (!transaction.docChanged) return;
      flight.current?.appendMapping(transaction.mapping);
      if (transaction.getMeta(INDEXES_META)) return;
      generation.current += 1;
      dirty.current = true;
      record(version.current, docEdits(editor.state.doc, loaded.current).edits, loaded.current);
      setState((now) => (now.kind === "conflict" || now.kind === "error" ? now : { kind: "unsaved" }));
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => void save(), IDLE_MS);
    };
    editor.on("transaction", onTransaction);
    return () => {
      editor.off("transaction", onTransaction);
      window.clearTimeout(timer.current);
      timer.current = undefined;
    };
  }, [editor, save, record, version]);

  const ready = useCallback(() => !!editor && !editor.isDestroyed && mounted.current && !stopped.current && acknowledged.current, [editor, mounted]);
  const forExport = useExportVersion(save, ready, generation, dirty, version);
  return { state, loaded, flush: save, recovery, forExport };
}

function giveIndexes(editor: Editor, slots: { pos: number; key: string }[], saved: DocRead, mapping: Mapping) {
  const tr = editor.state.tr.setMeta(INDEXES_META, true).setMeta("addToHistory", false);
  slots.forEach((slot, i) => {
    const pos = mapping.map(slot.pos, 1);
    const node = tr.doc.nodeAt(pos);
    if (node && node.attrs.blockIndex !== saved.blocks[i].index) tr.setNodeMarkup(pos, undefined, { ...node.attrs, blockIndex: saved.blocks[i].index });
  });
  if (tr.docChanged) editor.view.dispatch(tr);
}

function useExportVersion(
  save: () => Promise<void>,
  ready: () => boolean,
  generation: { current: number },
  dirty: { current: boolean },
  version: { current: string },
) {
  return useCallback(async () => {
    const requested = generation.current;
    // An older write can still own the block indexes needed for this edit.
    do {
      await save();
      if (!ready()) {
        throw new Error(copy("wordExportStoppedResolveTheSaveProblem"));
      }
      if (requested !== generation.current) throw new Error(copy("wordExportStoppedTheTextChangedTry"));
    } while (dirty.current);
    return version.current;
  }, [save, version, ready, generation, dirty]);
}
