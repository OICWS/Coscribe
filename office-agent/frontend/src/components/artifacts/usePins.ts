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
    const next = new Set(readPins());
    // By what this page shows, so one press never does the opposite of what was asked.
    if (pins.has(id)) next.delete(id);
    else next.add(id);
    writePins(next);
    setPins(next);
  };
  return { pins, toggle };
}
