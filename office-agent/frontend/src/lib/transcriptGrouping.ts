import type { LogItem } from "../state/reducer";
import { isAnswerCall, isAskCall, type AskCardEntry } from "./questionCards";
import type { Workflow } from "../types/workflow";
import { isFailedTaskChange, runsInBackground, taskCardPlaces, type TaskCardEntry } from "./taskCard";
import { originalToolId } from "./toolLabels";
import { baseForm, presentTense, unsuccessfulWrite } from "./toolVerbs";

type ToolOrApprovalItem = Extract<LogItem, { kind: "tool" | "approval" }>;
type UserItem = Extract<LogItem, { kind: "user" }>;
type AgentItem = Extract<LogItem, { kind: "agent" }>;

export interface Turn {
  kind: "turn";
  id: string;
  /** Every item from (and including) the triggering user message up to
   * but not including the next one -- the full user-message-to-next-
   * user-message span this app's own "turn" concept refers to (see
   * ROADMAP.md's Phase 8am item 7). Rendered via the exact same
   * groupToolRuns pass every item list already went through, just scoped
   * to one turn instead of the whole thread. */
  items: LogItem[];
  /** null only for a leading run of items with no preceding user message
   * at all -- doesn't happen in practice (every real thread starts with
   * a user message), handled anyway so this function stays total. */
  userItem: UserItem | null;
  /** The last agent reply in this turn, if the turn has produced one yet
   * -- what the per-turn copy button copies, and what marks the turn as
   * "done" (present and not still streaming) for the rewind/copy footer
   * to render at all. */
  finalAgentItem: AgentItem | null;
  /** An unresolved approval blocks both editing and (by the same real
   * backend rule -- see handle_edit_message's own check) rewinding. */
  hasPendingApproval: boolean;
  /** Where the conversation's task list is shown (see taskCardPlaces). */
  taskPlaces: Record<string, TaskCardEntry>;
}

/** Splits a flat LogItem[] into per-turn spans -- a coarser grouping than
 * groupToolRuns' consecutive-tool-call runs, used to place one copy
 * button and one rewind control at the bottom of each complete turn
 * instead of one copy button per agent message. */
export function groupTurns(items: LogItem[]): Turn[] {
  const turns: Turn[] = [];
  let current: LogItem[] = [];
  let currentUserItem: UserItem | null = null;
  const taskPlaces = taskCardPlaces(items);

  const flush = () => {
    if (current.length === 0) return;
    let finalAgentItem: AgentItem | null = null;
    let hasPendingApproval = false;
    for (const item of current) {
      if (item.kind === "agent") finalAgentItem = item;
      if (item.kind === "approval" && item.status === "pending") hasPendingApproval = true;
    }
    turns.push({
      kind: "turn",
      id: currentUserItem ? `turn-${currentUserItem.id}` : `turn-lead-${current[0].id}`,
      items: current,
      userItem: currentUserItem,
      finalAgentItem,
      hasPendingApproval,
      taskPlaces,
    });
    current = [];
    currentUserItem = null;
  };

  for (const item of items) {
    if (item.kind === "user") {
      flush();
      currentUserItem = item;
    }
    current.push(item);
  }
  flush();
  return turns;
}

export interface ToolRunGroup {
  kind: "tool_run";
  id: string;
  items: ToolOrApprovalItem[];
}

// Excludes "tool"/"approval" from the LogItem side, not just LogItem |
// ToolRunGroup -- groupToolRuns below now always wraps every tool/
// approval run into a ToolRunGroup (even a run of one), so a bare
// tool/approval item can genuinely never appear in its output anymore.
// This is what lets ChatLog.tsx's own render switch narrow down to
// LogItemView's stricter "user" | "agent" | "system" prop type after
// excluding "tool_run" and "question" -- real build failure caught this
// the first time around: `tsc --noEmit` alone didn't catch it (a looser
// invocation than this project's real build command), but `tsc -b`
// (what `npm run build` actually runs) correctly rejected the type
// mismatch once TranscriptEntry's own type no longer reflected the
// runtime invariant.
/** A workflow the model drafted with draft_workflow, shown as a card to
 * review instead of as a tool call. */
export interface WorkflowDraftEntry {
  kind: "workflow_draft";
  id: string;
  name: string;
  workflow: Workflow;
  notes: string[];
  environment: string | null;
  /** A revision of this saved task's workflow, not a new one. */
  triggerId: string | null;
  /** What the revision changes, one line each. */
  changes: string[];
  /** The id test_workflow and revise_workflow know it by. */
  draftId: string | null;
}

export interface WorkflowTestStep {
  id: string;
  title: string;
  /** A StepRecord status, or "not reached". */
  status: string;
  seconds: number | null;
  output: string | null;
  error: string | null;
}

export interface WorkflowTestFile {
  path: string;
  size: number;
  rows?: number;
  columns?: number;
}

/** What test_workflow reported. */
export interface WorkflowTestResult {
  records?: import("../types/workflow").StepRecord[];
  status: "passed" | "failed" | "stopped_at_approval" | "stopped_before_irreversible";
  /** For "stopped_before_irreversible": the step a test doesn't run. */
  stopped_before?: { id: string; title: string };
  seconds: number;
  steps: WorkflowTestStep[];
  files: WorkflowTestFile[];
  failed_step: string | null;
  error: string | null;
  /** A file under GET /api/screenshots/: the page the test ended on. */
  screenshot?: string | null;
  /** A check ended it with nothing to do (decision 0034). */
  ended?: boolean;
  /** What the run would keep for the next one; a test keeps nothing. */
  would_remember?: Record<string, unknown>;
}

/** A draft's latest test: its result, or running with none yet. */
export interface DraftTest {
  toolCallId?: string;
  result: WorkflowTestResult | null;
  running: boolean;
}

function parsedResult(result: unknown): Record<string, unknown> | null {
  let value = result;
  if (typeof value === "string") {
    try {
      value = JSON.parse(value);
    } catch {
      return null;
    }
  }
  return typeof value === "object" && value !== null ? (value as Record<string, unknown>) : null;
}

/** A script the folder guard stopped from writing: the path it tried, and
 * the folder to offer adding (none when that would be a whole drive). */
export interface BlockedWrite {
  path: string;
  folder: string | null;
}

export function blockedWriteOf(item: ToolOrApprovalItem): BlockedWrite | null {
  if (item.result === undefined) return null;
  const data = parsedResult(item.result);
  if (data === null || typeof data.blocked_write !== "string") return null;
  return { path: data.blocked_write, folder: typeof data.blocked_folder === "string" ? data.blocked_folder : null };
}

/** Each draft's latest test_workflow call among `items`, by draft id. A
 * call with no result is running only while a turn is: Stop cancels it
 * without one. */
export function workflowTests(items: LogItem[], turnInFlight: boolean): Map<string, DraftTest> {
  const tests = new Map<string, DraftTest>();
  const lastUser = items.map((i) => i.kind).lastIndexOf("user");
  for (const [index, item] of items.entries()) {
    if ((item.kind !== "tool" && item.kind !== "approval") || item.toolName !== "TestWorkflow") continue;
    const draftId = item.arguments.draft_id;
    if (typeof draftId !== "string" || !draftId) continue;
    if (item.result === undefined) {
      const running = turnInFlight && index > lastUser && (item.kind === "tool" || item.status === "approved");
      tests.set(draftId, { result: null, running, toolCallId: item.id });
      continue;
    }
    const data = parsedResult(item.result);
    const ran = data !== null && Array.isArray(data.steps) && typeof data.status === "string";
    tests.set(draftId, {
      result: ran ? ({ files: [], ...data } as unknown as WorkflowTestResult) : null,
      running: false,
    });
  }
  return tests;
}

/** The newest workflow draft among `items`, as its card shows it. */
/** A connector the model offered with offer_connector, shown as a card the person answers. */
export interface ConnectorOfferEntry {
  kind: "connector_offer";
  id: string;
  name: string;
  title: string;
  description: string;
  why: string;
  /** The connector's state when it was offered: available, signed_out, not_connected or needs_setup. */
  state: string;
  toolCount: number;
}

function connectorOfferOf(item: ToolOrApprovalItem): ConnectorOfferEntry | null {
  if (item.kind !== "tool" || item.toolName !== "OfferConnector" || item.result === undefined) return null;
  const offer = parsedResult(item.result);
  if (offer?.status !== "offered" || typeof offer.name !== "string") return null;
  const text = (key: string) => (typeof offer[key] === "string" ? (offer[key] as string) : "");
  return {
    kind: "connector_offer",
    id: item.id,
    name: offer.name,
    title: text("title") || offer.name,
    description: text("description"),
    why: text("why"),
    state: text("state"),
    toolCount: typeof offer.tool_count === "number" ? offer.tool_count : 0,
  };
}

export type TranscriptEntry = Exclude<LogItem, ToolOrApprovalItem> | ToolRunGroup | WorkflowDraftEntry | ConnectorOfferEntry | AskCardEntry;

/** The newest draft of each workflow among `items`, oldest first -- a card for any earlier one
 * is superseded. A draft belongs to the saved task it changes, to the draft it revises, or else
 * to the earlier drafts of the same name, so drafting two workflows in one conversation keeps
 * both in reach. */
export function currentWorkflowDrafts(items: LogItem[]): WorkflowDraftEntry[] {
  const keyOfDraft = new Map<string, string>();
  const latest = new Map<string, WorkflowDraftEntry>();
  for (const item of items) {
    const draft = item.kind === "tool" ? workflowDraftOf(item) : null;
    if (!draft || item.kind !== "tool") continue;
    const revises = typeof item.arguments?.draft_id === "string" ? item.arguments.draft_id : "";
    const key = draft.triggerId
      ? `task:${draft.triggerId}`
      : (keyOfDraft.get(revises) ?? `name:${draft.name}`);
    if (draft.draftId) keyOfDraft.set(draft.draftId, key);
    latest.delete(key);
    latest.set(key, draft);
  }
  return [...latest.values()];
}

/** The drafts the reply still running made: the model may still be testing and fixing them, so
 * they aren't ready to review. Empty while no reply runs. */
export function draftsInTheWorks(items: LogItem[], turnInFlight: boolean): Set<string> {
  const ids = new Set<string>();
  if (!turnInFlight) return ids;
  for (let i = items.length - 1; i >= 0 && items[i].kind !== "user"; i--) {
    const item = items[i];
    if (item.kind === "tool" && workflowDraftOf(item)) ids.add(item.id);
  }
  return ids;
}

function workflowDraftOf(item: ToolOrApprovalItem): WorkflowDraftEntry | null {
  if (item.kind !== "tool" || item.result === undefined) return null;
  if (item.toolName !== "DraftWorkflow" && item.toolName !== "ReviseWorkflow") return null;
  const draft = parsedResult(item.result);
  if (draft === null) return null;
  if (draft.status !== "drafted" || typeof draft.workflow !== "object" || draft.workflow === null) return null;
  return {
    kind: "workflow_draft",
    id: item.id,
    name: typeof draft.name === "string" ? draft.name : "Untitled workflow",
    workflow: draft.workflow as Workflow,
    notes: Array.isArray(draft.notes) ? draft.notes.map(String) : [],
    environment: typeof draft.environment === "string" ? draft.environment : null,
    triggerId: typeof draft.trigger_id === "string" ? draft.trigger_id : null,
    changes: Array.isArray(draft.changes) ? draft.changes.map(String) : [],
    draftId: typeof draft.draft_id === "string" ? draft.draft_id : null,
  };
}

/** Render-time-only grouping pass -- no reducer/wire changes. Coalesces
 * every consecutive run of tool/approval items (a "run") between user/
 * agent/system messages into one ToolRunGroup, including a run of just
 * one -- always through ToolRunGroupView's own chevron/summary/expand
 * treatment, never ToolCallRow's standalone bordered-card look (real,
 * live-reported complaint: an isolated tool call between two agent
 * replies rendered as an inconsistent box next to every grouped run's
 * plain summary line, "完全不一致" against the reference UI, which
 * treats a single tool call exactly like a group of one). */
export function groupToolRuns(items: LogItem[]): TranscriptEntry[] {
  const result: TranscriptEntry[] = [];
  let current: ToolOrApprovalItem[] = [];

  const flush = () => {
    if (current.length === 0) return;
    result.push({ kind: "tool_run", id: `run-${current[0].id}`, items: current });
    current = [];
  };

  for (const item of items) {
    // Recording an answer in words shows on the card it answers, not as a row of its own.
    if (isAnswerCall(item) && !item.isError) continue;
    const drafted = item.kind !== "tool" ? null : isAskCall(item) ? ({ kind: "ask_card", id: item.id, item } satisfies AskCardEntry) : (workflowDraftOf(item) ?? connectorOfferOf(item));
    if (drafted) {
      flush();
      result.push(drafted);
    } else if (item.kind === "tool" || item.kind === "approval") {
      current.push(item);
    } else {
      flush();
      result.push(item);
    }
  }
  flush();
  return result;
}

/** A run is "live" (must render expanded, not collapsed) while it holds an
 * approval the user hasn't answered yet -- an approval-required action
 * must never be hidden behind a disclosure the user has to think to
 * open. */
export function groupHasPendingApproval(group: ToolRunGroup): boolean {
  return group.items.some((item) => item.kind === "approval" && item.status === "pending");
}

type ArgRecord = Record<string, unknown>;

function str(args: ArgRecord, key: string): string | undefined {
  const value = args[key];
  return typeof value === "string" && value ? value : undefined;
}

/** AskUserQuestion's first question; an older call asked one directly. */
function firstQuestion(args: ArgRecord): string | undefined {
  const questions = args.questions;
  if (!Array.isArray(questions)) return str(args, "question");
  const first: unknown = questions[0];
  const text = first && typeof first === "object" ? (first as Record<string, unknown>).question : undefined;
  if (typeof text !== "string" || !text) return undefined;
  return questions.length > 1 ? `${text} (+${questions.length - 1} more)` : text;
}

function basename(path: string): string {
  return path.split(/[/\\]/).pop() || path;
}

function fileArg(args: ArgRecord): string | undefined {
  const path = str(args, "path") ?? str(args, "file_path");
  return path ? basename(path) : undefined;
}

/** A summary split into a plain verb phrase and an optional "object" (a
 * filename, query, or other identifier) the UI renders as an emphasized
 * inline chip -- e.g. verb "Wrote", object "deck.pptx" -- rather than one
 * flat string, so a row can visually distinguish "what happened" from
 * "what it happened to" the way Claude Code's own transcript rows do.
 * `glue` is the text between them when both are present -- a space for
 * the common "Verb object" phrasing ("Wrote deck.pptx"), ": " for the
 * handful that read better as "Verb: object" (a query or question).
 */
export interface SummaryParts {
  verb: string;
  object: string | null;
  glue?: string;
  /** This label represents one call that itself errored (see `isFailure`
   * below) -- rendered as red text for the whole label, not just a
   * marker. */
  failed?: boolean;
  /** This label represents an *aggregated* run of several calls (see
   * summarizeGroupParts' command-run collapsing) -- how many of them
   * errored, rendered as a red "(N failed)" suffix. Mutually exclusive
   * with `failed` in practice: an aggregated clause is never also a
   * single failed item. */
  failedCount?: number;
  /** Still running: the verb is in the present tense ("Reading"). */
  running?: boolean;
  /** Still running: the UI animates it. */
  shimmer?: boolean;
}

/** The one generic, works-for-every-tool failure signal this app has --
 * straight off the checkpointed ToolMessage's own `.status` field (see
 * wire.ts's ToolResultEvent/HistoryEntry, set server-side by agent.py's
 * _CatchToolErrorsMiddleware whenever the tool's Python body raised).
 * Deliberately NOT inferred by sniffing each tool's own result shape
 * (e.g. a command's exit_code) -- that would only cover the tools this
 * file happens to special-case, where this covers all of them, including
 * a failed Write/Edit/Read. `undefined` (not yet resolved, or a denied
 * approval that never ran) reads as "not a failure", same as a still-pending item. */
export function isFailure(item: ToolOrApprovalItem): boolean {
  return item.isError === true;
}

/** run_python_script/run_node_script are the two tools a user would call
 * "running a command" in the Claude-Code-web sense the reference UI this
 * matches uses -- run_background_script/check_background_task have their
 * own distinct "started"/"checked" semantics and aren't folded in here. */
const COMMAND_TOOL_NAMES = new Set(["RunPython", "RunNode", "run_code_command"]);

/** Exact-name handlers for the common built-in tools -- gives Claude-Code-
 * style specificity ("Wrote deck.pptx", "Ran a command") for the tools a
 * user actually sees most. Anything not listed here (a less common
 * built-in, or a dynamically-named MCP connector tool like
 * "playwright_browser_navigate") falls through to summarizeToolNameParts's
 * generic prefix table below, not a hardcoded entry for all ~35+ tools. */
const TOOL_SUMMARIES: Record<string, (args: ArgRecord) => SummaryParts> = {
  // description is a required argument on both -- "one sentence, plain
  // language, what this script does" (see scripts.py's own docstring)
  // -- real, live-reported complaint: without it, every command in a
  // group read as a bare "Ran a command" with zero way to tell them
  // apart short of expanding each one, unlike the reference UI's own
  // Background Tasks panel, which always shows what a command was for.
  RunPython: (a) => ({ verb: "Ran a command", object: str(a, "description") ?? null, glue: ": " }),
  RunNode: (a) => ({ verb: "Ran a command", object: str(a, "description") ?? null, glue: ": " }),
  RunScriptInBackground: (a) => ({
    verb: "Started a background script",
    object: str(a, "description") ?? null,
    glue: ": ",
  }),
  RunCommandInBackground: (a) => ({
    verb: "Started a background command",
    object: str(a, "description") ?? null,
    glue: ": ",
  }),
  CheckBackgroundTask: () => ({ verb: "Checked a background task", object: null }),
  TaskStop: () => ({ verb: "Stopped a task", object: null }),
  StopBackgroundTask: () => ({ verb: "Killed a background task", object: null }),
  StopAgent: () => ({ verb: "Stopped a sub-agent", object: null }),
  wake_on_task: (a) => ({
    verb: "Waiting on a background task",
    object: str(a, "reason") ?? null,
    glue: ": ",
  }),
  WriteDocument: (a) => ({ verb: "Wrote", object: fileArg(a) ?? "a document" }),
  WritePdf: (a) => ({ verb: "Wrote", object: fileArg(a) ?? "a PDF" }),
  write_xlsx: (a) => ({ verb: "Wrote", object: fileArg(a) ?? "a spreadsheet" }),
  WriteCells: (a) => ({ verb: "Wrote", object: fileArg(a) ?? "a spreadsheet" }),
  EditSpreadsheet: (a) => ({ verb: "Changed", object: fileArg(a) ?? "a spreadsheet" }),
  WritePresentation: (a) => ({ verb: "Wrote", object: fileArg(a) ?? "a presentation" }),
  Write: (a) => ({ verb: "Wrote", object: fileArg(a) ?? "a file" }),
  Edit: (a) => ({ verb: "Edited", object: fileArg(a) ?? "a file" }),
  MultiEdit: (a) => ({ verb: "Edited", object: fileArg(a) ?? "a file" }),
  ReadDocument: (a) => ({ verb: "Read", object: fileArg(a) ?? "a document" }),
  ReadPdf: (a) => ({ verb: "Read", object: fileArg(a) ?? "a PDF" }),
  ReadSpreadsheet: (a) => ({ verb: "Read", object: fileArg(a) ?? "a spreadsheet" }),
  ShowSpreadsheetChart: (a) => ({ verb: "Charted", object: fileArg(a) ?? "a spreadsheet" }),
  ReadPresentation: (a) => ({ verb: "Read", object: fileArg(a) ?? "a presentation" }),
  Read: (a) => ({ verb: "Read", object: fileArg(a) ?? "a file" }),
  ViewImage: (a) => ({ verb: "Viewed", object: fileArg(a) ?? "an image" }),
  ViewPage: (a) => ({ verb: "Viewed", object: fileArg(a) ?? "a page" }),
  Glob: (a) => {
    const path = str(a, "path");
    const pattern = str(a, "pattern");
    if (pattern && pattern !== "*") return { verb: "Found files matching", object: pattern };
    return path && path !== "." ? { verb: "Listed", object: basename(path) } : { verb: "Listed files", object: null };
  },
  Grep: (a) => ({ verb: "Searched files", object: str(a, "query") ?? null, glue: ": " }),
  SearchImages: (a) => ({ verb: "Searched images", object: str(a, "query") ?? null, glue: ": " }),
  WebSearch: (a) => ({ verb: "Searched the web", object: str(a, "query") ?? null, glue: ": " }),
  DownloadImage: (a) => ({ verb: "Downloaded", object: fileArg(a) ?? "an image" }),
  SaveConnectorFile: () => ({ verb: "Downloaded", object: "a connector file" }),
  WaitForMcpServers: () => ({ verb: "Waited for connectors to connect", object: null }),
  SetSlideBackground: () => ({ verb: "Set a slide background image", object: null }), AddTextBackdrop: () => ({ verb: "Added a text-legibility overlay", object: null }),
  AddSlideChart: () => ({ verb: "Added a chart", object: null }),
  AddSlideImage: () => ({ verb: "Added an image", object: null }),
  add_xlsx_chart: () => ({ verb: "Added a chart", object: null }),
  AddDocumentChart: () => ({ verb: "Added a chart", object: null }),
  AddDocumentImage: () => ({ verb: "Added an image", object: null }),
  format_xlsx_cells: () => ({ verb: "Formatted cells", object: null }),
  RecalculateSpreadsheet: (a) => ({ verb: "Recalculated", object: fileArg(a) ?? "a spreadsheet" }),
  TaskCreate: (a) => ({ verb: "Added a task", object: str(a, "content") ?? null, glue: ": " }),
  TaskUpdate: () => ({ verb: "Updated a task", object: null }),
  TaskList: () => ({ verb: "Listed tasks", object: null }),
  Remember: () => ({ verb: "Saved a memory", object: null }),
  AskUserQuestion: (a) => ({ verb: "Asked", object: firstQuestion(a) ?? "a question", glue: ": " }),
  InstallPackage: (a) => ({ verb: "Asked to install", object: str(a, "package") ?? "a package" }),
  Agent: (a) => ({
    verb: runsInBackground(a) ? "Started a sub-agent" : "Delegated to a sub-agent",
    object: str(a, "description") ?? null,
    glue: ": ",
  }),
  DelegateToCode: (a) => ({ verb: "Sent to Code", object: str(a, "description") ?? null, glue: ": " }),
  // Named like the other commands; the script and its output are inside.
  run_code_command: (a) => ({ verb: "Ran a command", object: str(a, "description") ?? null, glue: ": " }),
  apply_code_change: (a) => {
    const paths = Array.isArray(a.paths) ? a.paths.filter((p): p is string => typeof p === "string") : [];
    return paths.length > 0 ? { verb: "Changed", object: paths.map(basename).join(", ") } : { verb: "Changed files", object: null };
  },
  FileInfo: (a) => ({ verb: "Checked", object: fileArg(a) ?? "a file" }),
  DeleteFile: (a) => ({ verb: "Deleted", object: fileArg(a) ?? "a file" }),
  WaitUntil: () => ({ verb: "Scheduled a wake-up", object: null }), Wait: () => ({ verb: "Scheduled a wake-up", object: null }),
  wake_on_subagent: () => ({ verb: "Set to resume when the sub-agent finishes", object: null }),
  WaitForEvent: (a) => ({ verb: "Set to resume on", object: str(a, "event_key") ?? "an event" }), SignalEvent: (a) => ({ verb: "Signaled", object: str(a, "event_key") ?? "an event" }),
  CheckAgent: () => ({ verb: "Checked on a sub-agent", object: null }), ListAgents: () => ({ verb: "Listed sub-agents", object: null }),
  EnterPlanMode: () => ({ verb: "Turned plan mode on", object: null }),
  CheckDocument: (a) => ({ verb: "Checked", object: fileArg(a) ?? "a document" }),
  CompareDocuments: (a) => ({ verb: "Compared", object: str(a, "after") ? `${basename(str(a, "before") ?? "")} with ${basename(str(a, "after")!)}` : "two versions" }),
  ReviewWork: () => ({ verb: "Asked a reviewer to check the work", object: null }),
  SendUserFile: (a) => ({ verb: "Sent", object: Array.isArray(a.paths) && a.paths.length === 1 ? basename(String(a.paths[0])) : "the finished files" }),
  PushNotification: (a) => ({ verb: "Sent a notification", object: str(a, "message") ?? null, glue: ": " }),
  Skill: (a) => ({ verb: "Loaded skill", object: str(a, "name") ?? null }),
  DraftWorkflow: () => ({ verb: "Drafted a workflow", object: null }),
  FindConnector: (a) => ({ verb: "Looked for a connector", object: str(a, "need") ?? null, glue: ": " }),
  ReviseWorkflow: () => ({ verb: "Revised a workflow", object: null }), TestWorkflow: () => ({ verb: "Tested a workflow", object: null }),
  Monitor: (a) => ({ verb: "Watching the output of", object: str(a, "task_id") ? `task ${str(a, "task_id")}` : "a background task" }),
  EditScheduledTask: () => ({ verb: "Proposed changes to a task", object: null }),
  ToolSearch: (a) => ({ verb: "Searched tools", object: str(a, "query") ?? null, glue: ": " }),
  WebFetch: (a) => ({ verb: "Read", object: str(a, "url") ?? "a web page" }),
};

const PREFIX_VERBS: [prefix: string, verb: string][] = [
  ["write_", "Wrote"],
  ["read_", "Read"],
  ["search_", "Searched"],
  ["download_", "Downloaded"],
  ["list_", "Listed"],
  ["add_", "Added"],
  ["set_", "Updated"],
  ["delete_", "Deleted"],
  ["remove_", "Removed"],
  ["install_", "Installed"],
  ["uninstall_", "Uninstalled"],
  ["create_", "Created"],
  ["update_", "Updated"],
  ["run_", "Ran"],
];

/** Fallback for a tool not in TOOL_SUMMARIES, MCP connector tools included (their names can't
 * be listed ahead of time): a prefix table of the built-ins' ids, else the bare tool name. */
function summarizeToolNameParts(toolName: string, args: ArgRecord): SummaryParts {
  const id = originalToolId(toolName);
  for (const [prefix, verb] of PREFIX_VERBS) {
    if (id.startsWith(prefix)) {
      const object = fileArg(args) ?? str(args, "query") ?? str(args, "name");
      if (object) return { verb, object };
      const suffix = id.slice(prefix.length).replace(/_/g, " ");
      return { verb: `${verb} ${suffix}`, object: null };
    }
  }
  return { verb: toolName, object: null };
}

/** A call counts as running while a live turn hasn't returned its result;
 * a denied or still-pending approval never ran. */
export function isRunning(item: ToolOrApprovalItem, live: boolean): boolean {
  if (!live || item.result !== undefined || item.isError !== undefined) return false;
  return item.kind === "tool" || item.status === "approved";
}

const FAILED_VIEW = "Couldn’t view";

function failedImageView(item: ToolOrApprovalItem): boolean {
  return isFailure(item) && item.toolName === "ViewImage";
}

function partsFor(item: ToolOrApprovalItem, running = false): SummaryParts {
  const summarized =
    TOOL_SUMMARIES[item.toolName]?.(item.arguments) ?? summarizeToolNameParts(item.toolName, item.arguments);
  const base = running
    ? { ...summarized, verb: presentTense(summarized.verb), running: true, shimmer: true }
    : summarized;
  let parts: SummaryParts =
    item.kind === "approval" && item.status === "pending" ? { ...base, verb: baseForm(base.verb) } : base;
  if (item.kind === "approval" && item.status === "denied") {
    parts = { ...parts, verb: unsuccessfulWrite(parts.verb, "denied") };
  } else if (failedImageView(item)) {
    parts = { ...parts, verb: FAILED_VIEW, failed: true };
  } else if (isFailedTaskChange(item)) {
    parts = { verb: item.toolName === "TaskCreate" ? "Failed to create a task" : "Failed to update a task", object: null, failed: true };
  } else if (isFailure(item)) {
    parts = {
      ...parts,
      verb: COMMAND_TOOL_NAMES.has(item.toolName) ? "Failed to run" : unsuccessfulWrite(parts.verb, "failed"),
      failed: true,
    };
  }
  return parts;
}

/** Structured form -- verb plus an optional emphasized object -- for a
 * caller (ToolCallRow's collapsed label, a ToolRunGroup's header) that
 * wants to render the object as a distinct inline chip rather than plain
 * text. */
export function summarizeItemParts(item: ToolOrApprovalItem, running = false): SummaryParts {
  return partsFor(item, running);
}

/** Flat-string form of summarizeItemParts, for places that just need
 * plain text (a tooltip, a title attribute) with no emphasis to render. */
export function summarizeItem(item: ToolOrApprovalItem): string {
  const { verb, object, glue = " " } = partsFor(item);
  return object ? `${verb}${glue}${object}` : verb;
}

const SUMMARY_CAP = 3;

type Category = "command" | "write" | "edit" | "read" | "view" | "search" | "fetch" | "subagent" | "connector" | "other";

const SUBAGENT_TOOL_NAMES = new Set(["Agent", "ReviewWork", "DelegateToCode"]);
const FETCH_TOOL_NAMES = new Set(["read_web_page", "download_image", "browser_navigate"]);
// The office-document tools that change a file; their reading, listing and checking
// siblings share the _docx/_pptx/_xlsx infix.
const OFFICE_FILE = /_(docx|pptx|xlsx)(_|$)/;
const NOT_AN_EDIT = /^(read|write|list|check|render|extract)_/;
// ViewImage and ViewPage show the model a picture; a run of them reads as one line.
const VIEW_TOOL_IDS = new Set(["look_at_image", "look_at_page"]);

function categoryOf(toolName: string, connectorTools: ReadonlySet<string>): Category {
  if (connectorTools.has(toolName)) return "connector";
  if (COMMAND_TOOL_NAMES.has(toolName) || toolName === "RunScriptInBackground" || toolName === "RunCommandInBackground")
    return "command";
  if (SUBAGENT_TOOL_NAMES.has(toolName)) return "subagent";
  const id = originalToolId(toolName);
  if (FETCH_TOOL_NAMES.has(id)) return "fetch";
  if (VIEW_TOOL_IDS.has(id)) return "view";
  if (id === "web_search" || (id.startsWith("search_") && id !== "search_tools")) return "search";
  if (id.startsWith("write_") || id === "convert_office_file") return "write";
  if (id === "edit_file" || id === "edit_file_batch" || id === "apply_code_change") return "edit";
  if (OFFICE_FILE.test(id) && !NOT_AN_EDIT.test(id)) return "edit";
  if (id === "list_files" || id === "get_file_info" || (id.startsWith("read_") && id !== "read_skill_file")) return "read";
  return "other";
}

/** Past and present verb, and the noun counted, for each category's
 * clause ("Ran 3 commands" / "Running 3 commands"). */
const CATEGORY_WORDS: Record<Exclude<Category, "other">, [past: string, present: string, noun: string]> = {
  command: ["Ran", "Running", "command"],
  write: ["Wrote", "Writing", "file"],
  edit: ["Edited", "Editing", "file"],
  read: ["Read", "Reading", "file"],
  view: ["Viewed", "Viewing", "image"],
  search: ["Searched", "Searching", "time"],
  fetch: ["Fetched", "Fetching", "page"],
  subagent: ["Finished", "Running", "sub-agent task"],
  connector: ["Used", "Using", "tool"],
};
const FILE_CATEGORIES = new Set<Category>(["write", "edit", "read", "view"]);
// How many pictures a "Viewed N images" line names before it counts the rest.
const VIEW_NAMES_SHOWN = 3;

/** "a.png, b.png, c.png, +2 more": the pictures a run of views showed, so the line still says
 * which ones (a bare count hides what the model looked at). */
// The grouped headline keeps useful names but omits opaque thumbnail-like names.
// This is a display heuristic, not an assertion about where a file came from.
function opaqueViewName(name: string): boolean {
  return /^[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}\.png$/i.test(name);
}

function viewedNames(paths: string[]): string {
  const readable = paths.map(basename).filter((name) => !opaqueViewName(name));
  const names = readable.slice(0, VIEW_NAMES_SHOWN);
  const rest = readable.length - names.length;
  return rest > 0 ? `${names.join(", ")}, +${rest} more` : names.join(", ");
}

/** What a run of views counts: images, pages, or files when it mixes both. */
function viewNoun(items: ToolOrApprovalItem[]): string {
  const ids = new Set(items.map((item) => originalToolId(item.toolName)));
  if (ids.size > 1) return "file";
  return ids.has("look_at_page") ? "page" : "image";
}

type ToolActivity = "Running commands" | "Writing" | "Editing" | "Reading" | "Searching" | "Browsing" | "Working";
export type ConversationActivity = ToolActivity | "Thinking";

const ACTIVITY_WORDS: Partial<Record<Category, ToolActivity>> = {
  command: "Running commands",
  write: "Writing",
  edit: "Editing",
  read: "Reading",
  search: "Searching",
  fetch: "Browsing",
};

/** What a call is doing in one or two words, with no object: the simple view's status line. */
export function activityOf(item: ToolOrApprovalItem, connectorTools: ReadonlySet<string> = new Set()): ToolActivity {
  // A deferred tool arrives as use_tool; its own name says what it does.
  const inner = item.toolName === "UseTool" ? item.arguments.name : undefined;
  const toolName = typeof inner === "string" ? inner : item.toolName;
  if (originalToolId(toolName).startsWith("browser_")) return "Browsing";
  return ACTIVITY_WORDS[categoryOf(toolName, connectorTools)] ?? "Working";
}

/** The files a call touched: its path, or the code module's list of them. */
function filePathsArg(args: ArgRecord): string[] {
  const path = str(args, "path") ?? str(args, "file_path");
  if (path) return [path];
  return Array.isArray(args.paths) ? args.paths.filter((p): p is string => typeof p === "string" && p !== "") : [];
}

type SummaryCategory = Category | "failedView";

function categoryClause(category: Exclude<SummaryCategory, "other">, items: ToolOrApprovalItem[], live: boolean): SummaryParts {
  if (items.length === 1) return partsFor(items[0], isRunning(items[0], live));
  if (category === "failedView") {
    const names = viewedNames(items.flatMap(item => filePathsArg(item.arguments)));
    return {
      verb: `${FAILED_VIEW} ${items.length} images`,
      object: names || null,
      ...(names && { glue: ": " }),
      failed: true,
    };
  }
  const [past, present, categoryNoun] = CATEGORY_WORDS[category];
  const noun = category === "view" ? viewNoun(items) : categoryNoun;
  const running = items.some((item) => isRunning(item, live));
  const failedCount = items.filter(isFailure).length;
  // A file category counts files, not calls: five edits to one deck are
  // one edited file. A call without a path counts on its own.
  let count = items.length;
  let onlyFile: string | undefined;
  let named: string | null = null;
  if (FILE_CATEGORIES.has(category)) {
    const keys = items.flatMap((item, index) => {
      const paths = filePathsArg(item.arguments);
      return paths.length > 0 ? paths : [`#${index}`];
    });
    const paths = new Set(keys);
    count = paths.size;
    if (count === 1 && !keys[0].startsWith("#")) onlyFile = basename(keys[0]);
    if (category === "view") {
      if (onlyFile && opaqueViewName(onlyFile)) onlyFile = undefined;
      if (!onlyFile) named = viewedNames([...paths].filter((key) => !key.startsWith("#"))) || null;
    }
  }
  // The count includes every attempted path, even a denied one that never ran.
  const incompleteWrite = category === "write" && (
    failedCount > 0 || items.some((item) => item.kind === "approval" && item.status === "denied")
  );
  const verb = running ? present : incompleteWrite ? "Tried to write" : past;
  const counted = `${verb} ${count} ${count === 1 ? noun : `${noun}s`}`;
  return {
    verb: onlyFile ? verb : counted,
    object: onlyFile ?? named,
    ...(named && { glue: ": " }),
    ...(failedCount > 0 && { failedCount }),
    ...(running && { running: true, shimmer: true }),
  };
}

export interface GroupHeaderParts {
  /** The clauses to show, at most SUMMARY_CAP -- render joined by ", "
   * with each object emphasized, same as a single row's own label. */
  shown: SummaryParts[];
  /** Calls not covered by `shown` ("and 9 more actions"), 0 if none. */
  more: number;
  /** The latest call, while it's still running -- always shown, after the
   * capped clauses, whatever the cap hides. */
  active: SummaryParts | null;
}

/** Structured headline for a ToolRunGroup's collapsed header: one clause
 * per kind of work, in the order each first happened -- "Ran 117 commands
 * (2 failed), wrote 4 files, read 5 files, and 9 more actions". A kind
 * done once keeps the call's own wording ("Wrote `deck.pptx`"). Calls that
 * fit no kind, and kinds past the cap, are counted in `more`; a run made
 * only of such calls is listed call by call instead. The expanded list
 * (ToolRunGroupView) still shows every call. */
export function summarizeGroupParts(
  items: ToolOrApprovalItem[],
  live = false,
  connectorTools: ReadonlySet<string> = new Set(),
): GroupHeaderParts {
  const last = items[items.length - 1];
  const active = last && isRunning(last, live) ? partsFor(last, true) : null;
  if (active) items = items.slice(0, -1);

  const byCategory = new Map<SummaryCategory, ToolOrApprovalItem[]>();
  for (const item of items) {
    // Separate failed attempts before deduplicating paths so a successful retry cannot hide one.
    const category = failedImageView(item) ? "failedView" : categoryOf(item.toolName, connectorTools);
    const bucket = byCategory.get(category);
    if (bucket) bucket.push(item);
    else byCategory.set(category, [item]);
  }
  const others = byCategory.get("other") ?? [];
  byCategory.delete("other");

  if (byCategory.size === 0) {
    const clauses = others.map((item) => partsFor(item, isRunning(item, live)));
    return { shown: clauses.slice(0, SUMMARY_CAP), more: Math.max(clauses.length - SUMMARY_CAP, 0), active };
  }
  const categories = [...byCategory.entries()] as [Exclude<SummaryCategory, "other">, ToolOrApprovalItem[]][];
  const shown = categories.slice(0, SUMMARY_CAP).map(([category, its]) => categoryClause(category, its, live));
  const hidden = categories.slice(SUMMARY_CAP).reduce((sum, [, its]) => sum + its.length, 0);
  return { shown, more: others.length + hidden, active };
}
