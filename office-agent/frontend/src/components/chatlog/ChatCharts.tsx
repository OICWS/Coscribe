import { chat } from "../../lib/chatCopy";
import { useContext, useRef, useState } from "react";
import { ChatPlot, PiePlot } from "./ChatPlot";
import type { LogItem } from "../../state/reducer";
import { QuestionActionsContext } from "./contexts";
import { FileChip } from "./FileChip";
import { VisualExport } from "./VisualExport";
import "./chatCharts.css";

type Series = { name: string; range: string; values: number[]; display: string[] };
type Chart = {
  version: 1;
  kind: "bar" | "line" | "stacked" | "pie";
  title: string;
  unit: string;
  percent: boolean;
  path: string;
  sheet: string;
  label_range: string;
  labels: string[];
  series: Series[];
  grouped?: number;
};

const KINDS = ["bar", "line", "stacked", "pie"];
const MOST = { bar: 24, stacked: 24, pie: 8, line: 120 } as const;

const record = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const text = (value: unknown): value is string => typeof value === "string" && value.length <= 1024;
const strings = (value: unknown): value is string[] => Array.isArray(value) && value.every(text);
const range = (value: unknown): value is string =>
  typeof value === "string" && /^[A-Z]{1,3}\d{1,7}:[A-Z]{1,3}\d{1,7}$/.test(value);

function chartResult(value: unknown): value is Chart {
  if (!record(value) || value.version !== 1 || !KINDS.includes(value.kind as string)) return false;
  const kind = value.kind as Chart["kind"];
  if (!text(value.title) || !value.title.trim() || !text(value.unit) || !text(value.path)
    || !text(value.sheet) || !range(value.label_range) || typeof value.percent !== "boolean") return false;
  if (value.grouped !== undefined && !(typeof value.grouped === "number" && Number.isInteger(value.grouped))) return false;
  if (!Array.isArray(value.labels) || value.labels.length > MOST[kind]
    || value.labels.length < (kind === "line" ? 2 : 1) || !strings(value.labels)) return false;
  const length = value.labels.length;
  return Array.isArray(value.series) && value.series.length >= 1 && value.series.length <= (kind === "pie" ? 1 : 4)
    && value.series.every((series) => record(series) && text(series.name) && range(series.range)
      && Array.isArray(series.values) && series.values.length === length
      && series.values.every((n) => typeof n === "number" && Number.isFinite(n) && Math.abs(n) <= 1e100
        && (kind !== "pie" || n >= 0))
      && Array.isArray(series.display) && series.display.length === length && strings(series.display));
}

/** What the person asks for when they take a chat chart into a file: the model does the work with
 * its own tools, so the change goes through the same approvals as any other edit. */
function placeRequest(chart: Chart, where: "workbook" | "presentation" | "document") {
  const ranges = `labels ${chart.label_range}, series ${chart.series.map((series) => series.range).join(", ")}`;
  const source = `the ${chart.kind} chart "${chart.title}" from ${chart.path}, sheet "${chart.sheet}" (${ranges})`;
  if (where === "workbook") return `Add ${source} to that workbook as a native Excel chart beside its data.`;
  return `Add ${source} to a ${where === "presentation" ? "PowerPoint presentation" : "Word document"} as a native, editable chart. Ask me which file if it is not clear.`;
}

function ChartFigure({ chart }: { chart: Chart }) {
  const actions = useContext(QuestionActionsContext);
  const body = useRef<HTMLDivElement>(null);
  const [hidden, setHidden] = useState(new Set<number>());
  const [view, setView] = useState<"chart" | "table">("chart");
  const [asked, setAsked] = useState("");
  const ask = (where: "workbook" | "presentation" | "document") => {
    actions?.send(placeRequest(chart, where));
    setAsked(where);
  };
  return (
    <figure className="chat-chart">
      <figcaption className="chat-chart-heading">
        <div>
          <div className="chat-chart-title">{chart.title}</div>
          {chart.unit && !chart.percent && <div className="chat-chart-unit">{chart.unit}</div>}
        </div>
        <div className="chat-chart-tools">
          <div className="chat-chart-view" role="group" aria-label={chat("sheetChart")}>
            <button type="button" aria-pressed={view === "chart"} onClick={() => setView("chart")}>{chat("chart")}</button>
            <button type="button" aria-pressed={view === "table"} onClick={() => setView("table")}>{chat("table")}</button>
          </div>
          <VisualExport title={chart.title} body={body} />
        </div>
      </figcaption>
      <div ref={body}>
        {view === "chart" && chart.kind === "pie" ? (
          <PiePlot labels={chart.labels} values={chart.series[0].values} display={chart.series[0].display} />
        ) : view === "chart" ? (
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
            <ChatPlot chart={{ ...chart, kind: chart.kind === "line" ? "line" : "bar", stacked: chart.kind === "stacked" }} hidden={hidden} />
          </>
        ) : (
          <div className="chat-chart-table chat-chart-scroll">
            <table aria-label={chart.title}>
              <thead><tr>
                <th scope="col">{chat("category")} <span>{chart.label_range}</span></th>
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
      </div>
      {actions && (
        <div className="chat-chart-actions" role="group" aria-label={chat("useChart")}>
          <button type="button" disabled={!!asked} onClick={() => ask("workbook")}>{chat("toWorkbook")}</button>
          <button type="button" disabled={!!asked} onClick={() => ask("presentation")}>{chat("toSlides")}</button>
          <button type="button" disabled={!!asked} onClick={() => ask("document")}>{chat("toDoc")}</button>
        </div>
      )}
      <footer className="chat-chart-footer">
        <span>{chat("source")}</span> <FileChip path={chart.path} /> <span aria-hidden="true">·</span> {chart.sheet}
        {!!chart.grouped && <> <span aria-hidden="true">·</span> {chat("grouped", { count: chart.grouped, label: chart.labels[chart.labels.length - 1] })}</>}
      </footer>
    </figure>
  );
}

const chartOf = (item: LogItem): Chart | null =>
  (item.kind === "tool" || item.kind === "approval") && item.toolName === "ShowSpreadsheetChart"
    && !item.isError && chartResult(item.result) ? item.result : null;

/** Whether a finished call draws as a chart card, which then stands in for its tool row. */
export const showsChartCard = (item: LogItem) => chartOf(item) !== null;

export function ChatCharts({ items }: { items: LogItem[] }) {
  return items.map((item) => {
    const chart = chartOf(item);
    return chart ? <ChartFigure key={item.id} chart={chart} /> : null;
  });
}
