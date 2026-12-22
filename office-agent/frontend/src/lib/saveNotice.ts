import { looksOnly } from "./fileMentions";
import { originalToolId } from "./toolLabels";
import { isDocx, isXlsx } from "./viewers";
import { filesCopy } from "./filesCopy";

type Receipt = {
  requested?: string[];
  allowed_consequences?: string[];
  collateral?: string[];
  unverified?: string[];
  new_errors?: string[];
  outcome?: string;
};

export function saveNotice(
  label: string, { requested = [], allowed_consequences: related = [], unverified = [], new_errors: newErrors = [] }: Receipt,
) {
  const fields = requested.map((item) => item.replace(/^(text|fill) (slide [0-9]+) (.+)$/, "$1 on $2, $3"));
  const changed = fields.join(", ") || filesCopy(related.length ? "saveRelatedOnly" : "saveNoChanges");
  const summary = `${label} · ${changed}`;
  const warning = [
    newErrors.length ? filesCopy("saveNewErrors", { count: newErrors.length, list: newErrors.join(", ") }) : "",
    unverified.length ? filesCopy("saveNotVerifiedList", { list: unverified.join(", ") }) : "",
  ].filter(Boolean).join(" · ");
  const detail = [summary, warning, ...related].filter(Boolean).join(" · ");
  return { summary, warning, detail };
}

type Write = { toolName: string; arguments: Record<string, unknown>; result?: unknown; isError?: boolean };
type Result = { path?: string; files_written?: string[]; receipt?: Receipt; error?: unknown };
const strings = (value: unknown): value is string[] => Array.isArray(value) && value.every((v) => typeof v === "string");
const normalized = (value: unknown) => typeof value === "string" ? value.replaceAll("\\", "/").replace(/^\.\//, "") : "";

function parse(result: unknown): Result {
  try {
    if (typeof result === "string") result = JSON.parse(result);
  } catch {
    return {};
  }
  return (result ?? {}) as Result;
}

/** Call it while rendering, so its words follow the current language.
 * Excel and Word previews are read-only. Their saves come from the thread's tool results.
 * A copy belongs to its returned destination. A later failed write supersedes a success. */
export function documentNotice(items: (Write | { kind: string })[], path: string) {
  if (!isDocx(path) && !isXlsx(path)) return null;
  const key = normalized(path);
  for (let i = items.length - 1; i >= 0; i--) {
    const item = items[i];
    if (!("toolName" in item) || item.result === undefined || looksOnly(item.toolName)) continue;
    const tool = originalToolId(item.toolName);
    const script = tool === "run_python_script" || tool === "run_node_script";
    // Edit and MultiEdit delegate Word paths to the same verified paragraph writer.
    const wordEdit = isDocx(path) && (tool === "edit_file" || tool === "edit_file_batch");
    const native = wordEdit || /(?:^|_)(docx|xlsx)(?:_|$)/.test(tool) || tool === "InsertWordDesign";
    const destination = item.arguments.output_path || item.arguments.path;
    if (!script && !native) {
      if (tool === "write_file" && normalized(destination) === key) return null;
      continue;
    }
    const result = parse(item.result);
    const receipt = result.receipt;
    if (script && !destination) {
      // An untargeted script may list several changed paths, even on a nonzero exit.
      if (receipt?.outcome === "unverified" && strings(receipt.unverified) && receipt.unverified.some((file) => normalized(file) === key)) {
        const summary = filesCopy("saveFileChanged");
        const warning = filesCopy("saveNotVerified");
        return { summary, warning, detail: `${summary} · ${warning}` };
      }
      if (strings(result.files_written) && result.files_written.some((file) => normalized(file) === key)) return null;
      continue;
    }
    if (normalized(result.path || destination) !== key) continue;
    if (receipt?.outcome === "pending") return { summary: filesCopy("saveUnconfirmed"), warning: "", detail: filesCopy("saveUnconfirmed") };
    if (item.isError || result.error || receipt?.outcome === "refused" || receipt?.collateral?.length) {
      return { summary: filesCopy("saveRefused"), warning: "", detail: filesCopy("saveRefused") };
    }
    if (!receipt || (script && receipt.outcome !== "verified")) return null;
    const { requested, allowed_consequences = [], unverified = [] } = receipt;
    if (!strings(requested) || !strings(allowed_consequences) || !strings(unverified)) return null;
    const new_errors = isXlsx(path) && strings(receipt.new_errors) ? receipt.new_errors : [];
    return saveNotice(filesCopy("saveSaved"), { requested, allowed_consequences, unverified, new_errors });
  }
  return null;
}
