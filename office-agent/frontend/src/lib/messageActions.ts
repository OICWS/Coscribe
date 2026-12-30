import { chat } from "./chatCopy";
import { formatDate } from "./i18n";
import { useMemo } from "react";
import type { LogItem } from "../state/reducer";
import type { ComposerDraft } from "./steerNotes";
import { WAITING_ON_PERSON } from "./sessionSignals";
import { originalToolId } from "./toolLabels";

export type UserRow = Extract<LogItem, { kind: "user" }>;

interface UserIdentity {
  turnIndex: number;
  messageId?: string;
  requestId?: string;
}

function validKey(value: unknown): value is string {
  return typeof value === "string" && value.length > 0 && value === value.trim();
}

/** The selected row must still belong to the current view. Its render key is local to the tab. */
export function editableMessageId(rows: readonly UserIdentity[], row: UserIdentity): string | null {
  if (row.turnIndex < 0 || row.requestId !== undefined || !validKey(row.messageId)) return null;
  const matches = rows.filter(item => item.messageId === row.messageId);
  return matches.length === 1 && matches[0] === row ? row.messageId : null;
}

/** An old socket's receipt must never bind a new row, even for identical text. */
export function bindSavedMessage<T extends UserIdentity>(
  rows: readonly T[], connection: string, origin: string, requestId: string, messageId: string,
): (Omit<T, "requestId" | "messageId"> & UserIdentity)[] | null {
  if (!validKey(connection) || connection !== origin || !validKey(requestId) || !validKey(messageId)) return null;
  const matches = rows.filter(row => row.requestId === requestId);
  if (matches.length !== 1 || rows.some(row => row.messageId === messageId)) return null;
  const pending = matches[0];
  if (pending.turnIndex < 0 || pending.messageId !== undefined) return null;
  const { requestId: _requestId, messageId: _messageId, ...rest } = pending;
  return rows.map(row => row === pending ? { ...rest, messageId } : row);
}

/** What a sent message's own Rewind and Edit do, and whether they can run now. */
export interface MessageActions {
  rewind: (row: UserRow, draft: ComposerDraft) => void;
  edit: (row: UserRow, text: string) => void;
  /** Why neither can run now, or null when both can. The server refuses both mid-turn and while
   * an approval or a question waits, since either would race the history it truncates. */
  blocked: string | null;
  /** The messages whose later turns did something a rewind leaves in place, by turnIndex. */
  leavesChanges: ReadonlySet<number>;
}

// A rewind only cuts the conversation: what these calls did to files, the computer or a connected
// service stays. Matched by verb because connector tools are named per service.
const CHANGES = /_(write|edit|modify|add|set|format|recalc|delete|remove|move|rename|copy|apply|run|download|install|uninstall|duplicate|reorder|insert|replace|send|create|update|post|upload|spawn|build|fill|crop|embed|recolor|merge|convert|accept|reject|extract|save)_/;
// Changes to the conversation's own task list, which the rewind takes back with it.
const CONVERSATION_ONLY = /^task_/;

function realName(item: { toolName: string; arguments: Record<string, unknown> }): string {
  const inner = item.arguments.name;
  return item.toolName === "UseTool" && typeof inner === "string" ? inner : item.toolName;
}

function leftAChange(item: LogItem): boolean {
  if (item.kind !== "tool" && item.kind !== "approval") return false;
  if (item.result === undefined || item.isError) return false;
  const name = realName(item);
  return !CONVERSATION_ONLY.test(name) && CHANGES.test(`_${originalToolId(name)}`);
}

/** The turnIndex of every user message from which on some call changed a file, ran code or acted
 * on a connected service. */
export function messagesLeavingChanges(items: LogItem[]): Set<number> {
  const marked = new Set<number>();
  let changedAfter = false;
  for (let i = items.length - 1; i >= 0; i--) {
    const item = items[i];
    if (leftAChange(item)) changedAfter = true;
    if (item.kind === "user" && changedAfter) marked.add(item.turnIndex);
  }
  return marked;
}

/** "Nov 18, 2026, 4:33 AM": the full time a relative one stands for. */
export function fullTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return formatDate(date, { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" });
}

/** The sent messages' Rewind and Edit for the chat: disabled while a reply runs or something waits
 * on the person; null where the chat offers neither. */
export function useMessageActions(
  items: LogItem[],
  turnInFlight: boolean,
  edit: MessageActions["edit"] | undefined,
  rewind: MessageActions["rewind"] | undefined,
): MessageActions | null {
  const leavesChanges = useMemo(() => messagesLeavingChanges(items), [items]);
  if (edit && rewind) {
    return { edit, rewind, blocked: items.some(WAITING_ON_PERSON) ? chat("answer") : null, leavesChanges };
  }
  return turnInFlight ? { edit: () => {}, rewind: () => {}, blocked: chat("busy"), leavesChanges } : null;
}
