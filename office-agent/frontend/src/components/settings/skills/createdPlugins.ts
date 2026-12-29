import { useSyncExternalStore } from "react";
import type { InstalledPluginInfo, SkillInfo } from "../../../types/plugins";
import { getSkills } from "../../../lib/pluginRest";
import { readStored, writeStored } from "../../../lib/storage";

// A personal filter, never a source of permissions or a field an imported manifest can set.
const PREFERENCE = "coscribe.createdPlugins";
const listeners = new Set<() => void>();

function readMarks(): Set<string> {
  try {
    const value: unknown = JSON.parse(readStored(PREFERENCE) ?? "[]");
    if (Array.isArray(value)) return new Set(value.filter((v) => typeof v === "string"));
  } catch { /* Ignore a damaged UI preference. */ }
  return new Set();
}

let marks = readMarks();

function subscribe(notify: () => void) {
  listeners.add(notify);
  return () => { listeners.delete(notify); };
}

export function useCreatedPlugins() {
  return useSyncExternalStore(subscribe, () => marks);
}

export function markCreated(key: string, created: boolean) {
  if (marks.has(key) === created) return;
  marks = new Set(marks);
  if (created) marks.add(key);
  else marks.delete(key);
  writeStored(PREFERENCE, JSON.stringify([...marks]));
  listeners.forEach((notify) => notify());
}

export function localCreationKey(item: InstalledPluginInfo | SkillInfo) {
  if (item.source !== "custom" || !item.source_id || item.source_repo || item.origin === "builtin") return null;
  // An upload can occupy a removed skill's folder. Don't let it inherit the mark.
  return JSON.stringify(["plugin" in item ? "skill" : "package", item.origin, item.source_id, item.updated]);
}

export const connectorCreationKey = (name: string) => JSON.stringify(["connector", name]);

export async function rememberSavedSkill(name: string, slug: string) {
  // The confirmed skill_saved event has the folder slug, but no revision.
  try {
    const skills = await getSkills();
    const match = skills.find((skill) => !skill.plugin && skill.origin === "local" &&
      skill.name === name && skill.source_id === `user///${slug}`);
    const key = match && localCreationKey(match);
    if (key) markCreated(key, true);
  } catch { /* Mark as mine remains available if the list could not be refreshed. */ }
}
