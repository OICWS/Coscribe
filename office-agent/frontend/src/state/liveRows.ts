import type { LogItem } from "./reducer";

const callOf = (item: Extract<LogItem, { kind: "tool" | "approval" }>) => JSON.stringify([item.toolName, item.arguments]);

/** The rows a live turn added on this connection that a replay of the history doesn't hold yet.
 *
 * The server reads the history while the turn goes on, and a turn's events can arrive first. The
 * replay has only what was saved when it was read: never a call still running, and perhaps not the
 * newest results or reply. A waiting approval or question is left out here because the server sends
 * the open ones again after the replay. */
function liveRows(replayed: LogItem[], shown: LogItem[], turnInFlight: boolean): LogItem[] {
  const turn = replayed.slice(replayed.findLastIndex((item) => item.kind === "user") + 1);
  const saved = turn.flatMap((item) => (item.kind === "tool" ? [callOf(item)] : []));
  return shown.filter((item) => {
    if (item.kind === "agent") {
      if (item.streaming) return turnInFlight;
      const text = item.text.trim();
      // The tab may have joined in the middle of a reply, so it can hold only the end of one.
      return text !== "" && !turn.some((other) => other.kind === "agent" && other.text.trim().endsWith(text));
    }
    if (item.kind !== "tool" && !(item.kind === "approval" && item.status === "approved")) return false;
    if (item.result === undefined && item.isError === undefined) return turnInFlight;
    const at = saved.indexOf(callOf(item));
    if (at >= 0) saved.splice(at, 1);
    return at < 0;
  });
}

/** What the conversation shows once its history arrives: the replay, then what the live turn has
 * done since this connection began. `earlier` holds the rows of the connection before it, which
 * the replay replaces. */
export function replayWithLiveRows(
  replayed: LogItem[],
  state: { items: LogItem[]; earlier: ReadonlySet<string>; historyReceived: boolean; turnInFlight: boolean },
): LogItem[] {
  // A replay on a connection that already had one comes after a turn, and holds all of it.
  if (state.historyReceived) return replayed;
  const shown = state.items.filter((item) => !state.earlier.has(item.id));
  if (shown.length === 0) return replayed;
  const live = liveRows(replayed, shown, state.turnInFlight);
  // A reply is saved a moment before the event that ends it. The saved row then stands for the
  // one being written, and stays open so that event closes it instead of adding another.
  const writing = live.at(-1);
  const last = replayed.at(-1);
  if (writing?.kind === "agent" && writing.streaming && writing.text.trim() && last?.kind === "agent" && last.text.trim().endsWith(writing.text.trim())) {
    return [...replayed.slice(0, -1), { ...last, id: writing.id, streaming: true }];
  }
  return [...replayed, ...live];
}
