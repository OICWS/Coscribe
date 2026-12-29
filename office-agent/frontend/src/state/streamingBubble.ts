import type { LogItem } from "./reducer";

/** Finalizes a still-streaming agent bubble left behind mid-turn, such as narration a model
 * (DeepSeek, GLM) emits right before a tool call. Only "agent_delta"/"agent_message" mark a bubble
 * streaming: false, and "agent_message" only looks at the *last* item: once a "tool_result",
 * "approval_required" or "question_required" takes that slot, the bubble can't be found again and
 * its cursor never clears. Call this immediately before pushing any item that isn't itself
 * continuing that streaming bubble. */
export function closeStreamingBubble(items: LogItem[]): LogItem[] {
  const last = items[items.length - 1];
  if (!last || last.kind !== "agent" || !last.streaming) return items;
  const closed = [...items];
  closed[closed.length - 1] = { ...last, streaming: false };
  return closed;
}

/** A failed invocation can have several bubbles, with a steering note between them. */
export function resetModelAttempt(items: LogItem[], id?: string): LogItem[] {
  if (!id) return items;
  const start = items.findLastIndex(row => row.kind !== "agent" && row.kind !== "steer") + 1;
  let changed = false;
  const rows = items.flatMap((item, i): LogItem[] => {
    if (i < start || item.kind !== "agent" || !item.streaming || item.attempt?.id !== id) return [item];
    changed = true;
    const text = item.text.slice(0, item.attempt.prefix);
    const tail = i === items.length - 1;
    return text ? [{ ...item, text, streaming: tail, attempt: tail ? undefined : { ...item.attempt, retained: true } }] : [];
  });
  return changed ? rows : items;
}

/** The final reply names the whole segment, including text before a local steering note. */
export function reconcileSteeredFinal(items: LogItem[], text: string): { items: LogItem[]; text: string } {
  const tail = items.at(-1);
  const end = tail?.kind === "agent" && tail.streaming ? items.length - 1 : items.length;
  let start = end;
  while (start > 0) {
    const row = items[start - 1];
    if (row.kind !== "steer" && !(row.kind === "agent" && row.attempt && (row.streaming || row.attempt.retained))) break;
    start -= 1;
  }
  let matching = true;
  const rows = [...items];
  for (let i = start; i < end; i += 1) {
    const row = rows[i];
    if (row.kind !== "agent") continue;
    if (matching && text.startsWith(row.text)) text = text.slice(row.text.length);
    else matching = false; // The canonical reply is not evidence that a different prefix was unsaved.
    rows[i] = { ...row, streaming: false, attempt: undefined };
  }
  return { items: rows, text };
}
