import { useCallback, useState } from "react";
import type { SlideSave } from "../../lib/slideEditing";

type Step = "undo" | "redo" | "discard";

function saveNotice(result?: SlideSave, step?: Step) {
  if (!result?.receipt?.requested) return null;
  const { requested, allowed_consequences: related = [], unverified } = result.receipt;
  const label = step ? { undo: "Undo saved", redo: "Redo saved", discard: "Edits discarded" }[step] : "Saved";
  const fields = requested.map((item) => item.replace(/^(text|fill) (slide [0-9]+) (.+)$/, "$1 on $2, $3"));
  const changed = fields.join(", ") || (related.length ? "Related changes only" : "No changes reported");
  const summary = `${label} · ${changed}`;
  const warning = unverified?.length ? `Not verified · ${unverified.join(", ")}` : "";
  const detail = [summary, warning, ...related].filter(Boolean).join(" · ");
  return { summary, warning, detail };
}

export function useSlideSaveNotice(thread: string, path: string, refreshKey: string) {
  // A late reply from a closed file or an outside refresh must not certify the new preview.
  const key = JSON.stringify([thread, path, refreshKey]);
  const [last, setLast] = useState<{ key: string; notice: ReturnType<typeof saveNotice> } | null>(null);
  const [problem, setError] = useState<string | null>(null);
  const show = useCallback((result?: SlideSave, step?: Step) => setLast({ key, notice: saveNotice(result, step) }), [key]);
  const clear = useCallback(() => setLast(null), []);
  const setProblem = useCallback((message: string | null) => {
    if (message) clear();
    setError(message);
  }, [clear]);
  return { notice: last?.key === key ? last.notice : null, show, clear, problem, setProblem };
}
