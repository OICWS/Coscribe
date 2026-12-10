import type { ActivityFile } from "../types/session";
import { editedLabel, type ArtifactKind } from "./artifacts";
import { baseName, canvasOfPage, kindOfFile } from "./fileMentions";
import { isDocMarkdown, isDocx, isViewable, isXlsx } from "./viewers";

/** What the conversation made, as the notices above the message box show it: something that
 * opens in its panel, pictures, or a file that opens in its own program. */
export type MadeOutput = (
  | { kind: "artifact"; artifact: ArtifactKind; file: ActivityFile }
  | { kind: "images"; files: ActivityFile[] }
  | { kind: "external"; type: string; file: ActivityFile }
) & {
  /** Handed over with SendUserFile as a result, not a draft or a source the work used. */
  sent?: boolean;
};

const IMAGE = /\.(png|jpe?g|gif|webp|bmp|svg)$/i;

const EXTERNAL: [RegExp, string][] = [
  [/\.(xlsx?|xlsm)$/i, "Excel"],
  [/\.docx?$/i, "Word"],
  [/\.pdf$/i, "PDF"],
  [/\.(csv|tsv)$/i, "CSV"],
  [/\.ppt$/i, "PowerPoint"],
];

export const isImageFile = (path: string) => IMAGE.test(path);

/** The program a file opens in, or null for one the notices leave out (code, notes, data). */
export function externalType(path: string): string | null {
  return EXTERNAL.find(([pattern]) => pattern.test(path))?.[1] ?? null;
}

/** The files a SendUserFile call's result names as sent. */
export function sentInResult(result: unknown): string[] {
  try {
    if (typeof result === "string") result = JSON.parse(result);
  } catch {
    return [];
  }
  const sent = (result as { sent?: unknown } | null | undefined)?.sent;
  if (!Array.isArray(sent)) return [];
  return sent.map((file) => (file as { path?: unknown })?.path).filter((path): path is string => typeof path === "string");
}

/** The files a conversation handed over as results, the latest call's first and each call's in
 * the order it named them. */
export function sentPaths(items: readonly { kind: string; toolName?: string; result?: unknown; isError?: boolean }[]): string[] {
  const paths: string[] = [];
  for (let i = items.length - 1; i >= 0; i--) {
    const item = items[i];
    if (item.kind !== "tool" || item.toolName !== "SendUserFile" || item.isError) continue;
    for (const path of sentInResult(item.result)) if (!paths.includes(path)) paths.push(path);
  }
  return paths;
}

function offered(file: ActivityFile, path: string, docs: ReadonlySet<string>, sent: boolean): MadeOutput | null {
  if (isViewable(path) && !isXlsx(path) && !isDocx(path) && (!isDocMarkdown(path) || docs.has(path))) {
    return { kind: "artifact", artifact: kindOfFile(path), file: path === file.path ? file : { ...file, path, name: baseName(path) } };
  }
  const type = externalType(path);
  // A sent file is the result whatever its type, so it is offered even where no program is known.
  return file.connector_download || sent || (type && file.openable) ? { kind: "external", type: type ?? "File", file } : null;
}

/** The made files the notices offer, newest first, led by the ones sent as results (`sent`, from
 * `sentPaths`; one sent untouched is found in the `references`). A Markdown file counts as a document only once the server said it is a Doc
 * (`docs`); a design's pages are the one design they belong to; the pictures not sent are one
 * notice, so a reply that saves ten charts doesn't push everything else away. */
export function madeOutputs(
  outputs: ActivityFile[],
  docs: ReadonlySet<string>,
  sent: readonly string[] = [],
  references: ActivityFile[] = [],
): MadeOutput[] {
  const isSent = (file: ActivityFile) => sent.includes(file.path) || (!!file.absolute_path && sent.includes(file.absolute_path));
  const made: MadeOutput[] = [];
  const results: { at: number; output: MadeOutput }[] = [];
  const seen = new Set<string>();
  const images: ActivityFile[] = [];
  let imagesAt = -1;
  // A file sent as it was is among what it read, not what it made.
  for (const file of [...outputs, ...references.filter(isSent)]) {
    if (!file.exists || file.presentation_source) continue;
    const path = canvasOfPage(file.path) ?? file.path;
    if (seen.has(path)) continue;
    seen.add(path);
    // SendUserFile names a file of an extra folder by its absolute path.
    const at = Math.max(sent.indexOf(file.path), file.absolute_path ? sent.indexOf(file.absolute_path) : -1);
    if (at >= 0) {
      const output = isImageFile(path) ? { kind: "images" as const, files: [file] } : offered(file, path, docs, true);
      if (output) results.push({ at, output: { ...output, sent: true } });
    } else if (isImageFile(path)) {
      if (imagesAt < 0) imagesAt = made.length;
      images.push(file);
    } else {
      const output = offered(file, path, docs, false);
      if (output) made.push(output);
    }
  }
  if (images.length > 0) made.splice(imagesAt, 0, { kind: "images", files: images });
  return [...results.sort((a, b) => a.at - b.at).map((result) => result.output), ...made];
}

/** When a file last changed, as a notice says it: "just now", "5m ago", "Nov 9". */
export function changedWhen(iso: string | null, now: Date): string {
  if (!iso) return "";
  return editedLabel(iso, now).replace(/^Edited /, "");
}

/** The folder a file is in, as the person reads it; "" for the top of the workspace. */
export function folderOf(path: string): string {
  const cut = Math.max(path.lastIndexOf("/"), path.lastIndexOf("\\"));
  return cut > 0 ? path.slice(0, cut) : "";
}

/** A file's name as a title: no extension, and a design canvas without its `.design.json`. */
export const titleOf = (name: string) => name.replace(/\.design\.json$/i, "").replace(/\.[^.]+$/, "");

/** What closing a notice remembers: the file as it is now, so a later change brings it back. */
export const closeKey = (threadId: string, file: ActivityFile) => `${threadId}\u0000${file.path}\u0000${file.modified_at ?? ""}`;
