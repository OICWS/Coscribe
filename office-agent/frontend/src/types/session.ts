/** REST shapes outside the settings panel: threads, slash commands, file
 * uploads. Hand-encoded from a direct read of coscribe/web/app.py, same
 * discipline as wire.ts and settings.ts. */

/** What a conversation is doing for the sidebar: working on a reply,
 * waiting on a person, finished while nobody was looking, or at rest. */
/** What an approval card's answer also allows: the rest of a code task, or calls like it in this chat. */
export type ApprovalScope = "task" | "similar";

export type ThreadStatus = "working" | "needs_input" | "ready" | "idle";

export interface ThreadSummary {
  thread_id: string;
  updated_at: string | null;
  message_count: number;
  preview: string;
  workspace_root: string;
  /** The id of the environment it uses ("default" for Default). */
  environment: string;
  /** The sidebar group it sits in; null is ungrouped. */
  group: string | null;
  archived: boolean;
  status: ThreadStatus;
}

export interface ThreadMetaResult {
  thread_id: string;
  group: string | null;
  archived: boolean;
  groups: string[];
}

export type ThreadsResponse = ThreadSummary[];

export type ThreadDeleteResult = { deleted: string } | { error: string };

export type ThreadRenameResult = { thread_id: string; title: string } | { error: string };

export interface CommandInfo {
  name: string;
  description: string;
  /** "app": one of the app's own, which the page describes in its own language. */
  source?: "app";
}

export type CommandsResponse = CommandInfo[];

/** One row of /doctor (web/routes/settings/doctor.py): "off" is not set up, or not on this
 * platform; `page` is the Settings page the fix is on. */
export interface DoctorCheck {
  id: string;
  name: string;
  state: "ok" | "problem" | "off";
  detail: string;
  fix: string;
  page: "providers" | "capabilities" | "workspace" | null;
}

export type UploadResult = { path: string; bytes_written: number } | { error: string };

/** A delegated sub-agent run -- tools/bookkeeping/subagent_tasks.py's
 * SubAgentTask.to_dict(). */
export interface SubAgentTask {
  task_id: string;
  thread_id: string;
  instructions: string;
  prompt: string;
  tool_names: string;
  description: string;
  status: "running" | "needs_approval" | "succeeded" | "failed" | "stopped";
  started_at: string;
  finished_at: string | null;
  result: string | null;
  error: string | null;
  /** "provider:model" it runs on. */
  model: string;
  tokens: number;
  tool_uses: number;
  last_tool: { tool_name: string; arguments: Record<string, unknown> } | null;
  /** The call it's waiting on now; null while the model thinks. */
  current_tool: { tool_name: string; arguments: Record<string, unknown> } | null;
  /** The approval_required payload it's waiting on. */
  pending_approval: {
    id: string;
    tool_name: string;
    arguments: Record<string, unknown>;
    before_preview: string | null;
    after_preview: string | null;
  } | null;
  /** The parent went on without waiting for it. */
  background: boolean;
  /** A code task that carries on from another one: that one's id. */
  continues?: string;
}

/** A script or command started with run_background_script / run_background_command -- tools/bookkeeping/background_tasks.py's
 * BackgroundTask.to_dict(). */
export interface BackgroundScriptTask {
  task_id: string;
  thread_id: string;
  language: "python" | "node" | "shell";
  description: string;
  status: "running" | "succeeded" | "failed" | "timed_out" | "killed" | "interrupted";
  started_at: string;
  finished_at: string | null;
  exit_code: number | null;
  pid: number | null;
  /** Why it is settled as interrupted. */
  note: string | null;
  /** The model heard how it ended, or stopped it itself. */
  reported?: boolean;
}

export interface BackgroundScriptLog {
  task: BackgroundScriptTask;
  output: string;
}

export type SubAgentTasksResponse = SubAgentTask[];

/** GET /api/subagents/{task_id}/transcript's response -- `entries` reuses
 * wire.ts's own HistoryEntry shape (imported by the one caller, the Sub
 * Agents panel, rather than re-exported here to avoid a wire.ts <->
 * session.ts import cycle for a single type). */
export interface SubAgentTranscriptResponse {
  task: SubAgentTask;
  entries: import("./wire").HistoryEntry[];
}

export type SubAgentActionResult = SubAgentTask | { error: string };

/** GET /api/threads/{id}/context-breakdown's response -- mirrors
 * conversation/context_usage.py's build_context_breakdown() return shape
 * exactly. `key` is a fixed, known set (see ContextBreakdownPanel.tsx's
 * own CATEGORY_COLOR map) -- typed as `string`, not a literal union,
 * since a frontend/backend version mismatch should degrade (an unknown
 * category falls back to a neutral color) rather than fail to compile. */
export interface ContextBreakdownCategory {
  key: string;
  label: string;
  tokens: number;
}

export interface ContextBreakdown {
  context_window: number;
  total_tokens: number;
  total_is_estimated: boolean;
  categories: ContextBreakdownCategory[];
  has_usage: boolean;
  compact_at: number;
  compact_auto: number;
  compact_percent: number | null;
  cache_read_tokens?: number;
  input_tokens?: number;
  cache_hit_rate?: number;
  groups: {
    key: string;
    deferred: boolean;
    items: { name: string; tokens: number; file?: string; revision?: string }[];
  }[];
}

// -- Side panel (GET /api/threads/{id}/activity) ------------------------------

export interface ActivityFile {
  absolute_path?: string;
  size?: number | null;
  inherited?: boolean;
  conversation_action?: ActivityFile["action"] | null;
  presentation_source?: boolean;
  connector_download?: boolean;
  /** Relative to the workspace (or absolute, for an extra directory). */
  path: string;
  name: string;
  exists: boolean;
  /** A document/media type the OS may open; anything else is reveal-only. */
  openable: boolean;
  modified_at: string | null;
  /** What this conversation did to it; absent on a workflow run's outputs. */
  action?: "created" | "edited" | "read";
}

export interface ActivityToolUse {
  name: string;
  count: number;
}

export interface PlanTask {
  id: string;
  content: string;
  status: "pending" | "in_progress" | "completed";
}

export interface ThreadActivity {
  closed_outputs?: Record<string, string>;
  tasks: PlanTask[];
  /** Most recently touched first. */
  outputs: ActivityFile[];
  references: ActivityFile[];
  attachments?: ActivityFile[];
  run_files?: (Omit<ActivityFile, "action"> & { action: "input" | "read" | "created" | "edited" | "written" })[] | null;
  tools: ActivityToolUse[];
  connectors: { server: string; tools: ActivityToolUse[] }[];
  skills: string[];
  /** The conversation's folders, each with what its file names say it holds. */
  folders?: FolderBrief[];
  /** How often its gated calls went to the person and why (the audit log). */
  approvals?: ApprovalSummary;
}

export interface ApprovalSummary {
  asked: number;
  asked_because: { reason: string; count: number }[];
  approved_without_asking: number;
  /** Old activity responses have totals only. Never include arguments or notes here. */
  trail?: { tool: string; reason: string; outcome: "approve" | "reject" | "unattended" }[];
}

export interface FolderBrief {
  path: string;
  name: string;
  /** Empty while none is written (an empty folder, or the side model failed). */
  brief: string;
  written_at: string | null;
  writing: boolean;
  /** What the folder keeps in `.coscribe/`; null or absent when it keeps nothing there. */
  workspace?: WorkspaceNotes | null;
}

/** A folder's own notes, skills, settings and connectors, used only once the person accepted them. */
export interface WorkspaceNotes {
  notes: boolean;
  skills: string[];
  /** Skills that aren't used: they have files past the number Coscribe checks. */
  skills_left_out: string[];
  settings: boolean;
  /** The `permissions` rules of its settings.json, and whether they differ from the accepted ones. */
  rules: { deny: string[]; ask: string[]; allow: string[] };
  rules_changed: boolean;
  /** The accepted rules that stop applying once the person accepts what is there now. */
  rules_ending: { deny: string[]; ask: string[] };
  /** What its settings.json gives scripts and commands, and the servers its mcp.json names. */
  variables: Record<string, string>;
  connectors: string[];
  /** False while what is there now (new, or changed outside coscribe) wasn't accepted. */
  trusted: boolean;
  /** Names all of the above. Accepting sends it back, so only what was shown is accepted. */
  revision: string;
}
