import { chat } from "../../lib/chatCopy";
import type { FilePlace } from "../../lib/viewers";
import { baseName } from "../../lib/fileMentions";
import { placeOf } from "./findingsReport";
import type { CardList } from "./toolCard";

/** One file's hits in a Grep result: its matches (content mode) or how many (count mode). */
interface GrepFile {
  path: string;
  matches: { where: Record<string, unknown>; text: string }[];
  count?: number;
}

/** Grep's result as the chat lists it: the files with their matches, and what was left out. */
export interface GrepReport {
  files: GrepFile[];
  truncated: boolean;
  notSearched?: string;
  /** The files that hold more than was searched. */
  partlySearched?: string[];
  skipped: number;
}

const asRecord = (value: unknown): Record<string, unknown> | null =>
  value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : null;

function fileOf(files: GrepFile[], path: string): GrepFile {
  const last = files.at(-1);
  if (last?.path === path) return last;
  const file: GrepFile = { path, matches: [] };
  files.push(file);
  return file;
}

/** The report in a Grep result, or null for a result of another shape (an error's text). */
export function readGrepReport(result: unknown): GrepReport | null {
  let body: Record<string, unknown> | null;
  try {
    body = typeof result === "string" ? asRecord(JSON.parse(result)) : asRecord(result);
  } catch {
    return null;
  }
  const list = body?.matches ?? body?.files ?? body?.counts;
  if (!body || !Array.isArray(list)) return null;
  const files: GrepFile[] = [];
  for (const entry of list) {
    if (typeof entry === "string") {
      fileOf(files, entry);
      continue;
    }
    const item = asRecord(entry);
    if (!item || typeof item.path !== "string") continue;
    const { path, text, count, before: _before, after: _after, ...where } = item;
    const file = fileOf(files, path);
    if (typeof count === "number") file.count = count;
    else file.matches.push({ where, text: typeof text === "string" ? text : "" });
  }
  return {
    files,
    truncated: body.truncated === true,
    notSearched: typeof body.not_searched === "string" ? body.not_searched : undefined,
    partlySearched: Array.isArray(body.partly_searched) ? body.partly_searched.filter((path) => typeof path === "string") : [],
    skipped: Array.isArray(body.skipped) ? body.skipped.length : 0,
  };
}

/** Where a match is, in words: "Slide 3", "Page 2", "Data!B4", "Paragraph 5", "Line 12". */
export function matchLabel(where: Record<string, unknown>): string {
  const place = placeOf(where);
  if (place?.slide) return chat("locationSlide", { n: place.slide });
  if (place?.page) return chat("locationPage", { n: place.page });
  if (place?.sheet) return typeof where.cell === "string" && where.cell ? `${place.sheet}!${where.cell}` : place.sheet;
  if (typeof where.paragraph === "number") return chat("locationParagraph", { n: where.paragraph });
  if (typeof where.table === "number") return typeof where.row === "number" ? chat("locationRow", { table: where.table, row: where.row }) : chat("locationTable", { n: where.table });
  return typeof where.line === "number" ? chat("locationLine", { n: where.line }) : chat("match");
}

/** Where a click on a match opens its file: at the slide, page or cell; at a Word paragraph's or
 * table's text, which the preview finds; a line opens the file at its start. */
export function matchPlace(where: Record<string, unknown>, text: string): FilePlace | undefined {
  const place = placeOf(where);
  if (place) return place;
  return (typeof where.paragraph === "number" || typeof where.table === "number") && text.trim() ? { text } : undefined;
}

/** The report as a card's list: a row for each file, and its matches under it. */
export function grepList(report: GrepReport): CardList {
  const partly = report.partlySearched ?? [];
  return {
    before: report.files.length === 0 ? [{ text: chat(partly.length > 0 ? "noMatchesInPart" : "noMatches"), tone: "muted" }] : [],
    rows: report.files.map((file) => {
      const count = file.count ?? file.matches.length;
      return {
        name: baseName(file.path),
        open: { path: file.path },
        note: count > 0 ? chat("matches", { count }) : undefined,
        rows: file.matches.map((match) => ({
          name: matchLabel(match.where),
          open: { path: file.path, place: matchPlace(match.where, match.text) },
          note: match.text,
        })),
      };
    }),
    after: [
      ...(report.truncated ? [chat("moreMatches")] : []),
      ...(report.notSearched ? [chat("unsearched", { where: report.notSearched })] : []),
      ...(partly.length > 0 ? [chat("partlySearched", { files: partly.map(baseName).join(", ") })] : []),
      ...(report.skipped > 0 ? [chat("skippedFiles", { count: report.skipped })] : []),
    ],
  };
}
