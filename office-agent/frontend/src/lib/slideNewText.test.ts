// @vitest-environment jsdom
import { expect, it } from "vitest";
import { boxOf, newElement, parseSection, styleOf, writeSection } from "./slideSource";

it.each(["#0F2A44", "#123"])("adds readable text on a dark generated cover (%s)", background => {
  const doc = parseSection(`<section style="background:${background}"><p id="title">Q3 经营分析</p></section>`);
  const box = newElement(doc, { kind: "text" }, "#F2A541");
  expect(styleOf(box, "color")).toBe("#FFFFFF");
  expect(box.textContent).toBe("Text");
  expect(writeSection(doc)).toContain('<p id="title">Q3 经营分析</p>');
});

it("leaves a legible inherited colour in control", () => {
  const doc = parseSection('<section style="background:#0F2A44;color:#C9D6E3"/>');
  expect(styleOf(newElement(doc, { kind: "text" }, "#F2A541"), "color")).toBeNull();
});

it("avoids inheriting white text on a white slide", () => {
  const doc = parseSection('<section style="background:#FFF;color:#FFFFFF"/>');
  expect(styleOf(newElement(doc, { kind: "text" }, "#F2A541"), "color")).toBe("#000000");
});

it.each(["", "background:#FFFFFF", "background:#FFFFFF;color:#1E293B"])(
  "respects the section defaults for %s", style => {
    const doc = parseSection(`<section style="${style}"/>`);
    expect(styleOf(newElement(doc, { kind: "text" }, "#123456"), "color")).toBeNull();
  },
);

it("starts the new text clear of the Q3 title without moving the title or subtitle", () => {
  const doc = parseSection(`<section style="background:#0F2A44">
    <p id="title" style="left:162.12px;top:455px;width:616.32px;height:138.6px">第三季度经营回顾</p>
    <p style="left:163.56px;top:567.5px;width:444.938px;height:136.8px">营收增长 12%，新市场落地<br/>第二行说明</p>
  </section>`);
  const before = writeSection(doc);
  const box = newElement(doc, { kind: "text" }, "#F2A541");
  const [x, y, w, h] = boxOf(box)!;
  expect(x >= 779 || y + h <= 455 || y >= 594).toBe(true);
  expect([w, h]).toEqual([600, 80]);
  expect(writeSection(doc)).toBe(before);
});

it("uses open space on the same 4:3 page when the middle is taken", () => {
  const doc = parseSection(`<section data-page-size="960x720">
    <p style="left:0px;top:420px;width:1440px;height:270px">Sales outlook</p>
  </section>`);
  const [x, y, w, h] = boxOf(newElement(doc, { kind: "text" }, "#F2A541"))!;
  expect(y + h <= 420 || y >= 690).toBe(true);
  expect(x >= 0 && y >= 0 && x + w <= 1440 && y + h <= 1080).toBe(true);
});

it("keeps the normal centred insertion when there is room or no clear alternative", () => {
  for (const child of ["", '<p style="left:0px;top:0px;width:1920px;height:1080px">Full page</p>']) {
    const doc = parseSection(`<section>${child}</section>`);
    expect(boxOf(newElement(doc, { kind: "text" }, "#F2A541"))).toEqual([660, 500, 600, 80]);
  }
});

it.each(["left", "right"])("uses a clear %s column when the centre and nearby spots are taken", side => {
  // The Chinese Q3 results page has 705 px before the divider. The closest
  // spot on the regular grid ends at 780, on top of the regional results.
  const left = side === "left" ? 0 : 1215;
  const doc = parseSection(`<section>
    <p style="left:${left}px;top:258px;width:705px;height:375px">55.4%</p>
    <x-shape style="left:${left ? 0 : 705}px;top:240px;width:1215px;height:705px"/>
    <p style="left:90px;top:69px;width:1700px;height:166px">Q3 销售</p>
    <p style="left:90px;top:1000px;width:1700px;height:52px">数据来源</p>
  </section>`);
  const original = writeSection(doc);
  const [x, y, w, h] = boxOf(newElement(doc, { kind: "text" }, "#F2A541"))!;
  expect(x >= left && x + w <= left + 705).toBe(true);
  expect(y >= 633 && y + h <= 1000).toBe(true);
  expect([w, h]).toEqual([600, 80]);
  expect(writeSection(doc)).toBe(original);
});
