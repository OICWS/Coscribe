import { visibleNumber } from "./visibleNumber";
/** A Doc's chart block drawn as SVG: a fenced `chart` block whose first line is the kind (`bar`, `line` or `pie`)
 * and an optional title, and whose other lines are a pipe table (category column, then one column per series).
 * The server parses the same text (`tools/office/doc/chart.py`); a block this cannot draw is shown as its source. */

export interface Chart {
  kind: "bar" | "line" | "pie";
  title: string;
  categories: string[];
  series: { name: string; values: number[] }[];
}

const cells = (line: string) =>
  line
    .trim()
    .replace(/^\||(?<!\\)\|$/g, "")
    .split(/(?<!\\)\|/)
    .map((cell) => cell.replace(/\\\|/g, "|").trim());

const isSeparator = (row: string[]) => row.every((cell) => /^:?-{2,}:?$/.test(cell));

/** A comma counts only where it groups thousands: "12,5" is refused, not read as 125 (as the server does). */
const NUMBER = /^[+-]?(\d{1,3}(,\d{3})+(\.\d*)?|\d+(\.\d*)?|\.\d+)(e[+-]?\d+)?$/i;
const toNumber = (cell: string) => (NUMBER.test(cell) ? Number(cell.replace(/,/g, "")) : NaN);

/** The chart a block holds, or a short sentence that says why it is not one. */
export function parseChart(block: string): Chart | string {
  const lines = block.trim().split(/\r\n?|\n/);
  const body = /^(```|~~~)/.test(lines[lines.length - 1].trim()) ? lines.slice(1, -1) : lines.slice(1);
  const [first = "", ...data] = body.filter((line) => line.trim());
  const kind = first.trim().split(/\s+/)[0]?.toLowerCase();
  if (kind !== "bar" && kind !== "line" && kind !== "pie") return "The first line of a chart is bar, line or pie, then a title.";
  const rows = data.map(cells);
  if (rows.length > 1 && isSeparator(rows[1])) rows.splice(1, 1);
  if (rows.length < 2 || rows[0].length < 2) return "A chart needs a header row and a data row, with a category column and a data column.";
  const [header, ...rest] = rows;
  if (rest.some((row) => row.slice(header.length).some(Boolean))) return "A chart's row has more cells than its header row.";
  const series = header.slice(1).map((name, i) => ({ name, values: rest.map((row) => toNumber(row[i + 1] ?? "")) }));
  if (series.some((s) => s.values.some((v) => Number.isNaN(v)))) return "A chart's data cells must be numbers.";
  if (kind === "pie" && series.length > 1) return "A pie chart has one data column besides the category column.";
  return { kind, title: first.trim().slice(kind.length).trim(), categories: rest.map((row) => row[0]), series };
}

const COLORS = ["#4f6ef7", "#12a88a", "#f59f00", "#e0508a", "#8a63e8", "#6b7280"];
const W = 640;
const H = 300;
const esc = (text: string) => text.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c] ?? c);
const num = (value: number) => visibleNumber(value, Math.abs(value) >= 1000 ? 1 : 2);

function legend(names: string[]): string {
  if (names.length < 2) return "";
  return names.map((name, i) => `<g transform="translate(${70 + i * 130},${H - 10})"><rect width="10" height="10" y="-9" rx="2" fill="${COLORS[i % COLORS.length]}"/><text x="16" fill="currentColor" font-size="12">${esc(name)}</text></g>`).join("");
}

/** Five or so round ticks over `low`..`high`, as Word's own axis picks them. */
function scale(low: number, high: number): { min: number; max: number; step: number } {
  const span = high - low || Math.abs(high) || 1;
  const rough = span / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= rough) ?? 10 * power;
  const min = Math.floor(low / step) * step;
  return { min, max: Math.max(Math.ceil(high / step) * step, min + step), step };
}

function axes(chart: Chart, fromZero: boolean): { y: (v: number) => number; grid: string } {
  const values = chart.series.flatMap((s) => s.values);
  // A bar's length is its value, so bars stand on zero; a line shows change, so its axis fits the data.
  const low = fromZero ? Math.min(0, ...values) : Math.min(...values);
  const high = fromZero ? Math.max(0, ...values) : Math.max(...values);
  const { min, max, step } = scale(low, high);
  const top = 34;
  const bottom = H - 44;
  const y = (v: number) => bottom - ((v - min) / (max - min)) * (bottom - top);
  const ticks = Array.from({ length: Math.round((max - min) / step) + 1 }, (_, i) => min + step * i);
  // As many decimals as tell one tick from the next.
  const digits = Math.max(0, 1 - Math.floor(Math.log10(step)));
  const grid = ticks
    .map((v) => `<line x1="60" x2="${W - 10}" y1="${y(v)}" y2="${y(v)}" stroke="currentColor" stroke-opacity="0.12"/><text x="54" y="${y(v) + 4}" text-anchor="end" fill="currentColor" fill-opacity="0.6" font-size="11">${visibleNumber(Math.abs(v) < step / 2 ? 0 : v, digits)}</text>`)
    .join("");
  return { y, grid };
}

function bars(chart: Chart): string {
  const { y, grid } = axes(chart, true);
  const slot = (W - 80) / chart.categories.length;
  // The room between bars shrinks with them, so many bars keep a width.
  const bar = Math.min(40, (slot * 0.7) / chart.series.length);
  const marks = chart.categories
    .map((category, c) => {
      const left = 60 + slot * c + (slot - bar * chart.series.length) / 2;
      const rects = chart.series.map((s, i) => `<rect x="${left + bar * i}" y="${Math.min(y(s.values[c]), y(0))}" width="${bar - Math.min(2, bar * 0.25)}" height="${Math.abs(y(s.values[c]) - y(0))}" rx="2" fill="${COLORS[i % COLORS.length]}"><title>${esc(s.name)}: ${num(s.values[c])}</title></rect>`).join("");
      return `${rects}<text x="${60 + slot * c + slot / 2}" y="${H - 28}" text-anchor="middle" fill="currentColor" font-size="12">${esc(category)}</text>`;
    })
    .join("");
  return grid + marks;
}

function lines(chart: Chart): string {
  const { y, grid } = axes(chart, false);
  const step = (W - 80) / chart.categories.length;
  const x = (c: number) => 60 + step * c + step / 2;
  const paths = chart.series
    .map((s, i) => {
      const color = COLORS[i % COLORS.length];
      const points = s.values.map((v, c) => `${x(c)},${y(v)}`).join(" ");
      return `<polyline points="${points}" fill="none" stroke="${color}" stroke-width="2.5" stroke-linejoin="round"/>${s.values.map((v, c) => `<circle cx="${x(c)}" cy="${y(v)}" r="3.5" fill="${color}"><title>${esc(s.name)}: ${num(v)}</title></circle>`).join("")}`;
    })
    .join("");
  const labels = chart.categories.map((category, c) => `<text x="${x(c)}" y="${H - 28}" text-anchor="middle" fill="currentColor" font-size="12">${esc(category)}</text>`).join("");
  return grid + paths + labels;
}

function pie(chart: Chart): string {
  const values = chart.series[0].values.map((v) => Math.max(0, v));
  const total = values.reduce((a, b) => a + b, 0) || 1;
  const cx = 150;
  const cy = 160;
  const r = 100;
  let angle = -Math.PI / 2;
  const slices = values
    .map((v, i) => {
      if (!v) return "";
      const next = angle + (v / total) * Math.PI * 2;
      const large = next - angle > Math.PI ? 1 : 0;
      const d = v / total > 0.9999 ? `M${cx - r},${cy}a${r},${r} 0 1,0 ${2 * r},0a${r},${r} 0 1,0 ${-2 * r},0` : `M${cx},${cy}L${cx + r * Math.cos(angle)},${cy + r * Math.sin(angle)}A${r},${r} 0 ${large} 1 ${cx + r * Math.cos(next)},${cy + r * Math.sin(next)}Z`;
      angle = next;
      return `<path d="${d}" fill="${COLORS[i % COLORS.length]}" stroke="var(--bg)" stroke-width="2"><title>${esc(chart.categories[i])}: ${num(v)}</title></path>`;
    })
    .join("");
  const key = chart.categories.map((category, i) => `<g transform="translate(300,${70 + i * 24})"><rect width="12" height="12" y="-10" rx="2" fill="${COLORS[i % COLORS.length]}"/><text x="20" fill="currentColor" font-size="13">${esc(category)} · ${num(values[i])}</text></g>`).join("");
  return slices + key;
}

/** The chart as an SVG string; every text in it is escaped. */
export function chartSvg(chart: Chart): string {
  const body = chart.kind === "bar" ? bars(chart) : chart.kind === "line" ? lines(chart) : pie(chart);
  const title = chart.title ? `<text x="${W / 2}" y="20" text-anchor="middle" fill="currentColor" font-size="14" font-weight="600">${esc(chart.title)}</text>` : "";
  const key = chart.kind === "pie" ? "" : legend(chart.series.map((s) => s.name));
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(chart.title || `${chart.kind} chart`)}" xmlns="http://www.w3.org/2000/svg">${title}${body}${key}</svg>`;
}
