import { useMemo, useRef } from "react";
import { slideWriter } from "./SlideRecovery";

type Kept = { fingerprint?: string; version: string; text: string; clear: () => void };

/** The private draft of the slide being edited: what is typed until the typing ends, and each
 * change until its save is acknowledged. Typing that ends where it began leaves no draft of its
 * own, and a change that could not be saved keeps the one it had. */
export function useSlideDraft(threadId: string, path: string, index: number, onProblem: (message: string) => void) {
  const writer = useMemo(() => slideWriter(threadId, path, onProblem), [threadId, path, onProblem]);
  const kept = useRef<Kept | null>(null);
  const unsaved = useRef<Kept | null>(null);

  return useMemo(() => {
    const store = (version: string, text: string, fingerprint?: string) => writer(version, { index, text }, fingerprint);
    return {
      typed: (version: string, text: string, fingerprint?: string) => void (kept.current = { version, text, fingerprint, clear: store(version, text, fingerprint) }),
      /** Keeps a change on its way to the file; the function it returns is for when it is saved. */
      changed: (version: string, text: string, fingerprint?: string) => {
        const own: Kept = { version, text, fingerprint, clear: store(version, text, fingerprint) };
        kept.current = unsaved.current = own;
        return () => {
          own.clear();
          if (unsaved.current === own) unsaved.current = null;
          if (kept.current === own) kept.current = null;
        };
      },
      /** The typing ended with nothing changed. */
      unchanged: () => {
        const left = unsaved.current;
        if (!kept.current || kept.current === left) return;
        // The typing took the place of the change's draft. The change is kept again, with the version
        // it was made on, so it is never offered for a newer slide, and its own save clears it.
        if (left) left.clear = store(left.version, left.text, left.fingerprint);
        else kept.current.clear();
        kept.current = left;
      },
    };
  }, [writer, index]);
}
