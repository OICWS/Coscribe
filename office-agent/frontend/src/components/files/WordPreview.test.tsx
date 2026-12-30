import { setLocale } from "../../lib/i18n";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import WordPreview from "./WordPreview";

const { preview } = vi.hoisted(() => ({ preview: { hasTrackedChanges: false } }));
vi.mock("pdfjs-dist", () => ({ GlobalWorkerOptions: {} }));
// The zoom menu is the slides feature's, whose modules read window as they load.
vi.mock("../slides", () => ({ SlideMenu: () => null }));
vi.mock("./useWordPreview", () => ({
  useWordPreview: () => ({ ...preview, pdf: { numPages: 0, fingerprints: [] } }),
}));

const note = "This preview shows the document with all tracked changes accepted. Open in Word to see them.";

it.each([true, false])("shows the tracked changes note only when the flag is true (%s)", (hasTrackedChanges) => {
  preview.hasTrackedChanges = hasTrackedChanges;
  const html = renderToStaticMarkup(<WordPreview threadId="chat" path="review.docx" />);

  expect(html.includes(note)).toBe(hasTrackedChanges);
});

it("switches the tracked changes explanation and zoom control with the current language", () => {
  preview.hasTrackedChanges = true;
  const read = () => renderToStaticMarkup(<WordPreview threadId="chat" path="review.docx" />);
  setLocale("zh-CN");
  try {
    expect(read()).toContain("要查看修订，请用 Word 打开文档。");
    expect(read()).toContain('aria-label="缩放：适应窗口宽度"');
  } finally {
    setLocale("en");
  }
  expect(read()).toContain(note);
});
