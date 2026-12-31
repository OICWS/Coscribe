import { type FocusEvent, type KeyboardEvent, useLayoutEffect, useRef, useState } from "react";
import { useClickOutside } from "../../lib/useClickOutside";

// The settings body clips popups. A row near the bottom can have much more
// room above the trigger, but the sticky search controls occupy some of it.
function fitMenu(trigger: HTMLButtonElement, menu: HTMLElement) {
  const panel = trigger.closest("[data-settings-scroll]");
  if (!panel) return;
  const bounds = panel.getBoundingClientRect();
  const anchor = trigger.getBoundingClientRect();
  const toolbar = panel.querySelector("[data-plugin-toolbar]");
  const top = toolbar && !toolbar.contains(trigger) ? toolbar.getBoundingClientRect().bottom : bounds.top;
  const above = anchor.top - top;
  const below = bounds.bottom - anchor.bottom;
  const flip = below < menu.scrollHeight + 8 && above > below;
  menu.style.top = flip ? "auto" : "100%";
  menu.style.bottom = flip ? "calc(100% + 4px)" : "auto";
  menu.style.maxHeight = Math.max(0, (flip ? above : below) - 8) + "px";
  menu.style.overflowY = "auto";
  const left = menu.getBoundingClientRect().left;
  if (left < bounds.left) menu.style.right = (left - bounds.left - 4) + "px";
}

/** Keep the first Escape inside an open menu. Settings listens on window. */
export function usePluginMenu() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const close = () => setOpen(false);
  useClickOutside(ref, close, open);

  useLayoutEffect(() => {
    if (!open || !button.current) return;
    const menu = ref.current?.querySelector<HTMLElement>('[role="menu"]');
    if (!menu) return;
    fitMenu(button.current, menu);
    const active = menu.querySelector<HTMLButtonElement>('[aria-checked="true"]') ?? menu.querySelector("button:enabled");
    if (active instanceof HTMLButtonElement) active.focus({ preventScroll: true });
  }, [open]);

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!open) return;
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      close();
      button.current?.focus();
      return;
    }
    const items = [...event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="menu"] button:enabled')];
    const at = items.findIndex((item) => item === event.target);
    const next = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: items.length - 1 }[event.key];
    if (next === undefined || !items.length) return;
    event.preventDefault();
    event.stopPropagation();
    items[(next + items.length) % items.length].focus();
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
