import type { LogItem } from "../state/reducer";
import type { ActivityFile, ThreadActivity } from "../types/session";
import { scriptFiles, writtenFiles } from "./fileMentions";
import { originalToolId } from "./toolLabels";
import { sentPaths } from "./madeOutputs";
import { groupTurns } from "./transcriptGrouping";

export const EMPTY_OUTPUTS = "Finished files and files you requested appear here. Find working files in Workspace.";
type PathKey = (path: string) => string;
const windowsRoot = /^(?:[a-z]:[\\/]|\\\\)/i;
// The server's workspace decides how to compare names, not the browser's OS.
// With no workspace yet, only an explicitly Windows path is known to be one.
const fileKey = (root: string): PathKey => (path) =>
  (windowsRoot.test(root || path) ? path.replaceAll("\\", "/").toLowerCase() : path).replace(/^\.\//, "");

/** Only file names go to a detached panel. A whole token or quoted name counts,
 * never an extension, an assistant mention or a substring of a different file. */
export function deliveryEvidence(items: LogItem[], workspaceRoot = "") {
  const key = fileKey(workspaceRoot);
  const requested: string[] = [];
  for (const item of items) {
    if (item.kind !== "user" && !(item.kind === "steer" && item.status === "delivered")) continue;
    const tokens = item.text.matchAll(/["`“]([^"`”\n]+)["`”]|(?:[A-Za-z]:(?=[\\/]))?[^\s,，、。!?！？;；:：()[\]{}<>"'`“”]+/gu);
    for (const token of tokens) {
      const name = (token[1] ?? token[0]).replace(/\.$/, "");
      if (/\.[a-z0-9]+$/i.test(name)) requested.push(key(name));
    }
  }
  return { ...handoffs(items, key), requested, working: deckWorkingFiles(items, key), workspaceRoot };
}

// A tool can name one file by its workspace path or its absolute path.
const absolute = (path: string) => /^(\/|[a-z]:\/)/.test(path);
const sameFile = (a: string, b: string) =>
  a === b || (absolute(a) && !absolute(b) && a.endsWith(`/${b}`)) || (absolute(b) && !absolute(a) && b.endsWith(`/${a}`));
const includesFile = (paths: Set<string>, path: string) => [...paths].some((other) => sameFile(other, path));

// Arguments naming a file the call reads, as conversation/activity.py lists them.
const INPUT_ARGS = ["source_path", "template_path", "image_path", "audio_path"];

// A replay can list a tool's output as a read when the original writer is no
// longer in the catalog. Only count first writes in the same turn as a build.
function deckWorkingFiles(items: LogItem[], key: PathKey) {
  const inputs = new Set<string>();
  const written = new Set<string>();
  const working = new Set<string>();
  for (const item of items) {
    if (item.kind === "user") {
      written.clear();
      for (const path of item.files ?? []) inputs.add(key(path));
    }
    if ((item.kind !== "tool" && item.kind !== "approval") || item.isError || item.result === undefined) continue;
    const id = originalToolId(item.toolName);
    const args = item.arguments;
    for (const path of [id === "write_file" ? undefined : args.path, ...INPUT_ARGS.map((name) => args[name])]) {
      if (typeof path === "string" && !includesFile(written, key(path))) inputs.add(key(path));
    }
    if (id === "write_file" && typeof args.path === "string") written.add(key(args.path));
    if (item.toolName === "RunPython" || item.toolName === "RunNode") {
      for (const file of scriptFiles(item.result)) written.add(key(file));
    }
    if (id === "build_pptx_from_pages") {
      for (const file of written) if (!includesFile(inputs, file)) working.add(file);
    }
  }
  return [...working];
}

export function taskReferences(activity: ThreadActivity, evidence: DeliveryEvidence) {
  if (!evidence.working.length || activity.run_files !== undefined) return activity.references;
  const key = fileKey(evidence.workspaceRoot);
  const working = new Set(evidence.working);
  const keep = new Set([...evidence.sent, ...evidence.requested]);
  for (const file of activity.attachments ?? []) {
    keep.add(key(file.path));
    if (file.absolute_path) keep.add(key(file.absolute_path));
  }
  return activity.references.filter((file) => {
    const ids = [key(file.path), key(file.absolute_path ?? file.path)];
    return !ids.some(id => working.has(id)) || ids.some(id => keep.has(id)) || keep.has(key(file.name));
  });
}

/** What each turn handed over, and what it wrote beside that: a handoff says which of its own
 * turn's files are the result, and nothing about another turn's. Writing a file again ends an
 * earlier handoff of it, even in a build that reports a problem, since that may have replaced it. */
function handoffs(items: LogItem[], key: PathKey) {
  const sent = new Set<string>();
  const written = new Set<string>();
  const drafts = new Set<string>();
  for (const turn of groupTurns(items)) {
    const chosen = sentPaths(turn.items).map(key);
    for (const path of writtenFiles(turn.items.filter((item) => item.kind === "tool" || item.kind === "approval")).map(key)) {
      sent.delete(path);
      written.add(path);
      if (chosen.length) drafts.add(path);
      else drafts.delete(path);
    }
    for (const path of chosen) {
      sent.add(path);
      drafts.delete(path);
    }
  }
  return { sent: [...sent], written: [...written], drafts: [...drafts] };
}

export type DeliveryEvidence = ReturnType<typeof deliveryEvidence>;

export function deliverables(activity: Pick<ThreadActivity, "outputs" | "references" | "run_files">, evidence: DeliveryEvidence): ActivityFile[] {
  // Only workflow activity carries run_files (null for older runs). Its outputs
  // are completed step records, with no chat transcript to infer delivery from.
  const workflow = activity.run_files !== undefined;
  const root = evidence.workspaceRoot;
  const key = fileKey(root);
  // Activity may shorten an extra-folder file against its own root. Only a
  // primary workspace path may be used as a relative open/download target.
  const target = (file: ActivityFile) => {
    const full = file.absolute_path;
    return root && full && !absolute(key(file.path)) && key(full) !== key(root).replace(/\/$/, "") + "/" + key(file.path)
      ? { ...file, path: full }
      : file;
  };
  const sent = new Set(evidence.sent);
  const requested = new Set(evidence.requested);
  const written = new Set(evidence.written);
  const drafts = new Set(evidence.drafts);
  const counts = new Map<string, number>();
  for (const file of activity.outputs) {
    const name = key(file.name);
    counts.set(name, (counts.get(name) ?? 0) + 1);
  }
  const seen = new Set<string>();
  const matches = (file: ActivityFile, paths: Set<string>) =>
    paths.has(key(file.path)) || (!!file.absolute_path && paths.has(key(file.absolute_path)));
  const handedOver = (file: ActivityFile) => matches(file, sent);
  return [...activity.outputs.map(target), ...activity.references.map(target).filter(handedOver)].filter((file) => {
    const id = key(file.absolute_path ?? file.path);
    if (!file.exists || seen.has(id)) return false;
    const named = matches(file, requested) || (counts.get(key(file.name)) === 1 && requested.has(key(file.name)));
    // A file no loaded turn wrote could be a draft of any handoff.
    const result = matches(file, written) ? !matches(file, drafts) : !sent.size;
    const finished = result && !file.presentation_source && /\.(docx|pptx|xlsx|pdf|html)$/i.test(file.path);
    if (!workflow && !handedOver(file) && !named && !finished) return false;
    seen.add(id);
    return true;
  });
}
