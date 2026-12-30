import { copy } from "./copy";
import {
  CHART_TYPES,
  NUMBER_FORMATS,
  axisTitle,
  chartTitle,
  chartType,
  isStacked,
  seriesOf,
  setAxisTitle,
  setChartTitle,
  setChartType,
  setLabels,
  setLegend,
  setSeriesColour,
  setStacked,
  setValueAxisSetting,
  showsLabels,
  showsLegend,
  valueAxisSetting,
  type Axis,
  type ValueAxisKey,
} from "../../lib/slideChart";
import type { DesignSystem } from "../../lib/slideText";
import { ColourField, MenuField, Row, Section, Segmented, field } from "./PropertyRows";
import type { EditorSelection } from "./SlideTextProperties";

const onOff = () => [
  { value: "on", title: copy("on"), icon: <span className="text-xs">{copy("on")}</span> },
  { value: "off", title: copy("off"), icon: <span className="text-xs">{copy("off")}</span> },
];

/** A native chart's properties: what the .pptx chart carries and the engine writes into it. */
export function ChartProperties({ selection, design }: { selection: EditorSelection; design: DesignSystem | null }) {
  const { element: chart, edit } = selection;
  const type = chartType(chart);
  // Horizontal bars swap which data role belongs to each physical axis.
  const horizontalAxis: Axis = type === "bar" ? "value" : "category";
  const verticalAxis: Axis = type === "bar" ? "category" : "value";
  const title = chartTitle(chart);
  const redraw = (change: (el: Element) => void) => edit(change, true);
  /** A text field applied on Enter or blur; empty clears the setting. */
  const text = (label: string, value: string, apply: (el: Element, value: string) => void, placeholder?: string) => (
    <label className={field}>
      <input
        aria-label={label}
        className="h-full min-w-0 flex-1 bg-transparent outline-none"
        defaultValue={value}
        key={value}
        placeholder={placeholder}
        onBlur={(e) => e.target.value !== value && redraw((el) => apply(el, e.target.value))}
        onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
      />
    </label>
  );
  const setting = (key: ValueAxisKey) => {
    const value = valueAxisSetting(chart, key);
    return typeof value === "number" || typeof value === "string" ? String(value) : "";
  };
  const bound = (key: "minimum" | "maximum", label: string) =>
    text(label, setting(key), (el, v) => setValueAxisSetting(el, key, v.trim() !== "" && Number.isFinite(Number(v)) ? Number(v) : null), copy("auto"));
  const axisTitleRow = (axis: Axis, label: string) => (
    <Row label={label}>{text(label, axisTitle(chart, axis), (el, v) => setAxisTitle(el, axis, v))}</Row>
  );
  const format = setting("number_format");
  const toggle = (label: string, on: boolean, apply: (el: Element, on: boolean) => void) => (
    <Segmented label={label} value={on ? "on" : "off"} choices={onOff()} onChange={(v) => redraw((el) => apply(el, v === "on"))} />
  );
  return (
    <>
      <Section title={copy("chart")}>
        {type && (
          <Row label={copy("type")}>
            <MenuField
              label={copy("chartType")}
              value={copy(CHART_TYPES.find((t) => t.value === type)!.label)}
              entries={CHART_TYPES.map((t) => ({ label: copy(t.label), onSelect: () => redraw((el) => setChartType(el, t.value)) }))}
            />
          </Row>
        )}
        {(type === "column" || type === "bar") && <Row label={copy("stacked")}>{toggle(copy("stacked"), isStacked(chart), setStacked)}</Row>}
        <Row label={copy("title")}>{text(copy("chartTitle"), title, (el, v) => setChartTitle(el, v))}</Row>
        <Row label={copy("legend")}>{toggle(copy("legend"), showsLegend(chart), setLegend)}</Row>
        <Row label={copy("dataLabels")}>{toggle(copy("dataLabels"), showsLabels(chart), setLabels)}</Row>
      </Section>
      {type !== null && (
        <Section title={copy("axes")}>
          {axisTitleRow(horizontalAxis, copy("horizontalAxisTitle"))}
          {axisTitleRow(verticalAxis, copy("verticalAxisTitle"))}
          <Row label={copy("min")}>{bound("minimum", copy("minimum"))}</Row>
          <Row label={copy("max")}>{bound("maximum", copy("maximum"))}</Row>
          <Row label={copy("format")}>
            <MenuField
              label={copy("numberFormat")}
              value={format ? NUMBER_FORMATS.find((f) => f.value === format)?.label ?? format : copy("automaticFormat")}
              entries={NUMBER_FORMATS.map((f) => ({ label: f.value === null ? copy("automaticFormat") : f.label, checked: f.value === (format || null), onSelect: () => redraw((el) => setValueAxisSetting(el, "number_format", f.value)) }))}
            />
          </Row>
        </Section>
      )}
      <Section title={copy("seriesColours")}>
        {seriesOf(chart).map((s, i) => (
          <Row key={i} label={s.name.length > 10 ? `${s.name.slice(0, 9)}…` : s.name}>
            <ColourField label={copy("seriesColour", { name: s.name })} value={s.colour} colours={design?.palette ?? []} onPick={(c) => redraw((el) => setSeriesColour(el, i, c))} />
          </Row>
        ))}
      </Section>
    </>
  );
}
