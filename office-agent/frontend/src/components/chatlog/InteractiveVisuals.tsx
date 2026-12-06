import type { ToolOrApprovalItem } from "./types";
import { CalculationVisual } from "./InteractiveCalculations";
import { ContentVisual } from "./InteractiveContent";
import { GeometryVisual } from "./InteractiveGeometry";
import { LearningVisual } from "./InteractiveLearning";
import { object, word } from "./interactiveData";
import { VisualExport } from "./VisualExport";
import { useRef } from "react";
import "./interactiveVisuals.css";

const views = new Map([
  ["matrix", GeometryVisual], ["eigenvector", GeometryVisual], ["trajectory", GeometryVisual],
  ["receptive_field", CalculationVisual], ["receptive_comparison", CalculationVisual], ["coin", CalculationVisual], ["bayes", CalculationVisual],
  ["forgetting", CalculationVisual], ["interest", CalculationVisual],
  ["quiz", LearningVisual], ["timer", LearningVisual], ["checklist", LearningVisual], ["steps", LearningVisual], ["timeline", LearningVisual],
  ["board", ContentVisual], ["diagram", ContentVisual], ["chart", ContentVisual],
]);

const exportable = new Set(["matrix", "eigenvector", "trajectory", "receptive_field", "receptive_comparison", "coin", "forgetting", "interest", "diagram", "chart"]);

function VisualCard({ title, kind, settings }: { title: string; kind: string; settings: Record<string, unknown> }) {
  const body = useRef<HTMLDivElement>(null);
  const View = views.get(kind);
  if (!View) return null;
  return <section className="interactive-visual chat-chart" aria-label={title} data-visual-kind={kind}>
    <header className="visual-header">
      <h3>{title}</h3>
      {exportable.has(kind) && <VisualExport title={title} body={body} receptive={kind === "receptive_field" ? settings : undefined} />}
    </header>
    <div className="visual-body" ref={body}>
      <View kind={kind} settings={settings} />
    </div>
  </section>;
}

export function InteractiveVisuals({ items }: { items: ToolOrApprovalItem[] }) {
  return items.map((item) => {
    if (item.toolName !== "ShowInteractiveVisual" || item.isError) return null;
    const result = object(item.result);
    if (result?.version !== 1) return null;
    const kind = word(result.kind, 40);
    const title = word(result.title, 160);
    const settings = object(result.settings);
    return title && settings && views.has(kind)
      ? <VisualCard key={item.id} title={title} kind={kind} settings={settings} />
      : null;
  });
}
