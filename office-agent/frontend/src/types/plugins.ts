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
  status?: "pending" | "invalid_pin" | "pin_failed" | "host" | "missing_folder" | "unreadable" | "unverified" | "invalid" | "command" | "no_skills";
  source_path?: string;
  license_file?: string;
  /** Opaque pin for the marketplace selection and the package commit. */
  revision?: string;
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

export interface SkillFilesResponse {
  /** The file tree expects relative POSIX paths even on Windows. */
  files: string[];
}

/** The preview needs the reason a file cannot be shown, even for a non-2xx response. */
export type SkillFileContentResult = { path: string; content: string } | { error: string };
