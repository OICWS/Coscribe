import { useCallback, useEffect, useMemo, useRef } from "react";

const editable = (target: EventTarget | undefined) =>
  target instanceof HTMLElement && (target.isContentEditable || target.matches("input,textarea,select"));

/** Keys typed after a double-click, before the text or table they are meant for can take them (the
 * slide is still being read). They are held and typed once the caret is there; let through, the
 * first letters would move the page and only the rest would reach the slide. */
export function useHeldKeys(typing: boolean) {
  const held = useRef<string | null>(null);

  const drop = useCallback(() => void (held.current = null), []);
  const hold = useCallback(() => void (held.current ??= ""), []);
  // The caret is in place: what was held is typed there, over the selected text as a key would.
  useEffect(() => {
    if (!typing) return;
    const text = held.current;
    held.current = null;
    if (text) document.execCommand("insertText", false, text);
  }, [typing]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (held.current === null || e.isComposing || editable(e.composedPath()[0])) return;
      if (e.key === "Escape") return drop();
      if (e.ctrlKey || e.metaKey || (e.key.length > 1 && e.key !== "Backspace")) return;
      e.preventDefault();
      e.stopPropagation();
      held.current = e.key === "Backspace" ? held.current.slice(0, -1) : held.current + e.key;
    };
    // The window hears the key before the page's own shortcuts do.
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("pointerdown", drop, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      window.removeEventListener("pointerdown", drop, true);
    };
  }, [drop]);

  return useMemo(() => ({ hold, drop }), [hold, drop]);
}
