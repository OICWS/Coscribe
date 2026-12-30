import type {
  BuiltinPlugin,
  ConnectorDraft,
  PluginComponent,
  InstalledPluginInfo,
  SkillPlugin,
  SkillPluginDetail,
  SkillFileContentResult,
  SkillFilesResponse,
  SkillsResponse,
  UploadSkillResult,
} from "../types/plugins";
import { getJson, sendForResult } from "./rest";

export const getSkills = () => getJson<SkillsResponse>("/api/skills");

export const getInstalledPlugins = () => getJson<InstalledPluginInfo[]>("/api/skills/packages");

export async function getConnectorDraft(sourceId: string, part: PluginComponent, signal: AbortSignal): Promise<ConnectorDraft> {
  const params = new URLSearchParams({ source_id: sourceId, name: part.name, path: part.path ?? "", kind: part.kind });
  const draft = await getJson<Omit<ConnectorDraft, "name">>(`/api/skills/connector-setup?${params}`, signal);
  return { ...draft, name: part.name };
}

export const getBuiltinPlugins = () => getJson<BuiltinPlugin[]>("/api/skills/builtins");

export async function uploadSkill(file: File): Promise<UploadSkillResult> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/skills/upload", { method: "POST", body: form });
  return res.json() as Promise<UploadSkillResult>;
}

export const setSkillEnabled = (name: string, enabled: boolean, sourceId?: string) =>
  sendForResult<{ name: string; enabled: boolean }>(
    `/api/skills/${encodeURIComponent(name)}/enabled${packageQuery(false, sourceId)}`,
    "POST",
    { enabled },
  );

function packageQuery(plugin: boolean, sourceId?: string) {
  const params = new URLSearchParams();
  if (plugin) params.set("plugin", "true");
  if (sourceId) params.set("source_id", sourceId);
  return params.size ? `?${params}` : "";
}

/** With `plugin`, `name` is a plugin's and its whole folder goes. */
export const removeSkill = (name: string, plugin = false, sourceId?: string) =>
  sendForResult<{ removed: string; skills: string[] }>(
    `/api/skills/${encodeURIComponent(name)}${packageQuery(plugin, sourceId)}`,
    "DELETE",
    undefined,
  );

/** A skill, or with `plugin` the plugin called `name`, as a .zip that Upload takes back. */
export async function exportSkill(name: string, plugin = false, sourceId?: string): Promise<{ blob: Blob; name: string }> {
  const res = await fetch(`/api/skills/${encodeURIComponent(name)}/export${packageQuery(plugin, sourceId)}`);
  if (!res.ok) throw new Error(((await res.json().catch(() => ({}))) as { error?: string }).error ?? `HTTP ${res.status}`);
  const file = /filename\*=UTF-8''([^;]+)/.exec(res.headers.get("content-disposition") ?? "")?.[1];
  return { blob: await res.blob(), name: file ? decodeURIComponent(file) : `${name}.zip` };
}

export const getSkillPlugins = () => getJson<SkillPlugin[]>("/api/skills/plugins");

export const getSkillPlugin = (id: string) =>
  getJson<SkillPluginDetail>(`/api/skills/plugins/${encodeURIComponent(id)}`);

export const resolveSkillPlugin = (id: string) =>
  sendForResult<SkillPluginDetail>(`/api/skills/plugins/${encodeURIComponent(id)}/resolve`, "POST", undefined);

const pinned = (commit?: string) => commit ? `?commit=${encodeURIComponent(commit)}` : "";

export const addSkillPlugin = (id: string, commit?: string) =>
  sendForResult<{ added: string[] }>(`/api/skills/plugins/${encodeURIComponent(id)}${pinned(commit)}`, "POST", undefined);

/** GET /api/skills/sources -- a GitHub repository with a marketplace.json the person added. */
export interface PluginSourceRow {
  repo: string;
  name: string;
  commit: string;
  updated: string;
  plugins: number;
  elsewhere: number;
  unsupported?: { name: string; reason: "external" | "no_skills" | "invalid" | "command" | "unverified"; requirements: string[] }[];
}

export const getPluginSources = () => getJson<PluginSourceRow[]>("/api/skills/sources");

export const addPluginSource = (address: string) => sendForResult<PluginSourceRow>("/api/skills/sources", "POST", { address });

export const removePluginSource = (repo: string) =>
  sendForResult<{ removed: string }>(`/api/skills/sources/${repo.split("/").map(encodeURIComponent).join("/")}`, "DELETE", undefined);

export async function getSkillPluginFile(id: string, path: string, commit?: string): Promise<SkillFileContentResult> {
  const encodedPath = path.split("/").map(encodeURIComponent).join("/");
  const res = await fetch(`/api/skills/plugins/${encodeURIComponent(id)}/files/${encodedPath}${pinned(commit)}`);
  return res.json() as Promise<SkillFileContentResult>;
}

export const getSkillFiles = (name: string, sourceId?: string, plugin = false) =>
  getJson<SkillFilesResponse>(`/api/skills/${encodeURIComponent(name)}/files${packageQuery(plugin, sourceId)}`);

/** A missing/too-large/binary/path-traversal-rejected file is a real,
 * expected outcome the preview pane renders inline -- same "read the
 * body regardless of status" pattern uploadSkill above already uses,
 * not `getJson`'s throw-on-non-2xx (that's for failures a tab has no
 * sane in-UI response to, see checkOk's own comment). `path` already
 * contains "/" for a nested file -- encodeURIComponent would escape
 * those slashes into "%2F", which the backend's `{path:path}` route
 * matcher wouldn't split back into its own segments, so only each
 * path *segment* is encoded, joined back with real "/"s. */
export async function getSkillFileContent(name: string, path: string, sourceId?: string, plugin = false): Promise<SkillFileContentResult> {
  const encodedPath = path.split("/").map(encodeURIComponent).join("/");
  const res = await fetch(`/api/skills/${encodeURIComponent(name)}/files/${encodedPath}${packageQuery(plugin, sourceId)}`);
  return res.json() as Promise<SkillFileContentResult>;
}
