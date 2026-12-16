import type { InputHTMLAttributes } from "react";

/** A box that picks an item from a list (chats to delete, steps to do, items to keep), one look
 * wherever it appears. An option that turns one thing on or off is a `ToggleSwitch`. */
export function Checkbox({
  checked,
  onChange,
  label,
  className = "",
  ...rest
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label?: string;
  className?: string;
} & Omit<InputHTMLAttributes<HTMLInputElement>, "type" | "checked" | "onChange" | "className">) {
  return (
    <input
      {...rest}
      type="checkbox"
      aria-label={label}
      checked={checked}
      onChange={(e) => onChange(e.target.checked)}
      className={`h-4 w-4 shrink-0 cursor-pointer accent-[var(--accent)] disabled:cursor-default ${className}`}
    />
  );
}
