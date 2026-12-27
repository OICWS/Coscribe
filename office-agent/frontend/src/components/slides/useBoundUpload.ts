import { useCallback, useEffect, useRef } from "react";
import { uploadSlidePicture } from "../../lib/slideEditing";

/** Uploads a picture for the slide as it was when the upload started: one that ends on a slide
 * changed or closed since is not inserted. */
export function useBoundUpload(
  threadId: string, path: string, index: number, onProblem: (message: string | null) => void,
  generation: React.RefObject<number>, invalid: React.RefObject<boolean>,
  queue: React.RefObject<Promise<void>>, version: React.RefObject<string>,
) {
  const pending = useRef(new Set<AbortController>());
  useEffect(() => {
    const uploads = pending.current;
    return () => {
      if (uploads.size) onProblem("Picture not inserted. The slide was closed before the upload finished.");
      for (const controller of uploads) controller.abort();
      uploads.clear();
    };
  }, [onProblem]);

  return useCallback(async (file: File) => {
    const started = generation.current;
    const controller = new AbortController();
    pending.current.add(controller);
    const current = () => {
      if (!controller.signal.aborted && !invalid.current && started === generation.current) return true;
      if (!controller.signal.aborted) onProblem("Picture not inserted. The slide changed. Try again on the current slide.");
      return false;
    };
    try {
      // A paste may have just committed the typed text. Use only that save's acknowledgement.
      await queue.current;
      if (!current()) return null;
      const asset = await uploadSlidePicture(threadId, path, index, version.current, file, controller.signal);
      return current() ? { ...asset, current } : null;
    } catch (e) {
      if (!controller.signal.aborted) onProblem(e instanceof Error ? e.message : String(e));
      return null;
    } finally {
      pending.current.delete(controller);
    }
  }, [threadId, path, index, onProblem, generation, invalid, queue, version]);
}
