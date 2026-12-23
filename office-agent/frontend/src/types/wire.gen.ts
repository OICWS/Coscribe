// Generated from src/coscribe/conversation/wire.py -- do not edit.
// Regenerate with `python scripts/gen_wire_ts.py` (from office-agent/).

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
  /**
   * Only on the state sent right after connecting, or after a Stop that found no
   * turn: whether a turn is running on this thread (typically a scheduled run), so
   * the page shows it as running, or stops waiting for one that is not.
   */
  turn_in_flight?: boolean;
  /**
   * With turn_in_flight: when that turn started, in ms since the epoch, so a page
   * that opens mid-turn times it from there.
   */
  turn_started_at?: number;
}

/** The workspace file verified at viewer open and checked again when the turn runs. */
export interface OpenFile {
  path: string;
  type: string;
  revision: string;
}

export interface UserEntry {
  kind: "user";
  text: string;
  open_file?: OpenFile;
  images?: string[];
  /** Workspace paths of the files sent with the message: shown as cards, not as text. */
  files?: string[];
  /**
   * When it was sent, ISO 8601 in UTC; absent for a message from before it was
   * recorded.
   */
  sent_at?: string;
}

/** A note the user added while a reply was being worked on. */
export interface SteerEntry {
  kind: "steer";
  text: string;
  images?: string[];
  files?: string[];
  sent_at?: string;
}

export interface AgentEntry {
  kind: "agent";
  text: string;
  /** Model completion time in UTC. Older replies have no timestamp. */
  sent_at?: string;
}

export interface ToolEntry {
  kind: "tool";
  tool_name: string;
  arguments: Record<string, unknown>;
  result: unknown;
  /** True iff the tool's Python body raised (the checkpointed ToolMessage's status). */
  is_error: boolean;
}

export interface SystemEntry {
  kind: "system";
  text: string;
}

export type HistoryEntry =
  | UserEntry
  | SteerEntry
  | AgentEntry
  | ToolEntry
  | SystemEntry;

/** The thread's checkpointed messages, replayed once after connecting. */
export interface HistoryEvent {
  type: "history";
  entries: (UserEntry | SteerEntry | AgentEntry | ToolEntry | SystemEntry)[];
  /**
   * Whether the checkpoint starts with a compaction note, i.e. whether
   * load_older_messages has anything to find.
   */
  has_older: boolean;
  older_entries?: (UserEntry | SteerEntry | AgentEntry | ToolEntry | SystemEntry)[];
}

/**
 * Answer to load_older_messages: one whole pre-/compact epoch. `has_more` is a "try again"
 * hint, true whenever this call found a batch; an empty `entries` is the one unambiguous
 * "nothing earlier".
 */
export interface OlderMessagesEvent {
  type: "older_messages";
  entries: (UserEntry | SteerEntry | AgentEntry | ToolEntry | SystemEntry)[];
  has_more: boolean;
}

export interface AgentDeltaEvent {
  type: "agent_delta";
  text: string;
}

export interface DocDraftBlock {
  index: number;
  kind: string;
  text: string;
}

export interface DocDraftEvent {
  type: "doc_draft";
  id: string;
  path: string;
  new: boolean;
  blocks: DocDraftBlock[];
}

export interface DocDraftFinishedEvent {
  type: "doc_draft_finished";
  id: string;
  path: string;
  committed: boolean;
}

/**
 * A call about to run; its tool_result follows. Not sent for a call waiting on approval
 * (approval_required shows that one).
 */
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

export interface QuestionOption {
  label: string;
  /** "" when the option has none. */
  description: string;
  recommended: boolean;
}

export interface QuestionSpec {
  question: string;
  header: string;
  options: QuestionOption[];
  multi_select: boolean;
}

/**
 * Remember's question, answered with question_response. AskUserQuestion doesn't send this:
 * its card is drawn from the tool call itself (decision 0060).
 */
export interface QuestionRequiredEvent {
  type: "question_required";
  id: string;
  questions: QuestionSpec[];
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

/** One condition of a check step (or an approval's `when`). */
export interface WorkflowCheck {
  held: boolean;
  left: unknown;
  right: unknown;
}

/** A waiting step asking to be allowed a folder or site, or for the person to sign in. */
export interface WorkflowPermission {
  kind: "folder" | "site" | "sign_in";
  target: string;
  message: string;
}

export interface WorkflowAgentCall {
  tool: string;
  args: unknown;
  /** Older saved runs predate this field. */
  asked_because?: "workflow_tool" | "workflow_scope" | "workflow_confirm" | "approval_mode";
}

/** The steps a run added for a failed step (decision 0042), each as a workflow step's JSON. */
export interface WorkflowAddedSteps {
  why: string;
  steps: Record<string, unknown>[];
}

/** An agent step's work: what it used once it ends, or the call waiting for a person. */
export interface WorkflowAgentActivity {
  tool_calls?: number;
  tokens?: number;
  cached_tokens?: number;
  tools_used?: string[];
  /**
   * The sub-agents a high or full step started (decision 0051); counted in the
   * numbers above.
   */
  sub_agents?: number;
  pending?: WorkflowAgentCall;
  added?: WorkflowAddedSteps;
}

/** One item a pick offers: what it shows, and its place in the list. */
export interface WorkflowAskChoice {
  label: string;
  index: number;
}

/** One value an ask step waits for, with its default worked out for this run. */
export interface WorkflowAskField {
  name: string;
  label: string;
  type: "text" | "number" | "date" | "choice" | "yes_no" | "file" | "folder" | "pick";
  options: string[];
  default: unknown;
  required: boolean;
  /** A pick's items. */
  items?: WorkflowAskChoice[];
}

/**
 * What a waiting ask or wait step is waiting for (decision 0033), or a step asking whether
 * the run's models may use more tokens (decision 0043). `until`: when an ask stops waiting
 * for an answer, or when a wait ends; None while it waits for as long as it takes.
 */
export interface WorkflowPause {
  kind: "ask" | "wait" | "tokens";
  until: string | null;
  /** An ask's. */
  fields?: WorkflowAskField[];
  on_timeout?: "defaults" | "fail";
  /** A wait for a file: where it looks. */
  path?: string;
  /**
   * Tokens: whether the step's agent or the whole run used its share, and how many
   * new tokens.
   */
  scope?: "step" | "run";
  used?: number;
}

/** One step of one workflow run (`workflows.engine.StepRecord.to_dict()`). */
export interface WorkflowStepRecord {
  step_id: string;
  status: "pending" | "running" | "done" | "failed" | "skipped" | "waiting";
  started_at: string | null;
  finished_at: string | null;
  output: unknown;
  error: string | null;
  checks: WorkflowCheck[] | null;
  /** What the person who answered an approval step wrote. */
  note: string | null;
  /**
   * Which pass of each loop around the step this is, outermost first; empty outside
   * loops.
   */
  iteration: number[];
  permission: WorkflowPermission | null;
  agent: WorkflowAgentActivity | null;
  /**
   * How many times it was tried, retries included (decision 0032); absent on older
   * runs.
   */
  attempts?: number;
  /**
   * A failure that didn't stop the run: the step was skipped, steps ran in its
   * place, or its loop skipped the item.
   */
  recovered?: "skipped" | "fallback" | "item_skipped" | "added" | null;
  /** An ask or wait step waiting, and what for; absent on older runs. */
  pause?: WorkflowPause | null;
}

/** One step of a workflow run on this thread started, finished, failed or began waiting. */
export interface WorkflowStepEvent {
  type: "workflow_step";
  run_id: string;
  record: WorkflowStepRecord;
}

/** A step of a TestWorkflow run started or ended; `done` of `total` steps have finished. */
export interface WorkflowTestProgressEvent {
  type: "workflow_test_progress";
  tool_call_id: string;
  step: string;
  status: string;
  done: number;
  total: number;
  record?: WorkflowStepRecord;
}

/**
 * CreateScheduledTask's arguments as the model drafted them, or for EditScheduledTask the
 * whole task as it would be saved. Nothing is saved until the user reviews it.
 */
export interface TaskDraft {
  name?: string;
  kind?: string;
  at?: string;
  prompt?: string;
  weekday?: number | null;
  day_of_month?: number | null;
  start_date?: string | null;
  model?: string | null;
  approval_mode?: string;
  /**
   * Set when this is a change to a saved task: which saved task, and which fields
   * change.
   */
  trigger_id?: string;
  changed?: string[];
}

/** Answered with question_response. */
export interface TaskDraftRequiredEvent {
  type: "task_draft_required";
  id: string;
  draft: TaskDraft;
}

export interface UsageEvent {
  type: "usage";
  total_tokens: number;
  /**
   * Worked out after a compaction, not reported by the provider; the next call's
   * replaces it.
   */
  estimated?: boolean;
  /**
   * The three cache fields are present only when the provider reported prompt-cache
   * stats for this call; absent, not zero, when nothing was reported.
   */
  cache_read_tokens?: number;
  input_tokens?: number;
  cache_hit_rate?: number;
}

export interface TasksChangedEvent {
  type: "tasks_changed";
}

/**
 * The server started a turn of its own (a background sub-agent reporting how it ended)
 * with `text` as the turn's message.
 */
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

/**
 * A turn did a job someone would do again: offer to save it as a workflow or a skill.
 * `steps` is how many steps the turn took, `name` a short name for the job.
 */
export interface SaveOfferEvent {
  type: "save_offer";
  steps: number;
  name: string;
}

export interface ErrorEvent {
  type: "error";
  message: string;
  stale_open_file?: boolean;
}

/** A final answer, or the /create-skill curator's question or preview. */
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

/** Confirms a rewind_message truncation happened. */
export interface RewoundEvent {
  type: "rewound";
  index: number;
}

/**
 * /create-skill's success confirmation. `slug` is the skill's directory name and its
 * /<slug> force-load token.
 */
export interface SkillSavedEvent {
  type: "skill_saved";
  name: string;
  slug: string;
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
  | SkillSavedEvent
  | SteersDeliveredEvent
  | SteersRequeuedEvent;

/**
 * Slash commands are plain `text` here, parsed server-side. `images` are base64 data URLs;
 * uploaded files go through POST /api/upload instead.
 */
export interface UserMessageOut {
  type: "user_message";
  text: string;
  open_file?: OpenFile;
  images?: string[];
  /**
   * The first message of a conversation started from the Artifacts page: what it is
   * to make.
   */
  artifact?: "docs" | "slides" | "design" | "dashboard" | "design-system";
  /** With `artifact: "slides"`: the library design system the deck is to follow. */
  design_system?: string;
}

/**
 * Edit an earlier user turn and regenerate from there. `index` is 0-based over the
 * history's "user" entries. The same events a fresh user_message would produce follow;
 * there is no dedicated confirmation. Without `images` the turn keeps its own.
 */
export interface EditMessageOut {
  type: "edit_message";
  index: number;
  text: string;
  images?: string[];
}

/**
 * Truncate back to before the user turn at `index` without rerunning it; answered with
 * `rewound`.
 */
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

/** One step of a plan's task list as the person left it while reviewing the plan. */
export interface PlanTaskEdit {
  /**
   * The task's id when it was already on the list; absent for a step the person
   * added.
   */
  id?: string;
  content: string;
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
  tasks?: PlanTaskEdit[];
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

/** Reveals one more pre-/compact epoch; answered with `older_messages`. */
export interface LoadOlderMessagesOut {
  type: "load_older_messages";
}

/**
 * A note for the turn in progress: the model reads it, with its pictures (data URLs),
 * before its next step. A null text takes the note back.
 */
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
