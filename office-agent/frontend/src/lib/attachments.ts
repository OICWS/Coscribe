import { isXlsx } from "./viewers";

/** The preview available for an attached file. */
export type AttachmentView =
  | { kind: "image"; name: string; src: string }
  | { kind: "pdf" | "xlsx" | "docx"; name: string; path: string }
  | { kind: "file"; name: string; path: string };

/** The line that tells the model which workspace files a message came with. The server takes it back
 * off a replayed message and gives the page the paths (`split_attached_files`). A list with a
 * comma in one of its names is written as JSON, or that name would come back as two files. */
export function attachedFilesNote(paths: string[]): string {
  const plain = !paths.some((path) => path.includes(", ") || path.startsWith("["));
  return `(Attached files, now in the workspace: ${plain ? paths.join(", ") : JSON.stringify(paths)})`;
}

function notedPaths(noted: string): string[] {
  if (noted.startsWith("[")) {
    try {
      const paths: unknown = JSON.parse(noted);
      if (Array.isArray(paths) && paths.every((path) => typeof path === "string")) return paths;
    } catch {
      // A name that starts with a bracket, noted before lists were written as JSON.
    }
  }
  return noted.split(", ").filter(Boolean);
}

const FILES_NOTE = /\n*\(Attached files, now in the workspace: ([\s\S]+)\)\s*$/;

/** A message's text without the note naming its files, and the files' paths. */
export function splitAttachedFiles(text: string): { text: string; files: string[] } {
  const found = FILES_NOTE.exec(text);
  if (!found) return { text, files: [] };
  return { text: text.slice(0, found.index), files: notedPaths(found[1]) };
}

// The folders `/api/upload` keeps pictures in (decision 0044).
const SAVED_PICTURE = /^\.coscribe\/uploads\/(screenshots|images)\//;

/** The files a message shows as cards: a picture sent with it is already shown as itself, so the
 * path it was saved at is left to the note the model reads. */
export function fileCards(files: string[], images: string[]): string[] {
  return images.length > 0 ? files.filter((path) => !SAVED_PICTURE.test(path)) : files;
}

/** A sent message's pictures and files as attachments of a new one: each picture takes back the
 * path it was saved at, so it goes back as one attachment and not also as a file. */
export function pairPictures(images: string[], files: string[]): { images: { dataUrl: string; path?: string }[]; files: string[] } {
  const saved = files.filter((path) => SAVED_PICTURE.test(path));
  if (saved.length !== images.length) return { images: images.map((dataUrl) => ({ dataUrl })), files };
  return { images: images.map((dataUrl, i) => ({ dataUrl, path: saved[i] })), files: files.filter((path) => !SAVED_PICTURE.test(path)) };
}

export function attachmentKind(name: string): "pdf" | "xlsx" | "docx" | "file" {
  if (/\.docx$/i.test(name)) return "docx";
  if (isXlsx(name)) return "xlsx";
  return name.toLowerCase().endsWith(".pdf") ? "pdf" : "file";
}
