/** One slide as the editor reads and saves it (`/api/threads/{id}/slides/{index}/parts|source`). */
import { area } from "./i18n";
import en from "../locales/en/slides.json";
import zh from "../locales/zh-CN/slides.json";
import { parseSection, writeSection, type Box } from "./slideSource";
import { slideGroups } from "./slideGroups";
import type { DesignSystem } from "./slideText";

export interface SlidePart {
  object_id?: string;
  kind: "text" | "drawing" | "stack" | "refused";
  box: Box | null;
  /** An SVG data URI of the element alone, `PICTURE_MARGIN` px past its box; null for text. */
  picture: string | null;
  /** Text only: where the slide's picture puts its first baseline, canvas px from the top. */
  baseline?: number | null;
  /** Text only: how far right of its box the slide's picture starts it, canvas px. */
  nudge?: number;
  /** Soft lines in the saved drawing, when the text spans multiple lines. */
  previewLines?: string[];
  /** Set by the editor when it reads the slide: the element's style then, less where it sits, so
   * a later change to what lays the text out (padding, size, line height) drops `baseline`. */
  readLayout?: string;
}

interface DraftProof {
  draftFingerprint?: string;
  draftPictures?: string;
}

export interface SlideParts extends DraftProof {
  name: string;
  /** A reversible edit can keep the authored SVG page. */
  kind: "page" | "section";
  version: string;
  source: string;
  parts: SlidePart[];
  /** Inherited template artwork, never part of the editable source. */
  underlay?: string;
}

export interface SlideSave {
  receipt: {
    requested: string[];
    allowed_consequences: string[];
    collateral: string[];
    unverified: string[];
  };
}

export interface SavedSlide extends SlideSave, DraftProof {
  name: string;
  version: string;
  /** What the build found on the slide: text that no longer fits, ... */
  problems: string[];
}

/** Room the server leaves around an element's box in its picture. */
export const PICTURE_MARGIN = 24;

/** A save the server refused because the slide or the .pptx changed meanwhile. */
export class SlideChangedError extends Error {
  readonly what: "slide" | "deck";
  constructor(message: string, what: "slide" | "deck") {
    super(message);
    this.what = what;
  }
}

const url = (threadId: string, index: number, end: string) =>
  `/api/threads/${encodeURIComponent(threadId)}/slides/${index}/${end}`;

const copy = area(en, zh);

interface Refusal {
  error?: string;
  changed?: "slide" | "deck";
  reason?: string;
  slide?: number;
}

const REFUSALS = { slide_canvas: "refusedCanvas", slide_picture: "refusedPicture", slide_render: "refusedRender" } as const;

/** The server gives a stable reason beside its English sentence, for the app language to word. */
function refusalText({ reason, slide }: Refusal) {
  if (!reason || !Object.hasOwn(REFUSALS, reason)) return null;
  const where = slide === undefined ? copy("thisSlide") : copy("refusedSlide", { slide });
  return copy(REFUSALS[reason as keyof typeof REFUSALS], { where });
}

async function json<T>(response: Response): Promise<T> {
  if (response.ok) return (await response.json()) as T;
  const body = (await response.json().catch(() => ({}))) as Refusal;
  const message = refusalText(body) ?? body.error ?? `HTTP ${response.status}`;
  throw body.changed ? new SlideChangedError(message, body.changed) : new Error(message);
}

/** A read that never reached the server (a dropped connection, Windows out of socket buffers) is
 * tried once more; an answer from the server, an error too, is not. */
async function fetchAgain(input: string): Promise<Response> {
  try {
    return await fetch(input);
  } catch (e) {
    if (!(e instanceof TypeError)) throw e;
    await new Promise((resolve) => setTimeout(resolve, 300));
    return fetch(input);
  }
}

export async function getSlideParts(
  threadId: string, path: string, index: number, expected?: string | null,
  canvas?: { width: number; height: number },
) {
  const query = canvas ? "&include_selection=true" : "";
  const read = await json<SlideParts & { selection?: Parameters<typeof slideGroups>[0] }>(
    await fetchAgain(`${url(threadId, index, "parts")}?path=${encodeURIComponent(path)}${query}`),
  );
  if (expected !== undefined && expected !== read.version) {
    throw new SlideChangedError("This slide changed. Reopen the presentation to review it before editing.", "slide");
  }
  const groups = canvas && read.kind === "page" && read.selection
    ? slideGroups(read.selection, canvas, async (revision, key, change) =>
        json<SavedSlide & { key: string | null }>(await fetch(url(threadId, index, "icon"), {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...change, path, version: read.version, revision, key }),
        })),
      )
    : null;
  return { ...read, groups };
}

export const saveSlideSource = async (threadId: string, path: string, index: number, source: string, version: string, removed: string[] = []) =>
  json<SavedSlide>(
    await fetch(url(threadId, index, "source"), {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path, source, version, removed_ids: removed }),
    }),
  );

/** Stores a picture in the deck's assets; returns its `src` and size in px. */
export async function uploadSlidePicture(threadId: string, path: string, index: number, version: string, file: File, signal?: AbortSignal) {
  const form = new FormData();
  form.append("path", path);
  form.append("file", file);
  form.append("index", String(index));
  form.append("version", version);
  const response = await fetch(`/api/threads/${encodeURIComponent(threadId)}/slides/assets`, { method: "POST", body: form, signal });
  return json<{ src: string; width: number; height: number; sha256: string; format: string }>(response);
}

/** One change to a slide made outside the editor (its notes, transition, background): the
 * slide is read, changed and saved in one go. */
export async function editSlide(threadId: string, path: string, index: number, version: string | null, edit: (doc: Document) => void,
  record: (version: string, edit: { index: number; text: string }, fingerprint?: string) => () => void,
) {
  const read = await getSlideParts(threadId, path, index, version);
  const doc = parseSection(read.source);
  edit(doc);
  const source = writeSection(doc);
  const acknowledge = record(read.version, { index, text: source }, read.draftFingerprint);
  const result = await saveSlideSource(threadId, path, index, source, read.version);
  acknowledge();
  return result;
}

export type Arrange =
  | { action: "insert"; index: number; source: string }
  | { action: "duplicate" | "delete"; index: number }
  | { action: "move"; index: number; to: number };

/** A new, copied, moved or deleted slide; returns the index of the slide to show. */
export const arrangeSlides = async (threadId: string, path: string, version: string, change: Arrange) =>
  json<SlideSave & { index: number }>(
    await fetch(`/api/threads/${encodeURIComponent(threadId)}/slides/arrange`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path, version, ...change }),
    }),
  );

/** Who made the change an undo or a redo would take back or bring back; null where none. */
export interface SlideHistory {
  undo: "coscribe" | "you" | null;
  redo: "coscribe" | "you" | null;
}

const historyUrl = (threadId: string) => `/api/threads/${encodeURIComponent(threadId)}/slides/history`;

export const stepSlideHistory = async (threadId: string, path: string, version: string, action: "undo" | "redo" | "discard") =>
  json<SlideSave & SlideHistory>(
    await fetch(historyUrl(threadId), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path, version, action }),
    }),
  );

export const getDesignSystem = async (threadId: string, path: string) =>
  json<DesignSystem>(await fetch(`/api/threads/${encodeURIComponent(threadId)}/slides/design-system?path=${encodeURIComponent(path)}`));
