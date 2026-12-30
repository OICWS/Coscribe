import { expect, it } from "vitest";
import type { Box } from "../../lib/slideSource";
import { textBarBox, textBarPosition } from "./useTextFrame";

it("centres the bar on the column and keeps it in the scrolled viewport at either edge", () => {
  const visible: Box = [100, 0, 800, 600];
  const place = (x: number, width: number) => textBarPosition([x, 100, width, 40], [], visible, 400, 40);
  expect(place(100, 800)).toEqual({ left: 300, top: 49, above: true });
  expect(place(100, 100).left).toBe(104);
  expect(place(800, 100).left).toBe(496);
});

it("leaves the neighbouring title clear and keeps the side while typing another line", () => {
  const visible: Box = [0, 0, 900, 420];
  const title: Box = [30, 255, 350, 34];
  const initial = textBarPosition([30, 300, 350, 60], [title], visible, 400, 40);
  expect(initial.above).toBe(false);
  const typing = textBarPosition([30, 300, 350, 90], [title], visible, 400, 40, initial.above);
  expect(typing.top).toBe(initial.top + 30);
});

it("uses the stage margin when a bar below the first line would cover the body", () => {
  const visible: Box = [0, -80, 480, 350];
  const heading: Box = [30, 45, 220, 18];
  expect(textBarPosition(heading, [], visible, 400, 40).above).toBe(false);
  expect(textBarPosition(heading, [[30, 108, 135, 20]], visible, 400, 40).above).toBe(true);
});

it("keeps the full SVG title hit area available for a second click", () => {
  const target: Box = [93.84, 12.5, 233.28, 103.95];
  const lines: Box = [93.84, 5, 233.28, 72];
  const zoom = 1518 / 1920;
  const frame = textBarBox(target, lines, true);
  const bar = textBarPosition(frame.map(n => n * zoom) as Box, [], [0, 0, 1518, 854], 400, 40);
  expect(frame[1]).toBe(lines[1]);
  expect(bar.top).toBeGreaterThan((target[1] + target[3]) * zoom);
});

it("still follows wrapped lines inside a taller layout box", () => {
  const target: Box = [120, 88, 800, 580];
  const lines: Box = [120, 96, 800, 62];
  expect(textBarBox(target, lines, false)).toEqual(lines);
  expect(textBarBox(target, undefined, true)).toEqual(target);
});
