import { useId, useState } from "react";
import { ChatPlot, type PlotData } from "./ChatPlot";
import { decimal, Presets } from "./InteractiveControls";
import { list, object, word, words, type Settings } from "./interactiveData";

function readPlot(settings: Settings): PlotData | null {
  const labels = words(settings.labels, 120);
  if (!Array.isArray(settings.labels) || labels.length !== settings.labels.length || labels.length === 0) return null;
  const style = settings.style === "stacked" || settings.style === "bar" ? settings.style : "line";
  if ((style !== "line" && labels.length > 24) || (style === "line" && labels.length < 2)) return null;
  const supplied = list(settings.series, 4);
  const series = supplied.flatMap((entry) => {
    const item = object(entry);
    const name = word(item?.name, 120);
    const values: unknown = item?.values;
    if (!name || !Array.isArray(values) || values.length !== labels.length
      || !values.every((n): n is number => typeof n === "number" && Number.isFinite(n) && Math.abs(n) <= 1e100)) return [];
    return [{ name, values, display: values.map((n) => decimal(n, 6)) }];
  });
  if (series.length !== supplied.length || series.length === 0) return null;
  const reference = settings.reference;
  return { kind: style === "line" ? "line" : "bar", stacked: style === "stacked", labels, series, percent: false,
    reference: typeof reference === "number" && Number.isFinite(reference) && Math.abs(reference) <= 1e100 ? reference : undefined };
}

function GeneratedChart({ chart, settings }: { chart: PlotData; settings: Settings }) {
  const [mode, setMode] = useState("chart");
  const [hidden, setHidden] = useState<Set<number>>(() => new Set());
  return <div className="visual-stack">
    <div className="visual-toolbar">
      <span>{word(settings.unit, 50)}{settings.sample === true && " · Illustrative data"}</span>
      <Presets values={[{ value: "chart", label: "Chart" }, { value: "table", label: "Table" }]}
        segmented selected={mode} onSelect={setMode} />
    </div>
    {mode === "chart" ? <>
      <div className="chat-chart-legend visual-plot-legend">{chart.series.map((item, i) =>
        <button key={i} type="button" aria-pressed={!hidden.has(i)}
          disabled={!hidden.has(i) && chart.series.length - hidden.size === 1} onClick={() => {
            setHidden((previous) => {
              const next = new Set(previous);
              if (!next.delete(i)) next.add(i);
              return next;
            });
          }}><span className={`chat-chart-swatch chat-chart-series-${i}`} />{item.name}</button>)}
        {chart.reference !== undefined && <small>Dashed reference: {decimal(chart.reference)}</small>}
      </div>
      <ChatPlot chart={chart} hidden={hidden} />
    </> : <div className="chat-chart-scroll"><table className="visual-table"><thead><tr>
      <th scope="col">Category</th>{chart.series.map((item, i) => <th key={i} scope="col">{item.name}</th>)}
    </tr></thead><tbody>{chart.labels.map((label, i) => <tr key={i}><th scope="row">{label}</th>
      {chart.series.map((item, j) => <td key={j}>{item.display[i]}</td>)}</tr>)}</tbody></table></div>}
  </div>;
}

function TopicBoard({ settings }: { settings: Settings }) {
  const [selected, setSelected] = useState("");
  const groups = list(settings.groups, 6).flatMap((entry) => {
    const item = object(entry);
    const label = word(item?.label, 100);
    const items = list(item?.items, 12).flatMap((entry) => {
      const item = object(entry);
      const name = word(item?.label ?? entry, 160);
      return name ? [{ name, detail: word(item?.detail) }] : [];
    });
    return label && items.length ? [{ label, items }] : [];
  });
  return <div className="visual-stack">
    <div className="visual-board">{groups.map((group, i) => (
      <section key={i}><h4>{group.label}</h4><ul>{group.items.map((item, j) => {
        const key = `${i}-${j}`;
        return <li key={key}>
          <button type="button" aria-pressed={key === selected}
            onClick={() => setSelected(selected === key ? "" : key)}>{item.name}</button>
          {key === selected && <p className="visual-note" role="status">{item.detail || group.label}</p>}
        </li>;
      })}</ul></section>
    ))}</div>
    {settings.sample === true && <p className="visual-note">Illustrative topics.</p>}
  </div>;
}

type DiagramNode = { id: string; label: string; detail: string };

function nodeLayout(nodes: DiagramNode[], center: string) {
  const anchor = nodes.find((node) => node.id === center);
  if (anchor) {
    const other = nodes.filter((node) => node !== anchor);
    const middle = Math.ceil(other.length / 2);
    const place = (group: DiagramNode[], x: number) => group.map((node, i) =>
      ({ ...node, x, y: (i + 1) * 100 / (group.length + 1) }));
    return [...place(other.slice(0, middle), 19), { ...anchor, x: 50, y: 50 },
      ...place(other.slice(middle), 81)];
  }
  const columns = Math.min(3, nodes.length);
  const rows = Math.ceil(nodes.length / columns);
  return nodes.map((node, i) => ({ ...node, x: (i % columns + 0.5) * 100 / columns,
    y: (Math.floor(i / columns) + 0.5) * 100 / rows }));
}

function Diagram({ settings }: { settings: Settings }) {
  const [focus, setFocus] = useState("");
  const arrow = useId();
  const nodes = list(settings.nodes, 12).flatMap((entry) => {
    const item = object(entry);
    const id = word(item?.id, 60);
    const label = word(item?.label, 120);
    return id && label ? [{ id, label, detail: word(item?.detail) }] : [];
  }).filter((node, i, all) => all.findIndex((entry) => entry.id === node.id) === i);
  const positioned = nodeLayout(nodes, word(settings.center, 60));
  const edges = list(settings.edges, 32).flatMap((entry) => {
    const edge = object(entry);
    const from = positioned.find((node) => node.id === edge?.from);
    const to = positioned.find((node) => node.id === edge?.to);
    if (!from || !to || from === to) return [];
    const dx = to.x - from.x;
    const dy = to.y - from.y;
    const length = Math.hypot(dx, dy);
    const inset = Math.min(8, length / 3);
    return [{ from, x: to.x - inset * dx / length, y: to.y - inset * dy / length }];
  });
  const selected = nodes.find((node) => node.id === focus);
  if (!nodes.length) return null;
  return <div className="visual-stack">
    <div className="visual-diagram" style={{ minHeight: Math.max(180, Math.ceil(nodes.length / 3) * 70) }}>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        <defs><marker id={arrow} markerWidth="5" markerHeight="5" refX="4" refY="2.5" orient="auto">
          <path d="M0,0 L5,2.5 L0,5 Z" fill="var(--muted)" />
        </marker></defs>
        {edges.map(({ from, x, y }, i) =>
          <line key={i} x1={from.x} y1={from.y} x2={x} y2={y} stroke="var(--muted)" strokeWidth=".35" markerEnd={`url(#${arrow})`} />)}
      </svg>
      {positioned.map((node) => <button key={node.id} type="button" aria-pressed={focus === node.id}
        onClick={() => setFocus(focus === node.id ? "" : node.id)}
        style={{ left: `${node.x}%`, top: `${node.y}%` }}>{node.label}</button>)}
    </div>
    {selected && <p className="visual-note" role="status"><strong>{selected.label}</strong>{selected.detail && ` · ${selected.detail}`}</p>}
  </div>;
}

export function ContentVisual({ kind, settings }: { kind: string; settings: Settings }) {
  if (kind === "diagram") return <Diagram settings={settings} />;
  if (kind === "board") return <TopicBoard settings={settings} />;
  if (kind === "chart") {
    const chart = readPlot(settings);
    return chart ? <GeneratedChart chart={chart} settings={settings} /> : null;
  }
  return null;
}
