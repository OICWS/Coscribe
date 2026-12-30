import { setLocale } from "../../lib/i18n";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { BackgroundTaskReportCard } from "./BackgroundTaskReportCard";

describe("BackgroundTaskReportCard", () => {
  it("names a watched task's lines as printed, with no failure badge", () => {
    const html = renderToStaticMarkup(
      <BackgroundTaskReportCard text={'[Background task output] "Export the decks" (task ab12) printed:\n\nSaved q1.pdf'} />,
    );
    expect(html).toContain("Background task printed: ");
    expect(html).toContain("Export the decks");
    expect(html).not.toContain("Failed");
  });

  it("still reads a task's end and its failure", () => {
    const html = renderToStaticMarkup(
      <BackgroundTaskReportCard text={'[Background task finished] "Export the decks" (task ab12) failed with exit code 2. The end of its output:\n\nboom'} />,
    );
    expect(html).toContain("Background task ended: ");
    expect(html).toContain("Failed (exit 2)");
  });
});

it("describes failure in Chinese without translating the task itself", () => {
  try {
    setLocale("zh-CN");
    const html = renderToStaticMarkup(
      <BackgroundTaskReportCard text={'[Background task finished] "Export the decks" (task ab12) failed with exit code 2.'} />,
    );
    expect(html).toContain("后台任务已结束");
    expect(html).toContain("运行失败（退出码 2）");
    expect(html).toContain("Export the decks");
  } finally {
    setLocale("en");
  }
});
