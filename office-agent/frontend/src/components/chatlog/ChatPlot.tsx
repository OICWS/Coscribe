import { formatNumber } from "../../lib/i18n";
import { chat } from "../../lib/chatCopy";
import { useEffect, useLayoutEffect, useRef, useState, type PointerEvent } from "react";

type PlotSeries = { name: string; values: number[]; display: string[] };
export type PlotData = {
  kind: "line" | "bar";
  labels: string[];
  series: PlotSeries[];
  percent: boolean;
  stacked?: boolean;
  reference?: number;
  axisBounds?: [number, number];
  zeroBaseline?: boolean;
};
type ActiveSeries = PlotSeries & { index: number };
type Scale = (value: number) => number;

function ticks(chart: PlotData, active: ActiveSeries[]) {
  if (chart.axisBounds) {
    const [start, end] = chart.axisBounds;
    return Array.from({ length: 5 }, (_, i) => start + (end - start) * i / 4);
  }
  const values = active.flatMap((series) => series.values);
  if (chart.reference !== undefined) values.push(chart.reference);
  if (chart.stacked) {
    chart.labels.forEach((_, i) => {
      for (const sign of [1, -1]) {
        values.push(active.reduce((sum, series) => sum + (series.values[i] * sign > 0 ? series.values[i] : 0), 0));
      }
    });
  }
  const minimum = Math.min(...values);
  const maximum = Math.max(...values);
  const spread = maximum - minimum || Math.abs(maximum) || 1;
  const padding = Math.max(spread * 0.08, 1e-100);
  const lower = chart.kind === "bar" || chart.zeroBaseline ? Math.min(0, minimum) : minimum - padding;
  const upper = chart.kind === "bar" ? Math.max(0, maximum) : maximum + padding;
  const approximate = Math.max((upper - lower || 1) / 4, 1e-100);
  const magnitude = 10 ** Math.floor(Math.log10(approximate));
  const step = ([1, 2, 2.5, 5, 10].find((factor) => factor * magnitude >= approximate) ?? 10) * magnitude;
  const first = Math.floor(lower / step);
  const last = Math.max(first + 1, Math.ceil(upper / step));
  return Array.from({ length: last - first + 1 }, (_, i) => (first + i) * step);
}

function tickLabel(value: number, percent: boolean) {
  const scaled = percent ? value * 100 : value;
  const abs = Math.abs(scaled);
  const formatted = abs !== 0 && (abs >= 1e7 || abs < 0.001)
    ? scaled.toExponential(1)
    : formatNumber(scaled, { maximumSignificantDigits: 12 });
  return percent ? `${formatted}%` : formatted;
}

function shorten(value: string, limit: number) {
  const chars = Array.from(value);
  return chars.length <= limit ? value : `${chars.slice(0, limit - 1).join("")}…`;
}

// SVG bounds include the actual font, grouping separators and signs. Observe
// the text itself so a late font load or a legend toggle also updates the gutter.
function useTickWidth<T extends SVGGraphicsElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const node = ref.current;
    if (!node) return;
    const measure = () => setWidth(Math.ceil(node.getBBox().width));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return { ref, width };
}

function dateTickIndices(count: number, spacing: number, labelWidth: number) {
  // Round the minimum gap up to whole data slots before spreading ticks
  // between the endpoints. Rounding just the tick count can leave crowded pairs.
  const stride = Math.max(1, Math.ceil((labelWidth + 10) / spacing));
  const last = count - 1;
  const intervals = Math.max(1, Math.floor(last / stride));
  return new Set(Array.from({ length: intervals + 1 }, (_, i) => Math.round(i * last / intervals)));
}

function usePlotWidth() {
  const viewport = useRef<HTMLDivElement>(null);
  const [available, setAvailable] = useState(624);
  useEffect(() => {
    const node = viewport.current;
    if (!node) return;
    const observer = new ResizeObserver(([entry]) => setAvailable(Math.round(entry.contentRect.width)));
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return { viewport, available };
}

function SeriesMarks({ chart, active, dense, x, y, slot }: {
  chart: PlotData; active: ActiveSeries[]; dense: boolean; x: Scale; y: Scale; slot: number;
}) {
  const barWidth = Math.min(chart.stacked ? 112 : 42, slot * 0.74 / (chart.stacked ? 1 : active.length));
  return active.map((series, j) => (
    <g key={series.index} className={`chat-chart-series-${series.index}`}>
      {chart.kind === "line" && <polyline fill="none" stroke="currentColor" strokeWidth="2.35" strokeLinejoin="round" strokeLinecap="round"
        points={series.values.map((value, i) => `${x(i)},${y(value)}`).join(" ")} />}
      {!(dense && chart.kind === "line") && series.values.map((value, i) => {
        const tip = `${chart.labels[i]} · ${series.name} · ${series.display[i]}`;
        if (chart.kind === "line") {
          return <circle key={i} cx={x(i)} cy={y(value)} r="3.8" fill="currentColor"
            aria-label={tip} className="chat-chart-point" />;
        }
        const previous = chart.stacked
          ? active.slice(0, j).reduce((sum, prior) => sum + (prior.values[i] * value > 0 ? prior.values[i] : 0), 0)
          : 0;
        const offset = chart.stacked ? -barWidth / 2 : (j - active.length / 2) * barWidth;
        return <rect key={i} x={x(i) + offset + 1.5} y={Math.min(y(previous + value), y(previous))}
          width={barWidth - 3} height={Math.max(1, Math.abs(y(previous + value) - y(previous)))}
          rx="3" fill="currentColor" aria-label={tip} />;
      })}
    </g>
  ));
}

function PlotTooltip({ active, label, index, anchor, width, top }: {
  active: ActiveSeries[]; label: string; index: number; anchor: number; width: number; top: number;
}) {
  return <div aria-hidden="true" className="chat-chart-tooltip" style={{
    ...(anchor <= 0.5 ? { left: `${anchor * 100}%` } : { right: `${(1 - anchor) * 100}%` }),
    maxWidth: Math.min(244, width * Math.max(anchor, 1 - anchor) - 16),
    top,
  }}>
    <div className="chat-chart-tooltip-label">{label}</div>
    {active.map((series) => (
      <div key={series.index} className="chat-chart-tooltip-value">
        <span className={`chat-chart-swatch chat-chart-series-${series.index}`} />
        <span>{series.name}</span>
        <strong>{series.display[index]}</strong>
      </div>
    ))}
  </div>;
}

export function ChatPlot({ chart, hidden }: { chart: PlotData; hidden?: ReadonlySet<number> }) {
  const [hovered, setHovered] = useState<number | null>(null);
  const { viewport, available } = usePlotWidth();
  const bar = chart.kind === "bar";
  const active = chart.series.map((series, index) => ({ ...series, index })).filter((s) => !hidden?.has(s.index));
  const axis = ticks(chart, active);
  const low = axis[0];
  const high = axis[axis.length - 1];
  const dense = chart.labels.length > 24;
  const yTicks = useTickWidth<SVGGElement>();
  const firstTick = useTickWidth<SVGTextElement>();
  // ISO dates have the same width in the plot's tabular digits.
  const dates = chart.labels.every((label) => /^\d{4}-\d{2}-\d{2}$/.test(label));
  const width = Math.max(300, available, dense || dates ? 0 : 78 + chart.labels.length * 40);
  const height = width >= 700 ? 280 : 238;
  const top = 14;
  const bottom = height - 32;
  const tickGap = 11;
  const lineInset = bar ? 0 : 24;
  const left = Math.max(width >= 500 ? 64 : 54, yTicks.width + tickGap + 8);
  const right = width - (dates ? Math.max(22, firstTick.width / 2 + 5 - lineInset) : 22);
  const slot = (right - left) / chart.labels.length;
  const labelLimit = dense ? 12 : Math.max(5, Math.min(15, Math.floor(slot / 7.5)));
  const skip = dense ? Math.ceil((chart.labels.length - 1) / Math.max(1, Math.floor((right - left) / 64))) : 1;
  const x = (index: number) => bar ? left + (index + 0.5) * slot
    : left + lineInset + index * (right - left - 2 * lineInset) / Math.max(1, chart.labels.length - 1);
  const y = (value: number) => bottom - (value - low) / (high - low) * (bottom - top);

  // Sample only the ticks. The points and pointer lookup share the full scale.
  const dateTicks = dates ? dateTickIndices(chart.labels.length, x(1) - x(0), firstTick.width) : null;

  function pickCategory(event: PointerEvent<SVGSVGElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    const px = (event.clientX - bounds.left) / bounds.width * width;
    const py = (event.clientY - bounds.top) / bounds.height * height;
    if (px < left || px > right || py < top || py > bottom) {
      setHovered(null);
      return;
    }
    const spacing = bar || chart.labels.length === 1 ? slot : x(1) - x(0);
    setHovered(Math.max(0, Math.min(chart.labels.length - 1, Math.round((px - x(0)) / spacing))));
  }
  const index = hovered !== null && hovered < chart.labels.length ? hovered : null;

  return (
    <div ref={viewport} className="chat-chart-scroll">
      <div className="chat-chart-canvas" style={{ minWidth: width }}>
        <svg role="img" aria-label={bar ? chat("bar") : chat("line")}
          viewBox={`0 0 ${width} ${height}`} className="chat-chart-plot"
          onPointerMove={pickCategory} onPointerDown={pickCategory} onPointerLeave={() => setHovered(null)}>
          <g ref={yTicks.ref}>
            {axis.map((value) => (
              <text key={value} x={left - tickGap} y={y(value)} dominantBaseline="central" textAnchor="end">
                {tickLabel(value, chart.percent)}
              </text>
            ))}
          </g>
          {axis.map((value) => (
            <line key={value} x1={left} y1={y(value)} x2={right} y2={y(value)}
              className={value === 0 ? "chat-chart-baseline" : "chat-chart-gridline"} />
          ))}
          {chart.labels.map((label, i) => (dateTicks ? dateTicks.has(i) : i % skip === 0) && (
            <text key={i} ref={i === 0 ? firstTick.ref : undefined} x={x(i)} y={bottom + 22} textAnchor="middle">
              <title>{label}</title>{dates ? label : shorten(label, labelLimit)}
            </text>
          ))}
          {chart.reference !== undefined && <line x1={left} x2={right} y1={y(chart.reference)}
            y2={y(chart.reference)} className="chat-chart-guide" />}
          {index !== null && <line x1={x(index)} x2={x(index)} y1={top} y2={bottom} className="chat-chart-guide" />}
          <SeriesMarks chart={chart} active={active} dense={dense} x={x} y={y} slot={slot} />
        </svg>
        {index !== null && <PlotTooltip active={active} label={chart.labels[index]}
          index={index} anchor={x(index) / width} width={width}
          top={Math.max(5, Math.min(height - 41 - active.length * 26,
            y(Math.max(...active.map((series) => series.values[index]))) - 26))} />}
      </div>
    </div>
  );
}

function slicePath(start: number, end: number) {
  const point = (turn: number) => {
    const angle = 2 * Math.PI * turn - Math.PI / 2;
    return `${50 + 48 * Math.cos(angle)} ${50 + 48 * Math.sin(angle)}`;
  };
  // An arc whose two ends meet draws nothing, so a slice that is the whole pie is two halves.
  if (end - start >= 0.9999) return `M ${point(0)} A 48 48 0 1 1 ${point(0.5)} A 48 48 0 1 1 ${point(0)} Z`;
  return `M 50 50 L ${point(start)} A 48 48 0 ${end - start > 0.5 ? 1 : 0} 1 ${point(end)} Z`;
}

/** One series as shares of its total; each slice is named and valued in the list beside it, so
 * no slice depends on its colour alone. */
export function PiePlot({ labels, values, display }: { labels: string[]; values: number[]; display: string[] }) {
  const [active, setActive] = useState<number | null>(null);
  const total = values.reduce((sum, value) => sum + value, 0) || 1;
  const ends = values.map((_, i) => values.slice(0, i + 1).reduce((sum, value) => sum + value, 0) / total);
  const slices = values.map((value, i) => ({ i, start: ends[i] - value / total, end: ends[i] }));
  const share = (value: number) => formatNumber(value / total, { style: "percent", maximumFractionDigits: 1 });
  return (
    <div className="chat-pie">
      <svg viewBox="0 0 100 100" role="img" aria-label={chat("pie")} onPointerLeave={() => setActive(null)}>
        {slices.filter(({ start: from, end }) => end > from).map(({ i, start: from, end }) => (
          <path key={i} d={slicePath(from, end)} fill="currentColor" className={`chat-chart-series-${i}`}
            data-active={active === i} onPointerEnter={() => setActive(i)}>
            <title>{`${labels[i]} · ${display[i]} · ${share(values[i])}`}</title>
          </path>
        ))}
      </svg>
      <ul>
        {labels.map((label, i) => (
          <li key={i} data-active={active === i} onPointerEnter={() => setActive(i)} onPointerLeave={() => setActive(null)}>
            <span aria-hidden="true" className={`chat-chart-swatch chat-chart-series-${i}`} />
            <span>{label}</span>
            <strong>{display[i]}</strong>
            <small>{share(values[i])}</small>
          </li>
        ))}
      </ul>
    </div>
  );
}
