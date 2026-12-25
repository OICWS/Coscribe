// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { exportDoc } from "./docExport";
import * as slides from "./slides";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("Markdown is downloaded as typed, after the save that was on its way", async () => {
  let stored = "Ships at 10:00";
  vi.stubGlobal("fetch", () => Promise.resolve(Response.json({ version: "1", title: "", blocks: [{ index: 0, kind: "p", text: stored }] })));
  const saved = vi.spyOn(slides, "saveBlob").mockImplementation(() => {});
  await exportDoc("t", "a.md", "markdown", async () => {
    stored = "Ships at 14:30";
    return "2";
  });
  const text = await new Promise((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.readAsText(saved.mock.calls[0][0]);
  });
  expect(text).toBe("Ships at 14:30\n");
});

it("downloads nothing when what is typed can't be saved", async () => {
  const saved = vi.spyOn(slides, "saveBlob").mockImplementation(() => {});
  await expect(exportDoc("t", "a.md", "markdown", () => Promise.reject(new Error("Unsaved")))).rejects.toThrow("Unsaved");
  expect(saved).not.toHaveBeenCalled();
});

it("prints a chart without its source, also while its data is edited", async () => {
  document.body.innerHTML = `<div class="doc-page"><p class="doc-commented">Before</p><div class="doc-chart"><svg></svg></div>
    <pre data-raw="chart">| Week | Sales |</pre><pre data-raw="html">&lt;b&gt;</pre><div class="doc-comment-row">Check this</div></div>`;
  let printed = "";
  const append = document.body.appendChild.bind(document.body);
  vi.spyOn(document.body, "appendChild").mockImplementation((node) => {
    append(node);
    const frame = node as unknown as HTMLIFrameElement;
    Object.defineProperty(frame.contentDocument, "fonts", { value: { ready: Promise.resolve() } });
    frame.contentWindow!.print = () => {
      printed = frame.contentDocument!.body.innerHTML;
      frame.contentWindow!.dispatchEvent(new Event("afterprint"));
    };
    return node;
  });
  await exportDoc("t", "a.md", "pdf", null);
  expect(printed).toContain("<svg>");
  expect(printed).toContain("Before");
  expect(printed).toContain("&lt;b&gt;");
  expect(printed).not.toMatch(/Week|Check this|doc-commented/);
  expect(document.querySelector("iframe")).toBeNull();
});
