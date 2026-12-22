import { expect, it } from "vitest";
import type { Box } from "../../lib/slideSource";
import { textBarPosition } from "./useTextFrame";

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
