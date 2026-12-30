/** The Files panel's view of a conversation's folders: what `/api/threads/{id}/workspace` lists,
 * which way each kind of file is shown, and the open tabs. Pure, apart from the fetches. */

export interface WorkspaceRoot {
  name: string;
  path: string;
  unavailable?: boolean;
}

export interface WorkspaceEntry {
  name: string;
  dir: boolean;
  size: number | null;
  /** A folder of tools' own files (node_modules, caches): shown greyed, never searched. */
  dim?: boolean;
  /** Only in search results: the path under the folder. */
  path?: string;
}

interface Listing {
  entries: WorkspaceEntry[];
  truncated: boolean;
}

/** A file in one of the conversation's folders: which folder (by its place in the list) and the
 * path under it, with forward slashes. */
export interface FileRef {
  root: number;
  path: string;
  size?: number | null;
}

const base = (threadId: string) => `/api/threads/${encodeURIComponent(threadId)}/workspace`;
const encodePath = (path: string) => path.split("/").map(encodeURIComponent).join("/");

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  const body = (await res.json().catch(() => ({}))) as T & { error?: string };
  if (!res.ok) throw new Error(body.error ?? `${res.status} ${res.statusText}`);
  return body;
}

export const getRoots = (threadId: string) => getJson<{ roots: WorkspaceRoot[] }>(base(threadId)).then((r) => r.roots);

export const listFolder = (threadId: string, root: number, path: string) =>
  getJson<Listing>(`${base(threadId)}/${root}/list?path=${encodeURIComponent(path)}`);

export const searchFiles = (threadId: string, root: number, query: string) =>
  getJson<Listing>(`${base(threadId)}/${root}/search?q=${encodeURIComponent(query)}`);

/** The file as it is on disk; relative links in a page served from here reach its neighbours. */
export const rawUrl = (threadId: string, ref: FileRef) => `${base(threadId)}/${ref.root}/raw/${encodePath(ref.path)}`;

/** The path the rest of the app names a file by: under the main folder relative, elsewhere whole. */
export function appPath(roots: readonly WorkspaceRoot[], ref: FileRef): string {
  if (ref.root === 0) return ref.path;
  const folder = roots[ref.root]?.path ?? "";
  const sep = folder.includes("\\") ? "\\" : "/";
  return `${folder.replace(/[\\/]+$/, "")}${sep}${ref.path.split("/").join(sep)}`;
}

export function workspaceFileRef(roots: readonly WorkspaceRoot[], absolutePath: string, size?: number | null): FileRef | null {
  for (const [root, folder] of roots.entries()) {
    if (folder.unavailable) continue;
    const windows = /^[a-z]:|^\\\\/i.test(folder.path);
    const normalize = (value: string) => windows ? value.replaceAll("\\", "/") : value;
    const prefix = normalize(folder.path).replace(/\/+$/, "") + "/";
    const full = normalize(absolutePath);
    const matches = windows ? full.toLowerCase().startsWith(prefix.toLowerCase()) : full.startsWith(prefix);
    if (matches && full.length > prefix.length) return { root, path: full.slice(prefix.length), size };
  }
  return null;
}

export const sameRef = (a: FileRef | null, b: FileRef | null) => !!a && !!b && a.root === b.root && a.path === b.path;
export const refKey = (ref: FileRef) => `${ref.root}:${ref.path}`;
export const baseName = (path: string) => path.slice(path.lastIndexOf("/") + 1);

/** How a file is shown. `rendered` kinds also have their source a click away. */
export type FileKind = "markdown" | "html" | "svg" | "csv" | "image" | "pdf" | "office" | "xlsx" | "docx" | "pptx" | "text" | "binary";

const IMAGE = /\.(png|jpe?g|gif|webp|bmp|ico|avif)$/i;
const OFFICE = /\.(docx?|xlsx?|xlsm|pptx?|odt|ods|odp)$/i;
const BINARY = /\.(zip|7z|rar|gz|tgz|exe|dll|msi|bin|so|dylib|pyc|class|jar|mp3|mp4|mov|avi|wav|woff2?|ttf|otf|sqlite|db)$/i;

export function fileKind(path: string): FileKind {
  if (/\.(md|markdown)$/i.test(path)) return "markdown";
  if (/\.html?$/i.test(path)) return "html";
  if (/\.svg$/i.test(path)) return "svg";
  if (/\.(csv|tsv)$/i.test(path)) return "csv";
  if (IMAGE.test(path)) return "image";
  if (/\.pdf$/i.test(path)) return "pdf";
  if (/\.xlsx$/i.test(path)) return "xlsx";
  if (/\.docx$/i.test(path)) return "docx";
  if (/\.pptx$/i.test(path)) return "pptx";
  if (OFFICE.test(path)) return "office";
  if (BINARY.test(path)) return "binary";
  return "text";
}

/** Use the tree's file size before asking an Office renderer to open the file. */
export function previewAvailability(kind: FileKind, bytes: number | null | undefined): "inline" | "defer" | "too-large" {
  const size = (bytes ?? 0) / 1024 ** 2;
  if (kind === "xlsx") return size > 32 ? "too-large" : size > 2 ? "defer" : "inline";
  if (kind === "docx") return size > 50 ? "too-large" : size > 4 ? "defer" : "inline";
  if (kind === "pptx" && size > 4) return "defer";
  return "inline";
}

/** Kinds shown drawn by default, with a switch to their source. */
export const hasSource = (kind: FileKind) => kind === "markdown" || kind === "html" || kind === "svg" || kind === "csv";

/** Kinds read as text, for the code view or a table. */
export const readsText = (kind: FileKind) => kind === "text" || hasSource(kind);

/** Text over this is not loaded into the code view: offered to open in its own program instead. */
export const MAX_TEXT_BYTES = 2 * 1024 * 1024;

/** A file whose first bytes hold a NUL is not text, whatever its name says. */
export const looksBinary = (text: string) => text.slice(0, 8000).includes("\u0000");

/** Fields of one CSV or TSV line, with quoted fields that may hold the separator or a doubled quote. */
export function splitCsv(text: string, separator: string, maxRows = 1000): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let quoted = false;
  let rowStart = 0;
  for (let i = 0; i < text.length && rows.length < maxRows; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') {
        field += '"';
        i++;
      } else if (ch === '"') quoted = false;
      else field += ch;
    } else if (ch === '"' && field === "") quoted = true;
    else if (ch === separator) {
      row.push(field);
      field = "";
    } else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(field);
      rows.push(row);
      rowStart = i + 1;
      row = [];
      field = "";
    } else field += ch;
  }
  if (rowStart < text.length && rows.length < maxRows) rows.push([...row, field]);
  return rows;
}

/** The open tabs: at most one preview tab (italic, replaced by the next file opened) and any
 * number kept with the pin. */
export interface Tabs {
  open: { ref: FileRef; kept: boolean }[];
  active: FileRef | null;
}

export const NO_TABS: Tabs = { open: [], active: null };

export function openTab(tabs: Tabs, ref: FileRef, keep = false): Tabs & { active: FileRef } {
  const existing = tabs.open.find((t) => sameRef(t.ref, ref));
  if (existing) {
    // A refreshed tree can report a new size for an open file. Keep the
    // preview limit in sync when the tab is selected again.
    const active = ref.size != null && ref.size !== existing.ref.size ? ref : existing.ref;
    const kept = keep || existing.kept;
    const open = active === existing.ref && kept === existing.kept ? tabs.open
      : tabs.open.map((t) => (t === existing ? { ref: active, kept } : t));
    return { open, active };
  }
  const previewAt = tabs.open.findIndex((t) => !t.kept);
  const tab = { ref, kept: keep };
  const open = previewAt >= 0 && !keep ? tabs.open.map((t, i) => (i === previewAt ? tab : t)) : [...tabs.open, tab];
  return { open, active: ref };
}

export function closeTab(tabs: Tabs, ref: FileRef): Tabs {
  const index = tabs.open.findIndex((t) => sameRef(t.ref, ref));
  if (index < 0) return tabs;
  const open = tabs.open.filter((_, i) => i !== index);
  if (!sameRef(tabs.active, ref)) return { open, active: tabs.active };
  const next = open[Math.min(index, open.length - 1)];
  return { open, active: next ? next.ref : null };
}

export const keepTab = (tabs: Tabs, ref: FileRef): Tabs => ({
  ...tabs,
  open: tabs.open.map((t) => (sameRef(t.ref, ref) ? { ...t, kept: !t.kept } : t)),
});
