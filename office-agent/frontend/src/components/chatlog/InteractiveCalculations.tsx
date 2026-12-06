import { useId, useState } from "react";
import { ChatPlot, type PlotSeries } from "./ChatPlot";
import { decimal, integer, Metrics, Presets, Slider } from "./InteractiveControls";
import { numberSetting, type Settings } from "./interactiveData";
import { receptiveFieldRows } from "./receptiveField";

function series(name: string, values: number[], percent = false): PlotSeries {
  return {
    name, values,
    display: values.map((value) => percent ? `${decimal(value * 100, 1)}%` : decimal(value)),
  };
}

const kernels = [3, 5].map((value) => ({ value, label: `${value} × ${value} kernel` }));
const strides = [1, 2].map((value) => ({ value, label: `Stride ${value}` }));

function ReceptiveField({ settings }: { settings: Settings }) {
  const [kernel, setKernel] = useState(numberSetting(settings, "kernel", 3, 3, 5) >= 4 ? 5 : 3);
  const [stride, setStride] = useState(Math.round(numberSetting(settings, "stride", 1, 1, 2)));
  const [layers, setLayers] = useState(Math.round(numberSetting(settings, "layers", 2, 1, 6)));
  const id = useId();
  const rows = receptiveFieldRows(kernel, stride, layers);
  const field = rows[rows.length - 1].field;
  const side = Math.min(field, 29);
  const offset = (29 - side) / 2;
  return <div className="visual-stack">
    <div className="visual-actions">
      <Presets values={kernels} selected={kernel} onSelect={setKernel} />
      <Presets values={strides} selected={stride} onSelect={setStride} />
    </div>
    <Slider label="Layers" value={layers} min={1} max={6} onChange={setLayers} />
    <div className="visual-split">
      <svg className="visual-plane visual-field" viewBox="0 0 29 29" role="img"
        aria-label={`Centered receptive field ${field} by ${field} over a 29 by 29 input`}>
        <defs><pattern id={id} width="1" height="1" patternUnits="userSpaceOnUse">
          <path d="M 1 0 H 0 V 1" fill="none" className="visual-grid-line" strokeWidth=".045" />
        </pattern></defs>
        <rect width="29" height="29" fill={`url(#${id})`} />
        <rect x={offset} y={offset} width={side} height={side} className="visual-region" strokeWidth=".13" />
        <rect x="14" y="14" width="1" height="1" className="visual-endpoint" />
      </svg>
      <div className="visual-stack">
        <Metrics entries={[["Theoretical receptive field", `${field} × ${field}`],
          ["Centered input covered", `${decimal(100 * (side / 29) ** 2, 1)}%`]]} />
        <table className="visual-table"><thead><tr><th scope="col">Layer</th><th scope="col">Jump</th>
          <th scope="col">Field</th></tr></thead><tbody>{rows.map((row) =>
          <tr key={row.layer}><th scope="row">{row.layer}</th><td>{row.jump}</td><td>{row.field} × {row.field}</td></tr>)}</tbody>
        </table>
        <p className="visual-note">Each layer adds (kernel − 1) × the previous jump. Stride multiplies the jump.</p>
      </div>
    </div>
  </div>;
}

function ReceptiveComparison({ settings }: { settings: Settings }) {
  const [kernel, setKernel] = useState(numberSetting(settings, "kernel", 3, 3, 5) >= 4 ? 5 : 3);
  const layers = Math.round(numberSetting(settings, "layers", 6, 2, 6));
  const labels = Array.from({ length: layers }, (_, i) => `Layer ${i + 1}`);
  return <div className="visual-stack">
    <Presets values={kernels} selected={kernel} onSelect={setKernel} />
    <ChatPlot chart={{ kind: "line", labels, percent: false, zeroBaseline: true, series: [1, 2].map((stride) =>
      series(`Stride ${stride}`, receptiveFieldRows(kernel, stride, layers).map((row) => row.field))) }} />
    <div className="visual-key"><span className="visual-primary">● Stride 1</span>
      <span className="visual-secondary">● Stride 2</span></div>
    <p className="visual-note">Theoretical field width in input pixels.</p>
  </div>;
}

function Coin({ settings }: { settings: Settings }) {
  const limit = Math.round(numberSetting(settings, "limit", 2000, 1, 2000));
  const [flips, setFlips] = useState<number[]>([]);
  function flip(batch: number) {
    const samples = Array.from({ length: Math.min(batch, limit - flips.length) }, () => Math.random() < 0.5 ? 1 : 0);
    setFlips((prior) => [...prior, ...samples].slice(0, limit));
  }
  let heads = 0;
  const running = flips.map((value, i) => (heads += value) / (i + 1));
  return <div className="visual-stack">
    <div className="visual-actions">
      {[10, 100, 1000].map((batch) => <button type="button" disabled={flips.length >= limit}
        key={batch} onClick={() => flip(batch)}>Flip {integer(batch)}</button>)}
      <button type="button" onClick={() => setFlips([])}>Reset</button>
    </div>
    <Metrics entries={[["Flips", integer(flips.length)], ["Heads", flips.length ? `${decimal(100 * heads / flips.length, 1)}%` : "—"]]} />
    {flips.length > 0 && <ChatPlot chart={{
      kind: "line", labels: flips.map((_, i) => integer(i + 1)), percent: true,
      axisBounds: [0, 1], reference: 0.5, series: [series("Running share of heads", running, true)],
    }} />}
    <p className="visual-note">Fair-coin simulation · dashed line: 50% · limit: {integer(limit)} flips.</p>
  </div>;
}

function Bayes({ settings }: { settings: Settings }) {
  const [prevalence, setPrevalence] = useState(numberSetting(settings, "prevalence", 1, 0, 100));
  const [sensitivity, setSensitivity] = useState(numberSetting(settings, "sensitivity", 90, 0, 100));
  const [specificity, setSpecificity] = useState(numberSetting(settings, "specificity", 90, 0, 100));
  const total = 10_000;
  const affected = Math.round(total * prevalence / 100);
  const truePositive = Math.round(affected * sensitivity / 100);
  const falsePositive = Math.round((total - affected) * (100 - specificity) / 100);
  const positives = truePositive + falsePositive;
  const share = positives ? truePositive / positives : 0;
  return <div className="visual-stack">
    <Slider label="Prevalence" value={prevalence} min={0} max={100} step={0.1} unit="%" onChange={setPrevalence} />
    <Slider label="Sensitivity" value={sensitivity} min={0} max={100} unit="%" onChange={setSensitivity} />
    <Slider label="Specificity" value={specificity} min={0} max={100} unit="%" onChange={setSpecificity} />
    <Metrics entries={[["Share of positives that are true", positives ? `${decimal(share * 100, 1)}%` : "—"],
      ["Positive results", integer(positives)]]} />
    {positives > 0 && <div className="visual-proportion" aria-hidden="true"><span style={{ width: `${share * 100}%` }} /></div>}
    <div className="visual-key"><span className="visual-primary">● {integer(truePositive)} true positives</span>
      <span className="visual-secondary">● {integer(falsePositive)} false positives</span></div>
    <p className="visual-note">Illustrative counts for 10,000 people. {positives === 0 && "No positive results under these assumptions."}</p>
  </div>;
}

function Forgetting({ settings }: { settings: Settings }) {
  const [reviews, setReviews] = useState(Math.round(numberSetting(settings, "reviews", 2, 0, 4)));
  const days = [1, 3, 7, 14].slice(0, reviews);
  const values = Array.from({ length: 31 }, (_, day) => {
    const completed = days.filter((review) => review <= day);
    const interval = day - (completed[completed.length - 1] ?? 0);
    return 2 ** (-interval / (2 + 2 * completed.length));
  });
  return <div className="visual-stack">
    <Slider label="Reviews" value={reviews} min={0} max={4} onChange={setReviews} />
    <Metrics entries={[["Remembered on day 30", `${decimal(values[30] * 100, 1)}%`], ["Review days", days.join(", ") || "—"]]} />
    <ChatPlot chart={{ kind: "line", labels: values.map((_, i) => `Day ${i}`), percent: true,
      axisBounds: [0, 1], series: [series("Remembered", values, true)] }} />
    <p className="visual-note">Illustrative decay model. Each review resets recall and increases the modeled half-life.</p>
  </div>;
}

function Interest({ settings }: { settings: Settings }) {
  const principal = numberSetting(settings, "principal", 1000, 1, 1_000_000);
  const [rate, setRate] = useState(numberSetting(settings, "rate", 7, 0, 20));
  const [years, setYears] = useState(Math.round(numberSetting(settings, "years", 30, 1, 40)));
  const labels = Array.from({ length: years + 1 }, (_, i) => `Year ${i}`);
  const simple = labels.map((_, i) => principal * (1 + i * rate / 100));
  const compound = labels.map((_, i) => principal * (1 + rate / 100) ** i);
  return <div className="visual-stack">
    <Slider label="Annual rate" value={rate} min={0} max={20} step={0.1} unit="%" onChange={setRate} />
    <Slider label="Years" value={years} min={1} max={40} onChange={setYears} />
    <Metrics entries={[["Simple interest balance", decimal(simple[years])], ["Compound interest balance", decimal(compound[years])]]} />
    <ChatPlot chart={{ kind: "line", labels, percent: false,
      series: [series("Simple interest", simple), series("Compound interest", compound)] }} />
    <p className="visual-note">Starting balance · {decimal(principal)}. Annual compounding, with no added deposits.</p>
  </div>;
}

export function CalculationVisual({ kind, settings }: { kind: string; settings: Settings }) {
  switch (kind) {
    case "receptive_field": return <ReceptiveField settings={settings} />;
    case "receptive_comparison": return <ReceptiveComparison settings={settings} />;
    case "coin": return <Coin settings={settings} />;
    case "bayes": return <Bayes settings={settings} />;
    case "forgetting": return <Forgetting settings={settings} />;
    case "interest": return <Interest settings={settings} />;
    default: return null;
  }
}
