import { COLUMN_MIN } from "../../lib/dockArrangement";
import { GAP, type Edge, type Rect } from "../../lib/dockLayout";

export const CHAT_MIN = 320;
export const TAB_HEIGHT = 48;
export type PanelPlacement = { edge?: Edge; width?: number; height?: number };

/** Clamp only the rendered size, keeping independent preferences for each axis. */
export function sidePanelLayout(area: Rect, preferred: number, filled: boolean, edge: Edge = "right") {
  const stacked = edge === "top" || edge === "bottom";
  const before = edge === "top" || edge === "left";
  const available = Math.max(0, (stacked ? area.h : area.w) - GAP * 2);
  const min = stacked ? 200 : COLUMN_MIN;
  const max = available - (stacked ? 240 : CHAT_MIN);
  const split = !filled && max >= min;
  const size = filled ? available : Math.min(split ? max : available, Math.max(min, preferred));
  const w = stacked ? Math.max(0, area.w - GAP * 2) : size;
  const h = stacked ? size : Math.max(0, area.h - GAP * 2);
  const x = area.x + GAP + (edge === "right" ? available - size : 0);
  const y = area.y + GAP + (edge === "bottom" ? available - size : 0);
  const chat = { ...area };
  const gutter = stacked ? { x, y: before ? y + h : y - GAP, w, h: GAP }
    : { x: before ? x + w : x - GAP, y, w: GAP, h };
  if (split) {
    chat[stacked ? "h" : "w"] -= size + GAP * 2;
    if (before) chat[stacked ? "y" : "x"] += size + GAP * 2;
  }
  const panel = { x, y: y + TAB_HEIGHT, w, h: Math.max(0, h - TAB_HEIGHT) };
  return { chat, gutter: split ? gutter : null, panel, strip: { x, y, w, h }, min, max, size, stacked, before };
}
