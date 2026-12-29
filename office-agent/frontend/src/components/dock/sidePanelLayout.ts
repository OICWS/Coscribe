import { COLUMN_MIN } from "../../lib/dockArrangement";
import { GAP, type Rect } from "../../lib/dockLayout";

export const CHAT_MIN = 320;
export const TAB_HEIGHT = 48;

/** Clamp only what we draw. A temporarily smaller window must not replace
 * the width the person chose for this conversation. */
export function sidePanelLayout(area: Rect, preferred: number, filled: boolean) {
  const available = Math.max(0, area.w - GAP * 2);
  const max = available - CHAT_MIN;
  const overlay = max < COLUMN_MIN;
  const w = filled ? available : Math.min(overlay ? available : max, Math.max(COLUMN_MIN, preferred));
  const x = area.x + area.w - GAP - w;
  const y = area.y + GAP;
  const h = Math.max(0, area.h - GAP * 2);
  const chat = overlay || filled ? area : { ...area, w: area.w - w - 2 * GAP };
  const gutter = overlay || filled ? null : { x: x - GAP, y, w: GAP, h };
  const panel = { x, y: y + TAB_HEIGHT, w, h: Math.max(0, h - TAB_HEIGHT) };
  return { chat, gutter, panel, strip: { x, y, w, h }, max };
}
