import { formatNumber } from "../../lib/i18n";

function tickLabel(value: number, percent: boolean, precision: number) {
  const scaled = percent ? value * 100 : value;
  const abs = Math.abs(scaled);
  const formatted = abs !== 0 && (abs >= 1e7 || abs < 0.001)
    ? scaled.toExponential(precision)
    : formatNumber(scaled, { maximumSignificantDigits: Math.min(17, 11 + precision) });
  return percent ? `${formatted}%` : formatted;
}

/** Keep compact labels unless they make two different tick values look the same. */
export function axisLabels(axis: number[], percent: boolean) {
  const distinct = new Set(axis).size;
  for (let precision = 1; ; precision++) {
    const labels = axis.map((value) => tickLabel(value, percent, precision));
    if (new Set(labels).size === distinct || precision === 16) return labels;
  }
}
