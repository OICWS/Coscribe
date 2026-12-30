import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it } from "vitest";
import type { InspectedElement } from "../../lib/boardInspector";
import { setLocale } from "../../lib/i18n";
import { ElementProperties } from "./ElementProperties";

afterEach(() => setLocale("en"));

it.each([
  ["en", "Dimensions", "Width", "Height", "Size"],
  ["zh-CN", "尺寸", "宽度", "高度", "字号"],
] as const)("keeps box dimensions and font size distinct in %s", (locale, dimensions, width, height, fontSize) => {
  setLocale(locale);
  const element: InspectedElement = {
    path: "body > p", tag: "p", label: "Example", kind: "Text", text: "Example", content: "Example",
    box: { x: 0, y: 0, width: 320, height: 80 }, computed: { "font-size": "18px" },
    rules: [], inherited: [], part: null,
  };
  const html = renderToStaticMarkup(<ElementProperties element={element} problem={null} onEdit={() => {}} />);
  expect(html).toContain(`>${dimensions}</h3>`);
  expect(html).toContain(`aria-label="${width}"`);
  expect(html).toContain(`aria-label="${height}"`);
  expect(html).toContain(`aria-label="${fontSize}"`);
  for (const value of ["320px", "80px", "18px"]) expect(html).toContain(`value="${value}"`);
});
