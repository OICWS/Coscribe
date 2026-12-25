import { chat } from "../../lib/chatCopy";
import type { FilePlace } from "../../lib/viewers";
import type { CardList } from "./toolCard";

interface CheckFinding {
  severity: "error" | "warning";
  where: Record<string, unknown>;
  problem: string;
  evidence?: string;
  fix?: string;
}

/** CheckDocument's result, or ReviewWork's in the same shape: the file it checked, what ran, what
 * could not and why, its findings, and a reviewer's summary. */
export interface CheckReport {
  path: string;
  checked: string[];
  notChecked: [string, string][];
  findings: CheckFinding[];
  notListed: number;
  summary: string;
}

const asRecord = (value: unknown): Record<string, unknown> | null =>
  value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : null;

function parsed(result: unknown): Record<string, unknown> | null {
  if (typeof result !== "string") return asRecord(result);
  try {
    return asRecord(JSON.parse(result));
  } catch {
    return null;
  }
}

function finding(value: unknown): CheckFinding | null {
  const item = asRecord(value);
  const where = asRecord(item?.where);
  if (!item || !where || typeof item.problem !== "string") return null;
  return {
    severity: item.severity === "error" ? "error" : "warning",
    where,
    problem: item.problem,
    evidence: typeof item.evidence === "string" && item.evidence ? item.evidence : undefined,
    fix: typeof item.fix === "string" && item.fix ? item.fix : undefined,
  };
}

/** The report in a CheckDocument result, or null for a result of another shape (an error's text). */
export function readCheckReport(result: unknown): CheckReport | null {
  const body = parsed(result);
  if (!body || typeof body.path !== "string" || !Array.isArray(body.findings)) return null;
  const notChecked = asRecord(body.not_checked) ?? {};
  return {
    path: body.path,
    checked: Array.isArray(body.checked) ? body.checked.filter((name): name is string => typeof name === "string") : [],
    notChecked: Object.entries(notChecked).map(([name, why]) => [name, String(why)]),
    findings: body.findings.map(finding).filter((item): item is CheckFinding => item !== null),
    notListed: typeof body.findings_not_listed === "number" ? body.findings_not_listed : 0,
    summary: typeof body.summary === "string" ? body.summary : "",
  };
}

const count = (value: unknown) => (typeof value === "number" && Number.isInteger(value) && value > 0 ? value : undefined);

/** The first cell of a reference such as `B4`, `$B$4` or `B4:D9`, upper-cased; empty for anything else. */
function firstCell(reference: string): string {
  const match = /^\$?([A-Za-z]{1,3})\$?(\d+)/.exec(reference.trim());
  return match && Number(match[2]) > 0 ? `${match[1].toUpperCase()}${match[2]}` : "";
}

/** Where the viewer opens a finding, or null for one about the file as a whole (its fonts, its media). */
export function placeOf(where: Record<string, unknown>): FilePlace | null {
  const slide = count(where.slide);
  if (slide) return { slide };
  const page = count(where.page);
  if (page) return { page };
  if (typeof where.sheet === "string" && where.sheet) {
    const cell = typeof where.cell === "string" ? firstCell(where.cell) : "";
    return cell ? { sheet: where.sheet, cell } : { sheet: where.sheet };
  }
  return null;
}

/** A finding's place in words: "Slide 3", "Page 2", "Summary!B4", or the part it names. */
export function whereLabel(where: Record<string, unknown>): string {
  const place = placeOf(where);
  if (place?.slide) return chat("locationSlide", { n: place.slide });
  if (place?.page) return chat("locationPage", { n: place.page });
  if (place?.sheet) return typeof where.cell === "string" && where.cell ? `${place.sheet}!${where.cell}` : place.sheet;
  const part = typeof where.part === "string" && where.part ? where.part : chat("locationFile");
  return part.charAt(0).toUpperCase() + part.slice(1);
}

/** The report as a card's list. What could not be checked comes first, so it never reads as a pass. */
export function checkList(report: CheckReport): CardList {
  const errors = report.findings.filter((item) => item.severity === "error").length;
  const total = report.findings.length + report.notListed;
  return {
    before: [
      ...(report.summary ? [{ text: report.summary }] : []),
      {
        text: (total === 0 ? chat("allClear") : chat(errors ? "toFix" : "findings", { count: total, errors }))
          + (report.checked.length > 0 ? chat("checked", { names: report.checked.join(chat("listSeparator")) }) : ""),
        tone: "muted",
      },
      ...report.notChecked.map(([name, why]) => ({ text: chat("unchecked", { name, why }), tone: "muted" as const })),
    ],
    rows: report.findings.map((item) => {
      const place = placeOf(item.where);
      return {
        name: whereLabel(item.where),
        open: place && report.path ? { path: report.path, place } : undefined,
        dot: item.severity,
        text: item.problem,
        note: item.evidence && `(${item.evidence})`,
        lines: item.fix ? [{ text: chat("fix", { fix: item.fix }), tone: "muted" }] : [],
      };
    }),
    after: report.notListed > 0 ? [chat("notListed", { count: report.notListed })] : [],
  };
}
