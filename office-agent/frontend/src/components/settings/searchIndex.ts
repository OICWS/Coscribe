import { t, type MessageKey } from "../../lib/i18n";
import { isDesktop } from "../../lib/desktop";
import type { SettingsCategory } from "./SettingsModal";

interface SettingEntry {
  category: SettingsCategory;
  label: MessageKey;
  keywords?: MessageKey;
  desktopOnly?: boolean;
}

// Tabs mount only while open, so their rows can't be read from the page: this
// lists them, and a row missing here is simply not searchable.
const SETTING_ENTRIES: SettingEntry[] = [
  { category: "general", label: "appLanguage", keywords: "appLanguageKeywords" },
  { category: "general", label: "theme", keywords: "themeKeywords" },
  { category: "general", label: "panelLayout", keywords: "layoutInfo" },
  { category: "general", label: "interfaceZoom", desktopOnly: true },
  { category: "general", label: "font", keywords: "fontKeywords" },
  { category: "general", label: "motion", keywords: "motionKeywords" },
  { category: "general", label: "view", keywords: "viewKeywords" },
  { category: "general", label: "profileName", keywords: "profileNameKeywords" },
  { category: "general", label: "defaultModel" },
  { category: "general", label: "defaultMode", keywords: "defaultModeKeywords" },
  { category: "general", label: "bypass", keywords: "bypassKeywords" },
  { category: "general", label: "instructions", keywords: "instructionsKeywords" },
  { category: "general", label: "background", keywords: "backgroundKeywords" },
  { category: "general", label: "notifications" },
  { category: "general", label: "appVersion", desktopOnly: true },
  { category: "general", label: "updateCheck", desktopOnly: true },
  // Its address, bypass list, user name and password show only once a manual proxy is chosen, so
  // they are found through this row.
  { category: "general", label: "proxy", keywords: "proxyKeywords" },
  { category: "workspace", label: "workspaces", keywords: "workspacesKeywords" },
  { category: "workspace", label: "allowedFolders", keywords: "allowedFoldersKeywords" },
  { category: "browser", label: "openLinksInBuiltIn" },
  { category: "browser", label: "workspaceSites", keywords: "workspaceSitesKeywords" },
  { category: "browser", label: "browsing", keywords: "browsingKeywords" },
  { category: "browser", label: "logins", keywords: "loginsKeywords" },
  { category: "capabilities", label: "editFiles", keywords: "editFilesKeywords" },
  { category: "capabilities", label: "artifacts", keywords: "artifactsKeywords" },
  { category: "capabilities", label: "scripts", keywords: "scriptsKeywords" },
  { category: "capabilities", label: "commands", keywords: "commandsKeywords" },
  { category: "capabilities", label: "sandbox", keywords: "sandboxKeywords" },
  { category: "capabilities", label: "privateFolders", keywords: "privateFoldersKeywords" },
  { category: "capabilities", label: "codeTasks", keywords: "codeTasksKeywords" },
  { category: "capabilities", label: "codeModel", keywords: "codeModelKeywords" },
  { category: "capabilities", label: "withoutAsking", keywords: "withoutAskingKeywords" },
  { category: "capabilities", label: "python", keywords: "pythonKeywords" },
  { category: "capabilities", label: "packages", keywords: "packagesKeywords" },
  { category: "capabilities", label: "libreOffice", keywords: "libreOfficeKeywords" },
  { category: "capabilities", label: "codex", keywords: "codexKeywords" },
  { category: "general", label: "suggestions", keywords: "suggestionsKeywords" },
  { category: "general", label: "agents", keywords: "agentsKeywords" },
  { category: "general", label: "archive", keywords: "archiveKeywords" },
  { category: "general", label: "attention", keywords: "attentionKeywords" },
  { category: "general", label: "awake", keywords: "awakeKeywords" },
  { category: "general", label: "battery" },
  { category: "general", label: "problemReport", keywords: "problemReportKeywords" },
];

/** Where `query` first occurs in `text`, ignoring case; null when it doesn't. */
export function matchRange(text: string, query: string): [number, number] | null {
  const at = text.toLowerCase().indexOf(query.toLowerCase());
  return at < 0 ? null : [at, at + query.length];
}

export function matchesSetting(key: MessageKey, query: string) {
  return matchRange(t(key), query) || matchRange(t(key, {}, "en"), query);
}

export function findSettings(query: string, limit = 30) {
  const q = query.trim();
  if (!q) return [];
  return SETTING_ENTRIES
    .filter((e) => (!e.desktopOnly || isDesktop()) && (matchesSetting(e.label, q) || (e.keywords && matchesSetting(e.keywords, q))))
    .slice(0, limit)
    .map(({ category, label }) => ({ category, label: t(label) }));
}
