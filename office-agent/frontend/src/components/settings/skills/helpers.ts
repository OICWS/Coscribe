import { sk } from "../../../lib/skillsCopy";
import { formatDate } from "../../../lib/i18n";
import type { InstalledPluginInfo, SkillInfo, SkillPlugin } from "../../../types/plugins";

export function isInstalled(plugin: SkillPlugin) {
  return plugin.installed ?? (plugin.skills.length > 0 && plugin.added === plugin.skills.length);
}

// Plain text worth showing in the file viewer; anything else (HTML, fonts,
// images) is listed but not opened.
export const PREVIEWABLE = new Set(["md", "txt", "py", "json", "yaml", "yml", "toml", "csv", "js", "ts", "sh", "ini", "cfg"]);

export function extension(path: string): string {
  const name = path.split("/").pop() ?? "";
  return name.includes(".") ? name.split(".").pop()!.toLowerCase() : "";
}

export function shortDate(iso: string): string {
  // A calendar date from the catalog must stay on the same day west of UTC.
  const date = new Date(/^\d{4}-\d{2}-\d{2}$/.test(iso) ? iso + "T00:00:00" : iso);
  const sameYear = date.getFullYear() === new Date().getFullYear();
  return formatDate(date, { month: "short", day: "numeric", ...(sameYear ? {} : { year: "numeric" }) });
}

export function tabClass(active: boolean): string {
  return `-mb-px border-b-2 px-4 py-2.5 text-[15px] ${
    active ? "border-[var(--fg)] text-[var(--fg)]" : "border-transparent text-[var(--muted)] hover:text-[var(--fg)]"
  }`;
}

export function matches(query: string, ...texts: string[]): boolean {
  const q = query.trim().toLowerCase();
  return !q || texts.some((t) => t.toLowerCase().includes(q));
}

export interface FileTreeNode {
  dirs: Map<string, FileTreeNode>;
  files: string[];
}

export function buildFileTree(paths: string[]): FileTreeNode {
  const root: FileTreeNode = { dirs: new Map(), files: [] };
  for (const path of paths) {
    const parts = path.split("/");
    let node = root;
    for (const part of parts.slice(0, -1)) {
      let child = node.dirs.get(part);
      if (!child) {
        child = { dirs: new Map(), files: [] };
        node.dirs.set(part, child);
      }
      node = child;
    }
    node.files.push(parts[parts.length - 1]);
  }
  return root;
}

/** SKILL.md's YAML header is metadata, shown in the header, not the page. */
export function withoutFrontmatter(text: string): string {
  return text.replace(/^---\r?\n[\s\S]*?\r?\n---(?:\r?\n|$)/, "");
}

/** One row of Your plugins: a skill on its own, or a plugin standing for all its skills. */
export type ListEntry =
  | { kind: "skill"; skill: SkillInfo }
  | { kind: "plugin"; info: InstalledPluginInfo; skills: SkillInfo[]; source: SkillInfo["source"]; enabled: boolean; updated: string };

function pluginKey(info: InstalledPluginInfo, source: SkillInfo["source"]) {
  return info.source_id ? JSON.stringify(["package", info.source_id]) : JSON.stringify([source, info.name]);
}

export function skillKey(skill: SkillInfo) {
  return JSON.stringify([skill.source, skill.source_id, skill.identity ?? skill.name]);
}

export function entryKey(entry: ListEntry) {
  return entry.kind === "plugin" ? pluginKey(entry.info, entry.source) : skillKey(entry.skill);
}

export function listEntries(skills: SkillInfo[], packages: InstalledPluginInfo[] = []): ListEntry[] {
  const entries: ListEntry[] = [];
  const plugins = new Map<string, Extract<ListEntry, { kind: "plugin" }>>();
  for (const skill of skills) {
    if (!skill.plugin_info) {
      entries.push({ kind: "skill", skill });
      continue;
    }
    const info = { ...skill.plugin_info, source_id: skill.package_id ?? skill.plugin_info.source_id };
    const key = pluginKey(info, skill.source);
    let entry = plugins.get(key);
    if (!entry) {
      entry = { kind: "plugin", info, skills: [], source: skill.source, enabled: false, updated: skill.updated };
      plugins.set(key, entry);
      entries.push(entry);
    }
    entry.skills.push(skill);
    // On while any of its skills is; the newest skill dates it.
    entry.enabled ||= skill.enabled;
    if (skill.updated > entry.updated) entry.updated = skill.updated;
  }
  for (const info of packages) {
    const source = info.source ?? (info.origin === "builtin" ? "builtin" : info.source_repo ? "github" : "custom");
    const key = pluginKey(info, source);
    const existing = plugins.get(key);
    if (existing) {
      existing.info = info;
      continue;
    }
    entries.push({ kind: "plugin", info, skills: [], source, enabled: false, updated: info.updated ?? "" });
  }
  return entries;
}

export function entryMatches(query: string, entry: ListEntry): boolean {
  const skills = entry.kind === "skill" ? [entry.skill] : entry.skills;
  return skills.some((s) => matches(query, s.name, s.description, s.source_id ?? "", s.source_repo ?? "")) ||
    (entry.kind === "plugin" && matches(query, entry.info.name, entry.info.description, entry.info.author,
      entry.info.source_id ?? "", entry.info.source_repo ?? "", ...(entry.info.components ?? []).map((item) => item.name)));
}

export type PluginFilter = "all" | "connectors" | "skills";

export function inFilter(entry: ListEntry, filter: PluginFilter) {
  if (filter === "all") return true;
  if (entry.kind === "skill") return filter === "skills";
  if (filter === "skills") return entry.skills.length > 0;
  return hasConnector(entry.info);
}

export function hasConnector(info: Pick<InstalledPluginInfo, "components" | "requirements">) {
  return info.components?.some((item) => item.kind === "mcp" || item.kind === "connector") ||
    info.requirements?.some((item) => item === "mcp" || item === "app" || item === "connectors");
}

export function canToggle(entry: ListEntry) {
  return entry.kind === "skill" || entry.skills.length > 0;
}

export function skillTitle(skill: SkillInfo) {
  return skill.conflict && skill.identity ? skill.identity : skill.name;
}

export function isBuiltin(entry: ListEntry) {
  return entry.kind === "skill" ? entry.skill.source === "builtin" : entry.source === "builtin" || entry.info.origin === "builtin";
}

export function originLabel(skill: SkillInfo | InstalledPluginInfo) {
  if (skill.origin) return sk(`origin_${skill.origin}`);
  return sk(skill.source === "builtin" ? "origin_builtin" : skill.source === "anthropic" ? "origin_official" : "origin_custom");
}

export function skillSource(skill: SkillInfo | InstalledPluginInfo) {
  return [originLabel(skill), skill.source_repo || skill.source_id?.replace(/^user\/\/\//, "")].filter(Boolean).join(" · ");
}
