import type { LogItem } from "./reducer";

const callOf = (item: Extract<LogItem, { kind: "tool" | "approval" }>) => JSON.stringify([item.toolName, item.arguments, item.result]);
// The replay draws these calls as cards of their own, and the saved card says how they ended.
const SHOWN_AS_CARDS = new Set(["ExitPlanMode", "CreateScheduledTask", "EditScheduledTask"]);

/** The history as it arrives, with the rows a live turn added on this connection (`earlier` holds
 * those of the one before). The server reads the history while the turn goes on, so it never holds
 * a call still running and may lack the newest results or reply. A reply saved just before the
 * event that ends it is the live one, left open so its event closes it instead of adding another.
 * The server sends open approvals and questions again after the replay. */
export function replayWithLiveRows(
  replayed: LogItem[], state: { items: LogItem[]; earlier: ReadonlySet<string>; historyReceived: boolean; turnInFlight: boolean },
): LogItem[] {
  // A replay on a connection that already had one comes after a turn, and holds all of it.
  if (state.historyReceived) return replayed;
  const rows = [...replayed];
  const turn = replayed.findLastIndex((item) => item.kind === "user") + 1;
  const matched = new Set<number>();
  const added: LogItem[] = [];
  for (const item of state.items) {
    if (state.earlier.has(item.id) || (item.kind === "tool" && SHOWN_AS_CARDS.has(item.toolName))) continue;
    if (item.kind === "agent") {
      const text = item.text.trim();
      if (item.streaming ? !state.turnInFlight : text === "") continue;
      // The tab may have joined in the middle of a reply, so it can hold only the end of one.
      const at = rows.findLastIndex((row, i) => i >= turn && text !== "" && row.kind === "agent" && row.text.trim().endsWith(text));
      const saved = rows[at];
      if (at < 0 || (item.streaming && at < rows.length - 1)) added.push(item);
      else if (item.streaming && saved.kind === "agent") rows[at] = { ...saved, id: item.id, streaming: true };
    } else if (item.kind === "tool" || (item.kind === "approval" && item.status === "approved")) {
      if (item.result === undefined && item.isError === undefined) {
        // An earlier call like it, or this one saved before its result event: the result tells.
        const like = rows.findLast((row, i) => i >= turn && row.kind === "tool" && callOf({ ...row, result: undefined }) === callOf(item));
        if (state.turnInFlight) added.push(like && item.kind === "tool" ? { ...item, savedAs: like.id } : item);
        continue;
      }
      const at = rows.findIndex((row, i) => i >= turn && !matched.has(i) && row.kind === "tool" && callOf(row) === callOf(item));
      if (at < 0) added.push(item);
      else matched.add(at);
    }
  }
  return [...rows, ...added];
}

/** The rows without the history's copy of a call that has just ended with the same result. */
export function withoutSavedCopy(items: LogItem[], ended: LogItem): LogItem[] {
  return items.filter((row) => ended.kind !== "tool" || row.id !== ended.savedAs || row.kind !== "tool" || callOf(row) !== callOf(ended));
}
