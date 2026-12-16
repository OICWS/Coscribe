import type { ReactNode } from "react";

/** The one control for an option that is on or off, as Settings uses it. A box that picks items
 * from a list is a `Checkbox` instead. */
export function ToggleSwitch({
  on,
  onClick,
  label,
  disabled,
}: {
  on: boolean;
  onClick: () => void;
  label?: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={label}
      disabled={disabled}
      onClick={onClick}
      className={`relative h-5 w-9 shrink-0 rounded-full transition-colors disabled:opacity-50 ${on ? "bg-[var(--accent)]" : "bg-[var(--border)]"}`}
    >
      <span
        className={`absolute top-0.5 h-4 w-4 rounded-full bg-[var(--bg)] transition-[left] ${on ? "left-[18px]" : "left-0.5"}`}
      />
    </button>
  );
}

/** An on/off option outside Settings: what it does on the left, its switch on the right, the way a
 * Settings row reads. The words are the switch's label, so clicking them flips it too; a hint that
 * holds its own button needs a row that is not a `<label>`. A `className` replaces the default
 * alignment and text size, so it names both. */
export function ToggleRow({
  label,
  hint,
  on,
  onChange,
  disabled,
  className = "items-start text-sm",
}: {
  label: string;
  hint?: ReactNode;
  on: boolean;
  onChange: (on: boolean) => void;
  disabled?: boolean;
  className?: string;
}) {
  return (
    <label className={`flex gap-3 ${disabled ? "" : "cursor-pointer"} ${className}`}>
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span>{label}</span>
        {hint && <span className="text-xs leading-snug text-[var(--muted)]">{hint}</span>}
      </span>
      <ToggleSwitch label={label} on={on} disabled={disabled} onClick={() => onChange(!on)} />
    </label>
  );
}
