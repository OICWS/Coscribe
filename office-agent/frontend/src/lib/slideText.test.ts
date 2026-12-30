// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { setList, LINE_HEIGHT, clamp, familyName, isBold, isUnderlined, setUnderline } from "./slideText";

describe("the text properties' values", () => {
  it("names a font by the first family of its stack", () => {
    expect(familyName("Microsoft YaHei, Arial")).toBe("Microsoft YaHei");
    expect(familyName("'Noto Sans SC', sans-serif")).toBe("Noto Sans SC");
    expect(familyName("Arial")).toBe("Arial");
  });

  it("reads a weight as bold from 600 up, or by name, and falls back when there is none", () => {
    expect(isBold("700", false)).toBe(true);
    expect(isBold("bold", false)).toBe(true);
    expect(isBold("400", true)).toBe(false);
    expect(isBold(null, true)).toBe(true);
    expect(isBold(null, false)).toBe(false);
  });

  it("keeps a typed value inside what the section language accepts", () => {
    expect(clamp(0.5, LINE_HEIGHT.min, LINE_HEIGHT.max)).toBe(1);
    expect(clamp(9, LINE_HEIGHT.min, LINE_HEIGHT.max)).toBe(2.5);
    expect(clamp(1.4, LINE_HEIGHT.min, LINE_HEIGHT.max)).toBe(1.4);
  });
});

describe("underlining a text", () => {
  const element = (html: string) => {
    const body = new DOMParser().parseFromString(html, "text/html").body;
    return body.firstElementChild!;
  };

  it("counts only an underline around all of the words", () => {
    expect(isUnderlined(element("<p><u>All of it</u></p>"))).toBe(true);
    expect(isUnderlined(element("<p>Send the <u>signed</u> order</p>"))).toBe(false);
    expect(isUnderlined(element("<ul><li><u>One</u></li><li>Two <u>words</u></li></ul>"))).toBe(false);
    expect(isUnderlined(element("<ul></ul>"))).toBe(false);
  });

  it("underlines the rest of a partly underlined text and takes it all off again", () => {
    const text = element("<p>Send the <u>signed</u> <b>order</b></p>");
    setUnderline(text, true);
    expect(text.innerHTML).toBe("<u>Send the signed <b>order</b></u>");
    setUnderline(text, false);
    expect(text.innerHTML).toBe("Send the signed <b>order</b>");
  });
});

// Bug 259.
describe("making a list of a text", () => {
  const listed = (inside: string, kind: "bullet" | "numbered" = "numbered") => {
    const body = new DOMParser().parseFromString(`<p id="t" style="color:#112233">${inside}</p>`, "text/html").body;
    return setList(body.firstElementChild!, kind);
  };

  it.each([
    ["One<br>Two", ["One", "Two"]],
    ["<b>One<br>Two</b>", ["<b>One</b>", "<b>Two</b>"]],
    ['<span style="color:#C00000">One<br><b>Two<br>Three</b></span> end', [
      '<span style="color:#C00000">One</span>',
      '<span style="color:#C00000"><b>Two</b></span>',
      '<span style="color:#C00000"><b>Three</b></span> end',
    ]],
    ["a <i>b<br></i>c", ["a <i>b</i>", "c"]],
    ["<b>One<br><br>Two</b>", ["<b>One</b>", "<b>Two</b>"]],
    ["<b>One</b>", ["<b>One</b>"]],
  ])("gives each line of %s an item with the look it had", (inside, items) => {
    const list = listed(inside);
    expect(list.localName).toBe("ol");
    expect(list.id).toBe("t");
    expect(Array.from(list.children, (item) => item.innerHTML)).toEqual(items);
  });
});
