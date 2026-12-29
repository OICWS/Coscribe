import { useSyncExternalStore } from "react";
import type { InstalledPluginInfo, SkillInfo } from "../../../types/plugins";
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

// Uploads keep their folder identity across edits. Removal clears the mark before the folder can be reused.
export function uploadCreationKey(item: InstalledPluginInfo | SkillInfo) {
  if (item.origin !== "custom" || item.source !== "custom" || item.source_repo || !item.source_id) return null;
  return JSON.stringify(["plugin" in item ? "skill" : "package", item.source_id]);
}

export const connectorCreationKey = (name: string) => JSON.stringify(["connector", name]);
