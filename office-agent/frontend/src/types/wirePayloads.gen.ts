// Generated from src/coscribe/conversation/wire.py -- do not edit.
// Regenerate with `python scripts/gen_wire_ts.py` (from office-agent/).

/** Recheck the original viewer binding before editing or resending. */
export interface OpenFile {
  path: string;
  type: string;
  revision: string;
}

export interface UserEntry {
  kind: "user";
  message_id?: string;
  text: string;
  open_file?: OpenFile;
  images?: string[];
  /** Attached workspace paths. */
  files?: string[];
  /** UTC ISO 8601 when recorded. */
  sent_at?: string;
}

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

export interface DocDraftBlock {
  index: number;
  kind: string;
  text: string;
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

/** One step of a plan's task list as the person left it while reviewing the plan. */
export interface PlanTaskEdit {
  /**
   * The task's id when it was already on the list; absent for a step the person
   * added.
   */
  id?: string;
  content: string;
}
