import { looksOnly, scriptFiles } from "./fileMentions";
import { filesCopy } from "./filesCopy";
import { originalToolId } from "./toolLabels";
import { isDocx, isXlsx } from "./viewers";

type Write = { toolName: string; arguments: Record<string, unknown>; result?: unknown; isError?: boolean };
type Result = { path?: string; receipt?: Record<string, unknown>; error?: unknown };
const strings = (value: unknown): value is string[] => Array.isArray(value) && value.every((v) => typeof v === "string");
const normalized = (value: unknown) => typeof value === "string" ? value.replaceAll("\\", "/").replace(/^\.\//, "") : "";

function notice(summary: string, warnings: string[] = [], related: string[] = []) {
  return { summary, warnings, detail: [summary, ...warnings, ...related].join(" · ") };
}

// A replayed result can be JSON, or plain text when the write failed.
function parse(raw: unknown): Result {
  try { return (typeof raw === "string" ? JSON.parse(raw) : raw) ?? {}; }
  catch { return {}; }
}

/** A later refusal supersedes a success. A guarded copy belongs only to its returned path. */
export function documentNotice(items: (Write | { kind: string })[], path: string) {
  if (!isDocx(path) && !isXlsx(path)) return null;
  const key = normalized(path);
  const matches = (name: unknown) => normalized(name) === key;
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
    const { receipt } = result;
    if (script && !destination) {
      // Untargeted scripts can change several files even on a nonzero exit.
      if (receipt?.outcome === "unverified" && strings(receipt.unverified) && receipt.unverified.some(matches))
        return notice(filesCopy("saveFileChanged"), [filesCopy("saveNotVerified")]);
      if (scriptFiles(result).some(matches)) return null;
      continue;
    }
    if (!matches(result.path || destination)) continue;
    if (receipt?.outcome === "pending") return notice(filesCopy("saveUnconfirmed"));
    if (item.isError || result.error || receipt?.outcome === "refused" || (Array.isArray(receipt?.collateral) && receipt.collateral.length))
      return notice(filesCopy("saveRefused"));
    if (!receipt || (script && receipt.outcome !== "verified")) return null;
    const { requested, allowed_consequences: related = [], unverified = [], new_errors: errors = [] } = receipt;
    if (!strings(requested) || !strings(related) || !strings(unverified)) return null;
    const changed = requested.join(", ") || filesCopy(related.length ? "saveRelatedOnly" : "saveNoChanges");
    const warnings = [];
    if (isXlsx(path) && strings(errors) && errors.length)
      warnings.push(filesCopy("saveNewErrors", { count: errors.length, list: errors.join(", ") }));
    if (unverified.length) warnings.push(filesCopy("saveNotVerifiedList", { list: unverified.join(", ") }));
    return notice(`${filesCopy("saveSaved")} · ${changed}`, warnings, related);
  }
  return null;
}
