import { stepSlideHistory, type SlideHistory } from "../../lib/slideEditing";
import type { SlideDeck } from "../../lib/slides";

const NONE: SlideHistory = { undo: null, redo: null };

/** A separate history request could describe a newer change than the preview shows. */
export function useSlideHistory(
  threadId: string,
  path: string,
  deck: SlideDeck | null,
  onStepped: () => void,
  onProblem: (message: string | null) => void,
) {
  const version = deck?.version;
  const history = (version && deck?.history) || NONE;
  const step = (action: "undo" | "redo" | "discard") => {
    if (!version || !history[action === "redo" ? "redo" : "undo"]) return;
    stepSlideHistory(threadId, path, version, action).then(
      () => {
        onProblem(null);
        onStepped();
      },
      (e: unknown) => onProblem(e instanceof Error ? e.message : String(e)),
    );
  };
  return { history, step, version };
}
