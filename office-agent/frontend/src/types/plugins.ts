export interface BuiltinPlugin {
  id: "browser";
  tools: string[];
}

export interface SkillInfo {
  origin?: "builtin" | "official" | "custom" | "local";
  source_id?: string;
  source_repo?: string;
  conflict?: boolean;
  identity?: string;
  package_id?: string;
  name: string;
  description: string;
  /** builtin: ships with coscribe; anthropic: added from Discover; custom: yours. */
  source: "builtin" | "anthropic" | "github" | "custom";
  enabled: boolean;
  /** When its SKILL.md last changed, ISO 8601. */
  updated: string;
  /** Its plugin, if any: then it is removed only with the whole plugin. */
  plugin: string | null;
  plugin_info: InstalledPluginInfo | null;
}

export interface ConnectorDraft {
  name: string;
  server_url?: string;
  command?: string;
  args?: string[];
}

export interface PluginComponent {
  catalog?: string;
  setup?: boolean;
  server?: string;
  path?: string;
  model?: string;
  kind: "mcp" | "connector" | "hook" | "command" | "agent" | "skill";
  name: string;
  description: string;
}

export interface InstalledPluginInfo {
  origin?: SkillInfo["origin"];
  source_repo?: string;
  updated?: string;
  source?: SkillInfo["source"];
  components?: PluginComponent[];
  name: string;
  description: string;
  version: string;
  author: string;
  tools: string[];
  unused: string[];
  source_id?: string;
  license?: string;
  requirements?: string[];
}

export interface SkillPlugin {
  installed?: boolean;
  update_available?: boolean;
  components?: PluginComponent[];
  requirements?: string[];
  commit?: string;
  id: string;
  title: string;
  author: string;
  repo: string;
  version: string;
  description: string;
  license: string;
  /** ISO date of the pinned commit. */
  updated: string;
  skills: string[];
  /** How many of `skills` are already added. */
  added: number;
  /** The repository of a source the person added; null for Discover's own catalog. */
  source: string | null;
}

export interface SkillPluginDetail extends SkillPlugin { files: string[]; skill_details: { name: string; description: string; path?: string }[] }

export type SkillsResponse = SkillInfo[];

export type UploadSkillResult = Pick<SkillInfo, "name" | "description"> | { error: string };

/** GET /api/skills/{name}/files -- flat, relative posix paths under that
 * skill's own real directory (a skill is a folder: SKILL.md plus
 * whatever reference docs/scripts it needs). The frontend folds this
 * into a tree client-side, see buildFileTree. */
export interface SkillFilesResponse {
  files: string[];
}

/** GET /api/skills/{name}/files/{path} -- one file's raw text content
 * for the Skills tab's own preview pane. `error` covers every rejection
 * shape that endpoint can return (missing file, path traversal, binary
 * content, too large) -- one discriminated field, not a different HTTP
 * status per case the frontend has to branch on separately. */
export type SkillFileContentResult = { path: string; content: string } | { error: string };
