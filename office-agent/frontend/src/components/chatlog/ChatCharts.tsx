import { useState } from "react";
import { ChatPlot } from "./ChatPlot";
import type { LogItem } from "../../state/reducer";
import { FileChip } from "./FileChip";
import "./chatCharts.css";

type Series = { name: string; range: string; values: number[]; display: string[] };
type Chart = {
  version: 1;
  kind: "bar" | "line";
  title: string;
  unit: string;
  percent: boolean;
  path: string;
  sheet: string;
  label_range: string;
  labels: string[];
  series: Series[];
};

const record = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const text = (value: unknown): value is string => typeof value === "string" && value.length <= 1024;
const strings = (value: unknown): value is string[] => Array.isArray(value) && value.every(text);
const range = (value: unknown): value is string =>
  typeof value === "string" && /^[A-Z]{1,3}\d{1,7}:[A-Z]{1,3}\d{1,7}$/.test(value);

function chartResult(value: unknown): value is Chart {
  if (!record(value) || value.version !== 1 || (value.kind !== "bar" && value.kind !== "line")) return false;
  if (!text(value.title) || !value.title.trim() || !text(value.unit) || !text(value.path)
    || !text(value.sheet) || !range(value.label_range) || typeof value.percent !== "boolean") return false;
  if (!Array.isArray(value.labels) || value.labels.length > 24
    || value.labels.length < (value.kind === "line" ? 2 : 1) || !strings(value.labels)) return false;
  const length = value.labels.length;
  return Array.isArray(value.series) && value.series.length >= 1 && value.series.length <= 4
    && value.series.every((series) => record(series) && text(series.name) && range(series.range)
      && Array.isArray(series.values) && series.values.length === length
      && series.values.every((n) => typeof n === "number" && Number.isFinite(n) && Math.abs(n) <= 1e100)
      && Array.isArray(series.display) && series.display.length === length && strings(series.display));
}

function ChartFigure({ chart }: { chart: Chart }) {
  const [hidden, setHidden] = useState(new Set<number>());
  const [view, setView] = useState<"chart" | "table">("chart");
  return (
    <figure className="chat-chart">
      <figcaption className="chat-chart-heading">
        <div>
          <div className="chat-chart-title">{chart.title}</div>
          {chart.unit && !chart.percent && <div className="chat-chart-unit">{chart.unit}</div>}
        </div>
        <div className="chat-chart-view" role="group" aria-label="Spreadsheet chart view">
          <button type="button" aria-pressed={view === "chart"} onClick={() => setView("chart")}>Chart</button>
          <button type="button" aria-pressed={view === "table"} onClick={() => setView("table")}>Table</button>
        </div>
      </figcaption>
      {view === "chart" ? (
        <>
          <ul className="chat-chart-legend">
            {chart.series.map((series, i) => (
              <li key={i}>
                <button type="button" aria-pressed={!hidden.has(i)} disabled={chart.series.length - hidden.size === 1 && !hidden.has(i)}
                  onClick={() => setHidden((prior) => {
                    const next = new Set(prior);
                    if (next.has(i)) next.delete(i);
                    else next.add(i);
                    return next;
                  })}>
                  <span aria-hidden="true" className={`chat-chart-swatch chat-chart-series-${i}`} />
                  {series.name}
                </button>
              </li>
            ))}
          </ul>
          <ChatPlot chart={chart} hidden={hidden} />
        </>
      ) : (
        <div className="chat-chart-table chat-chart-scroll">
          <table aria-label={chart.title}>
            <thead><tr>
              <th scope="col">Category <span>{chart.label_range}</span></th>
              {chart.series.map((series, i) => <th key={i} scope="col">{series.name} <span>{series.range}</span></th>)}
            </tr></thead>
            <tbody>{chart.labels.map((label, i) => (
              <tr key={i}>
                <th scope="row">{label}</th>
                {chart.series.map((series, j) => <td key={j}>{series.display[i]}</td>)}
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <footer className="chat-chart-footer">
        <span>Source</span> <FileChip path={chart.path} /> <span aria-hidden="true">·</span> {chart.sheet}
      </footer>
    </figure>
  );
}

export function ChatCharts({ items }: { items: LogItem[] }) {
  const charts = new Map<string, Chart>();
  for (const item of items) {
    if ((item.kind !== "tool" && item.kind !== "approval") || item.toolName !== "ShowSpreadsheetChart"
      || item.isError || !chartResult(item.result)) continue;
    const chart = item.result;
    const key = JSON.stringify([chart.kind, chart.title, chart.path, chart.sheet,
      chart.label_range, chart.series.map((series) => series.range)]);
    charts.set(key, chart);
  }
  return Array.from(charts, ([key, chart]) => <ChartFigure key={key} chart={chart} />);
}
