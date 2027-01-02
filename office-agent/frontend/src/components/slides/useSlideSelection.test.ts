// @vitest-environment jsdom
import { expect, it, vi } from "vitest";
import { boxOf, elementsOf, parseSection, type Box } from "../../lib/slideSource";
import { intersecting, moveMembers } from "./useSlideSelection";

it("includes partially crossed stacks but excludes their children, lines and neighbours", () => {
  const els = elementsOf(parseSection('<section><x-stack><p/></x-stack><x-shape data-shape="line"/><p/><img/></section>'));
  const boxes: Box[] = [[0,0,50,60], [30,30,20,20], [35,40,90,1], [48,49,50,50], [51,51,10,10]];
  expect(intersecting(els, boxes, [40,40,10,10])).toEqual([0,3]);
});

it("applies one offset in a single change and leaves the middle object untouched", () => {
  const els = elementsOf(parseSection('<section><p/><img/><x-shape/></section>'));
  const change = vi.fn((edit: (els: Element[]) => void) => edit(els));
  moveMembers([2,0], [[10,20,30,40], null, [80,90,75,55]], -8, 11, change);
  expect(change).toHaveBeenCalledTimes(1);
  expect(els.map(boxOf)).toEqual([[2,31,30,40], null, [72,101,75,55]]);
});

it("keeps the measured text frame so a later insertion only adds one box", () => {
  const els = elementsOf(parseSection('<section><p style="left:162.12px;top:455px;width:616.32px;height:138.6px">Q3</p></section>'));
  moveMembers([0], els.map(boxOf), 0, -185, edit => edit(els));
  expect(boxOf(els[0])).toEqual([162.12, 270, 616.32, 138.6]);
});
