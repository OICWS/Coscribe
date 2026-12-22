import { chat } from "../../lib/chatCopy";
import { useRef, type ReactNode } from "react";
import type { LogItem } from "../../state/reducer";
import { Diagram, GeneratedChart, readBoard, readDiagram, readPlot, TopicBoard } from "./InteractiveContent";
import { readListItems, StepList } from "./InteractiveLists";
import { ComparisonTable, FindingsList, MetricCards, readComparison, readFindings, readMetrics } from "./InteractiveOffice";
import { object, word, type Settings } from "./interactiveData";
import { VisualExport } from "./VisualExport";
import "./interactiveVisuals.css";

/** Each kind reads its settings into what it draws, or null when it cannot draw them. */
function draw<T>(read: (settings: Settings) => T | null, view: (data: T, kind: string) => ReactNode) {
  return (settings: Settings, kind: string) => {
    const data = read(settings);
    return data === null ? null : () => view(data, kind);
  };
}

const VIEWS: Record<string, (settings: Settings, kind: string) => (() => ReactNode) | null> = {
  metrics: draw(readMetrics, (items) => <MetricCards items={items} />),
  comparison: draw(readComparison, (data) => <ComparisonTable data={data} />),
  findings: draw(readFindings, (data) => <FindingsList data={data} />),
  chart: draw(readPlot, (chart) => <GeneratedChart chart={chart} />),
  diagram: draw(readDiagram, (data) => <Diagram {...data} />),
  board: draw(readBoard, (groups) => <TopicBoard groups={groups} />),
  steps: draw(readListItems, (items, kind) => <StepList kind={kind} items={items} />),
  checklist: draw(readListItems, (items, kind) => <StepList kind={kind} items={items} />),
  timeline: draw(readListItems, (items, kind) => <StepList kind={kind} items={items} />),
};

const EXPORTABLE = new Set(["chart", "diagram"]);

type Visual = { title: string; kind: string; settings: Settings };

function readVisual(item: LogItem): Visual | null {
  if ((item.kind !== "tool" && item.kind !== "approval") || item.toolName !== "ShowInteractiveVisual"
    || item.isError || item.result === undefined) return null;
  const result = object(item.result);
  if (result?.version !== 1) return { title: "", kind: "", settings: {} };
  return { title: word(result.title, 160), kind: word(result.kind, 40), settings: object(result.settings) ?? {} };
}

/** Whether a finished visual call shows as a card (drawn, or as text when it cannot be drawn),
 * which then stands in for its tool row. */
export const showsVisualCard = (item: LogItem) => readVisual(item) !== null;

/** The readable leaves of a visual a client cannot draw (an older or newer kind, or settings it
 * cannot read), so the reply still carries what the visual said. */
function plainLines(value: unknown, path = "", out: string[] = []): string[] {
  if (out.length >= 40) return out;
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    out.push(path ? `${path}: ${String(value)}` : String(value));
  } else if (Array.isArray(value)) {
    value.forEach((entry, i) => plainLines(entry, path ? `${path} ${i + 1}` : String(i + 1), out));
  } else if (value && typeof value === "object") {
    for (const [key, entry] of Object.entries(value)) plainLines(entry, path ? `${path} · ${key}` : key, out);
  }
  return out;
}

function VisualCard({ visual }: { visual: Visual }) {
  const body = useRef<HTMLDivElement>(null);
  const render = VIEWS[visual.kind]?.(visual.settings, visual.kind);
  const title = visual.title || chat("visual");
  return <section className="interactive-visual chat-chart" aria-label={title} data-visual-kind={visual.kind || "unknown"}>
    <header className="visual-header">
      <h3>{title}</h3>
      {render && EXPORTABLE.has(visual.kind) && <VisualExport title={title} body={body} />}
    </header>
    <div className="visual-body" ref={body}>
      {render ? render() : <div className="visual-stack">
        <p className="visual-note">{chat("unsupportedVisual")}</p>
        <ul className="visual-plain">{plainLines(visual.settings).map((line, i) => <li key={i}>{line}</li>)}</ul>
      </div>}
    </div>
  </section>;
}

export function InteractiveVisuals({ items }: { items: LogItem[] }) {
  return items.map((item) => {
    const visual = readVisual(item);
    return visual ? <VisualCard key={item.id} visual={visual} /> : null;
  });
}
