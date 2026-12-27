import { elementsOf } from "../../lib/slideSource";
import type { SlidePart } from "../../lib/slideEditing";
import { cutWindows, useWindows, type Saves } from "./useTypingWindow";

type Change = (edit: (els: Element[]) => void, redraw: boolean, reorder: (parts: SlidePart[]) => SlidePart[], everyPart: boolean) => void;

/** `remove` takes elements, each with what it holds, out of the slide. The rest of the slide keeps
 * its picture until the one without them has loaded, behind `windows` over what was removed. */
export function useObjectRemoval(
  { doc, drawn, change }: { doc: Document | null; drawn: number; change: Change },
  saves: Saves,
  hostRef: { current: HTMLElement | null },
  nodes: { current: (HTMLElement | null)[] },
) {
  const windows = useWindows();
  const remove = (members: number[]) => {
    if (!doc) return;
    const els = elementsOf(doc);
    const gone = els.flatMap((el, i) => (members.some((at) => els[at].contains(el)) ? [i] : []));
    const windowed = cutWindows(windows.current, hostRef.current, nodes.current, gone, drawn, saves);
    // Read again once saved, so the picture can take over from the live drawing.
    change((all) => members.forEach((at) => all[at].remove()), windowed, (parts) => parts.filter((_, i) => !gone.includes(i)), true);
  };
  return { remove, windows };
}
