import { copy } from "./artifactCopy";
import { formatDate, formatRelative, t } from "./i18n";
import { goToThread, startNewThread } from "./nav";
import { readStored, writeStored } from "./storage";

/** What coscribe makes that the Artifacts page lists. */
export type ArtifactKind = "slides" | "docs" | "design" | "dashboard";

/** What the Artifacts page lists: the kinds of file, and the person's design systems. */
export type PageKind = ArtifactKind | "design-system";

/** One artifact as the server lists it (`GET /api/artifacts`). */
export interface ArtifactSummary {
  id: string;
  path: string;
  /** Where the file is on disk. */
  location: string;
  name: string;
  kind: ArtifactKind;
  modified_at: string;
  /** A document's heading and its opening lines. */
  excerpt: { heading: string; text: string } | null;
}

/** A design system of the person's library, as the page shows it beside the files. It is a record,
 * not a file, so it has no path and the file actions do not apply to it. */
export interface SystemItem {
  id: string;
  name: string;
  kind: "design-system";
  modified_at: string;
  /** Its first colors, for the card to draw. */
  palette: string[];
}

export type PageItem = ArtifactSummary | SystemItem;

interface KindInfo {
  label: string;
  /** The kind's colour: its tile, its icon, its thumbnail's tint. */
  colour: string;
  /** What the message box asks for when "Make something new" picks this kind; null where
   * nothing can be made yet. */
  placeholder: string | null;
  badge: "Beta" | "New" | "Soon" | null;
}

const KIND_ORDER: ArtifactKind[] = ["docs", "slides", "design", "dashboard"];

export const KINDS: Record<ArtifactKind, KindInfo> = {
  docs: { get label() { return copy("docs"); }, colour: "var(--file-doc)", get placeholder() { return copy("docsHint"); }, badge: null },
  slides: { get label() { return copy("slides"); }, colour: "var(--file-slides)", get placeholder() { return copy("slidesHint"); }, badge: "Beta" },
  design: { get label() { return copy("design"); }, colour: "var(--file-design)", get placeholder() { return copy("designHint"); }, badge: "New" },
  dashboard: { get label() { return copy("dashboard"); }, colour: "var(--file-dashboard)", get placeholder() { return copy("dashboardHint"); }, badge: "New" },
};

/** Every kind the page offers, the design system last. */
export const PAGE_ORDER: PageKind[] = [...KIND_ORDER, "design-system"];

export const PAGE_KINDS: Record<PageKind, KindInfo> = {
  ...KINDS,
  "design-system": { get label() { return copy("brand"); }, colour: "var(--file-design-system)", get placeholder() { return copy("brandHint"); }, badge: null },
};

async function send<T>(url: string, method: string, body?: unknown): Promise<T> {
  const response = await fetch(url, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const failure = (await response.json().catch(() => null)) as { error?: string } | null;
    throw new Error(failure?.error ?? `HTTP ${response.status}`);
  }
  return (await response.json()) as T;
}

const artifactUrl = (id: string, action = "") => `/api/artifacts/${encodeURIComponent(id)}${action}`;

export const renameArtifact = (id: string, name: string) => send<ArtifactSummary>(artifactUrl(id, "/rename"), "POST", { name });
export const duplicateArtifact = (id: string) => send<ArtifactSummary>(artifactUrl(id, "/duplicate"), "POST");
export const deleteArtifact = (id: string) => send<unknown>(artifactUrl(id), "DELETE");
export const showArtifact = (id: string, reveal: boolean) => send<unknown>(artifactUrl(id, "/show"), "POST", { reveal });

/** The artifact a panel shows, or null when the file is not one coscribe made. */
export async function lookupArtifact(threadId: string, path: string): Promise<ArtifactSummary | null> {
  const response = await fetch(`/api/artifacts/lookup?thread_id=${encodeURIComponent(threadId)}&path=${encodeURIComponent(path)}`);
  return response.ok ? ((await response.json()) as ArtifactSummary) : null;
}

export async function listArtifacts(): Promise<ArtifactSummary[]> {
  const response = await fetch("/api/artifacts");
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return (await response.json()) as ArtifactSummary[];
}

export const artifactId = (item: PageItem) => item.id;

/** A design page, served inside a sandbox; the time keeps a changed page from showing stale. */
export const designUrl = (item: ArtifactSummary) => `/api/artifacts/${item.id}/content?v=${encodeURIComponent(item.modified_at)}`;

/** The same page by the conversation and path a panel shows it with. */
/** A Design page as its frame loads it; `scheme` serves it light or dark whatever the computer's setting. */
export const designFileUrl = (threadId: string, path: string, version: string, scheme?: "light" | "dark") =>
  `/api/threads/${encodeURIComponent(threadId)}/design?path=${encodeURIComponent(path)}&v=${encodeURIComponent(version)}${scheme ? `&scheme=${scheme}` : ""}`;

/** The earliest of `times`, which name their own time zones: 03:00 in Tokyo is before 22:00 the day
 * before in Los Angeles. One that is no time counts only when none is. */
export function oldestTime(times: string[]): string | undefined {
  const at = (time: string) => Date.parse(time) || Infinity;
  return times.reduce<string | undefined>((oldest, time) => (oldest === undefined || at(time) < at(oldest) ? time : oldest), undefined);
}

/** A dashboard's datasets as its panel shows them; 404 for a page that is not a dashboard. */
export interface DashboardInfo {
  datasets: { id: string; title: string; source: string | null; updated: string | null; rows: number }[];
  error: string | null;
}

export async function dashboardInfo(threadId: string, path: string): Promise<DashboardInfo | null> {
  const response = await fetch(`/api/threads/${encodeURIComponent(threadId)}/dashboard?path=${encodeURIComponent(path)}`);
  return response.ok ? ((await response.json()) as DashboardInfo) : null;
}

/** The first slide of a deck, drawn by the server; the time keeps a changed deck from showing stale. */
export const thumbnailUrl = (item: ArtifactSummary) => `/api/artifacts/${item.id}/thumbnail?v=${encodeURIComponent(item.modified_at)}`;

/** The conversation to show an artifact in and its path there: the one that made it while it
 * exists, else a new one in the folders that one worked in. */
async function placeOf(item: ArtifactSummary): Promise<{ thread_id: string; path: string }> {
  const response = await fetch(`/api/artifacts/${item.id}/open`, { method: "POST" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return (await response.json()) as { thread_id: string; path: string };
}

// -- Pins and layout: kept in the browser, per person, not in the deck ---------------------------

const PINS_KEY = "coscribe.pinnedArtifacts";
const LAYOUT_KEY = "coscribe.artifactsLayout";

export function readPins(): Set<string> {
  try {
    const stored: unknown = JSON.parse(readStored(PINS_KEY) ?? "[]");
    return new Set(Array.isArray(stored) ? stored.filter((id): id is string => typeof id === "string") : []);
  } catch {
    return new Set();
  }
}

export function writePins(pins: ReadonlySet<string>): void {
  writeStored(PINS_KEY, JSON.stringify([...pins]));
}

export type Layout = "grid" | "list";

export const readLayout = (): Layout => (readStored(LAYOUT_KEY) === "list" ? "list" : "grid");
export const writeLayout = (layout: Layout): void => writeStored(LAYOUT_KEY, layout);

// -- What the page shows --------------------------------------------------------------------------

export interface Filters {
  tab: "all" | "pinned";
  kind: PageKind | null;
  query: string;
}

/** The artifacts to show: pinned ones first, then the newest. */
export function visibleArtifacts(items: PageItem[], pins: ReadonlySet<string>, filters: Filters): PageItem[] {
  const query = filters.query.trim().toLowerCase();
  const pinned = (item: PageItem) => pins.has(artifactId(item));
  return items
    .filter((item) => (filters.tab === "all" || pinned(item)) && (!filters.kind || item.kind === filters.kind))
    .filter((item) => !query || item.name.toLowerCase().includes(query))
    .sort((a, b) => Number(pinned(b)) - Number(pinned(a)) || b.modified_at.localeCompare(a.modified_at));
}

export function countsByKind(items: PageItem[]): Record<PageKind, number> {
  const counts: Record<PageKind, number> = { docs: 0, slides: 0, design: 0, dashboard: 0, "design-system": 0 };
  for (const item of items) counts[item.kind] += 1;
  return counts;
}

const sameDay = (a: Date, b: Date) => a.toDateString() === b.toDateString();

function dayTitle(date: Date, now: Date): string {
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (sameDay(date, now)) return t("today");
  if (sameDay(date, yesterday)) return t("yesterday");
  return formatDate(date, {
    month: "short",
    day: "numeric",
    ...(date.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}),
  });
}

/** The list layout's sections, in the order `visibleArtifacts` sorted them: the pinned ones, then
 * a section per day. */
export function dayGroups(items: PageItem[], pins: ReadonlySet<string>, now: Date): { title: string; items: PageItem[] }[] {
  const groups: { title: string; items: PageItem[] }[] = [];
  for (const item of items) {
    const title = pins.has(artifactId(item)) ? copy("pinned") : dayTitle(new Date(item.modified_at), now);
    const last = groups[groups.length - 1];
    if (last?.title === title) last.items.push(item);
    else groups.push({ title, items: [item] });
  }
  return groups;
}

/** "Edited 9m ago", "Edited 17h ago", then the day. */
export function editedLabel(iso: string, now: Date): string {
  const when = editedWhen(iso, now);
  return when ? t("editedAt", { when }) : "";
}

export function editedWhen(iso: string, now: Date): string {
  const date = new Date(iso);
  const minutes = Math.floor((now.getTime() - date.getTime()) / 60000);
  if (minutes < 1) return t("justNow");
  if (minutes < 60) return formatRelative(-minutes, "minute", "narrow");
  if (minutes < 24 * 60) return formatRelative(-Math.floor(minutes / 60), "hour", "narrow");
  const day = dayTitle(date, now);
  return day === t("yesterday") ? day.toLowerCase() : day;
}

/** What the page does with an artifact or a kind: `showFile` shows a file in its panel,
 * `startMade` is told the conversation that starts for a kind, whose first message makes one, and
 * `openSystem` shows the design systems in Settings (a system to edit, or null for a new one). */
export function artifactActions(
  showFile: (threadId: string, path: string) => void,
  startMade: (threadId: string, kind: PageKind) => void,
  openSystem: (id: string | null) => void,
) {
  return {
    /** Opens it in a conversation, with the file in its panel; a design system in Settings.
     * False when the file can no longer be opened. */
    open: async (item: PageItem): Promise<boolean> => {
      if (item.kind === "design-system") {
        openSystem(item.id);
        return true;
      }
      const place = await placeOf(item).catch(() => null);
      if (place === null) return false;
      showFile(place.thread_id, place.path);
      goToThread(place.thread_id);
      return true;
    },
    /** A new conversation whose first message is to make the kind; a design system opens the blank
     * form unless the person asked to describe it. */
    make: (kind: PageKind, describe = false) => (kind === "design-system" && !describe ? openSystem(null) : startMade(startNewThread(), kind)),
  };
}
