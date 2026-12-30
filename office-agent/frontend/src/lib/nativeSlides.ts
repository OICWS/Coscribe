import type { SlideSave } from "./slideEditing";

/** IDs are local to the package and slide. The server rechecks them and the package digest. */
interface NativeObject {
  id: number;
  name: string;
  text?: string;
  textStyle?: {
    fontSizePt: number;
    fontFamily: string;
    bold: boolean;
    italic: boolean;
    wrap: boolean;
    previewLines?: string[];
    previewWidth?: number;
    align: "left" | "center" | "right";
    anchor: "top" | "middle" | "bottom";
    insetsPt: [number, number, number, number];
  } | null;
  textRefusal?: string;
  actions: ("text" | "fill" | "delete")[];
}

export interface NativeDeck {
  version: string;
  ratio: number;
  heightPt: number;
  undo: boolean;
  redo: boolean;
  slides: { id: number; objects: NativeObject[] }[];
}

export type NativeAction =
  | { action: "text" | "fill"; target: number; value: string }
  | { action: "delete"; target: number }
  | { action: "picture"; file: File }
  | { action: "undo" | "redo" };

export async function editNative(threadId: string, path: string, version: string, slide: number, change: NativeAction) {
  const form = new FormData();
  form.set("path", path);
  form.set("version", version);
  form.set("slide_id", String(slide));
  form.set("action", change.action);
  if ("target" in change) form.set("target", String(change.target));
  if ("value" in change) form.set("value", change.value);
  if ("file" in change) form.set("file", change.file);
  const response = await fetch(`/api/threads/${encodeURIComponent(threadId)}/slides/native`, { method: "POST", body: form });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.error ?? "The presentation could not be saved.");
  }
  return (await response.json()) as SlideSave & { version: string };
}
