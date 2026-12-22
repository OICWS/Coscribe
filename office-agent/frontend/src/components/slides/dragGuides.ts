import type { Box } from "../../lib/slideSource";

/** Canvas coordinates. An x guide is vertical, so from and to measure y. */
export type Guide = {
  axis: "x" | "y";
  at: number;
  from: number;
  to: number;
  kind: "center" | "edge" | "gap";
};

/** These marks are hints only. The pointer continues to own the saved position. */
export function dragGuides(moving: Box, others: Box[], canvas: { width: number; height: number }, zoom: number): Guide[] {
  const guides: Guide[] = [];
  const tolerance = 3 / zoom;
  for (const i of [0, 1]) {
    const j = 1 - i;
    const axis = i === 0 ? "x" : "y";
    const start = moving[i], end = start + moving[i + 2];
    const cross = moving[j], far = cross + moving[j + 2];
    const middle = (start + end) / 2;
    const track = (cross + far) / 2;
    let best: Guide | undefined;
    let distance = Infinity;
    let before = -Infinity, after = Infinity;

    // Strictly closer wins, leaving the full canvas centre visible on ties.
    const consider = (point: number, target: number, kind: "edge" | "center", from: number, to: number) => {
      const d = Math.abs(target - point);
      if (d > tolerance || d >= distance) return;
      best = { axis, at: target, from, to, kind };
      distance = d;
    };
    consider(middle, (i === 0 ? canvas.width : canvas.height) / 2, "center", 0, i === 0 ? canvas.height : canvas.width);
    for (const other of others) {
      const low = other[i], high = low + other[i + 2];
      const near = other[j], opposite = near + other[j + 2];
      const from = Math.min(cross, near), to = Math.max(far, opposite);
      consider(middle, (low + high) / 2, "center", from, to);
      consider(start, low, "edge", from, to);
      consider(end, high, "edge", from, to);
      consider(start, high, "edge", from, to);
      consider(end, low, "edge", from, to);

      // Both ticks must end on an object, even for neighbours of different sizes.
      if (track < near || track > opposite) continue;
      // A box crossing just one edge blocks that gap. A backdrop spanning
      // both edges is outside the row of peers being compared.
      if (low < start && high <= end) before = Math.max(before, high);
      if (high > end && low >= start) after = Math.min(after, low);
    }
    if (best) guides.push(best);
    if (!Number.isFinite(before) || !Number.isFinite(after)) continue;
    const leading = start - before, trailing = after - end;
    if (leading > 0 && trailing > 0 && Math.abs(leading - trailing) <= tolerance) {
      const along = i === 0 ? "y" : "x";
      guides.push({ axis: along, kind: "gap", at: track, from: before, to: start });
      guides.push({ axis: along, kind: "gap", at: track, from: end, to: after });
    }
  }
  return guides;
}
