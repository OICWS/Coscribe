// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { useEditedSlide } from "./useEditedSlide";
import { useSaves } from "./useTypingWindow";

it("does not replace a live editor again when the refreshed preview changes from SVG to section", async () => {
  const request = vi.fn(async (_url: string) => Response.json({
    source: "<section/>", version: "saved", kind: "section", parts: [],
  }));
  vi.stubGlobal("fetch", request);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const saved = vi.fn();
  const problem = vi.fn();
  function Editor({ size }: { size: string | null }) {
    useEditedSlide("thread", "file", 0, "same editor", "saved", size, saved, problem, useSaves());
    return null;
  }
  const root = createRoot(document.createElement("div"));
  try {
    await act(async () => root.render(<Editor size="960x720" />));
    await act(async () => root.render(<Editor size={null} />));
    expect(problem).not.toHaveBeenCalled();
    expect(request).toHaveBeenCalledTimes(1);
    expect(request.mock.calls[0][0]).toContain("include_selection=true");
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
});
