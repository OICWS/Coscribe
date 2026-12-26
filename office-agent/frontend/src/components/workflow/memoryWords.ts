import { taskFieldsText } from "../../lib/taskFieldsCopy";
import type { MemoryEntry } from "../../types/workflow";

// What a task remembers between runs (decision 0034), as a person reads and edits it: a list one
// item per line, everything else as written.

export const MEMORY_TYPE_LABEL: Record<MemoryEntry["type"], string> = {
  get text() { return taskFieldsText("text"); },
  get number() { return taskFieldsText("number"); },
  get date() { return taskFieldsText("date"); },
  get list() { return taskFieldsText("list"); },
};

function itemText(item: unknown): string {
  return typeof item === "string" ? item : JSON.stringify(item);
}

/** Text a bare line can't carry: a line break, spaces at an end, or what would read as JSON. */
const needsQuotes = (text: string) => text === "" || text !== text.trim() || /[\r\n]|^["[{]/.test(text);
const READS_AS_VALUE = /^(-?\d.*|true|false|null)$/;

/** A list, one line per item. Text is quoted where it has to be, and where another item of the
 * list is the number or true/false that would look the same. */
function itemLines(items: unknown[]): string[] {
  const values = new Set(items.filter((item) => typeof item !== "string").map(itemText));
  return items.map((item) =>
    typeof item === "string" && (needsQuotes(item) || values.has(item)) ? JSON.stringify(item) : itemText(item),
  );
}

function lineItem(line: string): unknown {
  if (!/^["[{]/.test(line)) return line;
  try {
    const item = JSON.parse(line) as unknown;
    // Quotes a person typed around plain words are part of the words.
    return typeof item === "string" && !needsQuotes(item) && !READS_AS_VALUE.test(item) ? line : item;
  } catch {
    return line;
  }
}

/** The value as text to edit: a list one item per line. */
export function memoryText(value: unknown, type: MemoryEntry["type"]): string {
  if (value === null || value === undefined) return "";
  if (type === "list" && Array.isArray(value)) return itemLines(value).join("\n");
  return typeof value === "string" ? value : JSON.stringify(value);
}

/** What edited text keeps, given the value it was made from: a list line left as it was keeps its
 * item, number or text. An emptied list is an empty list; anything else emptied is forgotten (null). */
export function memoryFromText(text: string, type: MemoryEntry["type"], was: unknown = null): unknown {
  if (text === memoryText(was, type)) return was ?? null;
  const trimmed = text.trim();
  if (!trimmed) return type === "list" ? [] : null;
  if (type === "number") return Number.isFinite(Number(trimmed)) ? Number(trimmed) : trimmed;
  if (type !== "list") return trimmed;
  const items: unknown[] = Array.isArray(was) ? was : [];
  const before = new Map(itemLines(items).map((line, i) => [line, items[i]]));
  return trimmed
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => (before.has(line) ? before.get(line) : lineItem(line)));
}

const PREVIEW_ITEMS = 3;

/** One line for the task page: "12 items: a, b, c, …". */
export function memoryPreview(value: unknown): string {
  if (value === null || value === undefined || value === "") return taskFieldsText("nothingYet");
  if (Array.isArray(value)) {
    if (value.length === 0) return taskFieldsText("noItemsYet");
    const shown = value.slice(0, PREVIEW_ITEMS).map(itemText).join(", ");
    const more = value.length > PREVIEW_ITEMS ? ", …" : "";
    return taskFieldsText("memoryItems", { count: value.length, shown, more });
  }
  return itemText(value);
}

/** Who kept the value: a person, or a run that finished. */
export function keptBy(by: string): string {
  return by === "you" ? taskFieldsText("setByYou") : taskFieldsText("keptByARun");
}
