import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { SlideSave } from "../../lib/slideEditing";
import { copy } from "./copy";
import { changeText, limitText } from "./slideReceipt";

type Step = "undo" | "redo" | "discard";

type Save = { result?: SlideSave; step?: Step };

const ACTIONS = { undo: "undoSaved", redo: "redoSaved", discard: "editsDiscarded" } as const;

function saveNotice({ result, step }: Save) {
  if (!result?.receipt?.requested) return null;
  const { requested, allowed_consequences: related = [], unverified } = result.receipt;
  const list = (items: string[]) => items.join(copy("receiptSeparator"));
  const label = copy("saved");
  const changes = list(requested.map(changeText)) || copy(related.length ? "relatedChangesOnly" : "noChangesReported");
  const summary = `${step ? copy(ACTIONS[step]) : label} · ${changes}`;
  const warning = unverified?.length ? copy("notVerified", { items: list(unverified.map(limitText)) }) : "";
  const detail = [summary, warning, ...related].filter(Boolean).join(" · ");
  return { label, summary, warning, related, detail };
}

export function useSlideSaveNotice(thread: string, path: string, refreshKey: string) {
  // A late reply from a closed file or an outside refresh must not certify the new preview.
  const scope = useMemo(() => ({ thread, path, refreshKey }), [thread, path, refreshKey]);
  const active = useRef(scope);
  useLayoutEffect(() => { active.current = scope; }, [scope]);
  const [last, setLast] = useState<{ scope: typeof scope; save: Save } | null>(null);
  const [failure, setFailure] = useState<{ scope: typeof scope; message: string } | null>(null);
  const show = useCallback((result?: SlideSave, step?: Step) => {
    if (active.current === scope) setLast({ scope, save: { result, step } });
  }, [scope]);
  const clear = useCallback(() => {
    if (active.current === scope) setLast(null);
  }, [scope]);
  const setProblem = useCallback((message: string | null) => {
    if (active.current !== scope) return;
    if (message) clear();
    setFailure(message ? { scope, message } : null);
  }, [scope, clear]);
  const problem = failure?.scope === scope ? failure.message : null;
  return { notice: last?.scope === scope ? saveNotice(last.save) : null, show, clear, problem, setProblem };
}
