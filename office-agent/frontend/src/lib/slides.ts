import { currentFileDownloadUrl } from "./threadFileUrl";
import type { NativeDeck } from "./nativeSlides";
import type { SlideElement } from "./slideComments";
import type { SlideHistory } from "./slideEditing";

/** A deck built from pages, as the server reads it (`GET /api/threads/{id}/slides`). */
export interface SlideInfo {
  pageSize?: string;
  name: string;
  /** Generated page identity and source at the time the preview was read. */
  version?: string | null;
  /** Exact picture inputs, separate from the editor concurrency guard. Absent when uncertain. */
  pictureRevision?: string | null;
  draftFingerprint?: string;
  /** "page": an unedited SVG page. "section": a slide that was edited. Both are drawn as images. */
  kind: "page" | "section";
  notes: string;
  /** PowerPoint's name for the transition ("fade", "push", "morph", ...), or null. */
  transition: string | null;
  /** "#RRGGBB", or null when the slide has no background of its own. */
  background: string | null;
  effective_background?: string | null;
  /** What a comment can be put on. */
  elements: SlideElement[];
}

export interface SlideDeck {
  fileRevision?: string;
  title: string;
  folder: string;
  /** The .pptx or a page changed since the last build: what is shown may differ from the file. */
  changed: boolean;
  /** The order and available history actions come from the same locked read. */
  version?: string | null;
  history?: SlideHistory;
  /** Lock page-source edits. Imported decks may advertise separate native actions. */
  readOnly?: boolean;
  draftReadOnly?: boolean;
  native?: (Omit<NativeDeck, "slides"> & {
    slides: (NativeDeck["slides"][number] & { draftFingerprint?: string })[];
  }) | null;
  slides: SlideInfo[];
}

/** Section coordinates use 144 pixels per inch. Unmarked slides retain the default. */
const SLIDE_WIDTH = 1920;
const SLIDE_HEIGHT = 1080;
export function slideCanvas(size?: string | null) {
  if (size === "960x720") return { width: 1440, height: 1080 };
  if (size === "1600x900") return { width: 2400, height: 1350 };
  if (size === "1920x1080") return { width: 2880, height: 1620 };
  return { width: SLIDE_WIDTH, height: SLIDE_HEIGHT };
}

export const ZOOM_STEPS = [0.25, 0.5, 0.75, 1, 1.5, 2];
const MIN_ZOOM = 0.05;
const MAX_ZOOM = 2;

export const isPptx = (path: string) => /\.pptx$/i.test(path);

export class DeckNotBuilt extends Error {}

const base = (threadId: string) => `/api/threads/${encodeURIComponent(threadId)}/slides`;

// Never keep an unmounted preview alive for a draft. A missed read is unproved.
const previews = new Map<string, WeakRef<SlideDeck>>();
export const observedDeck = (thread: string, path: string) => previews.get(JSON.stringify([thread, path]))?.deref();

export async function getSlideDeck(threadId: string, path: string): Promise<SlideDeck> {
  const response = await fetch(`${base(threadId)}?path=${encodeURIComponent(path)}`);
  if (response.status === 409) throw new DeckNotBuilt();
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as {
      error?: string;
    };
    throw new Error(body.error ?? `HTTP ${response.status}`);
  }
  const deck = (await response.json()) as SlideDeck;
  const key = JSON.stringify([threadId, path]);
  previews.delete(key);
  if (!deck.changed) previews.set(key, new WeakRef(deck));
  if (previews.size > 16) previews.delete(previews.keys().next().value!);
  return deck;
}

/** Only use a stable picture identity for a successfully loaded image. A fresh attempt can
 * retry a failed or interrupted load even when the picture inputs have not changed. */
export function slideImageUrl(threadId: string, path: string, index: number, version: string, picture?: string | null): string {
  const url = `${base(threadId)}/${index}/svg?path=${encodeURIComponent(path)}&v=`;
  return picture ? `${url}${encodeURIComponent(`picture:${picture}`)}&attempt=${encodeURIComponent(version)}` : `${url}${encodeURIComponent(version)}`;
}

export function slidePictureKey(src: string): string | null {
  const marker = "&attempt=";
  const at = src.lastIndexOf(marker);
  return at >= 0 && src.includes("&v=picture%3A") ? src.slice(0, at) : null;
}

/** The zoom that fits a slide inside `width` × `height`. */
export function fitZoom(width: number, height: number, size?: string): number {
  const canvas = slideCanvas(size);
  const zoom = Math.min(width / canvas.width, height / canvas.height);
  return Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, zoom));
}

/** The next preset zoom past `zoom` in `direction`, or `zoom` when there is none. */
export function stepZoom(zoom: number, direction: 1 | -1): number {
  const next = direction > 0 ? ZOOM_STEPS.find((step) => step > zoom + 1e-6) : [...ZOOM_STEPS].reverse().find((step) => step < zoom - 1e-6);
  return next ?? zoom;
}

export const zoomLabel = (zoom: number) => `${Math.round(zoom * 100)}%`;

/** PowerPoint's transition names as the properties panel says them. */
export function transitionLabel(name: string | null): string {
  if (!name) return "None";
  if (name === "morph") return "Magic move";
  return name.charAt(0).toUpperCase() + name.slice(1);
}

/** What the Download menu offers; "png" is the current slide, drawn here. */
export type SlideExport = "pdf" | "html" | "png" | "pptx" | "pptx-basic";

/** The file for a download: from the server, or for "png" the slide `index` drawn to fit within 1920 × 1080. */
export async function slideExport(
  threadId: string,
  path: string,
  kind: SlideExport,
  index: number,
  slideUrl: string,
): Promise<{ blob: Blob; name: string }> {
  const stem = (path.split(/[\\/]/).pop() ?? path).replace(/\.pptx$/i, "");
  if (kind === "png") return { blob: await drawSlide(slideUrl), name: `${stem} - slide ${index + 1}.png` };
  const url =
    kind === "pptx"
      ? currentFileDownloadUrl(threadId, path)
      : `${base(threadId)}/export?path=${encodeURIComponent(path)}&format=${kind}`;
  const response = await fetch(url);
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { error?: string };
    throw new Error(body.error ?? `HTTP ${response.status}`);
  }
  const name = { pdf: ".pdf", html: ".html", pptx: ".pptx", "pptx-basic": " (basic fonts).pptx" }[kind];
  return { blob: await response.blob(), name: `${stem}${name}` };
}

async function drawSlide(url: string): Promise<Blob> {
  const image = new Image();
  image.src = url;
  await image.decode();
  const canvas = document.createElement("canvas");
  const scale = Math.min(SLIDE_WIDTH / image.naturalWidth, SLIDE_HEIGHT / image.naturalHeight);
  canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
  canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
  canvas.getContext("2d")?.drawImage(image, 0, 0, canvas.width, canvas.height);
  return new Promise((resolve, reject) =>
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("The slide could not be drawn"))), "image/png"),
  );
}

/** Hands `blob` to the browser (or the desktop app) as a file named `name`. */
export function saveBlob(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
