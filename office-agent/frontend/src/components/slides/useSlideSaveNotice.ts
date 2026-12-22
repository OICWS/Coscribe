import { useCallback, useState } from "react";
import { saveNotice } from "../../lib/saveNotice";
import { filesCopy } from "../../lib/filesCopy";
import type { SlideSave } from "../../lib/slideEditing";

type Step = "undo" | "redo" | "discard";

function slideNotice(result?: SlideSave, step?: Step) {
  if (!result?.receipt?.requested) return null;
  const label = filesCopy(step ? ({ undo: "saveUndo", redo: "saveRedo", discard: "saveDiscarded" } as const)[step] : "saveSaved");
  return saveNotice(label, result.receipt);
}

export function useSlideSaveNotice(thread: string, path: string, refreshKey: string) {
  // A late reply from a closed file or an outside refresh must not certify the new preview.
  const key = JSON.stringify([thread, path, refreshKey]);
  // Keep the save itself, not its words, so the notice follows a change of language.
  const [last, setLast] = useState<{ key: string; result?: SlideSave; step?: Step } | null>(null);
  const [problem, setError] = useState<string | null>(null);
  const show = useCallback((result?: SlideSave, step?: Step) => setLast({ key, result, step }), [key]);
  const clear = useCallback(() => setLast(null), []);
  const setProblem = useCallback((message: string | null) => {
    if (message) clear();
    setError(message);
  }, [clear]);
  return { notice: last?.key === key ? slideNotice(last.result, last.step) : null, show, clear, problem, setProblem };
}
