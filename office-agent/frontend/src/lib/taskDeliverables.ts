import type { LogItem } from "../state/reducer";
import type { ActivityFile, ThreadActivity } from "../types/session";
import { sentPaths } from "./madeOutputs";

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
  return { sent: sentPaths(items).map(key), requested };
}

export type DeliveryEvidence = ReturnType<typeof deliveryEvidence>;

export function deliverables(activity: Pick<ThreadActivity, "outputs" | "references" | "run_files">, evidence: DeliveryEvidence): ActivityFile[] {
  // Only workflow activity carries run_files (null for older runs). Its outputs
  // are completed step records, with no chat transcript to infer delivery from.
  const workflow = activity.run_files !== undefined;
  const sent = new Set(evidence.sent);
  const requested = new Set(evidence.requested);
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
    const finished = !sent.size && !file.presentation_source && /\.(docx|pptx|xlsx|pdf|html)$/i.test(file.path);
    if (!workflow && !handedOver(file) && !named && !finished) return false;
    seen.add(id);
    return true;
  });
}
