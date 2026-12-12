import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { elementsOf, inStack } from "../../lib/slideSource";
import { textNode } from "./sectionDom";

/** How long to wait for the slide's new picture after typing ends: a save that failed or a slow
 * build leaves the whole live drawing showing, as before. */
const HOLD_LIMIT_MS = 10_000;
const POLL_MS = 80;

type Extent = [left: number, top: number, right: number, bottom: number];

interface Windows {
  /** Elements shown from the live drawing: the one being typed into, and any whose new text the
   * slide's picture does not show yet. */
  live: Set<number>;
  /** Each window's widest extent so far: text deleted while typing still shows in the picture. */
  kept: Map<number, Extent>;
  /** Up to which change count every change was typing in a window; -1 once something else
   * changed, until the slide is read again. */
  clean: number;
  /** Saves the typing made, and new pictures of the slide seen since the first window opened. */
  edits: number;
  seen: number;
  src: string;
  since: number;
}

/**
 * While one text element is typed into, only its box shows the editor's live drawing and the rest
 * of the slide stays the server's picture, so text the browser lays out a little differently
 * elsewhere does not move. When typing ends with a change, the box keeps showing until the
 * slide's picture with that change has loaded and the editor has read the slide again, so the old
 * text never flashes back. Anything else that changes the slide (a drag, a table, a move, a
 * delete) falls back to the whole live drawing.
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
): boolean {
  // Typing into what a container lays out moves what is beside it.
  const steady = (at: number) => !!doc && !inStack(elementsOf(doc)[at] ?? doc.documentElement);
  const state = useRef<Windows>({ live: new Set(), kept: new Map(), clean: 0, edits: 0, seen: 0, src: "", since: 0 });
  const prev = useRef<{ typing: number | null; drawn: number }>({ typing, drawn });
  const drawnNow = useRef(drawn);
  const [holding, setHolding] = useState(false);

  const release = () => {
    const s = state.current;
    s.live.clear();
    s.kept.clear();
    s.edits = s.seen = 0;
    setHolding(false);
  };

  useLayoutEffect(() => {
    const s = state.current;
    const was = prev.current;
    prev.current = { typing, drawn };
    drawnNow.current = drawn;
    if (drawn === 0) s.clean = 0;
    else if (drawn > was.drawn) {
      // A change typed in a window (written back as typing ends, or formatting while typing) is
      // the window's own; any other change leaves the picture out of date beyond the window.
      if (s.live.size && was.typing !== null && was.drawn === s.clean) {
        s.clean = drawn;
        s.edits += drawn - was.drawn;
        s.since = Date.now();
      } else s.clean = -1;
    }
    if (full || s.clean === -1) {
      if (s.live.size) release();
      return;
    }
    if (typing !== null && typing !== was.typing) {
      // Text a container lays out moves its neighbours, which no window around it would show.
      if (drawn !== s.clean || !steady(typing)) {
        if (s.live.size) release();
        return;
      }
      if (!s.live.size) {
        s.src = stageImage(hostRef.current)?.src ?? "";
        s.since = Date.now();
      }
      s.live.add(typing);
    }
    if (typing === null && s.live.size) {
      if (s.edits === 0) release();
      else setHolding(true);
    }
  });

  useNewPictures(hostRef, state);

  // Waits for the picture with every change typed so far, and for the editor's own read after it.
  useEffect(() => {
    if (!holding || typing !== null) return;
    const timer = window.setInterval(() => {
      const s = state.current;
      const image = stageImage(hostRef.current);
      const shown = !!image && image.complete && image.naturalWidth > 0;
      if (s.seen >= s.edits && shown && drawnNow.current === 0) release();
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

/** Counts each change of the slide picture's address while a window is open, while typing too,
 * so two saves that land close together are both seen: each save gives the picture a new one. */
function useNewPictures(hostRef: RefObject<HTMLDivElement | null>, state: RefObject<Windows>) {
  useEffect(() => {
    const slide = hostRef.current?.closest("[data-slide]");
    if (!slide) return;
    const observer = new MutationObserver(() => {
      const s = state.current;
      const src = stageImage(hostRef.current)?.src ?? "";
      if (s.live.size && src !== s.src) {
        s.src = src;
        s.seen += 1;
      }
    });
    observer.observe(slide, { subtree: true, childList: true, attributes: true, attributeFilter: ["src"] });
    return () => observer.disconnect();
  }, [hostRef, state]);
}

/** The window follows the text as it grows; set on the node itself, so typing renders nothing. */
function useWindowClip(hostRef: RefObject<HTMLDivElement | null>, nodes: { current: (HTMLElement | null)[] }, state: RefObject<Windows>) {
  useLayoutEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    const clip = () => {
      host.style.clipPath = state.current.live.size ? windowPath(host, nodes.current, state.current.live, state.current.kept) : "";
    };
    clip();
    const root = host.shadowRoot;
    root?.addEventListener("input", clip);
    return () => root?.removeEventListener("input", clip);
  });
}

/** The slide's picture on the stage, under the editor. */
const stageImage = (host: HTMLElement | null) => host?.closest("[data-slide]")?.querySelector<HTMLImageElement>("img") ?? null;

/** The boxes of elements `live`, with their text where it runs past the box and a margin for
 * the caret and glyphs that reach outside the line, as a clip path in the host's own canvas px.
 * A window never shrinks while `kept` holds its widest extent so far. */
export function windowPath(host: HTMLElement, nodes: (HTMLElement | null)[], live: Set<number>, kept = new Map<number, Extent>()): string {
  const frame = host.getBoundingClientRect();
  const scale = frame.width / host.offsetWidth || 1;
  const rects: string[] = [];
  for (const at of live) {
    const node = nodes[at];
    const text = textNode(node);
    if (!node || !text) continue;
    const margin = Math.max(8, 0.3 * (parseFloat(getComputedStyle(text).fontSize) || 0));
    // Text that does not wrap runs past its own element too: its glyphs are measured as well.
    const rs = [node.getBoundingClientRect(), text.getBoundingClientRect(), glyphs(text)].filter((r): r is DOMRect => !!r);
    const was = kept.get(at) ?? [Infinity, Infinity, -Infinity, -Infinity];
    const extent: Extent = [
      Math.min(was[0], (Math.min(...rs.map((r) => r.left)) - frame.left) / scale - margin),
      Math.min(was[1], (Math.min(...rs.map((r) => r.top)) - frame.top) / scale - margin),
      Math.max(was[2], (Math.max(...rs.map((r) => r.right)) - frame.left) / scale + margin),
      Math.max(was[3], (Math.max(...rs.map((r) => r.bottom)) - frame.top) / scale + margin),
    ];
    kept.set(at, extent);
    const [left, top, right, bottom] = extent.map(round);
    rects.push(`M${left} ${top}H${right}V${bottom}H${left}Z`);
  }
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
