import { chat } from "../../lib/chatCopy";
import type { FilePlace } from "../../lib/viewers";
import { placeOf } from "./findingsReport";
import type { CardList } from "./toolCard";

type ChangeKind = "added" | "removed" | "changed";

interface DocumentChange {
  change: ChangeKind;
  where: Record<string, unknown>;
  before?: string;
  after?: string;
  notShown: boolean;
}

/** CompareDocuments' result: the two files, the counts and the listed changes. */
export interface CompareReport {
  before: string;
  after: string;
  added: number;
  removed: number;
  changed: number;
  changes: DocumentChange[];
  notListed: number;
}

const asRecord = (value: unknown): Record<string, unknown> | null =>
  value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : null;

const count = (value: unknown) => (typeof value === "number" && Number.isInteger(value) && value > 0 ? value : 0);

function documentChange(value: unknown): DocumentChange | null {
  const item = asRecord(value);
  const where = asRecord(item?.where);
  const kind = item?.change;
  if (!item || !where || (kind !== "added" && kind !== "removed" && kind !== "changed")) return null;
  return {
    change: kind,
    where,
    before: typeof item.before === "string" && item.before ? item.before : undefined,
    after: typeof item.after === "string" && item.after ? item.after : undefined,
    notShown: typeof item.not_shown === "string" && item.not_shown.trim() !== "",
  };
}

/** The report in a CompareDocuments result, or null for a result of another shape (an error's text). */
export function readCompareReport(result: unknown): CompareReport | null {
  let body: Record<string, unknown> | null;
  try {
    body = typeof result === "string" ? asRecord(JSON.parse(result)) : asRecord(result);
  } catch {
    return null;
  }
  if (!body || typeof body.before !== "string" || typeof body.after !== "string" || !Array.isArray(body.changes)) return null;
  return {
    before: body.before,
    after: body.after,
    added: count(body.added),
    removed: count(body.removed),
    changed: count(body.changed),
    changes: body.changes.map(documentChange).filter((item): item is DocumentChange => item !== null),
    notListed: count(body.changes_not_listed),
  };
}

/** Which file a change's place is in, and where in it: a removed item's place is in the earlier
 * file, every other one in the later. Null where no viewer can open the place (a Word paragraph). */
export function changePlace(report: CompareReport, item: DocumentChange): { path: string; place: FilePlace } | null {
  const place = placeOf(item.where);
  return place ? { path: item.change === "removed" ? report.before : report.after, place } : null;
}

/** A change's place in words: "Slide 3", "Data!B4", "Paragraph 2", "Table 1, row 3". */
export function changeLabel(where: Record<string, unknown>): string {
  const slide = count(where.slide);
  if (slide) return chat("locationSlide", { n: slide });
  if (typeof where.sheet === "string" && where.sheet) {
    return typeof where.cell === "string" && where.cell ? `${where.sheet}!${where.cell}` : chat("locationSheet", { sheet: where.sheet });
  }
  const table = count(where.table);
  if (table) return count(where.row) ? chat("locationRow", { table, row: count(where.row) }) : chat("locationTable", { n: table });
  const paragraph = count(where.paragraph);
  return paragraph ? chat("locationParagraph", { n: paragraph }) : chat("locationFile");
}

const MARK = { added: "mark_added", removed: "mark_removed", changed: "mark_changed" } as const;

/** The report as a card's list: each change by its place, with the words it took out and put in. */
export function compareList(report: CompareReport): CardList {
  const counts = [
    report.changed && chat("count_changed", { count: report.changed }),
    report.added && chat("count_added", { count: report.added }),
    report.removed && chat("count_removed", { count: report.removed }),
  ].filter(Boolean);
  return {
    before: [{ text: counts.length ? counts.join(chat("listSeparator")) : chat("same"), tone: "muted" }],
    rows: report.changes.map((item) => ({
      name: changeLabel(item.where),
      open: changePlace(report, item) ?? undefined,
      note: chat(MARK[item.change]),
      lines: [
        ...(item.before ? [{ text: item.before, tone: item.after ? "struck" as const : "muted" as const }] : []),
        ...(item.after ? [{ text: item.after }] : []),
        ...(item.notShown ? [{ text: chat("compareFurtherDifferences"), tone: "muted" as const }] : []),
      ],
    })),
    after: report.notListed > 0 ? [chat("notListed", { count: report.notListed })] : [],
  };
}
