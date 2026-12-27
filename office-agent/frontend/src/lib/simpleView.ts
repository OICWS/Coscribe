import { asksThePerson } from "../state/folderAccess";
import type { LogItem } from "../state/reducer";
import { isFailedTaskChange, type TurnEntry } from "./taskCard";
import { activityOf, blockedWriteOf, groupHasPendingApproval, isRunning, type ConversationActivity, type ToolRunGroup, type Turn } from "./transcriptGrouping";

/** The simple conversation view (Settings > General > Appearance) draws a turn without its tool
 * rows and in-between narration: the cards a person answers or reads stay, a running turn shows
 * one status line, and the reply shows once the turn ends. The transcript itself is unchanged, so
 * the detailed view still shows every step. */

/** The turn is held up by something the person has to answer, which says more than a status line. */
export function waitsOnThePerson(turn: Turn): boolean {
  return (
    turn.hasPendingApproval ||
    turn.items.some((item) => asksThePerson(item) || ((item.kind === "plan" || item.kind === "task_draft") && item.status === "pending"))
  );
}

/** Whether the turn has nothing going on but the model: no call is running, no words are arriving and
 * nothing waits on the person. */
export function waitsOnTheModel(turn: Turn): boolean {
  const last = turn.items.at(-1);
  if (waitsOnThePerson(turn) || (last?.kind === "agent" && last.streaming)) return false;
  return !turn.items.some((item) => (item.kind === "tool" || item.kind === "approval") && isRunning(item, true));
}

const VISUAL_TOOLS = new Set(["ShowInteractiveVisual", "ShowSpreadsheetChart"]);

function hasChatVisual(entry: TurnEntry | undefined): boolean {
  return entry?.kind === "tool_run" && entry.items.some((item) =>
    VISUAL_TOOLS.has(item.toolName) && item.result !== undefined && !item.isError);
}

/** Which of a turn's entries the simple view draws. A tool run stays while it holds an approval,
 * which is never hidden, a write a folder refused, whose card offers access, or a chat visual. The
 * model's words show only once the turn ends: its reply, and around visuals the lead-in just
 * before each one and the explanations between them, since the visuals read with those. */
export function simpleEntries(entries: TurnEntry[], live: boolean, finalAgentItem: LogItem | null): TurnEntry[] {
  const firstVisual = entries.findIndex(hasChatVisual);
  const lastVisual = entries.findLastIndex(hasChatVisual);
  return entries.filter((entry, index) => {
    if (entry.kind === "tool_run") return hasChatVisual(entry) || groupHasPendingApproval(entry)
      || entry.items.some((item) => isFailedTaskChange(item) || blockedWriteOf(item) !== null);
    if (entry.kind === "agent") {
      return !live && (entry === finalAgentItem || hasChatVisual(entries[index + 1])
        || (index > firstVisual && index < lastVisual));
    }
    return true;
  });
}

/** A run waiting on an approval, as the simple view draws it: the calls the person must answer,
 * without the finished ones before them in the same run. */
export function onlyPendingApprovals(group: ToolRunGroup): ToolRunGroup {
  return { ...group, items: group.items.filter((item) => item.kind === "approval" && item.status === "pending") };
}

/** The status line's words: the latest running call's activity, or Thinking between calls. */
export function currentActivity(items: LogItem[], connectorTools: ReadonlySet<string>): ConversationActivity {
  const running = items.findLast(
    (item): item is Extract<LogItem, { kind: "tool" | "approval" }> =>
      (item.kind === "tool" || item.kind === "approval") && isRunning(item, true),
  );
  return running ? activityOf(running, connectorTools) : "Thinking";
}
