import type { BackgroundRun } from "../../lib/backgroundTasks";
import { chat } from "../../lib/chatCopy";
import { Skeleton, SkeletonBar } from "../Skeleton";
import { useBackgroundLog } from "./useBackgroundLog";
import { ToolCardBody } from "./ToolCardBody";

/** What a script or command left in the background has printed: the call's own result holds only
 * what came before it was moved. */
export function BackgroundOutput({ run }: { run: BackgroundRun }) {
  const log = useBackgroundLog(run.taskId, run.status);
  if (!log) {
    return (
      <Skeleton label={chat("loading")} className="flex min-h-8 flex-col gap-2 px-3 py-2">
        <SkeletonBar className="h-3 w-3/5" />
        <SkeletonBar className="h-3 w-2/5" />
      </Skeleton>
    );
  }
  const output = log.output.trimEnd();
  if (output) return <ToolCardBody block={{ kind: "text", text: output, printed: true }} />;
  return <p className="px-3 py-2 text-sm text-[var(--muted)]">{chat(run.status === "running" ? "noOutputYet" : "noOutput")}</p>;
}
