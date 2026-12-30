import { area } from "../../lib/i18n";
import english from "../../locales/en/workspaceNotes.json";
import chinese from "../../locales/zh-CN/workspaceNotes.json";

export const notes = area(english, chinese);

export const INDEX_LIMIT = 16_384;

export function byteSize(text: string) {
  return new TextEncoder().encode(text).length;
}

export function noteName(raw: string) {
  const name = raw.trim();
  return name.endsWith(".md") ? name : name + ".md";
}

export function nearLimit(size: number) {
  return size >= INDEX_LIMIT * 0.8;
}

export interface NoteFile {
  file: string;
  revision: string;
  text: string;
  trusted: boolean;
}

export interface MemoryView {
  workspace: string;
  goal: string;
  auto: boolean;
  revision: string;
  writable: boolean;
  files: (Omit<NoteFile, "text"> & { bytes: number; modified: string; description: string })[];
}

export class MemoryConflict extends Error {}
export class NoSafeEntries extends Error {}

function url(thread: string, file?: string) {
  const base = `/api/threads/${encodeURIComponent(thread)}/memory`;
  if (file !== undefined && (!file.endsWith(".md") || /[/\\]/.test(file))) throw new Error();
  return file === undefined ? base : `${base}/files/${encodeURIComponent(file)}`;
}

async function request<T>(path: string, method = "GET", body?: object): Promise<T> {
  const response = await fetch(path, {
    method,
    ...(body && { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });
  if (response.status === 409) throw new MemoryConflict();
  if (method === "POST" && response.status === 422) throw new NoSafeEntries();
  if (!response.ok) throw new Error(response.statusText);
  return response.json();
}

export const memoryView = (thread: string) => request<MemoryView>(url(thread));
export const memoryFile = (thread: string, workspace: string, file: string) =>
  request<NoteFile>(url(thread, file) + "?workspace=" + encodeURIComponent(workspace));

export const savePreferences = (thread: string, view: MemoryView, goal: string, auto: boolean) =>
  request<MemoryView>(url(thread), "PUT", {
    workspace: view.workspace, expected_revision: view.revision, goal, auto,
  });

export const saveFile = (thread: string, workspace: string, file: string, text: string, revision: string | null) =>
  request<NoteFile>(url(thread, file), "PUT", { workspace, text, expected_revision: revision });

export const deleteFile = (thread: string, workspace: string, note: NoteFile) =>
  request<{ ok: boolean }>(url(thread, note.file), "DELETE", { workspace, expected_revision: note.revision });

export const archiveIndex = (thread: string, workspace: string, revision: string) =>
  request<NoteFile>(url(thread) + "/archive", "POST", { workspace, expected_revision: revision });
