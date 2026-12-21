import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { SlideSave } from "../../lib/slideEditing";

type Step = "undo" | "redo" | "discard";

// A generated object's source key is a private binding, not a display name.
function changeText(item: string, zh: boolean) {
  const match = /^(text|fill|insert|delete|edit) slide (\d+) object .+$/s.exec(item);
  if (!match) return item.replace(/^(text|fill) (slide [0-9]+) (.+)$/, "$1 on $2, $3");
  const [, action, slide] = match;
  const labels: Record<string, [string, string]> = {
    text: ["text", "修改文字"], fill: ["fill", "修改填充"], insert: ["inserted object", "添加对象"],
    delete: ["deleted object", "删除对象"], edit: ["edited object", "修改对象"],
  };
  return zh ? `第 ${slide} 页${labels[action][1]}` : `${labels[action][0]} on slide ${slide}`;
}

function saveNotice(result?: SlideSave, step?: Step) {
  if (!result?.receipt?.requested) return null;
  const { requested, allowed_consequences: related = [], unverified } = result.receipt;
  const zh = document.documentElement.lang.startsWith("zh");
  const label = zh ? "已保存" : "Saved";
  const actions = zh
    ? { undo: "已保存撤销操作", redo: "已保存重做操作", discard: "已放弃修改" }
    : { undo: "Undo saved", redo: "Redo saved", discard: "Edits discarded" };
  const fields = requested.map(item => changeText(item, zh));
  const empty = related.length ? (zh ? "仅有相关改动" : "Related changes only") : (zh ? "没有记录到改动" : "No changes reported");
  const summary = `${step ? actions[step] : label} · ${fields.join(zh ? "、" : ", ") || empty}`;
  const limits = (unverified ?? []).map(item => zh
    ? item.replace(/^Visual fidelity of slide (\d+) after SVG conversion$/, "第 $1 页转换后的显示效果")
    : item);
  const warning = limits.length ? `${zh ? "未核验" : "Not verified"} · ${limits.join(zh ? "、" : ", ")}` : "";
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
