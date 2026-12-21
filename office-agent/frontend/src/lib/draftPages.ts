import { createContext } from "react";
import { looksOnly, scriptFiles } from "./fileMentions";
import { originalToolId } from "./toolLabels";

interface Call {
  id?: string;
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
function activeBuilds(entries: (Call | { kind: string })[]) {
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

export interface GeneratedDeck {
  path: string;
  revision: string;
  writing: boolean;
}

const deckKey = (path: string) => normalize(path).toLowerCase();

// The card spans a turn. Only a writer running against this output owns
// the editing lock. Input pages and the final handoff have separate lifetimes.
function generatedDecks(entries: (Call | { kind: string })[]) {
  const decks = new Map<string, GeneratedDeck>();
  for (const [index, entry] of entries.entries()) {
    if (!("toolName" in entry)) {
      if (entry.kind === "user") decks.clear();
      continue;
    }
    if (entry.isError || (entry.status && entry.status !== "approved")) continue;
    const id = originalToolId(entry.toolName);
    const { path, pages_dir, source, destination } = entry.arguments;
    const revision = entry.id ?? String(index);
    if (id === "run_python_script" || id === "run_node_script") {
      for (const file of scriptFiles(entry.result)) {
        const deck = decks.get(deckKey(file));
        if (deck) deck.revision = revision;
      }
      continue;
    }
    if ((id === "copy_file" || id === "move_file") && typeof destination === "string") {
      const target = decks.get(deckKey(destination));
      if (target && entry.result !== undefined) target.revision = revision;
      if (target && entry.result === undefined && entry.arguments.overwrite === true) target.writing = true;
    }
    if (entry.result !== undefined && (id === "move_file" || id === "delete_file")) {
      const from = id === "move_file" ? source : path;
      if (typeof from !== "string") continue;
      const key = deckKey(from).replace(/\/$/, "");
      for (const [old, deck] of [...decks]) {
        if (old !== key && !old.startsWith(key + "/")) continue;
        decks.delete(old);
        if (id !== "move_file" || typeof destination !== "string") continue;
        const next = normalize(destination).replace(/\/$/, "") + normalize(deck.path).slice(key.length);
        if (/\.pptx$/i.test(next)) decks.set(deckKey(next), { ...deck, path: next, revision });
      }
      continue;
    }
    if (typeof path !== "string" || looksOnly(entry.toolName)) continue;
    if (entry.arguments.template) continue;
    const build = id === "build_pptx_from_pages" && typeof pages_dir === "string";
    if (!build && !id.includes("_pptx")) continue;
    const key = deckKey(path);
    const deck = decks.get(key) ?? (build ? { path, revision: "", writing: false } : null);
    if (!deck) continue;
    if (entry.result === undefined) deck.writing = true;
    else deck.revision = revision;
    decks.set(key, deck);
  }
  return decks;
}

export function previewPaths(entries: Parameters<typeof generatedDecks>[0]) {
  const paths = new Map([...activeBuilds(entries)].map(([key, build]) => [deckKey(key), build.path]));
  for (const [key, deck] of generatedDecks(entries)) paths.set(key, deck.path);
  return [...paths.values()];
}

export function liveDeck(entries: Parameters<typeof generatedDecks>[0], path?: string) {
  return path && /\.pptx$/i.test(path) ? generatedDecks(entries).get(deckKey(path)) : undefined;
}
