import { formatNumber } from "../lib/i18n";
import { receiveState } from "./receiveState";
import { type LiveDocs, updateDocDraft } from "../lib/docDrafts";
import { testProgress } from "./workflowTest";
import type { DraftTestProgress } from "../types/workflow";
import { splitAttachedFiles } from "../lib/attachments";
import { pendingSteer, requeuedNotes, type NewSteer, type SteerItem } from "./steerItems";
import type { HistoryEntry, OpenFile, QuestionSpec, StateEvent, TaskDraft, WsServerEvent } from "../types/wire";
import type { ProgressItem } from "../lib/workflowProgress";
import { planTasksField } from "../lib/planTasksResult";
import { closeStreamingBubble } from "./streamingBubble";
import { isFolderAccessEvent, reduceFolderAccess, type FolderAccessAction, type FolderAccessItem } from "./folderAccess";
import { isPackageInstallEvent, reducePackageInstall, type PackageInstallAction, type PackageInstallItem } from "./packageInstall";

/** The answer the frontend sends for a saved draft starts with this --
 * also how a replayed create_scheduled_task call tells "saved" apart
 * from "dismissed". */
export const TASK_DRAFT_SAVED_PREFIX = "The user reviewed the draft and saved it";

export type LogItem =
  | FolderAccessItem
  | PackageInstallItem
  // turnIndex: 0-based among the "user" items only, the index EditMessageOut expects (the backend
  // counts its checkpointed HumanMessages the same way). Set at creation, so later items can't move it.
  // sentAt: ISO time it was sent; absent for a message from before the server recorded it.
  | { id: string; kind: "user"; text: string; turnIndex: number; openFile?: OpenFile; images?: string[]; files?: string[]; sentAt?: string }
  /** A note added while a reply was being worked on (steerItems.ts). */
  | SteerItem
  // doneAt: reply completion time, absent on older history.
  | { id: string; kind: "agent"; text: string; streaming: boolean; doneAt?: string }
  | {
      id: string;
      kind: "tool";
      toolName: string;
      arguments: Record<string, unknown>;
      result?: unknown;
      /** True iff the call errored (ToolMessage.status == "error" --
       * see wire.ts's ToolResultEvent/HistoryEntry). Absent, not false,
       * until a result actually arrives -- same "no data yet" convention
       * `result` itself uses. */
      isError?: boolean;
    }
  | {
      id: string;
      kind: "approval";
      toolName: string;
      arguments: Record<string, unknown>;
      status: "pending" | "approved" | "denied";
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
       * comment). Never set for a denied call, which never runs. */
      result?: unknown;
      /** Same is_error signal as the "tool" variant's own, set alongside
       * `result` once the approved call actually executes. */
      isError?: boolean;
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
  /** True once this connection's own "history" event has been applied.
   * Gates App.tsx's queued local sends (see pendingLocalSendsRef there):
   * a user_message dispatched optimistically *before* "history" arrives
   * gets wiped right back out the moment "history" lands, since that
   * case below replaces `items` wholesale -- a send fired the instant
   * the page paints routinely beats a real history round trip. Reset to
   * false by App.tsx on every reconnect (a fresh connection gets its own
   * fresh history event to wait for), not by this reducer, since the
   * reducer has no notion of "a new connection started." */
  historyReceived: boolean;
  /** Earlier, pre-/compact messages revealed via "load older messages" --
   * kept separate from `items` (not prepended into it) since these are
   * read-only replay (no turnIndex an edit could target -- see LogItem's
   * own "user" variant comment) and load in from the *opposite* end of
   * the log a live event ever appends to. Each successful load prepends
   * a whole earlier epoch's worth at once (see wire.ts's
   * OlderMessagesEvent), so this only ever grows further back in time,
   * never forward. */
  olderItems: LogItem[];
  /** "none" until the connect-time "history" event says has_older is
   * true (or a real /compact happens mid-connection) -- the scroll-
   * triggered auto-load in ChatLog.tsx never fires while this is "none",
   * which is what keeps it from doing anything on a brand-new thread
   * with nothing to page through (real, live-reported bug: it used to
   * offer to load more unconditionally on every thread). "loading"
   * while a request is in flight (guards against a second scroll-
   * triggered request piling on before the first resolves); "no_more"
   * once a load returned zero entries -- the auto-load stops trying
   * past that point. "idle" covers both "has_older is true but never
   * tried yet" and "tried, got something, could try again" -- see
   * OlderMessagesEvent's own has_more comment for why those two don't
   * need to be told apart client-side. */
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
  olderItems: [],
  olderStatus: "none",
};

/** Actions from this tab, not the wire (the bubble on send, an approval shown before the server
 * answers), handled here because they change the same state. */
export type LocalAction =
  | { type: "local_user_message"; text: string; instant: boolean; openFile?: OpenFile; images?: string[]; files?: string[] }
  | { type: "local_compact_started"; startedAt: number }
  | ({ type: "local_steer" } & NewSteer)
  | { type: "local_steers_withdrawn"; ids: string[] }
  | { type: "local_suggestion_dismissed" }
  | { type: "local_save_offer_dismissed" }
  | { type: "local_edit_message"; turnIndex: number; text: string }
  | { type: "local_rewind_message"; turnIndex: number }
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

/** How the user answered a plan, read back from the sentences of ExitPlanMode's result (conversation/approvals.py). */
function planStatusOf(result: string): "auto" | "manual" | "revise" | "reject" {
  if (result.includes("rejected the plan")) return "reject";
  if (result.includes("switched to auto mode") || result.includes("kept auto mode on")) return "auto";
  if (result.includes("approved the plan")) return "manual";
  return "revise";
}

/** A checkpointed transcript as chat items -- the main conversation's
 * history, and a sub-agent's in the Background tasks panel. */
export function historyToItems(entries: HistoryEntry[]): LogItem[] {
  let userTurnIndex = 0;
  let lastPlan = "";
  return entries.map((entry): LogItem => {
    if (entry.kind === "user") {
      return { id: genId(), kind: "user", text: entry.text, turnIndex: userTurnIndex++, images: entry.images, files: entry.files, openFile: entry.open_file, sentAt: entry.sent_at };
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
      const answer = typeof entry.result === "string" ? entry.result : "";
      const saved = answer.startsWith(TASK_DRAFT_SAVED_PREFIX);
      // The arguments hold the name as drafted; the person may have saved it under another.
      const savedName = saved ? /^ as scheduled task "(.*)" \(/s.exec(answer.slice(TASK_DRAFT_SAVED_PREFIX.length))?.[1] : undefined;
      return {
        id: genId(),
        kind: "task_draft",
        draft: entry.arguments as TaskDraft,
        status: saved ? "saved" : "dismissed",
        ...(savedName ? { savedName } : {}),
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
    // A gated call only ever produced an "approval" LogItem live --
    // there's no separate "tool call started" WS event to have
    // created a "tool" placeholder for the branch above to find (see
    // wire.ts's ToolResultEvent, the only tool-shaped message a live
    // turn sends). Once approved and actually executed, its result
    // belongs on *this same* item (kept as "approval", not
    // recreated as "tool" -- that would drop its status/
    // beforePreview/afterPreview, and ApprovalDetail still wants to
    // show "Approved" alongside the result, not replace it). Merging
    // here, instead of leaving the tool_result to fall through to
    // the push below, is what fixes a real bug found live: pushing
    // a *second* item for the same action left both it and the
    // still-present approval item describing the same edit, so a
    // collapsed tool-run group summarized both -- "Wrote notes.txt,
    // Wrote notes.txt" for one Write call.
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
  items.push({
    id: genId(),
    kind: "tool",
    toolName: action.tool_name,
    arguments: action.arguments,
    result: action.result,
    isError: action.is_error,
  });
  return { ...state, items, workflowTest };
}

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  if (isFolderAccessEvent(action)) return reduceFolderAccess(state, action);
  if (isPackageInstallEvent(action)) return reducePackageInstall(state, action);
  switch (action.type) {
    case "local_connection_reset":
      // The server's paging cursor lives on the session, so a new connection starts it over:
      // keeping olderItems would show a stale "no_more" or reveal a batch twice.
      return { ...state, docDrafts: {}, historyReceived: false, olderItems: [], olderStatus: "none",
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
            text: action.text,
            turnIndex: state.retainedUserTurns + countUserItems(state.items),
            images: action.images,
            files: action.files, openFile: action.openFile,
            sentAt: new Date().toISOString(),
          },
        ],
      };

    case "local_edit_message": {
      // Optimistically truncates the log at (and including) the edited
      // turn, then appends the new text as a fresh "user" item with the
      // same turnIndex -- mirrors what the backend does to its own
      // checkpointed history (see EditMessageOut's docstring in wire.ts),
      // so the two stay in sync without waiting for a round trip. If the
      // original file is stale, the server replays the intact history.
      const cutIndex = state.items.findIndex((item) => item.kind === "user" && item.turnIndex === action.turnIndex);
      const original = state.items[cutIndex];
      // An edit changes the words only: the pictures and the open file stay (the server keeps them too).
      const binding = original?.kind === "user" ? { ...(original.images ? { images: original.images } : {}), ...(original.openFile ? { openFile: original.openFile } : {}) } : {};
      const kept = cutIndex === -1 ? state.items : state.items.slice(0, cutIndex);
      return {
        ...state,
        turnInFlight: true,
        error: null,
        items: [...kept, { id: genId(), kind: "user", ...splitText(action.text), ...binding, turnIndex: action.turnIndex, sentAt: new Date().toISOString() }],
      };
    }

    case "local_rewind_message": {
      // Unlike local_edit_message, appends nothing back -- rewind is a
      // pure undo. The turn's own question text goes to the composer
      // instead (App.tsx's onRewindMessage, via setPendingComposerText),
      // not back into the log, and no turn is running afterward.
      const cutIndex = state.items.findIndex((item) => item.kind === "user" && item.turnIndex === action.turnIndex);
      return cutIndex === -1 ? state : { ...state, items: state.items.slice(0, cutIndex) };
    }

    case "local_approval_resolved":
      return {
        ...state,
        items: state.items.map((item) =>
          item.kind === "approval" && item.id === action.id
            ? { ...item, status: action.approved ? "approved" : "denied", reply: action.reply }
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
        retainedUserTurns: 0,
        olderStatus: action.has_older ? "idle" : "none",
        olderItems: historyToItems(action.older_entries ?? []).map(item => item.kind === "user" ? { ...item, turnIndex: -1 } : item),
        items: historyToItems(action.entries),
      };
    }

    case "older_messages": {
      if (action.entries.length === 0) {
        return { ...state, olderStatus: "no_more" };
      }
      const revealed = historyToItems(action.entries).map(item => item.kind === "user" ? { ...item, turnIndex: -1 } : item);
      return {
        ...state,
        olderItems: [...revealed, ...state.olderItems],
        olderStatus: action.has_more ? "idle" : "no_more",
      };
    }

    case "agent_delta": {
      const items = [...state.items];
      const last = items[items.length - 1];
      if (last && last.kind === "agent" && last.streaming) {
        items[items.length - 1] = { ...last, text: last.text + action.text };
      } else {
        items.push({ id: genId(), kind: "agent", text: action.text, streaming: true });
      }
      return { ...state, items };
    }

    case "agent_message": {
      const items = [...failedTurn(state.items, action.unrecorded)];
      const last = items[items.length - 1];
      if (last && last.kind === "agent" && last.streaming) {
        items[items.length - 1] = { ...last, text: action.text, streaming: false, doneAt: new Date().toISOString() };
      } else {
        items.push({ id: genId(), kind: "agent", text: action.text, streaming: false, doneAt: new Date().toISOString() });
      }
      return { ...state, items, turnInFlight: false, workflowTest: null };
    }

    case "tool_started":
      return {
        ...state,
        items: [
          ...closeStreamingBubble(state.items),
          { id: genId(), kind: "tool", toolName: action.tool_name, arguments: action.arguments },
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
        usageEstimated: action.estimated ?? false,
        // An estimate has none: the prefix they were about was compacted away.
        cacheStats: action.estimated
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
        error: action.message,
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
        ...state,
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
      // No-op: local_rewind_message already truncated items optimistically
      // (see App.tsx's onRewindMessage) -- this is just the server's own
      // confirmation that the checkpointed history actually matches.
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
