import { formatNumber } from "./i18n";

export type ClearablePlace = "previews" | "script_output" | "scratch" | "old_logs" | "file_history";
export type PlaceId =
  | ClearablePlace
  | "python_packages" | "node_packages" | "libreoffice" | "code"
  | "chats" | "scheduled" | "design_systems" | "skills" | "templates" | "browser_data"
  | "uploads" | "docs"
  | "chat_database" | "workspace_memory" | "web_pictures" | "keys" | "permissions" | "settings" | "command_sandbox" | "audit" | "logs" | "other";
export type PlaceGroup = "clear" | "reinstall" | "elsewhere" | "yours" | "shown";

export interface StoragePlace {
  id: PlaceId;
  group: PlaceGroup;
  exists: boolean;
  /** The one folder it is in; null when it is spread over several. */
  folder: string | null;
}

export interface PlaceSize {
  size: number;
  files: number;
  unreadable: boolean;
  linked: boolean;
}

/** What a clear removed. `left` files were in use. */
export interface Cleared {
  freed: number;
  files: number;
  left: number;
}

export interface Upload {
  path: string;
  name: string;
  workspace: string;
  size: number;
  modified: number;
  chats: string[];
  tasks: string[];
}

/** Why the server refused, as its code; "failed" for anything else. */
export class StorageRefusal extends Error {}

async function ask<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (res.ok) return res.json() as Promise<T>;
  const body = (await res.json().catch(() => null)) as { error?: unknown } | null;
  throw new StorageRefusal(typeof body?.error === "string" ? body.error : "failed");
}

export const getStorage = (signal: AbortSignal) =>
  ask<{ places: StoragePlace[] }>("/api/storage", { signal }).then((answer) => answer.places);
export const getPlaceSize = (id: PlaceId, signal?: AbortSignal) => ask<PlaceSize>(`/api/storage/${id}/size`, { signal });
export const clearPlace = (id: ClearablePlace) => ask<Cleared>(`/api/storage/${id}/clear`, { method: "POST" });
export const openPlace = (id: PlaceId) => ask<{ opened: string }>(`/api/storage/${id}/open`, { method: "POST" });
export const getUploads = (signal: AbortSignal) =>
  ask<{ files: Upload[] }>("/api/storage-uploads", { signal }).then((answer) => answer.files);
export const recycleUploads = (files: Upload[]) =>
  ask<Cleared>("/api/storage-uploads/recycle", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ files: files.map(({ path, size, modified }) => ({ path, size, modified })) }),
  });

const UNITS = ["B", "KB", "MB", "GB", "TB"];

/** A size as Windows shows it: 1 KB is 1,024 bytes. */
export function formatBytes(bytes: number): string {
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${formatNumber(value, { maximumFractionDigits: unit > 0 && value < 100 ? 1 : 0 })} ${UNITS[unit]}`;
}
