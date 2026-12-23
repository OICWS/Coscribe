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
