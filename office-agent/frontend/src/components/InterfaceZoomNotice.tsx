import { panelsCopy } from "../lib/panelsCopy";
import { useEffect, useState } from "react";
import { listenForInterfaceZoom, setInterfaceZoom, useInterfaceZoom } from "../lib/interfaceZoom";
import { SearchIcon } from "./icons";

/** Keep one notice during a wheel gesture. It never takes focus from the draft. */
export function InterfaceZoomNotice() {
  const percent = useInterfaceZoom();
  const [notice, setNotice] = useState(0);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  useEffect(() => listenForInterfaceZoom(() => setNotice(n => n + 1)), []);
  useEffect(() => {
    if (!notice || (percent !== 100 && (hovered || focused))) return;
    const timer = window.setTimeout(() => {
      setNotice(0);
      setHovered(false);
      setFocused(false);
    }, 2500);
    return () => window.clearTimeout(timer);
  }, [notice, hovered, focused, percent]);

  if (!notice) return null;
  return (
    <div className="interface-zoom-notice fixed bottom-[min(6.5rem,22vh)] z-[65] [body:has([data-setting-label])_&]:bottom-3">
      {/* Keep Reset readable and clickable even at 50%. */}
      <div
        style={{ zoom: 100 / percent }}
        className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--panel-bg)] py-1 pl-3 pr-1 text-sm text-[var(--fg)] shadow-[var(--shadow)]"
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
      >
        <SearchIcon className="h-4 w-4 text-[var(--muted)]" aria-hidden />
        <span role="status" className="min-w-11 text-center tabular-nums">
          <span className="sr-only">{panelsCopy("tabZoom")} </span>{percent}%
        </span>
        <button type="button" aria-label={panelsCopy("tabResetZoom")} title={panelsCopy("tabResetZoomCtrl0")}
          className="rounded-lg bg-[var(--card-bg)] px-2.5 py-1 text-[13px] font-medium hover:bg-[var(--border)]"
          onMouseDown={e => e.preventDefault()}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          onClick={() => setInterfaceZoom(100)}
        >
          {panelsCopy("tabReset")}
        </button>
      </div>
    </div>
  );
}
