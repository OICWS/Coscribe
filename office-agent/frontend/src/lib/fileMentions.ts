import { chat } from "./chatCopy";
import type { ArtifactKind } from "./artifacts";
import { isPptx } from "./slides";
import { isDesignCanvas } from "./designCanvas";
import { isDesign, isViewable } from "./viewers";
import { originalToolId } from "./toolLabels";

/** What a message can mention: a file the app opens, or a Word file, which the person still names. */
const isMentionable = (path: string) => isViewable(path);

/** On reconnect a completed reply can arrive in history while the server still holds the turn lock. */
export function filesPending(items: { kind: string; streaming?: boolean }[], live: boolean): boolean {
  const last = items.at(-1);
  return live && !(last?.kind === "agent" && last.streaming === false);
}

interface Call {
  toolName: string;
  arguments: Record<string, unknown>;
  result?: unknown;
  isError?: boolean;
}

// Tools that only look at a file. Listing the shapes of a deck says nothing about it being made.
const LOOKS_ONLY = /^(read|list|inspect|get|check|render|preview|search|find|describe|count)_/;

/** Whether a call of this tool only looks at the file it names. */
export const looksOnly = (toolName: string) =>
  toolName === "ShowSpreadsheetChart" || LOOKS_ONLY.test(originalToolId(toolName));

/** The files a script reported writing: scripts name no path of their own. */
export function scriptFiles(result: unknown): string[] {
  let parsed = result;
  if (typeof result === "string") {
    try {
      parsed = JSON.parse(result);
    } catch {
      return [];
    }
  }
  const written = (parsed as { files_written?: unknown } | null)?.files_written;
  return Array.isArray(written) ? written.filter((p): p is string => typeof p === "string") : [];
}

/** The file a call saved. One that takes a separate destination, or converts, only read `path`. */
function savedPath(call: Call): unknown {
  const separate = call.arguments.output_path || call.arguments.save_as;
  if (separate) return separate;
  if (originalToolId(call.toolName) !== "convert_office_file") return call.arguments.path;
  try {
    const result = typeof call.result === "string" ? JSON.parse(call.result) : call.result;
    return (result as { path?: unknown } | null)?.path;
  } catch {
    return undefined;
  }
}

/** Every file a run of calls made or changed, as the call or its script named it: a finished call,
 * each path once, in the order it was first touched. */
export function writtenFiles(calls: Iterable<Call>): string[] {
  const paths = new Set<string>();
  for (const call of calls) {
    if (call.result === undefined || call.isError) continue;
    const path = savedPath(call);
    if (typeof path === "string" && !looksOnly(call.toolName)) paths.add(path);
    for (const written of scriptFiles(call.result)) paths.add(written);
  }
  return [...paths];
}

/** The decks and documents a run of calls made or changed: a finished call that wrote a file the
 * viewer shows (an approved call carries its result too), each path once, in the order it was
 * first touched. A call that only looked at a file does not count, nor does one that is still
 * waiting for approval. */
export function touchedFiles(calls: Iterable<Call>): string[] {
  return writtenFiles(calls).filter(isMentionable);
}

export const baseName = (path: string) => path.split(/[\\/]/).pop() ?? path;

/** A file's name as the title of the panel it is open in: the panel already shows its kind. */
export const fileTitle = (path: string) => baseName(path).replace(/\.[^.]+$/, "") || baseName(path);

/** The canvas an artboard's page belongs to, by the folder it sits in (a page in `<name>.design` is a
 * board of `<name>.design.json`), or null for a page of its own. */
export function canvasOfPage(path: string): string | null {
  const match = /^(.*\.design)[\\/][^\\/]+\.html?$/i.exec(path);
  return match ? `${match[1]}.json` : null;
}

/** What a turn made, as the person thinks of it: the boards of one design are that design, so
 * writing three screens gives one card that opens the canvas, not three pages. */
export function madeFiles(calls: Iterable<Call>): string[] {
  return [...new Set(touchedFiles(calls).map((path) => canvasOfPage(path) ?? path))];
}

/** The artifact kind a file belongs to, for its icon and its words. */
export const kindOfFile = (path: string): ArtifactKind => (isPptx(path) ? "slides" : isDesign(path) || isDesignCanvas(path) ? "design" : "docs");

const KIND_KEYS: Record<ArtifactKind, Parameters<typeof chat>[0]> = { docs: "fileDocument", slides: "filePresentation", design: "fileDesign", dashboard: "fileDashboard" };

/** The files this conversation made or changed, by their file names, for turning a mention in a
 * reply into a chip. Two files with one name keep the later. */
export function filesByName(calls: Iterable<Call>): Map<string, string> {
  return new Map(touchedFiles(calls).map((path) => [baseName(path), path]));
}

/** What a mention's link carries, so the renderer can tell it from a web link. */
export const FILE_LINK = "coscribe-file:";

/** The path in a mention's link, which carries it percent-encoded: a file can have `%20` in its own
 * name, and the markdown pipeline leaves that as it is while encoding what is not ASCII. */
export function fileLinkPath(href: string): string {
  const path = href.slice(FILE_LINK.length);
  try {
    return decodeURIComponent(path);
  } catch {
    return path;
  }
}

interface Node {
  type: string;
  value?: string;
  url?: string;
  children?: Node[];
}

const escapeForPattern = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** A remark plugin: a known file's name in running text or in backticks becomes a link the renderer
 * draws as a chip. Names inside links and code blocks are left alone. */
export function remarkFileChips(files: ReadonlyMap<string, string>) {
  const names = [...files.keys()].sort((a, b) => b.length - a.length);
  const pattern = names.length ? new RegExp(`(?<![\\w./\\\\-])(${names.map(escapeForPattern).join("|")})(?![\\w-])`, "g") : null;
  const link = (name: string): Node => ({ type: "link", url: FILE_LINK + encodeURIComponent(files.get(name) ?? name), children: [{ type: "text", value: name }] });
  const walk = (node: Node) => {
    if (!node.children || ["link", "linkReference", "code", "definition"].includes(node.type)) return;
    node.children = node.children.flatMap((child): Node[] => {
      if (child.type === "inlineCode" && child.value && files.has(child.value.trim())) return [link(child.value.trim())];
      if (child.type !== "text" || !child.value || !pattern) {
        walk(child);
        return [child];
      }
      const parts: Node[] = [];
      let from = 0;
      for (const match of child.value.matchAll(pattern)) {
        if (match.index > from) parts.push({ type: "text", value: child.value.slice(from, match.index) });
        parts.push(link(match[1]));
        from = match.index + match[1].length;
      }
      if (!parts.length) return [child];
      if (from < child.value.length) parts.push({ type: "text", value: child.value.slice(from) });
      return parts;
    });
  };
  return () => (tree: Node) => {
    if (pattern || files.size) walk(tree);
  };
}

export function kindName(kind: ArtifactKind) {
  return chat(KIND_KEYS[kind]);
}
