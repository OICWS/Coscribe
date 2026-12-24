import { expect, it } from "vitest";
import { visibleNumber } from "./visibleNumber";

it.each([
  [0, 1, "0"], [-0, 1, "0"], [8.5, 1, "8.5"], [1250000, 6, "1,250,000"], [0.06, 1, "0.1"],
  [0.04, 1, "0.04"], [-0.04, 1, "-0.04"], [0.00000004, 6, "0.00000004"], [-0.00000003, 6, "-0.00000003"], [1e-20, 6, "1.0e-20"],
])("shows %d with %i decimals as %s", (value, digits, shown) => {
  expect(visibleNumber(value, digits)).toBe(shown);
});
