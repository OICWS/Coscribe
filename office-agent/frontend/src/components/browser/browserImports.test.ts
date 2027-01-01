// @vitest-environment jsdom
import { expect, it, vi } from "vitest";

// A toolbar needs the dock's current state. Loading the whole dock would
// initialize detached windows, the browser panel and Settings as well.
vi.mock("../dock", () => {
  throw new Error("The browser widgets loaded the full dock entry.");
});
vi.mock("../settings", () => {
  throw new Error("The browser widgets loaded the full settings entry.");
});

it("loads the browser widgets without loading the dock and settings pages", async () => {
  const widgets = await import("./index");
  expect(widgets.BrowserToolbar).toBeTypeOf("function");
  expect(widgets.BrowserAnnotator).toBeTypeOf("function");
  expect(widgets.PickedPreview).toBeTypeOf("function");
});
