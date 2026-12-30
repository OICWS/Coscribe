import { expect, it } from "vitest";
import { historyToItems } from "./reducer";

it("restores each reply's footer time without inventing one for older replies", () => {
  const times = ["2026-12-17T11:01:00Z", "2026-12-17T11:04:00Z", undefined];
  const items = historyToItems(times.map((sent_at) => ({ kind: "agent", text: "OK", sent_at })));
  expect(items.map((item) => item.kind === "agent" && item.doneAt)).toEqual(times);
});
