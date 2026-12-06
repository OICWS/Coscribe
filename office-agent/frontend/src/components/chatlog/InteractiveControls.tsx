import { type CSSProperties, type ReactNode } from "react";

export const integer = (value: number) => Math.round(value).toLocaleString();
export const decimal = (value: number, digits = 2) => value.toLocaleString(undefined, { maximumFractionDigits: digits });

export function Presets<T extends string | number>({ values, selected, onSelect, segmented = false }: {
  values: { value: T; label: string }[]; selected?: T; onSelect: (value: T) => void; segmented?: boolean;
}) {
  return <div className={`visual-actions${segmented ? " visual-segmented" : ""}`}>{values.map(({ value, label }) =>
    <button type="button" key={value} aria-pressed={selected === undefined ? undefined : selected === value}
      onClick={() => onSelect(value)}>{label}</button>)}</div>;
}

export function Slider({ label, value, min, max, step = 1, unit = "", onChange }: {
  label: string; value: number; min: number; max: number; step?: number; unit?: string; onChange: (value: number) => void;
}) {
  return <label className="visual-slider"><span>{label}</span>
    <input type="range" min={min} max={max} step={step} value={value}
      style={{ "--slider-position": `${100 * (value - min) / (max - min)}%` } as CSSProperties}
      aria-valuetext={`${decimal(value)}${unit}`} onChange={(event) => onChange(event.currentTarget.valueAsNumber)} />
    <output>{decimal(value)}{unit}</output>
  </label>;
}

export function Metrics({ entries }: { entries: [string, ReactNode][] }) {
  return <dl className="visual-metrics">{entries.map(([label, value]) => (
    <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
  ))}</dl>;
}
