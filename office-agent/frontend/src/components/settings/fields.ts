export const DEFAULT_MODEL_KEY = "COSCRIBE_DEFAULT_MODEL";
export const USER_NAME_KEY = "COSCRIBE_USER_NAME";

export const CODE_MODEL_KEY = "COSCRIBE_CODE_MODEL";
export const CODE_MODULE_ENABLED_KEY = "COSCRIBE_CODE_MODULE_ENABLED";

/** Absent means on; only "false" turns it off. */
export const PROMPT_SUGGESTIONS_KEY = "COSCRIBE_PROMPT_SUGGESTIONS";

/** Absent means on; only "false" turns it off. */
export const BACKGROUND_AGENTS_KEY = "COSCRIBE_BACKGROUND_AGENTS";

/** Days of silence before a conversation is archived; absent or blank means never. */
export const ARCHIVE_INACTIVE_DAYS_KEY = "COSCRIBE_ARCHIVE_INACTIVE_DAYS";
export const ARCHIVE_INACTIVE_OPTIONS = [
  { value: "", label: "Never" },
  { value: "7", label: "After 7 days" },
  { value: "30", label: "After 30 days" },
  { value: "90", label: "After 90 days" },
] as const;

/** Desktop-shell-only, like NOTIFICATIONS_KEY; absent means on. */
export const FLASH_ON_ATTENTION_KEY = "COSCRIBE_FLASH_ON_ATTENTION";
export const KEEP_AWAKE_KEY = "COSCRIBE_KEEP_AWAKE";
export const KEEP_AWAKE_ON_BATTERY_KEY = "COSCRIBE_KEEP_AWAKE_ON_BATTERY";

export const PERMISSION_MODE_KEY = "COSCRIBE_DEFAULT_PERMISSION_MODE";
/** Absent means off: Bypass mode stays off the mode pill until the person turns this on. */
export const ALLOW_BYPASS_KEY = "COSCRIBE_ALLOW_BYPASS_MODE";
export const PERMISSION_MODES = [
  { value: "manual", label: "Manual" },
  { value: "accept-edits", label: "Accept edits" },
  { value: "plan", label: "Plan" },
  { value: "auto", label: "Auto" },
] as const;

/** Only "false" disables the desktop tray on close. */
export const BACKGROUND_ON_CLOSE_KEY = "COSCRIBE_BACKGROUND_ON_CLOSE";

/** Desktop-shell-only, like BACKGROUND_ON_CLOSE_KEY: which finished task
 * runs get a notification. */
export const NOTIFICATIONS_KEY = "COSCRIBE_NOTIFICATIONS";
export const NOTIFICATION_LEVELS = [
  { value: "all", label: "All" },
  { value: "problems", label: "Problems only" },
  { value: "off", label: "Off" },
] as const;

const READABLE_DIRS_KEY = "COSCRIBE_EXTRA_READABLE_DIRS";
const WRITABLE_DIRS_KEY = "COSCRIBE_EXTRA_WRITABLE_DIRS";
const DELETABLE_DIRS_KEY = "COSCRIBE_EXTRA_DELETABLE_DIRS";

export type DirPermission = "read" | "read-write" | "read-write-delete";

export const DIR_PERMISSION_OPTIONS = [
  { value: "read", label: "Read only" },
  { value: "read-write", label: "Read and write" },
  { value: "read-write-delete", label: "Read, write and delete" },
] as const;


/** The .env key each permission is stored under. */
const DIR_KEYS: Record<DirPermission, string> = {
  read: READABLE_DIRS_KEY,
  "read-write": WRITABLE_DIRS_KEY,
  "read-write-delete": DELETABLE_DIRS_KEY,
};

/** A window event: something other than Settings changed Allowed folders on the server. */
export const ALLOWED_FOLDERS_CHANGED = "coscribe:allowed-folders-changed";

export interface DirEntry {
  path: string;
  permission: DirPermission;
}

type DirsConfig = Partial<Record<string, string | null>>;

function parseDirsList(value: string | null | undefined): string[] {
  return (value ?? "")
    .split(",")
    .map((entry) => entry.trim())
    .filter((entry) => entry.length > 0);
}

/** The widest permission wins when a path is listed under several keys. */
export function buildDirEntries(config: DirsConfig): DirEntry[] {
  const entries = new Map<string, DirPermission>();
  for (const permission of Object.keys(DIR_KEYS) as DirPermission[]) {
    for (const path of parseDirsList(config[DIR_KEYS[permission]])) entries.set(path, permission);
  }
  return [...entries.entries()].map(([path, permission]) => ({ path, permission }));
}

/** The .env values that differ from `config`. Comma+space join must match
 * buildDirEntries' parse format or every settings-open shows a spurious diff. */
export function changedDirs(entries: DirEntry[], config: DirsConfig): Record<string, string> {
  const changed: Record<string, string> = {};
  for (const permission of Object.keys(DIR_KEYS) as DirPermission[]) {
    const key = DIR_KEYS[permission];
    // A deletable folder is listed as writable too: the server writes wherever it lists one.
    const value = entries
      .filter((e) => e.permission === permission || (permission === "read-write" && e.permission === "read-write-delete"))
      .map((e) => e.path)
      .join(", ");
    if (value !== (config[key] ?? "")) changed[key] = value;
  }
  return changed;
}
