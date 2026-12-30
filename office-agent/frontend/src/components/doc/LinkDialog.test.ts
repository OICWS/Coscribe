import { describe, expect, it } from "vitest";
import { linkAddress } from "./LinkDialog";

describe("the address of a link", () => {
  it.each(["guide.md", "a b.pdf", "docs/guide.md#top", "#part", "../x", "tel:123"])("stays %s when nothing was changed", (address) => {
    expect(linkAddress(address, address)).toBe(address);
  });

  it("is a web site for a bare name", () => {
    expect(linkAddress("example.com", "")).toBe("https://example.com");
    expect(linkAddress("example.com/a.md", "https://old.test")).toBe("https://example.com/a.md");
    expect(linkAddress("mailto:a@b.test", "")).toBe("mailto:a@b.test");
  });

  it("stays a file where it was a file of that kind", () => {
    expect(linkAddress("other.md", "guide.md#top")).toBe("other.md");
    expect(linkAddress("example.com", "guide.md")).toBe("https://example.com");
  });
});
