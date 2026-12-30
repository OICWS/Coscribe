import { formatNumber } from "./i18n";

/** A number with at most `digits` decimals, or with its first two digits when those would leave
 * nothing: a small amount must not read as none at all. */
export function visibleNumber(value: number, digits: number, options?: Intl.NumberFormatOptions): string {
  const size = Math.abs(value);
  if (size === 0) return formatNumber(0);
  if (size >= 0.5 * 10 ** -digits) return formatNumber(value, { ...options, maximumFractionDigits: digits });
  return size < 1e-9 ? value.toExponential(1) : formatNumber(value, { maximumSignificantDigits: 2 });
}
