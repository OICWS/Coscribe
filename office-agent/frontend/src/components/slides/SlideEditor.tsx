import { copy as slideCopy } from "./copy";
import { dragStarter, useSlideSelection, SelectionFrames } from "./useSlideSelection";
import { tableEntry } from "./tableEntry";
import { MoveGuides, SlideHover, type Drag } from "./SlideGuides";
import { slideCanvas } from "../../lib/slides";
import { pictureInput, usePictureInsert } from "./slidePictures";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { siblingOf, type Drop } from "../../lib/slideStacks";
import { SlideChangedError, getSlideParts, saveSlideSource, uploadSlidePicture, type SavedSlide, type SlidePart, type SlideParts } from "../../lib/slideEditing";
import type { CommentStart } from "./SlideComments";
import { STACK, accentOf, boxOf, boxOnSlide, dragBox, elementIndexAt, elementsOf, inStack, labelOf, nameNewObjects, newElement, parseSection, saveObjects, setBox, type Insert, sourceColours, writeSection, type Box } from "../../lib/slideSource";
import { lineBetween, type Point } from "../../lib/slideLine";
import { textNode, writeTextBack, drawSection, isLine, placeNode, withReadLayouts } from "./sectionDom";
import { SlideFormatBar } from "./SlideFormatBar";
import { ObjectTools } from "./ObjectTools";
import { ResizeSize, Selection } from "./SlideSelection";
import type { MenuEntry } from "./SlideMenu";
import type { EditorSelection } from "./SlideTextProperties";
import { useFormatting } from "./useFormatting";
import { useStackDrop } from "./useStackDrop";
import { useSlideDraft } from "./useSlideDraft";
import { useHeldKeys } from "./useHeldKeys";
import { writeCells, useTableEditing } from "./useTableEditing";
import { useTextEditing } from "./useTextEditing";
import { useTextFrame, type TextFrame } from "./useTextFrame";
import { useTypingWindow } from "./useTypingWindow";

// The native editor uses the same outline without resize handles.
export { Selection };

// Screen pixels keep the click tolerance the same at every slide zoom.
const DRAG_FROM = 4;

interface SlideEditorProps {
  threadId: string;
  path: string;
  index: number;
  zoom: number;
  /** Changes when coscribe rebuilt the deck: the slide is read again. */
  refreshKey: string;
  pageVersion: string;
  /** Where the click that started editing was (canvas px), to select what is there. */
  firstPoint: { x: number; y: number } | null;
  /** That click has done its work, so it is not repeated on a slide read or built again. */
  onStarted: () => void;
  onSaved: (saved: SavedSlide) => void;
  onProblem: (message: string | null) => void;
  /** Opens a new comment on an element, at its centre. */
  onComment: (at: CommentStart) => void;
  /** The selected text element, for the properties panel; null when nothing or no text is. */
  onSelection: (selection: EditorSelection | null) => void;
  /** The format bar's ⋮: shows the properties panel. */
  onMore: () => void;
  /** An element to add from the toolbar; each new object is added once. */
  insert: { what: Insert | File } | null;
  onInserted: () => void;
  onExit: () => void;
}

/** The slide being edited, drawn as the page's own elements over its picture: click to select,
 * drag to move, a handle to resize (Shift keeps proportions from a corner), arrows to nudge
 * (Shift: 10 px), Delete to remove, Escape to let go; a double-click or Enter types into text.
 * Every change is saved at once. */
export function SlideEditor({
  threadId,
  path,
  index,
  zoom,
  refreshKey,
  pageVersion,
  firstPoint,
  onStarted,
  onSaved,
  onProblem,
  onComment,
  onSelection,
  onMore,
  insert,
  onInserted,
  onExit,
}: SlideEditorProps) {
  const slide = useEditedSlide(threadId, path, index, refreshKey, pageVersion, onSaved, onProblem);
  const canvas = slideCanvas(slide.doc?.documentElement.getAttribute("data-page-size"));
  const layerRef = useRef<HTMLDivElement>(null);
  const tableAt = useState<number | null>(null);
  const { hostRef, nodes } = useSectionDom(slide.doc, slide.parts, slide.drawn, tableAt[0], slide.underlay);
  const text = useTextEditing(slide.doc, nodes, slide.change, slide.unchanged);
  const table = useTableEditing(slide.doc, nodes, slide.change, tableAt, slide.unchanged);
  const startTyping = (at: number, point?: { x: number; y: number }) =>
    isTable(slide.doc, at) ? table.start(at, point) : text.start(at, point);
  const input = useEditorInput(slide, nodes, zoom, layerRef, onExit, startTyping);
  const { boxes, selected, drag, drop, startDrag } = input;
  usePublishedSelection(slide, selected, () => (text.stop(), table.stop()), slide.upload, input.select, onSelection);

  // Keys go to the editor, not to the button that started an insert.
  const focusLayer = useCallback(() => layerRef.current?.focus(), []);
  // After the table's own effect, which puts the caret in the cell.
  const keys = useHeldKeys(text.typing !== null || table.editing !== null);
  const first = useFirstGesture(slide, firstPoint, onStarted, input, layerRef, zoom, startTyping, keys);
  const { addPicture, command, finish } = usePictureInsert(
    slide.upload, insert, onInserted, slide.doc !== null,
    text.typing !== null || table.editing !== null, () => { text.stop(); table.stop(); },
  );
  useInsert(command, slide, input.select, text.start, finish, focusLayer);

  const shown = drag && !drag.members && !drag.marquee ? drag.box : selected !== null ? boxes[selected] : null;
  const element = selected !== null && slide.doc ? elementsOf(slide.doc)[selected] : null;
  const placedByLayout = element && inStack(element);
  const isText = element && KINDS[element.localName] === "text";
  const frame = useTextFrame(
    nodes, isText ? selected : null, hostRef, zoom, text.typing !== null,
    slide.drawn, slide.parts, drag?.active ? drag.box : undefined,
  );
  const selectedLine = lineAt(slide.doc, selected);
  const object = element && !selectedLine && (element.localName === "img" || element.localName === "x-shape") ? element : null;
  // Retain the preview until an edit needs the live canvas; typing shows it in the typed box only.
  const holding = useTypingWindow(hostRef, nodes, slide, text.typing, table.editing !== null || !!drag?.active);
  const drawing = slide.drawn > 0 || text.typing !== null || table.editing !== null || drag?.active || holding;
  return (
    <div
      className="absolute inset-0"
      onKeyDown={(e) => (text.onKey(e), table.onKey(e))}
      {...pictureInput(addPicture)}
      onPaste={(e) => (text.onPaste(e), table.onPaste(e))}
      onInput={() => recordTyping(slide, nodes, text.typing, table.editing)}
    >
      <div data-slide-edit-drawing className={`absolute inset-0 overflow-hidden ${drawing ? "" : "pointer-events-none opacity-0"}`}>
        <div ref={hostRef} className="absolute left-0 top-0 origin-top-left" style={{ ...canvas, transform: `scale(${zoom})` }} />
      </div>
      <div
        ref={layerRef}
        tabIndex={0}
        aria-label="Slide editor"
        className={`absolute inset-0 select-none outline-none ${drag?.active ? "cursor-grabbing" : "cursor-default"} ${text.typing !== null || table.editing !== null ? "pointer-events-none" : ""}`}
        {...first}
      >
        {!drag && !input.selection.frame && text.typing === null && table.editing === null && <SlideHover boxes={boxes} zoom={zoom} selected={selected} />}
        {drag?.active && !drag.marquee && !drop && !drag.handle[0] && !drag.handle[1] && slide.doc && <MoveGuides doc={slide.doc} boxes={boxes} moving={drag} zoom={zoom} />}
        {drop && <DropMark drop={drop} zoom={zoom} />}
        <SelectionFrames {...input.selection} boxes={boxes} drag={drag} zoom={zoom} />
        {shown && !drag?.marquee && (
          <Selection
            box={frame?.box ?? shown}
            zoom={zoom}
            handles={!placedByLayout && text.typing === null}
            corners={!!isText || !!object}
            line={selectedLine && { rises: drag?.rises ?? selectedLine.rises }}
            onHandle={(e, handle) => startDrag(e, selected, handle)}
            onEnd={(e, fixed) => startDrag(e, selected, [1, 1], fixed)}
          />
        )}
        {object && drag?.active && (drag.handle[0] !== 0 || drag.handle[1] !== 0) && (
          <ResizeSize box={drag.box} zoom={zoom} fromTop={drag.handle[1] < 0} />
        )}
      </div>
      {shown && !drag?.active && selected !== null && (
        <EditorBar key={selected} slide={slide} at={selected} box={shown} zoom={zoom} text={text} onComment={onComment} onMore={onMore}
          object={object} select={input.select}
          frame={object ? objectFrame(shown, boxes, slide.parts, zoom) : frame} />
      )}
    </div>
  );
}

function recordTyping(
  slide: ReturnType<typeof useEditedSlide>,
  nodes: { current: (HTMLElement | null)[] },
  typing: number | null,
  table: number | null,
) {
  const at = typing ?? table;
  if (!slide.doc || at === null) return;
  const node = nodes.current[at];
  if (!node) return;
  // Keep typing private until the ordinary end-of-edit gesture.
  const doc = slide.doc.cloneNode(true) as Document;
  const element = elementsOf(doc)[at];
  if (table !== null) writeCells(node, element);
  else {
    const edited = textNode(node);
    if (!edited) return;
    writeTextBack(edited, element);
  }
  slide.record(writeSection(doc));
}

function marqueeBox(x: number, y: number, end: { x: number; y: number }): Box {
  return [Math.min(x, end.x), Math.min(y, end.y), Math.abs(x - end.x), Math.abs(y - end.y)];
}

type MovePoint = Pick<PointerEvent, "pointerId" | "clientX" | "clientY" | "shiftKey">;

function useFirstGesture(
  slide: ReturnType<typeof useEditedSlide>,
  firstPoint: { x: number; y: number } | null,
  onStarted: () => void,
  input: ReturnType<typeof useEditorInput>,
  layerRef: { current: HTMLDivElement | null },
  zoom: number,
  startTyping: (at: number, point: { x: number; y: number }) => void,
  keys: ReturnType<typeof useHeldKeys>,
) {
  const { boxes, point, startDrag } = input;
  const pressed = useRef<{ x: number; y: number; move?: MovePoint } | null>(firstPoint);
  const pending = useRef<{ x: number; y: number; typing: boolean; area?: Box } | null>(null);
  const applied = useRef<object | null>(null);
  const typeAt = (hit: { x: number; y: number }) => {
    const at = elementIndexAt(boxes, hit.x, hit.y);
    if (at === null || !(slide.parts[at]?.kind === "text" || isTable(slide.doc, at))) return keys.drop();
    const rect = layerRef.current!.getBoundingClientRect();
    input.select(at);
    startTyping(at, { x: rect.left + hit.x * zoom, y: rect.top + hit.y * zoom });
  };
  const beginMove = (hit: { x: number; y: number }, move: MovePoint) => {
    pressed.current = null;
    const currentTarget = layerRef.current!;
    const rect = currentTarget.getBoundingClientRect();
    const start = { currentTarget, pointerId: move.pointerId,
      clientX: rect.left + hit.x * zoom, clientY: rect.top + hit.y * zoom };
    const drag = startDrag(start, elementIndexAt(boxes, hit.x, hit.y), [0, 0]);
    if (drag) input.onMove(move, drag);
  };
  // A move or double-click can beat the parts response. Restore the held
  // gesture before painting the selection, even if the pointer has stopped.
  useLayoutEffect(() => {
    if (!slide.doc || (!pending.current && applied.current === firstPoint)) return;
    const hit = pending.current;
    pending.current = null;
    applied.current = firstPoint;
    if (firstPoint) onStarted();
    const point = hit ?? firstPoint;
    if (!point) return;
    layerRef.current?.focus({ preventScroll: true });
    if (pressed.current?.move) return beginMove(pressed.current, pressed.current.move);
    const target = elementIndexAt(boxes, point.x, point.y);
    if (hit?.area && target === null) return input.selection.marquee(hit.area);
    input.select(target);
    if (hit?.typing) typeAt(hit);
  });

  return {
    onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") pressed.current = null;
      input.onKey(e);
    },
    onPointerDown(e: PointerEvent) {
      pressed.current = null;
      const hit = point(e);
      pending.current = null;
      if (!slide.doc) {
        pending.current = { ...hit, typing: false };
        return;
      }
      startDrag(e, elementIndexAt(boxes, hit.x, hit.y), [0, 0]);
    },
    onPointerMove(e: PointerEvent) {
      const hit = pressed.current;
      if (!hit || e.buttons !== 1) return input.onMove(e, input.drag);
      if (slide.doc) return beginMove(hit, e);
      const { pointerId, clientX, clientY, shiftKey } = e;
      pressed.current = { ...hit, move: { pointerId, clientX, clientY, shiftKey } };
    },
    onPointerLeave() { pressed.current = null; },
    onPointerUp(e: PointerEvent) {
      // A first marquee can finish before we know whether it began on empty space.
      const hit = pressed.current;
      if (!slide.doc && hit?.move) {
        const area = marqueeBox(hit.x, hit.y, point(e));
        if (Math.hypot(area[2], area[3]) * zoom >= DRAG_FROM) pending.current = { ...hit, area, typing: false };
      }
      pressed.current = null;
      input.onUp();
    },
    onPointerCancel() { pressed.current = null; input.cancel(); },
    // A drag of the browser's DOM selection would cancel our pointer capture.
    onDragStart(e: React.DragEvent) { e.preventDefault(); },
    onDoubleClick(e: React.MouseEvent) {
      if (input.selection.frame || e.ctrlKey || e.metaKey || e.shiftKey) return;
      keys.hold();
      if (slide.doc) typeAt(point(e));
      else pending.current = { ...point(e), typing: true };
    },
  };
}

/** A press on the stage's own grey, beside the slide, clears the selection as a press on an empty
 * part of the slide does. Its scrollbars are the stage too: a press there is not a click away. */
export function useDeselectOnStageClick(layerRef: { current: HTMLDivElement | null }, deselect: () => void) {
  const latest = useRef(deselect);
  latest.current = deselect;
  useEffect(() => {
    const stage = layerRef.current?.closest<HTMLElement>("[data-slide-stage]");
    if (!stage) return;
    const onDown = (e: MouseEvent) => {
      const onScrollbar = e.offsetX >= stage.clientWidth || e.offsetY >= stage.clientHeight;
      if (!onScrollbar && !(e.target as Element).closest("[data-slide]")) latest.current();
    };
    stage.addEventListener("pointerdown", onDown);
    return () => stage.removeEventListener("pointerdown", onDown);
  }, [layerRef]);
}

const KINDS: Record<string, EditorSelection["kind"]> = { h1: "text", h2: "text", h3: "text", p: "text", ul: "text", ol: "text", table: "table", img: "image", "x-shape": "shape", "x-chart": "chart", svg: "drawing", [STACK]: "container" };

const nodeRises = (doc: Document | null, at: number) => !!doc && elementsOf(doc)[at]?.getAttribute("data-direction") === "up";

/** The selected element's direction when it is a line, else null. */
const lineAt = (doc: Document | null, at: number | null) => {
  const el = doc && at !== null ? elementsOf(doc)[at] : null;
  return el && isLine(el) ? { rises: nodeRises(doc, at!) } : null;
};

const isTable = (doc: Document | null, at: number) => !!doc && elementsOf(doc)[at]?.localName === "table";

/** Tells the properties panel which text element is selected, after every change to it; a change
 * made there ends any typing first, so what was typed is written back. */
function usePublishedSelection(
  slide: ReturnType<typeof useEditedSlide>,
  selected: number | null,
  stopTyping: () => void,
  upload: NonNullable<EditorSelection["upload"]>,
  select: (index: number | null) => void,
  publish: (selection: EditorSelection | null) => void,
) {
  const { doc, drawn } = slide;
  // The latest functions, so a render alone does not publish a new selection.
  const latest = useRef({ change: slide.change, stop: stopTyping, upload, publish });
  latest.current = { change: slide.change, stop: stopTyping, upload, publish };
  useEffect(() => {
    const element = doc && selected !== null ? elementsOf(doc)[selected] : null;
    const kind = element && KINDS[element.localName];
    latest.current.publish(
      element && kind && selected !== null
        ? {
            kind,
            element,
            edit: (edit, redraw = false) => {
              latest.current.stop();
              latest.current.change((els) => edit(els[selected]), redraw || kind === "table" || kind === "chart");
            },
            upload: latest.current.upload,
            arrange: arrangeEntries(slide, selected, select),
          }
        : null,
    );
    // `drawn` counts the changes, which edit the element in place.
  }, [doc, drawn, selected, select]);
  useEffect(() => () => latest.current.publish(null), []);
}

/** Adds the toolbar's element to the slide, selected; a text box with its text ready to type over. */
function useInsert(
  insert: { what: Insert; preview?: string; current?: () => boolean } | null,
  slide: ReturnType<typeof useEditedSlide>,
  select: (at: number) => void,
  startText: (at: number) => void,
  onInserted: () => void,
  focus: () => void,
) {
  const done = useRef<object | null>(null);
  useEffect(() => {
    if (!insert || !slide.doc || done.current === insert) return;
    done.current = insert;
    onInserted();
    if (insert.current && !insert.current()) return;
    const doc = slide.doc;
    const el = newElement(doc, insert.what, accentOf(doc));
    nameNewObjects(el);
    const at = elementsOf(doc).length;
    const isText = insert.what.kind === "text";
    slide.change(
      () => doc.documentElement.append(el),
      !isText,
      (parts) => [...parts, { kind: isText ? "text" : "drawing", box: boxOf(el), picture: insert.preview ?? null }],
    );
    select(at);
    if (isText) setTypeInto(at);
    else focus();
  }, [insert, slide, select, onInserted, focus]);

  // Typing starts once the new text box is drawn, which is after the change above renders.
  const [typeInto, setTypeInto] = useState<number | null>(null);
  useEffect(() => {
    if (typeInto === null) return;
    setTypeInto(null);
    startText(typeInto);
  }, [typeInto, startText]);
}

function objectFrame(box: Box, boxes: (Box | null)[], parts: SlidePart[], zoom: number): TextFrame {
  const neighbours: Box[] = [];
  boxes.forEach((other, i) => {
    if (other && parts[i]?.kind === "text") neighbours.push(other.map(value => value * zoom) as Box);
  });
  return { box, neighbours, typing: false };
}

/** The format bar over the selection, and its More menu. */
function EditorBar({
  slide,
  at,
  object,
  select,
  box,
  frame,
  zoom,
  text,
  onComment,
  onMore,
}: {
  slide: ReturnType<typeof useEditedSlide>;
  at: number;
  object: Element | null;
  select: (index: number | null) => void;
  box: Box;
  frame: TextFrame | null;
  zoom: number;
  text: ReturnType<typeof useTextEditing>;
  onComment: (at: CommentStart) => void;
  onMore: () => void;
}) {
  const { format, actions } = useFormatting(slide.doc, at, text.typing === at, text.stop, slide.change);
  const canvas = slideCanvas(slide.doc?.documentElement.getAttribute("data-page-size"));
  const colours = slide.doc ? sourceColours(writeSection(slide.doc)) : [];
  const [x, y, , h] = frame?.box ?? box;
  return (
    <>
      <SlideFormatBar
        x={x * zoom}
        y={y * zoom}
        bottom={(y + h) * zoom}
        frame={frame}
        zoom={zoom}
        width={canvas.width * zoom}
        text={format}
        colours={colours}
        objectTools={object && (
          <ObjectTools element={object} colours={colours} arrange={arrangeEntries(slide, at, select)}
            edit={apply => slide.change(els => apply(els[at]), true)} />
        )}
        actions={{
          ...actions,
          comment: () => {
            const el = slide.doc && elementsOf(slide.doc)[at];
            const anchor: CommentStart["box"] = [box[0] / canvas.width, box[1] / canvas.height, box[2] / canvas.width, box[3] / canvas.height];
            onComment({ x: anchor[0] + anchor[2] / 2, y: anchor[1] + anchor[3] / 2, element: el ? labelOf(el) : "", box: anchor });
          },
          more: onMore,
        }}
      />
    </>
  );
}

/** The properties panel's Arrange section: the element's place in the stack, a copy of it, and removing it. */
function arrangeEntries(slide: ReturnType<typeof useEditedSlide>, at: number, select: (index: number | null) => void): MenuEntry[] {
  const el = slide.doc ? elementsOf(slide.doc)[at] : null;
  // The next or previous element among those of the same parent: on the slide, its stacking
  // order; in a container, its place in the layout.
  const swap = (step: 1 | -1) =>
    slide.change(
      (els) => {
        const other = siblingOf(els[at], step);
        if (!other) return;
        const moved = els[at];
        if (step > 0) other.after(moved);
        else other.before(moved);
        // A sibling can be a whole stack. Follow the element across all of its children.
        select(elementsOf(moved.ownerDocument).indexOf(moved));
      },
      false,
      // Parts follow by position when nothing is nested (the editor reads the slide again otherwise).
      (parts) => parts.map((part, i) => (i === at ? parts[at + step] : i === at + step ? parts[at] : part)),
    );
  return [
    { get label() { return slideCopy("bringForward"); }, disabled: !el || !siblingOf(el, 1), onSelect: () => swap(1) },
    { get label() { return slideCopy("sendBackward"); }, disabled: !el || !siblingOf(el, -1), onSelect: () => swap(-1) },
    {
      get label() { return slideCopy("duplicateObject"); },
      onSelect: () =>
        slide.change(
          (els) => {
            const copy = els[at].cloneNode(true) as Element;
            nameNewObjects(copy);
            const box = boxOf(copy);
            if (box && !inStack(els[at])) setBox(copy, [box[0] + 24, box[1] + 24, box[2], box[3]]);
            els[at].after(copy);
          },
          false,
          (parts) => [...parts.slice(0, at + 1), parts[at], ...parts.slice(at + 1)],
        ),
    },
    {
      get label() { return slideCopy("delete"); },
      hint: "Del",
      onSelect: () => {
        slide.change((els) => els[at].remove(), false, (parts) => parts.filter((_, i) => i !== at));
        select(null);
      },
    },
  ];
}

const hasStack = (doc: Document) => elementsOf(doc).some((el) => el.localName === STACK);

/** Every element's box on the slide, in the section's order. */
function nodeBoxes(doc: Document, parts: SlidePart[]): (Box | null)[] {
  return elementsOf(doc).map((el, i) => boxOnSlide(el, parts[i]?.box));
}

function movedDrag(drag: Drag, event: MovePoint, zoom: number, now: Point): Drag | null {
  const dx = event.clientX - drag.clientX;
  const dy = event.clientY - drag.clientY;
  if (!drag.active && Math.hypot(dx, dy) < DRAG_FROM) return null;
  // A line's end follows the pointer and can cross the fixed end.
  if (drag.fixed) return { ...drag, ...lineBetween(drag.fixed, now), active: true };
  const box = dragBox(drag.start, drag.handle, dx / zoom, dy / zoom, event.shiftKey);
  return { ...drag, box, active: true };
}

function restoreFocus(layerRef: { current: HTMLDivElement | null }) {
  // A change redraws the slide, which drops focus; the keys (Ctrl+Z, arrows, Delete) need it back.
  // Only when it was dropped: a cell or a text box being typed into holds it, inside the shadow
  // root, where the page's active element is the root's host, not the body.
  requestAnimationFrame(() => {
    const active = document.activeElement;
    if (!active || active === document.body) layerRef.current?.focus({ preventScroll: true });
  });
}

/** Selecting, dragging and the keys, over the slide's elements in canvas px. */
function useEditorInput(
  slide: ReturnType<typeof useEditedSlide>,
  nodes: { current: (HTMLElement | null)[] },
  zoom: number,
  layerRef: { current: HTMLDivElement | null },
  onExit: () => void,
  startText: (at: number) => void,
) {
  const [drag, setDrag] = useState<Drag | null>(null);
  const boxes = slide.doc ? nodeBoxes(slide.doc, slide.parts) : [];
  const selection = useSlideSelection(slide.doc, boxes, slide.change);
  const { selected, select: setSelected } = selection;
  const stackDrop = useStackDrop(slide.doc, boxes, slide.change, setSelected);
  useDeselectOnStageClick(layerRef, () => setSelected(null));
  const place = (at: number, box: Box, rises?: boolean) => {
    const node = nodes.current[at];
    if (node) placeNode(node, box, rises);
  };
  const point = (e: { clientX: number; clientY: number }) => {
    const rect = layerRef.current!.getBoundingClientRect();
    return { x: (e.clientX - rect.left) / zoom, y: (e.clientY - rect.top) / zoom };
  };
  const startDrag = dragStarter(selection, boxes, slide.doc, layerRef, point, setDrag);
  const onMove = (e: MovePoint, drag: Drag | null) => {
    if (!drag) return;
    const now = point(e);
    const next = movedDrag(drag, e, zoom, [now.x, now.y]);
    if (!next) return;
    if (drag.marquee) {
      const [x, y] = drag.start;
      next.box = marqueeBox(x, y, now);
      selection.marquee(next.box);
      return setDrag(next);
    }
    if (drag.members) {
      selection.preview(next.box[0] - drag.start[0], next.box[1] - drag.start[1], place);
      return setDrag(next);
    }
    place(next.index, next.box, next.rises);
    setDrag(next);
    if (drag.handle[0] === 0 && drag.handle[1] === 0) stackDrop.track(drag.index, now.x, now.y);
  };
  const onUp = () => {
    if (!drag) return;
    setDrag(null);
    if (drag.marquee) return;
    if (!drag.active) return setSelected(drag.index);
    restoreFocus(layerRef);
    const moved = drag.box.some((value, i) => value !== drag.start[i]);
    if (drag.members) return moved && selection.move(drag.box[0] - drag.start[0], drag.box[1] - drag.start[1]);
    if (drag.fixed) {
      const rises = drag.rises;
      // Both ends on one point is no line: it goes back to where it was.
      if (!moved || (Math.round(drag.box[2]) === 0 && Math.round(drag.box[3]) === 0)) return place(drag.index, drag.start, nodeRises(slide.doc, drag.index));
      return slide.change((els) => {
        setBox(els[drag.index], drag.box);
        if (rises) els[drag.index].setAttribute("data-direction", "up");
        else els[drag.index].removeAttribute("data-direction");
      }, false);
    }
    if (moved && drag.handle[0] === 0 && drag.handle[1] === 0 && stackDrop.finish(drag.index, drag.box)) return;
    stackDrop.clear();
    if (moved) slide.change((els) => setBox(els[drag.index], drag.box), drag.handle[0] !== 0 || drag.handle[1] !== 0);
    else place(drag.index, drag.start);
  };
  const cancel = () => {
    if (drag?.marquee) setSelected(null);
    else if (drag?.members) selection.preview(0, 0, place);
    else if (drag) place(drag.index, drag.start, nodeRises(slide.doc, drag.index));
    stackDrop.clear();
    setDrag(null);
  };
  const onKey = (e: KeyboardEvent) => {
    const action = editKey(e);
    if (action === null) return;
    e.preventDefault();
    e.stopPropagation();
    if (drag) return action === "exit" && cancel();
    if (action === "exit") return selection.members.length ? setSelected(null) : onExit();
    if (selection.frame) {
      if (action === "delete") selection.remove();
      else if (Array.isArray(action)) selection.move(...action);
      return;
    }
    if (selected === null) return;
    if (action === "type") return (slide.parts[selected]?.kind === "text" || isTable(slide.doc, selected)) && startText(selected);
    if (action === "delete") {
      slide.change((els) => els[selected].remove(), false, (parts) => parts.filter((_, i) => i !== selected));
      return setSelected(null);
    }
    const box = boxes[selected] && dragBox(boxes[selected], [0, 0], action[0], action[1]);
    if (!box || inStack(elementsOf(slide.doc!)[selected])) return;
    place(selected, box);
    slide.change((els) => setBox(els[selected], box), false);
  };
  return { selection, boxes, selected, select: setSelected, drag, drop: stackDrop.drop, point, startDrag, onMove, onUp, onKey, cancel };
}

/** The container an element would drop into, and the line where it would go. */
function DropMark({ drop, zoom }: { drop: Drop; zoom: number }) {
  const place = ([x, y, w, h]: Box) => ({ left: x * zoom, top: y * zoom, width: w * zoom, height: h * zoom });
  return (
    <>
      <div className="pointer-events-none absolute rounded border-2 border-dashed border-[var(--accent)]" style={place(drop.box)} />
      <div className="pointer-events-none absolute rounded bg-[var(--accent)]" style={place(drop.line)} />
    </>
  );
}

type EditKey = "exit" | "delete" | "type" | [number, number];

function editKey(e: KeyboardEvent): EditKey | null {
  if (e.key === "Escape") return "exit";
  if (e.key === "Enter") return "type";
  if (e.key === "Delete" || e.key === "Backspace") return "delete";
  const step = e.shiftKey ? 10 : 1;
  const arrows: Record<string, [number, number]> = {
    ArrowLeft: [-step, 0],
    ArrowRight: [step, 0],
    ArrowUp: [0, -step],
    ArrowDown: [0, step],
  };
  return arrows[e.key] ?? null;
}

/** The section drawn into a shadow root on the host; its nodes, for moving them while dragged. */
function useSectionDom(doc: Document | null, parts: SlideParts["parts"], drawn: number, editing: number | null, underlay?: string) {
  const hostRef = useRef<HTMLDivElement>(null);
  const nodes = useRef<(HTMLElement | null)[]>([]);
  useLayoutEffect(() => {
    const host = hostRef.current;
    if (!host || !doc) return;
    const root = host.shadowRoot ?? host.attachShadow({ mode: "open" });
    nodes.current = drawSection(root, doc, parts, editing, underlay);
    if (editing !== null && !drawn) tableEntry(nodes.current[editing], parts[editing]?.picture);
  }, [doc, parts, drawn, editing, underlay]);
  return { hostRef, nodes };
}

/** The slide's source as the editor holds it, read from the server and saved back one change
 * at a time, each save naming the version the last one left. */
function useEditedSlide(
  threadId: string,
  path: string,
  index: number,
  refreshKey: string,
  pageVersion: string,
  onSaved: (saved: SavedSlide) => void,
  onProblem: (message: string | null) => void,
) {
  const [loaded, setLoaded] = useState<{ doc: Document; parts: SlideParts["parts"]; drawn: number; underlay?: string } | null>(null);
  const [reads, setReads] = useState(0);
  // A later preview can include a different author’s save. Advance only on our own reply.
  const version = useRef(pageVersion);
  const acknowledged = useRef<string[]>([]);
  const draft = useSlideDraft(threadId, path, index, onProblem);
  const record = (text: string) => draft.typed(version.current, text);
  const queue = useRef<Promise<void>>(Promise.resolve());
  const generation = useRef(0);
  const dirty = useRef(false);
  const invalid = useRef(false);
  useEffect(() => {
    let live = true;
    const requested = generation.current;
    getSlideParts(threadId, path, index, version.current).then(
      (read) => {
        if (!live || requested !== generation.current) return;
        invalid.current = false;
        dirty.current = false;
        version.current = read.version;
        const doc = parseSection(read.source);
        acknowledged.current = elementsOf(doc).map((el) => el.id);
        setLoaded({ doc, underlay: read.underlay, parts: withReadLayouts(read.parts, doc), drawn: 0 });
      },
      (e: unknown) => live && requested === generation.current && onProblem(e instanceof Error ? e.message : String(e)),
    );
    return () => {
      live = false;
    };
  }, [threadId, path, index, refreshKey, reads, onProblem]);

  /** Applies `edit` to the section's elements, draws the slide again and saves. `redraw` reads
   * the slide from the server after, for pictures that must be drawn at a new size; `reorder`
   * keeps the parts in step with elements the edit added, took out or moved in the stack. */
  const change = (edit: (elements: Element[]) => void, redraw: boolean, reorder?: (parts: SlidePart[]) => SlidePart[]) => {
    if (!loaded || invalid.current) return;
    const revision = ++generation.current;
    const hadStack = hasStack(loaded.doc);
    const elements = elementsOf(loaded.doc);
    edit(elements);
    const ids = elementsOf(loaded.doc).map((el) => el.id);
    const source = writeSection(loaded.doc);
    const acknowledge = draft.changed(version.current, source);
    // Where a container puts what it holds is the server's layout: the slide is read again.
    const laidOut = hadStack || hasStack(loaded.doc);
    dirty.current ||= redraw || laidOut;
    setLoaded({ ...loaded, parts: reorder && !laidOut ? reorder(loaded.parts) : loaded.parts, drawn: loaded.drawn + 1 });
    queue.current = queue.current.then(async () => {
      if (invalid.current) return;
      await saveObjects(acknowledged, ids, (removed) =>
        saveSlideSource(threadId, path, index, source, version.current, removed),
      ).then(
        (saved) => {
          acknowledge();
          version.current = saved.version;
          onProblem(saved.problems[0] ?? null);
          onSaved(saved);
          // Keep the layout request outstanding until a read actually installs it.
          if (dirty.current && revision === generation.current) setReads((n) => n + 1);
        },
        (e: unknown) => {
          onProblem(e instanceof Error ? e.message : String(e));
          if (e instanceof SlideChangedError) {
            invalid.current = true;
            ++generation.current;
            setReads((n) => n + 1);
          }
        },
      );
    });
  };
  const upload = useBoundUpload(threadId, path, index, onProblem, generation, invalid, queue, version);
  return { record, unchanged: draft.unchanged, upload, underlay: loaded?.underlay, doc: loaded?.doc ?? null, parts: loaded?.parts ?? [], drawn: loaded?.drawn ?? 0, change };
}

function useBoundUpload(
  threadId: string, path: string, index: number, onProblem: (message: string | null) => void,
  generation: React.RefObject<number>, invalid: React.RefObject<boolean>,
  queue: React.RefObject<Promise<void>>, version: React.RefObject<string>,
) {
  const pending = useRef(new Set<AbortController>());
  useEffect(() => {
    const uploads = pending.current;
    return () => {
      if (uploads.size) onProblem("Picture not inserted. The slide was closed before the upload finished.");
      for (const controller of uploads) controller.abort();
      uploads.clear();
    };
  }, [onProblem]);

  return useCallback(async (file: File) => {
    const started = generation.current;
    const controller = new AbortController();
    pending.current.add(controller);
    const current = () => {
      if (!controller.signal.aborted && !invalid.current && started === generation.current) return true;
      if (!controller.signal.aborted) onProblem("Picture not inserted. The slide changed. Try again on the current slide.");
      return false;
    };
    try {
      // A paste may have just committed the typed text. Use only that save's acknowledgement.
      await queue.current;
      if (!current()) return null;
      const asset = await uploadSlidePicture(threadId, path, index, version.current, file, controller.signal);
      return current() ? { ...asset, current } : null;
    } catch (e) {
      if (!controller.signal.aborted) onProblem(e instanceof Error ? e.message : String(e));
      return null;
    } finally {
      pending.current.delete(controller);
    }
  }, [threadId, path, index, onProblem, generation, invalid, queue, version]);
}
