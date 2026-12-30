import { readFileSync, renameSync, writeFileSync } from "node:fs";

// Only presentation choices belong here. In particular, permission modes, grants,
// tokens and arbitrary browser storage are not part of this store.
const KEYS = new Set([
  "coscribe.pinnedArtifacts",
  "coscribe.artifactsLayout",
  "coscribe.toolbar.pinned",
  "coscribe.panelLayout",
  "coscribe.collapsedGroups",
  "coscribe.taskPanel.collapsed",
  "coscribe.taskDetailsOpen",
  "coscribe.files.tree",
  "coscribe.files.wrap",
  "coscribe.doc.look",
  "coscribe.scheduledSort",
  "coscribe.taskView",
  "coscribe.createdPlugins",
  "coscribe.recentModels",
  "coscribe.deleteChatFiles",
  "coscribe.closedDraftBars",
  "coscribe-getting-started-hidden",
  "coscribe-tour-done",
  "coscribe.updateNotifiedVersions"
]);
const MAX_VALUE = 128 * 1024;
const PINS = "coscribe.pinnedArtifacts";

export class UiPreferences {
  private values = new Map<string, string>();
  private readonly path: string;
  constructor(path: string) {
    this.path = path;
    try {
      const raw: unknown = JSON.parse(readFileSync(path, "utf8"));
      if (raw && typeof raw === "object" && !Array.isArray(raw)) {
        for (const [key, value] of Object.entries(raw)) {
          if (KEYS.has(key) && typeof value === "string" && value.length <= MAX_VALUE) this.values.set(key, value);
        }
      }
    } catch {
      // No usable preferences: start at the current defaults.
    }
  }

  read(key: unknown): string | null | undefined {
    if (typeof key !== "string" || !KEYS.has(key)) return undefined;
    return this.values.get(key) ?? null;
  }

  write(key: unknown, value: unknown): boolean {
    if (typeof key !== "string" || !KEYS.has(key) || typeof value !== "string" || value.length > MAX_VALUE) return false;
    this.values.set(key, value);
    try {
      writeFileSync(this.path + ".tmp", JSON.stringify(Object.fromEntries(this.values)), "utf8");
      renameSync(this.path + ".tmp", this.path);
    } catch {
      // A preference must not prevent the app from opening or using the current choice.
    }
    return true;
  }

  setPin(id: unknown, pinned: unknown): string | undefined {
    if (typeof id !== "string" || id.length > 4096 || typeof pinned !== "boolean") return undefined;
    let pins = new Set<string>();
    try {
      const raw: unknown = JSON.parse(this.read(PINS) ?? "[]");
      if (Array.isArray(raw)) pins = new Set(raw.filter((item): item is string => typeof item === "string"));
    } catch { /* use current defaults */ }
    if (pinned) pins.add(id); else pins.delete(id);
    const value = JSON.stringify([...pins]);
    return this.write(PINS, value) ? value : undefined;
  }
}
