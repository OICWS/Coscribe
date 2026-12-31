// Generated from src/coscribe/conversation/wire.py -- do not edit.
// Regenerate with `python scripts/gen_wire_ts.py` (from office-agent/).

import type * as Payload from "./wirePayloads.gen";
export type * from "./wirePayloads.gen";

/** The conversation's settings, sent on connect and after each change. */
export interface StateEvent {
  type: "state";
  plan_mode: boolean;
  accept_edits: boolean;
  /** A reviewer model decides risky calls instead of the user. */
  auto_mode: boolean;
  /**
   * Every gated call runs without asking; offered only while Settings allows it
   * (decision 0062).
   */
  bypass_mode: boolean;
  allow_bypass_mode: boolean;
  model: string;
  effort: "low" | "medium" | "high" | "extra" | "max" | "ultra";
  /**
   * The model's own level that `effort` runs as (`xhigh` for extra, for example);
   * None when the model takes no effort setting.
   */
  effort_runs_as: string | null;
  /**
   * The model's own levels, lowest first, which the effort picker offers (`xhigh`
   * and `max` keep their names); None when the model takes no effort setting or its
   * levels are not known.
   */
  effort_levels: string[] | null;
  context_window: number;
  /**
   * Skills offered in this thread's instructions: the global on/off set, re-read at
   * the start of every turn.
   */
  enabled_skills: string[];
  /**
   * The thread's main folder; a thread with no folders falls back to the server's
   * default workspace.
   */
  workspace_root: string;
  /** Whether workspace_root is a folder this conversation chose, not the default. */
  workspace_explicit: boolean;
  /**
   * The folders this conversation works in, the main one first; empty while it uses
   * the default workspace.
   */
  folders: string[];
  /** The id of the environment this conversation uses ("default" for Default). */
  environment: string;
  workspace_update?: Record<string, string> | null;
  /** The connected connectors' tool names. */
  connector_tools: string[];
  /** On connect or an idle Stop, tell the tab whether a turn is running. */
  turn_in_flight?: boolean;
  /** With turn_in_flight, in milliseconds since the epoch. */
  turn_started_at?: number;
}

export interface HistoryEvent {
  view_id?: string;
  interrupted_reply?: boolean;
  saved_requests?: string[];
  pending_requests?: string[];
  handled_requests?: string[];
  type: "history";
  /** Only active pages have a cursor. Older compacted epochs stay read-only. */
  page_cursor?: string;
  entries: (Payload.UserEntry | Payload.SteerEntry | Payload.AgentEntry | Payload.ToolEntry | Payload.SystemEntry)[];
  has_older: boolean;
  older_entries?: (Payload.UserEntry | Payload.SteerEntry | Payload.AgentEntry | Payload.ToolEntry | Payload.SystemEntry)[];
}

export interface OlderMessagesEvent {
  type: "older_messages";
  page_cursor?: string;
  next_cursor?: string;
  entries: (Payload.UserEntry | Payload.SteerEntry | Payload.AgentEntry | Payload.ToolEntry | Payload.SystemEntry)[];
  has_more: boolean;
}

export interface AgentDeltaEvent {
  attempt_id?: string;
  reset?: boolean;
  type: "agent_delta";
  text: string;
}

export interface DocDraftEvent {
  type: "doc_draft";
  id: string;
  path: string;
  new: boolean;
  blocks: Payload.DocDraftBlock[];
}

export interface DocDraftFinishedEvent {
  type: "doc_draft_finished";
  id: string;
  path: string;
  committed: boolean;
}

/** A call about to run; its tool_result follows. One to approve sends approval_required. */
export interface ToolStartedEvent {
  type: "tool_started";
  tool_name: string;
  arguments: Record<string, unknown>;
}

export interface ToolResultEvent {
  type: "tool_result";
  tool_name: string;
  /** The call's own arguments, taken from the preceding AIMessage's tool_calls. */
  arguments: Record<string, unknown>;
  result: unknown;
  /** True iff the tool's Python body raised; not inferred from `result`. */
  is_error: boolean;
}

export interface ApprovalRequiredEvent {
  type: "approval_required";
  /** Only refusal is available while the file inputs cannot be verified. */
  restricted?: boolean;
  id: string;
  tool_name: string;
  arguments: Record<string, unknown>;
  /**
   * Bare filenames under GET /api/previews/: a before/after render of the one
   * document edit this approval gates. Null when that does not apply.
   */
  before_preview: string | null;
  after_preview: string | null;
  /** Why auto mode handed this one to the user. */
  reviewer_note: string | null;
  /** The rule that sent this call to a person. */
  asked_because: "command_unsandboxed" | "command_online" | "workspace_rule" | "auto_review_blocked" | "auto_review_no_answer" | "approval_mode";
  /**
   * The words of the card's "allow similar in this chat" button; None when it has
   * none.
   */
  allow_similar: string | null;
  /**
   * Set when a sub-agent is the one asking: the Background tasks panel shows it, not
   * the chat.
   */
  subagent_id?: string;
  subagent?: string;
}

/** A sub-agent of this conversation started, progressed, asked for approval or finished. */
export interface SubAgentsChangedEvent {
  type: "subagents_changed";
  task_id: string;
  status: string;
}

/** A background script of this conversation started or ended. */
export interface BackgroundTasksChangedEvent {
  type: "background_tasks_changed";
  task_id: string;
  status: string;
}

/** In plan mode, the model's finished plan, for the user to approve or send back. */
export interface PlanReadyEvent {
  type: "plan_ready";
  id: string;
  plan: string;
}

/**
 * Remember's question, answered with question_response. AskUserQuestion doesn't send this:
 * its card is drawn from the tool call itself (decision 0060).
 */
export interface QuestionRequiredEvent {
  type: "question_required";
  id: string;
  questions: Payload.QuestionSpec[];
}

/**
 * RequestFolderAccess: the model needs a folder outside the workspace. Answered with
 * question_response's `answer`: "allow:<access>" (Allowed folders, every workspace),
 * "chat:<access>" (this conversation only), "workspace" (save there instead) or "deny".
 */
export interface FolderAccessRequiredEvent {
  type: "folder_access_required";
  id: string;
  folder: string;
  /** What the model asked for; the card presets the access to match. */
  access: "read" | "write";
  reason: string;
}

/**
 * InstallPackage: a script needs a package missing from coscribe's environment for
 * `runtime`. Answered with question_response's `answer`: "install", or anything else to
 * decline; package_install_finished follows an install.
 */
export interface PackageInstallRequiredEvent {
  type: "package_install_required";
  id: string;
  runtime: "python" | "node";
  /** As the model asked, with any version; `name` is the package alone. */
  package: string;
  name: string;
  reason: string;
  /** Set when another version is installed and the model asked for a different one. */
  installed_version: string | null;
}

/** The install the person allowed on a package_install_required card has ended. */
export interface PackageInstallFinishedEvent {
  type: "package_install_finished";
  id: string;
  installed: boolean;
  version?: string | null;
  error?: string;
}

/**
 * A scheduled run just started on this thread; `text` is the run's prompt (it never came
 * from this tab, so there is no local echo).
 */
export interface ScheduledRunStartedEvent {
  type: "scheduled_run_started";
  text: string;
}

/** One step of a workflow run on this thread started, finished, failed or began waiting. */
export interface WorkflowStepEvent {
  type: "workflow_step";
  run_id: string;
  record: Payload.WorkflowStepRecord;
}

/** A step of a TestWorkflow run started or ended; `done` of `total` steps have finished. */
export interface WorkflowTestProgressEvent {
  type: "workflow_test_progress";
  tool_call_id: string;
  step: string;
  status: string;
  done: number;
  total: number;
  record?: Payload.WorkflowStepRecord;
}

/** Answered with question_response. */
export interface TaskDraftRequiredEvent {
  type: "task_draft_required";
  id: string;
  draft: Payload.TaskDraft;
}

export interface UsageEvent {
  type: "usage";
  total_tokens: number;
  total_is_estimated?: boolean;
  /**
   * The three cache fields are present only when the provider reported prompt-cache
   * stats for this call; absent, not zero, when nothing was reported.
   */
  cache_read_tokens?: number;
  input_tokens?: number;
  cache_hit_rate?: number;
}

export interface TasksChangedEvent {
  stopped_request_id?: string;
  handled_request_id?: string;
  type: "tasks_changed";
}

/** A turn the server started (a sub-agent reporting back), with `text` as its message. */
export interface TurnStartedEvent {
  type: "turn_started";
  text: string;
}

/** The conversation got a title from its first exchange. */
export interface ThreadTitledEvent {
  type: "thread_titled";
  title: string;
}

/** The message the person is most likely to send next, for the message box. */
export interface PromptSuggestionEvent {
  type: "prompt_suggestion";
  text: string;
}

/** A turn of `steps` steps did a job someone would do again: offer to save it under `name`. */
export interface SaveOfferEvent {
  type: "save_offer";
  steps: number;
  name: string;
}

export interface ErrorEvent {
  reply_failure?: string;
  type: "error";
  message: string;
  stale_open_file?: boolean;
  unsent_request_id?: string;
}

export interface AgentMessageEvent {
  type: "agent_message";
  text: string;
  unrecorded?: boolean;
}

export interface CompactedEvent {
  type: "compacted";
  before: number;
  after: number;
  elapsed_ms: number;
  tokens_saved?: number;
  automatic?: boolean;
  retained_user_turns?: number;
}

export interface ClearedEvent {
  type: "cleared";
}

export interface RewoundEvent {
  type: "rewound";
  index: number;
  message_id?: string;
  view_id?: string;
}

export interface MessageSavedEvent {
  type: "message_saved";
  request_id: string;
  view_id: string;
  message_id: string;
}

/** /create-skill succeeded. `slug` is the skill's folder and its /<slug> force-load token. */
export interface SkillSavedEvent {
  type: "skill_saved";
  name: string;
  slug: string;
}

/** A workspace `rule` on reading kept an attached picture from the model. */
export interface PictureHeldEvent {
  type: "picture_held";
  path: string;
  rule: string;
}

/** Notes the user added mid-turn, now read by the model. */
export interface SteersDeliveredEvent {
  type: "steers_delivered";
  ids: string[];
  sent_at_by_id?: Record<string, string>;
}

/** Notes the turn ended before reading: sent as the next message, `text`. */
export interface SteersRequeuedEvent {
  type: "steers_requeued";
  ids: string[];
  text: string;
}

export type ServerEvent =
  | StateEvent
  | HistoryEvent
  | OlderMessagesEvent
  | AgentDeltaEvent
  | DocDraftEvent
  | DocDraftFinishedEvent
  | ToolStartedEvent
  | ToolResultEvent
  | ApprovalRequiredEvent
  | SubAgentsChangedEvent
  | BackgroundTasksChangedEvent
  | PlanReadyEvent
  | QuestionRequiredEvent
  | FolderAccessRequiredEvent
  | PackageInstallRequiredEvent
  | PackageInstallFinishedEvent
  | ScheduledRunStartedEvent
  | WorkflowStepEvent
  | WorkflowTestProgressEvent
  | TaskDraftRequiredEvent
  | UsageEvent
  | TasksChangedEvent
  | TurnStartedEvent
  | ThreadTitledEvent
  | PromptSuggestionEvent
  | SaveOfferEvent
  | ErrorEvent
  | AgentMessageEvent
  | CompactedEvent
  | ClearedEvent
  | RewoundEvent
  | MessageSavedEvent
  | SkillSavedEvent
  | PictureHeldEvent
  | SteersDeliveredEvent
  | SteersRequeuedEvent;

/** Slash commands use text. Images are data URLs. Files go through /api/upload. */
export interface UserMessageOut {
  type: "user_message";
  request_id?: string;
  text: string;
  open_file?: Payload.OpenFile;
  images?: string[];
  /** Only on the first input from Artifacts. */
  artifact?: "docs" | "slides" | "design" | "dashboard" | "design-system";
  /** Design system for a new deck. */
  design_system?: string;
}

export interface EditSavedMessageOut {
  type: "edit_message";
  message_id: string;
  view_id: string;
  request_id: string;
  text: string;
  images?: string[];
}

export interface RewindSavedMessageOut {
  type: "rewind_message";
  message_id: string;
  view_id: string;
}

/** Legacy ordinal edits and rewinds are recognized only to refuse them and replay history. */
export interface EditMessageOut {
  type: "edit_message";
  index: number;
  text: string;
  images?: string[];
}

export interface RewindMessageOut {
  type: "rewind_message";
  index: number;
}

export interface ApprovalResponseOut {
  type: "approval_response";
  id: string;
  approved: boolean;
  /**
   * "task": allow this kind of action for the rest of the code task. "similar":
   * allow calls like this one for the rest of the conversation.
   */
  scope?: "task" | "similar";
  /**
   * Written in the chat while the card was open: the call is denied, the words go to
   * the model.
   */
  reply?: string;
}

/** Answer to a plan, a task draft or a folder access request. */
export interface QuestionAnswerOut {
  type: "question_response";
  id: string;
  answer: string;
  /**
   * A plan only: the task list as the person edited it, in their order; absent when
   * unchanged.
   */
  tasks?: Payload.PlanTaskEdit[];
}

/**
 * Remember's answers, one per question (a multi-select one's choices joined by ", ", null
 * for a skipped one).
 */
export interface QuestionAnswersOut {
  type: "question_response";
  id: string;
  answers: (string | null)[];
}

/** The user closed the questions. */
export interface QuestionDismissedOut {
  type: "question_response";
  id: string;
  dismissed: true;
}

/** The user wrote in the chat instead of choosing: the text is their answer. */
export interface QuestionRepliedOut {
  type: "question_response";
  id: string;
  reply: string;
}

export type QuestionResponseOut =
  | QuestionAnswerOut
  | QuestionAnswersOut
  | QuestionDismissedOut
  | QuestionRepliedOut;

/** Cooperative stop; also denies any pending approval. */
export interface StopOut {
  type: "stop";
}

/**
 * `model` is a "provider:model" string; `effort`, when given, changes the level too (the
 * model stays the same to change only the level). Answered with `state`, or `error`
 * leaving both as they were.
 */
export interface SwitchModelOut {
  type: "switch_model";
  model: string;
  effort?: "low" | "medium" | "high" | "extra" | "max" | "ultra";
}

/**
 * Moves the conversation to another environment and into its folders, between turns.
 * Answered with `state`, or `error` leaving it where it was.
 */
export interface SetEnvironmentOut {
  type: "set_environment";
  environment: string;
  revision?: string;
}

/**
 * One more folder, keeping the ones the conversation has. Kept in its environment; one on
 * Default gets an environment of its own.
 */
export interface AddFolderOut {
  type: "add_folder";
  folder: string;
}

export interface LoadOlderMessagesOut {
  type: "load_older_messages";
  page_cursor?: string;
}

/** A mid-turn note with optional images. Null text withdraws it. */
export interface SteerOut {
  type: "steer";
  id: string;
  text: string | null;
  images?: string[];
}

/**
 * The person lets a running script go on in the background: the tool call waiting on this
 * script text returns at once and its process becomes a background task.
 */
export interface DetachCommandOut {
  type: "detach_command";
  script: string;
}

export type ClientMessage =
  | UserMessageOut
  | SteerOut
  | DetachCommandOut
  | EditSavedMessageOut
  | RewindSavedMessageOut
  | EditMessageOut
  | RewindMessageOut
  | ApprovalResponseOut
  | QuestionAnswerOut
  | QuestionAnswersOut
  | QuestionDismissedOut
  | QuestionRepliedOut
  | StopOut
  | SwitchModelOut
  | SetEnvironmentOut
  | AddFolderOut
  | LoadOlderMessagesOut;
