import { useMemo, useRef } from "react";
import { slideWriter } from "./SlideRecovery";

type Kept = { version: string; text: string; clear: () => void };

/** The private draft of the slide being edited: what is typed until the typing ends, and each
 * change until its save is acknowledged. Typing that ends where it began leaves no draft of its
 * own, and a change that could not be saved keeps the one it had. */
export function useSlideDraft(threadId: string, path: string, index: number, onProblem: (message: string) => void) {
  const writer = useMemo(() => slideWriter(threadId, path, onProblem), [threadId, path, onProblem]);
  const kept = useRef<Kept | null>(null);
  const unsaved = useRef<Kept | null>(null);

  return useMemo(() => {
    const keep = (version: string, text: string) =>
      (kept.current = { version, text, clear: writer(version, { index, text }) });
    return {
      typed: (version: string, text: string) => void keep(version, text),
      /** Keeps a change on its way to the file; the function it returns is for when it is saved. */
      changed: (version: string, text: string) => {
        const own = (unsaved.current = keep(version, text));
        return () => {
          if (unsaved.current === own) unsaved.current = null;
          // Later typing that was taken back can have kept this same change again.
          const latest = kept.current?.text === text ? kept.current : own;
          latest.clear();
          if (kept.current === latest) kept.current = null;
        };
      },
      /** The typing ended with nothing changed. */
      unchanged: () => {
        const left = unsaved.current;
        if (!kept.current || kept.current === left) return;
        // The change keeps the version it was made on, so it is never offered for a newer slide.
        if (left) unsaved.current = keep(left.version, left.text);
        else {
          kept.current.clear();
          kept.current = null;
        }
      },
    };
  }, [writer, index]);
}
