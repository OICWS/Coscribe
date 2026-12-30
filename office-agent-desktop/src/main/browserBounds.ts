import type { Rectangle, WebContentsView } from "electron";

// The host reports CSS pixels. Round the scaled edges independently so the
// native page ends on the same pixel as the rest of the UI at fractional zoom.
export function nativeBounds(rect: Rectangle, zoom: number): Rectangle {
  const x = Math.round(rect.x * zoom);
  const y = Math.round(rect.y * zoom);
  const width = Math.max(1, Math.round((rect.x + rect.width) * zoom) - x);
  const height = Math.max(1, Math.round((rect.y + rect.height) * zoom) - y);
  return { x, y, width, height };
}

const appliedBounds = new WeakMap<WebContentsView, Rectangle>();
export function setBoundsReliably(view: WebContentsView, rect: Rectangle): void {
  const previous = appliedBounds.get(view);
  if (previous && previous.x === rect.x && previous.y === rect.y && previous.width === rect.width && previous.height === rect.height) return;
  appliedBounds.set(view, { ...rect });
  // electron/electron#39993: one setBounds can leave the view painting at
  // its old size, stretched and blurry; the second call forces the layout.
  view.setBounds(rect);
  view.setBounds(rect);
}

export function forgetBounds(view: WebContentsView): void {
  appliedBounds.delete(view);
}
