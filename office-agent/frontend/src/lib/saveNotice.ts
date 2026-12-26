import { looksOnly, scriptFiles } from "./fileMentions";
import { filesCopy } from "./filesCopy";
import { originalToolId } from "./toolLabels";
import { isDocx, isXlsx } from "./viewers";

type Write = { toolName: string; arguments: Record<string, unknown>; result?: unknown; isError?: boolean };
const strings = (value: unknown): value is string[] => Array.isArray(value) && value.every((v) => typeof v === "string");
const normalized = (value: unknown) => typeof value === "string" ? value.replaceAll("\\", "/").replace(/^\.\//, "") : "";

function notice(summary: string, warnings: string[] = [], related: string[] = []) {
  return { summary, warnings, detail: [summary, ...warnings, ...related].join(" · ") };
}

// A replayed result can be JSON, or plain text when the write failed.
function parse(raw: unknown): Record<string, unknown> & { receipt?: Record<string, unknown> } {
  try { return (typeof raw === "string" ? JSON.parse(raw) : raw) ?? {}; }
  catch { return {}; }
}

/** A later refusal supersedes a success. A guarded copy belongs only to its returned path. */
export function saveReceipt(items: (Write | { kind: string })[], path: string) {
  if (!isDocx(path) && !isXlsx(path)) return null;
  const matches = (name: unknown) => normalized(name) === normalized(path);
  for (let i = items.length - 1; i >= 0; i--) {
    const item = items[i];
    if (!("toolName" in item) || item.result === undefined || looksOnly(item.toolName)) continue;
    const tool = originalToolId(item.toolName);
    const script = tool === "run_python_script" || tool === "run_node_script";
    const wordEdit = isDocx(path) && (tool === "edit_file" || tool === "edit_file_batch");
    const destination = item.arguments.output_path || item.arguments.path;
    if (tool === "write_file" && matches(destination)) return null;
    if (!script && !wordEdit && !/(?:^|_)(docx|xlsx)(?:_|$)/.test(tool) && tool !== "InsertWordDesign") continue;
    const result = parse(item.result);
    const { receipt, lost_if_saved_over_original: losses } = result;
    if (script && !destination) {
      // Untargeted scripts can change several files even on a nonzero exit.
      if (receipt?.outcome === "unverified" && strings(receipt.unverified) && receipt.unverified.some(matches))
        return "saveFileChanged" as const;
      if (scriptFiles(result).some(matches)) return null;
      continue;
    }
    if (!matches(result.path || destination)) continue;
    const { outcome, output_sha256: digest } = receipt ?? {};
    if (outcome === "pending") return "saveUnconfirmed" as const;
    if (item.isError || result.error || outcome === "refused" || outcome === "error") return "saveRefused" as const;
    const copy = isXlsx(path) && result.saved_as_copy === true && (tool === "write_xlsx_cells" || tool === "modify_xlsx");
    if (copy && (!result.path || !normalized(item.arguments.path) || matches(item.arguments.path) || (outcome && outcome !== "verified") ||
      typeof digest !== "string" || !/^[a-f0-9]{64}$/i.test(digest))) return "saveUnconfirmed" as const;
    if (!copy && Array.isArray(receipt?.collateral) && receipt.collateral.length) return "saveRefused" as const;
    if (!receipt || (script && receipt.outcome !== "verified")) return null;
    const { requested, allowed_consequences: related = [], unverified = [], new_errors: errors = [] } = receipt;
    if (!strings(requested) || !strings(related) || !strings(unverified)) return null;
    const lost = result.lost_in_copy ?? (strings(losses) && losses.length ? losses : receipt.collateral);
    return { copy, requested, related, unverified, errors: isXlsx(path) && strings(errors) ? errors : [], lost: copy && strings(lost) ? lost : [] };
  }
  return null;
}

/** A detached viewer can change language without receiving a new save. */
export function formatReceipt(receipt: ReturnType<typeof saveReceipt>) {
  if (!receipt) return null;
  if (typeof receipt === "string") return notice(filesCopy(receipt), receipt === "saveFileChanged" ? [filesCopy("saveNotVerified")] : []);
  const { copy, requested, related, unverified, errors, lost } = receipt;
  const changed = requested.join(", ") || filesCopy(related.length ? "saveRelatedOnly" : "saveNoChanges");
  const warnings = [];
  if (errors.length) warnings.push(filesCopy("saveNewErrors", { count: errors.length, list: errors.join(", ") }));
  if (unverified.length) warnings.push(filesCopy("saveNotVerifiedList", { list: unverified.join(", ") }));
  if (lost.length) warnings.push(filesCopy("saveCopyLoss", { list: lost.join(", ") }));
  return notice(`${filesCopy(copy ? "saveCopy" : "saveSaved")} · ${changed}`, warnings, related);
}

export const documentNotice = (...args: Parameters<typeof saveReceipt>) => formatReceipt(saveReceipt(...args));
