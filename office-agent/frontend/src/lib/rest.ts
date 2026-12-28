import type {
  ConnectorCheckResult,
  WebhookInfo,
  DesignAsset,
  DesignSystem,
  DesignSystemSummary,
  SecretInfo,
  SecretsResponse,
  LibreOfficeStatus,
  ScriptIsolation,
  Capabilities,
  CapabilityFolders,
  CommandSandbox,
  CommandSandboxMode,
  BrowserLevel,
  Environment,
  EnvironmentFields,
  BrowseDirsResponse,
  ConfigResponse,
  ConfigUpdateResult,
  CreateScheduledTaskPayload,
  ConnectorToolPolicy,
  McpCatalogEntry,
  McpOAuthApps,
  McpServerUpdateResult,
  McpServersResponse,
  McpReconnectResult,
  McpVersionBumpResult,
  MemoryResponse,
  NpmLatestVersionResponse,
  ProviderCatalogEntry,
  ProvidersResponse,
  ModelRow,
  ProviderFormat,
  ScheduledRun,
  ScheduledTask,
  ScheduledTaskDeleteResult,
  ScheduledTaskResult,
  RunNowResult,
  TaskMemoryResult,
  TaskVersion,
  TaskNotesResult,
  ScriptEnvInstallResult,
  ScriptEnvInterpreterInfo,
  OwnPythonDownload,
  ScriptEnvPackage,
  SkillPlugin,
  SkillPluginDetail,
  CodePermissions,
  CodePolicy,
  CodeStatus,
  SkillFileContentResult,
  SkillFilesResponse,
  SkillsResponse,
  ToolsResponse,
  UploadSkillResult,
} from "../types/settings";
import type { ProxySettings, ProxyTestResult, ProxyUpdate } from "../types/proxy";
import type {
  CommandsResponse,
  DoctorCheck,
  BackgroundScriptLog,
  FolderBrief,
  WorkspaceNotes,
  BackgroundScriptTask,
  SubAgentActionResult,
  SubAgentTasksResponse,
  SubAgentTranscriptResponse,
  ThreadDeleteResult,
  ThreadRenameResult,
  ThreadActivity,
  ThreadMetaResult,
  ThreadStatus,
  ThreadsResponse,
  UploadResult,
} from "../types/session";
import type { Autonomy, Workflow } from "../types/workflow";

// Every settings tab does `someGetter().then(setState)` with no .catch --
// a rejected promise there just leaves that tab's state at its initial
// empty array forever, with nothing in the UI to say why (see the
// session-switching bug report: "settings里所有设置消失，看不到skill,
// connector"). Throwing a real Error here (instead of letting a non-JSON
// error body reach `res.json()` and reject with an opaque "Unexpected
// token" SyntaxError) at least makes the eventual unhandled-rejection
// console message point at the actual HTTP failure, not a JSON parse
// artifact -- callers that want a visible in-UI message still need their
// own .catch, this only makes the underlying failure legible.
export async function checkOk(res: Response): Promise<void> {
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new Error(`${res.status} ${res.statusText} from ${res.url}${body ? `: ${body.slice(0, 200)}` : ""}`);
  }
}

async function getJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, { signal });
  await checkOk(res);
  return res.json() as Promise<T>;
}

/** The conversation as Markdown, for sending along with a bug report. */
export async function exportThread(threadId: string): Promise<Blob> {
  const res = await fetch(`/api/threads/${encodeURIComponent(threadId)}/export`);
  await checkOk(res);
  return res.blob();
}

/** A failed turn as its file would hold it (decision 0052): the turn's numbers and the start of
 * its tool errors, never the conversation's words. */
export interface FailedTurn {
  turn: {
    started: string;
    kind?: string;
    model?: string;
    outcome?: string;
    error?: string | null;
    model_calls?: number;
    tools?: Record<string, { calls: number; errors: number }>;
  };
  tool_errors: { tool: string; text: string }[];
}

export async function listFailedTurns(threadId: string): Promise<FailedTurn[]> {
  const body = await getJson<{ turns: FailedTurn[] }>(`/api/threads/${encodeURIComponent(threadId)}/failed-turns`);
  return body.turns;
}

/** The one turn the person chose, with what they wrote about it, as a file to save. */
export async function exportFailedTurn(
  threadId: string,
  choice: { started: string; asked: string; went_wrong: string },
): Promise<Blob> {
  const res = await fetch(`/api/threads/${encodeURIComponent(threadId)}/failed-turns/export`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(choice),
  });
  await checkOk(res);
  return res.blob();
}

async function postJson<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  await checkOk(res);
  return res.json() as Promise<T>;
}

/** For endpoints whose result type already includes `{ error }`: a
 * refusal (400/404/409 with an error body) comes back as that value for the
 * caller to show, instead of a thrown Error nobody catches. */
async function sendForResult<T>(url: string, method: string, body: unknown): Promise<T | { error: string }> {
  const res = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).catch(() => null);
  if (!res) return { error: "Couldn't reach coscribe. Check that it's still running." };
  if (res.ok) return res.json() as Promise<T>;
  const parsed = (await res.json().catch(() => null)) as { error?: string; detail?: unknown } | null;
  // FastAPI's own refusals carry the reason as `detail`.
  return { error: parsed?.error ?? (typeof parsed?.detail === "string" ? parsed.detail : `Request failed (${res.status})`) };
}

/** A copy of the whole conversation as a new one. */
export const forkThread = (threadId: string, title: string) =>
  sendForResult<{ thread_id: string; title: string }>(`/api/threads/${encodeURIComponent(threadId)}/fork`, "POST", { title });

async function del<T>(url: string): Promise<T> {
  const res = await fetch(url, { method: "DELETE" });
  await checkOk(res);
  return res.json() as Promise<T>;
}

async function putJson<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  await checkOk(res);
  return res.json() as Promise<T>;
}

// -- Config (General + Workspace) -------------------------------------

export function getActivity(thread: string, before: number | null, signal: AbortSignal) {
  const params = new URLSearchParams();
  if (thread) params.set("thread_id", thread);
  if (before !== null) params.set("before", String(before));
  return getJson<import("../types/activity").ActivityPage>(`/api/settings/activity?${params}`, signal);
}

export const getConfig = () => getJson<ConfigResponse>("/api/config");

// -- The code module ----------------------------------------------------

export const getCodeStatus = () => getJson<CodeStatus>("/api/code");
export const getCodePermissions = () => getJson<CodePermissions>("/api/code/permissions");
export const setCodePermission = (action: keyof CodePermissions, policy: CodePolicy) =>
  sendForResult<CodePermissions>("/api/code/permissions", "PUT", { [action]: policy });
export const installCode = () => sendForResult<CodeStatus>("/api/code/install", "POST", {});
export const removeCode = () => sendForResult<CodeStatus>("/api/code/install", "DELETE", {});
export const updateConfig = (updates: Record<string, string>) =>
  postJson<ConfigUpdateResult>("/api/config", { updates });
export const browseDirs = (path?: string) =>
  getJson<BrowseDirsResponse>(`/api/browse-dirs${path ? `?path=${encodeURIComponent(path)}` : ""}`);

// -- Memory (Global instructions) ---------------------------------------

export const getMemory = () => getJson<MemoryResponse>("/api/memory");
export const updateMemory = (content: string) =>
  postJson<{ status: string }>("/api/memory", { content });

// -- Tools --------------------------------------------------------------

export const getTools = () => getJson<ToolsResponse>("/api/tools");

// -- Skills ---------------------------------------------------------------

export const getSkills = () => getJson<SkillsResponse>("/api/skills");

export async function uploadSkill(file: File): Promise<UploadSkillResult> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/skills/upload", { method: "POST", body: form });
  return res.json() as Promise<UploadSkillResult>;
}

export const setSkillEnabled = (name: string, enabled: boolean) =>
  sendForResult<{ name: string; enabled: boolean }>(
    `/api/skills/${encodeURIComponent(name)}/enabled`,
    "POST",
    { enabled },
  );

/** With `plugin`, `name` is a plugin's and its whole folder goes. */
export const removeSkill = (name: string, plugin = false) =>
  sendForResult<{ removed: string; skills: string[] }>(
    `/api/skills/${encodeURIComponent(name)}${plugin ? "?plugin=true" : ""}`,
    "DELETE",
    undefined,
  );

/** A skill, or with `plugin` the plugin called `name`, as a .zip that Upload takes back. */
export async function exportSkill(name: string, plugin = false): Promise<{ blob: Blob; name: string }> {
  const res = await fetch(`/api/skills/${encodeURIComponent(name)}/export${plugin ? "?plugin=true" : ""}`);
  if (!res.ok) throw new Error(((await res.json().catch(() => ({}))) as { error?: string }).error ?? `HTTP ${res.status}`);
  const file = /filename\*=UTF-8''([^;]+)/.exec(res.headers.get("content-disposition") ?? "")?.[1];
  return { blob: await res.blob(), name: file ? decodeURIComponent(file) : `${name}.zip` };
}

export const getSkillPlugins = () => getJson<SkillPlugin[]>("/api/skills/plugins");

export const getSkillPlugin = (id: string) =>
  getJson<SkillPluginDetail>(`/api/skills/plugins/${encodeURIComponent(id)}`);

export const addSkillPlugin = (id: string) =>
  sendForResult<{ added: string[] }>(`/api/skills/plugins/${encodeURIComponent(id)}`, "POST", undefined);

/** GET /api/skills/sources -- a GitHub repository with a marketplace.json the person added. */
export interface PluginSourceRow {
  repo: string;
  name: string;
  commit: string;
  updated: string;
  plugins: number;
  /** Plugins its marketplace lists from other repositories, which are not shown. */
  elsewhere: number;
}

export const getPluginSources = () => getJson<PluginSourceRow[]>("/api/skills/sources");

export const addPluginSource = (address: string) => sendForResult<PluginSourceRow>("/api/skills/sources", "POST", { address });

export const removePluginSource = (repo: string) =>
  sendForResult<{ removed: string }>(`/api/skills/sources/${repo.split("/").map(encodeURIComponent).join("/")}`, "DELETE", undefined);

export async function getSkillPluginFile(id: string, path: string): Promise<SkillFileContentResult> {
  const encodedPath = path.split("/").map(encodeURIComponent).join("/");
  const res = await fetch(`/api/skills/plugins/${encodeURIComponent(id)}/files/${encodedPath}`);
  return res.json() as Promise<SkillFileContentResult>;
}

export const getSkillFiles = (name: string) =>
  getJson<SkillFilesResponse>(`/api/skills/${encodeURIComponent(name)}/files`);

/** A missing/too-large/binary/path-traversal-rejected file is a real,
 * expected outcome the preview pane renders inline -- same "read the
 * body regardless of status" pattern uploadSkill above already uses,
 * not `getJson`'s throw-on-non-2xx (that's for failures a tab has no
 * sane in-UI response to, see checkOk's own comment). `path` already
 * contains "/" for a nested file -- encodeURIComponent would escape
 * those slashes into "%2F", which the backend's `{path:path}` route
 * matcher wouldn't split back into its own segments, so only each
 * path *segment* is encoded, joined back with real "/"s. */
export async function getSkillFileContent(name: string, path: string): Promise<SkillFileContentResult> {
  const encodedPath = path.split("/").map(encodeURIComponent).join("/");
  const res = await fetch(`/api/skills/${encodeURIComponent(name)}/files/${encodedPath}`);
  return res.json() as Promise<SkillFileContentResult>;
}

// -- Connectors (MCP) -----------------------------------------------------

export const getMcpCatalog = () => getJson<McpCatalogEntry[]>("/api/mcp/catalog");
export const getMcpServers = () => getJson<McpServersResponse>("/api/mcp/servers");
export const addMcpServer = (
  name: string,
  server:
    | { command: string; args: string[]; env?: Record<string, string> }
    | { server_url: string; headers?: Record<string, string>; auth?: "oauth"; oauth_app?: string },
) => postJson<McpServerUpdateResult>("/api/mcp/servers", { name, ...server });
export const getMcpOAuthApps = () => getJson<McpOAuthApps>("/api/mcp/oauth-apps");
/** The service's own refusal ("has spaces in it") is shown as it is, so the body is read whatever the status. */
export async function saveMcpOAuthApp(
  group: string,
  clientId: string,
  clientSecret: string,
): Promise<{ saved: string } | { error: string }> {
  const res = await fetch(`/api/mcp/oauth-apps/${encodeURIComponent(group)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_id: clientId, client_secret: clientSecret || null }),
  });
  return res.json() as Promise<{ saved: string } | { error: string }>;
}
export const removeMcpOAuthApp = (group: string) => del<{ removed: string }>(`/api/mcp/oauth-apps/${encodeURIComponent(group)}`);
export const exportMcpOAuthApp = (group: string) =>
  getJson<{ apps: Record<string, { client_id: string; client_secret: string | null }> }>(
    `/api/mcp/oauth-apps/${encodeURIComponent(group)}/export`,
  );
export async function importMcpOAuthApps(text: string): Promise<{ imported: string[] } | { error: string }> {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return { error: "That file isn't a Coscribe setup file." };
  }
  const res = await fetch("/api/mcp/oauth-apps/import", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(parsed),
  });
  if (res.status === 422) return { error: "That file isn't a Coscribe setup file." };
  return res.json() as Promise<{ imported: string[] } | { error: string }>;
}
export const removeMcpServer = (name: string) => del<Record<string, never>>(`/api/mcp/servers/${encodeURIComponent(name)}`);
export const getConnectorToolDetail = (name: string, tool: string) =>
  getJson<{ name: string; description: string; input_schema: Record<string, unknown> | null }>(
    `/api/mcp/servers/${encodeURIComponent(name)}/tool?tool=${encodeURIComponent(tool)}`,
  );
export const setConnectorToolPolicies = (name: string, tools: Record<string, ConnectorToolPolicy>) =>
  putJson<{ tools: Record<string, ConnectorToolPolicy> }>(`/api/mcp/servers/${encodeURIComponent(name)}/permissions`, {
    tools,
  });
/** Asks a connector's tool once, as a task that starts on its new items would (decision 0039). */
export const checkConnectorTool = (tool: string, args: Record<string, unknown>, trustUnmarked: boolean) =>
  sendForResult<ConnectorCheckResult>("/api/mcp/check", "POST", { tool, args, trust_unmarked: trustUnmarked });
const webhookPath = (taskId: string) => `/api/scheduled-tasks/${encodeURIComponent(taskId)}/webhook`;
export const getTaskWebhook = (taskId: string) => getJson<WebhookInfo>(webhookPath(taskId));
/** By POST, which needs the launch token, so no other program on the machine can read it. */
export const webhookKey = (taskId: string, fresh: boolean) =>
  postJson<{ key: string }>(`${webhookPath(taskId)}/key`, { new: fresh }).then((answer) => answer.key);
export const waitForWebhookSample = (taskId: string, waiting: boolean) =>
  postJson<WebhookInfo>(`${webhookPath(taskId)}/sample`, { waiting });
export const reconnectMcpServer = (name: string) =>
  postJson<McpReconnectResult>(`/api/mcp/servers/${encodeURIComponent(name)}/reconnect`, {});
export const signInMcpServer = (name: string) =>
  postJson<McpReconnectResult>(`/api/mcp/servers/${encodeURIComponent(name)}/signin`, {});
/** "Not now" on a connector the conversation offered: it is not offered again there. */
export const declineConnectorOffer = (threadId: string, name: string) =>
  postJson<{ declined: boolean }>(
    `/api/threads/${encodeURIComponent(threadId)}/connector-offers/${encodeURIComponent(name)}/decline`,
    {},
  );
export const getNpmLatestVersion = (pkg: string) =>
  getJson<NpmLatestVersionResponse>(`/api/mcp/npm-latest-version?package=${encodeURIComponent(pkg)}`);
export const bumpMcpVersion = (name: string, pkg: string, version: string) =>
  postJson<McpVersionBumpResult>(`/api/mcp/servers/${encodeURIComponent(name)}/bump-version`, {
    package: pkg,
    version,
  });
// -- Providers ------------------------------------------------------------

export const getProvidersCatalog = () => getJson<ProviderCatalogEntry[]>("/api/providers/catalog");
export const getProviders = () => getJson<ProvidersResponse>("/api/providers");
interface ProviderUpdateResult {
  restart_required: boolean;
  rejected: Record<string, string>;
}

interface ProviderModelsResult {
  models: ModelRow[];
  error: string | null;
}

interface ProviderDeleteResult {
  restart_required: boolean;
}

interface ProviderConnection {
  name: string;
  base_url: string;
  api_key: string;
  api_format?: ProviderFormat;
  api_version?: string;
  extra_headers?: { name: string; value: string }[]; // left out: the saved ones
}
export const addProvider = (connection: ProviderConnection, models: string[], defaultModel: string) =>
  postJson<ProviderUpdateResult>("/api/providers", {
    ...connection,
    models,
    default_model: defaultModel,
  });
/** "provider:model" for every model turned on, each provider's default first. */
export const providerModelIds = (providers: ProvidersResponse) =>
  Object.entries(providers).flatMap(([key, info]) => info.models.map((m) => `${key}:${m.id}`));
/** A blank key lists with the key already saved for `name`. */
export const listProviderModels = (connection: ProviderConnection) =>
  postJson<ProviderModelsResult>("/api/providers/models", connection);
export const testProvider = (connection: ProviderConnection, model: string) =>
  postJson<{ error: string | null }>("/api/providers/test", { ...connection, model });
export const removeProvider = (name: string) => del<ProviderDeleteResult>(`/api/providers/${encodeURIComponent(name)}`);

// -- Environment (script-env packages) -------------------------------------

export const getScriptEnvPackages = () => getJson<ScriptEnvPackage[]>("/api/script-env/packages");
export const installScriptEnvPackage = (packageName: string) =>
  postJson<ScriptEnvInstallResult>("/api/script-env/packages", { package: packageName });
export const removeScriptEnvPackage = (packageName: string) =>
  del<ScriptEnvInstallResult>(`/api/script-env/packages/${encodeURIComponent(packageName)}`);

export const getScriptEnvInterpreter = () => getJson<ScriptEnvInterpreterInfo>("/api/script-env/interpreter");
// `path: ""` clears the override server-side, reverting to auto-detection.
export const setScriptEnvInterpreter = (path: string) =>
  postJson<ScriptEnvInstallResult>("/api/script-env/interpreter", { path });
// Only on the person's click: about 30 MB from GitHub, then chosen as the interpreter.
export const downloadOwnPython = () => postJson<OwnPythonDownload>("/api/script-env/own-python", {});

// Mirrors the script-env functions above exactly -- backed by
// run_node_script's node-env directory instead (see tools/exec/node_env.py).
export const getNodeEnvPackages = () => getJson<ScriptEnvPackage[]>("/api/node-env/packages");
export const installNodeEnvPackage = (packageName: string) =>
  postJson<ScriptEnvInstallResult>("/api/node-env/packages", { package: packageName });
export const removeNodeEnvPackage = (packageName: string) =>
  del<ScriptEnvInstallResult>(`/api/node-env/packages/${encodeURIComponent(packageName)}`);

// -- Scheduled Tasks --------------------------------------------------------

export const getScheduledTasks = () => getJson<ScheduledTask[]>("/api/scheduled-tasks");
export const createScheduledTask = (payload: CreateScheduledTaskPayload): Promise<ScheduledTaskResult> =>
  sendForResult<ScheduledTask>("/api/scheduled-tasks", "POST", payload);
export const pauseScheduledTask = (triggerId: string) =>
  postJson<ScheduledTaskResult>(`/api/scheduled-tasks/${encodeURIComponent(triggerId)}/pause`, {});
export const resumeScheduledTask = (triggerId: string) =>
  postJson<ScheduledTaskResult>(`/api/scheduled-tasks/${encodeURIComponent(triggerId)}/resume`, {});
export const deleteScheduledTask = (triggerId: string) =>
  del<ScheduledTaskDeleteResult>(`/api/scheduled-tasks/${encodeURIComponent(triggerId)}`);
/** Changes only these fields; the server keeps the rest as stored, not as
 * this page last loaded them. */
export const patchScheduledTask = (
  triggerId: string,
  changes: Partial<CreateScheduledTaskPayload>,
): Promise<ScheduledTaskResult> =>
  sendForResult<ScheduledTask>(`/api/scheduled-tasks/${encodeURIComponent(triggerId)}`, "PATCH", changes);
export const runScheduledTaskNow = (triggerId: string, inputs?: Record<string, unknown>): Promise<RunNowResult> =>
  sendForResult<{ task: ScheduledTask; run: ScheduledRun }>(
    `/api/scheduled-tasks/${encodeURIComponent(triggerId)}/run`,
    "POST",
    inputs ? { inputs } : {},
  );

async function errorOf(url: string, body: unknown): Promise<string | null> {
  const result = await sendForResult<unknown>(url, "POST", body);
  return result !== null && typeof result === "object" && "error" in result ? String(result.error) : null;
}

const runUrl = (triggerId: string, runId: string, action: string) =>
  `/api/scheduled-tasks/${encodeURIComponent(triggerId)}/runs/${encodeURIComponent(runId)}/${action}`;

/** `values`: an ask step's answers, a pick's as the places of the items picked. */
export const answerWorkflowStep = (
  triggerId: string,
  runId: string,
  approved: boolean,
  note = "",
  values?: Record<string, unknown>,
  pauseId?: string,
) => errorOf(runUrl(triggerId, runId, "answer"), { approved, note, ...(values ? { values } : {}), pause_id: pauseId });

/** No stepId: retry the step the run failed at. */
export const retryWorkflowRun = (triggerId: string, runId: string, stepId?: string) =>
  errorOf(runUrl(triggerId, runId, "retry"), { step_id: stepId ?? null });

/** Stops a workflow run that's going; it's recorded as stopped. */
export const stopWorkflowRun = (triggerId: string, runId: string) => errorOf(runUrl(triggerId, runId, "stop"), {});

/** Opens a new conversation where the assistant looks into a failed run;
 * `model` null is the default model. */
export const investigateWorkflowRun = (triggerId: string, runId: string, model: string | null) =>
  sendForResult<{ thread_id: string }>(runUrl(triggerId, runId, "investigate"), "POST", { model });

export interface WorkflowDraftResult {
  name: string;
  workflow: Workflow;
  notes: string[];
}

/** Can take a minute: a model reads the whole conversation. */
export const draftWorkflowFromThread = (threadId: string, name = "") =>
  sendForResult<WorkflowDraftResult>(`/api/threads/${encodeURIComponent(threadId)}/workflow-draft`, "POST", {
    name,
  });

export interface SideChatMessage {
  role: "user" | "assistant";
  text: string;
}

/** Side chat: the conversation's model answers from the conversation as it is now; the server
 * keeps nothing, so the whole side chat goes each time. */
export const askSideQuestion = (threadId: string, messages: SideChatMessage[]) =>
  sendForResult<{ text: string }>(`/api/threads/${encodeURIComponent(threadId)}/side-chat`, "POST", { messages });

/** Checks a workflow without saving it anywhere; resolves to the
 * normalized workflow or the reason it doesn't hold. */
export const validateWorkflow = (workflow: Workflow) =>
  sendForResult<{ workflow: Workflow }>("/api/workflows/validate", "POST", { workflow });

/** What a workflow will touch, and -- against a saved task -- what it adds. */
export interface WorkflowPermissions {
  folders: string[];
  sites: string[];
  scripts: string[];
  notable: { tool: string; title: string; risk: string }[];
  sites_at_run_time: string[];
  agents: WorkflowAgentPermissions[];
  /** The tasks its steps run, each with what it may use under its own name (decision 0035). */
  tasks?: CalledTaskPermissions[];
}

export interface CalledTaskPermissions {
  task: string;
  name: string;
  folders: string[];
  sites: string[];
}

/** An agent step on the review card (workflows/permissions.py's `_agents`). */
export interface WorkflowAgentPermissions {
  title: string;
  autonomy: Autonomy;
  tools: string[];
  folders: string[];
  sites: string[];
  max_steps: number;
  /** What it's given came from outside, so it may only read. */
  read_only: boolean;
}

export interface PermissionsResult {
  permissions: WorkflowPermissions;
  added: Pick<WorkflowPermissions, "folders" | "sites" | "scripts" | "notable" | "agents" | "tasks"> | null;
}

export const getWorkflowPermissions = (workflow: Workflow, triggerId?: string, againstSaved = false) =>
  sendForResult<PermissionsResult>("/api/workflows/permissions", "POST", {
    workflow,
    trigger_id: triggerId ?? null,
    against_saved: againstSaved,
  });

export const getTaskMemory = (triggerId: string) =>
  getJson<TaskMemoryResult>(`/api/scheduled-tasks/${encodeURIComponent(triggerId)}/memory`);
export const setTaskMemory = (triggerId: string, name: string, value: unknown) =>
  putJson<TaskMemoryResult>(
    `/api/scheduled-tasks/${encodeURIComponent(triggerId)}/memory/${encodeURIComponent(name)}`,
    { value },
  );
export const getTaskVersions = (triggerId: string) =>
  getJson<{ current: number; versions: TaskVersion[] }>(`/api/scheduled-tasks/${encodeURIComponent(triggerId)}/versions`);
export const restoreTaskVersion = (triggerId: string, number: number) =>
  sendForResult<ScheduledTask>(
    `/api/scheduled-tasks/${encodeURIComponent(triggerId)}/versions/${number}/restore`,
    "POST",
    {},
  );
/** The sentence the simple view opens a task with: written by AI for a version, or by "you". */
export interface TaskOverview {
  text: string | null;
  by?: "ai" | "you";
}
/** A POST: the first look at a version has the server write the sentence. */
export const getTaskOverview = (triggerId: string) =>
  postJson<TaskOverview>(`/api/scheduled-tasks/${encodeURIComponent(triggerId)}/overview`, {});
export const setTaskOverview = (triggerId: string, text: string) =>
  putJson<TaskOverview>(`/api/scheduled-tasks/${encodeURIComponent(triggerId)}/overview`, { text });
export const getTaskNotes = (triggerId: string) =>
  getJson<TaskNotesResult>(`/api/scheduled-tasks/${encodeURIComponent(triggerId)}/notes`);
export const saveTaskNotes = (triggerId: string, notes: string) =>
  putJson<TaskNotesResult>(`/api/scheduled-tasks/${encodeURIComponent(triggerId)}/notes`, { notes });

// -- Threads --------------------------------------------------------------

export const getThreads = () => getJson<ThreadsResponse>("/api/threads", AbortSignal.timeout(5000));
/** `revision`: also move the files listed by `getOwnFiles` to the Recycle Bin. */
export const deleteThread = (id: string, revision?: string) =>
  del<ThreadDeleteResult>(`/api/threads/${encodeURIComponent(id)}${revision ? `?files=trash&revision=${encodeURIComponent(revision)}` : ""}`);
/** A file a conversation created or was given that no other conversation touched. */
export interface OwnFile {
  path: string;
  absolute_path: string;
  name: string;
  origin: "created" | "uploaded";
}
export const getOwnFiles = (id: string) =>
  getJson<{ files: OwnFile[]; revision: string }>(`/api/threads/${encodeURIComponent(id)}/own-files`);
export const renameThread = (id: string, title: string) =>
  postJson<ThreadRenameResult>(`/api/threads/${encodeURIComponent(id)}/rename`, { title });

export const getThreadStatuses = () => getJson<{ statuses: Record<string, ThreadStatus> }>("/api/threads/status");
export const getThreadGroups = () => getJson<{ groups: string[] }>("/api/thread-groups");
/** `group`: a name (made if new), or "" to take it out of its group. */
export const setThreadMeta = (id: string, patch: { group?: string; archived?: boolean; closed_outputs?: Record<string, string> }) =>
  sendForResult<ThreadMetaResult>(`/api/threads/${encodeURIComponent(id)}/meta`, "POST", patch);
export const renameThreadGroup = (name: string, newName: string) =>
  sendForResult<{ name: string; groups: string[] }>(
    `/api/thread-groups/${encodeURIComponent(name)}/rename`,
    "POST",
    { name: newName },
  );
export const deleteThreadGroup = (name: string) =>
  del<{ groups: string[] }>(`/api/thread-groups/${encodeURIComponent(name)}`);

// -- Background tasks: sub-agents and scripts --------------------

/** What the conversation did. Its outputs leave out a file that is gone again: a scratch file the run
 * made and removed is no output to show. */
export const getThreadActivity = (threadId: string) =>
  getJson<ThreadActivity>(`/api/threads/${encodeURIComponent(threadId)}/activity`).then((activity) => ({
    ...activity,
    outputs: activity.outputs.filter((file) => file.exists),
  }));

/** Writes the brief of one of the conversation's folders again, from its current file names. */
export const rereadFolderBrief = (threadId: string, path: string) =>
  postJson<FolderBrief>(`/api/threads/${encodeURIComponent(threadId)}/folder-brief`, { path });

/** Accepts the notes and skills a conversation's folder keeps in `.coscribe/`, as they are now. */
export const acceptWorkspaceNotes = (threadId: string, path: string) =>
  postJson<{ workspace: WorkspaceNotes | null }>(`/api/threads/${encodeURIComponent(threadId)}/workspace-notes`, {
    path,
  });

/** Resolves to an error message, or null once the file was handed to the OS.
 * `current` as in `currentFileDownloadUrl`. */
export async function openThreadFile(threadId: string, path: string, reveal: boolean, current = false): Promise<string | null> {
  const res = await fetch(`/api/threads/${encodeURIComponent(threadId)}/files/open`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path, reveal, current }),
  });
  if (res.ok) return null;
  const body = (await res.json().catch(() => null)) as { error?: string } | null;
  return body?.error ?? `Couldn't open ${path} (${res.status})`;
}

export { currentFileDownloadUrl, threadFileDownloadUrl, threadFileUrl } from "./threadFileUrl";

export const getSubAgentTasks = (threadId: string) =>
  getJson<SubAgentTasksResponse>(`/api/threads/${encodeURIComponent(threadId)}/subagents`);
export const getSubAgentTranscript = (taskId: string) =>
  getJson<SubAgentTranscriptResponse>(`/api/subagents/${encodeURIComponent(taskId)}/transcript`);
export const stopSubAgentTask = (taskId: string) =>
  postJson<SubAgentActionResult>(`/api/subagents/${encodeURIComponent(taskId)}/stop`, {});
export const clearFinishedSubAgents = (threadId: string) =>
  del<{ removed: number }>(`/api/threads/${encodeURIComponent(threadId)}/subagents`);

export const getBackgroundScripts = (threadId: string) =>
  getJson<BackgroundScriptTask[]>(`/api/threads/${encodeURIComponent(threadId)}/background-tasks`);
export const getBackgroundScriptLog = (taskId: string) =>
  getJson<BackgroundScriptLog>(`/api/background-tasks/${encodeURIComponent(taskId)}/log`);
export const stopBackgroundScript = (taskId: string) =>
  postJson<BackgroundScriptTask | { error: string }>(
    `/api/background-tasks/${encodeURIComponent(taskId)}/stop`,
    {},
  );
export const clearFinishedBackgroundScripts = (threadId: string) =>
  del<{ removed: number }>(`/api/threads/${encodeURIComponent(threadId)}/background-tasks`);

// -- Slash commands -----------------------------------------------------

export const getCommands = () => getJson<CommandsResponse>("/api/commands");
export const runDoctor = () => postJson<{ checks: DoctorCheck[] }>("/api/doctor", {});

// -- Uploads --------------------------------------------------------------

/** `threadId`: the file lands in that conversation's own folder. */
/** `pasted` names a picture from the clipboard by the date and time instead of its own name. */
export async function uploadFile(file: File, threadId: string, pasted = false): Promise<UploadResult> {
  const form = new FormData();
  form.append("thread_id", threadId);
  form.append("file", file);
  if (pasted) form.append("pasted", "true");
  const res = await fetch("/api/upload", { method: "POST", body: form });
  return res.json() as Promise<UploadResult>;
}

// -- Secrets and session environments -------------------------------------

/** Whether the first start still has to choose a workspace (decision 0048), and the folder offered. */
export const getFirstWorkspace = () => getJson<{ needed: boolean; suggested: string }>("/api/workspace/first");

/** Default works in `folder` from now on; the folder is made if its parent exists. */
export const chooseFirstWorkspace = (folder: string) => sendForResult<{ folder: string }>("/api/workspace/first", "POST", { folder });

export const getSecrets = () => getJson<SecretsResponse>("/api/secrets");

/** The server's own wording for a refusal (a short value, no keychain, a bad host) is shown as it is. */
export const saveSecret = (name: string, body: { value?: string; hosts: string[]; username?: string }) =>
  sendForResult<SecretInfo>(`/api/secrets/${encodeURIComponent(name)}`, "PUT", body);

export const deleteSecret = (name: string) =>
  sendForResult<{ deleted: string }>(`/api/secrets/${encodeURIComponent(name)}`, "DELETE", undefined);

// -- Design systems -------------------------------------------------------

export const getDesignSystems = () => getJson<DesignSystemSummary[]>("/api/design-systems");
export const getDesignSystem = (id: string) => getJson<DesignSystem>(`/api/design-systems/${encodeURIComponent(id)}`);
export const createDesignSystem = (name: string) => sendForResult<DesignSystem>("/api/design-systems", "POST", { name });
export const saveDesignSystem = (system: DesignSystem) =>
  sendForResult<DesignSystem>(`/api/design-systems/${encodeURIComponent(system.id)}`, "PUT", system);
export const deleteDesignSystem = (id: string) =>
  sendForResult<{ status: string }>(`/api/design-systems/${encodeURIComponent(id)}`, "DELETE", undefined);
export const duplicateDesignSystem = (id: string, name: string) =>
  sendForResult<DesignSystem>(`/api/design-systems/${encodeURIComponent(id)}/duplicate`, "POST", { name });

const assetsUrl = (systemId: string) => `/api/design-systems/${encodeURIComponent(systemId)}/assets`;
export const designAssetUrl = (systemId: string, assetId: string) => `${assetsUrl(systemId)}/${encodeURIComponent(assetId)}`;

/** Keeps a picture with the system; answers with the refusal's reason (not a picture, too big). */
export async function addDesignAsset(systemId: string, file: File): Promise<DesignAsset | { error: string }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(assetsUrl(systemId), { method: "POST", body: form }).catch(() => null);
  if (!res) return { error: "Couldn't reach coscribe. Check that it's still running." };
  if (res.ok) return res.json() as Promise<DesignAsset>;
  const parsed = (await res.json().catch(() => null)) as { detail?: unknown } | null;
  return { error: typeof parsed?.detail === "string" ? parsed.detail : `Request failed (${res.status})` };
}
export const updateDesignAsset = (systemId: string, assetId: string, change: Partial<Pick<DesignAsset, "name" | "kind" | "note">>) =>
  sendForResult<DesignAsset>(designAssetUrl(systemId, assetId), "PUT", change);
export const deleteDesignAsset = (systemId: string, assetId: string) => sendForResult<{ status: string }>(designAssetUrl(systemId, assetId), "DELETE", undefined);

/** Named environments: where a conversation works and what it may reach. */
export const getEnvironments = () => getJson<{ environments: Environment[] }>("/api/environments");
export const createEnvironment = (fields: EnvironmentFields) =>
  sendForResult<Environment>("/api/environments", "POST", fields);
export const updateEnvironment = (id: string, fields: Partial<EnvironmentFields>) =>
  sendForResult<Environment & { warning?: string }>(`/api/environments/${encodeURIComponent(id)}`, "PUT", fields);
export const deleteEnvironment = (id: string) =>
  sendForResult<{ moved: number }>(`/api/environments/${encodeURIComponent(id)}`, "DELETE", undefined);
/** The built-in browser's level for a site, kept in the workspace this conversation uses. */
export const setThreadBrowserSite = (threadId: string, site: string, level: BrowserLevel) =>
  sendForResult<{ site: string; environment: string }>(`/api/threads/${encodeURIComponent(threadId)}/browser-site`, "POST", { site, level });
/** A login saved from the Browser panel joins the workspace this conversation uses. */
export const giveThreadSecret = (threadId: string, name: string) => sendForResult<{ secret: string; environment: string }>(`/api/threads/${encodeURIComponent(threadId)}/secret`, "POST", { name });
export const importBrowserSites = (sites: string[]) => sendForResult<{ added: number }>("/api/environments/import-browser-sites", "POST", { sites });

/** Settings › Capabilities: what coscribe may run on this computer. */
export const getCapabilities = () => getJson<Capabilities>("/api/capabilities");
export const setCapability = (name: keyof Capabilities, on: boolean) =>
  putJson<Capabilities>(`/api/capabilities/${name}`, { on });

export const getCapabilityFolders = () => getJson<CapabilityFolders>("/api/capabilities/folders");

export const getCommandSandbox = () => getJson<CommandSandbox>("/api/command-sandbox");
/** "elevated" needs an administrator once, and Windows asks; "unelevated" needs none. */
export const setUpCommandSandbox = (mode: CommandSandboxMode) =>
  postJson<CommandSandbox>("/api/command-sandbox", { mode });
export const removeCommandSandbox = () =>
  sendForResult<CommandSandbox>("/api/command-sandbox", "DELETE", undefined);

export const getLibreOffice = () => getJson<LibreOfficeStatus>("/api/libreoffice");
export const downloadLibreOffice = () => sendForResult<LibreOfficeStatus>("/api/libreoffice", "POST", {});
export const removeLibreOffice = () => sendForResult<LibreOfficeStatus>("/api/libreoffice", "DELETE", {});

export const getProxySettings = () => getJson<ProxySettings>("/api/settings/proxy");
export const saveProxySettings = (update: ProxyUpdate) => sendForResult<ProxySettings>("/api/settings/proxy", "PUT", update);
export const testProxySettings = (update: ProxyUpdate) =>
  sendForResult<ProxyTestResult>("/api/settings/proxy/test", "POST", update);

export const getScriptIsolation = () => getJson<ScriptIsolation>("/api/script-isolation");
export const retestScriptIsolation = () => postJson<ScriptIsolation>("/api/script-isolation/test", {});
