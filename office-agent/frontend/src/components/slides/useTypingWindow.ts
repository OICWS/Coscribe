import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { PICTURE_MARGIN } from "../../lib/slideEditing";
import { elementsOf, inStack } from "../../lib/slideSource";
import { textNode } from "./sectionDom";

/** How long to wait for the slide's new picture after typing ends: a save that failed or a slow
 * build leaves the whole live drawing showing, as before. */
const HOLD_LIMIT_MS = 10_000;
const POLL_MS = 80;

type Extent = [left: number, top: number, right: number, bottom: number];

export interface Windows {
  /** Elements shown from the live drawing: the one being typed into, and any whose new text the
   * slide's picture does not show yet. */
  live: Set<number>;
  /** Each window's widest extent so far: text deleted while typing still shows in the picture. */
  kept: Map<number, Extent>;
  /** Where something was removed, which the picture still shows. */
  cut: Extent[];
  /** Removals made since the slide was last drawn. */
  cuts: number;
  /** Up to which change count every change was typing in a window or a removal; -1 once something
   * else changed, until the slide is read again. */
  clean: number;
  /** The last change made before the first window opened, and the last one saved when the slide's
   * picture got its newest address: that picture has it. */
  opened: number;
  pictured: number;
  src: string;
  since: number;
}

/** The editor's changes, counted: the last one made and the last one saved. */
export type Saves = { current: { made: number; saved: number } };

export const useSaves = (): Saves => useRef({ made: 0, saved: 0 });

export const useWindows = () =>
  useRef<Windows>({ live: new Set(), kept: new Map(), cut: [], cuts: 0, clean: 0, opened: 0, pictured: 0, src: "", since: 0 });

const isOpen = (s: Windows) => s.live.size > 0 || s.cut.length > 0;

function openFirst(s: Windows, host: HTMLElement | null, saves: Saves) {
  s.src = stageImage(host)?.src ?? "";
  s.opened = s.pictured = saves.current.made;
  s.since = Date.now();
}

/** Opens a window over each of the nodes `gone`, about to be removed, so the live drawing shows
 * what is behind them while the rest of the slide stays its picture. False where the whole live
 * drawing already shows, because something else changed since the picture. */
export function cutWindows(s: Windows, host: HTMLElement | null, nodes: (HTMLElement | null)[], gone: number[], drawn: number, saves: Saves): boolean {
  if (!host || s.clean !== drawn) return false;
  if (!isOpen(s)) openFirst(s, host, saves);
  // The elements after a removed one get new numbers, so a window on one stays as a place.
  if (s.live.size) windowPath(host, nodes, s.live, s.kept);
  s.cut.push(...s.kept.values());
  s.live.clear();
  s.kept.clear();
  for (const at of gone) {
    const node = nodes[at];
    // The server's picture of an element has this margin around its box already.
    const extent = node && extentOf(host, node, node instanceof HTMLImageElement ? 0 : PICTURE_MARGIN);
    if (extent) s.cut.push(extent);
  }
  s.cuts += 1;
  return true;
}

/**
 * While one text element is typed into, only its box shows the editor's live drawing and the rest
 * of the slide stays the server's picture, so text the browser lays out a little differently
 * elsewhere does not move. When typing ends with a change, the box keeps showing until the
 * slide's picture with that change has loaded and the editor has read the slide again, so the old
 * text never flashes back. What is removed (`cutWindows`) is a window in the same way. Anything
 * else that changes the slide (a drag, a table, a move) falls back to the whole live drawing.
 *
 * Returns whether boxes are still held after typing ended, which keeps the live drawing shown.
 */
export function useTypingWindow(
  hostRef: RefObject<HTMLDivElement | null>,
  nodes: { current: (HTMLElement | null)[] },
  /** The section and the editor's change count since it last read the slide. */
  { doc, drawn }: { doc: Document | null; drawn: number },
  typing: number | null,
  /** An edit that needs the whole live drawing is under way. */
  full: boolean,
  state: RefObject<Windows>,
  saves: Saves,
): boolean {
  // Typing into what a container lays out moves what is beside it.
  const steady = (at: number) => !!doc && !inStack(elementsOf(doc)[at] ?? doc.documentElement);
  const prev = useRef<{ typing: number | null; drawn: number }>({ typing, drawn });
  const drawnNow = useRef(drawn);
  const [holding, setHolding] = useState(false);

  const release = () => {
    const s = state.current;
    s.live.clear();
    s.kept.clear();
    s.cut = [];
    setHolding(false);
  };

  useLayoutEffect(() => {
    const s = state.current;
    const was = prev.current;
    prev.current = { typing, drawn };
    drawnNow.current = drawn;
    const removed = s.cuts > 0;
    s.cuts = 0;
    if (drawn === 0) s.clean = 0;
    else if (drawn > was.drawn) {
      // A change typed in a window (written back as typing ends, or formatting while typing) is
      // the window's own, and so is a removal; any other change leaves the picture out of date
      // beyond the window.
      if ((removed || (s.live.size && was.typing !== null)) && was.drawn === s.clean) {
        s.clean = drawn;
        s.since = Date.now();
      } else s.clean = -1;
    }
    if (full || s.clean === -1) {
      if (isOpen(s)) release();
      return;
    }
    if (typing !== null && typing !== was.typing) {
      // Text a container lays out moves its neighbours, which no window around it would show.
      if (drawn !== s.clean || !steady(typing)) {
        if (isOpen(s)) release();
        return;
      }
      if (!isOpen(s)) openFirst(s, hostRef.current, saves);
      s.live.add(typing);
    }
    if (typing === null && isOpen(s)) {
      if (saves.current.made === s.opened) release();
      else setHolding(true);
    }
  });

  useNewPictures(hostRef, state, saves);

  // Waits for the picture with every change typed so far, and for the editor's own read after it.
  useEffect(() => {
    if (!holding || typing !== null) return;
    const timer = window.setInterval(() => {
      const s = state.current;
      const image = stageImage(hostRef.current);
      const shown = !!image && image.complete && image.naturalWidth > 0;
      if (s.pictured >= saves.current.made && shown && drawnNow.current === 0) release();
      else if (Date.now() - s.since > HOLD_LIMIT_MS) {
        // The picture may never show what was typed: no window opens until the slide is read again.
        if (drawnNow.current !== 0) s.clean = -1;
        release();
      }
    }, POLL_MS);
    return () => window.clearInterval(timer);
  });

  useWindowClip(hostRef, nodes, state);
  return holding;
}

/** Notes each change of the slide picture's address while a window is open, while typing too. The
 * picture gets one after each save, or one for several that land close together. */
function useNewPictures(hostRef: RefObject<HTMLDivElement | null>, state: RefObject<Windows>, saves: Saves) {
  useEffect(() => {
    const slide = hostRef.current?.closest("[data-slide]");
    if (!slide) return;
    const observer = new MutationObserver(() => {
      const s = state.current;
      const src = stageImage(hostRef.current)?.src ?? "";
      if (isOpen(s) && src !== s.src) {
        s.src = src;
        s.pictured = saves.current.saved;
      }
    });
    observer.observe(slide, { subtree: true, childList: true, attributes: true, attributeFilter: ["src"] });
    return () => observer.disconnect();
  }, [hostRef, state, saves]);
}

/** The window follows the text as it grows; set on the node itself, so typing renders nothing. */
function useWindowClip(hostRef: RefObject<HTMLDivElement | null>, nodes: { current: (HTMLElement | null)[] }, state: RefObject<Windows>) {
  useLayoutEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    const clip = () => {
      const s = state.current;
      host.style.clipPath = isOpen(s) ? windowPath(host, nodes.current, s.live, s.kept, s.cut) : "";
    };
    clip();
    const root = host.shadowRoot;
    root?.addEventListener("input", clip);
    return () => root?.removeEventListener("input", clip);
  });
}

/** The slide's picture on the stage, under the editor. */
const stageImage = (host: HTMLElement | null) => host?.closest("[data-slide]")?.querySelector<HTMLImageElement>("img") ?? null;

/** Where an element's node draws, in the host's own canvas px: its box and its text where it runs
 * past the box, with `margin` around it, or room for the caret and glyphs that reach outside the
 * line where a text needs more. */
function extentOf(host: HTMLElement, node: HTMLElement, margin = 8): Extent {
  const frame = host.getBoundingClientRect();
  const scale = frame.width / host.offsetWidth || 1;
  const text = node instanceof HTMLImageElement ? null : textNode(node);
  const room = text ? Math.max(margin, 0.3 * (parseFloat(getComputedStyle(text).fontSize) || 0)) : margin;
  // Text that does not wrap runs past its own element too: its glyphs are measured as well.
  const rs = [node.getBoundingClientRect(), text?.getBoundingClientRect(), text && glyphs(text)].filter((r): r is DOMRect => !!r);
  return [
    (Math.min(...rs.map((r) => r.left)) - frame.left) / scale - room,
    (Math.min(...rs.map((r) => r.top)) - frame.top) / scale - room,
    (Math.max(...rs.map((r) => r.right)) - frame.left) / scale + room,
    (Math.max(...rs.map((r) => r.bottom)) - frame.top) / scale + room,
  ];
}

/** The extents of elements `live` and the places `cut`, as a clip path in the host's own canvas px.
 * A window never shrinks while `kept` holds its widest extent so far. */
export function windowPath(host: HTMLElement, nodes: (HTMLElement | null)[], live: Set<number>, kept = new Map<number, Extent>(), cut: Extent[] = []): string {
  for (const at of live) {
    const node = nodes[at];
    if (!node || !textNode(node)) continue;
    const now = extentOf(host, node);
    const was = kept.get(at) ?? now;
    kept.set(at, [Math.min(was[0], now[0]), Math.min(was[1], now[1]), Math.max(was[2], now[2]), Math.max(was[3], now[3])]);
  }
  const rects = [...Array.from(live, (at) => kept.get(at)).filter((extent) => extent !== undefined), ...cut].map((extent) => {
    const [left, top, right, bottom] = extent.map(round);
    return `M${left} ${top}H${right}V${bottom}H${left}Z`;
  });
  // Nothing to show still clips: an empty path hides the whole drawing, as no window should.
  return `path("${rects.join("") || "M0 0Z"}")`;
}

/** Where the text's glyphs are drawn, or null where nothing is laid out. */
function glyphs(text: HTMLElement): DOMRect | null {
  const range = document.createRange();
  range.selectNodeContents(text);
  const rect = typeof range.getBoundingClientRect === "function" ? range.getBoundingClientRect() : null;
  return rect && (rect.width || rect.height) ? rect : null;
}

const round = (value: number) => Math.round(value * 10) / 10;
