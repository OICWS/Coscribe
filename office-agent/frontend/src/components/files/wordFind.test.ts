import { describe, expect, it } from "vitest";
import { findOnPage, needles } from "./wordFind";

const page = [
  { text: "Renewal terms", top: 0.1 },
  { text: "The supplier may raise", top: 0.4 },
  { text: " prices by 3% a year.", top: 0.45 },
];

describe("finding a Word match in the rendered pages", () => {
  it("drops a cut-down match's ellipses and spacing, and tries its start too", () => {
    expect(needles("…may raise  prices by 3% a year, unless the customer objects in writing within thirty days…")).toEqual([
      "mayraisepricesby3%ayear,unlessthecustomerobjectsinwritingwithinthirtydays",
      "mayraisepricesby3%ayear,unlessthecustomerobjects",
      "mayraisepricesby",
    ]);
    expect(needles("Short")).toEqual(["short"]);
    expect(needles("")).toEqual([]);
  });

  it("keeps the existing 48- and 16-character fallbacks when PDF text differs", () => {
    const [full, medium, short] = needles("Approval checkpoint for the financial planning committee specifies disposition: Approved");
    const nearMatch = [{ text: medium + " changed", top: 0.3 }];
    const shortMatch = [{ text: short + " changed", top: 0.7 }];
    expect(findOnPage(nearMatch, full)).toBeNull();
    expect(findOnPage(nearMatch, medium)).toBe(0.3);
    expect(findOnPage(shortMatch, medium)).toBeNull();
    expect(findOnPage(shortMatch, short)).toBe(0.7);
  });

  it("finds the run the text starts in, across runs and line breaks", () => {
    expect(findOnPage(page, needles("raise prices by 3%")[0])).toBe(0.4);
    expect(findOnPage(page, needles("prices by")[0])).toBe(0.45);
    expect(findOnPage(page, needles("Renewal")[0])).toBe(0.1);
    expect(findOnPage(page, "termination")).toBeNull();
  });
});
