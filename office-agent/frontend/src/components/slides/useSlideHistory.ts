import { stepSlideHistory, type SlideHistory, type SlideSave } from "../../lib/slideEditing";
import type { NativeControls } from "./NativeSlideEditor";
import type { SlideDeck } from "../../lib/slides";

const NONE: SlideHistory = { undo: null, redo: null };

/** A separate history request could describe a newer change than the preview shows. */
export function useSlideHistory(
  threadId: string,
  path: string,
  deck: SlideDeck | null,
  onStepped: (result: SlideSave, action: "undo" | "redo" | "discard") => void,
  onProblem: (message: string | null) => void,
  controls: React.RefObject<NativeControls | null>,
  inSlideView: boolean,
) {
  if (deck?.native) {
    const native = deck.native;
    const history: SlideHistory = {
      undo: inSlideView && native.undo ? "you" : null,
      redo: inSlideView && native.redo ? "you" : null,
    };
    const step = (action: "undo" | "redo" | "discard") => {
      if (action !== "discard" && history[action]) controls.current?.step(action);
    };
    return { history, step, version: native.version, canDiscard: false };
  }
  const version = deck?.version;
  const history = (version && deck?.history) || NONE;
  const step = (action: "undo" | "redo" | "discard") => {
    if (!version || !history[action === "redo" ? "redo" : "undo"]) return;
    stepSlideHistory(threadId, path, version, action).then(
      (result) => {
        onProblem(null);
        onStepped(result, action);
      },
      (e: unknown) => onProblem(e instanceof Error ? e.message : String(e)),
    );
  };
  return { history, step, version, canDiscard: history.undo === "you" };
}
