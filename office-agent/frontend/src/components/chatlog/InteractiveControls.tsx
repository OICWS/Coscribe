import { visibleNumber } from "../../lib/visibleNumber";

export const decimal = (value: number, digits = 2) => visibleNumber(value, digits);

export function Presets<T extends string | number>({ values, selected, onSelect, segmented = false }: {
  values: { value: T; label: string }[]; selected?: T; onSelect: (value: T) => void; segmented?: boolean;
}) {
  return <div className={`visual-actions${segmented ? " visual-segmented" : ""}`}>{values.map(({ value, label }) =>
    <button type="button" key={value} aria-pressed={selected === undefined ? undefined : selected === value}
      onClick={() => onSelect(value)}>{label}</button>)}</div>;
}
