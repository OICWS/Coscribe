import { expect, it } from "vitest";
import { limitText } from "./slideReceipt";

it("says why a slide was converted", () => {
  const plain = "Visual fidelity of slide 2 after SVG conversion";
  expect(limitText(plain)).not.toContain("mixes formats");
  expect(limitText(`${plain} for text with mixed formats`)).toBe("Visual fidelity of slide 2, converted because the edited text mixes formats");
});
