import { expect, it } from "vitest";
import { receptiveFieldHtml, receptiveFieldRows } from "./receptiveField";

it("updates jump after each receptive-field increment", () => {
  expect(receptiveFieldRows(5, 1, 3).map((row) => row.field)).toEqual([5, 9, 13]);
  expect(receptiveFieldRows(3, 2, 6).map((row) => row.field)).toEqual([3, 7, 15, 31, 63, 127]);
});

it("exports a CSS-controlled, self-contained demonstration with an escaped title", () => {
  const html = receptiveFieldHtml("<script>bad</script>", { kernel: 5, stride: 1, layers: 2 });
  expect(html).not.toContain("<script");
  expect(html).toContain("&lt;script&gt;bad&lt;/script&gt;");
  expect(html).toContain('id="Kernel5" checked');
  expect(html).toContain('id="Layers2" checked');
  expect(html).toContain("main:has(#Kernel5:checked):has(#Stride1:checked):has(#Layers3:checked) #k5s1l3");
  expect(html).toContain("<h2>13 × 13</h2>");
});
