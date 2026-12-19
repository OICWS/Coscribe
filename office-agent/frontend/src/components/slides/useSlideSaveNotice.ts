import { useCallback, useState } from "react";
import { saveNotice } from "../../lib/saveNotice";
import type { SlideSave } from "../../lib/slideEditing";

type Step = "undo" | "redo" | "discard";

function slideNotice(result?: SlideSave, step?: Step) {
  if (!result?.receipt?.requested) return null;
  const label = step ? { undo: "Undo saved", redo: "Redo saved", discard: "Edits discarded" }[step] : "Saved";
  return saveNotice(label, result.receipt);
}

export function useSlideSaveNotice(thread: string, path: string, refreshKey: string) {
  // A late reply from a closed file or an outside refresh must not certify the new preview.
  const key = JSON.stringify([thread, path, refreshKey]);
  const [last, setLast] = useState<{ key: string; notice: ReturnType<typeof slideNotice> } | null>(null);
  const [problem, setError] = useState<string | null>(null);
  const show = useCallback((result?: SlideSave, step?: Step) => setLast({ key, notice: slideNotice(result, step) }), [key]);
  const clear = useCallback(() => setLast(null), []);
  const setProblem = useCallback((message: string | null) => {
    if (message) clear();
    setError(message);
  }, [clear]);
  return { notice: last?.key === key ? last.notice : null, show, clear, problem, setProblem };
}
