import { describe, expect, it } from "vitest";
import { escapeCurrencyDollars } from "./currencyDollars";

describe("dollars that are no math", () => {
  it("keeps two prices on a line as text", () => {
    expect(escapeCurrencyDollars("North $619,900 (41.7%), West $401,300.")).toBe("North \\$619,900 (41.7%), West \\$401,300.");
    expect(escapeCurrencyDollars("costs $5 and $10")).toBe("costs \\$5 and \\$10");
    expect(escapeCurrencyDollars("a $ sign")).toBe("a \\$ sign");
  });

  it("leaves inline and display math alone", () => {
    for (const text of ["$x^2$ and $y$", "$2^{10}$ bytes", "$$\\sum_i x_i$$", "already \\$5 escaped", "price $5 is $x$"]) {
      expect(escapeCurrencyDollars(text)).toBe(text.replace("price $5", "price \\$5"));
    }
  });

  it("does not close math on a dollar followed by a digit", () => {
    expect(escapeCurrencyDollars("from $a to $5")).toBe("from \\$a to \\$5");
  });

  it("leaves code spans and fenced blocks as written", () => {
    const text = "Run `echo $HOME $PATH` for $5 and $6\n```sh\nexport A=$1 B=$2\n```\nthen $7 and $8";
    expect(escapeCurrencyDollars(text)).toBe(
      "Run `echo $HOME $PATH` for \\$5 and \\$6\n```sh\nexport A=$1 B=$2\n```\nthen \\$7 and \\$8",
    );
  });

  it("returns text without dollars unchanged", () => {
    expect(escapeCurrencyDollars("no money here")).toBe("no money here");
  });
});

describe("amounts", () => {
  it("reads an amount before punctuation or with a unit as text, and a digit inside math as math", () => {
    expect(escapeCurrencyDollars("($1,200.50) and $3M.")).toBe("(\\$1,200.50) and \\$3M.");
    expect(escapeCurrencyDollars("$5$ and $2x$")).toBe("$5$ and $2x$");
  });
});

it("keeps every digit of an amount after an emoji", () => {
  expect(escapeCurrencyDollars("💵 Budget: $125 and $350.")).toBe("💵 Budget: \\$125 and \\$350.");
});
