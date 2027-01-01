import { chat } from "./chatCopy";
import type { LogItem } from "../state/reducer";
import { isAnswerCall, isAskCall, type AskCardEntry } from "./questionCards";
import type { BrowserViewport } from "../types/settings";
import type { Workflow } from "../types/workflow";
import type { BackgroundRun } from "./backgroundTasks";
import { recordOf, startedTaskId, taskCardPlaces, type TaskCardEntry } from "./taskCard";
import { basename, listNames, toolCallTitle } from "./toolCallTitles";
import { originalToolId } from "./toolLabels";
import { baseForm, presentTense, toInfinitive } from "./toolVerbs";

/** A call, with how the script or command it left in the background is doing (`withRuns`). */
export type ToolOrApprovalItem = Extract<LogItem, { kind: "tool" | "approval" }> & { background?: BackgroundRun };
type UserItem = Extract<LogItem, { kind: "user" }>;
type AgentItem = Extract<LogItem, { kind: "agent" }>;

export interface Turn {
  kind: "turn";
  id: string;
  /** From the triggering user message up to the next one, grouped with groupToolRuns. */
  items: LogItem[];
  /** Only a leading run before the first user message lacks a user item. */
  userItem: UserItem | null;
  /** Last reply, if any. The footer uses this for copying and, after streaming, rewinding. */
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
  browser_viewport?: BrowserViewport;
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
  const viewport = recordOf(draft.browser_viewport);
  return {
    kind: "workflow_draft",
    ...(typeof viewport?.width === "number" && typeof viewport.height === "number"
      ? { browser_viewport: { width: viewport.width, height: viewport.height } } : {}),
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

/** A summary as a verb phrase and the thing it names ("Wrote", "deck.pptx"), which the UI draws with
 * more weight. `glue` is the text between them when it isn't a space: ": " before a query, say. */
export interface SummaryParts {
  verb: string;
  object: string | null;
  glue?: string;
  /** The one call this stands for failed: the whole label is red. */
  failed?: boolean;
  /** How many of the calls this stands for failed, as a red "(N failed)" after it. */
  failedCount?: number;
  /** Still running: the verb is in the present tense ("Reading"). */
  running?: boolean;
  /** Still running: the UI animates it. */
  shimmer?: boolean;
}

/** Whether the call itself failed: the server sets it whenever a tool raised an error, for every tool
 * alike. A call still running, and a denied one that never ran, have not failed. */
export function isFailure(item: ToolOrApprovalItem): boolean {
  return item.isError === true;
}

/** The tools that run a command and wait for it; one started in the background is work of its own. */
const COMMAND_TOOL_NAMES = new Set(["RunPython", "RunNode", "run_code_command"]);
export const isCommand = (toolName: string) => COMMAND_TOOL_NAMES.has(toolName);

type Key = Parameters<typeof chat>[0];

/** How a script or command that ran ended badly: its tool answers without an error either way. */
function commandProblem(item: ToolOrApprovalItem): "commandTimedOut" | "commandError" | null {
  if (!isCommand(item.toolName)) return null;
  const ended = recordOf(item.result);
  if (ended?.timed_out === true) return "commandTimedOut";
  return typeof ended?.exit_code === "number" && ended.exit_code !== 0 ? "commandError" : null;
}

/** `items`, those that left a script or command in the background carrying how it is doing now. */
export function withRuns(items: ToolOrApprovalItem[], runs: Readonly<Record<string, BackgroundRun>>): ToolOrApprovalItem[] {
  return items.map((item) => {
    const background = runs[startedTaskId(item) ?? ""];
    return background ? { ...item, background } : item;
  });
}

const FAILED_RUNS = new Set<BackgroundRun["status"]>(["failed", "timed_out"]);

/** The words for a task the call left in the background. Its record can be cleared, and then all
 * that is known of a script is that it was moved there. */
function backgroundWords(item: ToolOrApprovalItem): Pick<SummaryParts, "verb" | "failed"> | null {
  const run = item.background;
  if (!run) return isCommand(item.toolName) && startedTaskId(item) ? { verb: chat("bg_moved") } : null;
  const state = chat(`bg_${run.status}`);
  return { verb: run.unread ? chat("bgUnread", { state }) : state, ...(FAILED_RUNS.has(run.status) && { failed: true }) };
}

/** A call counts as running while a live turn hasn't returned its result;
 * a denied or still-pending approval never ran. */
export function isRunning(item: ToolOrApprovalItem, live: boolean): boolean {
  return live && awaitingResult(item);
}

function awaitingResult(item: ToolOrApprovalItem): boolean {
  return item.result === undefined && item.isError === undefined && (item.kind === "tool" || item.status === "approved");
}

// Stop can end a turn without a tool_result. On replay runtime_lg/tool_calls.py fills
// that gap with ORPHANED_TOOL_CALL_NOTE, marked as an ordinary non-error result.
function unknownOutcome(item: ToolOrApprovalItem, live: boolean): boolean {
  if (awaitingResult(item)) return !live;
  return item.kind === "tool" && item.startedAt === undefined && item.isError === false
    && item.result === "Stopped before this tool finished -- it produced no result.";
}

const isRefused = (item: ToolOrApprovalItem) => item.kind === "approval" && item.status === "denied";

function failedImageView(item: ToolOrApprovalItem): boolean {
  return isFailure(item) && item.toolName === "ViewImage";
}

function partsFor(item: ToolOrApprovalItem, running = false): SummaryParts {
  const title = toolCallTitle(item.toolName, item.arguments);
  if (running) return { ...title, verb: chat("ongoing", { verb: presentTense(title.verb) }), running: true, shimmer: true };
  if (isRefused(item)) return { ...title, verb: chat("refused", { verb: toInfinitive(title.verb) }) };
  if (failedImageView(item)) return { ...title, verb: chat("viewError"), failed: true };
  if (isFailure(item)) {
    // Chinese puts a space between a connector's Latin name and the word after it.
    const verb = chat("failedAction", { verb: toInfinitive(title.verb) }).replace(/(\w)失败$/, "$1 失败");
    return { ...title, verb, failed: true };
  }
  const left = backgroundWords(item);
  if (left) return { ...title, ...left };
  const problem = commandProblem(item);
  if (problem) return { ...title, verb: chat(problem), failed: true };
  if (item.kind === "approval" && item.status === "pending") return { ...title, verb: baseForm(title.verb) };
  if (unknownOutcome(item, running)) return { ...title, verb: chat("unknownOutcome", { verb: baseForm(title.verb) }) };
  return { ...title, verb: chat("completedAction", { verb: title.verb }) };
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
  if (isCommand(toolName) || toolName === "RunScriptInBackground" || toolName === "RunCommandInBackground")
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
const CATEGORY_WORDS: Record<Exclude<Category, "other">, [past: Key, present: Key, noun: Key]> = {
  command: ["actionRan", "actionRunning", "unitsCommand"],
  write: ["actionWrote", "actionWriting", "unitsFile"],
  edit: ["actionEdited", "actionEditing", "unitsFile"],
  read: ["actionRead", "actionReading", "unitsFile"],
  view: ["actionViewed", "actionViewing", "unitsImage"],
  search: ["actionSearched", "actionSearching", "unitsTime"],
  fetch: ["actionFetched", "actionFetching", "unitsPage"],
  subagent: ["actionFinished", "actionRunning", "unitsSubAgentTask"],
  connector: ["actionUsed", "actionUsing", "unitsTool"],
};
const FILE_CATEGORIES = new Set<Category>(["write", "edit", "read", "view"]);
// The grouped headline keeps useful names but omits opaque thumbnail-like names.
// This is a display heuristic, not an assertion about where a file came from.
function opaqueViewName(name: string): boolean {
  return /^[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}\.png$/i.test(name);
}

function viewedNames(paths: string[]): string {
  return listNames(paths.map(basename).filter((name) => !opaqueViewName(name)));
}

/** What a run of views counts: images, pages, or files when it mixes both. */
function viewNoun(items: ToolOrApprovalItem[]): Key {
  const ids = new Set(items.map((item) => originalToolId(item.toolName)));
  if (ids.size > 1) return "unitsFile";
  return ids.has("look_at_page") ? "unitsPage" : "unitsImage";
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

type SummaryCategory = Category | "unknown" | "failedView" | "refused" | "background";

function backgroundClause(items: ToolOrApprovalItem[]): SummaryParts {
  const runs = items.flatMap((item) => item.background ?? []);
  const running = runs.filter((run) => run.status === "running").length;
  const failedCount = runs.filter((run) => FAILED_RUNS.has(run.status)).length;
  const state = chat(running > 0 ? "bgCountRunning" : "bgCount", { count: runs.length, running });
  const unread = running === 0 && runs.some((run) => run.unread);
  return { verb: unread ? chat("bgUnread", { state }) : state, object: null, ...(failedCount > 0 && { failedCount }) };
}

function categoryClause(category: Exclude<SummaryCategory, "other">, items: ToolOrApprovalItem[], live: boolean): SummaryParts {
  if (items.length === 1) return partsFor(items[0], isRunning(items[0], live));
  if (category === "background") return backgroundClause(items);
  if (category === "unknown") return { verb: chat("unknownOutcomes", { count: items.length }), object: null };
  if (category === "refused") return { verb: chat("refusedActions", { count: items.length }), object: null };
  if (category === "failedView") {
    const names = viewedNames(items.flatMap(item => filePathsArg(item.arguments)));
    return {
      verb: chat("imageErrors", { count: items.length }),
      object: names || null,
      ...(names && { glue: chat("verbSeparator") }),
      failed: true,
    };
  }
  const [past, present, categoryNoun] = CATEGORY_WORDS[category];
  const noun = category === "view" ? viewNoun(items) : categoryNoun;
  const running = items.some((item) => isRunning(item, live));
  const failedCount = items.filter((item) => isFailure(item) || commandProblem(item) !== null).length;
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
  const verb = chat(running ? present : category === "write" && failedCount > 0 ? "tryWrite" : past);
  const counted = chat(noun, { count, verb });
  return {
    verb: onlyFile ? verb : counted,
    object: onlyFile ?? named,
    ...(named && { glue: chat("verbSeparator") }),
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
    // An action the person refused never happened, so it is never counted with those that did.
    // Separate failed attempts before deduplicating paths so a successful retry cannot hide one.
    const category = isRefused(item) ? "refused" : item.background ? "background"
      : unknownOutcome(item, live) ? "unknown" : failedImageView(item) ? "failedView" : categoryOf(item.toolName, connectorTools);
    const bucket = byCategory.get(category);
    if (bucket) bucket.push(item);
    else byCategory.set(category, [item]);
  }
  const others = byCategory.get("other") ?? [];
  byCategory.delete("other");

  if (byCategory.size === 0) {
    // Three clicks read "Clicked on the page, and 2 more actions", not the same words three times.
    const clauses = new Map(others.map((item) => partsFor(item, isRunning(item, live))).map((parts) => [JSON.stringify(parts), parts]));
    const shown = [...clauses.values()].slice(0, SUMMARY_CAP);
    return { shown, more: others.length - shown.length, active };
  }
  const categories = [...byCategory.entries()] as [Exclude<SummaryCategory, "other">, ToolOrApprovalItem[]][];
  const shown = categories.slice(0, SUMMARY_CAP).map(([category, its]) => categoryClause(category, its, live));
  const hidden = categories.slice(SUMMARY_CAP).reduce((sum, [, its]) => sum + its.length, 0);
  return { shown, more: others.length + hidden, active };
}
