import { useSyncExternalStore } from "react";

export const ZOOM_PRESETS: readonly number[] = [50, 67, 75, 80, 90, 100, 110, 125, 150, 175, 200];

export function supportsInterfaceZoom(): boolean {
  return typeof window !== "undefined" && typeof window.coscribeDesktop?.changeInterfaceZoom === "function"
    && typeof window.coscribeDesktop.onInterfaceZoom === "function";
}

let percent = 100;
const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useInterfaceZoom(): number {
  return useSyncExternalStore(subscribe, () => percent);
}

export function setInterfaceZoom(value: number): void {
  window.coscribeDesktop?.changeInterfaceZoom?.(value);
}

/** Bubble after Slides and the design canvas have had a chance to zoom locally.
 * Leave a regular web tab's own browser zoom alone. */
export function listenForInterfaceZoom(onNotice: () => void): () => void {
  if (!supportsInterfaceZoom()) return () => {};
  const shell = window.coscribeDesktop;
  const unsubscribe = shell.onInterfaceZoom?.((state) => {
    percent = state.percent;
    for (const listener of listeners) listener();
    if (state.notify) onNotice();
  });
  shell.changeInterfaceZoom?.("sync");

  const key = (event: KeyboardEvent) => {
    if (event.defaultPrevented || event.isComposing || !event.ctrlKey || event.altKey) return;
    const action = event.key === "+" || event.key === "=" ? "in"
      : event.key === "-" ? "out" : event.key === "0" ? 100 : null;
    if (action === null) return;
    event.preventDefault();
    shell.changeInterfaceZoom?.(action);
  };

  let travel = 0;
  let last = 0;
  const wheel = (event: WheelEvent) => {
    if (event.defaultPrevented || !event.ctrlKey || event.altKey || !event.deltaY) return;
    event.preventDefault();
    // A wheel notch should give immediate feedback. High-resolution trackpads
    // send many small pixel deltas for a single gesture, so accumulate those.
    if (event.timeStamp - last > 200 || travel * event.deltaY < 0) travel = 0;
    last = event.timeStamp;
    travel += event.deltaY;
    if (event.deltaMode === WheelEvent.DOM_DELTA_PIXEL && Math.abs(travel) < 30) return;
    travel = 0;
    shell.changeInterfaceZoom?.(event.deltaY < 0 ? "in" : "out");
  };
  window.addEventListener("keydown", key);
  window.addEventListener("wheel", wheel, { passive: false });
  return () => {
    unsubscribe?.();
    window.removeEventListener("keydown", key);
    window.removeEventListener("wheel", wheel);
  };
}
