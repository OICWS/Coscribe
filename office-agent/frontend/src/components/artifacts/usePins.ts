import { useEffect, useState } from "react";
import { readPins, writePins } from "../../lib/artifacts";

/** The pinned artifacts' ids, kept in the browser. */
export function usePins() {
  const [pins, setPins] = useState(readPins);
  // Another window of the app pins to the same list.
  useEffect(() => {
    const reread = () => setPins(readPins());
    window.addEventListener("storage", reread);
    return () => window.removeEventListener("storage", reread);
  }, []);
  const toggle = (id: string) => {
    if (updateDesktopPin(id, !pins.has(id)) !== undefined) {
      setPins(readPins());
      return;
    }
    const next = new Set(readPins());
    // By what this page shows, so one press never does the opposite of what was asked.
    if (pins.has(id)) next.delete(id);
    else next.add(id);
    writePins(next);
    setPins(next);
  };
  return { pins, toggle };
}

/** The desktop store applies the intended pin change in one operation, so two
 * windows cannot overwrite each other's unrelated changes. The web keeps the existing path. */
export function updateDesktopPin(id: string, pinned: boolean): string | undefined {
  try {
    const value = window.coscribeDesktop?.setUiArtifactPin?.(id, pinned);
    if (typeof value === "string") {
      try { window.localStorage.setItem("coscribe.pinnedArtifacts", value); } catch { /* no browser storage events */ }
      return value;
    }
  } catch { /* use the existing browser path */ }
  return undefined;
}
