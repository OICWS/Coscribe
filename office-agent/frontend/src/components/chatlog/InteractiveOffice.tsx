import { chat } from "../../lib/chatCopy";
import { useContext, useState } from "react";
import { ThreadIdContext } from "../threadContext";
import { openMentioned, ViewFile } from "./contexts";
import { decimal } from "./InteractiveControls";
import { list, object, word, type Settings } from "./interactiveData";

const finite = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && Math.abs(value) <= 1e100;

type Metric = { label: string; value: string; unit: string; period: string; note: string; change?: number; better: "up" | "down" };

export function readMetrics(settings: Settings): Metric[] | null {
  const items = list(settings.items, 8).flatMap((entry) => {
    const item = object(entry);
    const label = word(item?.label, 80);
    const value = finite(item?.value) ? decimal(item.value, 6) : word(item?.value, 40);
    if (!item || !label || !value) return [];
    return [{ label, value, unit: word(item.unit, 20), period: word(item.period, 60), note: word(item.note, 200),
      change: finite(item.change) ? item.change : undefined, better: item.better === "down" ? "down" as const : "up" as const }];
  });
  return items.length ? items : null;
}

export function MetricCards({ items }: { items: Metric[] }) {
  return <dl className="visual-metrics">{items.map((item, i) => {
    const tone = item.change === undefined || item.change === 0 ? "flat"
      : (item.change > 0) === (item.better === "up") ? "good" : "bad";
    return <div key={i}>
      <dt>{item.label}{item.period && <span> · {item.period}</span>}</dt>
      <dd>{item.value}{item.unit && <small> {item.unit}</small>}</dd>
      {item.change !== undefined && <dd className="visual-change" data-tone={tone}>
        <span aria-hidden="true">{item.change > 0 ? "▲" : item.change < 0 ? "▼" : "■"}</span>
        {` ${item.change > 0 ? "+" : ""}${decimal(item.change, 1)}%`}
        <span className="sr-only">{tone === "good" ? chat("better") : tone === "bad" ? chat("worse") : ""}</span>
      </dd>}
      {item.note && <dd className="visual-note">{item.note}</dd>}
    </div>;
  })}</dl>;
}

type Comparison = { options: string[]; rows: { label: string; values: string[]; best?: number }[]; recommended?: number; note: string };

const index = (value: unknown, size: number) =>
  typeof value === "number" && Number.isInteger(value) && value >= 0 && value < size ? value : undefined;

export function readComparison(settings: Settings): Comparison | null {
  const options = list(settings.options, 4).map((entry) => word(entry, 60));
  if (options.length < 2 || options.some((name) => !name)) return null;
  const rows = list(settings.rows, 12).flatMap((entry) => {
    const row = object(entry);
    const label = word(row?.label, 80);
    const values = list(row?.values, options.length).map((value) => word(value, 160));
    return row && label && values.length === options.length ? [{ label, values, best: index(row.best, options.length) }] : [];
  });
  if (!rows.length) return null;
  return { options, rows, recommended: index(settings.recommended, options.length), note: word(settings.note, 300) };
}

export function ComparisonTable({ data }: { data: Comparison }) {
  return <div className="visual-stack">
    <div className="chat-chart-scroll"><table className="visual-table visual-comparison">
      <thead><tr><th scope="col"><span className="sr-only">{chat("criterion")}</span></th>{data.options.map((name, i) =>
        <th key={i} scope="col" data-recommended={i === data.recommended || undefined}>
          {name}{i === data.recommended && <span className="visual-badge">{chat("recommended")}</span>}
        </th>)}</tr></thead>
      <tbody>{data.rows.map((row, i) => <tr key={i}>
        <th scope="row">{row.label}</th>
        {row.values.map((value, j) => <td key={j} data-best={j === row.best || undefined}>
          {value}{j === row.best && <span className="visual-best"> ✓<span className="sr-only"> {chat(chat("best"))}</span></span>}
        </td>)}
      </tr>)}</tbody>
    </table></div>
    {data.note && <p className="visual-note">{data.note}</p>}
  </div>;
}

const SEVERITIES = ["high", "medium", "low", "info"] as const;
type Severity = (typeof SEVERITIES)[number];
const SEVERITY_LABEL = { high: "high", medium: "medium", low: "low", info: "note" } as const;
const SEVERITY_ICON: Record<Severity, string> = { high: "!", medium: "▲", low: "●", info: "i" };
type Findings = { items: { severity: Severity; title: string; location: string; detail: string }[]; path: string; summary: string };

export function readFindings(settings: Settings): Findings | null {
  const items = list(settings.items, 30).flatMap((entry) => {
    const item = object(entry);
    const title = word(item?.title, 160);
    const severity = SEVERITIES.find((name) => name === item?.severity) ?? "info";
    return item && title ? [{ severity, title, location: word(item.location, 80), detail: word(item.detail, 400) }] : [];
  });
  return items.length ? { items, path: word(settings.path, 400), summary: word(settings.summary, 300) } : null;
}

export function FindingsList({ data }: { data: Findings }) {
  const view = useContext(ViewFile);
  const threadId = useContext(ThreadIdContext);
  const [filter, setFilter] = useState<Severity | "all">("all");
  const counts = SEVERITIES.map((name) => [name, data.items.filter((item) => item.severity === name).length] as const)
    .filter(([, count]) => count > 0);
  const shown = data.items.filter((item) => filter === "all" || item.severity === filter);
  const open = view && data.path ? () => openMentioned(view, threadId, data.path) : undefined;
  return <div className="visual-stack">
    {data.summary && <p>{data.summary}</p>}
    {counts.length > 1 && <div className="visual-actions visual-segmented" role="group" aria-label={chat("filterFindings")}>
      <button type="button" aria-pressed={filter === "all"} onClick={() => setFilter("all")}>{chat("allFindings", { count: data.items.length })}</button>
      {counts.map(([name, count]) => <button key={name} type="button" aria-pressed={filter === name}
        onClick={() => setFilter(name)}>{chat(SEVERITY_LABEL[name])} {count}</button>)}
    </div>}
    <ul className="visual-findings">{shown.map((item, i) => <li key={i} data-severity={item.severity}>
      <span className="visual-severity" aria-hidden="true">{SEVERITY_ICON[item.severity]}</span>
      <div>
        <strong>{item.title}</strong>
        <span className="sr-only"> ({chat(SEVERITY_LABEL[item.severity])})</span>
        {item.detail && <p>{item.detail}</p>}
      </div>
      {item.location && (open
        ? <button type="button" className="visual-location" title={chat("openFile")} onClick={open}>{item.location}</button>
        : <span className="visual-location">{item.location}</span>)}
    </li>)}</ul>
  </div>;
}
