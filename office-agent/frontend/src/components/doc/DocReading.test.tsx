// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { loadLook, saveLook } from "../../lib/docLook";
import { DocReading } from "./DocReading";

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

const sample = ["## 第 1 页 · 封面", "2026 年 12 月 18 日", "## 第 2 页 · 执行进度 74%", "已完成 74 项，共 100 项。"];

function preview() {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const container = document.createElement("div");
  const root = createRoot(container);
  return {
    async show(lines: string[]) {
      const blocks = lines.map((text, index) => ({ index, kind: text.startsWith("#") ? "heading" : "paragraph", text }));
      await act(async () => root.render(<DocReading path="plan.md" threadId="test" blocks={blocks} />));
      return container.querySelector<HTMLElement>(".doc-page")!;
    },
    close: () => act(() => root.unmount()),
  };
}

it("picks the page and print defaults from the current Doc even after saving a width preference", async () => {
  saveLook({ ...loadLook(), wide: true });
  const doc = preview();
  try {
    const page = await doc.show(sample);
    expect(page.querySelector("h2:last-of-type")?.textContent).toBe("第 2 页 · 执行进度 74%");
    expect(page.dataset).toMatchObject({ chinese: "true", headings: "sans", text: "sans" });
    const english = await doc.show(["## Page 2 · Progress 74%", "74 of 100"]);
    expect(english.dataset).toMatchObject({ chinese: "false", headings: "serif", text: "sans" });
    expect((await doc.show(["## 2026", "已完成 74 项"])).dataset.headings).toBe("sans");
  } finally {
    doc.close();
  }
});

it("respects saved heading and body choices in a Chinese Doc", async () => {
  saveLook({ headings: "serif", text: "serif", wide: false });
  const doc = preview();
  try {
    expect((await doc.show(sample)).dataset).toMatchObject({ headings: "serif", text: "serif" });
  } finally {
    doc.close();
  }
});
