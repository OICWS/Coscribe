import { useEffect, useRef, useState, type ClipboardEvent, type DragEvent } from "react";
import { uploadSlidePicture } from "../../lib/slideEditing";
import type { Insert } from "../../lib/slideSource";

function image(data: DataTransfer) {
  return Array.from(data.files).find((file) => file.type.startsWith("image/"));
}

/** A screenshot can carry HTML and plain text too. Only consume it inside the slide. */
export function pictureInput(add: (file: File) => void) {
  const receive = (e: ClipboardEvent | DragEvent, data: DataTransfer) => {
    const file = image(data);
    if (!file) return;
    e.preventDefault();
    e.stopPropagation();
    add(file);
  };
  return {
    onPasteCapture: (e: ClipboardEvent) => receive(e, e.clipboardData),
    onDragOver: (e: DragEvent) => {
      if (e.dataTransfer.types.includes("Files")) {
        e.preventDefault();
        e.stopPropagation();
        e.dataTransfer.dropEffect = "copy";
      }
    },
    onDrop: (e: DragEvent) => receive(e, e.dataTransfer),
  };
}

/** Owned by one mounted slide revision. Leaving it cancels all pending insertions. */
export function usePictureInsert(
  threadId: string,
  path: string,
  insert: { what: Insert | File } | null,
  onInserted: () => void,
  onProblem: (message: string | null) => void,
  ready: boolean,
  typing: boolean,
  stop: () => void,
) {
  const [files, setFiles] = useState<File[]>([]);
  const addPicture = (file: File) => {
    stop();
    setFiles((list) => [...list, file]);
  };
  const [picture, setPicture] = useState<{ what: Insert; preview: string } | null>(null);
  const file = files[0];
  const handled = useRef<object | null>(null);
  const previews = useRef(new Set<string>());
  useEffect(() => {
    const active = previews.current;
    return () => active.forEach((url) => URL.revokeObjectURL(url));
  }, []);
  useEffect(() => {
    if (!(insert?.what instanceof File) || handled.current === insert) return;
    handled.current = insert;
    addPicture(insert.what);
    onInserted();
  }, [insert]);
  useEffect(() => {
    if (!file || !ready || picture) return;
    const controller = new AbortController();
    uploadSlidePicture(threadId, path, file, controller.signal).then(
      (result) => {
        if (controller.signal.aborted) return;
        const preview = URL.createObjectURL(file);
        previews.current.add(preview);
        setPicture({ what: { kind: "picture", ...result }, preview });
      },
      (e: unknown) => {
        if (controller.signal.aborted) return;
        onProblem(e instanceof Error ? e.message : String(e));
        setFiles((list) => list.slice(1));
      },
    );
    return () => controller.abort();
  }, [file, ready, threadId, path, picture, onProblem]);
  const finishPicture = () => {
    setPicture(null);
    setFiles((list) => list.slice(1));
  };
  if (insert && !(insert.what instanceof File)) return { addPicture, command: insert as { what: Insert }, finish: onInserted };
  return { addPicture, command: typing ? null : picture, finish: finishPicture };
}
