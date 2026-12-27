/** A waiting call's arguments as plain "name: value" lines, so the
 * transcript never has to show the JSON the wire carries. Pure, so the rules
 * are unit-tested; the component only draws what this returns. */

export interface FieldLine {
  /** `null` for an item of a list, which has no name of its own. */
  name: string | null;
  /** The value, when it is a scalar; `null` for a nested object or list. */
  value: string | null;
  /** The indented lines of a nested object or list. */
  children: FieldLine[];
}

const MAX_DEPTH = 6;

function scalar(value: unknown): string | null {
  if (value === null || value === undefined) return "none";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean" || typeof value === "bigint") return String(value);
  return null;
}

function lineOf(name: string | null, value: unknown, depth: number): FieldLine {
  const text = scalar(value);
  if (text !== null) return { name, value: text, children: [] };
  if (depth >= MAX_DEPTH) return { name, value: JSON.stringify(value), children: [] };
  const children = linesOf(value, depth + 1);
  return children.length > 0 ? { name, value: null, children } : { name, value: "none", children: [] };
}

function linesOf(value: unknown, depth: number): FieldLine[] {
  if (Array.isArray(value)) return value.map((item) => lineOf(null, item, depth));
  if (typeof value === "object" && value !== null) {
    return Object.entries(value).map(([key, item]) => lineOf(key, item, depth));
  }
  return [lineOf(null, value, depth)];
}

/** A call's arguments, one line per argument. */
export function describeArgs(args: Record<string, unknown>): FieldLine[] {
  return linesOf(args, 0);
}
