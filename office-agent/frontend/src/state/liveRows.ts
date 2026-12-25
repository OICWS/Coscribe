import type { LogItem } from "./reducer";

type Call = Extract<LogItem, { kind: "tool" | "approval" }>;
const callOf = (item: Call) => JSON.stringify([item.toolName, item.arguments]);
const isCall = (item: LogItem): item is Call => item.kind === "tool" || (item.kind === "approval" && item.status === "approved");

/** What the conversation shows once its history arrives: the replay, with the rows a live turn
 * added on this connection. `earlier` holds the rows of the connection before it.
 *
 * The server reads the history while the turn goes on, and a turn's events can arrive first. The
 * replay never holds a call still running, and may lack the newest results or reply. A row saved
 * just before the event that ends it is the live one, left open so its event closes it instead
 * of adding another. The server sends open approvals and questions again after the replay. */
export function replayWithLiveRows(
  replayed: LogItem[],
  state: { items: LogItem[]; earlier: ReadonlySet<string>; historyReceived: boolean; turnInFlight: boolean },
): LogItem[] {
  // A replay on a connection that already had one comes after a turn, and holds all of it.
  if (state.historyReceived) return replayed;
  const rows = [...replayed];
  const turn = replayed.findLastIndex((item) => item.kind === "user") + 1;
  const matched = new Set<number>();
  const added: LogItem[] = [];
  for (const item of state.items) {
    if (state.earlier.has(item.id)) continue;
    if (item.kind === "agent") {
      const text = item.text.trim();
      if (item.streaming ? !state.turnInFlight : text === "") continue;
      // The tab may have joined in the middle of a reply, so it can hold only the end of one.
      const at = rows.findLastIndex((row, i) => i >= turn && text !== "" && row.kind === "agent" && row.text.trim().endsWith(text));
      const saved = rows[at];
      if (at < 0 || (item.streaming && at < rows.length - 1)) added.push(item);
      else if (item.streaming && saved.kind === "agent") rows[at] = { ...saved, id: item.id, streaming: true };
    } else if (isCall(item)) {
      const running = item.result === undefined && item.isError === undefined;
      if (running && !state.turnInFlight) continue;
      const at = rows.findLastIndex((row, i) => i >= turn && !matched.has(i) && row.kind === "tool" && callOf(row) === callOf(item));
      // A call followed by a reply ended before that reply: it isn't the one running now.
      if (at < 0 || (running && rows.slice(at).some((row) => row.kind === "agent"))) added.push(item);
      else {
        matched.add(at);
        if (running) rows[at] = item;
      }
    }
  }
  return [...rows, ...added];
}
