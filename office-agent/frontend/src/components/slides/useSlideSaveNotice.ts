import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { SlideSave } from "../../lib/slideEditing";

type Step = "undo" | "redo" | "discard";

// A generated object's source key is a private binding, not a display name.
function changeText(item: string) {
  const match = /^(text|fill|insert|delete|edit) slide (\d+) object .+$/s.exec(item);
  if (!match) return item.replace(/^(text|fill) (slide [0-9]+) (.+)$/, "$1 on $2, $3");
  const [, action, slide] = match;
  const labels: Record<string, string> = { insert: "inserted object", delete: "deleted object", edit: "edited object" };
  return `${labels[action] ?? action} on slide ${slide}`;
}

function saveNotice(result?: SlideSave, step?: Step) {
  if (!result?.receipt?.requested) return null;
  const { requested, allowed_consequences: related = [], unverified } = result.receipt;
  const label = "Saved";
  const actions = { undo: "Undo saved", redo: "Redo saved", discard: "Edits discarded" };
  const empty = related.length ? "Related changes only" : "No changes reported";
  const summary = `${step ? actions[step] : label} · ${requested.map(changeText).join(", ") || empty}`;
  const warning = unverified?.length ? `Not verified · ${unverified.join(", ")}` : "";
  const detail = [summary, warning, ...related].filter(Boolean).join(" · ");
  return { label, summary, warning, related, detail };
}

export function useSlideSaveNotice(thread: string, path: string, refreshKey: string) {
  // A late reply from a closed file or an outside refresh must not certify the new preview.
  const scope = useMemo(() => ({ thread, path, refreshKey }), [thread, path, refreshKey]);
  const active = useRef(scope);
  useLayoutEffect(() => { active.current = scope; }, [scope]);
  const [last, setLast] = useState<{ scope: typeof scope; notice: ReturnType<typeof saveNotice> } | null>(null);
  const [failure, setFailure] = useState<{ scope: typeof scope; message: string } | null>(null);
  const show = useCallback((result?: SlideSave, step?: Step) => {
    if (active.current === scope) setLast({ scope, notice: saveNotice(result, step) });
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
  return { notice: last?.scope === scope ? last.notice : null, show, clear, problem, setProblem };
}
