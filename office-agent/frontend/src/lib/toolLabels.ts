import { capitalize, connectorLabel } from "./runLabels";
// Generated from src/coscribe/tool_titles.py by scripts/gen_tool_titles.py.
import TOOL_TITLES from "./toolTitles.gen.json";
import TOOL_ORIGINS from "./toolOrigins.gen.json";

const WORD_LABELS: Record<string, string> = {
  pdf: "PDF",
  xlsx: "Excel",
  docx: "Word",
  pptx: "PowerPoint",
  python: "Python",
  node: "Node",
  xml: "XML",
  url: "URL",
  csv: "CSV",
  mcp: "MCP",
};

/** A built-in tool's title ("read_xlsx" -> "ReadSpreadsheet"); any other id spelled out
 * ("edit_xlsx_cells" -> "Edit Excel cells"). */
export function toolLabel(name: string): string {
  const titles: Record<string, string> = TOOL_TITLES;
  const title = Object.hasOwn(titles, name) ? titles[name] : undefined;
  if (title) return title;
  const words = name.split("_").filter(Boolean);
  return capitalize(words.map((w) => (Object.hasOwn(WORD_LABELS, w) ? WORD_LABELS[w] : w)).join(" "));
}

/** The snake_case id a renamed tool had (decision 0063). What reads a tool's kind from the shape
 * of its id ("read_", "_docx_") reads it from this, which does not move when the tool does. */
export function originalToolId(name: string): string {
  const origins: Record<string, string> = TOOL_ORIGINS;
  return Object.hasOwn(origins, name) ? origins[name] : name;
}

/** The connector a connector tool came from: its tools are named "<connector>_<tool>". */
export function connectorOfTool(tool: string): string {
  const server = tool.split("_")[0] ?? "";
  return server && server !== tool ? connectorLabel(server) : "";
}

/** A connector tool without its connector's prefix: "gmail_search_messages" -> "Search messages". */
export function connectorToolLabel(tool: string): string {
  const server = tool.split("_")[0] ?? "";
  return toolLabel(server && server !== tool ? tool.slice(server.length + 1) : tool);
}
