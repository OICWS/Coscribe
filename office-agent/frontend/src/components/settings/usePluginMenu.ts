import { type FocusEvent, type KeyboardEvent, useRef, useState } from "react";
import { useClickOutside } from "../../lib/useClickOutside";

/** Keep the first Escape inside an open menu. Settings listens on window. */
export function usePluginMenu() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const close = () => setOpen(false);
  useClickOutside(ref, close, open);

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!open || event.key !== "Escape") return;
    event.preventDefault();
    event.stopPropagation();
    close();
    button.current?.focus();
  };
  const onBlur = (event: FocusEvent<HTMLDivElement>) => {
    if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) close();
  };
  const trigger = {
    ref: button,
    "aria-haspopup": "menu" as const,
    "aria-expanded": open,
    onClick: () => {
      button.current?.focus();
      setOpen(!open);
    },
  };
  return { open, close, trigger, container: { ref, onKeyDown, onBlur } };
}
