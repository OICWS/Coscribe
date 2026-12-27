// @vitest-environment jsdom
import { expect, it } from "vitest";
import { findChatRanges } from "./chatFindRanges";

function matches(text: string, query: string) {
  const root = document.createElement("div");
  root.textContent = text;
  return findChatRanges(root, query).map(range => [range.toString(), range.startOffset, range.endOffset]);
}

it("returns original offsets for multiple matches after length-changing case folds", () => {
  expect(matches("İstanbul: Budget, İkinci: BUDGET", "budget")).toEqual([["Budget", 10, 16], ["BUDGET", 26, 32]]);
  expect(matches("İstanbul office: budget report", "report")).toEqual([["report", 24, 30]]);
});

it("highlights the original character when matching all or part of its lowercase expansion", () => {
  expect(matches("İ İzmir", "i\u0307")).toEqual([["İ", 0, 1], ["İ", 2, 3]]);
  expect(matches("İx", "i")).toEqual([["İ", 0, 1]]);
  expect(matches("İx", "\u0307")).toEqual([["İ", 0, 1]]);
});

it("keeps literal search, UTF-16 emoji offsets and no matches across elements", () => {
  expect(matches("📁 [X] [x]", "[x]")).toEqual([["[X]", 3, 6], ["[x]", 7, 10]]);
  expect(matches("budget", "")).toEqual([]);
  const root = document.createElement("div");
  root.append("bud", document.createElement("b")); root.lastChild!.textContent = "get";
  expect(findChatRanges(root, "budget")).toEqual([]);
});
