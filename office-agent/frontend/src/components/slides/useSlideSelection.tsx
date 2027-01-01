import { useCallback, useState, type PointerEvent } from "react";
import { boxOf, dragBox, elementsOf, inStack, setBox, setStyle, type Box } from "../../lib/slideSource";
import type { SlidePart } from "../../lib/slideEditing";
import { isLine } from "./sectionDom";
import type { Point } from "../../lib/slideLine";
import type { Drag } from "./SlideGuides";

type Boxes = (Box | null)[];
type Place = (index: number, box: Box) => void;
type Change = (edit: (els: Element[]) => void, redraw: boolean, reorder?: (parts: SlidePart[]) => SlidePart[]) => void;

function eligible(el: Element) {
  return !inStack(el) && !isLine(el) && !el.hasAttribute("data-direction");
}

export function intersecting(els: Element[], boxes: Boxes, [x, y, w, h]: Box) {
  return boxes.flatMap((b, i) => b && eligible(els[i]) &&
    b[0] <= x + w && b[0] + b[2] >= x && b[1] <= y + h && b[1] + b[3] >= y ? [i] : []);
}

function bounds(boxes: Box[]): Box {
  const x = Math.min(...boxes.map(b => b[0]));
  const y = Math.min(...boxes.map(b => b[1]));
  return [x, y, Math.max(...boxes.map(b => b[0] + b[2])) - x, Math.max(...boxes.map(b => b[1] + b[3])) - y];
}

// A move keeps the measured frame. Rounding its other edges would make the next
// insertion look like a second edit to the previously moved element.
export function setPosition(el: Element, box: Box) {
  const prior = boxOf(el);
  if (!prior) return setBox(el, box);
  if (box[0] !== prior[0]) setStyle(el, "left", `${Math.round(box[0])}px`);
  if (box[1] !== prior[1]) setStyle(el, "top", `${Math.round(box[1])}px`);
}

export function moveMembers(members: number[], boxes: Boxes, dx: number, dy: number, change: Change) {
  change(els => {
    for (const i of members) setPosition(els[i], dragBox(boxes[i]!, [0, 0], dx, dy));
  }, false);
}

export function useSlideSelection(doc: Document | null, boxes: Boxes, change: Change) {
  const [members, setMembers] = useState<number[]>([]);
  const select = useCallback((i: number | null) => setMembers(i === null ? [] : [i]), []);
  const els = doc ? elementsOf(doc) : [];
  const group = members.length > 1;
  const selected = members.length === 1 ? members[0] : null;
  const toggle = (i: number) => {
    if (!eligible(els[i])) return;
    setMembers(old => old.includes(i) ? old.filter(n => n !== i) : [...old.filter(n => eligible(els[n])), i]);
  };
  const marquee = (area: Box) => setMembers(intersecting(els, boxes, area));
  const frame = group ? bounds(members.map(i => boxes[i]!)) : null;
  // The shadow DOM draws stack children as siblings. Move their preview too,
  // but commit only the stack's own coordinates.
  const included = (el: Element) => members.some(i => els[i].contains(el));
  const preview = (dx: number, dy: number, place: Place) => {
    els.forEach((el, i) => {
      const b = boxes[i];
      if (b && included(el)) place(i, dragBox(b, [0, 0], dx, dy));
    });
  };
  const move = (dx: number, dy: number) => moveMembers(members, boxes, dx, dy, change);
  return { members, frame, selected, select, toggle, marquee, preview, move };
}

export function SelectionFrames({ members, frame, boxes, drag, zoom }: {
  members: number[]; frame: Box | null; boxes: Boxes; drag: Drag | null; zoom: number;
}) {
  const style = ([x, y, w, h]: Box) => ({ left: x * zoom, top: y * zoom, width: w * zoom, height: h * zoom });
  const area = drag?.marquee && drag.active ? drag.box : null;
  const dx = drag && !area ? drag.box[0] - drag.start[0] : 0;
  const dy = drag && !area ? drag.box[1] - drag.start[1] : 0;
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0">
      {area && <div data-marquee style={style(area)} className="absolute border border-[var(--accent)] bg-[var(--accent)]/10" />}
      {(frame || area) && members.map(i => <div key={i} data-member={i}
        style={style(dragBox(boxes[i]!, [0, 0], dx, dy))}
        className="absolute outline outline-1 outline-[var(--accent)]/50" />)}
      {frame && !area && <div data-group-frame style={style(dragBox(frame, [0, 0], dx, dy))}
        className="absolute outline outline-2 outline-[var(--accent)]" />}
    </div>
  );
}

type Press = (Pick<PointerEvent, "currentTarget" | "pointerId" | "clientX" | "clientY"> &
  Partial<Pick<PointerEvent, "shiftKey" | "ctrlKey" | "metaKey">>) | null;

export function dragStarter(
  selection: ReturnType<typeof useSlideSelection>, boxes: Boxes, doc: Document | null,
  layerRef: { current: HTMLDivElement | null },
  point: (e: NonNullable<Press>) => { x: number; y: number },
  setDrag: (drag: Drag) => void,
) {
  const setSelected = selection.select;
  /** Selects `at`; with a pointer down, also starts dragging it by `handle`. */
  return (e: Press, at: number | null, handle: [number, number], fixed?: Point) => {
    if (!e) return setSelected(at);
    layerRef.current?.focus({ preventScroll: true });
    if (at !== null && !handle[0] && !handle[1] && (e.shiftKey || e.ctrlKey || e.metaKey)) return selection.toggle(at);
    const group = at !== null && selection.frame && selection.members.includes(at);
    if (!group) setSelected(at);
    if (at === null || group) {
      const { x, y } = point(e);
      const box: Box = group ? selection.frame! : [x, y, 0, 0];
      e.currentTarget.setPointerCapture(e.pointerId);
      const press: Drag = { index: at ?? -1, handle, marquee: !group, members: group ? selection.members : undefined,
        start: box, box, clientX: e.clientX, clientY: e.clientY, active: false };
      setDrag(press);
      return press;
    }
    const el = doc && elementsOf(doc)[at];
    const box = boxes[at];
    // What a container places can be moved (into, within or out of containers) but not resized by hand.
    if (!el || !box || (inStack(el) && (handle[0] !== 0 || handle[1] !== 0))) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const rises = el.getAttribute("data-direction") === "up";
    const press = { index: at, handle, fixed, rises, start: box, box, clientX: e.clientX, clientY: e.clientY, active: false };
    setDrag(press);
    return press;
  };
}
