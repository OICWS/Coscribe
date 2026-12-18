import { createContext } from "react";
import { looksOnly } from "./fileMentions";
import { originalToolId } from "./toolLabels";

interface Call {
  toolName: string;
  status?: string;
  arguments: Record<string, unknown>;
  result?: unknown;
  isError?: boolean;
}

/** A page of a deck being built, as written so far; `version` counts its writes, so a rewritten page
 * is fetched again. */
export interface DraftPage {
  path: string;
  version: number;
}

const folderOf = (path: string) => path.replace(/[^\\/]*$/, "");

const normalize = (path: string) => path.replaceAll("\\", "/").replace(/^\.\//, "");

/** The latest build of each deck owns its live preview, both in the transcript and in the panel. */
export function activeBuilds(entries: (Call | { kind: string })[]) {
  const builds = new Map<string, { path: string; folder: string }>();
  for (const call of entries) {
    if (!("toolName" in call) || originalToolId(call.toolName) !== "build_pptx_from_pages") continue;
    const { path, pages_dir } = call.arguments;
    if (typeof path !== "string") continue;
    const key = normalize(path);
    if (call.result !== undefined || (call.status && call.status !== "approved") || typeof pages_dir !== "string") {
      builds.delete(key);
    } else {
      builds.set(key, { path, folder: normalize(pages_dir).replace(/\/$/, "") });
    }
  }
  return builds;
}

/** Only a live build identifies which source pages belong to the requested deck. */
export function draftPages(entries: (Call | { kind: string })[], deck: string): DraftPage[] {
  const build = activeBuilds(entries).get(normalize(deck));
  if (!build) return [];
  const { folder } = build;
  const writes = new Map<string, number>();
  for (const call of entries) {
    if (!("toolName" in call)) continue;
    const path = call.arguments.path;
    if (call.result === undefined || call.isError || typeof path !== "string" || !/\.svg$/i.test(path)) continue;
    if (looksOnly(call.toolName)) continue;
    if (folderOf(normalize(path)).replace(/\/$/, "") === (folder === "." ? "" : folder)) {
      writes.set(path, (writes.get(path) ?? 0) + 1);
    }
  }
  return [...writes]
    .map(([path, version]) => ({ path, version }))
    .sort((a, b) => a.path.localeCompare(b.path, undefined, { numeric: true }));
}

/** The pages written so far, for the panel of a deck that is not built yet. */
export const DraftPages = createContext<DraftPage[]>([]);
