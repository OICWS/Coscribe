import { copy } from "./copy";

type Key = Parameters<typeof copy>[0];

// The server's receipts name fields in fixed English. A named group fills the slot of the same
// name. Object and icon keys are private bindings, so no pattern captures them.
const CHANGES: [RegExp, Key][] = [
  [/^text slide (?<slide>\d+) object .+$/s, "receiptText"],
  [/^insert slide (?<slide>\d+) object .+$/s, "receiptObjectInserted"],
  [/^delete slide (?<slide>\d+) object .+$/s, "receiptObjectDeleted"],
  [/^\w+ slide (?<slide>\d+) object .+$/s, "receiptObjectEdited"],
  [/^\w+ slide (?<slide>\d+) icon .+$/s, "receiptIconEdited"],
  [/^text slide (?<slide>\d+) shape (?<shape>\d+)$/, "receiptShapeText"],
  [/^fill slide (?<slide>\d+) shape (?<shape>\d+)$/, "receiptShapeFill"],
  [/^slide (?<slide>\d+) shape (?<shape>\d+)$/, "receiptShape"],
  [/^edit slide (?<slide>\d+)$/, "receiptSlideEdited"],
  [/^convert slide (?<slide>\d+) from SVG$/, "receiptSlideConverted"],
  [/^insert slide (?<slide>\d+)$/, "receiptSlideInserted"],
  [/^duplicate slide (?<slide>\d+)$/, "receiptSlideDuplicated"],
  [/^delete slide (?<slide>\d+)$/, "receiptSlideDeleted"],
  [/^restore slide (?<slide>\d+)$/, "receiptSlideRestored"],
  [/^restore picture slide (?<slide>\d+)$/, "receiptPictureRestored"],
  [/^move slide (?<from>\d+) to (?<to>\d+)$/, "receiptSlideMoved"],
  [/^slide order$/, "receiptSlideOrder"],
];

const LIMITS: [RegExp, Key][] = [
  [/^Visual fidelity of slide (?<slide>\d+) after SVG conversion$/, "receiptSvgFidelity"],
  [/^Visual fidelity of slide (?<slide>\d+) after SVG conversion for text with mixed formats$/, "receiptMixedFidelity"],
  [/^Visual fidelity after full-HD conversion$/, "receiptSizeFidelity"],
];

// An unknown entry stays as the server wrote it. Dropping it would hide a change or a limit.
function word(patterns: [RegExp, Key][], item: string) {
  for (const [pattern, key] of patterns) {
    const match = pattern.exec(item);
    if (match) return copy(key, { ...match.groups });
  }
  return item;
}

export const changeText = (item: string) => word(CHANGES, item);
export const limitText = (item: string) => word(LIMITS, item);
