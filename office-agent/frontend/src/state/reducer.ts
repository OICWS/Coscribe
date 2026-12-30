import { bindSavedMessage, editableMessageId } from "../lib/messageActions";
import { planStatusOf, savedDraftOf } from "./replayedAnswers";
import { formatNumber } from "../lib/i18n";
import { chat, modelReplyError } from "../lib/chatCopy";
import { receiveState } from "./receiveState";
import { type LiveDocs, updateDocDraft } from "../lib/docDrafts";
import { testProgress } from "./workflowTest";
import type { DraftTestProgress } from "../types/workflow";
import { splitAttachedFiles } from "../lib/attachments";
import { pendingSteer, requeuedNotes, type NewSteer, type SteerItem } from "./steerItems";
import type { HistoryEntry, OpenFile, QuestionSpec, StateEvent, TaskDraft, WsServerEvent } from "../types/wire";
import type { ProgressItem } from "../lib/workflowProgress";
import { planTasksField } from "../lib/planTasksResult";
import { closeStreamingBubble, resetModelAttempt, reconcileSteeredFinal } from "./streamingBubble";
import { replayWithLiveRows, withoutSavedCopy } from "./liveRows";
import { isFolderAccessEvent, reduceFolderAccess, type FolderAccessAction, type FolderAccessItem } from "./folderAccess";
import { isPackageInstallEvent, reducePackageInstall, type PackageInstallAction, type PackageInstallItem } from "./packageInstall";

export { TASK_DRAFT_SAVED_PREFIX } from "./replayedAnswers";

export type LogItem =
  | FolderAccessItem
  | PackageInstallItem
  // turnIndex orders local rows. Only messageId names the saved input across replays.
  // sentAt: ISO time it was sent; absent for a message from before the server recorded it.
  | { id: string; kind: "user"; messageId?: string; requestId?: string; text: string; turnIndex: number; openFile?: OpenFile; images?: string[]; files?: string[]; sentAt?: string }
  /** A note added while a reply was being worked on (steerItems.ts). */
  | SteerItem
  // doneAt: reply completion time, absent on older history.
  | { id: string; kind: "agent"; text: string; streaming: boolean; attempt?: { id: string; prefix: number; retained?: true }; doneAt?: string }
  | {
      id: string;
      kind: "tool";
      toolName: string;
      arguments: Record<string, unknown>;
      startedAt?: number; // When this page saw the call start; one read from the history has none.
      result?: unknown;
      /** True iff the call errored (ToolMessage.status == "error" --
       * see wire.ts's ToolResultEvent/HistoryEntry). Absent, not false,
       * until a result actually arrives -- same "no data yet" convention
       * `result` itself uses. */
      isError?: boolean;
      savedAs?: string; // the row of the history that may be this same call (liveRows.ts)
    }
  | {
      id: string;
      kind: "approval";
      toolName: string;
      arguments: Record<string, unknown>;
      status: "pending" | "approved" | "denied";
      restricted?: boolean;
      /** See ApprovalRequiredEvent's own doc in wire.ts -- absent (not
       * just null) whenever a checkpoint-replayed history item reconstructs
       * this LogItem shape without ever having received the live WS
       * event (these are never persisted, only ever sent live). */
      beforePreview?: string | null;
      afterPreview?: string | null;
      /** Why auto mode asked instead of deciding. */
      reviewerNote?: string | null;
      /** The rule that sent this call to a person; see askedBecauseText. */
      askedBecause?: string;
      /** The words of the card's "allow similar in this chat" button; null when it has none. */
      allowSimilar?: string | null;
      /** Set once the approved call actually executes -- the
       * "tool_result" reducer case merges it onto this same item rather
       * than pushing a separate "tool" one (see that case's own
       * comment). A denied call's holds what the
       * model was told, and is never shown. */
      result?: unknown;
      /** Same is_error signal as the "tool" variant's own, set alongside
       * `result` once the approved call actually executes. */
      isError?: boolean;
      startedAt?: number;
      /** What the user wrote in the chat instead of approving; the call was denied with it. */
      reply?: string;
    }
  | {
      id: string;
      kind: "question";
      questions: QuestionSpec[];
      status: "pending" | "answered";
      /** One per question, null for a skipped one; null as a whole when
       * the user closed the questions. */
      answers?: (string | null)[] | null;
      /** What the user wrote in the chat instead of choosing, which answered the questions. */
      reply?: string;
    }
  | {
      id: string;
      kind: "plan";
      plan: string;
      /** The plan proposed before this one in the conversation; "" for the first. */
      previous?: string;
      /** How the user answered: approved into auto or manual mode, or sent
       * back to keep planning. */
      status: "pending" | "auto" | "manual" | "revise" | "reject";
      /** The task list as the person edited and approved it; it replaces the model's. */
      tasks?: ProgressItem[];
    }
  | {
      id: string;
      kind: "task_draft";
      draft: TaskDraft;
      status: "pending" | "saved" | "dismissed";
      /** The name it was actually saved under -- the user may have
       * renamed it while reviewing. */
      savedName?: string;
    }
  | { id: string; kind: "system"; text: string };

export type CompactionState =
  | { status: "running"; startedAt: number }
  | null;

export interface ChatState {
  planMode: boolean;
  acceptEdits: boolean;
  autoMode: boolean;
  /** Bypass mode, and whether Settings offers it (decision 0062). */
  bypassMode: boolean;
  bypassAllowed: boolean;
  model: string;
  /** See StateEvent.effort / effort_runs_as / effort_levels. */
  effort: StateEvent["effort"];
  effortRunsAs: string | null;
  effortLevels: string[] | null;
  contextWindow: number;
  /** Skills offered in this thread's instructions (see StateEvent.enabled_skills). */
  enabledSkills: string[];
  /** See StateEvent.connector_tools. */
  connectorTools: ReadonlySet<string>;
  /** This thread's file-tool root -- see wire.ts's StateEvent.workspace_root.
   * Empty string only until the first real "state" event lands (mirrors
   * model's own empty-string-until-hydrated convention below), never null
   * after that. */
  workspaceRoot: string;
  /** See wire.ts's StateEvent.workspace_explicit. */
  workspaceExplicit: boolean;
  /** See wire.ts's StateEvent.folders. */
  folders: string[];
  /** See wire.ts's StateEvent.environment. */
  environment: string;
  workspaceUpdate?: StateEvent["workspace_update"];
  items: LogItem[];
  /** The workflow test running in this turn, if any. */
  workflowTest: DraftTestProgress | null;
  totalTokens: number;
  /** The total was worked out after a compaction; the next reply reports the real one. */
  usageEstimated: boolean;
  /** Prompt-cache stats from the latest "usage" event (the running figure, not a sum); null until
   * the provider reports any, so "no data" stays apart from zero (see UsageEvent). */
  cacheStats: { cacheReadTokens: number; inputTokens: number; hitRate: number } | null;
  turnInFlight: boolean;
  docDrafts: LiveDocs;
  compaction: CompactionState;
  retainedUserTurns: number;
  /** When the running turn started (ms since the epoch), as the server said on connect. */
  turnStartedAt: number | null;
  /** The message the person will probably send next, offered in the message box after a reply. */
  suggestion: string | null;
  /** The last turn did a job worth saving as a workflow or skill (see SaveOfferEvent). */
  saveOffer: { steps: number; name: string } | null;
  error: string | null;
  /** Bumped on every tasks_changed (the end of each turn) -- a cheap
   * "something may have changed server-side, refetch if you care"
   * signal for REST-backed views (thread list, scheduled tasks). */
  turnTick: number;
  /** Wait for this connection's replay before appending an optimistic input. */
  historyReceived: boolean;
  viewId?: string;
  pageCursor?: string;
  /** The replay replaces these rows, retaining newer live events. */
  earlier: ReadonlySet<string>;
  /** Earlier compacted epochs are prepended here and always read-only. */
  olderItems: LogItem[];
  /** Only an idle cursor may request another epoch. An empty result ends the search. */
  olderStatus: "none" | "idle" | "loading" | "no_more";
}

export const initialChatState: ChatState = {
  planMode: false,
  acceptEdits: false,
  autoMode: false,
  bypassMode: false,
  bypassAllowed: false,
  model: "",
  effort: "medium",
  effortRunsAs: null,
  effortLevels: null,
  contextWindow: 0,
  enabledSkills: [],
  connectorTools: new Set(),
  workspaceRoot: "",
  workspaceExplicit: false,
  folders: [],
  environment: "default",
  items: [],
  totalTokens: 0,
  usageEstimated: false,
  cacheStats: null,
  turnInFlight: false,
  docDrafts: {},
  compaction: null,
  retainedUserTurns: 0,
  turnStartedAt: null,
  suggestion: null,
  saveOffer: null,
  error: null,
  turnTick: 0,
  workflowTest: null,
  historyReceived: false,
  earlier: new Set(),
  olderItems: [],
  olderStatus: "none",
};

/** Actions from this tab, not the wire (the bubble on send, an approval shown before the server
 * answers), handled here because they change the same state. */
export type LocalAction =
  | { type: "local_user_message"; requestId?: string; text: string; instant: boolean; openFile?: OpenFile; images?: string[]; files?: string[] }
  | { type: "local_compact_started"; startedAt: number }
  | ({ type: "local_steer" } & NewSteer)
  | { type: "local_steers_withdrawn"; ids: string[] }
  | { type: "local_suggestion_dismissed" }
  | { type: "local_save_offer_dismissed" }
  | { type: "local_edit_message"; messageId?: string; viewId?: string; requestId?: string; turnIndex: number; text: string }
  | { type: "local_rewind_message"; messageId?: string; viewId?: string; turnIndex: number }
  | { type: "local_approval_resolved"; id: string; approved: boolean; reply?: string }
  | { type: "local_question_answered"; id: string; answers: (string | null)[] | null; reply?: string }
  | { type: "local_plan_answered"; id: string; status: "auto" | "manual" | "revise" | "reject"; tasks?: ProgressItem[] }
  | { type: "local_task_draft_resolved"; id: string; status: "saved" | "dismissed"; savedName?: string }
  | { type: "local_connection_reset" }
  | { type: "local_switch_thread" }
  | { type: "local_error"; message: string }
  | { type: "local_request_older_messages" }
  | FolderAccessAction
  | PackageInstallAction;

export type ChatAction = WsServerEvent | LocalAction;

let nextId = 0;
function genId(): string {
  nextId += 1;
  return `item-${nextId}`;
}

/** A message's text and, when it came with files, their paths (the note naming them is not shown). */
function splitText(text: string): { text: string; files?: string[] } {
  const { text: shown, files } = splitAttachedFiles(text);
  return files.length > 0 ? { text: shown, files } : { text };
}

function countUserItems(items: LogItem[]): number {
  return items.reduce((n, item) => n + (item.kind === "user" && item.turnIndex >= 0 ? 1 : 0), 0);
}

function failedTurn(shown: LogItem[], unrecorded?: boolean): LogItem[] {
  const last = shown.at(-1);
  // A send refused or stopped before verification has no checkpoint. Keep it available to copy without shifting future edits.
  if (!unrecorded || last?.kind !== "user" || !last.openFile) return shown;
  return [...shown.slice(0, -1), { ...last, turnIndex: -1 }];
}

/** The plan last proposed in the conversation, "" when there is none. */
function lastPlanOf(items: LogItem[]): string {
  const last = items.findLast((item): item is Extract<LogItem, { kind: "plan" }> => item.kind === "plan");
  return last ? last.plan : "";
}

/** A checkpointed transcript as chat items -- the main conversation's
 * history, and a sub-agent's in the Background tasks panel. */
export function historyToItems(entries: HistoryEntry[]): LogItem[] {
  let userTurnIndex = 0;
  let lastPlan = "";
  return entries.map((entry): LogItem => {
    if (entry.kind === "user") {
      return { id: genId(), kind: "user", messageId: entry.message_id, text: entry.text, turnIndex: userTurnIndex++, images: entry.images, files: entry.files, openFile: entry.open_file, sentAt: entry.sent_at };
    }
    if (entry.kind === "agent") {
      return { id: genId(), kind: "agent", text: entry.text, streaming: false, doneAt: entry.sent_at };
    }
    if (entry.kind === "steer") {
      return { id: genId(), kind: "steer", text: entry.text, status: "delivered", images: entry.images, files: entry.files, sentAt: entry.sent_at };
    }
    if (entry.kind === "system") return { id: genId(), kind: "system", text: entry.text };
    if (entry.tool_name === "ExitPlanMode") {
      const result = typeof entry.result === "string" ? entry.result : "";
      const plan = String(entry.arguments.plan ?? "");
      const previous = lastPlan;
      lastPlan = plan;
      return { id: genId(), kind: "plan", plan, previous, status: planStatusOf(result), ...planTasksField(result) };
    }
    if (entry.tool_name === "CreateScheduledTask" || entry.tool_name === "EditScheduledTask") {
      return {
        id: genId(),
        kind: "task_draft",
        draft: entry.arguments as TaskDraft,
        ...savedDraftOf(entry.result),
      };
    }
    return {
      id: genId(),
      kind: "tool",
      toolName: entry.tool_name,
      arguments: entry.arguments,
      result: entry.result,
      isError: entry.is_error,
    };
  });
}

function withToolResult(state: ChatState, action: Extract<ChatAction, { type: "tool_result" }>): ChatState {
  // Copied again after closeStreamingBubble, which returns state.items
  // itself unchanged when there's nothing to close -- items[i] = ...
  // below must never end up mutating that shared reference in place.
  const items = [...closeStreamingBubble(state.items)];
  const workflowTest = action.tool_name === "TestWorkflow" ? null : state.workflowTest;
  // Parallel calls of one tool all start before any result arrives, and each result comes back
  // with its own arguments: the started call with the same arguments is the one that ran.
  const args = JSON.stringify(action.arguments);
  const same = items.findIndex((item) => item.kind === "tool" && item.toolName === action.tool_name && item.result === undefined && JSON.stringify(item.arguments) === args);
  const target = items[same];
  if (target?.kind === "tool") {
    items[same] = { ...target, result: action.result, isError: action.is_error };
    return { ...state, items: withoutSavedCopy(items, items[same]), workflowTest };
  }
  // A refused call answers with an error of its own; its row already says that it was refused.
  const refused = items.findIndex((item) => item.kind === "approval" && item.status === "denied" && item.toolName === action.tool_name && item.result === undefined && JSON.stringify(item.arguments) === args);
  const denied = items[refused];
  if (denied?.kind === "approval" && action.is_error) {
    items[refused] = { ...denied, result: action.result, isError: true };
    return { ...state, items, workflowTest };
  }
  for (let i = items.length - 1; i >= 0; i -= 1) {
    const item = items[i];
    if (item.kind === "tool" && item.toolName === action.tool_name && item.result === undefined) {
      items[i] = {
        ...item,
        arguments: action.arguments,
        result: action.result,
        isError: action.is_error,
      };
      return { ...state, items, workflowTest };
    }
    // An approved call has no started event of its own: its result belongs on the approval's row,
    // or the run would say the same edit twice.
    if (item.kind === "approval" && item.toolName === action.tool_name && item.status === "approved") {
      items[i] = {
        ...item,
        arguments: action.arguments,
        result: action.result,
        isError: action.is_error,
      };
      return { ...state, items, workflowTest };
    }
  }
  items.push({ id: genId(), kind: "tool", toolName: action.tool_name, arguments: action.arguments, result: action.result, isError: action.is_error });
  return { ...state, items, workflowTest };
}

function selectedRow(state: ChatState, action: Extract<LocalAction, { type: "local_edit_message" | "local_rewind_message" }>): number {
  if (!state.viewId && action.viewId === undefined && action.messageId === undefined) {
    return state.items.findIndex(item => item.kind === "user" && item.turnIndex === action.turnIndex);
  }
  if (!state.viewId || state.viewId !== action.viewId || !state.historyReceived) return -1;
  const users = state.items.filter(item => item.kind === "user");
  const row = users.find(item => item.messageId === action.messageId);
  return row && editableMessageId(users, row) ? state.items.indexOf(row) : -1;
}

function prependHistory(state: ChatState, batch: Extract<ChatAction, { type: "older_messages" }>): ChatState {
  if (batch.page_cursor !== state.pageCursor) return state;
  const rows = historyToItems(batch.entries);
  const olderStatus = batch.has_more && rows.length ? "idle" : "no_more";
  if (batch.page_cursor) {
    // The new rows are still editable. Local indices describe the loaded log only.
    const shift = countUserItems(rows);
    const rest = state.items.map(item => item.kind === "user" && item.turnIndex >= 0
      ? { ...item, turnIndex: item.turnIndex + shift } : item);
    return { ...state, pageCursor: batch.next_cursor, items: [...rows, ...rest], olderStatus };
  }
  if (!rows.length) return { ...state, olderStatus };
  const archive = rows.map(item => item.kind === "user" ? { ...item, turnIndex: -1 } : item);
  return { ...state, olderItems: [...archive, ...state.olderItems], olderStatus };
}

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  if (isFolderAccessEvent(action)) return reduceFolderAccess(state, action);
  if (isPackageInstallEvent(action)) return reducePackageInstall(state, action);
  switch (action.type) {
    case "local_connection_reset":
      // The server's paging cursor lives on the session, so a new connection starts it over:
      // keeping olderItems would show a stale "no_more" or reveal a batch twice.
      return { ...state, docDrafts: {}, historyReceived: false, viewId: undefined, pageCursor: undefined, olderItems: [], olderStatus: "none", earlier: new Set(state.items.map((item) => item.id)),
        compaction: state.compaction?.status === "running" ? null : state.compaction };

    case "local_switch_thread":
      // model/workspace stay on screen until the new thread's "state" replaces them, not blank.
      return {
        ...initialChatState,
        model: state.model,
        effort: state.effort,
        effortRunsAs: state.effortRunsAs,
        effortLevels: state.effortLevels,
        contextWindow: state.contextWindow,
        enabledSkills: state.enabledSkills,
        connectorTools: state.connectorTools,
        workspaceRoot: state.workspaceRoot,
        workspaceExplicit: state.workspaceExplicit,
        folders: state.folders, environment: state.environment,
        turnTick: state.turnTick,
      };

    case "local_request_older_messages":
      return state.olderStatus === "loading" ? state : { ...state, olderStatus: "loading" };

    case "local_compact_started":
      return { ...state, compaction: { status: "running", startedAt: action.startedAt } };

    case "local_user_message":
      if (action.text.trim().toLowerCase() === "/compact") return { ...state, error: null, suggestion: null };
      return {
        ...state,
        // Instant commands (/plan, /clear, ...) run no turn, so there is nothing to stop.
        turnInFlight: action.instant ? state.turnInFlight : true,
        compaction: null,
        suggestion: null, saveOffer: null,
        error: null,
        items: [
          ...state.items,
          {
            id: genId(),
            kind: "user",
            requestId: action.requestId,
            text: action.text,
            turnIndex: state.retainedUserTurns + countUserItems(state.items),
            images: action.images,
            files: action.files, openFile: action.openFile,
            sentAt: new Date().toISOString(),
          },
        ],
      };

    case "message_saved": {
      if (!state.historyReceived || !state.viewId) return state;
      const users = state.items.filter(item => item.kind === "user");
      const saved = bindSavedMessage(users, state.viewId, action.view_id, action.request_id, action.message_id);
      if (!saved) return state;
      let i = 0;
      return { ...state, items: state.items.map(item => item.kind === "user" ? saved[i++] : item) };
    }

    case "local_rewind_message":
    case "local_edit_message": {
      const cut = selectedRow(state, action);
      if (cut < 0 && (state.viewId || action.viewId || action.messageId)) return state;
      const kept = cut < 0 ? state.items : state.items.slice(0, cut);
      if (action.type === "local_rewind_message") return cut < 0 ? state : { ...state, items: kept };
      // An edit keeps the original pictures and verified viewer binding until replay.
      const original = state.items[cut];
      const binding = original?.kind === "user" ? { images: original.images, openFile: original.openFile, turnIndex: original.turnIndex } : { turnIndex: action.turnIndex };
      return { ...state, turnInFlight: true, error: null, items: [...kept, {
        id: genId(), kind: "user", requestId: action.requestId, ...splitText(action.text), ...binding, sentAt: new Date().toISOString(),
      }] };
    }

    case "local_approval_resolved":
      return {
        ...state,
        items: state.items.map((item) =>
          item.kind === "approval" && item.id === action.id && !(action.approved && item.restricted)
            ? { ...item, status: action.approved ? "approved" : "denied", reply: action.reply, startedAt: action.approved ? Date.now() : undefined }
            : item,
        ),
      };

    case "local_question_answered":
      return {
        ...state,
        items: state.items.map((item) =>
          item.kind === "question" && item.id === action.id
            ? { ...item, status: "answered", answers: action.answers, reply: action.reply }
            : item,
        ),
      };

    case "local_plan_answered":
      return {
        ...state,
        items: state.items.map((item) =>
          item.kind === "plan" && item.id === action.id ? { ...item, status: action.status, ...(action.tasks && { tasks: action.tasks }) } : item,
        ),
      };

    case "plan_ready":
      return {
        ...state,
        items: [
          ...closeStreamingBubble(state.items),
          { id: action.id, kind: "plan", plan: action.plan, previous: lastPlanOf(state.items), status: "pending" },
        ],
      };

    case "local_task_draft_resolved":
      return {
        ...state,
        items: state.items.map((item) =>
          item.kind === "task_draft" && item.id === action.id
            ? { ...item, status: action.status, savedName: action.savedName }
            : item,
        ),
      };

    case "state":
      return receiveState(state, action, genId);

    case "history": {
      return {
        ...state,
        workflowTest: null,
        historyReceived: true,
        error: action.interrupted_reply ? chat("replyInterruptedOffline") : state.error,
        viewId: action.view_id, pageCursor: action.page_cursor,
        retainedUserTurns: 0,
        olderStatus: action.has_older ? "idle" : "none",
        olderItems: historyToItems(action.older_entries ?? []).map(item => item.kind === "user" ? { ...item, turnIndex: -1 } : item),
        items: replayWithLiveRows(historyToItems(action.entries), state),
      };
    }

    case "older_messages":
      return prependHistory(state, action);

    case "agent_delta":
    case "agent_message": {
      const streaming = action.type === "agent_delta";
      if (streaming && action.reset) {
        const items = resetModelAttempt(state.items, action.attempt_id);
        return items === state.items ? state : { ...state, items };
      }
      const { items, text } = streaming ? { items: state.items, text: action.text }
        : reconcileSteeredFinal(failedTurn(state.items, action.unrecorded), action.text);
      const tail = items[items.length - 1], last = tail?.kind === "agent" && tail.streaming ? tail : undefined;
      const { attempt: prior, ...base } = last ?? { id: genId(), kind: "agent" as const, text: "", attempt: undefined };
      const attempt = streaming && action.attempt_id
        ? (prior?.id === action.attempt_id ? prior : { id: action.attempt_id, prefix: base.text.length }) : undefined;
      const row = { ...base, text: streaming ? base.text + text : text, streaming,
        ...(attempt ? { attempt } : {}), ...(streaming ? {} : { doneAt: new Date().toISOString() }) };
      return { ...state, items: [...(last ? items.slice(0, -1) : items), row], ...(streaming ? {} : { turnInFlight: false, workflowTest: null }) };
    }

    case "tool_started":
      return {
        ...state,
        items: [
          ...closeStreamingBubble(state.items),
          { id: genId(), kind: "tool", toolName: action.tool_name, arguments: action.arguments, startedAt: Date.now() },
        ],
      };

    case "tool_result":
      return withToolResult(state, action);

    case "approval_required":
      // A sub-agent's approval is shown in the Background tasks panel.
      if (action.subagent_id) return state;
      return {
        ...state,
        items: [
          ...closeStreamingBubble(state.items),
          {
            id: action.id,
            kind: "approval",
            toolName: action.tool_name,
            arguments: action.arguments,
            status: "pending",
            restricted: action.restricted,
            beforePreview: action.before_preview,
            reviewerNote: action.reviewer_note ?? null,
            askedBecause: action.asked_because,
            allowSimilar: action.allow_similar ?? null,
            afterPreview: action.after_preview,
          },
        ],
      };

    case "task_draft_required":
      return {
        ...state,
        items: [
          ...closeStreamingBubble(state.items),
          { id: action.id, kind: "task_draft", draft: action.draft, status: "pending" },
        ],
      };

    case "workflow_step":
      // Applied to the task list in App.tsx, where run records live.
      return state;

    case "scheduled_run_started":
      return {
        ...state,
        turnInFlight: true,
        items: [
          ...state.items,
          { id: genId(), kind: "user", text: action.text, turnIndex: countUserItems(state.items) },
        ],
      };

    case "question_required":
      return {
        ...state,
        items: [
          ...closeStreamingBubble(state.items),
          {
            id: action.id,
            kind: "question",
            questions: action.questions,
            status: "pending",
          },
        ],
      };

    case "usage":
      return {
        ...state,
        totalTokens: action.total_tokens,
        usageEstimated: action.total_is_estimated ?? false,
        // An estimate has none: the prefix they were about was compacted away.
        cacheStats: action.total_is_estimated
          ? null
          : action.cache_read_tokens !== undefined &&
          action.input_tokens !== undefined &&
          action.cache_hit_rate !== undefined
            ? {
                cacheReadTokens: action.cache_read_tokens,
                inputTokens: action.input_tokens,
                hitRate: action.cache_hit_rate,
              }
            : state.cacheStats,
      };

    // Something the page itself could not do; a reply being written goes on.
    case "local_error":
      return { ...state, error: action.message };

    case "error":
      return {
        ...state,
        error: modelReplyError(action.reply_failure, action.message),
        turnInFlight: false,
        compaction: null,
        items: failedTurn(closeStreamingBubble(state.items), action.stale_open_file),
      };

    case "compacted":
      return {
        ...state,
        turnInFlight: action.automatic ? state.turnInFlight : false,
        compaction: null,
        retainedUserTurns: action.retained_user_turns ?? 0,
        olderItems: [...state.olderItems, ...closeStreamingBubble(state.items)],
        items: [{ id: genId(), kind: "system", text: "Context compacted" +
          (action.tokens_saved === undefined ? "" : ` · ~${formatNumber(action.tokens_saved)} tokens saved`) }],
      };

    case "cleared":
      return {
        ...state, pageCursor: undefined, olderStatus: state.pageCursor ? "none" : state.olderStatus,
        compaction: null,
        retainedUserTurns: 0,
        turnInFlight: false,
        totalTokens: 0,
        usageEstimated: false,
        cacheStats: null,
        items: [
          {
            id: genId(),
            kind: "system",
            text: "Cleared this thread's conversation history.",
          },
        ],
      };

    case "rewound":
      // The optimistic rewind already removed the suffix.
      return state;

    case "skill_saved":
      return {
        ...state,
        turnInFlight: false,
        items: [
          ...state.items,
          {
            id: genId(),
            kind: "system",
            text: `Saved skill "${action.name}" -- try /${action.slug} to use it directly.`,
          },
        ],
      };

    case "subagents_changed":
    case "background_tasks_changed":
    case "thread_titled":
      // Handled in App.tsx.
      return state;

    case "tasks_changed":
      return { ...state, turnInFlight: false, turnTick: state.turnTick + 1, workflowTest: null };

    case "workflow_test_progress":
      return { ...state, workflowTest: testProgress(state.workflowTest, action) };

    case "local_steer":
      return { ...state, items: [...state.items, pendingSteer(action)] };

    case "prompt_suggestion":
      return state.turnInFlight ? state : { ...state, suggestion: action.text };

    case "local_suggestion_dismissed":
      return state.suggestion === null ? state : { ...state, suggestion: null };

    case "save_offer": return state.turnInFlight ? state : { ...state, saveOffer: { steps: action.steps, name: action.name } };
    case "local_save_offer_dismissed": return { ...state, saveOffer: null };

    case "local_steers_withdrawn":
      return { ...state, items: state.items.filter((item) => !(item.kind === "steer" && action.ids.includes(item.id))) };

    case "picture_held": {
      const text = chat("pictureHeld", { file: action.path.split("/").pop() ?? "", rule: action.rule });
      return { ...state, items: [...closeStreamingBubble(state.items), { id: genId(), kind: "system", text }] };
    }

    case "steers_delivered":
      return {
        ...state,
        items: state.items.map((item) =>
          item.kind === "steer" && action.ids.includes(item.id)
            ? { ...item, status: "delivered", sentAt: action.sent_at_by_id?.[item.id] ?? item.sentAt }
            : item,
        ),
      };

    case "steers_requeued":
      return {
        ...state,
        turnInFlight: true,
        items: [
          ...state.items.filter((item) => !(item.kind === "steer" && action.ids.includes(item.id))),
          { id: genId(), kind: "user", turnIndex: countUserItems(state.items), ...requeuedNotes(state.items, action.ids, action.text) },
        ],
      };

    case "doc_draft":
    case "doc_draft_finished":
      return { ...state, docDrafts: updateDocDraft(state.docDrafts, action) };

    case "turn_started":
      return {
        ...state, docDrafts: {},
        turnInFlight: true,
        suggestion: null, saveOffer: null,
        error: null,
        items: [
          ...state.items,
          { id: genId(), kind: "user", text: action.text, turnIndex: countUserItems(state.items) },
        ],
      };

    default: {
      // Types still demand every event be handled; at runtime an event
      // this build doesn't know must not become the state.
      const _exhaustive: never = action;
      void _exhaustive;
      return state;
    }
  }
}
