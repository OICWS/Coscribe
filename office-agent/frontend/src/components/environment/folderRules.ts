import { connectorLabel } from "../../lib/runLabels";
import { panelsText } from "../../lib/taskPanelsCopy";
import { toolLabel } from "../../lib/toolLabels";

const RULE = /^([A-Za-z0-9_*-]+)(?:\((.*)\))?$/;

/** A permission rule from a folder's settings.json in words: "write_file(docs/*)" -> "Write
 * in docs/". A tool keeps its name in every language, as in the Rules page. Null where it reads no better than as written, so the card shows it as code. */
export function ruleSentence(rule: string): string | null {
  const match = RULE.exec(rule.trim());
  if (!match) return null;
  const [, name, argument] = match;
  if (name.endsWith("*")) {
    if (argument !== undefined) return null;
    const words = name.slice(0, -1).split("_").filter(Boolean);
    if (words.length === 0) return null;
    const [first, ...rest] = words;
    const action = rest.length ? `${connectorLabel(first)} ${toolLabel(rest.join("_")).toLowerCase()}` : first;
    return panelsText("anyAction", { v1: action });
  }
  const label = toolLabel(name);
  if (argument === undefined || argument === "*") return label;
  const open = argument.endsWith("*");
  const text = open ? argument.slice(0, -1).trimEnd() : argument;
  if (!text) return label;
  if (name.includes("command")) return panelsText(open ? "runCommandsStarting" : "runCommand", { v1: text });
  if (open && text.endsWith("/")) return panelsText("toolInFolder", { v1: label, v2: text });
  return panelsText("toolWith", { v1: label, v2: argument });
}
