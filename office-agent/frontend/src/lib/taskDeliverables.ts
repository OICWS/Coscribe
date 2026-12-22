import type { LogItem } from "../state/reducer";
import type { ActivityFile, ThreadActivity } from "../types/session";
import { writtenFiles } from "./fileMentions";
import { sentPaths } from "./madeOutputs";
import { groupTurns } from "./transcriptGrouping";

export const EMPTY_OUTPUTS = "Finished files and files you requested appear here. Find working files in Workspace.";
const key = (path: string) => path.replaceAll("\\", "/").replace(/^\.\//, "").toLowerCase();

/** Only file names go to a detached panel. A whole token or quoted name counts,
 * never an extension, an assistant mention or a substring of a different file. */
export function deliveryEvidence(items: LogItem[]) {
  const requested: string[] = [];
  for (const item of items) {
    if (item.kind !== "user" && !(item.kind === "steer" && item.status === "delivered")) continue;
    const tokens = item.text.matchAll(/["`“]([^"`”\n]+)["`”]|(?:[A-Za-z]:(?=[\\/]))?[^\s,，、。!?！？;；:：()[\]{}<>"'`“”]+/gu);
    for (const token of tokens) {
      const name = (token[1] ?? token[0]).replace(/\.$/, "");
      if (/\.[a-z0-9]+$/i.test(name)) requested.push(key(name));
    }
  }
  return { ...handoffs(items), requested };
}

/** What each turn handed over, and what it wrote beside that: a handoff says which of its own
 * turn's files are the result, and nothing about another turn's. Writing a file again ends an
 * earlier handoff of it, even in a build that reports a problem, since that may have replaced it. */
function handoffs(items: LogItem[]) {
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
  return [...activity.outputs, ...activity.references.filter(handedOver)].filter((file) => {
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
