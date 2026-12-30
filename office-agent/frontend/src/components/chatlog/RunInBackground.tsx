import { chat } from "../../lib/chatCopy";
import { useContext, useState } from "react";
import { isRunning } from "../../lib/transcriptGrouping";
import { DetachScript } from "./contexts";
import { type ToolOrApprovalItem } from "./types";

const SCRIPT_TOOLS = new Set(["RunPython", "RunNode"]);

/** Lets a script that is still running carry on as a background task, so the conversation
 * can go on. Only the two script tools have it, and only in the main conversation. */
export function RunInBackground({ item, live, inRow = false }: { item: ToolOrApprovalItem; live: boolean; inRow?: boolean }) {
  const detach = useContext(DetachScript);
  const [sent, setSent] = useState(false);
  const script = item.arguments.script;
  if (!detach || !SCRIPT_TOOLS.has(item.toolName) || typeof script !== "string" || !isRunning(item, live)) return null;
  return (
    <button
      type="button"
      disabled={sent}
      className={`${inRow ? "mb-3 ml-auto block" : "mt-1"} rounded-md border border-[var(--border)] px-2 py-0.5 text-xs text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)] disabled:opacity-60`}
      onClick={() => {
        setSent(true);
        detach(script);
      }}
    >
      {sent ? chat("moving") : chat("runInBackground")}
    </button>
  );
}
