import { asksThePerson } from "../state/folderAccess";
import type { LogItem } from "../state/reducer";
import type { TurnEntry } from "./taskCard";
import { activityOf, blockedWriteOf, groupHasPendingApproval, isRunning, type ConversationActivity, type ToolRunGroup, type Turn } from "./transcriptGrouping";

/** The simple conversation view (Settings > General > Appearance) draws a turn without its tool
 * rows and in-between narration: the cards a person answers or reads stay, a running turn shows
 * one status line, and the reply shows once the turn ends. The transcript itself is unchanged, so
 * the detailed view still shows every step. */

/** The turn is held up by something the person has to answer, which says more than a status line. */
export function waitsOnThePerson(turn: Turn): boolean {
  return (
    turn.hasPendingApproval ||
    turn.items.some((item) => asksThePerson(item) || (item.kind === "plan" && item.status === "pending"))
  );
}

function hasChatVisual(entry: TurnEntry): boolean {
  return entry.kind === "tool_run" && entry.items.some((item) =>
    item.toolName === "ShowInteractiveVisual" && item.result !== undefined && !item.isError);
}

/** Keep visuals and the explanations between them together, even when the tool rows are hidden. */
export function simpleEntries(entries: TurnEntry[], live: boolean, finalAgentItem: LogItem | null): TurnEntry[] {
  const firstVisual = entries.findIndex(hasChatVisual);
  const lastVisual = entries.findLastIndex(hasChatVisual);
  return entries.filter((entry, index) => {
    if (entry.kind === "tool_run") return hasChatVisual(entry) || groupHasPendingApproval(entry)
      || entry.items.some((item) => blockedWriteOf(item) !== null);
    if (entry.kind === "agent") return !live && (entry === finalAgentItem || (index > firstVisual && index < lastVisual));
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
