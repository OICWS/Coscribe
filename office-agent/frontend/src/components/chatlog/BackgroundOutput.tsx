import type { BackgroundRun } from "../../lib/backgroundTasks";
import { chat } from "../../lib/chatCopy";
import { useBackgroundLog } from "./useBackgroundLog";
import { ToolCardBody } from "./ToolCardBody";

/** What a script or command left in the background has printed: the call's own result holds only
 * what came before it was moved. */
export function BackgroundOutput({ run }: { run: BackgroundRun }) {
  const log = useBackgroundLog(run.taskId, run.status);
  const output = log?.output.trimEnd();
  if (output) return <ToolCardBody block={{ kind: "text", text: output, printed: true }} />;
  const empty = log === null ? "loading" : run.status === "running" ? "noOutputYet" : "noOutput";
  return <p className="px-3 py-2 text-sm text-[var(--muted)]">{chat(empty)}</p>;
}
