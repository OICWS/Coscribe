// @vitest-environment jsdom
import { expect, it } from "vitest";
import { slideLayouts } from "../../lib/slideLayouts";
import { parseSection, styleOf } from "../../lib/slideSource";
import { lookOf } from "./useSlideArranging";

function luminance(hex: string) {
  const values = hex.slice(1).match(/../g)!.map((pair) => Number.parseInt(pair, 16) / 255)
    .map((v) => v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4));
  return values[0] * 0.2126 + values[1] * 0.7152 + values[2] * 0.0722;
}

it.each(["#132B42", "#26354A", "#FAFAFA", "#777777"])("keeps every layout text box readable over %s", (background) => {
  const source = '<section><x-shape style="background:#5EE4CE"/></section>';
  for (const layout of slideLayouts(lookOf(source, background))) {
    const doc = parseSection(layout.source);
    const section = doc.documentElement;
    expect(styleOf(section, "background")).toBe(background);
    for (const box of doc.querySelectorAll("h1,h2,h3,p,ul,th")) {
      const ink = luminance(styleOf(box, "color") ?? styleOf(section, "color")!);
      const bg = luminance(styleOf(box, "background") ?? background);
      const ratio = (Math.max(ink, bg) + 0.05) / (Math.min(ink, bg) + 0.05);
      expect(ratio, layout.name + " " + box.textContent).toBeGreaterThanOrEqual(box.matches("h1,h2,h3") ? 3 : 4.5);
    }
  }
});

it("retains explicit colours over an inherited dark background", () => {
  const look = lookOf('<section style="color:#223344;background:#FEFEFE"/>', "#132B42");
  expect(look).toMatchObject({ text: "#223344", muted: "#223344", background: "#FEFEFE" });
});

it("keeps the legible accent on a shorthand black section", () => {
  const look = lookOf('<section style="background:#000;color:#FFF"><x-shape style="background:#5EE4CE"/></section>');
  const section = slideLayouts(look).find((layout) => layout.name === "Section")!;
  const label = parseSection(section.source).querySelector("p")!;
  expect(styleOf(label, "color")).toBe("#5EE4CE");
});
