import { copy } from "./copy";
import type { Editor } from "@tiptap/core";
import type { Transaction } from "@tiptap/pm/state";
import { Mapping } from "@tiptap/pm/transform";
import { useEffect, type RefObject } from "react";
import { pictureProblem, uploadPicture } from "../../lib/docPictures";

/** A picture belongs to the caret at paste time, or to the place it was dropped on, even if the
 * person has moved to another block by the time the server returns its path. */
export function useAddPicture(addRef: RefObject<(file: File, at?: number) => void>, editor: Editor | null, threadId: string, path: string, onProblem: (message: string | null) => void) {
  useEffect(() => {
    if (!editor) return;
    let active = true;
    addRef.current = async (file, at) => {
      const refused = pictureProblem(file);
      if (refused) return onProblem(refused);
      const selection = editor.state.selection;
      const start = at ?? selection.from;
      const mapping = new Mapping();
      const track = ({ transaction }: { transaction: Transaction }) => mapping.appendMapping(transaction.mapping);
      editor.on("transaction", track);
      try {
        const { src } = await uploadPicture(threadId, path, file);
        if (!active || editor.isDestroyed || !editor.isEditable) return;
        const anchor = mapping.mapResult(start, -1);
        if (anchor.deletedAcross) return onProblem(copy("thePasteLocationWasRemovedPasteThe"));
        // Never replace a newer selection or steal focus from the person's next edit.
        const unchanged = mapping.maps.length === 0 && selection.eq(editor.state.selection);
        editor.commands.insertContentAt(
          unchanged && at === undefined ? selection : anchor.pos,
          { type: "paragraph", content: [{ type: "image", attrs: { src, alt: file.name.replace(/\.[^.]+$/, "") } }] },
          { updateSelection: unchanged },
        );
      } catch (error) {
        if (active) onProblem(error instanceof Error ? error.message : String(error));
      } finally {
        editor.off("transaction", track);
      }
    };
    return () => {
      active = false;
      addRef.current = () => undefined;
    };
  }, [addRef, editor, threadId, path, onProblem]);
}
